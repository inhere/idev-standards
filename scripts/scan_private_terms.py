#!/usr/bin/env python3
"""Scan a Git repository for maintainer-private terms before it is published.

The term list is kept outside this repository (maintainer private term list,
path in ``IDEV_STD_PRIVATE_TERMS``). One entry per line; ``#`` starts a
comment; a plain line is a case-insensitive substring; a ``re:`` line is a
case-insensitive Python regular expression.

Scanned surfaces: tracked file contents and paths, commit messages reachable
from ``--history`` (default ``HEAD``), annotated tag messages, and any
``--text`` files (for example release-note drafts).

Usage:
  python3 scripts/scan_private_terms.py --repo <dir> [--terms <file>] \
      [--history <rev>] [--text <file>]...

Exit codes: 0 no hits; 1 hits (JSON report on stdout); 2 term list missing or
unreadable, or the repository history cannot be read.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ENV_TERMS = "IDEV_STD_PRIVATE_TERMS"


class ScanInputError(Exception):
    pass


def load_terms(path: str | None) -> list[tuple[str, re.Pattern[str]]]:
    source = path or os.environ.get(ENV_TERMS)
    if not source:
        raise ScanInputError(f"no term list: pass --terms or set {ENV_TERMS}")
    try:
        lines = Path(source).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ScanInputError(f"term list unreadable: {exc}") from exc
    terms = []
    for line in lines:
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        pattern = entry[3:] if entry.startswith("re:") else re.escape(entry)
        try:
            terms.append((entry, re.compile(pattern, re.IGNORECASE)))
        except re.error as exc:
            raise ScanInputError(f"invalid term {entry!r}: {exc}") from exc
    if not terms:
        raise ScanInputError("term list is empty")
    return terms


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", check=False)
    if completed.returncode != 0:
        raise ScanInputError(f"git {' '.join(args)} failed: {completed.stderr.strip()}")
    return completed.stdout


def _surfaces(repo: Path, history: str, texts: list[str]):
    for rel in _git(repo, "ls-files", "-z").split("\0"):
        if not rel:
            continue
        yield "path", rel, rel
        try:
            yield "content", rel, (repo / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
    for record in _git(repo, "log", "--format=%H%x00%B%x1e", history).split("\x1e"):
        if record.strip():
            commit, _, body = record.strip("\n").partition("\0")
            yield "commit", commit, body
    for line in _git(repo, "for-each-ref", "--format=%(refname:short)%00%(objecttype)", "refs/tags").splitlines():
        name, _, kind = line.partition("\0")
        if kind == "tag":  # annotated only; a lightweight tag has no message of its own
            yield "tag", name, _git(repo, "tag", "-l", "--format=%(contents)", name)
    for text in texts:
        yield "text", text, Path(text).read_text(encoding="utf-8", errors="replace")


def scan(repo: Path, terms: list[tuple[str, re.Pattern[str]]], history: str = "HEAD", texts: list[str] | None = None) -> list[dict]:
    hits: list[dict] = []
    seen: set[tuple[str, str, str, int]] = set()
    for where, path, text in _surfaces(repo, history, texts or []):
        for number, line in enumerate(text.splitlines() or [text], start=1):
            for entry, pattern in terms:
                if pattern.search(line):
                    key = (entry, where, path, number)
                    if key not in seen:
                        seen.add(key)
                        hits.append({"term": entry, "where": where, "path": path, "line": number})
    return hits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan a repository for maintainer-private terms.")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--terms")
    parser.add_argument("--history", default="HEAD")
    parser.add_argument("--text", action="append", default=[])
    args = parser.parse_args(argv)
    try:
        terms = load_terms(args.terms)
        hits = scan(Path(args.repo).resolve(), terms, args.history, args.text)
    except ScanInputError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps({"hits": hits}, ensure_ascii=False))
    return 1 if hits else 0


if __name__ == "__main__":
    raise SystemExit(main())
