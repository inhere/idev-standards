#!/usr/bin/env python3
"""Validate repository-wide contracts without third-party dependencies."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from schema_validator import SchemaValidationError, validate_instance
from validate_semantic_contracts import validate_semantic_contracts
import context_budget


RULE_HEADING = re.compile(r"^#{1,6}\s+((?:SR|GR|JR|FR|PR)\d+(?:\.\d+)?)\b")
SKILL_ROUTE = re.compile(r"\$(inhere-[a-z0-9-]+)")
MARKDOWN_LINK = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")
SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
RELEASE_TAG = re.compile(
    r"^v(?P<version>(?:0|[1-9]\d*)\."
    r"(?:0|[1-9]\d*)\."
    r"(?:0|[1-9]\d*)"
    r"(?:-(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)(?:\."
    r"(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*))*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?)$"
)
GENERATED_HEADER = re.compile(r"^<!--\s*([a-z0-9-]+):\s*(.*?)\s*-->$")
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"(?i)\b(?:api[_-]?key|access[_-]?key|secret(?:[_-]?key)?|token|password)\b\s*[:=]\s*['\"]?[A-Za-z0-9_+/=-]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
)
USER_ABSOLUTE_PATH = re.compile(r"(?i)\b[A-Z]:\\Users\\(?!<|\{\{|example\b)[^\\\s]+\\")
MACHINE_WORKSPACE_PATH = re.compile(r"(?i)\b[A-Z]:\\work\\inhere(?:\\|\b)")
TEXT_SUFFIXES = {".json", ".md", ".py", ".ps1", ".sh", ".yaml", ".yml"}
EXPECTED_PLUGIN_VERSION = "1.3.0"
EXPECTED_STANDARDS_VERSION = "2.0.0"
EXPECTED_TRUSTED_RESOLVER_RESPONSE = "full"
SOURCE_REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
V2_VERSION_SURFACE_PRODUCER = "planning_reliability.build_version_surface_registry_v2"
V2_VERSION_SURFACE_OWNERS = frozenset({"FP-PSR-01", "FP-PSR-02", "FP-PSR-04", "FP-PSR-05"})
V2_VERSION_SURFACE_CONSUMERS = {
    "central governance docs": "README.md",
    "Claude Code Plugin": "plugins/inhere-dev-standards/.claude-plugin/plugin.json",
    "Codex Plugin": "plugins/inhere-dev-standards/.codex-plugin/plugin.json",
    "inhere-doc-workflow": "plugins/inhere-dev-standards/skills/inhere-doc-workflow/SKILL.md",
    "inhere-run-supmode": "plugins/inhere-dev-standards/skills/inhere-run-supmode/SKILL.md",
    "Plugin validator": "plugins/inhere-dev-standards/.codex-plugin/plugin.json",
    "Profile validation": "plugins/inhere-dev-standards/schemas/profile.schema.json",
    "project validator": "plugins/inhere-dev-standards/scripts/validate_project.py",
    "Resolver": "plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/standards.py",
    "Resolver tests": "plugins/inhere-dev-standards/scripts/tests/test_resolver_core.py",
    "schema tests": "plugins/inhere-dev-standards/scripts/tests/test_schema_contracts.py",
    "tag/version validator": "plugins/inhere-dev-standards/scripts/validate_project.py",
    "Trusted compatibility schema": "plugins/inhere-dev-standards/schemas/trusted-launcher-compatibility.schema.json",
    "Trusted integration": "plugins/inhere-dev-standards/scripts/tests/integration/test_trusted_launcher_contracts.py",
    "Trusted Launcher": "plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/trusted_launcher.py",
    "Trusted Launcher runtime": "plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/trusted_launcher.py",
    "Trusted manifest schema": "plugins/inhere-dev-standards/schemas/trusted-launcher-manifest.schema.json",
    "Trusted tests": "plugins/inhere-dev-standards/scripts/tests/test_trusted_launcher.py",
}
V2_VERSION_SURFACE_VALIDATORS = {
    "test_schema_contracts.py": "plugins/inhere-dev-standards/scripts/tests/test_schema_contracts.py",
    "test_trusted_launcher_contracts.py": "plugins/inhere-dev-standards/scripts/tests/integration/test_trusted_launcher_contracts.py",
    "validate_document.py": "plugins/inhere-dev-standards/skills/inhere-doc-workflow/scripts/validate_document.py",
    "validate_preflight.py": "plugins/inhere-dev-standards/skills/inhere-run-supmode/scripts/validate_preflight.py",
    "validate_project.py": "plugins/inhere-dev-standards/scripts/validate_project.py",
}
V2_SAFE_PATH = re.compile(
    r"^(?!/)(?![A-Za-z]:)(?!.*\\)(?!.*:)(?!.*//)"
    r"(?!.*(?:^|/)(?:\.|\.\.)(?:/|$))[A-Za-z0-9._/-]+$"
)
HISTORICAL_PLUGIN_VERSION_LINE_PATTERNS = {
    "plugins/inhere-dev-standards/scripts/git_candidate_revision.py": (
        r'^HISTORICAL_REGISTRY_RELEASE = "0\.11\.1"$',
    ),
}
PLUGIN_VERSION_LITERAL = re.compile(
    r"0\.11\.1|0\.12\.0|0\.13\.0|0\.13\.1|0\.13\.2|0\.14\.0"
)


@dataclass(frozen=True)
class Finding:
    code: str
    path: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "path": self.path, "message": self.message}


def _relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def _load_json(path: Path, root: Path, findings: list[Finding]) -> object | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        findings.append(Finding("JSON_INVALID", _relative(path, root), str(exc)))
        return None


def _markdown_without_fences(text: str) -> tuple[str, bool]:
    visible: list[str] = []
    active: str | None = None
    for line in text.splitlines():
        marker = re.match(r"^\s*(`{3,}|~{3,})", line)
        if marker:
            family = marker.group(1)[0]
            if active is None:
                active = family
            elif active == family:
                active = None
            continue
        if active is None:
            visible.append(line)
    return "\n".join(visible), active is None


def validate_json_and_markdown(plugin_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for path in sorted(plugin_root.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        if path.suffix == ".json":
            _load_json(path, plugin_root, findings)
        if path.suffix != ".md":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            findings.append(Finding("TEXT_UNREADABLE", _relative(path, plugin_root), str(exc)))
            continue
        visible, balanced = _markdown_without_fences(text)
        if not balanced:
            findings.append(Finding("MARKDOWN_FENCE_UNBALANCED", _relative(path, plugin_root), "unclosed fenced block"))
        for target in MARKDOWN_LINK.findall(visible):
            clean = target.strip().strip("<>").split("#", 1)[0]
            if (
                not clean
                or "{{" in clean
                or clean.startswith(("http://", "https://", "mailto:", "inhere-dev-standards://"))
            ):
                continue
            candidate = (path.parent / clean).resolve(strict=False)
            if not candidate.exists():
                findings.append(
                    Finding("MARKDOWN_LINK_MISSING", _relative(path, plugin_root), f"missing relative link target: {target}")
                )
    return findings


def validate_schema_instances(plugin_root: Path) -> list[Finding]:
    """Apply the shipped schemas to every corresponding repository instance."""

    findings: list[Finding] = []

    def check(instance_path: Path, schema_name: str, label: str) -> object | None:
        payload = _load_json(instance_path, plugin_root, findings)
        if payload is None:
            return None
        try:
            validate_instance(payload, plugin_root / "schemas" / schema_name, instance_name=label)
        except (OSError, SchemaValidationError) as exc:
            findings.append(Finding("SCHEMA_VALIDATION_FAILED", _relative(instance_path, plugin_root), str(exc)))
        return payload

    catalog = check(plugin_root / "standards-catalog.json", "catalog.schema.json", "catalog")
    check(
        plugin_root / "references" / "trusted-launcher-compatibility.json",
        "trusted-launcher-compatibility.schema.json",
        "trusted_launcher_compatibility",
    )
    check(
        plugin_root / "skills" / "inhere-doc-workflow" / "resource-routing.json",
        "skill-resource-routing.schema.json",
        "skill_resource_routing",
    )
    if isinstance(catalog, dict) and isinstance(catalog.get("profiles"), dict):
        for profile_id, relative in catalog["profiles"].items():
            if isinstance(relative, str):
                check(plugin_root / relative, "profile.schema.json", f"profile[{profile_id}]")

    manifests = {plugin_root / "templates" / "standards.json"}
    manifests.update((plugin_root / "tests" / "fixtures").glob("**/standards.json"))
    for manifest_path in sorted(manifests):
        payload = check(manifest_path, "workspace-manifest.schema.json", "workspace_manifest")
        if not isinstance(payload, dict) or not isinstance(payload.get("exceptions"), list):
            continue
        for index, exception in enumerate(payload["exceptions"]):
            try:
                validate_instance(
                    exception,
                    plugin_root / "schemas" / "exception.schema.json",
                    instance_name=f"workspace_manifest.exceptions[{index}]",
                )
            except (OSError, SchemaValidationError) as exc:
                findings.append(Finding("SCHEMA_VALIDATION_FAILED", _relative(manifest_path, plugin_root), str(exc)))
    return findings


def validate_templates(plugin_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    owners: dict[str, str] = {}
    for index in sorted((plugin_root / "skills").glob("*/templates.json")):
        payload = _load_json(index, plugin_root, findings)
        if not isinstance(payload, dict):
            continue
        skill = payload.get("skill")
        if skill != index.parent.name:
            findings.append(Finding("TEMPLATE_OWNER_MISMATCH", _relative(index, plugin_root), f"skill must be {index.parent.name}"))
        templates = payload.get("templates")
        if not isinstance(templates, dict):
            findings.append(Finding("TEMPLATE_INDEX_INVALID", _relative(index, plugin_root), "templates must be an object"))
            continue
        for template_id, metadata in templates.items():
            if template_id in owners:
                findings.append(
                    Finding("TEMPLATE_OWNER_DUPLICATE", _relative(index, plugin_root), f"{template_id} is also owned by {owners[template_id]}")
                )
            else:
                owners[str(template_id)] = str(skill)
            if not isinstance(metadata, dict):
                findings.append(Finding("TEMPLATE_INDEX_INVALID", _relative(index, plugin_root), f"{template_id} metadata must be an object"))
                continue
            version = metadata.get("version")
            if not isinstance(version, str) or not SEMVER.fullmatch(version):
                findings.append(Finding("TEMPLATE_VERSION_INVALID", _relative(index, plugin_root), f"{template_id} has invalid version"))
            rel = metadata.get("path")
            if not isinstance(rel, str) or Path(rel).is_absolute() or ".." in Path(rel).parts:
                findings.append(Finding("TEMPLATE_PATH_INVALID", _relative(index, plugin_root), f"{template_id} has unsafe path"))
                continue
            target = index.parent / rel
            if not target.is_file():
                findings.append(Finding("TEMPLATE_FILE_MISSING", _relative(index, plugin_root), f"{template_id}: {rel}"))
                continue
            body = target.read_text(encoding="utf-8")
            if f"template_id: {template_id}" not in body or f"template_version: {version}" not in body:
                findings.append(Finding("TEMPLATE_HEADER_MISMATCH", _relative(target, plugin_root), f"expected {template_id} version {version}"))
    return findings


def _extract_rule_routes(path: Path) -> dict[str, set[str]]:
    routes: dict[str, set[str]] = {}
    current: str | None = None
    visible, _ = _markdown_without_fences(path.read_text(encoding="utf-8"))
    for line in visible.splitlines():
        heading = RULE_HEADING.match(line)
        if heading:
            current = heading.group(1)
            routes.setdefault(current, set())
            continue
        if current:
            routes[current].update(SKILL_ROUTE.findall(line))
    return routes


def validate_routes(plugin_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    catalog_path = plugin_root / "standards-catalog.json"
    catalog = _load_json(catalog_path, plugin_root, findings)
    if not isinstance(catalog, dict):
        if not catalog_path.exists():
            findings.append(Finding("CATALOG_MISSING", "standards-catalog.json", "catalog is required"))
        return findings
    discovered: dict[str, set[str]] = {}
    for module in (catalog.get("modules") or {}).values():
        if not isinstance(module, dict) or not isinstance(module.get("path"), str):
            continue
        path = plugin_root / module["path"]
        if path.is_file():
            discovered.update(_extract_rule_routes(path))
    registered: dict[str, str] = {}
    for group_name, route in (catalog.get("workflow_routes") or {}).items():
        if not isinstance(route, dict):
            continue
        skill = route.get("skill")
        if not isinstance(skill, str):
            continue
        skill_dir = plugin_root / "skills" / skill
        if not (skill_dir / "SKILL.md").is_file():
            findings.append(Finding("REQUIRED_SKILL_MISSING", f"workflow_routes.{group_name}", skill))
        for rule_id in route.get("rule_ids") or []:
            if rule_id in registered:
                findings.append(Finding("WORKFLOW_ROUTE_DUPLICATE", f"workflow_routes.{group_name}", str(rule_id)))
            registered[str(rule_id)] = skill
            actual = discovered.get(str(rule_id), set())
            if actual != {skill}:
                findings.append(
                    Finding("WORKFLOW_ROUTE_MISMATCH", f"workflow_routes.{group_name}", f"{rule_id}: catalog={skill}, markdown={sorted(actual)}")
                )
    for rule_id, skills in discovered.items():
        for skill in skills:
            if skill.startswith("inhere-") and registered.get(rule_id) != skill:
                findings.append(Finding("WORKFLOW_ROUTE_UNREGISTERED", rule_id, skill))
    return findings


def validate_catalog_files(plugin_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    catalog_path = plugin_root / "standards-catalog.json"
    catalog = _load_json(catalog_path, plugin_root, findings)
    if not isinstance(catalog, dict):
        return findings
    collections = (
        ("modules", catalog.get("modules"), lambda value: value.get("path") if isinstance(value, dict) else None),
        ("profiles", catalog.get("profiles"), lambda value: value),
        ("skills", catalog.get("skills"), lambda value: value),
    )
    for section, values, path_of in collections:
        if not isinstance(values, dict):
            findings.append(Finding("CATALOG_INVALID", f"standards-catalog.json#{section}", "must be an object"))
            continue
        for item_id, value in values.items():
            rel = path_of(value)
            if not isinstance(rel, str) or Path(rel).is_absolute() or ".." in Path(rel).parts:
                findings.append(Finding("CATALOG_PATH_INVALID", f"{section}.{item_id}", str(rel)))
                continue
            target = plugin_root / rel
            required = target / "SKILL.md" if section == "skills" else target
            if not required.is_file():
                findings.append(Finding("CATALOG_PATH_MISSING", f"{section}.{item_id}", rel))
    skills = catalog.get("skills")
    policies = catalog.get("skill_binding_policies")
    if not isinstance(skills, dict) or not isinstance(policies, dict):
        findings.append(Finding("SKILL_BINDING_POLICY_INVALID", "standards-catalog.json", "skills and skill_binding_policies must be objects"))
    elif set(skills) != set(policies):
        findings.append(Finding(
            "SKILL_BINDING_POLICY_INVALID",
            "standards-catalog.json#skill_binding_policies",
            f"missing={sorted(set(skills) - set(policies))}, extra={sorted(set(policies) - set(skills))}",
        ))
    return findings


def validate_trusted_launcher_contracts(plugin_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    catalog = _load_json(plugin_root / "standards-catalog.json", plugin_root, findings)
    manifest = _load_json(plugin_root / ".codex-plugin" / "plugin.json", plugin_root, findings)
    compatibility = _load_json(
        plugin_root / "references" / "trusted-launcher-compatibility.json", plugin_root, findings
    )
    if not isinstance(catalog, dict) or not isinstance(manifest, dict) or not isinstance(compatibility, dict):
        return findings
    plugin_versions = {
        "standards-catalog.json": catalog.get("plugin_version"),
        ".codex-plugin/plugin.json": manifest.get("version"),
        "references/trusted-launcher-compatibility.json": compatibility.get("plugin_version"),
    }
    if any(value != EXPECTED_PLUGIN_VERSION for value in plugin_versions.values()):
        findings.append(Finding(
            "TRUSTED_VERSION_MISMATCH",
            "standards-catalog.json",
            f"Plugin version surfaces must all be {EXPECTED_PLUGIN_VERSION}: {plugin_versions}",
        ))
    standards_versions = {
        "standards-catalog.json": catalog.get("standards_version"),
        "references/trusted-launcher-compatibility.json": compatibility.get("standards_version"),
    }
    if any(value != EXPECTED_STANDARDS_VERSION for value in standards_versions.values()):
        findings.append(Finding(
            "TRUSTED_STANDARDS_VERSION_CHANGED",
            "standards-catalog.json",
            f"standards_version surfaces must remain {EXPECTED_STANDARDS_VERSION}: {standards_versions}",
        ))
    if compatibility.get("resolver_response") != EXPECTED_TRUSTED_RESOLVER_RESPONSE:
        findings.append(Finding(
            "TRUSTED_RESOLVER_RESPONSE_INVALID",
            "references/trusted-launcher-compatibility.json",
            "trusted Resolver response must be explicitly fixed to full",
        ))
    try:
        trusted = catalog["agent_entrypoints"]["claude"]["trusted_launcher"]
    except (KeyError, TypeError):
        findings.append(Finding("TRUSTED_ENTRYPOINT_MISSING", "standards-catalog.json", "Claude trusted launcher entrypoint is missing"))
        return findings
    for key in ("launcher", "bundle_schema", "report_schema", "manifest_schema", "evidence_index_schema", "compatibility_policy", "verifier"):
        relative = trusted.get(key)
        if not isinstance(relative, str) or Path(relative).is_absolute() or ".." in Path(relative).parts or not (plugin_root / relative).is_file():
            findings.append(Finding("TRUSTED_ARTIFACT_MISSING", f"agent_entrypoints.claude.trusted_launcher.{key}", str(relative)))
    if trusted.get("fallback") != "forbidden":
        findings.append(Finding("TRUSTED_FALLBACK_FORBIDDEN", "standards-catalog.json", "trusted fallback must be forbidden"))
    errors = trusted.get("stable_errors")
    if not isinstance(errors, list) or len(errors) < 18 or len(errors) != len(set(errors)):
        findings.append(Finding("TRUSTED_ERROR_SET_INVALID", "standards-catalog.json", "trusted stable error set is incomplete or duplicated"))
    surfaces = {
        "templates/CLAUDE.bootstrap.md": (
            "autonomous_resolver", "trusted_launcher", "--consumer-mode",
            "runtime-release", "self-contained", "discovery-cache Resolver",
            "silent fallback is forbidden",
        ),
        "skills/inhere-load-standards/SKILL.md": (
            "trusted_launcher.py", "verify_trusted_launcher_evidence.py", "禁止静默回退",
            "STANDARDS_RELEASE_REQUIRED", "doctor --consumer", "runtime-release",
            "discovery cache", "self-contained",
        ),
        "references/rules-router-gates.md": (
            "tracked launcher", "clean revision", "content-bound bundle", "完整 attestation",
            "失败不回退", "不触发 SUPMODE",
        ),
    }
    for relative, required in surfaces.items():
        path = plugin_root / relative
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            findings.append(Finding("TRUSTED_CONTRACT_SURFACE_MISSING", relative, str(exc)))
            continue
        for phrase in required:
            if phrase not in text:
                findings.append(Finding("TRUSTED_CONTRACT_SURFACE_MISMATCH", relative, phrase))
    launcher_path = plugin_root / trusted.get("launcher", "missing")
    if launcher_path.is_file():
        source = launcher_path.read_text(encoding="utf-8")
        fixed = ["--print", "--verbose", "--no-session-persistence", "--safe-mode", "--strict-mcp-config", "--permission-mode", "dontAsk", "--output-format", "stream-json", "--tools"]
        for value in fixed:
            if repr(value) not in source and f'"{value}"' not in source:
                findings.append(Finding("TRUSTED_FIXED_ARGV_MISSING", _relative(launcher_path, plugin_root), value))
        for forbidden in ("--model", "--allowedTools", "--disallowedTools", "--dangerously-skip-permissions", "--debug-file"):
            if forbidden in source:
                findings.append(Finding("TRUSTED_FORBIDDEN_ARGV_PRESENT", _relative(launcher_path, plugin_root), forbidden))
        launcher_contract = (
            f'PLUGIN_VERSION = "{EXPECTED_PLUGIN_VERSION}"',
            f'RESOLVER_RESPONSE = "{EXPECTED_TRUSTED_RESOLVER_RESPONSE}"',
            '"--response", RESOLVER_RESPONSE',
        )
        for phrase in launcher_contract:
            if phrase not in source:
                findings.append(Finding(
                    "TRUSTED_RESOLVER_RESPONSE_INVALID",
                    _relative(launcher_path, plugin_root),
                    f"missing fixed launcher contract: {phrase}",
                ))
    return findings


def _git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        check=False,
    )


def _is_source_repository(root: Path) -> bool:
    """Identify the central source repository by files it always ships."""

    return (root / "plugins" / "inhere-dev-standards" / "standards-catalog.json").is_file() and (
        root / "standards.json"
    ).is_file()


def validate_release_tag_versions(plugin_root: Path) -> list[Finding]:
    """Bind every v<SemVer> release tag to that commit's Plugin version."""

    if plugin_root.parent.name != "plugins":
        return []
    repository_root = plugin_root.parents[1].resolve(strict=False)
    if not _is_source_repository(repository_root):
        return []

    findings: list[Finding] = []
    try:
        top_level = _git(repository_root, "rev-parse", "--show-toplevel")
    except (OSError, UnicodeError) as exc:
        return [Finding("TAG_VERSION_GIT_UNAVAILABLE", ".git", str(exc))]
    if top_level.returncode != 0:
        detail = top_level.stderr.strip() or top_level.stdout.strip() or "cannot resolve Git root"
        return [Finding("TAG_VERSION_GIT_UNAVAILABLE", ".git", detail)]
    resolved_top = Path(top_level.stdout.strip()).resolve(strict=False)
    if resolved_top != repository_root:
        return [Finding(
            "TAG_VERSION_GIT_ROOT_MISMATCH",
            ".git",
            f"expected={repository_root}, resolved={resolved_top}",
        )]

    try:
        listed = _git(repository_root, "tag", "--list", "v*")
    except (OSError, UnicodeError) as exc:
        return [Finding("TAG_VERSION_GIT_UNAVAILABLE", "refs/tags", str(exc))]
    if listed.returncode != 0:
        detail = listed.stderr.strip() or listed.stdout.strip() or "cannot list release tags"
        return [Finding("TAG_VERSION_GIT_UNAVAILABLE", "refs/tags", detail)]

    manifest_relative = (
        plugin_root.relative_to(repository_root) / ".codex-plugin" / "plugin.json"
    ).as_posix()
    for tag in sorted(item.strip() for item in listed.stdout.splitlines() if item.strip()):
        match = RELEASE_TAG.fullmatch(tag)
        if match is None:
            findings.append(Finding(
                "TAG_VERSION_INVALID",
                f"refs/tags/{tag}",
                "release tags beginning with v must use v<SemVer>",
            ))
            continue
        try:
            shown = _git(repository_root, "show", f"{tag}^{{}}:{manifest_relative}")
        except (OSError, UnicodeError) as exc:
            findings.append(Finding("TAG_VERSION_MANIFEST_INVALID", f"refs/tags/{tag}", str(exc)))
            continue
        if shown.returncode != 0:
            detail = shown.stderr.strip() or shown.stdout.strip() or "tagged Plugin manifest is unavailable"
            findings.append(Finding("TAG_VERSION_MANIFEST_INVALID", f"refs/tags/{tag}", detail))
            continue
        try:
            manifest = json.loads(shown.stdout)
        except json.JSONDecodeError as exc:
            findings.append(Finding("TAG_VERSION_MANIFEST_INVALID", f"refs/tags/{tag}", str(exc)))
            continue
        manifest_version = manifest.get("version") if isinstance(manifest, dict) else None
        tag_version = match.group("version")
        if manifest_version != tag_version:
            findings.append(Finding(
                "TAG_VERSION_MISMATCH",
                f"refs/tags/{tag}",
                f"tag={tag_version}, tagged Plugin manifest={manifest_version!r}",
            ))
    return findings


def validate_secrets(plugin_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for path in sorted(plugin_root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES or "__pycache__" in path.parts:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                findings.append(Finding("SECRET_MATERIAL_DETECTED", _relative(path, plugin_root), pattern.pattern))
                break
        if USER_ABSOLUTE_PATH.search(text):
            findings.append(Finding("USER_ABSOLUTE_PATH_DETECTED", _relative(path, plugin_root), "user-specific absolute path"))
        if MACHINE_WORKSPACE_PATH.search(text) and "tests" not in path.relative_to(plugin_root).parts:
            findings.append(Finding("MACHINE_WORKSPACE_PATH_DETECTED", _relative(path, plugin_root), "machine-specific workspace path"))
    return findings


def validate_generated_artifact(path: Path, standards_version: str) -> list[Finding]:
    findings: list[Finding] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()[:12]
    except (OSError, UnicodeError) as exc:
        return [Finding("GENERATED_ARTIFACT_INVALID", str(path), str(exc))]
    headers = {}
    for line in lines:
        match = GENERATED_HEADER.match(line)
        if match:
            headers[match.group(1)] = match.group(2)
    required = {"generator", "standards-version", "standards-revision", "profiles", "modules", "content-sha256"}
    missing = sorted(required - headers.keys())
    if missing or headers.get("generator") != "inhere-dev-standards":
        findings.append(Finding("GENERATED_ARTIFACT_INVALID", str(path), f"missing/invalid headers: {missing}"))
    elif headers["standards-version"] != standards_version:
        findings.append(
            Finding("GENERATED_ARTIFACT_STALE", str(path), f"artifact={headers['standards-version']}, current={standards_version}")
        )
    return findings


def validate_workflow_semantics(plugin_root: Path) -> list[Finding]:
    """Bind routed Core stubs to their required Skill detail contracts."""

    findings: list[Finding] = []
    for error in validate_semantic_contracts(plugin_root):
        code, _, detail = error.partition(":")
        findings.append(Finding(
            code.strip() or "WORKFLOW_SEMANTIC_CONTRACT_INVALID",
            "references/workflow-semantic-contracts.json",
            detail.strip() or error,
        ))
    return findings


def _load_budget_resolver(plugin_root: Path):
    resolver_path = plugin_root / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
    module_name = "_inhere_context_budget_resolver_" + hashlib.sha256(
        str(resolver_path.resolve(strict=False)).encode("utf-8")
    ).hexdigest()[:16]
    spec = importlib.util.spec_from_file_location(module_name, resolver_path)
    if spec is None or spec.loader is None:
        raise context_budget.BudgetError("RESOLVER_IMPORT_FAILED", "cannot load Resolver module")
    resolver = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = resolver
    spec.loader.exec_module(resolver)
    if not callable(getattr(resolver, "resolve_workspace_response", None)):
        raise context_budget.BudgetError(
            "RESOLVER_API_MISSING", "Resolver does not expose resolve_workspace_response"
        )
    return resolver


def _load_shim_renderer(plugin_root: Path):
    renderer_path = (
        plugin_root / "skills" / "inhere-load-standards" / "scripts" / "universal_skill_shims.py"
    )
    module_name = "_inhere_context_budget_shim_" + hashlib.sha256(
        str(renderer_path.resolve(strict=False)).encode("utf-8")
    ).hexdigest()[:16]
    spec = importlib.util.spec_from_file_location(module_name, renderer_path)
    if spec is None or spec.loader is None:
        raise context_budget.BudgetError("SHIM_RENDERER_IMPORT_FAILED", "cannot load formal shim renderer")
    renderer = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = renderer
    spec.loader.exec_module(renderer)
    if not callable(getattr(renderer, "render_shim", None)):
        raise context_budget.BudgetError("SHIM_RENDERER_API_MISSING", "formal render_shim API is unavailable")
    return renderer


def _canonical_response_measurement(payload: object, logical_path: str) -> dict[str, object]:
    try:
        raw = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as exc:
        raise context_budget.BudgetError("RESPONSE_INVALID", f"cannot canonicalize {logical_path}: {exc}") from exc
    return context_budget.measure_bytes(raw, kind="json", logical_path=logical_path)


def _budget_resource_path(
    plugin_root: Path, repository_root: Path, resource: dict[str, object]
) -> tuple[Path, str]:
    if set(resource) != {"kind", "path", "sha256"}:
        raise context_budget.BudgetError("RESOURCE_INVALID", "required resource has an invalid property set")
    kind = resource.get("kind")
    raw_path = resource.get("path")
    expected_hash = resource.get("sha256")
    if kind not in {"rule", "skill", "local_context"}:
        raise context_budget.BudgetError("RESOURCE_INVALID", f"unsupported required resource kind: {kind}")
    if not isinstance(raw_path, str) or not raw_path or not isinstance(expected_hash, str):
        raise context_budget.BudgetError("RESOURCE_INVALID", "required resource path/hash is invalid")
    if kind in {"rule", "skill"}:
        relative = Path(raw_path)
        if relative.is_absolute() or ".." in relative.parts:
            raise context_budget.BudgetError("RESOURCE_PATH_INVALID", f"unsafe Plugin resource path: {raw_path}")
        physical = (plugin_root / relative).resolve(strict=True)
        allowed_root = plugin_root.resolve(strict=True)
    else:
        physical_input = Path(raw_path)
        if not physical_input.is_absolute():
            raise context_budget.BudgetError("RESOURCE_PATH_INVALID", f"local context is not absolute: {raw_path}")
        physical = physical_input.resolve(strict=True)
        allowed_root = repository_root.resolve(strict=True)
    try:
        physical.relative_to(allowed_root)
    except ValueError as exc:
        raise context_budget.BudgetError("RESOURCE_PATH_INVALID", f"resource escapes its authority root: {raw_path}") from exc
    if not physical.is_file():
        raise context_budget.BudgetError("RESOURCE_PATH_INVALID", f"resource is not a file: {raw_path}")
    raw = physical.read_bytes()
    if context_budget.sha256_bytes(raw) != expected_hash:
        raise context_budget.BudgetError("RESOURCE_HASH_MISMATCH", f"resource hash mismatch: {raw_path}")
    return physical, raw_path


def _budget_measure_file(
    path: Path,
    *,
    logical_path: str,
    owner: str,
    kind: str = "text",
    projection: str = "none",
    included_in_primary_total: bool = False,
) -> dict[str, object]:
    measured = context_budget.measure_file(path, kind=kind, logical_path=logical_path)
    return context_budget.measurement_item(
        measured,
        owner=owner,
        projection=projection,
        included_in_primary_total=included_in_primary_total,
    )


def _budget_measure_bytes(
    raw: bytes,
    *,
    logical_path: str,
    owner: str,
    kind: str = "text",
    projection: str = "none",
    included_in_primary_total: bool = False,
) -> dict[str, object]:
    measured = context_budget.measure_bytes(raw, kind=kind, logical_path=logical_path)
    return context_budget.measurement_item(
        measured,
        owner=owner,
        projection=projection,
        included_in_primary_total=included_in_primary_total,
    )


def _source_validation_workspace(
    plugin_root: Path,
    expected_repository_root: Path,
    *,
    workspace_name: str = "context-budget-source-workspace",
) -> tuple[Path, Path]:
    repository_root = expected_repository_root.resolve(strict=True)
    expected_plugin_root = (
        repository_root / "plugins" / "inhere-dev-standards"
    ).resolve(strict=True)
    resolved_plugin_root = plugin_root.resolve(strict=True)
    if resolved_plugin_root != expected_plugin_root:
        raise ValueError("source validation did not receive the expected source Plugin")
    plugin_root = resolved_plugin_root

    def git(*args: str) -> str:
        result = subprocess.run(
            ["git", *args],
            cwd=repository_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if result.returncode != 0:
            raise ValueError(f"source identity unavailable: git {' '.join(args)}")
        return result.stdout.strip()

    if Path(git("rev-parse", "--show-toplevel")).resolve() != repository_root:
        raise ValueError("source Plugin is not owned by the expected repository root")
    plugin_relative = "plugins/inhere-dev-standards"
    if git("status", "--porcelain=v1", "--untracked-files=all", "--", plugin_relative):
        raise ValueError("source Plugin must match clean HEAD bytes")
    required_source_paths = (
        f"{plugin_relative}/standards-catalog.json",
        f"{plugin_relative}/scripts/tests/fixtures/context-budget-source-workspace/AGENTS.md",
        f"{plugin_relative}/scripts/tests/fixtures/context-budget-source-workspace/workspace.md",
    )
    tracked_paths = set(git("ls-files", "--", plugin_relative).splitlines())
    for relative in required_source_paths:
        if relative not in tracked_paths:
            raise ValueError(f"required source validation byte is not tracked: {relative}")
        local_oid = git("hash-object", "--", relative)
        head_oid = git("rev-parse", f"HEAD:{relative}")
        if local_oid != head_oid:
            raise ValueError(f"source Plugin does not match clean HEAD bytes: {relative}")
    branch = git("branch", "--show-current")
    safe_branch = re.sub(r"[^A-Za-z0-9._-]", "_", branch)
    if not safe_branch or safe_branch in {".", ".."}:
        raise ValueError("source validation requires a safe attached branch")
    cache_root = (repository_root / "tmp" / "_cache" / safe_branch).resolve()
    if not re.fullmatch(r"[A-Za-z0-9._-]+", workspace_name) or workspace_name in {".", ".."}:
        raise ValueError("source validation workspace escapes the branch cache")
    workspace = (cache_root / workspace_name).resolve()
    if not workspace.is_relative_to(cache_root) or workspace == cache_root:
        raise ValueError("source validation workspace escapes the branch cache")

    fixture_root = (
        plugin_root / "scripts" / "tests" / "fixtures" / "context-budget-source-workspace"
    )
    agents_fixture = fixture_root / "AGENTS.md"
    context_fixture = fixture_root / "workspace.md"
    if not agents_fixture.is_file() or not context_fixture.is_file():
        raise ValueError("source validation fixture files are missing")
    catalog = json.loads(context_budget.canonicalize_json((plugin_root / "standards-catalog.json").read_bytes()))
    release = catalog.get("plugin_version") if isinstance(catalog, dict) else None
    revision = git("rev-parse", "HEAD")
    if not isinstance(release, str) or not SEMVER.fullmatch(release) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("source validation release or revision is invalid")

    if workspace.exists():
        if not workspace.resolve().is_relative_to(cache_root):
            raise ValueError("existing source validation workspace escaped the branch cache")
        shutil.rmtree(workspace)
    workspace.mkdir(parents=True)
    try:
        (workspace / "AGENTS.md").write_bytes(agents_fixture.read_bytes())
        (workspace / "workspace.md").write_bytes(context_fixture.read_bytes())
        manifest = {
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "standards_release": release,
            "standards_revision": revision,
            "exceptions": [],
            "local_context": ["workspace.md"],
            "profiles": ["ai-workspace"],
        }
        (workspace / "standards.json").write_text(
            json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
    except Exception:
        if workspace.exists() and workspace.resolve().is_relative_to(cache_root):
            shutil.rmtree(workspace)
        raise
    return workspace, cache_root


def _build_context_budget_report(
    plugin_root: Path,
    expected_repository_root: Path = SOURCE_REPOSITORY_ROOT,
) -> dict[str, object]:
    """Build the deterministic report against a source-local generated workspace."""

    workspace, cache_root = _source_validation_workspace(plugin_root, expected_repository_root)
    try:
        return _build_context_budget_report_for_workspace(plugin_root, workspace)
    except Exception as exc:
        cache_root.mkdir(parents=True, exist_ok=True)
        (cache_root / "context-budget-source-workspace-error.json").write_text(
            json.dumps(
                {"error_type": type(exc).__name__, "message": str(exc)},
                ensure_ascii=False,
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        raise
    finally:
        resolved = workspace.resolve()
        if workspace.exists() and resolved.is_relative_to(cache_root) and resolved != cache_root:
            shutil.rmtree(workspace)


def _build_context_budget_report_for_workspace(
    plugin_root: Path, source_workspace: Path
) -> dict[str, object]:
    repository_root = plugin_root.parents[1].resolve(strict=True)
    fixture_path = plugin_root / "scripts" / "tests" / "fixtures" / "context-budget-ai-workspace-explain.json"
    thresholds = context_budget.verify_fixture(fixture_path)["thresholds"]
    resolver = _load_budget_resolver(plugin_root)
    renderer = _load_shim_renderer(plugin_root)
    resolve_kwargs = {
        "workspace": source_workspace,
        "tasks": ["explain"],
        "standards_root": str(plugin_root),
        "consumer_mode": False,
        "agent": "universal",
    }
    agent_response = resolver.resolve_workspace_response(**resolve_kwargs, response="agent")
    full_response = resolver.resolve_workspace_response(
        **resolve_kwargs,
        response="full",
        expected_fingerprint=agent_response.get("session_fingerprint"),
    )
    receipt = resolver.resolve_workspace_response(
        **resolve_kwargs,
        response="verify",
        expected_fingerprint=agent_response.get("session_fingerprint"),
        expected_scope_digest=agent_response.get("resolution_scope_digest"),
    )
    fingerprints = {
        agent_response.get("session_fingerprint"),
        full_response.get("session_fingerprint"),
        receipt.get("session_fingerprint"),
    }
    if len(fingerprints) != 1 or None in fingerprints:
        raise context_budget.BudgetError("RESPONSE_MISMATCH", "Resolver responses do not share one fingerprint")
    if receipt.get("resolution_scope_digest") != agent_response.get("resolution_scope_digest"):
        raise context_budget.BudgetError("RESPONSE_MISMATCH", "Agent and verify scope digests differ")

    semantic_receipt = resolver.load_semantic_delivery(
        **resolve_kwargs, thinking_mode="rigorous"
    )
    semantic_payload_path = source_workspace / str(semantic_receipt["payload_path"])
    semantic_manifest = json.loads(
        context_budget.normalize_text(
            (semantic_payload_path.parent / "manifest.json").read_bytes()
        )
    )
    semantic_delivery = context_budget.measure_semantic_delivery(
        semantic_receipt, semantic_manifest, semantic_payload_path.read_bytes()
    )
    reused_receipt = resolver.load_semantic_delivery(
        **resolve_kwargs,
        thinking_mode="rigorous",
        resident_delivery_id=semantic_receipt["delivery_id"],
    )
    if (
        reused_receipt.get("status") != "REUSED"
        or reused_receipt.get("resident_state") != "ACCEPTED"
        or reused_receipt.get("delivery_id") != semantic_receipt["delivery_id"]
        or reused_receipt.get("payload_sha256") != semantic_receipt["payload_sha256"]
    ):
        raise context_budget.BudgetError(
            "SEMANTIC_REUSE_INVALID", "second semantic load must reread zero bytes"
        )
    semantic_delivery["second_load_utf8_bytes"] = 0
    semantic_delivery["same_hash_reread_utf8_bytes"] = 0

    def canonical_response(response: Mapping[str, Any]) -> bytes:
        # The generated workspace lives under the repository checkout; measure
        # with a fixed stand-in so the budget does not depend on checkout depth.
        text = json.dumps(
            response, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        for root in {str(source_workspace), str(source_workspace.resolve())}:
            text = text.replace(json.dumps(root, ensure_ascii=False)[1:-1], "<workspace>")
        return text.encode("utf-8")

    try:
        agent_raw = canonical_response(agent_response)
        full_raw = canonical_response(full_response)
        receipt_raw = canonical_response(receipt)
    except (TypeError, ValueError, UnicodeError) as exc:
        raise context_budget.BudgetError("RESPONSE_INVALID", f"cannot canonicalize Resolver response: {exc}") from exc

    loader_path = plugin_root / "skills" / "inhere-load-standards" / "SKILL.md"
    router_path = plugin_root / "references" / "rules-router-gates.md"
    managed_path = plugin_root / "templates" / "AGENTS.bootstrap.md"
    shim_template_path = plugin_root / "templates" / "UNIVERSAL.skill-shim.md"
    session_reuse_path = plugin_root / "skills" / "inhere-load-standards" / "references" / "session-reuse.md"
    rendered_shim = renderer.render_shim(plugin_root)
    items: list[dict[str, object]] = [
        _budget_measure_file(
            source_workspace / "AGENTS.md", logical_path="AGENTS.md", owner="workspace-bootstrap-composite",
            included_in_primary_total=True,
        ),
        _budget_measure_bytes(
            rendered_shim, logical_path=context_budget.RENDERED_SHIM_LOGICAL_PATH,
            owner="idev-universal-shim", included_in_primary_total=True,
        ),
        _budget_measure_file(
            loader_path, logical_path="skills/inhere-load-standards/SKILL.md", owner="idev-loader",
            included_in_primary_total=True,
        ),
        _budget_measure_file(
            source_workspace / "standards.json", logical_path="standards.json", owner="idev-workspace-binding",
            kind="json", included_in_primary_total=True,
        ),
        _budget_measure_bytes(
            agent_raw, logical_path="resolver/agent.json", owner="idev-resolver-agent", kind="json",
            projection="agent", included_in_primary_total=True,
        ),
        _budget_measure_bytes(
            full_raw, logical_path="resolver/full.json", owner="idev-resolver-full", kind="json",
            projection="full",
        ),
        _budget_measure_bytes(
            receipt_raw, logical_path="resolver/verify.json", owner="idev-resolver-verify", kind="json",
            projection="verify",
        ),
        _budget_measure_file(
            managed_path, logical_path="templates/AGENTS.bootstrap.md", owner="idev-managed-bootstrap",
        ),
        _budget_measure_file(
            shim_template_path, logical_path=context_budget.SHIM_TEMPLATE_LOGICAL_PATH,
            owner="idev-universal-shim-template",
        ),
        _budget_measure_file(
            session_reuse_path, logical_path="skills/inhere-load-standards/references/session-reuse.md",
            owner="idev-session-reuse",
        ),
    ]
    resources = agent_response.get("required_resources")
    if not isinstance(resources, list):
        raise context_budget.BudgetError("RESOURCE_INVALID", "Agent response required_resources is not an array")
    expected_primary_paths = {
        "AGENTS.md",
        context_budget.RENDERED_SHIM_LOGICAL_PATH,
        "skills/inhere-load-standards/SKILL.md",
        "standards.json",
        "resolver/agent.json",
    }
    for resource in resources:
        if not isinstance(resource, dict):
            raise context_budget.BudgetError("RESOURCE_INVALID", "required resource is not an object")
        physical, logical_path = _budget_resource_path(plugin_root, source_workspace, resource)
        kind = resource.get("kind")
        owner = "workspace-local-context" if kind == "local_context" else "idev-required-resource"
        items.append(_budget_measure_file(
            physical, logical_path=logical_path, owner=owner, included_in_primary_total=True
        ))
        expected_primary_paths.add(logical_path)

    primary_total = context_budget.validate_measurement_items(items)
    actual_primary_paths = {
        str(item["logical_path"]) for item in items if item["included_in_primary_total"] is True
    }
    if actual_primary_paths != expected_primary_paths:
        raise context_budget.BudgetError(
            "PRIMARY_RESOURCE_SET_INVALID",
            f"missing={sorted(expected_primary_paths - actual_primary_paths)}, "
            f"extra={sorted(actual_primary_paths - expected_primary_paths)}",
        )

    fixed_paths = {
        "templates/AGENTS.bootstrap.md",
        context_budget.RENDERED_SHIM_LOGICAL_PATH,
        "skills/inhere-load-standards/SKILL.md",
        "standards.json",
        "resolver/agent.json",
    }
    fixed_items = [
        item for item in items
        if item["logical_path"] in fixed_paths or item["owner"] == "idev-required-resource"
    ]
    idev_owned_fixed_surface = {
        "characters": sum(int(item["characters"]) for item in fixed_items),
        "utf8_bytes": sum(int(item["utf8_bytes"]) for item in fixed_items),
    }
    by_path = {str(item["logical_path"]): item for item in items}
    line_counts = {
        "loader": len(context_budget.normalize_text(loader_path.read_bytes()).splitlines()),
        "router": len(context_budget.normalize_text(router_path.read_bytes()).splitlines()),
        "universal_managed": len(context_budget.normalize_text(managed_path.read_bytes()).splitlines()),
        "shim_template": len(context_budget.normalize_text(shim_template_path.read_bytes()).splitlines()),
        "rendered_shim": len(context_budget.normalize_text(rendered_shim).splitlines()),
    }
    return {
        "thresholds": thresholds,
        "measurements": items,
        "primary_total": primary_total,
        "idev_owned_fixed_surface": idev_owned_fixed_surface,
        "line_counts": line_counts,
        "agent_to_full": {
            "characters": int(by_path["resolver/agent.json"]["characters"]) / int(by_path["resolver/full.json"]["characters"]),
            "utf8_bytes": int(by_path["resolver/agent.json"]["utf8_bytes"]) / int(by_path["resolver/full.json"]["utf8_bytes"]),
        },
        "semantic_delivery": semantic_delivery,
    }


def validate_context_budget(
    plugin_root: Path,
    expected_repository_root: Path = SOURCE_REPOSITORY_ROOT,
) -> list[Finding]:
    """Measure the real ai-workspace/explain first-load and verification surfaces."""

    findings: list[Finding] = []
    fixture_path = plugin_root / "scripts" / "tests" / "fixtures" / "context-budget-ai-workspace-explain.json"
    if plugin_root.parent.name != "plugins":
        return findings
    repository_root = expected_repository_root.resolve(strict=False)
    # Runtime/plugin-only validation has no repository bootstrap inputs to
    # measure. The central source repository is identified by its own catalog
    # and workspace manifest; once identified, every budget input below remains
    # fail closed.
    if not _is_source_repository(repository_root):
        return findings
    try:
        report = _build_context_budget_report(plugin_root, expected_repository_root)
        thresholds = report["thresholds"]
        items = {str(item["logical_path"]): item for item in report["measurements"]}
        lines = report["line_counts"]
        surface_gates = (
            (
                "CONTEXT_BUDGET_LOADER_EXCEEDED", "skills/inhere-load-standards/SKILL.md",
                "skills/inhere-load-standards/SKILL.md", "loader",
                "loader_characters_max", "loader_lines_max",
            ),
            (
                "CONTEXT_BUDGET_ROUTER_EXCEEDED", "references/rules-router-gates.md",
                "references/rules-router-gates.md", "router",
                "router_characters_max", "router_lines_max",
            ),
            (
                "CONTEXT_BUDGET_UNIVERSAL_MANAGED_EXCEEDED", "templates/AGENTS.bootstrap.md",
                "templates/AGENTS.bootstrap.md", "universal_managed",
                "universal_managed_characters_max", "universal_managed_lines_max",
            ),
            (
                "CONTEXT_BUDGET_SHIM_TEMPLATE_EXCEEDED", context_budget.SHIM_TEMPLATE_LOGICAL_PATH,
                context_budget.SHIM_TEMPLATE_LOGICAL_PATH, "shim_template",
                "shim_template_characters_max", "shim_template_lines_max",
            ),
            (
                "CONTEXT_BUDGET_RENDERED_SHIM_EXCEEDED", context_budget.RENDERED_SHIM_LOGICAL_PATH,
                context_budget.RENDERED_SHIM_LOGICAL_PATH, "rendered_shim",
                "rendered_shim_characters_max", "rendered_shim_lines_max",
            ),
        )
        # The unbound baseline delivers exactly these modules; keep the set from
        # creeping back up if clauses are moved into a broadly loaded module.
        baseline_rule_files = (
            "rules-router-gates.md", "rules-ai-collaboration.md",
            "rules-ai-interaction.md", "rules-development.md",
        )
        baseline_characters = sum(
            context_budget.measure_file(
                plugin_root / "references" / name, kind="text", logical_path=f"references/{name}"
            )["characters"]
            for name in baseline_rule_files
        )
        baseline_limit = thresholds["baseline_rules_characters_max"]
        if baseline_characters > baseline_limit:
            findings.append(Finding(
                "CONTEXT_BUDGET_BASELINE_RULES_EXCEEDED",
                "references/rules-*.md",
                f"characters={baseline_characters}/{baseline_limit}",
            ))
        for code, finding_path, logical_path, line_key, char_limit, line_limit in surface_gates:
            measured = items[logical_path]
            if int(measured["characters"]) > thresholds[char_limit] or lines[line_key] > thresholds[line_limit]:
                findings.append(Finding(
                    code,
                    finding_path,
                    f"characters={measured['characters']}/{thresholds[char_limit]}, "
                    f"lines={lines[line_key]}/{thresholds[line_limit]}",
                ))
        session_reuse = items["skills/inhere-load-standards/references/session-reuse.md"]
        if int(session_reuse["characters"]) > thresholds["session_reuse_characters_max"]:
            findings.append(Finding(
                "CONTEXT_BUDGET_SESSION_REUSE_EXCEEDED",
                "skills/inhere-load-standards/references/session-reuse.md",
                f"characters={session_reuse['characters']}/{thresholds['session_reuse_characters_max']}",
            ))
        fixed_surface = report["idev_owned_fixed_surface"]
        if int(fixed_surface["characters"]) > thresholds["idev_owned_fixed_surface_characters_max"]:
            findings.append(Finding(
                "CONTEXT_BUDGET_IDEV_FIXED_SURFACE_EXCEEDED",
                "ai-workspace/explain",
                f"characters={fixed_surface['characters']}/{thresholds['idev_owned_fixed_surface_characters_max']}",
            ))
        ratios = report["agent_to_full"]
        if (ratios["characters"] > thresholds["agent_to_full_characters_ratio_max"] or
                ratios["utf8_bytes"] > thresholds["agent_to_full_utf8_bytes_ratio_max"]):
            findings.append(Finding(
                "CONTEXT_BUDGET_AGENT_RATIO_EXCEEDED",
                "resolver/agent.json",
                f"characters_ratio={ratios['characters']:.6f}, utf8_bytes_ratio={ratios['utf8_bytes']:.6f}",
            ))
        receipt_measurement = items["resolver/verify.json"]
        if int(receipt_measurement["utf8_bytes"]) > thresholds["receipt_utf8_bytes_max"]:
            findings.append(Finding(
                "CONTEXT_BUDGET_RECEIPT_EXCEEDED",
                "resolver/verify.json",
                f"utf8_bytes={receipt_measurement['utf8_bytes']}/{thresholds['receipt_utf8_bytes_max']}",
            ))
        semantic_delivery = report["semantic_delivery"]
        if int(semantic_delivery["receipt_utf8_bytes"]) > thresholds["semantic_receipt_utf8_bytes_max"]:
            findings.append(Finding(
                "CONTEXT_BUDGET_SEMANTIC_RECEIPT_EXCEEDED",
                "semantic-delivery/receipt.json",
                f"utf8_bytes={semantic_delivery['receipt_utf8_bytes']}/"
                f"{thresholds['semantic_receipt_utf8_bytes_max']}",
            ))
        primary_total = report["primary_total"]
        if (int(primary_total["characters"]) > thresholds["first_load_characters_max"] or
                int(primary_total["utf8_bytes"]) > thresholds["first_load_utf8_bytes_max"]):
            findings.append(Finding(
                "CONTEXT_BUDGET_FIRST_LOAD_EXCEEDED",
                "ai-workspace/explain",
                f"characters={primary_total['characters']}/{thresholds['first_load_characters_max']}, "
                f"utf8_bytes={primary_total['utf8_bytes']}/{thresholds['first_load_utf8_bytes_max']}",
            ))
    except (OSError, UnicodeError, ValueError, TypeError, AttributeError, ImportError) as exc:
        findings.append(Finding("CONTEXT_BUDGET_INPUT_INVALID", _relative(fixture_path, plugin_root), str(exc)))
    return findings


def validate_legacy_version_surface_evidence(plugin_root: Path) -> list[Finding]:
    """Recognize the frozen v1 registry without activating its producer or hash Gate."""

    findings: list[Finding] = []
    registry_path = (
        plugin_root
        / "skills"
        / "inhere-doc-workflow"
        / "references"
        / "version-surfaces.json"
    )
    registry = _load_json(registry_path, plugin_root, findings)
    if not isinstance(registry, dict):
        return findings
    if (
        registry.get("artifact_type") != "version_surface_registry"
        or registry.get("schema_version") != "1.0.0"
        or not isinstance(registry.get("artifact_sha256"), str)
    ):
        findings.append(Finding(
            "LEGACY_VERSION_SURFACE_EVIDENCE_INVALID",
            _relative(registry_path, plugin_root),
            "frozen v1 registry no longer identifies a legacy version-surface artifact",
        ))
    return findings


def _v2_json_pointer(payload: object, pointer: str) -> object:
    if (
        not pointer.startswith("/")
        or pointer.endswith("/")
        or "//" in pointer
        or re.search(r"~(?![01])", pointer)
    ):
        raise ValueError(f"non-canonical JSON pointer: {pointer}")
    value = payload
    for raw_token in pointer.split("/")[1:]:
        token = raw_token.replace("~1", "/").replace("~0", "~")
        if not isinstance(value, dict) or token not in value:
            raise ValueError(f"JSON pointer not found: {pointer}")
        value = value[token]
    return value


def _v2_observe_version_surface(
    repository_root: Path,
    surface: Mapping[str, Any],
    *,
    strict_json_loads: Any,
) -> str:
    relative = str(surface["path"])
    if not V2_SAFE_PATH.fullmatch(relative):
        raise ValueError(f"non-canonical repository-relative path: {relative}")
    source = repository_root.joinpath(*relative.split("/"))
    if not source.is_file():
        raise ValueError(f"managed version surface path is missing: {relative}")

    kind = str(surface["kind"])
    locator = str(surface["locator"])
    scanner = str(surface["scanner"])
    if kind in {"json-pointer", "template-index"}:
        if scanner != f"json-pointer:{locator}":
            raise ValueError(f"scanner does not canonicalize locator: {surface['surface_id']}")
        observed = _v2_json_pointer(strict_json_loads(source.read_bytes()), locator)
    else:
        if not locator.startswith("regex:") or scanner != locator:
            raise ValueError(f"scanner does not canonicalize locator: {surface['surface_id']}")
        pattern = locator.removeprefix("regex:")
        compiled = re.compile(pattern, re.MULTILINE)
        if "version" not in compiled.groupindex:
            raise ValueError(f"scanner has no named version group: {surface['surface_id']}")
        matches = list(compiled.finditer(source.read_text(encoding="utf-8")))
        if len(matches) != 1:
            raise ValueError(
                f"surface locator matched {len(matches)} times: {surface['surface_id']}"
            )
        observed = matches[0].group("version")

    value = str(observed)
    if value not in {surface["current_value"], surface["target_value"]}:
        raise ValueError(f"unexpected version value for {surface['surface_id']}: {value}")
    return value


def _v2_historical_plugin_version_spans(relative: str, text: str) -> set[tuple[int, int]]:
    """Return only the exact compatibility literals approved as historical authority."""

    patterns = HISTORICAL_PLUGIN_VERSION_LINE_PATTERNS.get(relative)
    if patterns is None:
        return set()
    spans: set[tuple[int, int]] = set()
    for pattern in patterns:
        matches = list(re.finditer(pattern, text, re.MULTILINE))
        if len(matches) != 1:
            raise ValueError(
                f"historical Plugin version locator matched {len(matches)} times: "
                f"{relative}: {pattern}"
            )
        line_match = matches[0]
        for version_match in PLUGIN_VERSION_LITERAL.finditer(line_match.group(0)):
            span = (
                line_match.start() + version_match.start(),
                line_match.start() + version_match.end(),
            )
            if span in spans:
                raise ValueError(f"overlapping historical Plugin version locator: {relative}")
            spans.add(span)
    return spans


def _v2_unclassified_version_counts(
    relative: str,
    text: str,
    search_versions: set[str],
) -> dict[str, int]:
    historical_spans = _v2_historical_plugin_version_spans(relative, text)
    counts: dict[str, int] = {}
    for version in sorted(search_versions):
        count = sum(
            match.span() not in historical_spans
            for match in re.finditer(re.escape(version), text)
        )
        if count:
            counts[version] = count
    return counts


def _validate_v2_version_surface_shape(
    registry: Mapping[str, Any],
    schema: Mapping[str, Any],
) -> None:
    definitions = schema.get("$defs")
    if not isinstance(definitions, dict):
        raise ValueError("v2 artifact schema has no $defs")
    registry_definition = (
        "version_surface_registry_2_1"
        if registry.get("registry_version") == "2.1.0"
        else "version_surface_registry"
    )
    registry_schema = definitions.get(registry_definition)
    surface_schema = definitions.get("version_surface")
    if not isinstance(registry_schema, dict) or not isinstance(surface_schema, dict):
        raise ValueError("v2 artifact schema has no version-surface definitions")

    registry_required = set(registry_schema.get("required", []))
    registry_properties = registry_schema.get("properties")
    if not isinstance(registry_properties, dict) or set(registry) != registry_required:
        raise ValueError("Git-native registry fields do not exact-match its schema")
    for key in ("artifact_type", "schema_version", "registry_version"):
        contract = registry_properties.get(key)
        if not isinstance(contract, dict) or registry.get(key) != contract.get("const"):
            raise ValueError(f"Git-native registry {key} differs from its schema")

    surfaces = registry.get("surfaces")
    if not isinstance(surfaces, list) or not surfaces:
        raise ValueError("Git-native registry surfaces must be a non-empty array")
    surface_required = set(surface_schema.get("required", []))
    surface_properties = surface_schema.get("properties")
    if not isinstance(surface_properties, dict):
        raise ValueError("v2 artifact schema has no version-surface properties")
    id_pattern = surface_properties.get("surface_id", {}).get("pattern")
    kind_values = surface_properties.get("kind", {}).get("enum")
    if not isinstance(id_pattern, str) or not isinstance(kind_values, list):
        raise ValueError("v2 artifact schema has incomplete version-surface constraints")

    scalar_fields = {
        "surface_id", "owner", "stage", "kind", "path", "locator",
        "current_value", "target_value", "producer", "validator", "scanner",
    }
    for index, surface in enumerate(surfaces):
        if not isinstance(surface, dict) or set(surface) != surface_required:
            raise ValueError(f"surface[{index}] fields do not exact-match its schema")
        if any(not isinstance(surface[key], str) or not surface[key] for key in scalar_fields):
            raise ValueError(f"surface[{index}] contains an empty or non-string scalar")
        if re.fullmatch(id_pattern, surface["surface_id"]) is None:
            raise ValueError(f"surface[{index}] has a non-canonical surface ID")
        if surface["kind"] not in kind_values:
            raise ValueError(f"surface[{index}] has an unsupported kind")
        if V2_SAFE_PATH.fullmatch(surface["path"]) is None:
            raise ValueError(f"surface[{index}] has a non-canonical path")
        consumers = surface.get("consumers")
        if (
            not isinstance(consumers, list)
            or not consumers
            or any(not isinstance(item, str) or not item for item in consumers)
            or len(consumers) != len(set(consumers))
        ):
            raise ValueError(f"surface[{index}] has invalid consumers")

    if registry_definition == "version_surface_registry_2_1":
        literals = registry.get("unrelated_literals")
        if not isinstance(literals, list):
            raise ValueError("unrelated_literals must be an array")
        seen: set[tuple[str, str]] = set()
        for index, entry in enumerate(literals):
            if not isinstance(entry, dict) or set(entry) != {"path", "literal", "count", "reason"}:
                raise ValueError(f"unrelated_literals[{index}] fields do not exact-match its schema")
            if any(not isinstance(entry[key], str) or not entry[key] for key in ("path", "literal", "reason")):
                raise ValueError(f"unrelated_literals[{index}] contains an empty or non-string scalar")
            if V2_SAFE_PATH.fullmatch(entry["path"]) is None:
                raise ValueError(f"unrelated_literals[{index}] has a non-canonical path")
            if isinstance(entry["count"], bool) or not isinstance(entry["count"], int) or entry["count"] < 1:
                raise ValueError(f"unrelated_literals[{index}] count must be an integer >= 1")
            key = (entry["path"], entry["literal"])
            if key in seen:
                raise ValueError(f"unrelated_literals[{index}] duplicates {key}")
            seen.add(key)


def validate_version_surface_registry_v2(plugin_root: Path) -> list[Finding]:
    """Validate the Git-native registry by live discovery, without hash baselines."""

    findings: list[Finding] = []
    registry_path = (
        plugin_root
        / "skills"
        / "inhere-doc-workflow"
        / "references"
        / "version-surfaces-v2.json"
    )
    producer_path = (
        plugin_root
        / "skills"
        / "inhere-doc-workflow"
        / "scripts"
        / "planning_reliability.py"
    )
    spec = importlib.util.spec_from_file_location(
        "project_version_surface_registry_v2", producer_path
    )
    if spec is None or spec.loader is None:
        return [Finding(
            "VERSION_SURFACE_PRODUCER_UNAVAILABLE",
            _relative(producer_path, plugin_root),
            "Git-native version-surface producer cannot be loaded",
        )]
    producer = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(producer)
        registry = producer.strict_json_loads(registry_path.read_bytes())
        if not isinstance(registry, dict):
            raise ValueError("Git-native version-surface registry is not an object")
        schema = producer.strict_json_loads(
            (plugin_root / "schemas" / "document-workflow-artifacts-v2.schema.json").read_bytes()
        )
        if not isinstance(schema, dict):
            raise ValueError("v2 document artifact schema is not an object")
        _validate_v2_version_surface_shape(registry, schema)
        rebuilt = producer.build_version_surface_registry_v2(
            registry_version=registry["registry_version"],
            surfaces=registry["surfaces"],
            unrelated_literals=registry.get("unrelated_literals"),
        )
        if rebuilt != registry:
            raise ValueError("registry is not reproducible by the explicit v2 producer")
    except (OSError, UnicodeError, ValueError, SchemaValidationError) as exc:
        return [Finding(
            "VERSION_SURFACE_V2_INVALID",
            _relative(registry_path, plugin_root),
            str(exc),
        )]
    except Exception as exc:
        return [Finding(
            getattr(exc, "code", "VERSION_SURFACE_V2_INVALID"),
            _relative(registry_path, plugin_root),
            str(exc),
        )]

    surfaces = registry["surfaces"]
    ids = [surface["surface_id"] for surface in surfaces]
    if len(ids) != len(set(ids)):
        findings.append(Finding(
            "VERSION_SURFACE_DUPLICATE",
            _relative(registry_path, plugin_root),
            "Git-native registry contains duplicate surface IDs",
        ))
    if any(surface["owner"] not in V2_VERSION_SURFACE_OWNERS for surface in surfaces):
        findings.append(Finding(
            "VERSION_SURFACE_UNOWNED",
            _relative(registry_path, plugin_root),
            "Git-native registry contains an unavailable owner",
        ))
    if (
        not callable(getattr(producer, "build_version_surface_registry_v2", None))
        or any(surface["producer"] != V2_VERSION_SURFACE_PRODUCER for surface in surfaces)
    ):
        findings.append(Finding(
            "VERSION_SURFACE_PRODUCER_UNAVAILABLE",
            _relative(registry_path, plugin_root),
            "Git-native registry producer is unavailable or non-canonical",
        ))

    # A packaged Plugin has no repository-owned W8 documents or Git discovery
    # surface. Validate its schema/producer identity here and defer source-only
    # availability checks, matching the existing v1 packaging seam.
    repository_root = plugin_root.parent.parent
    if not (repository_root / ".git").exists():
        return findings

    coverage: dict[tuple[str, str], int] = {}
    for surface in surfaces:
        validator_path = V2_VERSION_SURFACE_VALIDATORS.get(surface["validator"])
        if validator_path is None or not (repository_root / validator_path).is_file():
            findings.append(Finding(
                "VERSION_SURFACE_VALIDATOR_UNAVAILABLE",
                _relative(registry_path, plugin_root),
                f"validator is unavailable: {surface['validator']}",
            ))
        for consumer in surface["consumers"]:
            consumer_path = V2_VERSION_SURFACE_CONSUMERS.get(consumer)
            if consumer_path is None or not (repository_root / consumer_path).is_file():
                findings.append(Finding(
                    "VERSION_SURFACE_CONSUMER_UNAVAILABLE",
                    _relative(registry_path, plugin_root),
                    f"consumer is unavailable: {consumer}",
                ))
        try:
            observed = _v2_observe_version_surface(
                repository_root,
                surface,
                strict_json_loads=producer.strict_json_loads,
            )
            key = (surface["path"], observed)
            coverage[key] = coverage.get(key, 0) + 1
        except (OSError, UnicodeError, ValueError, re.error) as exc:
            findings.append(Finding(
                "VERSION_SURFACE_UNKNOWN",
                str(surface["path"]),
                str(exc),
            ))

    # Only Plugin/Standards release literals are globally enumerable. Template
    # versions are validated by their exact registry scanners and dedicated
    # template validators, avoiding unrelated same-number false positives.
    search_versions = {
        str(surface[key])
        for surface in surfaces
        if surface["owner"] == "FP-PSR-04"
        for key in ("current_value", "target_value")
    }
    excluded_prefixes = (
        "plugins/inhere-dev-standards/references/migration-",
        "plugins/inhere-dev-standards/scripts/tests/fixtures/",
    )
    excluded_exact = {
        "plugins/inhere-dev-standards/schemas/document-workflow-artifacts.schema.json",
        # Remaining files exercise immutable runtime or historical path/value
        # fixtures. The candidate compatibility registry/module/test are scanned
        # below through exact historical locators and are deliberately not excluded.
        "plugins/inhere-dev-standards/scripts/tests/integration/test_resolver_profiles.py",
        "plugins/inhere-dev-standards/scripts/tests/test_planning_reliability.py",
        "plugins/inhere-dev-standards/scripts/tests/test_runtime_locator.py",
        "plugins/inhere-dev-standards/scripts/tests/test_schema_contracts.py",
        "plugins/inhere-dev-standards/scripts/tests/test_trusted_launcher.py",
        "plugins/inhere-dev-standards/skills/inhere-doc-workflow/scripts/planning_reliability.py",
        "plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/version-surfaces.json",
        "plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/version-surfaces-v2.json",
    }
    try:
        completed = subprocess.run(
            ["git", "-C", str(repository_root), "ls-files", "--cached", "--others", "--exclude-standard"],
            check=True,
            capture_output=True,
            text=True,
        )
        # Registered unrelated literals (same digits, different meaning) are
        # reconciled per file: after removing managed-surface occurrences the
        # remaining count must equal the registered count, so a stale or a
        # shadowing registration both fail.
        unrelated = {
            (entry["path"], entry["literal"]): entry["count"]
            for entry in registry.get("unrelated_literals", [])
        }
        scanned: set[str] = set()
        discovered: dict[tuple[str, str], int] = {}
        for raw_path in completed.stdout.splitlines():
            path = raw_path.replace("\\", "/")
            if (
                not path.startswith("plugins/inhere-dev-standards/")
                or path in excluded_exact
                or path.startswith(excluded_prefixes)
            ):
                continue
            try:
                text = (repository_root / path).read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            scanned.add(path)
            path_literals = {literal for (owner, literal) in unrelated if owner == path}
            try:
                literal_counts = _v2_unclassified_version_counts(
                    path, text, search_versions | path_literals
                )
            except ValueError as exc:
                findings.append(Finding("VERSION_SURFACE_UNKNOWN", path, str(exc)))
                continue
            for literal in sorted(path_literals):
                actual = literal_counts.get(literal, 0) - coverage.get((path, literal), 0)
                if actual != unrelated[(path, literal)]:
                    findings.append(Finding(
                        "VERSION_SURFACE_UNKNOWN",
                        path,
                        f"unrelated literal {literal} occurs {actual} times outside managed surfaces; "
                        f"registered {unrelated[(path, literal)]}",
                    ))
            for version, count in literal_counts.items():
                if version not in search_versions:
                    continue
                count -= unrelated.get((path, version), 0)
                if count > 0:
                    discovered[(path, version)] = count
        for owner, literal in sorted(set(unrelated)):
            if owner not in scanned:
                findings.append(Finding(
                    "VERSION_SURFACE_UNKNOWN",
                    owner,
                    f"unrelated literal {literal} is registered for a path outside the tracked scan scope",
                ))
        registered = {
            key: count
            for key, count in coverage.items()
            if (
                key[0].startswith("plugins/inhere-dev-standards/")
                and key[0] not in excluded_exact
                and key[1] in search_versions
            )
        }
        if discovered != registered:
            unknown = sorted(set(discovered) - set(registered))
            missing = sorted(set(registered) - set(discovered))
            mismatched = sorted(
                key
                for key in set(discovered) & set(registered)
                if discovered[key] != registered[key]
            )
            findings.append(Finding(
                "VERSION_SURFACE_UNKNOWN",
                _relative(registry_path, plugin_root),
                f"tracked discovery mismatch unknown={unknown} missing={missing} count={mismatched}",
            ))
    except subprocess.SubprocessError as exc:
        findings.append(Finding(
            "VERSION_SURFACE_UNKNOWN",
            _relative(registry_path, plugin_root),
            str(exc),
        ))
    return findings


def validate_project(plugin_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    findings.extend(validate_json_and_markdown(plugin_root))
    findings.extend(validate_schema_instances(plugin_root))
    findings.extend(validate_templates(plugin_root))
    findings.extend(validate_catalog_files(plugin_root))
    findings.extend(validate_routes(plugin_root))
    findings.extend(validate_workflow_semantics(plugin_root))
    findings.extend(validate_trusted_launcher_contracts(plugin_root))
    findings.extend(validate_release_tag_versions(plugin_root))
    findings.extend(validate_context_budget(plugin_root, SOURCE_REPOSITORY_ROOT))
    findings.extend(validate_legacy_version_surface_evidence(plugin_root))
    findings.extend(validate_version_surface_registry_v2(plugin_root))
    findings.extend(validate_secrets(plugin_root))
    return sorted(findings, key=lambda item: (item.code, item.path, item.message))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plugin-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--format", choices=("json", "text"), default="json")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = args.plugin_root.resolve(strict=False)
    findings = validate_project(root)
    payload = {"status": "PASS" if not findings else "FAIL", "finding_count": len(findings), "findings": [item.as_dict() for item in findings]}
    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"{payload['status']}: {payload['finding_count']} finding(s)")
        for item in findings:
            print(f"{item.code} {item.path}: {item.message}")
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())
