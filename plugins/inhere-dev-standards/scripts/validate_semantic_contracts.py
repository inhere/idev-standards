#!/usr/bin/env python3
"""Validate routed workflow semantics against tracked structured contracts."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


BLOCK_RE = re.compile(r"```json semantic-contract\s*\n(.*?)\n```", re.DOTALL)


def _safe_file(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root.resolve()):
        raise ValueError(f"PATH_ESCAPE: {relative}")
    return candidate


def _load_json(path: Path, label: str, errors: list[str]) -> Any | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        errors.append(f"{label}_MISSING: {path}")
    except json.JSONDecodeError as exc:
        errors.append(f"{label}_INVALID_JSON: {path}:{exc.lineno}:{exc.colno}")
    return None


def _read_blocks(path: Path, errors: list[str]) -> list[dict[str, Any]]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        errors.append(f"SEMANTIC_ARTIFACT_MISSING: {path}")
        return []
    blocks: list[dict[str, Any]] = []
    for index, raw in enumerate(BLOCK_RE.findall(text), start=1):
        try:
            block = json.loads(raw)
        except json.JSONDecodeError as exc:
            errors.append(f"SEMANTIC_BLOCK_INVALID_JSON: {path}:block={index}:{exc.msg}")
            continue
        if not isinstance(block, dict):
            errors.append(f"SEMANTIC_BLOCK_NOT_OBJECT: {path}:block={index}")
            continue
        blocks.append(block)
    return blocks


def _validate_spec_shape(spec: Any, errors: list[str]) -> bool:
    if not isinstance(spec, dict) or spec.get("schema_version") != 1:
        errors.append("SEMANTIC_SPEC_VERSION_INVALID")
        return False
    if (not isinstance(spec.get("catalog"), str) or
            not isinstance(spec.get("contracts"), list) or
            not isinstance(spec.get("agent_adapters"), dict) or
            not isinstance(spec.get("agent_aliases"), dict) or
            not isinstance(spec.get("agent_entrypoints"), dict)):
        errors.append("SEMANTIC_SPEC_SHAPE_INVALID")
        return False
    seen: set[str] = set()
    for item in spec["contracts"]:
        if not isinstance(item, dict):
            errors.append("SEMANTIC_SPEC_CONTRACT_NOT_OBJECT")
            continue
        required = {"contract_id", "route", "skill", "required_skill_link", "artifacts"}
        if set(item) != required:
            errors.append(f"SEMANTIC_SPEC_CONTRACT_FIELDS_INVALID: {item.get('contract_id', '<missing>')}")
            continue
        contract_id = item.get("contract_id")
        if not isinstance(contract_id, str) or contract_id in seen:
            errors.append(f"SEMANTIC_SPEC_CONTRACT_ID_INVALID: {contract_id}")
        else:
            seen.add(contract_id)
        if not isinstance(item.get("route"), str) or not isinstance(item.get("skill"), str):
            errors.append(f"SEMANTIC_SPEC_ROUTE_INVALID: {contract_id}")
        link = item.get("required_skill_link")
        if not isinstance(link, dict) or set(link) != {"from", "to"} or not all(
            isinstance(link.get(key), str) for key in ("from", "to")
        ):
            errors.append(f"SEMANTIC_SPEC_LINK_INVALID: {contract_id}")
        artifacts = item.get("artifacts")
        if not isinstance(artifacts, list) or len(artifacts) < 2:
            errors.append(f"SEMANTIC_SPEC_ARTIFACTS_INVALID: {contract_id}")
            continue
        roles: set[str] = set()
        for artifact in artifacts:
            if not isinstance(artifact, dict) or set(artifact) != {"path", "expected"}:
                errors.append(f"SEMANTIC_SPEC_ARTIFACT_INVALID: {contract_id}")
                continue
            expected = artifact.get("expected")
            if not isinstance(artifact.get("path"), str) or not isinstance(expected, dict):
                errors.append(f"SEMANTIC_SPEC_ARTIFACT_INVALID: {contract_id}")
                continue
            if expected.get("contract_id") != contract_id or not isinstance(expected.get("role"), str):
                errors.append(f"SEMANTIC_SPEC_EXPECTED_ID_ROLE_INVALID: {contract_id}")
                continue
            roles.add(expected["role"])
        if roles != {"core-route", "skill-detail"}:
            errors.append(f"SEMANTIC_SPEC_REQUIRED_ROLES_INVALID: {contract_id}")
    return not errors


def validate_semantic_contracts(root: Path, spec_path: Path | None = None) -> list[str]:
    root = root.resolve()
    errors: list[str] = []
    spec_file = spec_path.resolve() if spec_path else root / "references" / "workflow-semantic-contracts.json"
    spec = _load_json(spec_file, "SEMANTIC_SPEC", errors)
    if spec is None or not _validate_spec_shape(spec, errors):
        return errors
    catalog = _load_json(_safe_file(root, spec["catalog"]), "CATALOG", errors)
    if not isinstance(catalog, dict):
        return errors
    routes = catalog.get("workflow_routes")
    if not isinstance(routes, dict):
        errors.append("CATALOG_WORKFLOW_ROUTES_MISSING")
        return errors

    for field in ("agent_adapters", "agent_aliases"):
        if catalog.get(field) != spec.get(field):
            errors.append(f"CATALOG_{field.upper()}_MISMATCH")

    expected_entrypoints = spec["agent_entrypoints"]
    actual_entrypoints = catalog.get("agent_entrypoints")
    if not isinstance(actual_entrypoints, dict):
        errors.append("CATALOG_AGENT_ENTRYPOINTS_MISSING")
        return errors
    expected_claude = expected_entrypoints.get("claude")
    actual_claude = actual_entrypoints.get("claude")
    if not isinstance(expected_claude, dict) or not isinstance(actual_claude, dict):
        errors.append("CLAUDE_AGENT_ENTRYPOINT_INVALID")
        return errors
    if actual_claude.get("modes") != expected_claude.get("modes") or actual_claude.get("default_mode") != expected_claude.get("default_mode"):
        errors.append("CLAUDE_AGENT_ENTRYPOINT_MODE_MISMATCH")
    expected_trusted = expected_claude.get("trusted_launcher")
    actual_trusted = actual_claude.get("trusted_launcher")
    if not isinstance(expected_trusted, dict) or not isinstance(actual_trusted, dict):
        errors.append("CLAUDE_TRUSTED_LAUNCHER_CONTRACT_MISSING")
        return errors
    for key, value in expected_trusted.items():
        if actual_trusted.get(key) != value:
            errors.append(f"CLAUDE_TRUSTED_LAUNCHER_CONTRACT_MISMATCH: {key}")
    for key, relative in expected_trusted.items():
        if key in {"fallback"}:
            continue
        if not isinstance(relative, str) or not _safe_file(root, relative).is_file():
            errors.append(f"CLAUDE_TRUSTED_LAUNCHER_ARTIFACT_MISSING: {key}")

    block_cache: dict[Path, list[dict[str, Any]]] = {}
    routed_detail_paths: list[Path] = []
    routing = _load_json(
        root / "skills" / "inhere-doc-workflow" / "resource-routing.json",
        "SKILL_RESOURCE_ROUTING",
        errors,
    )
    if isinstance(routing, dict):
        document_kinds = routing.get("document_kinds")
        if isinstance(document_kinds, dict):
            seen_details: set[Path] = set()
            for metadata in document_kinds.values():
                if not isinstance(metadata, dict):
                    continue
                relative = metadata.get("planning_reference")
                if not isinstance(relative, str):
                    continue
                path = _safe_file(root / "skills" / "inhere-doc-workflow", relative)
                if path not in seen_details:
                    routed_detail_paths.append(path)
                    seen_details.add(path)
    for contract in spec["contracts"]:
        contract_id = contract["contract_id"]
        route = routes.get(contract["route"])
        if not isinstance(route, dict):
            errors.append(f"CATALOG_ROUTE_MISSING: {contract_id}:{contract['route']}")
        else:
            if route.get("skill") != contract["skill"] or route.get("required") is not True:
                errors.append(f"CATALOG_ROUTE_SKILL_OR_REQUIRED_MISMATCH: {contract_id}")
            if contract_id not in route.get("rule_ids", []):
                errors.append(f"CATALOG_ROUTE_RULE_MISSING: {contract_id}")

        link = contract["required_skill_link"]
        link_file = _safe_file(root, link["from"])
        try:
            link_text = link_file.read_text(encoding="utf-8")
        except FileNotFoundError:
            errors.append(f"SKILL_ENTRY_MISSING: {contract_id}:{link_file}")
        else:
            if not re.search(rf"\]\({re.escape(link['to'])}\)", link_text):
                errors.append(f"SKILL_REQUIRED_LINK_MISSING: {contract_id}:{link['to']}")

        for artifact in contract["artifacts"]:
            path = _safe_file(root, artifact["path"])
            expected = artifact["expected"]
            search_paths = [path]
            if contract["skill"] == "inhere-doc-workflow" and expected["role"] == "skill-detail":
                search_paths.extend(routed_detail_paths)
            for search_path in search_paths:
                if search_path not in block_cache:
                    block_cache[search_path] = _read_blocks(search_path, errors)
            candidates = [
                block
                for search_path in search_paths
                for block in block_cache[search_path]
                if block.get("contract_id") == contract_id and block.get("role") == expected["role"]
            ]
            if not candidates:
                errors.append(f"SEMANTIC_BLOCK_MISSING: {contract_id}:{expected['role']}:{artifact['path']}")
            elif len(candidates) > 1:
                errors.append(f"SEMANTIC_BLOCK_DUPLICATE: {contract_id}:{expected['role']}:{artifact['path']}")
            elif candidates[0] != expected:
                errors.append(f"SEMANTIC_BLOCK_MISMATCH: {contract_id}:{expected['role']}:{artifact['path']}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--spec", type=Path)
    args = parser.parse_args()
    errors = validate_semantic_contracts(args.root, args.spec)
    print(json.dumps({"ok": not errors, "errors": errors}, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
