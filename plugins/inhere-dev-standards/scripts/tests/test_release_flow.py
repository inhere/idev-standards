"""Tests for release_flow.py.

release_flow.py is exercised as a black-box subprocess CLI against disposable
git-repo fixtures under a pytest ``tempfile.TemporaryDirectory`` (never the
real repo, the real IDEV_STD_RELEASES_ROOT, or any real codex/shim state).
Fixture versions are plain SemVer strings unrelated to any real plugin
release, so they never collide with validate_project.py's registered version
surfaces.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
RELEASE_FLOW = SCRIPTS_DIR / "release_flow.py"
SYNTHETIC_TERMS = Path(__file__).resolve().parent / "fixtures" / "private-terms-synthetic.txt"
REAL_PLUGIN_ROOT = SCRIPTS_DIR.parent
REAL_REPO_ROOT = REAL_PLUGIN_ROOT.parents[1]

OLD_VERSION, NEW_VERSION = "1.2.3", "9.3.0"
OLD_STANDARDS, NEW_STANDARDS = "1.0.0", "9.1.0"
PLUGIN_NAME = "inhere-dev-standards"


def _write(path: Path, content: str, *, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if executable:
        path.chmod(0o755)


# --------------------------------------------------------------------- stubs

VALIDATE_PROJECT_STUB = """#!/usr/bin/env python3
import json, os, sys
if os.environ.get("RELEASE_FLOW_TEST_VALIDATOR") == "FAIL":
    print(json.dumps({"status": "FAIL", "findings": [{"code": "STUB_FORCED_FAIL"}]}))
    sys.exit(1)
print(json.dumps({"status": "PASS", "findings": []}))
"""

STANDARDS_STUB = """#!/usr/bin/env python3
import json, os, sys

def flag(rest, name, default=None):
    if name in rest:
        i = rest.index(name)
        if i + 1 < len(rest):
            return rest[i + 1]
    return default

argv = sys.argv[1:]
cmd, rest = (argv[0], argv[1:]) if argv else ("", [])
if cmd == "doctor":
    # Mirror the real Loader: --standards-root and --release are mutually exclusive.
    if flag(rest, "--standards-root") and flag(rest, "--release"):
        print(json.dumps({"code": "STANDARDS_SELECTION_CONFLICT", "message": "--standards-root and --release are mutually exclusive"}))
        sys.exit(2)
    status = os.environ.get("RELEASE_FLOW_TEST_STANDARDS_DOCTOR", "PASS")
    print(json.dumps({"status": status}))
    sys.exit(0 if status == "PASS" else 1)
elif cmd == "skill-shims":
    op = rest[0] if rest else ""
    adapter, release = flag(rest, "--adapter"), flag(rest, "--release")
    if op == "preview":
        print(json.dumps({"status": "PLAN", "actions": [{"action": "install", "adapter": adapter}]}))
    elif op == "install":
        print(json.dumps({"status": "INSTALLED", "adapter": adapter}))
    elif op == "verify":
        status = os.environ.get("RELEASE_FLOW_TEST_SHIM_VERIFY_STATUS", "VERIFIED")
        print(json.dumps({"status": status, "plugin_version": release}))
        sys.exit(0 if status == "VERIFIED" else 1)
    else:
        print(json.dumps({"status": "UNKNOWN_OP"})); sys.exit(1)
else:
    print(json.dumps({"status": "UNKNOWN_COMMAND", "argv": argv})); sys.exit(1)
"""

IDEV_STD_STUB = """#!/usr/bin/env python3
import hashlib, json, os, sys
from pathlib import Path

def flag(rest, name, default=None):
    if name in rest:
        i = rest.index(name)
        if i + 1 < len(rest):
            return rest[i + 1]
    return default

argv = sys.argv[1:]
cmd, rest = (argv[0], argv[1:]) if argv else ("", [])
workspace = Path(flag(rest, "--workspace", "."))
if cmd == "which":
    manifest = json.loads((workspace / "standards.json").read_text(encoding="utf-8"))
    print(json.dumps({"workspace_pin": manifest.get("standards_release")}))
elif cmd == "probe":
    print(json.dumps({"binding_status": os.environ.get("RELEASE_FLOW_TEST_IDEV_PROBE", "BOUND")}))
elif cmd == "load":
    rel = "tmp/idev-std-stub-payload.txt"
    payload = workspace / rel
    payload.parent.mkdir(parents=True, exist_ok=True)
    payload.write_text("stub payload for release_flow tests\\n", encoding="utf-8")
    digest = hashlib.sha256(payload.read_bytes()).hexdigest()
    if os.environ.get("RELEASE_FLOW_TEST_IDEV_LOAD_BAD_HASH"):
        digest = "0" * 64
    status = os.environ.get("RELEASE_FLOW_TEST_IDEV_LOAD_STATUS", "FULL")
    print(json.dumps({"status": status, "payload_path": rel, "payload_sha256": "sha256:" + digest}))
elif cmd == "workspaces":
    log = os.environ.get("RELEASE_FLOW_TEST_IDEV_WS_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(" ".join(rest) + "\\n")
    if os.environ.get("RELEASE_FLOW_TEST_IDEV_WS_FAIL"):
        print(json.dumps({"error": "IDEV_STD_WORKSPACES_INVALID", "message": "stub"})); sys.exit(3)
    print(json.dumps({"status": "ADDED"}))
elif cmd == "doctor":
    status = os.environ.get("RELEASE_FLOW_TEST_IDEV_DOCTOR", "PASS")
    print(json.dumps({"status": status}))
    sys.exit(0 if status == "PASS" else 1)
else:
    print(json.dumps({"status": "UNKNOWN_COMMAND"})); sys.exit(1)
"""

PROMOTION_STUB = """#!/usr/bin/env python3
import argparse, json, os, secrets, shutil, sys
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--source", required=True)
p.add_argument("--releases-root", required=True)
p.add_argument("--release", required=True)
p.add_argument("--revision", required=True)
p.add_argument("--staging-token")
p.add_argument("op", choices=["preview", "apply"])
args = p.parse_args()

mode = os.environ.get("PROMOTION_STUB_MODE", "OK")
token = secrets.token_hex(8) if args.op == "preview" and mode != "GATE_FAIL" else args.staging_token

log_path = os.environ.get("PROMOTION_STUB_LOG")
if log_path:
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"op": args.op, "source": args.source, "release": args.release,
                              "revision": args.revision, "staging_token": token}) + "\\n")

if args.op == "preview":
    if mode == "GATE_FAIL":
        print(json.dumps({"planned_result": "CREATED",
                           "source_identity": {"doctor": "FAIL", "clean": True,
                                                "detached": True, "self_contained": True}}))
    else:
        print(json.dumps({"planned_result": "CREATED", "staging_token": token,
                           "source_identity": {"doctor": "PASS", "clean": True,
                                                "detached": True, "self_contained": True}}))
else:
    target = Path(args.releases_root) / args.release
    shutil.copytree(args.source, target)
    print(json.dumps({"status": "APPLIED", "result": "CREATED",
                       "target_identity": {"revision": args.revision, "doctor": "PASS"}}))
"""

CODEX_STUB = """#!/usr/bin/env python3
import json, os, shutil, sys
from pathlib import Path

PLUGIN_NAME = "inhere-dev-standards"
state_path = Path(os.environ["CODEX_STUB_STATE"])
state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else \\
    {"marketplaces": {}, "plugin_version": None, "plugin_source": None}

def save():
    state_path.write_text(json.dumps(state), encoding="utf-8")

argv = sys.argv[1:]
log_path = os.environ.get("CODEX_STUB_LOG")
if log_path:
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(argv) + "\\n")

rc = 1
if argv[:2] == ["plugin", "marketplace"] and len(argv) > 2:
    sub = argv[2]
    if sub == "list":
        for name, root in state["marketplaces"].items():
            print(f"{name}  {root}")
        rc = 0
    elif sub == "add":
        root = argv[3]
        manifest = json.loads((Path(root) / ".agents" / "plugins" / "marketplace.json").read_text(encoding="utf-8"))
        state["marketplaces"][manifest["name"]] = root
        save(); rc = 0
    elif sub == "remove":
        state["marketplaces"].pop(argv[3], None)
        save(); rc = 0
elif argv[:1] == ["plugin"] and len(argv) > 1:
    sub = argv[1]
    if sub == "add":
        plugin_name, _, mp_name = argv[2].partition("@")
        root = state["marketplaces"].get(mp_name)
        if root:
            src = Path(root) / "plugins" / plugin_name
            cache_root = Path(os.environ["CODEX_STUB_CACHE_ROOT"])
            if cache_root.exists():
                shutil.rmtree(cache_root)
            shutil.copytree(src, cache_root)
            if os.environ.get("CODEX_STUB_MISMATCH_CACHE"):
                (cache_root / "STALE_MARKER.txt").write_text("stale\\n", encoding="utf-8")
            catalog = json.loads((src / "standards-catalog.json").read_text(encoding="utf-8"))
            state["plugin_version"], state["plugin_source"] = catalog["plugin_version"], mp_name
            save()
            print(f"Installed plugin root: {cache_root}")
            rc = 0
        else:
            print("marketplace not found", file=sys.stderr)
    elif sub == "remove":
        rc = 0
    elif sub == "list":
        if state.get("plugin_version"):
            mp_name = state["plugin_source"]
            print(f"Marketplace `{mp_name}`")
            print(f"{PLUGIN_NAME}@{mp_name}  installed, enabled  {state['plugin_version']}  {mp_name}")
        rc = 0
sys.exit(rc)
"""


BLOCK_BEGIN = "<!-- BEGIN INHERE DEV STANDARDS v:1 -->"
BLOCK_END = "<!-- END INHERE DEV STANDARDS -->"


def _block(body: str) -> str:
    return f"{BLOCK_BEGIN}\n## Central Development Standards\n\n{body}\n{BLOCK_END}"


def _registry(plugin_version: str, standards_version: str) -> dict:
    esc = re.escape
    surfaces = [
        {"surface_id": "readme-plugin-table", "path": "README.md",
         "locator": r"regex:^\| Plugin \| `(?P<version>%s)` \|$" % esc(plugin_version),
         "scanner": r"regex:^\| Plugin \| `(?P<version>%s)` \|$" % esc(plugin_version),
         "current_value": plugin_version, "target_value": plugin_version},
        {"surface_id": "claude-manifest-version",
         "path": "plugins/%s/.claude-plugin/plugin.json" % PLUGIN_NAME,
         "locator": "/version", "scanner": "/version",
         "current_value": plugin_version, "target_value": plugin_version},
        {"surface_id": "codex-manifest-version",
         "path": "plugins/%s/.codex-plugin/plugin.json" % PLUGIN_NAME,
         "locator": "/version", "scanner": "/version",
         "current_value": plugin_version, "target_value": plugin_version},
        {"surface_id": "catalog-plugin-version",
         "path": "plugins/%s/standards-catalog.json" % PLUGIN_NAME,
         "locator": "/plugin_version", "scanner": "/plugin_version",
         "current_value": plugin_version, "target_value": plugin_version},
        {"surface_id": "catalog-standards-version",
         "path": "plugins/%s/standards-catalog.json" % PLUGIN_NAME,
         "locator": "/standards_version", "scanner": "/standards_version",
         "current_value": standards_version, "target_value": standards_version},
        {"surface_id": "docs-plugin-context", "path": "docs/release-context.md",
         "locator": r"regex:^Plugin `(?P<version>%s)` / Standards `%s`$" % (esc(plugin_version), esc(standards_version)),
         "scanner": r"regex:^Plugin `(?P<version>%s)` / Standards `%s`$" % (esc(plugin_version), esc(standards_version)),
         "current_value": plugin_version, "target_value": plugin_version},
        # This surface's value never moves on its own (standards is untouched
        # unless --standards-version is given); its locator embeds the plugin
        # version only as literal context. This is the "broke a manual
        # release" case: the context must still be kept in sync via the
        # blanket regex/scanner rewrite in plan_surface_bump, or the locator
        # silently stops matching after a plugin-only bump.
        {"surface_id": "docs-standards-context", "path": "docs/release-context.md",
         "locator": r"regex:^Plugin `(?:%s)` / Standards `(?P<version>%s)`$" % (esc(plugin_version), esc(standards_version)),
         "scanner": r"regex:^Plugin `(?:%s)` / Standards `(?P<version>%s)`$" % (esc(plugin_version), esc(standards_version)),
         "current_value": standards_version, "target_value": standards_version},
    ]
    return {"artifact_type": "version_surface_registry", "surfaces": surfaces}


class ReleaseFlowTests(unittest.TestCase):
    """Black-box subprocess tests against disposable fixture repos."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._stub_tmp = tempfile.TemporaryDirectory()
        cls.stub_root = Path(cls._stub_tmp.name)
        cls.promotion_stub = cls.stub_root / "promotion_stub.py"
        cls.codex_stub = cls.stub_root / "codex_stub.py"
        cls.idev_stub = cls.stub_root / "idev_stub.py"
        _write(cls.promotion_stub, PROMOTION_STUB)
        _write(cls.codex_stub, CODEX_STUB, executable=True)
        _write(cls.idev_stub, IDEV_STD_STUB, executable=True)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._stub_tmp.cleanup()

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # ------------------------------------------------------------- helpers

    def _git(self, repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", check=check)

    def _run_cli(self, stage: str, *args: str, env: dict | None = None):
        full_env = dict(os.environ)
        full_env.pop("IDEV_STD_RELEASES_ROOT", None)
        full_env["IDEV_STD_PRIVATE_TERMS"] = str(SYNTHETIC_TERMS)
        if env:
            full_env.update(env)
        proc = subprocess.run([sys.executable, str(RELEASE_FLOW), stage, *args, "--json"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              env=full_env, check=False)
        self.assertTrue(proc.stdout.strip(), proc.stderr)
        return proc, json.loads(proc.stdout.strip().splitlines()[-1])

    def _build_repo(self, plugin_version: str = OLD_VERSION, standards_version: str = OLD_STANDARDS,
                    *, entries: dict[str, str] | None = None):
        repo = self.root / "repo"
        plugin_root = repo / "plugins" / PLUGIN_NAME
        _write(repo / ".gitignore", "tmp/\n")
        _write(repo / "standards.json", json.dumps(
            {"standards_release": plugin_version, "standards_revision": "0" * 40}) + "\n")
        _write(repo / "README.md", "# Fixture\n\n| Plugin | `%s` |\n" % plugin_version)
        _write(repo / "docs" / "release-context.md",
               "Plugin `%s` / Standards `%s`\n" % (plugin_version, standards_version))
        _write(repo / ".agents" / "plugins" / "marketplace.json", json.dumps({"name": "personal"}) + "\n")
        _write(plugin_root / ".claude-plugin" / "plugin.json",
               json.dumps({"name": PLUGIN_NAME, "version": plugin_version}) + "\n")
        _write(plugin_root / ".codex-plugin" / "plugin.json",
               json.dumps({"name": PLUGIN_NAME, "version": plugin_version}) + "\n")
        catalog: dict[str, Any] = {"plugin_version": plugin_version, "standards_version": standards_version}
        if entries is not None:
            # Opt-in: declare both adapters and their bootstrap templates, and
            # seed the workspace (this repo) with the given entry files.
            catalog["agent_adapters"] = {
                "universal": {"managed_entry": "AGENTS.md", "bootstrap_template": "templates/AGENTS.bootstrap.md"},
                "claude": {"managed_entry": "CLAUDE.md", "bootstrap_template": "templates/CLAUDE.bootstrap.md"},
            }
            for name in ("AGENTS", "CLAUDE"):
                _write(plugin_root / "templates" / f"{name}.bootstrap.md", _block(f"{name} contract, current") + "\n")
            for entry, text in entries.items():
                _write(repo / entry, text)
        _write(plugin_root / "standards-catalog.json", json.dumps(catalog) + "\n")
        _write(plugin_root / "scripts" / "validate_project.py", VALIDATE_PROJECT_STUB)
        _write(plugin_root / "skills" / "inhere-load-standards" / "scripts" / "standards.py", STANDARDS_STUB)
        _write(plugin_root / "skills" / "inhere-doc-workflow" / "references" / "version-surfaces-v2.json",
               json.dumps(_registry(plugin_version, standards_version)) + "\n")
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
        self._git(repo, "config", "user.email", "fixture@example.invalid")
        self._git(repo, "config", "user.name", "Fixture")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-q", "-m", "init")
        return repo, plugin_root

    def _prepare_and_tag(self, repo: Path, plugin_root: Path, version: str = NEW_VERSION) -> str:
        self._run_cli("prepare", "--version", version, "--repo-root", str(repo),
                      "--plugin-root", str(plugin_root), "--apply", "--no-focused-tests", "--commit")
        proc, payload = self._run_cli("tag", "--version", version, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--apply")
        self.assertEqual(0, proc.returncode, proc.stderr)
        return payload["tag_commit"]

    def _publish_pipeline(self, version: str = NEW_VERSION, *, entries: dict[str, str] | None = None):
        repo, plugin_root = self._build_repo(entries=entries)
        commit = self._prepare_and_tag(repo, plugin_root, version=version)
        releases_root = self.root / "releases"
        releases_root.mkdir()
        log = self.root / "promotion.log"
        proc, payload = self._run_cli("publish", "--version", version, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root),
                                      "--promotion-script", str(self.promotion_stub), "--apply",
                                      env={"PROMOTION_STUB_LOG": str(log)})
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("APPLIED", payload["status"])
        return repo, plugin_root, releases_root, commit

    def _adopt_self(self, repo: Path, plugin_root: Path, releases_root: Path, version: str, *, commit: bool = False):
        extra = ("--commit",) if commit else ()
        proc, payload = self._run_cli("adopt", "--version", version, "--workspace", str(repo),
                                      "--repo-root", str(repo), "--plugin-root", str(plugin_root),
                                      "--releases-root", str(releases_root), "--apply",
                                      "--idevstd-bin", str(self.idev_stub), *extra)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("APPLIED", payload["status"])
        return payload

    # -------------------------------------------------------------- prepare

    def test_private_terms_block_prepare_and_tag(self) -> None:
        cases = {
            "file": lambda repo: (_write(repo / "notes.md", "acme-internal-corp\n"),
                                  self._git(repo, "add", "-A"), self._git(repo, "commit", "-q", "-m", "notes")),
            "commit message": lambda repo: self._git(repo, "commit", "-q", "--allow-empty", "-m", "see zz-1234"),
            "tag message": lambda repo: self._git(repo, "tag", "-a", "v0.0.1", "-m", "acme-internal-corp"),
        }
        for label, mutate in cases.items():
            with self.subTest(case=label):
                shutil.rmtree(self.root / "repo", ignore_errors=True)
                repo, plugin_root = self._build_repo()
                mutate(repo)
                proc, payload = self._run_cli("prepare", "--version", NEW_VERSION, "--repo-root", str(repo),
                                              "--plugin-root", str(plugin_root))
                self.assertEqual(3, proc.returncode, payload)
                self.assertEqual("RELEASE_PRIVATE_TERMS_FOUND", payload["status"])

    def test_private_terms_scan_runs_before_tagging(self) -> None:
        repo, plugin_root = self._build_repo()
        self._run_cli("prepare", "--version", NEW_VERSION, "--repo-root", str(repo),
                      "--plugin-root", str(plugin_root), "--apply", "--no-focused-tests", "--commit")
        self._git(repo, "commit", "-q", "--allow-empty", "-m", "acme-internal-corp")
        proc, payload = self._run_cli("tag", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--apply")
        self.assertEqual(3, proc.returncode, payload)
        self.assertEqual("RELEASE_PRIVATE_TERMS_FOUND", payload["status"])
        self.assertEqual("", self._git(repo, "tag", "-l", f"v{NEW_VERSION}").stdout.strip())

    def test_missing_private_term_list_blocks_prepare(self) -> None:
        repo, plugin_root = self._build_repo()
        proc, payload = self._run_cli("prepare", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root),
                                      env={"IDEV_STD_PRIVATE_TERMS": str(self.root / "missing.txt")})
        self.assertEqual(3, proc.returncode, payload)
        self.assertEqual("RELEASE_PRIVATE_TERMS_MISSING", payload["status"])

    def test_dirty_tree_blocks_prepare_and_tag(self) -> None:
        repo, plugin_root = self._build_repo()
        (repo / "untracked.txt").write_text("dirty\n", encoding="utf-8")
        for stage in ("prepare", "tag"):
            proc, payload = self._run_cli(stage, "--version", NEW_VERSION, "--repo-root", str(repo),
                                          "--plugin-root", str(plugin_root))
            self.assertEqual(3, proc.returncode)
            self.assertEqual("RELEASE_TREE_DIRTY", payload["status"])

    def test_gofer_tracker_local_state_is_tolerated(self) -> None:
        repo, plugin_root = self._build_repo()
        _write(repo / ".gofer" / "tracker" / ".local" / "state.db", "x\n")
        _write(repo / ".gofer" / "tracker" / ".local" / "sub" / "cache.json", "{}\n")
        proc, payload = self._run_cli("prepare", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--no-focused-tests")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("DRY_RUN", payload["status"])
        # other tracker files (the shared issue data) still count as dirty
        _write(repo / ".gofer" / "tracker" / "issues.jsonl", "{}\n")
        proc, payload = self._run_cli("prepare", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--no-focused-tests")
        self.assertEqual("RELEASE_TREE_DIRTY", payload["status"])
        self.assertEqual([".gofer/tracker/issues.jsonl"], payload["details"]["dirty"])

    def test_prepare_dry_run_then_apply_rewrites_context_regex(self) -> None:
        repo, plugin_root = self._build_repo()
        registry_path = plugin_root / "skills" / "inhere-doc-workflow" / "references" / "version-surfaces-v2.json"
        docs_path = repo / "docs" / "release-context.md"
        before_registry, before_docs = registry_path.read_text(encoding="utf-8"), docs_path.read_text(encoding="utf-8")

        proc, payload = self._run_cli("prepare", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--no-focused-tests")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("DRY_RUN", payload["status"])
        self.assertTrue(payload["changes"])
        self.assertEqual(before_registry, registry_path.read_text(encoding="utf-8"))
        self.assertEqual(before_docs, docs_path.read_text(encoding="utf-8"))

        proc, payload = self._run_cli("prepare", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--apply", "--no-focused-tests")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("APPLIED", payload["status"])
        self.assertEqual("PASS", payload["validate_project"])

        self.assertEqual("Plugin `%s` / Standards `%s`\n" % (NEW_VERSION, OLD_STANDARDS),
                         docs_path.read_text(encoding="utf-8"))
        self.assertIn("`%s`" % NEW_VERSION, (repo / "README.md").read_text(encoding="utf-8"))
        claude = json.loads((plugin_root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(NEW_VERSION, claude["version"])

        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        by_id = {s["surface_id"]: s for s in registry["surfaces"]}
        self.assertEqual(NEW_VERSION, by_id["docs-plugin-context"]["target_value"])
        self.assertIn(re.escape(NEW_VERSION), by_id["docs-standards-context"]["locator"])
        self.assertEqual(OLD_STANDARDS, by_id["docs-standards-context"]["target_value"])

    def test_prepare_leaves_template_versions_equal_to_the_release(self) -> None:
        repo, plugin_root = self._build_repo()
        template = plugin_root / "skills" / "inhere-doc-workflow" / "assets" / "templates" / "design.md"
        header = "<!-- template_id: design; template_version: %s -->\n" % OLD_VERSION
        _write(template, header)
        registry_path = plugin_root / "skills" / "inhere-doc-workflow" / "references" / "version-surfaces-v2.json"
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        pattern = r"regex:^<!-- template_id: design; template_version: (?P<version>%s) -->$" % re.escape(OLD_VERSION)
        registry["surfaces"].append({
            "surface_id": "doc-design-header", "kind": "template-header",
            "path": template.relative_to(repo).as_posix(), "locator": pattern, "scanner": pattern,
            "current_value": OLD_VERSION, "target_value": OLD_VERSION})
        registry_path.write_text(json.dumps(registry) + "\n", encoding="utf-8")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-q", "-m", "template")

        proc, payload = self._run_cli("prepare", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--apply", "--no-focused-tests")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertNotIn("doc-design-header", {change["surface_id"] for change in payload["changes"]})
        self.assertEqual(header, template.read_text(encoding="utf-8"))
        by_id = {s["surface_id"]: s for s in json.loads(registry_path.read_text(encoding="utf-8"))["surfaces"]}
        self.assertEqual(OLD_VERSION, by_id["doc-design-header"]["target_value"])
        self.assertEqual(pattern, by_id["doc-design-header"]["locator"])

    def test_prepare_apply_validator_fail(self) -> None:
        repo, plugin_root = self._build_repo()
        proc, payload = self._run_cli("prepare", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--apply", "--no-focused-tests",
                                      env={"RELEASE_FLOW_TEST_VALIDATOR": "FAIL"})
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_VALIDATOR_FAILED", payload["status"])

    def test_prepare_with_standards_version_bumps_both(self) -> None:
        repo, plugin_root = self._build_repo()
        proc, payload = self._run_cli("prepare", "--version", NEW_VERSION, "--standards-version", NEW_STANDARDS,
                                      "--repo-root", str(repo), "--plugin-root", str(plugin_root),
                                      "--apply", "--no-focused-tests")
        self.assertEqual(0, proc.returncode, proc.stderr)
        catalog = json.loads((plugin_root / "standards-catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(NEW_VERSION, catalog["plugin_version"])
        self.assertEqual(NEW_STANDARDS, catalog["standards_version"])
        self.assertEqual("Plugin `%s` / Standards `%s`\n" % (NEW_VERSION, NEW_STANDARDS),
                         (repo / "docs" / "release-context.md").read_text(encoding="utf-8"))

    def test_prepare_commit_creates_commit(self) -> None:
        repo, plugin_root = self._build_repo()
        before_head = self._git(repo, "rev-parse", "HEAD").stdout.strip()
        proc, payload = self._run_cli("prepare", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--apply", "--no-focused-tests", "--commit")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertNotEqual(before_head, self._git(repo, "rev-parse", "HEAD").stdout.strip())
        self.assertEqual("release: prepare plugin %s" % NEW_VERSION,
                         self._git(repo, "log", "-1", "--pretty=%s").stdout.strip())
        self.assertEqual("", self._git(repo, "status", "--porcelain").stdout.strip())

    # ------------------------------------------------------------------ tag

    def test_tag_lifecycle(self) -> None:
        repo, plugin_root = self._build_repo()
        proc, payload = self._run_cli("tag", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root))
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_VERSION_SURFACE_MISMATCH", payload["status"])

        self._run_cli("prepare", "--version", NEW_VERSION, "--repo-root", str(repo), "--plugin-root", str(plugin_root),
                      "--apply", "--no-focused-tests", "--commit")

        proc, payload = self._run_cli("tag", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root))
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("DRY_RUN", payload["status"])
        self.assertEqual("", self._git(repo, "tag", "-l", "v" + NEW_VERSION).stdout.strip())

        proc, payload = self._run_cli("tag", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--apply")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("APPLIED", payload["status"])
        self.assertEqual("tag", self._git(repo, "cat-file", "-t", "v" + NEW_VERSION).stdout.strip())
        self.assertIn("Release v%s" % NEW_VERSION,
                     self._git(repo, "tag", "-l", "-n1", "v" + NEW_VERSION).stdout.strip())

        proc, payload = self._run_cli("tag", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--apply")
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_TAG_EXISTS", payload["status"])

    # -------------------------------------------------------------- publish

    def test_publish_no_tag(self) -> None:
        repo, plugin_root = self._build_repo()
        releases_root = self.root / "releases"
        releases_root.mkdir()
        proc, payload = self._run_cli("publish", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root))
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_TAG_TARGET_MISMATCH", payload["status"])

    def test_publish_runtime_exists(self) -> None:
        repo, plugin_root = self._build_repo()
        self._prepare_and_tag(repo, plugin_root)
        releases_root = self.root / "releases"
        (releases_root / NEW_VERSION).mkdir(parents=True)
        proc, payload = self._run_cli("publish", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root))
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_RUNTIME_EXISTS", payload["status"])

    def test_publish_promotion_gate_failure(self) -> None:
        repo, plugin_root = self._build_repo()
        self._prepare_and_tag(repo, plugin_root)
        releases_root = self.root / "releases"
        releases_root.mkdir()
        proc, payload = self._run_cli("publish", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root),
                                      "--promotion-script", str(self.promotion_stub),
                                      env={"PROMOTION_STUB_MODE": "GATE_FAIL"})
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_PROMOTION_GATE_FAILED", payload["status"])
        self.assertFalse((releases_root / NEW_VERSION).exists())

    def test_publish_dry_run_then_apply(self) -> None:
        repo, plugin_root = self._build_repo()
        commit = self._prepare_and_tag(repo, plugin_root)
        releases_root = self.root / "releases"
        releases_root.mkdir()
        log = self.root / "promotion.log"
        common = dict(env={"PROMOTION_STUB_LOG": str(log)})

        proc, payload = self._run_cli("publish", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root),
                                      "--promotion-script", str(self.promotion_stub), **common)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("DRY_RUN", payload["status"])
        self.assertFalse((releases_root / NEW_VERSION).exists())
        self.assertTrue((repo / "tmp" / ("release-clone-%s" % NEW_VERSION)).is_dir())
        calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(["preview"], [c["op"] for c in calls])

        proc, payload = self._run_cli("publish", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root),
                                      "--promotion-script", str(self.promotion_stub), "--apply", **common)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("APPLIED", payload["status"])
        self.assertTrue(payload.get("clone_reused"))
        self.assertEqual("PASS", payload["doctor"])
        self.assertTrue((releases_root / NEW_VERSION).is_dir())
        calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(["preview", "preview", "apply"], [c["op"] for c in calls])
        self.assertEqual(calls[1]["staging_token"], calls[2]["staging_token"])
        self.assertEqual(commit, self._git(releases_root / NEW_VERSION, "rev-parse", "HEAD").stdout.strip())

    # --------------------------------------------------------- refresh-cache

    def test_refresh_cache_pin_mismatch(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline()
        proc, payload = self._run_cli("refresh-cache", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root))
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_PIN_MISMATCH", payload["status"])

    def test_refresh_cache_codex_happy_path(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline()
        self._adopt_self(repo, plugin_root, releases_root, NEW_VERSION)
        env = {"CODEX_STUB_STATE": str(self.root / "codex-state.json"),
              "CODEX_STUB_LOG": str(self.root / "codex-log.jsonl"),
              "CODEX_STUB_CACHE_ROOT": str(self.root / "codex-cache")}
        proc, payload = self._run_cli("refresh-cache", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root),
                                      "--apply", "--codex", "--codex-bin", str(self.codex_stub),
                                      "--shims", "claude,universal", env=env)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("APPLIED", payload["status"])
        calls = [json.loads(line) for line in Path(env["CODEX_STUB_LOG"]).read_text(encoding="utf-8").splitlines()]
        self.assertEqual([
            ["plugin", "marketplace", "list"],
            ["plugin", "marketplace", "remove", "personal"],
            ["plugin", "marketplace", "add", str(releases_root / NEW_VERSION)],
            ["plugin", "add", "%s@personal" % PLUGIN_NAME],
            ["plugin", "list"],
        ], calls)
        self.assertEqual(NEW_VERSION, payload["codex"]["installed"]["version"])
        self.assertGreater(payload["codex"]["cache_files"], 0)
        self.assertEqual("VERIFIED", payload["shims"]["claude"]["verify"])
        self.assertEqual("VERIFIED", payload["shims"]["universal"]["verify"])

    def test_refresh_cache_cache_mismatch(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline()
        self._adopt_self(repo, plugin_root, releases_root, NEW_VERSION)
        env = {"CODEX_STUB_STATE": str(self.root / "codex-state.json"),
              "CODEX_STUB_CACHE_ROOT": str(self.root / "codex-cache"), "CODEX_STUB_MISMATCH_CACHE": "1"}
        proc, payload = self._run_cli("refresh-cache", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root),
                                      "--apply", "--codex", "--codex-bin", str(self.codex_stub), env=env)
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_CACHE_MISMATCH", payload["status"])

    def test_refresh_cache_shim_not_verified(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline()
        self._adopt_self(repo, plugin_root, releases_root, NEW_VERSION)
        proc, payload = self._run_cli("refresh-cache", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root),
                                      "--apply", "--shims", "claude",
                                      env={"RELEASE_FLOW_TEST_SHIM_VERIFY_STATUS": "STALE"})
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_SHIM_NOT_VERIFIED", payload["status"])

    # --------------------------------------------------------------- adopt

    def test_adopt_dry_run(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline()
        before = (repo / "standards.json").read_text(encoding="utf-8")
        proc, payload = self._run_cli("adopt", "--version", NEW_VERSION, "--workspace", str(repo),
                                      "--repo-root", str(repo), "--plugin-root", str(plugin_root),
                                      "--releases-root", str(releases_root))
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("DRY_RUN", payload["status"])
        self.assertEqual(before, (repo / "standards.json").read_text(encoding="utf-8"))

    def test_adopt_apply_happy_path(self) -> None:
        repo, plugin_root, releases_root, commit = self._publish_pipeline()
        payload = self._adopt_self(repo, plugin_root, releases_root, NEW_VERSION)
        self.assertEqual("VERIFIED", payload["checks"]["payload_hash"])
        self.assertEqual("BOUND", payload["checks"]["probe"])
        self.assertIn(payload["checks"]["load"], ("FULL", "REUSED"))
        self.assertEqual("PASS", payload["checks"]["doctor"])
        manifest = json.loads((repo / "standards.json").read_text(encoding="utf-8"))
        self.assertEqual(NEW_VERSION, manifest["standards_release"])
        self.assertEqual(commit, manifest["standards_revision"])

    def test_adopt_load_hash_mismatch(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline()
        proc, payload = self._run_cli("adopt", "--version", NEW_VERSION, "--workspace", str(repo),
                                      "--repo-root", str(repo), "--plugin-root", str(plugin_root),
                                      "--releases-root", str(releases_root), "--apply",
                                      "--idevstd-bin", str(self.idev_stub),
                                      env={"RELEASE_FLOW_TEST_IDEV_LOAD_BAD_HASH": "1"})
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_ADOPTION_VERIFY_FAILED", payload["status"])

    def test_adopt_registers_the_workspace(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline()
        log = self.root / "ws.log"
        proc, payload = self._run_cli("adopt", "--version", NEW_VERSION, "--workspace", str(repo),
                                      "--repo-root", str(repo), "--plugin-root", str(plugin_root),
                                      "--releases-root", str(releases_root), "--apply",
                                      "--idevstd-bin", str(self.idev_stub),
                                      env={"RELEASE_FLOW_TEST_IDEV_WS_LOG": str(log)})
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("APPLIED", payload["status"])
        self.assertTrue(payload["registered"])
        self.assertEqual("add %s" % repo.resolve(), log.read_text(encoding="utf-8").strip())

    def test_adopt_registration_failure_only_reports(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline()
        proc, payload = self._run_cli("adopt", "--version", NEW_VERSION, "--workspace", str(repo),
                                      "--repo-root", str(repo), "--plugin-root", str(plugin_root),
                                      "--releases-root", str(releases_root), "--apply",
                                      "--idevstd-bin", str(self.idev_stub),
                                      env={"RELEASE_FLOW_TEST_IDEV_WS_FAIL": "1"})
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("APPLIED", payload["status"])
        self.assertFalse(payload["registered"])
        self.assertIn("exited 3", payload["registered_reason"])

    def test_adopt_without_idevstd_reports_not_registered(self) -> None:
        import importlib.util
        from types import SimpleNamespace
        from unittest import mock
        spec = importlib.util.spec_from_file_location("release_flow_under_test", RELEASE_FLOW)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with mock.patch.object(module.shutil, "which", return_value=None):
            registered, reason = module._register_workspace(SimpleNamespace(idev_std_bin=None), self.root)
        self.assertFalse(registered)
        self.assertIn("not found", reason)

    def test_adopt_commit_creates_pin_commit(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline()
        before_head = self._git(repo, "rev-parse", "HEAD").stdout.strip()
        proc, payload = self._run_cli("adopt", "--version", NEW_VERSION, "--workspace", str(repo),
                                      "--repo-root", str(repo), "--plugin-root", str(plugin_root),
                                      "--releases-root", str(releases_root), "--apply", "--commit",
                                      "--idevstd-bin", str(self.idev_stub))
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertNotEqual(before_head, self._git(repo, "rev-parse", "HEAD").stdout.strip())
        self.assertEqual("release: pin standards workspace to %s" % NEW_VERSION,
                         self._git(repo, "log", "-1", "--pretty=%s").stdout.strip())
        self.assertEqual("", self._git(repo, "status", "--porcelain").stdout.strip())

    # ------------------------------------------------------ rule pack pin

    PACK_RELEASE = "3.4.5"

    def _publish_pack(self, releases_root: Path, *, move_head: bool = False) -> str:
        pack = releases_root / "packs" / "acme" / self.PACK_RELEASE
        _write(pack / "rule-pack.json", json.dumps({"name": "acme", "version": self.PACK_RELEASE, "modules": {
            "acme-service": {"path": "references/rules-acme-service.md", "rule_namespace": "SR",
                             "load_for": ["unknown", "design"]}}, "profiles": {}}) + "\n")
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=pack, check=True)
        self._git(pack, "config", "user.email", "fixture@example.invalid")
        self._git(pack, "config", "user.name", "Fixture")
        self._git(pack, "add", "-A")
        self._git(pack, "commit", "-q", "-m", "pack")
        self._git(pack, "tag", "-a", f"v{self.PACK_RELEASE}", "-m", "pack release")
        if move_head:
            self._git(pack, "commit", "-q", "--allow-empty", "-m", "after tag")
        return self._git(pack, "rev-parse", f"v{self.PACK_RELEASE}^{{commit}}").stdout.strip()

    def test_adopt_writes_rule_pack_and_profiles(self) -> None:
        repo, plugin_root, releases_root, commit = self._publish_pipeline()
        revision = self._publish_pack(releases_root)
        proc, payload = self._adopt(repo, plugin_root, releases_root, "--apply",
                                    "--rule-pack", f"acme@{self.PACK_RELEASE}", "--profiles", "go-tools,acme:service")
        self.assertEqual(0, proc.returncode, payload)
        manifest = json.loads((repo / "standards.json").read_text(encoding="utf-8"))
        self.assertEqual({"name": "acme", "release": self.PACK_RELEASE, "revision": revision}, manifest["rule_pack"])
        self.assertEqual(["go-tools", "acme:service"], manifest["profiles"])
        self.assertEqual(commit, manifest["standards_revision"])
        self.assertTrue(payload["reformatted"])
        self.assertEqual({"task": "design", "status": "FULL"}, payload["checks"]["pack_load"])
        self.assertTrue((repo / "standards.json").read_text(encoding="utf-8").startswith('{\n  "'))

    def test_adopt_rejects_pack_head_off_its_tag(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline()
        self._publish_pack(releases_root, move_head=True)
        before = (repo / "standards.json").read_bytes()
        proc, payload = self._adopt(repo, plugin_root, releases_root, "--apply", "--rule-pack", f"acme@{self.PACK_RELEASE}")
        self.assertEqual(3, proc.returncode, payload)
        self.assertEqual("RELEASE_PIN_MISMATCH", payload["status"])
        self.assertEqual(before, (repo / "standards.json").read_bytes())
        proc, payload = self._adopt(repo, plugin_root, releases_root, "--rule-pack", "acme")
        self.assertEqual("RELEASE_INPUT_INVALID", payload["status"])

    def test_adopt_without_pack_arguments_keeps_manifest_formatting(self) -> None:
        repo, plugin_root, releases_root, commit = self._publish_pipeline()
        original = (repo / "standards.json").read_text(encoding="utf-8")
        proc, payload = self._adopt(repo, plugin_root, releases_root, "--apply")
        self.assertEqual(0, proc.returncode, payload)
        self.assertNotIn("reformatted", payload)
        expected = re.sub(r'("standards_release"\s*:\s*)"[^"]*"', lambda m: m.group(1) + f'"{NEW_VERSION}"', original)
        expected = re.sub(r'("standards_revision"\s*:\s*)"[^"]*"', lambda m: m.group(1) + f'"{commit}"', expected)
        self.assertEqual(expected, (repo / "standards.json").read_text(encoding="utf-8"))

    def test_adopt_commit_with_rule_pack(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline()
        self._publish_pack(releases_root)
        _write(repo / "notes.txt", "untracked scratch\n")
        proc, payload = self._adopt(repo, plugin_root, releases_root, "--apply", "--commit",
                                    "--rule-pack", f"acme@{self.PACK_RELEASE}")
        self.assertEqual(0, proc.returncode, payload)
        self.assertEqual("release: pin standards workspace to %s" % NEW_VERSION,
                         self._git(repo, "log", "-1", "--pretty=%s").stdout.strip())
        self.assertEqual("?? notes.txt", self._git(repo, "status", "--porcelain").stdout.strip())
        proc, payload = self._adopt(repo, plugin_root, releases_root, "--apply", "--commit",
                                    "--rule-pack", f"acme@{self.PACK_RELEASE}")
        self.assertEqual(0, proc.returncode, payload)
        self.assertEqual("ALREADY_PINNED", payload["status"])

    # ------------------------------------------------------ managed blocks

    STALE_AGENTS = "# Project rules\n\nkeep me above\n\n" + _block("AGENTS contract, stale") + "\n\nkeep me below\n"
    NO_BLOCK_CLAUDE = "# Claude notes\n\nno managed block here\n"

    def _adopt(self, repo: Path, plugin_root: Path, releases_root: Path, *extra: str, env: dict | None = None):
        return self._run_cli("adopt", "--version", NEW_VERSION, "--workspace", str(repo),
                             "--repo-root", str(repo), "--plugin-root", str(plugin_root),
                             "--releases-root", str(releases_root),
                             "--idevstd-bin", str(self.idev_stub), *extra, env=env)

    def test_adopt_rerenders_existing_blocks_and_nothing_else(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline(entries={"AGENTS.md": self.STALE_AGENTS})
        payload = self._adopt_self(repo, plugin_root, releases_root, NEW_VERSION)
        # CLAUDE.md does not exist: adopt does not create entry files, init does.
        self.assertEqual({"AGENTS.md": "UPDATE", "CLAUDE.md": "SKIPPED_ABSENT"}, payload["managed_blocks"])
        self.assertFalse((repo / "CLAUDE.md").exists())
        self.assertEqual(
            "# Project rules\n\nkeep me above\n\n" + _block("AGENTS contract, current") + "\n\nkeep me below\n",
            (repo / "AGENTS.md").read_text(encoding="utf-8"),
        )
        self.assertEqual([], [p.name for p in repo.iterdir() if ".adopt-" in p.name])

    def test_adopt_leaves_entry_files_without_markers_alone(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline(
            entries={"AGENTS.md": self.STALE_AGENTS, "CLAUDE.md": self.NO_BLOCK_CLAUDE})
        payload = self._adopt_self(repo, plugin_root, releases_root, NEW_VERSION)
        self.assertEqual("SKIPPED_NO_BLOCK", payload["managed_blocks"]["CLAUDE.md"])
        self.assertEqual(self.NO_BLOCK_CLAUDE, (repo / "CLAUDE.md").read_text(encoding="utf-8"))

    def test_adopt_dry_run_reports_block_updates_without_writing(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline(entries={"AGENTS.md": self.STALE_AGENTS})
        proc, payload = self._adopt(repo, plugin_root, releases_root)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("DRY_RUN", payload["status"])
        self.assertEqual("UPDATE", payload["managed_blocks"]["AGENTS.md"])
        self.assertEqual(self.STALE_AGENTS, (repo / "AGENTS.md").read_text(encoding="utf-8"))

    def test_adopt_refreshes_stale_blocks_even_when_already_pinned(self) -> None:
        # The case this change exists for: workspaces adopted before adopt knew
        # about managed blocks carry the right pin and a stale contract.
        repo, plugin_root, releases_root, _commit = self._publish_pipeline(entries={"AGENTS.md": self.STALE_AGENTS})
        self._adopt_self(repo, plugin_root, releases_root, NEW_VERSION)
        (repo / "AGENTS.md").write_text(self.STALE_AGENTS, encoding="utf-8")
        proc, payload = self._adopt(repo, plugin_root, releases_root, "--apply")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("APPLIED", payload["status"])
        self.assertIn("AGENTS contract, current", (repo / "AGENTS.md").read_text(encoding="utf-8"))
        proc, payload = self._adopt(repo, plugin_root, releases_root, "--apply")
        self.assertEqual(("ALREADY_PINNED", "UNCHANGED"), (payload["status"], payload["managed_blocks"]["AGENTS.md"]))

    def test_adopt_rejects_repeated_markers_before_writing_anything(self) -> None:
        broken = self.STALE_AGENTS + "\n" + _block("second copy") + "\n"
        repo, plugin_root, releases_root, _commit = self._publish_pipeline(entries={"AGENTS.md": broken})
        manifest_before = (repo / "standards.json").read_bytes()
        proc, payload = self._adopt(repo, plugin_root, releases_root, "--apply")
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_MANAGED_BLOCK_INVALID", payload["status"])
        self.assertEqual(manifest_before, (repo / "standards.json").read_bytes())
        self.assertEqual(broken, (repo / "AGENTS.md").read_text(encoding="utf-8"))

    def test_adopt_commit_refuses_an_entry_file_with_someone_elses_edits(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline(entries={"AGENTS.md": self.STALE_AGENTS})
        edited = self.STALE_AGENTS.replace("keep me below", "a teammate's unsaved edit")
        (repo / "AGENTS.md").write_text(edited, encoding="utf-8")
        manifest_before = (repo / "standards.json").read_bytes()
        proc, payload = self._adopt(repo, plugin_root, releases_root, "--apply", "--commit")
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_TREE_DIRTY", payload["status"])
        self.assertEqual(["AGENTS.md"], payload["details"]["dirty"])
        self.assertEqual(manifest_before, (repo / "standards.json").read_bytes())
        self.assertEqual(edited, (repo / "AGENTS.md").read_text(encoding="utf-8"))

    def test_adopt_commit_includes_the_rerendered_blocks(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline(entries={"AGENTS.md": self.STALE_AGENTS})
        self._adopt_self(repo, plugin_root, releases_root, NEW_VERSION, commit=True)
        self.assertEqual("", self._git(repo, "status", "--porcelain").stdout.strip())
        files = self._git(repo, "show", "--name-only", "--format=", "HEAD").stdout.split()
        self.assertEqual(["AGENTS.md", "standards.json"], sorted(files))
        body = self._git(repo, "log", "-1", "--format=%B").stdout
        self.assertIn("release: pin standards workspace to %s" % NEW_VERSION, body)
        self.assertIn("Managed blocks re-rendered from the release templates: AGENTS.md.", body)

    def test_adopt_commit_ignores_unrelated_dirty_files(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline(entries={"AGENTS.md": self.STALE_AGENTS})
        (repo / "README.md").write_text("someone's work in progress\n", encoding="utf-8")
        _write(repo / "notes.txt", "untracked scratch\n")
        payload = self._adopt_self(repo, plugin_root, releases_root, NEW_VERSION, commit=True)
        self.assertIn("commit", payload)
        files = self._git(repo, "show", "--name-only", "--format=", "HEAD").stdout.split()
        self.assertEqual(["AGENTS.md", "standards.json"], sorted(files))
        status = self._git(repo, "status", "--porcelain").stdout
        self.assertIn(" M README.md", status)
        self.assertIn("?? notes.txt", status)

    def test_adopt_commit_refuses_a_manifest_with_someone_elses_edits(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline()
        edited = (repo / "standards.json").read_text(encoding="utf-8").replace("}", ', "note": "wip"}')
        (repo / "standards.json").write_text(edited, encoding="utf-8")
        proc, payload = self._adopt(repo, plugin_root, releases_root, "--apply", "--commit")
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_TREE_DIRTY", payload["status"])
        self.assertEqual(["standards.json"], payload["details"]["dirty"])
        self.assertEqual(edited, (repo / "standards.json").read_text(encoding="utf-8"))

    def test_adopt_commit_leaves_someone_elses_staged_files_out(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline()
        (repo / "README.md").write_text("staged by a teammate\n", encoding="utf-8")
        self._git(repo, "add", "README.md")
        self._adopt_self(repo, plugin_root, releases_root, NEW_VERSION, commit=True)
        files = self._git(repo, "show", "--name-only", "--format=", "HEAD").stdout.split()
        self.assertEqual(["standards.json"], files)
        self.assertIn("M  README.md", self._git(repo, "status", "--porcelain").stdout)

    def test_adopt_failed_check_restores_the_workspace(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline(entries={"AGENTS.md": self.STALE_AGENTS})
        manifest_before = (repo / "standards.json").read_bytes()
        proc, payload = self._adopt(repo, plugin_root, releases_root, "--apply", "--commit",
                                    env={"RELEASE_FLOW_TEST_IDEV_DOCTOR": "FAIL"})
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_ADOPTION_VERIFY_FAILED", payload["status"])
        self.assertEqual(manifest_before, (repo / "standards.json").read_bytes())
        self.assertEqual(self.STALE_AGENTS, (repo / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertEqual("", self._git(repo, "status", "--porcelain").stdout.strip())

    def test_adopt_commit_finishes_an_earlier_uncommitted_adopt(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline(entries={"AGENTS.md": self.STALE_AGENTS})
        # A run that wrote everything but never committed (no --commit, or
        # stopped before the commit) leaves the targets dirty.
        self._adopt_self(repo, plugin_root, releases_root, NEW_VERSION)
        before_head = self._git(repo, "rev-parse", "HEAD").stdout.strip()
        proc, payload = self._adopt(repo, plugin_root, releases_root, "--apply", "--commit")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("APPLIED", payload["status"])
        self.assertNotEqual(before_head, self._git(repo, "rev-parse", "HEAD").stdout.strip())
        files = self._git(repo, "show", "--name-only", "--format=", "HEAD").stdout.split()
        self.assertEqual(["AGENTS.md", "standards.json"], sorted(files))
        self.assertEqual("", self._git(repo, "status", "--porcelain").stdout.strip())

    # -------------------------------------------------------------- status

    def test_status_after_tag_and_publish_layers_match(self) -> None:
        repo, plugin_root, releases_root, _commit = self._publish_pipeline()
        self._adopt_self(repo, plugin_root, releases_root, NEW_VERSION, commit=True)
        proc, payload = self._run_cli("status", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root),
                                      "--workspace", str(repo))
        self.assertEqual(0, proc.returncode, proc.stderr)
        layers = payload["layers"]
        for name in ("source", "tag", "runtime", "pin"):
            self.assertEqual("MATCH", layers[name]["status"], (name, layers[name]))
        self.assertEqual("UNVERIFIED", layers["codex_cache"]["status"])

    def test_status_real_repo_smoke(self) -> None:
        if not os.environ.get("IDEV_STD_RELEASES_ROOT"):
            self.skipTest("IDEV_STD_RELEASES_ROOT not set")
        manifest = json.loads((REAL_REPO_ROOT / "standards.json").read_text(encoding="utf-8"))
        version = manifest["standards_release"]
        tag = subprocess.run(["git", "-C", str(REAL_REPO_ROOT), "rev-parse", "-q", "--verify", f"refs/tags/v{version}"],
                             capture_output=True, text=True, check=False)
        if tag.returncode != 0:
            self.skipTest(f"pinned release tag v{version} is not in this repository")
        this_file_rel = str(Path(__file__).resolve().relative_to(REAL_REPO_ROOT)).replace("\\", "/")
        proc = subprocess.run([sys.executable, str(RELEASE_FLOW), "status", "--version", version,
                               "--workspace", str(REAL_REPO_ROOT), "--json",
                               "--ignore-dirty", ".beads/interactions.jsonl",
                               "--ignore-dirty", this_file_rel],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        self.assertTrue(proc.stdout.strip(), proc.stderr)
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        layers = payload["layers"]
        for name in ("source", "tag", "runtime", "pin"):
            self.assertEqual("MATCH", layers[name]["status"], (name, layers[name]))


if __name__ == "__main__":
    unittest.main()


    # The stable pointer is what an unbound workspace resolves through.
    def test_promote_stable_requires_a_published_runtime(self) -> None:
        repo, plugin_root = self._build_repo()
        self._prepare_and_tag(repo, plugin_root)
        releases_root = self.root / "releases-empty"
        releases_root.mkdir()
        proc, payload = self._run_cli("promote-stable", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root))
        self.assertEqual(3, proc.returncode)
        self.assertEqual("RELEASE_TAG_TARGET_MISMATCH", payload["status"])

    def test_promote_stable_dry_run_then_apply(self) -> None:
        repo, plugin_root, releases_root, commit = self._publish_pipeline()
        pointer = releases_root / "stable"
        proc, payload = self._run_cli("promote-stable", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root))
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertFalse(pointer.exists(), "a dry run must not write the pointer")

        proc, payload = self._run_cli("promote-stable", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root),
                                      "--apply")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(NEW_VERSION + "\n", pointer.read_text(encoding="utf-8"))
        self.assertFalse(any(p.name.startswith(".stable.") for p in releases_root.iterdir()),
                         "the atomic write must leave no temporary behind")

        proc, payload = self._run_cli("promote-stable", "--version", NEW_VERSION, "--repo-root", str(repo),
                                      "--plugin-root", str(plugin_root), "--releases-root", str(releases_root),
                                      "--apply")
        self.assertEqual(0, proc.returncode)
        self.assertEqual("ALREADY_STABLE", payload["status"])


class ManagedBlockApplyTests(unittest.TestCase):
    """In-process checks for the write-then-prove step the CLI cannot reach."""

    @classmethod
    def setUpClass(cls) -> None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("release_flow_under_test", RELEASE_FLOW)
        cls.rf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.rf)

    def test_a_block_that_does_not_match_the_template_is_restored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "AGENTS.md"
            before = ("intro\n\n" + _block("stale") + "\n").encode("utf-8")
            path.write_bytes(before)
            plan = {"AGENTS.md": {
                "action": "UPDATE", "path": path, "before": before,
                "after": ("intro\n\n" + _block("what was written") + "\n").encode("utf-8"),
                "template": _block("what the release says").encode("utf-8"),
            }}
            with self.assertRaises(self.rf.ReleaseError) as caught:
                self.rf._apply_managed_blocks(plan)
            self.assertEqual("RELEASE_MANAGED_BLOCK_INVALID", caught.exception.code)
            self.assertEqual(before, path.read_bytes())
            self.assertEqual(["AGENTS.md"], sorted(p.name for p in Path(directory).iterdir()))

    def test_a_change_outside_the_block_is_restored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "CLAUDE.md"
            template = _block("current").encode("utf-8")
            before = ("intro\n\n" + _block("stale") + "\n").encode("utf-8")
            path.write_bytes(before)
            plan = {"CLAUDE.md": {
                "action": "UPDATE", "path": path, "before": before, "template": template,
                "after": b"a different intro\n\n" + template + b"\n",
            }}
            with self.assertRaises(self.rf.ReleaseError):
                self.rf._apply_managed_blocks(plan)
            self.assertEqual(before, path.read_bytes())
