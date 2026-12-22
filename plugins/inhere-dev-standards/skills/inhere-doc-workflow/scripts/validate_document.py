#!/usr/bin/env python3
"""Validate rendered documents and the locked template bundle."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import posixpath
import re
import subprocess
import sys
from collections.abc import Callable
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

REQUIRED = {
    "design": ("revision history", "background", "scope", "confirmed facts", "overall approach", "architecture", "critical flows", "decisions", "open questions", "human gate"),
    "plan": ("revision history", "goal", "scope", "inputs", "capability discovery", "preflight", "waves", "tasks", "rollback", "human gates", "traceability", "completion gate"),
    "review": ("review target", "inputs", "acceptance criteria", "findings", "coverage gaps", "verdict", "residual risks"),
    "runbook": ("purpose", "preconditions", "safety", "procedure", "verification", "rollback", "evidence retention", "troubleshooting"),
    "split-index": ("overview", "child documents", "cross-document", "progress", "human gates"),
    "plan-part": (),
}
REQUIRED_ALIASES = {
    "revision history": ("revision history", "修订记录"),
    "background": ("background", "背景"),
    "scope": ("scope", "范围"),
    "confirmed facts": ("confirmed facts", "已确认事实"),
    "overall approach": ("overall approach", "总体方案"),
    "architecture": ("architecture", "架构"),
    "critical flows": ("critical flows", "关键流程"),
    "decisions": ("decisions", "决策"),
    "open questions": ("open questions", "待确认事项"),
    "human gate": ("human gate", "人工计划 gate", "人工 gate"),
    "goal": ("goal", "目标"),
    "inputs": ("inputs", "输入"),
    "preflight": ("preflight", "前置检查"),
    "waves": ("waves", "波次"),
    "tasks": ("tasks", "任务"),
    "rollback": ("rollback", "回滚"),
    "human gates": ("human gates", "人工 gate"),
    "traceability": ("traceability", "可追溯性"),
    "completion gate": ("completion gate", "完成 gate"),
    "capability discovery": ("capability discovery", "能力发现"),
    "review target": ("review target", "评审目标"),
    "acceptance criteria": ("acceptance criteria", "验收标准"),
    "findings": ("findings", "发现"),
    "coverage gaps": ("coverage gaps", "覆盖缺口"),
    "verdict": ("verdict", "结论"),
    "residual risks": ("residual risks", "剩余风险"),
    "purpose": ("purpose", "目的"),
    "preconditions": ("preconditions", "前置条件"),
    "safety": ("safety", "安全"),
    "procedure": ("procedure", "操作步骤"),
    "verification": ("verification", "验证"),
    "evidence retention": ("evidence retention", "证据保留"),
    "troubleshooting": ("troubleshooting", "排障"),
    "overview": ("overview", "概览"),
    "child documents": ("child documents", "子文档"),
    "cross-document": ("cross-document", "跨文档"),
    "progress": ("progress", "进度"),
}
EXPECTED_TEMPLATES = {"design", "plan", "review", "runbook", "split-index", "plan-part"}
V2_SCHEMA = PLUGIN_ROOT / "schemas" / "document-workflow-artifacts-v2.schema.json"
REQUIRED_REVIEW_AXES = {"Standards/Governance", "Spec/Executability"}
MAX_RIGOROUS_REVIEW_ROUND = 8

CAPABILITY_TABLE_COLUMNS = {
    "Capability decisions": (
        "capability_id", "required_capability", "searched_candidates", "direct_reuse",
        "thin_adapter_or_owner_extension", "decision", "proven_gap",
        "duplication_and_lifecycle_risk",
    ),
    "New module candidates": (
        "candidate_id", "capability_id", "proposed_module", "searched_candidates",
        "direct_reuse_gap", "thin_adapter_or_owner_extension_gap", "proven_gap",
        "unique_owner_and_lifecycle", "deletion_or_merge_handling",
    ),
    "Rejected new tools": (
        "rejected_candidate", "capability_id", "deletion_test_and_reason",
    ),
}
CAPABILITY_DECISIONS = {
    "NOT_NEEDED", "DIRECT_REUSE", "THIN_ADAPTER", "OWNER_EXTENSION",
    "MINIMAL_NEW_MODULE",
}


def _strict_json_loads(raw: str) -> object:
    def reject_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
        value: dict[str, object] = {}
        for key, item in pairs:
            if key in value:
                raise ValueError(f"duplicate key: {key}")
            value[key] = item
        return value

    return json.loads(raw, object_pairs_hook=reject_duplicates)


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
    """Expand this Plugin's local $defs before using the shared strict validator."""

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


def _validate_repo_relative_paths_v2(paths: object) -> list[str]:
    if not isinstance(paths, list) or any(not _is_repo_relative_path_v2(path) for path in paths):
        return ["REPO_RELATIVE_PATH_REQUIRED"]
    return []


def _revision_tuple_v2(value: object) -> tuple[int, ...] | None:
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"(?:Draft )?(\d+)\.(\d+)", value)
    return (int(match.group(1)), int(match.group(2))) if match else None


def _git_candidate_proof_errors(candidate: object, proof: object) -> list[str]:
    direct = {
        "CANDIDATE_INVALID": "GIT_CANDIDATE_INVALID",
        "SUBJECT_PATH_INVALID": "GIT_SUBJECT_PATH_INVALID",
        "ROOT_INVALID": "GIT_ROOT_INVALID",
        "COMMIT_NOT_FOUND": "GIT_COMMIT_NOT_FOUND",
        "SUBJECT_NOT_FOUND": "GIT_SUBJECT_NOT_FOUND",
        "DOCUMENT_KIND_INVALID": "GIT_DOCUMENT_KIND_INVALID",
        "REGISTRY_INVALID": "GIT_COMPATIBILITY_POLICY_INVALID",
        "GIT_IO": "GIT_CANDIDATE_GIT_UNAVAILABLE",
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
    if getattr(proof, "ok", False):
        valid_success = (
            proof.code == "OK"
            and proof.proof_mode in git_candidate_revision.PROOF_MODES
            and proof.document_kind in {"design", "plan"}
            and isinstance(proof.canonical_revision, str)
            and isinstance(proof.subject_blob_oid, str)
            and isinstance(candidate, dict)
            and isinstance(getattr(proof, "git_root", None), str)
            and Path(proof.git_root).resolve() == Path(str(candidate.get("git_root"))).resolve()
            and getattr(proof, "commit", None) == candidate.get("commit")
            and getattr(proof, "subject_path", None) == candidate.get("subject_path")
        )
        return [] if valid_success else ["GIT_CANDIDATE_VALIDATION_INTERNAL_ERROR"]
    if proof.code in direct:
        return [direct[proof.code]]
    if proof.code in mismatch:
        return ["GIT_DOCUMENT_REVISION_MISMATCH"]
    detail = getattr(proof, "detail", None)
    if isinstance(detail, str) and detail:
        return [f"GIT_CANDIDATE_VALIDATION_INTERNAL_ERROR: {detail}"]
    return ["GIT_CANDIDATE_VALIDATION_INTERNAL_ERROR"]


def _validate_git_candidate_v2(candidate: object) -> list[str]:
    try:
        proof = git_candidate_revision.validate_candidate(candidate, {"design", "plan"}, PLUGIN_ROOT)
    except Exception:
        return ["GIT_CANDIDATE_VALIDATION_INTERNAL_ERROR"]
    return _git_candidate_proof_errors(candidate, proof)


def _scope_projection_errors_v2(
    receipt: dict[str, object], authority: object
) -> list[str]:
    evidence = receipt.get("scope_evidence")
    if not isinstance(evidence, dict):
        return ["REVIEW_SCOPE_EVIDENCE_INVALID"]
    errors: list[str] = []
    candidate = receipt.get("candidate")
    if not isinstance(candidate, dict) or not isinstance(candidate.get("git_root"), str):
        return ["REVIEW_SCOPE_SOURCE_REPORT_UNVERIFIABLE"]
    repository_root = Path(candidate["git_root"]).resolve()
    source_report = evidence.get("source_report")
    report_commit = evidence.get("source_report_commit_oid")
    report_blob = evidence.get("source_report_blob_oid")
    if not all(isinstance(value, str) for value in (source_report, report_commit, report_blob)):
        return ["REVIEW_SCOPE_SOURCE_REPORT_IDENTITY_MISMATCH"]
    commit_type = authority.run(repository_root, "cat-file", "-t", report_commit)
    entry = authority.run(repository_root, "ls-tree", "-z", report_commit, "--", source_report)
    if commit_type is None or entry is None:
        return ["REVIEW_SCOPE_SOURCE_REPORT_UNVERIFIABLE"]
    expected_suffix = f" blob {report_blob}\t{source_report}\0"
    if commit_type.returncode != 0 or commit_type.stdout != "commit\n":
        errors.append("REVIEW_SCOPE_SOURCE_REPORT_COMMIT_TYPE_MISMATCH")
    elif entry.returncode != 0 or not entry.stdout.endswith(expected_suffix):
        errors.append("REVIEW_SCOPE_SOURCE_REPORT_IDENTITY_MISMATCH")
    report_content = authority.run(repository_root, "cat-file", "blob", report_blob)
    if report_content is None or report_content.returncode != 0:
        errors.append("REVIEW_SCOPE_SOURCE_REPORT_UNVERIFIABLE")
        report_text = ""
    else:
        report_text = report_content.stdout

    projected = set(evidence.get("direct_repo_paths", []))
    projection_valid = True
    for manifest in evidence.get("expanded_repo_manifests", []):
        if not isinstance(manifest, dict):
            continue
        path = repository_root / str(manifest.get("path", ""))
        try:
            raw = path.read_bytes()
            payload = _strict_json_loads(raw.decode("utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
            errors.append("REVIEW_SCOPE_MANIFEST_INVALID")
            projection_valid = False
            continue
        digest = "sha256:" + hashlib.sha256(raw).hexdigest()
        if (
            not isinstance(payload, dict)
            or set(payload) != {"artifact_type", "schema_version", "scope_kind", "entries"}
            or payload.get("artifact_type") != "review_scope_manifest"
            or payload.get("schema_version") != "1.0.0"
            or payload.get("scope_kind") != manifest.get("scope_kind")
            or digest != manifest.get("sha256")
            or len(payload.get("entries", [])) != manifest.get("entry_count")
            or raw != json.dumps(
                payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ):
            errors.append("REVIEW_SCOPE_MANIFEST_INVALID")
            projection_valid = False
            continue
        entries = payload.get("entries", [])
        if not isinstance(entries, list) or entries != sorted(set(entries)):
            errors.append("REVIEW_SCOPE_MANIFEST_INVALID")
            projection_valid = False
            continue
        projected.update(entries)
    for external in evidence.get("external_inputs", []):
        kind = external.get("kind") if isinstance(external, dict) else None
        if kind == "GIT_PATH_AT_COMMIT":
            root = Path(str(external["git_root"])).resolve()
            commit = str(external["commit_oid"])
            object_type = authority.run(root, "cat-file", "-t", commit)
            resolved = authority.run(root, "ls-tree", "-z", commit, "--", external["subject_path"])
            if object_type is None or resolved is None:
                errors.append("REVIEW_SCOPE_EXTERNAL_GIT_PATH_UNVERIFIABLE")
            elif object_type.returncode != 0:
                errors.append("REVIEW_SCOPE_EXTERNAL_GIT_PATH_UNVERIFIABLE")
            elif object_type.stdout != "commit\n":
                errors.append("REVIEW_SCOPE_EXTERNAL_GIT_COMMIT_TYPE_MISMATCH")
            else:
                expected = (
                    f"{external['git_mode']} blob {external['blob_oid']}"
                    f"\t{external['subject_path']}\0"
                )
                if resolved.returncode != 0 or resolved.stdout != expected:
                    errors.append("REVIEW_SCOPE_EXTERNAL_GIT_PATH_IDENTITY_MISMATCH")
        elif kind == "FILESYSTEM_REPORT_DECLARATION":
            excerpt = str(external["evidence_excerpt"])
            digest = "sha256:" + hashlib.sha256(excerpt.encode("utf-8")).hexdigest()
            claims = external["identity_claims"]
            ordered = sorted(
                (claim["claim_key"], claim["claim_value"]) for claim in claims
            )
            roots_match = all(
                claim["claim_key"] not in {"PYTHONPATH_ROOT", "MODULE_ORIGIN_ROOT"}
                or os.path.normcase(os.path.normpath(claim["claim_value"]))
                == os.path.normcase(os.path.normpath(external["source_root"]))
                for claim in claims
            )
            if (
                digest != external["evidence_excerpt_sha256"]
                or report_text.count(excerpt) != 1
                or ordered != [(claim["claim_key"], claim["claim_value"]) for claim in claims]
                or len(ordered) != len(set(ordered))
                or any(claim["claim_value"] not in excerpt for claim in claims)
                or not roots_match
            ):
                errors.append("REVIEW_SCOPE_EXTERNAL_FILESYSTEM_REPORT_IDENTITY_MISMATCH")
        elif kind == "FILESYSTEM_SNAPSHOT_RECEIPT":
            path = repository_root / str(external["receipt_snapshot_path"])
            try:
                envelope = _strict_json_loads(path.read_text(encoding="utf-8"))
                if (
                    not isinstance(envelope, dict)
                    or set(envelope) != {
                        "artifact_type", "schema_version", "encoding", "decoded_sha256",
                        "raw_bytes_base64",
                    }
                    or envelope.get("artifact_type") != "external_receipt_snapshot"
                    or envelope.get("schema_version") != "1.0.0"
                    or envelope.get("encoding") != "BASE64_RFC4648_PADDED"
                    or "/evidence/" not in str(external["receipt_snapshot_path"])
                ):
                    raise ValueError("snapshot envelope mismatch")
                encoded = envelope["raw_bytes_base64"]
                raw = base64.b64decode(encoded, validate=True)
                if base64.b64encode(raw).decode("ascii") != encoded:
                    raise ValueError("noncanonical base64")
                decoded_receipt = _strict_json_loads(raw.decode("utf-8"))
            except (OSError, UnicodeError, ValueError, KeyError, json.JSONDecodeError):
                errors.append("REVIEW_SCOPE_EXTERNAL_FILESYSTEM_RECEIPT_INVALID")
                continue
            raw_digest = "sha256:" + hashlib.sha256(raw).hexdigest()
            if (
                raw_digest != external["receipt_sha256"]
                or raw_digest != envelope["decoded_sha256"]
                or not isinstance(decoded_receipt, dict)
                or decoded_receipt.get("artifact_type") != "gcrc_validation_dependency_receipt"
                or decoded_receipt.get("schema_version") != "1.0.0"
                or decoded_receipt.get("status") != "PASS"
            ):
                errors.append("REVIEW_SCOPE_EXTERNAL_FILESYSTEM_RECEIPT_INVALID")
                continue
            snapshot = decoded_receipt.get("source_snapshot")
            if (
                not isinstance(snapshot, dict)
                or external["snapshot_pointer"] != "/source_snapshot"
                or snapshot.get("authority") != external["authority"]
                or os.path.normcase(os.path.normpath(str(snapshot.get("path"))))
                != os.path.normcase(os.path.normpath(str(external["source_root"])))
                or snapshot.get("file_count") != external["entry_count"]
                or len(snapshot.get("files", [])) != external["entry_count"]
            ):
                errors.append("REVIEW_SCOPE_EXTERNAL_FILESYSTEM_SNAPSHOT_MISMATCH")
                continue
            files = snapshot["files"]
            valid_entries = (
                all(
                    isinstance(item, dict)
                    and set(item) == {"path", "bytes", "sha256"}
                    and _is_repo_relative_path_v2(item.get("path"))
                    and isinstance(item.get("bytes"), int)
                    and item["bytes"] >= 0
                    and isinstance(item.get("sha256"), str)
                    and re.fullmatch(r"[0-9a-f]{64}", item["sha256"])
                    for item in files
                )
                and len({item["path"].lower() for item in files}) == len(files)
            )
            if not valid_entries:
                errors.append("REVIEW_SCOPE_EXTERNAL_FILESYSTEM_SNAPSHOT_MISMATCH")
                continue
            projection = {
                "source_root": external["source_root"],
                "entries": [
                    {
                        "path": item["path"],
                        "size_bytes": item["bytes"],
                        "sha256": "sha256:" + item["sha256"],
                    }
                    for item in sorted(files, key=lambda value: value["path"].encode("utf-8"))
                ],
            }
            projection_raw = json.dumps(
                projection, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            if "sha256:" + hashlib.sha256(projection_raw).hexdigest() != external[
                "projection_sha256"
            ]:
                errors.append("REVIEW_SCOPE_EXTERNAL_FILESYSTEM_SNAPSHOT_MISMATCH")
    if projection_valid and sorted(projected) != receipt.get("actual_read_scope"):
        errors.append("REVIEW_SCOPE_PROJECTION_MISMATCH")
    return errors


def _at_least(version: object, minimum: str) -> bool:
    """True when a dotted numeric `version` is `minimum` or newer."""
    if not isinstance(version, str):
        return False
    try:
        return tuple(map(int, version.split("."))) >= tuple(map(int, minimum.split(".")))
    except ValueError:
        return False


def _round_justification(
    version: object,
    round_number: int,
    previous_round: int,
    blockers_by_round: dict[object, set[str]],
    verdicts_by_round: dict[object, list[object]],
    corrective_rounds: set[object],
    user_visible_rounds: set[object],
    confirmation_rounds: set[int],
    continuation_approvals: list[object],
    implementation_source: bool,
) -> list[str]:
    """Errors for opening `round_number` after `previous_round` (the only place that decides it)."""
    current = _at_least(version, "2.2.0")
    if blockers_by_round.get(previous_round):
        approved = any(
            isinstance(item, dict)
            and item.get("round") == round_number
            and isinstance(item.get("evidence"), str)
            and item["evidence"].strip()
            for item in continuation_approvals
        )
        if current and round_number >= 3 and not approved:
            return ["REVIEW_CONTINUATION_APPROVAL_MISSING"]
        return []
    if implementation_source:
        return []
    if round_number < 3 and not current:
        return []
    # At most one post-PASS corrective confirmation round, never chained. From 2.2.0 it
    # needs a user-visible corrective finding.
    previous_all_pass = bool(verdicts_by_round.get(previous_round)) and all(
        verdict == "PASS" for verdict in verdicts_by_round[previous_round]
    )
    confirmable_rounds = user_visible_rounds if current else corrective_rounds
    if previous_all_pass and previous_round in confirmable_rounds and previous_round not in confirmation_rounds:
        confirmation_rounds.add(round_number)
        return []
    return ["REVIEW_BLOCKING_CLOSURE_NOT_REQUIRED"]


def _check_risk_acceptance(
    artifact: dict[str, object], latest_round: int
) -> list[str]:
    acceptance = artifact.get("risk_acceptance")
    if artifact.get("status") != "RISK_ACCEPTED":
        return ["REVIEW_RISK_ACCEPTANCE_INVALID"] if acceptance is not None else []
    if not isinstance(acceptance, dict) or latest_round < 2:
        return ["REVIEW_RISK_ACCEPTANCE_INVALID"]
    accepted = acceptance.get("accepted_blocker_ids")
    if (
        not str(acceptance.get("evidence", "")).strip()
        or not accepted
        or set(accepted) != set(artifact.get("open_core_blockers", []))
    ):
        return ["REVIEW_RISK_ACCEPTANCE_INVALID"]
    return []


def _check_receipt_commit_order(
    receipts: list[object],
    ordered_round_candidates: list[tuple[int, dict[str, object]]],
    authority: object,
) -> list[str]:
    """A round's report commit descends from its candidate and precedes the next candidate."""
    errors: list[str] = []
    candidates = dict(ordered_round_candidates)

    def is_ancestor(root: Path, ancestor: object, descendant: object) -> bool | None:
        result = authority.run(
            root, "merge-base", "--is-ancestor", str(ancestor), str(descendant)
        )
        if result is None or result.returncode not in {0, 1}:
            errors.append("REVIEW_CANDIDATE_ANCESTRY_UNVERIFIABLE")
            return None
        return result.returncode == 0

    for receipt in receipts:
        if not isinstance(receipt, dict) or receipt.get("round") not in candidates:
            continue
        evidence = receipt.get("scope_evidence")
        report_commit = evidence.get("source_report_commit_oid") if isinstance(evidence, dict) else None
        candidate = candidates[receipt["round"]]
        root = Path(str(candidate.get("git_root"))).resolve()
        if is_ancestor(root, candidate.get("commit"), report_commit) is False:
            errors.append("REVIEW_RECEIPT_COMMIT_ORDER")
        following = candidates.get(receipt["round"] + 1)
        replayed = following is not None and any(
            number <= receipt["round"] and earlier.get("commit") == following.get("commit")
            for number, earlier in candidates.items()
        )
        if following is not None and not replayed and is_ancestor(root, report_commit, following.get("commit")) is False:
            errors.append("REVIEW_RECEIPT_COMMIT_ORDER")
    return errors


def _check_round_progression(
    version: object,
    implementation_source: bool,
    ordered_round_candidates: list[tuple[int, dict[str, object]]],
    blockers_by_round: dict[object, set[str]],
    verdicts_by_round: dict[object, list[object]],
    corrective_rounds: set[object],
    user_visible_rounds: set[object],
    continuation_approvals: list[object],
    proof_for: Callable[[object], object],
    authority: object,
) -> list[str]:
    errors: list[str] = []
    seen_candidate_ids: set[tuple[object, object]] = set()
    previous: tuple[int, dict[str, object]] | None = None
    confirmation_rounds: set[int] = set()
    for round_number, round_candidate in ordered_round_candidates:
        candidate_id = (round_candidate.get("commit"), round_candidate.get("document_revision"))
        if previous is not None:
            previous_round, previous_candidate = previous
            previous_id = (
                previous_candidate.get("commit"), previous_candidate.get("document_revision")
            )
            previous_blockers = blockers_by_round.get(previous_round, set())
            errors.extend(_round_justification(
                version, round_number, previous_round, blockers_by_round, verdicts_by_round,
                corrective_rounds, user_visible_rounds, confirmation_rounds,
                continuation_approvals, implementation_source,
            ))
            if round_number in confirmation_rounds and candidate_id == previous_id:
                errors.append("REVIEW_CORRECTIVE_CONFIRMATION_CANDIDATE_UNCHANGED")
            if candidate_id == previous_id:
                if previous_blockers:
                    errors.append("BLOCKER_CLOSURE_CANDIDATE_UNCHANGED")
            else:
                replayed = candidate_id in seen_candidate_ids
                if replayed:
                    errors.append("REVIEW_CANDIDATE_REPLAY")
                if implementation_source:
                    if replayed:
                        seen_candidate_ids.add(candidate_id)
                        previous = (round_number, round_candidate)
                        continue
                    previous_proof = proof_for(previous_candidate)
                    current_proof = proof_for(round_candidate)
                    if (
                        getattr(previous_proof, "document_kind", None) != "plan"
                        or getattr(current_proof, "document_kind", None) != "plan"
                    ):
                        errors.append("REVIEW_IMPLEMENTATION_SUBJECT_NOT_PLAN")
                    elif round_candidate.get("document_revision") != previous_candidate.get(
                        "document_revision"
                    ):
                        errors.append("REVIEW_IMPLEMENTATION_REVISION_DRIFT")
                    elif getattr(current_proof, "subject_blob_oid", None) != getattr(
                        previous_proof, "subject_blob_oid", None
                    ):
                        errors.append("REVIEW_IMPLEMENTATION_SUBJECT_DRIFT")
                    elif not previous_blockers:
                        errors.append("REVIEW_IMPLEMENTATION_SOURCE_ADVANCE_NOT_REQUIRED")
                    elif candidate_id not in seen_candidate_ids and authority is not None:
                        ancestry = authority.run(
                            Path(str(round_candidate.get("git_root"))).resolve(),
                            "merge-base",
                            "--is-ancestor",
                            str(previous_candidate.get("commit")),
                            str(round_candidate.get("commit")),
                        )
                        if ancestry is None or ancestry.returncode not in {0, 1}:
                            errors.append("REVIEW_CANDIDATE_ANCESTRY_UNVERIFIABLE")
                        elif ancestry.returncode == 1:
                            errors.append("REVIEW_CANDIDATE_COMMIT_NOT_DESCENDANT")
                        else:
                            merges = authority.run(
                                Path(str(round_candidate.get("git_root"))).resolve(),
                                "rev-list",
                                "--min-parents=2",
                                f"{previous_candidate.get('commit')}..{round_candidate.get('commit')}",
                            )
                            if merges is None or merges.returncode != 0:
                                errors.append("REVIEW_CANDIDATE_ANCESTRY_UNVERIFIABLE")
                            elif merges.stdout.strip():
                                errors.append("REVIEW_IMPLEMENTATION_MERGE_RANGE_UNSUPPORTED")
                else:
                    if round_candidate.get("commit") == previous_candidate.get("commit"):
                        errors.append("REVIEW_CANDIDATE_COMMIT_NOT_ADVANCED")
                    current_revision = _revision_tuple_v2(round_candidate.get("document_revision"))
                    previous_revision = _revision_tuple_v2(previous_candidate.get("document_revision"))
                    if (
                        current_revision is None
                        or previous_revision is None
                        or current_revision <= previous_revision
                    ):
                        errors.append("REVIEW_CANDIDATE_REVISION_NOT_INCREASING")
        seen_candidate_ids.add(candidate_id)
        previous = (round_number, round_candidate)
    return errors


def _validate_review_ledger_v2(artifact: dict[str, object]) -> list[str]:
    errors: list[str] = []
    implementation_source = (
        _at_least(artifact.get("schema_version"), "2.1.0")
        and artifact.get("candidate_progression") == "IMPLEMENTATION_SOURCE"
    )
    authority = git_candidate_revision._GitAuthority.create()
    proof_cache: dict[str, object] = {}

    def proof_for(value: object) -> object:
        key = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if key not in proof_cache:
            proof_cache[key] = (
                git_candidate_revision._validate_candidate_with_authority(
                    value, {"design", "plan"}, PLUGIN_ROOT, authority
                )
                if authority is not None
                else git_candidate_revision.CandidateProof(False, "GIT_IO")
            )
        return proof_cache[key]

    candidate = artifact.get("candidate")
    errors.extend(_git_candidate_proof_errors(candidate, proof_for(candidate)))
    author_id = artifact.get("author_id")
    required_rounds = artifact.get("required_rounds", [])
    required_axes = artifact.get("required_axes", [])
    required_sections = artifact.get("required_sections", [])
    required_edges = artifact.get("dependency_edges", [])
    required_invariants = artifact.get("global_invariants", [])
    receipts = artifact.get("receipts", [])
    if set(required_axes) != REQUIRED_REVIEW_AXES:
        errors.append("REVIEW_REQUIRED_AXES_INVALID")
    if (
        not isinstance(required_rounds, list)
        or (
            len(required_rounds) < 2
            and artifact.get("status") == "PASS"
            and not _at_least(artifact.get("schema_version"), "2.2.0")
        )
        or sorted(required_rounds) != list(range(1, max(required_rounds, default=0) + 1))
    ):
        errors.append("REVIEW_ROUND_COVERAGE_GAP")
    required_edge_pairs = {
        (edge.get("from"), edge.get("to"))
        for edge in required_edges
        if isinstance(edge, dict)
    }
    if len(required_edge_pairs) != len(required_edges) or any(
        source not in required_sections or target not in required_sections
        for source, target in required_edge_pairs
    ):
        errors.append("REVIEW_DEPENDENCY_COVERAGE_GAP")

    coverage: list[tuple[object, object]] = []
    receipts_by_round: dict[object, list[dict[str, object]]] = {}
    blockers_by_round: dict[object, set[str]] = {}
    corrective_rounds: set[object] = set()
    user_visible_rounds: set[object] = set()
    candidates_by_round: dict[object, list[object]] = {}
    verdicts_by_round: dict[object, list[object]] = {}
    if isinstance(receipts, list):
        for receipt in receipts:
            if not isinstance(receipt, dict):
                continue
            receipt_candidate = receipt.get("candidate")
            errors.extend(_git_candidate_proof_errors(receipt_candidate, proof_for(receipt_candidate)))
            if receipt.get("reviewer_id") == author_id or receipt.get("author_id") != author_id:
                errors.append("REVIEWER_ISOLATION_INVALID")
            round_number = receipt.get("round")
            coverage.append((round_number, receipt.get("axis")))
            receipts_by_round.setdefault(round_number, []).append(receipt)
            candidates_by_round.setdefault(round_number, []).append(receipt_candidate)
            verdicts_by_round.setdefault(round_number, []).append(receipt.get("verdict"))
            actual_read_scope = receipt.get("actual_read_scope", [])
            errors.extend(_validate_repo_relative_paths_v2(actual_read_scope))
            if _at_least(artifact.get("schema_version"), "2.1.0") and authority is not None:
                errors.extend(_scope_projection_errors_v2(receipt, authority))
            if (
                isinstance(receipt_candidate, dict)
                and receipt_candidate.get("subject_path") not in actual_read_scope
            ):
                errors.append("REVIEW_SUBJECT_NOT_READ")
            if set(receipt.get("sections", [])) != set(required_sections):
                errors.append("REVIEW_SECTION_COVERAGE_GAP")
            receipt_edges = receipt.get("dependency_edges", [])
            receipt_edge_pairs = {
                (edge.get("from"), edge.get("to"))
                for edge in receipt_edges
                if isinstance(edge, dict)
            }
            if len(receipt_edge_pairs) != len(receipt_edges) or receipt_edge_pairs != required_edge_pairs:
                errors.append("REVIEW_DEPENDENCY_COVERAGE_GAP")
            if set(receipt.get("global_invariants", [])) != set(required_invariants):
                errors.append("REVIEW_GLOBAL_INVARIANT_COVERAGE_GAP")
            findings = receipt.get("findings", [])
            receipt_blockers: set[str] = set()
            if isinstance(findings, list):
                for finding in findings:
                    if isinstance(finding, dict) and finding.get("disposition") == "CORE_CORRECTIVE":
                        corrective_rounds.add(round_number)
                        if finding.get("user_visible_effect") is True:
                            user_visible_rounds.add(round_number)
                    if isinstance(finding, dict) and finding.get("disposition") == "CORE_BLOCKING":
                        if finding.get("severity") not in {"BLOCKER", "HIGH"}:
                            errors.append("CORE_BLOCKING_SEVERITY_INVALID")
                        finding_id = finding.get("finding_id")
                        if isinstance(finding_id, str):
                            receipt_blockers.add(finding_id)
                            blockers_by_round.setdefault(round_number, set()).add(finding_id)
            if receipt.get("verdict") == "PASS" and receipt_blockers:
                errors.append("REVIEW_PASS_WITH_OPEN_BLOCKER")
            if receipt.get("verdict") == "BLOCKED" and not receipt_blockers:
                errors.append("REVIEW_BLOCKED_WITHOUT_CORE_BLOCKER")
    for round_receipts in receipts_by_round.values():
        reviewer_ids = [receipt.get("reviewer_id") for receipt in round_receipts]
        session_ids = [receipt.get("session_id") for receipt in round_receipts]
        if len(reviewer_ids) != len(set(reviewer_ids)) or len(session_ids) != len(set(session_ids)):
            errors.append("REVIEWER_ISOLATION_INVALID")
    for round_candidates in candidates_by_round.values():
        if not round_candidates or any(item != round_candidates[0] for item in round_candidates[1:]):
            errors.append("REVIEW_ROUND_CANDIDATE_MISMATCH")
    expected_coverage = {(round_number, axis) for round_number in required_rounds for axis in required_axes}
    if set(coverage) != expected_coverage or len(coverage) != len(expected_coverage):
        errors.append("REVIEW_COVERAGE_GAP")

    latest_round = max(required_rounds, default=0)
    latest_candidates = candidates_by_round.get(latest_round, [])
    if not latest_candidates or any(item != candidate for item in latest_candidates):
        errors.append("ACTIVE_GIT_CANDIDATE_MISMATCH")
    ordered_round_candidates: list[tuple[int, dict[str, object]]] = []
    for round_number in sorted(required_rounds):
        round_candidates = candidates_by_round.get(round_number, [])
        if (
            round_candidates
            and isinstance(round_candidates[0], dict)
            and all(item == round_candidates[0] for item in round_candidates[1:])
        ):
            ordered_round_candidates.append((round_number, round_candidates[0]))
    if isinstance(candidate, dict):
        active_subject = (candidate.get("git_root"), candidate.get("subject_path"))
        if any(
            (round_candidate.get("git_root"), round_candidate.get("subject_path")) != active_subject
            for _, round_candidate in ordered_round_candidates
        ):
            errors.append("REVIEW_SUBJECT_IDENTITY_DRIFT")
    errors.extend(_check_round_progression(
        artifact.get("schema_version"), implementation_source, ordered_round_candidates,
        blockers_by_round, verdicts_by_round, corrective_rounds, user_visible_rounds,
        artifact.get("continuation_approvals", []), proof_for, authority,
    ))
    active_blocking_ids = blockers_by_round.get(latest_round, set())
    if (
        latest_round == MAX_RIGOROUS_REVIEW_ROUND
        and active_blocking_ids
        and artifact.get("status") != "RISK_ACCEPTED"
    ):
        errors.append("REVIEW_LIMIT_REACHED")
    active_all_pass = bool(verdicts_by_round.get(latest_round)) and all(
        verdict == "PASS" for verdict in verdicts_by_round[latest_round]
    )
    if set(artifact.get("open_core_blockers", [])) != active_blocking_ids:
        errors.append("OPEN_CORE_BLOCKERS_MISMATCH")
    status = artifact.get("status")
    if status == "PASS" and (active_blocking_ids or not active_all_pass):
        errors.append("REVIEW_PASS_WITH_OPEN_BLOCKER")
    if status == "BLOCKED" and not active_blocking_ids:
        errors.append("REVIEW_BLOCKED_WITHOUT_CORE_BLOCKER")
    if _at_least(artifact.get("schema_version"), "2.2.0"):
        errors.extend(_check_risk_acceptance(artifact, latest_round))
        if authority is not None and isinstance(receipts, list):
            errors.extend(_check_receipt_commit_order(receipts, ordered_round_candidates, authority))
    if authority is None or not authority.finish():
        errors.append("GIT_CANDIDATE_VALIDATION_INTERNAL_ERROR")
    return errors


def _blob_line_count(authority: object, root: Path, spec: str) -> int | None:
    result = authority.run(root, "cat-file", "blob", spec)
    return len(result.stdout.splitlines()) if result is not None and result.returncode == 0 else None


def _ceremony_line_counts(artifact: dict[str, object], authority: object) -> tuple[int, int] | None:
    """(report_lines, subject_lines), or None when any blob cannot be read."""
    candidate = artifact.get("candidate", {})
    root = Path(str(candidate.get("git_root"))).resolve()
    subject = _blob_line_count(authority, root, f"{candidate.get('commit')}:{candidate.get('subject_path')}")
    reports: dict[tuple[object, object], str] = {}
    for receipt in artifact.get("receipts", []):
        reports[(receipt.get("round"), receipt.get("axis"))] = receipt["scope_evidence"]["source_report_blob_oid"]
    counts = [_blob_line_count(authority, root, blob) for blob in reports.values()]
    if subject is None or None in counts:
        return None
    return sum(counts), subject


def review_ceremony(artifact: dict[str, object]) -> tuple[dict[str, object], list[str]]:
    """Review ceremony cost of a schema-valid 2.2.0 ledger: (`ceremony`, `warnings`)."""
    findings: dict[str, int] = {}
    for receipt in artifact.get("receipts", []):
        for finding in receipt.get("findings", []):
            disposition = str(finding.get("disposition"))
            findings[disposition] = findings.get(disposition, 0) + 1
    ceremony: dict[str, object] = {"rounds": len(artifact.get("required_rounds", [])), "findings": findings}
    warnings: list[str] = []
    authority = git_candidate_revision._GitAuthority.create()
    counts = _ceremony_line_counts(artifact, authority) if authority is not None else None
    if counts is None or not authority.finish():
        warnings.append("REVIEW_CEREMONY_UNAVAILABLE")
    else:
        ceremony["report_lines"], ceremony["subject_lines"] = counts
    if ceremony["rounds"] >= 3 or (counts is not None and counts[0] > 2 * counts[1]):
        warnings.append("REVIEW_CEREMONY_HIGH")
    return ceremony, warnings


def _validate_workspace_baseline_v2(artifact: dict[str, object]) -> list[str]:
    errors: list[str] = []
    for field in (
        "in_scope_tracked_dirty", "in_scope_untracked", "preserved_unrelated_dirty", "expected_paths"
    ):
        errors.extend(_validate_repo_relative_paths_v2(artifact.get(field, [])))
    in_scope = set(artifact.get("in_scope_tracked_dirty", [])) | set(artifact.get("in_scope_untracked", []))
    unrelated = set(artifact.get("preserved_unrelated_dirty", []))
    if in_scope & unrelated:
        errors.append("WORKSPACE_DIRTY_OWNERSHIP_CONFLICT")
    return errors


def _validate_progress_record_v2(artifact: dict[str, object]) -> list[str]:
    errors: list[str] = []
    for field in ("owner_paths", "expected_paths", "ownership_conflicts"):
        errors.extend(_validate_repo_relative_paths_v2(artifact.get(field, [])))
    owner_paths = set(artifact.get("owner_paths", []))
    expected_paths = set(artifact.get("expected_paths", []))
    discoveries = artifact.get("discoveries", [])
    if isinstance(discoveries, list):
        for discovery in discoveries:
            if isinstance(discovery, dict):
                if not _is_repo_relative_path_v2(discovery.get("path")):
                    errors.append("REPO_RELATIVE_PATH_REQUIRED")
                if discovery.get("path") not in owner_paths | expected_paths:
                    errors.append("OWNERSHIP_CONFLICT")
    ownership_conflicts = artifact.get("ownership_conflicts", [])
    amendments = artifact.get("semantic_amendments", [])
    amendment_required = artifact.get("amendment_required") is True
    if ownership_conflicts:
        errors.append("OWNERSHIP_CONFLICT")
    if bool(amendments) != amendment_required:
        errors.append("SEMANTIC_AMENDMENT_FLAG_INVALID")
    if amendments and artifact.get("status") != "BLOCKED":
        errors.append("SEMANTIC_AMENDMENT_REQUIRED")
    if ownership_conflicts and artifact.get("status") != "BLOCKED":
        errors.append("OWNERSHIP_CONFLICT_NOT_BLOCKED")
    return errors


def _validate_version_surface_registry_v2(artifact: dict[str, object]) -> list[str]:
    surfaces = artifact.get("surfaces", [])
    identifiers = [item.get("surface_id") for item in surfaces if isinstance(item, dict)]
    return ["VERSION_SURFACE_DUPLICATE"] if len(identifiers) != len(set(identifiers)) else []


def validate_companion_artifact_v2(artifact: dict[str, object]) -> list[str]:
    errors: list[str] = []
    try:
        _validate_local_defs_schema(artifact, V2_SCHEMA, "document_workflow_artifact_v2")
    except (OSError, json.JSONDecodeError, SchemaValidationError) as exc:
        return [f"ARTIFACT_SCHEMA_V2_INVALID: {exc}"]
    validators = {
        "git_candidate": lambda value: _validate_git_candidate_v2({
            key: value[key] for key in ("git_root", "commit", "subject_path", "document_revision")
        }),
        "review_ledger": _validate_review_ledger_v2,
        "workspace_baseline": _validate_workspace_baseline_v2,
        "progress_record": _validate_progress_record_v2,
        "version_surface_registry": _validate_version_surface_registry_v2,
    }
    validator = validators.get(str(artifact.get("artifact_type")))
    if validator is None:
        return ["ARTIFACT_TYPE_V2_UNSUPPORTED"]
    errors.extend(validator(artifact))
    return sorted(set(errors))


def validate_companion_artifact(artifact: dict[str, object]) -> list[str]:
    versions = _schema_versions(artifact)
    if len(versions) > 1:
        return ["ARTIFACT_SCHEMA_VERSION_MIXED"]
    version = artifact.get("schema_version")
    if version in {"2.0.0", "2.1.0", "2.2.0"}:
        return validate_companion_artifact_v2(artifact)
    return ["ARTIFACT_SCHEMA_VERSION_UNSUPPORTED"]


def validate_default_companion_artifact(artifact: dict[str, object]) -> list[str]:
    """Validate the active Git-native companion contract."""

    versions = _schema_versions(artifact)
    if len(versions) > 1:
        return ["ARTIFACT_SCHEMA_VERSION_MIXED"]
    return validate_companion_artifact(artifact)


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


def _without_code(text: str) -> str:
    """Drop fenced blocks and inline `code` spans: placeholders quoted as
    examples (e.g. a "{{session_id}}" header value) are content, not template
    leftovers."""
    return re.sub(r"`[^`\n]*`", "", _without_fenced_blocks(text))


def headings(text: str) -> list[str]:
    return [
        m.group(1).strip().lower()
        for m in re.finditer(r"^#{1,6}\s+(.+?)\s*$", _without_fenced_blocks(text), re.MULTILINE)
    ]


def _heading_matches(heading: str, alias: str) -> bool:
    """Bounded alias match: exact, prefix, or suffix. A mid-string hit such as
    '待决策事项' for alias '决策' no longer counts as section presence."""
    return heading == alias or heading.startswith(alias) or heading.endswith(alias)


def _strip_inline_code(value: str) -> str:
    value = value.strip()
    return value[1:-1].strip() if len(value) >= 2 and value.startswith("`") and value.endswith("`") else value


def _markdown_row(line: str) -> list[str] | None:
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|"):
        return None
    return [cell.strip() for cell in stripped[1:-1].split("|")]


def _heading_section(text: str, level: int, title: str) -> str | None:
    pattern = re.compile(
        rf"^{'#' * level}\s+{re.escape(title)}\s*$([\s\S]*?)(?=^#{{1,{level}}}\s+|\Z)",
        re.MULTILINE | re.IGNORECASE,
    )
    match = pattern.search(_without_fenced_blocks(text))
    return match.group(1) if match else None


def _heading_section_by_alias(text: str, level: int, aliases: tuple[str, ...]) -> str | None:
    without_fences = _without_fenced_blocks(text)
    pattern = re.compile(
        rf"^{'#' * level}\s+(.+?)\s*$([\s\S]*?)(?=^#{{1,{level}}}\s+|\Z)",
        re.MULTILINE,
    )
    for match in pattern.finditer(without_fences):
        heading = match.group(1).strip().lower()
        if any(_heading_matches(heading, alias.lower()) for alias in aliases):
            return match.group(2)
    return None


def _table_after_heading(section: str, title: str) -> tuple[list[str], list[list[str]]] | None:
    match = re.search(
        rf"^###\s+{re.escape(title)}\s*$([\s\S]*?)(?=^###\s+|\Z)",
        section,
        re.MULTILINE | re.IGNORECASE,
    )
    if not match:
        return None
    lines = [line for line in match.group(1).splitlines() if line.strip()]
    table_start = next((index for index, line in enumerate(lines) if _markdown_row(line)), None)
    if table_start is None or table_start + 1 >= len(lines):
        return None
    header = _markdown_row(lines[table_start])
    separator = _markdown_row(lines[table_start + 1])
    if header is None or separator is None or len(separator) != len(header):
        return None
    if any(re.fullmatch(r":?-{3,}:?", cell) is None for cell in separator):
        return None
    rows: list[list[str]] = []
    for line in lines[table_start + 2:]:
        row = _markdown_row(line)
        if row is None:
            break
        rows.append(row)
    return header, rows


def _has_placeholder(row: list[str]) -> bool:
    return any(re.search(r"\{\{[^{}]+\}\}", cell) for cell in row)


def _has_subsection_heading(section: str, title: str) -> bool:
    return (
        re.search(
            rf"^###\s+{re.escape(title)}\s*$",
            section,
            re.MULTILINE | re.IGNORECASE,
        )
        is not None
    )


def _validate_plan_capability_discovery(text: str, allow_placeholders: bool) -> list[str]:
    section = _heading_section(text, 2, "Capability Discovery")
    if section is None:
        return ["CAPABILITY_DISCOVERY_MISSING"]

    decisions_title = "Capability decisions"
    decisions_columns = CAPABILITY_TABLE_COLUMNS[decisions_title]
    parsed_decisions = _table_after_heading(section, decisions_title)
    if (
        parsed_decisions is None
        or tuple(parsed_decisions[0]) != decisions_columns
        or not parsed_decisions[1]
    ):
        return ["CAPABILITY_DISCOVERY_MISSING"]
    if any(len(row) != len(decisions_columns) for row in parsed_decisions[1]):
        return ["CAPABILITY_REUSE_UNPROVEN"]

    decision_rows = parsed_decisions[1]
    decisions_by_id: dict[str, str] = {}
    if allow_placeholders and any(_has_placeholder(row) for row in decision_rows):
        decision_ids: set[str] = set()
    else:
        if any(any(not cell.strip() for cell in row) for row in decision_rows):
            return ["CAPABILITY_REUSE_UNPROVEN"]
        decision_ids = {_strip_inline_code(row[0]) for row in decision_rows}
        if len(decision_ids) != len(decision_rows) or any(
            re.fullmatch(r"CAP-[0-9]{2}", capability_id) is None
            for capability_id in decision_ids
        ):
            return ["CAPABILITY_REUSE_UNPROVEN"]
        for row in decision_rows:
            decision = _strip_inline_code(row[5])
            proven_gap = _strip_inline_code(row[6])
            if decision not in CAPABILITY_DECISIONS:
                return ["CAPABILITY_REUSE_UNPROVEN"]
            if decision == "MINIMAL_NEW_MODULE" and proven_gap.lower() == "none":
                return ["CAPABILITY_REUSE_UNPROVEN"]
            decisions_by_id[_strip_inline_code(row[0])] = decision

    requires_new_module = any(
        decision == "MINIMAL_NEW_MODULE" for decision in decisions_by_id.values()
    )

    optional_tables: dict[str, list[list[str]] | None] = {}
    for title in ("New module candidates", "Rejected new tools"):
        expected_columns = CAPABILITY_TABLE_COLUMNS[title]
        if not _has_subsection_heading(section, title):
            if requires_new_module:
                return ["CAPABILITY_DISCOVERY_MISSING"]
            optional_tables[title] = None
            continue
        parsed = _table_after_heading(section, title)
        if parsed is None or tuple(parsed[0]) != expected_columns or not parsed[1]:
            return ["CAPABILITY_DISCOVERY_MISSING"]
        if any(len(row) != len(expected_columns) for row in parsed[1]):
            return ["CAPABILITY_REUSE_UNPROVEN"]
        optional_tables[title] = parsed[1]

    candidate_rows = optional_tables["New module candidates"]
    if candidate_rows is not None:
        candidate_values = [_strip_inline_code(row[0]) for row in candidate_rows]
        sentinel_candidates = [row for row, value in zip(candidate_rows, candidate_values) if value == "NONE"]
        real_candidates = [row for row, value in zip(candidate_rows, candidate_values) if value != "NONE"]
        if sentinel_candidates:
            if len(candidate_rows) != 1 or any(
                _strip_inline_code(cell).lower() != "none" for cell in sentinel_candidates[0][1:]
            ):
                return ["CAPABILITY_REUSE_UNPROVEN"]
        else:
            candidate_ids: set[str] = set()
            linked_capabilities: set[str] = set()
            for row in real_candidates:
                if allow_placeholders and _has_placeholder(row):
                    continue
                normalized = [_strip_inline_code(cell) for cell in row]
                if any(not cell or cell.lower() == "none" for cell in normalized):
                    return ["CAPABILITY_REUSE_UNPROVEN"]
                if normalized[0] in candidate_ids or normalized[1] in linked_capabilities:
                    return ["CAPABILITY_REUSE_UNPROVEN"]
                candidate_ids.add(normalized[0])
                linked_capabilities.add(normalized[1])
                if normalized[1] not in decision_ids:
                    return ["CAPABILITY_REUSE_UNPROVEN"]
                if decisions_by_id.get(normalized[1]) != "MINIMAL_NEW_MODULE":
                    return ["CAPABILITY_REUSE_UNPROVEN"]
            if {
                capability_id for capability_id, decision in decisions_by_id.items()
                if decision == "MINIMAL_NEW_MODULE"
            } != linked_capabilities:
                return ["CAPABILITY_REUSE_UNPROVEN"]

    rejected_rows = optional_tables["Rejected new tools"]
    if rejected_rows is not None:
        rejected_values = [_strip_inline_code(row[0]) for row in rejected_rows]
        sentinel_rejected = [row for row, value in zip(rejected_rows, rejected_values) if value == "NONE"]
        if sentinel_rejected:
            if len(rejected_rows) != 1 or any(
                _strip_inline_code(cell).lower() != "none" for cell in sentinel_rejected[0][1:]
            ):
                return ["CAPABILITY_REUSE_UNPROVEN"]
        else:
            for row in rejected_rows:
                if allow_placeholders and _has_placeholder(row):
                    continue
                normalized = [_strip_inline_code(cell) for cell in row]
                if any(not cell or cell.lower() == "none" for cell in normalized):
                    return ["CAPABILITY_REUSE_UNPROVEN"]
                if normalized[1] not in decision_ids:
                    return ["CAPABILITY_REUSE_UNPROVEN"]
    return []


def _validate_plan_external_action_applicability(text: str, allow_placeholders: bool) -> list[str]:
    scope = _heading_section_by_alias(text, 2, REQUIRED_ALIASES["scope"])
    if scope is None:
        return ["PLAN_EXTERNAL_ACTION_APPLICABILITY_MISSING"]
    values = re.findall(r"host_or_non_offline_action\s*=\s*([^\s`。；;,|]+)", scope)
    if not values:
        return ["PLAN_EXTERNAL_ACTION_APPLICABILITY_MISSING"]
    if allow_placeholders and len(values) == 1 and re.fullmatch(r"\{\{[^{}]+\}\}", values[0]):
        return []
    if len(values) != 1 or values[0] not in {"NOT_APPLICABLE", "REQUIRED"}:
        return ["PLAN_EXTERNAL_ACTION_APPLICABILITY_INVALID"]
    return []


PLAN_PART_FIELDS = ("文件", "动作", "验证", "完成标准", "依赖")
_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)\s]*)\)")


def _field_present(block: str, field: str) -> bool:
    return re.search(rf"^\s*[-*]\s*{field}\s*[:：]\s*\S", block, re.MULTILINE) is not None


def _task_blocks(section: str) -> list[tuple[str, str]]:
    """(heading, body) for each level-3 task block in a section."""
    return [(m.group(1).strip(), m.group(2)) for m in re.finditer(
        r"^###\s+(.+?)\s*$([\s\S]*?)(?=^#{1,3}\s+|\Z)", section, re.MULTILINE)]


def _heading_anchors(heading: str) -> set[str]:
    slug = re.sub(r"[^\w\- ]", "", heading.lower()).strip().replace(" ", "-")
    return {slug, heading.split()[0].lower()}


def _validate_plan_part_format(text: str, allow_placeholders: bool) -> list[str]:
    """Format checks for a plan-part file; the master link is checked by the caller."""
    body = _without_fenced_blocks(text)
    errors: list[str] = []
    first = text.lstrip().splitlines()[0] if text.strip() else ""
    if not re.match(r"<!--\s*template_id:\s*plan-part\b", first) and not allow_placeholders:
        errors.append("PLAN_PART_KIND_INVALID: missing plan-part template comment")
    if re.search(r"^>\s*(?:状态|Status)\s*[:：]", body, re.MULTILINE) or re.search(
            r"\|\s*(?:Version|版本)\s*\|", body, re.IGNORECASE):
        errors.append("PLAN_PART_KIND_INVALID: plan-part must not carry a status line or revision table")
    if not re.search(r"^>\s*所属计划\s*[:：]\s*\[[^\]]+\]\([^)\s]+\)", body, re.MULTILINE):
        errors.append("PLAN_PART_BACKLINK_MISSING: missing 所属计划 link")
    blocks = _task_blocks(body)
    if not blocks:
        errors.append("PLAN_PART_TASK_INCOMPLETE: no task blocks")
    for heading, block in blocks:
        errors.extend(_part_task_missing(heading, block))
    return errors


def _part_task_missing(heading: str, block: str) -> list[str]:
    missing = [f for f in PLAN_PART_FIELDS if not _field_present(block, f)]
    return [f"PLAN_PART_TASK_INCOMPLETE: {heading} lacks {', '.join(missing)}"] if missing else []


def _validate_plan_parts(path: Path, text: str) -> list[str]:
    """Follow `- 任务包: [text](path#anchor)` links in the master plan's task blocks."""
    section = _heading_section_by_alias(text, 2, REQUIRED_ALIASES["tasks"])
    if section is None:
        return []
    errors: list[str] = []
    for heading, block in _task_blocks(section):
        line = re.search(r"^\s*[-*]\s*任务包\s*[:：]\s*(.+)$", block, re.MULTILINE)
        if not line:
            continue
        link = _LINK_RE.search(line.group(1))
        target_ref = link.group(1) if link else ""
        rel, _, anchor = target_ref.partition("#")
        if not rel or re.match(r"^(?:[a-z][a-z0-9+.-]*:|/)", rel, re.IGNORECASE):
            errors.append(f"PLAN_PART_LINK_BROKEN: {heading}: invalid 任务包 link")
            continue
        target = (path.parent / rel).resolve()
        if not target.is_file():
            errors.append(f"PLAN_PART_LINK_BROKEN: {heading}: {rel} not found")
            continue
        try:
            part_text = _without_fenced_blocks(target.read_text(encoding="utf-8"))
        except UnicodeDecodeError:
            errors.append(f"PLAN_PART_LINK_BROKEN: {heading}: {rel} is not UTF-8")
            continue
        if not re.match(r"<!--\s*template_id:\s*plan-part\b", part_text.lstrip()):
            errors.append(f"PLAN_PART_KIND_INVALID: {rel} is not a plan-part")
            continue
        task = next(((h, b) for h, b in _task_blocks(part_text) if anchor and anchor in _heading_anchors(h)), None)
        if task is None:
            errors.append(f"PLAN_PART_LINK_BROKEN: {heading}: anchor #{anchor} not found in {rel}")
            continue
        back = re.search(r"^>\s*所属计划\s*[:：]\s*\[[^\]]+\]\(([^)\s#]+)", part_text, re.MULTILINE)
        if not back or (target.parent / back.group(1)).resolve() != path.resolve():
            errors.append(f"PLAN_PART_BACKLINK_MISSING: {rel} does not link back to this plan")
            continue
        errors.extend(_part_task_missing(task[0], task[1]))
    return errors


DOC_LINK_KINDS = {"design", "plan", "review", "runbook"}
_DOC_REF_RE = re.compile(r"[A-Za-z0-9_.-][A-Za-z0-9_./-]*\.md")
_INLINE_SPAN_RE = re.compile(r"`([^`\n]+)`")
_LINK_TEXT_RE = re.compile(r"\[[^\]\n]*\](?=[(\[])")


def _tracked_markdown(directory: Path) -> tuple[str, set[str]] | None:
    """Return (git root, tracked repo-relative .md paths) or None outside a repository."""
    try:
        top = subprocess.run(
            ["git", "-C", str(directory), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, encoding="utf-8", timeout=10, check=False,
        )
        if top.returncode != 0 or not top.stdout.strip():
            return None
        root = top.stdout.strip()
        listed = subprocess.run(
            ["git", "-C", root, "ls-files", "-z", "--", "*.md"],
            capture_output=True, text=True, encoding="utf-8", timeout=30, check=False,
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
    if listed.returncode != 0:
        return None
    return root, {item for item in listed.stdout.split("\0") if item}


def _doc_link_lines(text: str):
    """Yield (line number, line) outside fenced blocks and the revision-history section."""
    fence: str | None = None
    skip_level: int | None = None
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if fence is None and (stripped.startswith("```") or stripped.startswith("~~~")):
            fence = stripped[:3]
            continue
        if fence is not None:
            if stripped.startswith(fence):
                fence = None
            continue
        heading = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if heading:
            level = len(heading.group(1))
            if skip_level is not None and level <= skip_level:
                skip_level = None
            if skip_level is None and any(
                _heading_matches(heading.group(2).strip().lower(), alias)
                for alias in REQUIRED_ALIASES["revision history"]
            ):
                skip_level = level
            continue
        if skip_level is None:
            yield number, line


def _check_doc_links(path: Path, text: str) -> list[str]:
    """Report inline-code references to tracked .md files that should be relative links."""
    path = path.resolve()
    tracked = _tracked_markdown(path.parent)
    if tracked is None:
        return []
    root, files = tracked
    try:
        doc_dir = posixpath.dirname(path.relative_to(Path(root).resolve()).as_posix())
    except ValueError:
        return []
    errors: list[str] = []
    for number, line in _doc_link_lines(text):
        link_ranges = [match.span() for match in _LINK_TEXT_RE.finditer(line)]
        for match in _INLINE_SPAN_RE.finditer(line):
            if any(start <= match.start() and match.end() <= end for start, end in link_ranges):
                continue
            span = match.group(1)
            if _DOC_REF_RE.fullmatch(span) is None:
                continue
            bases = [doc_dir] if "/" not in span else [doc_dir, ""]
            for base in bases:
                target = posixpath.normpath(posixpath.join(base, span))
                if target == ".." or target.startswith("../"):
                    continue
                if target in files:
                    relative = posixpath.relpath(target, doc_dir or ".")
                    errors.append(f"DOC_REF_NOT_LINKED: {number}: `{span}` → [{span}]({relative})")
                    break
    return errors


def validate(path: Path, kind: str, allow_placeholders: bool) -> list[str]:
    errors: list[str] = []
    if not path.is_file():
        return [f"FILE_MISSING: {path}"]
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        return [f"DOCUMENT_NOT_UTF8: {path}: {exc}"]
    found = headings(text)
    if kind in {"design", "plan"} and not allow_placeholders:
        errors.extend(git_candidate_revision.validate_document_identity(text, {kind}))
        seen: set[str] = set()
        for line in text.splitlines():
            if line.startswith("## "):
                title = line[3:].strip().casefold()
                if title in seen:
                    errors.append(f"DUPLICATE_SECTION: {line[3:].strip()}")
                seen.add(title)
            if "`r`n" in line:
                errors.append("LITERAL_NEWLINE_ESCAPE: replace PowerShell escape text with actual newlines")
    for required in REQUIRED[kind]:
        aliases = REQUIRED_ALIASES.get(required, (required,))
        if not any(any(_heading_matches(heading, alias) for alias in aliases) for heading in found):
            if not (kind == "plan" and required == "capability discovery"):
                errors.append(f"REQUIRED_SECTION_MISSING: {required}")
    if kind == "plan":
        errors.extend(_validate_plan_capability_discovery(text, allow_placeholders))
        errors.extend(_validate_plan_external_action_applicability(text, allow_placeholders))
        errors.extend(_validate_plan_parts(path, text))
    if kind == "plan-part":
        errors.extend(_validate_plan_part_format(text, allow_placeholders))
    if kind in {"design", "plan"} and not re.search(
        r"\|\s*(?:Version|版本)\s*\|(?=[^\r\n]*(?:Date|日期))(?=[^\r\n]*(?:Author|作者))",
        text,
        re.IGNORECASE,
    ):
        errors.append("REVISION_TABLE_MISSING")
    if kind == "review" and not re.search(r"(?:\bPASS\b|\bBLOCKED\b|PASS_or_BLOCKED)", text):
        errors.append("REVIEW_VERDICT_MISSING")
    if kind == "split-index" and not re.search(r"\[[^]]+\]\([^)]+\)", text):
        errors.append("CHILD_LINK_MISSING")
    if kind in DOC_LINK_KINDS:
        errors.extend(_check_doc_links(path, text))
    if not allow_placeholders and re.search(r"\{\{[^{}]+\}\}", _without_code(text)):
        errors.append("UNRESOLVED_PLACEHOLDER")
    return errors


def validate_bundle(root: Path) -> list[str]:
    errors: list[str] = []
    index_path = root / "templates.json"
    try:
        data = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"TEMPLATE_INDEX_INVALID: {exc}"]
    if data.get("skill") != "inhere-doc-workflow":
        errors.append("TEMPLATE_INDEX_SKILL_MISMATCH")
    templates = data.get("templates", {})
    if set(templates) != EXPECTED_TEMPLATES:
        errors.append("TEMPLATE_SET_MISMATCH")
    for template_id, item in templates.items():
        rel = item.get("path", "")
        version = item.get("version", "")
        path = (root / rel).resolve()
        if not path.is_relative_to(root.resolve()):
            errors.append(f"TEMPLATE_PATH_ESCAPE: {template_id}")
            continue
        if not re.fullmatch(r"\d+\.\d+\.\d+", version):
            errors.append(f"TEMPLATE_VERSION_INVALID: {template_id}")
        errors.extend(f"{template_id}: {e}" for e in validate(path, template_id, True))
        if path.is_file() and f"template_id: {template_id}; template_version: {version}" not in path.read_text(encoding="utf-8"):
            errors.append(f"TEMPLATE_HEADER_MISMATCH: {template_id}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("document", nargs="?", type=Path)
    parser.add_argument("--kind", choices=sorted(REQUIRED))
    parser.add_argument("--allow-placeholders", action="store_true")
    parser.add_argument("--check-bundle", action="store_true")
    parser.add_argument("--companion", type=Path)
    args = parser.parse_args()
    artifact: object = None
    root = Path(__file__).resolve().parents[1]
    if args.check_bundle:
        errors = validate_bundle(root)
    elif args.companion:
        try:
            artifact = _strict_json_loads(args.companion.read_text(encoding="utf-8"))
            if isinstance(artifact, dict):
                artifact = path_placeholders.expand_artifact(artifact, args.companion.resolve().parent)
            errors = validate_default_companion_artifact(artifact) if isinstance(artifact, dict) else ["ARTIFACT_NOT_OBJECT"]
        except path_placeholders.PlaceholderError as exc:
            artifact = None
            errors = [str(exc)]
        except (OSError, UnicodeError, ValueError) as exc:
            errors = [f"COMPANION_INVALID: {exc}"]
    elif args.document and args.kind:
        errors = validate(args.document.resolve(), args.kind, args.allow_placeholders)
    else:
        parser.error("provide --check-bundle, --companion PATH, or --kind KIND DOCUMENT")
    result = {"ok": not errors, "errors": errors}
    if (
        args.companion
        and isinstance(artifact, dict)
        and artifact.get("artifact_type") == "review_ledger"
        and _at_least(artifact.get("schema_version"), "2.2.0")
        and not any(error.startswith("ARTIFACT_SCHEMA") for error in errors)
    ):
        result["ceremony"], result["warnings"] = review_ceremony(artifact)
    diagnostics = [{"cause_code": code, "repair_hint": git_candidate_revision.REPAIR_HINTS[code]}
                   for code in errors if code in git_candidate_revision.REPAIR_HINTS]
    if diagnostics:
        result["diagnostics"] = diagnostics
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
