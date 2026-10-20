from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ._support import (
    DEFAULT_CAPABILITIES,
    RESOLVER,
    create_legacy_release,
    create_modern_release,
    create_tagged_pack_repo,
    write_workspace_pin,
)


class DualReleaseFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.base = Path(self._directory.name).resolve()
        self.releases = self.base / "releases"
        self.releases.mkdir()

    def consumer_doctor(self, release: str, revision: str, plugin: Path) -> dict[str, object]:
        workspace = self.base / f"ws-{release}"
        write_workspace_pin(workspace, release, revision)
        (workspace / "workspace.md").write_text("# workspace\n", encoding="utf-8")
        environment = {key: value for key, value in os.environ.items() if not key.startswith("IDEV_STD_")}
        environment.pop("INHERE_DEV_STANDARDS_ROOT", None)
        environment["IDEV_STD_RELEASES_ROOT"] = str(self.releases)
        completed = subprocess.run(
            [sys.executable, str(plugin / RESOLVER.relative_to(RESOLVER.parents[3])),
             "doctor", "--consumer", "--workspace", str(workspace)],
            cwd=workspace, capture_output=True, text=True, encoding="utf-8", env=environment, check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        return json.loads(completed.stdout)

    def test_both_releases_pass_consumer_doctor_and_differ_in_capabilities(self) -> None:
        legacy_plugin, legacy_revision = create_legacy_release(self.releases)
        modern_plugin, modern_revision = create_modern_release(self.releases)
        self.assertNotEqual(legacy_revision, modern_revision)
        for release, revision, plugin in (
            ("1.0.0", legacy_revision, legacy_plugin), ("9.1.0", modern_revision, modern_plugin),
        ):
            report = self.consumer_doctor(release, revision, plugin)
            self.assertEqual("PASS", report["status"], report)
        legacy_catalog = json.loads((legacy_plugin / "standards-catalog.json").read_text(encoding="utf-8"))
        modern_catalog = json.loads((modern_plugin / "standards-catalog.json").read_text(encoding="utf-8"))
        self.assertEqual("1.0.0", legacy_catalog["plugin_version"])
        self.assertNotIn("capabilities", legacy_catalog)
        self.assertEqual("9.1.0", modern_catalog["plugin_version"])
        self.assertEqual(list(DEFAULT_CAPABILITIES), modern_catalog["capabilities"])

    def test_tagged_pack_repo_has_one_tag_per_version_over_file_url(self) -> None:
        repo, url, revisions = create_tagged_pack_repo(self.base, versions=("1.0.0", "9.1.0"))
        self.assertTrue(url.startswith("file://"))
        self.assertEqual({"v1.0.0", "v9.1.0"}, set(revisions))
        self.assertNotEqual(revisions["v1.0.0"], revisions["v9.1.0"])
        listed = subprocess.run(
            ["git", "ls-remote", "--tags", url], capture_output=True, text=True, encoding="utf-8", check=True,
        ).stdout
        for tag, revision in revisions.items():
            self.assertIn(f"{revision}\trefs/tags/{tag}", listed)
        manifest = subprocess.run(
            ["git", "show", "v9.1.0:rule-pack.json"], cwd=repo, capture_output=True, text=True, encoding="utf-8", check=True,
        ).stdout
        self.assertEqual("9.1.0", json.loads(manifest)["version"])


if __name__ == "__main__":
    unittest.main()
