from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
DEVELOPMENT_RULES = PLUGIN_ROOT / "references" / "rules-development.md"
DEVELOPMENT_BUILD_RULES = PLUGIN_ROOT / "references" / "rules-development-build.md"
DEVELOPMENT_COMMIT_RULES = PLUGIN_ROOT / "references" / "rules-development-commit.md"
ROUTER_RULES = PLUGIN_ROOT / "references" / "rules-router-gates.md"
DOCUMENTATION_RULES = PLUGIN_ROOT / "references" / "rules-documentation.md"
AI_COLLABORATION_RULES = PLUGIN_ROOT / "references" / "rules-ai-collaboration.md"
AI_COLLABORATION_DETAIL_RULES = PLUGIN_ROOT / "references" / "rules-ai-collaboration-detail.md"
AI_INTERACTION_RULES = PLUGIN_ROOT / "references" / "rules-ai-interaction.md"
DOC_WORKFLOW_SKILL = PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "SKILL.md"
PLANNING_RELIABILITY = (
    PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "references" / "planning-core-rigorous.md"
)
CATALOG = PLUGIN_ROOT / "standards-catalog.json"
AI_INTERACTION_DETAIL_RULES = PLUGIN_ROOT / "references" / "rules-ai-interaction-detail.md"
ORCHESTRATION_CONTRACT = (
    PLUGIN_ROOT / "skills" / "inhere-run-supmode" / "references" / "orchestration-contract.md"
)


class DevelopmentRuleContractTests(unittest.TestCase):
    def test_sr1210_uses_stable_branch_scoped_cache_layout(self) -> None:
        text = DEVELOPMENT_BUILD_RULES.read_text(encoding="utf-8")
        required_contract = (
            "## SR1210 分支级临时缓存复用",
            "`tmp/_cache/{branch}/`",
            "`go-build/`",
            "`go-mod/`",
            "`go-tmp/`",
            "`home/`",
            "`build/`",
            "不得默认按阶段、计划、任务或时间戳复制整套缓存目录",
            "分支退役、容量阈值触发或确认失效",
            "不得覆盖宿主 Agent 的 `HOME`/用户主目录",
        )
        for fragment in required_contract:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, text)

    def test_sr1211_is_the_single_detailed_local_commit_authority_owner(self) -> None:
        development = DEVELOPMENT_RULES.read_text(encoding="utf-8")
        commit = DEVELOPMENT_COMMIT_RULES.read_text(encoding="utf-8")
        router = ROUTER_RULES.read_text(encoding="utf-8")

        # `(?=[ \n])` (not `\b`) after "SR1211" so the short-clause section in
        # rules-development.md cannot accidentally match the "## SR1211.1 "
        # heading in rules-development-commit.md: `\b` matches between "1211"
        # and ".1" too, since "." is a non-word character.
        owner_matches = list(
            re.finditer(r"^## SR1211(?=[ \n])[\s\S]*?(?=^## |\Z)", development, re.MULTILINE)
        )
        self.assertEqual(1, len(owner_matches))
        owner_body = owner_matches[0].group(0)
        for fragment in (
            "exact owner",
            "本地 atomic commit",
            "功能点或可独立验证的子任务",
            "用户明确要求不提交",
            "unrelated dirty work",
            "`git status --short`",
            "SR1211.1",
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, owner_body)
        self.assertNotIn("git diff --cached --name-only", owner_body)

        detail_matches = list(
            re.finditer(r"^## SR1211\.1(?=[ \n])[\s\S]*?(?=^## |\Z)", commit, re.MULTILINE)
        )
        self.assertEqual(1, len(detail_matches))
        detail_body = detail_matches[0].group(0)
        for fragment in (
            "git diff --cached --name-only",
            "hunk staging",
            "checkpoint/corrective",
            "push",
            "release",
            "部署",
            "硬件",
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, detail_body)

        self.assertRegex(router, r"commit[^\n]*SR1211")
        self.assertNotIn("git diff --cached --name-only", router)
        self.assertNotIn("功能点或可独立验证的子任务", router)

    def test_sr1211_is_loaded_by_the_development_module(self) -> None:
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        development = catalog["modules"]["development"]
        self.assertEqual("references/rules-development.md", development["path"])
        self.assertTrue({"implement", "test", "git"}.issubset(development["load_for"]))
        self.assertIn("## SR1211 ", DEVELOPMENT_RULES.read_text(encoding="utf-8"))


class DocumentationRuleContractTests(unittest.TestCase):
    def test_revision_history_advances_only_for_semantic_changes(self) -> None:
        documentation = DOCUMENTATION_RULES.read_text(encoding="utf-8")
        for fragment in (
            "只有文档语义发生变化时才新增版本",
            "纯 identity、provenance 或其他元数据纠正",
            "不新增版本、不重开修订轮次",
            "若一次修改同时包含语义变化与 identity 纠正，版本只因前者递增",
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, documentation)

        collaboration_detail = AI_COLLABORATION_DETAIL_RULES.read_text(encoding="utf-8")
        self.assertIn("metadata/identity 修正不得启动新候选或新轮次", collaboration_detail)
        self.assertIn("不得单独递增文档 revision", collaboration_detail)

        workflow = DOC_WORKFLOW_SKILL.read_text(encoding="utf-8")
        self.assertIn("仅在文档语义变化时递增版本", workflow)
        self.assertIn("纯 identity、provenance、状态或格式元数据纠正", workflow)

    def test_sr1108_is_short_routed_and_contains_only_convergence_invariants(self) -> None:
        text = DOCUMENTATION_RULES.read_text(encoding="utf-8")
        matches = list(re.finditer(r"^## SR1108\b[\s\S]*?(?=^## |\Z)", text, re.MULTILINE))
        self.assertEqual(1, len(matches))
        body = matches[0].group(0)
        for fragment in (
            "$inhere-doc-workflow",
            "遵循 SR1408",
            "核心目标和 scope freeze",
            "不得静默扩大范围",
            "review budget 到达即停止",
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, body)
        self.assertLessEqual(len(body), 360)
        for detail in ("CORE_BLOCKING", "DEFERRED_ENHANCEMENT", "15 轮", "RUN_LEDGER"):
            self.assertNotIn(detail, body)
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        self.assertIn("SR1108", catalog["workflow_routes"]["documentation"]["rule_ids"])

    def test_sr1408_owns_rigorous_and_exploratory_mode_boundaries(self) -> None:
        text = AI_COLLABORATION_DETAIL_RULES.read_text(encoding="utf-8")
        matches = list(re.finditer(r"^## SR1408\b[\s\S]*?(?=^## |\Z)", text, re.MULTILINE))
        self.assertEqual(1, len(matches))
        body = matches[0].group(0)
        for fragment in (
            "默认 `RIGOROUS`",
            "实施计划的编写、\n审核和问题修复只能使用 `RIGOROUS`",
            "SR1402–SR1407",
            "不得扩散主旨、验收或实施范围",
            "`CORE_BLOCKING`",
            "开放型工具/应用",
            "补充论点或参考方向",
            "进入实施计划前必须切回 `RIGOROUS`",
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, body)

        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        load_for = set(catalog["modules"]["ai-collaboration-detail"]["load_for"])
        self.assertTrue({"design", "plan", "review"}.issubset(load_for))
        self.assertIn("实施计划的编写和审核强制 `RIGOROUS`", DOC_WORKFLOW_SKILL.read_text(encoding="utf-8"))
        self.assertIn("问题修复只能使用本模式", PLANNING_RELIABILITY.read_text(encoding="utf-8"))

    def test_sr1410_converges_defect_advice_on_the_minimal_sufficient_mechanism(self) -> None:
        text = ROUTER_RULES.read_text(encoding="utf-8")
        matches = list(re.finditer(r"^## SR1410\b[\s\S]*?(?=^## |\Z)", text, re.MULTILINE))
        self.assertEqual(1, len(matches))
        body = matches[0].group(0)
        # The router keeps the compact gate (95fab2c); the detail moved to
        # SR1410.1 and the SR1403 refinement, which are checked where they live.
        for fragment in ("失败边界", "最小充分方案", "局部修复不足"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, body)
        detail = re.search(
            r"^## SR1410\.1\b[\s\S]*?(?=^## |\Z)",
            AI_INTERACTION_DETAIL_RULES.read_text(encoding="utf-8"), re.MULTILINE,
        ).group(0)
        for fragment in (
            "未证实最坏情况不得升级为需求",
            "unsupported enhancement 不进入计划或实施",
            "结果约束不自动指定事务或通用机制",
            "建议不构成用户选择或授权",
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, detail)
        self.assertIn("最短因果链", AI_COLLABORATION_RULES.read_text(encoding="utf-8"))

        for path in (AI_COLLABORATION_RULES, AI_INTERACTION_RULES):
            self.assertNotRegex(
                path.read_text(encoding="utf-8"),
                r"^## SR(?:1403|1405|1410)\b",
            )

    def test_router_is_the_single_bounded_core_convergence_owner(self) -> None:
        router = ROUTER_RULES.read_text(encoding="utf-8")
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        self.assertEqual(
            ["router-gates"],
            [name for name, module in catalog["modules"].items() if module["always_load"]],
        )
        sections = []
        for rule_id in ("SR1403", "SR1405", "SR1410"):
            matches = list(re.finditer(
                rf"^## {re.escape(rule_id)}\b[\s\S]*?(?=^## |\Z)", router, re.MULTILINE
            ))
            self.assertEqual(1, len(matches), rule_id)
            sections.append(matches[0].group(0))
        self.assertLessEqual(len("".join(sections).encode("utf-8")), 900)

    def test_router_contains_compact_user_summary_projection(self) -> None:
        router = ROUTER_RULES.read_text(encoding="utf-8")
        for fragment in ("用户摘要投影", "≤2项证据", "≤6行", "长证据给路径", "不复制 receipt"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, router)
        # Relocated from the SR1211 ownership test, where it did not belong.
        # Router compactness now lives in exactly one test.
        # The router intro is one line since 95fab2c; each sentence stays short
        # and the whole router is bounded by router_characters_max.
        with self.subTest(fragment="router-intro-sentence-width"):
            for sentence in filter(None, router.splitlines()[2].split("。")):
                self.assertLessEqual(len(sentence), 100)

    def test_sr1411_keeps_human_gate_prompts_concise_without_weakening_evidence(self) -> None:
        text = AI_INTERACTION_RULES.read_text(encoding="utf-8")
        matches = list(re.finditer(r"^## SR1411\b[\s\S]*?(?=^## |\Z)", text, re.MULTILINE))
        self.assertEqual(1, len(matches))
        body = matches[0].group(0)
        for fragment in (
            "候选身份、证据、hash 和 lifecycle 状态",
            "一句可复制的\n关键批准语句",
            "不要求复述 commit、hash、path",
            "不 push、不发布、不部署",
            "具名本次动作和目标",
            "不扩大范围或继承后续授权",
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, body)

        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        load_for = set(catalog["modules"]["ai-interaction"]["load_for"])
        self.assertTrue(
            {"design", "plan", "implement", "review", "explain"}.issubset(load_for)
        )


class FieldFeedbackTuningContractTests(unittest.TestCase):
    """Field-feedback tuning (design 2026-10-09): delegation, real-boundary
    disclosure, plan wording, command directories and review evidence."""

    def test_sr1433_delegation_and_review_reach_implement(self) -> None:
        detail = AI_INTERACTION_DETAIL_RULES.read_text(encoding="utf-8")
        self.assertIn("## SR1433 ", detail)
        for fragment in ("SR1211/SR1211.1", "对照设计", "反向验证", "SR1432"):
            self.assertIn(fragment, detail)
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        load_for = set(catalog["modules"]["ai-interaction-detail"]["load_for"])
        self.assertTrue({"implement", "bugfix"}.issubset(load_for))

    def test_sr1211_1_forbids_commands_that_sweep_shared_work(self) -> None:
        commit = DEVELOPMENT_COMMIT_RULES.read_text(encoding="utf-8")
        for fragment in ("`git stash`", "`git reset`", "`git checkout -- <他人路径>`"):
            self.assertIn(fragment, commit)

    def test_sr1402_1_real_boundary_disclosure_reaches_quick_fixes(self) -> None:
        detail = AI_INTERACTION_DETAIL_RULES.read_text(encoding="utf-8")
        self.assertIn("## SR1402.1 ", detail)
        for fragment in ("mock/fake", "UNVERIFIED_REAL_ENV", "不阻断交付", "Quick 修复同样适用"):
            self.assertIn(fragment, detail)
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        self.assertIn("bugfix", catalog["modules"]["ai-interaction-detail"]["load_for"])
        template = (PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "assets" / "templates" / "plan.md").read_text(encoding="utf-8")
        self.assertIn("SR1402.1", template)
        plan_version = json.loads((PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "templates.json").read_text(encoding="utf-8"))["templates"]["plan"]["version"]
        self.assertTrue(template.startswith(f"<!-- template_id: plan; template_version: {plan_version} -->"))

    def test_plan_templates_document_validator_constraints(self) -> None:
        checking = (PLUGIN_ROOT / "skills" / "inhere-run-supmode" / "assets" / "templates" / "plan-checking.md").read_text(encoding="utf-8")
        for fragment in ("四字段", "subject_blob_oid", "git_root 为绝对路径", "WARN_RATIONALE_MISSING", "恰好出现一次"):
            self.assertIn(fragment, checking)
        plan = (PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "assets" / "templates" / "plan.md").read_text(encoding="utf-8")
        for fragment in ("推荐执行者", "共享文件负责人"):
            self.assertIn(fragment, plan)

    def test_code_organization_contract_reaches_templates_review_and_sr1403_1(self) -> None:
        workflow = PLUGIN_ROOT / "skills" / "inhere-doc-workflow"
        design = (workflow / "assets" / "templates" / "design.md").read_text(encoding="utf-8")
        plan = (workflow / "assets" / "templates" / "plan.md").read_text(encoding="utf-8")
        review = (workflow / "references" / "review-contract.md").read_text(encoding="utf-8")
        # Read the versions from templates.json: a design template version equal to
        # the plugin release would otherwise be an unregistered version literal.
        versions = json.loads((workflow / "templates.json").read_text(encoding="utf-8"))["templates"]
        self.assertTrue(design.startswith(f"<!-- template_id: design; template_version: {versions['design']['version']} -->"))
        self.assertTrue(plan.startswith(f"<!-- template_id: plan; template_version: {versions['plan']['version']} -->"))
        for fragment in ("代码组织", "同工作区同类项目作为参照", "偏离须写理由"):
            self.assertIn(fragment, design)
        for fragment in ("设计“代码组织”一致", "cmd/*/main.go", "只允许装配类改动"):
            self.assertIn(fragment, plan)
        for fragment in ("Standards/Governance 轴须核对设计“代码组织”", "GR107–GR110", "`CORE_CORRECTIVE`", "计划批准前必须修正", "不得标 `DEFERRED_ENHANCEMENT`"):
            self.assertIn(fragment, review)
        collaboration = AI_COLLABORATION_RULES.read_text(encoding="utf-8")
        self.assertIn("已加载的语言结构条目（如 GR107–GR110 及规则包同类条目）属于实施与评审的必查项，不属于相邻架构。", collaboration)

    def test_plan_wording_matches_validator_scope(self) -> None:
        workflow = PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "references"
        contract = (workflow / "plan-contract.md").read_text(encoding="utf-8")
        closure = (workflow / "plan-closure.md").read_text(encoding="utf-8")
        for text in (contract, closure):
            self.assertNotIn("Full plan", text)
            self.assertIn("正式 plan", text)
        self.assertIn("可只写一行复用结论", contract)
        # The trust boundary SUPMODE consumes stays mandatory.
        self.assertIn("host_or_non_offline_action=NOT_APPLICABLE|REQUIRED", contract)

    def test_plan_commands_name_their_directory(self) -> None:
        contract = (PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "references" / "plan-contract.md").read_text(encoding="utf-8")
        self.assertIn("命令写明运行目录", contract)
        self.assertIn("未预跑不阻断", contract)

    def test_core_blocking_requires_an_evidence_location(self) -> None:
        review = (PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "references" / "review-contract.md").read_text(encoding="utf-8")
        self.assertIn("没有证据位置的发现不得标 CORE_BLOCKING", review)

    def test_sr1301_security_checklist_loads_only_for_change_and_review_work(self) -> None:
        text = (PLUGIN_ROOT / "references" / "rules-security.md").read_text(encoding="utf-8")
        self.assertEqual(1, len(re.findall(r"^## SR1301\b", text, re.MULTILINE)))
        for item in ("鉴权", "注入防护", "秘密不进日志/输出/仓库", "入参校验", "资源归属校验", "`SECURITY`"):
            with self.subTest(item=item):
                self.assertIn(item, text)
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        self.assertEqual(["bugfix", "implement", "review"], catalog["modules"]["security"]["load_for"])
        profile = json.loads((PLUGIN_ROOT / "references" / "profile-ai-workspace.json").read_text(encoding="utf-8"))
        self.assertIn("security", profile["modules"])

    def test_sr1413_reports_rule_conflicts_without_unauthorized_writes(self) -> None:
        main = (PLUGIN_ROOT / "references" / "rules-ai-interaction.md").read_text(encoding="utf-8")
        self.assertIn("## SR1413 规则冲突上报", main)
        self.assertIn("不得静默变通，须在答复中写明冲突项、证据与临时处理", main)
        detail = (PLUGIN_ROOT / "references" / "rules-ai-interaction-detail.md").read_text(encoding="utf-8")
        self.assertIn("## SR1413.1 冲突登记", detail)
        for fragment in ("已有写授权", "经用户\n确认后再登记", "`idev-std-feedback`", "不覆盖 SR1412"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, detail)
        # The one-sentence rule rides on every explain/baseline load; registration details do not.
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        self.assertIn("explain", catalog["modules"]["ai-interaction"]["load_for"])
        self.assertNotIn("explain", catalog["modules"]["ai-interaction-detail"]["load_for"])

    def test_core_blocking_is_limited_to_five_categories(self) -> None:
        refs = PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "references"
        review = (refs / "review-contract.md").read_text(encoding="utf-8")
        for category in ("`BUG`", "`SECURITY`", "`DATA`", "`MISSING_FUNCTION`", "`AUTHORITY`"):
            with self.subTest(category=category):
                self.assertIn(category, review)
        self.assertIn("不属于五类的发现不得标\n  `CORE_BLOCKING`", review)
        self.assertIn("`impact` 前缀 `[类别]`", review)
        loop = (refs / "review-candidate-loop.md").read_text(encoding="utf-8")
        self.assertIn("BUG/SECURITY/DATA/MISSING_FUNCTION/AUTHORITY", loop)
        self.assertIn("BUG/SECURITY/DATA/MISSING_FUNCTION/AUTHORITY", AI_COLLABORATION_DETAIL_RULES.read_text(encoding="utf-8"))
        # The machine error codes stay byte-identical; only their review category is documented.
        supervision = (PLUGIN_ROOT / "skills" / "inhere-run-supmode" / "references" / "supervision.md").read_text(encoding="utf-8")
        self.assertIn("`CAPABILITY_REUSE_UNPROVEN`/`CORE_BLOCKING`（评审类别 `AUTHORITY`，错误码不变）", supervision)

    def test_review_round_limit_and_terminal_state_are_consistent(self) -> None:
        refs = PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "references"
        planning = (refs / "planning-core-rigorous.md").read_text(encoding="utf-8")
        for fragment in ("最多 6 轮 blocking closure", "第 3～8 轮", "未复核修订"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, planning)
        review = (refs / "review-contract.md").read_text(encoding="utf-8")
        self.assertIn("第 3～8 轮", review)
        self.assertNotIn("第 5～8 轮", review)
        loop = (refs / "review-candidate-loop.md").read_text(encoding="utf-8")
        self.assertIn("`REVIEW_LIMIT_REACHED` 后继续评审的唯一途径", loop)

    def test_review_round_control_rules_are_stated_where_readers_look(self) -> None:
        refs = PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "references"
        expected = {
            refs / "planning-core-rigorous.md": (
                "第 1 轮全 PASS 且无 `CORE_BLOCKING` 时 1 轮即可 PASS", "`continuation_approvals",
                "`RISK_ACCEPTED`", "仪式成本", "本机工具档", "2.0.0/2.1.0/2.2.0 strict validator",
                "逐项引用被接受的 ID",
            ),
            refs / "review-candidate-loop.md": (
                "`user_visible_effect: true`", "REVIEW_RECEIPT_COMMIT_ORDER", "每轮 2 个提交",
                "用户可见结果或违反接口契约", "未复核修订",
            ),
            refs / "review-contract.md": (
                "不同实现会导致不同的用户可见结果", "完全没有验证手段", "`user_visible_effect: true`",
                "2.0.0/2.1.0 ledger 仍按旧规则",
            ),
            AI_COLLABORATION_DETAIL_RULES: (
                "暴露度：本机工具档", "公开 release 须附事实", "不改变安全边界", "确认轮仍有阻断项时",
            ),
        }
        for path, fragments in expected.items():
            text = path.read_text(encoding="utf-8")
            for fragment in fragments:
                with self.subTest(file=path.name, fragment=fragment):
                    self.assertIn(fragment, text)

    def test_review_exhausts_finding_classes_and_reads_incrementally(self) -> None:
        refs = PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "references"
        review = (refs / "review-contract.md").read_text(encoding="utf-8")
        for fragment in ("同类穷尽", "上轮未穷尽", "未变章节沿用上轮结论"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, review)
        loop = (refs / "review-candidate-loop.md").read_text(encoding="utf-8")
        self.assertIn("`actual_read_scope` 记录实际所读 diff 与章节", loop)

    def test_review_reports_use_one_fixed_file_per_axis(self) -> None:
        loop = (
            PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "references" / "review-candidate-loop.md"
        ).read_text(encoding="utf-8")
        for fragment in ("每轴一个固定报告", "`tmp/review/<subject>/`", "design 与 plan 的高暴露 Full subject 都适用两轴"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, loop)
        self.assertNotIn("rNN-", loop)

    def test_plan_contract_layers_validation_and_fixes_interfaces(self) -> None:
        contract = (
            PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "references" / "plan-contract.md"
        ).read_text(encoding="utf-8")
        for fragment in ("最小 focused 命令", "输入归一化顺序", "基线回放", "≤8 行完成总结"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, contract)

    def test_sr1409_covers_equivalence_refactors_and_requires_verifiable_exposure(self) -> None:
        detail = AI_COLLABORATION_DETAIL_RULES.read_text(encoding="utf-8")
        for fragment in ("内部等价重构", "基线回放", "可核实的仓库/发布事实"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, detail)
        refs = PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "references"
        for name in ("planning-core-rigorous.md", "review-candidate-loop.md"):
            with self.subTest(restatement=name):
                self.assertIn("内部等价重构", (refs / name).read_text(encoding="utf-8"))
        interaction = AI_INTERACTION_DETAIL_RULES.read_text(encoding="utf-8")
        self.assertIn("当前不可用的工具", interaction)

    def test_orchestration_keeps_phase_closing_check_and_cites_sr1433(self) -> None:
        text = ORCHESTRATION_CONTRACT.read_text(encoding="utf-8")
        self.assertIn("关闭阶段前必须验证必需产物和集成证据", text)
        self.assertIn("SR1433", text)


if __name__ == "__main__":
    unittest.main()
