import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).parents[1] / "continuation_hook.py"


def running_state(task="T1", **extra):
    s = {"schema_version": "1", "active": True, "status": "running", "execution_request": "CONTINUE",
         "execution_mode": "SUPERVISED_DELEGATION", "next_task_id": task, "completed_tasks": [],
         "in_flight_tasks": [], "blocked": False, "waiting_for_user": False, "all_tasks_complete": False}
    s.update(extra)
    return s


PAYLOADS = {  # agent -> Stop payload shape
    "claude": lambda ws: {"hook_event_name": "Stop", "cwd": ws, "stop_hook_active": False, "session_id": "s"},
    "codex": lambda ws: {"hook_event_name": "Stop", "cwd": ws, "stop_hook_active": True, "turn_id": "t"},
    "suga": lambda ws: {"hook_event_name": "stop", "cwd": ws, "session_id": "s"},
}


class ContinuationHookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = tmp.name
        self.state = Path(self.ws) / ".idevstd/supmode/state.json"
        self.record = Path(self.ws) / ".idevstd/supmode/continuation.json"

    def write_state(self, state):
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.state.write_text(json.dumps(state))

    def call(self, agent="claude", stdin=None, cooldown="0", **env):
        if stdin is None:
            stdin = json.dumps(PAYLOADS[agent](self.ws))
        e = {k: v for k, v in os.environ.items() if not k.startswith("IDEV_SUPMODE_")}
        e["IDEV_SUPMODE_COOLDOWN_SEC"] = cooldown
        e.update(env)
        # cwd is a different dir: the workspace must come from the payload.
        with tempfile.TemporaryDirectory() as other:
            return subprocess.run([sys.executable, str(HOOK), "--agent", agent], input=stdin, text=True,
                                  capture_output=True, cwd=other, env=e, timeout=30)

    def assertSilent(self, r):
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "")

    def test_non_stop_event_silent(self):
        self.write_state(running_state())
        self.assertSilent(self.call(stdin=json.dumps({"hook_event_name": "PreToolUse", "cwd": self.ws})))
        self.assertFalse(self.record.exists())

    def test_no_state_file_silent(self):
        for agent in PAYLOADS:
            self.assertSilent(self.call(agent))

    def test_non_continue_silent(self):
        self.write_state(running_state(status="complete"))
        self.assertSilent(self.call())
        self.assertFalse(self.record.exists())

    def test_continue_prints_block_for_each_agent(self):
        for agent in PAYLOADS:
            if self.record.exists():
                self.record.unlink()
            self.write_state(running_state("T7"))
            r = self.call(agent)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(len(r.stdout.strip().splitlines()), 1)
            out = json.loads(r.stdout)
            self.assertEqual(out["decision"], "block")
            self.assertIn("T7", out["reason"])
            self.assertIn("no new authority", out["reason"])
            rec = json.loads(self.record.read_text())
            self.assertEqual((rec["agent"], rec["count"], rec["schema_version"]), (agent, 1, "1"))

    def test_same_state_is_no_progress_even_when_stop_hook_active(self):
        self.write_state(running_state())
        self.assertEqual(json.loads(self.call("codex").stdout)["decision"], "block")
        self.assertSilent(self.call("codex"))
        self.assertEqual(json.loads(self.record.read_text())["count"], 1)

    def test_advanced_state_within_cooldown_silent(self):
        self.write_state(running_state("T1"))
        self.call(cooldown="3600")
        self.write_state(running_state("T2"))
        self.assertSilent(self.call(cooldown="3600"))
        self.assertEqual(json.loads(self.record.read_text())["count"], 1)

    def test_continues_after_cooldown_and_count_accumulates(self):
        self.write_state(running_state("T1"))
        self.call("codex", cooldown="0")
        self.write_state(running_state("T2"))
        self.assertEqual(json.loads(self.call("codex", cooldown="0").stdout)["decision"], "block")
        self.assertEqual(json.loads(self.record.read_text())["count"], 2)

    def test_person_started_turn_restarts_the_count(self):
        # stop_hook_active=false: the person started this turn, so the limit starts over.
        self.write_state(running_state("T1", max_continuations=1))
        self.call("codex")
        self.write_state(running_state("T2", max_continuations=1))
        self.assertEqual(json.loads(self.call("claude").stdout)["decision"], "block")
        self.assertEqual(json.loads(self.record.read_text())["count"], 1)

    def test_max_continuations_silent_with_note(self):
        self.write_state(running_state("T1", max_continuations=1))
        self.assertEqual(json.loads(self.call("codex").stdout)["decision"], "block")
        self.write_state(running_state("T2", max_continuations=1))
        r = self.call("codex")
        self.assertSilent(r)
        self.assertIn("Human Gate", r.stderr)

    def test_count_restarts_when_record_is_stale(self):
        self.write_state(running_state("T1", max_continuations=1))
        self.call("codex")
        self.write_state(running_state("T2", max_continuations=1))
        self.assertEqual(json.loads(self.call("codex", IDEV_SUPMODE_COUNT_WINDOW_SEC="-1").stdout)["decision"], "block")

    def test_malformed_stdin_silent(self):
        self.write_state(running_state())
        for bad in ("not json", "[]", ""):
            self.assertSilent(self.call(stdin=bad))
        self.assertFalse(self.record.exists())

    def test_corrupt_state_fails_open(self):
        self.state.parent.mkdir(parents=True)
        self.state.write_text("{broken")
        r = self.call()
        self.assertSilent(r)
        self.assertIn("continuation_hook", r.stderr)


if __name__ == "__main__":
    unittest.main()
