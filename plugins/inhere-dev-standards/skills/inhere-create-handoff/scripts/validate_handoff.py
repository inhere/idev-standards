#!/usr/bin/env python3
"""Validate handoff recoverability, template ownership, and common secret leakage."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

EXPECTED = {"gofer-memory", "beads-memory", "handoff-file"}
SECRET_PATTERNS = {
    "PRIVATE_KEY": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "AUTHORIZATION": re.compile(r"(?i)\b(?:authorization|proxy-authorization)\s*[:=]\s*(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"),
    "SECRET_ASSIGNMENT": re.compile(r"(?i)\b(?:password|passwd|api[_-]?key|app[_-]?secret|access[_-]?token|refresh[_-]?token|secret[_-]?key)\s*[:=]\s*(?!\[REDACTED\])[^\s<>{}]{6,}"),
    "SIGNED_URL": re.compile(r"(?i)https?://[^\s)]+[?&](?:x-amz-signature|x-tos-signature|signature|sig|token)=[^\s)&]+"),
    "EMAIL": re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"),
}


def validate(path: Path, allow_placeholders: bool) -> list[str]:
    if not path.is_file():
        return [f"FILE_MISSING: {path}"]
    text = path.read_text(encoding="utf-8")
    errors: list[str] = []
    lower = text.lower()
    required_groups = {
        "objective": ("objective", "目标"),
        "current-status": ("current status", "当前状态", "当前已验证状态"),
        "next-action": ("next action", "下一项操作", "下一项精确操作"),
        "blockers-decisions": ("blocker", "decision", "阻断", "决策"),
        "repository-task": ("repository", "task", "仓库", "任务状态"),
        "resume": ("resume", "恢复规则"),
    }
    for field, alternatives in required_groups.items():
        if not any(word in lower for word in alternatives):
            errors.append(f"RECOVERY_FIELD_MISSING: {field}")
    for name, pattern in SECRET_PATTERNS.items():
        if pattern.search(text):
            errors.append(f"SENSITIVE_CONTENT_DETECTED: {name}")
    if not allow_placeholders and re.search(r"\{\{[^{}]+\}\}", text):
        errors.append("UNRESOLVED_PLACEHOLDER")
    if len(text.splitlines()) > 160:
        errors.append("HANDOFF_TOO_LONG")
    return errors


def validate_bundle(root: Path) -> list[str]:
    errors: list[str] = []
    try:
        data = json.loads((root / "templates.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"TEMPLATE_INDEX_INVALID: {exc}"]
    if data.get("skill") != "inhere-create-handoff":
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
        errors.extend(f"{template_id}: {e}" for e in validate(path, True) if "RECOVERY_FIELD_MISSING" not in e)
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("handoff", nargs="?", type=Path)
    parser.add_argument("--allow-placeholders", action="store_true")
    parser.add_argument("--check-bundle", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    errors = validate_bundle(root) if args.check_bundle else (
        validate(args.handoff.resolve(), args.allow_placeholders) if args.handoff else ["HANDOFF_PATH_REQUIRED"]
    )
    print(json.dumps({"ok": not errors, "errors": errors}, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
