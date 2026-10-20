from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
LOCATOR = (
    PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts" / "runtime_locator.py"
)
RESOLVER = PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
STARTUP_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "startup-session-cases.json"
RELEASES_ROOT_CASES = Path(__file__).resolve().parent / "fixtures" / "releases-root-cases.json"


class RuntimeLocatorCliTests(unittest.TestCase):
    def test_resolver_rejects_natural_language_task_before_collection_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            completed = subprocess.run(
                [sys.executable, str(RESOLVER), "load", "--delivery", "semantic",
                 "--workspace", str(root), "--task", "修复 export 对 Git ignored/untracked target",
                 "--releases-root", str(root / "missing-releases"), "--consumer-mode"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
            )
            self.assertEqual(2, completed.returncode, completed.stdout + completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertEqual("TASK_CLASS_UNSAFE_UNKNOWN", payload["code"])
            self.assertIn("natural-language request", payload["message"])

    def test_startup_golden_limits_locator_and_stops_selection_conflict(self) -> None:
        cases = json.loads(STARTUP_FIXTURE.read_text(encoding="utf-8"))["cases"]
        for case in cases:
            with self.subTest(case=case["id"]):
                self.assertLessEqual(case["events"]["locator"], 1)
                self.assertEqual(0, case["same_class_retries"])
        conflict = next(case for case in cases if case["id"] == "entrypoint-selection-conflict")
        self.assertEqual("STANDARDS_SELECTION_CONFLICT", conflict["stable_error"])
        self.assertEqual(0, conflict["events"]["probe"])
        self.assertEqual(0, conflict["events"]["load"])
        self.assertEqual(1, len(conflict["recovery_actions"]))

    def test_shallow_fixed_adapter_path_selects_without_parent_index_assumptions(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            releases = root / "releases"
            releases.mkdir()
            plugin, revision = self.create_runtime(releases)
            workspace = self.create_workspace(root, "0.10.0", revision)
            shallow = root / "bootstrap" / "runtime_locator.py"
            shallow.parent.mkdir()
            shutil.copy2(LOCATOR, shallow)

            completed = subprocess.run(
                [sys.executable, str(shallow), "select", "--workspace", str(workspace),
                 "--releases-root", str(releases)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
            )
            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertEqual(str(plugin.resolve()), payload["plugin_root"])
            self.assertTrue(payload["dispatch_required"])

    def test_shallow_fixed_adapter_without_root_returns_stable_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            workspace.mkdir()
            shallow = root / "bootstrap" / "runtime_locator.py"
            shallow.parent.mkdir()
            shutil.copy2(LOCATOR, shallow)
            environment = os.environ.copy()
            environment.pop("IDEV_STD_RELEASES_ROOT", None)
            environment.pop("INHERE_DEV_STANDARDS_ROOT", None)

            completed = subprocess.run(
                [sys.executable, str(shallow), "select", "--workspace", str(workspace)],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                env=environment, check=False,
            )
            self.assertEqual(2, completed.returncode, completed.stdout + completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertEqual("STANDARDS_RELEASES_ROOT_MISSING", payload["error"]["code"])

    def create_runtime(self, root: Path, release: str = "0.10.0") -> tuple[Path, str]:
        repository = root / release
        plugin = repository / "plugins" / "inhere-dev-standards"
        (plugin / ".codex-plugin").mkdir(parents=True)
        (plugin / "skills" / "inhere-load-standards" / "scripts").mkdir(parents=True)
        (plugin / ".codex-plugin" / "plugin.json").write_text(
            json.dumps({"name": "inhere-dev-standards", "version": release}),
            encoding="utf-8",
        )
        (plugin / "standards-catalog.json").write_text(
            json.dumps({"plugin_version": release}), encoding="utf-8"
        )
        (plugin / "skills" / "inhere-load-standards" / "SKILL.md").write_text(
            "# loader\n", encoding="utf-8"
        )
        (plugin / "skills" / "inhere-load-standards" / "scripts" / "standards.py").write_text(
            "import json, os, sys\n"
            "print(json.dumps({'target_argv': sys.argv[1:], "
            "'marker': os.environ.get('IDEV_STD_DISPATCHED_PLUGIN_ROOT')}))\n",
            encoding="utf-8",
        )
        (plugin / "skills" / "inhere-load-standards" / "scripts" / "trusted_launcher.py").write_text(
            "print('trusted')\n", encoding="utf-8"
        )
        subprocess.run(["git", "init", "-q"], cwd=repository, check=True)
        subprocess.run(["git", "config", "user.email", "fixture@example.invalid"], cwd=repository, check=True)
        subprocess.run(["git", "config", "user.name", "Fixture"], cwd=repository, check=True)
        subprocess.run(["git", "add", "."], cwd=repository, check=True)
        subprocess.run(["git", "commit", "-qm", "fixture"], cwd=repository, check=True)
        revision = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repository, check=True,
            capture_output=True, text=True,
        ).stdout.strip()
        return plugin, revision

    def create_workspace(self, root: Path, release: str, revision: str) -> Path:
        workspace = root / "workspace"
        workspace.mkdir()
        (workspace / "standards.json").write_text(
            json.dumps({
                "$schema": "inhere-dev-standards://workspace-manifest/v1",
                "profiles": ["go-tools"],
                "local_context": ["workspace.md"],
                "exceptions": [],
                "standards_release": release,
                "standards_revision": revision,
            }),
            encoding="utf-8",
        )
        return workspace

    def run_locator(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(LOCATOR), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            check=False,
        )

    def test_bound_workspace_selects_pinned_runtime_from_collection_root(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            releases = root / "releases"
            releases.mkdir()
            plugin, revision = self.create_runtime(releases)
            workspace = self.create_workspace(root, "0.10.0", revision)

            completed = self.run_locator(
                "select", "--workspace", str(workspace), "--releases-root", str(releases),
                "--entry", "universal",
            )

            self.assertEqual(0, completed.returncode, completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertEqual("SELECTED", payload["status"])
            self.assertEqual(
                "inhere-dev-standards://runtime-selection/v1", payload["selection_contract"]
            )
            self.assertEqual("1.0.0", payload["bootstrap_adapter_version"])
            self.assertEqual("workspace-release-pin", payload["selection_source"])
            self.assertEqual("0.10.0", payload["standards_release"])
            self.assertEqual(revision, payload["standards_revision_pin"])
            self.assertEqual(str(plugin.resolve()), payload["plugin_root"])
            self.assertTrue(payload["loader_skill_path"].endswith("SKILL.md"))
            self.assertTrue(payload["trusted_launcher_path"].endswith("trusted_launcher.py"))

    def test_unbound_collection_consumer_requires_an_explicit_release(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            releases = root / "releases"
            releases.mkdir()
            workspace = root / "workspace"
            workspace.mkdir()

            completed = self.run_locator(
                "select", "--workspace", str(workspace), "--releases-root", str(releases),
            )

            self.assertEqual(2, completed.returncode)
            payload = json.loads(completed.stdout)
            self.assertEqual("ERROR", payload["status"])
            self.assertEqual("STANDARDS_RELEASE_PIN_REQUIRED", payload["error"]["code"])

    def test_outer_probe_keeps_unbound_baseline_semantics_in_collection_mode(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            releases = root / "releases"
            releases.mkdir()
            workspace = root / "workspace"
            workspace.mkdir()
            environment = os.environ.copy()
            environment["IDEV_STD_RELEASES_ROOT"] = str(releases)
            environment.pop("INHERE_DEV_STANDARDS_ROOT", None)

            completed = subprocess.run(
                [sys.executable, str(RESOLVER), "probe", "--workspace", str(workspace)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=environment,
                check=False,
            )

            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertEqual("UNBOUND", payload["binding_status"])
            self.assertEqual("BASELINE", payload["action"])

    def test_probe_dispatches_to_pinned_target_with_exact_root_projection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            releases = root / "releases"
            releases.mkdir()
            plugin, revision = self.create_runtime(releases)
            workspace = self.create_workspace(root, "0.10.0", revision)
            environment = os.environ.copy()
            environment["IDEV_STD_RELEASES_ROOT"] = str(releases)
            environment["INHERE_DEV_STANDARDS_ROOT"] = str(root / "stale-exact-root")

            completed = subprocess.run(
                [sys.executable, str(RESOLVER), "probe", "--workspace", str(workspace)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=environment,
                check=False,
            )

            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertEqual(
                ["probe", "--workspace", str(workspace), "--standards-root", str(plugin.resolve())],
                payload["target_argv"],
            )
            self.assertEqual(str(plugin.resolve()), payload["marker"])

    def test_selection_errors_are_stable_and_do_not_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            releases = root / "releases"
            releases.mkdir()
            plugin, revision = self.create_runtime(releases)
            workspace = self.create_workspace(root, "0.10.0", revision)

            cases = [
                (
                    ["select", "--workspace", str(workspace), "--releases-root", str(releases),
                     "--release", "0.10.0", "--standards-root", str(plugin)],
                    "STANDARDS_SELECTION_CONFLICT",
                ),
                (
                    ["select", "--workspace", str(workspace), "--releases-root", str(releases),
                     "--expected-revision", "b" * 40],
                    "SESSION_FINGERPRINT_CHANGED",
                ),
                (
                    ["select", "--workspace", str(workspace), "--releases-root", str(root / "missing")],
                    "STANDARDS_RELEASES_ROOT_MISSING",
                ),
            ]
            for arguments, code in cases:
                with self.subTest(code=code):
                    completed = self.run_locator(*arguments)
                    self.assertEqual(2, completed.returncode)
                    payload = json.loads(completed.stdout)
                    self.assertEqual(code, payload["error"]["code"])
                    self.assertEqual("ERROR", payload["status"])

    def test_collection_environment_wins_over_stale_exact_environment(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            releases = root / "releases"
            releases.mkdir()
            plugin, revision = self.create_runtime(releases)
            workspace = self.create_workspace(root, "0.10.0", revision)
            environment = os.environ.copy()
            environment["IDEV_STD_RELEASES_ROOT"] = str(releases)
            environment["INHERE_DEV_STANDARDS_ROOT"] = str(root / "missing-exact")

            completed = self.run_locator("select", "--workspace", str(workspace), env=environment)

            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertEqual("workspace-release-pin", payload["selection_source"])
            self.assertEqual(str(plugin.resolve()), payload["plugin_root"])

    def test_missing_and_malformed_workspace_pins_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            releases = root / "releases"
            releases.mkdir()
            self.create_runtime(releases)
            workspace = root / "workspace"
            workspace.mkdir()
            manifest = workspace / "standards.json"
            cases = [
                ({"$schema": "inhere-dev-standards://workspace-manifest/v1"},
                 "STANDARDS_RELEASE_PIN_REQUIRED"),
                ({"$schema": "inhere-dev-standards://workspace-manifest/v1",
                  "standards_release": "release-v0.10.0"}, "WORKSPACE_MANIFEST_INVALID"),
            ]
            for payload, code in cases:
                with self.subTest(code=code):
                    manifest.write_text(json.dumps(payload), encoding="utf-8")
                    completed = self.run_locator(
                        "select", "--workspace", str(workspace), "--releases-root", str(releases)
                    )
                    self.assertEqual(2, completed.returncode)
                    self.assertEqual(code, json.loads(completed.stdout)["error"]["code"])

    def test_locator_is_hermetic_when_copied_to_an_empty_adapter_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            releases = root / "releases"
            releases.mkdir()
            _, revision = self.create_runtime(releases)
            workspace = self.create_workspace(root, "0.10.0", revision)
            adapter = root / "adapter" / "runtime_locator.py"
            adapter.parent.mkdir()
            shutil.copy2(LOCATOR, adapter)
            arbitrary_cwd = root / "arbitrary-cwd"
            arbitrary_cwd.mkdir()
            environment = os.environ.copy()
            environment.pop("PYTHONPATH", None)

            completed = subprocess.run(
                [sys.executable, str(adapter), "select", "--workspace", str(workspace),
                 "--releases-root", str(releases)],
                cwd=arbitrary_cwd,
                env=environment,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )

            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            self.assertEqual("SELECTED", json.loads(completed.stdout)["status"])

    def test_doctor_projects_workspace_selection_to_target_exact_root(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            releases = root / "releases"
            releases.mkdir()
            plugin, revision = self.create_runtime(releases)
            workspace = self.create_workspace(root, "0.10.0", revision)
            environment = os.environ.copy()
            environment["IDEV_STD_RELEASES_ROOT"] = str(releases)

            completed = subprocess.run(
                [sys.executable, str(RESOLVER), "doctor", "--consumer", "--workspace", str(workspace)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=environment,
                check=False,
            )

            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertEqual(
                ["doctor", "--consumer", "--standards-root", str(plugin.resolve())],
                payload["target_argv"],
            )

    def test_collection_init_apply_requires_preview_revision_before_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            releases = root / "releases"
            releases.mkdir()
            self.create_runtime(releases)
            workspace = root / "workspace"
            workspace.mkdir()
            environment = os.environ.copy()
            environment["IDEV_STD_RELEASES_ROOT"] = str(releases)

            completed = subprocess.run(
                [sys.executable, str(RESOLVER), "init", "--workspace", str(workspace),
                 "--profile", "go-tools", "--release", "0.10.0", "--apply"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=environment,
                check=False,
            )

            self.assertEqual(2, completed.returncode)
            self.assertEqual("SESSION_VERIFICATION_INVALID", json.loads(completed.stdout)["code"])
            self.assertEqual([], list(workspace.iterdir()))

    def test_collection_init_projects_only_supported_arguments_after_revision_compare(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            releases = root / "releases"
            releases.mkdir()
            plugin, revision = self.create_runtime(releases)
            workspace = root / "workspace"
            workspace.mkdir()
            environment = os.environ.copy()
            environment["IDEV_STD_RELEASES_ROOT"] = str(releases)

            completed = subprocess.run(
                [sys.executable, str(RESOLVER), "init", "--workspace", str(workspace),
                 "--profile", "go-tools", "--release", "0.10.0",
                 "--expected-revision", revision, "--apply", "--consumer-mode"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=environment,
                check=False,
            )

            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertEqual(
                ["init", "--workspace", str(workspace), "--profile", "go-tools", "--apply",
                 "--consumer-mode", "--standards-root", str(plugin.resolve())],
                payload["target_argv"],
            )

    def test_outer_source_dispatches_real_immutable_010_doctor(self) -> None:
        legacy = Path(
            os.environ.get(
                "IDEV_STD_IMMUTABLE_010_ROOT",
                r"C:\idev\runtime\idev-std-releases\release-v0.10.0",
            )
        )
        if not (legacy / ".git").is_dir():
            self.skipTest("immutable 0.10 runtime fixture is unavailable")
        revision = subprocess.run(
            ["git", "-C", str(legacy), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            releases = root / "releases"
            releases.mkdir()
            target = releases / "0.10.0"
            subprocess.run(
                ["git", "clone", "--no-local", "--quiet", str(legacy), str(target)], check=True
            )
            subprocess.run(
                ["git", "checkout", "--detach", "--quiet", revision], cwd=target, check=True
            )
            workspace = self.create_workspace(root, "0.10.0", revision)
            (workspace / "workspace.md").write_text("# fixture\n", encoding="utf-8")
            manifest = json.loads((workspace / "standards.json").read_text(encoding="utf-8"))
            manifest["profiles"] = ["ai-workspace"]
            (workspace / "standards.json").write_text(json.dumps(manifest), encoding="utf-8")
            environment = os.environ.copy()
            environment["IDEV_STD_RELEASES_ROOT"] = str(releases)

            completed = subprocess.run(
                [sys.executable, str(RESOLVER), "doctor", "--consumer", "--workspace", str(workspace)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=environment,
                check=False,
            )

            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertEqual("PASS", payload["status"])
            self.assertEqual(revision, payload["standards_revision"])
            root_check = next(item for item in payload["checks"] if item["name"] == "standards_root")
            self.assertEqual(
                str((target / "plugins" / "inhere-dev-standards").resolve()), root_check["detail"]
            )


    def _locator_module(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("runtime_locator_under_test", LOCATOR)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        self.addCleanup(sys.modules.pop, spec.name, None)
        spec.loader.exec_module(module)
        return module

    def test_default_releases_root_matches_the_shared_fallback_table(self) -> None:
        module = self._locator_module()
        for case in json.loads(RELEASES_ROOT_CASES.read_text(encoding="utf-8"))["cases"]:
            with self.subTest(case=case["name"]), tempfile.TemporaryDirectory() as directory:
                tmp = Path(directory).resolve().as_posix()
                expand = lambda text: text.replace("{tmp}", tmp)  # noqa: E731
                for relative in case.get("dirs", []):
                    (Path(tmp) / relative).mkdir(parents=True)
                for relative, body in case.get("files", {}).items():
                    path = Path(tmp) / relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(expand(json.dumps(body)), encoding="utf-8")
                home = str(Path(tmp) / "home")
                environment = {"HOME": home, "USERPROFILE": home}
                environment.update({key: expand(value) for key, value in case["env"].items()})
                with mock.patch.dict(os.environ, environment, clear=True):
                    if case["expect"].get("error"):
                        with self.assertRaises(module.LocatorError):
                            module.default_releases_root(expand(case.get("flag", "")) or None)
                        continue
                    root, source = module.default_releases_root(expand(case.get("flag", "")) or None)
                self.assertEqual(os.path.normpath(expand(case["expect"]["root"])), root)
                self.assertEqual(case["expect"]["source"], source)

    def test_built_in_default_only_counts_while_the_directory_exists(self) -> None:
        module = self._locator_module()
        with tempfile.TemporaryDirectory() as directory:
            home = str(Path(directory) / "home")
            with mock.patch.dict(os.environ, {"HOME": home, "USERPROFILE": home}, clear=True):
                self.assertIsNone(module.default_releases_root())

    def test_select_finds_the_pinned_release_under_the_global_home_without_environment(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root / "home"
            releases = home / ".idevstd" / "releases"
            releases.mkdir(parents=True)
            plugin, revision = self.create_runtime(releases)
            workspace = self.create_workspace(root, "0.10.0", revision)
            environment = {
                key: value for key, value in os.environ.items()
                if not key.startswith("IDEV_STD_") and key != "INHERE_DEV_STANDARDS_ROOT"
            }
            environment.update({"HOME": str(home), "USERPROFILE": str(home)})

            completed = self.run_locator("select", "--workspace", str(workspace), env=environment)

            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertEqual("workspace-release-pin", payload["selection_source"])
            self.assertEqual(str(plugin.resolve()), payload["plugin_root"])

    def test_exact_root_environment_disables_the_global_home_default(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root / "home"
            releases = home / ".idevstd" / "releases"
            releases.mkdir(parents=True)
            plugin, revision = self.create_runtime(releases)
            workspace = self.create_workspace(root, "0.10.0", revision)
            environment = {
                key: value for key, value in os.environ.items() if not key.startswith("IDEV_STD_")
            }
            environment.update({
                "HOME": str(home), "USERPROFILE": str(home),
                "INHERE_DEV_STANDARDS_ROOT": str(plugin),
            })

            completed = self.run_locator("select", "--workspace", str(workspace), env=environment)

            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            self.assertEqual("exact-environment", json.loads(completed.stdout)["selection_source"])


    def test_select_passes_catalog_capabilities_through(self) -> None:
        cases = {
            "declared": (["pin", "pack-diff"], ["pin", "pack-diff"]),
            "absent": (None, []),
            "malformed": ("pin", []),
            "bad name": (["Pin"], []),
            "duplicates collapse": (["pin", "pin"], ["pin"]),
        }
        for label, (declared, expected) in cases.items():
            with self.subTest(case=label), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                releases = root / "releases"
                releases.mkdir()
                plugin, _ = self.create_runtime(releases)
                if declared is not None:
                    catalog = plugin / "standards-catalog.json"
                    document = json.loads(catalog.read_text(encoding="utf-8"))
                    document["capabilities"] = declared
                    catalog.write_text(json.dumps(document), encoding="utf-8")
                    subprocess.run(["git", "commit", "-qam", "capabilities"], cwd=plugin.parents[1], check=True)
                completed = self.run_locator(
                    "select", "--workspace", str(root), "--releases-root", str(releases), "--release", "0.10.0",
                )
                self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
                self.assertEqual(expected, json.loads(completed.stdout)["capabilities"])


if __name__ == "__main__":
    unittest.main()
