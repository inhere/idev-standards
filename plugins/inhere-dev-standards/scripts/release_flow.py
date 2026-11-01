#!/usr/bin/env python3
"""IDEV-STD release flow orchestrator.

One stdlib CLI for the four release stages defined in AGENTS.md:

    prepare  -> bump every registered version surface (values + regex locators)
    tag      -> annotated tag v<version> on a validated, clean release commit
    publish  -> detached self-contained clone + runtime_release_promotion preview/apply
    promote-stable -> point <releases-root>/stable at a published runtime
    refresh-cache -> official codex marketplace/plugin commands + Loader shim refresh
    adopt    -> workspace standards.json pin + Locator/probe/load/doctor verification
    status   -> per-layer MATCH / MISMATCH / UNVERIFIED report

Every mutating stage is a dry-run unless ``--apply`` is given, runs its own
identity gate first, and stops with one stable ``RELEASE_*`` error (exit 3).
The script never forces, never rewrites hashes and never pushes. It reuses the
existing contracts (runtime_release_promotion.py, native_atomic_publish.py,
standards.py skill-shims, validate_project.py, codex CLI) through subprocesses
and does not re-implement any of them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

CONTRACT = "inhere-dev-standards://release-flow/v1"
EXIT_ERROR = 3
PLUGIN_NAME = "inhere-dev-standards"
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_PLUGIN_ROOT = SCRIPT_DIR.parent
REGISTRY_REL = "skills/inhere-doc-workflow/references/version-surfaces-v2.json"
LOADER_SCRIPTS_REL = "skills/inhere-load-standards/scripts"
MARKETPLACE_REL = ".agents/plugins/marketplace.json"
RELEASES_ROOT_ENV = "IDEV_STD_RELEASES_ROOT"
TAG_PREFIX = "v"  # release tags are v<SemVer>; validate_project.py checks exactly this form
SEMVER_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
DEFAULT_IGNORED_DIRTY = (".beads/interactions.jsonl",)
# Local runtime state of a gofer tracker; always tolerated (any file under these).
IGNORED_DIRTY_PREFIXES = (".gofer/tracker/.local/",)
FOCUSED_TESTS = (
    "tests/test_schema_contracts.py",
    "tests/test_trusted_launcher.py",
    "tests/integration/test_trusted_launcher_contracts.py",
)
SHIM_ADAPTERS = ("claude", "universal")

# Stable error codes owned by this script (see plan R1).
E_TREE_DIRTY = "RELEASE_TREE_DIRTY"
E_SURFACE = "RELEASE_VERSION_SURFACE_MISMATCH"
E_VALIDATOR = "RELEASE_VALIDATOR_FAILED"
E_TAG_EXISTS = "RELEASE_TAG_EXISTS"
E_TAG_TARGET = "RELEASE_TAG_TARGET_MISMATCH"
E_RUNTIME_EXISTS = "RELEASE_RUNTIME_EXISTS"
E_HOST_REQUIRED = "RELEASE_HOST_EXECUTION_REQUIRED"
E_PROMOTION_GATE = "RELEASE_PROMOTION_GATE_FAILED"
E_CACHE = "RELEASE_CACHE_MISMATCH"
E_SHIM = "RELEASE_SHIM_NOT_VERIFIED"
E_PIN = "RELEASE_PIN_MISMATCH"
E_ADOPTION = "RELEASE_ADOPTION_VERIFY_FAILED"
E_MANAGED_BLOCK = "RELEASE_MANAGED_BLOCK_INVALID"
E_INPUT = "RELEASE_INPUT_INVALID"
E_PRIVATE_TERMS_FOUND = "RELEASE_PRIVATE_TERMS_FOUND"
E_PRIVATE_TERMS_MISSING = "RELEASE_PRIVATE_TERMS_MISSING"
PRIVATE_TERMS_ENV = "IDEV_STD_PRIVATE_TERMS"
SCAN_PRIVATE_TERMS = Path(__file__).resolve().parents[3] / "scripts" / "scan_private_terms.py"


class ReleaseError(Exception):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.details = code, message, details or {}

    def payload(self) -> dict[str, Any]:
        return {"status": self.code, "error": {"code": self.code, "message": self.message}, "details": self.details}


# --------------------------------------------------------------------------- helpers

def _run(cmd: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None,
         stdin_text: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(c) for c in cmd], cwd=str(cwd) if cwd else None, env=env,
                          input=stdin_text, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return _run(["git", "-C", str(repo), *args])


def _git_out(repo: Path, *args: str) -> str:
    # Other tools (editors, hooks, Beads) hold .git/index.lock briefly; retry
    # index-writing commands a few times instead of failing the stage.
    for attempt in range(5):
        res = _git(repo, *args)
        if res.returncode == 0:
            return res.stdout.strip()
        if "index.lock" not in res.stderr or attempt == 4:
            break
        time.sleep(0.5 * (attempt + 1))
    raise ReleaseError(E_INPUT, f"git {' '.join(args)} failed: {res.stderr.strip()}", {"repo": str(repo)})


def _json_or_none(text: str) -> Any:
    try:
        return json.loads(text)
    except Exception:
        return None


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _strict_semver(value: str, label: str) -> str:
    if not SEMVER_RE.match(value or ""):
        raise ReleaseError(E_INPUT, f"{label} must be a strict SemVer, got {value!r}")
    return value


def _dirty_paths(repo: Path, ignored: tuple[str, ...]) -> list[str]:
    res = _git(repo, "status", "--porcelain", "--untracked-files=all")
    if res.returncode != 0:
        raise ReleaseError(E_INPUT, f"git status failed: {res.stderr.strip()}", {"repo": str(repo)})
    # porcelain v1: two status columns, one space, then the path (never strip the line)
    paths = [line[3:] for line in res.stdout.splitlines() if len(line) > 3]
    return [p for p in paths if p not in ignored and not p.startswith(IGNORED_DIRTY_PREFIXES)]


def _host_path(path: Path) -> str:
    """Render a container drive path such as /c/src/x as C:/src/x for a Windows host."""
    text = str(path).replace("\\", "/")
    m = re.match(r"^/([a-zA-Z])/(.*)$", text)
    return f"{m.group(1).upper()}:/{m.group(2)}" if m else text


# --------------------------------------------------------------------------- context

class Context:
    def __init__(self, args: argparse.Namespace) -> None:
        self.plugin_root = Path(args.plugin_root).resolve() if args.plugin_root else DEFAULT_PLUGIN_ROOT
        self.repo_root = Path(args.repo_root).resolve() if args.repo_root else self.plugin_root.parents[1]
        self.releases_root = Path(args.releases_root or os.environ.get(RELEASES_ROOT_ENV, "")) if (
            args.releases_root or os.environ.get(RELEASES_ROOT_ENV)) else None
        self.version = _strict_semver(args.version, "--version") if getattr(args, "version", None) else None
        self.apply = bool(getattr(args, "apply", False))
        self.python = sys.executable
        self.ignored_dirty = tuple(getattr(args, "ignore_dirty", None) or DEFAULT_IGNORED_DIRTY)
        self.evidence_root = self.repo_root / "tmp" / "idev-std" / "release" / (self.version or "unversioned")
        self.stamp = time.strftime("%Y%m%dT%H%M%S")

    # evidence -----------------------------------------------------------
    def evidence(self, stage: str, payload: dict[str, Any]) -> Path:
        self.evidence_root.mkdir(parents=True, exist_ok=True)
        path = self.evidence_root / f"{stage}-{self.stamp}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return path

    # versions -----------------------------------------------------------
    def registry_path(self) -> Path:
        return self.plugin_root / REGISTRY_REL

    def current_versions(self) -> dict[str, str]:
        catalog = _read_json(self.plugin_root / "standards-catalog.json")
        claude = _read_json(self.plugin_root / ".claude-plugin" / "plugin.json")
        codex = _read_json(self.plugin_root / ".codex-plugin" / "plugin.json")
        return {"catalog_plugin": catalog["plugin_version"], "catalog_standards": catalog["standards_version"],
                "claude_manifest": claude["version"], "codex_manifest": codex["version"]}

    def require_releases_root(self) -> Path:
        if self.releases_root is None:
            raise ReleaseError(E_INPUT, f"{RELEASES_ROOT_ENV} is not set and --releases-root was not given")
        return self.releases_root

    def tag_commit(self) -> str | None:
        res = _git(self.repo_root, "rev-parse", "--verify", "-q", f"refs/tags/{self.tag_name()}^{{commit}}")
        return res.stdout.strip() or None

    def tag_name(self) -> str:
        return f"{TAG_PREFIX}{self.version}"

    def runtime_dir(self) -> Path:
        return self.require_releases_root() / str(self.version)

    def loader_script(self, name: str, *, prefer_runtime: bool = True) -> Path:
        """Prefer the target release's own script, else this checkout's."""
        if prefer_runtime and self.releases_root is not None:
            candidate = self.runtime_dir() / "plugins" / PLUGIN_NAME / LOADER_SCRIPTS_REL / name
            if candidate.is_file():
                return candidate
        return self.plugin_root / LOADER_SCRIPTS_REL / name

    def validate_project(self) -> dict[str, Any]:
        res = _run([self.python, str(self.plugin_root / "scripts" / "validate_project.py")], cwd=self.repo_root)
        data = _json_or_none(res.stdout) or {"status": "INVALID", "findings": [], "raw": res.stdout[-2000:], "stderr": res.stderr[-2000:]}
        data["exit_code"] = res.returncode
        return data


# --------------------------------------------------------------------------- version surfaces

def _pointer_get(data: Any, pointer: str) -> Any:
    for seg in [s for s in pointer.split("/") if s]:
        data = data[seg]
    return data


def _regex_spans(text: str, pattern: str, old: str) -> list[tuple[int, int]]:
    rx = re.compile(pattern, re.M)
    return [(m.start("version"), m.end("version")) for m in rx.finditer(text) if m.group("version") == old]


def _pointer_span(text: str, pointer: str, old: str) -> tuple[int, int]:
    """Locate the string value at a JSON pointer by walking the segment keys in order in the raw text."""
    segments = [s for s in pointer.split("/") if s]
    pos = 0
    for key in segments[:-1]:
        m = re.compile(r'"' + re.escape(key) + r'"\s*:').search(text, pos)
        if not m:
            raise ReleaseError(E_SURFACE, f"pointer segment {key!r} of {pointer} not found")
        pos = m.end()
    m = re.compile(r'"' + re.escape(segments[-1]) + r'"\s*:\s*"(' + re.escape(old) + ')"').search(text, pos)
    if not m:
        raise ReleaseError(E_SURFACE, f"pointer {pointer} does not currently hold {old!r}")
    return m.start(1), m.end(1)


def _apply_edits(text: str, edits: list[tuple[int, int, str]]) -> str:
    ordered = sorted(edits)
    for (a, b, _), (c, _d, _) in zip(ordered, ordered[1:]):
        if b > c:
            raise ReleaseError(E_SURFACE, "overlapping version surface edits in one file")
    out, last = [], 0
    for a, b, new in ordered:
        out.append(text[last:a]); out.append(new); last = b
    out.append(text[last:])
    return "".join(out)


TEMPLATE_SURFACE_KINDS = frozenset({"template-header", "template-index"})


def plan_surface_bump(ctx: Context, new_plugin: str, new_standards: str | None) -> dict[str, Any]:
    registry = _read_json(ctx.registry_path())
    current = ctx.current_versions()
    old_plugin, old_standards = current["catalog_plugin"], current["catalog_standards"]
    if new_plugin == old_plugin:
        raise ReleaseError(E_SURFACE, f"plugin is already at {old_plugin}")
    mapping = {old_plugin: new_plugin}
    if new_standards and new_standards != old_standards:
        mapping[old_standards] = new_standards
    originals: dict[str, str] = {}
    edits: dict[str, list[tuple[int, int, str]]] = {}
    changes: list[dict[str, Any]] = []
    # 1. locate every edit against the ORIGINAL text with the ORIGINAL locators
    for surface in registry["surfaces"]:
        old = surface["target_value"]
        # Template versions move only when the template changes; a value that
        # merely equals the plugin release is not a release surface.
        if old not in mapping or surface.get("kind") in TEMPLATE_SURFACE_KINDS:
            continue
        new, rel = mapping[old], surface["path"]
        if rel not in originals:
            originals[rel] = (ctx.repo_root / rel).read_text(encoding="utf-8")
        locator = surface["locator"]
        if locator.startswith("regex:"):
            spans = _regex_spans(originals[rel], locator[len("regex:"):], old)
            if not spans:
                raise ReleaseError(E_SURFACE, f"{surface['surface_id']}: locator matched 0 times in {rel}")
        else:
            spans = [_pointer_span(originals[rel], locator, old)]
        edits.setdefault(rel, []).extend((a, b, new) for a, b in spans)
        surface["current_value"], surface["target_value"] = new, new
        changes.append({"surface_id": surface["surface_id"], "path": rel, "from": old, "to": new})
    # 2. apply all edits per file at once (spans never shift under each other)
    file_texts = {rel: _apply_edits(text, list(dict.fromkeys(edits[rel]))) for rel, text in originals.items()}
    # 3. locators may embed *other* versions as context (a standards surface whose
    #    regex also names the plugin version), so the mapping is applied to every
    #    regex locator/scanner, not only to the surfaces whose value changed.
    for surface in registry["surfaces"]:
        if surface.get("kind") in TEMPLATE_SURFACE_KINDS:
            continue
        for key in ("locator", "scanner"):
            if surface[key].startswith("regex:"):
                for old, new in mapping.items():
                    surface[key] = surface[key].replace(re.escape(old), re.escape(new))
    # 4. every surface must still resolve to its target value in the rewritten file
    for surface in registry["surfaces"]:
        rel = surface["path"]
        if rel not in file_texts:
            continue
        if surface["locator"].startswith("regex:"):
            if not _regex_spans(file_texts[rel], surface["locator"][len("regex:"):], surface["target_value"]):
                raise ReleaseError(E_SURFACE, f"{surface['surface_id']}: updated locator no longer matches {rel}")
        elif _pointer_get(json.loads(file_texts[rel]), surface["locator"]) != surface["target_value"]:
            raise ReleaseError(E_SURFACE, f"{surface['surface_id']}: pointer value mismatch after rewrite")
    return {"mapping": mapping, "changes": changes, "files": file_texts, "registry": registry}


def write_surface_bump(ctx: Context, plan: dict[str, Any]) -> list[str]:
    written = []
    for rel, text in plan["files"].items():
        (ctx.repo_root / rel).write_text(text, encoding="utf-8"); written.append(rel)
    raw = ctx.registry_path().read_text(encoding="utf-8")
    ctx.registry_path().write_text(json.dumps(plan["registry"], ensure_ascii=False, separators=(",", ":"), sort_keys=True)
                                   + ("\n" if raw.endswith("\n") else ""), encoding="utf-8")
    written.append(str(ctx.registry_path().relative_to(ctx.repo_root)))
    return written


# --------------------------------------------------------------------------- stages

def _scan_private_terms(ctx: Context) -> dict[str, Any]:
    """Run the maintainer private term scan on the repository being released."""

    if not SCAN_PRIVATE_TERMS.is_file():
        raise ReleaseError(E_PRIVATE_TERMS_MISSING, f"private term scanner missing: {SCAN_PRIVATE_TERMS}")
    if not os.environ.get(PRIVATE_TERMS_ENV):
        raise ReleaseError(E_PRIVATE_TERMS_MISSING,
                           f"maintainer private term list not provided; set {PRIVATE_TERMS_ENV}")
    res = _run([sys.executable, str(SCAN_PRIVATE_TERMS), "--repo", str(ctx.repo_root), "--history", "HEAD"])
    if res.returncode == 0:
        return {"status": "PASS"}
    if res.returncode == 1:
        hits = json.loads(res.stdout or "{}").get("hits", [])
        raise ReleaseError(E_PRIVATE_TERMS_FOUND, f"maintainer private term scan found {len(hits)} hit(s)",
                           {"hits": hits[:20]})
    raise ReleaseError(E_PRIVATE_TERMS_MISSING, "maintainer private term scan could not run",
                       {"stderr": res.stderr.strip()[-500:]})


def stage_prepare(ctx: Context, args: argparse.Namespace) -> dict[str, Any]:
    dirty = _dirty_paths(ctx.repo_root, ctx.ignored_dirty)
    if dirty:
        raise ReleaseError(E_TREE_DIRTY, "prepare requires a clean tree", {"dirty": dirty})
    private_terms = _scan_private_terms(ctx)
    plan = plan_surface_bump(ctx, ctx.version, args.standards_version)
    result: dict[str, Any] = {"stage": "prepare", "version": ctx.version, "apply": ctx.apply,
                              "mapping": plan["mapping"], "changes": plan["changes"], "files": sorted(plan["files"]),
                              "private_terms": private_terms}
    if not ctx.apply:
        result["status"] = "DRY_RUN"
        return result
    result["written"] = write_surface_bump(ctx, plan)
    if args.commit:
        # validate_project.py requires the Plugin to match clean HEAD bytes, so
        # the release commit is created first and then validated strictly; a
        # failure leaves the commit for a corrective commit, never a reset.
        _git_out(ctx.repo_root, "add", "--", *result["written"])
        _git_out(ctx.repo_root, "commit", "-q", "-m", f"release: prepare plugin {ctx.version}")
        result["commit"] = _git_out(ctx.repo_root, "rev-parse", "HEAD")
    validation = ctx.validate_project()
    findings = validation.get("findings", [])
    if not args.commit:
        # Uncommitted bump: the clean-HEAD finding is expected; everything else still fails.
        findings = [f for f in findings if not (f.get("code") == "CONTEXT_BUDGET_INPUT_INVALID" and "clean HEAD" in str(f.get("message")))]
    result["validate_project"] = "PASS" if validation.get("status") == "PASS" or (validation.get("status") == "FAIL" and not findings) else validation.get("status")
    if result["validate_project"] != "PASS":
        raise ReleaseError(E_VALIDATOR, "validate_project.py did not PASS after the bump"
                           + ("; the release commit exists, add a corrective commit" if args.commit else "; files left in place for inspection"),
                           {"findings": findings[:10], "commit": result.get("commit")})
    pytest = None if args.no_focused_tests else shutil.which("pytest")
    if args.no_focused_tests:
        result["focused_tests"] = "SKIPPED (--no-focused-tests)"
    elif pytest:
        res = _run([pytest, "-q", *FOCUSED_TESTS], cwd=ctx.plugin_root / "scripts")
        result["focused_tests"] = {"exit_code": res.returncode, "tail": res.stdout.strip().splitlines()[-1:]}
        if res.returncode != 0:
            raise ReleaseError(E_VALIDATOR, "focused version tests failed after the bump", {"tail": res.stdout[-1500:]})
    else:
        result["focused_tests"] = "UNVERIFIED (pytest not on PATH)"
    result["status"] = "APPLIED"
    return result


def _head_plugin_version(ctx: Context) -> str:
    versions = ctx.current_versions()
    values = set(versions.values()) - {versions["catalog_standards"]}
    if len(values) != 1:
        raise ReleaseError(E_SURFACE, "plugin manifests and catalog disagree", versions)
    return values.pop()


def stage_tag(ctx: Context, args: argparse.Namespace) -> dict[str, Any]:
    dirty = _dirty_paths(ctx.repo_root, ctx.ignored_dirty)
    if dirty:
        raise ReleaseError(E_TREE_DIRTY, "tag requires a clean tree", {"dirty": dirty})
    head_version = _head_plugin_version(ctx)
    if head_version != ctx.version:
        raise ReleaseError(E_SURFACE, f"HEAD carries plugin {head_version}, not {ctx.version}; run prepare first")
    existing = ctx.tag_commit()
    head = _git_out(ctx.repo_root, "rev-parse", "HEAD")
    if existing:
        raise ReleaseError(E_TAG_EXISTS, f"tag {ctx.tag_name()} already exists at {existing}", {"head": head})
    validation = ctx.validate_project()
    if validation.get("status") != "PASS":
        raise ReleaseError(E_VALIDATOR, "validate_project.py must PASS before tagging", {"findings": validation.get("findings", [])[:10]})
    private_terms = _scan_private_terms(ctx)
    result = {"stage": "tag", "version": ctx.version, "apply": ctx.apply, "head": head, "tag": ctx.tag_name(),
              "message": f"Release {ctx.tag_name()}", "private_terms": private_terms}
    if not ctx.apply:
        result["status"] = "DRY_RUN"
        return result
    _git_out(ctx.repo_root, "tag", "-a", ctx.tag_name(), "-m", f"Release {ctx.tag_name()}", head)
    result["tag_commit"] = ctx.tag_commit(); result["status"] = "APPLIED"
    return result


def _probe_atomic_create(root: Path) -> tuple[bool, str]:
    """Try the same native create-new rename the promotion uses, on throwaway dirs under root."""
    sys.path.insert(0, str(SCRIPT_DIR))
    try:
        from native_atomic_publish import atomic_rename_create_new  # type: ignore
    finally:
        sys.path.pop(0)
    token = secrets.token_hex(6)
    src, dst = root / f".release-flow-probe-{token}-src", root / f".release-flow-probe-{token}-dst"
    try:
        src.mkdir()
    except Exception as exc:
        return False, f"cannot create probe directory under releases root: {exc}"
    try:
        atomic_rename_create_new(src, dst)
        return True, "native create-new rename supported"
    except Exception as exc:
        return False, str(exc)
    finally:
        for p in (src, dst):
            if p.exists():
                shutil.rmtree(p, ignore_errors=True)


def _promotion(ctx: Context, args: argparse.Namespace, op: str, source: Path, revision: str, token: str | None) -> dict[str, Any]:
    script = Path(args.promotion_script) if args.promotion_script else ctx.plugin_root / "scripts" / "runtime_release_promotion.py"
    cmd = [ctx.python, str(script), "--source", str(source), "--releases-root", str(ctx.require_releases_root()),
           "--release", ctx.version, "--revision", revision]
    if token:
        cmd += ["--staging-token", token]
    cmd.append(op)
    res = _run(cmd, cwd=ctx.repo_root)
    data = _json_or_none(res.stdout) or {"status": "INVALID_OUTPUT", "stdout": res.stdout[-1500:], "stderr": res.stderr[-1500:]}
    data["_exit_code"] = res.returncode
    return data


def stage_publish(ctx: Context, args: argparse.Namespace) -> dict[str, Any]:
    commit = ctx.tag_commit()
    if not commit:
        raise ReleaseError(E_TAG_TARGET, f"tag {ctx.tag_name()} does not exist; run tag first")
    target = ctx.runtime_dir()
    if target.exists():
        raise ReleaseError(E_RUNTIME_EXISTS, f"runtime {target} already exists; releases are immutable")
    clone = ctx.repo_root / "tmp" / f"release-clone-{ctx.version}"
    result: dict[str, Any] = {"stage": "publish", "version": ctx.version, "apply": ctx.apply, "tag_commit": commit,
                              "clone": str(clone), "target": str(target)}
    if clone.exists():
        head = _git(clone, "rev-parse", "HEAD").stdout.strip()
        if head != commit or _git(clone, "status", "--porcelain").stdout.strip():
            raise ReleaseError(E_TAG_TARGET, f"existing clone {clone} is not a clean checkout of {commit}; remove it first")
        result["clone_reused"] = True
    else:
        res = _run(["git", "clone", "-q", "--no-hardlinks", str(ctx.repo_root), str(clone)])
        if res.returncode != 0:
            raise ReleaseError(E_INPUT, f"git clone failed: {res.stderr.strip()}")
        _git_out(clone, "checkout", "-q", "--detach", commit)
        if _git_out(clone, "rev-parse", "HEAD") != commit:
            raise ReleaseError(E_TAG_TARGET, "clone HEAD does not match the tag commit")
    supported, detail = _probe_atomic_create(ctx.require_releases_root())
    result["atomic_create_probe"] = detail
    if not supported:
        host_cmd = (f"python {_host_path(ctx.plugin_root / 'scripts' / 'release_flow.py')} publish --version {ctx.version} "
                    f"--repo-root {_host_path(ctx.repo_root)} --plugin-root {_host_path(ctx.plugin_root)} "
                    f"--releases-root {_host_path(ctx.require_releases_root())}" + (" --apply" if ctx.apply else ""))
        raise ReleaseError(E_HOST_REQUIRED, "this filesystem cannot create the runtime atomically; run the same stage on the host",
                           {"probe": detail, "host_command": host_cmd})
    preview = _promotion(ctx, args, "preview", clone, commit, None)
    identity = preview.get("source_identity") or {}
    gate = {"planned_result": preview.get("planned_result"), "doctor": identity.get("doctor"), "clean": identity.get("clean"),
            "detached": identity.get("detached"), "self_contained": identity.get("self_contained")}
    result["preview"] = gate
    if not (gate["planned_result"] == "CREATED" and gate["doctor"] == "PASS" and gate["clean"] is True
            and gate["detached"] is True and gate["self_contained"] is True and preview.get("staging_token")):
        raise ReleaseError(E_PROMOTION_GATE, "promotion preview gate failed", {"preview": preview})
    if not ctx.apply:
        result["status"] = "DRY_RUN"
        return result
    applied = _promotion(ctx, args, "apply", clone, commit, preview["staging_token"])
    target_identity = applied.get("target_identity") or {}
    result["apply"] = {"status": applied.get("status"), "result": applied.get("result", applied.get("planned_result")),
                       "target_identity": target_identity}
    if target_identity.get("revision") != commit or target_identity.get("doctor") != "PASS":
        raise ReleaseError(E_PROMOTION_GATE, "promotion apply did not produce a verified target", {"apply": applied})
    # Exact-root consumer doctor: --standards-root and --release are mutually
    # exclusive for the Loader, and it runs from the filesystem root so no
    # workspace manifest (the central repo still pins the previous release)
    # is bound and compared against the new runtime.
    doctor = _run([ctx.python, str(ctx.loader_script("standards.py")), "doctor", "--consumer",
                   "--standards-root", str(target / "plugins" / PLUGIN_NAME)], cwd=Path(ctx.repo_root.anchor))
    doc = _json_or_none(doctor.stdout) or {}
    result["doctor"] = doc.get("status")
    if doc.get("status") != "PASS":
        raise ReleaseError(E_PROMOTION_GATE, "consumer doctor on the new runtime did not PASS", {"doctor": doc})
    result["status"] = "APPLIED"
    return result


def _parse_plugin_list(text: str, marketplace: str) -> dict[str, str] | None:
    block, capture = [], False
    for line in text.splitlines():
        if line.startswith("Marketplace `"):
            capture = line.strip() == f"Marketplace `{marketplace}`"
            continue
        if capture:
            block.append(line)
    for line in block:
        if line.startswith(f"{PLUGIN_NAME}@"):
            cells = re.split(r"\s{2,}", line.strip())
            if len(cells) >= 4:
                return {"plugin": cells[0], "status": cells[1], "version": cells[2], "source": cells[3]}
    return None


def _tree_digest(root: Path) -> dict[str, str]:
    digest = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and ".pytest_cache" not in path.parts:
            digest[str(path.relative_to(root)).replace("\\", "/")] = _sha256(path)
    return digest


def _shim_cmd(ctx: Context, op: str, adapter: str, workspace: Path, apply: bool) -> list[str]:
    cmd = [ctx.python, str(ctx.loader_script("standards.py")), "skill-shims", op, "--scope", "user", "--adapter", adapter,
           "--workspace", str(workspace), "--releases-root", str(ctx.require_releases_root()), "--release", ctx.version]
    if apply:
        cmd.append("--apply")
    return cmd


def stage_refresh_cache(ctx: Context, args: argparse.Namespace) -> dict[str, Any]:
    runtime = ctx.runtime_dir()
    if not runtime.is_dir():
        raise ReleaseError(E_TAG_TARGET, f"runtime {runtime} does not exist; run publish first")
    bound = Path(args.bound_workspace).resolve() if args.bound_workspace else ctx.repo_root
    manifest = _json_or_none((bound / "standards.json").read_text(encoding="utf-8")) if (bound / "standards.json").is_file() else None
    if not manifest or manifest.get("standards_release") != ctx.version:
        raise ReleaseError(E_PIN, f"--bound-workspace {bound} must already pin {ctx.version} (run adopt on it first)")
    result: dict[str, Any] = {"stage": "refresh-cache", "version": ctx.version, "apply": ctx.apply, "bound_workspace": str(bound)}
    if args.codex:
        codex = args.codex_bin or shutil.which("codex")
        if not codex:
            raise ReleaseError(E_CACHE, "codex CLI is not on PATH; run refresh-cache where Codex is installed")
        name = _read_json(runtime / MARKETPLACE_REL)["name"]
        listing = _run([codex, "plugin", "marketplace", "list"]).stdout
        current_root = None
        for line in listing.splitlines():
            cells = re.split(r"\s{2,}", line.strip())
            if len(cells) >= 2 and cells[0] == name:
                current_root = cells[1]
        steps = []
        if current_root and Path(current_root.replace("\\", "/")).resolve() == runtime.resolve():
            steps.append("marketplace already points at the runtime")
        else:
            steps += [f"codex plugin marketplace remove {name}", f"codex plugin marketplace add {runtime}"]
        steps.append(f"codex plugin add {PLUGIN_NAME}@{name}")
        result["codex"] = {"marketplace": name, "current_root": current_root, "planned": steps}
        if ctx.apply:
            if steps[0].startswith("codex plugin marketplace remove"):
                _run([codex, "plugin", "marketplace", "remove", name])
                add = _run([codex, "plugin", "marketplace", "add", str(runtime)])
                if add.returncode != 0:
                    raise ReleaseError(E_CACHE, f"marketplace add failed: {add.stderr.strip() or add.stdout.strip()}")
            added = _run([codex, "plugin", "add", f"{PLUGIN_NAME}@{name}"])
            if added.returncode != 0:
                _run([codex, "plugin", "remove", f"{PLUGIN_NAME}@{name}"])
                added = _run([codex, "plugin", "add", f"{PLUGIN_NAME}@{name}"])
                if added.returncode != 0:
                    raise ReleaseError(E_CACHE, f"plugin add failed: {added.stderr.strip() or added.stdout.strip()}")
            m = re.search(r"Installed plugin root:\s*(.+)", added.stdout)
            cache_root = Path(m.group(1).strip()) if m else None
            row = _parse_plugin_list(_run([codex, "plugin", "list"]).stdout, name)
            result["codex"]["installed"] = row
            if not row or "installed" not in row["status"] or row["version"] != ctx.version:
                raise ReleaseError(E_CACHE, "codex plugin list does not show the plugin installed at the new version", {"row": row})
            if cache_root and cache_root.is_dir():
                cache_digest, runtime_digest = _tree_digest(cache_root), _tree_digest(runtime / "plugins" / PLUGIN_NAME)
                result["codex"]["cache_root"] = str(cache_root)
                result["codex"]["cache_files"] = len(cache_digest)
                if cache_digest != runtime_digest:
                    diff = sorted(set(cache_digest) ^ set(runtime_digest))[:20] or [k for k in cache_digest if cache_digest[k] != runtime_digest.get(k)][:20]
                    raise ReleaseError(E_CACHE, "installed plugin cache differs from the runtime Plugin", {"diff": diff})
            else:
                result["codex"]["cache_compare"] = "UNVERIFIED (cache root not reported)"
    adapters = [a.strip() for a in (args.shims or "").split(",") if a.strip()]
    if adapters:
        result["shims"] = {}
        for adapter in adapters:
            if adapter not in SHIM_ADAPTERS:
                raise ReleaseError(E_INPUT, f"unknown shim adapter {adapter!r}")
            preview = _json_or_none(_run(_shim_cmd(ctx, "preview", adapter, bound, False)).stdout) or {}
            entry: dict[str, Any] = {"preview": preview.get("status") or preview.get("code"),
                                     "planned": [a.get("action") for a in preview.get("actions", [])]}
            if preview.get("code"):
                raise ReleaseError(E_SHIM, f"shim preview for {adapter} failed", {"preview": preview})
            if ctx.apply:
                install = _json_or_none(_run(_shim_cmd(ctx, "install", adapter, bound, True)).stdout) or {}
                verify = _json_or_none(_run(_shim_cmd(ctx, "verify", adapter, bound, False)).stdout) or {}
                entry["install"] = install.get("status") or install.get("code")
                entry["verify"] = verify.get("status") or verify.get("code")
                entry["plugin_version"] = verify.get("plugin_version")
                if verify.get("status") != "VERIFIED" or verify.get("plugin_version") != ctx.version:
                    raise ReleaseError(E_SHIM, f"shim {adapter} is not VERIFIED at {ctx.version}", {"verify": verify})
            result["shims"][adapter] = entry
    result["status"] = "APPLIED" if ctx.apply else "DRY_RUN"
    return result


def _receipt_hash_ok(repo: Path, receipt: dict[str, Any]) -> bool:
    path = Path(receipt.get("payload_path", ""))
    if not path.is_absolute():
        path = repo / path
    return path.is_file() and _sha256(path) == receipt.get("payload_sha256")


MANAGED_BLOCK_BEGIN = b"<!-- BEGIN INHERE DEV STANDARDS v:1 -->"
MANAGED_BLOCK_END = b"<!-- END INHERE DEV STANDARDS -->"


def _managed_block_span(data: bytes, path: Path) -> tuple[int, int] | None:
    """Byte span of the single managed block, or None when there is none."""
    begins, ends = data.count(MANAGED_BLOCK_BEGIN), data.count(MANAGED_BLOCK_END)
    if begins == 0 and ends == 0:
        return None
    if begins != 1 or ends != 1:
        raise ReleaseError(E_MANAGED_BLOCK, f"managed markers are incomplete or repeated: {path}",
                           {"begin_markers": begins, "end_markers": ends})
    start, end_start = data.index(MANAGED_BLOCK_BEGIN), data.index(MANAGED_BLOCK_END)
    if end_start < start:
        raise ReleaseError(E_MANAGED_BLOCK, f"managed marker order is invalid: {path}")
    return start, end_start + len(MANAGED_BLOCK_END)


def _plan_managed_blocks(ctx: Context, workspace: Path) -> dict[str, dict[str, Any]]:
    """Render every existing managed block from the target release's own templates.

    adopt only refreshes blocks that are already there: a missing entry file or
    one without markers is init's business, so it is reported and left alone.
    The replacement is the same span swap the Loader's init performs, but it is
    done here from the release being adopted, so it works for any release and
    does not inherit init's requirement that standards.json be canonical.
    """
    plugin_root = ctx.runtime_dir() / "plugins" / PLUGIN_NAME
    catalog = _read_json(plugin_root / "standards-catalog.json")
    plan: dict[str, dict[str, Any]] = {}
    for adapter, meta in sorted((catalog.get("agent_adapters") or {}).items()):
        entry, template_rel = meta.get("managed_entry"), meta.get("bootstrap_template")
        if not entry or not template_rel:
            continue
        target = workspace / entry
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ReleaseError(E_MANAGED_BLOCK, f"managed entry is not a regular file: {target}")
        if not target.exists():
            plan[entry] = {"adapter": adapter, "action": "SKIPPED_ABSENT"}
            continue
        existing = target.read_bytes()
        span = _managed_block_span(existing, target)
        if span is None:
            plan[entry] = {"adapter": adapter, "action": "SKIPPED_NO_BLOCK"}
            continue
        template = (plugin_root / template_rel).read_bytes().strip()
        if _managed_block_span(template, plugin_root / template_rel) != (0, len(template)):
            raise ReleaseError(E_MANAGED_BLOCK, f"release template is not exactly one managed block: {template_rel}")
        rendered = existing[:span[0]] + template + existing[span[1]:]
        plan[entry] = {"adapter": adapter, "path": target, "before": existing, "after": rendered,
                       "template": template, "action": "UNCHANGED" if rendered == existing else "UPDATE"}
    return plan


def _apply_managed_blocks(plan: dict[str, dict[str, Any]]) -> None:
    """Write every planned update, then prove only the block moved; restore on any failure."""
    written: list[dict[str, Any]] = []
    try:
        for item in plan.values():
            if item["action"] != "UPDATE":
                continue
            path: Path = item["path"]
            staging = path.with_name(f".{path.name}.adopt-{secrets.token_hex(4)}")
            try:
                staging.write_bytes(item["after"])
                os.replace(staging, path)
            finally:
                if staging.exists():
                    staging.unlink()
            written.append(item)
        for item in written:
            path, after = item["path"], item["path"].read_bytes()
            span, before_span = _managed_block_span(after, path), _managed_block_span(item["before"], path)
            assert span is not None and before_span is not None
            if (after[:span[0]] != item["before"][:before_span[0]]
                    or after[span[1]:] != item["before"][before_span[1]:]):
                raise ReleaseError(E_MANAGED_BLOCK, f"content outside the managed block changed: {path}")
            if after[span[0]:span[1]] != item["template"]:
                raise ReleaseError(E_MANAGED_BLOCK, f"managed block does not match the release template: {path}")
    except BaseException:
        for item in written:
            item["path"].write_bytes(item["before"])
        raise


def stage_adopt(ctx: Context, args: argparse.Namespace) -> dict[str, Any]:
    commit = ctx.tag_commit()
    if not commit:
        raise ReleaseError(E_TAG_TARGET, f"tag {ctx.tag_name()} does not exist in {ctx.repo_root}")
    if not ctx.runtime_dir().is_dir():
        raise ReleaseError(E_TAG_TARGET, f"runtime {ctx.runtime_dir()} does not exist; run publish first")
    workspace = Path(args.workspace).resolve()
    manifest_path = workspace / "standards.json"
    if not manifest_path.is_file():
        raise ReleaseError(E_PIN, f"{manifest_path} not found")
    raw = manifest_path.read_text(encoding="utf-8")
    manifest = json.loads(raw)
    before = {"standards_release": manifest.get("standards_release"), "standards_revision": manifest.get("standards_revision")}
    after: dict[str, Any] = {"standards_release": ctx.version, "standards_revision": commit}
    rule_pack = _adopt_rule_pack(ctx, getattr(args, "rule_pack", None))
    profiles = [item for item in (getattr(args, "profiles", None) or "").split(",") if item] or None
    extended = rule_pack is not None or profiles is not None
    if extended:
        before.update({"rule_pack": manifest.get("rule_pack"), "profiles": manifest.get("profiles")})
        after.update({"rule_pack": rule_pack if rule_pack is not None else manifest.get("rule_pack"),
                      "profiles": profiles if profiles is not None else manifest.get("profiles")})
    result: dict[str, Any] = {"stage": "adopt", "version": ctx.version, "apply": ctx.apply, "workspace": str(workspace),
                              "before": before, "after": after}
    if extended:
        result["reformatted"] = _render_manifest_json(raw, {}) != raw
    changed = before != result["after"]
    # Plan the managed blocks before writing anything, so a malformed entry
    # file stops adopt with the workspace untouched.
    blocks = _plan_managed_blocks(ctx, workspace)
    result["managed_blocks"] = {entry: item["action"] for entry, item in blocks.items()}
    block_updates = [entry for entry, item in blocks.items() if item["action"] == "UPDATE"]
    if not ctx.apply:
        result["status"] = "DRY_RUN" if changed or block_updates else "ALREADY_PINNED"
        return result
    raw_bytes = manifest_path.read_bytes()
    if extended:
        def render_manifest(data: bytes) -> bytes:
            return _render_manifest_json(data.decode("utf-8"), after).encode("utf-8")
    else:
        def render_manifest(data: bytes) -> bytes:
            return _pin_manifest_text(data.decode("utf-8"), ctx.version, commit).encode("utf-8")
    manifest_target = render_manifest(raw_bytes) if changed else raw_bytes
    # Each candidate maps to a renderer that applies this adopt to any version
    # of the file, so a rerun can recognise its own earlier, uncommitted write.
    renderers: dict[Path, Any] = {manifest_path: render_manifest}
    for item in blocks.values():
        if "path" in item:
            renderers[item["path"]] = lambda data, item=item: _render_block(data, item)
    targets: dict[Path, bytes] = {manifest_path: manifest_target}
    targets.update({item["path"]: item["after"] for item in blocks.values() if "path" in item})
    git_root: Path | None = None
    owned: list[Path] = []
    if args.commit:
        top = _git(workspace, "rev-parse", "--show-toplevel").stdout.strip()
        if not top:
            raise ReleaseError(E_INPUT, f"{workspace} is not inside a Git repository; cannot --commit")
        git_root = Path(top)
        # Own the files this adopt writes, plus files an earlier run wrote but
        # did not commit (their content equals this adopt applied to HEAD).
        # Any other uncommitted edit on these paths is someone else's, so
        # refuse before writing. Unrelated dirty paths do not matter.
        entangled = []
        for path, target in targets.items():
            rel = _rel(git_root, path)
            dirty = bool(_git(git_root, "status", "--porcelain", "--", rel).stdout.strip())
            current = path.read_bytes()
            if not dirty:
                if target != current:
                    owned.append(path)
                continue
            head = _git_blob(git_root, f"HEAD:{rel}")
            index = _git_blob(git_root, f":{rel}")
            ours = _eol(renderers[path](head)) if head is not None else _eol(target)
            if _eol(current) != ours or (index is not None and _eol(index) not in (ours, _eol(head or b""))):
                entangled.append(rel)
            else:
                owned.append(path)
        if entangled:
            raise ReleaseError(E_TREE_DIRTY, "adopt --commit cannot rewrite files that already have someone else's uncommitted edits",
                               {"dirty": sorted(entangled)})
    originals = {path: path.read_bytes() for path in targets}
    try:
        if changed:
            manifest_path.write_bytes(manifest_target)
            written = json.loads(manifest_path.read_text(encoding="utf-8"))
            if written.get("standards_revision") != commit or (
                extended and any(written.get(key) != value for key, value in after.items())
            ):
                raise ReleaseError(E_PIN, "standards.json rewrite did not produce the expected pin")
        _apply_managed_blocks(blocks)
        result["checks"] = _adopt_checks(ctx, args, workspace, rule_pack=after.get("rule_pack") if extended else None)
    except BaseException:
        # A failed check leaves the workspace exactly as it was found, so a
        # rerun starts from the same state instead of tripping its own guard.
        for path, before in originals.items():
            if path.read_bytes() != before:
                path.write_bytes(before)
        raise
    if git_root is not None and owned:
        rels = [_rel(git_root, p) for p in owned]
        pinned = manifest_path in owned
        updated = [entry for entry, item in blocks.items() if item.get("path") in owned]
        subject = (f"release: pin standards workspace to {ctx.version}" if pinned
                   else f"release: re-render standards managed blocks for {ctx.version}")
        message = ["-m", subject]
        if updated:
            message += ["-m", "Managed blocks re-rendered from the release templates: " + ", ".join(updated) + "."]
        # --only commits these paths from the work tree and leaves anything
        # else someone has staged out of the commit.
        _git_out(git_root, "add", "--", *rels)
        _git_out(git_root, "commit", "-q", "--only", *message, "--", *rels)
        result["commit"] = _git_out(git_root, "rev-parse", "HEAD")
    result["status"] = "APPLIED" if changed or block_updates or owned else "ALREADY_PINNED"
    result["registered"], reason = _register_workspace(args, workspace)
    if reason:
        result["registered_reason"] = reason
    return result


def _register_workspace(args: argparse.Namespace, workspace: Path) -> tuple[bool, str]:
    """Record the adopted workspace in the idevstd workspace registry.

    A convenience only: a missing idevstd or a failed registration is reported
    in the result and never changes the adopt status.
    """

    idev = args.idev_std_bin or shutil.which("idevstd")
    if not idev:
        return False, "idevstd was not found (--idevstd-bin or PATH)"
    try:
        res = _run([idev, "workspaces", "add", str(workspace)])
    except OSError as exc:
        return False, f"cannot run {idev}: {exc}"
    if res.returncode != 0:
        detail = (res.stdout.strip() or res.stderr.strip())[:300]
        return False, f"idevstd workspaces add exited {res.returncode}: {detail}"
    return True, ""


def _adopt_rule_pack(ctx: Context, spec: str | None) -> dict[str, str] | None:
    """Resolve ``<name>@<release>`` to the published pack's tag revision."""

    if spec is None:
        return None
    match = re.fullmatch(r"([a-z][a-z0-9-]*)@(\d+\.\d+\.\d+)", spec)
    if not match:
        raise ReleaseError(E_INPUT, f"--rule-pack must be <name>@<release>, got {spec!r}")
    name, release = match.groups()
    pack_dir = ctx.require_releases_root() / "packs" / name / release
    if not pack_dir.is_dir():
        raise ReleaseError(E_PIN, f"rule pack {name}@{release} is not published at {pack_dir}")
    tag = _git(pack_dir, "rev-parse", "--verify", "-q", f"refs/tags/v{release}^{{commit}}").stdout.strip()
    head = _git(pack_dir, "rev-parse", "HEAD").stdout.strip()
    if not tag or tag != head:
        raise ReleaseError(E_PIN, f"rule pack {name}@{release}: HEAD is not tag v{release}", {"tag": tag, "head": head})
    return {"name": name, "release": release, "revision": head}


def _render_manifest_json(raw: str, updates: dict[str, Any]) -> str:
    """Rewrite standards.json as two-space JSON, keeping key order, with updates applied."""

    manifest = json.loads(raw)
    for key, value in updates.items():
        if value is None:
            manifest.pop(key, None)
        else:
            manifest[key] = value
    return json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"


def _pin_manifest_text(raw: str, version: str, commit: str) -> str:
    text = re.sub(r'("standards_release"\s*:\s*)"[^"]*"', lambda m: m.group(1) + f'"{version}"', raw, count=1)
    if '"standards_revision"' in text:
        text = re.sub(r'("standards_revision"\s*:\s*)"[^"]*"', lambda m: m.group(1) + f'"{commit}"', text, count=1)
    else:
        text = text.replace(f'"standards_release": "{version}"', f'"standards_release": "{version}",\n  "standards_revision": "{commit}"', 1)
    return text.rstrip("\n") + "\n"


def _eol(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _render_block(data: bytes, item: dict[str, Any]) -> bytes:
    span = _managed_block_span(data, item["path"])
    return data if span is None else data[:span[0]] + item["template"] + data[span[1]:]


def _git_blob(repo: Path, spec: str) -> bytes | None:
    res = subprocess.run(["git", "-C", str(repo), "show", spec], capture_output=True, check=False)
    return res.stdout if res.returncode == 0 else None


def _adopt_checks(ctx: Context, args: argparse.Namespace, workspace: Path,
                  rule_pack: dict[str, str] | None = None) -> dict[str, Any]:
    checks: dict[str, Any] = {}
    # The Locator finds runtimes and packs through the releases root; pass the
    # one this adopt used even when it came from --releases-root.
    env = dict(os.environ)
    if ctx.releases_root is not None:
        env[RELEASES_ROOT_ENV] = str(ctx.releases_root)
    idev = args.idev_std_bin or shutil.which("idevstd")
    loader = [ctx.python, str(ctx.loader_script("standards.py"))]
    if idev:
        which = _json_or_none(_run([idev, "which", "--workspace", str(workspace)], env=env).stdout) or {}
        checks["which_pin"] = which.get("workspace_pin")
        if which.get("workspace_pin") != ctx.version:
            raise ReleaseError(E_ADOPTION, "idevstd which does not report the new pin", {"which": which})
        runner = [idev]
    else:
        runner = loader
    probe = _json_or_none(_run([*runner, "probe", "--workspace", str(workspace)], env=env).stdout) or {}
    checks["probe"] = probe.get("binding_status")
    if probe.get("binding_status") != "BOUND":
        raise ReleaseError(E_ADOPTION, "probe is not BOUND", {"probe": probe})
    load = _json_or_none(_run([*runner, "load", "--workspace", str(workspace), "--task", "explain", "--agent", "claude",
                               "--consumer-mode", "--delivery", "semantic", "--thinking-mode", "rigorous"], cwd=workspace, env=env).stdout) or {}
    checks["load"] = load.get("status")
    checks["payload_hash"] = "VERIFIED" if _receipt_hash_ok(workspace, load) else "MISMATCH"
    if load.get("status") not in ("FULL", "REUSED") or checks["payload_hash"] != "VERIFIED":
        raise ReleaseError(E_ADOPTION, "semantic load did not succeed with a verified payload", {"load": load})
    if rule_pack is not None:
        pack_manifest = _read_json(ctx.require_releases_root() / "packs" / rule_pack["name"] / rule_pack["release"] / "rule-pack.json")
        first = next(iter(pack_manifest["modules"].values()))
        task = next(item for item in first["load_for"] if item != "unknown")
        pack_load = _json_or_none(_run([*runner, "load", "--workspace", str(workspace), "--task", task, "--agent", "claude",
                                        "--consumer-mode", "--delivery", "semantic", "--thinking-mode", "rigorous"],
                                       cwd=workspace, env=env).stdout) or {}
        checks["pack_load"] = {"task": task, "status": pack_load.get("status")}
        if pack_load.get("status") not in ("FULL", "REUSED", "DELTA") or not _receipt_hash_ok(workspace, pack_load):
            raise ReleaseError(E_ADOPTION, "semantic load with the rule pack did not succeed", {"load": pack_load})
    doctor = _json_or_none(_run([*runner, "doctor", "--consumer", "--workspace", str(workspace)], env=env).stdout) or {}
    checks["doctor"] = doctor.get("status")
    if doctor.get("status") != "PASS":
        raise ReleaseError(E_ADOPTION, "consumer doctor did not PASS", {"doctor": doctor})
    return checks


def _rel(root: Path, path: Path) -> str:
    return str(path.resolve().relative_to(root.resolve())).replace("\\", "/")


STABLE_POINTER = "stable"


def stage_promote_stable(ctx: Context, args: argparse.Namespace) -> dict[str, Any]:
    """Point the stable channel at an already published runtime.

    The pointer is what `idevstd` resolves when a directory has no workspace
    pin, so it must name a runtime that exists and matches its tag; the stage
    never derives a version by scanning the collection.
    """
    commit = ctx.tag_commit()
    if not commit:
        raise ReleaseError(E_TAG_TARGET, f"tag {ctx.tag_name()} does not exist; run tag first")
    runtime = ctx.runtime_dir()
    if not runtime.is_dir():
        raise ReleaseError(E_TAG_TARGET, f"runtime {runtime} does not exist; run publish first")
    head = _git(runtime, "rev-parse", "HEAD").stdout.strip()
    if head != commit:
        raise ReleaseError(E_PROMOTION_GATE,
                           f"runtime {runtime} is at {head}, not the tagged {commit}")
    pointer = ctx.require_releases_root() / STABLE_POINTER
    previous = pointer.read_text(encoding="utf-8").strip() if pointer.is_file() else None
    result: dict[str, Any] = {"stage": "promote-stable", "version": ctx.version, "apply": ctx.apply,
                              "pointer": str(pointer), "previous": previous, "runtime_head": head}
    if previous == ctx.version:
        result["status"] = "ALREADY_STABLE"
        return result
    if not ctx.apply:
        result["status"] = "DRY_RUN"
        return result
    temporary = pointer.with_name(f".{STABLE_POINTER}.{secrets.token_hex(6)}")
    try:
        temporary.write_text(ctx.version + "\n", encoding="utf-8")
        os.replace(temporary, pointer)
    finally:
        if temporary.exists():
            temporary.unlink()
    written = pointer.read_text(encoding="utf-8").strip()
    if written != ctx.version:
        raise ReleaseError(E_PROMOTION_GATE, f"stable pointer holds {written!r} after the write")
    result["status"] = "APPLIED"
    return result


def stage_status(ctx: Context, args: argparse.Namespace) -> dict[str, Any]:
    layers: dict[str, dict[str, Any]] = {}
    versions = ctx.current_versions()
    dirty = _dirty_paths(ctx.repo_root, ctx.ignored_dirty)
    head = _git_out(ctx.repo_root, "rev-parse", "HEAD")
    plugin_values = {v for k, v in versions.items() if k != "catalog_standards"}
    layers["source"] = {"status": "MATCH" if plugin_values == {ctx.version} and not dirty else "MISMATCH",
                        "head": head, "dirty": dirty, "versions": versions}
    commit = ctx.tag_commit()
    layers["tag"] = {"status": "MATCH" if commit else "MISMATCH", "name": ctx.tag_name(), "commit": commit}
    if ctx.releases_root is None:
        layers["runtime"] = {"status": "UNVERIFIED", "reason": f"{RELEASES_ROOT_ENV} unset"}
    else:
        rt = ctx.runtime_dir()
        if rt.is_dir():
            rt_head = _git(rt, "rev-parse", "HEAD").stdout.strip()
            detached = _git(rt, "symbolic-ref", "-q", "HEAD").returncode != 0
            clean = not _git(rt, "status", "--porcelain").stdout.strip()
            layers["runtime"] = {"status": "MATCH" if (commit and rt_head == commit and detached and clean) else "MISMATCH",
                                 "head": rt_head, "detached": detached, "clean": clean, "path": str(rt)}
        else:
            layers["runtime"] = {"status": "MISMATCH", "reason": "runtime directory missing", "path": str(rt)}
    codex = args.codex_bin or shutil.which("codex")
    if codex and ctx.releases_root is not None and not ctx.runtime_dir().is_dir():
        layers["codex_cache"] = {"status": "UNVERIFIED", "reason": "runtime directory missing; marketplace name unknown"}
    elif codex and ctx.releases_root is not None:
        row = _parse_plugin_list(_run([codex, "plugin", "list"]).stdout, _read_json(ctx.runtime_dir() / MARKETPLACE_REL)["name"])
        ok = bool(row and "installed" in row["status"] and row["version"] == ctx.version)
        layers["codex_cache"] = {"status": "MATCH" if ok else "MISMATCH", "row": row}
    else:
        layers["codex_cache"] = {"status": "UNVERIFIED", "reason": "codex not on PATH" if not codex else "releases root unset"}
    workspace = Path(args.workspace).resolve() if args.workspace else ctx.repo_root
    if ctx.releases_root is not None and ctx.runtime_dir().is_dir():
        shims = {}
        for adapter in SHIM_ADAPTERS:
            verify = _json_or_none(_run(_shim_cmd(ctx, "verify", adapter, workspace, False)).stdout) or {}
            if verify.get("status") == "VERIFIED" and verify.get("plugin_version") == ctx.version:
                state = "MATCH"
            elif verify.get("code") == "SKILL_SHIM_OWNERSHIP_INVALID":
                state = "UNVERIFIED"  # no managed shim at this scope on this machine
            else:
                state = "MISMATCH"
            shims[adapter] = {"status": state, "detail": verify.get("code") or verify.get("status")}
        states = {s["status"] for s in shims.values()}
        layers["shims"] = {"status": "MISMATCH" if "MISMATCH" in states else ("UNVERIFIED" if "UNVERIFIED" in states else "MATCH"), "adapters": shims}
    else:
        layers["shims"] = {"status": "UNVERIFIED", "reason": "runtime not available for verify"}
    manifest_path = workspace / "standards.json"
    if manifest_path.is_file():
        m = _json_or_none(manifest_path.read_text(encoding="utf-8")) or {}
        ok = m.get("standards_release") == ctx.version and (commit is None or m.get("standards_revision") == commit)
        layers["pin"] = {"status": "MATCH" if ok else "MISMATCH", "workspace": str(workspace),
                         "standards_release": m.get("standards_release"), "standards_revision": m.get("standards_revision")}
    else:
        layers["pin"] = {"status": "UNVERIFIED", "reason": "no standards.json", "workspace": str(workspace)}
    statuses = [l["status"] for l in layers.values()]
    overall = "MISMATCH" if "MISMATCH" in statuses else ("UNVERIFIED" if "UNVERIFIED" in statuses else "MATCH")
    return {"stage": "status", "version": ctx.version, "overall": overall, "layers": layers, "status": overall}


# --------------------------------------------------------------------------- CLI

STAGES = {"status": stage_status, "prepare": stage_prepare, "tag": stage_tag, "publish": stage_publish,
          "promote-stable": stage_promote_stable, "refresh-cache": stage_refresh_cache,
          "adopt": stage_adopt}


def _summary(result: dict[str, Any]) -> list[str]:
    stage, status = result.get("stage"), result.get("status")
    lines = [f"release_flow {stage} {result.get('version')}: {status}"]
    if stage == "status":
        lines += [f"  {name}: {layer['status']}" for name, layer in result["layers"].items()]
    elif stage == "prepare":
        lines.append(f"  surfaces: {len(result.get('changes', []))} in {len(result.get('files', []))} files; mapping={result.get('mapping')}")
        if result.get("commit"):
            lines.append(f"  commit: {result['commit'][:12]}")
    elif stage == "tag":
        lines.append(f"  head: {result.get('head', '')[:12]} tag={result.get('tag')} message={result.get('message')}")
    elif stage == "publish":
        lines.append(f"  preview: {result.get('preview')}")
        lines.append(f"  target: {result.get('target')} doctor={result.get('doctor')}")
    elif stage == "promote-stable":
        lines.append(f"  pointer: {result.get('pointer')}")
        lines.append(f"  {result.get('previous')} -> {result.get('version')}")
    elif stage == "refresh-cache":
        lines.append(f"  codex: {(result.get('codex') or {}).get('planned') or 'skipped'}")
        shim_states = {k: v.get("verify") or v.get("preview") for k, v in (result.get("shims") or {}).items()}
        lines.append(f"  shims: {shim_states or 'skipped'}")
    elif stage == "adopt":
        lines.append(f"  pin: {result.get('before')} -> {result.get('after')}")
        lines.append(f"  blocks: {result.get('managed_blocks')}")
        lines.append(f"  checks: {result.get('checks')}")
    lines.append(f"  next: {'run the same stage with --apply' if status == 'DRY_RUN' else 'proceed to the next stage per AGENTS.md'}")
    return lines[:6]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="release_flow", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="stage", required=True)

    def common(p: argparse.ArgumentParser, *, needs_version: bool = True) -> None:
        p.add_argument("--version", required=needs_version, help="strict SemVer plugin release, e.g. 1.2.3")
        p.add_argument("--repo-root"); p.add_argument("--plugin-root"); p.add_argument("--releases-root")
        p.add_argument("--ignore-dirty", action="append", help="dirty path to tolerate (default: .beads/interactions.jsonl; files under .gofer/tracker/.local/ are always tolerated)")
        p.add_argument("--json", action="store_true", help="print the full result JSON instead of the 6-line summary")

    p = sub.add_parser("status"); common(p); p.add_argument("--workspace"); p.add_argument("--codex-bin")
    p = sub.add_parser("prepare"); common(p); p.add_argument("--standards-version"); p.add_argument("--apply", action="store_true"); p.add_argument("--commit", action="store_true")
    p.add_argument("--no-focused-tests", action="store_true", help="skip the focused pytest subset after the bump (fixtures only)")
    p = sub.add_parser("tag"); common(p); p.add_argument("--apply", action="store_true")
    p = sub.add_parser("publish"); common(p); p.add_argument("--apply", action="store_true"); p.add_argument("--promotion-script")
    p = sub.add_parser("promote-stable"); common(p); p.add_argument("--apply", action="store_true")
    p = sub.add_parser("refresh-cache"); common(p); p.add_argument("--apply", action="store_true"); p.add_argument("--codex", action="store_true")
    p.add_argument("--codex-bin"); p.add_argument("--shims", help="comma list: claude,universal"); p.add_argument("--bound-workspace")
    p = sub.add_parser("adopt"); common(p); p.add_argument("--workspace", required=True); p.add_argument("--apply", action="store_true")
    p.add_argument("--rule-pack", help="pin an external rule pack as <name>@<release>; revision is that release tag")
    p.add_argument("--profiles", help="comma separated workspace profiles to write, e.g. go-tools,company:go-backend")
    p.add_argument("--commit", action="store_true"); p.add_argument("--idevstd-bin", "--idev-std-bin", dest="idev_std_bin")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        ctx = Context(args)
        result = STAGES[args.stage](ctx, args)
        result["contract"] = CONTRACT
        result["evidence"] = str(ctx.evidence(args.stage, result))
        print(json.dumps(result, ensure_ascii=False, sort_keys=True) if args.json else "\n".join(_summary(result)))
        return 0 if result.get("status") not in ("MISMATCH",) else EXIT_ERROR
    except ReleaseError as exc:
        payload = exc.payload(); payload["contract"] = CONTRACT
        try:
            payload["evidence"] = str(Context(args).evidence(f"{args.stage}-error", payload))
        except Exception:
            pass
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
