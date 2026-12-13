"""rule_lint engine: parsing, glob, scope, kinds, exceptions, output, regex worker, command, self-test."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
REPO_TMP = PLUGIN_ROOT.parents[1] / "tmp"
SCRIPT = PLUGIN_ROOT / "scripts" / "rule_lint.py"

spec = importlib.util.spec_from_file_location("rule_lint_under_test", SCRIPT)
assert spec and spec.loader
lint = importlib.util.module_from_spec(spec)
sys.modules["rule_lint_under_test"] = lint
spec.loader.exec_module(lint)


def block(check: dict) -> str:
    return "```json idevstd-check\n" + json.dumps(check, ensure_ascii=False) + "\n```\n"


def clean_env() -> dict:
    # Hook environments export these; a nested git call must not inherit them.
    return {k: v for k, v in os.environ.items() if k not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"}}


def git(cwd: Path, *args: str, data: bytes | None = None) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, env=clean_env(), input=data, capture_output=True, check=True)
    return done.stdout.decode("utf-8", "replace")


class LintCase(unittest.TestCase):
    """A workspace with one local rule file, optionally a git repo, under the repo's tmp/."""

    def setUp(self) -> None:
        REPO_TMP.mkdir(exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=REPO_TMP, prefix="lint-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.ws = self.root / "ws"
        (self.ws / "docs").mkdir(parents=True)
        (self.ws / "CLAUDE.md").write_text("# entry\n", encoding="utf-8")

    def write(self, rel: str, text: str, base: Path | None = None) -> Path:
        path = (base or self.ws) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def setup_rules(self, rules_text: str, **manifest_extra) -> None:
        self.write("docs/local-rules.md", rules_text)
        manifest = {
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools"], "local_context": [], "exceptions": [],
            "local_rules": ["docs/local-rules.md"], **manifest_extra,
        }
        self.write("standards.json", json.dumps(manifest))

    def init_repo(self, base: Path | None = None) -> Path:
        repo = base or self.ws
        git(repo, "init", "-q")
        git(repo, "config", "user.name", "tester")
        git(repo, "config", "user.email", "tester@example.invalid")
        return repo

    def run_lint(self, *argv: str, cwd: Path | None = None) -> tuple[int, dict | str]:
        """In-process run; returns (exit code, parsed JSON or raw output)."""
        out = io.StringIO()
        previous = Path.cwd()
        os.chdir(cwd or self.ws)
        try:
            with contextlib.redirect_stdout(out):
                code = lint.main(["--workspace", str(cwd or self.ws), "--json", *argv])
        finally:
            os.chdir(previous)
        return code, json.loads(out.getvalue())


class ParseTests(LintCase):
    def test_parse_list_shows_rules_with_checks(self) -> None:
        self.setup_rules("## LR001 a（lint：warn）\n" + block(
            {"kind": "max_lines", "files": ["**/*.go"], "level": "warn", "params": {"max": 3}}) + "\n## LR002 plain\n\nx\n")
        code, data = self.run_lint("--list", "--rule", "LR001")
        self.assertEqual(0, code)
        self.assertEqual(["LR001"], [r["rule_id"] for r in data["rules"]])
        self.assertEqual(["max_lines"], data["rules"][0]["kinds"])

    def test_parse_invalid_block_reports_rule_and_file(self) -> None:
        self.setup_rules("## LR001 a\n```json idevstd-check\n{nope\n```\n")
        code, data = self.run_lint("--list")
        self.assertEqual(2, code)
        # Local rule files are already rejected by the Loader (same exit code, file named).
        diag = data["diagnostics"][0]
        self.assertEqual("LOCAL_RULES_INVALID", diag["code"])
        self.assertIn("local-rules.md", diag["message"])
        # Core and pack files reach the engine's own parser, which names the rule and file.
        with self.assertRaises(lint.LintError) as caught:
            lint._parse_rule_file(lint._std(), str(self.ws / "docs" / "local-rules.md"), "pack", str(self.ws))
        self.assertEqual("LINT_CHECK_INVALID", caught.exception.code)
        self.assertIn("LR001", caught.exception.message)
        self.assertIn("local-rules.md", caught.exception.message)

    def test_parse_invalid_regex_is_invalid(self) -> None:
        self.setup_rules("## LR001 a\n" + block(
            {"kind": "forbid_pattern", "files": ["*"], "level": "warn", "params": {"regex": "(", "scope": "line"}}))
        code, data = self.run_lint("--list")
        self.assertEqual((2, "LINT_CHECK_INVALID"), (code, data["diagnostics"][0]["code"]))

    def test_parse_runs_under_isolated_python(self) -> None:
        self.setup_rules("## LR001 a\n" + block(
            {"kind": "max_lines", "files": ["*"], "level": "warn", "params": {"max": 3}}))
        done = subprocess.run([sys.executable, "-I", str(SCRIPT), "--workspace", str(self.ws), "--list", "--json"],
                              cwd=self.root, env=clean_env(), capture_output=True, text=True)
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual("LR001", json.loads(done.stdout)["rules"][0]["rule_id"])


class GlobTests(unittest.TestCase):
    def test_glob_double_star_slash_matches_zero_and_many_levels(self) -> None:
        self.assertTrue(lint.glob_match("**/*.go", "a.go"))
        self.assertTrue(lint.glob_match("**/*.go", "x/y/a.go"))
        self.assertTrue(lint.glob_match("**/cmd/*/main.go", "cmd/app/main.go"))
        self.assertTrue(lint.glob_match("**/cmd/*/main.go", "repo/cmd/app/main.go"))
        self.assertTrue(lint.glob_match("vendor/**", "vendor/a/b.go"))

    def test_glob_single_star_does_not_cross_directories(self) -> None:
        self.assertFalse(lint.glob_match("*.go", "x/a.go"))
        self.assertFalse(lint.glob_match("docs/*.md", "docs/a/b.md"))
        self.assertTrue(lint.glob_match("a?.go", "ab.go"))
        self.assertFalse(lint.glob_match("a?.go", "a/.go"))

    def test_glob_escapes_regex_metacharacters(self) -> None:
        self.assertTrue(lint.glob_match("a+b.go", "a+b.go"))
        self.assertFalse(lint.glob_match("a.go", "abgo"))


if __name__ == "__main__":
    unittest.main()
