#!/usr/bin/env python3
"""IDEV-STD release flow orchestrator.

One stdlib CLI for the release stages defined in AGENTS.md:

    prepare  -> bump every registered version surface (values + regex locators)
    tag      -> annotated tag v<version> on a validated, clean release commit
    status   -> source/tag MATCH / MISMATCH / UNVERIFIED report

Every mutating stage is a dry-run unless ``--apply`` is given, runs its own
identity gate first, and stops with one stable ``RELEASE_*`` error (exit 3).
The script never forces, never rewrites hashes and never pushes.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

CONTRACT = "inhere-dev-standards://release-flow/v1"
EXIT_ERROR = 3
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_PLUGIN_ROOT = SCRIPT_DIR.parent
REGISTRY_REL = "skills/inhere-doc-workflow/references/version-surfaces-v2.json"
TAG_PREFIX = "v"  # release tags are v<SemVer>; validate_project.py checks exactly this form
SEMVER_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
DEFAULT_IGNORED_DIRTY = (".beads/interactions.jsonl",)
# Local runtime state of a gofer tracker; always tolerated (any file under these).
IGNORED_DIRTY_PREFIXES = (".gofer/tracker/.local/",)
FOCUSED_TESTS = ("tests/test_schema_contracts.py",)

# Stable error codes owned by this script (see plan R1).
E_TREE_DIRTY = "RELEASE_TREE_DIRTY"
E_SURFACE = "RELEASE_VERSION_SURFACE_MISMATCH"
E_VALIDATOR = "RELEASE_VALIDATOR_FAILED"
E_TAG_EXISTS = "RELEASE_TAG_EXISTS"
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


# --------------------------------------------------------------------------- context

class Context:
    def __init__(self, args: argparse.Namespace) -> None:
        self.plugin_root = Path(args.plugin_root).resolve() if args.plugin_root else DEFAULT_PLUGIN_ROOT
        self.repo_root = Path(args.repo_root).resolve() if args.repo_root else self.plugin_root.parents[1]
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

    def tag_commit(self) -> str | None:
        res = _git(self.repo_root, "rev-parse", "--verify", "-q", f"refs/tags/{self.tag_name()}^{{commit}}")
        return res.stdout.strip() or None

    def tag_name(self) -> str:
        return f"{TAG_PREFIX}{self.version}"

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
    values = {v for k, v in versions.items() if k != "catalog_standards"}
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
    statuses = [layer["status"] for layer in layers.values()]
    overall = "MISMATCH" if "MISMATCH" in statuses else ("UNVERIFIED" if "UNVERIFIED" in statuses else "MATCH")
    return {"stage": "status", "version": ctx.version, "overall": overall, "layers": layers, "status": overall}


# --------------------------------------------------------------------------- CLI

STAGES = {"status": stage_status, "prepare": stage_prepare, "tag": stage_tag}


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
    lines.append(f"  next: {'run the same stage with --apply' if status == 'DRY_RUN' else 'proceed to the next stage per AGENTS.md'}")
    return lines[:6]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="release_flow", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="stage", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--version", required=True, help="strict SemVer plugin release, e.g. 1.2.3")
        p.add_argument("--repo-root"); p.add_argument("--plugin-root")
        p.add_argument("--ignore-dirty", action="append", help="dirty path to tolerate (default: .beads/interactions.jsonl; files under .gofer/tracker/.local/ are always tolerated)")
        p.add_argument("--json", action="store_true", help="print the full result JSON instead of the summary")

    p = sub.add_parser("status"); common(p)
    p = sub.add_parser("prepare"); common(p); p.add_argument("--standards-version"); p.add_argument("--apply", action="store_true"); p.add_argument("--commit", action="store_true")
    p.add_argument("--no-focused-tests", action="store_true", help="skip the focused pytest subset after the bump (fixtures only)")
    p = sub.add_parser("tag"); common(p); p.add_argument("--apply", action="store_true")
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
