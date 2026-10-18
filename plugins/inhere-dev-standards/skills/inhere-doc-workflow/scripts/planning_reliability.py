#!/usr/bin/env python3
"""Git-native document workflow artifact producers."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence


V2_SCHEMA_VERSION = "2.0.0"
RETROSPECTIVE_TRIGGER_OWNERS = {"PLAN_CLOSURE_PROGRESS", "SUPMODE_COMPLETION"}
RETROSPECTIVE_NON_TRIGGER_SOURCES = {"RENDER", "RECOVERY", "SECOND_RUN", "COMPETITOR"}


class ReliabilityError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


def strict_json_loads(raw: str | bytes) -> Any:
    """Load strict JSON and reject duplicate keys and non-finite numbers."""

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


def build_git_candidate_v2(
    *, git_root: str, commit: str, subject_path: str, document_revision: str
) -> dict[str, Any]:
    return {
        "artifact_type": "git_candidate",
        "schema_version": V2_SCHEMA_VERSION,
        "git_root": git_root,
        "commit": commit,
        "subject_path": subject_path,
        "document_revision": document_revision,
    }


def build_review_ledger_v2(
    *, candidate: Mapping[str, Any], author_id: str, required_rounds: Sequence[int],
    required_sections: Sequence[str], required_axes: Sequence[str],
    receipts: Sequence[Mapping[str, Any]], dependency_edges: Sequence[Mapping[str, Any]],
    global_invariants: Sequence[str], open_core_blockers: Sequence[str], status: str,
) -> dict[str, Any]:
    return {
        "artifact_type": "review_ledger",
        "schema_version": V2_SCHEMA_VERSION,
        "candidate": _v2_copy(candidate),
        "author_id": author_id,
        "required_rounds": list(required_rounds),
        "required_sections": list(required_sections),
        "required_axes": list(required_axes),
        "receipts": _v2_copy(list(receipts)),
        "dependency_edges": _v2_copy(list(dependency_edges)),
        "global_invariants": list(global_invariants),
        "open_core_blockers": list(open_core_blockers),
        "status": status,
    }


def build_workspace_baseline_v2(
    *, git_root: str, branch: str, head: str, worktree_status: Sequence[str],
    in_scope_tracked_dirty: Sequence[str], in_scope_untracked: Sequence[str],
    preserved_unrelated_dirty: Sequence[str], expected_paths: Sequence[str],
    expected_symbols: Sequence[str], dependencies: Sequence[str], authorities: Sequence[str],
    prohibited_lifecycle_actions: Sequence[str],
) -> dict[str, Any]:
    return {
        "artifact_type": "workspace_baseline",
        "schema_version": V2_SCHEMA_VERSION,
        "git_root": git_root,
        "branch": branch,
        "head": head,
        "worktree_status": list(worktree_status),
        "in_scope_tracked_dirty": list(in_scope_tracked_dirty),
        "in_scope_untracked": list(in_scope_untracked),
        "preserved_unrelated_dirty": list(preserved_unrelated_dirty),
        "expected_paths": list(expected_paths),
        "expected_symbols": list(expected_symbols),
        "dependencies": list(dependencies),
        "authorities": list(authorities),
        "prohibited_lifecycle_actions": list(prohibited_lifecycle_actions),
    }


def build_progress_record_v2(
    *, task_id: str, stage: str, owner: str, owner_paths: Sequence[str], status: str,
    expected_paths: Sequence[str], discoveries: Sequence[Mapping[str, Any]],
    ownership_conflicts: Sequence[str], semantic_amendments: Sequence[Mapping[str, Any]],
    amendment_required: bool, validation: Sequence[Mapping[str, Any]], commits: Sequence[str],
    lifecycle: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "artifact_type": "progress_record",
        "schema_version": V2_SCHEMA_VERSION,
        "task_id": task_id,
        "stage": stage,
        "owner": owner,
        "owner_paths": list(owner_paths),
        "status": status,
        "expected_paths": list(expected_paths),
        "discoveries": _v2_copy(list(discoveries)),
        "ownership_conflicts": list(ownership_conflicts),
        "semantic_amendments": _v2_copy(list(semantic_amendments)),
        "amendment_required": amendment_required,
        "validation": _v2_copy(list(validation)),
        "commits": list(commits),
        "lifecycle": _v2_copy(lifecycle),
    }


def evaluate_retrospective_prompt(
    *, plan_candidate: Mapping[str, Any], trigger_owner: str,
    trigger_source: str, prior_complete_state: str,
    unique_complete_write_succeeded: bool,
) -> dict[str, Any]:
    """Return the one-shot prompt decision for a terminal plan completion.

    Plan-closure progress owns the non-SUPMODE Full path; the same candidate
    identity and prior-proof/unique-write ordering are used by SUPMODE so the
    two lifecycle owners cannot emit duplicate prompts.
    """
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


def complete_progress_transition(
    progress: Mapping[str, Any], *, plan_candidate: Mapping[str, Any],
    prior_complete_state: str, unique_complete_write_succeeded: bool,
) -> dict[str, Any]:
    """Close a non-SUPMODE Full progress record and project its one-shot prompt."""
    if progress.get("status") != "COMPLETE":
        return {"status": "NO_PROMPT", "prompt_count": 0}
    return evaluate_retrospective_prompt(
        plan_candidate=plan_candidate,
        trigger_owner="PLAN_CLOSURE_PROGRESS",
        trigger_source="FIRST_COMPLETE_TRANSITION",
        prior_complete_state=prior_complete_state,
        unique_complete_write_succeeded=unique_complete_write_succeeded,
    )


VERSION_SURFACE_REGISTRY_2_1 = "2.1.0"


def build_version_surface_registry_v2(
    *,
    registry_version: str,
    surfaces: Sequence[Mapping[str, Any]],
    unrelated_literals: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a version-surface registry; 2.1.0 adds registered unrelated literals."""

    if registry_version == VERSION_SURFACE_REGISTRY_2_1:
        return {
            "artifact_type": "version_surface_registry",
            "schema_version": VERSION_SURFACE_REGISTRY_2_1,
            "registry_version": registry_version,
            "surfaces": _v2_copy(list(surfaces)),
            "unrelated_literals": _v2_copy(list(unrelated_literals or [])),
        }
    if unrelated_literals:
        raise ValueError("unrelated_literals require registry_version 2.1.0")
    return {
        "artifact_type": "version_surface_registry",
        "schema_version": V2_SCHEMA_VERSION,
        "registry_version": registry_version,
        "surfaces": _v2_copy(list(surfaces)),
    }


V2_DOCUMENT_BUILDERS = {
    "git_candidate": build_git_candidate_v2,
    "review_ledger": build_review_ledger_v2,
    "workspace_baseline": build_workspace_baseline_v2,
    "progress_record": build_progress_record_v2,
    "version_surface_registry": build_version_surface_registry_v2,
}


def build_document_artifact_v2(
    artifact_type: str, payload: Mapping[str, Any]
) -> dict[str, Any]:
    builder = V2_DOCUMENT_BUILDERS.get(artifact_type)
    if builder is None:
        raise ReliabilityError("V2_ARTIFACT_TYPE_UNSUPPORTED", artifact_type)
    forbidden = {"artifact_type", "schema_version", "artifact_sha256"} & set(payload)
    if forbidden:
        raise ReliabilityError("V2_ARTIFACT_ENVELOPE_FORBIDDEN", ",".join(sorted(forbidden)))
    try:
        return builder(**dict(payload))
    except TypeError as exc:
        raise ReliabilityError("V2_ARTIFACT_INPUT_INVALID", str(exc)) from exc


def build_default_document_artifact(
    artifact_type: str, payload: Mapping[str, Any]
) -> dict[str, Any]:
    return build_document_artifact_v2(artifact_type, payload)


def _cmd_artifact(args: argparse.Namespace) -> int:
    try:
        request = strict_json_loads(args.input.read_bytes())
        if not isinstance(request, dict) or not isinstance(request.get("payload"), dict):
            raise ReliabilityError(
                "V2_ARTIFACT_REQUEST_INVALID", "artifact_type and payload are required"
            )
        artifact = build_default_document_artifact(
            str(request.get("artifact_type")), request["payload"]
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(canonical_json_bytes(artifact) + b"\n")
        print(json.dumps({
            "ok": True,
            "output": str(args.output),
            "schema_version": V2_SCHEMA_VERSION,
        }, ensure_ascii=False))
        return 0
    except (OSError, UnicodeError, json.JSONDecodeError, ReliabilityError) as exc:
        code = exc.code if isinstance(exc, ReliabilityError) else "V2_ARTIFACT_IO_ERROR"
        print(json.dumps({"ok": False, "code": code, "message": str(exc)}, ensure_ascii=False))
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command in ("companion", "v2-artifact"):
        artifact = subparsers.add_parser(command)
        artifact.add_argument("--input", required=True, type=Path)
        artifact.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    return _cmd_artifact(args)


__all__ = [
    "ReliabilityError",
    "V2_SCHEMA_VERSION",
    "build_default_document_artifact",
    "build_document_artifact_v2",
    "build_git_candidate_v2",
    "build_progress_record_v2",
    "build_review_ledger_v2",
    "build_version_surface_registry_v2",
    "build_workspace_baseline_v2",
    "canonical_json_bytes",
    "complete_progress_transition",
    "evaluate_retrospective_prompt",
    "main",
    "strict_json_loads",
]


if __name__ == "__main__":
    sys.exit(main())
