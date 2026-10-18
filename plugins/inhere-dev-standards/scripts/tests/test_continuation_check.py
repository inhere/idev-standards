import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
from continuation_check import check, REQUIRED

def base():
    return {"schema_version": "1", "active": True, "status": "running",
            "execution_request": "CONTINUE_UNTIL_PLAN_COMPLETE", "execution_mode": "SUPERVISED_DELEGATION",
            "next_task_id": "T2", "next_task_title": "next", "completed_tasks": ["T1"],
            "in_flight_tasks": [], "blocked": False, "waiting_for_user": False, "all_tasks_complete": False}

def test_next_task_continue():
    r = check(base()); assert r["decision"] == "CONTINUE"; assert r["reason_code"] == "NEXT_TASK_AVAILABLE"

def test_camel_case_compatibility():
    s = {"schemaVersion": "1", "active": True, "status": "running", "executionRequest": "continue",
         "executionMode": "DIRECT_CONTINUOUS", "nextTaskId": "T1", "nextTaskTitle": "x", "completedTasks": [],
         "inFlightTasks": [], "blocked": False, "waitingForUser": False, "allTasksComplete": False}
    assert check(s)["decision"] == "CONTINUE"

def test_execution_mode_is_returned_and_changes_action():
    assert check(base())["execution_mode"] == "SUPERVISED_DELEGATION"
    s = base(); s["execution_mode"] = "DIRECT_CONTINUOUS"
    assert check(s)["resume_action"] == "READ_STATE_AND_EXECUTE_NEXT_TASK"

def test_missing_or_invalid_execution_mode_fails_closed():
    s = base(); del s["execution_mode"]
    assert check(s)["reason_code"] == "INVALID_STATE"
    s = base(); s["execution_mode"] = "UNKNOWN"
    assert check(s)["reason_code"] == "INVALID_STATE"

def test_every_required_field_missing_fails_closed():
    for snake, _camel, _types in REQUIRED:
        s = base(); del s[snake]
        assert check(s)["reason_code"] == "INVALID_STATE", snake

def test_wrong_type_fails_closed():
    s = base(); s["blocked"] = "false"
    assert check(s)["reason_code"] == "INVALID_STATE"
    s = base(); s["in_flight_tasks"] = "T1"
    assert check(s)["reason_code"] == "INVALID_STATE"

def test_status_enum_maps_to_contract_codes():
    s = base(); s["status"] = "blocked"; assert check(s)["reason_code"] == "BLOCKED"
    s = base(); s["status"] = "complete"; assert check(s)["reason_code"] == "ALL_TASKS_COMPLETE"
    s = base(); s["status"] = "failed_terminal"; assert check(s)["reason_code"] == "FAILED_TERMINAL"
    s = base(); s["status"] = "ready"; assert check(s)["reason_code"] == "INVALID_STATE"

def test_precedence_blocked_before_complete():
    s = base(); s.update(blocked=True, all_tasks_complete=True); assert check(s)["reason_code"] == "BLOCKED"

def test_inflight_stops():
    s = base(); s["in_flight_tasks"] = ["T1"]; assert check(s)["reason_code"] == "IN_FLIGHT_TASKS"

def test_invalid_fails_closed():
    assert check({})["reason_code"] == "INVALID_STATE"
    assert check([])["reason_code"] == "INVALID_STATE"

def test_last_task_closure_required():
    s = base(); s["last_task"] = {"status":"completed", "accepted":True}; assert check(s)["reason_code"] == "LAST_TASK_NOT_CLOSED"
