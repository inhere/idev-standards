#!/usr/bin/env python3
"""Git-native SUPMODE record producers."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

PLUGIN_SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
if str(PLUGIN_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(PLUGIN_SCRIPTS))

import path_placeholders


V2_SCHEMA_VERSION = "2.0.0"
V2_SUPMODE_RECORD_TYPES = {
    "action_policy", "run_ledger_entry", "preparation_manifest",
    "bootstrap_candidate_attestation", "readiness_receipt",
    "action_authority_coverage_receipt", "supmode_entry_gate_receipt",
    "action_outcome_receipt", "wait_resolution_receipt", "run_event",
    "supervisor_decision", "corrective_card", "validation_receipt",
    "completion_report",
}
RETROSPECTIVE_TRIGGER_OWNERS = {"SUPMODE_COMPLETION", "PLAN_CLOSURE_PROGRESS"}
RETROSPECTIVE_NON_TRIGGER_SOURCES = {
    "RENDER", "RECOVERY", "SECOND_RUN", "COMPETITOR",
}


class ReliabilityError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


def strict_json_loads(raw: str | bytes) -> Any:
    def reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        value: dict[str, Any] = {}
        for key, item in pairs:
            if key in value:
                raise ReliabilityError("JSON_DUPLICATE_KEY", key)
            value[key] = item
        return value

    def reject_constant(value: str) -> None:
        raise ReliabilityError("JSON_NON_FINITE_NUMBER", value)

    text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    return json.loads(
        text,
        object_pairs_hook=reject_duplicates,
        parse_constant=reject_constant,
    )


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _v2_copy(value: Any) -> Any:
    return strict_json_loads(canonical_json_bytes(value))


def _v2_digest(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def build_supmode_artifact_v2(
    *, record_type: str, plan_candidate: Mapping[str, Any], run_id: str,
    record_id: str, revision: int, fields: Mapping[str, Any],
) -> dict[str, Any]:
    """Build one v2 record; only dedicated event/cache digests are produced."""

    if record_type not in V2_SUPMODE_RECORD_TYPES:
        raise ReliabilityError("V2_RECORD_TYPE_UNSUPPORTED", record_type)
    forbidden = {
        "schema_version", "plan_candidate", "run_id", "record_type", "record_id",
        "revision", "artifact_sha256", "plan_sha256",
    } & set(fields)
    if forbidden:
        raise ReliabilityError("V2_RECORD_ENVELOPE_FORBIDDEN", ",".join(sorted(forbidden)))
    record = {
        "schema_version": V2_SCHEMA_VERSION,
        "plan_candidate": _v2_copy(plan_candidate),
        "run_id": run_id,
        "record_type": record_type,
        **_v2_copy(fields),
        "record_id": record_id,
        "revision": revision,
    }
    if record_type == "run_event":
        if "event_sha256" in record:
            raise ReliabilityError("V2_EVENT_DIGEST_CALLER_SUPPLIED", "event_sha256 is producer-owned")
        record["event_sha256"] = _v2_digest(record)
    elif record_type == "validation_receipt":
        if "cache_key" in record:
            raise ReliabilityError(
                "V2_VALIDATION_CACHE_KEY_CALLER_SUPPLIED", "cache_key is producer-owned"
            )
        try:
            record["cache_key"] = _v2_digest({
                key: record[key]
                for key in (
                    "tier", "input_hashes", "environment", "tool",
                    "provider_freshness", "trust_domain",
                )
            })
        except KeyError as exc:
            raise ReliabilityError("V2_RECORD_INPUT_INVALID", f"missing {exc.args[0]}") from exc
    return record


def build_default_supmode_record(
    *, record_type: str, plan_candidate: Mapping[str, Any], run_id: str,
    record_id: str, revision: int, fields: Mapping[str, Any],
) -> dict[str, Any]:
    return build_supmode_artifact_v2(
        record_type=record_type,
        plan_candidate=plan_candidate,
        run_id=run_id,
        record_id=record_id,
        revision=revision,
        fields=fields,
    )


def build_action_policy_v2(
    *, plan_candidate: Mapping[str, Any], run_id: str, record_id: str,
    revision: int, actions: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    return build_default_supmode_record(
        record_type="action_policy",
        plan_candidate=plan_candidate,
        run_id=run_id,
        record_id=record_id,
        revision=revision,
        fields={"actions": list(actions)},
    )


def build_run_event_v2(
    *, plan_candidate: Mapping[str, Any], run_id: str, record_id: str,
    revision: int, **fields: Any,
) -> dict[str, Any]:
    return build_default_supmode_record(
        record_type="run_event",
        plan_candidate=plan_candidate,
        run_id=run_id,
        record_id=record_id,
        revision=revision,
        fields=fields,
    )


def build_validation_receipt_v2(
    *, plan_candidate: Mapping[str, Any], run_id: str, record_id: str,
    revision: int, **fields: Any,
) -> dict[str, Any]:
    return build_default_supmode_record(
        record_type="validation_receipt",
        plan_candidate=plan_candidate,
        run_id=run_id,
        record_id=record_id,
        revision=revision,
        fields=fields,
    )


def build_host_retry_class(
    *, first_failure_layer: str, first_failure_code: str,
    producer_identity: str, consumer_identity: str,
) -> str:
    """Build a stable retry class without attempt-specific identity."""

    values = {
        "layer": first_failure_layer,
        "code": first_failure_code,
        "producer": producer_identity,
        "consumer": consumer_identity,
    }
    if any(not isinstance(value, str) or not value.strip() for value in values.values()):
        raise ReliabilityError("HOST_GUARDRAIL_FIELDS_INVALID", "retry class input is empty")
    if any(";" in value or "=" in value for value in values.values()):
        raise ReliabilityError("HOST_GUARDRAIL_FIELDS_INVALID", "retry class input is ambiguous")
    if any("attempt" in value.lower() for value in values.values()):
        raise ReliabilityError(
            "HOST_GUARDRAIL_FIELDS_INVALID", "attempt identity cannot enter retry class"
        )
    return ";".join(f"{key}={value}" for key, value in values.items())


def evaluate_retrospective_prompt(
    *, plan_candidate: Mapping[str, Any], trigger_owner: str,
    trigger_source: str, prior_complete_state: str,
    unique_complete_write_succeeded: bool,
) -> dict[str, Any]:
    """Project the one-shot prompt after, never before, the unique COMPLETE write."""

    if set(plan_candidate) != {"git_root", "commit", "subject_path", "document_revision"}:
        raise ReliabilityError("RETROSPECTIVE_CANDIDATE_INVALID", "candidate identity is not exact")
    if trigger_owner not in RETROSPECTIVE_TRIGGER_OWNERS:
        raise ReliabilityError("RETROSPECTIVE_TRIGGER_OWNER_INVALID", trigger_owner)
    if trigger_source in RETROSPECTIVE_NON_TRIGGER_SOURCES:
        return {"status": "NO_PROMPT", "prompt_count": 0}
    if trigger_source != "FIRST_COMPLETE_TRANSITION":
        raise ReliabilityError("RETROSPECTIVE_TRIGGER_SOURCE_INVALID", trigger_source)
    if prior_complete_state == "EXISTS":
        return {"status": "PRIOR_COMPLETE", "prompt_count": 0}
    if prior_complete_state != "ABSENT":
        return {"status": "PRIOR_STATE_AMBIGUOUS", "prompt_count": 0}
    if unique_complete_write_succeeded is not True:
        return {"status": "UNIQUE_WRITE_FAILED", "prompt_count": 0}
    return {"status": "ASK_RETROSPECTIVE", "prompt_count": 1}


def build_completion_report(evidence_index: Mapping[str, Any]) -> dict[str, Any]:
    common = {"plan_candidate", "run_id", "record_id", "revision"}
    fields = {
        "source_status", "summary", "decisions", "deviations", "commits",
        "validation", "pickup", "lifecycle", "remaining_gates",
    }
    if set(evidence_index) != common | fields:
        raise ReliabilityError(
            "COMPLETION_EVIDENCE_FIELDS_NOT_EXACT", "v2 completion evidence fields differ"
        )
    return build_default_supmode_record(
        record_type="completion_report",
        plan_candidate=evidence_index["plan_candidate"],
        run_id=str(evidence_index["run_id"]),
        record_id=str(evidence_index["record_id"]),
        revision=evidence_index["revision"],
        fields={key: evidence_index[key] for key in fields},
    )


def render_completion_markdown(report: Mapping[str, Any], template: str) -> str:
    required = {
        "schema_version", "plan_candidate", "run_id", "record_type", "record_id",
        "revision", "source_status", "summary", "decisions", "deviations", "commits",
        "validation", "pickup", "lifecycle", "remaining_gates",
    }
    if (
        set(report) != required
        or report.get("schema_version") != V2_SCHEMA_VERSION
        or report.get("record_type") != "completion_report"
    ):
        raise ReliabilityError("COMPLETION_REPORT_INVALID", "Git-native completion report is invalid")
    candidate = report["plan_candidate"]
    if not isinstance(candidate, Mapping):
        raise ReliabilityError("COMPLETION_REPORT_INVALID", "plan candidate is invalid")
    replacements = {
        "{{plan_git_root}}": path_placeholders.contract_root(str(candidate.get("git_root", ""))),
        "{{plan_commit}}": str(candidate.get("commit", "")),
        "{{plan_subject_path}}": str(candidate.get("subject_path", "")),
        "{{plan_document_revision}}": str(candidate.get("document_revision", "")),
        "{{run_id}}": str(report["run_id"]),
        "{{record_id}}": str(report["record_id"]),
        "{{record_revision}}": str(report["revision"]),
        "{{source_status}}": str(report["source_status"]),
        "{{summary}}": str(report["summary"]),
        "{{commits}}": json.dumps(report["commits"], ensure_ascii=False, sort_keys=True),
        "{{validation}}": json.dumps(report["validation"], ensure_ascii=False, sort_keys=True),
        "{{host_validation}}": json.dumps(
            report["validation"].get("host_guardrail", {"applicable": False}),
            ensure_ascii=False,
            sort_keys=True,
        ) if isinstance(report["validation"], Mapping) else "INVALID",
        "{{remaining_gates}}": json.dumps(
            report["remaining_gates"], ensure_ascii=False, sort_keys=True
        ),
    }
    rendered = template
    for marker, value in replacements.items():
        rendered = rendered.replace(marker, value)
    if re.search(r"\{\{[^{}]+\}\}", rendered):
        raise ReliabilityError(
            "COMPLETION_TEMPLATE_PLACEHOLDER_UNRESOLVED", "template has unknown placeholders"
        )
    return rendered


def validate_default_supmode_record(
    artifact: dict[str, Any],
    *,
    expected_plan_candidate: dict[str, Any] | None,
    expected_run_id: str | None,
    now: str | None = None,
) -> list[str]:
    path = Path(__file__).with_name("validate_preflight.py")
    spec = importlib.util.spec_from_file_location("supmode_default_record_validator", path)
    if spec is None or spec.loader is None:
        return ["READINESS_VALIDATOR_UNAVAILABLE"]
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except (ImportError, OSError, RuntimeError, SyntaxError):
        return ["READINESS_VALIDATOR_UNAVAILABLE"]
    return module.validate_reliability_artifact(
        artifact,
        expected_plan_candidate=expected_plan_candidate,
        expected_run_id=expected_run_id,
        now=now,
    )


def _cmd_artifact(args: argparse.Namespace) -> int:
    request = strict_json_loads(args.input.read_bytes())
    if not isinstance(request, dict) or not isinstance(request.get("fields"), dict):
        raise ReliabilityError(
            "V2_RECORD_REQUEST_INVALID", "common identity and fields are required"
        )
    artifact = build_default_supmode_record(
        record_type=str(request.get("record_type")),
        plan_candidate=request.get("plan_candidate", {}),
        run_id=str(request.get("run_id", "")),
        record_id=str(request.get("record_id", "")),
        revision=request.get("revision"),
        fields=request["fields"],
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(canonical_json_bytes(artifact) + b"\n")
    print(json.dumps({
        "ok": True,
        "output": str(args.output),
        "schema_version": V2_SCHEMA_VERSION,
    }, ensure_ascii=False))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command in ("artifact", "v2-artifact"):
        artifact = subparsers.add_parser(command)
        artifact.add_argument("--input", required=True, type=Path)
        artifact.add_argument("--output", required=True, type=Path)
    completion = subparsers.add_parser("completion-report")
    completion.add_argument("--input", required=True, type=Path)
    completion.add_argument("--json-out", required=True, type=Path)
    completion.add_argument("--markdown-out", required=True, type=Path)
    validate = subparsers.add_parser("validate-artifact")
    validate.add_argument("--input", required=True, type=Path)
    validate.add_argument("--type")
    validate.add_argument("--expected-plan-git-root")
    validate.add_argument("--expected-plan-commit")
    validate.add_argument("--expected-plan-subject-path")
    validate.add_argument("--expected-plan-document-revision")
    validate.add_argument("--expected-run-id")
    validate.add_argument("--now")
    args = parser.parse_args(argv)
    try:
        if args.command in {"artifact", "v2-artifact"}:
            return _cmd_artifact(args)
        if args.command == "completion-report":
            evidence = strict_json_loads(args.input.read_bytes())
            if not isinstance(evidence, dict):
                raise ReliabilityError("ARTIFACT_NOT_OBJECT", "evidence index must be an object")
            report = build_completion_report(evidence)
            template = Path(__file__).resolve().parents[1] / "assets/templates/completion-report.md"
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_bytes(canonical_json_bytes(report) + b"\n")
            args.markdown_out.write_text(
                render_completion_markdown(report, template.read_text(encoding="utf-8")),
                encoding="utf-8",
                newline="\n",
            )
            print(json.dumps({
                "ok": True,
                "record_id": report["record_id"],
                "revision": report["revision"],
            }, ensure_ascii=False))
            return 0
        artifact = strict_json_loads(args.input.read_bytes())
        if not isinstance(artifact, dict):
            raise ReliabilityError("ARTIFACT_NOT_OBJECT", "input must be a JSON object")
        artifact = path_placeholders.expand_artifact(artifact, args.input.resolve().parent)
        candidate_values = (
            args.expected_plan_git_root,
            args.expected_plan_commit,
            args.expected_plan_subject_path,
            args.expected_plan_document_revision,
        )
        expected_candidate = {
            "git_root": path_placeholders.expand_root(args.expected_plan_git_root, Path.cwd()),
            "commit": args.expected_plan_commit,
            "subject_path": args.expected_plan_subject_path,
            "document_revision": args.expected_plan_document_revision,
        } if all(candidate_values) else None
        errors = validate_default_supmode_record(
            artifact,
            expected_plan_candidate=expected_candidate,
            expected_run_id=args.expected_run_id,
            now=args.now,
        )
        if args.type and artifact.get("record_type") != args.type:
            errors.append("ARTIFACT_TYPE_MISMATCH")
        print(json.dumps({"ok": not errors, "errors": sorted(set(errors))}, ensure_ascii=False))
        return 0 if not errors else 1
    except (
        OSError, UnicodeError, json.JSONDecodeError, ReliabilityError, path_placeholders.PlaceholderError, TypeError,
    ) as exc:
        code = exc.code if isinstance(exc, (ReliabilityError, path_placeholders.PlaceholderError)) else "ARTIFACT_IO_ERROR"
        print(json.dumps({"ok": False, "errors": [code], "message": str(exc)}, ensure_ascii=False))
        return 1


__all__ = [
    "ReliabilityError",
    "V2_SCHEMA_VERSION",
    "build_action_policy_v2",
    "build_completion_report",
    "build_default_supmode_record",
    "build_host_retry_class",
    "build_run_event_v2",
    "build_supmode_artifact_v2",
    "build_validation_receipt_v2",
    "canonical_json_bytes",
    "evaluate_retrospective_prompt",
    "main",
    "render_completion_markdown",
    "strict_json_loads",
    "validate_default_supmode_record",
]


if __name__ == "__main__":
    sys.exit(main())
