"""STE100 structural lint for the English text IDEV-STD hands to agents.

Every agent reads the bootstrap managed blocks at session start, so a sentence
there that admits two readings is misread at scale. The vendored linter
(tools/ste-lint, MIT) checks the structural rules only: semicolons, sentence
length, phrasal verbs, nominalizations, marketing adjectives, synonym rotation
and dangling conjunctions. It never flags hedges, because confidence is
content.

The baselines below are a ratchet. They record today's hard-violation count per
file. A file may go below its baseline and must not go above it. After fixing
violations, lower the number in the same change.
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
REPOSITORY_ROOT = PLUGIN_ROOT.parents[1]
LINTER = REPOSITORY_ROOT / "tools" / "ste-lint" / "ste_lint.py"

# Hard ("advisory-free") violations allowed per file.
BASELINES = {
    "templates/AGENTS.bootstrap.md": 0,
    "templates/CLAUDE.bootstrap.md": 0,
    "templates/UNIVERSAL.skill-shim.md": 0,
}


def _load_linter():
    spec = importlib.util.spec_from_file_location("ste_lint", LINTER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EnglishSurfaceLintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not LINTER.is_file():
            raise unittest.SkipTest(f"vendored linter missing: {LINTER}")
        cls.linter = _load_linter()

    def test_hard_violations_do_not_exceed_the_baseline(self) -> None:
        for relative, baseline in BASELINES.items():
            path = PLUGIN_ROOT / relative
            with self.subTest(file=relative):
                findings, _ = self.linter.lint(path.read_text(encoding="utf-8"), filename=relative)
                hard = [f for f in findings if f["level"] == "advisory-free"]
                detail = "\n".join(f"  {f['line']}:{f['col']} {f['rule']} [{f['match']}]" for f in hard)
                self.assertLessEqual(
                    len(hard), baseline,
                    f"{relative}: {len(hard)} hard STE violations, baseline {baseline}\n{detail}",
                )

    def test_every_baselined_file_exists(self) -> None:
        # A renamed or deleted template must not silently drop out of the check.
        for relative in BASELINES:
            with self.subTest(file=relative):
                self.assertTrue((PLUGIN_ROOT / relative).is_file(), relative)

    def test_vendored_linter_still_passes_its_own_selftest(self) -> None:
        self.linter.selftest()


if __name__ == "__main__":
    unittest.main()
