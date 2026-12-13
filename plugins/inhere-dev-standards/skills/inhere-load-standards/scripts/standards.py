#!/usr/bin/env python3
"""Initialize, resolve, validate, render, and audit Inhere development standards."""

from __future__ import annotations

import argparse
import base64
import contextlib
import datetime as dt
import functools
import hashlib
import json
import ntpath
import os
import re
import stat
import subprocess
import sys
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Iterable, NoReturn, Sequence


PLUGIN_ROOT = Path(__file__).resolve().parents[3]
PLUGIN_SCRIPTS = PLUGIN_ROOT / "scripts"
LOADER_SCRIPTS = Path(__file__).resolve().parent
if str(PLUGIN_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(PLUGIN_SCRIPTS))
if str(LOADER_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(LOADER_SCRIPTS))

import schema_validator
from schema_validator import SchemaValidationError, validate_instance
import runtime_pickup
import runtime_locator
import universal_skill_shims

MANAGED_RENDER_MARKER = "<!-- GENERATED FILE: DO NOT EDIT -->"
MANAGED_BLOCK_BEGIN = "<!-- BEGIN INHERE DEV STANDARDS v:1 -->"
MANAGED_BLOCK_END = "<!-- END INHERE DEV STANDARDS -->"
TASK_CLASS_ORDER = (
    "baseline", "explain", "diagnose", "bugfix", "design", "plan", "implement", "test", "review",
    "git", "database", "deploy", "hardware", "handoff", "unknown",
)
TASK_CLASSES = set(TASK_CLASS_ORDER)
BASELINE_TASK_CLASS = "baseline"
# Selected only by the Loader's unbound branch; never accepted from --task.
INTERNAL_TASK_CLASSES = {BASELINE_TASK_CLASS}
MUTATING_TASKS = {"bugfix", "implement", "git", "database", "deploy", "hardware"}
TASK_TOKEN_RE = re.compile(r"^[a-z][a-z0-9_-]*$")
STABLE_ERROR_CODES = {
    "STANDARDS_ROOT_MISSING", "CATALOG_INVALID", "PROFILE_INVALID",
    "PROFILE_CYCLE", "WORKSPACE_NOT_BOUND", "WORKSPACE_BINDING_BROKEN",
    "WORKSPACE_MANIFEST_INVALID", "WORKSPACE_PROBE_OUTPUT_INVALID", "REQUIRED_RULE_FILE_MISSING",
    "REQUIRED_SKILL_MISSING", "WORKFLOW_ROUTE_MISMATCH",
    "EXCEPTION_NOT_APPLICABLE", "STANDARDS_DIRTY", "STANDARDS_RELEASE_REQUIRED",
    "SESSION_FINGERPRINT_CHANGED", "SESSION_SCOPE_CHANGED", "SESSION_VERIFICATION_INVALID",
    "TASK_CLASS_UNSAFE_UNKNOWN",
    "AMBIGUOUS_LEGACY_RULE_ID", "UNSAFE_PATH", "RENDER_TARGET_UNMANAGED",
    "REVISION_UNAVAILABLE",
    "RESOLVER_OUTPUT_INVALID",
    "INIT_WORKSPACE_INVALID", "INIT_TARGET_CONFLICT",
    "CONTEXT_DELIVERY_INVALID", "CONTEXT_DELIVERY_IO_ERROR",
    "AGENT_ADAPTER_UNKNOWN",
    "SKILL_SHIM_TARGET_INVALID", "SKILL_SHIM_CONFLICT",
    "SKILL_SHIM_OWNERSHIP_INVALID", "SKILL_SHIM_DRIFT",
    "SKILL_SHIM_RUNTIME_REQUIRED", "SKILL_SHIM_IO_ERROR",
    "SKILL_RESOURCE_ROUTING_INVALID", "RUNTIME_PICKUP_INPUT_INVALID",
    "RUNTIME_PICKUP_OUTPUT_INVALID",
    "STANDARDS_SELECTION_CONFLICT", "STANDARDS_RELEASES_ROOT_MISSING",
    "STANDARDS_RELEASE_PIN_REQUIRED", "STANDARDS_RUNTIME_NOT_FOUND",
    "STANDARDS_RUNTIME_PATH_UNSAFE", "STANDARDS_RUNTIME_VERSION_MISMATCH",
    "STANDARDS_RUNTIME_VERSION_CONFLICT", "STANDARDS_ENTRYPOINT_MISMATCH",
    "STANDARDS_DISPATCH_LOOP",
    "RULE_PACK_MISSING", "RULE_PACK_IDENTITY_MISMATCH", "RULE_PACK_INVALID", "RULE_PACK_CORE_TOO_OLD",
    "LOCAL_RULES_INVALID",
}

CONTEXT_DELIVERY_CONTRACT = "inhere-dev-standards://context-delivery-output/v5"
CONTEXT_DELIVERY_MANIFEST_CONTRACT = "inhere-dev-standards://context-delivery-manifest/v3"
MAX_SESSION_VERIFICATION_RECEIPT_BYTES = 1024
MAX_SEMANTIC_RECEIPT_BYTES = 1024


@dataclass(frozen=True)
class ResolutionSnapshot:
    """Fully validated authority state from which every response is projected."""

    full_response: dict[str, Any]
    required_resources: tuple[dict[str, str], ...]
    semantic_resources: tuple[dict[str, str], ...]
    effective_rule_overlays: tuple[dict[str, Any], ...]
    reminder_rule_ids: tuple[str, ...]
    resolution_scope_digest: str
    resource_reuse_domain_digest: str
    mutating: bool
    fingerprint_payload: dict[str, Any]
    rule_pack: "RulePack | None" = None


@dataclass(frozen=True)
class RulePack:
    """One external rule pack pinned by the workspace manifest."""

    name: str
    release: str
    revision: str
    root: Path
    manifest: dict[str, Any]
    modules: dict[str, dict[str, Any]]
    profiles: dict[str, dict[str, Any]]
    rules: dict[str, tuple[str, list[dict[str, Any]]]]


RULE_PACK_DIR = "packs"
# A workspace profile is a core profile id or ``<pack>:<profile id>``.
PROFILE_REFERENCE_RE = re.compile(r"(?:[a-z][a-z0-9-]*:)?[a-z][a-z0-9-]*")
RULE_PACK_MANIFEST = "rule-pack.json"
RULE_PACK_SPEC_RE = re.compile(r"([a-z][a-z0-9-]*)@(\d+\.\d+\.\d+)")
# Payload section markers that pack text must never contain, so a pack cannot
# masquerade as a core resource section of the semantic delivery.
RULE_PACK_FORBIDDEN_MARKER_RE = re.compile(r"IDEV-STD (?:SEMANTIC RESOURCE|ACTIVE RESOURCES)")

RULE_ID_PATTERN = r"(?:SR|GR|JR|FR|PR|LR)\d+(?:\.\d+)?"
HEADING_RE = re.compile(
    rf"^\s*(?P<marks>#{{1,6}})\s+(?P<id>{RULE_ID_PATTERN})(?:\s+(?P<title>.*?))?\s*$"
)
LIST_RE = re.compile(
    rf"^\s*[-*+]\s+\*\*(?P<id>{RULE_ID_PATTERN})(?:[ \t]+(?P<title>[^*]+?))?\*\*\s*:?[ \t]*(?P<body>.*)$"
)
STANDALONE_BOLD_RE = re.compile(
    rf"^\s*\*\*(?P<id>{RULE_ID_PATTERN})(?:[ \t]+(?P<title>[^*]+?))?\*\*\s*:?[ \t]*(?P<body>.*)$"
)
PLAIN_RE = re.compile(rf"^\s*[-*+]\s+(?P<id>{RULE_ID_PATTERN})\s*:?[ \t]+(?P<body>.+)$")
ANY_HEADING_RE = re.compile(r"^\s*(?P<marks>#{1,6})\s+")
FENCE_RE = re.compile(r"^\s*(?P<fence>`{3,}|~{3,})")
SKILL_ROUTE_RE = re.compile(r"\$(inhere-[a-z0-9-]+)")
FRONTMATTER_NAME_RE = re.compile(r"^name:\s*([^\s]+)\s*$", re.MULTILINE)


class StandardsError(ValueError):
    def __init__(
        self, code: str, message: str, resolved_paths: dict[str, str] | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.resolved_paths = resolved_paths or {}


def _sha256(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


# Per-invocation read/hash pipeline: within one top-level resolution scope each
# physical file is read from disk at most once and hashed at most once. The
# scope is explicit and short-lived, so long-lived library consumers (tests,
# validate_project) never observe stale bytes across separate invocations.
_ACTIVE_READ_CACHE: dict[str, tuple[bytes, str | None]] | None = None
_ACTIVE_RULES_CACHE: dict[str, list[dict[str, Any]]] | None = None


@contextlib.contextmanager
def _scoped_read_cache():
    """Open one shared (path -> bytes, sha256) scope; nested scopes reuse it."""
    global _ACTIVE_READ_CACHE, _ACTIVE_RULES_CACHE
    if _ACTIVE_READ_CACHE is not None:
        yield
        return
    _ACTIVE_READ_CACHE = {}
    _ACTIVE_RULES_CACHE = {}
    try:
        yield
    finally:
        _ACTIVE_READ_CACHE = None
        _ACTIVE_RULES_CACHE = None


def _read_bytes(path: Path) -> bytes:
    cache = _ACTIVE_READ_CACHE
    if cache is None:
        return path.read_bytes()
    key = os.fspath(path)
    entry = cache.get(key)
    if entry is None:
        entry = (path.read_bytes(), None)
        cache[key] = entry
    return entry[0]


def _file_sha256(path: Path) -> tuple[bytes, str]:
    cache = _ACTIVE_READ_CACHE
    if cache is None:
        raw = path.read_bytes()
        return raw, _sha256(raw)
    key = os.fspath(path)
    entry = cache.get(key)
    if entry is None or entry[1] is None:
        raw = path.read_bytes() if entry is None else entry[0]
        entry = (raw, _sha256(raw))
        cache[key] = entry
    return entry  # type: ignore[return-value]


def _with_read_cache(func):
    """Run one callable inside a single shared read/hash scope."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        with _scoped_read_cache():
            return func(*args, **kwargs)

    return wrapper


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def canonical_standards_identity(value: str) -> str:
    """Normalize supported human names without changing the machine identity."""
    normalized = value.strip().casefold()
    if normalized in {"idev-std", "inhere-dev-standards"}:
        return "inhere-dev-standards"
    raise StandardsError("CATALOG_INVALID", f"unknown standards identity: {value}")


def _is_absolute_any_platform(value: str) -> bool:
    return PureWindowsPath(value).is_absolute() or PurePosixPath(value).is_absolute()


def _safe_relative(value: str, code: str = "UNSAFE_PATH") -> PurePosixPath:
    normalized = value.replace("\\", "/")
    candidate = PurePosixPath(normalized)
    if not value or _is_absolute_any_platform(value) or ".." in candidate.parts:
        raise StandardsError(code, f"path must be a safe relative path: {value}")
    return candidate


def safe_join(root: Path, value: str, code: str = "UNSAFE_PATH") -> Path:
    relative = _safe_relative(value, code)
    root_resolved = root.resolve(strict=False)
    target = root.joinpath(*relative.parts).resolve(strict=False)
    try:
        target.relative_to(root_resolved)
    except ValueError as exc:
        raise StandardsError(code, f"path escapes allowed root: {value}") from exc
    return target


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path: Path, code: str) -> dict[str, Any]:

    try:
        value = json.loads(
            _read_bytes(path).decode("utf-8-sig"), object_pairs_hook=_strict_object
        )
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise StandardsError(code, f"cannot read valid JSON from {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise StandardsError(code, f"JSON root must be an object: {path}")
    return value


def _validate_consolidated_schema(
    instance: Any, schema_path: Path, instance_name: str
) -> None:
    """Validate a local $defs schema without weakening the shared validator."""

    schema = read_json(schema_path, "RUNTIME_PICKUP_OUTPUT_INVALID")
    definitions = schema.get("$defs")
    if not isinstance(definitions, dict):
        raise StandardsError(
            "RUNTIME_PICKUP_OUTPUT_INVALID", "consolidated schema has no local definitions"
        )

    active: set[str] = set()

    def expand(node: Any) -> Any:
        if isinstance(node, list):
            return [expand(item) for item in node]
        if not isinstance(node, dict):
            return node
        reference = node.get("$ref")
        if reference is not None:
            if set(node) != {"$ref"} or not isinstance(reference, str):
                raise StandardsError(
                    "RUNTIME_PICKUP_OUTPUT_INVALID", "local schema reference is not exact"
                )
            prefix = "#/$defs/"
            if not reference.startswith(prefix):
                raise StandardsError(
                    "RUNTIME_PICKUP_OUTPUT_INVALID", f"unsupported schema reference: {reference}"
                )
            name = reference[len(prefix):]
            if name not in definitions or name in active:
                raise StandardsError(
                    "RUNTIME_PICKUP_OUTPUT_INVALID", f"missing or cyclic schema definition: {name}"
                )
            active.add(name)
            expanded = expand(definitions[name])
            active.remove(name)
            return expanded
        return {key: expand(value) for key, value in node.items() if key != "$defs"}

    expanded_schema = expand(schema)
    schema_validator._validate(instance, expanded_schema, instance_name, schema_path)


def normalize_rule_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    lines = [re.sub(r"[ \t]+$", "", line) for line in text.split("\n")]
    normalized: list[str] = []
    blank = False
    for line in lines:
        if not line.strip():
            if normalized and not blank:
                normalized.append("")
            blank = True
        else:
            normalized.append(line)
            blank = False
    while normalized and not normalized[-1]:
        normalized.pop()
    return "\n".join(normalized).strip()


def _title_from_body(body: str) -> str:
    first = re.sub(r"[`*_]", "", body.strip())
    first = re.split(r"[：:；;。.!！?？]", first, maxsplit=1)[0].strip()
    return first[:80]


def _start(line: str) -> tuple[str, str, str, int | None] | None:
    match = HEADING_RE.match(line)
    if match:
        return match.group("id"), (match.group("title") or "").strip(), "heading", len(match.group("marks"))
    match = LIST_RE.match(line) or STANDALONE_BOLD_RE.match(line) or PLAIN_RE.match(line)
    if match:
        body = match.group("body").strip()
        explicit_title = match.groupdict().get("title") or ""
        style = "standalone_bold" if STANDALONE_BOLD_RE.match(line) else "list"
        return match.group("id"), explicit_title.strip() or _title_from_body(body), style, None
    return None


def _fenced_lines(lines: Sequence[str]) -> list[bool]:
    fenced: list[bool] = []
    active: str | None = None
    for line in lines:
        marker = FENCE_RE.match(line)
        fenced.append(active is not None)
        if marker:
            family = marker.group("fence")[0]
            if active is None:
                active = family
            elif active == family:
                active = None
    return fenced


def extract_rules(text: str) -> list[dict[str, Any]]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    fenced = _fenced_lines(lines)
    starts = [(i, parsed) for i, line in enumerate(lines) if not fenced[i] and (parsed := _start(line))]
    rules: list[dict[str, Any]] = []
    for start_index, (rule_id, title, style, rule_heading_level) in starts:
        container_heading_level: int | None = None
        if style in {"list", "standalone_bold"}:
            for previous in range(start_index - 1, -1, -1):
                if not fenced[previous] and (heading := ANY_HEADING_RE.match(lines[previous])):
                    container_heading_level = len(heading.group("marks"))
                    break
        end_index = len(lines)
        for candidate in range(start_index + 1, len(lines)):
            if fenced[candidate]:
                continue
            if _start(lines[candidate]) is not None:
                end_index = candidate
                break
            heading = ANY_HEADING_RE.match(lines[candidate])
            if heading:
                boundary = rule_heading_level if style == "heading" else container_heading_level
                if boundary is None or len(heading.group("marks")) <= boundary:
                    end_index = candidate
                    break
        if style == "heading":
            content_lines = ([title] if title else []) + lines[start_index + 1:end_index]
        else:
            marker = (LIST_RE.match(lines[start_index]) or
                      STANDALONE_BOLD_RE.match(lines[start_index]) or
                      PLAIN_RE.match(lines[start_index]))
            assert marker is not None
            explicit_title = marker.groupdict().get("title") or ""
            content_lines = (([explicit_title.strip()] if explicit_title.strip() else []) +
                             [marker.group("body").strip(), *lines[start_index + 1:end_index]])
        while content_lines and not content_lines[-1].strip():
            content_lines.pop()
        content = "\n".join(content_lines).strip()
        normalized = normalize_rule_text(content)
        rules.append({
            "rule_id": rule_id,
            "title": title or _title_from_body(normalized),
            "line_start": start_index + 1,
            "content": content,
            "normalized_content": normalized,
            "normalized_hash": _sha256(normalized.encode("utf-8")),
            "candidate_module": candidate_module(rule_id),
            "recommended_resolution": "pending_cross_source_diff",
        })
    return rules


# Only the three-backtick form is a check block: _fenced_lines does not compare
# fence lengths, so a longer fence would end at the first inner fence line.
CHECK_FENCE_RE = re.compile(r"^```json[ \t]+idevstd-check[ \t]*$")
CHECK_CLOSE_RE = re.compile(r"^```[ \t]*$")


def extract_rule_checks(text: str) -> list[dict[str, Any]]:
    """Parse ``idevstd-check`` blocks; the one implementation lint reuses.

    Returns one ``{rule_id, title, checks}`` entry per rule in file order
    (``checks`` may be empty). A block belongs to the nearest preceding rule
    start. Invalid JSON or a block that fails ``rule-check.schema.json`` raises
    ``StandardsError`` with code ``RULE_CHECK_INVALID``; callers pick the code
    they report.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    fenced = _fenced_lines(lines)
    rules = extract_rules(text)
    entries = [{"rule_id": item["rule_id"], "title": item["title"], "checks": []} for item in rules]
    starts = [item["line_start"] - 1 for item in rules]
    index = 0
    while index < len(lines):
        if fenced[index] or not CHECK_FENCE_RE.match(lines[index]):
            index += 1
            continue
        owner = max((i for i, start in enumerate(starts) if start <= index), default=None)
        if owner is None:
            raise StandardsError("RULE_CHECK_INVALID", f"line {index + 1}: check block is not under a rule heading")
        label = f"{entries[owner]['rule_id']} (line {index + 1})"
        close = next((j for j in range(index + 1, len(lines)) if FENCE_RE.match(lines[j])), None)
        if close is None or not CHECK_CLOSE_RE.match(lines[close]):
            raise StandardsError("RULE_CHECK_INVALID", f"{label}: check block is not closed by a plain ``` fence")
        try:
            check = json.loads("\n".join(lines[index + 1:close]))
        except ValueError as exc:
            raise StandardsError("RULE_CHECK_INVALID", f"{label}: invalid JSON: {exc}") from exc
        try:
            validate_instance(check, PLUGIN_ROOT / "schemas" / "rule-check.schema.json", instance_name="rule_check")
        except SchemaValidationError as exc:
            raise StandardsError("RULE_CHECK_INVALID", f"{label}: {exc}") from exc
        entries[owner]["checks"].append(check)
        index = close + 1
    return entries


@dataclass(frozen=True)
class LocalRuleFile:
    """One workspace ``local_rules`` file with its parsed rules and check blocks."""

    relative: str
    path: Path
    rules: list[dict[str, Any]]
    checks: list[dict[str, Any]]


def _load_local_rules(workspace_root: Path, manifest: dict[str, Any]) -> list[LocalRuleFile]:
    files: list[LocalRuleFile] = []
    seen: dict[str, str] = {}
    for relative in manifest.get("local_rules", []):
        path = safe_join(workspace_root, relative, "WORKSPACE_MANIFEST_INVALID")
        if not path.is_file():
            raise StandardsError("WORKSPACE_MANIFEST_INVALID", f"local rules file missing: {relative}")
        text = _read_bytes(path).decode("utf-8-sig")
        rules = extract_rules(text)
        for item in rules:
            rule_id = item["rule_id"]
            if not rule_id.startswith("LR"):
                raise StandardsError(
                    "LOCAL_RULES_INVALID", f"local rules file {relative} may define only LR rules: {rule_id}"
                )
            if rule_id in seen:
                raise StandardsError(
                    "LOCAL_RULES_INVALID", f"local rule {rule_id} is defined twice ({seen[rule_id]}, {relative})"
                )
            seen[rule_id] = relative
        try:
            checks = extract_rule_checks(text)
        except StandardsError as exc:
            raise StandardsError("LOCAL_RULES_INVALID", f"{relative}: {exc}") from exc
        files.append(LocalRuleFile(relative, path, rules, checks))
    return files


def _local_rule_policies(files: Sequence[LocalRuleFile]) -> dict[str, dict[str, Any]]:
    """Synthesize exception policies for LR rules (the catalog never lists them).

    A rule with check blocks accepts ``scope_exclude`` and a ``parameter_override``
    on the keys of its blocks' ``params``, typed by the value they carry; a
    key whose blocks disagree on type is not overridable. A rule without
    check blocks accepts only ``scope_exclude``.
    """
    type_names = ((bool, "boolean"), (int, "integer"), (float, "number"), (str, "string"))
    policies: dict[str, dict[str, Any]] = {}
    for file in files:
        for entry in file.checks:
            if not entry["checks"]:
                policies[entry["rule_id"]] = {"override_types": ["scope_exclude"], "parameters": {}}
                continue
            parameters: dict[str, dict[str, str]] = {}
            conflicted: set[str] = set()
            for check in entry["checks"]:
                for key, value in check["params"].items():
                    name = next((label for kind, label in type_names if type(value) is kind), None)
                    if name is None or key in conflicted:
                        continue
                    if parameters.get(key, {"type": name})["type"] != name:
                        parameters.pop(key)
                        conflicted.add(key)
                        continue
                    parameters[key] = {"type": name}
            policies[entry["rule_id"]] = {
                "override_types": ["scope_exclude", "parameter_override"], "parameters": parameters,
            }
    return policies


def candidate_module(rule_id: str) -> str:
    if rule_id.startswith("GR"):
        return "go"
    match = re.match(r"SR(\d+)", rule_id)
    if not match:
        return "unknown"
    number = int(match.group(1))
    ranges = ((1100, 1200, "documentation"), (1200, 1400, "development"), (1400, 1500, "ai-collaboration"))
    return next((module for low, high, module in ranges if low <= number < high), "unknown")


def _rule_sort_key(rule_id: str) -> tuple[str, int, tuple[int, ...]]:
    match = re.fullmatch(r"([A-Z]+)(\d+)((?:\.\d+)*)", rule_id)
    assert match is not None
    return match.group(1), int(match.group(2)), tuple(int(v) for v in match.group(3).split(".") if v)


def _merge_local_rules(all_rules: dict[str, str], files: list[LocalRuleFile]) -> dict[str, str]:
    """Add local rules to ``all_rules`` (rule id -> origin); a clash with a core or pack rule is invalid."""
    for file in files:
        for item in file.rules:
            if item["rule_id"] in all_rules:
                raise StandardsError("LOCAL_RULES_INVALID", f"local rule {item['rule_id']} collides with a core or pack rule")
        all_rules = {**all_rules, **{item["rule_id"]: f"local:{file.relative}" for item in file.rules}}
    return all_rules


def resolve_standards_root(explicit: str | None = None) -> Path:
    environment = os.environ.get("INHERE_DEV_STANDARDS_ROOT")
    if explicit:
        candidates = [explicit]
    elif environment:
        candidates = [environment]
    else:
        candidates = [str(PLUGIN_ROOT)]
    checked: list[str] = []
    for raw in candidates:
        if not raw:
            continue
        if not _is_absolute_any_platform(raw):
            checked.append(f"{raw} (not absolute)")
            continue
        path = Path(raw).resolve(strict=False)
        checked.append(str(path))
        if (path / ".codex-plugin" / "plugin.json").is_file() and (path / "standards-catalog.json").is_file():
            return path
    raise StandardsError("STANDARDS_ROOT_MISSING", "no valid Plugin root found", {"checked": "; ".join(checked)})


def _workspace_search_start(start: str | Path | None) -> Path:
    path = Path(start or Path.cwd()).resolve(strict=False)
    if path.is_file():
        path = path.parent
    return path


def _managed_entry_files(candidates: Sequence[Path]) -> list[Path]:
    """Collect managed entry files, failing closed when one cannot be read.

    A managed block is the only evidence that a workspace was bound, so an
    entry we cannot inspect must never be mistaken for an absent one: that
    would turn a broken binding into an unbound directory and, once baseline
    delivery exists, into a silent downgrade.
    """
    marker = MANAGED_BLOCK_BEGIN.encode("ascii")
    found: list[Path] = []
    for candidate in candidates:
        for name in ("AGENTS.md", "CLAUDE.md"):
            entry = candidate / name
            try:
                entry_stat = entry.lstat()
            except (FileNotFoundError, NotADirectoryError):
                continue
            except OSError as exc:
                raise StandardsError(
                    "WORKSPACE_BINDING_BROKEN",
                    f"cannot determine whether {entry} carries the IDEV-STD managed block: {exc}",
                    {"managed_entry_candidate": str(entry)},
                ) from exc
            if not stat.S_ISREG(entry_stat.st_mode):
                continue
            try:
                if marker in entry.read_bytes():
                    found.append(entry)
            except OSError as exc:
                raise StandardsError(
                    "WORKSPACE_BINDING_BROKEN",
                    f"IDEV-STD managed entry {entry} is unreadable: {exc}",
                    {"managed_entry_candidate": str(entry)},
                ) from exc
    return found


def locate_workspace_binding(start: str | Path | None) -> dict[str, Any]:
    search_start = _workspace_search_start(start)
    candidates = (search_start, *search_start.parents)
    managed_entries = _managed_entry_files(candidates)
    for candidate in candidates:
        manifest_path = candidate / "standards.json"
        try:
            os.lstat(manifest_path)
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as exc:
            # A manifest we cannot even stat is an unusable binding, not an
            # absent one.
            raise StandardsError(
                "WORKSPACE_BINDING_BROKEN",
                f"cannot inspect {manifest_path}: {exc}",
                {"manifest_path": str(manifest_path)},
            ) from exc
        if not manifest_path.is_file():
            raise StandardsError(
                "WORKSPACE_MANIFEST_INVALID",
                f"standards.json is not a regular file: {manifest_path}",
                {"manifest_path": str(manifest_path)},
            )
        return {
            "binding_status": "BOUND",
            "action": "RESOLVE",
            "workspace_search_start": search_start,
            "workspace_root": candidate,
            "manifest_path": manifest_path,
            "managed_entry_files": managed_entries,
        }
    if managed_entries:
        raise StandardsError(
            "WORKSPACE_BINDING_BROKEN",
            "IDEV-STD managed entry exists but no standards.json was found",
            {
                "workspace_search_start": str(search_start),
                "managed_entry_files": "; ".join(str(item) for item in managed_entries),
            },
        )
    return {
        "binding_status": "UNBOUND",
        # A load in this directory now returns the baseline rule set, so probe
        # must not tell the caller to skip.
        "action": "BASELINE",
        "workspace_search_start": search_start,
        "workspace_root": search_start,
        "manifest_path": None,
        "managed_entry_files": [],
    }


def find_workspace(start: str | Path | None) -> Path:
    binding = locate_workspace_binding(start)
    if binding["binding_status"] != "BOUND":
        search_start = binding["workspace_search_start"]
        raise StandardsError(
            "WORKSPACE_NOT_BOUND",
            f"no standards.json found from {search_start}",
            {"workspace_search_start": str(search_start)},
        )
    return binding["workspace_root"]


def probe_workspace(
    workspace: str | Path | None,
    standards_root: str | None = None,
    require_bound: bool = False,
) -> dict[str, Any]:
    root = resolve_standards_root(standards_root)
    binding = locate_workspace_binding(workspace)
    if binding["binding_status"] == "UNBOUND" and require_bound:
        search_start = binding["workspace_search_start"]
        raise StandardsError(
            "WORKSPACE_NOT_BOUND",
            f"IDEV-STD binding is required but no standards.json was found from {search_start}",
            {"workspace_search_start": str(search_start)},
        )
    manifest_path = binding["manifest_path"]
    if manifest_path is not None:
        # Probe stays light: catalog/profile shape plus the workspace manifest
        # and selected profile expansion. Full rule/route/skill validation
        # belongs to resolve and load.
        catalog = _load_catalog(root)
        profiles = _load_profiles(root, catalog)
        manifest = read_json(manifest_path, "WORKSPACE_MANIFEST_INVALID")
        validate_workspace_manifest(manifest, root)
        selected_profiles = manifest.get("profiles")
        assert isinstance(selected_profiles, list)
        # Pack profiles are reported as configured; probe never loads packs.
        core_profiles = [item for item in selected_profiles if ":" not in item]
        expand_profiles(core_profiles, profiles, catalog["modules"])
    result = {
        "command": "probe",
        "binding_status": binding["binding_status"],
        "action": binding["action"],
        "workspace_search_start": str(binding["workspace_search_start"]),
        "workspace_root": str(binding["workspace_root"]),
        "manifest_path": str(manifest_path) if manifest_path is not None else None,
        "managed_entry_files": [str(item) for item in binding["managed_entry_files"]],
    }
    try:
        validate_instance(
            result,
            root / "schemas" / "workspace-probe-output.schema.json",
            instance_name="workspace_probe_output",
        )
    except SchemaValidationError as exc:
        raise StandardsError("WORKSPACE_PROBE_OUTPUT_INVALID", str(exc)) from exc
    return result


def _load_catalog(root: Path) -> dict[str, Any]:
    catalog = read_json(root / "standards-catalog.json", "CATALOG_INVALID")
    try:
        validate_instance(catalog, root / "schemas" / "catalog.schema.json", instance_name="catalog")
    except SchemaValidationError as exc:
        raise StandardsError("CATALOG_INVALID", str(exc)) from exc
    required = {
        "schema_version", "plugin_version", "standards_version", "modules", "profiles", "skills",
        "skill_binding_policies", "task_aliases", "workflow_routes", "reminder_policies",
    }
    if not required.issubset(catalog) or catalog.get("schema_version") != 1:
        raise StandardsError("CATALOG_INVALID", f"catalog missing required v1 fields: {sorted(required - set(catalog))}")
    if not all(isinstance(catalog.get(key), dict) for key in (
        "modules", "profiles", "skills", "skill_binding_policies", "task_aliases", "workflow_routes"
    )):
        raise StandardsError("CATALOG_INVALID", "catalog maps must be JSON objects")
    if not isinstance(catalog.get("reminder_policies"), list):
        raise StandardsError("CATALOG_INVALID", "reminder_policies must be a JSON array")
    policies = catalog["skill_binding_policies"]
    if set(policies) != set(catalog["skills"]):
        raise StandardsError("CATALOG_INVALID", "skill_binding_policies must exactly cover skills")
    return catalog


def _load_profiles(root: Path, catalog: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for profile_id, relative in catalog["profiles"].items():
        if not isinstance(relative, str):
            raise StandardsError("PROFILE_INVALID", f"profile path is not a string: {profile_id}")
        profile = read_json(safe_join(root, relative, "PROFILE_INVALID"), "PROFILE_INVALID")
        try:
            validate_instance(profile, root / "schemas" / "profile.schema.json", instance_name=f"profile[{profile_id}]")
        except SchemaValidationError as exc:
            raise StandardsError("PROFILE_INVALID", str(exc)) from exc
        allowed = {"$schema", "id", "description", "extends", "modules"}
        if (set(profile) - allowed or profile.get("id") != profile_id or
                not isinstance(profile.get("description"), str) or
                not isinstance(profile.get("extends", []), list) or
                not isinstance(profile.get("modules", []), list) or
                len(set(profile.get("extends", []))) != len(profile.get("extends", [])) or
                len(set(profile.get("modules", []))) != len(profile.get("modules", []))):
            raise StandardsError("PROFILE_INVALID", f"invalid profile contract: {profile_id}")
        result[profile_id] = profile
    return result


def expand_profiles(selected: Sequence[str], profiles: dict[str, dict[str, Any]], modules: dict[str, Any]) -> list[str]:
    output: list[str] = []
    visited: set[str] = set()
    active: list[str] = []

    def visit(profile_id: str) -> None:
        if profile_id in active:
            raise StandardsError("PROFILE_CYCLE", " -> ".join([*active, profile_id]))
        if profile_id in visited:
            return
        profile = profiles.get(profile_id)
        if profile is None:
            raise StandardsError("PROFILE_INVALID", f"unknown profile: {profile_id}")
        active.append(profile_id)
        for parent in profile.get("extends", []):
            if not isinstance(parent, str):
                raise StandardsError("PROFILE_INVALID", f"non-string parent in {profile_id}")
            visit(parent)
        for module_id in profile.get("modules", []):
            if module_id not in modules:
                raise StandardsError("PROFILE_INVALID", f"unknown module {module_id} in {profile_id}")
            if module_id not in output:
                output.append(module_id)
        active.pop()
        visited.add(profile_id)

    for item in selected:
        visit(item)
    return output


def parse_task_classes(
    catalog: dict[str, Any], values: Sequence[str] | None
) -> tuple[list[str], set[str]]:
    """Normalize ``--task`` values to canonical classes.

    Any unknown token fails closed with ``TASK_CLASS_UNSAFE_UNKNOWN`` and the
    allowed names, even next to known ones: dropping it silently would load
    fewer rules than the caller asked for. Common synonyms are Catalog aliases.
    """
    raw_items = [part.strip().casefold() for value in (values or ["unknown"]) for part in re.split(r"[,+]", value) if part.strip()]
    matched_aliases: set[str] = set()
    classes: list[str] = []
    unknown: list[str] = []
    for item in raw_items:
        alias = catalog["task_aliases"].get(item)
        canonical = alias["canonical_task"] if alias is not None else item
        if canonical not in TASK_CLASSES:
            if item not in unknown:
                unknown.append(item)
            continue
        if alias is not None:
            matched_aliases.add(item)
        if canonical not in classes:
            classes.append(canonical)
    if unknown:
        aliases = sorted(str(key) for key in catalog.get("task_aliases", {}))
        raise StandardsError(
            "TASK_CLASS_UNSAFE_UNKNOWN",
            f"unknown task class: {', '.join(unknown)}; --task accepts class IDs "
            f"({', '.join(TASK_CLASS_ORDER)}) or aliases ({', '.join(aliases)}); "
            "use explain for discussion or questions; keep the natural-language request in the prompt",
        )
    return classes or ["unknown"], matched_aliases


def _preflight_task_argument_shape(values: Sequence[str] | None) -> None:
    """Reject natural-language task values before collection runtime dispatch."""
    for value in values or []:
        for item in re.split(r"[,+]", value):
            token = item.strip().casefold()
            if not token:
                continue
            if token in INTERNAL_TASK_CLASSES:
                raise StandardsError(
                    "TASK_CLASS_UNSAFE_UNKNOWN",
                    f"{token} is selected internally for unbound baseline delivery "
                    "and cannot be requested with --task",
                )
            if TASK_TOKEN_RE.fullmatch(token) is None:
                raise StandardsError(
                    "TASK_CLASS_UNSAFE_UNKNOWN",
                    "--task accepts only a finite task class ID/alias "
                    "(for example diagnose, bugfix, or implement); "
                    "keep the natural-language request in the prompt",
                )


def validate_workspace_manifest(manifest: dict[str, Any], root: Path = PLUGIN_ROOT) -> None:
    try:
        validate_instance(
            manifest,
            root / "schemas" / "workspace-manifest.schema.json",
            instance_name="workspace_manifest",
        )
        for index, exception in enumerate(manifest.get("exceptions", [])):
            validate_instance(
                exception,
                root / "schemas" / "exception.schema.json",
                instance_name=f"workspace_manifest.exceptions[{index}]",
            )
    except SchemaValidationError as exc:
        raise StandardsError("WORKSPACE_MANIFEST_INVALID", str(exc)) from exc
    allowed = {
        "$schema", "profiles", "local_context", "exceptions", "standards_release", "standards_revision", "rule_pack",
        "path_placeholders", "local_rules",
    }
    if set(manifest) - allowed or manifest.get("$schema") != "inhere-dev-standards://workspace-manifest/v1":
        raise StandardsError("WORKSPACE_MANIFEST_INVALID", "manifest has an incompatible schema or unknown fields")
    for field in ("profiles", "local_context", "exceptions"):
        if not isinstance(manifest.get(field), list):
            raise StandardsError("WORKSPACE_MANIFEST_INVALID", f"{field} must be an array")
    profiles = manifest["profiles"]
    local_context = manifest["local_context"]
    if (not profiles or not all(isinstance(item, str) and PROFILE_REFERENCE_RE.fullmatch(item) for item in profiles)
            or len(profiles) != len(set(profiles))):
        raise StandardsError("WORKSPACE_MANIFEST_INVALID", "profiles must be unique valid IDs")
    pack_name = (manifest.get("rule_pack") or {}).get("name")
    for item in profiles:
        if ":" in item and item.split(":", 1)[0] != pack_name:
            raise StandardsError(
                "PROFILE_INVALID", f"profile {item} names a rule pack the workspace does not pin"
            )
    if not all(isinstance(item, str) and item for item in local_context) or len(local_context) != len(set(local_context)):
        raise StandardsError("WORKSPACE_MANIFEST_INVALID", "local_context must contain unique non-empty paths")
    local_rules = manifest.get("local_rules")
    if local_rules is not None and (
        not isinstance(local_rules, list)
        or not all(isinstance(item, str) and item for item in local_rules)
        or len(local_rules) != len(set(local_rules))
    ):
        raise StandardsError("WORKSPACE_MANIFEST_INVALID", "local_rules must contain unique non-empty paths")
    revision = manifest.get("standards_revision")
    if revision is not None and (not isinstance(revision, str) or not revision):
        raise StandardsError("WORKSPACE_MANIFEST_INVALID", "standards_revision must be a non-empty string")
    release = manifest.get("standards_release")
    if release is not None and (
        not isinstance(release, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", release)
    ):
        raise StandardsError("WORKSPACE_MANIFEST_INVALID", "standards_release must be a semantic version")
    placeholders = manifest.get("path_placeholders")
    if placeholders is not None:
        if not isinstance(placeholders, dict):
            raise StandardsError("WORKSPACE_MANIFEST_INVALID", "path_placeholders must be an object")
        for key, value in placeholders.items():
            if not re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
                raise StandardsError("WORKSPACE_MANIFEST_INVALID", f"path_placeholders key {key!r} is invalid")
            if (not isinstance(value, str) or not value or ":" in value or "\\" in value
                    or value.startswith("/")):
                raise StandardsError(
                    "WORKSPACE_MANIFEST_INVALID",
                    f"path_placeholders[{key}] must be a non-empty relative path without ':'",
                )


_LAST_GIT_IDENTITY_ERROR: str | None = None


def _git_identity_detail() -> str:
    """Human-readable suffix describing why Git identity became unavailable."""
    return f" ({_LAST_GIT_IDENTITY_ERROR})" if _LAST_GIT_IDENTITY_ERROR else ""


def _git_identity(root: Path) -> tuple[str, bool, str]:
    """Resolve (revision, dirty, identity_source) for the standards root.

    Dirty state is delegated to ``git status --porcelain`` scoped to the
    Plugin root, so .gitignore semantics apply; ``__pycache__``/``*.pyc``
    byproducts stay excluded even in checkouts without ignore rules.
    """
    global _LAST_GIT_IDENTITY_ERROR
    _LAST_GIT_IDENTITY_ERROR = None
    try:
        def git_text(*args: str) -> str:
            return subprocess.run(
                ["git", "-C", str(root), *args], capture_output=True, text=True,
                timeout=10, check=True, encoding="utf-8", errors="strict",
            ).stdout.strip()

        revision = git_text("rev-parse", "HEAD")
        if not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", revision):
            raise subprocess.SubprocessError("Git returned an invalid revision")
        # Pathspecs below are cwd-relative and git runs with -C <root>, so "."
        # always scopes to the Plugin root regardless of its repository prefix.
        if not git_text("ls-tree", "--name-only", "HEAD", "--", "."):
            raise subprocess.SubprocessError("Plugin root has no tracked files at HEAD")
        status = git_text(
            "status", "--porcelain", "--untracked-files=all", "--", ".",
            ":(exclude,glob)**/__pycache__/**", ":(exclude,glob)**/*.pyc",
        )
        return revision.lower(), bool(status), "git"
    except (OSError, UnicodeError, ValueError, subprocess.SubprocessError) as exc:
        _LAST_GIT_IDENTITY_ERROR = f"{type(exc).__name__}: {exc}"
        return "unavailable", False, "unavailable"


def _git_root_role(root: Path, identity_source: str) -> str:
    if identity_source != "git":
        return "unavailable"
    try:
        completed = subprocess.run(
            ["git", "-C", str(root), "symbolic-ref", "-q", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            encoding="utf-8",
            errors="strict",
        )
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return "unavailable"
    if completed.returncode == 0 and completed.stdout.strip():
        return "source-checkout"
    if completed.returncode == 1 and not completed.stdout.strip():
        return "runtime-release" if _is_self_contained_git_checkout(root) else "unavailable"
    return "unavailable"


def _is_self_contained_git_checkout(root: Path) -> bool:
    """Require all Git administration and object storage to live in the checkout."""
    try:
        # One combined rev-parse call; outputs arrive in argument order.
        lines = subprocess.run(
            [
                "git", "-C", str(root), "rev-parse", "--show-toplevel",
                "--git-dir", "--git-common-dir",
                "--git-path", "objects", "--git-path", "objects/info/alternates",
            ],
            capture_output=True, text=True, timeout=10, check=True,
            encoding="utf-8", errors="strict",
        ).stdout.splitlines()
        if len(lines) != 5:
            return False
        toplevel, git_dir_value, common_dir_value, objects_value, alternates_value = (
            item.strip() for item in lines
        )
        repository_root = Path(toplevel).resolve(strict=True)
        marker = repository_root / ".git"
        if not marker.is_dir() or marker.is_symlink():
            return False

        def admin_path(value: str) -> Path:
            candidate = Path(value)
            if not candidate.is_absolute():
                candidate = root / candidate
            return candidate.resolve(strict=True)

        marker_resolved = marker.resolve(strict=True)
        if admin_path(git_dir_value) != marker_resolved:
            return False
        if admin_path(common_dir_value) != marker_resolved:
            return False
        if admin_path(objects_value) != (marker / "objects").resolve(strict=True):
            return False

        alternates = Path(alternates_value)
        if not alternates.is_absolute():
            alternates = root / alternates
        if alternates.is_file() and alternates.read_bytes().strip():
            return False
        return True
    except (OSError, UnicodeError, ValueError, subprocess.SubprocessError):
        return False


def _require_runtime_release(
    root: Path,
    revision_source: str,
    root_role: str,
    dirty: bool,
) -> None:
    if revision_source == "unavailable":
        raise StandardsError(
            "REVISION_UNAVAILABLE",
            "consumer mode requires complete Git revision provenance" + _git_identity_detail(),
            {"standards_root": str(root)},
        )
    if root_role != "runtime-release":
        raise StandardsError(
            "STANDARDS_RELEASE_REQUIRED",
            "consumer mode requires a detached, self-contained runtime release checkout",
            {"standards_root": str(root), "standards_root_role": root_role},
        )
    if dirty:
        raise StandardsError(
            "STANDARDS_DIRTY",
            "runtime release checkout is dirty",
            {"standards_root": str(root)},
        )


def _require_consumer_resolver_origin(standards_root: str | None) -> Path:
    """Consumer CLI calls must execute the Resolver shipped by the selected release."""
    root = resolve_standards_root(standards_root)
    executing_root = PLUGIN_ROOT.resolve(strict=True)
    if root.resolve(strict=True) != executing_root:
        raise StandardsError(
            "STANDARDS_RELEASE_REQUIRED",
            "consumer mode must execute the Resolver from the selected runtime release",
            {
                "standards_root": str(root),
                "resolver_plugin_root": str(executing_root),
            },
        )
    return root


def _fingerprint_file_hashes(
    root: Path,
    workspace_root: Path,
    plugin_files: Iterable[Path],
    workspace_files: Iterable[Path],
    pack: "RulePack | None" = None,
    pack_files: Iterable[Path] = (),
) -> dict[str, str]:
    """Hash files under stable logical names, never physical host paths."""
    files: dict[str, str] = {}
    if pack is not None:
        for path in pack_files:
            relative = path.resolve(strict=False).relative_to(pack.root.resolve(strict=False))
            files[f"pack/{pack.name}/" + relative.as_posix()] = _file_sha256(path)[1]
    for path in plugin_files:
        relative = path.resolve(strict=False).relative_to(root.resolve(strict=False))
        files["plugin/" + relative.as_posix()] = _file_sha256(path)[1]
    for path in workspace_files:
        relative = path.resolve(strict=False).relative_to(workspace_root.resolve(strict=False))
        files["workspace/" + relative.as_posix()] = _file_sha256(path)[1]
    return dict(sorted(files.items()))


def _canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _enforce_semantic_receipt_budget(
    receipt: dict[str, Any],
    max_bytes: int = MAX_SEMANTIC_RECEIPT_BYTES,
) -> int:
    """Enforce the semantic receipt's internal, non-configurable byte budget."""
    if type(max_bytes) is not int or max_bytes < 1:
        raise StandardsError(
            "CONTEXT_DELIVERY_INVALID",
            "semantic delivery receipt budget must be a positive integer",
        )
    receipt_bytes = len(_canonical_json_bytes(receipt))
    if receipt_bytes > max_bytes:
        raise StandardsError(
            "CONTEXT_DELIVERY_INVALID",
            f"semantic delivery receipt exceeds {max_bytes} UTF-8 bytes",
        )
    return receipt_bytes


def _digest_payload(value: Any) -> str:
    return _sha256(_canonical_json_bytes(value))


IDENTITY_PREFIX = "s2:"
IDENTITY_BITS = 128
IDENTITY_RE = re.compile(r"^s2:[A-Za-z0-9_-]{22}$")


def _identity(value: Any) -> str:
    """Tier 2 identity: a sha256 truncated to 128 bits, base64url encoded.

    These values are only ever compared for equality against a freshly
    computed one, never used to verify stored content, so the shorter form
    costs no integrity while removing most of the bytes an agent has to read.
    Content verification (payload_sha256, per-resource digests, the trusted
    attestation chain) keeps the full sha256.
    """
    digest = hashlib.sha256(_canonical_json_bytes(value)).digest()[: IDENTITY_BITS // 8]
    return IDENTITY_PREFIX + base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _canonical_task_classes(classes: Sequence[str]) -> list[str]:
    selected = set(classes)
    return [item for item in TASK_CLASS_ORDER if item in selected]


def _canonical_windows_path_text(value: str) -> str:
    """Canonicalize scope paths without merging distinct Windows identities.

    Accept only ordinary drive paths and UNC spelling (including their extended
    aliases), reject device namespaces, preserve component case, uppercase the
    drive letter, and strip trailing separators only below the filesystem root.
    """
    text = value.replace("/", "\\")
    folded = text.casefold()
    if folded.startswith("\\\\?\\unc\\"):
        text = "\\\\" + text[8:]
    elif folded.startswith("\\\\?\\"):
        candidate = text[4:]
        if not re.match(r"^[A-Za-z]:\\", candidate):
            raise StandardsError("SESSION_VERIFICATION_INVALID", f"unsupported Windows device path: {value}")
        text = candidate
    elif folded.startswith(("\\\\.\\", "\\??\\", "\\\\?\\globalroot\\")):
        raise StandardsError("SESSION_VERIFICATION_INVALID", f"unsupported Windows device path: {value}")
    normalized = ntpath.normpath(text)
    path = PureWindowsPath(normalized)
    drive = path.drive
    if re.fullmatch(r"[A-Za-z]:", drive):
        normalized = drive[0].upper() + normalized[1:]
    anchor = str(path.anchor)
    if re.fullmatch(r"[A-Za-z]:\\", anchor):
        anchor = anchor[0].upper() + anchor[1:]
    while normalized.endswith("\\") and normalized != anchor:
        normalized = normalized[:-1]
    return normalized


def _canonical_existing_session_path(path: Path) -> str:
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise StandardsError(
            "SESSION_VERIFICATION_INVALID", f"session scope path cannot be resolved: {path}"
        ) from exc
    raw = str(resolved)
    if os.name == "nt":
        return _canonical_windows_path_text(raw)
    return str(PurePosixPath(raw))


def _required_resource(kind: str, path: str, physical_path: Path) -> dict[str, str]:
    try:
        _, digest = _file_sha256(physical_path)
    except OSError as exc:
        code = {
            "rule": "REQUIRED_RULE_FILE_MISSING",
            "local_context": "WORKSPACE_MANIFEST_INVALID",
            "local_rule": "WORKSPACE_MANIFEST_INVALID",
            "skill": "REQUIRED_SKILL_MISSING",
            "template": "REQUIRED_SKILL_MISSING",
            "pack_rule": "RULE_PACK_INVALID",
        }.get(kind, "REQUIRED_SKILL_MISSING")
        raise StandardsError(
            code,
            f"required resource cannot be read: {path}",
        ) from exc
    return {"kind": kind, "path": path, "sha256": digest}


def _effective_rule_overlays(effective: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    overlays: list[dict[str, Any]] = []
    for item in effective:
        if item["excluded_scopes"] or item["parameters"] or item["applied_exception_ids"]:
            overlays.append({
                "rule_id": item["rule_id"],
                "excluded_scopes": list(item["excluded_scopes"]),
                "parameters": dict(item["parameters"]),
                "applied_exception_ids": list(item["applied_exception_ids"]),
            })
    return overlays


def _selected_workflow_routes(
    catalog: dict[str, Any], classes: Sequence[str], matched_aliases: set[str]
) -> list[str]:
    class_set = set(classes)
    selected: list[str] = []
    for route_id, metadata in catalog["workflow_routes"].items():
        for selector in metadata["selectors"]:
            if (
                "task_classes_any" in selector
                and not class_set.intersection(selector["task_classes_any"])
            ):
                continue
            if (
                "explicit_aliases_any" in selector
                and not matched_aliases.intersection(selector["explicit_aliases_any"])
            ):
                continue
            selected.append(route_id)
            break
    return selected


def _required_skills_for_routes(
    catalog: dict[str, Any], workflow_routes: Sequence[str]
) -> list[str]:
    required: list[str] = []
    for route_id in workflow_routes:
        route = catalog["workflow_routes"][route_id]
        skill = route["skill"]
        if route["required"] and skill not in required:
            required.append(skill)
        for dependency in route.get("dependencies", []):
            if dependency not in required:
                required.append(dependency)
    return required


def _select_reminder_rule_ids(
    catalog: dict[str, Any],
    classes: Sequence[str],
    workflow_routes: Sequence[str],
    mutating: bool,
    effective: Sequence[dict[str, Any]],
) -> list[str]:
    class_set = set(classes)
    route_set = set(workflow_routes)
    candidates: list[str] = []
    for policy in catalog.get("reminder_policies", []):
        when = policy["when"]
        if "task_classes_any" in when and not class_set.intersection(when["task_classes_any"]):
            continue
        if "workflow_routes_any" in when and not route_set.intersection(when["workflow_routes_any"]):
            continue
        if "mutating" in when and when["mutating"] is not mutating:
            continue
        for rule_id in policy["rule_ids"]:
            if rule_id not in candidates:
                candidates.append(rule_id)
    active = {item["rule_id"] for item in effective if item["status"] == "active"}
    return [rule_id for rule_id in candidates if rule_id in active][:8]


def _module_rules(root: Path, module_id: str, metadata: dict[str, Any]) -> tuple[Path, list[dict[str, Any]]]:
    relative = metadata.get("path")
    if not isinstance(relative, str):
        raise StandardsError("CATALOG_INVALID", f"module path missing: {module_id}")
    path = safe_join(root, relative, "CATALOG_INVALID")
    if path.parent != (root / "references").resolve(strict=False) or not path.is_file():
        raise StandardsError("REQUIRED_RULE_FILE_MISSING", f"required rule file missing: {relative}", {"standards_root": str(root)})
    rules_cache = _ACTIVE_RULES_CACHE
    cache_key = os.fspath(path)
    if rules_cache is not None and cache_key in rules_cache:
        return path, rules_cache[cache_key]
    rules = extract_rules(_read_bytes(path).decode("utf-8-sig"))
    # LR is reserved for workspace local rules; core and pack files (both come
    # through here) must never define one.
    local_ids = [item["rule_id"] for item in rules if item["rule_id"].startswith("LR")]
    if local_ids:
        raise StandardsError(
            "LOCAL_RULES_INVALID",
            f"LR rule IDs are reserved for workspace local rules: {', '.join(local_ids)} in {relative}",
        )
    namespace = metadata.get("rule_namespace")
    if any(not item["rule_id"].startswith(str(namespace)) for item in rules):
        raise StandardsError("CATALOG_INVALID", f"rule namespace mismatch in module {module_id}")
    if rules_cache is not None:
        rules_cache[cache_key] = rules
    return path, rules


def _release_triple(value: str) -> tuple[int, int, int]:
    """Numeric major.minor.patch of a release (a pre-release or build suffix is ignored)."""
    major, minor, patch = re.match(r"(\d+)\.(\d+)\.(\d+)", value).groups()  # type: ignore[union-attr]
    return int(major), int(minor), int(patch)


def _read_rule_pack_dir(
    root: Path,
    *,
    core: dict[str, Any],
    expect_name: str | None = None,
    expect_version: str | None = None,
) -> RulePack:
    """Read and structurally validate a rule pack directory (no Git, no env).

    ``core`` is the result of ``validate_catalog`` for the runtime that will
    deliver the pack. Every violation is ``RULE_PACK_INVALID``, except a
    ``core_min`` above the core release (``RULE_PACK_CORE_TOO_OLD``).
    """
    def invalid(message: str) -> StandardsError:
        return StandardsError("RULE_PACK_INVALID", message, {"rule_pack_root": str(root)})

    manifest = read_json(root / RULE_PACK_MANIFEST, "RULE_PACK_INVALID")
    try:
        validate_instance(manifest, PLUGIN_ROOT / "schemas" / "rule-pack.schema.json", instance_name="rule_pack")
    except SchemaValidationError as exc:
        raise invalid(str(exc)) from exc
    name, version = manifest["name"], manifest["version"]
    if expect_name is not None and name != expect_name:
        raise invalid(f"rule pack name {name} does not match the pin {expect_name}")
    if expect_version is not None and version != expect_version:
        raise invalid(f"rule pack version {version} does not match the pin {expect_version}")
    core_min = manifest.get("core_min")
    if core_min is not None:
        core_release = core["catalog"]["plugin_version"]
        if _release_triple(core_release) < _release_triple(core_min):
            raise StandardsError(
                "RULE_PACK_CORE_TOO_OLD",
                f"rule pack {name}@{version} needs core {core_min} or newer, this runtime is {core_release}",
                {"rule_pack_root": str(root)},
            )
    core_modules = core["catalog"]["modules"]
    core_profiles = core["profiles"]
    modules: dict[str, dict[str, Any]] = manifest["modules"]
    clashing = sorted(set(modules) & set(core_modules))
    if clashing:
        raise invalid(f"rule pack modules collide with core modules: {', '.join(clashing)}")
    profiles: dict[str, dict[str, Any]] = {}
    for profile_id, relative in manifest["profiles"].items():
        profile = read_json(safe_join(root, relative, "RULE_PACK_INVALID"), "RULE_PACK_INVALID")
        try:
            validate_instance(profile, PLUGIN_ROOT / "schemas" / "profile.schema.json", instance_name=f"profile[{profile_id}]")
        except SchemaValidationError as exc:
            raise invalid(str(exc)) from exc
        if profile.get("id") != profile_id:
            raise invalid(f"rule pack profile id mismatch: {profile_id}")
        foreign = [item for item in profile.get("extends", []) if item not in core_profiles]
        if foreign:
            raise invalid(f"rule pack profile {profile_id} may extend only core profiles: {', '.join(foreign)}")
        outside = [item for item in profile.get("modules", []) if item not in modules]
        if outside:
            raise invalid(f"rule pack profile {profile_id} may list only pack modules: {', '.join(outside)}")
        profiles[profile_id] = profile
    rules: dict[str, tuple[str, list[dict[str, Any]]]] = {}
    seen: dict[str, str] = {}
    for module_id, metadata in modules.items():
        try:
            path, module_rules = _module_rules(root, module_id, metadata)
        except StandardsError as exc:
            if exc.code in {"CATALOG_INVALID", "REQUIRED_RULE_FILE_MISSING"}:
                raise invalid(f"rule pack module {module_id}: {exc}") from exc
            raise
        if not module_rules:
            raise invalid(f"rule pack module {module_id} defines no rule IDs")
        for item in module_rules:
            rule_id = item["rule_id"]
            if rule_id in seen:
                raise invalid(f"rule {rule_id} is defined twice in the rule pack ({seen[rule_id]}, {module_id})")
            seen[rule_id] = module_id
        rules[module_id] = (path.relative_to(root).as_posix(), module_rules)
    # Only the manifest and the files it declares are loaded; other files in
    # the pack repository (maintainer docs, notes) never reach a payload.
    declared = {root / RULE_PACK_MANIFEST}
    declared.update(safe_join(root, item["path"], "RULE_PACK_INVALID") for item in modules.values())
    declared.update(safe_join(root, rel, "RULE_PACK_INVALID") for rel in manifest["profiles"].values())
    for path in sorted(declared):
        text = _read_bytes(path).decode("utf-8-sig", errors="replace")
        if SKILL_ROUTE_RE.search(text):
            raise invalid(f"rule pack file {path.relative_to(root).as_posix()} mentions a Workflow Skill route")
        if RULE_PACK_FORBIDDEN_MARKER_RE.search(text):
            raise invalid(f"rule pack file {path.relative_to(root).as_posix()} contains a payload section marker")
    return RulePack(name, version, "", root, manifest, modules, profiles, rules)


def _rule_pack_dir(name: str, release: str, *, exact_root: bool = False) -> Path:
    """``<releases root>/packs/<name>/<release>``; RULE_PACK_MISSING when it cannot be located."""
    releases_root = os.environ.get(runtime_locator.RELEASES_ROOT_ENV)
    if not releases_root and not exact_root:
        try:
            fallback = runtime_locator.default_releases_root()
        except runtime_locator.LocatorError as exc:
            raise StandardsError("RULE_PACK_MISSING", f"rule pack {name}@{release}: {exc}") from exc
        releases_root = fallback[0] if fallback else None
    if not releases_root or not Path(releases_root).is_absolute():
        raise StandardsError(
            "RULE_PACK_MISSING",
            f"rule pack {name}@{release} needs an absolute {runtime_locator.RELEASES_ROOT_ENV}",
        )
    root = Path(releases_root) / RULE_PACK_DIR / name / release
    if not root.is_dir():
        raise StandardsError(
            "RULE_PACK_MISSING",
            f"rule pack not found: {root} (next: idevstd sync)",
            {"rule_pack_root": str(root), "next": "idevstd sync"},
        )
    return root


def _load_rule_pack(
    manifest: dict[str, Any], *, core: dict[str, Any], consumer_mode: bool, mutating: bool,
    exact_root: bool = False,
) -> tuple[RulePack | None, list[str]]:
    """Locate, read and identity-check the workspace's pinned rule pack.

    Returns the pack (or None when the manifest pins none) and warnings. The
    pack lives at ``<releases root>/packs/<name>/<release>`` and must meet the
    same Git identity bar as the runtime release. The releases root is
    ``IDEV_STD_RELEASES_ROOT``; without it (and without an exact root) the
    global config and ``~/.idevstd/releases`` apply, as for the Go binary.
    """
    pin = manifest.get("rule_pack")
    if pin is None:
        return None, []
    name, release, revision = pin["name"], pin["release"], pin["revision"]
    root = _rule_pack_dir(name, release, exact_root=exact_root)
    pack = _read_rule_pack_dir(root, core=core, expect_name=name, expect_version=release)

    def mismatch(message: str) -> StandardsError:
        return StandardsError("RULE_PACK_IDENTITY_MISMATCH", message, {"rule_pack_root": str(root)})

    global _LAST_GIT_IDENTITY_ERROR
    saved_error = _LAST_GIT_IDENTITY_ERROR
    try:
        try:
            toplevel = subprocess.run(
                ["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                timeout=10, check=True, encoding="utf-8", errors="strict",
            ).stdout.strip()
        except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
            raise mismatch(f"rule pack is not a Git checkout: {exc}") from exc
        if Path(toplevel).resolve() != root.resolve():
            raise mismatch(f"rule pack must be its own repository root, found {toplevel}")
        actual, dirty, source = _git_identity(root)
        if source != "git" or actual != revision:
            raise mismatch(f"rule pack {name}@{release} is at {actual}, the workspace pins {revision}")
        warnings: list[str] = []
        if dirty:
            if consumer_mode or mutating:
                raise mismatch(f"rule pack {name}@{release} has uncommitted changes")
            warnings.append(f"rule pack {name}@{release} checkout is dirty")
        if consumer_mode and _git_root_role(root, source) != "runtime-release":
            raise mismatch(f"rule pack {name}@{release} is not a detached self-contained checkout")
    finally:
        _LAST_GIT_IDENTITY_ERROR = saved_error
    return RulePack(name, release, revision, root, pack.manifest, pack.modules, pack.profiles, pack.rules), warnings


def _installed_rule_pack(
    spec: str, *, core: dict[str, Any], consumer_mode: bool, exact_root: bool = False,
) -> tuple[dict[str, str], RulePack]:
    """Resolve ``<name>@<release>`` to its installed pack and the ``rule_pack`` pin for it.

    The revision is the installed directory's HEAD. The pack then goes through
    ``_load_rule_pack`` with that pin, so it meets the same content and Git
    identity bar (own repository, clean, detached when consumer mode) as when
    a workspace later loads it.
    """
    match = RULE_PACK_SPEC_RE.fullmatch(spec)
    if match is None:
        raise StandardsError("RULE_PACK_INVALID", f"--rule-pack must be <name>@<release>, got {spec!r}")
    name, release = match.groups()
    root = _rule_pack_dir(name, release, exact_root=exact_root)
    revision, _, source = _git_identity(root)
    if source != "git":
        raise StandardsError(
            "RULE_PACK_IDENTITY_MISMATCH",
            f"rule pack {name}@{release} has no Git revision" + _git_identity_detail(),
            {"rule_pack_root": str(root)},
        )
    pin = {"name": name, "release": release, "revision": revision}
    pack, _ = _load_rule_pack(
        {"rule_pack": pin}, core=core, consumer_mode=consumer_mode, mutating=True, exact_root=exact_root,
    )
    assert pack is not None
    return pin, pack


def pack_diff(from_dir: str, to_dir: str, standards_root: str | None = None) -> dict[str, Any]:
    """Compare two rule pack directories by rule ID and profile definition.

    Read-only: it reads only the manifest and the files the manifest declares,
    through the same validation a load applies, and needs no Git identity.
    """
    core = validate_catalog(resolve_standards_root(standards_root))
    packs = [
        _read_rule_pack_dir(Path(directory).resolve(strict=False), core=core)
        for directory in (from_dir, to_dir)
    ]
    old, new = packs

    if old.name != new.name:
        raise StandardsError(
            "RULE_PACK_INVALID", f"cannot compare different rule packs: {old.name} and {new.name}",
        )

    def by_rule(pack: RulePack) -> dict[str, str]:
        return {
            item["rule_id"]: item["normalized_hash"]
            for _, module_rules in pack.rules.values() for item in module_rules
        }

    before, after = by_rule(old), by_rule(new)
    profile_ids = sorted(set(old.profiles) | set(new.profiles))
    return {
        "command": "pack-diff",
        "pack": new.name,
        "from_version": old.release,
        "to_version": new.release,
        "added": sorted(set(after) - set(before), key=_rule_sort_key),
        "removed": sorted(set(before) - set(after), key=_rule_sort_key),
        "changed": sorted((rid for rid in set(before) & set(after) if before[rid] != after[rid]), key=_rule_sort_key),
        "profiles_changed": [pid for pid in profile_ids if old.profiles.get(pid) != new.profiles.get(pid)],
    }


def _merge_rule_pack(core_rules: dict[str, str], pack: RulePack) -> dict[str, str]:
    """Map every pack rule to ``pack:<name>/<module>``; IDs must not repeat core.

    Scoped legacy aliases may coincide with a pack rule ID exactly as they may
    with a current core rule, so only current core IDs are compared.
    """
    merged: dict[str, str] = {}
    for module_id, (_, rules) in pack.rules.items():
        for item in rules:
            rule_id = item["rule_id"]
            if rule_id in core_rules:
                raise StandardsError(
                    "RULE_PACK_INVALID",
                    f"rule pack {pack.name} redefines core rule {rule_id}",
                    {"rule_pack_root": str(pack.root)},
                )
            merged[rule_id] = f"pack:{pack.name}/{module_id}"
    return merged


def _expand_with_pack(
    selected: Sequence[str],
    profiles: dict[str, dict[str, Any]],
    modules: dict[str, Any],
    pack: RulePack | None,
) -> tuple[list[str], list[str]]:
    """Expand workspace profiles into (core modules, pack modules), order kept.

    A ``<pack>:<id>`` profile contributes its core ``extends`` to the core
    list and its own modules to the pack list.
    """
    core_selected: list[str] = []
    pack_modules: list[str] = []
    for item in selected:
        if ":" not in item:
            core_selected.append(item)
            continue
        if pack is None:
            raise StandardsError("PROFILE_INVALID", f"profile {item} needs a pinned rule pack")
        profile = pack.profiles.get(item.split(":", 1)[1])
        if profile is None:
            raise StandardsError("RULE_PACK_INVALID", f"unknown rule pack profile: {item}")
        core_selected.extend(parent for parent in profile.get("extends", []) if parent not in core_selected)
        pack_modules.extend(module_id for module_id in profile.get("modules", []) if module_id not in pack_modules)
    return expand_profiles(core_selected, profiles, modules), pack_modules


def _validate_exception_path(value: str) -> None:
    _safe_relative(value, "EXCEPTION_NOT_APPLICABLE")


def apply_exceptions(
    manifest: dict[str, Any], all_rules: dict[str, str], policies: dict[str, Any], mutating: bool,
    *, skip_expired: bool = False,
) -> tuple[list[dict[str, Any]], list[str]]:
    effective = [{
        "rule_id": rule_id, "source_module": module, "status": "active",
        "excluded_scopes": [], "parameters": {}, "applied_exception_ids": [],
    } for rule_id, module in sorted(all_rules.items(), key=lambda item: _rule_sort_key(item[0]))]
    by_id = {item["rule_id"]: item for item in effective}
    warnings: list[str] = []
    seen: set[str] = set()
    for exception in manifest.get("exceptions", []):
        if not isinstance(exception, dict):
            raise StandardsError("EXCEPTION_NOT_APPLICABLE", "exception must be an object")
        required = {"id", "rule_id", "type", "reason", "approved_by"}
        if not required.issubset(exception) or exception["id"] in seen:
            raise StandardsError("EXCEPTION_NOT_APPLICABLE", "exception missing required fields or duplicate id")
        seen.add(exception["id"])
        target = by_id.get(exception["rule_id"])
        policy = policies.get(exception["rule_id"], {})
        allowed = policy.get("override_types", []) if isinstance(policy, dict) else []
        if target is None or exception["type"] not in allowed:
            raise StandardsError("EXCEPTION_NOT_APPLICABLE", f"exception is not allowed: {exception['id']}")
        review_after = exception.get("review_after")
        if review_after:
            try:
                expired = dt.date.fromisoformat(review_after) < dt.date.today()
            except (TypeError, ValueError) as exc:
                raise StandardsError("EXCEPTION_NOT_APPLICABLE", f"invalid review_after: {exception['id']}") from exc
            if expired:
                if mutating:
                    raise StandardsError("EXCEPTION_NOT_APPLICABLE", f"expired exception: {exception['id']}")
                warnings.append(f"expired exception: {exception['id']}")
                if skip_expired:
                    # Still validated below, but applied to a scratch target (lint never applies it).
                    target = {"excluded_scopes": [], "parameters": {}, "applied_exception_ids": []}
        if exception["type"] == "scope_exclude":
            scope = exception.get("scope")
            if not isinstance(scope, dict):
                raise StandardsError("EXCEPTION_NOT_APPLICABLE", f"invalid scope: {exception['id']}")
            globs = scope.get("path_globs")
            if not isinstance(globs, list) or not globs or not all(isinstance(item, str) for item in globs):
                raise StandardsError("EXCEPTION_NOT_APPLICABLE", f"invalid path_globs: {exception['id']}")
            for item in globs:
                _validate_exception_path(item)
                if item not in target["excluded_scopes"]:
                    target["excluded_scopes"].append(item)
        elif exception["type"] == "parameter_override":
            values = exception.get("parameters")
            schemas = policy.get("parameters", {})
            if not isinstance(values, dict) or not isinstance(schemas, dict):
                raise StandardsError("EXCEPTION_NOT_APPLICABLE", f"invalid parameter override: {exception['id']}")
            for key, value in values.items():
                spec = schemas.get(key)
                if not isinstance(spec, dict) or not _parameter_valid(value, spec):
                    raise StandardsError("EXCEPTION_NOT_APPLICABLE", f"parameter not allowed: {exception['id']}.{key}")
                target["parameters"][key] = value
        else:
            raise StandardsError("EXCEPTION_NOT_APPLICABLE", f"unknown exception type: {exception['type']}")
        target["applied_exception_ids"].append(exception["id"])
    return effective, warnings


def _parameter_valid(value: Any, spec: dict[str, Any]) -> bool:
    type_map = {"string": str, "integer": int, "number": (int, float), "boolean": bool}
    expected = type_map.get(spec.get("type"))
    if expected is None or not isinstance(value, expected) or isinstance(value, bool) and spec.get("type") in {"integer", "number"}:
        return False
    if "enum" in spec and value not in spec["enum"]:
        return False
    if isinstance(value, (int, float)) and (value < spec.get("minimum", value) or value > spec.get("maximum", value)):
        return False
    return True


def resolve_rule_reference(
    rule_id: str, source_scope: str | None, current_rules: dict[str, str], aliases: Sequence[dict[str, Any]]
) -> str:
    candidates = [alias for alias in aliases if alias.get("legacy_id") == rule_id]
    if source_scope is not None:
        scoped = [alias for alias in candidates if alias.get("source_scope") == source_scope]
        if len(scoped) == 1:
            return str(scoped[0]["target_id"])
        if candidates:
            raise StandardsError("AMBIGUOUS_LEGACY_RULE_ID", f"legacy rule scope does not resolve uniquely: {rule_id}@{source_scope}")
    if candidates:
        raise StandardsError("AMBIGUOUS_LEGACY_RULE_ID", f"legacy rule ID requires source_scope: {rule_id}")
    if rule_id in current_rules:
        return rule_id
    raise StandardsError("CATALOG_INVALID", f"unknown rule ID: {rule_id}")


def _document_resource_kind(
    canonical_tasks: Sequence[str], matched_aliases: set[str]
) -> str | None:
    if "runbook" in matched_aliases:
        return "runbook"
    if matched_aliases.intersection({"supmode", "version-surface"}):
        return None
    if {"plan", "review"}.issubset(set(canonical_tasks)):
        return "review"
    for item in ("design", "plan", "review"):
        if item in canonical_tasks:
            return item
    return None


def _routed_skill_references(
    root: Path,
    skill_root: Path,
    canonical_tasks: Sequence[str] | None,
    matched_aliases: set[str] | None,
    thinking_mode: str = "rigorous",
) -> list[str]:
    routing_path = skill_root / "resource-routing.json"
    if not routing_path.is_file():
        raise StandardsError(
            "SKILL_RESOURCE_ROUTING_INVALID",
            f"required Skill resource routing is missing: {routing_path}",
        )
    routing = read_json(routing_path, "SKILL_RESOURCE_ROUTING_INVALID")
    try:
        validate_instance(
            routing,
            root / "schemas" / "skill-resource-routing.schema.json",
            instance_name="skill_resource_routing",
        )
    except (OSError, SchemaValidationError) as exc:
        raise StandardsError("SKILL_RESOURCE_ROUTING_INVALID", str(exc)) from exc

    common = routing.get("common_references")
    planning_modes = routing.get("planning_modes")
    capabilities = routing.get("capabilities")
    document_kinds = routing.get("document_kinds")
    explicit_aliases = routing.get("explicit_aliases")
    compounds = routing.get("compound_document_kinds")
    if not isinstance(common, list) or not all(isinstance(item, dict) for item in (
        planning_modes, capabilities, document_kinds, explicit_aliases, compounds
    )):
        raise StandardsError("SKILL_RESOURCE_ROUTING_INVALID", "resource routing shape is invalid")
    if canonical_tasks is None:
        routed = list(common)
        for kind in ("design", "plan", "review", "runbook"):
            metadata = document_kinds[kind]
            routed.append(metadata["contract"])
        routed.extend(planning_modes.values())
        routed.extend(capabilities.values())
        routed = list(dict.fromkeys(routed))
    else:
        aliases = matched_aliases or set()
        selected_aliases = aliases.intersection(explicit_aliases)
        if len(selected_aliases) > 1:
            raise StandardsError(
                "SKILL_RESOURCE_ROUTING_INVALID",
                "multiple explicit planning capability aliases are not allowed",
            )
        selected_alias = next(iter(selected_aliases), None)
        task_key = "+".join(sorted(set(canonical_tasks).intersection({"design", "plan", "review"})))
        compound = compounds.get(task_key)
        kind = (
            explicit_aliases[selected_alias]["document_kind"]
            if selected_alias is not None
            else compound["document_kind"] if compound is not None
            else _document_resource_kind(canonical_tasks, aliases)
        )
        selected_capabilities = (
            list(explicit_aliases[selected_alias]["capabilities"])
            if selected_alias is not None
            else list(compound["capabilities"]) if compound is not None
            else list(document_kinds[kind]["capabilities"]) if kind is not None
            else []
        )
        if thinking_mode == "exploratory":
            allowed = (
                kind == "design"
                and "design" in canonical_tasks
                and set(canonical_tasks).issubset({"design", "review"})
                and selected_alias is None
            )
            if not allowed:
                raise StandardsError(
                    "CONTEXT_DELIVERY_INVALID",
                    "exploratory thinking is allowed only for design or design review",
                )
        elif thinking_mode != "rigorous":
            raise StandardsError("CONTEXT_DELIVERY_INVALID", f"unknown thinking mode: {thinking_mode}")

        if kind is None:
            routed = []
        else:
            metadata = document_kinds[kind]
            routed = [*common, metadata["contract"]]
            if metadata["planning"]:
                routed.append(planning_modes[thinking_mode])
        if thinking_mode == "rigorous":
            routed.extend(capabilities[item] for item in selected_capabilities)

    if len(routed) != len(set(routed)):
        raise StandardsError(
            "SKILL_RESOURCE_ROUTING_INVALID",
            "selected Skill resource route contains duplicate entries",
        )
    files = [str(routing_path.relative_to(root)).replace("\\", "/")]
    for relative in routed:
        reference = safe_join(skill_root, relative, "SKILL_RESOURCE_ROUTING_INVALID")
        if not reference.is_file():
            raise StandardsError(
                "SKILL_RESOURCE_ROUTING_INVALID",
                f"routed Skill reference missing: {relative}",
            )
        files.append(str(reference.relative_to(root)).replace("\\", "/"))
    return files


def _required_skill_files(
    root: Path,
    catalog: dict[str, Any],
    required_skills: Sequence[str],
    canonical_tasks: Sequence[str] | None = None,
    matched_aliases: set[str] | None = None,
    thinking_mode: str = "rigorous",
) -> list[str]:
    files: list[str] = []
    for skill_name in required_skills:
        relative = catalog["skills"].get(skill_name)
        if not isinstance(relative, str):
            raise StandardsError("REQUIRED_SKILL_MISSING", f"required Skill is not registered: {skill_name}")
        skill_root = safe_join(root, relative, "REQUIRED_SKILL_MISSING")
        skill_md = skill_root / "SKILL.md"
        if not skill_md.is_file():
            raise StandardsError("REQUIRED_SKILL_MISSING", f"required Skill missing: {skill_name}")
        text = _read_bytes(skill_md).decode("utf-8-sig")
        match = FRONTMATTER_NAME_RE.search(text)
        if not match or match.group(1) != skill_name:
            raise StandardsError("REQUIRED_SKILL_MISSING", f"Skill name mismatch: {skill_name}")
        files.append(str(skill_md.relative_to(root)).replace("\\", "/"))
        if skill_name == "inhere-doc-workflow":
            for relative_path in _routed_skill_references(
                root, skill_root, canonical_tasks, matched_aliases, thinking_mode
            ):
                if relative_path not in files:
                    files.append(relative_path)
            continue
        for linked in re.findall(r"(?:references/[^\s)`]+\.md)", text):
            reference = safe_join(skill_root, linked, "REQUIRED_SKILL_MISSING")
            if not reference.is_file():
                raise StandardsError("REQUIRED_SKILL_MISSING", f"required Skill reference missing: {linked}")
            rel = str(reference.relative_to(root)).replace("\\", "/")
            if rel not in files:
                files.append(rel)
    return files


def _validate_agent_adapters(catalog: dict[str, Any]) -> None:
    adapters = catalog.get("agent_adapters")
    aliases = catalog.get("agent_aliases")
    if not isinstance(adapters, dict) or not adapters or not isinstance(aliases, dict):
        raise StandardsError("CATALOG_INVALID", "agent adapters and aliases must be objects")
    managed_entries: set[str] = set()
    for adapter_id, metadata in adapters.items():
        if not isinstance(adapter_id, str) or not isinstance(metadata, dict):
            raise StandardsError("CATALOG_INVALID", "invalid agent adapter")
        managed_entry = metadata.get("managed_entry")
        bootstrap_template = metadata.get("bootstrap_template")
        if not isinstance(managed_entry, str) or not isinstance(bootstrap_template, str):
            raise StandardsError("CATALOG_INVALID", f"invalid agent adapter metadata: {adapter_id}")
        if managed_entry in managed_entries:
            raise StandardsError("CATALOG_INVALID", f"managed agent entry reused: {managed_entry}")
        managed_entries.add(managed_entry)
    for alias, target in aliases.items():
        if not isinstance(alias, str) or not isinstance(target, str) or alias in adapters:
            raise StandardsError("CATALOG_INVALID", f"invalid agent alias: {alias}")
        seen = {alias}
        current = target
        while current in aliases:
            if current in seen:
                raise StandardsError("CATALOG_INVALID", f"agent alias cycle: {alias}")
            seen.add(current)
            next_target = aliases[current]
            if not isinstance(next_target, str):
                raise StandardsError("CATALOG_INVALID", f"invalid agent alias target: {current}")
            current = next_target
        if current not in adapters:
            raise StandardsError("CATALOG_INVALID", f"agent alias target missing: {alias} -> {current}")


def normalize_agent(catalog: dict[str, Any], requested_agent: str | None) -> tuple[str, str]:
    requested = requested_agent or "codex"
    adapters = catalog["agent_adapters"]
    aliases = catalog["agent_aliases"]
    if requested in adapters:
        return requested, requested
    if requested in aliases:
        return requested, str(aliases[requested])
    raise StandardsError("AGENT_ADAPTER_UNKNOWN", f"unknown agent or adapter: {requested}")


@_with_read_cache
def validate_catalog(root: Path, *, check_skill_files: bool = True) -> dict[str, Any]:
    catalog = _load_catalog(root)
    _validate_agent_adapters(catalog)
    profiles = _load_profiles(root, catalog)
    expand_profiles(list(profiles), profiles, catalog["modules"])
    current: dict[str, str] = {}
    route_claims: dict[str, str] = {}
    route_mentions: dict[str, str] = {}
    for module_id, metadata in catalog["modules"].items():
        if not isinstance(metadata, dict):
            raise StandardsError("CATALOG_INVALID", f"invalid module metadata: {module_id}")
        path, rules = _module_rules(root, module_id, metadata)
        for rule in rules:
            rule_id = rule["rule_id"]
            if rule_id in current:
                raise StandardsError("CATALOG_INVALID", f"duplicate current rule ID: {rule_id}")
            current[rule_id] = module_id
            for skill in SKILL_ROUTE_RE.findall(rule["content"]):
                if rule_id in route_mentions and route_mentions[rule_id] != skill:
                    raise StandardsError("WORKFLOW_ROUTE_MISMATCH", f"multiple required routes for {rule_id}")
                route_mentions[rule_id] = skill
    legacy_ids: set[str] = set()
    for alias in catalog.get("rule_aliases", []):
        if not isinstance(alias, dict) or not all(alias.get(key) for key in ("legacy_id", "target_id", "source_scope", "status")):
            raise StandardsError("CATALOG_INVALID", "invalid rule alias")
        # A scoped legacy ID may intentionally coincide with an unrelated current
        # SR rule (the SR101-SR106 -> GR101-GR106 migration is the v1 fixture).
        # It is ambiguous only without its source_scope, never a second current rule.
        if alias["legacy_id"] in legacy_ids:
            raise StandardsError("CATALOG_INVALID", f"legacy rule ID reused: {alias['legacy_id']}")
        if alias["target_id"] not in current:
            raise StandardsError("CATALOG_INVALID", f"alias target missing: {alias['target_id']}")
        legacy_ids.add(alias["legacy_id"])
    for alias_id, metadata in catalog["task_aliases"].items():
        if alias_id in TASK_CLASSES:
            raise StandardsError("CATALOG_INVALID", f"task alias shadows canonical task: {alias_id}")
        if metadata.get("canonical_task") not in TASK_CLASSES:
            raise StandardsError("CATALOG_INVALID", f"task alias target missing: {alias_id}")
    explicit_alias_claims: dict[str, str] = {}
    checked_skills: set[str] = set()

    def check_skills(skill_names: Sequence[str]) -> None:
        # Skill file existence checks are IO-bound; validate each Skill once
        # per catalog validation even when several routes reference it.
        pending = [name for name in skill_names if name not in checked_skills]
        if check_skill_files and pending:
            _required_skill_files(root, catalog, pending)
            checked_skills.update(pending)

    for group, route in catalog["workflow_routes"].items():
        if (
            not isinstance(route, dict)
            or not isinstance(route.get("rule_ids"), list)
            or not isinstance(route.get("skill"), str)
            or not isinstance(route.get("selectors"), list)
        ):
            raise StandardsError("WORKFLOW_ROUTE_MISMATCH", f"invalid route group: {group}")
        skill = route["skill"]
        check_skills([skill])
        dependencies = route.get("dependencies", [])
        if not isinstance(dependencies, list) or skill in dependencies:
            raise StandardsError("WORKFLOW_ROUTE_MISMATCH", f"invalid route dependencies: {group}")
        for dependency in dependencies:
            if dependency not in catalog["skills"]:
                raise StandardsError(
                    "WORKFLOW_ROUTE_MISMATCH",
                    f"route dependency Skill missing: {group}:{dependency}",
                )
        check_skills(dependencies)
        for selector in route["selectors"]:
            for alias_id in selector.get("explicit_aliases_any", []):
                if alias_id not in catalog["task_aliases"]:
                    raise StandardsError(
                        "WORKFLOW_ROUTE_MISMATCH",
                        f"route selector alias missing: {group}:{alias_id}",
                    )
                previous = explicit_alias_claims.get(alias_id)
                if previous is not None and previous != group:
                    raise StandardsError(
                        "WORKFLOW_ROUTE_MISMATCH",
                        f"explicit task alias selects multiple routes: {alias_id}",
                    )
                explicit_alias_claims[alias_id] = group
        for rule_id in route["rule_ids"]:
            if rule_id not in current or rule_id in route_claims or route_mentions.get(rule_id) != skill:
                raise StandardsError("WORKFLOW_ROUTE_MISMATCH", f"route mismatch: {rule_id} -> {skill}")
            route_claims[rule_id] = skill
    if route_mentions != route_claims:
        raise StandardsError("WORKFLOW_ROUTE_MISMATCH", "Core routes and Catalog routes are not bidirectionally equal")
    policy_ids: set[str] = set()
    for policy in catalog.get("reminder_policies", []):
        policy_id = policy.get("id")
        if policy_id in policy_ids:
            raise StandardsError("CATALOG_INVALID", f"duplicate reminder policy ID: {policy_id}")
        policy_ids.add(policy_id)
        when = policy.get("when", {})
        for route_id in when.get("workflow_routes_any", []):
            if route_id not in catalog["workflow_routes"]:
                raise StandardsError("CATALOG_INVALID", f"reminder policy route missing: {policy_id}:{route_id}")
        for rule_id in policy.get("rule_ids", []):
            if rule_id not in current:
                raise StandardsError("CATALOG_INVALID", f"reminder policy rule missing: {policy_id}:{rule_id}")
    return {"catalog": catalog, "profiles": profiles, "rules": current, "warnings": []}


def _select_modules(
    catalog: dict[str, Any],
    profiles: dict[str, Any],
    selected_profiles: list[str],
    classes: Sequence[str],
    rule_pack: RulePack | None,
    baseline_only: bool,
    all_rules: dict[str, str],
) -> tuple[list[str], dict[str, str]]:
    # Profile expansion follows the pack load: a ``<pack>:<id>`` profile needs
    # the pack's profiles, and pack modules always follow the core modules.
    pack_modules: list[str] = []
    if baseline_only:
        expanded = [
            module_id for module_id, metadata in catalog["modules"].items()
            if BASELINE_TASK_CLASS in metadata.get("load_for", [])
        ]
    else:
        expanded, pack_modules = _expand_with_pack(selected_profiles, profiles, catalog["modules"], rule_pack)
    modules: list[str] = []
    for module_id, metadata in catalog["modules"].items():
        if metadata.get("always_load") and module_id not in modules:
            modules.append(module_id)
    for module_id in expanded:
        metadata = catalog["modules"][module_id]
        load_for = metadata.get("load_for", [])
        if any(item in load_for for item in classes) and module_id not in modules:
            modules.append(module_id)
    if rule_pack is not None:
        for module_id in pack_modules:
            if any(item in rule_pack.modules[module_id]["load_for"] for item in classes):
                modules.append(f"pack:{rule_pack.name}/{module_id}")
        all_rules = {**all_rules, **_merge_rule_pack(all_rules, rule_pack)}
    return modules, all_rules


def _check_manifest_pins(manifest: dict[str, Any], current_release: str, revision: str) -> None:
    release_pin = manifest.get("standards_release")
    if release_pin is not None and release_pin != current_release:
        raise StandardsError(
            "SESSION_FINGERPRINT_CHANGED",
            f"manifest pins release {release_pin}, current release is {current_release} (revision {revision})",
        )
    pin = manifest.get("standards_revision")
    if pin is not None and pin != revision:
        raise StandardsError(
            "SESSION_FINGERPRINT_CHANGED",
            f"manifest pins revision {pin}, current is {revision} (release {current_release})",
        )


@_with_read_cache
def _build_resolution_snapshot(
    workspace: str | Path | None,
    tasks: Sequence[str] | None,
    standards_root: str | None = None,
    expected_fingerprint: str | None = None,
    force_mutating: bool = False,
    consumer_mode: bool = False,
    agent: str | None = "codex",
    bootstrap_source: bool = False,
    thinking_mode: str = "rigorous",
    verify_fast: bool = False,
) -> ResolutionSnapshot:
    root = resolve_standards_root(standards_root)
    revision, dirty, revision_source = _git_identity(root)
    root_role = _git_root_role(root, revision_source)
    bootstrap_active = False
    if consumer_mode or bootstrap_source:
        if bootstrap_source and revision_source == "git" and root_role == "source-checkout":
            # Explicit cold-start tier: no promoted runtime release yet. The
            # resolution downgrades to source semantics and records that fact;
            # it never silently reports itself as a consumer-mode resolution.
            bootstrap_active = True
            consumer_mode = False
        else:
            _require_runtime_release(root, revision_source, root_role, dirty)
            consumer_mode = True
    # A verify projection re-checks the fingerprint of already-loaded content;
    # per-route Skill file existence IO is redundant for unchanged inputs.
    validated = validate_catalog(root, check_skill_files=not verify_fast)
    catalog, profiles, all_rules = validated["catalog"], validated["profiles"], validated["rules"]
    requested_agent, agent_adapter = normalize_agent(catalog, agent)
    # locate_workspace_binding raises for every BROKEN state, so only a truly
    # unbound directory reaches the baseline branch.
    binding = locate_workspace_binding(workspace)
    baseline_only = binding["binding_status"] != "BOUND"
    workspace_root = binding["workspace_root"]
    if baseline_only:
        manifest_path = None
        manifest = {"profiles": [], "local_context": [], "exceptions": []}
        selected_profiles = []
    else:
        manifest_path = binding["manifest_path"]
        manifest = read_json(manifest_path, "WORKSPACE_MANIFEST_INVALID")
        validate_workspace_manifest(manifest, root)
        selected_profiles = manifest.get("profiles")
        assert isinstance(selected_profiles, list)
    requested_classes, matched_aliases = parse_task_classes(catalog, tasks)
    classes = requested_classes
    canonical_tasks = _canonical_task_classes(classes)
    if thinking_mode not in {"rigorous", "exploratory"}:
        raise StandardsError("CONTEXT_DELIVERY_INVALID", f"unknown thinking mode: {thinking_mode}")
    if thinking_mode == "exploratory" and not (
        "design" in canonical_tasks
        and set(canonical_tasks).issubset({"design", "review"})
        and not matched_aliases.intersection({"runbook", "supmode", "version-surface"})
    ):
        raise StandardsError(
            "CONTEXT_DELIVERY_INVALID",
            "exploratory thinking is allowed only for design or design review",
        )
    if baseline_only:
        # No workspace means no profile, no local context and no Workflow
        # Skill routing: the unbound delivery is the baseline rule set only.
        classes = [BASELINE_TASK_CLASS]
        matched_aliases = set()
        canonical_tasks = _canonical_task_classes(classes)
    workflow_routes = _selected_workflow_routes(catalog, canonical_tasks, matched_aliases)
    required_skills = _required_skills_for_routes(catalog, workflow_routes)
    mutating = force_mutating or bool(set(classes) & MUTATING_TASKS)
    if classes == ["unknown"] and force_mutating:
        raise StandardsError("TASK_CLASS_UNSAFE_UNKNOWN", "mutating unknown task must be classified")
    warnings: list[str] = list(validated.get("warnings", []))
    if baseline_only:
        warnings.append(
            "BASELINE_ONLY: no standards.json was found, so only the agent-agnostic baseline "
            f"rules were delivered; the requested task class(es) {', '.join(requested_classes)} "
            "did not select any module and no workspace authority was established"
        )
    if bootstrap_active:
        if mutating:
            raise StandardsError(
                "STANDARDS_RELEASE_REQUIRED",
                "consumer bootstrap resolves read-only tasks only; mutating tasks require a promoted runtime release",
                {"standards_root": str(root), "standards_root_role": root_role},
            )
        warnings.append(
            "STANDARDS_BOOTSTRAP_SOURCE: consumer bootstrap accepted a source checkout "
            "because no runtime release is active; promote and adopt a release before mutating work"
        )
    if not consumer_mode:
        if revision_source == "unavailable":
            if mutating:
                raise StandardsError(
                    "REVISION_UNAVAILABLE",
                    "central standards revision is unavailable for a mutating task"
                    + _git_identity_detail(),
                    {"standards_root": str(root)},
                )
            warnings.append(
                "REVISION_UNAVAILABLE: central standards revision is unavailable"
                + _git_identity_detail()
            )
        if dirty:
            if mutating:
                raise StandardsError("STANDARDS_DIRTY", "central standards checkout is dirty", {"standards_root": str(root)})
            warnings.append("central standards checkout is dirty")
    rule_pack, pack_warnings = _load_rule_pack(
        manifest, core=validated, consumer_mode=consumer_mode, mutating=mutating,
        exact_root=bool(standards_root or os.environ.get("INHERE_DEV_STANDARDS_ROOT")),
    )
    warnings.extend(pack_warnings)
    modules, all_rules = _select_modules(
        catalog, profiles, selected_profiles, classes, rule_pack, baseline_only, all_rules
    )
    local_rule_files = _load_local_rules(workspace_root, manifest)
    local_policies = _local_rule_policies(local_rule_files)
    all_rules = _merge_local_rules(all_rules, local_rule_files)
    if any(rule_id.startswith("LR") for rule_id in catalog.get("rule_policies", {})):
        raise StandardsError("CATALOG_INVALID", "catalog rule_policies must not define LR rules")
    current_release = catalog["plugin_version"]
    _check_manifest_pins(manifest, current_release, revision)
    required_rule_files: list[str] = []
    required_resources: list[dict[str, str]] = []
    semantic_resources: list[dict[str, str]] = []
    selected_rules: dict[str, str] = {}
    plugin_fingerprint_paths: list[Path] = [root / "standards-catalog.json"]
    workspace_fingerprint_paths: list[Path] = [] if manifest_path is None else [manifest_path]
    pack_rule_files: list[str] = []
    pack_fingerprint_paths: list[Path] = []
    if rule_pack is not None:
        pack_fingerprint_paths.append(rule_pack.root / RULE_PACK_MANIFEST)
    for module_id in modules:
        if module_id.startswith("pack:") and rule_pack is not None:
            pack_module = module_id.split("/", 1)[1]
            relative, rules = rule_pack.rules[pack_module]
            path = rule_pack.root / relative
            pack_rule_files.append(f"pack/{rule_pack.name}/{relative}")
            resource = {**_required_resource("pack_rule", pack_rule_files[-1], path), "pack": rule_pack.name}
            required_resources.append(resource)
            semantic_resources.append(resource)
            pack_fingerprint_paths.append(path)
            for rule in rules:
                selected_rules[rule["rule_id"]] = module_id
            continue
        path, rules = _module_rules(root, module_id, catalog["modules"][module_id])
        required_rule_files.append(str(path.relative_to(root)).replace("\\", "/"))
        resource = _required_resource("rule", required_rule_files[-1], path)
        required_resources.append(resource)
        semantic_resources.append(resource)
        plugin_fingerprint_paths.append(path)
        for rule in rules:
            selected_rules[rule["rule_id"]] = module_id
    for file in local_rule_files:
        for item in file.rules:
            selected_rules[item["rule_id"]] = f"local:{file.relative}"
    # Exceptions are workspace declarations and remain auditable even when task
    # filtering does not load their source module for this particular request.
    all_effective, exception_warnings = apply_exceptions(
        manifest, all_rules, {**catalog.get("rule_policies", {}), **local_policies}, mutating
    )
    effective = [item for item in all_effective if item["rule_id"] in selected_rules]
    warnings.extend(exception_warnings)
    local_context_files: list[str] = []
    for relative in manifest.get("local_context", []):
        if not isinstance(relative, str):
            raise StandardsError("WORKSPACE_MANIFEST_INVALID", "local_context entries must be strings")
        path = safe_join(workspace_root, relative, "WORKSPACE_MANIFEST_INVALID")
        if not path.is_file():
            raise StandardsError("WORKSPACE_MANIFEST_INVALID", f"local context missing: {relative}")
        local_context_files.append(str(path))
        resource = _required_resource("local_context", str(path), path)
        required_resources.append(resource)
        semantic_resources.append(resource)
        workspace_fingerprint_paths.append(path)
    local_rule_paths: list[str] = []
    for file in local_rule_files:
        # Local rules are delivered for every task, so they bypass module selection.
        local_rule_paths.append(str(file.path))
        resource = _required_resource("local_rule", str(file.path), file.path)
        required_resources.append(resource)
        semantic_resources.append(resource)
        workspace_fingerprint_paths.append(file.path)
    skill_files = _required_skill_files(
        root, catalog, required_skills, canonical_tasks, matched_aliases, thinking_mode
    )
    for relative in skill_files:
        resource = _required_resource("skill", relative, root / relative)
        required_resources.append(resource)
        if not relative.endswith("/resource-routing.json"):
            semantic_resources.append(resource)
    plugin_fingerprint_paths.extend(root / item for item in skill_files)
    template_versions: dict[str, str] = {}
    selected_document_kind = _document_resource_kind(canonical_tasks, matched_aliases)
    for skill in required_skills:
        skill_root = safe_join(root, catalog["skills"][skill], "REQUIRED_SKILL_MISSING")
        index = skill_root / "templates.json"
        if skill == "inhere-doc-workflow" and not index.is_file():
            raise StandardsError("REQUIRED_SKILL_MISSING", f"required template index missing: {skill}")
        if index.is_file():
            plugin_fingerprint_paths.append(index)
            payload = read_json(index, "REQUIRED_SKILL_MISSING")
            templates = payload.get("templates")
            if payload.get("skill") != skill or not isinstance(templates, dict):
                raise StandardsError("REQUIRED_SKILL_MISSING", f"required template index invalid: {skill}")
            selected_template_found = False
            for template_id, metadata in templates.items():
                if isinstance(metadata, dict) and isinstance(metadata.get("version"), str) and isinstance(metadata.get("path"), str):
                    template_path = safe_join(skill_root, metadata["path"], "REQUIRED_SKILL_MISSING")
                    if not template_path.is_file():
                        raise StandardsError("REQUIRED_SKILL_MISSING", f"required template missing: {skill}:{template_id}")
                    plugin_fingerprint_paths.append(template_path)
                    template_versions[f"{skill}:{template_id}"] = metadata["version"]
                    if skill == "inhere-doc-workflow" and template_id == selected_document_kind:
                        selected_template_found = True
                        semantic_resources.append(_required_resource(
                            "template",
                            str(template_path.relative_to(root)).replace("\\", "/"),
                            template_path,
                        ))
                else:
                    raise StandardsError(
                        "REQUIRED_SKILL_MISSING", f"required template metadata invalid: {skill}:{template_id}"
                    )
            if skill == "inhere-doc-workflow" and selected_document_kind is not None and not selected_template_found:
                raise StandardsError(
                    "REQUIRED_SKILL_MISSING",
                    f"selected template missing: {skill}:{selected_document_kind}",
                )
    for profile_id in selected_profiles:
        if ":" in profile_id:
            if rule_pack is not None:
                relative = rule_pack.manifest["profiles"][profile_id.split(":", 1)[1]]
                pack_fingerprint_paths.append(safe_join(rule_pack.root, relative, "RULE_PACK_INVALID"))
            continue
        plugin_fingerprint_paths.append(safe_join(root, catalog["profiles"][profile_id], "PROFILE_INVALID"))
    fingerprint_payload = {
        "fingerprint_contract": "inhere-dev-standards://resolution-snapshot-fingerprint/v1",
        "plugin_version": catalog["plugin_version"], "standards_version": catalog["standards_version"],
        "revision": revision, "dirty": dirty, "identity_source": revision_source,
        "root_role": root_role, "consumer_mode": consumer_mode,
        # An unbound resolution has no workspace/* file hashes, so the binding
        # state is carried explicitly: a baseline fingerprint can never equal a
        # bound one, in either direction.
        "binding_status": binding["binding_status"],
        "profiles": selected_profiles, "modules": modules,
        "effective_rules": effective,
        "files": _fingerprint_file_hashes(
            root,
            workspace_root,
            set(plugin_fingerprint_paths),
            set(workspace_fingerprint_paths),
            rule_pack,
            set(pack_fingerprint_paths),
        ),
    }
    if rule_pack is not None:
        fingerprint_payload["rule_pack"] = {
            "name": rule_pack.name, "release": rule_pack.release, "revision": rule_pack.revision,
        }
    fingerprint = _identity(fingerprint_payload)
    if expected_fingerprint and expected_fingerprint != fingerprint:
        raise StandardsError("SESSION_FINGERPRINT_CHANGED", f"expected {expected_fingerprint}, resolved {fingerprint}")
    scope_base = {
        "workspace_root": _canonical_existing_session_path(workspace_root),
        "standards_root": _canonical_existing_session_path(root),
        "agent_adapter": agent_adapter,
        "consumer_mode": consumer_mode,
        "binding_status": binding["binding_status"],
    }
    domain_digest = _identity(scope_base)
    scope_digest = _identity({
        **scope_base,
        "task_classes": canonical_tasks,
        "mutating": mutating,
    })
    reminders = _select_reminder_rule_ids(catalog, canonical_tasks, workflow_routes, mutating, effective)
    overlays = _effective_rule_overlays(effective)
    available = [name for name in catalog["skills"] if name != "inhere-load-standards"]
    full_response = {
        "plugin_version": catalog["plugin_version"], "standards_version": catalog["standards_version"],
        "standards_revision": revision, "standards_dirty": dirty, "session_fingerprint": fingerprint,
        "standards_identity_source": revision_source, "standards_root_role": root_role,
        "consumer_mode": consumer_mode,
        "requested_agent": requested_agent, "agent_adapter": agent_adapter,
        "standards_root": str(root), "workspace_root": str(workspace_root), "task_classes": classes,
        "binding_status": binding["binding_status"],
        "profiles": selected_profiles, "modules": modules, "required_rule_files": required_rule_files,
        "available_workflow_skills": available, "required_skill_files": skill_files,
        "local_context_files": local_context_files, "effective_rules": effective,
        "template_versions": template_versions, "warnings": warnings,
    }
    if rule_pack is not None:
        full_response["rule_pack"] = dict(fingerprint_payload["rule_pack"])
        full_response["pack_rule_files"] = pack_rule_files
    if "local_rules" in manifest:
        full_response["local_rule_files"] = local_rule_paths
    return ResolutionSnapshot(
        full_response=full_response,
        required_resources=tuple(required_resources),
        semantic_resources=tuple(semantic_resources),
        effective_rule_overlays=tuple(overlays),
        reminder_rule_ids=tuple(reminders),
        resolution_scope_digest=scope_digest,
        resource_reuse_domain_digest=domain_digest,
        mutating=mutating,
        fingerprint_payload=fingerprint_payload,
        rule_pack=rule_pack,
    )


def _project_full_response(snapshot: ResolutionSnapshot) -> dict[str, Any]:
    return dict(snapshot.full_response)


def _project_agent_response(snapshot: ResolutionSnapshot) -> dict[str, Any]:
    full = snapshot.full_response
    payload = {
        "output_contract": "inhere-dev-standards://agent-resolution-output/v2",
        "status": "RESOLVED",
        "binding_status": full["binding_status"],
        "plugin_version": full["plugin_version"],
        "standards_version": full["standards_version"],
        "standards_revision": full["standards_revision"],
        "standards_dirty": full["standards_dirty"],
        "standards_identity_source": full["standards_identity_source"],
        "standards_root_role": full["standards_root_role"],
        "consumer_mode": full["consumer_mode"],
        "requested_agent": full["requested_agent"],
        "agent_adapter": full["agent_adapter"],
        "session_fingerprint": full["session_fingerprint"],
        "resolution_scope_digest": snapshot.resolution_scope_digest,
        "resource_reuse_domain_digest": snapshot.resource_reuse_domain_digest,
        "workspace_root": full["workspace_root"],
        "task_classes": full["task_classes"],
        "required_resources": [dict(item) for item in snapshot.required_resources],
        "effective_rule_overlays": [dict(item) for item in snapshot.effective_rule_overlays],
        "reminder_rule_ids": list(snapshot.reminder_rule_ids),
        "template_versions": dict(full["template_versions"]),
        "warnings": list(full["warnings"]),
    }
    return payload


def _project_verification_response(
    snapshot: ResolutionSnapshot,
    expected_fingerprint: str | None,
    expected_scope_digest: str | None,
) -> dict[str, Any]:
    if not expected_fingerprint or not expected_scope_digest:
        raise StandardsError(
            "SESSION_VERIFICATION_INVALID",
            "verify response requires expected fingerprint and expected scope digest",
        )
    resolved_fingerprint = snapshot.full_response["session_fingerprint"]
    if expected_fingerprint != resolved_fingerprint:
        raise StandardsError(
            "SESSION_FINGERPRINT_CHANGED",
            f"expected {expected_fingerprint}, resolved {resolved_fingerprint}",
        )
    if expected_scope_digest != snapshot.resolution_scope_digest:
        raise StandardsError(
            "SESSION_SCOPE_CHANGED",
            f"expected {expected_scope_digest}, resolved {snapshot.resolution_scope_digest}",
        )
    full = snapshot.full_response
    payload = {
        "output_contract": "inhere-dev-standards://session-verification-output/v2",
        "status": "UNCHANGED",
        "binding_status": full["binding_status"],
        "inputs_unchanged": True,
        "standards_revision": full["standards_revision"],
        "standards_root_role": full["standards_root_role"],
        "standards_dirty": full["standards_dirty"],
        "consumer_mode": full["consumer_mode"],
        "agent_adapter": full["agent_adapter"],
        "session_fingerprint": full["session_fingerprint"],
        "resolution_scope_digest": snapshot.resolution_scope_digest,
        "resource_reuse_domain_digest": snapshot.resource_reuse_domain_digest,
        "reminder_rule_ids": list(snapshot.reminder_rule_ids),
    }
    if len(_canonical_json_bytes(payload)) > MAX_SESSION_VERIFICATION_RECEIPT_BYTES:
        raise StandardsError(
            "SESSION_VERIFICATION_INVALID",
            f"verification receipt exceeds {MAX_SESSION_VERIFICATION_RECEIPT_BYTES} UTF-8 bytes",
        )
    return payload


def resolve_workspace(
    workspace: str | Path | None,
    tasks: Sequence[str] | None,
    standards_root: str | None = None,
    expected_fingerprint: str | None = None,
    force_mutating: bool = False,
    consumer_mode: bool = False,
    agent: str | None = "codex",
    bootstrap_source: bool = False,
) -> dict[str, Any]:
    snapshot = _build_resolution_snapshot(
        workspace, tasks, standards_root, expected_fingerprint, force_mutating, consumer_mode, agent,
        bootstrap_source,
    )
    return _project_full_response(snapshot)


def resolve_workspace_response(
    workspace: str | Path | None,
    tasks: Sequence[str] | None,
    standards_root: str | None = None,
    expected_fingerprint: str | None = None,
    force_mutating: bool = False,
    consumer_mode: bool = False,
    agent: str | None = "codex",
    response: str = "full",
    expected_scope_digest: str | None = None,
    bootstrap_source: bool = False,
) -> dict[str, Any]:
    if response not in {"full", "agent", "verify"}:
        raise StandardsError("SESSION_VERIFICATION_INVALID", f"unknown response mode: {response}")
    # Verify owns missing-argument, fingerprint, then scope precedence; the
    # snapshot still performs provenance and fingerprint checks, while the
    # verify projection skips redundant per-route Skill existence IO.
    snapshot = _build_resolution_snapshot(
        workspace,
        tasks,
        standards_root,
        None if response == "verify" else expected_fingerprint,
        force_mutating,
        consumer_mode,
        agent,
        bootstrap_source,
        verify_fast=response == "verify",
    )
    if response == "full":
        return _project_full_response(snapshot)
    if response == "agent":
        return _project_agent_response(snapshot)
    return _project_verification_response(
        snapshot, expected_fingerprint, expected_scope_digest
    )


def collect_lint_sources(
    workspace: str | Path | None = None, standards_root: str | None = None
) -> dict[str, Any]:
    """Rule files and effective rules for ``idevstd lint``; no task filtering.

    Differences from a ``load`` resolution: every non-internal task class
    selects modules, nothing is mutating (an expired exception is a warning,
    never an error), and the core runtime identity is not checked, so a source
    checkout works. Module selection, rule packs and local rules go through
    the same code as ``load``. An unbound directory yields baseline modules only.
    """
    with _scoped_read_cache():
        root = resolve_standards_root(standards_root)
        validated = validate_catalog(root)
        catalog, profiles, all_rules = validated["catalog"], validated["profiles"], validated["rules"]
        binding = locate_workspace_binding(workspace)
        baseline_only = binding["binding_status"] != "BOUND"
        workspace_root = binding["workspace_root"]
        warnings: list[str] = list(validated.get("warnings", []))
        if baseline_only:
            manifest: dict[str, Any] = {"profiles": [], "local_context": [], "exceptions": []}
            selected_profiles: list[str] = []
            classes = [BASELINE_TASK_CLASS]
        else:
            manifest = read_json(binding["manifest_path"], "WORKSPACE_MANIFEST_INVALID")
            validate_workspace_manifest(manifest, root)
            selected_profiles = manifest["profiles"]
            classes = [item for item in TASK_CLASS_ORDER if item not in INTERNAL_TASK_CLASSES]
        rule_pack, pack_warnings = _load_rule_pack(
            manifest, core=validated, consumer_mode=True, mutating=False,
            exact_root=bool(standards_root or os.environ.get("INHERE_DEV_STANDARDS_ROOT")),
        )
        warnings.extend(pack_warnings)
        modules, all_rules = _select_modules(
            catalog, profiles, selected_profiles, classes, rule_pack, baseline_only, all_rules
        )
        local_files = _load_local_rules(workspace_root, manifest)
        policies = {**catalog.get("rule_policies", {}), **_local_rule_policies(local_files)}
        all_rules = _merge_local_rules(all_rules, local_files)
        revision = _git_identity(root)[0] if manifest.get("standards_revision") is not None else ""
        _check_manifest_pins(manifest, catalog["plugin_version"], revision)
        rule_files: list[dict[str, str]] = []
        selected: set[str] = set()
        for module_id in modules:
            if module_id.startswith("pack:") and rule_pack is not None:
                relative, rules = rule_pack.rules[module_id.split("/", 1)[1]]
                path, base_dir, origin = rule_pack.root / relative, rule_pack.root, "pack"
            else:
                path, rules = _module_rules(root, module_id, catalog["modules"][module_id])
                base_dir, origin = root, "core"
            rule_files.append({"path": str(path), "origin": origin, "base_dir": str(base_dir)})
            selected.update(item["rule_id"] for item in rules)
        for file in local_files:
            rule_files.append({"path": str(file.path), "origin": "local", "base_dir": str(workspace_root)})
            selected.update(item["rule_id"] for item in file.rules)
        effective, exception_warnings = apply_exceptions(manifest, all_rules, policies, False, skip_expired=True)
        warnings.extend(exception_warnings)
        return {
            "bound": not baseline_only,
            "workspace_root": str(workspace_root),
            "rule_files": rule_files,
            "effective_rules": {item["rule_id"]: item for item in effective if item["rule_id"] in selected},
            "warnings": warnings,
        }


@_with_read_cache
def _semantic_resource_payloads(
    snapshot: ResolutionSnapshot, root: Path
) -> list[tuple[dict[str, Any], bytes]]:
    resources: list[tuple[dict[str, Any], bytes]] = []
    pack = snapshot.rule_pack
    for resource in snapshot.semantic_resources:
        if resource["kind"] == "pack_rule" and pack is not None:
            if not any(item["kind"] == "pack_notice" for item, _ in resources):
                notice = f"规则包 `{pack.name}`：与核心规则冲突时以核心为准。\n".encode("utf-8")
                resources.append(({
                    "kind": "pack_notice",
                    "path": f"pack/{pack.name}/notice",
                    "sha256": _sha256(notice),
                    "bytes": len(notice),
                }, notice))
            physical = pack.root / resource["path"].removeprefix(f"pack/{pack.name}/")
        elif resource["kind"] in {"local_context", "local_rule"}:
            if resource["kind"] == "local_rule" and not any(item["kind"] == "local_notice" for item, _ in resources):
                notice = "本地规则：与核心规则冲突时以核心为准。\n".encode("utf-8")
                resources.append(({
                    "kind": "local_notice",
                    "path": "local/notice",
                    "sha256": _sha256(notice),
                    "bytes": len(notice),
                }, notice))
            physical = Path(resource["path"])
        else:
            physical = root / resource["path"]
        try:
            raw, digest = _file_sha256(physical)
        except OSError as exc:
            raise StandardsError(
                "CONTEXT_DELIVERY_IO_ERROR",
                f"semantic resource cannot be read: {resource['path']}",
            ) from exc
        if digest != resource["sha256"]:
            raise StandardsError(
                "SESSION_FINGERPRINT_CHANGED",
                f"resource changed while delivering: {resource['path']}",
            )
        resources.append(({**resource, "bytes": len(raw)}, raw))
    if snapshot.effective_rule_overlays:
        overlay_json = json.dumps(
            [dict(item) for item in snapshot.effective_rule_overlays],
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        ).encode("utf-8")
        raw = b"```json effective-rule-overlays\n" + overlay_json + b"\n```\n"
        resources.append(({
            "kind": "overlay",
            "path": "effective-rule-overlays",
            "sha256": _sha256(raw),
            "bytes": len(raw),
        }, raw))
    return resources


def _semantic_resource_section(metadata: dict[str, Any], raw: bytes) -> bytes:
    body = raw if raw.endswith(b"\n") else raw + b"\n"
    return (
        f"<!-- BEGIN IDEV-STD SEMANTIC RESOURCE {metadata['kind']} "
        f"{metadata['path']} {metadata['sha256']} -->\n".encode("utf-8")
        + body
        + b"<!-- END IDEV-STD SEMANTIC RESOURCE -->\n\n"
    )


def _delivery_identity_payload(
    active_resources: Sequence[dict[str, Any]],
    thinking_mode: str,
    resolution_scope_digest: str,
    resource_reuse_domain_digest: str,
) -> dict[str, Any]:
    return {
        "delivery_contract": CONTEXT_DELIVERY_CONTRACT,
        "active_resources": [dict(item) for item in active_resources],
        "thinking_mode": thinking_mode,
        "resolution_scope_digest": resolution_scope_digest,
        "resource_reuse_domain_digest": resource_reuse_domain_digest,
    }


def _semantic_delta(
    base_id: str,
    target_id: str,
    resident_resources: Sequence[dict[str, Any]],
    current_payloads: Sequence[tuple[dict[str, Any], bytes]],
) -> bytes:
    """Render the delta from one resident delivery to the current active set.

    The listing is the whole active set: ``=`` keeps text the reader already
    holds, ``+`` is new or changed and its section follows, ``-`` is resident
    text that no longer applies (a changed resource shows both its old ``-``
    and new ``+`` line).
    """
    key = lambda item: (item["kind"], item["path"], item["sha256"])
    resident_keys = {key(item) for item in resident_resources}
    current_keys = {key(metadata) for metadata, _ in current_payloads}
    lines = [f"base: {base_id}", f"target: {target_id}", "<!-- BEGIN IDEV-STD ACTIVE RESOURCES -->"]
    sections: list[bytes] = []
    for metadata, raw in current_payloads:
        kept = key(metadata) in resident_keys
        lines.append(f"{'=' if kept else '+'} {metadata['kind']} {metadata['path']} {metadata['sha256']}")
        if not kept:
            sections.append(_semantic_resource_section(metadata, raw))
    for item in resident_resources:
        if key(item) not in current_keys:
            lines.append(f"- {item['kind']} {item['path']} {item['sha256']}")
    lines.append("<!-- END IDEV-STD ACTIVE RESOURCES -->")
    return ("\n".join(lines) + "\n\n").encode("utf-8") + b"".join(sections)


def _delivery_root(workspace_root: Path) -> Path:
    return workspace_root / "tmp" / "idev-std" / "d"


def _load_resident_delivery(
    workspace_root: Path,
    resident_delivery_id: str,
) -> dict[str, Any] | None:
    """Verify one resident bundle end to end; any failure degrades to None.

    A hint in a shape this release no longer issues is ignored rather than
    rejected, so a session carried across releases degrades to FULL instead of
    aborting the load.
    """
    if IDENTITY_RE.fullmatch(resident_delivery_id) is None:
        return None
    bundle_dir = _delivery_root(workspace_root) / resident_delivery_id[len(IDENTITY_PREFIX):]
    try:
        manifest = read_json(bundle_dir / "manifest.json", "CONTEXT_DELIVERY_INVALID")
        identity = _delivery_identity_payload(
            manifest["active_resources"],
            manifest["thinking_mode"],
            manifest["resolution_scope_digest"],
            manifest["resource_reuse_domain_digest"],
        )
        if (
            manifest["manifest_contract"] != CONTEXT_DELIVERY_MANIFEST_CONTRACT
            or manifest["delivery_id"] != resident_delivery_id
            or _identity(identity) != resident_delivery_id
        ):
            return None
        payload_raw = (bundle_dir / "payload.md").read_bytes()
        if (
            _sha256(payload_raw) != manifest["payload_sha256"]
            or len(payload_raw) != manifest["payload_bytes"]
        ):
            return None
        return manifest
    except (OSError, StandardsError, KeyError, TypeError, ValueError):
        return None


@_with_read_cache
def load_semantic_delivery(
    workspace: str | Path | None,
    tasks: Sequence[str] | None,
    standards_root: str | None = None,
    expected_fingerprint: str | None = None,
    force_mutating: bool = False,
    consumer_mode: bool = False,
    agent: str | None = "codex",
    bootstrap_source: bool = False,
    resident_delivery_id: str | None = None,
    thinking_mode: str = "rigorous",
    accept_delta: bool = False,
) -> dict[str, Any]:
    """Project one validated Resolution Snapshot into a single verified payload.

    FULL publishes ``payload.md`` (all semantic resources in canonical order,
    each section labeled with kind, path, and sha256) plus a digest-bound
    ``manifest.json``; REUSED verifies the resident bundle byte-for-byte and
    delivers zero payload bytes. DELTA (only when the caller opts in with
    ``accept_delta``) still publishes the full bundle, but the receipt points
    at a delta file that lists the active set against the resident and
    carries only the sections the resident does not already hold.
    """
    if thinking_mode not in {"rigorous", "exploratory"}:
        raise StandardsError("CONTEXT_DELIVERY_INVALID", f"unknown thinking mode: {thinking_mode}")
    snapshot = _build_resolution_snapshot(
        workspace,
        tasks,
        standards_root,
        expected_fingerprint,
        force_mutating,
        consumer_mode,
        agent,
        bootstrap_source,
        thinking_mode,
    )
    root = resolve_standards_root(standards_root)
    full = snapshot.full_response
    workspace_root = Path(full["workspace_root"])
    current_payloads = _semantic_resource_payloads(snapshot, root)
    active_resources = [dict(metadata) for metadata, _ in current_payloads]

    if full.get("binding_status") != "BOUND":
        # Unbound baseline: there is no workspace to write into and no
        # workspace identity to reuse, so the rules come back inline. The
        # receipt byte budget does not apply here because the payload is the
        # response; its size is bounded by the baseline rule-set ceiling that
        # validate_project enforces.
        payload_raw = b"".join(
            _semantic_resource_section(metadata, raw) for metadata, raw in current_payloads
        )
        receipt = {
            "command": "load",
            "delivery_contract": CONTEXT_DELIVERY_CONTRACT,
            "status": "BASELINE",
            "binding_status": full["binding_status"],
            "payload": payload_raw.decode("utf-8"),
            "payload_sha256": _sha256(payload_raw),
            "payload_bytes": len(payload_raw),
            "resource_count": len(active_resources),
            "session_fingerprint": full["session_fingerprint"],
            "resolution_scope_digest": snapshot.resolution_scope_digest,
            "resource_reuse_domain_digest": snapshot.resource_reuse_domain_digest,
            "resident_state": "NONE",
            "warnings": [item for item in full.get("warnings", []) if item.startswith("BASELINE_ONLY")],
        }
        return receipt

    resident_state = "NONE"
    resident: dict[str, Any] | None = None
    if resident_delivery_id is not None:
        resident = _load_resident_delivery(workspace_root, resident_delivery_id)
        if resident is None:
            resident_state = "UNAVAILABLE"
        elif resident["active_resources"] == active_resources:
            resident_state = "ACCEPTED"
        else:
            resident_state = "STALE"

    if resident_state == "ACCEPTED":
        assert resident is not None
        status = "REUSED"
        delivery_id = str(resident_delivery_id)
        payload_sha256 = str(resident["payload_sha256"])
        payload_bytes = int(resident["payload_bytes"])
    else:
        status = "FULL"
        payload_raw = b"".join(
            _semantic_resource_section(metadata, raw) for metadata, raw in current_payloads
        )
        payload_sha256 = _sha256(payload_raw)
        payload_bytes = len(payload_raw)
        delivery_id = _identity(
            _delivery_identity_payload(
                active_resources,
                thinking_mode,
                snapshot.resolution_scope_digest,
                snapshot.resource_reuse_domain_digest,
            )
        )
        delivery_dir = _delivery_root(workspace_root) / delivery_id[len(IDENTITY_PREFIX):]
        manifest = {
            "manifest_contract": CONTEXT_DELIVERY_MANIFEST_CONTRACT,
            "delivery_contract": CONTEXT_DELIVERY_CONTRACT,
            "delivery_id": delivery_id,
            "payload_sha256": payload_sha256,
            "payload_bytes": payload_bytes,
            "active_resources": active_resources,
            "thinking_mode": thinking_mode,
            "resolution_scope_digest": snapshot.resolution_scope_digest,
            "resource_reuse_domain_digest": snapshot.resource_reuse_domain_digest,
        }
        try:
            _atomic_write(delivery_dir / "payload.md", payload_raw)
            _atomic_write(delivery_dir / "manifest.json", _canonical_json_bytes(manifest) + b"\n")
        except OSError as exc:
            raise StandardsError(
                "CONTEXT_DELIVERY_IO_ERROR", f"semantic delivery write failed: {delivery_dir}"
            ) from exc
    payload_name = "payload.md"
    if (
        status == "FULL"
        and accept_delta
        and resident_state == "STALE"
        and resident is not None
        and resident["thinking_mode"] == thinking_mode
        and resident["resource_reuse_domain_digest"] == snapshot.resource_reuse_domain_digest
    ):
        delta_raw = _semantic_delta(
            str(resident_delivery_id), delivery_id, resident["active_resources"], current_payloads
        )
        payload_name = f"delta-{str(resident_delivery_id)[len(IDENTITY_PREFIX):]}.md"
        try:
            _atomic_write(delivery_dir / payload_name, delta_raw)
        except OSError as exc:
            raise StandardsError(
                "CONTEXT_DELIVERY_IO_ERROR", f"semantic delivery write failed: {delivery_dir}"
            ) from exc
        status = "DELTA"
        payload_sha256 = _sha256(delta_raw)
        payload_bytes = len(delta_raw)
    receipt = {
        "command": "load",
        "delivery_contract": CONTEXT_DELIVERY_CONTRACT,
        "status": status,
        "binding_status": full["binding_status"],
        "delivery_id": delivery_id,
        "payload_path": (
            f"tmp/idev-std/d/{delivery_id[len(IDENTITY_PREFIX):]}/{payload_name}"
        ),
        "payload_sha256": payload_sha256,
        "payload_bytes": payload_bytes,
        "resource_count": len(active_resources),
        "session_fingerprint": full["session_fingerprint"],
        "resolution_scope_digest": snapshot.resolution_scope_digest,
        "resource_reuse_domain_digest": snapshot.resource_reuse_domain_digest,
        "resident_state": resident_state,
    }
    _enforce_semantic_receipt_budget(receipt)
    return receipt


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(payload)
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def _path_is_link_or_reparse(path: Path) -> bool:
    if not os.path.lexists(path):
        return False
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise StandardsError("INIT_WORKSPACE_INVALID", f"cannot inspect path: {path}") from exc
    attributes = getattr(metadata, "st_file_attributes", 0)
    return path.is_symlink() or bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def _assert_no_reparse_components(path: Path) -> None:
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        if _path_is_link_or_reparse(current):
            raise StandardsError(
                "INIT_WORKSPACE_INVALID", f"workspace path contains a link or reparse point: {current}"
            )


def _managed_entry_payload(existing: bytes, managed: bytes, path: Path) -> bytes:
    begin_marker = MANAGED_BLOCK_BEGIN.encode("ascii")
    end_marker = MANAGED_BLOCK_END.encode("ascii")
    begin_count = existing.count(begin_marker)
    end_count = existing.count(end_marker)
    if begin_count != end_count or begin_count > 1:
        raise StandardsError(
            "INIT_TARGET_CONFLICT", f"managed markers are incomplete or repeated: {path}"
        )
    managed = managed.strip() + b"\n"
    if begin_count == 0:
        prefix = existing
        if prefix and not prefix.endswith((b"\n", b"\r")):
            prefix += b"\n"
        if prefix and not prefix.endswith((b"\n\n", b"\r\n\r\n")):
            prefix += b"\n"
        return prefix + managed
    begin = existing.index(begin_marker)
    end_start = existing.find(end_marker)
    if end_start < begin:
        raise StandardsError("INIT_TARGET_CONFLICT", f"managed marker order is invalid: {path}")
    end = end_start + len(end_marker)
    return existing[:begin] + managed.rstrip(b"\n") + existing[end:]


def init_workspace(
    workspace: str,
    profiles: Sequence[str],
    agents: Sequence[str] | None,
    standards_root: str | None,
    pin_current_revision: bool,
    apply: bool,
    consumer_mode: bool = False,
    pin_release: bool = False,
    rule_pack: str | None = None,
) -> dict[str, Any]:
    if not workspace or not _is_absolute_any_platform(workspace):
        raise StandardsError(
            "INIT_WORKSPACE_INVALID", "workspace must be an explicit absolute path"
        )
    raw_workspace = Path(workspace)
    _assert_no_reparse_components(raw_workspace)
    try:
        workspace_root = raw_workspace.resolve(strict=True)
    except OSError as exc:
        raise StandardsError("INIT_WORKSPACE_INVALID", f"workspace does not exist: {workspace}") from exc
    if not workspace_root.is_dir() or workspace_root.parent == workspace_root:
        raise StandardsError("INIT_WORKSPACE_INVALID", f"unsafe workspace directory: {workspace_root}")

    root = resolve_standards_root(standards_root)
    revision, dirty, revision_source = _git_identity(root)
    root_role = _git_root_role(root, revision_source)
    if consumer_mode:
        _require_runtime_release(root, revision_source, root_role, dirty)
    validated = validate_catalog(root)
    selected_profiles = list(dict.fromkeys(profiles))
    if rule_pack is None and any(":" in item for item in selected_profiles):
        raise StandardsError(
            "PROFILE_INVALID",
            "init accepts core profiles only unless --rule-pack <name>@<release> names the pack",
        )
    if not selected_profiles:
        raise StandardsError("PROFILE_INVALID", "at least one profile is required")
    pack_pin: dict[str, str] | None = None
    if rule_pack is None:
        expand_profiles(selected_profiles, validated["profiles"], validated["catalog"]["modules"])
    else:
        pack_pin, installed_pack = _installed_rule_pack(
            rule_pack, core=validated, consumer_mode=consumer_mode, exact_root=bool(standards_root),
        )
        foreign = [item for item in selected_profiles if ":" in item and item.split(":", 1)[0] != pack_pin["name"]]
        if foreign:
            raise StandardsError(
                "PROFILE_INVALID", f"profile {foreign[0]} names a rule pack other than {pack_pin['name']}"
            )
        _expand_with_pack(selected_profiles, validated["profiles"], validated["catalog"]["modules"], installed_pack)

    requested_agents = list(dict.fromkeys(agents or ("universal", "claude")))
    selected_agents: list[str] = []
    for requested_agent in requested_agents:
        _, adapter = normalize_agent(validated["catalog"], requested_agent)
        if adapter not in selected_agents:
            selected_agents.append(adapter)

    if apply or pin_current_revision or pin_release:
        if revision_source == "unavailable":
            raise StandardsError(
                "REVISION_UNAVAILABLE",
                "central standards revision is unavailable for initialization"
                + _git_identity_detail(),
            )
        if dirty:
            raise StandardsError(
                "STANDARDS_DIRTY", "central standards checkout is dirty", {"standards_root": str(root)}
            )

    manifest: dict[str, Any] = {
        "$schema": "inhere-dev-standards://workspace-manifest/v1",
        "profiles": selected_profiles,
        "local_context": ["workspace.md"],
        "exceptions": [],
    }
    if pin_current_revision or pin_release:
        manifest["standards_release"] = validated["catalog"]["plugin_version"]
    if pin_current_revision:
        manifest["standards_revision"] = revision
    if pack_pin is not None:
        manifest["rule_pack"] = pack_pin
    validate_workspace_manifest(manifest, root)

    desired: dict[Path, bytes] = {workspace_root / "standards.json": _json_bytes(manifest)}
    workspace_context = workspace_root / "workspace.md"
    if _path_is_link_or_reparse(workspace_context):
        raise StandardsError(
            "INIT_TARGET_CONFLICT", f"local context is a link or reparse point: {workspace_context}"
        )
    if not workspace_context.exists():
        desired[workspace_context] = (
            "# 工作区本地上下文\n\n"
            "> 中央开发规范由 `standards.json` 通过 IDEV-STD 加载；本文件只记录本项目事实。\n\n"
            "## 项目概况\n\n请在此补充项目结构、运行环境和本地约束。\n\n"
            "## 项目索引\n\n"
            "> 整理说明：把工作区下的子仓库按所在目录分组列出，每项一句简短描述，方便快速找到项目；"
            "子仓库增减时同步更新，填写后删除本说明。\n\n"
            "- `<分组目录>/`\n  - `<仓库名>` 一句简短描述\n"
        ).encode("utf-8")
    else:
        if not workspace_context.is_file():
            raise StandardsError("INIT_TARGET_CONFLICT", f"local context is not a regular file: {workspace_context}")
        desired[workspace_context] = workspace_context.read_bytes()

    for agent_adapter in selected_agents:
        adapter_metadata = validated["catalog"]["agent_adapters"][agent_adapter]
        target_name = adapter_metadata["managed_entry"]
        template_relative = adapter_metadata["bootstrap_template"]
        target = workspace_root / target_name
        if _path_is_link_or_reparse(target):
            raise StandardsError("INIT_TARGET_CONFLICT", f"entry target is a link or reparse point: {target}")
        if target.exists() and not target.is_file():
            raise StandardsError("INIT_TARGET_CONFLICT", f"entry target is not a regular file: {target}")
        existing = target.read_bytes() if target.exists() else b""
        template = safe_join(root, template_relative, "CATALOG_INVALID")
        if not template.is_file():
            raise StandardsError("CATALOG_INVALID", f"agent bootstrap template missing: {agent_adapter}")
        managed = template.read_bytes()
        desired[target] = _managed_entry_payload(existing, managed, target)

    manifest_path = workspace_root / "standards.json"
    if _path_is_link_or_reparse(manifest_path):
        raise StandardsError(
            "INIT_TARGET_CONFLICT", f"manifest target is a link or reparse point: {manifest_path}"
        )
    if manifest_path.exists():
        if not manifest_path.is_file():
            raise StandardsError("INIT_TARGET_CONFLICT", f"manifest target is not a regular file: {manifest_path}")
        try:
            current_manifest = read_json(manifest_path, "INIT_TARGET_CONFLICT")
        except StandardsError as exc:
            raise StandardsError("INIT_TARGET_CONFLICT", str(exc)) from exc
        if current_manifest != manifest:
            raise StandardsError(
                "INIT_TARGET_CONFLICT", "existing standards.json differs from requested initialization"
            )
        desired[manifest_path] = manifest_path.read_bytes()

    changed: list[str] = []
    unchanged: list[str] = []
    actions: list[dict[str, str]] = []
    for path, payload in desired.items():
        relative = path.relative_to(workspace_root).as_posix()
        same = path.exists() and path.read_bytes() == payload
        action = "unchanged" if same else ("update" if path.exists() else "create")
        (unchanged if same else changed).append(relative)
        actions.append({"path": relative, "action": action, "sha256": _sha256(payload)})

    if apply:
        for path, payload in desired.items():
            if not path.exists() or path.read_bytes() != payload:
                _atomic_write(path, payload)
    status = "PREVIEW" if not apply else ("APPLIED" if changed else "UNCHANGED")
    return {
        "command": "init",
        "status": status,
        "canonical_identity": canonical_standards_identity("IDEV-STD"),
        "workspace_root": str(workspace_root),
        "standards_root": str(root),
        "standards_revision": revision,
        "standards_identity_source": revision_source,
        "standards_root_role": root_role,
        "consumer_mode": consumer_mode,
        "profiles": selected_profiles,
        "requested_agents": requested_agents,
        "agents": selected_agents,
        "pin_current_revision": pin_current_revision,
        "apply": apply,
        "actions": actions,
        "changed_paths": changed,
        "unchanged_paths": unchanged,
        **({"rule_pack": pack_pin} if pack_pin is not None else {}),
    }


def _pin_manifest_text(raw: str, release: str, revision: str) -> str:
    """Set the release and revision pin in place, keeping the file's formatting.

    Same edit as ``release_flow._pin_manifest_text``; the two are locked
    together by an equivalence test because the Plugin cannot import release_flow.
    """
    text = re.sub(r'("standards_release"\s*:\s*)"[^"]*"', lambda m: m.group(1) + f'"{release}"', raw, count=1)
    if '"standards_revision"' in text:
        text = re.sub(r'("standards_revision"\s*:\s*)"[^"]*"', lambda m: m.group(1) + f'"{revision}"', text, count=1)
    else:
        text = text.replace(
            f'"standards_release": "{release}"', f'"standards_release": "{release}",\n  "standards_revision": "{revision}"', 1
        )
    return text.rstrip("\n") + "\n"


def _render_pin_manifest(raw: str, updates: dict[str, Any]) -> str:
    """Rewrite standards.json as two-space JSON, keeping key order, with updates applied.

    Same output as ``release_flow._render_manifest_json`` (equivalence-tested).
    """
    manifest = json.loads(raw)
    for key, value in updates.items():
        if value is None:
            manifest.pop(key, None)
        else:
            manifest[key] = value
    return json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"


def pin_workspace(
    workspace: str,
    standards_root: str | None,
    release: str | None,
    expected_revision: str | None,
    profiles: Sequence[str] | None,
    rule_pack: str | None,
    apply: bool,
) -> dict[str, Any]:
    """Rewrite the pin of an already bound workspace to the release executing this code.

    The release that runs this is the pin target, so the Locator must have
    selected it (migration-target mode) and it must itself be a clean,
    detached, self-contained runtime release. It never dispatches by the
    workspace's old pin. ``profiles`` replace the pack profiles when any is
    namespaced and the core profiles when any is not; a category not named is
    kept.
    """
    if not workspace or not _is_absolute_any_platform(workspace):
        raise StandardsError("INIT_WORKSPACE_INVALID", "workspace must be an explicit absolute path")
    raw_workspace = Path(workspace)
    _assert_no_reparse_components(raw_workspace)
    try:
        workspace_root = raw_workspace.resolve(strict=True)
    except OSError as exc:
        raise StandardsError("INIT_WORKSPACE_INVALID", f"workspace does not exist: {workspace}") from exc
    manifest_path = workspace_root / "standards.json"
    if _path_is_link_or_reparse(manifest_path):
        raise StandardsError("INIT_TARGET_CONFLICT", f"manifest target is a link or reparse point: {manifest_path}")
    if not manifest_path.is_file():
        raise StandardsError("WORKSPACE_NOT_BOUND", f"pin needs an existing standards.json: {manifest_path}")

    root = _require_consumer_resolver_origin(standards_root)
    revision, dirty, revision_source = _git_identity(root)
    root_role = _git_root_role(root, revision_source)
    _require_runtime_release(root, revision_source, root_role, dirty)
    validated = validate_catalog(root)
    catalog = validated["catalog"]
    running_release = catalog["plugin_version"]

    raw = manifest_path.read_bytes().decode("utf-8")
    try:
        current = json.loads(raw)
    except ValueError as exc:
        raise StandardsError("WORKSPACE_MANIFEST_INVALID", f"standards.json is not valid JSON: {exc}") from exc
    if not isinstance(current, dict):
        raise StandardsError("WORKSPACE_MANIFEST_INVALID", "standards.json must be a JSON object")
    validate_workspace_manifest(current, root)

    if release is not None and release != running_release:
        raise StandardsError(
            "STANDARDS_RUNTIME_VERSION_MISMATCH",
            f"pin target {release} is not the executing runtime release {running_release}",
        )
    if expected_revision is not None:
        if release is None:
            raise StandardsError("SESSION_VERIFICATION_INVALID", "--expected-revision needs --release")
        if expected_revision != revision:
            raise StandardsError(
                "SESSION_FINGERPRINT_CHANGED",
                f"expected runtime revision {expected_revision}, executing {revision}",
            )
    if apply and release is not None and expected_revision is None:
        raise StandardsError("SESSION_VERIFICATION_INVALID", "pin --apply requires --expected-revision from preview")
    if release is None and (
        current.get("standards_release") != running_release or current.get("standards_revision") != revision
    ):
        # The profiles and pack are validated by the executing release, so it
        # must also be the one that will load them.
        raise StandardsError(
            "STANDARDS_RUNTIME_VERSION_MISMATCH",
            f"without --release the workspace pin must already be {running_release}@{revision}",
        )

    target_release = running_release if release is not None else current.get("standards_release")
    target_revision = revision if release is not None else current.get("standards_revision")

    new_profiles = list(current["profiles"])
    if profiles:
        requested = list(dict.fromkeys(profiles))
        core_requested = [item for item in requested if ":" not in item]
        pack_requested = [item for item in requested if ":" in item]
        kept_core = [item for item in current["profiles"] if ":" not in item]
        kept_pack = [item for item in current["profiles"] if ":" in item]
        new_profiles = (core_requested or kept_core) + (pack_requested or kept_pack)
    new_pack = current.get("rule_pack")
    if rule_pack is not None:
        new_pack, _ = _installed_rule_pack(
            rule_pack, core=validated, consumer_mode=True, exact_root=bool(standards_root),
        )
    target: dict[str, Any] = {
        **current, "profiles": new_profiles,
        "standards_release": target_release, "standards_revision": target_revision,
    }
    if new_pack is not None:
        target["rule_pack"] = new_pack
    validate_workspace_manifest(target, root)
    loaded_pack, _ = _load_rule_pack(
        target, core=validated, consumer_mode=True, mutating=True, exact_root=bool(standards_root),
    )
    _expand_with_pack(new_profiles, validated["profiles"], catalog["modules"], loaded_pack)

    extended = profiles or rule_pack is not None
    if extended:
        updates: dict[str, Any] = {"rule_pack": new_pack, "profiles": new_profiles}
        if release is not None:
            updates = {"standards_release": target_release, "standards_revision": target_revision, **updates}
        # An unchanged manifest keeps its bytes, as release_flow adopt does.
        manifest_text = raw if target == current else _render_pin_manifest(raw, updates)
    elif release is not None and '"standards_release"' in raw:
        manifest_text = _pin_manifest_text(raw, target_release, target_revision)
    elif release is not None:
        manifest_text = _render_pin_manifest(
            raw, {"standards_release": target_release, "standards_revision": target_revision}
        )
    else:
        manifest_text = raw
    desired: dict[Path, bytes] = {manifest_path: manifest_text.encode("utf-8")}

    blocks: dict[str, str] = {}
    for adapter, metadata in sorted(catalog["agent_adapters"].items()):
        target_name = metadata["managed_entry"]
        entry = workspace_root / target_name
        if _path_is_link_or_reparse(entry) or (entry.exists() and not entry.is_file()):
            raise StandardsError("INIT_TARGET_CONFLICT", f"managed entry is not a regular file: {entry}")
        if not entry.exists():
            blocks[target_name] = "SKIPPED_ABSENT"
            continue
        existing = entry.read_bytes()
        if MANAGED_BLOCK_BEGIN.encode("ascii") not in existing and MANAGED_BLOCK_END.encode("ascii") not in existing:
            blocks[target_name] = "SKIPPED_NO_BLOCK"
            continue
        template = safe_join(root, metadata["bootstrap_template"], "CATALOG_INVALID").read_bytes()
        stripped = template.strip()
        if not (
            stripped.startswith(MANAGED_BLOCK_BEGIN.encode("ascii"))
            and stripped.endswith(MANAGED_BLOCK_END.encode("ascii"))
            and stripped.count(MANAGED_BLOCK_BEGIN.encode("ascii")) == 1
        ):
            raise StandardsError(
                "CATALOG_INVALID", f"release template is not exactly one managed block: {metadata['bootstrap_template']}"
            )
        rendered = _managed_entry_payload(existing, template, entry)
        blocks[target_name] = "UNCHANGED" if rendered == existing else "UPDATE"
        desired[entry] = rendered

    actions: list[dict[str, str]] = []
    changed: list[str] = []
    for path, payload in desired.items():
        relative = path.relative_to(workspace_root).as_posix()
        same = path.read_bytes() == payload
        actions.append({"path": relative, "action": "unchanged" if same else "update", "sha256": _sha256(payload)})
        if not same:
            changed.append(relative)

    originals = {path: path.read_bytes() for path in desired}
    if apply and changed:
        try:
            for path, payload in desired.items():
                if originals[path] != payload:
                    _atomic_write(path, payload)
        except BaseException:
            for path, before in originals.items():
                if path.read_bytes() != before:
                    _atomic_write(path, before)
            raise
    status = "PREVIEW" if not apply else ("APPLIED" if changed else "UNCHANGED")
    return {
        "command": "pin",
        "status": status,
        "workspace_root": str(workspace_root),
        "standards_root": str(root),
        "standards_release": running_release,
        "standards_revision": revision,
        "expected_revision": revision,
        "apply": apply,
        "before": {
            "standards_release": current.get("standards_release"),
            "standards_revision": current.get("standards_revision"),
            "profiles": current["profiles"],
            "rule_pack": current.get("rule_pack"),
        },
        "after": {
            "standards_release": target_release,
            "standards_revision": target_revision,
            "profiles": new_profiles,
            "rule_pack": new_pack,
        },
        "managed_blocks": blocks,
        "actions": actions,
        "changed_paths": changed,
    }


def render_workspace(result: dict[str, Any], output: Path) -> dict[str, Any]:
    workspace_root = Path(result["workspace_root"]).resolve(strict=False)
    output = output.resolve(strict=False)
    try:
        output.relative_to(workspace_root)
    except ValueError as exc:
        raise StandardsError("UNSAFE_PATH", f"render output must be inside workspace: {output}") from exc
    if output.exists() and not output.read_text(encoding="utf-8-sig").startswith(MANAGED_RENDER_MARKER):
        raise StandardsError("RENDER_TARGET_UNMANAGED", f"refusing to overwrite unmanaged file: {output}")
    root = Path(result["standards_root"])
    body_parts = [safe_join(root, relative).read_text(encoding="utf-8-sig").rstrip() for relative in result["required_rule_files"]]
    body = "\n\n".join(body_parts) + "\n"
    content_hash = _sha256(body.encode("utf-8"))
    header = "\n".join([
        MANAGED_RENDER_MARKER,
        "<!-- generator: inhere-dev-standards -->",
        f"<!-- standards-version: {result['standards_version']} -->",
        f"<!-- standards-revision: {result['standards_revision']} -->",
        f"<!-- profiles: {','.join(result['profiles'])} -->",
        f"<!-- modules: {','.join(result['modules'])} -->",
        f"<!-- content-sha256: {content_hash} -->",
        "",
    ])
    payload = (header + body).encode("utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, prefix=output.name + ".", suffix=".tmp", delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(payload)
    os.replace(temporary, output)
    return {"command": "render", "output": str(output), "content_sha256": content_hash, "session_fingerprint": result["session_fingerprint"]}


def audit_root(root: Path) -> dict[str, Any]:
    root = root.resolve(strict=False)
    if not root.is_dir():
        raise StandardsError("UNSAFE_PATH", f"audit root is not a directory: {root}")
    legacy_names = {"std-arch-rules.md", "std-rules.md", "std-go-rules.md"}
    legacy_files: list[str] = []
    old_references: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*"), key=str):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            path.resolve(strict=False).relative_to(root)
        except ValueError:
            continue
        if path.name in legacy_names:
            legacy_files.append(str(path))
        if path.name in {"AGENTS.md", "CLAUDE.md"}:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
            names = sorted(name for name in legacy_names if name in text)
            if names:
                old_references.append({"path": str(path), "legacy_names": names})
    return {"command": "audit", "root": str(root), "legacy_files": legacy_files, "legacy_references": old_references, "warnings": [], "warning_count": len(legacy_files) + len(old_references)}


def doctor(root_arg: str | None, consumer_mode: bool = False) -> dict[str, Any]:
    checks: list[dict[str, str]] = []
    root_role = "unavailable"
    identity_source = "unavailable"
    revision = "unavailable"
    dirty = False
    checks.append({"name": "python", "status": "PASS" if sys.version_info >= (3, 11) else "FAIL", "detail": sys.version.split()[0]})
    try:
        root = resolve_standards_root(root_arg)
        checks.append({"name": "standards_root", "status": "PASS", "detail": str(root)})
        validate_catalog(root)
        checks.append({"name": "catalog", "status": "PASS", "detail": str(root / "standards-catalog.json")})
        revision, dirty, identity_source = _git_identity(root)
        root_role = _git_root_role(root, identity_source)
        checks.append({
            "name": "revision_provenance",
            "status": "PASS" if identity_source == "git" else ("FAIL" if consumer_mode else "WARN"),
            "detail": f"source={identity_source}; revision={revision}" + _git_identity_detail(),
        })
        checks.append({
            "name": "standards_root_role",
            "status": "PASS" if not consumer_mode or root_role == "runtime-release" else "FAIL",
            "detail": root_role,
        })
        checks.append({
            "name": "standards_clean",
            "status": "PASS" if not dirty else ("FAIL" if consumer_mode else "WARN"),
            "detail": str(not dirty).lower(),
        })
    except StandardsError as exc:
        checks.append({"name": "standards_root_or_catalog", "status": "FAIL", "detail": f"{exc.code}: {exc}"})
    return {
        "command": "doctor",
        "status": "FAIL" if any(item["status"] == "FAIL" for item in checks) else "PASS",
        "consumer_mode": consumer_mode,
        "standards_identity_source": identity_source,
        "standards_root_role": root_role,
        "standards_revision": revision,
        "standards_dirty": dirty,
        "checks": checks,
        "stable_error_codes": sorted(STABLE_ERROR_CODES),
    }


def _add_resolution_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--workspace", help="workspace root or a path below it")
    parser.add_argument("--task", action="append", help="task class; repeat or use comma/plus separated values")
    parser.add_argument("--standards-root", help="absolute Plugin root")
    parser.add_argument("--releases-root", help="absolute IDEV-STD runtime collection root")
    parser.add_argument("--release", help="explicit strict SemVer runtime for supported unbound commands")
    parser.add_argument("--expected-fingerprint")
    parser.add_argument("--agent", default="codex", help="agent name or canonical adapter ID")
    parser.add_argument("--mutating", action="store_true", help="declare side effects when task class alone is insufficient")
    parser.add_argument("--consumer-mode", action="store_true", help="require a detached clean runtime release root")


class _CliParser(argparse.ArgumentParser):
    """Argument parser whose unknown-argument error names the task flag.

    Agents guessing a flag such as ``--task-class`` otherwise reach for
    ``--help``; one corrective line ends that loop without changing the exit code.
    """

    def error(self, message: str) -> NoReturn:
        if "unrecognized arguments" in message:
            message += (
                "\nhint: pass work classes as --task <class> (repeatable): "
                + ", ".join(item for item in TASK_CLASS_ORDER if item not in INTERNAL_TASK_CLASSES)
            )
        super().error(message)


def build_parser() -> argparse.ArgumentParser:
    parser = _CliParser(prog="standards", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="initialize a workspace binding safely (dry-run by default)")
    init.add_argument("--workspace", required=True, help="existing absolute workspace root")
    init.add_argument("--profile", action="append", required=True, help="central profile ID; repeat as needed")
    init.add_argument("--agent", action="append", help="agent name or canonical adapter ID; default: universal and claude")
    init.add_argument("--standards-root", help="absolute Plugin root")
    init.add_argument("--releases-root", help="absolute IDEV-STD runtime collection root")
    init.add_argument("--release", help="strict SemVer runtime selected from the collection root")
    init.add_argument(
        "--expected-revision",
        help="preview-selected 40-hex Git revision required by collection apply",
    )
    init.add_argument(
        "--pin-current-revision", action="store_true",
        help="pin the exact revision and its release version in standards.json",
    )
    init.add_argument(
        "--pin-release", action="store_true",
        help="pin only the human-readable release version in standards.json",
    )
    init.add_argument(
        "--rule-pack", metavar="NAME@RELEASE",
        help="installed rule pack to pin; allows <name>:<profile> profiles",
    )
    init.add_argument(
        "--migration-target", action="store_true",
        help="select --release as a migration target; it need not equal the workspace pin",
    )
    init.add_argument("--apply", action="store_true", help="apply the previewed workspace writes")
    init.add_argument("--consumer-mode", action="store_true", help="require a detached clean runtime release root")
    pin = sub.add_parser("pin", help="rewrite the pin of a bound workspace to this runtime release (preview by default)")
    pin.add_argument("--workspace", required=True, help="existing absolute workspace root holding standards.json")
    pin.add_argument("--standards-root", help="absolute Plugin root of the executing runtime release")
    pin.add_argument("--releases-root", help="absolute IDEV-STD runtime collection root, used to find rule packs")
    pin.add_argument("--release", help="strict SemVer of the executing runtime release to pin")
    pin.add_argument("--expected-revision", help="runtime revision from preview; required by --apply with --release")
    pin.add_argument(
        "--profile", action="append",
        help="replace the pack profiles (namespaced) or the core profiles (plain); repeat as needed",
    )
    pin.add_argument("--rule-pack", metavar="NAME@RELEASE", help="installed rule pack to pin")
    pin.add_argument("--apply", action="store_true", help="apply the previewed workspace writes")
    pin.add_argument("--consumer-mode", action="store_true", help="accepted for symmetry; pin always requires a runtime release")
    pack_diff_parser = sub.add_parser("pack-diff", help="compare two installed rule pack directories (read only)")
    pack_diff_parser.add_argument("--from", dest="from_dir", required=True, help="absolute rule pack directory (older)")
    pack_diff_parser.add_argument("--to", dest="to_dir", required=True, help="absolute rule pack directory (newer)")
    pack_diff_parser.add_argument("--standards-root", help="absolute Plugin root whose core the packs are read against")
    shims = sub.add_parser("skill-shims", help="preview or manage the Universal Loader discovery shim")
    shim_sub = shims.add_subparsers(dest="skill_shim_operation", required=True)
    for operation in ("preview", "install", "verify", "uninstall"):
        shim = shim_sub.add_parser(operation)
        shim.add_argument("--scope", required=True, choices=("workspace", "user"))
        shim.add_argument(
            "--adapter", choices=("universal", "claude"), default="universal",
            help="discovery layout: universal .agents/skills or claude .claude/skills",
        )
        shim.add_argument("--workspace", help="absolute workspace root; required for workspace scope")
        shim.add_argument("--target", help="explicit absolute user-scope target")
        shim.add_argument("--standards-root", help="absolute Plugin root")
        shim.add_argument("--releases-root", help="absolute IDEV-STD runtime collection root")
        shim.add_argument("--release", help="strict SemVer runtime for user-scope selection")
        if operation in {"install", "uninstall"}:
            shim.add_argument("--apply", action="store_true", help="apply the previewed mutation")
    probe = sub.add_parser("probe", help="probe optional IDEV-STD workspace binding")
    probe.add_argument("--workspace", help="workspace root or a path below it")
    probe.add_argument("--standards-root", help="absolute Plugin root")
    probe.add_argument("--releases-root", help="absolute IDEV-STD runtime collection root")
    probe.add_argument("--release", help="explicit strict SemVer runtime")
    probe.add_argument("--require-bound", action="store_true", help="fail when the workspace is unbound")
    resolve = sub.add_parser("resolve", help="resolve effective standards for a workspace")
    _add_resolution_args(resolve)
    resolve.add_argument("--format", choices=("json", "text"), default="json")
    resolve.add_argument("--response", default="full", help="response projection: full, agent, or verify")
    resolve.add_argument("--expected-scope-digest")
    resolve.add_argument(
        "--thinking-mode", choices=("rigorous", "exploratory"), default="rigorous",
        help="accepted for symmetry with load; resolve output does not depend on it",
    )
    resolve.add_argument(
        "--bootstrap-source", action="store_true",
        help="consumer intent that tolerates a clean-provenance source checkout for "
             "read-only tasks until the first runtime release is promoted",
    )
    load = sub.add_parser(
        "load", help="resolve, verify every required resource, and emit one semantic payload"
    )
    _add_resolution_args(load)
    load.add_argument(
        "--bootstrap-source", action="store_true",
        help="consumer intent that tolerates a clean-provenance source checkout for "
             "read-only tasks until the first runtime release is promoted",
    )
    load.add_argument(
        "--delivery", choices=("semantic",), default="semantic",
        help="single-payload semantic delivery (the only delivery mode)",
    )
    load.add_argument("--resident-delivery-id")
    load.add_argument(
        "--accept-delta", action="store_true",
        help="allow a DELTA receipt against the resident delivery on a same-domain task change",
    )
    load.add_argument(
        "--thinking-mode", choices=("rigorous", "exploratory"), default="rigorous"
    )
    validate = sub.add_parser("validate", help="validate the central catalog or a workspace")
    validate.add_argument("--catalog", nargs="?", const=str(PLUGIN_ROOT), help="Plugin root to validate")
    validate.add_argument("--rule-pack", help="rule pack directory to validate against this runtime")
    _add_resolution_args(validate)
    render = sub.add_parser("render", help="render managed compatibility rules")
    _add_resolution_args(render)
    render.add_argument("--output", required=True)
    audit = sub.add_parser("audit", help="audit a root for legacy copies and references")
    audit.add_argument("--root", required=True)
    doctor_parser = sub.add_parser("doctor", help="check runtime and central standards health")
    doctor_parser.add_argument("--standards-root")
    doctor_parser.add_argument("--releases-root")
    doctor_parser.add_argument("--workspace")
    doctor_parser.add_argument("--release")
    doctor_parser.add_argument("--consumer", action="store_true", help="require a detached clean runtime release root")
    pickup = sub.add_parser("pickup-status", help="diagnose layered runtime pickup without mutation")
    pickup.add_argument("--expected-release", required=True)
    pickup.add_argument("--adapter", required=True, choices=sorted(runtime_pickup.REQUIRED))
    pickup.add_argument("--layers", required=True, type=Path)
    return parser


def _text_result(result: dict[str, Any]) -> str:
    return "\n".join([
        f"standards {result['standards_version']} ({result['standards_revision']})",
        f"root role: {result['standards_root_role']}",
        f"consumer mode: {str(result['consumer_mode']).lower()}",
        f"agent: {result['requested_agent']} -> {result['agent_adapter']}",
        f"workspace: {result['workspace_root']}",
        f"tasks: {', '.join(result['task_classes'])}",
        f"profiles: {', '.join(result['profiles'])}",
        f"modules: {', '.join(result['modules'])}",
        f"fingerprint: {result['session_fingerprint']}",
    ])


def _collection_dispatch_applicable(args: argparse.Namespace) -> bool:
    if args.command in {"audit", "pickup-status"}:
        return False
    # pin runs from the release it pins to. That release is chosen by the
    # caller through the Locator's migration-target mode and checks itself
    # (_require_runtime_release), so the workspace's old pin must not route it.
    if args.command in {"pin", "pack-diff"}:
        return False
    # User-scope shims belong to the user, not to a workspace. The caller has
    # already chosen the release through its own Locator, so the working
    # directory's pin must not re-route (or reject) the shim content.
    if args.command == "skill-shims" and getattr(args, "scope", None) == "user":
        return False
    if (
        args.command == "validate"
        and (args.catalog is not None or getattr(args, "rule_pack", None))
        and args.workspace is None
    ):
        return False
    collection_requested = bool(
        getattr(args, "releases_root", None)
        or getattr(args, "release", None)
        or os.environ.get(runtime_locator.RELEASES_ROOT_ENV)
    )
    # Exact-only maintenance remains the compatibility path unless callers
    # explicitly combine it with a collection input, which the Locator rejects.
    return collection_requested


def _without_options(argv: Sequence[str], names: set[str]) -> list[str]:
    result: list[str] = []
    index = 0
    while index < len(argv):
        item = argv[index]
        matched = next((name for name in names if item == name or item.startswith(name + "=")), None)
        if matched is None:
            result.append(item)
            index += 1
            continue
        index += 1
        if item == matched and index < len(argv):
            index += 1
    return result


def _target_argv(
    raw_argv: Sequence[str], args: argparse.Namespace, selected: runtime_locator.SelectedRuntime
) -> list[str]:
    removed = {"--releases-root", "--release", "--expected-revision", "--standards-root"}
    if args.command == "doctor":
        removed.add("--workspace")
    projected = _without_options(raw_argv, removed)
    projected.extend(["--standards-root", selected.plugin_root])
    return projected


def _effective_releases_root(args: argparse.Namespace) -> str | None:
    """The releases root this invocation resolved from, as an absolute path.

    Rule packs are located only through ``IDEV_STD_RELEASES_ROOT``; the
    dispatch paths below export the value so a target Resolver, which never
    sees ``--releases-root``, still finds ``<root>/packs``.
    """
    value = getattr(args, "releases_root", None) or os.environ.get(runtime_locator.RELEASES_ROOT_ENV)
    return str(Path(value).resolve()) if value else None


def _dispatch_collection_target(
    raw_argv: Sequence[str], args: argparse.Namespace
) -> int | None:
    migration_target = bool(getattr(args, "migration_target", False))
    if migration_target:
        marker = os.environ.get(runtime_locator.DISPATCH_MARKER_ENV)
        if (
            marker
            and args.standards_root
            and Path(marker).resolve(strict=False) == Path(args.standards_root).resolve(strict=False)
        ):
            # Already dispatched to the migration target; this process is the
            # target and validates its own root as a runtime release.
            releases_root = _effective_releases_root(args)
            if releases_root:
                os.environ[runtime_locator.RELEASES_ROOT_ENV] = releases_root
            return None
        if not args.release or args.standards_root:
            raise StandardsError(
                "STANDARDS_SELECTION_CONFLICT",
                "--migration-target requires --release and excludes --standards-root",
            )
    if not _collection_dispatch_applicable(args):
        return None
    if args.command == "probe" and not args.release and not args.standards_root:
        binding = locate_workspace_binding(args.workspace)
        if binding["binding_status"] == "UNBOUND":
            if args.require_bound:
                raise StandardsError(
                    "WORKSPACE_NOT_BOUND",
                    f"IDEV-STD binding is required but no standards.json was found from "
                    f"{binding['workspace_search_start']}",
                )
            result = {
                "command": "probe",
                "binding_status": "UNBOUND",
                "action": "BASELINE",
                "workspace_search_start": str(binding["workspace_search_start"]),
                "workspace_root": str(binding["workspace_root"]),
                "manifest_path": None,
                "managed_entry_files": [],
            }
            try:
                validate_instance(
                    result,
                    PLUGIN_ROOT / "schemas" / "workspace-probe-output.schema.json",
                    instance_name="workspace_probe_output",
                )
            except SchemaValidationError as exc:
                raise StandardsError("WORKSPACE_PROBE_OUTPUT_INVALID", str(exc)) from exc
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
            return 0
    if (
        args.command in {"resolve", "load"}
        and not args.release
        and not args.standards_root
        and locate_workspace_binding(getattr(args, "workspace", None))["binding_status"] == "UNBOUND"
    ):
        # No pin means there is no other revision to dispatch to. The release
        # that was invoked is the one to answer with, so run it in process and
        # let the baseline branch decide what it delivers. A caller that wants
        # a specific runtime still passes --release.
        return None
    if args.command == "init" and args.apply and not args.expected_revision:
        raise StandardsError(
            "SESSION_VERIFICATION_INVALID",
            "collection init --apply requires --expected-revision from preview",
        )
    try:
        selected = runtime_locator.RuntimeLocator.resolve(
            getattr(args, "workspace", None),
            explicit_plugin_root=getattr(args, "standards_root", None),
            releases_root=getattr(args, "releases_root", None),
            requested_release=getattr(args, "release", None),
            expected_revision=getattr(args, "expected_revision", None),
            entry_mode="universal",
            command_mode=args.command,
            migration_target=migration_target,
        )
    except runtime_locator.LocatorError as exc:
        raise StandardsError(exc.code, str(exc), exc.resolved_paths) from exc
    releases_root = _effective_releases_root(args)
    if not selected.dispatch_required:
        args.standards_root = selected.plugin_root
        if releases_root:
            os.environ[runtime_locator.RELEASES_ROOT_ENV] = releases_root
        return None
    environment = os.environ.copy()
    environment[runtime_locator.DISPATCH_MARKER_ENV] = selected.plugin_root
    if releases_root:
        environment[runtime_locator.RELEASES_ROOT_ENV] = releases_root
    completed = subprocess.run(
        [sys.executable, selected.resolver_path, *_target_argv(raw_argv, args, selected)],
        env=environment,
        check=False,
    )
    return completed.returncode


def main(argv: Sequence[str] | None = None) -> int:
    raw_argv = list(argv) if argv is not None else sys.argv[1:]
    args = build_parser().parse_args(raw_argv)
    try:
        if args.command == "init" and getattr(args, "migration_target", False):
            # A migration target is never an arbitrary checkout: it always gets
            # the clean, detached, self-contained check of consumer mode, even
            # when the caller forgot the flag.
            args.consumer_mode = True
        _preflight_task_argument_shape(getattr(args, "task", None))
        dispatched = _dispatch_collection_target(raw_argv, args)
        if dispatched is not None:
            return dispatched
        consumer_requested = bool(
            getattr(args, "consumer_mode", False)
            or getattr(args, "bootstrap_source", False)
            or (args.command == "doctor" and getattr(args, "consumer", False))
            or (
                args.command == "skill-shims"
                and (
                    getattr(args, "apply", False)
                    or getattr(args, "skill_shim_operation", None) == "verify"
                )
            )
        )
        if consumer_requested:
            selected_root = (
                args.catalog
                if args.command == "validate" and args.catalog is not None and args.workspace is None
                else getattr(args, "standards_root", None)
            )
            _require_consumer_resolver_origin(selected_root)
        if args.command == "init":
            result = init_workspace(
                args.workspace,
                args.profile,
                args.agent,
                args.standards_root,
                args.pin_current_revision,
                args.apply,
                args.consumer_mode,
                pin_release=getattr(args, "pin_release", False),
                rule_pack=getattr(args, "rule_pack", None),
            )
        elif args.command == "pack-diff":
            result = pack_diff(args.from_dir, args.to_dir, args.standards_root)
        elif args.command == "pin":
            if args.releases_root:
                releases_root = Path(args.releases_root)
                if not releases_root.is_absolute():
                    raise StandardsError(
                        "STANDARDS_RELEASES_ROOT_MISSING", f"releases root must be absolute: {args.releases_root}"
                    )
                os.environ[runtime_locator.RELEASES_ROOT_ENV] = str(releases_root.resolve())
            result = pin_workspace(
                args.workspace, args.standards_root, args.release, args.expected_revision,
                args.profile, args.rule_pack, args.apply,
            )
        elif args.command == "skill-shims":
            root = resolve_standards_root(args.standards_root)
            revision, dirty, revision_source = _git_identity(root)
            root_role = _git_root_role(root, revision_source)
            catalog = validate_catalog(root)["catalog"]
            try:
                result = universal_skill_shims.manage(
                    args.skill_shim_operation,
                    args.scope,
                    args.workspace,
                    args.target,
                    root,
                    catalog["plugin_version"],
                    root_role,
                    dirty,
                    getattr(args, "apply", False),
                    adapter=getattr(args, "adapter", universal_skill_shims.DEFAULT_ADAPTER),
                )
            except universal_skill_shims.SkillShimError as exc:
                raise StandardsError(exc.code, str(exc), exc.resolved_paths) from exc
            except OSError as exc:
                raise StandardsError(
                    "SKILL_SHIM_IO_ERROR",
                    str(exc),
                    {"target": str(getattr(args, "target", "") or "")},
                ) from exc
        elif args.command == "probe":
            result = probe_workspace(args.workspace, args.standards_root, args.require_bound)
        elif args.command == "resolve":
            if args.format == "text" and args.response != "full":
                raise StandardsError(
                    "SESSION_VERIFICATION_INVALID", "text format is only supported for the full response"
                )
            result = resolve_workspace_response(
                args.workspace,
                args.task,
                args.standards_root,
                args.expected_fingerprint,
                args.mutating,
                args.consumer_mode,
                args.agent,
                args.response,
                args.expected_scope_digest,
                bootstrap_source=getattr(args, "bootstrap_source", False),
            )
            if args.format == "text":
                print(_text_result(result))
                return 0
        elif args.command == "load":
            result = load_semantic_delivery(
                args.workspace,
                args.task,
                args.standards_root,
                args.expected_fingerprint,
                args.mutating,
                args.consumer_mode,
                args.agent,
                bootstrap_source=getattr(args, "bootstrap_source", False),
                resident_delivery_id=args.resident_delivery_id,
                thinking_mode=args.thinking_mode,
                accept_delta=args.accept_delta,
            )
        elif args.command == "validate" and args.rule_pack:
            # Content check only: no Git identity, no workspace, no dispatch.
            root = resolve_standards_root(args.standards_root)
            revision, dirty, revision_source = _git_identity(root)
            root_role = _git_root_role(root, revision_source)
            if args.consumer_mode:
                _require_runtime_release(root, revision_source, root_role, dirty)
            validated = validate_catalog(root)
            pack_dir = Path(args.rule_pack).resolve(strict=False)
            result = {
                "command": "validate", "rule_pack": str(pack_dir),
                "core_release": validated["catalog"]["plugin_version"], "standards_revision": revision,
            }
            try:
                pack = _read_rule_pack_dir(pack_dir, core=validated)
                merged = _merge_rule_pack(validated["rules"], pack)
            except StandardsError as exc:
                if exc.code not in {"RULE_PACK_INVALID", "RULE_PACK_CORE_TOO_OLD"}:
                    raise
                result.update(status="FAIL", errors=[{"code": exc.code, "message": str(exc)}])
                print(json.dumps(result, ensure_ascii=False, sort_keys=True))
                return 2
            result.update(
                status="PASS", errors=[], pack=pack.name, version=pack.release,
                module_count=len(pack.modules), rule_count=len(merged),
            )
        elif args.command == "validate":
            if args.catalog is not None and args.workspace is None:
                catalog_arg = str(Path(args.catalog).resolve(strict=False))
                root = resolve_standards_root(catalog_arg)
                revision, dirty, revision_source = _git_identity(root)
                root_role = _git_root_role(root, revision_source)
                if args.consumer_mode:
                    _require_runtime_release(root, revision_source, root_role, dirty)
                validated = validate_catalog(root)
                result = {
                    "command": "validate", "status": "PASS", "standards_root": str(root),
                    "standards_revision": revision, "standards_dirty": dirty,
                    "standards_identity_source": revision_source,
                    "standards_root_role": root_role, "consumer_mode": args.consumer_mode,
                    "module_count": len(validated["catalog"]["modules"]),
                    "profile_count": len(validated["profiles"]),
                    "rule_count": len(validated["rules"]),
                    "warnings": validated.get("warnings", []),
                }
            else:
                resolved = resolve_workspace(args.workspace, args.task, args.standards_root, args.expected_fingerprint, args.mutating, args.consumer_mode, args.agent)
                result = {"command": "validate", "status": "PASS", **resolved}
        elif args.command == "render":
            resolved = resolve_workspace(args.workspace, args.task, args.standards_root, args.expected_fingerprint, True, args.consumer_mode, args.agent)
            result = render_workspace(resolved, Path(args.output))
        elif args.command == "audit":
            result = audit_root(Path(args.root))
        elif args.command == "pickup-status":
            try:
                # The shared Resolver entry must consume the same strict JCS-safe
                # parser as the direct runtime-pickup CLI.  A parallel json.loads
                # seam previously admitted NaN/Infinity and mapped invalid UTF-8
                # to a different error code.
                raw_layers = runtime_pickup.strict_json_loads(args.layers.read_bytes())
                if not isinstance(raw_layers, list):
                    raise ValueError("layers root must be an array")
                result = runtime_pickup.pickup_status(
                    expected_release=args.expected_release,
                    adapter=args.adapter,
                    layers=raw_layers,
                )
                _validate_consolidated_schema(
                    result,
                    PLUGIN_ROOT / "schemas" / "runtime-pickup-output.schema.json",
                    "runtime_pickup_output",
                )
            except runtime_pickup.PickupError as exc:
                raise StandardsError(exc.code, str(exc)) from exc
            except SchemaValidationError as exc:
                raise StandardsError("RUNTIME_PICKUP_OUTPUT_INVALID", str(exc)) from exc
            except ValueError as exc:
                raise StandardsError("RUNTIME_PICKUP_INPUT_INVALID", str(exc)) from exc
            print(json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
            return int(result["exit_code"])
        else:
            result = doctor(args.standards_root, args.consumer)
            if result["status"] != "PASS":
                print(json.dumps(result, ensure_ascii=False, sort_keys=True))
                return 2
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except StandardsError as exc:
        error = {"code": exc.code, "message": str(exc), "resolved_paths": exc.resolved_paths}
        print(json.dumps(error, ensure_ascii=False, sort_keys=True))
        return 2
    except (OSError, UnicodeError) as exc:
        print(json.dumps({"code": "SCAN_IO_ERROR", "message": str(exc), "resolved_paths": {}}, ensure_ascii=False, sort_keys=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())
