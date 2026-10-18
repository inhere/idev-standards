from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
VALIDATOR_PATH = PLUGIN_ROOT / "scripts" / "validate_project.py"
SPEC = importlib.util.spec_from_file_location("tag_version_validate_project", VALIDATOR_PATH)
assert SPEC and SPEC.loader
validator = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = validator
SPEC.loader.exec_module(validator)


def _write_source_markers(repository: Path, plugin: Path) -> None:
    plugin.mkdir(parents=True, exist_ok=True)
    (plugin / "standards-catalog.json").write_text("{}\n", encoding="utf-8")
    (repository / "standards.json").write_text("{}\n", encoding="utf-8")


class TagVersionConsistencyTests(unittest.TestCase):
    def _git(self, repository: Path, *args: str) -> str:
        completed = subprocess.run(
            ["git", "-C", str(repository), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stderr)
        return completed.stdout.strip()

    def _repository(self, root: Path) -> tuple[Path, Path]:
        repository = root / "source"
        plugin = repository / "plugins" / "inhere-dev-standards"
        (plugin / ".codex-plugin").mkdir(parents=True)
        _write_source_markers(repository, plugin)
        self._git(repository, "init", "-b", "main")
        self._git(repository, "config", "user.name", "Validator Test")
        self._git(repository, "config", "user.email", "validator@example.invalid")
        return repository, plugin

    def _commit_version(self, repository: Path, plugin: Path, version: str, message: str) -> None:
        manifest = plugin / ".codex-plugin" / "plugin.json"
        manifest.write_text(json.dumps({"name": "inhere-dev-standards", "version": version}) + "\n", encoding="utf-8")
        self._git(repository, "add", ".")
        self._git(repository, "commit", "-m", message)

    def test_matching_historical_and_current_release_tags_pass(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            repository, plugin = self._repository(Path(raw))
            self._commit_version(repository, plugin, "0.5.0", "version 0.5.0")
            self._git(repository, "tag", "-a", "v0.5.0", "-m", "release 0.5.0")
            self._commit_version(repository, plugin, "0.6.0", "version 0.6.0")
            self._git(repository, "tag", "-a", "v0.6.0", "-m", "release 0.6.0")

            self.assertEqual([], validator.validate_release_tag_versions(plugin))

    def test_tag_is_compared_with_its_target_commit_not_the_worktree(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            repository, plugin = self._repository(Path(raw))
            self._commit_version(repository, plugin, "0.5.0", "version 0.5.0")
            self._git(repository, "tag", "v0.5.0")
            self._commit_version(repository, plugin, "0.6.0", "version 0.6.0")

            self.assertEqual([], validator.validate_release_tag_versions(plugin))

    def test_mismatched_tag_and_tagged_manifest_fail(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            repository, plugin = self._repository(Path(raw))
            self._commit_version(repository, plugin, "0.6.0", "version 0.6.0")
            self._git(repository, "tag", "v0.6.1")

            findings = validator.validate_release_tag_versions(plugin)
            self.assertEqual(["TAG_VERSION_MISMATCH"], [item.code for item in findings])
            self.assertIn("tag=0.6.1", findings[0].message)
            self.assertIn("manifest='0.6.0'", findings[0].message)

    def test_invalid_v_prefixed_tag_fails(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            repository, plugin = self._repository(Path(raw))
            self._commit_version(repository, plugin, "0.6.0", "version 0.6.0")
            self._git(repository, "tag", "version-next")

            findings = validator.validate_release_tag_versions(plugin)
            self.assertEqual(["TAG_VERSION_INVALID"], [item.code for item in findings])

    def test_release_tag_requires_strict_semver(self) -> None:
        for tag in ("v01.0.0", "v1.0.0-01"):
            with self.subTest(tag=tag), tempfile.TemporaryDirectory() as raw:
                repository, plugin = self._repository(Path(raw))
                self._commit_version(repository, plugin, "1.0.0", "version 1.0.0")
                self._git(repository, "tag", tag)

                findings = validator.validate_release_tag_versions(plugin)
                self.assertEqual(["TAG_VERSION_INVALID"], [item.code for item in findings])

    def test_tag_without_plugin_manifest_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            repository, plugin = self._repository(Path(raw))
            self._git(repository, "add", ".")
            self._git(repository, "commit", "-m", "source marker")
            self._git(repository, "tag", "v0.1.0")
            self._commit_version(repository, plugin, "0.6.0", "add plugin")

            findings = validator.validate_release_tag_versions(plugin)
            self.assertEqual(["TAG_VERSION_MANIFEST_INVALID"], [item.code for item in findings])

    def test_source_marker_without_git_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            repository = Path(raw) / "source"
            plugin = repository / "plugins" / "inhere-dev-standards"
            plugin.mkdir(parents=True)
            _write_source_markers(repository, plugin)

            findings = validator.validate_release_tag_versions(plugin)
            self.assertEqual(["TAG_VERSION_GIT_UNAVAILABLE"], [item.code for item in findings])

    def test_plugin_only_validation_does_not_require_git(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            plugin = Path(raw) / "inhere-dev-standards"
            plugin.mkdir()
            self.assertEqual([], validator.validate_release_tag_versions(plugin))


if __name__ == "__main__":
    unittest.main()
