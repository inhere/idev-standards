from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parents[3]
SEMANTIC_PATH = PLUGIN_ROOT / "scripts" / "validate_semantic_contracts.py"
SPEC = importlib.util.spec_from_file_location("trusted_semantic_validator", SEMANTIC_PATH)
assert SPEC and SPEC.loader
semantic = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(semantic)

PROJECT_VALIDATOR_PATH = PLUGIN_ROOT / "scripts" / "validate_project.py"
PROJECT_SPEC = importlib.util.spec_from_file_location("trusted_project_validator", PROJECT_VALIDATOR_PATH)
assert PROJECT_SPEC and PROJECT_SPEC.loader
project_validator = importlib.util.module_from_spec(PROJECT_SPEC)
sys.modules[PROJECT_SPEC.name] = project_validator
PROJECT_SPEC.loader.exec_module(project_validator)


class TrustedLauncherContractIntegrationTests(unittest.TestCase):
    def test_plugin_trusted_version_and_response_tuple(self) -> None:
        plugin_manifest = json.loads(
            (PLUGIN_ROOT / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8")
        )
        catalog = json.loads((PLUGIN_ROOT / "standards-catalog.json").read_text(encoding="utf-8"))
        compatibility = json.loads(
            (PLUGIN_ROOT / "references" / "trusted-launcher-compatibility.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            {"0.27.0"},
            {plugin_manifest["version"], catalog["plugin_version"], compatibility["plugin_version"]},
        )
        self.assertEqual({"1.12.0"}, {catalog["standards_version"], compatibility["standards_version"]})
        self.assertEqual("full", compatibility["resolver_response"])
        launcher_source = (
            PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts" / "trusted_launcher.py"
        ).read_text(encoding="utf-8")
        self.assertIn('PLUGIN_VERSION = "0.27.0"', launcher_source)
        self.assertIn('RESOLVER_RESPONSE = "full"', launcher_source)
        self.assertIn('"--response", RESOLVER_RESPONSE', launcher_source)

    def test_catalog_binds_all_trusted_artifacts(self) -> None:
        catalog = json.loads((PLUGIN_ROOT / "standards-catalog.json").read_text(encoding="utf-8"))
        trusted = catalog["agent_entrypoints"]["claude"]["trusted_launcher"]
        for key in ("launcher", "bundle_schema", "report_schema", "manifest_schema", "evidence_index_schema", "compatibility_policy", "verifier"):
            self.assertTrue((PLUGIN_ROOT / trusted[key]).is_file(), key)
        self.assertEqual("forbidden", trusted["fallback"])

    def test_semantic_contracts_pass(self) -> None:
        self.assertEqual([], semantic.validate_semantic_contracts(PLUGIN_ROOT))

    def test_catalog_launcher_tamper_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "plugin"
            shutil.copytree(PLUGIN_ROOT, root)
            catalog_path = root / "standards-catalog.json"
            catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
            catalog["agent_entrypoints"]["claude"]["trusted_launcher"]["launcher"] = "missing.py"
            catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
            errors = semantic.validate_semantic_contracts(root)
            self.assertTrue(any("CLAUDE_TRUSTED_LAUNCHER_CONTRACT_MISMATCH" in error for error in errors))

    def test_bootstrap_exposes_both_modes_and_no_fallback(self) -> None:
        text = (PLUGIN_ROOT / "templates" / "CLAUDE.bootstrap.md").read_text(encoding="utf-8")
        self.assertIn("autonomous_resolver", text)
        self.assertIn("trusted_launcher", text)
        self.assertIn("--consumer-mode", text)
        self.assertIn("runtime-release", text)
        self.assertIn("silent fallback is forbidden", text)
        self.assertIn("at most once each", text)
        self.assertIn("at most 6 lines", text)
        self.assertIn("hash=VERIFIED", text)
        self.assertIn("first stable error", text)
        self.assertIn("exactly one recovery action", text)
        self.assertIn("tmp/idev-std/", text)

    def test_ordinary_prompt_is_not_attestation(self) -> None:
        contract = (PLUGIN_ROOT / "skills" / "inhere-load-standards" / "references" / "trusted-launcher-contract.md").read_text(encoding="utf-8")
        self.assertIn("普通 prompt", contract)
        self.assertIn("TRUSTED_LAUNCH_ATTESTATION_MISSING", contract)

    def test_source_repository_gates_execute_on_this_repository(self) -> None:
        from unittest import mock

        self.assertTrue(project_validator._is_source_repository(PLUGIN_ROOT.parents[1]))
        with mock.patch.object(
            project_validator,
            "_build_context_budget_report",
            wraps=project_validator._build_context_budget_report,
        ) as build:
            findings = project_validator.validate_context_budget(PLUGIN_ROOT)
        self.assertEqual(1, build.call_count)
        self.assertEqual([], [finding.code for finding in findings])

    def test_context_budget_live_contracts_except_w3_loader_reduction(self) -> None:
        findings = project_validator.validate_context_budget(PLUGIN_ROOT)
        codes = {finding.code for finding in findings}
        self.assertFalse(
            codes & {
                "CONTEXT_BUDGET_INPUT_INVALID",
                "CONTEXT_BUDGET_AGENT_RATIO_EXCEEDED",
                "CONTEXT_BUDGET_RECEIPT_EXCEEDED",
            },
            [finding.as_dict() for finding in findings],
        )
        self.assertLessEqual(
            codes,
            {"CONTEXT_BUDGET_LOADER_EXCEEDED", "CONTEXT_BUDGET_FIRST_LOAD_EXCEEDED"},
            [finding.as_dict() for finding in findings],
        )


if __name__ == "__main__":
    unittest.main()
