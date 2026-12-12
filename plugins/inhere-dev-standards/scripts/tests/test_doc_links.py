"""DOC_REF_NOT_LINKED: inline-code references to tracked .md files must be relative links."""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PLUGIN / "scripts"))
SCRIPT = PLUGIN / "skills/inhere-doc-workflow/scripts/validate_document.py"
SPEC = importlib.util.spec_from_file_location("doc_links_validate_document", SCRIPT)
assert SPEC and SPEC.loader
validate_document = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = validate_document
SPEC.loader.exec_module(validate_document)


class DocLinkTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name).resolve() / "repo"
        self.root.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def write(self, rel: str, text: str = "x\n", track: bool = True) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        if track:
            self.git("add", "--", rel)
        return path

    def check(self, doc: Path) -> list[str]:
        return validate_document._check_doc_links(doc, doc.read_text(encoding="utf-8"))

    def test_slash_path_relative_to_document_and_to_git_root(self) -> None:
        self.write("docs/design/y.md")
        self.write("docs/plans/sibling.md")
        doc = self.write("docs/plans/x.md", "see `docs/design/y.md` and `../plans/sibling.md`\n", track=False)
        self.assertEqual(
            [
                "DOC_REF_NOT_LINKED: 1: `docs/design/y.md` → [docs/design/y.md](../design/y.md)",
                "DOC_REF_NOT_LINKED: 1: `../plans/sibling.md` → [../plans/sibling.md](sibling.md)",
            ],
            self.check(doc),
        )

    def test_replacement_uses_path_relative_to_the_document(self) -> None:
        self.write("docs/design/y.md")
        doc = self.write("docs/plans/x.md", "`../design/y.md`\n")
        self.assertEqual(
            ["DOC_REF_NOT_LINKED: 1: `../design/y.md` → [../design/y.md](../design/y.md)"], self.check(doc)
        )

    def test_bare_name_resolves_only_next_to_the_document(self) -> None:
        self.write("README.md")
        self.write("docs/note.md")
        doc = self.write("docs/x.md", "`README.md` and `note.md`\n")
        self.assertEqual(["DOC_REF_NOT_LINKED: 1: `note.md` → [note.md](note.md)"], self.check(doc))

    def test_paths_leaving_the_repository_are_not_reported(self) -> None:
        self.write("README.md")
        doc = self.write("docs/x.md", "`../../README.md` and `../../../outside.md`\n")
        self.assertEqual([], self.check(doc))
        doc.write_text("`../README.md`\n", encoding="utf-8")
        self.assertEqual(1, len(self.check(doc)))

    def test_untracked_and_missing_files_are_not_reported(self) -> None:
        self.write("docs/draft.md", track=False)
        doc = self.write("docs/x.md", "`docs/draft.md` `docs/missing.md`\n")
        self.assertEqual([], self.check(doc))

    def test_fenced_blocks_revision_history_and_link_text_are_skipped(self) -> None:
        self.write("docs/y.md")
        doc = self.write(
            "docs/x.md",
            "# T\n\n## 修订记录\n\n| 0.1 | `docs/y.md` |\n\n### 子节\n\n`docs/y.md`\n\n"
            "## 正文\n\n```text\n`docs/y.md`\n```\n\n"
            "[the `docs/y.md` note](docs/y.md) and [`y.md`](y.md)\n\n"
            "~~~\n`docs/y.md`\n~~~\n\nlast `docs/y.md`\n",
        )
        self.assertEqual(["DOC_REF_NOT_LINKED: 23: `docs/y.md` → [docs/y.md](y.md)"], self.check(doc))

    def test_only_markdown_is_reported_in_mixed_lists(self) -> None:
        self.write("docs/y.md")
        self.write("internal/a.go", "package a\n")
        doc = self.write("docs/x.md", "- 文件: `internal/a.go`、`docs/y.md`、`docs/y.go`、`docs/y.md.bak`\n")
        self.assertEqual(["DOC_REF_NOT_LINKED: 1: `docs/y.md` → [docs/y.md](y.md)"], self.check(doc))

    def test_outside_a_git_repository_the_check_is_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as bare:
            doc = Path(bare) / "x.md"
            doc.write_text("`x.md` `docs/x.md`\n", encoding="utf-8")
            self.assertEqual([], self.check(doc))

    def test_validate_reports_for_governed_kinds_only(self) -> None:
        self.write("docs/y.md")
        doc = self.write("docs/x.md", "# T\n\n`docs/y.md`\n")
        for kind in ("design", "plan", "review", "runbook"):
            with self.subTest(kind=kind):
                self.assertTrue(
                    any(e.startswith("DOC_REF_NOT_LINKED") for e in validate_document.validate(doc, kind, True))
                )
        self.assertFalse(
            any(e.startswith("DOC_REF_NOT_LINKED") for e in validate_document.validate(doc, "split-index", True))
        )

    def test_template_bundle_rejects_a_tracked_reference_in_a_template(self) -> None:
        skill = self.root / "skill"
        shutil.copytree(PLUGIN / "skills/inhere-doc-workflow", skill, ignore=shutil.ignore_patterns("__pycache__"))
        self.write("docs/y.md")
        self.git("add", "--", "skill")
        self.assertEqual([], validate_document.validate_bundle(skill))
        template = skill / "assets/templates/plan.md"
        template.write_text(template.read_text(encoding="utf-8") + "\n参见 `docs/y.md`。\n", encoding="utf-8")
        errors = validate_document.validate_bundle(skill)
        self.assertTrue(any(e.startswith("plan: DOC_REF_NOT_LINKED") for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
