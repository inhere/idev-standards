from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = PLUGIN_ROOT / "scripts"
RESOLVER_PATH = PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
VALIDATOR_PATH = SCRIPTS / "validate_project.py"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import schema_validator
from schema_validator import SchemaValidationError, validate_instance

SPEC = importlib.util.spec_from_file_location("schema_contract_resolver", RESOLVER_PATH)
assert SPEC and SPEC.loader
resolver = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = resolver
SPEC.loader.exec_module(resolver)


class SchemaContractTests(unittest.TestCase):
    def context_delivery_receipt(self) -> dict[str, object]:
        return {
            "command": "load",
            "delivery_contract": "inhere-dev-standards://context-delivery-output/v5",
            "status": "FULL",
            "delivery_id": "s2:" + "a" * 22,
            "payload_path": "tmp/idev-std/d/" + "a" * 22 + "/payload.md",
            "payload_sha256": "sha256:" + "b" * 64,
            "payload_bytes": 24336,
            "resource_count": 12,
            "session_fingerprint": "s2:" + "c" * 22,
            "resolution_scope_digest": "s2:" + "d" * 22,
            "resource_reuse_domain_digest": "s2:" + "e" * 22,
            "resident_state": "NONE",
            "binding_status": "BOUND",
        }

    def test_context_delivery_schema_is_strict_and_status_aware(self) -> None:
        receipt_schema = PLUGIN_ROOT / "schemas" / "context-delivery-output.schema.json"
        receipt = self.context_delivery_receipt()
        validate_instance(receipt, receipt_schema, instance_name="context_delivery_output")

        reused_receipt = copy.deepcopy(receipt)
        reused_receipt["status"] = "REUSED"
        reused_receipt["resident_state"] = "ACCEPTED"
        validate_instance(reused_receipt, receipt_schema)

        delta_receipt = copy.deepcopy(receipt)
        delta_receipt["status"] = "DELTA"
        delta_receipt["resident_state"] = "STALE"
        delta_receipt["payload_path"] = "tmp/idev-std/d/%s/delta-%s.md" % ("a" * 22, "f" * 22)
        validate_instance(delta_receipt, receipt_schema)

        invalid_cases: list[dict[str, object]] = []
        delta_with_full_path = copy.deepcopy(delta_receipt)
        delta_with_full_path["payload_path"] = receipt["payload_path"]
        invalid_cases.append(delta_with_full_path)
        full_with_delta_path = copy.deepcopy(receipt)
        full_with_delta_path["payload_path"] = delta_receipt["payload_path"]
        invalid_cases.append(full_with_delta_path)
        delta_without_stale = copy.deepcopy(delta_receipt)
        delta_without_stale["resident_state"] = "NONE"
        invalid_cases.append(delta_without_stale)
        unknown = copy.deepcopy(receipt)
        unknown["unknown"] = True
        invalid_cases.append(unknown)
        reused_without_resident = copy.deepcopy(receipt)
        reused_without_resident["status"] = "REUSED"
        invalid_cases.append(reused_without_resident)
        full_with_accepted = copy.deepcopy(receipt)
        full_with_accepted["resident_state"] = "ACCEPTED"
        invalid_cases.append(full_with_accepted)
        invalid_digest = copy.deepcopy(receipt)
        invalid_digest["delivery_id"] = "sha256:ABC"
        invalid_cases.append(invalid_digest)
        escaped = copy.deepcopy(receipt)
        escaped["payload_path"] = "payload.md"
        invalid_cases.append(escaped)
        zero_payload = copy.deepcopy(receipt)
        zero_payload["payload_bytes"] = 0
        invalid_cases.append(zero_payload)
        for invalid in invalid_cases:
            with self.subTest(invalid=invalid), self.assertRaises(SchemaValidationError):
                validate_instance(invalid, receipt_schema)

    def test_context_delivery_schema_max_receipt_fits_semantic_budget(self) -> None:
        receipt_schema = PLUGIN_ROOT / "schemas" / "context-delivery-output.schema.json"
        receipt = self.context_delivery_receipt()
        receipt["payload_bytes"] = 268435456
        receipt["resource_count"] = 256
        receipt["resident_state"] = "UNAVAILABLE"
        validate_instance(receipt, receipt_schema, instance_name="schema_max_context_delivery_output")
        receipt_bytes = len(resolver._canonical_json_bytes(receipt))
        self.assertEqual(
            receipt_bytes,
            resolver._enforce_semantic_receipt_budget(receipt, max_bytes=receipt_bytes),
        )
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver._enforce_semantic_receipt_budget(receipt, max_bytes=receipt_bytes - 1)
        self.assertEqual("CONTEXT_DELIVERY_INVALID", caught.exception.code)
        self.assertLessEqual(receipt_bytes, resolver.MAX_SEMANTIC_RECEIPT_BYTES)

    def test_catalog_plugin_version_matches_provenance_surface(self) -> None:
        catalog = json.loads((PLUGIN_ROOT / "standards-catalog.json").read_text(encoding="utf-8"))
        expected = {
            "provenance": {
                "plugin_version": "2.1.2",
            },
        }
        self.assertEqual(expected["provenance"]["plugin_version"], catalog["plugin_version"])

    def test_retired_delivery_generations_are_absent(self) -> None:
        catalog = json.loads((PLUGIN_ROOT / "standards-catalog.json").read_text(encoding="utf-8"))
        self.assertNotIn("delivery_capabilities", catalog)
        for name in (
            "context-delivery-output-v2.schema.json",
            "context-delivery-manifest.schema.json",
            "context-delivery-bundle-manifest-v2.schema.json",
            "context-delivery-attempt-manifest.schema.json",
            "context-pack-output.schema.json",
            "semantic-read-plan.schema.json",
            "semantic-delivery-compatibility.schema.json",
            "semantic-delivery-warning-registry.schema.json",
        ):
            self.assertFalse((PLUGIN_ROOT / "schemas" / name).exists(), name)
        for name in (
            "references/semantic-delivery-compatibility.json",
            "references/semantic-delivery-warning-registry.json",
            "skills/inhere-load-standards/scripts/semantic_delivery_v2.py",
            "skills/inhere-load-standards/scripts/semantic_delivery_v2_reader.py",
        ):
            self.assertFalse((PLUGIN_ROOT / name).exists(), name)

    def validate_workflow_artifact_schema(self, artifact: object, instance_name: str) -> None:
        schema_path = PLUGIN_ROOT / "schemas" / "document-workflow-artifacts-v2.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        definitions = schema["$defs"]
        active: set[str] = set()

        def expand(node: object) -> object:
            if isinstance(node, list):
                return [expand(item) for item in node]
            if not isinstance(node, dict):
                return node
            reference = node.get("$ref")
            if reference is not None:
                prefix = "#/$defs/"
                if (
                    set(node) != {"$ref"}
                    or not isinstance(reference, str)
                    or not reference.startswith(prefix)
                ):
                    raise SchemaValidationError("$schema", f"unsupported local reference: {reference}")
                definition = reference[len(prefix):]
                if definition not in definitions or definition in active:
                    raise SchemaValidationError("$schema", f"missing or cyclic definition: {definition}")
                active.add(definition)
                result = expand(definitions[definition])
                active.remove(definition)
                return result
            return {key: expand(value) for key, value in node.items() if key != "$defs"}

        schema_validator._validate(artifact, expand(schema), instance_name, schema_path)

    def review_candidate(self) -> dict[str, object]:
        return {
            "git_root": "C:/idev/inhere-dev-standards",
            "commit": "a" * 40,
            "subject_path": "docs/plans/implementation-plan.md",
            "document_revision": "Draft 0.3",
        }

    def review_scope_evidence(self) -> dict[str, object]:
        return {
            "projection_contract": "inhere-dev-standards://review-read-scope/v1",
            "source_report": "docs/review/implementation/r01-standards-review.md",
            "source_report_commit_oid": "b" * 40,
            "source_report_blob_oid": "c" * 40,
            "direct_repo_paths": ["docs/review/implementation/r01-standards-review.md"],
            "expanded_repo_manifests": [],
            "external_inputs": [],
        }

    def review_ledger(self, schema_version: str = "2.1.0") -> dict[str, object]:
        candidate = self.review_candidate()
        receipt: dict[str, object] = {
            "round": 1,
            "candidate": copy.deepcopy(candidate),
            "axis": "Standards/Governance",
            "reviewer_id": "reviewer-standards",
            "session_id": "session-standards",
            "author_id": "codex-root",
            "coordinator_relationship": "INDEPENDENT",
            "actual_read_scope": ["docs/review/implementation/r01-standards-review.md"],
            "sections": ["schema-and-reader-compatibility"],
            "dependency_edges": [],
            "global_invariants": ["reviewer-isolation"],
            "findings": [],
            "verdict": "PASS",
        }
        if schema_version in {"2.1.0", "2.2.0"}:
            receipt["scope_evidence"] = self.review_scope_evidence()
        spec_receipt = copy.deepcopy(receipt)
        spec_receipt["axis"] = "Spec/Executability"
        spec_receipt["reviewer_id"] = "reviewer-spec"
        spec_receipt["session_id"] = "session-spec"
        ledger: dict[str, object] = {
            "artifact_type": "review_ledger",
            "schema_version": schema_version,
            "candidate": candidate,
            "author_id": "codex-root",
            "required_rounds": [1],
            "required_sections": ["schema-and-reader-compatibility"],
            "required_axes": ["Standards/Governance", "Spec/Executability"],
            "receipts": [receipt, spec_receipt],
            "dependency_edges": [],
            "global_invariants": ["reviewer-isolation"],
            "open_core_blockers": [],
            "status": "PASS",
        }
        if schema_version in {"2.1.0", "2.2.0"}:
            ledger["candidate_progression"] = "IMPLEMENTATION_SOURCE"
        return ledger

    def test_review_ledger_2_0_schema_definitions_remain_immutable(self) -> None:
        schema_path = PLUGIN_ROOT / "schemas" / "document-workflow-artifacts-v2.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        expected_hashes = {
            "review_receipt": "bdd98e5ece10ced6a243fcd5e388312aae1f51a09fb2a5f85b58847257af21ae",
            "review_ledger": "f825bd2f7375b17fd4abca97ba5994c0fc3d023ac1a684c321999ec355b4ca6a",
        }
        for definition, expected_hash in expected_hashes.items():
            canonical = json.dumps(
                schema["$defs"][definition], sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            self.assertEqual(expected_hash, hashlib.sha256(canonical).hexdigest())

        ledger = self.review_ledger("2.0.0")
        self.validate_workflow_artifact_schema(ledger, "review_ledger_2_0")
        for invalid in (
            {**copy.deepcopy(ledger), "candidate_progression": "DOCUMENT_REVISION"},
            copy.deepcopy(ledger),
        ):
            if "candidate_progression" not in invalid:
                invalid["receipts"][0]["scope_evidence"] = self.review_scope_evidence()
            with self.subTest(invalid=invalid), self.assertRaises(SchemaValidationError):
                self.validate_workflow_artifact_schema(invalid, "review_ledger_2_0")

    def test_review_ledger_2_1_schema_definitions_remain_immutable(self) -> None:
        schema_path = PLUGIN_ROOT / "schemas" / "document-workflow-artifacts-v2.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        expected_hashes = {
            "finding": "3d4747489fb676c7bed4960a456b3bf9fabd1310cfb9178909800710fe7262ed",
            "review_receipt_2_1": "52d382ba48299aedc6edeae5759df9eba23da7edb6ec692c2c3dadb297f6f3a7",
            "review_ledger_2_1": "f281aa4cd140da2f7defe242ae5843dd5a51b63f7d18d7fa6df457cfa64f6308",
        }
        for definition, expected_hash in expected_hashes.items():
            canonical = json.dumps(
                schema["$defs"][definition], sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            self.assertEqual(expected_hash, hashlib.sha256(canonical).hexdigest(), definition)

    def test_review_ledger_2_2_schema_definitions_and_root_dispatch(self) -> None:
        schema_path = PLUGIN_ROOT / "schemas" / "document-workflow-artifacts-v2.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        for definition in ("finding_2_2", "review_receipt_2_2", "review_ledger_2_2"):
            self.assertIn(definition, schema["$defs"])
        self.assertIn({"$ref": "#/$defs/review_ledger_2_2"}, schema["oneOf"])
        self.assertEqual(
            "#/$defs/finding_2_2",
            schema["$defs"]["review_receipt_2_2"]["properties"]["findings"]["items"]["$ref"],
        )
        self.assertIn("user_visible_effect", schema["$defs"]["finding_2_2"]["properties"])
        self.assertNotIn("user_visible_effect", schema["$defs"]["finding"]["properties"])

    def test_review_ledger_2_2_schema_shapes(self) -> None:
        valid = self.review_ledger("2.2.0")
        self.validate_workflow_artifact_schema(valid, "review_ledger_2_2")

        flagged = copy.deepcopy(valid)
        flagged["receipts"][0]["findings"] = [{
            "finding_id": "C-1", "severity": "LOW", "disposition": "CORE_CORRECTIVE",
            "evidence": "e", "impact": "i", "recommendation": "r", "user_visible_effect": True,
        }]
        approved = copy.deepcopy(valid)
        approved["continuation_approvals"] = [{"round": 3, "evidence": "user approved round 3"}]
        accepted = copy.deepcopy(valid)
        accepted["status"] = "RISK_ACCEPTED"
        accepted["risk_acceptance"] = {"evidence": "user accepted", "accepted_blocker_ids": ["B-1"]}
        for case in (flagged, approved, accepted):
            with self.subTest(case=case):
                self.validate_workflow_artifact_schema(case, "review_ledger_2_2")

        invalid_cases: list[dict[str, object]] = []
        for mutate in (
            lambda item: item["receipts"][0].__setitem__("findings", [{
                "finding_id": "C-1", "severity": "LOW", "disposition": "CORE_CORRECTIVE",
                "evidence": "e", "impact": "i", "recommendation": "r", "user_visible_effect": "yes",
            }]),
            lambda item: item.__setitem__("continuation_approvals", [{"round": 2, "evidence": "x"}]),
            lambda item: item.__setitem__("continuation_approvals", [{"round": 3, "evidence": ""}]),
            lambda item: item.__setitem__("continuation_approvals", [{"round": 3}]),
            lambda item: item.__setitem__("risk_acceptance", {"evidence": "x"}),
            lambda item: item.__setitem__(
                "risk_acceptance", {"evidence": "x", "accepted_blocker_ids": [1]}
            ),
            lambda item: item.__setitem__("status", "ACCEPTED"),
        ):
            invalid = copy.deepcopy(valid)
            mutate(invalid)
            invalid_cases.append(invalid)
        for invalid in invalid_cases:
            with self.subTest(invalid=invalid), self.assertRaises(SchemaValidationError):
                self.validate_workflow_artifact_schema(invalid, "review_ledger_2_2")

        # Fields and the status value introduced in 2.2.0 stay out of the 2.1.0 definition.
        older = self.review_ledger("2.1.0")
        for case in (approved, accepted):
            downgraded = {**copy.deepcopy(case), "schema_version": "2.1.0"}
            with self.subTest(downgraded=downgraded), self.assertRaises(SchemaValidationError):
                self.validate_workflow_artifact_schema(downgraded, "review_ledger_2_1")
        older["receipts"][0]["findings"] = copy.deepcopy(flagged["receipts"][0]["findings"])
        with self.assertRaises(SchemaValidationError):
            self.validate_workflow_artifact_schema(older, "review_ledger_2_1")

    def test_git_root_accepts_absolute_and_placeholder_forms_only(self) -> None:
        for name in ("document-workflow-artifacts-v2", "supmode-reliability-artifacts-v2"):
            schema_path = PLUGIN_ROOT / "schemas" / f"{name}.schema.json"
            definition = json.loads(schema_path.read_text(encoding="utf-8"))["$defs"]["git_root"]
            for good in ("C:/idev/x", "/work/x", "<WP>", "<WP>/inhere-tools/suga", "<A_1>/x"):
                with self.subTest(name=name, good=good):
                    schema_validator._validate(good, definition, "$", schema_path)
            for bad in ("relative/x", "<wp>/x", "<WP", "<WP>x", "", "~/x"):
                with self.subTest(name=name, bad=bad), self.assertRaises(SchemaValidationError):
                    schema_validator._validate(bad, definition, "$", schema_path)

    def test_review_ledger_2_1_schema_accepts_all_external_input_variants(self) -> None:
        schema_path = PLUGIN_ROOT / "schemas" / "document-workflow-artifacts-v2.schema.json"
        digest = "sha256:" + "d" * 64
        variants = (
            {
                "kind": "GIT_PATH_AT_COMMIT",
                "git_root": "C:/idev/external",
                "commit_oid": "d" * 40,
                "subject_path": "references/registry.json",
                "git_mode": "100644",
                "blob_oid": "e" * 40,
                "purpose": "bind an external registry input",
            },
            {
                "kind": "FILESYSTEM_REPORT_DECLARATION",
                "source_root": "C:/idev/dependencies",
                "identity_claims": [{"claim_key": "MODULE_VERSION", "claim_value": "6.0.3"}],
                "evidence_excerpt": "MODULE_VERSION=6.0.3",
                "evidence_excerpt_sha256": digest,
                "purpose": "bind the report declaration",
            },
            {
                "kind": "FILESYSTEM_SNAPSHOT_RECEIPT",
                "source_root": "C:/idev/dependencies",
                "receipt_snapshot_path": "docs/review/evidence/dependency-receipt.snapshot.json",
                "receipt_sha256": digest,
                "snapshot_pointer": "/source_snapshot",
                "projection_sha256": digest,
                "entry_count": 43,
                "authority": "NON_AUTHORITATIVE_COPY_SOURCE_ONLY",
                "purpose": "bind the historical dependency snapshot",
            },
        )
        for progression in ("DOCUMENT_REVISION", "IMPLEMENTATION_SOURCE"):
            for variant in variants:
                ledger = self.review_ledger()
                ledger["candidate_progression"] = progression
                for receipt in ledger["receipts"]:
                    receipt["scope_evidence"]["external_inputs"] = [copy.deepcopy(variant)]
                with self.subTest(progression=progression, kind=variant["kind"]):
                    self.validate_workflow_artifact_schema(ledger, "review_ledger_2_1")

    def test_review_ledger_2_1_scope_arrays_are_required_and_may_be_empty(self) -> None:
        schema_path = PLUGIN_ROOT / "schemas" / "document-workflow-artifacts-v2.schema.json"
        ledger = self.review_ledger()
        for receipt in ledger["receipts"]:
            evidence = receipt["scope_evidence"]
            evidence["direct_repo_paths"] = []
            evidence["expanded_repo_manifests"] = []
            evidence["external_inputs"] = []
        self.validate_workflow_artifact_schema(ledger, "review_ledger_2_1")

        for field in ("direct_repo_paths", "expanded_repo_manifests", "external_inputs"):
            invalid = copy.deepcopy(ledger)
            invalid["receipts"][0]["scope_evidence"].pop(field)
            with self.subTest(missing=field), self.assertRaises(SchemaValidationError):
                self.validate_workflow_artifact_schema(invalid, "review_ledger_2_1")
        invalid = copy.deepcopy(ledger)
        invalid["receipts"][0]["actual_read_scope"] = []
        with self.assertRaises(SchemaValidationError):
            self.validate_workflow_artifact_schema(invalid, "review_ledger_2_1")

    def test_version_surface_registry_2_1_accepts_live_registry_and_rejects_bad_literals(self) -> None:
        registry_path = PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "references" / "version-surfaces-v2.json"
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        self.validate_workflow_artifact_schema(registry, "version_surface_registry_2_1")
        empty = copy.deepcopy(registry)
        empty["unrelated_literals"] = []
        self.validate_workflow_artifact_schema(empty, "version_surface_registry_2_1")
        entry = {"path": "README.md", "literal": "9.9.9", "count": 1, "reason": "example"}
        invalid_cases = {
            "missing-field": {key: value for key, value in registry.items() if key != "unrelated_literals"},
            "zero-count": {**registry, "unrelated_literals": [{**entry, "count": 0}]},
            "empty-reason": {**registry, "unrelated_literals": [{**entry, "reason": ""}]},
            "extra-field": {**registry, "unrelated_literals": [{**entry, "note": "x"}]},
            "wrong-version": {**registry, "registry_version": "2.0.0"},
        }
        for name, invalid in invalid_cases.items():
            with self.subTest(case=name), self.assertRaises(SchemaValidationError):
                self.validate_workflow_artifact_schema(invalid, "version_surface_registry_2_1")

    def test_review_ledger_2_1_rejects_unknown_mixed_and_misplaced_fields(self) -> None:
        schema_path = PLUGIN_ROOT / "schemas" / "document-workflow-artifacts-v2.schema.json"
        invalid_cases: list[dict[str, object]] = []

        missing_progression = self.review_ledger()
        missing_progression.pop("candidate_progression")
        invalid_cases.append(missing_progression)
        unknown_progression = self.review_ledger()
        unknown_progression["candidate_progression"] = "CALLER_WAIVER"
        invalid_cases.append(unknown_progression)
        missing_scope = self.review_ledger()
        missing_scope["receipts"][0].pop("scope_evidence")
        invalid_cases.append(missing_scope)
        scope_at_ledger = self.review_ledger()
        scope_at_ledger["scope_evidence"] = self.review_scope_evidence()
        invalid_cases.append(scope_at_ledger)
        progression_at_candidate = self.review_ledger()
        progression_at_candidate["candidate"]["candidate_progression"] = "IMPLEMENTATION_SOURCE"
        invalid_cases.append(progression_at_candidate)
        progression_at_receipt = self.review_ledger()
        progression_at_receipt["receipts"][0]["candidate_progression"] = "IMPLEMENTATION_SOURCE"
        invalid_cases.append(progression_at_receipt)
        scope_at_candidate = self.review_ledger()
        scope_at_candidate["candidate"]["scope_evidence"] = self.review_scope_evidence()
        invalid_cases.append(scope_at_candidate)
        other_artifact_2_1 = {
            "artifact_type": "git_candidate",
            "schema_version": "2.1.0",
            **self.review_candidate(),
        }
        invalid_cases.append(other_artifact_2_1)

        for invalid in invalid_cases:
            with self.subTest(invalid=invalid), self.assertRaises(SchemaValidationError):
                self.validate_workflow_artifact_schema(invalid, "review_ledger_2_1")

    def test_review_ledger_2_1_scope_identity_fields_fail_closed(self) -> None:
        schema_path = PLUGIN_ROOT / "schemas" / "document-workflow-artifacts-v2.schema.json"
        digest = "sha256:" + "d" * 64
        ledger = self.review_ledger()
        evidence = ledger["receipts"][0]["scope_evidence"]
        evidence["expanded_repo_manifests"] = [{
            "path": "docs/review/evidence/scope.json",
            "sha256": digest,
            "entry_count": 1,
            "scope_kind": "COMMIT_DIFF",
        }]
        git_input = {
            "kind": "GIT_PATH_AT_COMMIT",
            "git_root": "C:/idev/external",
            "commit_oid": "d" * 40,
            "subject_path": "references/registry.json",
            "git_mode": "100644",
            "blob_oid": "e" * 40,
            "purpose": "bind registry bytes",
        }
        evidence["external_inputs"] = [git_input]
        self.validate_workflow_artifact_schema(ledger, "review_ledger_2_1")

        mutations = (
            lambda item: item["receipts"][0]["scope_evidence"].__setitem__("source_report", "D:/absolute.md"),
            lambda item: item["receipts"][0]["scope_evidence"].__setitem__("source_report_commit_oid", "D" * 40),
            lambda item: item["receipts"][0]["scope_evidence"]["expanded_repo_manifests"][0].__setitem__("sha256", "d" * 64),
            lambda item: item["receipts"][0]["scope_evidence"]["expanded_repo_manifests"][0].__setitem__("entry_count", 0),
            lambda item: item["receipts"][0]["scope_evidence"]["expanded_repo_manifests"][0].__setitem__("scope_kind", "MIXED"),
            lambda item: item["receipts"][0]["scope_evidence"]["external_inputs"][0].__setitem__("git_mode", "120000"),
            lambda item: item["receipts"][0]["scope_evidence"]["external_inputs"][0].__setitem__("source_root", "D:/mixed"),
            lambda item: item["receipts"][0]["scope_evidence"]["external_inputs"][0].__setitem__("kind", "UNKNOWN"),
        )
        for mutate in mutations:
            invalid = copy.deepcopy(ledger)
            mutate(invalid)
            with self.subTest(mutate=mutate), self.assertRaises(SchemaValidationError):
                self.validate_workflow_artifact_schema(invalid, "review_ledger_2_1")

        report_declaration = {
            "kind": "FILESYSTEM_REPORT_DECLARATION",
            "source_root": "C:/idev/dependencies",
            "identity_claims": [],
            "evidence_excerpt": "MODULE_VERSION=6.0.3",
            "evidence_excerpt_sha256": digest,
            "purpose": "bind report identity",
        }
        snapshot_receipt = {
            "kind": "FILESYSTEM_SNAPSHOT_RECEIPT",
            "source_root": "C:/idev/dependencies",
            "receipt_snapshot_path": "docs/review/evidence/dependency.snapshot.json",
            "receipt_sha256": digest,
            "snapshot_pointer": "/wrong",
            "projection_sha256": digest,
            "entry_count": 0,
            "authority": "CURRENT_LIVE_TREE",
            "purpose": "bind historical bytes",
        }
        for external_input in (report_declaration, snapshot_receipt):
            invalid = self.review_ledger()
            invalid["receipts"][0]["scope_evidence"]["external_inputs"] = [external_input]
            with self.subTest(kind=external_input["kind"]), self.assertRaises(SchemaValidationError):
                self.validate_workflow_artifact_schema(invalid, "review_ledger_2_1")

    def agent_output(self) -> dict[str, object]:
        digest = "sha256:" + "a" * 64
        identity = "s2:" + "a" * 22
        return {
            "output_contract": "inhere-dev-standards://agent-resolution-output/v2",
            "status": "RESOLVED",
            "binding_status": "BOUND",
            "plugin_version": "0.6.0",
            "standards_version": "2.1.2",
            "standards_revision": "b" * 40,
            "standards_dirty": False,
            "standards_identity_source": "git",
            "standards_root_role": "runtime-release",
            "consumer_mode": True,
            "requested_agent": "codex",
            "agent_adapter": "universal",
            "session_fingerprint": identity,
            "resolution_scope_digest": identity,
            "resource_reuse_domain_digest": identity,
            "workspace_root": r"C:\idev\fixture",
            "task_classes": ["implement", "test"],
            "required_resources": [
                {"kind": "rule", "path": "references/rules-router-gates.md", "sha256": digest},
                {"kind": "local_context", "path": r"C:\idev\fixture\workspace.md", "sha256": digest},
            ],
            "effective_rule_overlays": [{
                "rule_id": "SR1204",
                "excluded_scopes": ["generated/**"],
                "parameters": {},
                "applied_exception_ids": ["generated-files"],
            }],
            "reminder_rule_ids": ["SR1430.1", "SR1430.2"],
            "template_versions": {},
            "warnings": [],
        }

    def verification_output(self) -> dict[str, object]:
        identity = "s2:" + "a" * 22
        return {
            "output_contract": "inhere-dev-standards://session-verification-output/v2",
            "status": "UNCHANGED",
            "binding_status": "BOUND",
            "inputs_unchanged": True,
            "standards_revision": "b" * 40,
            "standards_root_role": "runtime-release",
            "standards_dirty": False,
            "consumer_mode": True,
            "agent_adapter": "universal",
            "session_fingerprint": identity,
            "resolution_scope_digest": identity,
            "resource_reuse_domain_digest": identity,
            "reminder_rule_ids": ["SR1430.1", "SR1430.2"],
        }

    def copy_plugin(self, directory: str) -> Path:
        target = Path(directory) / "plugin"
        shutil.copytree(PLUGIN_ROOT, target)
        return target

    def workspace(self, directory: str, exception: dict[str, object] | None = None) -> Path:
        root = Path(directory) / "workspace"
        root.mkdir()
        (root / "workspace.md").write_text("# Schema fixture\n", encoding="utf-8")
        (root / "standards.json").write_text(
            json.dumps({
                "$schema": "inhere-dev-standards://workspace-manifest/v1",
                "profiles": ["go-tools"],
                "local_context": ["workspace.md"],
                "exceptions": [] if exception is None else [exception],
            }),
            encoding="utf-8",
        )
        return root

    def mutate_catalog(self, plugin: Path, mutate: object) -> None:
        path = plugin / "standards-catalog.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        mutate(payload)  # type: ignore[operator]
        path.write_text(json.dumps(payload), encoding="utf-8")

    def assert_catalog_invalid(self, mutate: object) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin = self.copy_plugin(directory)
            self.mutate_catalog(plugin, mutate)
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.validate_catalog(plugin)
            self.assertEqual("CATALOG_INVALID", caught.exception.code)

    def test_catalog_schema_rejects_invalid_semver_unknown_field_and_load_for(self) -> None:
        cases = (
            lambda catalog: catalog.__setitem__("plugin_version", "01.2.3"),
            lambda catalog: catalog.__setitem__("unknown_field", True),
            lambda catalog: catalog["modules"]["go"]["load_for"].append("compile"),
            lambda catalog: catalog["agent_aliases"].__setitem__("codex", "claude"),
            lambda catalog: catalog["agent_adapters"]["universal"].__setitem__("managed_entry", "CLAUDE.md"),
        )
        for mutate in cases:
            with self.subTest(mutate=mutate):
                self.assert_catalog_invalid(mutate)

    def test_catalog_binding_policies_exactly_cover_skills(self) -> None:
        validated = resolver.validate_catalog(PLUGIN_ROOT)
        self.assertEqual(
            {
                "inhere-load-standards": "command-specific",
                "inhere-doc-workflow": "optional",
                "inhere-run-supmode": "required",
                "inhere-create-handoff": "optional",
            },
            validated["catalog"]["skill_binding_policies"],
        )
        self.assert_catalog_invalid(
            lambda catalog: catalog["skill_binding_policies"].pop("inhere-run-supmode")
        )

    def test_catalog_agent_adapters_and_aliases_are_exact(self) -> None:
        catalog = resolver.validate_catalog(PLUGIN_ROOT)["catalog"]
        self.assertEqual({"universal", "claude"}, set(catalog["agent_adapters"]))
        self.assertEqual(
            {"codex": "universal", "kimi": "universal", "pi": "universal"},
            catalog["agent_aliases"],
        )
        self.assert_catalog_invalid(lambda item: item["agent_aliases"].pop("pi"))

    def test_catalog_task_aliases_and_route_selectors_are_strict(self) -> None:
        catalog = resolver.validate_catalog(PLUGIN_ROOT)["catalog"]
        self.assertEqual(
            {
                "analysis": {"canonical_task": "diagnose"},
                "bug-fix": {"canonical_task": "bugfix"},
                "bug_fix": {"canonical_task": "bugfix"},
                "code": {"canonical_task": "implement"},
                "code-change": {"canonical_task": "implement"},
                "code-review": {"canonical_task": "review"},
                "code-verification": {"canonical_task": "test"},
                "coding": {"canonical_task": "implement"},
                "commit": {"canonical_task": "git"},
                "diagnosis": {"canonical_task": "diagnose"},
                "explanation": {"canonical_task": "explain"},
                "execute": {"canonical_task": "implement"},
                "fix": {"canonical_task": "bugfix"},
                "implementation": {"canonical_task": "implement"},
                "inspect": {"canonical_task": "diagnose"},
                "planning": {"canonical_task": "plan"},
                "problem-analysis": {"canonical_task": "diagnose"},
                "problem_analysis": {"canonical_task": "diagnose"},
                "read-only": {"canonical_task": "explain"},
                "repository-maintenance": {"canonical_task": "git"},
                "runbook": {"canonical_task": "plan"},
                "supmode": {"canonical_task": "implement"},
                "testing": {"canonical_task": "test"},
                "verification": {"canonical_task": "test"},
                "version-surface": {"canonical_task": "git"},
            },
            catalog["task_aliases"],
        )
        self.assert_catalog_invalid(
            lambda item: item["task_aliases"]["runbook"].__setitem__("canonical_task", "compile")
        )
        self.assert_catalog_invalid(
            lambda item: item["workflow_routes"]["documentation"].__setitem__("selectors", [])
        )
        self.assert_catalog_invalid(
            lambda item: item["task_aliases"].__setitem__(
                "implement", {"canonical_task": "implement"}
            )
        )
        with tempfile.TemporaryDirectory() as directory:
            plugin = self.copy_plugin(directory)
            self.mutate_catalog(
                plugin,
                lambda item: item["workflow_routes"]["documentation"]["selectors"][1].__setitem__(
                    "explicit_aliases_any", ["missing-alias"]
                ),
            )
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.validate_catalog(plugin)
            self.assertEqual("WORKFLOW_ROUTE_MISMATCH", caught.exception.code)
        with tempfile.TemporaryDirectory() as directory:
            plugin = self.copy_plugin(directory)
            self.mutate_catalog(
                plugin,
                lambda item: item["workflow_routes"]["handoff"]["selectors"].append(
                    {"explicit_aliases_any": ["supmode"]}
                ),
            )
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.validate_catalog(plugin)
            self.assertEqual("WORKFLOW_ROUTE_MISMATCH", caught.exception.code)

    def test_read_json_rejects_duplicate_keys(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.json"
            path.write_text('{"task_aliases":{},"task_aliases":{}}', encoding="utf-8")
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.read_json(path, "CATALOG_INVALID")
            self.assertEqual("CATALOG_INVALID", caught.exception.code)

    def test_skill_resource_routing_schema_is_exact(self) -> None:
        schema = PLUGIN_ROOT / "schemas" / "skill-resource-routing.schema.json"
        path = PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "resource-routing.json"
        routing = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual("2.0.0", routing["schema_version"])
        validate_instance(routing, schema)
        cases = []
        unknown = copy.deepcopy(routing)
        unknown["document_kinds"]["memo"] = unknown["document_kinds"]["design"]
        cases.append(unknown)
        duplicate = copy.deepcopy(routing)
        duplicate["common_references"].append("references/gates.md")
        cases.append(duplicate)
        escaped = copy.deepcopy(routing)
        escaped["capabilities"]["plan-closure"] = "../plan-closure.md"
        cases.append(escaped)
        missing = copy.deepcopy(routing)
        missing["document_kinds"].pop("review")
        cases.append(missing)
        duplicate_owner = copy.deepcopy(routing)
        duplicate_owner["capabilities"]["version-surface"] = duplicate_owner["capabilities"]["plan-closure"]
        cases.append(duplicate_owner)
        for payload in cases:
            with self.subTest(payload=payload):
                with self.assertRaises(SchemaValidationError):
                    validate_instance(payload, schema)

    def test_catalog_reminder_policy_schema_is_strict(self) -> None:
        catalog = resolver.validate_catalog(PLUGIN_ROOT)["catalog"]
        self.assertEqual("2.1.2", catalog["plugin_version"])
        self.assertEqual("2.1.2", catalog["standards_version"])
        self.assertEqual(
            [{
                "id": "supmode-plan-gates",
                "when": {
                    "task_classes_any": ["implement"],
                    "mutating": True,
                    "workflow_routes_any": ["supmode"],
                },
                "rule_ids": ["SR1430.1", "SR1430.2"],
            }],
            catalog["reminder_policies"],
        )
        cases = (
            lambda item: item["reminder_policies"][0].__setitem__("unknown", True),
            lambda item: item["reminder_policies"][0].__setitem__("when", {}),
            lambda item: item["reminder_policies"][0]["when"].__setitem__("task_classes_any", ["compile"]),
            lambda item: item["reminder_policies"][0]["when"].__setitem__("workflow_routes_any", []),
            lambda item: item["reminder_policies"][0].__setitem__("rule_ids", ["SR1430.1", "SR1430.1"]),
            lambda item: item["reminder_policies"][0].__setitem__("id", "x" * 65),
        )
        for mutate in cases:
            with self.subTest(mutate=mutate):
                self.assert_catalog_invalid(mutate)

    def test_schema_validator_enforces_max_items_and_max_length(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            schema = Path(directory) / "bounds.schema.json"
            schema.write_text(json.dumps({
                "type": "object",
                "required": ["items", "name"],
                "properties": {
                    "items": {"type": "array", "maxItems": 2},
                    "name": {"type": "string", "maxLength": 3},
                },
                "additionalProperties": False,
            }), encoding="utf-8")
            validate_instance({"items": [1, 2], "name": "abc"}, schema)
            for invalid in (
                {"items": [1, 2, 3], "name": "abc"},
                {"items": [1, 2], "name": "abcd"},
            ):
                with self.subTest(invalid=invalid), self.assertRaises(SchemaValidationError):
                    validate_instance(invalid, schema)
            schema.write_text(json.dumps({"type": "string", "maxBytes": 3}), encoding="utf-8")
            with self.assertRaises(SchemaValidationError) as caught:
                validate_instance("abc", schema)
            self.assertIn("unsupported schema keywords", str(caught.exception))

    def test_agent_resolution_schema_accepts_contract_and_rejects_drift(self) -> None:
        schema = PLUGIN_ROOT / "schemas" / "agent-resolution-output.schema.json"
        payload = self.agent_output()
        validate_instance(payload, schema, instance_name="agent_output")
        invalid_cases: list[dict[str, object]] = []
        missing = copy.deepcopy(payload)
        missing.pop("required_resources")
        invalid_cases.append(missing)
        unknown = copy.deepcopy(payload)
        unknown["profiles"] = ["go-tools"]
        invalid_cases.append(unknown)
        bad_digest = copy.deepcopy(payload)
        bad_digest["resolution_scope_digest"] = "sha256:" + "A" * 64
        invalid_cases.append(bad_digest)
        duplicate_reminder = copy.deepcopy(payload)
        duplicate_reminder["reminder_rule_ids"] = ["SR1430.1", "SR1430.1"]
        invalid_cases.append(duplicate_reminder)
        too_many_reminders = copy.deepcopy(payload)
        too_many_reminders["reminder_rule_ids"] = [f"SR{index}" for index in range(1, 10)]
        invalid_cases.append(too_many_reminders)
        long_reminder = copy.deepcopy(payload)
        long_reminder["reminder_rule_ids"] = ["SR" + "1" * 31]
        invalid_cases.append(long_reminder)
        bad_kind = copy.deepcopy(payload)
        bad_kind["required_resources"][0]["kind"] = "profile"  # type: ignore[index]
        invalid_cases.append(bad_kind)
        for invalid in invalid_cases:
            with self.subTest(invalid=invalid), self.assertRaises(SchemaValidationError):
                validate_instance(invalid, schema, instance_name="agent_output")

    def test_verification_schema_is_strict_and_forbids_reuse_authority(self) -> None:
        schema = PLUGIN_ROOT / "schemas" / "session-verification-output.schema.json"
        payload = self.verification_output()
        validate_instance(payload, schema, instance_name="verification_output")
        self.assertLessEqual(len(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")), 1024)
        invalid_cases: list[dict[str, object]] = []
        for key, value in (
            ("reuse_allowed", True),
            ("inputs_unchanged", False),
            ("resolution_scope_digest", "sha256:" + "A" * 64),
            ("reminder_rule_ids", ["SR1430.1", "SR1430.1"]),
            ("reminder_rule_ids", [f"SR{index}" for index in range(1, 10)]),
            ("reminder_rule_ids", ["SR" + "1" * 31]),
        ):
            invalid = copy.deepcopy(payload)
            invalid[key] = value
            invalid_cases.append(invalid)
        missing = copy.deepcopy(payload)
        missing.pop("inputs_unchanged")
        invalid_cases.append(missing)
        for invalid in invalid_cases:
            with self.subTest(invalid=invalid), self.assertRaises(SchemaValidationError):
                validate_instance(invalid, schema, instance_name="verification_output")

    def test_profile_and_manifest_unknown_fields_are_rejected(self) -> None:
        profile = json.loads((PLUGIN_ROOT / "references" / "profile-go-tools.json").read_text(encoding="utf-8"))
        profile["unknown_field"] = True
        with self.assertRaises(SchemaValidationError):
            validate_instance(profile, PLUGIN_ROOT / "schemas" / "profile.schema.json")
        manifest = {
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools"], "local_context": [], "exceptions": [], "unknown_field": True,
        }
        with self.assertRaises(SchemaValidationError):
            validate_instance(manifest, PLUGIN_ROOT / "schemas" / "workspace-manifest.schema.json")

    def test_rule_pack_manifest_schema(self) -> None:
        schema = PLUGIN_ROOT / "schemas" / "rule-pack.schema.json"
        valid = {
            "$schema": "inhere-dev-standards://rule-pack/v1", "name": "demo", "version": "1.0.0",
            "modules": {"demo": {"path": "references/rules-demo.md", "rule_namespace": "SR", "load_for": ["implement"]}},
            "profiles": {"demo-backend": "references/profile-demo-backend.json"},
        }
        validate_instance(valid, schema)
        invalid_cases = []
        for mutate in (
            lambda m: m["modules"]["demo"].__setitem__("rule_namespace", "CR"),
            lambda m: m["modules"]["demo"].__setitem__("load_for", ["baseline"]),
            lambda m: m["modules"]["demo"].__setitem__("load_for", ["all"]),
            lambda m: m["modules"]["demo"].__setitem__("always_load", True),
            lambda m: m.__setitem__("modules", {}),
            lambda m: m.__setitem__("version", "v1.0.0"),
            lambda m: m.__setitem__("skills", {}),
        ):
            case = copy.deepcopy(valid)
            mutate(case)
            invalid_cases.append(case)
        for invalid in invalid_cases:
            with self.subTest(invalid=invalid), self.assertRaises(SchemaValidationError):
                validate_instance(invalid, schema)

    def test_workspace_manifest_rule_pack_and_pack_profiles(self) -> None:
        schema = PLUGIN_ROOT / "schemas" / "workspace-manifest.schema.json"
        manifest = {
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools", "company:go-backend"], "local_context": [], "exceptions": [],
            "rule_pack": {"name": "company", "release": "1.0.0", "revision": "a" * 40},
        }
        validate_instance(manifest, schema)
        for field, value in (("name", "Company"), ("release", "1.0"), ("revision", "abc")):
            broken = copy.deepcopy(manifest)
            broken["rule_pack"][field] = value
            with self.subTest(field=field), self.assertRaises(SchemaValidationError):
                validate_instance(broken, schema)
        broken = copy.deepcopy(manifest)
        broken["profiles"] = ["company:Go"]
        with self.assertRaises(SchemaValidationError):
            validate_instance(broken, schema)

    def test_workspace_manifest_accepts_string_and_legacy_pin_forms(self) -> None:
        schema = PLUGIN_ROOT / "schemas" / "workspace-manifest.schema.json"
        template = json.loads((PLUGIN_ROOT / "templates" / "standards.json").read_text(encoding="utf-8"))
        validate_instance(template, schema)
        for key in ("standards_release", "standards_revision"):
            self.assertNotIn(key, template)
        modern = {
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools", "inhere:go-tools"],
            "rule_pack": "inhere",
            "local_context": ["workspace.md"],
            "exceptions": [],
        }
        validate_instance(modern, schema)
        legacy = {
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools"],
            "local_context": ["workspace.md"],
            "exceptions": [],
            "standards_release": "0.2.0",
            "standards_revision": "a" * 40,
            "rule_pack": {"name": "inhere", "release": "0.2.0", "revision": "b" * 40},
        }
        validate_instance(legacy, schema)
        name_only = copy.deepcopy(legacy)
        name_only["rule_pack"] = {"name": "inhere"}
        validate_instance(name_only, schema)
        for invalid_rule_pack in (
            "",
            "Inhere",
            "inhere_pack",
            "-inhere",
            {"name": "Inhere"},
            {"name": "inhere", "unknown": True},
            {"name": "inhere", "release": "0.2"},
            {"name": "inhere", "revision": "abc"},
            {"release": "0.2.0"},
            None,
        ):
            broken = copy.deepcopy(modern)
            broken["rule_pack"] = invalid_rule_pack
            with self.subTest(invalid_rule_pack=invalid_rule_pack):
                with self.assertRaises(SchemaValidationError):
                    validate_instance(broken, schema)

    def test_output_schemas_accept_optional_pack_fields(self) -> None:
        agent_schema = PLUGIN_ROOT / "schemas" / "agent-resolution-output.schema.json"
        item_schema = json.loads(agent_schema.read_text(encoding="utf-8"))["properties"]["required_resources"]["items"]
        sha = "sha256:" + "0" * 64
        good = {"kind": "pack_rule", "pack": "company", "path": "pack/company/references/rules-x.md", "sha256": sha}
        schema_validator._validate(good, item_schema, "$", agent_schema)
        for bad in (
            {"kind": "pack_rule", "path": "pack/company/references/rules-x.md", "sha256": sha},
            {"kind": "rule", "pack": "company", "path": "references/rules-x.md", "sha256": sha},
            {"kind": "pack_rule", "pack": "company", "path": "references/rules-x.md", "sha256": sha},
        ):
            with self.subTest(bad=bad), self.assertRaises(SchemaValidationError):
                schema_validator._validate(bad, item_schema, "$", agent_schema)
        full_schema = json.loads((PLUGIN_ROOT / "schemas" / "resolver-output.schema.json").read_text(encoding="utf-8"))
        self.assertNotIn("rule_pack", full_schema["required"])
        self.assertNotIn("pack_rule_files", full_schema["required"])
        self.assertIn("rule_pack", full_schema["properties"])

    def test_exception_conditional_fields(self) -> None:
        common = {"id": "override", "rule_id": "SR1204", "reason": "fixture", "approved_by": "owner"}
        scope = {**common, "type": "scope_exclude", "scope": {"path_globs": ["generated/**"]}}
        parameter = {**common, "type": "parameter_override", "parameters": {"max_files": 5}}
        schema = PLUGIN_ROOT / "schemas" / "exception.schema.json"
        validate_instance(scope, schema)
        validate_instance(parameter, schema)
        for invalid in (
            {**common, "type": "scope_exclude"},
            {**common, "type": "scope_exclude", "scope": {"path_globs": ["generated/**"]}, "parameters": {}},
            {**common, "type": "parameter_override"},
            {**common, "type": "parameter_override", "parameters": {}, "scope": {"path_globs": ["generated/**"]}},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(SchemaValidationError):
                validate_instance(invalid, schema)

    def test_parameter_override_resolves_and_policy_rejects_bad_value(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin = self.copy_plugin(directory)
            def allow_parameter(catalog: dict[str, object]) -> None:
                catalog["rule_policies"]["SR1204"] = {  # type: ignore[index]
                    "override_types": ["scope_exclude", "parameter_override"],
                    "parameters": {"max_files": {"type": "integer", "minimum": 1, "maximum": 10}},
                }
            self.mutate_catalog(plugin, allow_parameter)
            exception = {
                "id": "max-files", "rule_id": "SR1204", "type": "parameter_override",
                "parameters": {"max_files": 5}, "reason": "fixture", "approved_by": "owner",
            }
            workspace = self.workspace(directory, exception)
            output = resolver.resolve_workspace(workspace, ["unknown"], str(plugin))
            rule = next(item for item in output["effective_rules"] if item["rule_id"] == "SR1204")
            self.assertEqual({"max_files": 5}, rule["parameters"])
            manifest = json.loads((workspace / "standards.json").read_text(encoding="utf-8"))
            manifest["exceptions"][0]["parameters"]["max_files"] = 99
            (workspace / "standards.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace(workspace, ["unknown"], str(plugin))
            self.assertEqual("EXCEPTION_NOT_APPLICABLE", caught.exception.code)

    def test_resolver_output_schema_rejects_missing_required_field(self) -> None:
        schema = PLUGIN_ROOT / "schemas" / "resolver-output.schema.json"
        with self.assertRaises(SchemaValidationError) as caught:
            validate_instance({}, schema, instance_name="resolver_output")
        self.assertIn("missing required properties", str(caught.exception))

    def test_resolver_output_consumer_mode_requires_clean_runtime_identity(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin = self.copy_plugin(directory)
            workspace = self.workspace(directory)
            output = resolver.resolve_workspace(workspace, ["explain"], str(plugin))
        self.assertFalse(output["consumer_mode"])
        self.assertEqual("unavailable", output["standards_root_role"])
        invalid = dict(output)
        invalid["consumer_mode"] = True
        with self.assertRaises(SchemaValidationError):
            validate_instance(
                invalid,
                PLUGIN_ROOT / "schemas" / "resolver-output.schema.json",
                instance_name="resolver_output",
            )

    def test_probe_output_schema_and_runtime_contract(self) -> None:
        schema = PLUGIN_ROOT / "schemas" / "workspace-probe-output.schema.json"
        with tempfile.TemporaryDirectory() as directory:
            result = resolver.probe_workspace(directory, str(PLUGIN_ROOT))
        validate_instance(result, schema, instance_name="workspace_probe_output")
        invalid = dict(result)
        invalid.pop("action")
        with self.assertRaises(SchemaValidationError):
            validate_instance(invalid, schema, instance_name="workspace_probe_output")

    def test_workflow_skills_declare_binding_behavior(self) -> None:
        doc = (PLUGIN_ROOT / "skills" / "inhere-doc-workflow" / "SKILL.md").read_text(encoding="utf-8")
        supmode = (PLUGIN_ROOT / "skills" / "inhere-run-supmode" / "SKILL.md").read_text(encoding="utf-8")
        handoff = (PLUGIN_ROOT / "skills" / "inhere-create-handoff" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("standards_binding: UNBOUND", doc)
        self.assertIn("probe --require-bound", supmode)
        self.assertIn("standards_binding: UNBOUND", handoff)

    def test_catalog_schema_accepts_trimmed_catalog_and_rejects_removed_fields(self) -> None:
        schema = PLUGIN_ROOT / "schemas" / "catalog.schema.json"
        catalog = json.loads((PLUGIN_ROOT / "standards-catalog.json").read_text(encoding="utf-8"))
        validate_instance(catalog, schema)
        self.assertEqual(
            ["inhere-create-handoff", "inhere-doc-workflow", "inhere-load-standards", "inhere-run-supmode"],
            sorted(catalog["skills"]),
        )
        self.assertEqual(set(catalog["skills"]), set(catalog["skill_binding_policies"]))
        self.assertNotIn("capabilities", catalog)
        self.assertNotIn("agent_entrypoints", catalog)
        self.assert_catalog_invalid(lambda item: item.__setitem__("capabilities", ["pin"]))
        self.assert_catalog_invalid(lambda item: item.__setitem__("agent_entrypoints", {"claude": {}}))

    def test_resolve_output_conforms_to_schema(self) -> None:
        # Runtime no longer re-validates its own output (perf batch e59daed);
        # schema conformance of the produced response is asserted here instead.
        with tempfile.TemporaryDirectory() as directory:
            plugin = self.copy_plugin(directory)
            schema_path = plugin / "schemas" / "resolver-output.schema.json"
            workspace = self.workspace(directory)
            output = resolver.resolve_workspace(workspace, ["explain"], str(plugin))
            validate_instance(output, schema_path)

    def test_validate_project_executes_catalog_schema(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin = self.copy_plugin(directory)
            self.mutate_catalog(plugin, lambda catalog: catalog.__setitem__("plugin_version", "not-semver"))
            completed = subprocess.run(
                [sys.executable, str(VALIDATOR_PATH), "--plugin-root", str(plugin), "--format", "json"],
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(1, completed.returncode)
            payload = json.loads(completed.stdout)
            self.assertTrue(any(item["code"] == "SCHEMA_VALIDATION_FAILED" for item in payload["findings"]))


if __name__ == "__main__":
    unittest.main()
