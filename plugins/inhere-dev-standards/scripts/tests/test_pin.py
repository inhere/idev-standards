"""``standards.py pin`` (E4): migrate, add a pack, swap profiles, and stay byte-equal to adopt."""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "integration"))
from _support import (  # noqa: E402
    PLUGIN_ROOT,
    RESOLVER,
    consumer_environment,
    create_legacy_release,
    create_modern_release,
    create_rule_pack_repo,
    run_json,
    write_workspace_pin,
)

RESOLVER_RELATIVE = RESOLVER.relative_to(PLUGIN_ROOT)
RELEASE_FLOW_SPEC = importlib.util.spec_from_file_location(
    "release_flow_for_pin_tests", PLUGIN_ROOT / "scripts" / "release_flow.py"
)
assert RELEASE_FLOW_SPEC and RELEASE_FLOW_SPEC.loader
release_flow = importlib.util.module_from_spec(RELEASE_FLOW_SPEC)
sys.modules[RELEASE_FLOW_SPEC.name] = release_flow
RELEASE_FLOW_SPEC.loader.exec_module(release_flow)

LEGACY_NOTE = "legacy note kept outside the block\n"


class PinTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.base = Path(self._directory.name).resolve()
        self.releases = self.base / "releases"
        self.releases.mkdir()
        self.legacy_plugin, self.legacy_revision = create_legacy_release(self.releases)
        self.modern_plugin, self.modern_revision = create_modern_release(self.releases)
        self.environment = consumer_environment(self.releases, self.base / "home")
        self.workspace = self.base / "workspace"
        write_workspace_pin(self.workspace, "1.0.0", self.legacy_revision)
        (self.workspace / "workspace.md").write_text("# workspace\n", encoding="utf-8")

    def write_legacy_entries(self, workspace: Path | None = None, *, agents: bool = True, claude: bool = True) -> None:
        workspace = workspace or self.workspace
        if agents:
            old = (self.legacy_plugin / "templates" / "AGENTS.bootstrap.md").read_bytes().strip()
            (workspace / "AGENTS.md").write_bytes(b"# Project\n\n" + old + b"\n\n" + LEGACY_NOTE.encode())
        if claude:
            old = (self.legacy_plugin / "templates" / "CLAUDE.bootstrap.md").read_bytes().strip()
            (workspace / "CLAUDE.md").write_bytes(b"intro\r\n\r\n" + old + b"\n\n" + LEGACY_NOTE.encode())

    def pin(self, *arguments: str, workspace: Path | None = None, plugin: Path | None = None):
        plugin = plugin or self.modern_plugin
        return run_json(
            plugin / RESOLVER_RELATIVE,
            ["pin", "--workspace", str(workspace or self.workspace), "--standards-root", str(plugin),
             "--consumer-mode", *arguments],
            self.environment,
        )

    def load(self, workspace: Path | None = None):
        return run_json(
            self.modern_plugin / RESOLVER_RELATIVE,
            ["load", "--workspace", str(workspace or self.workspace), "--task", "explain", "--agent", "claude",
             "--consumer-mode", "--standards-root", str(self.modern_plugin)],
            self.environment,
        )

    def manifest(self, workspace: Path | None = None) -> dict[str, object]:
        return json.loads(((workspace or self.workspace) / "standards.json").read_text(encoding="utf-8"))


class PinMigrationTests(PinTestCase):
    def test_preview_changes_nothing_and_reports_the_expected_revision(self) -> None:
        self.write_legacy_entries()
        before = {path.name: path.read_bytes() for path in self.workspace.iterdir()}
        code, result = self.pin("--release", "1.1.0")
        self.assertEqual(0, code, result)
        self.assertEqual("PREVIEW", result["status"])
        self.assertEqual(self.modern_revision, result["expected_revision"])
        self.assertEqual("1.0.0", result["before"]["standards_release"])
        self.assertEqual("1.1.0", result["after"]["standards_release"])
        self.assertEqual({"AGENTS.md": "UNCHANGED", "CLAUDE.md": "UPDATE"}, result["managed_blocks"])
        self.assertEqual(before, {path.name: path.read_bytes() for path in self.workspace.iterdir()})

    def test_legacy_pinned_copy_migrates_and_then_loads(self) -> None:
        self.write_legacy_entries()
        old_claude = (self.workspace / "CLAUDE.md").read_bytes()
        code, result = self.pin("--release", "1.1.0", "--expected-revision", self.modern_revision, "--apply")
        self.assertEqual(0, code, result)
        self.assertEqual("APPLIED", result["status"])
        manifest = self.manifest()
        self.assertEqual("1.1.0", manifest["standards_release"])
        self.assertEqual(self.modern_revision, manifest["standards_revision"])
        claude = (self.workspace / "CLAUDE.md").read_bytes()
        self.assertNotEqual(old_claude, claude)
        self.assertTrue(claude.startswith(b"intro\r\n\r\n"))
        self.assertTrue(claude.endswith(b"\n\n" + LEGACY_NOTE.encode()))
        self.assertTrue((self.workspace / "AGENTS.md").read_bytes().startswith(b"# Project\n\n"))
        code, loaded = self.load()
        self.assertEqual(0, code, loaded)
        self.assertEqual("BOUND", loaded["binding_status"])
        again_code, again = self.pin("--release", "1.1.0", "--expected-revision", self.modern_revision, "--apply")
        self.assertEqual((0, "UNCHANGED"), (again_code, again["status"]))

    def test_absent_entry_files_are_not_created_and_unmarked_ones_are_left_alone(self) -> None:
        (self.workspace / "AGENTS.md").write_text("no managed block here\n", encoding="utf-8")
        code, result = self.pin("--release", "1.1.0", "--expected-revision", self.modern_revision, "--apply")
        self.assertEqual(0, code, result)
        self.assertEqual({"AGENTS.md": "SKIPPED_NO_BLOCK", "CLAUDE.md": "SKIPPED_ABSENT"}, result["managed_blocks"])
        self.assertFalse((self.workspace / "CLAUDE.md").exists())
        self.assertEqual("no managed block here\n", (self.workspace / "AGENTS.md").read_text(encoding="utf-8"))

    def test_broken_markers_stop_before_anything_is_written(self) -> None:
        self.write_legacy_entries()
        broken = (self.workspace / "CLAUDE.md").read_bytes() + b"<!-- BEGIN INHERE DEV STANDARDS v:1 -->\n"
        (self.workspace / "CLAUDE.md").write_bytes(broken)
        before = self.manifest()
        code, result = self.pin("--release", "1.1.0", "--expected-revision", self.modern_revision, "--apply")
        self.assertEqual(2, code, result)
        self.assertEqual("INIT_TARGET_CONFLICT", result["code"])
        self.assertEqual(before, self.manifest())
        self.assertEqual(broken, (self.workspace / "CLAUDE.md").read_bytes())


class PinGuardTests(PinTestCase):
    def test_revision_and_release_guards(self) -> None:
        for label, arguments, code_name in (
            ("wrong revision", ["--release", "1.1.0", "--expected-revision", self.legacy_revision], "SESSION_FINGERPRINT_CHANGED"),
            ("apply needs revision", ["--release", "1.1.0", "--apply"], "SESSION_VERIFICATION_INVALID"),
            ("revision needs release", ["--expected-revision", "a" * 40], "SESSION_VERIFICATION_INVALID"),
            ("not the executing release", ["--release", "1.0.0"], "STANDARDS_RUNTIME_VERSION_MISMATCH"),
            ("no release and a different pin", ["--profile", "go-tools"], "STANDARDS_RUNTIME_VERSION_MISMATCH"),
        ):
            with self.subTest(case=label):
                code, result = self.pin(*arguments)
                self.assertEqual(2, code, result)
                self.assertEqual(code_name, result["code"])
        self.assertEqual("1.0.0", self.manifest()["standards_release"])

    def test_unbound_workspace_is_refused(self) -> None:
        empty = self.base / "empty"
        empty.mkdir()
        code, result = self.pin("--release", "1.1.0", workspace=empty)
        self.assertEqual(2, code, result)
        self.assertEqual("WORKSPACE_NOT_BOUND", result["code"])

    def test_dirty_and_attached_executing_releases_are_refused(self) -> None:
        (self.modern_plugin / "extra.txt").write_text("dirty\n", encoding="utf-8")
        code, result = self.pin("--release", "1.1.0")
        self.assertEqual((2, "STANDARDS_DIRTY"), (code, result["code"]))
        (self.modern_plugin / "extra.txt").unlink()
        import subprocess
        subprocess.run(["git", "checkout", "--quiet", "-b", "attached"], cwd=self.modern_plugin.parents[1], check=True)
        code, result = self.pin("--release", "1.1.0")
        self.assertEqual((2, "STANDARDS_RELEASE_REQUIRED"), (code, result["code"]))

    def test_resolver_origin_must_match_the_standards_root(self) -> None:
        code, result = run_json(
            self.modern_plugin / RESOLVER_RELATIVE,
            ["pin", "--workspace", str(self.workspace), "--standards-root", str(self.legacy_plugin)],
            self.environment,
        )
        self.assertEqual((2, "STANDARDS_RELEASE_REQUIRED"), (code, result["code"]))


class PinProfileAndPackTests(PinTestCase):
    def setUp(self) -> None:
        super().setUp()
        _, self.pack_revision = create_rule_pack_repo(self.releases)
        self.pack_pin = {"name": "demo", "release": "1.0.0", "revision": self.pack_revision}
        self.current = self.base / "current"
        write_workspace_pin(self.current, "1.1.0", self.modern_revision, ["ai-workspace", "go-tools"])
        (self.current / "workspace.md").write_text("# workspace\n", encoding="utf-8")

    def add_pack(self) -> None:
        manifest = self.manifest(self.current)
        manifest["rule_pack"] = self.pack_pin
        manifest["profiles"] = ["ai-workspace", "go-tools", "demo:demo-backend"]
        (self.current / "standards.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    def test_migration_can_add_a_pack_and_its_profile_in_one_step(self) -> None:
        code, result = self.pin(
            "--release", "1.1.0", "--expected-revision", self.modern_revision, "--rule-pack", "demo@1.0.0",
            "--profile", "demo:demo-backend", "--apply",
        )
        self.assertEqual(0, code, result)
        manifest = self.manifest()
        self.assertEqual(["ai-workspace", "demo:demo-backend"], manifest["profiles"])
        self.assertEqual(self.pack_pin, manifest["rule_pack"])
        code, loaded = self.load()
        self.assertEqual(0, code, loaded)

    def test_pack_profiles_replace_pack_profiles_and_keep_core(self) -> None:
        self.add_pack()
        code, result = self.pin("--profile", "demo:demo-backend", workspace=self.current)
        self.assertEqual(0, code, result)
        self.assertEqual(["ai-workspace", "go-tools", "demo:demo-backend"], result["after"]["profiles"])

    def test_core_only_profiles_replace_core_and_keep_pack_profiles(self) -> None:
        self.add_pack()
        code, result = self.pin("--profile", "go-tools", workspace=self.current)
        self.assertEqual(0, code, result)
        self.assertEqual(["go-tools", "demo:demo-backend"], result["after"]["profiles"])

    def test_unknown_pack_profile_and_missing_pack_are_refused(self) -> None:
        code, result = self.pin(
            "--release", "1.1.0", "--rule-pack", "demo@1.0.0", "--profile", "demo:nope", workspace=self.workspace,
        )
        self.assertEqual((2, "RULE_PACK_INVALID"), (code, result["code"]))
        code, result = self.pin("--release", "1.1.0", "--rule-pack", "demo@9.9.9", "--profile", "demo:demo-backend")
        self.assertEqual((2, "RULE_PACK_MISSING"), (code, result["code"]))
        self.assertNotIn("rule_pack", self.manifest())

    def test_pack_profile_without_a_pack_is_refused(self) -> None:
        code, result = self.pin("--release", "1.1.0", "--profile", "demo:demo-backend")
        self.assertEqual((2, "PROFILE_INVALID"), (code, result["code"]))


class PinAdoptEquivalenceTests(PinTestCase):
    """The same input must produce the same bytes through pin and through release_flow adopt."""

    def adopt_blocks(self, workspace: Path) -> dict[str, bytes]:
        context = types.SimpleNamespace(runtime_dir=lambda: self.modern_plugin.parents[1])
        plan = release_flow._plan_managed_blocks(context, workspace)
        return {entry: item["after"] for entry, item in plan.items() if "after" in item}

    def assert_blocks_equal(self, workspace: Path, expected: dict[str, bytes]) -> None:
        self.assertTrue(expected)
        for entry, payload in expected.items():
            self.assertEqual(payload, (workspace / entry).read_bytes(), entry)

    def copy_with_raw(self, name: str, raw: str) -> Path:
        copy = self.base / name
        shutil.copytree(self.workspace, copy)
        (copy / "standards.json").write_text(raw, encoding="utf-8")
        return copy

    def test_release_only_pin_matches_adopt_for_varied_manifest_formatting(self) -> None:
        self.write_legacy_entries()
        base = self.manifest()
        for label, raw in {
            "two space": json.dumps(base, indent=2) + "\n",
            "four space": json.dumps(base, indent=4) + "\n",
            "no trailing newline": json.dumps(base, indent=2),
            "revision missing": json.dumps({k: v for k, v in base.items() if k != "standards_revision"}, indent=2) + "\n",
        }.items():
            with self.subTest(case=label):
                workspace = self.copy_with_raw(f"ws-{label.replace(' ', '-')}", raw)
                expected_manifest = release_flow._pin_manifest_text(raw, "1.1.0", self.modern_revision)
                expected_blocks = self.adopt_blocks(workspace)
                code, result = self.pin(
                    "--release", "1.1.0", "--expected-revision", self.modern_revision, "--apply", workspace=workspace,
                )
                self.assertEqual(0, code, result)
                self.assertEqual(expected_manifest.encode("utf-8"), (workspace / "standards.json").read_bytes())
                self.assert_blocks_equal(workspace, expected_blocks)

    def test_extended_pin_matches_adopt_with_rule_pack_and_profiles(self) -> None:
        self.write_legacy_entries()
        _, pack_revision = create_rule_pack_repo(self.releases)
        raw = json.dumps(self.manifest(), indent=4, ensure_ascii=False) + "\n"
        workspace = self.copy_with_raw("ws-extended", raw)
        pack = {"name": "demo", "release": "1.0.0", "revision": pack_revision}
        after = {
            "standards_release": "1.1.0", "standards_revision": self.modern_revision,
            "rule_pack": pack, "profiles": ["ai-workspace", "demo:demo-backend"],
        }
        expected_manifest = release_flow._render_manifest_json(raw, after)
        expected_blocks = self.adopt_blocks(workspace)
        code, result = self.pin(
            "--release", "1.1.0", "--expected-revision", self.modern_revision, "--rule-pack", "demo@1.0.0",
            "--profile", "ai-workspace", "--profile", "demo:demo-backend", "--apply", workspace=workspace,
        )
        self.assertEqual(0, code, result)
        self.assertEqual(expected_manifest.encode("utf-8"), (workspace / "standards.json").read_bytes())
        self.assert_blocks_equal(workspace, expected_blocks)


if __name__ == "__main__":
    unittest.main()
