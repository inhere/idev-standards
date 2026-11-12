#!/usr/bin/env python3
"""Stop-hook adapter shared by Claude Code, Codex and suga for SUPMODE continuation.

Usage (installed by ``idevstd hooks install``):
    idevstd script continuation_hook --agent <claude|codex|suga>

Reads one hook payload from stdin. To continue the turn it prints exactly one
line ``{"decision":"block","reason":"..."}`` and exits 0 (all three agents accept
this). Every stop path prints nothing on stdout and exits 0; internal errors
fail open (one stderr line, never continue, never block the agent). The decision
is delegated to continuation_check; ``--agent`` only labels the record.

Order: non-Stop event -> no state file -> not CONTINUE -> NO_PROGRESS (same
fingerprint as the last reminder, even when stop_hook_active) -> COOLDOWN
(IDEV_SUPMODE_COOLDOWN_SEC, default 30) -> MAX_CONTINUATIONS (state field
max_continuations, default 8; consecutive reminders: a person-started turn
(stop_hook_active=false) restarts the count, see
continuation_check.carried_count). Set IDEV_SUPMODE_DEBUG=1 to log stop codes.
"""
import argparse, json, os, sys, time

from continuation_check import (carried_count, check, read_cooldown, resolve_cooldown_path,
                                resolve_state_path, state_fingerprint, write_cooldown)

DEFAULT_COOLDOWN_SEC = 30.0
DEFAULT_MAX = 8


def _debug(code):
    if os.environ.get("IDEV_SUPMODE_DEBUG"):
        print(f"continuation_hook: stop {code}", file=sys.stderr)


def _reason(next_task):
    tid = (next_task or {}).get("id")
    return (f"CONTINUE_REMINDER: SUPMODE next task {tid} is available. Before dispatching, re-read the "
            "SUPMODE state file and the plan/SUPMODE docs. If this reminder is stale, the latest state "
            "wins. This reminder grants no new authority.")


def run(payload, agent, now=None):
    """Return the stdout line to print, or None to let the agent stop."""
    if not isinstance(payload, dict):
        return None
    if str(payload.get("hook_event_name", "")).lower() != "stop":
        return None
    workspace = payload.get("cwd") or os.getcwd()
    path, source = resolve_state_path(workspace)
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as fh:
        state = json.load(fh)
    result = check(state)
    if result.get("decision") != "CONTINUE":
        return None
    now = time.time() if now is None else now
    marker = resolve_cooldown_path(workspace, path, source)
    fingerprint = state_fingerprint(state)
    previous = read_cooldown(marker)
    if previous.get("state_fingerprint") == fingerprint:
        return _debug("NO_PROGRESS")
    try: cooldown = float(os.environ.get("IDEV_SUPMODE_COOLDOWN_SEC", DEFAULT_COOLDOWN_SEC))
    except ValueError: cooldown = DEFAULT_COOLDOWN_SEC
    try: last_at = float(previous.get("last_at", 0))
    except (TypeError, ValueError): last_at = 0.0
    if now - last_at < cooldown:
        return _debug("COOLDOWN")
    limit = state.get("max_continuations")
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
        limit = DEFAULT_MAX
    # stop_hook_active=false means the person started this turn, so the run of
    # automatic continuations restarts; the limit counts consecutive reminders.
    count = carried_count(previous, now) if payload.get("stop_hook_active") else 0
    if count >= limit:
        _debug("MAX_CONTINUATIONS")
        print("continuation_hook: continuation limit reached; request a Human Gate", file=sys.stderr)
        return None
    write_cooldown(marker, fingerprint, count + 1, agent, now)
    return json.dumps({"decision": "block", "reason": _reason(result.get("next_task"))}, ensure_ascii=False)


def main(argv=None):
    p = argparse.ArgumentParser(); p.add_argument("--agent", default="unknown")
    a, _ = p.parse_known_args(argv)
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        line = run(payload, a.agent)
    except Exception as exc:
        print(f"continuation_hook: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 0
    if line:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
