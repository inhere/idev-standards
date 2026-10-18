from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
REPOSITORY_ROOT = PLUGIN_ROOT.parents[1]
SCANNER = REPOSITORY_ROOT / "scripts" / "scan_private_terms.py"
SYNTHETIC_TERMS = Path(__file__).resolve().parent / "fixtures" / "private-terms-synthetic.txt"


class ScanPrivateTermsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name) / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Scan Test")
        self.git("config", "user.email", "scan@example.invalid")
        (self.repo / "README.md").write_text("# clean\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def scan(self, *extra: str, terms: Path | None = SYNTHETIC_TERMS) -> tuple[int, dict]:
        command = [sys.executable, str(SCANNER), "--repo", str(self.repo), *extra]
        if terms is not None:
            command += ["--terms", str(terms)]
        env = {key: value for key, value in os.environ.items() if key != "IDEV_STD_PRIVATE_TERMS"}
        completed = subprocess.run(command, capture_output=True, text=True, env=env, check=False)
        return completed.returncode, json.loads(completed.stdout or completed.stderr or "{}")

    def test_clean_repository_passes(self) -> None:
        self.assertEqual((0, {"hits": []}), self.scan())

    def test_each_surface_is_scanned(self) -> None:
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "Acme-Internal-Corp.md").write_text("ok\n", encoding="utf-8")
        (self.repo / "notes.md").write_text("line one\nsee ACME-internal-corp here\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "refs zz-1234")
        self.git("tag", "-a", "v0.0.1", "-m", "acme-internal-corp release")
        self.git("tag", "light")
        draft = Path(self._tmp.name) / "notes-draft.md"
        draft.write_text("draft mentions zz-0001\n", encoding="utf-8")
        code, report = self.scan("--text", str(draft))
        self.assertEqual(1, code)
        where = {(hit["where"], hit["term"]) for hit in report["hits"]}
        self.assertEqual(
            {("path", "acme-internal-corp"), ("content", "acme-internal-corp"), ("commit", r"re:\bzz-[0-9]{4}\b"),
             ("tag", "acme-internal-corp"), ("text", r"re:\bzz-[0-9]{4}\b")},
            where,
        )
        self.assertFalse(any(hit["path"] == "light" for hit in report["hits"]))
        notes = [hit for hit in report["hits"] if hit["path"] == "notes.md"]
        self.assertEqual([2], [hit["line"] for hit in notes])

    def test_regex_respects_boundaries(self) -> None:
        (self.repo / "a.md").write_text("zz-12345 and xzz-1234\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "boundaries")
        self.assertEqual((0, {"hits": []}), self.scan())

    def test_missing_term_list_exits_2(self) -> None:
        code, report = self.scan(terms=None)
        self.assertEqual(2, code)
        self.assertIn("IDEV_STD_PRIVATE_TERMS", report["error"])
        code, _ = self.scan(terms=Path(self._tmp.name) / "missing.txt")
        self.assertEqual(2, code)

    def test_this_repository_has_no_private_terms(self) -> None:
        terms = os.environ.get("IDEV_STD_PRIVATE_TERMS")
        if not terms:
            self.skipTest("IDEV_STD_PRIVATE_TERMS not set (maintainer private term list)")
        completed = subprocess.run(
            [sys.executable, str(SCANNER), "--repo", str(REPOSITORY_ROOT), "--terms", terms],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stdout[-2000:])


if __name__ == "__main__":
    unittest.main()
