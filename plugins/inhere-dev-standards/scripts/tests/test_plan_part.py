"""plan-part kind and master-plan 任务包 link following."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


document = load('plan_part_document', PLUGIN / 'skills/inhere-doc-workflow/scripts/validate_document.py')
TEMPLATES = PLUGIN / 'skills/inhere-doc-workflow/assets/templates'

TASK = ("### {id} 标题\n\n- 文件: a.py\n- 动作: do\n- 验证: run\n- 完成标准: ok\n- 依赖: 无\n\n")


def part(master="../plan.md", tasks=("T01",), kind=True, drop=None):
    head = "<!-- template_id: plan-part; template_version: 1.0.1 -->\n" if kind else ""
    body = head + f"# 卷\n\n> 所属计划: [主计划]({master})\n\n"
    for tid in tasks:
        block = TASK.format(id=tid)
        if drop:
            block = "".join(l + "\n" for l in block.splitlines() if not l.startswith(f"- {drop}:"))
        body += block
    return body


class PlanPartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "parts").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def master(self, links=("[卷1](./parts/p1.md#t01)", "[卷2](./parts/p2.md#t02)")):
        text = (TEMPLATES / "plan.md").read_text(encoding="utf-8")
        head, _, rest = text.partition("### {{task_id}}")
        tail = "## 回滚与恢复" + rest.split("## 回滚与恢复", 1)[1]
        tasks = "".join(f"### T0{i + 1} 任务\n\n- 任务包: {link}\n\n" for i, link in enumerate(links))
        (self.root / "plan.md").write_text(head + tasks + tail, encoding="utf-8")
        return self.root / "plan.md"

    def write(self, name, body):
        (self.root / "parts" / name).write_text(body, encoding="utf-8")

    def errors(self, **kw):
        return document.validate(self.master(**kw), "plan", True)

    def codes(self, errors):
        return {e.split(":")[0] for e in errors if e.startswith("PLAN_PART_")}

    def good(self):
        self.write("p1.md", part(tasks=("T01",)))
        self.write("p2.md", part(tasks=("T02",)))

    def test_master_with_two_parts_passes(self):
        self.good()
        self.assertEqual(self.errors(), [])

    def test_part_validates_standalone(self):
        self.good()
        self.assertEqual(document.validate(self.root / "parts/p1.md", "plan-part", False), [])

    def test_template_and_bundle(self):
        self.assertEqual(document.validate(TEMPLATES / "plan-part.md", "plan-part", True), [])
        self.assertEqual(document.validate_bundle(PLUGIN / "skills/inhere-doc-workflow"), [])

    def test_missing_file_is_link_broken(self):
        self.write("p1.md", part(tasks=("T01",)))
        self.assertIn("PLAN_PART_LINK_BROKEN", self.codes(self.errors()))

    def test_missing_anchor_is_link_broken(self):
        self.good()
        self.assertIn("PLAN_PART_LINK_BROKEN", self.codes(self.errors(links=("[x](./parts/p1.md#t09)",))))

    def test_target_not_plan_part(self):
        self.good()
        self.write("p1.md", part(tasks=("T01",), kind=False))
        self.assertIn("PLAN_PART_KIND_INVALID", self.codes(self.errors()))

    def test_backlink_missing(self):
        self.good()
        self.write("p1.md", part(master="../other.md", tasks=("T01",)))
        self.assertIn("PLAN_PART_BACKLINK_MISSING", self.codes(self.errors()))

    def test_task_incomplete(self):
        self.good()
        self.write("p2.md", part(tasks=("T02",), drop="验证"))
        self.assertIn("PLAN_PART_TASK_INCOMPLETE", self.codes(self.errors()))

    def test_part_with_status_or_revision_table_is_invalid(self):
        self.good()
        self.write("p1.md", part(tasks=("T01",)).replace("# 卷\n", "# 卷\n\n> 状态：Draft\n"))
        errs = document.validate(self.root / "parts/p1.md", "plan-part", False)
        self.assertIn("PLAN_PART_KIND_INVALID", self.codes(errs))

    def test_existing_repo_plans_still_pass(self):
        plans = PLUGIN.parents[1] / "docs/plans"
        for path in sorted(plans.glob("*.md")):
            errs = [e for e in document.validate(path, "plan", False) if e.startswith("PLAN_PART_")]
            self.assertEqual(errs, [], path.name)


if __name__ == "__main__":
    unittest.main()
