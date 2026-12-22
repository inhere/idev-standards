#!/usr/bin/env python3
"""Validate SUPMODE preflight artifacts and the owned template bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parents[3]
PLUGIN_SCRIPTS = PLUGIN_ROOT / "scripts"
if str(PLUGIN_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(PLUGIN_SCRIPTS))

import schema_validator
import git_candidate_revision
import path_placeholders
from schema_validator import SchemaValidationError

if Path(git_candidate_revision.__file__).resolve() != (PLUGIN_SCRIPTS / "git_candidate_revision.py").resolve():
    raise RuntimeError("git candidate revision proof origin mismatch")

EXPECTED = {"plan-checking", "decision-log", "stage-result", "blocker-report", "completion-report"}
AUTHORITY_ACTIONS = (
    "edit", "commit", "push", "deploy", "database-mutation", "external-messaging", "hardware"
)
SECTION_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
BLOCKER_RECORD_RE = re.compile(r"```json blocker-record\s*\n(.*?)\n```", re.DOTALL)
SECTION_ALIASES = {
    "Authority ledger": ("Authority ledger", "授权账本"),
    "Dependencies and environment": ("Dependencies and environment", "依赖与环境"),
    "Fail-closed checks": ("Fail-closed checks", "Fail-closed 检查"),
    "Blocking issues": ("Blocking issues", "阻断项"),
}
FIELD_ALIASES = {
    "Outcome": ("Outcome", "结论"),
    "Current explicit execution request": ("Current explicit execution request", "当前明确执行请求"),
    "Approval evidence": ("Approval evidence", "批准证据"),
    "Plan and revision": ("Plan candidate", "计划候选", "Plan and revision", "计划及 revision"),
    "Run ID": ("Run ID", "运行 ID"),
    "Standards fingerprint": ("Standards fingerprint", "规范指纹"),
    "Repository/worktree state": ("Repository/worktree state", "仓库/工作树状态"),
    "Preparation manifest": ("Preparation record", "Preparation manifest", "Preparation Manifest"),
    "Readiness receipt": ("Readiness record", "Readiness receipt", "Readiness Receipt"),
    "Readiness freshness": ("Readiness freshness", "Readiness Freshness"),
    "Execution authority receipt": ("Execution authority record", "Execution authority receipt", "Execution Authority Receipt"),
    "Context usage percent": ("Context usage percent", "上下文使用率"),
    "Context guidance": ("Context guidance", "上下文建议"),
    "Severe blocker status": ("Severe blocker status", "严重阻断状态"),
}
V2_SCHEMA = PLUGIN_ROOT / "schemas" / "supmode-reliability-artifacts-v2.schema.json"
REFERENCE_BEARING_RECORD_TYPES = {
    "readiness_receipt",
    "action_authority_coverage_receipt",
    "supmode_entry_gate_receipt",
}
OPTIONAL_PREPARATION_RECORD_FIELDS = (
    "Preparation manifest",
    "Readiness receipt",
    "Execution authority receipt",
)
OPTIONAL_PREPARATION_FIELDS = OPTIONAL_PREPARATION_RECORD_FIELDS + ("Readiness freshness",)
HOST_GUARDRAIL_REQUIRED_FIELDS = {
    "applicable", "product_status", "consumer_status", "first_failure_layer",
    "first_failure_code", "retry_class", "same_class_attempt_count",
    "offline_corrective_status", "targeted_successor_count", "next_action",
}
HOST_FAILURE_LAYERS = {"product", "consumer", "aggregation", "lifecycle-persistence"}
HOST_STATUSES = {"PASS", "FAIL", "NOT_RUN"}
HOST_CORRECTIVE_STATUSES = {"NOT_RUN", "UNAVAILABLE", "PASS", "FAIL"}
HOST_NEXT_ACTIONS = {"OFFLINE_CORRECTIVE", "TARGETED_SUCCESSOR", "STOP", "COMPLETE"}
HOST_RETRY_CLASS_RE = re.compile(
    r"^layer=(product|consumer|aggregation|lifecycle-persistence);"
    r"code=([^;=]+);producer=([^;=]+);consumer=([^;=]+)$"
)
HOST_PRIVATE_OPERATIONS = {
    "PRODUCER_PRIVATE_OPERATION", "PRODUCER_SCRATCH", "TYPED_BUNDLE_COPY",
    "PATH_REWRITE", "SLEEP_POLL", "IDENTITY_RECOMPUTE", "HASH_RECOMPUTE",
}


def _strict_json_loads(raw: str) -> object:
    def reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate key: {key}")
            result[key] = value
        return result

    return json.loads(raw, object_pairs_hook=reject_duplicate_keys)


def _schema_versions(value: object) -> set[str]:
    versions: set[str] = set()
    if isinstance(value, dict):
        version = value.get("schema_version")
        if isinstance(version, str):
            versions.add(version)
        for child in value.values():
            versions.update(_schema_versions(child))
    elif isinstance(value, list):
        for child in value:
            versions.update(_schema_versions(child))
    return versions


def _validate_local_defs_schema(instance: object, schema_path: Path, name: str) -> None:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    definitions = schema.get("$defs")
    if not isinstance(definitions, dict):
        raise SchemaValidationError("$schema", "local definitions are missing")
    active: set[str] = set()

    def expand(node: object) -> object:
        if isinstance(node, list):
            return [expand(item) for item in node]
        if not isinstance(node, dict):
            return node
        reference = node.get("$ref")
        if reference is not None:
            prefix = "#/$defs/"
            if set(node) != {"$ref"} or not isinstance(reference, str) or not reference.startswith(prefix):
                raise SchemaValidationError("$schema", f"unsupported local reference: {reference}")
            definition = reference[len(prefix):]
            if definition not in definitions or definition in active:
                raise SchemaValidationError("$schema", f"missing or cyclic definition: {definition}")
            active.add(definition)
            result = expand(definitions[definition])
            active.remove(definition)
            return result
        return {key: expand(value) for key, value in node.items() if key != "$defs"}

    schema_validator._validate(instance, expand(schema), name, schema_path)


def _canonical_digest(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def event_digest_v2(event: dict[str, object]) -> str:
    return _canonical_digest({key: value for key, value in event.items() if key != "event_sha256"})


def validation_cache_key_v2(receipt: dict[str, object]) -> str:
    return _canonical_digest({
        key: receipt[key]
        for key in ("tier", "input_hashes", "environment", "tool", "provider_freshness", "trust_domain")
    })


def _parse_timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _is_repo_relative_path_v2(value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False
    return not (
        value.startswith("/")
        or re.match(r"^[A-Za-z]:", value)
        or "\\" in value
        or ":" in value
        or "//" in value
        or any(part in {"", ".", ".."} for part in value.split("/"))
    )


def _git_plan_candidate_proof_v2(candidate: object) -> tuple[object, list[str]]:
    direct = {
        "CANDIDATE_INVALID": "PLAN_GIT_CANDIDATE_INVALID",
        "SUBJECT_PATH_INVALID": "PLAN_GIT_SUBJECT_PATH_INVALID",
        "ROOT_INVALID": "PLAN_GIT_ROOT_INVALID",
        "COMMIT_NOT_FOUND": "PLAN_GIT_COMMIT_NOT_FOUND",
        "SUBJECT_NOT_FOUND": "PLAN_GIT_SUBJECT_NOT_FOUND",
        "DOCUMENT_KIND_INVALID": "PLAN_GIT_DOCUMENT_KIND_INVALID",
        "REGISTRY_INVALID": "PLAN_GIT_COMPATIBILITY_POLICY_INVALID",
        "GIT_IO": "PLAN_GIT_CANDIDATE_GIT_UNAVAILABLE",
    }
    mismatch = {
        "STATUS_MISSING_OR_AMBIGUOUS",
        "REVISION_INVALID",
        "REVISION_MISMATCH",
        "TEMPLATE_METADATA_INVALID",
        "REVISION_TABLE_INVALID",
        "CANDIDATE_NOT_REGISTERED",
        "SUBJECT_BLOB_MISMATCH",
    }
    try:
        proof = git_candidate_revision.validate_candidate(candidate, {"plan"}, PLUGIN_ROOT)
    except Exception:
        return None, ["PLAN_GIT_CANDIDATE_VALIDATION_INTERNAL_ERROR"]
    if proof.ok:
        valid_success = (
            proof.code == "OK"
            and proof.proof_mode in git_candidate_revision.PROOF_MODES
            and proof.document_kind == "plan"
            and isinstance(proof.canonical_revision, str)
            and isinstance(proof.subject_blob_oid, str)
        )
        return (proof, []) if valid_success else (
            None, ["PLAN_GIT_CANDIDATE_VALIDATION_INTERNAL_ERROR"]
        )
    if proof.code in direct:
        return None, [direct[proof.code]]
    if proof.code in mismatch:
        return None, ["PLAN_GIT_DOCUMENT_REVISION_MISMATCH"]
    detail = getattr(proof, "detail", None)
    if isinstance(detail, str) and detail:
        return None, [f"PLAN_GIT_CANDIDATE_VALIDATION_INTERNAL_ERROR: {detail}"]
    return None, ["PLAN_GIT_CANDIDATE_VALIDATION_INTERNAL_ERROR"]


def _validate_git_plan_candidate_v2(candidate: object) -> list[str]:
    return _git_plan_candidate_proof_v2(candidate)[1]


def _plan_external_action_applicability_v2(proof: object) -> tuple[str | None, list[str]]:
    git_root = getattr(proof, "git_root", None)
    subject_blob_oid = getattr(proof, "subject_blob_oid", None)
    if not isinstance(git_root, str) or not isinstance(subject_blob_oid, str):
        return None, ["PLAN_GIT_CANDIDATE_VALIDATION_INTERNAL_ERROR"]
    try:
        result = subprocess.run(
            ["git", "-C", git_root, "cat-file", "blob", subject_blob_oid],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None, ["PLAN_GIT_CANDIDATE_GIT_UNAVAILABLE"]
    if result.returncode != 0:
        return None, ["PLAN_GIT_SUBJECT_NOT_FOUND"]
    scope = None
    section_pattern = re.compile(
        r"^##\s+(.+?)\s*$([\s\S]*?)(?=^#{1,2}\s+|\Z)", re.MULTILINE
    )
    for match in section_pattern.finditer(_without_fenced_blocks(result.stdout)):
        heading = match.group(1).strip().lower()
        if heading in {"scope", "范围"} or heading.startswith("scope") or heading.startswith("范围"):
            scope = match.group(2)
            break
    if scope is None:
        return None, ["PLAN_EXTERNAL_ACTION_APPLICABILITY_MISSING"]
    values = re.findall(r"host_or_non_offline_action\s*=\s*([^\s`。；;,|]+)", scope)
    if not values:
        return None, ["PLAN_EXTERNAL_ACTION_APPLICABILITY_MISSING"]
    if len(values) != 1 or values[0] not in {"NOT_APPLICABLE", "REQUIRED"}:
        return None, ["PLAN_EXTERNAL_ACTION_APPLICABILITY_INVALID"]
    return values[0], []


def _validate_completion_report_v2(artifact: dict[str, object], proof: object) -> list[str]:
    applicability, errors = _plan_external_action_applicability_v2(proof)
    if errors:
        # Historical completion records without a host projection remain
        # readable; once a caller supplies host evidence, the approved-plan
        # declaration becomes mandatory and is fail-closed.
        validation = artifact.get("validation")
        has_host_projection = isinstance(validation, dict) and "host_guardrail" in validation
        if not has_host_projection and set(errors) <= {
            "PLAN_EXTERNAL_ACTION_APPLICABILITY_MISSING",
            "PLAN_EXTERNAL_ACTION_APPLICABILITY_INVALID",
        }:
            return []
        return errors
    validation = artifact.get("validation")
    if not isinstance(validation, dict):
        return ["HOST_GUARDRAIL_FIELDS_INVALID"]
    guardrail = validation.get("host_guardrail")
    if applicability == "NOT_APPLICABLE":
        if guardrail is None or guardrail == {"applicable": False}:
            return []
        return ["HOST_GUARDRAIL_APPLICABILITY_MISMATCH"]
    if not isinstance(guardrail, dict):
        return ["HOST_GUARDRAIL_FIELDS_MISSING"]
    result: list[str] = []
    if guardrail.get("applicable") is not True:
        result.append("HOST_GUARDRAIL_APPLICABILITY_MISMATCH")
    missing = HOST_GUARDRAIL_REQUIRED_FIELDS - set(guardrail)
    if missing:
        result.append("HOST_GUARDRAIL_FIELDS_MISSING")
        return sorted(set(result))
    allowed = HOST_GUARDRAIL_REQUIRED_FIELDS | {
        "consumer_private_operations", "proven_gap_capability_ids",
    }
    if set(guardrail) - allowed:
        result.append("HOST_GUARDRAIL_FIELDS_INVALID")
    layer = guardrail.get("first_failure_layer")
    code = guardrail.get("first_failure_code")
    retry_class = guardrail.get("retry_class")
    retry_match = HOST_RETRY_CLASS_RE.fullmatch(retry_class) if isinstance(retry_class, str) else None
    if (
        guardrail.get("product_status") not in HOST_STATUSES
        or guardrail.get("consumer_status") not in HOST_STATUSES
        or layer not in HOST_FAILURE_LAYERS
        or not isinstance(code, str) or not code.strip()
        or retry_match is None
        or retry_match.group(1) != layer
        or retry_match.group(2) != code
        or "attempt" in str(retry_class).lower()
        or not isinstance(guardrail.get("same_class_attempt_count"), int)
        or isinstance(guardrail.get("same_class_attempt_count"), bool)
        or guardrail.get("same_class_attempt_count", 0) < 1
        or guardrail.get("offline_corrective_status") not in HOST_CORRECTIVE_STATUSES
        or not isinstance(guardrail.get("targeted_successor_count"), int)
        or isinstance(guardrail.get("targeted_successor_count"), bool)
        or not 0 <= guardrail.get("targeted_successor_count", -1) <= 1
        or guardrail.get("next_action") not in HOST_NEXT_ACTIONS
    ):
        result.append("HOST_GUARDRAIL_FIELDS_INVALID")
    if guardrail.get("product_status") == "PASS" and guardrail.get("consumer_status") == "FAIL" and layer != "consumer":
        result.append("HOST_GUARDRAIL_FIELDS_INVALID")
    attempts = guardrail.get("same_class_attempt_count")
    corrective = guardrail.get("offline_corrective_status")
    next_action = guardrail.get("next_action")
    successors = guardrail.get("targeted_successor_count")
    if isinstance(attempts, int) and not isinstance(attempts, bool) and attempts >= 2 and next_action != "STOP":
        result.append("HOST_GUARDRAIL_FIELDS_INVALID")
    elif corrective in {"NOT_RUN", "UNAVAILABLE"} and next_action != "OFFLINE_CORRECTIVE":
        result.append("HOST_GUARDRAIL_FIELDS_INVALID")
    elif corrective == "PASS" and next_action == "TARGETED_SUCCESSOR" and successors != 1:
        result.append("HOST_GUARDRAIL_FIELDS_INVALID")
    operations = guardrail.get("consumer_private_operations", [])
    gaps = guardrail.get("proven_gap_capability_ids", [])
    if (
        not isinstance(operations, list)
        or not all(item in HOST_PRIVATE_OPERATIONS for item in operations)
        or not isinstance(gaps, list)
        or not all(isinstance(item, str) and re.fullmatch(r"CAP-[0-9]{2}", item) for item in gaps)
    ):
        result.append("HOST_GUARDRAIL_FIELDS_INVALID")
    elif operations and not gaps:
        result.extend(["CAPABILITY_REUSE_UNPROVEN", "CORE_BLOCKING"])
    return sorted(set(result))


def _validate_freshness_v2(artifact: dict[str, object], now: str | None) -> list[str]:
    if "expires_at" not in artifact:
        return []
    created_at = _parse_timestamp(artifact.get("created_at"))
    expires_at = _parse_timestamp(artifact.get("expires_at"))
    observed_now = _parse_timestamp(now) if now else datetime.now(timezone.utc)
    if created_at is None or expires_at is None or observed_now is None or created_at >= expires_at:
        return ["RECORD_FRESHNESS_INVALID"]
    return ["RECORD_EXPIRED"] if observed_now >= expires_at else []


def _validate_action_policy_v2(artifact: dict[str, object]) -> list[str]:
    errors: list[str] = []
    actions = artifact.get("actions", [])
    identifiers = [item.get("action_id") for item in actions if isinstance(item, dict)]
    if len(identifiers) != len(set(identifiers)):
        errors.append("ACTION_ID_DUPLICATE")
    for action in actions:
        if not isinstance(action, dict):
            continue
        if action.get("authority_kind") == "NO_ACTION_AUTHORITY_REQUIRED" and action.get("action_class") != "OBSERVATION":
            errors.append("ACTION_AUTHORITY_REQUIRED")
    return errors


def _validate_run_ledger_entry_v2(artifact: dict[str, object]) -> list[str]:
    return ["RUN_LEDGER_CAS_CONFLICT"] if artifact.get("expected_revision") != artifact.get("revision", 0) - 1 else []


def _validate_authority_coverage_v2(artifact: dict[str, object], now: str | None) -> list[str]:
    errors = _validate_freshness_v2(artifact, now)
    required = set(artifact.get("required_action_ids", []))
    observations = set(artifact.get("observation_action_ids", []))
    receipts = artifact.get("authority_receipts", [])
    receipt_ids: list[object] = []
    covered: list[object] = []
    if isinstance(receipts, list):
        for receipt in receipts:
            if not isinstance(receipt, dict):
                continue
            receipt_ids.append(receipt.get("receipt_id"))
            covered.append(receipt.get("action_id"))
            errors.extend(_validate_freshness_v2(receipt, now))
    if len(receipt_ids) != len(set(receipt_ids)) or len(covered) != len(set(covered)):
        errors.append("ACTION_AUTHORITY_DUPLICATE")
    if set(covered) != required or required & observations:
        errors.append("ACTION_AUTHORITY_COVERAGE_INVALID")
    return errors


def _validate_preparation_manifest_v2(artifact: dict[str, object], now: str | None) -> list[str]:
    errors: list[str] = []
    observed_now = _parse_timestamp(now) if now else datetime.now(timezone.utc)
    receipt_ids: list[object] = []
    for item in artifact.get("items", []):
        if not isinstance(item, dict):
            continue
        receipt_ids.append(item.get("receipt_id"))
        expires_at = _parse_timestamp(item.get("expires_at"))
        if observed_now is None or expires_at is None:
            errors.append("PREPARATION_ITEM_FRESHNESS_INVALID")
        elif observed_now >= expires_at:
            errors.append("PREPARATION_ITEM_EXPIRED")
    if len(receipt_ids) != len(set(receipt_ids)):
        errors.append("PREPARATION_ITEM_RECEIPT_DUPLICATE")
    return errors


def _validate_entry_gate_v2(artifact: dict[str, object]) -> list[str]:
    if artifact.get("status") != "PASS":
        return []
    errors: list[str] = []
    if artifact.get("current_explicit_execution_request") is not True:
        errors.append("CURRENT_EXECUTION_REQUEST_REQUIRED")
    if artifact.get("preflight_status") != "PASS":
        errors.append("PREFLIGHT_PASS_REQUIRED")
    return errors


def _validate_run_event_v2(artifact: dict[str, object]) -> list[str]:
    return ["RUN_EVENT_TAMPERED"] if artifact.get("event_sha256") != event_digest_v2(artifact) else []


def _validate_validation_receipt_v2(artifact: dict[str, object], now: str | None) -> list[str]:
    errors = _validate_freshness_v2(artifact, now)
    if artifact.get("cache_key") != validation_cache_key_v2(artifact):
        errors.append("VALIDATION_CACHE_INPUT_DRIFT")
    return errors


def _same_plan_candidate(actual: object, expected: object) -> bool:
    if not isinstance(actual, dict) or not isinstance(expected, dict):
        return actual == expected
    if set(actual) != set(expected):
        return False
    for key in actual:
        if key == "git_root":
            left, right = actual[key], expected[key]
            if not isinstance(left, str) or not isinstance(right, str):
                return False
            left_path, right_path = Path(left), Path(right)
            if (
                left.startswith("<")
                or right.startswith("<")
                or not left_path.is_absolute()
                or not right_path.is_absolute()
            ):
                if left != right:
                    return False
            elif not git_candidate_revision._same_path(
                left_path.resolve(strict=False), right_path.resolve(strict=False)
            ):
                return False
        elif actual[key] != expected[key]:
            return False
    return True


def _validate_reliability_artifact_v2(
    artifact: dict[str, object],
    *,
    expected_plan_candidate: dict[str, object] | None = None,
    expected_run_id: str | None = None,
    now: str | None = None,
    reference_context: dict[tuple[object, object, object], dict[str, object]] | None = None,
) -> list[str]:
    try:
        _validate_local_defs_schema(artifact, V2_SCHEMA, "supmode_reliability_artifact_v2")
    except (OSError, json.JSONDecodeError, SchemaValidationError) as exc:
        return [f"ARTIFACT_SCHEMA_V2_INVALID: {exc}"]
    errors: list[str] = []
    candidate_proof, candidate_errors = _git_plan_candidate_proof_v2(
        artifact.get("plan_candidate")
    )
    errors.extend(candidate_errors)
    if expected_plan_candidate is None:
        errors.append("EXPECTED_PLAN_CANDIDATE_REQUIRED")
    elif not _same_plan_candidate(artifact.get("plan_candidate"), expected_plan_candidate):
        errors.append("PLAN_CANDIDATE_DRIFT")
    if expected_run_id is None:
        errors.append("EXPECTED_RUN_ID_REQUIRED")
    elif artifact.get("run_id") != expected_run_id:
        errors.append("CROSS_RUN_RECORD")
    record_type = artifact.get("record_type")
    if record_type in REFERENCE_BEARING_RECORD_TYPES and reference_context is None:
        errors.append("REFERENCE_CONTEXT_REQUIRED")
    if record_type == "action_policy":
        errors.extend(_validate_action_policy_v2(artifact))
    elif record_type == "run_ledger_entry":
        errors.extend(_validate_run_ledger_entry_v2(artifact))
    elif record_type == "readiness_receipt":
        errors.extend(_validate_freshness_v2(artifact, now))
    elif record_type == "preparation_manifest":
        errors.extend(_validate_preparation_manifest_v2(artifact, now))
    elif record_type == "action_authority_coverage_receipt":
        errors.extend(_validate_authority_coverage_v2(artifact, now))
    elif record_type == "supmode_entry_gate_receipt":
        errors.extend(_validate_entry_gate_v2(artifact))
    elif record_type == "run_event":
        errors.extend(_validate_run_event_v2(artifact))
    elif record_type == "validation_receipt":
        errors.extend(_validate_validation_receipt_v2(artifact, now))
    elif record_type == "completion_report" and candidate_proof is not None:
        errors.extend(_validate_completion_report_v2(artifact, candidate_proof))
    return sorted(set(errors))


def validate_reliability_artifact(
    artifact: dict[str, object],
    *,
    expected_plan_candidate: dict[str, object] | None = None,
    expected_run_id: str | None = None,
    now: str | None = None,
) -> list[str]:
    versions = _schema_versions(artifact)
    if len(versions) > 1:
        return ["ARTIFACT_SCHEMA_VERSION_MIXED"]
    version = artifact.get("schema_version")
    if version == "2.0.0":
        return _validate_reliability_artifact_v2(
            artifact,
            expected_plan_candidate=expected_plan_candidate,
            expected_run_id=expected_run_id,
            now=now,
        )
    return ["ARTIFACT_SCHEMA_VERSION_UNSUPPORTED"]


def validate_reliability_artifact_set_v2(
    artifacts: list[dict[str, object]], *, expected_plan_candidate: dict[str, object] | None = None,
    expected_run_id: str | None = None, now: str | None = None
) -> list[str]:
    if not artifacts:
        return ["ARTIFACT_SET_EMPTY"]
    errors: list[str] = []
    if expected_plan_candidate is None:
        errors.append("EXPECTED_PLAN_CANDIDATE_REQUIRED")
    else:
        errors.extend(_validate_git_plan_candidate_v2(expected_plan_candidate))
    if expected_run_id is None:
        errors.append("EXPECTED_RUN_ID_REQUIRED")
    records = {
        (item.get("record_type"), item.get("record_id"), item.get("revision")): item
        for item in artifacts
    }
    identities: list[tuple[object, object, object]] = []
    for artifact in artifacts:
        versions = _schema_versions(artifact)
        if len(versions) > 1:
            errors.append("ARTIFACT_SCHEMA_VERSION_MIXED")
        elif artifact.get("schema_version") != "2.0.0":
            errors.append("ARTIFACT_SCHEMA_VERSION_UNSUPPORTED")
        else:
            errors.extend(_validate_reliability_artifact_v2(
                artifact,
                expected_plan_candidate=expected_plan_candidate,
                expected_run_id=expected_run_id,
                now=now,
                reference_context=records,
            ))
        identities.append((artifact.get("record_type"), artifact.get("record_id"), artifact.get("revision")))
    if len(identities) != len(set(identities)):
        errors.append("RECORD_IDENTITY_REPLAY")

    for coverage_receipt in (
        item for item in artifacts
        if item.get("record_type") == "action_authority_coverage_receipt"
    ):
        policy = records.get((
            "action_policy",
            coverage_receipt.get("action_policy_record_id"),
            coverage_receipt.get("action_policy_revision"),
        ))
        if not isinstance(policy, dict):
            errors.append("ACTION_POLICY_REFERENCE_INVALID")
            continue
        actions = {
            action.get("action_id"): action
            for action in policy.get("actions", [])
            if isinstance(action, dict)
        }
        expected_required = {
            action_id for action_id, action in actions.items()
            if action.get("allowed") is True
            and action.get("authority_kind") != "NO_ACTION_AUTHORITY_REQUIRED"
        }
        expected_observations = {
            action_id for action_id, action in actions.items()
            if action.get("allowed") is True
            and action.get("authority_kind") == "NO_ACTION_AUTHORITY_REQUIRED"
        }
        if (
            set(coverage_receipt.get("required_action_ids", [])) != expected_required
            or set(coverage_receipt.get("observation_action_ids", [])) != expected_observations
        ):
            errors.append("ACTION_AUTHORITY_COVERAGE_INVALID")
        for receipt in coverage_receipt.get("authority_receipts", []):
            if not isinstance(receipt, dict):
                continue
            action = actions.get(receipt.get("action_id"))
            if not isinstance(action, dict):
                errors.append("ACTION_AUTHORITY_COVERAGE_INVALID")
                continue
            if receipt.get("exact_target") != action.get("exact_target"):
                errors.append("ACTION_AUTHORITY_TARGET_MISMATCH")
            if receipt.get("authority_kind") != action.get("authority_kind"):
                errors.append("ACTION_AUTHORITY_KIND_MISMATCH")
            if receipt.get("provider") != action.get("provider"):
                errors.append("ACTION_AUTHORITY_PROVIDER_MISMATCH")

    for readiness in (
        item for item in artifacts if item.get("record_type") == "readiness_receipt"
    ):
        preparation = records.get((
            "preparation_manifest",
            readiness.get("preparation_record_id"),
            readiness.get("preparation_revision"),
        ))
        if not isinstance(preparation, dict):
            errors.append("READINESS_PREPARATION_REFERENCE_INVALID")
            continue
        items = [item for item in preparation.get("items", []) if isinstance(item, dict)]
        expected_receipts = {item.get("receipt_id") for item in items}
        if set(readiness.get("item_receipt_ids", [])) != expected_receipts:
            errors.append("READINESS_ITEM_COVERAGE_INVALID")
        if any(item.get("status") != "READY" for item in items):
            errors.append("READINESS_PREPARATION_NOT_READY")

    for entry in (
        item for item in artifacts
        if item.get("record_type") == "supmode_entry_gate_receipt" and item.get("status") == "PASS"
    ):
        readiness = records.get((
            "readiness_receipt", entry.get("readiness_record_id"), entry.get("readiness_revision")
        ))
        authority = records.get((
            "action_authority_coverage_receipt", entry.get("authority_record_id"), entry.get("authority_revision")
        ))
        if (
            not isinstance(readiness, dict)
            or readiness.get("status") != "READY"
            or _validate_freshness_v2(readiness, now)
            or not isinstance(authority, dict)
            or authority.get("status") != "PASS"
            or _validate_freshness_v2(authority, now)
        ):
            errors.append("SUPMODE_ENTRY_GATE_DEPENDENCY_INVALID")

    events = sorted(
        (item for item in artifacts if item.get("record_type") == "run_event"),
        key=lambda item: int(item.get("revision", 0)),
    )
    idempotency_keys = [item.get("idempotency_key") for item in events]
    if len(idempotency_keys) != len(set(idempotency_keys)):
        errors.append("RUN_EVENT_REPLAY")
    for index, event in enumerate(events):
        expected_revision = index + 1
        expected_previous = None if index == 0 else events[index - 1].get("event_sha256")
        if event.get("revision") != expected_revision or event.get("previous_event_sha256") != expected_previous:
            errors.append("RUN_EVENT_CHAIN_INVALID")

    ledgers: dict[object, list[dict[str, object]]] = {}
    for artifact in artifacts:
        if artifact.get("record_type") == "run_ledger_entry":
            ledgers.setdefault(artifact.get("record_id"), []).append(artifact)
    for revisions in ledgers.values():
        ordered = sorted(revisions, key=lambda item: int(item.get("revision", 0)))
        for index, entry in enumerate(ordered):
            if entry.get("revision") != index + 1 or entry.get("expected_revision") != index:
                errors.append("RUN_LEDGER_CAS_CONFLICT")

    # A retry class is candidate/run scoped, not completion-record scoped.  A
    # later completion revision must therefore carry forward a strictly newer
    # count; otherwise a producer could reset the count to one and bypass the
    # same-class STOP rule while every individual record still looks valid.
    retry_history: dict[tuple[object, object, str], list[tuple[int, object, int]]] = {}
    for artifact in artifacts:
        if artifact.get("record_type") != "completion_report":
            continue
        validation = artifact.get("validation")
        guardrail = validation.get("host_guardrail") if isinstance(validation, dict) else None
        if not isinstance(guardrail, dict) or guardrail.get("applicable") is not True:
            continue
        retry_class = guardrail.get("retry_class")
        count = guardrail.get("same_class_attempt_count")
        revision = artifact.get("revision")
        if not isinstance(retry_class, str) or not isinstance(count, int) or isinstance(count, bool):
            continue
        if not isinstance(revision, int) or isinstance(revision, bool):
            continue
        candidate = artifact.get("plan_candidate")
        candidate_key = json.dumps(candidate, sort_keys=True, ensure_ascii=False) if isinstance(candidate, dict) else str(candidate)
        retry_history.setdefault((candidate_key, artifact.get("run_id"), retry_class), []).append(
            (revision, artifact.get("record_id"), count)
        )
    for attempts in retry_history.values():
        ordered = sorted(attempts)
        for (_, previous_record, previous_count), (_, current_record, current_count) in zip(
            ordered, ordered[1:]
        ):
            if current_record != previous_record and current_count <= previous_count:
                errors.append("HOST_GUARDRAIL_RETRY_COUNT_RESET")
                break
    return sorted(set(errors))


def _labels_pattern(labels: tuple[str, ...]) -> str:
    return "(?:" + "|".join(re.escape(label) for label in labels) + ")"


def _without_fenced_blocks(text: str) -> str:
    """Drop fenced code block contents so quoted examples are not counted."""
    lines: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if fence is None and (stripped.startswith("```") or stripped.startswith("~~~")):
            fence = stripped[:3]
            continue
        if fence is not None:
            if stripped.startswith(fence):
                fence = None
            continue
        lines.append(line)
    return "\n".join(lines)


def _singleton_fields(
    text: str,
    errors: list[str],
    *,
    allow_omitted_preparation: bool = False,
) -> dict[str, str]:
    text = _without_fenced_blocks(text)
    raw_matches: dict[str, list[str]] = {}
    for field, aliases in FIELD_ALIASES.items():
        raw_matches[field] = re.findall(
            # [ \t] rather than \s: \s matches the newline, so an empty value
            # would silently capture the next line as its value.
            rf"^-[ \t]*{_labels_pattern(aliases)}:[ \t]*(.*?)[ \t]*$",
            text,
            re.IGNORECASE | re.MULTILINE,
        )
    omit_preparation = (
        allow_omitted_preparation
        and all(not raw_matches[field] for field in OPTIONAL_PREPARATION_RECORD_FIELDS)
    )
    values: dict[str, str] = {}
    for field, matches in raw_matches.items():
        if field in OPTIONAL_PREPARATION_FIELDS and omit_preparation and not matches:
            values[field] = "PASS" if field == "Readiness freshness" else "NOT_REQUIRED"
            continue
        if len(matches) != 1:
            errors.append(f"SINGLETON_FIELD_COUNT_INVALID: {field}: count={len(matches)}")
            continue
        values[field] = matches[0].strip()
    return values


def _section(text: str, heading: str, errors: list[str]) -> str | None:
    headings = SECTION_ALIASES.get(heading, (heading,))
    matches = list(re.finditer(
        rf"^##\s+{_labels_pattern(headings)}\s*$\n(?P<body>.*?)(?=^##\s+|\Z)",
        text,
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    ))
    if len(matches) != 1:
        errors.append(f"SECTION_COUNT_INVALID: {heading}: count={len(matches)}")
        return None
    return matches[0].group("body").strip()


def _load_blocker_record(raw: str, errors: list[str], index: int) -> dict[str, object] | None:
    def reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate key: {key}")
            result[key] = value
        return result

    try:
        value = json.loads(raw, object_pairs_hook=reject_duplicate_keys)
    except (json.JSONDecodeError, ValueError) as exc:
        errors.append(f"BLOCKER_RECORD_INVALID_JSON: index={index}: {exc}")
        return None
    if not isinstance(value, dict):
        errors.append(f"BLOCKER_RECORD_NOT_OBJECT: index={index}")
        return None
    return value


def _nonempty_string(record: dict[str, object], key: str) -> bool:
    return isinstance(record.get(key), str) and bool(str(record[key]).strip())


def _validate_blockers(body: str | None, status: str | None, errors: list[str]) -> None:
    if body is None:
        return
    if status == "none":
        if not re.fullmatch(r"-\s*none\s*", body, re.IGNORECASE):
            errors.append("BLOCKING_ISSUES_NOT_NONE")
        return
    if status not in {"resolved", "approved-safe-workaround"}:
        return

    raw_records = BLOCKER_RECORD_RE.findall(body)
    remainder = BLOCKER_RECORD_RE.sub("", body).strip()
    if not raw_records or remainder:
        errors.append("BLOCKER_RECORD_STRUCTURE_INVALID")
        return
    records = [
        record for index, raw in enumerate(raw_records, start=1)
        if (record := _load_blocker_record(raw, errors, index)) is not None
    ]
    seen_ids: set[str] = set()
    allowed = {
        "blocker_id", "disposition", "resolution_or_workaround", "rationale", "why_safe",
        "approved_by", "approval_evidence", "reference", "resolution_evidence",
    }
    for index, record in enumerate(records, start=1):
        unknown = sorted(set(record) - allowed)
        if unknown:
            errors.append(f"BLOCKER_RECORD_UNKNOWN_FIELDS: index={index}: {unknown}")
        blocker_id = record.get("blocker_id")
        if not isinstance(blocker_id, str) or not blocker_id.strip():
            errors.append(f"BLOCKER_RECORD_FIELD_MISSING: index={index}: blocker_id")
        elif blocker_id in seen_ids:
            errors.append(f"BLOCKER_ID_DUPLICATE: {blocker_id}")
        else:
            seen_ids.add(blocker_id)
        if record.get("disposition") != status:
            errors.append(f"BLOCKER_DISPOSITION_MISMATCH: index={index}")
        if not _nonempty_string(record, "resolution_or_workaround"):
            errors.append(f"BLOCKER_RECORD_FIELD_MISSING: index={index}: resolution_or_workaround")
        rationale_keys = [key for key in ("rationale", "why_safe") if _nonempty_string(record, key)]
        if len(rationale_keys) != 1:
            errors.append(f"BLOCKER_RATIONALE_FIELD_COUNT_INVALID: index={index}: count={len(rationale_keys)}")
        if status == "resolved":
            if not _nonempty_string(record, "resolution_evidence"):
                errors.append(f"BLOCKER_RECORD_FIELD_MISSING: index={index}: resolution_evidence")
            forbidden = [key for key in ("approved_by", "approval_evidence", "reference") if key in record]
            if forbidden:
                errors.append(f"BLOCKER_RECORD_FIELDS_NOT_APPLICABLE: index={index}: {forbidden}")
        else:
            if not _nonempty_string(record, "why_safe") or "rationale" in record:
                errors.append(f"BLOCKER_WHY_SAFE_REQUIRED: index={index}")
            if not _nonempty_string(record, "approved_by"):
                errors.append(f"BLOCKER_RECORD_FIELD_MISSING: index={index}: approved_by")
            approval_keys = [key for key in ("approval_evidence", "reference") if _nonempty_string(record, key)]
            if len(approval_keys) != 1:
                errors.append(f"BLOCKER_APPROVAL_FIELD_COUNT_INVALID: index={index}: count={len(approval_keys)}")
            if "resolution_evidence" in record:
                errors.append(f"BLOCKER_RECORD_FIELDS_NOT_APPLICABLE: index={index}: ['resolution_evidence']")


def _check_result_section(name: str, body: str | None, errors: list[str]) -> None:
    if body is None:
        errors.append(f"REQUIRED_SECTION_MISSING: {name}")
        return
    rows = re.findall(r"^-\s*\[(PASS|WARN|FAIL)\]\s+(.+)$", body, re.IGNORECASE | re.MULTILINE)
    if not rows:
        errors.append(f"STRUCTURED_CHECK_MISSING: {name}")
        return
    for status, detail in rows:
        if status.upper() == "FAIL":
            errors.append(f"FAILED_CHECK_PRESENT: {name}")
        if not re.search(r"[—–:：]| - ", detail):
            errors.append(f"CHECK_EVIDENCE_MISSING: {name}")
        if status.upper() == "WARN" and not re.search(r"(?i)rationale|non[- ]blocking|原因|理由", detail):
            errors.append(f"WARN_RATIONALE_MISSING: {name}")


def _validate_preflight_record_set(
    fields: dict[str, str],
    plan_candidate: object,
    reliability_artifacts: list[dict[str, object]] | None,
    now: str | None,
) -> list[str]:
    references = {
        "Preparation manifest": "preparation_manifest",
        "Readiness receipt": "readiness_receipt",
        "Execution authority receipt": "action_authority_coverage_receipt",
    }
    requested = {
        field: value
        for field, value in ((field, fields.get(field, "")) for field in references)
        if value != "NOT_REQUIRED"
    }
    if not requested and reliability_artifacts is None:
        return []
    if reliability_artifacts is None:
        return ["RELIABILITY_ARTIFACT_SET_REQUIRED"]

    errors = validate_reliability_artifact_set_v2(
        reliability_artifacts,
        expected_plan_candidate=plan_candidate if isinstance(plan_candidate, dict) else None,
        expected_run_id=fields.get("Run ID") or None,
        now=now,
    )
    available = {
        (artifact.get("record_type"), artifact.get("record_id"), artifact.get("revision"))
        for artifact in reliability_artifacts
    }
    for field, identity in requested.items():
        match = re.fullmatch(r"([A-Za-z0-9._-]+)@([1-9]\d*)", identity)
        if match is None:
            continue
        key = (references[field], match.group(1), int(match.group(2)))
        if key not in available:
            errors.append(f"PREFLIGHT_RECORD_REFERENCE_INVALID: {field}")
    return sorted(set(errors))


def validate_preflight(
    path: Path,
    expected_fingerprint: str | None,
    allow_placeholders: bool,
    reliability_artifacts: list[dict[str, object]] | None = None,
    now: str | None = None,
) -> list[str]:
    if not path.is_file():
        return [f"FILE_MISSING: {path}"]
    text = path.read_text(encoding="utf-8")
    errors: list[str] = []
    fields = _singleton_fields(
        text,
        errors,
        allow_omitted_preparation=reliability_artifacts is None,
    )
    sections = {
        heading: _section(text, heading, errors)
        for heading in ("Authority ledger", "Dependencies and environment", "Fail-closed checks", "Blocking issues")
    }
    if fields.get("Outcome", "").upper() != "PASS":
        errors.append("PREFLIGHT_NOT_PASS")
    if fields.get("Current explicit execution request", "").lower() != "true":
        errors.append("EXPLICIT_EXECUTION_REQUEST_NOT_TRUE")
    for field in (
        "Approval evidence", "Plan and revision", "Standards fingerprint", "Repository/worktree state",
        "Run ID", "Preparation manifest", "Readiness receipt", "Readiness freshness", "Execution authority receipt",
    ):
        if not fields.get(field, "").strip():
            errors.append(f"REQUIRED_FIELD_MISSING: {field}")
    try:
        plan_candidate = _strict_json_loads(fields.get("Plan and revision", ""))
        if isinstance(plan_candidate, dict):
            plan_candidate = path_placeholders.expand_artifact(plan_candidate, path.resolve().parent)
    except path_placeholders.PlaceholderError as exc:
        errors.append(str(exc))
        plan_candidate = None
    except (json.JSONDecodeError, ValueError):
        plan_candidate = None
    errors.extend(_validate_git_plan_candidate_v2(plan_candidate))
    if not re.fullmatch(r"[A-Za-z0-9._-]+", fields.get("Run ID", "")):
        errors.append("RUN_ID_INVALID")
    for field in ("Preparation manifest", "Readiness receipt", "Execution authority receipt"):
        if not re.fullmatch(r"(?:NOT_REQUIRED|[A-Za-z0-9._-]+@[1-9]\d*)", fields.get(field, "")):
            errors.append(f"RECORD_IDENTITY_INVALID: {field}")
    if fields.get("Readiness freshness", "").upper() != "PASS":
        errors.append("READINESS_FRESHNESS_NOT_PASS")
    errors.extend(_validate_preflight_record_set(
        fields,
        plan_candidate,
        reliability_artifacts,
        now,
    ))
    context_value = fields.get("Context usage percent", "")
    context_percent: float | None = None
    # gates.md: a platform that reports no usage metric is recorded as the
    # explicit token `unknown`, never a made-up number, and that alone must not
    # block ordinary execution. Guidance is still required below, because that
    # is where the missing metric and the recovery point get written down.
    if context_value.strip().lower() == "unknown":
        pass
    elif not re.fullmatch(r"\d+(?:\.\d+)?", context_value):
        errors.append("CONTEXT_USAGE_PERCENT_MISSING_OR_INVALID")
    else:
        context_percent = float(context_value)
    if context_percent is not None and not 0 <= context_percent <= 100:
        errors.append("CONTEXT_USAGE_PERCENT_OUT_OF_RANGE")
    guidance = fields.get("Context guidance", "")
    if not guidance:
        errors.append("CONTEXT_GUIDANCE_MISSING")
    elif context_percent is not None and context_percent > 40 and not re.search(r"recommend[- ]clear", guidance, re.IGNORECASE):
        errors.append("CONTEXT_CLEAR_RECOMMENDATION_REQUIRED")
    blocker_status = fields.get("Severe blocker status", "").lower()
    if blocker_status not in {"none", "resolved", "approved-safe-workaround", "unresolved"}:
        errors.append("SEVERE_BLOCKER_STATUS_MISSING_OR_INVALID")
    elif blocker_status == "unresolved":
        errors.append("SEVERE_BLOCKER_UNRESOLVED")
    # Self-referential validator evidence fields (command/exit code/result) are
    # no longer policed: the writer is the runner, so they carried no proof value.

    authority = sections["Authority ledger"]
    if authority is None:
        errors.append("REQUIRED_SECTION_MISSING: Authority ledger")
    else:
        rows = re.findall(
            r"^-\s*([a-z-]+):\s*(authorized|denied|not-applicable)\s*$",
            authority,
            re.IGNORECASE | re.MULTILINE,
        )
        parsed_lines = [line for line in authority.splitlines() if line.strip()]
        if len(rows) != len(parsed_lines):
            errors.append("AUTHORITY_LEDGER_UNSTRUCTURED_CONTENT")
        counts = {action: 0 for action in AUTHORITY_ACTIONS}
        extras: list[str] = []
        for action, _value in rows:
            canonical = action.lower()
            if canonical in counts:
                counts[canonical] += 1
            else:
                extras.append(canonical)
        for action, count in counts.items():
            if count != 1:
                errors.append(f"AUTHORITY_ACTION_COUNT_INVALID: {action}: count={count}")
        if extras:
            errors.append(f"AUTHORITY_LEDGER_UNKNOWN_ACTIONS: {sorted(extras)}")

    _check_result_section("Dependencies and environment", sections["Dependencies and environment"], errors)
    _check_result_section("Fail-closed checks", sections["Fail-closed checks"], errors)

    _validate_blockers(sections["Blocking issues"], blocker_status, errors)
    if expected_fingerprint and expected_fingerprint not in text:
        errors.append("SESSION_FINGERPRINT_CHANGED")
    if not allow_placeholders and re.search(r"\{\{[^{}]+\}\}", text):
        errors.append("UNRESOLVED_PLACEHOLDER")
    return errors


def validate_bundle(root: Path) -> list[str]:
    errors: list[str] = []
    try:
        data = json.loads((root / "templates.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"TEMPLATE_INDEX_INVALID: {exc}"]
    if data.get("skill") != "inhere-run-supmode":
        errors.append("TEMPLATE_INDEX_SKILL_MISMATCH")
    templates = data.get("templates", {})
    if set(templates) != EXPECTED:
        errors.append("TEMPLATE_SET_MISMATCH")
    for template_id, item in templates.items():
        path = (root / item.get("path", "")).resolve()
        version = item.get("version", "")
        if not path.is_relative_to(root.resolve()):
            errors.append(f"TEMPLATE_PATH_ESCAPE: {template_id}")
            continue
        if not path.is_file():
            errors.append(f"TEMPLATE_MISSING: {template_id}")
            continue
        text = path.read_text(encoding="utf-8")
        if not re.fullmatch(r"\d+\.\d+\.\d+", version):
            errors.append(f"TEMPLATE_VERSION_INVALID: {template_id}")
        if f"template_id: {template_id}; template_version: {version}" not in text:
            errors.append(f"TEMPLATE_HEADER_MISMATCH: {template_id}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("preflight", nargs="?", type=Path)
    parser.add_argument("--expected-fingerprint")
    parser.add_argument("--allow-placeholders", action="store_true")
    parser.add_argument("--check-bundle", action="store_true")
    parser.add_argument("--reliability-artifact", type=Path)
    parser.add_argument("--reliability-artifact-set", type=Path)
    parser.add_argument("--expected-run-id")
    parser.add_argument("--expected-plan-git-root")
    parser.add_argument("--expected-plan-commit")
    parser.add_argument("--expected-plan-subject-path")
    parser.add_argument("--expected-plan-document-revision")
    parser.add_argument("--now")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.check_bundle:
        errors = validate_bundle(root)
    elif args.reliability_artifact:
        try:
            artifact = _strict_json_loads(args.reliability_artifact.read_text(encoding="utf-8"))
            if isinstance(artifact, dict):
                artifact = path_placeholders.expand_artifact(artifact, args.reliability_artifact.resolve().parent)
            expected_candidate_values = (
                args.expected_plan_git_root,
                args.expected_plan_commit,
                args.expected_plan_subject_path,
                args.expected_plan_document_revision,
            )
            expected_candidate = None
            if all(expected_candidate_values):
                expected_candidate = {
                    "git_root": path_placeholders.expand_root(args.expected_plan_git_root, Path.cwd()),
                    "commit": args.expected_plan_commit,
                    "subject_path": args.expected_plan_subject_path,
                    "document_revision": args.expected_plan_document_revision,
                }
            errors = validate_reliability_artifact(
                artifact,
                expected_plan_candidate=expected_candidate,
                expected_run_id=args.expected_run_id,
                now=args.now,
            ) if isinstance(artifact, dict) else ["ARTIFACT_NOT_OBJECT"]
        except path_placeholders.PlaceholderError as exc:
            errors = [str(exc)]
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            errors = [f"RELIABILITY_ARTIFACT_INVALID: {exc}"]
    elif args.preflight:
        reliability_artifacts = None
        if args.reliability_artifact_set:
            try:
                loaded_set = _strict_json_loads(
                    args.reliability_artifact_set.read_text(encoding="utf-8")
                )
                if not isinstance(loaded_set, list) or not all(
                    isinstance(item, dict) for item in loaded_set
                ):
                    errors = ["RELIABILITY_ARTIFACT_SET_INVALID"]
                else:
                    reliability_artifacts = path_placeholders.expand_artifact(
                        loaded_set, args.reliability_artifact_set.resolve().parent
                    )
                    errors = validate_preflight(
                        args.preflight.resolve(),
                        args.expected_fingerprint,
                        args.allow_placeholders,
                        reliability_artifacts,
                        args.now,
                    )
            except path_placeholders.PlaceholderError as exc:
                errors = [str(exc)]
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
                errors = [f"RELIABILITY_ARTIFACT_SET_INVALID: {exc}"]
        else:
            errors = validate_preflight(
                args.preflight.resolve(),
                args.expected_fingerprint,
                args.allow_placeholders,
                None,
                args.now,
            )
    else:
        errors = ["PREFLIGHT_PATH_REQUIRED"]
    result = {"ok": not errors, "errors": errors}
    # Keep the stable public errors for existing clients, expose the real cause
    # so missing template metadata is not diagnosed as an incorrect revision.
    if errors and args.preflight and args.preflight.is_file():
        try:
            fields = _singleton_fields(args.preflight.read_text(encoding="utf-8"), [])
            candidate = _strict_json_loads(fields.get("Plan and revision", "null"))
            if isinstance(candidate, dict):
                candidate = path_placeholders.expand_artifact(candidate, args.preflight.resolve().parent)
            diagnostic = git_candidate_revision.candidate_diagnostic(candidate, {"plan"}, PLUGIN_ROOT)
            if diagnostic["cause_code"] != "OK":
                result["diagnostics"] = [diagnostic]
        except (OSError, UnicodeError, ValueError):
            pass  # Existing errors already identify malformed input.
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
