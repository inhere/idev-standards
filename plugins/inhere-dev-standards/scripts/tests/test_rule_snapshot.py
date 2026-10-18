from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
REPOSITORY_ROOT = PLUGIN_ROOT.parents[1]
SCRIPT = REPOSITORY_ROOT / "scripts" / "rule_snapshot.py"
FIXTURES = PLUGIN_ROOT / "tests" / "fixtures"

spec = importlib.util.spec_from_file_location("rule_snapshot", SCRIPT)
rule_snapshot = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(rule_snapshot)


class RuleSnapshotTests(unittest.TestCase):
    def test_snapshot_covers_every_effective_rule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "snap.json"
            completed = subprocess.run(
                [sys.executable, str(SCRIPT), "--workspace", str(FIXTURES / "go-tools"),
                 "--task", "explain,review", "--output", str(output)],
                capture_output=True, text=True, check=False)
            self.assertEqual(0, completed.returncode, completed.stderr)
            snapshot = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual({"explain", "review"}, set(snapshot))
        self.assertTrue(snapshot["review"])
        for task_rules in snapshot.values():
            for digest in task_rules.values():
                self.assertRegex(digest, r"^sha256:[0-9a-f]{64}$")

    def test_missing_body_is_an_error(self) -> None:
        response = {"standards_root": str(PLUGIN_ROOT), "required_rule_files": [],
                    "effective_rules": [{"rule_id": "GR101"}]}
        original = rule_snapshot._resolve
        rule_snapshot._resolve = lambda *args: response
        try:
            with self.assertRaises(LookupError):
                rule_snapshot.snapshot_task(PLUGIN_ROOT, FIXTURES / "go-tools", "implement", None, False, lambda text: [])
        finally:
            rule_snapshot._resolve = original

    def test_pack_rule_files_map_to_release_directory(self) -> None:
        response = {"standards_root": "/core", "required_rule_files": ["references/rules-a.md"],
                    "rule_pack": {"name": "company", "release": "1.0.0"},
                    "pack_rule_files": ["pack/company/references/rules-b.md"]}
        files = rule_snapshot._rule_files(response, Path("/core"), "/rr")
        self.assertEqual([Path("/core/references/rules-a.md"), Path("/rr/packs/company/1.0.0/references/rules-b.md")], files)
        with self.assertRaises(RuntimeError):
            rule_snapshot._rule_files(response, Path("/core"), None)


if __name__ == "__main__":
    unittest.main()
