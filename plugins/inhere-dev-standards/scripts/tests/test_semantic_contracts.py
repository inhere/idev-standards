from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = PLUGIN_ROOT / "scripts" / "validate_semantic_contracts.py"
SPEC = importlib.util.spec_from_file_location("semantic_contract_validator", SCRIPT)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
PROJECT_SCRIPT = PLUGIN_ROOT / "scripts" / "validate_project.py"
PROJECT_SPEC = importlib.util.spec_from_file_location("semantic_integration_validate_project", PROJECT_SCRIPT)
assert PROJECT_SPEC and PROJECT_SPEC.loader
PROJECT_VALIDATOR = importlib.util.module_from_spec(PROJECT_SPEC)
sys.modules[PROJECT_SPEC.name] = PROJECT_VALIDATOR
PROJECT_SPEC.loader.exec_module(PROJECT_VALIDATOR)
RESOLVER_SCRIPT = PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
RESOLVER_SPEC = importlib.util.spec_from_file_location("semantic_contract_resolver", RESOLVER_SCRIPT)
assert RESOLVER_SPEC and RESOLVER_SPEC.loader
RESOLVER = importlib.util.module_from_spec(RESOLVER_SPEC)
sys.modules[RESOLVER_SPEC.name] = RESOLVER
RESOLVER_SPEC.loader.exec_module(RESOLVER)


class SemanticContractTests(unittest.TestCase):
    def test_actual_plugin_contracts_pass(self) -> None:
        self.assertEqual([], MODULE.validate_semantic_contracts(PLUGIN_ROOT))

    def test_git_native_planning_human_contracts_preserve_gates_without_generic_hash_identity(self) -> None:
        references = PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "references"
        planning = "\n".join(
            (references / name).read_text(encoding="utf-8")
            for name in (
                "planning-core-rigorous.md",
                "planning-exploratory.md",
                "review-candidate-loop.md",
                "plan-closure.md",
                "implementation-discovery.md",
                "version-surface.md",
            )
        )
        review = (references / "review-contract.md").read_text(encoding="utf-8")
        plan = (references / "plan-contract.md").read_text(encoding="utf-8")
        gates = (references / "gates.md").read_text(encoding="utf-8")
        discovery = (references / "implementation-discovery.md").read_text(encoding="utf-8")

        for fragment in (
            "Git root + candidate commit + subject path + document revision",
            "workspace baseline",
            "progress record",
            "Operational Discovery",
            "Corrective",
            "Semantic Amendment",
            "Ownership Conflict",
            "Standards/Governance",
            "Spec/Executability",
            "专用完整性",
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, planning)

        for forbidden in (
            "subject/criteria hash",
            "raw/normalized/transformation hash",
            "VERSION_SURFACE_GATE_DRIFT",
            "逐 member hash",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, planning)

        for text in (plan, discovery):
            with self.subTest(contract=text[:24]):
                self.assertIn("Semantic Amendment", text)
        self.assertIn("candidate commit", review)
        self.assertIn("expected paths 是 planning evidence", plan)
        for fragment in (
            "Capability Discovery", "CAPABILITY_DISCOVERY_MISSING",
            "CAPABILITY_REUSE_UNPROVEN", "host_or_non_offline_action=NOT_APPLICABLE|REQUIRED",
            "PLAN_EXTERNAL_ACTION_APPLICABILITY_MISSING/INVALID", "第二 validator",
        ):
            with self.subTest(capability_discovery_contract=fragment):
                self.assertIn(fragment, plan + planning)
        self.assertIn("implementation-discovery", gates)
        self.assertIn("新路径本身不自动触发 plan amendment", discovery)

    def test_review_and_plan_contracts_define_bounded_finding_routes(self) -> None:
        references = PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "references"
        review = (references / "review-contract.md").read_text(encoding="utf-8")
        plan = (references / "plan-contract.md").read_text(encoding="utf-8")
        self.assertIn("普通 review 默认 `REPORT_ONLY`", review)
        self.assertIn("已批准 plan revision、当前执行请求、exact owner", review)
        self.assertIn("Ownership Conflict > Semantic Amendment > Corrective > Operational Discovery", plan)
        self.assertIn("修正后只验证 changed/dependent scope", plan)

    def test_plan_closure_and_supmode_templates_define_six_line_interruption_card(self) -> None:
        closure = (PLUGIN_ROOT / "skills/inhere-doc-workflow/references/plan-closure.md").read_text(encoding="utf-8")
        recovery = (PLUGIN_ROOT / "skills/inhere-run-supmode/references/recovery.md").read_text(encoding="utf-8")
        for text in (closure, recovery):
            for fragment in ("已完成", "当前/已验证", "未完成", "首个失败边界/影响", "下一步"):
                self.assertIn(fragment, text)
        self.assertIn("唯一下一步", closure)
        self.assertIn("一个动作", recovery)

    def _copy_contract_surface(self, destination: Path) -> None:
        paths = {
            "standards-catalog.json",
            "references/workflow-semantic-contracts.json",
            "references/rules-router-gates.md",
            "skills/inhere-doc-workflow/SKILL.md",
            "skills/inhere-doc-workflow/resource-routing.json",
            "skills/inhere-doc-workflow/references/gates.md",
            "skills/inhere-doc-workflow/references/planning-core-rigorous.md",
            "skills/inhere-doc-workflow/references/planning-exploratory.md",
            "skills/inhere-doc-workflow/references/review-candidate-loop.md",
            "skills/inhere-doc-workflow/references/plan-closure.md",
            "skills/inhere-doc-workflow/references/implementation-discovery.md",
            "skills/inhere-doc-workflow/references/version-surface.md",
            "skills/inhere-run-supmode/SKILL.md",
            "skills/inhere-run-supmode/references/gates.md",
            "skills/inhere-load-standards/scripts/trusted_launcher.py",
            "schemas/trusted-launcher-bundle.schema.json",
            "schemas/trusted-launcher-report.schema.json",
            "schemas/trusted-launcher-manifest.schema.json",
            "schemas/trusted-launcher-evidence-index.schema.json",
            "references/trusted-launcher-compatibility.json",
            "scripts/verify_trusted_launcher_evidence.py",
        }
        for relative in paths:
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(PLUGIN_ROOT / relative, target)

    def _project_codes(self, root: Path) -> list[str]:
        return [item.code for item in PROJECT_VALIDATOR.validate_workflow_semantics(root)]

    def _assert_reminder_catalog_invalid(self, mutate: object) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "plugin"
            shutil.copytree(PLUGIN_ROOT, root)
            path = root / "standards-catalog.json"
            catalog = json.loads(path.read_text(encoding="utf-8"))
            mutate(catalog)  # type: ignore[operator]
            path.write_text(json.dumps(catalog), encoding="utf-8")
            with self.assertRaises(RESOLVER.StandardsError) as caught:
                RESOLVER.validate_catalog(root)
            self.assertEqual("CATALOG_INVALID", caught.exception.code)

    def test_reminder_policies_reference_existing_routes_and_rules(self) -> None:
        validated = RESOLVER.validate_catalog(PLUGIN_ROOT)
        catalog = validated["catalog"]
        policies = catalog["reminder_policies"]
        self.assertEqual(
            ["supmode-plan-gates"],
            [policy["id"] for policy in policies],
        )
        for policy in policies:
            with self.subTest(policy=policy["id"]):
                self.assertTrue(set(policy["when"].get("workflow_routes_any", ())).issubset(catalog["workflow_routes"]))
                self.assertTrue(set(policy["rule_ids"]).issubset(validated["rules"]))

    def test_reminder_policy_unknown_route_rule_and_duplicate_id_fail_closed(self) -> None:
        cases = (
            lambda catalog: catalog["reminder_policies"][0]["when"].__setitem__("workflow_routes_any", ["missing-route"]),
            lambda catalog: catalog["reminder_policies"][0].__setitem__("rule_ids", ["SR999999"]),
            lambda catalog: catalog["reminder_policies"].append({
                "id": "supmode-plan-gates",
                "when": {"task_classes_any": ["test"]},
                "rule_ids": ["SR1201"],
            }),
        )
        for mutate in cases:
            with self.subTest(mutate=mutate):
                self._assert_reminder_catalog_invalid(mutate)

    def test_tampered_threshold_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._copy_contract_surface(root)
            path = root / "skills/inhere-doc-workflow/references/planning-core-rigorous.md"
            path.write_text(path.read_text(encoding="utf-8").replace('"value":300', '"value":301'), encoding="utf-8")
            errors = MODULE.validate_semantic_contracts(root)
            self.assertTrue(any(error.startswith("SEMANTIC_BLOCK_MISMATCH: SR1137:skill-detail") for error in errors))
            self.assertIn("SEMANTIC_BLOCK_MISMATCH", self._project_codes(root))

    def test_missing_context_field_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._copy_contract_surface(root)
            path = root / "skills/inhere-run-supmode/references/gates.md"
            path.write_text(path.read_text(encoding="utf-8").replace(',"percent":40', ''), encoding="utf-8")
            errors = MODULE.validate_semantic_contracts(root)
            self.assertTrue(any(error.startswith("SEMANTIC_BLOCK_MISMATCH: SR1430.2:skill-detail") for error in errors))
            self.assertIn("SEMANTIC_BLOCK_MISMATCH", self._project_codes(root))

    def test_catalog_route_tamper_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._copy_contract_surface(root)
            path = root / "standards-catalog.json"
            catalog = json.loads(path.read_text(encoding="utf-8"))
            catalog["workflow_routes"]["supmode"]["required"] = False
            path.write_text(json.dumps(catalog), encoding="utf-8")
            errors = MODULE.validate_semantic_contracts(root)
            self.assertIn("CATALOG_ROUTE_SKILL_OR_REQUIRED_MISMATCH: SR1430.2", errors)
            self.assertIn("CATALOG_ROUTE_SKILL_OR_REQUIRED_MISMATCH", self._project_codes(root))

    def test_skill_link_removal_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._copy_contract_surface(root)
            path = root / "skills/inhere-doc-workflow/SKILL.md"
            path.write_text(path.read_text(encoding="utf-8").replace("references/gates.md", "references/missing.md"), encoding="utf-8")
            errors = MODULE.validate_semantic_contracts(root)
            self.assertIn("SKILL_REQUIRED_LINK_MISSING: SR1137:references/gates.md", errors)
            self.assertIn("SKILL_REQUIRED_LINK_MISSING", self._project_codes(root))

    def test_trusted_launcher_machine_link_tamper_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._copy_contract_surface(root)
            path = root / "standards-catalog.json"
            catalog = json.loads(path.read_text(encoding="utf-8"))
            catalog["agent_entrypoints"]["claude"]["trusted_launcher"]["fallback"] = "autonomous_resolver"
            path.write_text(json.dumps(catalog), encoding="utf-8")
            errors = MODULE.validate_semantic_contracts(root)
            self.assertIn("CLAUDE_TRUSTED_LAUNCHER_CONTRACT_MISMATCH: fallback", errors)

    def test_universal_adapter_or_alias_tamper_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._copy_contract_surface(root)
            path = root / "standards-catalog.json"
            catalog = json.loads(path.read_text(encoding="utf-8"))
            catalog["agent_aliases"]["kimi"] = "claude"
            path.write_text(json.dumps(catalog), encoding="utf-8")
            errors = MODULE.validate_semantic_contracts(root)
            self.assertIn("CATALOG_AGENT_ALIASES_MISMATCH", errors)


if __name__ == "__main__":
    unittest.main()
