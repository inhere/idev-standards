#!/usr/bin/env python3
"""Codex session-end wrapper for SUPMODE continuation.

This adapter deliberately delegates policy to ``continuation_check``.  It is
safe to call from a runner before ending a turn, or with ``--consume`` to
revalidate a previously emitted reminder.

Usage (preferred, via the ``idevstd`` PATH binary, routed to the
workspace-pinned release):
    idevstd script codex_continuation_wrapper --state <file>
    idevstd script codex_continuation_wrapper --consume --state <file>   # reads the reminder JSON from stdin

Fallback (direct invocation against a specific release checkout, when the
``idevstd`` binary is not installed):
    python3 <release>/plugins/inhere-dev-standards/scripts/codex_continuation_wrapper.py --state <file>
"""
import argparse, json, os, pathlib, sys, time

from continuation_check import (check, cooldown_path, read_cooldown, resolve_state_path,
                                state_fingerprint, write_cooldown)


def state_path(value=None):
    """Explicit value, IDEV_SUPMODE_STATE_FILE, then .idevstd default with legacy fallback."""
    return resolve_state_path(override=value)[0]


def _stop(code, message):
    return {"decision": "STOP", "reason_code": code, "next_task": None,
            "resume_action": "STOP", "message": message}


def evaluate(path=None, marker=None, cooldown_seconds=30, max_runs=8, record=True):
    """Read current state and return a runner-consumable decision.

    ``record=False`` re-evaluates without touching the cooldown marker, so a
    consume pass never counts as an extra emitted reminder.
    """
    path, source = resolve_state_path(override=path)
    try:
        with path.open(encoding="utf-8") as fh:
            raw = json.load(fh)
        result = check(raw)
    except Exception as exc:
        return _stop("INVALID_STATE", f"Unable to read state: {exc}")
    if result.get("decision") != "CONTINUE":
        return result
    if marker is None:
        marker = cooldown_path()
        # An explicit state file keeps its record beside it unless the env override is set.
        if source == "override" and not os.environ.get("IDEV_SUPMODE_COOLDOWN_FILE"):
            marker = path.parent / "continuation.json"
    marker = pathlib.Path(marker)
    fingerprint = state_fingerprint(raw)
    now = time.time()
    previous = read_cooldown(marker)
    same = previous.get("state_fingerprint") == fingerprint
    count = int(previous.get("count", 0)) if same else 0
    if count >= max_runs:
        return _stop("MAX_CONTINUATIONS", "Continuation limit reached for next task")
    if same and now - float(previous.get("last_at", 0)) < cooldown_seconds:
        return _stop("COOLDOWN", "Continuation reminder is within cooldown window")
    if record:
        write_cooldown(marker, fingerprint, count + 1, "codex", now)
    result.update({"type": "CONTINUE_REMINDER", "protocol_version": "1",
                   "state_file": str(path), "state_source": source, "runner_action": "START_NEXT_SUPERVISOR_TURN"})
    return result


def consume(reminder, path=None):
    """Re-read state and reject stale reminders before a runner resumes."""
    if not isinstance(reminder, dict) or reminder.get("type") != "CONTINUE_REMINDER":
        return _stop("INVALID_REMINDER", "Reminder payload is invalid")
    current = evaluate(path, cooldown_seconds=0, record=False)
    if current.get("decision") != "CONTINUE":
        return current
    old = (reminder.get("next_task") or {}).get("id")
    new = (current.get("next_task") or {}).get("id")
    if old != new:
        return _stop("STALE_REMINDER", "State changed since reminder was emitted")
    return current


def main():
    p = argparse.ArgumentParser(); p.add_argument("--state"); p.add_argument("--consume", action="store_true")
    a = p.parse_args()
    if a.consume:
        try: payload = json.load(sys.stdin)
        except Exception as exc: payload = {"error": str(exc)}
        out = consume(payload, a.state)
    else:
        out = evaluate(a.state)
    print(json.dumps(out, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
