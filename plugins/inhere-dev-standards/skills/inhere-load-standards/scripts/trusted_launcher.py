#!/usr/bin/env python3
"""Content-bound, zero-model-tool launcher for Claude Code.

This module deliberately uses only the Python standard library.  The resolver
remains the sole source of rule selection; this launcher only validates and
packages its output, starts Claude with an empty tool surface, and emits a
verifiable evidence chain.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence


PLUGIN_ROOT = Path(__file__).resolve().parents[3]
REPOSITORY_ROOT = Path(__file__).resolve().parents[5]
SCHEMAS_ROOT = PLUGIN_ROOT / "schemas"
PLUGIN_SCRIPTS = PLUGIN_ROOT / "scripts"
LOADER_SCRIPTS = Path(__file__).resolve().parent
if str(LOADER_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(LOADER_SCRIPTS))
if str(PLUGIN_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(PLUGIN_SCRIPTS))
import runtime_locator
from schema_validator import SchemaValidationError, validate_instance
RESOLVER = Path(__file__).with_name("standards.py")
COMPATIBILITY = PLUGIN_ROOT / "references" / "trusted-launcher-compatibility.json"

BUNDLE_SCHEMA_ID = "inhere-dev-standards://trusted-launcher-bundle/v1"
REPORT_SCHEMA_ID = "inhere-dev-standards://trusted-launcher-report/v1"
MANIFEST_SCHEMA_ID = "inhere-dev-standards://trusted-launcher-manifest/v2"
INDEX_SCHEMA_ID = "inhere-dev-standards://trusted-launcher-evidence-index/v1"
LAUNCHER_VERSION = "1.1.0"
PLUGIN_VERSION = "1.6.0"
RESOLVER_RESPONSE = "full"
SAFE_INTEGER = 9007199254740991
MAX_RESOURCES = 64
# The prompt reaches Claude on stdin as one inline user message, so the old
# Windows command-line ceiling no longer applies; this cap bounds the whole
# bundle: 1.5x the largest qualification run (51,504 units, real consumer workspace
# plan), rounded up to a thousand.
MAX_STDIN_UTF16 = 78000
SHA_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

CLAUDE_ARGS = [
    "--print", "--verbose", "--no-session-persistence", "--safe-mode",
    "--strict-mcp-config", "--permission-mode", "dontAsk",
    "--output-format", "stream-json", "--input-format", "text", "--tools", "",
]
PROMPT_PREFIX = (
    "你正在消费 Inhere trusted launcher 的内联规范 bundle。"
    "不得使用或声称使用任何 host 工具、文件、MCP、Hook、Plugin 或项目配置。"
    "只按 resources.order 读取下面的 canonical JSON；核对 role、logical_path、sha256。"
    "最终只输出一个符合 inhere-dev-standards://trusted-launcher-report/v1 的 JSON 对象。\n"
    "BEGIN_TRUSTED_BUNDLE\n"
)
PROMPT_SUFFIX = "\nEND_TRUSTED_BUNDLE\n"

STABLE_ERROR_CODES = {
    "TRUSTED_INPUT_INVALID", "TRUSTED_INPUT_HASH_CHANGED", "TRUSTED_PATH_FORBIDDEN",
    "TRUSTED_BUNDLE_TOO_LARGE",
    "TRUSTED_RESOLVER_FAILED", "TRUSTED_RESOLVER_OUTPUT_INVALID",
    "TRUSTED_COMPATIBILITY_UNSUPPORTED", "TRUSTED_FALLBACK_FORBIDDEN",
    "TRUSTED_CLAUDE_TOOL_SURFACE_NONEMPTY", "TRUSTED_CLAUDE_TOOL_USE_DETECTED",
    "TRUSTED_CLAUDE_FINAL_MISSING", "TRUSTED_CLAUDE_REPORT_INVALID",
    "TRUSTED_LAUNCH_ATTESTATION_MISSING", "TRUSTED_EVIDENCE_INVALID",
    "TRUSTED_PROCESS_IDENTITY_CHANGED", "TRUSTED_PROCESS_CLEANUP_FAILED",
    "TRUSTED_TIMEOUT", "TRUSTED_STDIN_WRITE_FAILED",
    "TRUSTED_RULE_PACK_UNSUPPORTED",
}

SENSITIVE_PATH_COMPONENTS = {
    ".git", ".ssh", ".aws", ".azure", ".gnupg", "credentials", "credential",
    "tokens", "token", "secrets", "secret", "id_rsa", "id_ed25519",
    "private_key", "private-key",
}
SENSITIVE_PATH_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore"}


class TrustedLaunchError(RuntimeError):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        if code not in STABLE_ERROR_CODES:
            raise ValueError(f"unknown trusted launcher error code: {code}")
        super().__init__(message)
        self.code = code
        self.details = details or {}

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": str(self), "details": self.details}


def sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _reject_constant(value: str) -> None:
    raise TrustedLaunchError("TRUSTED_INPUT_INVALID", f"non-finite JSON number is forbidden: {value}")


def _pairs_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise TrustedLaunchError("TRUSTED_INPUT_INVALID", f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _validate_jcs_value(value: Any, path: str = "$") -> None:
    if value is None or isinstance(value, bool):
        return
    if isinstance(value, int):
        if value < -SAFE_INTEGER or value > SAFE_INTEGER:
            raise TrustedLaunchError("TRUSTED_INPUT_INVALID", f"integer outside I-JSON exact range at {path}")
        return
    if isinstance(value, float):
        raise TrustedLaunchError("TRUSTED_INPUT_INVALID", f"floating-point JSON is forbidden at {path}")
    if isinstance(value, str):
        if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise TrustedLaunchError("TRUSTED_INPUT_INVALID", f"lone surrogate is forbidden at {path}")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_jcs_value(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TrustedLaunchError("TRUSTED_INPUT_INVALID", f"non-string object key at {path}")
            _validate_jcs_value(key, f"{path}.<key>")
            _validate_jcs_value(item, f"{path}.{key}")
        return
    raise TrustedLaunchError("TRUSTED_INPUT_INVALID", f"unsupported JSON type at {path}: {type(value).__name__}")


def strict_json_loads(raw: bytes | str) -> Any:
    if isinstance(raw, bytes):
        if raw.startswith(b"\xef\xbb\xbf"):
            raise TrustedLaunchError("TRUSTED_INPUT_INVALID", "UTF-8 BOM is forbidden")
        try:
            text = raw.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise TrustedLaunchError("TRUSTED_INPUT_INVALID", "invalid UTF-8 JSON") from exc
    else:
        text = raw
        if text.startswith("\ufeff"):
            raise TrustedLaunchError("TRUSTED_INPUT_INVALID", "UTF-8 BOM is forbidden")
    try:
        value = json.loads(
            text,
            object_pairs_hook=_pairs_object,
            parse_float=lambda value: (_ for _ in ()).throw(
                TrustedLaunchError("TRUSTED_INPUT_INVALID", f"floating-point JSON is forbidden: {value}")
            ),
            parse_constant=_reject_constant,
        )
    except TrustedLaunchError:
        raise
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise TrustedLaunchError("TRUSTED_INPUT_INVALID", f"invalid JSON: {exc}") from exc
    _validate_jcs_value(value)
    return value


def stream_json_loads(raw: str) -> dict[str, Any]:
    """Parse the vendor stream envelope without applying bundle number policy."""
    try:
        value = json.loads(raw, object_pairs_hook=_pairs_object)
    except TrustedLaunchError:
        raise
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", f"invalid Claude stream JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", "Claude stream event is not an object")
    return value


def _utf16_sort_key(value: str) -> bytes:
    return value.encode("utf-16-be")


def _canonical_text(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, list):
        return "[" + ",".join(_canonical_text(item) for item in value) + "]"
    if isinstance(value, dict):
        keys = sorted(value, key=_utf16_sort_key)
        return "{" + ",".join(
            _canonical_text(key) + ":" + _canonical_text(value[key]) for key in keys
        ) + "}"
    raise TrustedLaunchError("TRUSTED_INPUT_INVALID", f"unsupported canonical JSON type: {type(value).__name__}")


def canonical_json_bytes(value: Any) -> bytes:
    """Return RFC 8785/JCS bytes for the deliberately integer-only contract."""
    _validate_jcs_value(value)
    return _canonical_text(value).encode("utf-8")


def _write_bytes(path: Path, data: bytes) -> None:
    path.write_bytes(data)


def _write_json(path: Path, value: Any) -> None:
    _write_bytes(path, canonical_json_bytes(value))


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _display_path(path: Path) -> str:
    return path.resolve(strict=False).as_posix()


def _has_reparse_point(path: Path) -> bool:
    try:
        return bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400)
    except OSError as exc:
        raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", "cannot inspect path identity") from exc


def _reject_sensitive_path(path: Path, allowed_root: Path, role: str) -> None:
    try:
        relative = path.relative_to(allowed_root)
    except ValueError:
        relative = path
    for component in relative.parts:
        lowered = component.casefold()
        if (
            lowered in SENSITIVE_PATH_COMPONENTS
            or Path(lowered).stem in SENSITIVE_PATH_COMPONENTS
            or lowered == ".env"
            or lowered.startswith(".env.")
            or Path(lowered).suffix in SENSITIVE_PATH_SUFFIXES
        ):
            raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", f"{role} uses a forbidden sensitive path")


def _directory_identity(path: Path) -> tuple[int, int, int]:
    stat = path.stat()
    return int(stat.st_dev), int(stat.st_ino), int(getattr(stat, "st_file_attributes", 0))


def _snapshot_directory_chain(path: Path, root: Path) -> tuple[tuple[Path, tuple[int, int, int]], ...]:
    lexical_root = root.absolute()
    lexical_path = path.absolute()
    try:
        relative = lexical_path.relative_to(lexical_root)
    except ValueError as exc:
        raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", "directory escapes its trusted root") from exc
    current_lexical = lexical_root
    for component in (Path(), *relative.parts):
        if component != Path():
            current_lexical = current_lexical / component
        if current_lexical.is_symlink() or _has_reparse_point(current_lexical):
            raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", "directory chain contains a symlink/reparse point")
    root_resolved = root.resolve(strict=True)
    path_resolved = path.resolve(strict=True)
    try:
        path_resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", "directory escapes its trusted root") from exc
    chain: list[tuple[Path, tuple[int, int, int]]] = []
    current = path_resolved
    while True:
        if not current.is_dir() or current.is_symlink() or _has_reparse_point(current):
            raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", "directory chain contains a symlink/reparse point")
        chain.append((current, _directory_identity(current)))
        if current == root_resolved:
            break
        current = current.parent
    return tuple(reversed(chain))


def _verify_directory_chain(snapshot: Sequence[tuple[Path, tuple[int, int, int]]]) -> None:
    for path, identity in snapshot:
        if path.is_symlink() or _has_reparse_point(path) or _directory_identity(path) != identity:
            raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", "trusted directory ancestor identity changed")


def _validate_timeout(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 300:
        raise TrustedLaunchError("TRUSTED_INPUT_INVALID", f"{name} must be an integer from 1 to 300 seconds")
    return value


def _validated_evidence_root(workspace: Path, evidence_input: Path) -> tuple[Path, tuple[tuple[Path, tuple[int, int, int]], ...]]:
    workspace_tmp = workspace / "tmp"
    snapshot = _snapshot_directory_chain(evidence_input, workspace_tmp)
    evidence_root = evidence_input.resolve(strict=True)
    if evidence_root == workspace_tmp.resolve(strict=True):
        raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", "evidence root must be a strict descendant of workspace/tmp")
    return evidence_root, snapshot


def _file_identity(path: Path) -> dict[str, Any]:
    resolved = path.resolve(strict=True)
    data = resolved.read_bytes()
    return {"path": _display_path(resolved), "sha256": sha256_bytes(data), "byte_length": len(data)}


def _argv_digest(argv: Sequence[str]) -> str:
    return sha256_bytes(canonical_json_bytes(list(argv)))


def _run_checked(argv: Sequence[str], timeout: int, code: str) -> subprocess.CompletedProcess[bytes]:
    try:
        completed = subprocess.run(list(argv), capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TrustedLaunchError(code, f"process could not complete: {exc}") from exc
    if completed.returncode != 0:
        raise TrustedLaunchError(code, f"process exited {completed.returncode}", {"exit_code": completed.returncode})
    return completed


def _git_identity(plugin_root: Path) -> tuple[str, bool, str]:
    repository = plugin_root.parents[1]
    revision = _run_checked(["git", "-C", str(repository), "rev-parse", "HEAD"], 10, "TRUSTED_INPUT_INVALID").stdout.decode().strip()
    status = _run_checked(
        ["git", "-C", str(repository), "status", "--porcelain", "--", str(plugin_root.relative_to(repository))],
        10,
        "TRUSTED_INPUT_INVALID",
    ).stdout
    if not re.fullmatch(r"[0-9a-f]{40,64}", revision):
        raise TrustedLaunchError("TRUSTED_INPUT_INVALID", "central revision is not a full Git object ID")
    try:
        symbolic = subprocess.run(
            ["git", "-C", str(repository), "symbolic-ref", "-q", "HEAD"],
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TrustedLaunchError("TRUSTED_INPUT_INVALID", "central root role is unavailable") from exc
    if symbolic.returncode == 0 and symbolic.stdout.strip():
        root_role = "source-checkout"
    elif symbolic.returncode == 1 and not symbolic.stdout.strip():
        if not _is_self_contained_git_checkout(repository):
            raise TrustedLaunchError(
                "TRUSTED_INPUT_INVALID",
                "runtime release Git administration is not self-contained",
            )
        root_role = "runtime-release"
    else:
        raise TrustedLaunchError("TRUSTED_INPUT_INVALID", "central root role is unavailable")
    return revision, bool(status.strip()), root_role


def _trusted_origin(plugin_root: Path) -> tuple[str, bool, str]:
    resolved_plugin = plugin_root.resolve(strict=True)
    expected_plugin = PLUGIN_ROOT.resolve(strict=True)
    expected_entries = (
        Path(__file__).resolve(strict=True),
        RESOLVER.resolve(strict=True),
        COMPATIBILITY.resolve(strict=True),
        SCHEMAS_ROOT.resolve(strict=True),
    )
    if resolved_plugin != expected_plugin or any(
        entry != expected_plugin and expected_plugin not in entry.parents
        for entry in expected_entries
    ):
        raise TrustedLaunchError(
            "TRUSTED_INPUT_INVALID",
            "trusted launcher, Resolver, schema, and compatibility must share one Plugin root",
        )
    revision, dirty, root_role = _git_identity(resolved_plugin)
    if root_role != "runtime-release":
        raise TrustedLaunchError("TRUSTED_INPUT_INVALID", "trusted launcher requires a detached runtime release")
    if dirty:
        raise TrustedLaunchError("TRUSTED_INPUT_HASH_CHANGED", "central Plugin is dirty")
    return revision, dirty, root_role


def _is_self_contained_git_checkout(repository: Path) -> bool:
    try:
        marker = repository.resolve(strict=True) / ".git"
        if not marker.is_dir() or marker.is_symlink():
            return False

        def git_path(*args: str) -> Path:
            raw = _run_checked(
                ["git", "-C", str(repository), "rev-parse", *args],
                10,
                "TRUSTED_INPUT_INVALID",
            ).stdout.decode("utf-8", errors="strict").strip()
            value = Path(raw)
            candidate = value if value.is_absolute() else repository / value
            return candidate.resolve(strict=True)

        marker_resolved = marker.resolve(strict=True)
        if git_path("--git-dir") != marker_resolved:
            return False
        if git_path("--git-common-dir") != marker_resolved:
            return False
        if git_path("--git-path", "objects") != (marker / "objects").resolve(strict=True):
            return False
        alternates_raw = _run_checked(
            ["git", "-C", str(repository), "rev-parse", "--git-path", "objects/info/alternates"],
            10,
            "TRUSTED_INPUT_INVALID",
        ).stdout.decode("utf-8", errors="strict").strip()
        alternates_value = Path(alternates_raw)
        alternates = alternates_value if alternates_value.is_absolute() else repository / alternates_value
        return not (alternates.is_file() and alternates.read_bytes().strip())
    except (OSError, UnicodeError, ValueError, TrustedLaunchError):
        return False


def _strict_file(path: Path, allowed_root: Path, role: str) -> tuple[Path, bytes]:
    if not path.is_absolute():
        raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", f"{role} path is not absolute")
    if ".." in path.parts:
        raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", f"{role} path contains traversal")
    root = allowed_root.resolve(strict=True)
    _reject_sensitive_path(path, root, role)
    candidate = path
    while True:
        try:
            attributes = candidate.lstat().st_file_attributes
        except AttributeError:
            attributes = 0
        except OSError as exc:
            raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", f"cannot inspect {role} path") from exc
        if candidate.is_symlink() or attributes & 0x400:
            raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", f"{role} crosses a symlink/reparse point")
        if candidate == root or candidate.parent == candidate:
            break
        candidate = candidate.parent
    try:
        resolved = path.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", f"{role} path escapes its allowed root") from exc
    if not resolved.is_file() or resolved.is_symlink():
        raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", f"{role} is not a regular non-symlink file")
    current = resolved.parent
    while current != root:
        if (current / ".git").exists():
            raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", f"{role} crosses a nested Git repository")
        current = current.parent
    try:
        data = resolved.read_bytes()
    except OSError as exc:
        raise TrustedLaunchError("TRUSTED_INPUT_INVALID", f"cannot read {role}") from exc
    if data.startswith(b"\xef\xbb\xbf"):
        raise TrustedLaunchError("TRUSTED_INPUT_INVALID", f"{role} contains UTF-8 BOM")
    try:
        data.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise TrustedLaunchError("TRUSTED_INPUT_INVALID", f"{role} is not strict UTF-8") from exc
    return resolved, data


def _resource(order: int, role: str, path: Path, root: Path, data: bytes) -> dict[str, Any]:
    try:
        logical = path.resolve(strict=True).relative_to(root.resolve(strict=True)).as_posix()
    except ValueError:
        logical = path.name
    return {
        "order": order, "role": role, "path": _display_path(path),
        "logical_path": logical, "sha256": sha256_bytes(data),
        "byte_length": len(data), "encoding": "utf-8", "content": data.decode("utf-8"),
    }


def _load_compatibility(claude_version: str) -> dict[str, Any]:
    policy = strict_json_loads(COMPATIBILITY.read_bytes())
    if not isinstance(policy, dict):
        raise TrustedLaunchError("TRUSTED_COMPATIBILITY_UNSUPPORTED", "compatibility policy is not an object")
    # The Claude CLI version whitelist hard-lock is intentionally not enforced:
    # every CLI upgrade would otherwise refuse to launch. Plugin/launcher/
    # resolver-response identity is still pinned.
    if (policy.get("plugin_version") != PLUGIN_VERSION or
            policy.get("launcher_version") != LAUNCHER_VERSION or
            policy.get("resolver_response") != RESOLVER_RESPONSE):
        raise TrustedLaunchError("TRUSTED_COMPATIBILITY_UNSUPPORTED", "Plugin/launcher tuple is not tracked as supported", {"claude_cli_version": claude_version})
    if policy.get("trusted_failure_fallback") != "forbidden":
        raise TrustedLaunchError("TRUSTED_FALLBACK_FORBIDDEN", "compatibility policy permits trusted fallback")
    return policy


def _claude_version(executable: str) -> str:
    completed = _run_checked([executable, "--version"], 30, "TRUSTED_COMPATIBILITY_UNSUPPORTED")
    match = re.search(rb"([0-9]+\.[0-9]+\.[0-9]+)", completed.stdout + completed.stderr)
    if not match:
        raise TrustedLaunchError("TRUSTED_COMPATIBILITY_UNSUPPORTED", "Claude CLI version is unavailable")
    return match.group(1).decode("ascii")


def _build_resources(workspace: Path, plugin_root: Path, resolver_path: Path, resolver_raw: bytes, result: dict[str, Any]) -> list[dict[str, Any]]:
    resources: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(role: str, path: Path, root: Path, raw_override: bytes | None = None) -> None:
        resolved, raw = _strict_file(path, root, role) if raw_override is None else (path.resolve(strict=True), raw_override)
        key = os.path.normcase(str(resolved))
        if key in seen:
            raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", f"duplicate resource path: {resolved}")
        seen.add(key)
        resources.append(_resource(len(resources), role, resolved, root, raw))

    add("claude_entry", workspace / "CLAUDE.md", workspace)
    add("workspace_manifest", workspace / "standards.json", workspace)
    add("resolver_output", resolver_path, resolver_path.parent, resolver_raw)
    for value in result.get("required_rule_files", []):
        path = Path(value)
        add("required_rule", path if path.is_absolute() else plugin_root / path, plugin_root)
    for value in result.get("local_context_files", []):
        path = Path(value)
        add("local_context", path if path.is_absolute() else workspace / path, workspace)
    for value in result.get("local_rule_files", []):
        path = Path(value)
        add("local_rule", path if path.is_absolute() else workspace / path, workspace)
    for value in result.get("required_skill_files", []):
        path = Path(value)
        if not path.is_absolute():
            path = plugin_root / path
        add("required_skill" if path.name == "SKILL.md" else "required_skill_reference", path, plugin_root)
    if len(resources) > MAX_RESOURCES:
        raise TrustedLaunchError("TRUSTED_BUNDLE_TOO_LARGE", "too many resources")
    return resources


def _manifest_binding_digest(manifest: dict[str, Any]) -> str:
    """Bind the pre-prompt manifest fields without creating a prompt/hash cycle."""
    binding = dict(manifest)
    binding["prompt_sha256"] = "sha256:" + "0" * 64
    binding["claude_argv_sha256"] = "sha256:" + "0" * 64
    return sha256_bytes(canonical_json_bytes(binding))


def build_bundle(payload: dict[str, Any]) -> dict[str, Any]:
    return {"$schema": BUNDLE_SCHEMA_ID, "payload": payload, "bundle_sha256": sha256_bytes(canonical_json_bytes(payload))}


def verify_bundle(bundle: dict[str, Any]) -> None:
    if bundle.get("$schema") != BUNDLE_SCHEMA_ID or not isinstance(bundle.get("payload"), dict):
        raise TrustedLaunchError("TRUSTED_INPUT_INVALID", "bundle envelope is invalid")
    if bundle.get("bundle_sha256") != sha256_bytes(canonical_json_bytes(bundle["payload"])):
        raise TrustedLaunchError("TRUSTED_INPUT_HASH_CHANGED", "bundle digest mismatch")


def expected_report(bundle: dict[str, Any]) -> dict[str, Any]:
    payload = bundle["payload"]
    return {
        "$schema": REPORT_SCHEMA_ID,
        "entry_mode": "trusted_launcher",
        "bundle_sha256": bundle["bundle_sha256"],
        "launcher_manifest_sha256": payload["launcher"]["manifest_sha256"],
        "resolver_output_sha256": payload["resolution"]["sha256"],
        "central_revision": payload["resolution"]["central_revision"],
        "session_fingerprint": payload["resolution"]["session_fingerprint"],
        "profiles": payload["resolution"]["profiles"],
        "modules": payload["resolution"]["modules"],
        "resources": [
            {key: item[key] for key in ("order", "role", "logical_path", "sha256")} | {"loaded": True}
            for item in payload["resources"]
        ],
        "tool_use_count": 0,
        "route": {"task_classes": payload["resolution"]["task_classes"], "supmode_triggered": False},
        "warnings": [],
    }


def build_prompt(bundle: dict[str, Any]) -> str:
    report = expected_report(bundle)
    return (
        PROMPT_PREFIX + canonical_json_bytes(bundle).decode("utf-8") + PROMPT_SUFFIX
        + "只返回下面这个精确 JSON 对象；不得增加、删除、重命名字段，不得使用 Markdown fence。"
        + "确认已按 order 消费全部内联 resources 后原样输出：\n"
        + canonical_json_bytes(report).decode("utf-8")
    )


def _count_tool_use_blocks(value: Any) -> int:
    """Count structural tool_use blocks; string content (for example a quoted
    '"type": "tool_use"' in assistant text) is never traversed as structure."""
    if isinstance(value, dict):
        own = 1 if value.get("type") == "tool_use" else 0
        return own + sum(_count_tool_use_blocks(item) for item in value.values())
    if isinstance(value, list):
        return sum(_count_tool_use_blocks(item) for item in value)
    return 0


def builtin_plugin_allowlist(policy: dict[str, Any], claude_version: str | None) -> tuple[str, ...]:
    """Built-in plugins the qualified CLI version always loads, even in safe mode."""
    allowed = (policy.get("claude_cli", {}).get("builtin_plugins") or {}).get(claude_version or "", [])
    return tuple(allowed) if isinstance(allowed, list) else ()


def _check_init_plugins(plugins: Any, allowed_builtin: Sequence[str]) -> None:
    # Only Claude Code's own built-in plugins named for this CLI version may
    # appear; tools and MCP must still be empty, so they add no model tool.
    if plugins in ([], {}):
        return
    if not isinstance(plugins, list) or not all(
        isinstance(item, dict)
        and set(item) == {"name", "path", "source"}
        and item["name"] in allowed_builtin
        and item["path"] == "builtin"
        and item["source"] == f"{item['name']}@builtin"
        for item in plugins
    ):
        raise TrustedLaunchError("TRUSTED_CLAUDE_TOOL_SURFACE_NONEMPTY", "Claude init plugins is non-empty")


def _report_from_stream(
    lines: Sequence[str], allowed_builtin_plugins: Sequence[str] = ()
) -> tuple[dict[str, Any], dict[str, Any]]:
    init: dict[str, Any] | None = None
    final_text: str | None = None
    result_event: dict[str, Any] | None = None
    tool_use_count = 0
    for line in lines:
        try:
            event = stream_json_loads(line)
        except TrustedLaunchError as exc:
            raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", f"Claude stream contains malformed JSON: {exc}") from exc
        if event.get("type") == "system" and event.get("subtype") == "init":
            if init is not None:
                raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", "multiple Claude init events")
            init = event
        if event.get("type") == "result":
            if final_text is not None:
                raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", "multiple Claude result events")
            result_event = event
            final_text = event.get("result")
        tool_use_count += _count_tool_use_blocks(event)
    if init is None:
        raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", "Claude init event is missing")
    for field in ("tools", "mcp_servers"):
        if init.get(field) not in ([], {}):
            raise TrustedLaunchError("TRUSTED_CLAUDE_TOOL_SURFACE_NONEMPTY", f"Claude init {field} is non-empty")
    _check_init_plugins(init.get("plugins"), allowed_builtin_plugins)
    if tool_use_count:
        raise TrustedLaunchError("TRUSTED_CLAUDE_TOOL_USE_DETECTED", "Claude emitted tool_use")
    if result_event is None or not (
        result_event.get("subtype") == "success"
        and result_event.get("is_error") is False
        and result_event.get("api_error_status") is None
        and result_event.get("terminal_reason") == "completed"
    ):
        raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", "Claude result is not an explicit successful completed terminal event")
    if not isinstance(final_text, str) or not final_text.strip():
        raise TrustedLaunchError("TRUSTED_CLAUDE_FINAL_MISSING", "Claude final result is missing")
    try:
        report = strict_json_loads(final_text)
    except TrustedLaunchError as exc:
        raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", "Claude final is not strict JSON") from exc
    if not isinstance(report, dict):
        raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", "Claude report is not an object")
    try:
        validate_instance(report, SCHEMAS_ROOT / "trusted-launcher-report.schema.json", instance_name="trusted_report")
    except (OSError, SchemaValidationError) as exc:
        raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", f"Claude report schema mismatch: {exc}") from exc
    return init, report


def _validate_report(report: dict[str, Any], bundle: dict[str, Any], manifest_digest: str, resolver_sha: str) -> None:
    if report != expected_report(bundle):
        raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", "Claude report differs from the exact content-bound report")
    payload = bundle["payload"]
    expected = {
        "entry_mode": "trusted_launcher",
        "bundle_sha256": bundle["bundle_sha256"],
        "launcher_manifest_sha256": manifest_digest,
        "resolver_output_sha256": resolver_sha,
        "central_revision": payload["resolution"]["central_revision"],
        "session_fingerprint": payload["resolution"]["session_fingerprint"],
        "profiles": payload["resolution"]["profiles"],
        "modules": payload["resolution"]["modules"],
        "tool_use_count": 0,
    }
    for key, value in expected.items():
        if report.get(key) != value:
            raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", f"Claude report mismatch: {key}")
    expected_resources = [
        {key: item[key] for key in ("order", "role", "logical_path", "sha256")} | {"loaded": True}
        for item in payload["resources"]
    ]
    if report.get("resources") != expected_resources:
        raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", "Claude resource report mismatch")
    if not isinstance(report.get("route"), dict) or report["route"].get("task_classes") != payload["resolution"]["task_classes"]:
        raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", "Claude route report mismatch")


class _ProcessBoundary:
    """Own the launched Claude process; cleanup is handle-based terminate/kill.

    The former Windows Job Object / CREATE_SUSPENDED / thread-resume machinery
    was removed as beyond the single-user threat model. POSIX signals the
    process group; Windows terminates the process handle. (Windows behaviour
    still needs on-host verification.)"""

    def __init__(self, process: subprocess.Popen[str]) -> None:
        self.process = process

    def verify_identity(self) -> None:
        if self.process.pid <= 0:
            raise TrustedLaunchError("TRUSTED_PROCESS_IDENTITY_CHANGED", "invalid owned process identity")

    def terminate(self) -> None:
        self.verify_identity()
        if self.process.poll() is None:
            if os.name != "nt":
                try:
                    os.killpg(self.process.pid, 15)
                except (AttributeError, ProcessLookupError):
                    self.process.terminate()
            else:
                self.process.terminate()
        try:
            self.process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.process.kill()
            try:
                self.process.wait(timeout=30)
            except subprocess.TimeoutExpired as exc:
                raise TrustedLaunchError("TRUSTED_PROCESS_CLEANUP_FAILED", "owned process did not terminate") from exc

    def close(self) -> None:
        return None


def _run_claude(
    argv: Sequence[str], cwd: Path, stdin_bytes: bytes, total_timeout: int = 300, first_timeout: int = 45,
    no_progress_timeout: int = 90, final_timeout: int = 120,
) -> tuple[int, list[str], str, dict[str, Any]]:
    total_timeout = _validate_timeout(total_timeout, "total timeout")
    first_timeout = _validate_timeout(first_timeout, "first-stream timeout")
    no_progress_timeout = _validate_timeout(no_progress_timeout, "no-progress timeout")
    final_timeout = _validate_timeout(final_timeout, "final timeout")
    started = time.monotonic()
    creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    process = subprocess.Popen(
        list(argv), cwd=str(cwd), stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        encoding="utf-8", errors="strict", creationflags=creationflags,
        start_new_session=os.name != "nt",
    )
    try:
        boundary = _ProcessBoundary(process)
        boundary.verify_identity()
    except BaseException:
        process.kill()
        process.wait(timeout=30)
        if process.stdin is not None:
            process.stdin.close()
        if process.stdout is not None:
            process.stdout.close()
        if process.stderr is not None:
            process.stderr.close()
        raise
    identity = {"pid": process.pid, "started_at": _now(), "argv_sha256": _argv_digest(argv), "cwd": _display_path(cwd), "executable": _display_path(Path(argv[0]))}
    events: queue.Queue[tuple[str, str | None]] = queue.Queue()

    def reader(name: str, stream: Any) -> None:
        try:
            for line in stream:
                events.put((name, line.rstrip("\r\n")))
        finally:
            events.put((name, None))

    assert process.stdin is not None and process.stdout is not None and process.stderr is not None
    stdin_failure: list[str] = []

    def writer(stream: Any) -> None:
        # Binary write through the raw buffer: text-mode stdin would turn
        # every "\n" into os.linesep on Windows and send bytes other than
        # the ones prompt_sha256 binds.
        try:
            stream.buffer.write(stdin_bytes)
            stream.buffer.flush()
            stream.close()
        except (OSError, ValueError) as exc:
            stdin_failure.append(f"{type(exc).__name__}: {exc}")
            events.put(("stdin_error", stdin_failure[-1]))

    threads = [
        threading.Thread(target=reader, args=("stdout", process.stdout), daemon=True),
        threading.Thread(target=reader, args=("stderr", process.stderr), daemon=True),
    ]
    for thread in threads:
        thread.start()
    # Start writing only after both readers drain, so a full pipe cannot deadlock.
    threads.append(threading.Thread(target=writer, args=(process.stdin,), daemon=True))
    threads[-1].start()
    stdout_lines: list[str] = []
    stderr_lines: list[str] = []
    closed: set[str] = set()
    last_progress = started
    first_stream_at: float | None = None
    final_seen = False
    try:
        while len(closed) < 2 or process.poll() is None:
            boundary.verify_identity()
            now = time.monotonic()
            if now - started > total_timeout:
                raise TrustedLaunchError("TRUSTED_TIMEOUT", "Claude total deadline exceeded")
            if not stdout_lines and now - started > first_timeout:
                raise TrustedLaunchError("TRUSTED_TIMEOUT", "Claude first-stream deadline exceeded")
            if stdout_lines and now - last_progress > no_progress_timeout:
                raise TrustedLaunchError("TRUSTED_TIMEOUT", "Claude no-progress deadline exceeded")
            if first_stream_at is not None and not final_seen and now - first_stream_at > final_timeout:
                raise TrustedLaunchError("TRUSTED_TIMEOUT", "Claude final deadline exceeded")
            try:
                source, line = events.get(timeout=0.2)
            except queue.Empty:
                continue
            if source == "stdin_error":
                raise TrustedLaunchError("TRUSTED_STDIN_WRITE_FAILED", f"writing the bundle to Claude stdin failed: {line}")
            if line is None:
                closed.add(source)
                continue
            last_progress = time.monotonic()
            if source == "stdout":
                stdout_lines.append(line)
                first_stream_at = first_stream_at or last_progress
                try:
                    final_seen = final_seen or stream_json_loads(line).get("type") == "result"
                except TrustedLaunchError:
                    pass
            else:
                stderr_lines.append(line)
        threads[-1].join(timeout=5)
        if stdin_failure:
            # Claude can exit before reading the whole bundle; the write error
            # may land after both streams closed, so check it explicitly.
            raise TrustedLaunchError("TRUSTED_STDIN_WRITE_FAILED", f"writing the bundle to Claude stdin failed: {stdin_failure[0]}")
        for thread in threads:
            thread.join(timeout=1)
        return process.returncode or 0, stdout_lines, "\n".join(stderr_lines), identity
    except BaseException:
        boundary.terminate()
        for thread in threads:
            thread.join(timeout=1)
        raise
    finally:
        try:
            if process.stdin is not None and not process.stdin.closed:
                process.stdin.close()
        except (OSError, ValueError):
            pass
        process.stdout.close()
        process.stderr.close()
        boundary.close()


def _artifact(path: Path, role: str) -> dict[str, Any]:
    data = path.read_bytes()
    return {"role": role, "path": path.name, "byte_length": len(data), "sha256": sha256_bytes(data)}


def _build_index(run_dir: Path, run_id: str, revision: str, roles: Sequence[tuple[str, str]], cross: dict[str, str]) -> dict[str, Any]:
    artifacts = [_artifact(run_dir / name, role) for name, role in roles]
    payload = {"run_id": run_id, "candidate_revision": revision, "artifacts": artifacts, "cross_references": cross}
    return {"$schema": INDEX_SCHEMA_ID, "payload": payload, "evidence_index_sha256": sha256_bytes(canonical_json_bytes(payload))}


def _atomic_completion(run_dir: Path, run_id: str, index_digest: str) -> None:
    payload = {"$schema": "inhere-dev-standards://trusted-launcher-completion/v1", "run_id": run_id, "evidence_index_sha256": index_digest, "outcome": "PASS"}
    temporary = run_dir / ".completion.json.partial"
    _write_json(temporary, payload)
    os.replace(temporary, run_dir / "completion.json")


def _reject_rule_pack_manifest(workspace: Path) -> None:
    """Trusted mode does not cover external rule packs; refuse before any evidence."""
    try:
        manifest = strict_json_loads((workspace / "standards.json").read_bytes())
    except (OSError, TrustedLaunchError) as exc:
        raise TrustedLaunchError("TRUSTED_INPUT_INVALID", "workspace standards.json is unreadable or not strict JSON") from exc
    if not isinstance(manifest, dict):
        raise TrustedLaunchError("TRUSTED_INPUT_INVALID", "workspace standards.json is not an object")
    profiles = manifest.get("profiles")
    if "rule_pack" in manifest or (
        isinstance(profiles, list) and any(isinstance(item, str) and ":" in item for item in profiles)
    ):
        raise TrustedLaunchError("TRUSTED_RULE_PACK_UNSUPPORTED", "trusted mode does not support rule packs")


def _reject_rule_pack_resolution(resolution: dict[str, Any]) -> None:
    """Second gate: the Resolver output itself must carry no rule pack."""
    if "rule_pack" in resolution or resolution.get("pack_rule_files"):
        raise TrustedLaunchError("TRUSTED_RULE_PACK_UNSUPPORTED", "Resolver output contains a rule pack")


def execute(args: argparse.Namespace) -> Path:
    _validate_timeout(args.claude_timeout, "Claude timeout")
    workspace_input = Path(args.workspace).absolute()
    _snapshot_directory_chain(workspace_input, workspace_input)
    workspace = workspace_input.resolve(strict=True)
    plugin_root = Path(args.standards_root).resolve(strict=True)
    revision, dirty, root_role = _trusted_origin(plugin_root)
    _reject_rule_pack_manifest(workspace)
    workspace_tmp = workspace / "tmp"
    evidence_input = Path(args.evidence_root).absolute()
    evidence_root, evidence_snapshot = _validated_evidence_root(workspace, evidence_input)
    run_id = args.run_id or ("trusted-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:12])
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{7,127}", run_id):
        raise TrustedLaunchError("TRUSTED_INPUT_INVALID", "invalid run ID")
    run_dir = evidence_root / run_id
    _verify_directory_chain(evidence_snapshot)
    run_dir.mkdir(exist_ok=False)
    run_snapshot = _snapshot_directory_chain(run_dir, workspace_tmp)
    sterile = run_dir / "sterile-cwd"
    sterile.mkdir()
    sterile_snapshot = _snapshot_directory_chain(sterile, workspace_tmp)
    if any(sterile.iterdir()):
        raise TrustedLaunchError("TRUSTED_PATH_FORBIDDEN", "sterile cwd is not empty")

    claude_executable = shutil.which(args.claude) or args.claude
    claude_path = Path(claude_executable)
    if not claude_path.is_file():
        raise TrustedLaunchError("TRUSTED_COMPATIBILITY_UNSUPPORTED", "Claude executable identity is unavailable")
    claude_identity = _file_identity(claude_path)
    python_identity = _file_identity(Path(sys.executable))
    claude_version = _claude_version(claude_executable)
    compatibility_policy = _load_compatibility(claude_version)

    resolver_argv = [
        sys.executable, str(RESOLVER), "resolve", "--workspace", str(workspace),
        "--agent", "claude", "--standards-root", str(plugin_root), "--consumer-mode",
        "--response", RESOLVER_RESPONSE, "--format", "json",
    ]
    for task in args.task:
        resolver_argv.extend(["--task", task])
    resolver_completed = _run_checked(resolver_argv, 30, "TRUSTED_RESOLVER_FAILED")
    _write_json(run_dir / "resolver-argv.json", resolver_argv)
    _write_bytes(run_dir / "resolver-stdout.json", resolver_completed.stdout)
    _write_bytes(run_dir / "resolver-stderr.txt", resolver_completed.stderr)
    _write_json(run_dir / "resolver-process.json", {"exit_code": resolver_completed.returncode, "argv_sha256": _argv_digest(resolver_argv), "executable": _display_path(Path(sys.executable))})
    try:
        resolution = strict_json_loads(resolver_completed.stdout)
    except TrustedLaunchError as exc:
        raise TrustedLaunchError("TRUSTED_RESOLVER_OUTPUT_INVALID", "Resolver output is not strict JSON") from exc
    if (not isinstance(resolution, dict) or resolution.get("standards_revision") != revision or
            resolution.get("standards_dirty") is not False or
            resolution.get("standards_identity_source") != "git" or
            resolution.get("standards_root_role") != "runtime-release" or
            resolution.get("consumer_mode") is not True):
        raise TrustedLaunchError("TRUSTED_RESOLVER_OUTPUT_INVALID", "Resolver release identity attestation mismatch")
    if Path(resolution.get("workspace_root", "")).resolve(strict=False) != workspace or Path(resolution.get("standards_root", "")).resolve(strict=False) != plugin_root:
        raise TrustedLaunchError("TRUSTED_RESOLVER_OUTPUT_INVALID", "Resolver root binding mismatch")
    if resolution.get("task_classes") != list(dict.fromkeys(args.task)):
        raise TrustedLaunchError("TRUSTED_RESOLVER_OUTPUT_INVALID", "Resolver task binding mismatch")
    _reject_rule_pack_resolution(resolution)

    resources = _build_resources(workspace, plugin_root, run_dir / "resolver-stdout.json", resolver_completed.stdout, resolution)
    entry_identity = _file_identity(workspace / "CLAUDE.md")
    workspace_manifest_identity = _file_identity(workspace / "standards.json")
    input_hashes = {
        "claude_entry": entry_identity["sha256"],
        "workspace_manifest": workspace_manifest_identity["sha256"],
        "resolver": _file_identity(RESOLVER)["sha256"],
        "launcher": _file_identity(Path(__file__))["sha256"],
        "compatibility": _file_identity(COMPATIBILITY)["sha256"],
        "python": python_identity["sha256"],
        "claude": claude_identity["sha256"],
    }

    placeholder = "sha256:" + "0" * 64
    claude_argv = [claude_executable, *CLAUDE_ARGS]
    manifest = {
        "$schema": MANIFEST_SCHEMA_ID, "run_id": run_id, "entry_mode": "trusted_launcher",
        "launcher_version": LAUNCHER_VERSION, "plugin_version": PLUGIN_VERSION,
        "central_revision": revision, "created_at": _now(), "workspace_root": _display_path(workspace),
        "sterile_cwd": _display_path(sterile), "resolver_argv": resolver_argv,
        "resolver_argv_sha256": _argv_digest(resolver_argv), "claude_argv": claude_argv,
        "claude_argv_sha256": placeholder, "prompt_sha256": placeholder,
        "input_hashes": input_hashes, "debug_enabled": False,
    }
    manifest_digest = _manifest_binding_digest(manifest)
    claude_security_argv_sha256 = _argv_digest(claude_argv)
    payload = {
        "entry_mode": "trusted_launcher", "bundle_version": "1.0.0",
        "launcher": {
            "id": "inhere-trusted-launcher", "version": LAUNCHER_VERSION,
            "path": _display_path(Path(__file__)), "sha256": input_hashes["launcher"],
            "manifest_sha256": manifest_digest,
            "python": {**python_identity, "version": sys.version.split()[0]},
            "resolver": {"path": _display_path(RESOLVER), "sha256": input_hashes["resolver"], "argv_sha256": manifest["resolver_argv_sha256"]},
            "claude": {**claude_identity, "version": claude_version, "argv_sha256": claude_security_argv_sha256},
            "evidence_run_id": run_id,
        },
        "workspace": {"root": _display_path(workspace), "entry": entry_identity, "manifest": workspace_manifest_identity},
        "resolution": {
            "schema": "inhere-dev-standards://resolver-output/v1", "sha256": sha256_bytes(resolver_completed.stdout),
            "central_root": _display_path(plugin_root), "central_revision": revision,
            "standards_dirty": False, "session_fingerprint": resolution["session_fingerprint"],
            "task_classes": resolution["task_classes"], "profiles": resolution["profiles"], "modules": resolution["modules"],
        },
        "resources": resources,
    }
    bundle = build_bundle(payload)
    validate_instance(bundle, SCHEMAS_ROOT / "trusted-launcher-bundle.schema.json", instance_name="trusted_bundle")
    prompt = build_prompt(bundle)
    if len(prompt.encode("utf-16-le")) // 2 > MAX_STDIN_UTF16:
        raise TrustedLaunchError("TRUSTED_BUNDLE_TOO_LARGE", "inline prompt exceeds UTF-16 limit")
    # These exact bytes go to Claude's stdin; the bundle binds the pre-prompt
    # manifest digest to avoid a digest cycle.
    stdin_bytes = prompt.encode("utf-8")
    manifest["prompt_sha256"] = sha256_bytes(stdin_bytes)
    manifest["claude_argv_sha256"] = _argv_digest(claude_argv)

    _write_json(run_dir / "launcher-manifest.json", manifest)
    validate_instance(manifest, SCHEMAS_ROOT / "trusted-launcher-manifest.schema.json", instance_name="trusted_manifest")
    _write_json(run_dir / "bundle.json", bundle)
    _write_json(run_dir / "claude-argv.json", manifest["claude_argv"])
    _verify_directory_chain(run_snapshot)
    _verify_directory_chain(sterile_snapshot)
    exit_code, stream_lines, stderr, process_identity = _run_claude(claude_argv, sterile, stdin_bytes, total_timeout=args.claude_timeout)
    _write_bytes(run_dir / "claude-stream.jsonl", ("\n".join(stream_lines) + "\n").encode("utf-8"))
    _write_bytes(run_dir / "claude-stderr.txt", stderr.encode("utf-8"))
    _write_json(run_dir / "claude-process.json", process_identity | {"exit_code": exit_code})
    if exit_code != 0:
        raise TrustedLaunchError("TRUSTED_CLAUDE_REPORT_INVALID", f"Claude exited {exit_code}")
    _, report = _report_from_stream(stream_lines, builtin_plugin_allowlist(compatibility_policy, claude_version))
    _validate_report(report, bundle, manifest_digest, sha256_bytes(resolver_completed.stdout))
    _write_json(run_dir / "claude-final.json", report)
    if any(sterile.iterdir()):
        raise TrustedLaunchError("TRUSTED_EVIDENCE_INVALID", "sterile cwd contains unknown files")

    roles = [
        ("resolver-argv.json", "resolver_argv"), ("resolver-stdout.json", "resolver_stdout"),
        ("resolver-stderr.txt", "resolver_stderr"), ("resolver-process.json", "resolver_process"),
        ("launcher-manifest.json", "launcher_manifest"),
        ("bundle.json", "bundle"), ("claude-argv.json", "claude_argv"),
        ("claude-stream.jsonl", "claude_stream"), ("claude-stderr.txt", "claude_stderr"),
        ("claude-process.json", "claude_process"), ("claude-final.json", "claude_final"),
    ]
    cross = {
        "bundle_sha256": bundle["bundle_sha256"], "manifest_binding_sha256": manifest_digest,
        "resolver_output_sha256": sha256_bytes(resolver_completed.stdout),
        "prompt_sha256": manifest["prompt_sha256"], "session_fingerprint": resolution["session_fingerprint"],
    }
    index = _build_index(run_dir, run_id, revision, roles, cross)
    validate_instance(index, SCHEMAS_ROOT / "trusted-launcher-evidence-index.schema.json", instance_name="trusted_evidence_index")
    _write_json(run_dir / "evidence-index.json", index)
    _verify_directory_chain(run_snapshot)
    _atomic_completion(run_dir, run_id, index["evidence_index_sha256"])
    return run_dir


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--task", action="append", required=True, choices=["explain", "diagnose", "bugfix", "design", "plan", "implement", "test", "review", "git", "database", "deploy", "hardware", "handoff", "unknown"])
    parser.add_argument("--standards-root")
    parser.add_argument("--releases-root")
    parser.add_argument("--release")
    parser.add_argument("--expected-revision")
    parser.add_argument("--evidence-root", required=True)
    parser.add_argument("--run-id")
    parser.add_argument("--claude", default="claude")
    parser.add_argument("--claude-timeout", type=lambda raw: _validate_timeout(int(raw), "Claude timeout"), default=300)
    return parser.parse_args(argv)


def _exec_selected_launcher(
    target_launcher: Path, raw_argv: Sequence[str], environment: dict[str, str]
) -> None:
    argv = [sys.executable, str(target_launcher), *raw_argv]
    if os.name == "nt":
        completed = subprocess.run(argv, env=environment, check=False)
        raise SystemExit(completed.returncode)
    os.execve(sys.executable, argv, environment)
    raise AssertionError("trusted launcher exec unexpectedly returned")


def _target_launcher_argv(args: argparse.Namespace, plugin_root: str) -> list[str]:
    projected = ["--workspace", args.workspace]
    for task in args.task:
        projected.extend(["--task", task])
    projected.extend([
        "--standards-root", plugin_root,
        "--evidence-root", args.evidence_root,
    ])
    if args.run_id is not None:
        projected.extend(["--run-id", args.run_id])
    projected.extend([
        "--claude", args.claude,
        "--claude-timeout", str(args.claude_timeout),
    ])
    return projected


def _select_or_dispatch(args: argparse.Namespace) -> argparse.Namespace:
    selected = runtime_locator.RuntimeLocator.resolve(
        args.workspace,
        explicit_plugin_root=args.standards_root,
        releases_root=args.releases_root,
        requested_release=args.release,
        expected_revision=args.expected_revision,
        entry_mode="trusted",
        command_mode="consumer",
    )
    target_launcher = Path(selected.trusted_launcher_path).resolve(strict=True)
    current_launcher = Path(__file__).resolve(strict=True)
    if target_launcher != current_launcher:
        environment = os.environ.copy()
        environment[runtime_locator.DISPATCH_MARKER_ENV] = selected.plugin_root
        _exec_selected_launcher(
            target_launcher,
            _target_launcher_argv(args, selected.plugin_root),
            environment,
        )
        raise AssertionError("selected launcher dispatch unexpectedly returned")
    selected_plugin = Path(selected.plugin_root).resolve(strict=True)
    selected_resolver = Path(selected.resolver_path).resolve(strict=True)
    if selected_plugin != PLUGIN_ROOT.resolve(strict=True) or selected_resolver != RESOLVER.resolve(strict=True):
        raise TrustedLaunchError(
            "TRUSTED_INPUT_INVALID",
            "selected trusted launcher origin does not match its Plugin and Resolver",
        )
    args.standards_root = str(selected_plugin)
    return args


def main(argv: Sequence[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    try:
        run_dir = execute(_select_or_dispatch(parse_args(raw_argv)))
        print(json.dumps({"status": "PASS", "run_dir": str(run_dir)}, ensure_ascii=False))
        return 0
    except runtime_locator.LocatorError as exc:
        print(json.dumps(runtime_locator._error_payload(exc), ensure_ascii=False, sort_keys=True))
        return 2
    except TrustedLaunchError as exc:
        print(json.dumps(exc.as_dict(), ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
