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
import re
import sys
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


def run(args: argparse.Namespace) -> int:
    if args.list:
        return cmd_list(args)
    raise LintError("LINT_USAGE", "this mode is not implemented yet")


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
    raise SystemExit(2)


if __name__ == "__main__":
    sys.exit(main())
