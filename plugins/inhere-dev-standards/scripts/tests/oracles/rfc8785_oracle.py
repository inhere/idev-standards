"""Pinned test-only JCS oracle for the Plugin's integer-only I-JSON profile.

This implementation is intentionally independent from trusted_launcher.py.
"""

from __future__ import annotations

import json
from typing import Any


LIMIT = 9007199254740991


def _check(value: Any) -> None:
    if value is None or isinstance(value, (bool, str)):
        if isinstance(value, str) and any(0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise ValueError("surrogate")
        return
    if isinstance(value, int):
        if not -LIMIT <= value <= LIMIT:
            raise ValueError("integer range")
        return
    if isinstance(value, float):
        raise ValueError("float")
    if isinstance(value, list):
        for item in value:
            _check(item)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("key")
            _check(key)
            _check(item)
        return
    raise ValueError("type")


def canonical(value: Any) -> bytes:
    _check(value)
    if value is None:
        return b"null"
    if value is True:
        return b"true"
    if value is False:
        return b"false"
    if isinstance(value, int):
        return str(value).encode("ascii")
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if isinstance(value, list):
        return b"[" + b",".join(canonical(item) for item in value) + b"]"
    keys = sorted(value, key=lambda item: item.encode("utf-16-be"))
    return b"{" + b",".join(canonical(key) + b":" + canonical(value[key]) for key in keys) + b"}"
