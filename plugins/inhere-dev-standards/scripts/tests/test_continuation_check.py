import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).parents[1]))
from continuation_check import check, REQUIRED

def base():
    return {"schema_version": "1", "active": True, "status": "running",
            "execution_request": "CONTINUE_UNTIL_PLAN_COMPLETE", "execution_mode": "SUPERVISED_DELEGATION",
            "next_task_id": "T2", "next_task_title": "next", "completed_tasks": ["T1"],
            "in_flight_tasks": [], "blocked": False, "waiting_for_user": False, "all_tasks_complete": False}

class ContinuationCheckTests(unittest.TestCase):
    def test_next_task_continue(self):
        r = check(base()); assert r["decision"] == "CONTINUE"; assert r["reason_code"] == "NEXT_TASK_AVAILABLE"

    def test_camel_case_fails_closed(self):
        s = {"schemaVersion": "1", "active": True, "status": "running", "executionRequest": "continue",
             "executionMode": "DIRECT_CONTINUOUS", "nextTaskId": "T1", "nextTaskTitle": "x", "completedTasks": [],
             "inFlightTasks": [], "blocked": False, "waitingForUser": False, "allTasksComplete": False}
        result = check(s)
        assert result["decision"] == "STOP"
        assert result["reason_code"] == "INVALID_STATE"
        assert "deprecated_casing" not in result

    def test_execution_mode_is_returned_and_changes_action(self):
        assert check(base())["execution_mode"] == "SUPERVISED_DELEGATION"
        s = base(); s["execution_mode"] = "DIRECT_CONTINUOUS"
        assert check(s)["resume_action"] == "READ_STATE_AND_EXECUTE_NEXT_TASK"

    def test_missing_or_invalid_execution_mode_fails_closed(self):
        s = base(); del s["execution_mode"]
        assert check(s)["reason_code"] == "INVALID_STATE"
        s = base(); s["execution_mode"] = "UNKNOWN"
        assert check(s)["reason_code"] == "INVALID_STATE"

    def test_every_required_field_missing_fails_closed(self):
        for field, _types in REQUIRED:
            s = base(); del s[field]
            assert check(s)["reason_code"] == "INVALID_STATE", field

    def test_wrong_type_fails_closed(self):
        s = base(); s["blocked"] = "false"
        assert check(s)["reason_code"] == "INVALID_STATE"
        s = base(); s["in_flight_tasks"] = "T1"
        assert check(s)["reason_code"] == "INVALID_STATE"

    def test_status_enum_maps_to_contract_codes(self):
        s = base(); s["status"] = "blocked"; assert check(s)["reason_code"] == "BLOCKED"
        s = base(); s["status"] = "complete"; assert check(s)["reason_code"] == "ALL_TASKS_COMPLETE"
        s = base(); s["status"] = "failed_terminal"; assert check(s)["reason_code"] == "FAILED_TERMINAL"
        s = base(); s["status"] = "ready"; assert check(s)["reason_code"] == "INVALID_STATE"

    def test_precedence_blocked_before_complete(self):
        s = base(); s.update(blocked=True, all_tasks_complete=True); assert check(s)["reason_code"] == "BLOCKED"

    def test_inflight_stops(self):
        s = base(); s["in_flight_tasks"] = ["T1"]; assert check(s)["reason_code"] == "IN_FLIGHT_TASKS"

    def test_invalid_fails_closed(self):
        assert check({})["reason_code"] == "INVALID_STATE"
        assert check([])["reason_code"] == "INVALID_STATE"

    def test_last_task_closure_required(self):
        s = base(); s["last_task"] = {"status":"completed", "accepted":True}; assert check(s)["reason_code"] == "LAST_TASK_NOT_CLOSED"



    @staticmethod
    def _write(path, data):
        import json
        path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(data))

    def test_state_path_default_and_override(self):
        from continuation_check import resolve_state_path
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ):
            os.environ.pop("IDEV_SUPMODE_STATE_FILE", None)
            self._state_path_checks(Path(d), resolve_state_path)

    def _state_path_checks(self, tmp_path, resolve_state_path):
        assert resolve_state_path(tmp_path) == (tmp_path / ".idevstd/supmode/state.json", "default")
        self._write(tmp_path / ".codex/supmode/state.json", base())
        self._write(tmp_path / ".claude/supmode/state.json", base())
        assert resolve_state_path(tmp_path) == (tmp_path / ".idevstd/supmode/state.json", "default")
        self._write(tmp_path / ".idevstd/supmode/state.json", base())
        assert resolve_state_path(tmp_path) == (tmp_path / ".idevstd/supmode/state.json", "default")
        os.environ["IDEV_SUPMODE_STATE_FILE"] = str(tmp_path / "x.json")
        assert resolve_state_path(tmp_path) == (tmp_path / "x.json", "override")
        assert resolve_state_path(tmp_path, "/y.json") == (Path("/y.json"), "override")

    def test_cooldown_record_round_trip_and_fingerprint(self):
        from continuation_check import read_cooldown, write_cooldown, state_fingerprint
        a, b = base(), base()
        assert state_fingerprint(a) == state_fingerprint(b)
        camel = {"nextTaskId": "T2", "completedTasks": ["T1"]}
        assert state_fingerprint(camel) != state_fingerprint(a)
        b["next_task_id"] = "T3"
        assert state_fingerprint(a) != state_fingerprint(b)
        b = base(); b["next_task_title"] = "other"
        assert state_fingerprint(a) == state_fingerprint(b)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "sub" / "continuation.json"
            rec = write_cooldown(p, "fp", 2, "claude", at=5.0)
            assert read_cooldown(p) == rec == {"schema_version": "1", "state_fingerprint": "fp",
                                              "last_at": 5.0, "count": 2, "agent": "claude"}
            assert [x.name for x in p.parent.iterdir()] == ["continuation.json"]
            p.write_text("not json"); assert read_cooldown(p) == {}


if __name__ == "__main__":
    unittest.main()
