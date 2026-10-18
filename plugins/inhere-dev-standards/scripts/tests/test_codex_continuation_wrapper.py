import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))

from codex_continuation_wrapper import evaluate, consume


def running_state(task="T1"):
    return {"schema_version": "1", "active": True, "status": "running", "execution_request": "CONTINUE",
            "execution_mode": "SUPERVISED_DELEGATION", "next_task_id": task, "next_task_title": "demo",
            "completed_tasks": [], "in_flight_tasks": [], "blocked": False, "waiting_for_user": False,
            "all_tasks_complete": False}


def test_evaluate_emits_protocol_and_cooldown(tmp_path):
    state = tmp_path / "state.json"; state.write_text(json.dumps(running_state()))
    marker = tmp_path / "cooldown.json"
    first = evaluate(state, marker, cooldown_seconds=60)
    assert first["type"] == "CONTINUE_REMINDER"
    assert first["state_file"] == str(state)
    second = evaluate(state, marker, cooldown_seconds=60)
    assert second["reason_code"] == "COOLDOWN"


def test_consume_re_reads_and_rejects_stale(tmp_path):
    state = tmp_path / "state.json"; state.write_text(json.dumps(running_state("T1")))
    reminder = evaluate(state, tmp_path / "m.json", cooldown_seconds=0)
    state.write_text(json.dumps(running_state("T2")))
    assert consume(reminder, state)["reason_code"] == "STALE_REMINDER"


def test_max_continuations(tmp_path):
    state = tmp_path / "state.json"; state.write_text(json.dumps(running_state()))
    marker = tmp_path / "m.json"
    assert evaluate(state, marker, cooldown_seconds=0, max_runs=1)["decision"] == "CONTINUE"
    assert evaluate(state, marker, cooldown_seconds=0, max_runs=1)["reason_code"] == "MAX_CONTINUATIONS"

def test_direct_continuous_mode_is_transparent(tmp_path):
    payload = running_state("T3")
    payload["execution_mode"] = "DIRECT_CONTINUOUS"
    state = tmp_path / "state.json"; state.write_text(json.dumps(payload))
    result = evaluate(state, tmp_path / "m.json", cooldown_seconds=0)
    assert result["execution_mode"] == "DIRECT_CONTINUOUS"
    assert result["resume_action"] == "READ_STATE_AND_EXECUTE_NEXT_TASK"


def test_consume_does_not_count_as_a_new_reminder(tmp_path):
    state = tmp_path / "state.json"; state.write_text(json.dumps(running_state()))
    marker = tmp_path / "m.json"
    reminder = evaluate(state, marker, cooldown_seconds=0, max_runs=2)
    assert consume(reminder, state)["decision"] == "CONTINUE"
    assert json.loads(marker.read_text())["count"] == 1
    assert evaluate(state, marker, cooldown_seconds=0, max_runs=2)["decision"] == "CONTINUE"
    assert evaluate(state, marker, cooldown_seconds=0, max_runs=2)["reason_code"] == "MAX_CONTINUATIONS"
