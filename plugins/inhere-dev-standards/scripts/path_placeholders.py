#!/usr/bin/env python3
"""Expand and contract workspace path placeholders such as ``<WP>/inhere-tools/x``.

Placeholders are declared in the nearest workspace ``standards.json`` under
``path_placeholders`` (name -> path relative to the manifest directory). Only the
root path fields ``git_root`` and ``source_root`` of an artifact may use them.
"""

from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path, PurePosixPath
from typing import Any

_SCRIPTS = Path(__file__).resolve().parent
_LOADER_SCRIPTS = _SCRIPTS.parent / "skills" / "inhere-load-standards" / "scripts"
for _entry in (_SCRIPTS, _LOADER_SCRIPTS):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

import standards  # noqa: E402

ROOT_FIELDS = ("git_root", "source_root")
PLACEHOLDER_NAME_RE = re.compile(r"[A-Z][A-Z0-9_]*")
_PLACEHOLDER_RE = re.compile(r"<([A-Z][A-Z0-9_]*)>(?:/(.*))?", re.DOTALL)
_ABSOLUTE_RE = re.compile(r"(?:[A-Za-z]:|[/\\])")


class PlaceholderError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def find_manifest(start: str | Path | None) -> Path | None:
    """Return the nearest workspace manifest, or None for an unbound directory."""
    try:
        binding = standards.locate_workspace_binding(start)
    except standards.StandardsError as exc:
        raise PlaceholderError(exc.code, str(exc)) from exc
    if binding["binding_status"] != "BOUND":
        return None
    return Path(binding["manifest_path"])


def _declared(manifest: Path) -> dict[str, str]:
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise PlaceholderError("WORKSPACE_MANIFEST_INVALID", f"cannot read {manifest}: {exc}") from exc
    declared = data.get("path_placeholders", {}) if isinstance(data, dict) else {}
    if not isinstance(declared, dict):
        raise PlaceholderError("WORKSPACE_MANIFEST_INVALID", f"path_placeholders must be an object in {manifest}")
    return declared


def _target(manifest: Path, value: object, sub: str = "") -> Path | None:
    """Resolve a declared value (plus optional sub path) inside the manifest directory."""
    if not isinstance(value, str) or not value or ":" in value or _ABSOLUTE_RE.match(value) or "\\" in value:
        return None
    base = manifest.parent.resolve(strict=False)
    target = (base / value / sub).resolve(strict=False)
    try:
        target.relative_to(base)
    except ValueError:
        return None
    return target


def expand_root(value: str, start: str | Path | None) -> str:
    """Expand a leading ``<NAME>`` placeholder; other values are returned unchanged."""
    if not isinstance(value, str) or not value.startswith("<"):
        return value
    match = _PLACEHOLDER_RE.fullmatch(value)
    if match is None:
        raise PlaceholderError("PATH_PLACEHOLDER_INVALID", f"malformed placeholder: {value}")
    name, sub = match.group(1), match.group(2) or ""
    manifest = find_manifest(start)
    if manifest is None:
        raise PlaceholderError(
            "PATH_PLACEHOLDER_NO_MANIFEST", f"<{name}> needs a workspace standards.json above {start}"
        )
    declared = _declared(manifest)
    if name not in declared:
        raise PlaceholderError("PATH_PLACEHOLDER_UNDECLARED", f"<{name}> is not declared in {manifest}")
    declared_value = declared[name]
    if _target(manifest, declared_value) is None:
        raise PlaceholderError(
            "PATH_PLACEHOLDER_INVALID", f"<{name}> value {declared_value!r} must stay inside {manifest.parent}"
        )
    target = _target(manifest, declared_value, sub)
    if target is None:
        raise PlaceholderError(
            "PATH_PLACEHOLDER_INVALID", f"{value} resolves outside {manifest.parent}"
        )
    return str(target)


def expand_artifact(obj: Any, start: str | Path | None) -> Any:
    """Return a deep copy of ``obj`` with root path fields expanded."""
    result = copy.deepcopy(obj)

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, item in node.items():
                if key in ROOT_FIELDS and isinstance(item, str):
                    node[key] = expand_root(item, start)
                else:
                    walk(item)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(result)
    return result


def contract_root(abs_root: str) -> str:
    """Shorten an absolute root to ``<NAME>/rel`` when the nearest manifest declares a parent."""
    try:
        if not isinstance(abs_root, str) or _ABSOLUTE_RE.match(abs_root) is None:
            return abs_root
        root = Path(abs_root).resolve(strict=False)
        manifest = find_manifest(root)
        if manifest is None:
            return abs_root
        best: tuple[int, str] | None = None
        for name, value in _declared(manifest).items():
            if not isinstance(name, str) or PLACEHOLDER_NAME_RE.fullmatch(name) is None:
                continue
            target = _target(manifest, value)
            if target is None:
                continue
            try:
                relative = root.relative_to(target)
            except ValueError:
                continue
            if best is None or len(target.parts) > best[0]:
                rel = PurePosixPath(*relative.parts).as_posix() if relative.parts else ""
                best = (len(target.parts), f"<{name}>/{rel}" if rel else f"<{name}>")
        return best[1] if best else abs_root
    except Exception:
        return abs_root
