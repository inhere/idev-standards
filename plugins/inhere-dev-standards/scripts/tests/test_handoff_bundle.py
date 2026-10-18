"""Tests for the inhere-create-handoff template bundle and destination policy."""

from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / "skills" / "inhere-create-handoff"


def _load_validator():
    spec = importlib.util.spec_from_file_location("validate_handoff", SKILL / "scripts" / "validate_handoff.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class HandoffBundleTests(unittest.TestCase):
    def test_bundle_is_valid_and_has_all_three_templates(self) -> None:
        validator = _load_validator()
        self.assertEqual([], validator.validate_bundle(SKILL))
        data = json.loads((SKILL / "templates.json").read_text(encoding="utf-8"))
        self.assertEqual({"gofer-memory", "beads-memory", "handoff-file"}, set(data["templates"]))

    def test_destination_policy_orders_gofer_then_beads_then_file(self) -> None:
        for name in ("SKILL.md", "references/destination-policy.md"):
            text = (SKILL / name).read_text(encoding="utf-8")
            gofer, beads, file = text.index("gofer memory"), text.index("bd remember"), text.index("handoff/")
            self.assertLess(gofer, beads, name)
            self.assertLess(beads, file, name)
            self.assertIn(".gofer/tracker/", text)

    def test_skill_does_not_hardwire_beads_for_task_state(self) -> None:
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn("任务状态留在 Beads", text)


if __name__ == "__main__":
    unittest.main()
