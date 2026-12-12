from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from integration._support import create_plan_candidate, substitute_plan_candidate


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "planning-reliability"
V1_SCHEMA_PATH = PLUGIN_ROOT / "schemas" / "supmode-reliability-artifacts.schema.json"
V2_SCHEMA_PATH = PLUGIN_ROOT / "schemas" / "supmode-reliability-artifacts-v2.schema.json"
PRODUCER_PATH = (
    PLUGIN_ROOT / "skills" / "inhere-run-supmode" / "scripts" / "supmode_reliability.py"
)
PREFLIGHT_PATH = (
    PLUGIN_ROOT / "skills" / "inhere-run-supmode" / "scripts" / "validate_preflight.py"
)
TEMPLATE_PATH = (
    PLUGIN_ROOT
    / "skills"
    / "inhere-run-supmode"
    / "assets"
    / "templates"
    / "completion-report.md"
)
REPO_ROOT = PLUGIN_ROOT.parents[1]
PLAN_CANDIDATE = create_plan_candidate()
EXPECTED_RECORD_TYPES = {
    "action_policy",
    "run_ledger_entry",
    "preparation_manifest",
    "bootstrap_candidate_attestation",
    "readiness_receipt",
    "action_authority_coverage_receipt",
    "supmode_entry_gate_receipt",
    "action_outcome_receipt",
    "wait_resolution_receipt",
    "run_event",
    "supervisor_decision",
    "corrective_card",
    "validation_receipt",
    "completion_report",
}
FORBIDDEN_V1_EXPORTS = {
    "build_action_policy",
    "prepare_run_ledger_attempt",
    "build_preparation_manifest",
    "build_readiness_receipt",
    "build_action_authority_coverage",
    "evaluate_supmode_entry",
    "build_completion_report_v1",
    "render_completion_markdown_v1",
    "validate_artifact",
}


def strict_json_loads(raw: str) -> object:
    def reject_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
        value: dict[str, object] = {}
        for key, item in pairs:
            if key in value:
                raise ValueError(f"duplicate key: {key}")
            value[key] = item
        return value

    def reject_constant(value: str) -> None:
        raise ValueError(f"non-finite number: {value}")

    return json.loads(
        raw,
        object_pairs_hook=reject_duplicates,
        parse_constant=reject_constant,
    )


def _event_digest(event: dict[str, object]) -> str:
    encoded = json.dumps(
        {key: value for key, value in event.items() if key != "event_sha256"},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _rebind_run_event_digests(value: object) -> None:
    """Recompute content-bound run_event digests after @REPO_ROOT@ substitution.

    Base fixture events are valid by construction; tampered variants are
    produced through case mutations after loading, so this keeps semantics."""
    events: list[dict[str, object]] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            if node.get("record_type") == "run_event" and "event_sha256" in node:
                events.append(node)
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(value)
    remap: dict[object, str] = {}
    changed = True
    while changed:
        changed = False
        for event in events:
            previous = event.get("previous_event_sha256")
            if previous in remap:
                event["previous_event_sha256"] = remap[previous]
            digest = _event_digest(event)
            old = event.get("event_sha256")
            if old != digest:
                event["event_sha256"] = digest
                if isinstance(old, str):
                    remap[old] = digest
                changed = True


def load_json(path: Path) -> dict[str, object]:
    text = substitute_plan_candidate(path.read_text(encoding="utf-8"), PLAN_CANDIDATE)
    value = strict_json_loads(text)
    if not isinstance(value, dict):
        raise AssertionError(f"{path} must contain an object")
    _rebind_run_event_digests(value)
    return value


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def error_codes(errors: list[str]) -> set[str]:
    return {item.split(":", 1)[0] for item in errors}


def materialize_artifact_cases(payload: dict[str, object]) -> list[tuple[dict[str, object], set[str]]]:
    materialized: dict[str, dict[str, object]] = {}
    results: list[tuple[dict[str, object], set[str]]] = []
    for case in payload["v2_artifact_cases"]:
        if "artifact" in case:
            artifact = copy.deepcopy(case["artifact"])
        else:
            artifact = copy.deepcopy(materialized[case["base_case"]])
            mutation = case["mutation"]
            if "action_index" in mutation:
                artifact["actions"][mutation["action_index"]][mutation["field"]] = mutation["value"]
            elif "item_index" in mutation:
                artifact["items"][mutation["item_index"]][mutation["field"]] = mutation["value"]
            elif "candidate_field" in mutation:
                artifact["plan_candidate"][mutation["candidate_field"]] = mutation["value"]
            elif "input_hash_key" in mutation:
                artifact["input_hashes"][mutation["input_hash_key"]] = mutation["value"]
            else:
                artifact[mutation["field"]] = mutation["value"]
        materialized[case["case_id"]] = artifact
        results.append((artifact, set(case["expected_errors"])))
    return results


def materialize_set_cases(payload: dict[str, object]) -> list[tuple[list[dict[str, object]], set[str]]]:
    materialized: dict[str, list[dict[str, object]]] = {}
    results: list[tuple[list[dict[str, object]], set[str]]] = []
    for case in payload["v2_set_cases"]:
        if "artifacts" in case:
            artifacts = copy.deepcopy(case["artifacts"])
        else:
            artifacts = copy.deepcopy(materialized[case["base_case"]])
            mutation = case["mutation"]
            artifact = artifacts[mutation["artifact_index"]]
            if "authority_receipt_index" in mutation:
                receipt = artifact["authority_receipts"][mutation["authority_receipt_index"]]
                receipt[mutation["field"]] = mutation["value"]
            elif "item_index" in mutation:
                item = artifact["items"][mutation["item_index"]]
                item[mutation["field"]] = mutation["value"]
            elif "candidate_field" in mutation:
                artifact["plan_candidate"][mutation["candidate_field"]] = mutation["value"]
            else:
                artifact[mutation["field"]] = mutation["value"]
        materialized[case["case_id"]] = artifacts
        results.append((artifacts, set(case["expected_errors"])))
    return results


class SupmodeGitNativeReliabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.producer = load_module("supmode_v2_producer_tests", PRODUCER_PATH)
        cls.validator = load_module("supmode_v2_validator_tests", PREFLIGHT_PATH)
        cls.preparation = load_json(FIXTURE_ROOT / "preparation-cases.json")
        cls.supervisor = load_json(FIXTURE_ROOT / "supervisor-cases.json")

    def test_v2_schema_and_fixture_active_version(self) -> None:
        schema = load_json(V2_SCHEMA_PATH)
        self.assertEqual(
            "inhere-dev-standards://schema/inhere-run-supmode/supmode-reliability-artifacts/v2",
            schema["$id"],
        )
        refs = {item["$ref"] for item in schema["oneOf"]}
        self.assertEqual({f"#/$defs/{name}" for name in EXPECTED_RECORD_TYPES}, refs)
        for name in EXPECTED_RECORD_TYPES:
            definition = schema["$defs"][name]
            self.assertFalse(definition["additionalProperties"], name)
            self.assertEqual("2.0.0", definition["properties"]["schema_version"]["const"])
            for required in ("plan_candidate", "run_id", "record_type", "record_id", "revision"):
                self.assertIn(required, definition["required"], (name, required))
        self.assertEqual("2.0.0", self.preparation["active_schema_version"])
        self.assertEqual("2.0.0", self.supervisor["active_schema_version"])
        serialized = json.dumps(schema, sort_keys=True)
        self.assertNotIn("artifact_sha256", serialized)
        self.assertNotIn("plan_sha256", serialized)
        for retained in (
            "event_sha256",
            "previous_event_sha256",
            "idempotency_key",
            "expected_revision",
            "input_hashes",
            "cache_key",
            "provider_freshness",
            "trust_domain",
        ):
            self.assertIn(retained, serialized)

    def test_all_v2_artifact_fixture_cases(self) -> None:
        for payload in (self.preparation, self.supervisor):
            for artifact, expected in materialize_artifact_cases(payload):
                errors = self.validator.validate_reliability_artifact(
                    artifact,
                    expected_plan_candidate=artifact["plan_candidate"],
                    expected_run_id="run-1",
                    now="2030-08-05T01:00:00Z",
                )
                self.assertEqual(expected, error_codes(errors))

    def test_all_v2_artifact_set_fixture_cases(self) -> None:
        for payload in (self.preparation, self.supervisor):
            for artifacts, expected in materialize_set_cases(payload):
                errors = self.validator.validate_reliability_artifact_set_v2(
                    artifacts,
                    expected_plan_candidate=PLAN_CANDIDATE,
                    expected_run_id="run-1",
                    now="2030-08-05T01:00:00Z",
                )
                self.assertEqual(expected, error_codes(errors))

    def _rebuild(self, expected: dict[str, object]) -> dict[str, object]:
        envelope = {
            "schema_version",
            "plan_candidate",
            "run_id",
            "record_type",
            "record_id",
            "revision",
            "event_sha256",
            "cache_key",
        }
        return self.producer.build_default_supmode_record(
            record_type=expected["record_type"],
            plan_candidate=expected["plan_candidate"],
            run_id=expected["run_id"],
            record_id=expected["record_id"],
            revision=expected["revision"],
            fields={key: value for key, value in expected.items() if key not in envelope},
        )

    def test_default_builder_and_wrappers_round_trip(self) -> None:
        valid_policy = materialize_artifact_cases(self.preparation)[0][0]
        self.assertEqual(valid_policy, self._rebuild(valid_policy))
        self.assertEqual(
            valid_policy,
            self.producer.build_action_policy_v2(
                plan_candidate=valid_policy["plan_candidate"],
                run_id=valid_policy["run_id"],
                record_id=valid_policy["record_id"],
                revision=valid_policy["revision"],
                actions=valid_policy["actions"],
            ),
        )

        valid_events = materialize_set_cases(self.supervisor)[0][0]
        for event in valid_events:
            rebuilt = self._rebuild(event)
            self.assertEqual(event, rebuilt)
            self.assertEqual(
                event["event_sha256"],
                self.validator.event_digest_v2(event),
            )
        self.assertEqual(valid_events[0]["event_sha256"], valid_events[1]["previous_event_sha256"])

        validation = materialize_artifact_cases(self.supervisor)[0][0]
        rebuilt_validation = self._rebuild(validation)
        self.assertEqual(validation, rebuilt_validation)
        self.assertEqual(validation["cache_key"], self.validator.validation_cache_key_v2(validation))

    def test_completion_report_and_markdown_have_no_generic_hash_identity(self) -> None:
        completion = next(
            artifact
            for artifact, expected in materialize_artifact_cases(self.supervisor)
            if not expected and artifact["record_type"] == "completion_report"
        )
        evidence = {
            key: value
            for key, value in completion.items()
            if key not in {"schema_version", "record_type"}
        }
        report = self.producer.build_completion_report(evidence)
        self.assertEqual(completion, report)
        rendered = self.producer.render_completion_markdown(
            report,
            TEMPLATE_PATH.read_text(encoding="utf-8"),
        )
        self.assertIn(report["record_id"], rendered)
        self.assertNotIn("artifact_sha256", json.dumps(report, sort_keys=True))
        self.assertNotIn("Canonical artifact SHA-256", rendered)

    def test_host_retry_class_excludes_attempt_identity(self) -> None:
        retry_class = self.producer.build_host_retry_class(
            first_failure_layer="consumer",
            first_failure_code="CONSUMER_TIMEOUT",
            producer_identity="producer-A",
            consumer_identity="consumer-B",
        )
        self.assertEqual(
            "layer=consumer;code=CONSUMER_TIMEOUT;producer=producer-A;consumer=consumer-B",
            retry_class,
        )
        with self.assertRaisesRegex(self.producer.ReliabilityError, "HOST_GUARDRAIL_FIELDS_INVALID"):
            self.producer.build_host_retry_class(
                first_failure_layer="consumer",
                first_failure_code="CONSUMER_TIMEOUT",
                producer_identity="producer-A",
                consumer_identity="attempt-2",
            )

    def test_retrospective_prompt_is_one_shot_after_unique_complete(self) -> None:
        candidate = copy.deepcopy(PLAN_CANDIDATE)
        for case in self.supervisor["retrospective_cases"]:
            with self.subTest(case=case["case_id"]):
                result = self.producer.evaluate_retrospective_prompt(
                    plan_candidate=candidate,
                    trigger_owner="SUPMODE_COMPLETION",
                    trigger_source=case["trigger_source"],
                    prior_complete_state=case["prior_complete_state"],
                    unique_complete_write_succeeded=case["unique_complete_write_succeeded"],
                )
                self.assertEqual(case["expected_prompt_count"], result["prompt_count"])

    def test_completion_host_guardrail_uses_approved_plan_blob(self) -> None:
        completion = next(
            copy.deepcopy(artifact)
            for artifact, expected in materialize_artifact_cases(self.supervisor)
            if not expected and artifact["record_type"] == "completion_report"
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()

            def git(*args: str) -> str:
                result = subprocess.run(
                    ["git", *args], cwd=root, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", check=False,
                )
                self.assertEqual(0, result.returncode, result.stderr)
                return result.stdout.strip()

            git("init", "-q", "-b", "main")
            git("config", "user.name", "IDEV-STD Test")
            git("config", "user.email", "idev-std-test@example.invalid")
            subject_path = "docs/plans/host-plan.md"

            def candidate(declaration: str) -> dict[str, str]:
                target = root / subject_path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(
                    "<!-- template_id: plan; template_version: 9.9.9 -->\n"
                    "# Host plan\n\n> 状态：Draft 0.3\n\n## 范围\n\n"
                    f"{declaration}\n\n## 修订记录\n\n"
                    "| 版本 | 日期 | 作者 |\n|---|---|---|\n"
                    "| 0.3 | 2026-08-28 | Test |\n",
                    encoding="utf-8",
                )
                git("add", "--", subject_path)
                git("commit", "-q", "-m", f"test: {declaration or 'missing'}")
                return {
                    "git_root": root.as_posix(),
                    "commit": git("rev-parse", "HEAD"),
                    "subject_path": subject_path,
                    "document_revision": "Draft 0.3",
                }

            required = candidate("- `host_or_non_offline_action=REQUIRED`")
            guardrail = {
                "applicable": True,
                "product_status": "PASS",
                "consumer_status": "FAIL",
                "first_failure_layer": "consumer",
                "first_failure_code": "CONSUMER_TIMEOUT",
                "retry_class": self.producer.build_host_retry_class(
                    first_failure_layer="consumer",
                    first_failure_code="CONSUMER_TIMEOUT",
                    producer_identity="producer-A",
                    consumer_identity="consumer-B",
                ),
                "same_class_attempt_count": 1,
                "offline_corrective_status": "NOT_RUN",
                "targeted_successor_count": 0,
                "next_action": "OFFLINE_CORRECTIVE",
            }

            def validate(candidate_value: dict[str, str], value: dict[str, object]) -> set[str]:
                artifact = copy.deepcopy(completion)
                artifact["plan_candidate"] = candidate_value
                artifact["validation"] = {"host_guardrail": value}
                return error_codes(self.validator.validate_reliability_artifact(
                    artifact,
                    expected_plan_candidate=candidate_value,
                    expected_run_id="run-1",
                ))

            self.assertEqual(set(), validate(required, guardrail))
            missing_field = copy.deepcopy(guardrail)
            missing_field.pop("consumer_status")
            self.assertIn("HOST_GUARDRAIL_FIELDS_MISSING", validate(required, missing_field))
            mismatch = copy.deepcopy(guardrail)
            mismatch["applicable"] = False
            self.assertIn("HOST_GUARDRAIL_APPLICABILITY_MISMATCH", validate(required, mismatch))
            attempt_reset = copy.deepcopy(guardrail)
            attempt_reset["retry_class"] += ";attempt=attempt-2"
            self.assertIn("HOST_GUARDRAIL_FIELDS_INVALID", validate(required, attempt_reset))
            repeated = copy.deepcopy(guardrail)
            repeated.update({
                "same_class_attempt_count": 2,
                "offline_corrective_status": "PASS",
                "targeted_successor_count": 1,
                "next_action": "STOP",
            })
            self.assertEqual(set(), validate(required, repeated))
            private_operation = copy.deepcopy(guardrail)
            private_operation["consumer_private_operations"] = ["PRODUCER_SCRATCH"]
            self.assertEqual(
                {"CAPABILITY_REUSE_UNPROVEN", "CORE_BLOCKING"},
                validate(required, private_operation),
            )
            private_operation["proven_gap_capability_ids"] = ["CAP-01"]
            self.assertEqual(set(), validate(required, private_operation))

            not_applicable = candidate("- `host_or_non_offline_action=NOT_APPLICABLE`")
            self.assertEqual(set(), validate(not_applicable, {"applicable": False}))
            self.assertEqual(
                {"HOST_GUARDRAIL_APPLICABILITY_MISMATCH"},
                validate(not_applicable, guardrail),
            )
            missing = candidate("")
            self.assertEqual(
                {"PLAN_EXTERNAL_ACTION_APPLICABILITY_MISSING"}, validate(missing, guardrail)
            )
            invalid = candidate("- `host_or_non_offline_action=AUTO`")
            self.assertEqual(
                {"PLAN_EXTERNAL_ACTION_APPLICABILITY_INVALID"}, validate(invalid, guardrail)
            )

    def test_artifact_set_rejects_cross_record_retry_count_reset(self) -> None:
        completion = next(
            copy.deepcopy(artifact)
            for artifact, expected in materialize_artifact_cases(self.supervisor)
            if not expected and artifact["record_type"] == "completion_report"
        )
        guardrail = {
            "applicable": True,
            "product_status": "PASS",
            "consumer_status": "FAIL",
            "first_failure_layer": "consumer",
            "first_failure_code": "CONSUMER_TIMEOUT",
            "retry_class": self.producer.build_host_retry_class(
                first_failure_layer="consumer",
                first_failure_code="CONSUMER_TIMEOUT",
                producer_identity="producer-A",
                consumer_identity="consumer-B",
            ),
            "same_class_attempt_count": 1,
            "offline_corrective_status": "NOT_RUN",
            "targeted_successor_count": 0,
            "next_action": "OFFLINE_CORRECTIVE",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "IDEV-STD Test"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "idev-std-test@example.invalid"], cwd=root, check=True)
            subject = root / "docs/plans/host-plan.md"
            subject.parent.mkdir(parents=True)
            subject.write_text(
                "<!-- template_id: plan; template_version: 9.9.9 -->\n"
                "# Host plan\n\n> 状态：Draft 0.3\n\n"
                "## 范围\n\n- `host_or_non_offline_action=REQUIRED`\n\n"
                "## 修订记录\n\n| 版本 | 日期 | 作者 |\n|---|---|---|\n"
                "| 0.3 | 2026-08-28 | Test |\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "plan"], cwd=root, check=True)
            candidate = {
                "git_root": root.as_posix(),
                "commit": subprocess.run(
                    ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
                    text=True, encoding="utf-8", check=True,
                ).stdout.strip(),
                "subject_path": "docs/plans/host-plan.md",
                "document_revision": "Draft 0.3",
            }
            first = copy.deepcopy(completion)
            first.update({"plan_candidate": candidate, "record_id": "completion-1", "revision": 1})
            first["validation"] = {"host_guardrail": copy.deepcopy(guardrail)}
            second = copy.deepcopy(first)
            second.update({"record_id": "completion-2", "revision": 2})
            second["validation"]["host_guardrail"]["same_class_attempt_count"] = 1
            second["validation"]["host_guardrail"]["offline_corrective_status"] = "PASS"
            second["validation"]["host_guardrail"]["targeted_successor_count"] = 1
            second["validation"]["host_guardrail"]["next_action"] = "TARGETED_SUCCESSOR"
            errors = self.validator.validate_reliability_artifact_set_v2(
                [first, second], expected_plan_candidate=candidate, expected_run_id="run-1"
            )
            self.assertIn("HOST_GUARDRAIL_RETRY_COUNT_RESET", errors)
    def test_default_artifact_completion_and_validation_clis(self) -> None:
        policy = materialize_artifact_cases(self.preparation)[0][0]
        request = {
            "record_type": policy["record_type"],
            "plan_candidate": policy["plan_candidate"],
            "run_id": policy["run_id"],
            "record_id": policy["record_id"],
            "revision": policy["revision"],
            "fields": {"actions": policy["actions"]},
        }
        completion = next(
            artifact
            for artifact, expected in materialize_artifact_cases(self.supervisor)
            if not expected and artifact["record_type"] == "completion_report"
        )
        evidence = {
            key: value
            for key, value in completion.items()
            if key not in {"schema_version", "record_type"}
        }
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            request_path = root / "request.json"
            artifact_path = root / "artifact.json"
            request_path.write_text(json.dumps(request), encoding="utf-8")
            with redirect_stdout(StringIO()):
                self.assertEqual(0, self.producer.main([
                    "artifact", "--input", str(request_path), "--output", str(artifact_path),
                ]))
            self.assertEqual(policy, load_json(artifact_path))

            with redirect_stdout(StringIO()):
                self.assertEqual(0, self.producer.main([
                    "validate-artifact",
                    "--input", str(artifact_path),
                    "--type", "action_policy",
                    "--expected-plan-git-root", PLAN_CANDIDATE["git_root"],
                    "--expected-plan-commit", PLAN_CANDIDATE["commit"],
                    "--expected-plan-subject-path", PLAN_CANDIDATE["subject_path"],
                    "--expected-plan-document-revision", PLAN_CANDIDATE["document_revision"],
                    "--expected-run-id", "run-1",
                ]))

            evidence_path = root / "evidence.json"
            report_path = root / "completion.json"
            markdown_path = root / "completion.md"
            evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
            with redirect_stdout(StringIO()):
                self.assertEqual(0, self.producer.main([
                    "completion-report",
                    "--input", str(evidence_path),
                    "--json-out", str(report_path),
                    "--markdown-out", str(markdown_path),
                ]))
            self.assertEqual(completion, load_json(report_path))
            self.assertNotIn("Canonical artifact SHA-256", markdown_path.read_text(encoding="utf-8"))

    def _placeholder_workspace(self) -> tuple[Path, dict[str, str]]:
        absolute = create_plan_candidate("placeholder fixture")
        root = Path(absolute["git_root"])
        (root / "standards.json").write_text(json.dumps({
            "$schema": "inhere-dev-standards://workspace-manifest/v1", "profiles": ["go-tools"],
            "local_context": [], "exceptions": [], "path_placeholders": {"CAND": "."},
        }), encoding="utf-8")
        return root, absolute

    def test_placeholder_artifact_and_expected_root_match_absolute(self) -> None:
        root, absolute = self._placeholder_workspace()
        policy = copy.deepcopy(materialize_artifact_cases(self.preparation)[0][0])
        policy["plan_candidate"] = dict(absolute)
        outputs = {}
        previous = os.getcwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(root)
        for name, git_root in (("abs", absolute["git_root"]), ("ph", "<CAND>")):
            artifact = copy.deepcopy(policy)
            artifact["plan_candidate"]["git_root"] = git_root
            path = root / f"policy-{name}.json"
            path.write_text(json.dumps(artifact), encoding="utf-8")
            for expected_name, expected_root in (("abs", absolute["git_root"]), ("ph", "<CAND>")):
                stream = StringIO()
                with redirect_stdout(stream):
                    code = self.producer.main([
                        "validate-artifact", "--input", str(path), "--type", "action_policy",
                        "--expected-plan-git-root", expected_root,
                        "--expected-plan-commit", absolute["commit"],
                        "--expected-plan-subject-path", absolute["subject_path"],
                        "--expected-plan-document-revision", absolute["document_revision"],
                        "--expected-run-id", "run-1",
                    ])
                outputs[(name, expected_name)] = (code, json.loads(stream.getvalue()))
        for key, value in outputs.items():
            self.assertEqual(outputs[("abs", "abs")], value, key)
        self.assertEqual(0, outputs[("abs", "abs")][0], outputs[("abs", "abs")])

    def test_placeholder_validate_artifact_reports_undeclared(self) -> None:
        root, absolute = self._placeholder_workspace()
        policy = copy.deepcopy(materialize_artifact_cases(self.preparation)[0][0])
        policy["plan_candidate"] = dict(absolute, git_root="<NOPE>")
        path = root / "undeclared.json"
        path.write_text(json.dumps(policy), encoding="utf-8")
        stream = StringIO()
        with redirect_stdout(stream):
            code = self.producer.main(["validate-artifact", "--input", str(path)])
        self.assertEqual(1, code)
        self.assertEqual(["PATH_PLACEHOLDER_UNDECLARED"], json.loads(stream.getvalue())["errors"])

    def test_placeholder_completion_markdown_uses_contracted_root(self) -> None:
        _, absolute = self._placeholder_workspace()
        completion = copy.deepcopy(next(
            artifact
            for artifact, expected in materialize_artifact_cases(self.supervisor)
            if not expected and artifact["record_type"] == "completion_report"
        ))
        template = TEMPLATE_PATH.read_text(encoding="utf-8")
        completion["plan_candidate"] = dict(absolute)
        rendered = self.producer.render_completion_markdown(completion, template)
        self.assertIn("- Plan candidate: <CAND> @ ", rendered)
        self.assertNotIn(absolute["git_root"], rendered)
        # Outside a declaring workspace the absolute root is kept.
        completion["plan_candidate"] = dict(PLAN_CANDIDATE)
        rendered = self.producer.render_completion_markdown(completion, template)
        self.assertIn(f"- Plan candidate: {PLAN_CANDIDATE['git_root']} @ ", rendered)

    def test_v1_is_frozen_evidence_and_routes_to_legacy_runtime(self) -> None:
        v1_schema = load_json(V1_SCHEMA_PATH)
        self.assertEqual(
            "inhere-dev-standards://schema/inhere-run-supmode/supmode-reliability-artifacts/v1",
            v1_schema["$id"],
        )
        errors = self.validator.validate_reliability_artifact({"schema_version": "1.0.0"})
        self.assertEqual(1, len(errors))
        self.assertTrue(errors[0].startswith("LEGACY_RUNTIME_REQUIRED:"))
        legacy_version = ".".join(("0", "9", "0"))
        self.assertIn(f"runtime-release-{legacy_version}", errors[0])
        self.assertIn("b22857d6903ed01998665177184d4d607aa37331", errors[0])

    def test_v1_exports_and_cli_entries_are_absent(self) -> None:
        for name in FORBIDDEN_V1_EXPORTS:
            self.assertFalse(hasattr(self.producer, name), name)
        self.assertTrue(FORBIDDEN_V1_EXPORTS.isdisjoint(set(self.producer.__all__)))
        for command in (
            "legacy-v1-completion-report",
            "legacy-v1-validate-artifact",
            "legacy-v1-reliability-artifact",
        ):
            with self.subTest(command=command), redirect_stdout(StringIO()):
                with self.assertRaises(SystemExit):
                    self.producer.main([command])

    def test_unknown_mixed_duplicate_and_nonfinite_json_fail_closed(self) -> None:
        artifact = copy.deepcopy(materialize_artifact_cases(self.preparation)[0][0])
        artifact["schema_version"] = "3.0.0"
        self.assertEqual(
            ["ARTIFACT_SCHEMA_VERSION_UNSUPPORTED"],
            self.validator.validate_reliability_artifact(artifact),
        )
        artifact["schema_version"] = "2.0.0"
        artifact["plan_candidate"]["schema_version"] = "1.0.0"
        self.assertEqual(
            ["ARTIFACT_SCHEMA_VERSION_MIXED"],
            self.validator.validate_reliability_artifact(artifact),
        )
        with self.assertRaises(self.producer.ReliabilityError) as duplicate:
            self.producer.strict_json_loads('{"a":1,"a":2}')
        self.assertEqual("JSON_DUPLICATE_KEY", duplicate.exception.code)
        with self.assertRaises(self.producer.ReliabilityError) as nonfinite:
            self.producer.strict_json_loads('{"a":NaN}')
        self.assertEqual("JSON_NON_FINITE_NUMBER", nonfinite.exception.code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
