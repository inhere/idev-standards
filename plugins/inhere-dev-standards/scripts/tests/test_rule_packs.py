"""External rule packs (single-version): reading, identity, merge, delivery and tooling."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent / "integration"))
from _support import PLUGIN_ROOT, RULE_PACK_FIXTURE, commit_clean_baseline  # noqa: E402

SCRIPT = PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
SPEC = importlib.util.spec_from_file_location("standards_rule_packs", SCRIPT)
assert SPEC and SPEC.loader
resolver = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = resolver
SPEC.loader.exec_module(resolver)


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True, encoding="utf-8"
    ).stdout.strip()


def _create_single_pack_repo(
    packs_root: Path, name: str = "demo", *, source: Path = RULE_PACK_FIXTURE, detached: bool = True,
) -> tuple[Path, str]:
    """Publish a single-version rule pack at ``<packs_root>/<name>``."""
    root = packs_root / name
    root.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, root)
    commit_clean_baseline(root)
    if detached:
        _git(root, "checkout", "--quiet", "--detach", "HEAD")
    revision = _git(root, "rev-parse", "HEAD")
    return root, revision


class RulePackTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.core = resolver.validate_catalog(PLUGIN_ROOT)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.packs_root = self.tmp / "packs"
        self.packs_root.mkdir()
        env = mock.patch.dict(os.environ, {
            "IDEV_STD_PACKS_ROOT": str(self.packs_root),
            "IDEV_STD_HOME": str(self.tmp / "no-home"),
            "IDEV_STD_CONFIG": str(self.tmp / "no-config.json"),
        })
        env.start()
        self.addCleanup(env.stop)

    def pack_source(self, mutate=None) -> Path:
        """Copy the demo fixture so a test can alter it before publishing."""
        source = self.tmp / f"src-{len(list(self.tmp.iterdir()))}"
        shutil.copytree(RULE_PACK_FIXTURE, source)
        if mutate is not None:
            mutate(source)
        return source

    def manifest(self, name: str = "demo") -> dict[str, object]:
        return {"rule_pack": name}

    def legacy_manifest(self, revision: str, name: str = "demo", release: str = "9.9.9") -> dict[str, object]:
        return {"rule_pack": {"name": name, "release": release, "revision": revision}}

    def load(self, manifest: dict[str, object], *, consumer_mode: bool = True, mutating: bool = False):
        return resolver._load_rule_pack(manifest, core=self.core, consumer_mode=consumer_mode, mutating=mutating)

    def assertCode(self, code: str, call) -> resolver.StandardsError:
        with self.assertRaises(resolver.StandardsError) as caught:
            call()
        self.assertEqual(code, caught.exception.code, str(caught.exception))
        return caught.exception


def _edit_json(path: Path, change) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


class RulePackReadAndIdentityTests(RulePackTestCase):
    def test_valid_pack_loads_with_rules_and_profiles(self) -> None:
        _, revision = _create_single_pack_repo(self.packs_root)
        pack, warnings = self.load(self.manifest())
        self.assertEqual([], warnings)
        self.assertEqual(("demo", "1.0.0", revision), (pack.name, pack.release, pack.revision))
        self.assertEqual({"demo-backend"}, set(pack.profiles))
        relative, rules = pack.rules["demo-service"]
        self.assertEqual("references/rules-demo-service.md", relative)
        self.assertEqual(["SR9101", "SR9102"], [item["rule_id"] for item in rules])

    def test_legacy_object_pack_pin_ignores_release_and_revision(self) -> None:
        _, revision = _create_single_pack_repo(self.packs_root)
        pack, warnings = self.load(self.legacy_manifest("0" * 40, release="9.9.9"))
        self.assertEqual([], warnings)
        self.assertEqual(("demo", "1.0.0", revision), (pack.name, pack.release, pack.revision))

    def test_manifest_without_rule_pack_loads_nothing(self) -> None:
        self.assertEqual((None, []), self.load({}))

    def test_missing_pack_or_invalid_packs_root(self) -> None:
        missing = self.assertCode("RULE_PACK_MISSING", lambda: self.load(self.manifest()))
        self.assertIn("idevstd pack add", str(missing))
        self.assertIn("idevstd update", str(missing))
        with mock.patch.dict(os.environ, {"IDEV_STD_PACKS_ROOT": "relative/root"}):
            self.assertCode("RULE_PACK_MISSING", lambda: self.load(self.manifest()))
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("IDEV_STD_PACKS_ROOT")
            self.assertCode("RULE_PACK_MISSING", lambda: self.load(self.manifest()))
        with mock.patch.dict(os.environ, {"IDEV_STD_HOME": "relative/home"}, clear=False):
            os.environ.pop("IDEV_STD_PACKS_ROOT", None)
            self.assertCode("RULE_PACK_MISSING", lambda: self.load(self.manifest()))

    def test_global_home_packs_root_applies_without_packs_env(self) -> None:
        home = self.tmp / "global-home"
        _, revision = _create_single_pack_repo(home / "packs")
        with mock.patch.dict(os.environ, {"IDEV_STD_HOME": str(home)}):
            os.environ.pop("IDEV_STD_PACKS_ROOT")
            pack, _ = self.load(self.manifest())
            self.assertEqual(("demo", revision), (pack.name, pack.revision))

    def test_core_min_is_optional_and_checked_against_the_core_release(self) -> None:
        core_release = self.core["catalog"]["plugin_version"]
        major, minor, patch = (int(part) for part in core_release.split("-")[0].split("+")[0].split("."))
        cases = {
            "absent": (None, None),
            "equal": (core_release.split("-")[0].split("+")[0], None),
            "lower": (f"{major}.{minor}.{max(patch - 1, 0)}" if patch else "0.0.0", None),
            "higher": (f"{major}.{minor}.{patch + 1}", "RULE_PACK_CORE_TOO_OLD"),
            "next major": (f"{major + 1}.0.0", "RULE_PACK_CORE_TOO_OLD"),
        }
        for label, (core_min, expected) in cases.items():
            with self.subTest(case=label):
                source = self.pack_source(
                    (lambda src, value=core_min: _edit_json(
                        src / "rule-pack.json", lambda m: m.__setitem__("core_min", value))
                     ) if core_min else None)
                if expected:
                    self.assertCode(expected, lambda: resolver._read_rule_pack_dir(source, core=self.core))
                else:
                    self.assertEqual("demo", resolver._read_rule_pack_dir(source, core=self.core).name)

    def test_malformed_core_min_is_rule_pack_invalid(self) -> None:
        for value in ("1.1", "v9.1.0", 110):
            with self.subTest(value=value):
                source = self.pack_source(lambda src, v=value: _edit_json(
                    src / "rule-pack.json", lambda m: m.__setitem__("core_min", v)))
                self.assertCode("RULE_PACK_INVALID", lambda: resolver._read_rule_pack_dir(source, core=self.core))

    def test_invalid_pack_content(self) -> None:
        cases = {
            "schema": lambda src: _edit_json(src / "rule-pack.json", lambda m: m.__setitem__("skills", {})),
            "namespace": lambda src: _edit_json(
                src / "rule-pack.json", lambda m: m["modules"]["demo-service"].__setitem__("rule_namespace", "CR")),
            "name": lambda src: _edit_json(src / "rule-pack.json", lambda m: m.__setitem__("name", "other")),
            "extends foreign": lambda src: _edit_json(
                src / "references" / "profile-demo-backend.json", lambda p: p.__setitem__("extends", ["nope"])),
            "module outside": lambda src: _edit_json(
                src / "references" / "profile-demo-backend.json", lambda p: p.__setitem__("modules", ["go"])),
            "module collides": lambda src: _edit_json(
                src / "rule-pack.json",
                lambda m: m["modules"].__setitem__("go", m["modules"].pop("demo-service"))),
            "no rules": lambda src: (src / "references" / "rules-demo-service.md").write_text("# Empty\n", encoding="utf-8"),
            "duplicate id": lambda src: (src / "references" / "rules-demo-service.md").write_text(
                "## SR9101 One\n\na\n\n## SR9101 Two\n\nb\n", encoding="utf-8"),
            "route mention": lambda src: (src / "references" / "rules-demo-service.md").write_text(
                "## SR9101 Route\n\nUse $inhere-doc-workflow here.\n", encoding="utf-8"),
            "marker": lambda src: (src / "references" / "rules-demo-service.md").write_text(
                "## SR9101 Marker\n\n<!-- BEGIN IDEV-STD SEMANTIC RESOURCE rule x -->\n", encoding="utf-8"),
            "missing rule file": lambda src: (src / "references" / "rules-demo-service.md").unlink(),
        }
        for label, mutate in cases.items():
            with self.subTest(case=label):
                packs = self.tmp / f"packs-{label.replace(' ', '-')}"
                packs.mkdir()
                _create_single_pack_repo(packs, source=self.pack_source(mutate))
                with mock.patch.dict(os.environ, {"IDEV_STD_PACKS_ROOT": str(packs)}):
                    self.assertCode("RULE_PACK_INVALID", lambda: self.load(self.manifest()))

    def test_undeclared_files_are_not_scanned(self) -> None:
        def add_notes(src: Path) -> None:
            (src / "docs").mkdir()
            (src / "docs" / "x.md").write_text(
                "<!-- BEGIN IDEV-STD SEMANTIC RESOURCE rule x -->\nUse $inhere-doc-workflow.\n", encoding="utf-8")

        packs = self.tmp / "packs-undeclared"
        packs.mkdir()
        _create_single_pack_repo(packs, source=self.pack_source(add_notes))
        with mock.patch.dict(os.environ, {"IDEV_STD_PACKS_ROOT": str(packs)}):
            pack, _ = self.load(self.manifest())
        self.assertIsNotNone(pack)

    def test_dirty_pack_checks(self) -> None:
        root, _ = _create_single_pack_repo(self.packs_root)
        (root / "references" / "rules-demo-service.md").write_text(
            "## SR9101 Changed\n\nchanged\n", encoding="utf-8")
        self.assertCode("RULE_PACK_IDENTITY_MISMATCH", lambda: self.load(self.manifest()))
        self.assertCode(
            "RULE_PACK_IDENTITY_MISMATCH",
            lambda: self.load(self.manifest(), consumer_mode=False, mutating=True),
        )
        pack, warnings = self.load(self.manifest(), consumer_mode=False, mutating=False)
        self.assertIsNotNone(pack)
        self.assertTrue(any("dirty" in item for item in warnings), warnings)

    def test_attached_checkout_is_not_a_consumer_pack(self) -> None:
        _, revision = _create_single_pack_repo(self.packs_root, detached=False)
        self.assertCode("RULE_PACK_IDENTITY_MISMATCH", lambda: self.load(self.manifest()))
        pack, _ = self.load(self.manifest(), consumer_mode=False)
        self.assertEqual(revision, pack.revision)

    def test_pack_must_be_its_own_repository_root(self) -> None:
        outer = self.packs_root
        target = outer / "demo"
        shutil.copytree(RULE_PACK_FIXTURE, target)
        for command in (["init", "--quiet"], ["config", "user.name", "t"], ["config", "user.email", "t@example.invalid"],
                        ["add", "--all"], ["commit", "--quiet", "-m", "outer"], ["checkout", "--quiet", "--detach"]):
            _git(outer, *command)
        self.assertCode("RULE_PACK_IDENTITY_MISMATCH", lambda: self.load(self.manifest()))

    def test_git_identity_error_detail_is_preserved(self) -> None:
        _create_single_pack_repo(self.packs_root)
        resolver._LAST_GIT_IDENTITY_ERROR = "core detail"
        self.load(self.manifest())
        self.assertEqual("core detail", resolver._LAST_GIT_IDENTITY_ERROR)
        resolver._LAST_GIT_IDENTITY_ERROR = None


class RulePackMergeAndProfileTests(RulePackTestCase):
    def published(self, mutate=None) -> tuple[resolver.RulePack, str]:
        source = self.pack_source(mutate)
        _, revision = _create_single_pack_repo(self.packs_root, source=source)
        pack, _ = self.load(self.manifest())
        return pack, revision

    def test_merge_maps_pack_rules_and_rejects_core_ids(self) -> None:
        pack, _ = self.published()
        merged = resolver._merge_rule_pack(self.core["rules"], pack)
        self.assertEqual({"SR9101": "pack:demo/demo-service", "SR9102": "pack:demo/demo-service"}, merged)
        clash = dict(pack.rules)
        relative, rules = clash["demo-service"]
        clash["demo-service"] = (relative, [{**rules[0], "rule_id": "SR1204"}])
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver._merge_rule_pack(self.core["rules"], resolver.RulePack(**{**pack.__dict__, "rules": clash}))
        self.assertEqual("RULE_PACK_INVALID", caught.exception.code)

    def test_scoped_legacy_alias_may_coincide_with_a_pack_rule(self) -> None:
        legacy = {item["legacy_id"] for item in self.core["catalog"].get("rule_aliases", [])}
        self.assertIn("SR101", legacy)
        self.assertNotIn("SR101", self.core["rules"])

        def use_legacy_id(src: Path) -> None:
            (src / "references" / "rules-demo-service.md").write_text("## SR101 Legacy twin\n\nbody\n", encoding="utf-8")

        pack, _ = self.published(use_legacy_id)
        self.assertEqual({"SR101": "pack:demo/demo-service"}, resolver._merge_rule_pack(self.core["rules"], pack))

    def test_manifest_pack_profile_accepts_string_and_legacy_object(self) -> None:
        base = {
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools", "demo:demo-backend"], "local_context": [], "exceptions": [],
        }
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver.validate_workspace_manifest(base)
        self.assertEqual("PROFILE_INVALID", caught.exception.code)
        other = {**base, "rule_pack": "other"}
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver.validate_workspace_manifest(other)
        self.assertEqual("PROFILE_INVALID", caught.exception.code)
        resolver.validate_workspace_manifest({**base, "rule_pack": "demo"})
        resolver.validate_workspace_manifest({**base, "rule_pack": {"name": "demo"}})
        resolver.validate_workspace_manifest({**base, "rule_pack": {"name": "demo", "release": "1.0.0", "revision": "a" * 40}})

    def test_expand_with_pack_keeps_core_first_order(self) -> None:
        pack, _ = self.published()
        core_modules, pack_modules = resolver._expand_with_pack(
            ["demo:demo-backend"], self.core["profiles"], self.core["catalog"]["modules"], pack,
        )
        self.assertEqual(
            resolver.expand_profiles(["go-tools"], self.core["profiles"], self.core["catalog"]["modules"]),
            core_modules,
        )
        self.assertEqual(["demo-service"], pack_modules)
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver._expand_with_pack(["demo:nope"], self.core["profiles"], self.core["catalog"]["modules"], pack)
        self.assertEqual("RULE_PACK_INVALID", caught.exception.code)
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver._expand_with_pack(["demo:demo-backend"], self.core["profiles"], self.core["catalog"]["modules"], None)
        self.assertEqual("PROFILE_INVALID", caught.exception.code)

    def test_probe_reports_pack_profiles_without_loading_and_init_rejects_them(self) -> None:
        workspace = self.tmp / "ws"
        workspace.mkdir()
        (workspace / "standards.json").write_text(json.dumps({
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools", "demo:demo-backend"], "local_context": [], "exceptions": [],
            "rule_pack": "demo",
        }), encoding="utf-8")
        result = resolver.probe_workspace(workspace, str(PLUGIN_ROOT))
        self.assertEqual("BOUND", result["binding_status"])
        target = self.tmp / "fresh"
        target.mkdir()
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver.init_workspace(str(target), ["demo:demo-backend"], None, str(PLUGIN_ROOT), False, False)
        self.assertEqual("PROFILE_INVALID", caught.exception.code)

    def test_exceptions_cannot_target_pack_rules(self) -> None:
        pack, _ = self.published()
        all_rules = {**self.core["rules"], **resolver._merge_rule_pack(self.core["rules"], pack)}
        manifest = {"exceptions": [{
            "id": "skip-demo", "rule_id": "SR9101", "type": "scope_exclude", "reason": "fixture",
            "approved_by": "owner", "scope": {"path_globs": ["generated/**"]},
        }]}
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver.apply_exceptions(manifest, all_rules, self.core["catalog"].get("rule_policies", {}), False)
        self.assertEqual("EXCEPTION_NOT_APPLICABLE", caught.exception.code)


class RulePackDeliveryTests(RulePackTestCase):
    """End-to-end on the source Plugin (non-consumer, read-only tasks)."""

    def setUp(self) -> None:
        super().setUp()
        self.pack_root, self.revision = _create_single_pack_repo(self.packs_root)
        self.workspace = self.tmp / "ws"
        self.workspace.mkdir()
        (self.workspace / "standards.json").write_text(json.dumps({
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["demo:demo-backend"], "local_context": [], "exceptions": [],
            "rule_pack": "demo",
        }), encoding="utf-8")

    def snapshot(self, tasks: list[str]) -> resolver.ResolutionSnapshot:
        return resolver._build_resolution_snapshot(self.workspace, tasks, str(PLUGIN_ROOT), agent="claude")

    def test_snapshot_resources_fingerprint_and_outputs(self) -> None:
        snapshot = self.snapshot(["design"])
        full = resolver._project_full_response(snapshot)
        self.assertEqual("pack:demo/demo-service", full["modules"][-1])
        self.assertEqual({"name": "demo", "release": "1.0.0", "revision": self.revision}, full["rule_pack"])
        self.assertEqual(["pack/demo/references/rules-demo-service.md"], full["pack_rule_files"])
        self.assertTrue({"SR9101", "SR9102"} <= {item["rule_id"] for item in full["effective_rules"]})
        files = snapshot.fingerprint_payload["files"]
        for key in ("pack/demo/rule-pack.json", "pack/demo/references/rules-demo-service.md",
                    "pack/demo/references/profile-demo-backend.json"):
            self.assertIn(key, files)
        self.assertEqual(full["rule_pack"], snapshot.fingerprint_payload["rule_pack"])
        agent = resolver._project_agent_response(snapshot)
        pack_items = [item for item in agent["required_resources"] if item["kind"] == "pack_rule"]
        self.assertEqual([{"kind": "pack_rule", "pack": "demo", "path": "pack/demo/references/rules-demo-service.md",
                           "sha256": pack_items[0]["sha256"]}], pack_items)
        resolver.validate_instance(agent, PLUGIN_ROOT / "schemas" / "agent-resolution-output.schema.json")
        resolver.validate_instance(full, PLUGIN_ROOT / "schemas" / "resolver-output.schema.json")

    def test_legacy_pinned_manifest_works_without_modification_for_resolve_load_lint(self) -> None:
        legacy_ws = self.tmp / "legacy-ws"
        legacy_ws.mkdir()
        original = json.dumps({
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools", "demo:demo-backend"],
            "local_context": [],
            "exceptions": [],
            "standards_release": "0.1.0",
            "standards_revision": "0" * 40,
            "rule_pack": {"name": "demo", "release": "9.9.9", "revision": "f" * 40},
        }, indent=2) + "\n"
        manifest_path = legacy_ws / "standards.json"
        manifest_path.write_text(original, encoding="utf-8")

        resolved = resolver.resolve_workspace(legacy_ws, ["design"], str(PLUGIN_ROOT), agent="claude")
        self.assertEqual({"name": "demo", "release": "1.0.0", "revision": self.revision}, resolved["rule_pack"])
        self.assertIn("pack:demo/demo-service", resolved["modules"])

        receipt = resolver.load_semantic_delivery(legacy_ws, ["design"], str(PLUGIN_ROOT), agent="claude")
        self.assertEqual("FULL", receipt["status"])
        payload = (legacy_ws / receipt["payload_path"]).read_text(encoding="utf-8")
        self.assertIn("SR9101 Demo endpoint naming", payload)

        lint_sources = resolver.collect_lint_sources(legacy_ws, str(PLUGIN_ROOT))
        self.assertTrue(lint_sources["bound"])
        self.assertIn("pack", [item["origin"] for item in lint_sources["rule_files"]])
        self.assertIn("SR9101", lint_sources["effective_rules"])
        # File on disk is untouched.
        self.assertEqual(original, manifest_path.read_text(encoding="utf-8"))

    def test_task_without_pack_modules_delivers_no_pack_rule(self) -> None:
        full = resolver._project_full_response(self.snapshot(["explain"]))
        self.assertEqual([], full["pack_rule_files"])
        self.assertFalse(any(item.startswith("pack:") for item in full["modules"]))

    def test_full_delivery_puts_notice_before_pack_rules(self) -> None:
        receipt = resolver.load_semantic_delivery(self.workspace, ["design"], str(PLUGIN_ROOT), agent="claude")
        payload = (self.workspace / receipt["payload_path"]).read_text(encoding="utf-8")
        notice = payload.index("SEMANTIC RESOURCE pack_notice pack/demo/notice")
        rules = payload.index("SEMANTIC RESOURCE pack_rule pack/demo/references/rules-demo-service.md")
        self.assertLess(notice, rules)
        self.assertIn("规则包 `demo`：与核心规则冲突时以核心为准。", payload)
        self.assertIn("SR9101 Demo endpoint naming", payload)

    def test_delta_adds_notice_and_pack_rule(self) -> None:
        first = resolver.load_semantic_delivery(self.workspace, ["explain"], str(PLUGIN_ROOT), agent="claude")
        second = resolver.load_semantic_delivery(
            self.workspace, ["design"], str(PLUGIN_ROOT), agent="claude",
            resident_delivery_id=first["delivery_id"], accept_delta=True,
        )
        self.assertEqual("DELTA", second["status"])
        delta = (self.workspace / second["payload_path"]).read_text(encoding="utf-8")
        self.assertRegex(delta, r"(?m)^\+ pack_notice pack/demo/notice sha256:")
        self.assertRegex(delta, r"(?m)^\+ pack_rule pack/demo/references/rules-demo-service.md sha256:")

    def test_verify_detects_a_moved_pack(self) -> None:
        snapshot = self.snapshot(["design"])
        fingerprint = snapshot.full_response["session_fingerprint"]
        (self.pack_root / "references" / "rules-demo-service.md").write_text(
            "## SR9101 Moved\n\nmoved\n", encoding="utf-8")
        _git(self.pack_root, "commit", "--quiet", "-am", "move")
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver.resolve_workspace_response(
                self.workspace, ["design"], str(PLUGIN_ROOT), agent="claude", response="verify",
                expected_fingerprint=fingerprint, expected_scope_digest=snapshot.resolution_scope_digest,
            )
        self.assertEqual("SESSION_FINGERPRINT_CHANGED", caught.exception.code)


class RulePackInitTests(RulePackTestCase):
    def init(self, profiles, spec="demo", *, apply=False, consumer_mode=False):
        workspace = self.tmp / "ws"
        workspace.mkdir(exist_ok=True)
        return workspace, resolver.init_workspace(
            str(workspace), profiles, ["universal"], str(PLUGIN_ROOT), apply=apply,
            consumer_mode=consumer_mode, rule_pack=spec,
        )

    def test_pack_profile_is_written_as_string_without_version_pins(self) -> None:
        _create_single_pack_repo(self.packs_root)
        real_identity = resolver._git_identity

        def identity(root):
            return ("a" * 40, False, "git") if Path(root).resolve() == PLUGIN_ROOT.resolve() else real_identity(root)

        with mock.patch.object(resolver, "_git_identity", identity):
            workspace, result = self.init(["go-tools", "demo:demo-backend"], spec="demo", apply=True)
        self.assertEqual("APPLIED", result["status"])
        self.assertEqual("demo", result["rule_pack"])
        manifest = json.loads((workspace / "standards.json").read_text(encoding="utf-8"))
        self.assertEqual(["go-tools", "demo:demo-backend"], manifest["profiles"])
        self.assertEqual("demo", manifest["rule_pack"])
        self.assertNotIn("standards_release", manifest)
        self.assertNotIn("standards_revision", manifest)
        resolved = resolver.resolve_workspace(str(workspace), ["design"], str(PLUGIN_ROOT), None, False, False, "codex")
        self.assertIn("pack:demo/demo-service", resolved["modules"])

    def test_legacy_pack_spec_strips_version_suffix(self) -> None:
        _create_single_pack_repo(self.packs_root)
        real_identity = resolver._git_identity

        def identity(root):
            return ("a" * 40, False, "git") if Path(root).resolve() == PLUGIN_ROOT.resolve() else real_identity(root)

        with mock.patch.object(resolver, "_git_identity", identity):
            workspace, result = self.init(["demo:demo-backend"], spec="demo@1.0.0", apply=True)
        self.assertEqual("demo", result["rule_pack"])
        manifest = json.loads((workspace / "standards.json").read_text(encoding="utf-8"))
        self.assertEqual("demo", manifest["rule_pack"])

    def test_preview_writes_nothing(self) -> None:
        _create_single_pack_repo(self.packs_root)
        workspace, result = self.init(["demo:demo-backend"])
        self.assertEqual("PREVIEW", result["status"])
        self.assertFalse((workspace / "standards.json").exists())

    def test_consumer_mode_accepts_a_clean_detached_pack(self) -> None:
        _create_single_pack_repo(self.packs_root)
        with mock.patch.object(resolver, "_require_runtime_release"):
            _, result = self.init(["demo:demo-backend"], consumer_mode=True)
        self.assertEqual("PREVIEW", result["status"])

    def test_pack_profiles_still_need_the_flag(self) -> None:
        _create_single_pack_repo(self.packs_root)
        self.assertCode("PROFILE_INVALID", lambda: self.init(["demo:demo-backend"], None))

    def test_profile_errors(self) -> None:
        _create_single_pack_repo(self.packs_root)
        self.assertCode("RULE_PACK_INVALID", lambda: self.init(["demo:nope"]))
        self.assertCode("PROFILE_INVALID", lambda: self.init(["other:demo-backend"]))
        self.assertCode("RULE_PACK_INVALID", lambda: self.init(["go-tools"], "demo@1.0"))

    def test_missing_pack(self) -> None:
        self.assertCode("RULE_PACK_MISSING", lambda: self.init(["demo:demo-backend"]))
        _create_single_pack_repo(self.packs_root)
        self.assertCode("RULE_PACK_MISSING", lambda: self.init(["other:demo-backend"], "other"))

    def test_identity_failures(self) -> None:
        root, _ = _create_single_pack_repo(self.packs_root)
        (root / "references" / "extra.md").write_text("dirty\n", encoding="utf-8")
        self.assertCode("RULE_PACK_IDENTITY_MISMATCH", lambda: self.init(["demo:demo-backend"]))
        def _force_remove(func, path, _err):
            os.chmod(path, stat.S_IWRITE)
            func(path)

        shutil.rmtree(root, onexc=_force_remove)
        shutil.copytree(RULE_PACK_FIXTURE, root)
        self.assertCode("RULE_PACK_IDENTITY_MISMATCH", lambda: self.init(["demo:demo-backend"]))

    def test_attached_pack_is_refused_in_consumer_mode(self) -> None:
        _create_single_pack_repo(self.packs_root, detached=False)
        with mock.patch.object(resolver, "_require_runtime_release"):
            self.assertCode("RULE_PACK_IDENTITY_MISMATCH", lambda: self.init(["demo:demo-backend"], consumer_mode=True))

    def test_cli_accepts_name_and_legacy_spec(self) -> None:
        _create_single_pack_repo(self.packs_root)
        workspace = self.tmp / "cli-ws"
        workspace.mkdir()
        for spec in ("demo", "demo@1.0.0"):
            with self.subTest(spec=spec):
                completed = subprocess.run(
                    [sys.executable, str(SCRIPT), "init", "--workspace", str(workspace), "--profile", "demo:demo-backend",
                     "--standards-root", str(PLUGIN_ROOT), "--rule-pack", spec],
                    cwd=self.tmp, capture_output=True, text=True, encoding="utf-8", check=False,
                    env={**os.environ, "PYTHONUTF8": "1", "IDEV_STD_PACKS_ROOT": str(self.packs_root)},
                )
                self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
                self.assertEqual("demo", json.loads(completed.stdout)["rule_pack"])


class RulePackUseTests(RulePackTestCase):
    def _make_workspace(self, manifest: dict[str, object]) -> Path:
        ws = self.tmp / "use-ws"
        ws.mkdir(exist_ok=True)
        (ws / "standards.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return ws

    def test_pack_use_replaces_pack_profiles_and_preserves_core_and_custom_fields(self) -> None:
        _create_single_pack_repo(self.packs_root)
        ws = self._make_workspace({
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "standards_release": "1.6.0",
            "standards_revision": "a" * 40,
            "profiles": ["go-tools", "old:old-profile"],
            "local_context": ["workspace.md"],
            "local_rules": ["docs/local-rules.md"],
            "path_placeholders": {"DOCS": "docs"},
            "exceptions": [{
                "id": "ex-1", "rule_id": "SR1204", "type": "scope_exclude",
                "scope": {"path_globs": ["gen/**"]}, "reason": "generated", "approved_by": "me",
            }],
            "rule_pack": {"name": "old", "release": "0.1.0", "revision": "b" * 40},
        })
        manifest_path = ws / "standards.json"
        before_bytes = manifest_path.read_bytes()

        preview = resolver.pack_use_workspace(
            str(ws), ["demo:demo-backend"], None, str(PLUGIN_ROOT), apply=False,
        )
        self.assertEqual("PREVIEW", preview["status"])
        self.assertEqual(["standards.json"], preview["changed_paths"])
        self.assertEqual(["go-tools", "demo:demo-backend"], preview["after"]["profiles"])
        self.assertEqual("demo", preview["after"]["rule_pack"])
        self.assertEqual(["go-tools", "old:old-profile"], preview["before"]["profiles"])
        self.assertEqual(before_bytes, manifest_path.read_bytes())

        applied = resolver.pack_use_workspace(
            str(ws), ["demo:demo-backend"], "demo", str(PLUGIN_ROOT), apply=True,
        )
        self.assertEqual("APPLIED", applied["status"])
        updated = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(["go-tools", "demo:demo-backend"], updated["profiles"])
        self.assertEqual("demo", updated["rule_pack"])
        self.assertNotIn("standards_release", updated)
        self.assertNotIn("standards_revision", updated)
        self.assertEqual(["workspace.md"], updated["local_context"])
        self.assertEqual(["docs/local-rules.md"], updated["local_rules"])
        self.assertEqual({"DOCS": "docs"}, updated["path_placeholders"])
        self.assertEqual("ex-1", updated["exceptions"][0]["id"])

        second = resolver.pack_use_workspace(
            str(ws), ["demo:demo-backend"], "demo", str(PLUGIN_ROOT), apply=True,
        )
        self.assertEqual("UNCHANGED", second["status"])
        self.assertEqual([], second["changed_paths"])

    def test_pack_use_validation_and_cli(self) -> None:
        _create_single_pack_repo(self.packs_root)
        unbound = self.tmp / "unbound-ws"
        unbound.mkdir()
        self.assertCode("WORKSPACE_NOT_BOUND", lambda: resolver.pack_use_workspace(
            str(unbound), ["demo:demo-backend"], None, str(PLUGIN_ROOT),
        ))
        ws = self._make_workspace({
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools"], "local_context": [], "exceptions": [],
        })
        self.assertCode("PROFILE_INVALID", lambda: resolver.pack_use_workspace(
            str(ws), ["go-tools"], None, str(PLUGIN_ROOT),
        ))
        self.assertCode("PROFILE_INVALID", lambda: resolver.pack_use_workspace(
            str(ws), ["demo:demo-backend", "other:x"], None, str(PLUGIN_ROOT),
        ))
        self.assertCode("RULE_PACK_INVALID", lambda: resolver.pack_use_workspace(
            str(ws), ["demo:missing"], "demo", str(PLUGIN_ROOT),
        ))
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "pack-use", "--workspace", str(ws),
             "--profile", "demo:demo-backend", "--standards-root", str(PLUGIN_ROOT), "--apply"],
            cwd=self.tmp, capture_output=True, text=True, encoding="utf-8", check=False,
            env={**os.environ, "PYTHONUTF8": "1", "IDEV_STD_PACKS_ROOT": str(self.packs_root)},
        )
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertEqual("APPLIED", json.loads(completed.stdout)["status"])


class RulePackValidateCliTests(RulePackTestCase):
    def run_validate(self, pack_dir: Path, *, cwd: Path | None = None, env: dict[str, str] | None = None):
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "validate", "--rule-pack", str(pack_dir), "--standards-root", str(PLUGIN_ROOT)],
            cwd=cwd or self.tmp, capture_output=True, text=True, encoding="utf-8", check=False,
            env={**os.environ, "PYTHONUTF8": "1", **(env or {})},
        )
        return completed.returncode, json.loads(completed.stdout.strip().splitlines()[-1])

    def test_valid_pack_passes(self) -> None:
        code, result = self.run_validate(RULE_PACK_FIXTURE)
        self.assertEqual(0, code, result)
        self.assertEqual(("PASS", "demo", "1.0.0", 2), (result["status"], result["pack"], result["version"], result["rule_count"]))

    def test_invalid_pack_fails_with_rule_pack_invalid(self) -> None:
        for label, mutate in {
            "core id": lambda src: (src / "references" / "rules-demo-service.md").write_text("## SR1204 Clash\n\nx\n", encoding="utf-8"),
            "duplicate": lambda src: (src / "references" / "rules-demo-service.md").write_text(
                "## SR9101 A\n\na\n\n## SR9101 B\n\nb\n", encoding="utf-8"),
        }.items():
            with self.subTest(case=label):
                code, result = self.run_validate(self.pack_source(mutate))
                self.assertEqual(2, code)
                self.assertEqual("FAIL", result["status"])
                self.assertEqual("RULE_PACK_INVALID", result["errors"][0]["code"])

    def test_bound_cwd_with_legacy_pins_passes(self) -> None:
        workspace = self.tmp / "bound"
        workspace.mkdir()
        (workspace / "standards.json").write_text(json.dumps({
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools"], "local_context": [], "exceptions": [],
            "standards_release": "0.19.0", "standards_revision": "a" * 40,
        }), encoding="utf-8")
        code, result = self.run_validate(RULE_PACK_FIXTURE, cwd=workspace, env={"IDEV_STD_PACKS_ROOT": str(self.packs_root)})
        self.assertEqual(0, code, result)
        self.assertEqual("PASS", result["status"])


if __name__ == "__main__":
    unittest.main()
