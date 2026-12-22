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
        done = subprocess.run([sys.executable, "-I", str(SCRIPT), "--workspace", str(self.ws), "--list", "--json", "--rule", "LR001"],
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


def rule(rule_id: str, check: dict, marker: bool = True) -> str:
    tag = f"（lint：{check['level']}）" if marker else ""
    return f"## {rule_id} 规则 {rule_id}{tag}\n\n正文\n{block(check)}\n"


def max_lines(limit: int, files: list[str] | None = None, level: str = "error", **extra) -> dict:
    return {"kind": "max_lines", "files": files or ["**/*.txt"], "level": level, "params": {"max": limit}, **extra}


class ScopeTests(LintCase):
    def test_scope_staged_reads_index_content_not_worktree(self) -> None:
        self.setup_rules(rule("LR001", max_lines(3)))
        repo = self.init_repo()
        self.write("a.txt", "1\n2\n3\n4\n5\n")
        git(repo, "add", "a.txt")
        self.write("a.txt", "1\n")  # worktree is short, staged content is over the limit
        code, data = self.run_lint("--staged")
        self.assertEqual(1, code)
        self.assertEqual([("LR001", "a.txt", 4)], [(f["rule_id"], f["path"], f["line"]) for f in data["findings"]])
        self.write("b.txt", "1\n")
        git(repo, "add", "b.txt")
        self.write("b.txt", "1\n2\n3\n4\n5\n")  # worktree long, staged short
        code, data = self.run_lint("--staged", cwd=self.ws)
        self.assertEqual(["a.txt"], [f["path"] for f in data["findings"]])

    def test_scope_nested_repo_paths_are_relative_to_the_manifest(self) -> None:
        self.setup_rules(rule("LR001", max_lines(1, ["sub/**/*.txt"])))
        (self.ws / "sub").mkdir()
        repo = self.init_repo(self.ws / "sub")
        self.write("sub/in.txt", "1\n2\n")
        self.write("outside.txt", "1\n2\n")
        git(repo, "add", "in.txt")
        code, data = self.run_lint("--staged", cwd=repo)
        self.assertEqual(["sub/in.txt"], [f["path"] for f in data["findings"]])
        # The manifest directory is above the repository: paths are converted.
        code, data = self.run_lint("--all", cwd=repo)
        self.assertEqual(["sub/in.txt"], [f["path"] for f in data["findings"]])

    def test_scope_manifest_below_repo_root_skips_other_files(self) -> None:
        repo = self.init_repo(self.root)
        self.setup_rules(rule("LR001", max_lines(1, ["**/*.txt"])))
        self.write("top.txt", "1\n2\n", base=self.root)
        self.write("in.txt", "1\n2\n")
        git(repo, "add", "-A")
        code, data = self.run_lint("--staged", cwd=self.ws)
        self.assertEqual(["in.txt"], [f["path"] for f in data["findings"]])

    def test_scope_changed_includes_untracked_and_path_mode(self) -> None:
        self.setup_rules(rule("LR001", max_lines(1)))
        repo = self.init_repo()
        self.write("old.txt", "1\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "init")
        self.write("old.txt", "1\n2\n")
        self.write("new.txt", "1\n2\n")
        code, data = self.run_lint("--changed")
        self.assertEqual(["new.txt", "old.txt"], sorted(f["path"] for f in data["findings"]))
        code, data = self.run_lint("new.txt")
        self.assertEqual(["new.txt"], [f["path"] for f in data["findings"]])

    def test_scope_requires_scope_or_commit_arguments(self) -> None:
        self.setup_rules(rule("LR001", max_lines(1)))
        code, data = self.run_lint()
        self.assertEqual((2, "LINT_USAGE"), (code, data["diagnostics"][0]["code"]))
        code, data = self.run_lint("--staged", "--all")
        self.assertEqual(2, code)


class KindsTests(LintCase):
    def lint_all(self, files: dict[str, str], *argv: str):
        repo = self.init_repo()
        for name, text in files.items():
            self.write(name, text)
        git(repo, "add", "-A")
        return self.run_lint("--staged", *argv)

    def test_kinds_max_lines(self) -> None:
        self.setup_rules(rule("LR001", max_lines(2)))
        code, data = self.lint_all({"ok.txt": "1\n2\n", "big.txt": "1\n2\n3"})
        self.assertEqual(["big.txt"], [f["path"] for f in data["findings"]])
        self.assertEqual(3, data["findings"][0]["line"])

    def test_kinds_forbid_pattern_line_and_file(self) -> None:
        line = {"kind": "forbid_pattern", "files": ["**/*.txt"], "exclude": ["skip/*"], "level": "warn",
                "params": {"regex": "TODO", "scope": "line"}, "fix": "remove it"}
        whole = {"kind": "forbid_pattern", "files": ["**/*.dat"], "level": "warn", "params": {"regex": "BAD", "scope": "file"}}
        self.setup_rules(rule("LR001", line) + rule("LR002", whole))
        code, data = self.lint_all({"a.txt": "x\nTODO\nTODO\n", "skip/b.txt": "TODO", "c.dat": "ok\nBAD\nBAD\n"})
        self.assertEqual(0, code)  # warn only
        got = sorted((f["rule_id"], f["path"], f["line"]) for f in data["findings"])
        self.assertEqual([("LR001", "a.txt", 2), ("LR001", "a.txt", 3), ("LR002", "c.dat", 2)], got)
        self.assertEqual("remove it", data["findings"][0]["fix"])

    def test_kinds_require_pattern(self) -> None:
        check = {"kind": "require_pattern", "files": ["**/*.txt"], "level": "error", "params": {"regex": "^head"}}
        self.setup_rules(rule("LR001", check))
        code, data = self.lint_all({"a.txt": "head\n", "b.txt": "no\n"})
        self.assertEqual([("b.txt", 0)], [(f["path"], f["line"]) for f in data["findings"]])

    def test_kinds_commit_message_and_only_commit_arguments(self) -> None:
        # Central rules (e.g. SR1206) carry check blocks too; look only at this test's rules.
        only = ("--rule", "LR001", "--rule", "LR002")
        commit = {"kind": "commit_message", "level": "error", "params": {"regex": r"^[a-z]+(\([^)]+\))?!?: \S"}}
        self.setup_rules(rule("LR001", commit) + rule("LR002", max_lines(1)))
        repo = self.init_repo()
        self.write("a.txt", "1\n2\n3\n")
        msg = self.write("msg.txt", "bad subject\n\n# comment\n# ------------------------ >8 ------------------------\nfeat: x\n")
        code, data = self.run_lint(*only, "--commit-msg-file", str(msg))
        self.assertEqual((1, ["LR001"]), (code, [f["rule_id"] for f in data["findings"]]))  # no file checks ran
        msg.write_text("# c\nfeat(core): ok\n# ------------------------ >8 ------------------------\nzzz\n", encoding="utf-8")
        self.assertEqual(0, self.run_lint(*only, "--commit-msg-file", str(msg))[0])
        for text in ('Merge branch "x"', 'Revert "feat: x"', "fixup! feat: x", "squash! y"):
            msg.write_text(text + "\n", encoding="utf-8")
            self.assertEqual(0, self.run_lint(*only, "--commit-msg-file", str(msg))[0], text)
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "feat: fine")
        self.write("b.txt", "x")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "no prefix")
        code, data = self.run_lint(*only, "--commits", "HEAD~1..HEAD")
        self.assertEqual((1, 1), (code, len(data["findings"])))
        # Range arguments and a scope together run both families.
        code, data = self.run_lint(*only, "--commits", "HEAD~1..HEAD", "--all")
        self.assertEqual({"LR001", "LR002"}, {f["rule_id"] for f in data["findings"]})

    def test_kinds_rule_filter(self) -> None:
        self.setup_rules(rule("LR001", max_lines(1)) + rule("LR002", max_lines(1, ["**/*.dat"])))
        code, data = self.lint_all({"a.txt": "1\n2\n", "b.dat": "1\n2\n"}, "--rule", "LR002")
        self.assertEqual(["LR002"], [f["rule_id"] for f in data["findings"]])


class ExceptionTests(LintCase):
    def exception(self, **fields) -> dict:
        return {"id": "ex-1", "reason": "r", "approved_by": "me", **fields}

    def run_all(self, files: dict[str, str]):
        repo = self.init_repo()
        for name, text in files.items():
            self.write(name, text)
        git(repo, "add", "-A")
        return self.run_lint("--staged")

    def test_exceptions_scope_exclude_drops_findings(self) -> None:
        self.setup_rules(rule("LR001", max_lines(1)), exceptions=[
            self.exception(rule_id="LR001", type="scope_exclude", scope={"path_globs": ["vendor/**"]})])
        code, data = self.run_all({"vendor/a.txt": "1\n2\n", "b.txt": "1\n2\n"})
        self.assertEqual(["b.txt"], [f["path"] for f in data["findings"]])

    def test_exceptions_parameter_override_changes_threshold(self) -> None:
        self.setup_rules(rule("LR001", max_lines(1)), exceptions=[
            self.exception(rule_id="LR001", type="parameter_override", parameters={"max": 5})])
        code, data = self.run_all({"a.txt": "1\n2\n3\n"})
        self.assertEqual((0, []), (code, data["findings"]))

    def test_exceptions_expired_is_not_applied_and_reported(self) -> None:
        self.setup_rules(rule("LR001", max_lines(1)), exceptions=[
            self.exception(rule_id="LR001", type="scope_exclude", scope={"path_globs": ["**"]}, review_after="2020-01-01")])
        code, data = self.run_all({"a.txt": "1\n2\n"})
        self.assertEqual(1, code)
        self.assertEqual(1, len(data["findings"]))
        self.assertIn("LINT_EXCEPTION_EXPIRED", [d["code"] for d in data["diagnostics"]])

    def test_exceptions_marker_mismatch_is_reported(self) -> None:
        text = (rule("LR001", max_lines(1, level="error"), marker=False)
                + "## LR002 x（lint：warn）\n" + block(max_lines(1, level="error")) + "\n"
                + rule("LR003", max_lines(1, level="warn")))
        self.setup_rules(text)
        code, data = self.run_all({"a.txt": "1\n"})
        bad = [d["message"][:5] for d in data["diagnostics"] if d["code"] == "LINT_MARKER_MISMATCH"]
        self.assertEqual(["LR001", "LR002"], sorted(bad))


class OutputTests(LintCase):
    def test_output_exit_codes_json_fields_and_human_format(self) -> None:
        self.setup_rules(rule("LR001", max_lines(1, fix="split it")))
        repo = self.init_repo()
        self.write("a.txt", "1\n2\n")
        git(repo, "add", "-A")
        code, data = self.run_lint("--staged")
        self.assertEqual((1, False), (code, data["ok"]))
        self.assertEqual({"rule_id", "level", "path", "line", "message", "fix"}, set(data["findings"][0]))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            lint.main(["--workspace", str(self.ws), "--staged"])
        first, last = out.getvalue().splitlines()[0], out.getvalue().splitlines()[-1]
        self.assertTrue(first.startswith("ERROR LR001 a.txt:2 "))
        self.assertIn("（修复：split it）", first)
        self.assertIn("1 error(s)", last)
        self.write("a.txt", "1\n")
        git(repo, "add", "-A")
        self.assertEqual((0, True), tuple([self.run_lint("--staged")[0], True]))

    def test_output_configuration_error_exits_2(self) -> None:
        self.setup_rules("## LR001 x\n```json idevstd-check\n{bad\n```\n")
        code, data = self.run_lint("--all")
        self.assertEqual((2, False), (code, data["ok"]))

    def test_output_unexpected_exception_exits_2_with_internal_error(self) -> None:
        self.setup_rules(rule("LR001", max_lines(1)))
        original = lint.load_sources
        lint.load_sources = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        self.addCleanup(setattr, lint, "load_sources", original)
        code, data = self.run_lint("--all")
        self.assertEqual(2, code)
        self.assertEqual("LINT_INTERNAL_ERROR", data["diagnostics"][0]["code"])


class TimeoutTests(LintCase):
    def test_timeout_catastrophic_regex_stops_and_other_rules_run(self) -> None:
        import time
        evil = {"kind": "forbid_pattern", "files": ["**/*.txt"], "level": "error", "params": {"regex": "(a+)+$", "scope": "file"}}
        self.setup_rules(rule("LR001", evil) + rule("LR002", max_lines(1)))
        self.write("a.txt", "a" * 40 + "!\n2\n")
        started = time.monotonic()
        code, data = self.run_lint("--timeout", "2", "a.txt")
        self.assertLess(time.monotonic() - started, 5 + 3)  # 2 s worker limit plus loader start-up
        timeouts = [d for d in data["diagnostics"] if d["code"] == "LINT_CHECK_TIMEOUT"]
        self.assertEqual(1, len(timeouts))
        self.assertIn("LR001", timeouts[0]["message"])
        self.assertEqual("error", timeouts[0]["level"])
        self.assertEqual(["LR002"], [f["rule_id"] for f in data["findings"]])
        self.assertEqual(1, code)

    def test_timeout_alone_does_not_fail_the_run(self) -> None:
        # A timeout is a tool problem: even at error level it must not turn into exit 1 (a blocked commit).
        evil = {"kind": "forbid_pattern", "files": ["**/*.txt"], "level": "error", "params": {"regex": "(a+)+$", "scope": "file"}}
        self.setup_rules(rule("LR001", evil))
        self.write("a.txt", "a" * 40 + "!\n")
        code, data = self.run_lint("--timeout", "2", "a.txt")
        self.assertEqual(["LINT_CHECK_TIMEOUT"], [d["code"] for d in data["diagnostics"]])
        self.assertEqual((0, []), (code, data["findings"]))

    def test_timeout_large_file_is_skipped_with_warning(self) -> None:
        self.setup_rules(rule("LR001", max_lines(1)))
        self.write("big.txt", "x\n" * (600 * 1024))
        code, data = self.run_lint("big.txt")
        self.assertEqual((0, []), (code, data["findings"]))
        self.assertEqual(["LINT_FILE_SKIPPED"], [d["code"] for d in data["diagnostics"]])
        self.assertEqual("warn", data["diagnostics"][0]["level"])


COMMAND_SCRIPT = """import sys
from pathlib import Path
Path("runs.log").open("a").write(" ".join(sys.argv[1:]) + "\\n")
mode = Path("mode").read_text().strip() if Path("mode").exists() else "path"
if mode == "plain":
    print("something is wrong")
    sys.exit(1)
if mode == "fail":
    sys.exit(2)
for name in sys.argv[1:]:
    print(f"{name}:3:bad thing")
sys.exit(1)
"""


class CommandTests(LintCase):
    def command_rule(self, argv_tail: list[str], **extra) -> str:
        check = {"kind": "command", "files": ["**/*.txt"], "level": "error",
                 "params": {"argv": [sys.executable, "check.py", *argv_tail],
                            "output_regex": r"^(?P<path>[^:]+):(?P<line>\d+):(?P<message>.*)$", **extra}}
        return rule("LR001", check)

    def prepare(self, argv_tail: list[str], **extra) -> None:
        self.setup_rules(self.command_rule(argv_tail, **extra))
        self.write("check.py", COMMAND_SCRIPT)
        if not (self.ws / ".git").exists():
            self.init_repo()  # commands run from the repository root, so the workspace needs its own

    def runs(self) -> list[str]:
        log = self.ws / "runs.log"
        return log.read_text().splitlines() if log.exists() else []

    def test_command_local_is_skipped_unless_allowed(self) -> None:
        self.prepare(["{file}"])
        self.write("a.txt", "x\n")
        code, data = self.run_lint("a.txt")
        self.assertEqual((0, ["LINT_COMMAND_SKIPPED"]), (code, [d["code"] for d in data["diagnostics"]]))
        self.assertEqual([], self.runs())
        code, data = self.run_lint("--allow-local-commands", "a.txt")
        self.assertEqual(1, code)
        self.assertEqual([("a.txt", 3, "bad thing")], [(f["path"], f["line"], f["message"]) for f in data["findings"]])

    def test_command_file_runs_per_file_and_files_runs_once(self) -> None:
        self.prepare(["{file}"])
        self.write("a.txt", "x\n")
        self.write("b.txt", "x\n")
        self.run_lint("--allow-local-commands", ".")
        self.assertEqual(["a.txt", "b.txt"], sorted(self.runs()))
        (self.ws / "runs.log").unlink()
        self.prepare(["{files}"])
        code, data = self.run_lint("--allow-local-commands", ".")
        self.assertEqual(["a.txt b.txt"], self.runs())
        self.assertEqual(["a.txt", "b.txt"], sorted(f["path"] for f in data["findings"]))

    def test_command_without_matching_files_does_not_run(self) -> None:
        self.prepare(["{file}"])
        self.write("a.md", "x\n")
        self.run_lint("--allow-local-commands", "a.md")
        self.assertEqual([], self.runs())

    def test_command_exit_codes_and_missing_path_group(self) -> None:
        self.prepare(["{file}"])
        self.write("a.txt", "x\n")
        self.write("mode", "plain")
        code, data = self.run_lint("--allow-local-commands", "a.txt")
        self.assertEqual([("a.txt", "something is wrong")], [(f["path"], f["message"]) for f in data["findings"]])
        self.write("mode", "fail")
        code, data = self.run_lint("--allow-local-commands", "a.txt")
        self.assertEqual((0, [], ["LINT_COMMAND_FAILED"]), (code, data["findings"], [d["code"] for d in data["diagnostics"]]))
        self.write("mode", "path")
        self.prepare(["{file}"], output_regex=r"^(?P<line>\d+)$")
        self.write("mode", "plain")
        code, data = self.run_lint("--allow-local-commands", "a.txt")
        self.assertEqual("a.txt", data["findings"][0]["path"])

    def test_command_core_argv0_is_confined_to_the_base_dir(self) -> None:
        base = self.root / "base"
        base.mkdir()
        (self.root / "outside.py").write_text("print(1)\n", encoding="utf-8")
        (base / "ok.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
        args = lint.build_parser().parse_args(["--timeout", "5"])
        scope = lint.Scope(self.ws, self.ws)
        self.write("a.txt", "x\n")
        scope.add(self.ws / "a.txt")
        items = [("a.txt", "x\n")]

        def run(argv0: str) -> None:
            core = lint.Rule("SR1", "t", [], "core", str(base), "f.md")
            lint.run_command_check(core, {}, {"argv": [argv0, "{file}"]}, items, scope, args, [])

        run("ok.py")  # accepted: relative, inside the base
        for bad in (str(self.root / "outside.py"), "../outside.py", "sub/../../outside.py"):
            with self.subTest(argv0=bad), self.assertRaises(lint.LintError):
                run(bad)
        try:
            os.symlink(self.root / "outside.py", base / "link.py")
        except (OSError, NotImplementedError):
            return  # symlinks unavailable on this host
        with self.assertRaises(lint.LintError):
            run("link.py")


class SelfTestTests(LintCase):
    def selftest(self, *argv: str):
        return self.run_lint("--self-test", *argv)

    def sample(self, **over) -> dict:
        check = {"kind": "forbid_pattern", "files": ["**/*.txt"], "level": "warn", "params": {"regex": "TODO", "scope": "line"},
                 "examples": {"fail": [{"path": "a.txt", "content": "TODO"}], "pass": [{"path": "a.txt", "content": "ok"}]}}
        check.update(over)
        return check

    def leftovers(self) -> list[str]:
        base = self.ws / "tmp" / "idev-std" / "lint-selftest"
        return [p.name for p in base.iterdir()] if base.exists() else []

    def test_selftest_passes_without_a_git_repository_and_cleans_up(self) -> None:
        self.setup_rules(rule("LR001", self.sample()))
        code, data = self.selftest("--rule", "LR001")  # central rules carry examples too
        self.assertEqual((0, 1, 2), (code, data["checks"], data["examples"]))
        self.assertEqual([], self.leftovers())
        self.assertFalse((self.ws / ".git").exists())

    def test_selftest_example_behaviour_is_enforced(self) -> None:
        bad_fail = self.sample(examples={"fail": [{"path": "a.txt", "content": "fine"}]})
        bad_pass = self.sample(examples={"fail": [{"path": "a.txt", "content": "TODO"}], "pass": [{"path": "a.txt", "content": "TODO"}]})
        for label, check in (("fail", bad_fail), ("pass", bad_pass)):
            with self.subTest(label):
                self.setup_rules(rule("LR001", check))
                code, data = self.selftest()
                self.assertEqual((2, ["LINT_EXAMPLE_FAILED"]), (code, [d["code"] for d in data["diagnostics"]]))
        self.assertEqual([], self.leftovers())

    def test_selftest_missing_fail_example_is_untested_but_command_is_exempt(self) -> None:
        self.setup_rules(rule("LR001", self.sample(examples={"pass": [{"path": "a.txt", "content": "ok"}]})))
        code, data = self.selftest()
        self.assertEqual((2, ["LINT_CHECK_UNTESTED"]), (code, [d["code"] for d in data["diagnostics"]]))
        command = {"kind": "command", "files": ["*"], "level": "warn", "params": {"argv": ["x.py"]}}
        self.setup_rules(rule("LR001", command))
        self.assertEqual(0, self.selftest()[0])

    def test_selftest_unsafe_example_path_is_rejected(self) -> None:
        for path in ("../x.txt", "/abs/x.txt"):
            with self.subTest(path=path):
                self.setup_rules(rule("LR001", self.sample(examples={"fail": [{"path": path, "content": "TODO"}]})))
                code, data = self.selftest()
                self.assertEqual((2, "LINT_CHECK_INVALID"), (code, data["diagnostics"][0]["code"]))
        self.assertFalse((self.ws.parent / "x.txt").exists())

    def test_selftest_example_params_lower_a_threshold(self) -> None:
        big = {"kind": "max_lines", "files": ["**/main.go"], "level": "warn", "params": {"max": 1000},
               "examples": {"fail": [{"path": "cmd/a/main.go", "content": "1\n2\n3\n", "params": {"max": 2}}],
                            "pass": [{"path": "cmd/a/main.go", "content": "1\n2\n", "params": {"max": 2}}]}}
        self.setup_rules(rule("LR001", big))
        self.assertEqual(0, self.selftest()[0])
        for over in ({"max": "2"}, {"other": 2}):
            with self.subTest(over=over):
                bad = json.loads(json.dumps(big))
                bad["examples"]["fail"][0]["params"] = over
                self.setup_rules(rule("LR001", bad))
                code, data = self.selftest()
                self.assertEqual((2, "LINT_CHECK_INVALID"), (code, data["diagnostics"][0]["code"]))

    def test_selftest_commit_examples_and_file_option(self) -> None:
        commit = {"kind": "commit_message", "level": "error", "params": {"regex": "^feat"},
                  "examples": {"fail": [{"message": "oops"}], "pass": [{"message": "feat: x"}]}}
        path = self.write("rules.md", rule("LR001", commit))
        code, data = self.selftest("--file", str(path))
        self.assertEqual((0, 2), (code, data["examples"]))

    def test_selftest_file_option_reports_invalid_blocks(self) -> None:
        path = self.write("rules.md", "## LR001 a\n```json idevstd-check\n{nope\n```\n")
        code, data = self.selftest("--file", str(path))
        self.assertEqual((2, "LINT_CHECK_INVALID"), (code, data["diagnostics"][0]["code"]))
        self.assertIn("LR001", data["diagnostics"][0]["message"])

    def test_selftest_references_pass(self) -> None:
        self.setup_rules("## LR001 plain\n\nx\n")
        code, data = self.selftest()
        self.assertEqual((0, True), (code, data["ok"]), data)


class BuiltinSecurityRuleTests(LintCase):
    """SR1301 ships with the core rules and catches hard-coded secrets without noise."""

    def setUp(self) -> None:
        super().setUp()
        self.setup_rules("## LR001 plain\n\nlocal rule\n")

    def run_sr1301(self, files: dict[str, str]):
        repo = self.init_repo()
        for name, text in files.items():
            self.write(name, text)
        git(repo, "add", "-A")
        return self.run_lint("--staged", "--rule", "SR1301")

    def test_sr1301_is_builtin_forbid_pattern_at_error(self) -> None:
        code, data = self.run_lint("--list", "--rule", "SR1301")
        self.assertEqual(0, code)
        rules = [r for r in data["rules"] if r["rule_id"] == "SR1301"]
        self.assertEqual([("core", ["forbid_pattern"], ["error"])],
                         [(r["origin"], r["kinds"], r["levels"]) for r in rules])
        self.assertEqual([], [d for d in data["diagnostics"] if d["code"] == "LINT_MARKER_MISMATCH"])

    def test_sr1301_blocks_secret_headers_and_akia_but_allows_env_and_test_files(self) -> None:
        pem_hdr = "-----BEGIN " + "PRIVATE KEY-----"
        rsa_hdr = "-----BEGIN RSA " + "PRIVATE KEY-----"
        akia = "AKIA" + "0" * 16
        code, data = self.run_sr1301({
            "src/config.go": (
                f'const pem = "{pem_hdr}"\n'
                f'const id = "{akia}"\n'
                'key := os.Getenv("API_KEY")\n'
            ),
            "src/config_test.go": f'const id = "{akia}"\n',
            "tests/fixture.go": f'const pem = "{rsa_hdr}"\n',
            "testdata/data.txt": f'{akia}\n',
            "docs/example.md": f'{akia}\n',
        })
        self.assertEqual(1, code)
        got = [(f["rule_id"], f["path"], f["line"], f["level"]) for f in data["findings"]]
        self.assertEqual([("SR1301", "src/config.go", 1, "error"),
                          ("SR1301", "src/config.go", 2, "error")], got)
        self.assertEqual("移除硬编码密钥/私钥，改用环境变量或安全凭据存储", data["findings"][0]["fix"])

    def test_sr1301_clean_workspace_passes(self) -> None:
        code, data = self.run_sr1301({"src/config.go": 'key := os.Getenv("API_KEY")\n'})
        self.assertEqual((0, []), (code, data["findings"]))


if __name__ == "__main__":
    unittest.main()
