from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath, PureWindowsPath
from unittest import mock


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
REPOSITORY_ROOT = PLUGIN_ROOT.parents[1]
SCRIPT = PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts" / "universal_skill_shims.py"
SPEC = importlib.util.spec_from_file_location("universal_skill_shims_tested", SCRIPT)
assert SPEC and SPEC.loader
shims = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = shims
SPEC.loader.exec_module(shims)

SCRIPTS = PLUGIN_ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from schema_validator import SchemaValidationError, validate_instance


FIXTURE_PARENT = REPOSITORY_ROOT / "tmp" / "idev-std" / "universal-agent-adapter" / "fixtures"


def _tree_digest(root: Path) -> str:
    digest = hashlib.sha256()
    if not root.exists():
        return "absent"
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix()):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(relative)
        if path.is_symlink():
            digest.update(b"symlink")
        elif path.is_file():
            digest.update(path.read_bytes())
        else:
            digest.update(b"directory")
    return digest.hexdigest()


class UniversalSkillShimGenerationTests(unittest.TestCase):
    def test_generated_shim_is_minimal_and_deterministic(self) -> None:
        first = shims.render_shim(PLUGIN_ROOT)
        second = shims.render_shim(PLUGIN_ROOT)
        self.assertEqual(first, second)
        text = first.decode("utf-8")
        self.assertIn("name: inhere-load-standards", text)
        self.assertIn("discovery-only shim", text)
        self.assertNotIn("inhere-doc-workflow", text)
        self.assertNotIn("inhere-run-supmode", text)
        self.assertNotIn("rules-router-gates.md", text)
        self.assertNotIn(str(PLUGIN_ROOT), text)

    def test_discovery_description_is_short_independent_and_intent_complete(self) -> None:
        template = (PLUGIN_ROOT / "templates" / "UNIVERSAL.skill-shim.md").read_text(encoding="utf-8")
        rendered = shims.render_shim(PLUGIN_ROOT).decode("utf-8")
        loader = (PLUGIN_ROOT / "skills" / "inhere-load-standards" / "SKILL.md").read_text(encoding="utf-8")
        loader_description = next(
            line.removeprefix("description: ")
            for line in loader.splitlines()
            if line.startswith("description: ")
        )
        self.assertNotIn(loader_description, template)
        self.assertNotIn(loader_description, rendered)
        for trigger in ("standards.json", "IDEV-STD", "init", "probe", "doctor", "binding", "Loader", "runtime"):
            with self.subTest(trigger=trigger):
                self.assertIn(trigger, rendered)
        self.assertIn("Inhere path alone does not trigger strict resolve", rendered)

    def test_discovery_shim_does_not_duplicate_loader_response_or_reference_contracts(self) -> None:
        text = shims.render_shim(PLUGIN_ROOT).decode("utf-8")
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        template = (PLUGIN_ROOT / "templates" / "UNIVERSAL.skill-shim.md").read_text(encoding="utf-8")
        template_normalized = template.replace("\r\n", "\n").replace("\r", "\n")
        self.assertLessEqual(len(template_normalized), 500)
        self.assertLessEqual(len(template_normalized.splitlines()), 18)
        self.assertLessEqual(len(normalized), 700)
        self.assertLessEqual(len(normalized.splitlines()), 18)
        for forbidden in (
            "--response agent",
            "--response verify",
            "required_resources",
            "resource_reuse_domain_digest",
            "hash=VERIFIED",
            "stable error",
            "recovery action",
            "summary_lines",
            "references/workspace-init.md",
            "references/skill-shims.md",
            "references/runtime-consumer.md",
            "references/trusted-launcher-contract.md",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, normalized)

    def test_ownership_manifest_matches_strict_schema(self) -> None:
        owned_files = shims.render_owned_files(PLUGIN_ROOT)
        target = (FIXTURE_PARENT / "schema-target").resolve(strict=False)
        manifest = shims._manifest_payload("user", target, "0.5.0", owned_files)
        validate_instance(
            manifest,
            PLUGIN_ROOT / "schemas" / "universal-skill-install.schema.json",
            instance_name="universal_skill_install",
        )
        self.assertEqual(
            [
                "inhere-load-standards/SKILL.md",
                "inhere-load-standards/scripts/runtime_locator.py",
            ],
            [item["path"] for item in manifest["owned_files"]],
        )
        incomplete = json.loads(json.dumps(manifest))
        incomplete["owned_files"] = incomplete["owned_files"][:1]
        with self.assertRaises(SchemaValidationError):
            validate_instance(
                incomplete,
                PLUGIN_ROOT / "schemas" / "universal-skill-install.schema.json",
                instance_name="universal_skill_install",
            )

    def test_windows_and_posix_targets_produce_equivalent_owned_content(self) -> None:
        owned_files = shims.render_owned_files(PLUGIN_ROOT)
        windows_home = PureWindowsPath(r"R:\profile")
        windows_target = windows_home / ".agents" / "skills"
        posix_home = PurePosixPath("/profile")
        posix_target = posix_home / ".agents" / "skills"
        windows = shims._manifest_payload(
            "user", windows_target, "0.5.0", owned_files
        )
        posix = shims._manifest_payload(
            "user", posix_target, "0.5.0", owned_files
        )
        self.assertNotEqual(windows["target"], posix["target"])
        self.assertEqual(windows["owned_files"], posix["owned_files"])
        self.assertEqual("inhere-load-standards/SKILL.md", windows["owned_files"][0]["path"])
        self.assertEqual(
            "inhere-load-standards/scripts/runtime_locator.py",
            windows["owned_files"][1]["path"],
        )

        for target, home, root, relative in (
            (windows_target, windows_home, PureWindowsPath("R:\\"), PureWindowsPath("relative")),
            (posix_target, posix_home, PurePosixPath("/"), PurePosixPath("relative")),
        ):
            with self.subTest(target=target):
                shims._require_absolute_path(target, "user target")
                self.assertFalse(shims._is_root_or_home(target, home))
                self.assertTrue(shims._is_root_or_home(home, home))
                self.assertTrue(shims._is_root_or_home(root, home))
                self.assertTrue(shims._is_within(target, home))
                with self.assertRaises(shims.SkillShimError) as caught:
                    shims._require_absolute_path(relative, "user target")
                self.assertEqual("SKILL_SHIM_TARGET_INVALID", caught.exception.code)


class _ShimLifecycleBase(unittest.TestCase):
    def setUp(self) -> None:
        FIXTURE_PARENT.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="shim-", dir=FIXTURE_PARENT)
        self.root = Path(self.temp.name).resolve(strict=True)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.global_skills = Path.home() / ".agents" / "skills"
        self.global_before = _tree_digest(self.global_skills)

    def tearDown(self) -> None:
        self.assertEqual(self.global_before, _tree_digest(self.global_skills))
        self.temp.cleanup()

    def manage(
        self,
        operation: str,
        *,
        scope: str = "workspace",
        apply: bool = False,
        target: Path | None = None,
        plugin_version: str = "0.5.0",
        role: str = "runtime-release",
        dirty: bool = False,
        adapter: str = "universal",
    ) -> dict[str, object]:
        return shims.manage(
            operation,
            scope,
            str(self.workspace) if scope == "workspace" else None,
            str(target) if target is not None else None,
            PLUGIN_ROOT,
            plugin_version,
            role,
            dirty,
            apply,
            True,
            adapter,
        )


class UniversalSkillShimLifecycleTests(_ShimLifecycleBase):
    def test_fresh_preview_install_verify_idempotence_and_uninstall(self) -> None:
        preview = self.manage("preview")
        self.assertEqual("PREVIEW", preview["status"])
        target = self.workspace / ".agents" / "skills"
        self.assertFalse(target.exists())

        installed = self.manage("install", apply=True)
        self.assertEqual("APPLIED", installed["status"])
        owned = target / "inhere-load-standards" / "SKILL.md"
        locator = target / "inhere-load-standards" / "scripts" / "runtime_locator.py"
        manifest = target / shims.MANIFEST_NAME
        self.assertTrue(owned.is_file())
        self.assertTrue(locator.is_file())
        self.assertEqual(
            (PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts" / "runtime_locator.py").read_bytes(),
            locator.read_bytes(),
        )
        self.assertTrue(manifest.is_file())
        self.assertEqual("VERIFIED", self.manage("verify")["status"])
        self.assertEqual("UNCHANGED", self.manage("install", apply=True)["status"])

        uninstall_preview = self.manage("uninstall")
        self.assertEqual("PREVIEW", uninstall_preview["status"])
        self.assertTrue(owned.exists())
        self.assertEqual("UNINSTALLED", self.manage("uninstall", apply=True)["status"])
        self.assertFalse(owned.exists())
        self.assertFalse(locator.exists())
        self.assertFalse(manifest.exists())
        self.assertTrue(target.exists())

    def test_installed_locator_is_hermetic_and_physically_executable(self) -> None:
        self.manage("install", apply=True)
        locator = self.workspace / ".agents" / "skills" / "inhere-load-standards" / "scripts" / "runtime_locator.py"
        arbitrary_cwd = self.root / "arbitrary-cwd"
        arbitrary_cwd.mkdir()
        environment = {**os.environ, "PYTHONPATH": ""}
        completed = subprocess.run(
            [sys.executable, str(locator), "--help"],
            cwd=arbitrary_cwd,
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertIn("select", completed.stdout)
        self.assertIn("exec-trusted", completed.stdout)

    def test_user_scope_explicit_target_supports_upgrade(self) -> None:
        target = self.root / "fake-user" / ".agents" / "skills"
        self.assertEqual("APPLIED", self.manage("install", scope="user", target=target, apply=True)["status"])
        upgrade = self.manage("install", scope="user", target=target, plugin_version="0.5.1")
        actions = {Path(item["path"]).name: item["action"] for item in upgrade["actions"]}
        self.assertEqual("unchanged", actions["SKILL.md"])
        self.assertEqual("update", actions[shims.MANIFEST_NAME])
        self.assertEqual(
            "APPLIED",
            self.manage("install", scope="user", target=target, plugin_version="0.5.1", apply=True)["status"],
        )
        self.assertEqual(
            "VERIFIED",
            self.manage("verify", scope="user", target=target, plugin_version="0.5.1")["status"],
        )

    def test_drift_unknown_content_and_unmanaged_conflicts_fail_closed(self) -> None:
        self.manage("install", apply=True)
        owned = self.workspace / ".agents" / "skills" / "inhere-load-standards" / "SKILL.md"
        owned.write_text("user drift\n", encoding="utf-8")
        for operation in ("verify", "uninstall", "install"):
            with self.subTest(operation=operation), self.assertRaises(shims.SkillShimError) as caught:
                self.manage(operation, apply=operation != "verify")
            self.assertEqual("SKILL_SHIM_DRIFT", caught.exception.code)

        other_workspace = self.root / "other-workspace"
        other_workspace.mkdir()
        self.workspace = other_workspace
        skill_root = other_workspace / ".agents" / "skills" / "inhere-load-standards"
        skill_root.mkdir(parents=True)
        (skill_root / "manual.txt").write_text("unmanaged\n", encoding="utf-8")
        with self.assertRaises(shims.SkillShimError) as caught:
            self.manage("preview")
        self.assertEqual("SKILL_SHIM_CONFLICT", caught.exception.code)

    def test_unknown_file_after_install_blocks_verify_and_uninstall(self) -> None:
        self.manage("install", apply=True)
        skill_root = self.workspace / ".agents" / "skills" / "inhere-load-standards"
        (skill_root / "unknown.txt").write_text("unknown\n", encoding="utf-8")
        for operation in ("verify", "uninstall"):
            with self.subTest(operation=operation), self.assertRaises(shims.SkillShimError) as caught:
                self.manage(operation, apply=operation == "uninstall")
            self.assertEqual("SKILL_SHIM_CONFLICT", caught.exception.code)

    def test_locator_drift_and_unknown_script_fail_closed(self) -> None:
        self.manage("install", apply=True)
        scripts = self.workspace / ".agents" / "skills" / "inhere-load-standards" / "scripts"
        locator = scripts / "runtime_locator.py"
        locator.write_text("drift\n", encoding="utf-8")
        with self.assertRaises(shims.SkillShimError) as caught:
            self.manage("verify")
        self.assertEqual("SKILL_SHIM_DRIFT", caught.exception.code)

        self.workspace = self.root / "unknown-script-workspace"
        self.workspace.mkdir()
        self.manage("install", apply=True)
        scripts = self.workspace / ".agents" / "skills" / "inhere-load-standards" / "scripts"
        (scripts / "foreign.py").write_text("foreign\n", encoding="utf-8")
        with self.assertRaises(shims.SkillShimError) as caught:
            self.manage("uninstall", apply=True)
        self.assertEqual("SKILL_SHIM_CONFLICT", caught.exception.code)

    def test_root_home_overlap_and_source_apply_are_rejected(self) -> None:
        root_target = Path(Path.cwd().anchor)
        for target in (root_target, Path.home()):
            with self.subTest(target=target), self.assertRaises(shims.SkillShimError) as caught:
                self.manage("preview", scope="user", target=target)
            self.assertEqual("SKILL_SHIM_TARGET_INVALID", caught.exception.code)

        target = self.root / "source-apply" / ".agents" / "skills"
        with self.assertRaises(shims.SkillShimError) as caught:
            self.manage("install", scope="user", target=target, apply=True, role="source-checkout")
        self.assertEqual("SKILL_SHIM_RUNTIME_REQUIRED", caught.exception.code)
        self.assertFalse(target.exists())

    def test_verify_requires_a_clean_runtime_release(self) -> None:
        self.manage("install", apply=True)
        for role, dirty in (("source-checkout", False), ("runtime-release", True)):
            with self.subTest(role=role, dirty=dirty), self.assertRaises(shims.SkillShimError) as caught:
                self.manage("verify", role=role, dirty=dirty)
            self.assertEqual("SKILL_SHIM_RUNTIME_REQUIRED", caught.exception.code)

    def test_partial_write_is_not_claimed_and_next_preview_fails_closed(self) -> None:
        original = shims._atomic_write
        calls = 0

        def fail_manifest(path: Path, payload: bytes) -> None:
            nonlocal calls
            calls += 1
            if calls == 3:
                raise OSError("simulated manifest failure")
            original(path, payload)

        with mock.patch.object(shims, "_atomic_write", side_effect=fail_manifest):
            with self.assertRaises(OSError):
                self.manage("install", apply=True)
        target = self.workspace / ".agents" / "skills"
        self.assertTrue((target / "inhere-load-standards" / "SKILL.md").is_file())
        self.assertTrue((target / "inhere-load-standards" / "scripts" / "runtime_locator.py").is_file())
        self.assertFalse((target / shims.MANIFEST_NAME).exists())
        with self.assertRaises(shims.SkillShimError) as caught:
            self.manage("preview")
        self.assertEqual("SKILL_SHIM_CONFLICT", caught.exception.code)

    def test_link_or_reparse_target_is_rejected_without_platform_capability(self) -> None:
        target = self.root / "linked-target"
        target.mkdir()
        original = shims._path_is_link_or_reparse

        def mark_target_as_reparse(path: Path) -> bool:
            return path == target or original(path)

        with mock.patch.object(shims, "_path_is_link_or_reparse", side_effect=mark_target_as_reparse):
            with self.assertRaises(shims.SkillShimError) as caught:
                self.manage("preview", scope="user", target=target)
        self.assertEqual("SKILL_SHIM_TARGET_INVALID", caught.exception.code)


class ClaudeAdapterShimTests(_ShimLifecycleBase):
    def setUp(self) -> None:
        super().setUp()
        self.global_claude_skills = Path.home() / ".claude" / "skills"
        self.global_claude_before = _tree_digest(self.global_claude_skills)

    def tearDown(self) -> None:
        self.assertEqual(self.global_claude_before, _tree_digest(self.global_claude_skills))
        super().tearDown()

    def test_claude_workspace_lifecycle_targets_claude_skills_only(self) -> None:
        preview = self.manage("preview", adapter="claude")
        self.assertEqual("PREVIEW", preview["status"])
        self.assertEqual("claude", preview["adapter"])
        target = self.workspace / ".claude" / "skills"
        self.assertEqual(str(target), preview["target"])

        installed = self.manage("install", apply=True, adapter="claude")
        self.assertEqual("APPLIED", installed["status"])
        owned = target / "inhere-load-standards" / "SKILL.md"
        self.assertTrue(owned.is_file())
        self.assertFalse((self.workspace / ".agents").exists())
        self.assertEqual("VERIFIED", self.manage("verify", adapter="claude")["status"])
        self.assertEqual("UNINSTALLED", self.manage("uninstall", apply=True, adapter="claude")["status"])
        self.assertFalse(owned.exists())

    def test_claude_and_universal_installs_coexist_with_identical_shims(self) -> None:
        self.manage("install", apply=True)
        self.manage("install", apply=True, adapter="claude")
        universal_shim = (self.workspace / ".agents" / "skills" / "inhere-load-standards" / "SKILL.md").read_bytes()
        claude_shim = (self.workspace / ".claude" / "skills" / "inhere-load-standards" / "SKILL.md").read_bytes()
        self.assertEqual(universal_shim, claude_shim)
        universal_locator = (self.workspace / ".agents" / "skills" / "inhere-load-standards" / "scripts" / "runtime_locator.py").read_bytes()
        claude_locator = (self.workspace / ".claude" / "skills" / "inhere-load-standards" / "scripts" / "runtime_locator.py").read_bytes()
        self.assertEqual(universal_locator, claude_locator)
        self.assertEqual("VERIFIED", self.manage("verify")["status"])
        self.assertEqual("VERIFIED", self.manage("verify", adapter="claude")["status"])

    def test_claude_manifest_records_adapter_and_passes_schema(self) -> None:
        self.manage("install", apply=True, adapter="claude")
        manifest_path = self.workspace / ".claude" / "skills" / shims.MANIFEST_NAME
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual("claude", manifest["adapter"])
        validate_instance(
            manifest,
            PLUGIN_ROOT / "schemas" / "universal-skill-install.schema.json",
            instance_name="universal_skill_install",
        )

    def test_adapter_mismatch_on_same_target_fails_closed(self) -> None:
        target = self.root / "fake-user" / "shared-skills"
        self.manage("install", scope="user", target=target, apply=True, adapter="claude")
        with self.assertRaises(shims.SkillShimError) as caught:
            self.manage("verify", scope="user", target=target)
        self.assertEqual("SKILL_SHIM_OWNERSHIP_INVALID", caught.exception.code)

    def test_legacy_manifest_without_adapter_reads_as_universal_and_upgrades(self) -> None:
        self.manage("install", apply=True)
        manifest_path = self.workspace / ".agents" / "skills" / shims.MANIFEST_NAME
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        del manifest["adapter"]
        manifest_path.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        with self.assertRaises(shims.SkillShimError) as caught:
            self.manage("verify")
        self.assertEqual("SKILL_SHIM_DRIFT", caught.exception.code)
        upgrade = self.manage("install")
        actions = {Path(item["path"]).name: item["action"] for item in upgrade["actions"]}
        self.assertEqual("unchanged", actions["SKILL.md"])
        self.assertEqual("update", actions[shims.MANIFEST_NAME])
        self.assertEqual("APPLIED", self.manage("install", apply=True)["status"])
        self.assertEqual("VERIFIED", self.manage("verify")["status"])

    def test_unsupported_adapter_is_rejected(self) -> None:
        with self.assertRaises(shims.SkillShimError) as caught:
            self.manage("preview", adapter="kimi")
        self.assertEqual("SKILL_SHIM_TARGET_INVALID", caught.exception.code)


if __name__ == "__main__":
    unittest.main()
