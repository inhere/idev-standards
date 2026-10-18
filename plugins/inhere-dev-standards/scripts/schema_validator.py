#!/usr/bin/env python3
"""Small JSON Schema subset validator used by the standards runtime.

Supported assertion keywords are deliberately limited to this Plugin's schemas:
type, required, properties, additionalProperties, items, minItems, maxItems,
uniqueItems, minProperties, minLength, maxLength, pattern, enum, const, minimum,
maximum, oneOf, not, and local file $ref. Annotation keywords such as $schema,
$id, title, and description are ignored. Remote refs are rejected.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


SUPPORTED_KEYWORDS = {
    "$schema", "$id", "$ref", "title", "description",
    "type", "required", "properties", "additionalProperties",
    "items", "minItems", "maxItems", "uniqueItems", "minProperties",
    "minLength", "maxLength", "pattern", "enum", "const", "minimum", "maximum",
    "oneOf", "not",
}


class SchemaValidationError(ValueError):
    """An instance does not satisfy the supported schema subset."""

    def __init__(self, path: str, message: str) -> None:
        super().__init__(f"{path}: {message}")
        self.path = path
        self.message = message


def _kind(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    if isinstance(value, str):
        return "string"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    return type(value).__name__


def _matches_type(value: Any, expected: str) -> bool:
    kind = _kind(value)
    return kind == expected or expected == "number" and kind in {"integer", "number"}


def _child(path: str, key: str | int) -> str:
    return f"{path}[{key}]" if isinstance(key, int) else f"{path}.{key}"


def _load_ref(reference: str, schema_path: Path) -> tuple[Any, Path]:
    if "://" in reference or reference.startswith("#"):
        raise SchemaValidationError("$schema", f"unsupported $ref: {reference}")
    target = (schema_path.parent / reference).resolve(strict=False)
    schema_root = schema_path.parent.resolve(strict=True)
    if target.parent != schema_root or not target.is_file():
        raise SchemaValidationError("$schema", f"unsafe or missing $ref: {reference}")
    try:
        return json.loads(target.read_text(encoding="utf-8")), target
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SchemaValidationError("$schema", f"invalid $ref document: {reference}: {exc}") from exc


def _nonnegative_integer_keyword(schema: dict[str, Any], keyword: str) -> int | None:
    if keyword not in schema:
        return None
    value = schema[keyword]
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise SchemaValidationError("$schema", f"{keyword} must be a non-negative integer")
    return value


def _validate(instance: Any, schema: Any, path: str, schema_path: Path) -> None:
    if schema is True:
        return
    if schema is False:
        raise SchemaValidationError(path, "value is forbidden")
    if not isinstance(schema, dict):
        raise SchemaValidationError("$schema", "schema node must be an object or boolean")
    unsupported = sorted(set(schema) - SUPPORTED_KEYWORDS)
    if unsupported:
        raise SchemaValidationError("$schema", f"unsupported schema keywords: {unsupported}")
    if "$ref" in schema:
        reference = schema["$ref"]
        if not isinstance(reference, str):
            raise SchemaValidationError("$schema", "$ref must be a string")
        referred, referred_path = _load_ref(reference, schema_path)
        _validate(instance, referred, path, referred_path)
        return

    if "oneOf" in schema:
        branches = schema["oneOf"]
        if not isinstance(branches, list) or not branches:
            raise SchemaValidationError("$schema", "oneOf must be a non-empty array")
        matches = 0
        for branch in branches:
            try:
                _validate(instance, branch, path, schema_path)
            except SchemaValidationError:
                continue
            matches += 1
        if matches != 1:
            raise SchemaValidationError(path, f"oneOf matched {matches} branches")
    if "not" in schema:
        try:
            _validate(instance, schema["not"], path, schema_path)
        except SchemaValidationError:
            pass
        else:
            raise SchemaValidationError(path, "value matches forbidden schema")

    expected = schema.get("type")
    if expected is not None:
        choices = [expected] if isinstance(expected, str) else expected
        if not isinstance(choices, list) or not choices or not all(isinstance(item, str) for item in choices):
            raise SchemaValidationError("$schema", "type must be a string or non-empty string array")
        if not any(_matches_type(instance, item) for item in choices):
            raise SchemaValidationError(path, f"expected type {choices}, got {_kind(instance)}")
    if "const" in schema and instance != schema["const"]:
        raise SchemaValidationError(path, f"expected const {schema['const']!r}")
    if "enum" in schema:
        values = schema["enum"]
        if not isinstance(values, list) or instance not in values:
            raise SchemaValidationError(path, f"value is not in enum {values!r}")

    if isinstance(instance, str):
        min_length = _nonnegative_integer_keyword(schema, "minLength") or 0
        max_length = _nonnegative_integer_keyword(schema, "maxLength")
        if len(instance) < min_length:
            raise SchemaValidationError(path, "string is shorter than minLength")
        if max_length is not None and len(instance) > max_length:
            raise SchemaValidationError(path, "string is longer than maxLength")
        pattern = schema.get("pattern")
        if pattern is not None:
            if not isinstance(pattern, str):
                raise SchemaValidationError("$schema", "pattern must be a string")
            try:
                matched = re.search(pattern, instance)
            except re.error as exc:
                raise SchemaValidationError("$schema", f"invalid pattern: {exc}") from exc
            if not matched:
                raise SchemaValidationError(path, f"string does not match {pattern!r}")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            raise SchemaValidationError(path, f"number is below minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            raise SchemaValidationError(path, f"number is above maximum {schema['maximum']}")

    if isinstance(instance, list):
        min_items = _nonnegative_integer_keyword(schema, "minItems") or 0
        max_items = _nonnegative_integer_keyword(schema, "maxItems")
        if len(instance) < min_items:
            raise SchemaValidationError(path, "array is shorter than minItems")
        if max_items is not None and len(instance) > max_items:
            raise SchemaValidationError(path, "array is longer than maxItems")
        if schema.get("uniqueItems"):
            encoded = [json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")) for item in instance]
            if len(encoded) != len(set(encoded)):
                raise SchemaValidationError(path, "array items are not unique")
        if "items" in schema:
            for index, item in enumerate(instance):
                _validate(item, schema["items"], _child(path, index), schema_path)

    if isinstance(instance, dict):
        required = schema.get("required", [])
        if not isinstance(required, list) or not all(isinstance(item, str) for item in required):
            raise SchemaValidationError("$schema", "required must be a string array")
        missing = [key for key in required if key not in instance]
        if missing:
            raise SchemaValidationError(path, f"missing required properties: {missing}")
        if len(instance) < schema.get("minProperties", 0):
            raise SchemaValidationError(path, "object has fewer than minProperties")
        properties = schema.get("properties", {})
        if not isinstance(properties, dict):
            raise SchemaValidationError("$schema", "properties must be an object")
        additional = schema.get("additionalProperties", True)
        for key, value in instance.items():
            if key in properties:
                _validate(value, properties[key], _child(path, key), schema_path)
            elif additional is False:
                raise SchemaValidationError(_child(path, key), "unknown property")
            elif isinstance(additional, (dict, bool)):
                _validate(value, additional, _child(path, key), schema_path)
            else:
                raise SchemaValidationError("$schema", "additionalProperties must be a schema or boolean")


def validate_instance(instance: Any, schema_path: str | Path, *, instance_name: str = "$") -> None:
    """Validate an already parsed JSON value against a local schema file."""

    path = Path(schema_path).resolve(strict=True)
    try:
        schema = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SchemaValidationError("$schema", f"invalid schema document {path}: {exc}") from exc
    _validate(instance, schema, instance_name, path)
