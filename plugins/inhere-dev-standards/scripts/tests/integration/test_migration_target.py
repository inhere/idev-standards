from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ._support import (
    PLUGIN_ROOT,
    RESOLVER,
    consumer_environment,
    create_legacy_release,
    create_modern_release,
    run_json,
    write_workspace_pin,
)

LOCATOR = RESOLVER.parent / "runtime_locator.py"
RESOLVER_RELATIVE = RESOLVER.relative_to(PLUGIN_ROOT)
LOCATOR_RELATIVE = LOCATOR.relative_to(PLUGIN_ROOT)


class MigrationTargetTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.base = Path(self._directory.name).resolve()
        self.releases = self.base / "releases"
        self.releases.mkdir()
        self.legacy_plugin, self.legacy_revision = create_legacy_release(self.releases)
        self.modern_plugin, self.modern_revision = create_modern_release(self.releases)
        self.workspace = self.base / "workspace"
        write_workspace_pin(self.workspace, "1.0.0", self.legacy_revision)
        (self.workspace / "workspace.md").write_text("# workspace\n", encoding="utf-8")
        self.environment = consumer_environment(self.releases, self.base / "home")

    def select(self, *arguments: str) -> tuple[int, dict[str, object]]:
        return run_json(
            self.modern_plugin / LOCATOR_RELATIVE,
            ["select", "--workspace", str(self.workspace), *arguments],
            self.environment,
        )

    def init_preview(self, *arguments: str) -> tuple[int, dict[str, object]]:
        return run_json(
            self.modern_plugin / RESOLVER_RELATIVE,
            ["init", "--workspace", str(self.workspace), "--profile", "ai-workspace", "--consumer-mode", *arguments],
            self.environment,
        )

    def test_legacy_pinned_workspace_selects_the_modern_target(self) -> None:
        code, payload = self.select("--migration-target", "--release", "9.1.0", "--command-mode", "pin")
        self.assertEqual(0, code, payload)
        self.assertEqual("migration-target", payload["selection_source"])
        self.assertEqual("9.1.0", payload["standards_release"])
        self.assertEqual(str(self.modern_plugin.resolve()), payload["plugin_root"])
        self.assertEqual(self.legacy_revision, payload["standards_revision_pin"])
        self.assertIn("migration-target", payload["capabilities"])

    def test_target_revision_is_still_compared_when_expected(self) -> None:
        code, payload = self.select(
            "--migration-target", "--release", "9.1.0", "--command-mode", "init",
            "--expected-revision", self.modern_revision,
        )
        self.assertEqual(0, code, payload)
        code, payload = self.select(
            "--migration-target", "--release", "9.1.0", "--command-mode", "init",
            "--expected-revision", self.legacy_revision,
        )
        self.assertEqual(2, code)
        self.assertEqual("SESSION_FINGERPRINT_CHANGED", payload["error"]["code"])

    def test_the_target_release_must_match_the_requested_version(self) -> None:
        code, payload = self.select("--migration-target", "--release", "9.2.0", "--command-mode", "pin")
        self.assertEqual(2, code)
        self.assertEqual("ERROR", payload["status"])
        self.assertEqual("STANDARDS_RUNTIME_NOT_FOUND", payload["error"]["code"])

    def test_other_commands_and_modes_reject_the_flag(self) -> None:
        for label, arguments in {
            "load": ["--migration-target", "--release", "9.1.0", "--command-mode", "load"],
            "default mode": ["--migration-target", "--release", "9.1.0"],
            "no release": ["--migration-target", "--command-mode", "pin"],
            "exact root": [
                "--migration-target", "--release", "9.1.0", "--command-mode", "pin",
                "--standards-root", str(self.modern_plugin),
            ],
        }.items():
            with self.subTest(case=label):
                code, payload = self.select(*arguments)
                self.assertEqual(2, code, payload)
                self.assertEqual("STANDARDS_SELECTION_CONFLICT", payload["error"]["code"])

    def test_trusted_entry_cannot_use_migration_target(self) -> None:
        code, payload = self.select(
            "--migration-target", "--release", "9.1.0", "--command-mode", "pin", "--entry", "trusted",
        )
        self.assertEqual(2, code, payload)
        self.assertEqual("STANDARDS_SELECTION_CONFLICT", payload["error"]["code"])

    def test_user_scope_selection_ignores_the_workspace_pin_but_keeps_target_checks(self) -> None:
        code, payload = self.select("--user-scope", "--command-mode", "skill-shims", "--release", "9.1.0")
        self.assertEqual(0, code, payload)
        self.assertEqual("UNBOUND", payload["binding_status"])
        self.assertEqual("explicit-release", payload["selection_source"])
        self.assertEqual("9.1.0", payload["standards_release"])
        self.assertEqual(str(self.modern_plugin.resolve()), payload["plugin_root"])
        code, payload = self.select("--user-scope", "--command-mode", "skill-shims", "--release", "9.2.0")
        self.assertEqual(2, code, payload)
        self.assertEqual("STANDARDS_RUNTIME_NOT_FOUND", payload["error"]["code"])
        code, payload = self.select(
            "--user-scope", "--command-mode", "skill-shims", "--release", "9.1.0",
            "--expected-revision", self.legacy_revision,
        )
        self.assertEqual(2, code, payload)
        self.assertEqual("SESSION_FINGERPRINT_CHANGED", payload["error"]["code"])

    def test_user_scope_flag_is_limited_to_skill_shims_with_a_release(self) -> None:
        for label, arguments in {
            "load": ["--user-scope", "--release", "9.1.0", "--command-mode", "load"],
            "no release": ["--user-scope", "--command-mode", "skill-shims"],
            "exact root": [
                "--user-scope", "--release", "9.1.0", "--command-mode", "skill-shims",
                "--standards-root", str(self.modern_plugin),
            ],
            "trusted": ["--user-scope", "--release", "9.1.0", "--command-mode", "skill-shims", "--entry", "trusted"],
        }.items():
            with self.subTest(case=label):
                code, payload = self.select(*arguments)
                self.assertEqual(2, code, payload)
                self.assertEqual("STANDARDS_SELECTION_CONFLICT", payload["error"]["code"])

    def test_ordinary_selection_still_requires_the_workspace_pin(self) -> None:
        code, payload = self.select()
        self.assertEqual(0, code, payload)
        self.assertEqual("workspace-release-pin", payload["selection_source"])
        self.assertEqual("1.0.0", payload["standards_release"])
        code, payload = self.select("--release", "9.1.0")
        self.assertEqual(2, code, payload)
        self.assertEqual("SESSION_FINGERPRINT_CHANGED", payload["error"]["code"])

    def test_load_and_resolve_still_require_the_pinned_release(self) -> None:
        for command in ("load", "resolve"):
            with self.subTest(command=command):
                code, payload = run_json(
                    self.modern_plugin / RESOLVER_RELATIVE,
                    [command, "--workspace", str(self.workspace), "--task", "explain",
                     "--release", "9.1.0", "--consumer-mode", "--agent", "claude"],
                    self.environment,
                )
                self.assertEqual(2, code, payload)
                self.assertEqual("SESSION_FINGERPRINT_CHANGED", payload["code"])

    def test_non_migration_commands_reject_the_flag_at_parse_time(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(self.modern_plugin / RESOLVER_RELATIVE), "load", "--workspace", str(self.workspace),
             "--task", "explain", "--migration-target"],
            capture_output=True, text=True, env=self.environment, check=False,
        )
        self.assertEqual(2, completed.returncode)
        self.assertIn("unrecognized arguments", completed.stderr)

    def test_init_dispatches_to_the_target_instead_of_failing_on_the_pin(self) -> None:
        # Without the flag the pin revision mismatch stops the dispatch before the target runs.
        code, payload = self.init_preview("--release", "9.1.0")
        self.assertEqual(2, code, payload)
        self.assertEqual("SESSION_FINGERPRINT_CHANGED", payload["code"])
        # With it the target Resolver runs and reaches its own init checks: the
        # existing manifest differs from the requested one.
        code, payload = self.init_preview("--release", "9.1.0", "--migration-target")
        self.assertEqual(2, code, payload)
        self.assertEqual("INIT_TARGET_CONFLICT", payload["code"])

    def test_init_with_the_flag_requires_a_release(self) -> None:
        code, payload = self.init_preview("--migration-target")
        self.assertEqual(2, code, payload)
        self.assertEqual("STANDARDS_SELECTION_CONFLICT", payload["code"])

    def test_dirty_target_is_refused_by_the_consumer_check(self) -> None:
        (self.modern_plugin / "extra.txt").write_text("dirty\n", encoding="utf-8")
        code, payload = self.init_preview("--release", "9.1.0", "--migration-target")
        self.assertEqual(2, code, payload)
        self.assertEqual("STANDARDS_DIRTY", payload["code"])

    def test_attached_target_is_refused_by_the_consumer_check(self) -> None:
        repository = self.modern_plugin.parents[1]
        subprocess.run(["git", "checkout", "--quiet", "-b", "attached"], cwd=repository, check=True)
        code, payload = self.init_preview("--release", "9.1.0", "--migration-target")
        self.assertEqual(2, code, payload)
        self.assertEqual("STANDARDS_RELEASE_REQUIRED", payload["code"])

    def test_migration_target_implies_the_consumer_check_without_the_flag(self) -> None:
        arguments = [
            "init", "--workspace", str(self.workspace), "--profile", "ai-workspace",
            "--release", "9.1.0", "--migration-target",
        ]
        (self.modern_plugin / "extra.txt").write_text("dirty\n", encoding="utf-8")
        code, payload = run_json(self.modern_plugin / RESOLVER_RELATIVE, arguments, self.environment)
        self.assertEqual((2, "STANDARDS_DIRTY"), (code, payload["code"]), payload)
        (self.modern_plugin / "extra.txt").unlink()
        subprocess.run(
            ["git", "checkout", "--quiet", "-b", "attached"], cwd=self.modern_plugin.parents[1], check=True,
        )
        code, payload = run_json(self.modern_plugin / RESOLVER_RELATIVE, arguments, self.environment)
        self.assertEqual((2, "STANDARDS_RELEASE_REQUIRED"), (code, payload["code"]), payload)

    def test_revision_mismatch_on_apply_is_refused(self) -> None:
        code, payload = self.init_preview(
            "--release", "9.1.0", "--migration-target", "--apply", "--pin-current-revision",
            "--expected-revision", self.legacy_revision,
        )
        self.assertEqual(2, code, payload)
        self.assertEqual("SESSION_FINGERPRINT_CHANGED", payload["code"])


if __name__ == "__main__":
    unittest.main()
