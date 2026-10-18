from __future__ import annotations

import unittest
from pathlib import Path

from ._support import PLUGIN_ROOT


REPOSITORY_ROOT = PLUGIN_ROOT.parents[1]
BEGIN = "<!-- BEGIN INHERE DEV STANDARDS v:1 -->"
END = "<!-- END INHERE DEV STANDARDS -->"


def _managed_block(text: str) -> str:
    start = text.index(BEGIN)
    finish = text.index(END, start) + len(END)
    return text[start:finish]


class RootManagedBlockCompatibilityTests(unittest.TestCase):
    def test_root_managed_block_matches_universal_bootstrap_template(self) -> None:
        root_agents = (REPOSITORY_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        template = (PLUGIN_ROOT / "templates" / "AGENTS.bootstrap.md").read_text(encoding="utf-8")
        self.assertEqual(1, root_agents.count(BEGIN))
        self.assertEqual(1, root_agents.count(END))
        self.assertEqual(_managed_block(template), _managed_block(root_agents))


if __name__ == "__main__":
    unittest.main()
