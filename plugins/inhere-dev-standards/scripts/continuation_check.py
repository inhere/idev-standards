#!/usr/bin/env python3
"""Fail-closed SUPMODE continuation decision engine.

Contract: docs/design/supmode-continuation-hooks-contract.md. Every required
state field must be present with the right type; a missing field is never
defaulted to "may continue".
"""
import argparse, json, sys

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

def _get(s, snake, camel=None, default=_MISSING):
    if snake in s: return s[snake]
    if camel and camel in s: return s[camel]
    return default

def _stop(code, message, mode=None):
    result = {"decision": "STOP", "reason_code": code, "next_task": None,
              "resume_action": "STOP", "message": message}
    if mode is not None: result["execution_mode"] = mode
    return result

def check(state):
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

def main():
    p = argparse.ArgumentParser(); p.add_argument("state", nargs="?"); p.add_argument("--state", dest="state_opt")
    a = p.parse_args(); path = a.state_opt or a.state
    try:
        data = json.load(open(path, encoding="utf-8")) if path else json.load(sys.stdin)
        print(json.dumps(check(data), ensure_ascii=False, sort_keys=True))
    except Exception as e:
        print(json.dumps(_stop("INVALID_STATE", str(e)), ensure_ascii=False, sort_keys=True))
    return 0

if __name__ == "__main__": sys.exit(main())
