#!/usr/bin/env python3
"""Run the ``idevstd-check`` blocks of the bound rules against a repository.

Exit codes: 0 no ``error`` finding, 1 at least one ``error`` finding,
2 configuration or usage error (including ``LINT_INTERNAL_ERROR``).
Standard library only; the Loader is imported lazily because ``python -I``
does not put this script's directory on ``sys.path``.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parent
PLUGIN_ROOT = SCRIPTS.parent
LOADER_SCRIPTS = PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts"
for _entry in (SCRIPTS, LOADER_SCRIPTS):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

MARKER_RE = re.compile(r"（lint[：:]\s*(error|warn)）")
LEVEL_ORDER = {"warn": 0, "error": 1}


class LintError(Exception):
    """Configuration or usage problem; reported as a diagnostic and exit code 2."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _std():
    import standards  # deferred: the regex worker must stay standard-library only

    return standards


# ---------------------------------------------------------------- glob

def _glob_regex(pattern: str) -> re.Pattern[str]:
    out: list[str] = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out))


_GLOB_CACHE: dict[str, re.Pattern[str]] = {}


def glob_match(pattern: str, rel_path: str) -> bool:
    """``**/`` matches zero or more directories, ``**`` anything, ``*``/``?`` never cross ``/``."""
    compiled = _GLOB_CACHE.get(pattern)
    if compiled is None:
        compiled = _GLOB_CACHE[pattern] = _glob_regex(pattern)
    return compiled.fullmatch(rel_path.replace("\\", "/")) is not None


# ---------------------------------------------------------------- rules

@dataclass
class Rule:
    rule_id: str
    title: str
    checks: list[dict[str, Any]]
    origin: str
    base_dir: str
    file: str


@dataclass
class Sources:
    bound: bool
    workspace_root: Path
    rules: list[Rule]
    effective: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _parse_rule_file(std, path: str, origin: str, base_dir: str) -> list[Rule]:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise LintError("LINT_CHECK_INVALID", f"{path}: cannot read rule file: {exc}") from exc
    try:
        entries = std.extract_rule_checks(text)
    except std.StandardsError as exc:
        raise LintError("LINT_CHECK_INVALID", f"{path}: {exc}") from exc
    for entry in entries:
        for check in entry["checks"]:
            regex = check.get("params", {}).get("regex")
            if regex is not None:
                try:
                    re.compile(regex)
                except re.error as exc:
                    raise LintError("LINT_CHECK_INVALID", f"{entry['rule_id']} ({path}): invalid regex: {exc}") from exc
    return [Rule(e["rule_id"], e["title"], e["checks"], origin, base_dir, path) for e in entries]


def load_sources(workspace: str | None, rule_files: list[str] | None = None) -> Sources:
    """Collect rules through the Loader (``collect_lint_sources``) or, for ``--file``, straight from files."""
    std = _std()
    if rule_files:
        start = Path(workspace or Path.cwd()).resolve()
        rules = [r for f in rule_files for r in _parse_rule_file(std, str(Path(f).resolve()), "local", str(start))]
        return Sources(False, start, rules)
    collected = std.collect_lint_sources(workspace)
    rules: list[Rule] = []
    for item in collected["rule_files"]:
        rules.extend(_parse_rule_file(std, item["path"], item["origin"], item["base_dir"]))
    return Sources(collected["bound"], Path(collected["workspace_root"]), rules, collected["effective_rules"], collected["warnings"])


def effective_overrides(sources: Sources) -> tuple[dict[str, dict[str, Any]], list[dict[str, str]]]:
    """Per-rule ``globs`` and ``params`` overrides; an expired exception is reported, never applied."""
    expired = {w.split(": ", 1)[1] for w in sources.warnings if w.startswith("expired exception: ")}
    diagnostics = [
        {"code": "LINT_EXCEPTION_EXPIRED", "level": "warn", "message": f"exception {ex_id} is past review_after and is not applied"}
        for ex_id in sorted(expired)
    ]
    exceptions: dict[str, Any] = {}
    if sources.bound:
        manifest = json.loads((sources.workspace_root / "standards.json").read_text(encoding="utf-8"))
        exceptions = {item["id"]: item for item in manifest.get("exceptions", [])}
    result: dict[str, dict[str, Any]] = {}
    for rule_id, item in sources.effective.items():
        globs: list[str] = []
        params: dict[str, Any] = {}
        for ex_id in item.get("applied_exception_ids", []):
            if ex_id in expired or ex_id not in exceptions:
                continue
            exception = exceptions[ex_id]
            if exception["type"] == "scope_exclude":
                globs.extend(g for g in exception["scope"]["path_globs"] if g not in globs)
            elif exception["type"] == "parameter_override":
                params.update(exception["parameters"])
        result[rule_id] = {"globs": globs, "params": params}
    return result, diagnostics


def marker_diagnostics(rules: list[Rule]) -> list[dict[str, str]]:
    """The title marker must equal the highest ``level`` among the rule's check blocks."""
    out: list[dict[str, str]] = []
    for rule in rules:
        match = MARKER_RE.search(rule.title)
        marker = match.group(1) if match else None
        if not rule.checks:
            expected = None
        else:
            expected = max((c["level"] for c in rule.checks), key=LEVEL_ORDER.__getitem__)
        if marker != expected:
            out.append({
                "code": "LINT_MARKER_MISMATCH", "level": "warn",
                "message": f"{rule.rule_id}: title marker is {marker or 'missing'}, check blocks say {expected or 'none'}",
            })
    return out


# ---------------------------------------------------------------- CLI

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rule_lint.py", description="Run idevstd-check blocks.")
    parser.add_argument("--workspace")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--rule", action="append", default=[])
    parser.add_argument("--allow-local-commands", action="store_true")
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--staged", action="store_true")
    parser.add_argument("--changed", action="store_true")
    parser.add_argument("--base", default="HEAD")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--commits")
    parser.add_argument("--commit-msg-file")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--file", action="append", default=[])
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--regex-worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("paths", nargs="*")
    return parser


def _emit(args: argparse.Namespace, payload: dict[str, Any], human: list[str]) -> None:
    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print("\n".join(human))


def cmd_list(args: argparse.Namespace) -> int:
    sources = load_sources(args.workspace)
    rows = [
        {
            "rule_id": r.rule_id, "origin": r.origin, "file": r.file,
            "kinds": [c["kind"] for c in r.checks], "levels": [c["level"] for c in r.checks],
        }
        for r in sources.rules if r.checks and (not args.rule or r.rule_id in args.rule)
    ]
    human = [f"{row['rule_id']} {row['origin']} {','.join(row['kinds'])} {','.join(row['levels'])}" for row in rows]
    human.append(f"{len(rows)} rule(s) with checks")
    _emit(args, {"ok": True, "rules": rows, "diagnostics": []}, human)
    return 0


# ---------------------------------------------------------------- scope

MAX_FILE_BYTES = 1024 * 1024
MAX_LINE_CHARS = 10000
SKIP_MESSAGE_PREFIXES = ("Merge ", 'Revert "', "fixup! ", "squash! ")
SCISSORS = "# ------------------------ >8 ------------------------"


def _git(cwd: Path, *args: str, data: bytes | None = None) -> bytes:
    # No GIT_* scrubbing: inside a hook GIT_INDEX_FILE selects the index being committed.
    try:
        done = subprocess.run(["git", *args], cwd=cwd, input=data, capture_output=True, check=False)
    except OSError as exc:
        raise LintError("LINT_GIT_FAILED", f"cannot run git: {exc}") from exc
    if done.returncode != 0:
        raise LintError("LINT_GIT_FAILED", f"git {' '.join(args)} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout


def _repo_root(start: Path) -> Path | None:
    try:
        return Path(_git(start, "rev-parse", "--show-toplevel").decode("utf-8").strip()).resolve()
    except LintError:
        return None


def _split_z(raw: bytes) -> list[str]:
    return [item.decode("utf-8", "replace") for item in raw.split(b"\0") if item]


def _cat_batch(repo: Path, names: list[str]) -> dict[str, bytes | None]:
    """Read ``:<path>`` blobs from the index with a single ``git cat-file --batch``."""
    names = [n for n in names if "\n" not in n]
    data = _git(repo, "cat-file", "--batch", data="".join(f":{n}\n" for n in names).encode("utf-8"))
    result: dict[str, bytes | None] = {}
    pos = 0
    for name in names:
        end = data.index(b"\n", pos)
        header = data[pos:end].split()
        pos = end + 1
        if header[-1] == b"missing":
            result[name] = None
            continue
        size = int(header[2])
        result[name] = data[pos:pos + size]
        pos += size + 1
    return result


class Scope:
    """Files under check, keyed by path relative to the manifest directory."""

    def __init__(self, workspace: Path, repo: Path | None) -> None:
        self.workspace = workspace
        self.repo = repo or workspace
        self.files: dict[str, str] = {}  # manifest-relative -> repo-relative
        self.staged: dict[str, bytes | None] | None = None
        self.diagnostics: list[dict[str, str]] = []
        self._skipped: set[str] = set()

    def add(self, absolute: Path) -> None:
        try:
            rel = absolute.relative_to(self.workspace).as_posix()
            repo_rel = absolute.relative_to(self.repo).as_posix()
        except ValueError:
            return  # outside the manifest directory (or the repository)
        self.files[rel] = repo_rel

    def skip(self, rel: str, why: str) -> None:
        if rel not in self._skipped:
            self._skipped.add(rel)
            self.diagnostics.append({"code": "LINT_FILE_SKIPPED", "level": "warn", "message": f"{rel}: skipped, {why}"})

    def text(self, rel: str) -> str | None:
        if self.staged is not None:
            raw = self.staged.get(self.files[rel])
        else:
            try:
                raw = (self.repo / self.files[rel]).read_bytes()
            except OSError:
                return None
        if raw is None:
            return None
        if len(raw) > MAX_FILE_BYTES:
            self.skip(rel, "larger than 1 MiB")
            return None
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            self.skip(rel, "not valid UTF-8")
            return None
        if any(len(line) > MAX_LINE_CHARS for line in text.split("\n")):
            self.skip(rel, "a line is longer than 10000 characters")
            return None
        return text


def build_scope(args: argparse.Namespace, start: Path, workspace: Path) -> Scope:
    repo = _repo_root(start)
    scope = Scope(workspace, repo)
    git_needed = args.staged or args.changed or args.all
    if git_needed and repo is None:
        raise LintError("LINT_USAGE", f"{start} is not inside a git repository")
    if args.staged:
        names = _split_z(_git(repo, "diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR"))
        for name in names:
            scope.add(repo / name)
        scope.staged = _cat_batch(repo, [scope.files[r] for r in scope.files])
    elif args.changed:
        names = _split_z(_git(repo, "diff", "--name-only", "-z", "--diff-filter=ACMR", args.base))
        names += _split_z(_git(repo, "ls-files", "--others", "--exclude-standard", "-z"))
        for name in dict.fromkeys(names):
            scope.add(repo / name)
    elif args.all:
        for name in _split_z(_git(repo, "ls-files", "-z")):
            scope.add(repo / name)
    else:
        for item in args.paths:
            path = Path(item).resolve()
            if path.is_dir():
                for current, dirs, files in os.walk(path):
                    dirs[:] = sorted(d for d in dirs if d != ".git")  # stable order for {files}
                    for name in sorted(files):
                        scope.add(Path(current) / name)
            else:
                scope.add(path)
    return scope


def read_messages(args: argparse.Namespace, start: Path) -> list[tuple[str, str]]:
    """(label, first line) of the messages to check; merge/revert/fixup messages are skipped."""
    messages: list[tuple[str, str]] = []
    if args.commit_msg_file:
        try:
            raw = Path(args.commit_msg_file).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise LintError("LINT_USAGE", f"cannot read commit message file: {exc}") from exc
        kept: list[str] = []
        for line in raw.splitlines():
            if line.rstrip() == SCISSORS:
                break  # `git commit -v` appends the diff below this line
            if not line.startswith("#"):
                kept.append(line)
        messages.append(("COMMIT_MSG", next(iter("\n".join(kept).strip().split("\n")), "")))
    if args.commits:
        repo = _repo_root(start)
        if repo is None:
            raise LintError("LINT_USAGE", f"{start} is not inside a git repository")
        out = _git(repo, "log", "--format=%h%x1f%B%x00", args.commits).decode("utf-8", "replace")
        for entry in out.split("\0"):
            if "\x1f" in entry:
                short, body = entry.split("\x1f", 1)
                messages.append((short.strip(), body.strip().split("\n")[0]))
    return [m for m in messages if not m[1].startswith(SKIP_MESSAGE_PREFIXES)]


# ---------------------------------------------------------------- checks

Item = tuple[str, str]  # (path or label, text)


def check_regex(kind: str, params: dict[str, Any], items: list[Item]) -> list[dict[str, Any]]:
    """Pure regex checks; this is what the isolated worker process runs."""
    pattern = re.compile(params["regex"])
    found: list[dict[str, Any]] = []
    for path, text in items:
        if kind == "forbid_pattern" and params["scope"] == "line":
            for number, line in enumerate(text.split("\n"), 1):
                if pattern.search(line):
                    found.append({"path": path, "line": number, "message": f"forbidden pattern /{params['regex']}/"})
        elif kind == "forbid_pattern":
            match = pattern.search(text)
            if match:
                found.append({"path": path, "line": text.count("\n", 0, match.start()) + 1,
                              "message": f"forbidden pattern /{params['regex']}/"})
        elif kind == "require_pattern":
            if not pattern.search(text):
                found.append({"path": path, "line": 0, "message": f"required pattern /{params['regex']}/ not found"})
        elif kind == "commit_message":
            if not pattern.search(text):
                found.append({"path": path, "line": 1, "message": f"first line does not match /{params['regex']}/"})
    return found


def check_max_lines(params: dict[str, Any], items: list[Item]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for path, text in items:
        lines = text.split("\n")
        count = len(lines) - 1 if lines and lines[-1] == "" else len(lines)
        if count > params["max"]:
            found.append({"path": path, "line": params["max"] + 1, "message": f"file has {count} lines, limit {params['max']}"})
    return found


def run_regex_check(rule: Rule, check: dict[str, Any], params: dict[str, Any], items: list[Item], args: argparse.Namespace,
                    diagnostics: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Run one regex check block in its own ``python -I`` process: Python's ``re`` cannot be interrupted in-process."""
    payload = json.dumps({"kind": check["kind"], "params": params, "items": items}).encode("utf-8")
    try:
        done = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--regex-worker"],
                              input=payload, capture_output=True, timeout=args.timeout, check=False)
    except subprocess.TimeoutExpired:
        diagnostics.append({"code": "LINT_CHECK_TIMEOUT", "level": check["level"],
                            "message": f"{rule.rule_id}: regex check exceeded {args.timeout:g}s and was stopped"})
        return []
    if done.returncode != 0:
        raise LintError("LINT_CHECK_INVALID", f"{rule.rule_id}: regex worker failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return json.loads(done.stdout.decode("utf-8"))


def _matches(check: dict[str, Any], rel: str) -> bool:
    return (any(glob_match(g, rel) for g in check.get("files", []))
            and not any(glob_match(g, rel) for g in check.get("exclude", [])))


def lint_rules(rules: list[Rule], overrides: dict[str, dict[str, Any]], scope: Scope | None,
               messages: list[Item] | None, args: argparse.Namespace) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    findings: list[dict[str, Any]] = []
    diagnostics: list[dict[str, str]] = []
    for rule in rules:
        override = overrides.get(rule.rule_id, {"globs": [], "params": {}})
        for check in rule.checks:
            kind = check["kind"]
            params = {**check["params"], **override["params"]}
            if kind == "commit_message":
                items = [m for m in (messages or [])]
            elif scope is None:
                continue
            else:
                items = []
                for rel in scope.files:
                    if _matches(check, rel):
                        text = scope.text(rel)
                        if text is not None:
                            items.append((rel, text))
            if not items:
                continue
            if kind == "max_lines":
                raw = check_max_lines(params, items)
            elif kind == "command":
                raw = run_command_check(rule, check, params, items, scope, args, diagnostics)
            else:
                raw = run_regex_check(rule, check, params, items, args, diagnostics)
            for item in raw:
                if any(glob_match(g, item["path"]) for g in override["globs"]):
                    continue
                findings.append({"rule_id": rule.rule_id, "level": check["level"], "path": item["path"],
                                 "line": item["line"], "message": item["message"], "fix": check.get("fix", "")})
    return findings, diagnostics


def run_command_check(rule: Rule, check: dict[str, Any], params: dict[str, Any], items: list[Item], scope: Scope | None,
                      args: argparse.Namespace, diagnostics: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Run an argv (never a shell) from the repository root; the working tree is read, not the index."""
    argv = list(params["argv"])
    if rule.origin in ("core", "pack"):
        std = _std()
        try:
            executable = std.safe_join(Path(rule.base_dir), argv[0])
        except std.StandardsError as exc:
            raise LintError("LINT_CHECK_INVALID", f"{rule.rule_id}: command rejected: {exc}") from exc
        if not executable.is_file():
            raise LintError("LINT_CHECK_INVALID", f"{rule.rule_id}: command script not found: {argv[0]}")
        prefix = [sys.executable, str(executable)]
    elif args.allow_local_commands:
        prefix = [argv[0]]
    else:
        diagnostics.append({"code": "LINT_COMMAND_SKIPPED", "level": "warn",
                            "message": f"{rule.rule_id}: local command skipped; pass --allow-local-commands to run it"})
        return []
    assert scope is not None
    by_repo = {scope.files[rel]: rel for rel, _ in items}
    repo_paths = [scope.files[rel] for rel, _ in items]
    rest = argv[1:]
    runs: list[tuple[list[str], str | None]] = []
    if any("{file}" in part for part in rest):
        runs = [([part.replace("{file}", path) for part in rest], path) for path in repo_paths]
    else:
        expanded: list[str] = []
        for part in rest:
            expanded.extend(repo_paths if part == "{files}" else [part])
        runs = [(expanded, None)]
    pattern = re.compile(params["output_regex"]) if params.get("output_regex") else None
    found: list[dict[str, Any]] = []
    for command_rest, current in runs:
        try:
            done = subprocess.run([*prefix, *command_rest], cwd=scope.repo, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=args.timeout, check=False, shell=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            diagnostics.append({"code": "LINT_COMMAND_FAILED", "level": "warn", "message": f"{rule.rule_id}: {type(exc).__name__}: {exc}"})
            continue
        if done.returncode == 0:
            continue
        if done.returncode != 1:
            diagnostics.append({"code": "LINT_COMMAND_FAILED", "level": "warn",
                                "message": f"{rule.rule_id}: command exited {done.returncode}: {(done.stderr or done.stdout).strip()[-200:]}"})
            continue
        lines = (done.stdout + "\n" + done.stderr).splitlines()
        fallback = by_repo.get(current, current) if current else "(command)"
        hits: list[dict[str, Any]] = []
        for line in lines if pattern else []:
            match = pattern.search(line)
            if match:
                groups = match.groupdict()
                path = groups.get("path") or current or "(command)"
                hits.append({"path": by_repo.get(path, path), "line": int(groups.get("line") or 0),
                             "message": groups.get("message") or line.strip()})
        if not hits:
            last = next((line.strip() for line in reversed(lines) if line.strip()), f"command exited 1")
            hits.append({"path": fallback, "line": 0, "message": last})
        found.extend(hits)
    return found


def format_human(findings: list[dict[str, Any]], diagnostics: list[dict[str, str]], notes: list[str]) -> list[str]:
    lines = []
    for f in findings:
        fix = f"（修复：{f['fix']}）" if f["fix"] else ""
        lines.append(f"{f['level'].upper()} {f['rule_id']} {f['path']}:{f['line']} {f['message']}{fix}")
    lines += [f"{d['level'].upper()} {d['code']} {d['message']}" for d in diagnostics]
    lines += notes
    errors = sum(1 for f in findings if f["level"] == "error")
    lines.append(f"{errors} error(s), {len(findings) - errors} warning(s), {len(diagnostics)} diagnostic(s)")
    return lines


def cmd_lint(args: argparse.Namespace) -> int:
    modes = [args.staged, args.changed, args.all, bool(args.paths)]
    if sum(modes) > 1:
        raise LintError("LINT_USAGE", "give only one of --staged, --changed, --all or PATH")
    commit_mode = bool(args.commits or args.commit_msg_file)
    if not any(modes) and not commit_mode:
        raise LintError("LINT_USAGE", "give a scope (--staged, --changed, --all, PATH) or a commit option (--commits, --commit-msg-file)")
    start = Path(args.workspace or Path.cwd()).resolve()
    sources = load_sources(args.workspace)
    overrides, diagnostics = effective_overrides(sources)
    rules = [r for r in sources.rules if not args.rule or r.rule_id in args.rule]
    diagnostics += marker_diagnostics(rules)
    workspace = sources.workspace_root.resolve()
    scope = build_scope(args, start, workspace) if any(modes) else None
    messages = read_messages(args, start) if commit_mode else None
    findings, extra = lint_rules(rules, overrides, scope, messages, args)
    diagnostics += extra + (scope.diagnostics if scope else [])
    notes: list[str] = []
    if args.staged and any(c["kind"] == "command" for r in rules for c in r.checks):
        notes.append("注：command 检查读取工作树文件，部分暂存时可能与提交内容不一致。")
    failed = any(f["level"] == "error" for f in findings) or any(d["level"] == "error" for d in diagnostics)
    _emit(args, {"ok": not failed, "findings": findings, "diagnostics": diagnostics},
          format_human(findings, diagnostics, notes))
    return 1 if failed else 0


EXAMPLE_DIR = Path("tmp") / "idev-std" / "lint-selftest"


def _check_example(rule: Rule, check: dict[str, Any], example: dict[str, Any], expect_finding: bool,
                   work: Path, args: argparse.Namespace) -> list[dict[str, str]]:
    """Problems found while running one example; an empty list means the example behaved as declared."""
    std = _std()
    label = f"{rule.rule_id} {'fail' if expect_finding else 'pass'} example"
    single = Rule(rule.rule_id, rule.title, [check], rule.origin, rule.base_dir, rule.file)
    scope = None
    messages = None
    if check["kind"] == "commit_message":
        if "message" not in example:
            return [{"code": "LINT_CHECK_INVALID", "level": "error", "message": f"{label}: commit_message needs {{message}} examples"}]
        messages = [("example", example["message"].split("\n")[0])]
    else:
        if "path" not in example:
            return [{"code": "LINT_CHECK_INVALID", "level": "error", "message": f"{label}: file checks need {{path, content}} examples"}]
        try:
            relative = std._safe_relative(example["path"])
        except std.StandardsError as exc:
            return [{"code": "LINT_CHECK_INVALID", "level": "error", "message": f"{label}: {exc}"}]
        target = work.joinpath(*relative.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(example["content"], encoding="utf-8")
        scope = Scope(work, work)
        scope.add(target)
    findings, diagnostics = lint_rules([single], {}, scope, messages, args)
    problems = [d for d in diagnostics if d["code"] in {"LINT_CHECK_TIMEOUT", "LINT_FILE_SKIPPED"}]
    if expect_finding and not findings:
        problems.append({"code": "LINT_EXAMPLE_FAILED", "level": "error", "message": f"{label} produced no finding"})
    if not expect_finding and findings:
        problems.append({"code": "LINT_EXAMPLE_FAILED", "level": "error",
                         "message": f"{label} produced a finding: {findings[0]['message']}"})
    return problems


def cmd_self_test(args: argparse.Namespace) -> int:
    sources = load_sources(args.workspace, args.file or None)
    base = sources.workspace_root.resolve() / EXAMPLE_DIR
    base.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(dir=base))  # one random directory per run, always removed
    problems: list[dict[str, str]] = []
    checks = examples = 0
    try:
        for rule in sources.rules:
            if args.rule and rule.rule_id not in args.rule:
                continue
            for check in rule.checks:
                if check["kind"] == "command":
                    continue  # the script behind a command check has its own tests
                checks += 1
                spec = check.get("examples", {})
                if not spec.get("fail"):
                    problems.append({"code": "LINT_CHECK_UNTESTED", "level": "error",
                                     "message": f"{rule.rule_id}: {check['kind']} check has no fail example"})
                for expect, key in ((True, "fail"), (False, "pass")):
                    for example in spec.get(key, []):
                        examples += 1
                        work = Path(tempfile.mkdtemp(dir=root))
                        problems.extend(_check_example(rule, check, example, expect, work, args))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    human = [f"{p['level'].upper()} {p['code']} {p['message']}" for p in problems]
    human.append(f"self-test: {checks} check(s), {examples} example(s), {len(problems)} problem(s)")
    _emit(args, {"ok": not problems, "findings": [], "diagnostics": problems, "checks": checks, "examples": examples}, human)
    return 2 if problems else 0


def run(args: argparse.Namespace) -> int:
    if args.self_test:
        return cmd_self_test(args)
    if args.list:
        return cmd_list(args)
    return cmd_lint(args)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.regex_worker:
        return regex_worker()
    try:
        return run(args)
    except LintError as exc:
        diagnostic = {"code": exc.code, "level": "error", "message": exc.message}
    except Exception as exc:  # noqa: BLE001 - any unexpected failure must exit 2, not Python's default 1
        if exc.__class__.__name__ == "StandardsError":
            diagnostic = {"code": getattr(exc, "code", "STANDARDS_ERROR"), "level": "error", "message": str(exc)}
        else:
            diagnostic = {"code": "LINT_INTERNAL_ERROR", "level": "error", "message": f"{type(exc).__name__}: {exc}"}
    _emit(args, {"ok": False, "findings": [], "diagnostics": [diagnostic]},
          [f"ERROR {diagnostic['code']} {diagnostic['message']}"])
    return 2


def regex_worker() -> int:
    """Child process: one check block's regex over its items; stdin and stdout are JSON."""
    request = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    found = check_regex(request["kind"], request["params"], [tuple(item) for item in request["items"]])
    sys.stdout.write(json.dumps(found, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
