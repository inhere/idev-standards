#!/usr/bin/env python3
"""Run the Plugin test suite fast: on a local-filesystem snapshot, one process per file.

Why: on a 9p/drvfs mount (WSL2, dev containers on a Windows drive) every file
operation costs ~50x a native one, and the tests copy the Plugin, create Git
fixtures and read many files. The same 549 tests take ~400 s in place and
~30 s on a native filesystem with per-file parallelism.

The snapshot is a fresh `git clone` of HEAD plus the working tree's tracked
diff and untracked (non-ignored) files, so results match the current edits,
including the tests that require a clean HEAD (they fail on a dirty tree in
place too). Files that rebuild the shared source-validation workspace under
tmp/_cache/<branch>/ run sequentially in one worker.

Usage:
  python3 scripts/run_tests.py                 # snapshot + parallel run
  python3 scripts/run_tests.py -p resolver     # only files whose name contains "resolver"
  python3 scripts/run_tests.py --in-place      # run in this checkout (no snapshot)
  python3 scripts/run_tests.py -j 4 --keep     # 4 workers, keep the snapshot

Logs go to tmp/test-runs/<timestamp>/ in this checkout; exit code is 1 when any
file fails.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TESTS = Path("plugins/inhere-dev-standards/scripts/tests")
# These rebuild tmp/_cache/<branch>/context-budget-source-workspace and race
# when run in parallel.
SHARED_CACHE_FILES = (
    "test_context_budget.py",
    "test_planning_reliability.py",
    "integration/test_project_contracts.py",
)


def _git(*args: str, cwd: Path, data: bytes | None = None) -> bytes:
    result = subprocess.run(["git", *args], cwd=cwd, input=data, capture_output=True, check=False)
    if result.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: {result.stderr.decode('utf-8', 'replace').strip()}")
    return result.stdout


def _remove_tree(target: Path) -> None:
    """Remove a directory tree, clearing Windows read-only bits (e.g. .git/objects)."""
    def _onexc(func, path, _exc):
        try:
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
        func(path)

    shutil.rmtree(target, onexc=_onexc)


def snapshot(target: Path) -> Path:
    """Clone HEAD to a local filesystem and replay the working tree's edits."""
    if target.exists():
        _remove_tree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    branch = _git("branch", "--show-current", cwd=REPO).decode().strip() or "main"
    _git("clone", "-q", "--no-hardlinks", "-b", branch, str(REPO), str(target), cwd=REPO)
    for key in ("user.name", "user.email"):
        value = subprocess.run(["git", "config", key], cwd=REPO, capture_output=True, text=True).stdout.strip()
        if value:
            _git("config", key, value, cwd=target)
    diff = _git("diff", "--binary", "HEAD", cwd=REPO)
    if diff:
        _git("apply", "--whitespace=nowarn", "-", cwd=target, data=diff)
    for rel in _git("ls-files", "--others", "--exclude-standard", "-z", cwd=REPO).decode().split("\0"):
        if rel:
            (target / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / rel, target / rel)
    return target


def default_snapshot_dir() -> Path:
    base = Path(os.environ.get("IDEV_TEST_SNAPSHOT_ROOT") or Path.home() / ".cache" / "idev-std-tests")
    return base / REPO.name




def isolated_environment(home: Path, tmp_dir: Path | None = None) -> dict[str, str]:
    """Environment for a test process that ignores the developer's real global home.

    IDEV_STD_HOME points at an empty directory and IDEV_STD_CONFIG at a file that
    never exists, so ~/.idevstd/config.json cannot change a result. Runtime and
    rule-pack roots are isolated too.
    """
    environment = os.environ.copy()
    environment["IDEV_STD_HOME"] = str(home)
    environment["IDEV_STD_CONFIG"] = str(home / "no-such-config.json")
    environment["IDEV_STD_RUNTIME_ROOT"] = str(home / "runtime")
    environment["IDEV_STD_PACKS_ROOT"] = str(home / "packs")
    environment["PYTHONUTF8"] = "1"
    if tmp_dir is not None:
        resolved_tmp = str(tmp_dir.resolve())
        environment["TMP"] = resolved_tmp
        environment["TEMP"] = resolved_tmp
        environment["TMPDIR"] = resolved_tmp
    return environment


def run_file(root: Path, rel: str, environment: dict[str, str] | None = None) -> tuple[str, int, float, str]:
    started = time.monotonic()
    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(TESTS), "-t", str(TESTS), "-p", Path(rel).name],
        cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", env=environment,
    )
    return rel, result.returncode, time.monotonic() - started, result.stdout + result.stderr


def run_group(
    root: Path, files: list[str], environment: dict[str, str] | None = None
) -> list[tuple[str, int, float, str]]:
    return [run_file(root, rel, environment) for rel in files]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-p", "--pattern", help="only test files whose path contains this text")
    parser.add_argument("-j", "--jobs", type=int, default=min(8, os.cpu_count() or 2))
    parser.add_argument("--in-place", action="store_true", help="run in this checkout instead of a snapshot")
    parser.add_argument("--snapshot-dir", type=Path, help="snapshot location (default ~/.cache/idev-std-tests/<repo>)")
    parser.add_argument("--keep", action="store_true", help="keep the snapshot after the run")
    args = parser.parse_args()

    started = time.monotonic()
    root = REPO if args.in_place else snapshot(args.snapshot_dir or default_snapshot_dir())
    prepared = time.monotonic() - started
    files = sorted(p.relative_to(root / TESTS).as_posix() for p in (root / TESTS).glob("test_*.py"))
    files += sorted(p.relative_to(root / TESTS).as_posix() for p in (root / TESTS).glob("integration/test_*.py"))
    if args.pattern:
        files = [f for f in files if args.pattern in f]
    serial = [f for f in files if f in SHARED_CACHE_FILES]
    groups = [[f] for f in files if f not in SHARED_CACHE_FILES] + ([serial] if serial else [])

    log_dir = REPO / "tmp" / "test-runs" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    log_dir.mkdir(parents=True, exist_ok=True)
    home = log_dir / "idev-std-home"
    home.mkdir(exist_ok=True)
    tmp_dir = REPO / "tmp" / "_t"
    if tmp_dir.exists():
        _remove_tree(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    environment = isolated_environment(home, tmp_dir)

    results: list[tuple[str, int, float, str]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        for batch in pool.map(lambda group: run_group(root, group, environment), groups):
            results.extend(batch)

    failures: list[str] = []
    failed_outputs: list[tuple[str, str]] = []
    total = 0
    for rel, code, seconds, output in sorted(results, key=lambda item: -item[2]):
        (log_dir / (rel.replace("/", "__") + ".log")).write_text(output, encoding="utf-8")
        ran = re.search(r"Ran (\d+) test", output)
        total += int(ran.group(1)) if ran else 0
        # unittest exits 5 when a file defines no tests.
        status = "OK" if code in (0, 5) else "FAIL"
        print(f"{seconds:6.1f}s  {status:4}  {rel}")
        failures += sorted(set(re.findall(r"^(?:FAIL|ERROR): .*$", output, re.M)))
        if code not in (0, 5):
            failed_outputs.append((rel, output))
    for line in failures:
        print(line)
    for rel, output in failed_outputs[:5]:
        tail = "\n".join(output.splitlines()[-40:])
        print(f"--- tail of {rel} ---\n{tail}")
    print(f"{total} tests in {len(results)} files, {len(failures)} failing; "
          f"snapshot {prepared:.1f}s, total {time.monotonic() - started:.1f}s; logs {log_dir.relative_to(REPO)}")
    if tmp_dir.exists():
        try:
            _remove_tree(tmp_dir)
        except OSError:
            pass
    if not args.in_place and not args.keep:
        try:
            _remove_tree(root)
        except OSError:
            pass
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
