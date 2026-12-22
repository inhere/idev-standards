import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).parents[1]))

from codex_continuation_wrapper import evaluate, consume


def running_state(task="T1"):
    return {"schema_version": "1", "active": True, "status": "running", "execution_request": "CONTINUE",
            "execution_mode": "SUPERVISED_DELEGATION", "next_task_id": task, "next_task_title": "demo",
            "completed_tasks": [], "in_flight_tasks": [], "blocked": False, "waiting_for_user": False,
            "all_tasks_complete": False}


class CodexWrapperTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp_path = Path(tmp.name)
        env = mock.patch.dict(os.environ)
        env.start(); self.addCleanup(env.stop)
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)

    def test_evaluate_emits_protocol_and_cooldown(self):
        tmp_path = self.tmp_path
        state = tmp_path / "state.json"; state.write_text(json.dumps(running_state()))
        marker = tmp_path / "cooldown.json"
        first = evaluate(state, marker, cooldown_seconds=60)
        assert first["type"] == "CONTINUE_REMINDER"
        assert first["state_file"] == str(state)
        second = evaluate(state, marker, cooldown_seconds=60)
        assert second["reason_code"] == "COOLDOWN"


    def test_consume_re_reads_and_rejects_stale(self):
        tmp_path = self.tmp_path
        state = tmp_path / "state.json"; state.write_text(json.dumps(running_state("T1")))
        reminder = evaluate(state, tmp_path / "m.json", cooldown_seconds=0)
        state.write_text(json.dumps(running_state("T2")))
        assert consume(reminder, state)["reason_code"] == "STALE_REMINDER"


    def test_max_continuations(self):
        tmp_path = self.tmp_path
        state = tmp_path / "state.json"; state.write_text(json.dumps(running_state()))
        marker = tmp_path / "m.json"
        assert evaluate(state, marker, cooldown_seconds=0, max_runs=1)["decision"] == "CONTINUE"
        assert evaluate(state, marker, cooldown_seconds=0, max_runs=1)["reason_code"] == "MAX_CONTINUATIONS"

    def test_direct_continuous_mode_is_transparent(self):
        tmp_path = self.tmp_path
        payload = running_state("T3")
        payload["execution_mode"] = "DIRECT_CONTINUOUS"
        state = tmp_path / "state.json"; state.write_text(json.dumps(payload))
        result = evaluate(state, tmp_path / "m.json", cooldown_seconds=0)
        assert result["execution_mode"] == "DIRECT_CONTINUOUS"
        assert result["resume_action"] == "READ_STATE_AND_EXECUTE_NEXT_TASK"


    def test_consume_does_not_count_as_a_new_reminder(self):
        tmp_path = self.tmp_path
        state = tmp_path / "state.json"; state.write_text(json.dumps(running_state()))
        marker = tmp_path / "m.json"
        reminder = evaluate(state, marker, cooldown_seconds=0, max_runs=2)
        assert consume(reminder, state)["decision"] == "CONTINUE"
        assert json.loads(marker.read_text())["count"] == 1
        assert evaluate(state, marker, cooldown_seconds=0, max_runs=2)["decision"] == "CONTINUE"
        assert evaluate(state, marker, cooldown_seconds=0, max_runs=2)["reason_code"] == "MAX_CONTINUATIONS"


    def test_default_paths_ignore_legacy(self):
        tmp_path = self.tmp_path
        os.chdir(tmp_path)
        for k in ("IDEV_SUPMODE_STATE_FILE", "IDEV_SUPMODE_COOLDOWN_FILE"):
            os.environ.pop(k, None)
        for rel in (".codex/supmode/state.json", ".claude/supmode/state.json"):
            legacy = tmp_path / rel; legacy.parent.mkdir(parents=True)
            legacy.write_text(json.dumps(running_state()))
        assert evaluate(cooldown_seconds=0)["reason_code"] == "INVALID_STATE"
        new = tmp_path / ".idevstd/supmode/state.json"; new.parent.mkdir(parents=True)
        new.write_text(json.dumps(running_state()))
        r = evaluate(cooldown_seconds=0)
        assert r["state_source"] == "default"
        assert Path(r["state_file"]).as_posix().endswith(".idevstd/supmode/state.json")
        rec = json.loads((tmp_path / ".idevstd/supmode/continuation.json").read_text())
        assert rec["count"] == 1 and rec["agent"] == "codex" and rec["schema_version"] == "1"
        new.write_text(json.dumps(running_state("T9")))
        r = evaluate(cooldown_seconds=0)
        assert r["state_source"] == "default" and r["next_task"]["id"] == "T9"
        assert json.loads((tmp_path / ".idevstd/supmode/continuation.json").read_text())["count"] == 2  # accumulates across a fingerprint change


    def test_env_overrides(self):
        tmp_path = self.tmp_path
        state = tmp_path / "s.json"; state.write_text(json.dumps(running_state()))
        cd = tmp_path / "cd.json"
        os.environ["IDEV_SUPMODE_STATE_FILE"] = str(state)
        os.environ["IDEV_SUPMODE_COOLDOWN_FILE"] = str(cd)
        r = evaluate(cooldown_seconds=0)
        assert r["state_source"] == "override" and cd.exists()


    def test_camel_state_fails_closed(self):
        tmp_path = self.tmp_path
        s = {"schemaVersion": "1", "active": True, "status": "running", "executionRequest": "CONTINUE",
             "executionMode": "DIRECT_CONTINUOUS", "nextTaskId": "T1", "completedTasks": [],
             "inFlightTasks": [], "blocked": False, "waitingForUser": False, "allTasksComplete": False}
        state = tmp_path / "s.json"; state.write_text(json.dumps(s))
        result = evaluate(state, tmp_path / "m.json", cooldown_seconds=0)
        assert result["decision"] == "STOP"
        assert result["reason_code"] == "INVALID_STATE"
        assert "deprecated_casing" not in result


if __name__ == "__main__":
    unittest.main()
