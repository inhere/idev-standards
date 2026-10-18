from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "context_budget.py"
VALIDATOR = Path(__file__).resolve().parents[1] / "validate_project.py"
PLUGIN_ROOT = SCRIPT.parents[1]
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "context-budget-ai-workspace-explain.json"
STARTUP_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "startup-session-cases.json"
AUTHORITY_FIXTURE_ROOT = (
    PLUGIN_ROOT.parents[1] / "tmp" / "_cache" / "main" / "context-budget-source-authority-tests"
)


def _remove_tree(path: Path) -> None:
    def make_writable_and_retry(function: object, target: str, error: object) -> None:
        os.chmod(target, 0o700)
        function(target)

    shutil.rmtree(path, onexc=make_writable_and_retry)
SPEC = importlib.util.spec_from_file_location("context_budget_tested", SCRIPT)
assert SPEC and SPEC.loader
budget = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = budget
SPEC.loader.exec_module(budget)
VALIDATOR_SPEC = importlib.util.spec_from_file_location("context_budget_project_validator", VALIDATOR)
assert VALIDATOR_SPEC and VALIDATOR_SPEC.loader
project_validator = importlib.util.module_from_spec(VALIDATOR_SPEC)
sys.modules[VALIDATOR_SPEC.name] = project_validator
VALIDATOR_SPEC.loader.exec_module(project_validator)


class ContextBudgetTests(unittest.TestCase):
    def test_startup_summary_golden_budget_is_six_lines(self) -> None:
        payload = json.loads(STARTUP_FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual(6, len(payload["summary_fields"]))
        for case in payload["cases"]:
            with self.subTest(case=case["id"]):
                self.assertLessEqual(case["events"]["summary_lines"], 6)
                self.assertEqual(0, case["events"]["help"])

    def test_semantic_delivery_maxima_are_exact(self) -> None:
        vectors = budget.semantic_delivery_budget_vectors()
        self.assertEqual(
            ["FULL_NONE_MAX", "FULL_UNAVAILABLE_MAX", "FULL_STALE_MAX", "REUSED_ACCEPTED_MAX", "DELTA_STALE_MAX"],
            [item["vector_id"] for item in vectors["receipt_vectors"]],
        )
        self.assertEqual(
            (587, 588),
            (
                vectors["receipt_max"]["canonical_utf8_bytes"],
                vectors["receipt_max"]["serialized_with_lf_utf8_bytes"],
            ),
        )
        self.assertEqual(1024, vectors["receipt_budget_utf8_bytes"])
        self.assertLessEqual(vectors["receipt_max"]["serialized_with_lf_utf8_bytes"], 1024)
        # Tiering the equality-only identities is what bought the headroom; this
        # ceiling fails if any of them grows back to a full sha256.
        self.assertLessEqual(vectors["receipt_max"]["serialized_with_lf_utf8_bytes"], 600)

    def _build_source_authority_fixture(self) -> tuple[Path, Path]:
        if AUTHORITY_FIXTURE_ROOT.exists():
            _remove_tree(AUTHORITY_FIXTURE_ROOT)
        plugin_root = AUTHORITY_FIXTURE_ROOT / "plugins" / "inhere-dev-standards"
        fixture_root = plugin_root / "scripts" / "tests" / "fixtures" / "context-budget-source-workspace"
        fixture_root.mkdir(parents=True)
        shutil.copy2(PLUGIN_ROOT / "standards-catalog.json", plugin_root / "standards-catalog.json")
        source_fixture_root = (
            PLUGIN_ROOT / "scripts" / "tests" / "fixtures" / "context-budget-source-workspace"
        )
        shutil.copy2(source_fixture_root / "AGENTS.md", fixture_root / "AGENTS.md")
        shutil.copy2(source_fixture_root / "workspace.md", fixture_root / "workspace.md")
        subprocess.run(["git", "init", "-b", "main"], cwd=AUTHORITY_FIXTURE_ROOT, check=True,
                       capture_output=True, text=True, encoding="utf-8")
        subprocess.run(["git", "config", "user.name", "IDEV-STD Test"], cwd=AUTHORITY_FIXTURE_ROOT,
                       check=True, capture_output=True, text=True, encoding="utf-8")
        subprocess.run(["git", "config", "user.email", "idev-std-test@example.invalid"],
                       cwd=AUTHORITY_FIXTURE_ROOT, check=True, capture_output=True, text=True,
                       encoding="utf-8")
        subprocess.run(["git", "add", "--", "plugins/inhere-dev-standards"],
                       cwd=AUTHORITY_FIXTURE_ROOT, check=True, capture_output=True, text=True,
                       encoding="utf-8")
        subprocess.run(["git", "commit", "-m", "test: add source authority fixture"],
                       cwd=AUTHORITY_FIXTURE_ROOT, check=True, capture_output=True, text=True,
                       encoding="utf-8")
        return AUTHORITY_FIXTURE_ROOT, plugin_root

    def test_fixture_is_an_independent_synthetic_oracle(self) -> None:
        result = budget.verify_fixture(FIXTURE)
        self.assertEqual("PASS", result["status"])
        self.assertEqual(7, result["valid_inputs"])
        self.assertEqual(2, result["invalid_inputs"])
        self.assertEqual("20ab5a87aab32d74cfbe49cb3fb647b24fd34911", result["baseline_revision"])
        self.assertEqual({"characters": 15263, "utf8_bytes": 21215}, result["legacy_reported"])
        self.assertEqual({"characters": 15097, "utf8_bytes": 21049}, result["canonical_normalized"])
        self.assertEqual(8100, result["thresholds"]["first_load_characters_max"])
        self.assertEqual(12000, result["thresholds"]["first_load_utf8_bytes_max"])
        self.assertEqual(6400, result["thresholds"]["idev_owned_fixed_surface_characters_max"])
        self.assertEqual(1024, result["thresholds"]["receipt_utf8_bytes_max"])
        self.assertEqual(1024, result["thresholds"]["semantic_receipt_utf8_bytes_max"])
        for item in result["measurements"]:
            self.assertEqual(
                {
                    "logical_path", "kind", "owner", "raw_sha256", "characters", "utf8_bytes",
                    "projection", "included_in_primary_total",
                },
                set(item),
            )
            self.assertEqual("synthetic-fixture", item["owner"])
            self.assertEqual("none", item["projection"])
            self.assertFalse(item["included_in_primary_total"])

    def test_utf8_bom_crlf_cr_chinese_and_final_newline_are_normalized(self) -> None:
        raw = bytes.fromhex("efbbbfe6a087e9a2980d0ae4b8ad410de7bb93e5b0be0a")
        self.assertEqual("标题\n中A\n结尾\n", budget.normalize_text(raw))
        measured = budget.measure_bytes(raw, logical_path="synthetic/bom-crlf-zh.txt")
        self.assertEqual(9, measured["characters"])
        self.assertEqual(19, measured["utf8_bytes"])
        self.assertEqual(
            "sha256:3a0b5c44ec1b5f8939d3a99faace7007828c6bb14986bfbd88d35d3ad99538aa",
            measured["raw_sha256"],
        )

    def test_only_one_optional_bom_is_removed(self) -> None:
        raw = bytes.fromhex("efbbbfefbbbf58")
        self.assertEqual("\ufeffX", budget.normalize_text(raw))
        measured = budget.measure_bytes(raw)
        self.assertEqual(2, measured["characters"])
        self.assertEqual(4, measured["utf8_bytes"])

    def test_final_newline_is_preserved_and_not_added(self) -> None:
        with_final = budget.normalize_text(bytes.fromhex("616c7068610a626574610a"))
        without_final = budget.normalize_text(bytes.fromhex("706c61696e0d0ae7bb88"))
        self.assertTrue(with_final.endswith("\n"))
        self.assertFalse(without_final.endswith("\n"))
        self.assertEqual("plain\n终", without_final)

    def test_json_is_strict_and_canonical(self) -> None:
        raw = bytes.fromhex("7b227a223a312c0d0a2261223a22e4b8ad227d0d0a")
        self.assertEqual('{"a":"中","z":1}', budget.canonicalize_json(raw))
        measured = budget.measure_bytes(raw, kind="json", logical_path="synthetic/order.json")
        self.assertEqual(15, measured["characters"])
        self.assertEqual(17, measured["utf8_bytes"])
        with self.assertRaises(budget.BudgetError) as caught:
            budget.measure_bytes(b'{"outer":{"a":1,"a":2}}', kind="json")
        self.assertEqual("DUPLICATE_JSON_KEY", caught.exception.code)

    def test_invalid_utf8_is_rejected(self) -> None:
        with self.assertRaises(budget.BudgetError) as caught:
            budget.measure_bytes(b"\xff")
        self.assertEqual("INVALID_UTF8", caught.exception.code)

    def test_windows_and_posix_logical_paths_do_not_change_counts(self) -> None:
        windows = budget.measure_bytes(b"same\r\n", logical_path=r"C:\fixture\same.txt")
        posix = budget.measure_bytes(b"same\n", logical_path="/fixture/same.txt")
        self.assertEqual((5, 5), (windows["characters"], windows["utf8_bytes"]))
        self.assertEqual((5, 5), (posix["characters"], posix["utf8_bytes"]))
        self.assertNotEqual(windows["raw_sha256"], posix["raw_sha256"])

    def _primary_item(self, logical_path: str, raw: bytes, projection: str = "none") -> dict[str, object]:
        return budget.measurement_item(
            budget.measure_bytes(raw, logical_path=logical_path),
            owner="test-owner",
            projection=projection,
            included_in_primary_total=True,
        )

    def test_primary_total_requires_rendered_shim_and_rejects_double_counting(self) -> None:
        rendered = self._primary_item(budget.RENDERED_SHIM_LOGICAL_PATH, b"rendered")
        agent = self._primary_item("resolver/agent.json", b"{}", "agent")
        totals = budget.validate_measurement_items([rendered, agent])
        self.assertEqual({"characters": 10, "utf8_bytes": 10}, totals)

        with self.assertRaises(budget.BudgetError) as duplicate:
            budget.validate_measurement_items([rendered, rendered.copy(), agent])
        self.assertEqual("PRIMARY_DUPLICATE_RESOURCE", duplicate.exception.code)

        full = self._primary_item("resolver/full.json", b"{}", "full")
        with self.assertRaises(budget.BudgetError) as projection:
            budget.validate_measurement_items([rendered, agent, full])
        self.assertEqual("PRIMARY_PROJECTION_CONFLICT", projection.exception.code)

    def test_primary_total_rejects_template_substitution(self) -> None:
        template = self._primary_item(budget.SHIM_TEMPLATE_LOGICAL_PATH, b"template")
        with self.assertRaises(budget.BudgetError) as caught:
            budget.validate_measurement_items([template])
        self.assertEqual("PRIMARY_RENDERED_SHIM_REQUIRED", caught.exception.code)

    def test_semantic_delivery_budget_separates_machine_and_model_bytes(self) -> None:
        payload = b"# semantic\n"
        receipt = {
            "payload_bytes": len(payload),
            "payload_sha256": budget.sha256_bytes(payload),
        }
        manifest = {"active_resources": [{"kind": "rule", "path": "references/rules.md"}]}
        measured = budget.measure_semantic_delivery(receipt, manifest, payload)
        self.assertEqual(len(payload), measured["semantic_utf8_bytes"])
        self.assertGreater(measured["control_plane_utf8_bytes"], 0)

        empty = b""
        limit_receipt = {
            "payload_bytes": 0,
            "payload_sha256": budget.sha256_bytes(empty),
            "padding": "",
        }
        base_bytes = len(json.dumps(
            limit_receipt,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8"))
        limit_receipt["padding"] = "x" * (
            budget.SEMANTIC_RECEIPT_UTF8_BYTES_MAX - base_bytes
        )
        budget.measure_semantic_delivery(limit_receipt, manifest, empty)
        limit_receipt["padding"] += "x"
        with self.assertRaises(budget.BudgetError) as caught:
            budget.measure_semantic_delivery(limit_receipt, manifest, empty)
        self.assertEqual("SEMANTIC_RECEIPT_BUDGET_EXCEEDED", caught.exception.code)

        with self.assertRaises(budget.BudgetError) as caught:
            budget.measure_semantic_delivery(receipt, manifest, payload + b"x")
        self.assertEqual("SEMANTIC_PAYLOAD_INVALID", caught.exception.code)

        tampered = {**receipt, "payload_sha256": "sha256:" + "0" * 64}
        with self.assertRaises(budget.BudgetError) as caught:
            budget.measure_semantic_delivery(tampered, manifest, payload)
        self.assertEqual("SEMANTIC_PAYLOAD_INVALID", caught.exception.code)

        duplicated = {
            "active_resources": [
                {"kind": "rule", "path": "references/rules.md"},
                {"kind": "rule", "path": "references/rules.md"},
            ]
        }
        with self.assertRaises(budget.BudgetError) as caught:
            budget.measure_semantic_delivery(receipt, duplicated, payload)
        self.assertEqual("SEMANTIC_RESOURCE_SET_INVALID", caught.exception.code)

    def test_live_report_uses_formal_rendered_shim_and_exact_primary_set(self) -> None:
        repository_manifest = PLUGIN_ROOT.parents[1] / "standards.json"
        manifest_before = repository_manifest.read_bytes()
        report = project_validator._build_context_budget_report(PLUGIN_ROOT)
        items = report["measurements"]
        by_path = {item["logical_path"]: item for item in items}
        self.assertIn(budget.RENDERED_SHIM_LOGICAL_PATH, by_path)
        self.assertTrue(by_path[budget.RENDERED_SHIM_LOGICAL_PATH]["included_in_primary_total"])
        self.assertFalse(by_path[budget.SHIM_TEMPLATE_LOGICAL_PATH]["included_in_primary_total"])
        self.assertEqual("agent", by_path["resolver/agent.json"]["projection"])
        self.assertFalse(by_path["resolver/full.json"]["included_in_primary_total"])
        self.assertFalse(by_path["resolver/verify.json"]["included_in_primary_total"])
        self.assertLessEqual(report["primary_total"]["characters"], 8100)
        self.assertLessEqual(report["primary_total"]["utf8_bytes"], 12000)
        self.assertLessEqual(
            report["semantic_delivery"]["receipt_utf8_bytes"],
            budget.SEMANTIC_RECEIPT_UTF8_BYTES_MAX,
        )
        self.assertEqual(0, report["semantic_delivery"]["second_load_utf8_bytes"])
        self.assertEqual(0, report["semantic_delivery"]["same_hash_reread_utf8_bytes"])
        self.assertEqual(manifest_before, repository_manifest.read_bytes())
        self.assertFalse(
            (PLUGIN_ROOT.parents[1] / "tmp" / "_cache" / "main" / "context-budget-source-workspace").exists()
        )

    def test_source_validation_workspace_rejects_wrong_release_and_revision(self) -> None:
        repository_manifest = PLUGIN_ROOT.parents[1] / "standards.json"
        manifest_before = repository_manifest.read_bytes()
        for field, value in (("standards_release", "9.9.9"), ("standards_revision", "0" * 40)):
            workspace, cache_root = project_validator._source_validation_workspace(
                PLUGIN_ROOT, PLUGIN_ROOT.parents[1]
            )
            try:
                manifest_path = workspace / "standards.json"
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                manifest[field] = value
                manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaises(Exception, msg=field):
                    project_validator._build_context_budget_report_for_workspace(
                        PLUGIN_ROOT, workspace
                    )
            finally:
                self.assertTrue(workspace.resolve().is_relative_to(cache_root.resolve()))
                if workspace.exists():
                    shutil.rmtree(workspace)
        self.assertEqual(manifest_before, repository_manifest.read_bytes())

    def test_source_validation_workspace_requires_exact_clean_source_authority(self) -> None:
        repository_manifest = PLUGIN_ROOT.parents[1] / "standards.json"
        manifest_before = repository_manifest.read_bytes()
        fixture_repository, fixture_plugin = self._build_source_authority_fixture()
        try:
            workspace, cache_root = project_validator._source_validation_workspace(
                fixture_plugin, fixture_repository
            )
            self.assertTrue(workspace.resolve().is_relative_to(cache_root.resolve()))
            shutil.rmtree(workspace)
            self.assertEqual(manifest_before, repository_manifest.read_bytes(), "clean")

            catalog = fixture_plugin / "standards-catalog.json"
            catalog.write_bytes(catalog.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "clean HEAD bytes"):
                project_validator._source_validation_workspace(fixture_plugin, fixture_repository)
            self.assertEqual(manifest_before, repository_manifest.read_bytes(), "dirty")
            subprocess.run(["git", "restore", "--", "plugins/inhere-dev-standards/standards-catalog.json"],
                           cwd=fixture_repository, check=True, capture_output=True, text=True,
                           encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "expected source Plugin"):
                project_validator._source_validation_workspace(
                    fixture_plugin, PLUGIN_ROOT.parents[1]
                )
            self.assertEqual(manifest_before, repository_manifest.read_bytes(), "foreign")

            with self.assertRaisesRegex(ValueError, "escapes the branch cache"):
                project_validator._source_validation_workspace(
                    fixture_plugin, fixture_repository, workspace_name="../../escape"
                )
            self.assertEqual(manifest_before, repository_manifest.read_bytes(), "path-escape")

            subprocess.run(["git", "checkout", "--detach"], cwd=fixture_repository, check=True,
                           capture_output=True, text=True, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "safe attached branch"):
                project_validator._source_validation_workspace(fixture_plugin, fixture_repository)
            self.assertEqual(manifest_before, repository_manifest.read_bytes(), "detached")
        finally:
            if AUTHORITY_FIXTURE_ROOT.exists():
                _remove_tree(AUTHORITY_FIXTURE_ROOT)

    def test_cli_verifies_fixture_and_measures_json(self) -> None:
        verified = subprocess.run(
            [sys.executable, str(SCRIPT), "verify-fixture", str(FIXTURE)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(0, verified.returncode, verified.stdout + verified.stderr)
        self.assertEqual("PASS", json.loads(verified.stdout)["status"])
        measured = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "measure",
                str(FIXTURE),
                "--kind",
                "json",
                "--logical-path",
                r"C:\fixture\context-budget.json",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(0, measured.returncode, measured.stdout + measured.stderr)
        payload = json.loads(measured.stdout)
        self.assertEqual("PASS", payload["status"])
        self.assertEqual(r"C:\fixture\context-budget.json", payload["logical_path"])


if __name__ == "__main__":
    unittest.main()
