#!/usr/bin/env python3
"""Read-only IDEV-STD runtime activation and pickup diagnosis."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence


SCHEMA_URI = "inhere-dev-standards://schema/inhere-load-standards/runtime-pickup-output/v1"
SCHEMA_VERSION = "1.0.0"
SAFE_INTEGER = 9_007_199_254_740_991
LAYER_IDS = (
    "source", "tag", "release", "persisted-root", "plugin-cache", "universal-shim",
    "process-root", "conversation-inventory", "resolver-identity",
)
STATUSES = {"MATCH", "MISMATCH", "UNVERIFIED", "NOT_APPLICABLE"}
REQUIRED = {
    "universal": {"release", "persisted-root", "universal-shim", "process-root", "conversation-inventory", "resolver-identity"},
    "claude": {"release", "persisted-root", "process-root", "conversation-inventory", "resolver-identity"},
}
NOT_APPLICABLE = {"universal": set(), "claude": {"plugin-cache", "universal-shim"}}


class PickupError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


def _pairs_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise PickupError("DUPLICATE_JSON_KEY", f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise PickupError("CANONICAL_JSON_INVALID", f"non-finite number is forbidden: {value}")


def _validate_jcs_value(value: Any, path: str = "$") -> None:
    if value is None or isinstance(value, bool):
        return
    if isinstance(value, int):
        if not -SAFE_INTEGER <= value <= SAFE_INTEGER:
            raise PickupError("CANONICAL_JSON_INVALID", f"integer outside I-JSON range at {path}")
        return
    if isinstance(value, float):
        raise PickupError("CANONICAL_JSON_INVALID", f"floating-point JSON is forbidden at {path}")
    if isinstance(value, str):
        if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise PickupError("CANONICAL_JSON_INVALID", f"lone surrogate at {path}")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_jcs_value(item, f"{path}[{index}]")
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise PickupError("CANONICAL_JSON_INVALID", f"non-string key at {path}")
            _validate_jcs_value(key, f"{path}.<key>")
            _validate_jcs_value(item, f"{path}.{key}")
        return
    raise PickupError("CANONICAL_JSON_INVALID", f"unsupported JSON type at {path}")


def strict_json_loads(raw: bytes | str) -> Any:
    if isinstance(raw, bytes):
        if raw.startswith(b"\xef\xbb\xbf"):
            raise PickupError("CANONICAL_JSON_INVALID", "UTF-8 BOM is forbidden")
        try:
            text = raw.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise PickupError("CANONICAL_JSON_INVALID", "invalid UTF-8") from exc
    else:
        text = raw
        if text.startswith("\ufeff"):
            raise PickupError("CANONICAL_JSON_INVALID", "UTF-8 BOM is forbidden")
    try:
        value = json.loads(
            text, object_pairs_hook=_pairs_object,
            parse_float=lambda item: (_ for _ in ()).throw(
                PickupError("CANONICAL_JSON_INVALID", f"floating-point JSON is forbidden: {item}")
            ),
            parse_constant=_reject_constant,
        )
    except PickupError:
        raise
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise PickupError("CANONICAL_JSON_INVALID", f"invalid JSON: {exc}") from exc
    _validate_jcs_value(value)
    return value


def canonical_json_bytes(value: Any) -> bytes:
    """Deterministic output serialization: plain sorted JSON, no JCS machinery."""
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _path(value: str) -> str:
    if not isinstance(value, str) or not value:
        raise PickupError("PATH_INVALID", "expected release is required")
    normalized = value.replace("\\", "/")
    if any(part == ".." for part in normalized.split("/")):
        raise PickupError("PATH_TRAVERSAL", "expected release contains parent traversal")
    if not (normalized.startswith("/") or re.match(r"^[A-Za-z]:/", normalized)):
        raise PickupError("PATH_NOT_ABSOLUTE", "expected release must be Windows or POSIX absolute")
    return normalized


def _artifact_hash(value: Mapping[str, Any]) -> str:
    unsigned = {key: item for key, item in value.items() if key != "artifact_sha256"}
    return "sha256:" + hashlib.sha256(canonical_json_bytes(unsigned)).hexdigest()


def validate_output(value: Mapping[str, Any], *, sealed: bool) -> None:
    fields = {
        "artifact_type", "schema_version", "expected_release", "adapter", "layers",
        "overall_status", "exit_code", "restart_disposition",
    }
    if sealed:
        fields.add("artifact_sha256")
    if not isinstance(value, Mapping) or set(value) != fields:
        raise PickupError("RUNTIME_PICKUP_SCHEMA_INVALID", "output fields differ from schema")
    if value.get("artifact_type") != "runtime_pickup_output" or value.get("schema_version") != SCHEMA_VERSION:
        raise PickupError("RUNTIME_PICKUP_SCHEMA_INVALID", "output identity differs from schema")
    if value.get("adapter") not in REQUIRED or value.get("overall_status") not in {"MATCH", "MISMATCH", "UNVERIFIED"}:
        raise PickupError("RUNTIME_PICKUP_SCHEMA_INVALID", "output status differs from schema")
    if value.get("restart_disposition") not in {"NONE", "RESTART_PROCESS", "REOPEN_CONVERSATION", "VERIFY_FOUNDATION_FIRST"}:
        raise PickupError("RUNTIME_PICKUP_SCHEMA_INVALID", "restart disposition differs from schema")
    if not isinstance(value.get("exit_code"), int) or isinstance(value.get("exit_code"), bool) or value["exit_code"] not in {0, 1, 2}:
        raise PickupError("RUNTIME_PICKUP_SCHEMA_INVALID", "exit code differs from schema")
    layers = value.get("layers")
    if not isinstance(layers, list) or len(layers) != len(LAYER_IDS):
        raise PickupError("RUNTIME_PICKUP_SCHEMA_INVALID", "layer exact set differs from schema")
    for layer in layers:
        if not isinstance(layer, Mapping) or set(layer) != {"layer_id", "required", "status", "evidence", "freshness", "reason"}:
            raise PickupError("RUNTIME_PICKUP_SCHEMA_INVALID", "layer fields differ from schema")
        if not isinstance(layer["evidence"], Mapping) or any(
            not isinstance(key, str) or not isinstance(item, str) for key, item in layer["evidence"].items()
        ):
            raise PickupError("EVIDENCE_VALUE_NOT_STRING", "every evidence key and value must be a string")
        if not isinstance(layer["required"], bool) or layer["status"] not in STATUSES:
            raise PickupError("RUNTIME_PICKUP_SCHEMA_INVALID", "layer status differs from schema")
        if not isinstance(layer["freshness"], str) or not layer["freshness"] or not isinstance(layer["reason"], str) or not layer["reason"]:
            raise PickupError("RUNTIME_PICKUP_SCHEMA_INVALID", "layer freshness or reason is invalid")


def pickup_status(
    *, expected_release: str, adapter: str, layers: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    if adapter not in REQUIRED:
        raise PickupError("ADAPTER_UNKNOWN", f"unknown adapter: {adapter}")
    by_id: dict[str, Mapping[str, Any]] = {}
    for layer in layers:
        if set(layer) != {"layer_id", "status", "evidence", "freshness", "reason"}:
            raise PickupError("LAYER_FIELDS_NOT_EXACT", "layer fields differ from contract")
        layer_id = layer.get("layer_id")
        if layer_id not in LAYER_IDS or layer_id in by_id:
            raise PickupError("LAYER_ID_INVALID", f"unknown or duplicate layer: {layer_id}")
        if layer.get("status") not in STATUSES or not isinstance(layer.get("evidence"), Mapping):
            raise PickupError("LAYER_STATUS_INVALID", f"invalid layer: {layer_id}")
        if layer["status"] == "NOT_APPLICABLE" and layer_id not in NOT_APPLICABLE[adapter]:
            raise PickupError("NOT_APPLICABLE_INVALID", f"layer is applicable: {layer_id}")
        if any(not isinstance(key, str) or not isinstance(item, str) for key, item in layer["evidence"].items()):
            raise PickupError("EVIDENCE_VALUE_NOT_STRING", f"evidence values must be strings: {layer_id}")
        by_id[str(layer_id)] = layer
    ordered: list[dict[str, Any]] = []
    for layer_id in LAYER_IDS:
        observed = by_id.get(layer_id, {
            "layer_id": layer_id, "status": "UNVERIFIED", "evidence": {},
            "freshness": "UNVERIFIED", "reason": "LAYER_EVIDENCE_MISSING",
        })
        ordered.append({**observed, "required": layer_id in REQUIRED[adapter]})
    required_layers = [item for item in ordered if item["required"]]
    foundation = {"source", "tag", "release", "persisted-root"}
    if any(item["layer_id"] in foundation and item["required"] and item["status"] == "UNVERIFIED" for item in ordered):
        overall, exit_code = "UNVERIFIED", 2
    elif any(item["status"] == "MISMATCH" for item in required_layers):
        overall, exit_code = "MISMATCH", 1
    elif any(item["status"] != "MATCH" for item in required_layers):
        overall, exit_code = "UNVERIFIED", 2
    else:
        overall, exit_code = "MATCH", 0
    if any(item["layer_id"] in foundation and item["required"] and item["status"] != "MATCH" for item in ordered):
        restart = "VERIFY_FOUNDATION_FIRST"
    elif by_id.get("process-root", {}).get("status") == "MISMATCH":
        restart = "RESTART_PROCESS"
    elif by_id.get("conversation-inventory", {}).get("status") == "MISMATCH":
        restart = "REOPEN_CONVERSATION"
    else:
        restart = "NONE"
    output = {
        "artifact_type": "runtime_pickup_output", "schema_version": SCHEMA_VERSION,
        "expected_release": _path(expected_release), "adapter": adapter, "layers": ordered,
        "overall_status": overall, "exit_code": exit_code, "restart_disposition": restart,
    }
    output["artifact_sha256"] = _artifact_hash(output)
    validate_output(output, sealed=True)
    return output


def pickup_status_from_json(*, expected_release: str, adapter: str, raw_layers: bytes | str) -> bytes:
    layers = strict_json_loads(raw_layers)
    if not isinstance(layers, list):
        raise PickupError("RUNTIME_PICKUP_INPUT_INVALID", "layers must be a JSON array")
    result = pickup_status(expected_release=expected_release, adapter=adapter, layers=layers)
    return canonical_json_bytes(result)


def error_json_bytes(exc: Exception) -> bytes:
    code = exc.code if isinstance(exc, PickupError) else "RUNTIME_PICKUP_INPUT_INVALID"
    return canonical_json_bytes({"code": code, "message": str(exc), "ok": False})


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-release", required=True)
    parser.add_argument("--adapter", required=True, choices=sorted(REQUIRED))
    parser.add_argument("--layers", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        output = pickup_status_from_json(
            expected_release=args.expected_release, adapter=args.adapter,
            raw_layers=args.layers.read_bytes(),
        )
        sys.stdout.buffer.write(output + b"\n")
        return int(strict_json_loads(output)["exit_code"])
    except (OSError, PickupError) as exc:
        sys.stdout.buffer.write(error_json_bytes(exc) + b"\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
