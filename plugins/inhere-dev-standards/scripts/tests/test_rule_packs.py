"""External rule packs (E2): reading, identity, merge, delivery and tooling."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent / "integration"))
from _support import PLUGIN_ROOT, RULE_PACK_FIXTURE, create_rule_pack_repo  # noqa: E402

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


class RulePackTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.core = resolver.validate_catalog(PLUGIN_ROOT)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.releases_root = self.tmp / "releases"
        self.releases_root.mkdir()
        env = mock.patch.dict(os.environ, {
            "IDEV_STD_RELEASES_ROOT": str(self.releases_root),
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

    def manifest(self, revision: str, name: str = "demo", release: str = "1.0.0") -> dict[str, object]:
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
        _, revision = create_rule_pack_repo(self.releases_root)
        pack, warnings = self.load(self.manifest(revision))
        self.assertEqual([], warnings)
        self.assertEqual(("demo", "1.0.0", revision), (pack.name, pack.release, pack.revision))
        self.assertEqual({"demo-backend"}, set(pack.profiles))
        relative, rules = pack.rules["demo-service"]
        self.assertEqual("references/rules-demo-service.md", relative)
        self.assertEqual(["SR9101", "SR9102"], [item["rule_id"] for item in rules])

    def test_manifest_without_rule_pack_loads_nothing(self) -> None:
        self.assertEqual((None, []), self.load({}))

    def test_missing_pack_or_releases_root(self) -> None:
        missing = self.assertCode("RULE_PACK_MISSING", lambda: self.load(self.manifest("a" * 40)))
        self.assertIn("idevstd sync", str(missing))
        self.assertEqual("idevstd sync", missing.resolved_paths.get("next"))
        with mock.patch.dict(os.environ, {"IDEV_STD_RELEASES_ROOT": "relative/root"}):
            self.assertCode("RULE_PACK_MISSING", lambda: self.load(self.manifest("a" * 40)))
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("IDEV_STD_RELEASES_ROOT")
            self.assertCode("RULE_PACK_MISSING", lambda: self.load(self.manifest("a" * 40)))

    def test_global_home_releases_root_applies_without_environment_or_exact_root(self) -> None:
        home = self.tmp / "global-home"
        _, revision = create_rule_pack_repo(home / "releases")
        with mock.patch.dict(os.environ, {"IDEV_STD_HOME": str(home)}):
            os.environ.pop("IDEV_STD_RELEASES_ROOT")
            pack, _ = self.load(self.manifest(revision))
            self.assertEqual("demo", pack.name)
            exact = self.assertCode("RULE_PACK_MISSING", lambda: resolver._load_rule_pack(
                self.manifest(revision), core=self.core, consumer_mode=True, mutating=False, exact_root=True))
            self.assertIn("IDEV_STD_RELEASES_ROOT", str(exact))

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
        for value in ("1.1", "v1.1.0", 110):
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
                releases = self.tmp / f"rel-{label.replace(' ', '-')}"
                releases.mkdir()
                _, revision = create_rule_pack_repo(releases, source=self.pack_source(mutate))
                with mock.patch.dict(os.environ, {"IDEV_STD_RELEASES_ROOT": str(releases)}):
                    self.assertCode("RULE_PACK_INVALID", lambda: self.load(self.manifest(revision)))

    def test_undeclared_files_are_not_scanned(self) -> None:
        def add_notes(src: Path) -> None:
            (src / "docs").mkdir()
            (src / "docs" / "x.md").write_text(
                "<!-- BEGIN IDEV-STD SEMANTIC RESOURCE rule x -->\nUse $inhere-doc-workflow.\n", encoding="utf-8")

        releases = self.tmp / "rel-undeclared"
        releases.mkdir()
        _, revision = create_rule_pack_repo(releases, source=self.pack_source(add_notes))
        with mock.patch.dict(os.environ, {"IDEV_STD_RELEASES_ROOT": str(releases)}):
            pack, _ = self.load(self.manifest(revision))
        self.assertIsNotNone(pack)

    def test_identity_mismatches(self) -> None:
        root, revision = create_rule_pack_repo(self.releases_root)
        self.assertCode("RULE_PACK_IDENTITY_MISMATCH", lambda: self.load(self.manifest("b" * 40)))
        (root / "references" / "rules-demo-service.md").write_text(
            "## SR9101 Changed\n\nchanged\n", encoding="utf-8")
        self.assertCode("RULE_PACK_IDENTITY_MISMATCH", lambda: self.load(self.manifest(revision)))
        self.assertCode(
            "RULE_PACK_IDENTITY_MISMATCH",
            lambda: self.load(self.manifest(revision), consumer_mode=False, mutating=True),
        )
        pack, warnings = self.load(self.manifest(revision), consumer_mode=False, mutating=False)
        self.assertIsNotNone(pack)
        self.assertTrue(any("dirty" in item for item in warnings), warnings)

    def test_attached_checkout_is_not_a_consumer_pack(self) -> None:
        _, revision = create_rule_pack_repo(self.releases_root, detached=False)
        self.assertCode("RULE_PACK_IDENTITY_MISMATCH", lambda: self.load(self.manifest(revision)))
        pack, _ = self.load(self.manifest(revision), consumer_mode=False)
        self.assertEqual(revision, pack.revision)

    def test_pack_must_be_its_own_repository_root(self) -> None:
        outer = self.releases_root
        target = outer / "packs" / "demo" / "1.0.0"
        target.parent.mkdir(parents=True)
        shutil.copytree(RULE_PACK_FIXTURE, target)
        for command in (["init", "--quiet"], ["config", "user.name", "t"], ["config", "user.email", "t@example.invalid"],
                        ["add", "--all"], ["commit", "--quiet", "-m", "outer"], ["checkout", "--quiet", "--detach"]):
            _git(outer, *command)
        revision = _git(outer, "rev-parse", "HEAD")
        self.assertCode("RULE_PACK_IDENTITY_MISMATCH", lambda: self.load(self.manifest(revision)))

    def test_git_identity_error_detail_is_preserved(self) -> None:
        _, revision = create_rule_pack_repo(self.releases_root)
        resolver._LAST_GIT_IDENTITY_ERROR = "core detail"
        self.load(self.manifest(revision))
        self.assertEqual("core detail", resolver._LAST_GIT_IDENTITY_ERROR)
        resolver._LAST_GIT_IDENTITY_ERROR = None


class RulePackMergeAndProfileTests(RulePackTestCase):
    def published(self, mutate=None) -> tuple[resolver.RulePack, str]:
        source = self.pack_source(mutate)
        _, revision = create_rule_pack_repo(self.releases_root, source=source)
        pack, _ = self.load(self.manifest(revision))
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

    def test_manifest_pack_profile_requires_matching_pin(self) -> None:
        base = {
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools", "demo:demo-backend"], "local_context": [], "exceptions": [],
        }
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver.validate_workspace_manifest(base)
        self.assertEqual("PROFILE_INVALID", caught.exception.code)
        other = {**base, "rule_pack": {"name": "other", "release": "1.0.0", "revision": "a" * 40}}
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver.validate_workspace_manifest(other)
        self.assertEqual("PROFILE_INVALID", caught.exception.code)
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
            "rule_pack": {"name": "demo", "release": "9.9.9", "revision": "a" * 40},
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
        self.pack_root, self.revision = create_rule_pack_repo(self.releases_root)
        self.workspace = self.tmp / "ws"
        self.workspace.mkdir()
        (self.workspace / "standards.json").write_text(json.dumps({
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["demo:demo-backend"], "local_context": [], "exceptions": [],
            "rule_pack": {"name": "demo", "release": "1.0.0", "revision": self.revision},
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
        self.assertEqual("RULE_PACK_IDENTITY_MISMATCH", caught.exception.code)


class RulePackInitTests(RulePackTestCase):
    def init(self, profiles, spec="demo@1.0.0", *, apply=False, consumer_mode=False):
        workspace = self.tmp / "ws"
        workspace.mkdir(exist_ok=True)
        return workspace, resolver.init_workspace(
            str(workspace), profiles, ["universal"], str(PLUGIN_ROOT), False, apply,
            consumer_mode=consumer_mode, rule_pack=spec,
        )

    def test_pack_profile_is_written_with_the_installed_head_revision(self) -> None:
        _, revision = create_rule_pack_repo(self.releases_root)
        real_identity = resolver._git_identity

        def identity(root):
            # Applying needs a clean standards root; a work tree under test is not one.
            return ("a" * 40, False, "git") if Path(root).resolve() == PLUGIN_ROOT.resolve() else real_identity(root)

        with mock.patch.object(resolver, "_git_identity", identity):
            workspace, result = self.init(["go-tools", "demo:demo-backend"], apply=True)
        self.assertEqual("APPLIED", result["status"])
        self.assertEqual({"name": "demo", "release": "1.0.0", "revision": revision}, result["rule_pack"])
        manifest = json.loads((workspace / "standards.json").read_text(encoding="utf-8"))
        self.assertEqual(["go-tools", "demo:demo-backend"], manifest["profiles"])
        self.assertEqual(result["rule_pack"], manifest["rule_pack"])
        resolved = resolver.resolve_workspace(str(workspace), ["design"], str(PLUGIN_ROOT), None, False, False, "codex")
        self.assertIn("pack:demo/demo-service", resolved["modules"])

    def test_preview_writes_nothing(self) -> None:
        create_rule_pack_repo(self.releases_root)
        workspace, result = self.init(["demo:demo-backend"])
        self.assertEqual("PREVIEW", result["status"])
        self.assertFalse((workspace / "standards.json").exists())

    def test_consumer_mode_accepts_a_clean_detached_pack(self) -> None:
        create_rule_pack_repo(self.releases_root)
        with mock.patch.object(resolver, "_require_runtime_release"):
            _, result = self.init(["demo:demo-backend"], consumer_mode=True)
        self.assertEqual("PREVIEW", result["status"])

    def test_pack_profiles_still_need_the_flag(self) -> None:
        create_rule_pack_repo(self.releases_root)
        self.assertCode("PROFILE_INVALID", lambda: self.init(["demo:demo-backend"], None))

    def test_profile_errors(self) -> None:
        create_rule_pack_repo(self.releases_root)
        self.assertCode("RULE_PACK_INVALID", lambda: self.init(["demo:nope"]))
        self.assertCode("PROFILE_INVALID", lambda: self.init(["other:demo-backend"]))
        self.assertCode("RULE_PACK_INVALID", lambda: self.init(["go-tools"], "demo"))
        self.assertCode("RULE_PACK_INVALID", lambda: self.init(["go-tools"], "demo@1.0"))

    def test_missing_pack(self) -> None:
        self.assertCode("RULE_PACK_MISSING", lambda: self.init(["demo:demo-backend"]))
        create_rule_pack_repo(self.releases_root)
        self.assertCode("RULE_PACK_MISSING", lambda: self.init(["demo:demo-backend"], "demo@2.0.0"))

    def test_identity_failures(self) -> None:
        root, _ = create_rule_pack_repo(self.releases_root)
        (root / "references" / "extra.md").write_text("dirty\n", encoding="utf-8")
        self.assertCode("RULE_PACK_IDENTITY_MISMATCH", lambda: self.init(["demo:demo-backend"]))
        shutil.rmtree(root)
        shutil.copytree(RULE_PACK_FIXTURE, root)
        self.assertCode("RULE_PACK_IDENTITY_MISMATCH", lambda: self.init(["demo:demo-backend"]))

    def test_attached_pack_is_refused_in_consumer_mode(self) -> None:
        create_rule_pack_repo(self.releases_root, detached=False)
        with mock.patch.object(resolver, "_require_runtime_release"):
            self.assertCode("RULE_PACK_IDENTITY_MISMATCH", lambda: self.init(["demo:demo-backend"], consumer_mode=True))

    def test_cli_accepts_the_flag(self) -> None:
        _, revision = create_rule_pack_repo(self.releases_root)
        workspace = self.tmp / "cli-ws"
        workspace.mkdir()
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "init", "--workspace", str(workspace), "--profile", "demo:demo-backend",
             "--standards-root", str(PLUGIN_ROOT), "--rule-pack", "demo@1.0.0"],
            cwd=self.tmp, capture_output=True, text=True, encoding="utf-8", check=False,
            env={**os.environ, "PYTHONUTF8": "1", "IDEV_STD_RELEASES_ROOT": str(self.releases_root)},
        )
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertEqual(revision, json.loads(completed.stdout)["rule_pack"]["revision"])


class RulePackDiffTests(RulePackTestCase):
    def diff(self, mutate, *, name_change: bool = False):
        old = self.pack_source()
        new = self.pack_source(mutate)
        return resolver.pack_diff(str(old), str(new), str(PLUGIN_ROOT))

    def rules_file(self, source: Path) -> Path:
        return source / "references" / "rules-demo-service.md"

    def test_identical_packs_have_no_differences(self) -> None:
        result = self.diff(None)
        self.assertEqual(([], [], [], []), (result["added"], result["removed"], result["changed"], result["profiles_changed"]))
        self.assertEqual(("demo", "1.0.0", "1.0.0"), (result["pack"], result["from_version"], result["to_version"]))

    def test_added_removed_and_changed_rules(self) -> None:
        def mutate(source: Path) -> None:
            rules = self.rules_file(source)
            rules.write_text(
                "# Demo\n\n## SR9101 Demo endpoint naming\n\nChanged body text.\n\n## SR9103 Brand new\n\nnew rule\n",
                encoding="utf-8",
            )
        result = self.diff(mutate)
        self.assertEqual(["SR9103"], result["added"])
        self.assertEqual(["SR9102"], result["removed"])
        self.assertEqual(["SR9101"], result["changed"])
        self.assertEqual([], result["profiles_changed"])

    def test_whitespace_only_rewrites_do_not_count_as_changes(self) -> None:
        def mutate(source: Path) -> None:
            rules = self.rules_file(source)
            rules.write_text(rules.read_text(encoding="utf-8").replace("\n", "\r\n") + "\n\n", encoding="utf-8")
        self.assertEqual([], self.diff(mutate)["changed"])

    def test_profile_additions_removals_and_edits(self) -> None:
        def mutate(source: Path) -> None:
            profile = source / "references" / "profile-demo-backend.json"
            _edit_json(profile, lambda data: data.update(description="Changed."))
            extra = source / "references" / "profile-demo-extra.json"
            extra.write_text(json.dumps({
                "$schema": "../schemas/profile.schema.json", "id": "demo-extra", "description": "Extra.",
                "extends": ["go-tools"], "modules": ["demo-service"],
            }), encoding="utf-8")
            _edit_json(source / "rule-pack.json", lambda data: data["profiles"].update({"demo-extra": "references/profile-demo-extra.json"}))
        self.assertEqual(["demo-backend", "demo-extra"], self.diff(mutate)["profiles_changed"])

    def test_files_the_manifest_does_not_declare_are_not_read(self) -> None:
        result = self.diff(lambda source: (source / "NOTES.md").write_text("## SR9999 Not a rule\n\nignored\n", encoding="utf-8"))
        self.assertEqual([], result["added"])

    def test_different_pack_names_and_invalid_packs_are_refused(self) -> None:
        self.assertCode("RULE_PACK_INVALID", lambda: self.diff(
            lambda source: _edit_json(source / "rule-pack.json", lambda data: data.update(name="other"))))
        self.assertCode("RULE_PACK_INVALID", lambda: self.diff(
            lambda source: self.rules_file(source).write_text("## SR9101 A\n\na\n\n## SR9101 B\n\nb\n", encoding="utf-8")))

    def test_cli_prints_the_diff_as_json(self) -> None:
        old = self.pack_source()
        new = self.pack_source(lambda source: self.rules_file(source).write_text(
            self.rules_file(source).read_text(encoding="utf-8") + "\n## SR9104 Late\n\nlate\n", encoding="utf-8"))
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "pack-diff", "--from", str(old), "--to", str(new), "--standards-root", str(PLUGIN_ROOT)],
            cwd=self.tmp, capture_output=True, text=True, encoding="utf-8", check=False,
            env={**os.environ, "PYTHONUTF8": "1", "IDEV_STD_RELEASES_ROOT": str(self.releases_root)},
        )
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertEqual(["SR9104"], json.loads(completed.stdout)["added"])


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

    def test_bound_cwd_with_releases_root_does_not_dispatch(self) -> None:
        workspace = self.tmp / "bound"
        workspace.mkdir()
        (workspace / "standards.json").write_text(json.dumps({
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools"], "local_context": [], "exceptions": [],
            "standards_release": "0.19.0", "standards_revision": "a" * 40,
        }), encoding="utf-8")
        code, result = self.run_validate(RULE_PACK_FIXTURE, cwd=workspace, env={"IDEV_STD_RELEASES_ROOT": str(self.releases_root)})
        self.assertEqual(0, code, result)
        self.assertEqual("PASS", result["status"])


if __name__ == "__main__":
    unittest.main()
