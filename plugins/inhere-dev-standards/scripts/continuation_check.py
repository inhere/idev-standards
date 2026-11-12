#!/usr/bin/env python3
"""Fail-closed SUPMODE continuation decision engine.

Contract: docs/design/supmode-continuation-hooks-contract.md. Every required
state field must be present with the right type; a missing field is never
defaulted to "may continue".
"""
import argparse, hashlib, json, os, pathlib, sys, tempfile, time

MODES = {"SUPERVISED_DELEGATION", "DIRECT_CONTINUOUS"}
STATUSES = {"running", "blocked", "complete", "failed_terminal"}
CONTINUOUS_REQUESTS = {"CONTINUE_UNTIL_PLAN_COMPLETE", "CONTINUE_UNTIL_COMPLETE", "CONTINUE"}
# (snake_case, camelCase alias, accepted types); order is the contract's field order.
REQUIRED = (
    ("schema_version", "schemaVersion", (str,)),
    ("active", None, (bool,)),
    ("status", None, (str,)),
    ("execution_request", "executionRequest", (str,)),
    ("execution_mode", "executionMode", (str,)),
    ("next_task_id", "nextTaskId", (str, type(None))),
    ("completed_tasks", "completedTasks", (list,)),
    ("in_flight_tasks", "inFlightTasks", (list,)),
    ("blocked", None, (bool,)),
    ("waiting_for_user", "waitingForUser", (bool,)),
    ("all_tasks_complete", "allTasksComplete", (bool,)),
)
_MISSING = object()

DEFAULT_STATE = ".idevstd/supmode/state.json"
LEGACY_STATES = (".claude/supmode/state.json", ".codex/supmode/state.json")
DEFAULT_COOLDOWN = ".idevstd/supmode/continuation.json"
COOLDOWN_SCHEMA_VERSION = "1"

def _get(s, snake, camel=None, default=_MISSING):
    if snake in s: return s[snake]
    if camel and camel in s: return s[camel]
    return default

def _stop(code, message, mode=None):
    result = {"decision": "STOP", "reason_code": code, "next_task": None,
              "resume_action": "STOP", "message": message}
    if mode is not None: result["execution_mode"] = mode
    return result

def _uses_camel(state):
    """True when any known field is supplied only through its deprecated camelCase alias."""
    names = [(snake, camel) for snake, camel, _t in REQUIRED] + [
        ("next_task_title", "nextTaskTitle"), ("last_task", "lastTask")]
    return any(camel and snake not in state and camel in state for snake, camel in names)

def check(state):
    result = _decide(state)
    if isinstance(state, dict) and _uses_camel(state):
        result["deprecated_casing"] = True
    return result

def _decide(state):
    if not isinstance(state, dict):
        return _stop("INVALID_STATE", "State must be a JSON object")
    f = {}
    for snake, camel, types in REQUIRED:
        value = _get(state, snake, camel)
        if value is _MISSING:
            return _stop("INVALID_STATE", f"Required state field {snake} is missing")
        if not isinstance(value, types):
            return _stop("INVALID_STATE", f"State field {snake} has an invalid type")
        f[snake] = value
    mode = f["execution_mode"].upper()
    if mode not in MODES:
        return _stop("INVALID_STATE", "execution_mode must be SUPERVISED_DELEGATION or DIRECT_CONTINUOUS")
    status = f["status"].lower()
    if status not in STATUSES:
        return _stop("INVALID_STATE", "status must be running, blocked, complete or failed_terminal")
    if not f["active"]:
        return _stop("NO_ACTIVE_SUPMODE", "SUPMODE is not active")
    if f["execution_request"].upper() not in CONTINUOUS_REQUESTS:
        return _stop("EXECUTION_REQUEST_MISSING", "No continuous execution request")
    if f["blocked"] or status == "blocked":
        return _stop("BLOCKED", "Execution is blocked", mode)
    if f["waiting_for_user"]:
        return _stop("WAITING_FOR_USER", "Waiting for user decision", mode)
    if status == "failed_terminal":
        return _stop("FAILED_TERMINAL", "Run reached a terminal failure", mode)
    if f["all_tasks_complete"] or status == "complete":
        return _stop("ALL_TASKS_COMPLETE", "All tasks are complete", mode)
    if f["in_flight_tasks"]:
        return _stop("IN_FLIGHT_TASKS", "Worker tasks are still in flight", mode)
    last = _get(state, "last_task", "lastTask", None)
    if isinstance(last, dict) and last.get("status") in {"completed", "done"}:
        if not all(last.get(k) is True for k in ("accepted", "progress_written", "commit_recorded")):
            return _stop("LAST_TASK_NOT_CLOSED", "Last task closure evidence is incomplete", mode)
    tid = f["next_task_id"]
    if not tid:
        return _stop("ALL_TASKS_COMPLETE", "No next task is available", mode)
    title = _get(state, "next_task_title", "nextTaskTitle", None)
    action = ("READ_STATE_AND_DISPATCH_NEXT_TASK" if mode == "SUPERVISED_DELEGATION"
              else "READ_STATE_AND_EXECUTE_NEXT_TASK")
    return {"decision": "CONTINUE", "reason_code": "NEXT_TASK_AVAILABLE", "execution_mode": mode,
            "next_task": {"id": tid, "title": title},
            "resume_action": action,
            "message": f"CONTINUE_REMINDER: next task {tid} is available"}

def resolve_state_path(workspace=None, override=None):
    """Return (path, source). source: "override" | "default" | "legacy".

    ``override`` (or IDEV_SUPMODE_STATE_FILE) wins. Otherwise the default
    ``<workspace>/.idevstd/supmode/state.json`` is used; if it does not exist the
    legacy locations are tried read-only. When nothing exists the default is returned.
    """
    chosen = override or os.environ.get("IDEV_SUPMODE_STATE_FILE")
    if chosen:
        return pathlib.Path(chosen), "override"
    ws = pathlib.Path(workspace or ".")
    default = ws / DEFAULT_STATE
    if not default.exists():
        for legacy in LEGACY_STATES:
            if (ws / legacy).exists():
                return ws / legacy, "legacy"
    return default, "default"

def cooldown_path(workspace=None):
    """Unified cooldown/count record path; IDEV_SUPMODE_COOLDOWN_FILE wins."""
    env = os.environ.get("IDEV_SUPMODE_COOLDOWN_FILE")
    return pathlib.Path(env) if env else pathlib.Path(workspace or ".") / DEFAULT_COOLDOWN

def resolve_cooldown_path(workspace, state_path, source):
    """Record path for a resolved state file (shared by the wrapper and the hook).

    An explicit state file keeps its record beside it unless the env override is set.
    """
    if source == "override" and not os.environ.get("IDEV_SUPMODE_COOLDOWN_FILE"):
        return pathlib.Path(state_path).parent / "continuation.json"
    return cooldown_path(workspace)

def carried_count(previous, now, window=None):
    """Reminders already emitted in this SUPMODE run, from the previous record.

    The count accumulates across fingerprint changes (progress is exactly when the
    next reminder is legitimate, so a change must not reset it or the limit could
    never be reached). It restarts at 0 when the record is older than ``window``
    seconds (IDEV_SUPMODE_COUNT_WINDOW_SEC, default 3600): a stale record belongs
    to an earlier run.
    """
    if window is None:
        try: window = float(os.environ.get("IDEV_SUPMODE_COUNT_WINDOW_SEC", 3600))
        except ValueError: window = 3600.0
    try:
        count = int(previous.get("count", 0)); last = float(previous.get("last_at", 0))
    except (TypeError, ValueError):
        return 0
    return count if now - last <= window else 0

def state_fingerprint(state):
    """Stable sha256 over next_task_id, completed_tasks and last_task (either casing)."""
    s = state if isinstance(state, dict) else {}
    norm = {"next_task_id": _get(s, "next_task_id", "nextTaskId", None),
            "completed_tasks": _get(s, "completed_tasks", "completedTasks", None),
            "last_task": _get(s, "last_task", "lastTask", None)}
    raw = json.dumps(norm, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

def read_cooldown(path):
    """Read the continuation record; missing/corrupt/non-object returns {}."""
    try:
        data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}

def write_cooldown(path, fingerprint, count, agent, at=None):
    """Atomically write {schema_version, state_fingerprint, last_at, count, agent}."""
    path = pathlib.Path(path)
    record = {"schema_version": COOLDOWN_SCHEMA_VERSION, "state_fingerprint": fingerprint,
              "last_at": time.time() if at is None else at, "count": count, "agent": agent}
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(record, fh, sort_keys=True)
        os.replace(tmp, path)
    except Exception:
        try: os.unlink(tmp)
        except OSError: pass
        raise
    return record

def main():
    p = argparse.ArgumentParser(); p.add_argument("state", nargs="?"); p.add_argument("--state", dest="state_opt")
    a = p.parse_args(); path = a.state_opt or a.state
    try:
        if path:
            data = json.load(open(path, encoding="utf-8")); info = {}
        else:
            sp, src = resolve_state_path()
            if sp.exists():
                data = json.load(open(sp, encoding="utf-8"))
                info = {"state_path": str(sp), "state_source": src}
            else:
                data = json.load(sys.stdin); info = {}
        result = check(data); result.update(info)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    except Exception as e:
        print(json.dumps(_stop("INVALID_STATE", str(e)), ensure_ascii=False, sort_keys=True))
    return 0

if __name__ == "__main__": sys.exit(main())
