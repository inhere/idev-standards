#!/usr/bin/env python3
"""Deterministic, model-independent context-size measurement primitives."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Sequence


UTF8_BOM = "\ufeff"
SHA256_PREFIX = "sha256:"
MEASUREMENT_PROJECTIONS = {"none", "agent", "full", "verify"}
MEASUREMENT_FIELDS = {
    "logical_path",
    "kind",
    "owner",
    "raw_sha256",
    "characters",
    "utf8_bytes",
    "projection",
    "included_in_primary_total",
}
RENDERED_SHIM_LOGICAL_PATH = "rendered/.agents/skills/inhere-load-standards/SKILL.md"
SHIM_TEMPLATE_LOGICAL_PATH = "templates/UNIVERSAL.skill-shim.md"
SESSION_VERIFICATION_RECEIPT_UTF8_BYTES_MAX = 1024
SEMANTIC_RECEIPT_UTF8_BYTES_MAX = 1024
SEMANTIC_PAYLOAD_UTF8_BYTES_MAX = 268_435_456


class BudgetError(ValueError):
    """Stable input or fixture failure for the context-budget utility."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def sha256_bytes(raw: bytes) -> str:
    """Hash the original bytes without applying measurement normalization."""
    return SHA256_PREFIX + hashlib.sha256(raw).hexdigest()


def canonical_json_bytes(value: object) -> bytes:
    """Serialize one already-valid JSON value with the repository canonical profile."""
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def semantic_delivery_budget_vectors() -> dict[str, object]:
    """Build every legal v5 status maximum before selecting the exact byte maxima."""
    digest = lambda character: "sha256:" + character * 64
    identity = lambda character: "s2:" + character * 22

    def receipt(vector_id: str, status: str, resident_state: str, payload_name: str = "payload.md") -> dict[str, object]:
        value = {
            "command": "load",
            "delivery_contract": "inhere-dev-standards://context-delivery-output/v5",
            "status": status,
            "binding_status": "BOUND",
            "delivery_id": identity("a"),
            "payload_path": (
                f"tmp/idev-std/d/{identity('a')[3:]}/{payload_name}"
            ),
            "payload_sha256": digest("b"),
            "payload_bytes": SEMANTIC_PAYLOAD_UTF8_BYTES_MAX,
            "resource_count": 256,
            "session_fingerprint": identity("c"),
            "resolution_scope_digest": identity("d"),
            "resource_reuse_domain_digest": identity("e"),
            "resident_state": resident_state,
        }
        canonical = canonical_json_bytes(value)
        return {
            "vector_id": vector_id,
            "value": value,
            "canonical_utf8_bytes": len(canonical),
            "serialized_with_lf_utf8_bytes": len(canonical) + 1,
        }

    receipt_vectors = [
        receipt("FULL_NONE_MAX", "FULL", "NONE"),
        receipt("FULL_UNAVAILABLE_MAX", "FULL", "UNAVAILABLE"),
        receipt("FULL_STALE_MAX", "FULL", "STALE"),
        receipt("REUSED_ACCEPTED_MAX", "REUSED", "ACCEPTED"),
        receipt("DELTA_STALE_MAX", "DELTA", "STALE", f"delta-{identity('f')[3:]}.md"),
    ]
    receipt_max = max(receipt_vectors, key=lambda item: item["canonical_utf8_bytes"])
    return {
        "receipt_vectors": receipt_vectors,
        "receipt_max": receipt_max,
        "receipt_budget_utf8_bytes": SEMANTIC_RECEIPT_UTF8_BYTES_MAX,
    }


def normalize_text(raw: bytes) -> str:
    """Strictly decode UTF-8, remove one optional BOM, and normalize newlines."""
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise BudgetError("INVALID_UTF8", f"input is not strict UTF-8: {exc}") from exc
    if text.startswith(UTF8_BOM):
        text = text[1:]
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise BudgetError("DUPLICATE_JSON_KEY", f"duplicate JSON object key: {key}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> Any:
    raise BudgetError("INVALID_JSON", f"non-standard JSON constant: {value}")


def parse_strict_json(text: str) -> Any:
    """Parse JSON while rejecting duplicate keys and non-standard constants."""
    try:
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_json_constant,
        )
    except BudgetError:
        raise
    except json.JSONDecodeError as exc:
        raise BudgetError("INVALID_JSON", f"invalid JSON: {exc}") from exc


def canonicalize_json(raw: bytes) -> str:
    """Normalize, strictly parse, then serialize JSON using the approved rules."""
    value = parse_strict_json(normalize_text(raw))
    try:
        return json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise BudgetError("INVALID_JSON", f"JSON cannot be canonicalized: {exc}") from exc


def measure_bytes(raw: bytes, *, kind: str = "text", logical_path: str = "<memory>") -> dict[str, Any]:
    """Measure one text or JSON input while retaining its pre-normalization hash."""
    if kind == "text":
        measured_text = normalize_text(raw)
    elif kind == "json":
        measured_text = canonicalize_json(raw)
    else:
        raise BudgetError("INVALID_KIND", f"unsupported measurement kind: {kind}")
    encoded = measured_text.encode("utf-8")
    return {
        "logical_path": logical_path,
        "kind": kind,
        "raw_sha256": sha256_bytes(raw),
        "characters": len(measured_text),
        "utf8_bytes": len(encoded),
    }


def measure_file(path: Path, *, kind: str = "text", logical_path: str | None = None) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise BudgetError("INPUT_IO_ERROR", f"cannot read input {path}: {exc}") from exc
    return measure_bytes(raw, kind=kind, logical_path=logical_path or path.as_posix())


def measurement_item(
    measurement: dict[str, Any],
    *,
    owner: str,
    projection: str = "none",
    included_in_primary_total: bool = False,
) -> dict[str, Any]:
    """Attach the attribution and projection fields required by budget reports."""
    if set(measurement) != {"logical_path", "kind", "raw_sha256", "characters", "utf8_bytes"}:
        raise BudgetError("MEASUREMENT_INVALID", "measurement has an invalid property set")
    if not isinstance(owner, str) or not owner:
        raise BudgetError("MEASUREMENT_INVALID", "measurement owner must be a non-empty string")
    if projection not in MEASUREMENT_PROJECTIONS:
        raise BudgetError("MEASUREMENT_INVALID", f"unsupported projection: {projection}")
    if type(included_in_primary_total) is not bool:
        raise BudgetError("MEASUREMENT_INVALID", "included_in_primary_total must be boolean")
    return {
        **measurement,
        "owner": owner,
        "projection": projection,
        "included_in_primary_total": included_in_primary_total,
    }


def validate_measurement_items(items: list[dict[str, Any]]) -> dict[str, int]:
    """Validate primary-total ownership and return dimension-safe totals."""
    if not isinstance(items, list) or not items:
        raise BudgetError("MEASUREMENT_INVALID", "measurement report must contain items")
    primary_paths: set[str] = set()
    primary_resources: set[tuple[str, str]] = set()
    primary_projections: set[str] = set()
    rendered_shim_present = False
    total_characters = 0
    total_utf8_bytes = 0
    for item in items:
        if not isinstance(item, dict) or set(item) != MEASUREMENT_FIELDS:
            raise BudgetError("MEASUREMENT_INVALID", "measurement item has an invalid property set")
        logical_path = item.get("logical_path")
        owner = item.get("owner")
        raw_sha256 = item.get("raw_sha256")
        projection = item.get("projection")
        included = item.get("included_in_primary_total")
        characters = item.get("characters")
        utf8_bytes = item.get("utf8_bytes")
        if not isinstance(logical_path, str) or not logical_path or not isinstance(owner, str) or not owner:
            raise BudgetError("MEASUREMENT_INVALID", "logical_path and owner must be non-empty strings")
        if not isinstance(raw_sha256, str) or not raw_sha256.startswith(SHA256_PREFIX):
            raise BudgetError("MEASUREMENT_INVALID", f"invalid raw hash: {logical_path}")
        if projection not in MEASUREMENT_PROJECTIONS or type(included) is not bool:
            raise BudgetError("MEASUREMENT_INVALID", f"invalid projection/include fields: {logical_path}")
        if type(characters) is not int or characters < 0 or type(utf8_bytes) is not int or utf8_bytes < 0:
            raise BudgetError("MEASUREMENT_INVALID", f"invalid counts: {logical_path}")
        if not included:
            continue
        resource_key = (logical_path, raw_sha256)
        if logical_path in primary_paths or resource_key in primary_resources:
            raise BudgetError("PRIMARY_DUPLICATE_RESOURCE", f"primary resource is counted twice: {logical_path}")
        primary_paths.add(logical_path)
        primary_resources.add(resource_key)
        if projection != "none":
            primary_projections.add(projection)
        if logical_path == SHIM_TEMPLATE_LOGICAL_PATH:
            raise BudgetError("PRIMARY_RENDERED_SHIM_REQUIRED", "shim template cannot replace rendered shim")
        if logical_path == RENDERED_SHIM_LOGICAL_PATH:
            rendered_shim_present = True
        total_characters += characters
        total_utf8_bytes += utf8_bytes
    if len(primary_projections) > 1 or primary_projections - {"agent"}:
        raise BudgetError(
            "PRIMARY_PROJECTION_CONFLICT",
            f"primary total has mutually exclusive projections: {sorted(primary_projections)}",
        )
    if not rendered_shim_present:
        raise BudgetError("PRIMARY_RENDERED_SHIM_REQUIRED", "primary total must contain formal rendered shim")
    return {"characters": total_characters, "utf8_bytes": total_utf8_bytes}


def measure_semantic_delivery(
    receipt: dict[str, Any], manifest: dict[str, Any], payload: bytes
) -> dict[str, int]:
    """Measure the machine receipt/control-plane and the model-visible payload."""
    receipt_raw = json.dumps(receipt, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    manifest_raw = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(receipt_raw) > SEMANTIC_RECEIPT_UTF8_BYTES_MAX:
        raise BudgetError(
            "SEMANTIC_RECEIPT_BUDGET_EXCEEDED",
            f"semantic receipt exceeds {SEMANTIC_RECEIPT_UTF8_BYTES_MAX} UTF-8 bytes",
        )
    if len(payload) > SEMANTIC_PAYLOAD_UTF8_BYTES_MAX:
        raise BudgetError(
            "SEMANTIC_PAYLOAD_BUDGET_EXCEEDED",
            f"semantic payload exceeds {SEMANTIC_PAYLOAD_UTF8_BYTES_MAX} UTF-8 bytes",
        )
    if receipt.get("payload_bytes") != len(payload) or receipt.get(
        "payload_sha256"
    ) != sha256_bytes(payload):
        raise BudgetError(
            "SEMANTIC_PAYLOAD_INVALID", "receipt does not bind the delivered payload bytes"
        )
    active = manifest.get("active_resources")
    if not isinstance(active, list):
        raise BudgetError("SEMANTIC_RESOURCE_SET_INVALID", "active_resources must be an array")
    keys = [(item.get("kind"), item.get("path")) for item in active if isinstance(item, dict)]
    if len(keys) != len(active) or len(keys) != len(set(keys)):
        raise BudgetError("SEMANTIC_RESOURCE_SET_INVALID", "active semantic resources are duplicated")
    return {
        "receipt_utf8_bytes": len(receipt_raw),
        "control_plane_utf8_bytes": len(manifest_raw),
        "semantic_characters": len(normalize_text(payload)),
        "semantic_utf8_bytes": len(payload),
    }


def _fixture_bytes(entry: dict[str, Any]) -> bytes:
    value = entry.get("raw_utf8_hex")
    if not isinstance(value, str) or len(value) % 2:
        raise BudgetError("FIXTURE_INVALID", "raw_utf8_hex must be an even-length string")
    try:
        return bytes.fromhex(value)
    except ValueError as exc:
        raise BudgetError("FIXTURE_INVALID", f"invalid raw_utf8_hex: {exc}") from exc


def load_fixture(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise BudgetError("FIXTURE_IO_ERROR", f"cannot read fixture {path}: {exc}") from exc
    value = parse_strict_json(normalize_text(raw))
    if not isinstance(value, dict):
        raise BudgetError("FIXTURE_INVALID", "fixture root must be an object")
    return value


def _require_count(value: Any, field: str) -> int:
    if type(value) is not int or value < 0:
        raise BudgetError("FIXTURE_INVALID", f"{field} must be a non-negative integer")
    return value


def _require_number(value: Any, field: str) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise BudgetError("FIXTURE_INVALID", f"{field} must be a non-negative number")
    return value


def verify_fixture(path: Path) -> dict[str, Any]:
    """Verify the checked-in synthetic oracle without reading project rule bodies."""
    fixture = load_fixture(path)
    fixture_id = fixture.get("fixture_id")
    baseline_revision = fixture.get("baseline_revision")
    inputs = fixture.get("inputs")
    invalid_inputs = fixture.get("invalid_inputs")
    baseline = fixture.get("budget_baseline")
    if not isinstance(fixture_id, str) or not fixture_id:
        raise BudgetError("FIXTURE_INVALID", "fixture_id must be a non-empty string")
    if not isinstance(baseline_revision, str) or not baseline_revision:
        raise BudgetError("FIXTURE_INVALID", "baseline_revision must be a non-empty string")
    if not isinstance(inputs, list) or not isinstance(invalid_inputs, list):
        raise BudgetError("FIXTURE_INVALID", "inputs and invalid_inputs must be arrays")
    if not isinstance(baseline, dict):
        raise BudgetError("FIXTURE_INVALID", "budget_baseline must be an object")

    measured: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for entry in inputs:
        if not isinstance(entry, dict):
            raise BudgetError("FIXTURE_INVALID", "input entry must be an object")
        logical_path = entry.get("logical_path")
        kind = entry.get("kind")
        expected_hash = entry.get("raw_sha256")
        expected = entry.get("expected")
        if not isinstance(logical_path, str) or not logical_path or logical_path in seen_paths:
            raise BudgetError("FIXTURE_INVALID", "input logical_path must be non-empty and unique")
        seen_paths.add(logical_path)
        if kind not in {"text", "json"} or not isinstance(expected, dict):
            raise BudgetError("FIXTURE_INVALID", f"invalid kind/expected for {logical_path}")
        raw = _fixture_bytes(entry)
        result = measure_bytes(raw, kind=kind, logical_path=logical_path)
        expected_characters = _require_count(expected.get("characters"), "expected.characters")
        expected_utf8_bytes = _require_count(expected.get("utf8_bytes"), "expected.utf8_bytes")
        if expected_hash != result["raw_sha256"]:
            raise BudgetError("FIXTURE_DRIFT", f"raw hash mismatch: {logical_path}")
        if result["characters"] != expected_characters or result["utf8_bytes"] != expected_utf8_bytes:
            raise BudgetError("FIXTURE_DRIFT", f"count mismatch: {logical_path}")
        measured.append(measurement_item(result, owner="synthetic-fixture"))

    invalid_verified = 0
    for entry in invalid_inputs:
        if not isinstance(entry, dict):
            raise BudgetError("FIXTURE_INVALID", "invalid input entry must be an object")
        logical_path = entry.get("logical_path")
        kind = entry.get("kind")
        expected_hash = entry.get("raw_sha256")
        expected_error = entry.get("error_code")
        if not all(isinstance(value, str) and value for value in (logical_path, kind, expected_hash, expected_error)):
            raise BudgetError("FIXTURE_INVALID", "invalid input metadata must be non-empty strings")
        raw = _fixture_bytes(entry)
        if sha256_bytes(raw) != expected_hash:
            raise BudgetError("FIXTURE_DRIFT", f"invalid-input raw hash mismatch: {logical_path}")
        try:
            measure_bytes(raw, kind=kind, logical_path=logical_path)
        except BudgetError as exc:
            if exc.code != expected_error:
                raise BudgetError(
                    "FIXTURE_DRIFT", f"wrong error for {logical_path}: expected {expected_error}, got {exc.code}"
                ) from exc
        else:
            raise BudgetError("FIXTURE_DRIFT", f"invalid input was accepted: {logical_path}")
        invalid_verified += 1

    legacy = baseline.get("legacy_reported")
    canonical = baseline.get("canonical_normalized")
    thresholds = baseline.get("thresholds")
    if not all(isinstance(value, dict) for value in (legacy, canonical, thresholds)):
        raise BudgetError("FIXTURE_INVALID", "baseline sections must be objects")
    legacy_characters = _require_count(legacy.get("characters"), "legacy_reported.characters")
    legacy_bytes = _require_count(legacy.get("utf8_bytes"), "legacy_reported.utf8_bytes")
    canonical_characters = _require_count(canonical.get("characters"), "canonical_normalized.characters")
    canonical_bytes = _require_count(canonical.get("utf8_bytes"), "canonical_normalized.utf8_bytes")
    if legacy_characters < canonical_characters or legacy_bytes < canonical_bytes:
        raise BudgetError("FIXTURE_INVALID", "canonical baseline cannot exceed the legacy reported baseline")
    expected_thresholds = {
        "loader_characters_max": _require_count(thresholds.get("loader_characters_max"), "thresholds.loader_characters_max"),
        "loader_lines_max": _require_count(thresholds.get("loader_lines_max"), "thresholds.loader_lines_max"),
        "router_characters_max": _require_count(
            thresholds.get("router_characters_max"), "thresholds.router_characters_max"
        ),
        "router_lines_max": _require_count(thresholds.get("router_lines_max"), "thresholds.router_lines_max"),
        "baseline_rules_characters_max": _require_count(
            thresholds.get("baseline_rules_characters_max"), "thresholds.baseline_rules_characters_max"
        ),
        "universal_managed_characters_max": _require_count(
            thresholds.get("universal_managed_characters_max"), "thresholds.universal_managed_characters_max"
        ),
        "universal_managed_lines_max": _require_count(
            thresholds.get("universal_managed_lines_max"), "thresholds.universal_managed_lines_max"
        ),
        "shim_template_characters_max": _require_count(
            thresholds.get("shim_template_characters_max"), "thresholds.shim_template_characters_max"
        ),
        "shim_template_lines_max": _require_count(
            thresholds.get("shim_template_lines_max"), "thresholds.shim_template_lines_max"
        ),
        "rendered_shim_characters_max": _require_count(
            thresholds.get("rendered_shim_characters_max"), "thresholds.rendered_shim_characters_max"
        ),
        "rendered_shim_lines_max": _require_count(
            thresholds.get("rendered_shim_lines_max"), "thresholds.rendered_shim_lines_max"
        ),
        "session_reuse_characters_max": _require_count(
            thresholds.get("session_reuse_characters_max"), "thresholds.session_reuse_characters_max"
        ),
        "idev_owned_fixed_surface_characters_max": _require_count(
            thresholds.get("idev_owned_fixed_surface_characters_max"),
            "thresholds.idev_owned_fixed_surface_characters_max",
        ),
        "agent_to_full_characters_ratio_max": _require_number(
            thresholds.get("agent_to_full_characters_ratio_max"),
            "thresholds.agent_to_full_characters_ratio_max",
        ),
        "agent_to_full_utf8_bytes_ratio_max": _require_number(
            thresholds.get("agent_to_full_utf8_bytes_ratio_max"),
            "thresholds.agent_to_full_utf8_bytes_ratio_max",
        ),
        "receipt_utf8_bytes_max": _require_count(
            thresholds.get("receipt_utf8_bytes_max"), "thresholds.receipt_utf8_bytes_max"
        ),
        "semantic_receipt_utf8_bytes_max": _require_count(
            thresholds.get("semantic_receipt_utf8_bytes_max"),
            "thresholds.semantic_receipt_utf8_bytes_max",
        ),
        "first_load_characters_max": _require_count(
            thresholds.get("first_load_characters_max"), "thresholds.first_load_characters_max"
        ),
        "first_load_utf8_bytes_max": _require_count(
            thresholds.get("first_load_utf8_bytes_max"), "thresholds.first_load_utf8_bytes_max"
        ),
    }

    return {
        "status": "PASS",
        "fixture_id": fixture_id,
        "baseline_revision": baseline_revision,
        "valid_inputs": len(measured),
        "invalid_inputs": invalid_verified,
        "legacy_reported": {"characters": legacy_characters, "utf8_bytes": legacy_bytes},
        "canonical_normalized": {"characters": canonical_characters, "utf8_bytes": canonical_bytes},
        "thresholds": expected_thresholds,
        "measurements": measured,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    measure = subparsers.add_parser("measure", help="measure one text or JSON file")
    measure.add_argument("path", type=Path)
    measure.add_argument("--kind", choices=("text", "json"), default="text")
    measure.add_argument("--logical-path")
    verify = subparsers.add_parser("verify-fixture", help="verify a synthetic budget fixture")
    verify.add_argument("fixture", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "measure":
            result = {"status": "PASS", **measure_file(args.path, kind=args.kind, logical_path=args.logical_path)}
        else:
            result = verify_fixture(args.fixture)
    except BudgetError as exc:
        print(json.dumps({"status": "FAIL", "code": exc.code, "message": str(exc)}, ensure_ascii=False, sort_keys=True))
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
