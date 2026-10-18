#!/usr/bin/env python3
"""Generate and safely manage the Universal IDEV-STD Loader discovery shim."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path, PurePath, PurePosixPath
from typing import Any


PLUGIN_ROOT = Path(__file__).resolve().parents[3]
PLUGIN_SCRIPTS = PLUGIN_ROOT / "scripts"
if str(PLUGIN_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(PLUGIN_SCRIPTS))

from schema_validator import SchemaValidationError, validate_instance


INSTALLER_ID = "inhere-dev-standards/universal-loader-shim@1.0.0"
MANIFEST_NAME = ".inhere-dev-standards-loader.json"
OWNED_RELATIVE = "inhere-load-standards/SKILL.md"
LOCATOR_RELATIVE = "inhere-load-standards/scripts/runtime_locator.py"
OWNED_RELATIVES = (OWNED_RELATIVE, LOCATOR_RELATIVE)
ADAPTER_SKILL_DIRS = {"universal": ".agents", "claude": ".claude"}
DEFAULT_ADAPTER = "universal"
FRONTMATTER_RE = re.compile(r"\A---\s*\n(?P<body>.*?)\n---\s*\n", re.DOTALL)
NAME_FIELD_RE = re.compile(r"^name:\s*(?P<value>.+?)\s*$", re.MULTILINE)
TOKEN_RE = re.compile(r"\{\{([a-z_]+)\}\}")
SECRET_RE = re.compile(r"(?i)(?:api[_-]?key|password|secret|access[_-]?token)\s*[:=]|BEGIN [A-Z ]*PRIVATE KEY")
WINDOWS_ABSOLUTE_RE = re.compile(r"(?m)^[A-Za-z]:[\\/]")


class SkillShimError(RuntimeError):
    def __init__(self, code: str, message: str, resolved_paths: dict[str, str] | None = None):
        super().__init__(message)
        self.code = code
        self.resolved_paths = resolved_paths or {}


def _sha256(payload: bytes) -> str:
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _strict_json(raw: str) -> Any:
    def reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate key: {key}")
            result[key] = value
        return result

    return json.loads(raw, object_pairs_hook=reject_duplicates)


def _path_is_link_or_reparse(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        attributes = path.lstat().st_file_attributes
    except (AttributeError, FileNotFoundError, OSError):
        return False
    return bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _assert_no_reparse_components(path: Path) -> None:
    absolute = path.absolute()
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current /= part
        if (current.exists() or current.is_symlink()) and _path_is_link_or_reparse(current):
            raise SkillShimError(
                "SKILL_SHIM_TARGET_INVALID",
                f"target contains a link or reparse component: {current}",
                {"target": str(absolute)},
            )


def _require_absolute_path(path: PurePath, label: str) -> None:
    if not path.is_absolute():
        raise SkillShimError("SKILL_SHIM_TARGET_INVALID", f"{label} must be absolute")


def _is_root_or_home(path: PurePath, home: PurePath) -> bool:
    return path.parent == path or path == home


def _is_within(path: PurePath, parent: PurePath) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def resolve_target(
    scope: str,
    workspace: str | None,
    explicit_target: str | None,
    plugin_root: Path,
    allow_test_fixture: bool = False,
    adapter: str = DEFAULT_ADAPTER,
) -> tuple[Path, Path | None]:
    if scope not in {"workspace", "user"}:
        raise SkillShimError("SKILL_SHIM_TARGET_INVALID", f"unsupported scope: {scope}")
    if adapter not in ADAPTER_SKILL_DIRS:
        raise SkillShimError("SKILL_SHIM_TARGET_INVALID", f"unsupported adapter: {adapter}")
    workspace_root: Path | None = None
    if workspace is not None:
        raw_workspace = Path(workspace)
        _require_absolute_path(raw_workspace, "workspace")
        _assert_no_reparse_components(raw_workspace)
        try:
            workspace_root = raw_workspace.resolve(strict=True)
        except OSError as exc:
            raise SkillShimError("SKILL_SHIM_TARGET_INVALID", f"workspace does not exist: {workspace}") from exc
        if not workspace_root.is_dir() or workspace_root.parent == workspace_root:
            raise SkillShimError("SKILL_SHIM_TARGET_INVALID", f"unsafe workspace: {workspace_root}")

    skills_parent = ADAPTER_SKILL_DIRS[adapter]
    if scope == "workspace":
        if workspace_root is None or explicit_target is not None:
            raise SkillShimError(
                "SKILL_SHIM_TARGET_INVALID",
                "workspace scope requires --workspace and does not accept --target",
            )
        target = workspace_root / skills_parent / "skills"
    else:
        if explicit_target is None:
            target = Path.home() / skills_parent / "skills"
        else:
            target = Path(explicit_target)
            _require_absolute_path(target, "user target")

    _assert_no_reparse_components(target)
    target = target.resolve(strict=False)
    home = Path.home().resolve(strict=False)
    if _is_root_or_home(target, home):
        raise SkillShimError("SKILL_SHIM_TARGET_INVALID", f"unsafe target: {target}")
    if scope == "user":
        repository_root = plugin_root.resolve(strict=False).parents[1]
        forbidden = [plugin_root.resolve(strict=False), repository_root]
        if workspace_root is not None:
            forbidden.append(workspace_root)
        fixture_root = (
            repository_root / "tmp" / "idev-std"
            / "universal-agent-adapter" / "fixtures"
        ).resolve(strict=False)
        protected_overlap = any(_is_within(target, item) for item in forbidden)
        if protected_overlap and not (allow_test_fixture and _is_within(target, fixture_root)):
            raise SkillShimError("SKILL_SHIM_TARGET_INVALID", f"user target overlaps a protected root: {target}")
    return target, workspace_root


def _canonical_loader_name(plugin_root: Path) -> str:
    loader = plugin_root / "skills" / "inhere-load-standards" / "SKILL.md"
    try:
        text = loader.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise SkillShimError("SKILL_SHIM_RUNTIME_REQUIRED", f"canonical Loader is unavailable: {loader}") from exc
    match = FRONTMATTER_RE.search(text)
    if not match:
        raise SkillShimError("SKILL_SHIM_RUNTIME_REQUIRED", "canonical Loader frontmatter is missing")
    names = [item.group("value") for item in NAME_FIELD_RE.finditer(match.group("body"))]
    if names != ["inhere-load-standards"]:
        raise SkillShimError("SKILL_SHIM_RUNTIME_REQUIRED", "canonical Loader frontmatter is invalid")
    return names[0]


def render_shim(plugin_root: Path) -> bytes:
    canonical_name = _canonical_loader_name(plugin_root)
    template_path = plugin_root / "templates" / "UNIVERSAL.skill-shim.md"
    try:
        template = template_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SkillShimError("SKILL_SHIM_RUNTIME_REQUIRED", f"shim template is unavailable: {template_path}") from exc
    tokens = set(TOKEN_RE.findall(template))
    if tokens != {"name"}:
        raise SkillShimError("SKILL_SHIM_RUNTIME_REQUIRED", f"unexpected shim template fields: {sorted(tokens)}")
    rendered = template.replace("{{name}}", canonical_name)
    if TOKEN_RE.search(rendered):
        raise SkillShimError("SKILL_SHIM_RUNTIME_REQUIRED", "unresolved shim template field")
    forbidden = (
        "rules-router-gates.md", "inhere-doc-workflow", "inhere-run-supmode",
        "inhere-create-handoff", "D:\\work\\", "/opt/inhere-dev-standards",
    )
    if any(item in rendered for item in forbidden) or WINDOWS_ABSOLUTE_RE.search(rendered) or SECRET_RE.search(rendered):
        raise SkillShimError("SKILL_SHIM_RUNTIME_REQUIRED", "shim contains forbidden copied or physical content")
    return rendered.encode("utf-8")


def render_owned_files(plugin_root: Path) -> dict[str, bytes]:
    locator = plugin_root / "skills" / "inhere-load-standards" / "scripts" / "runtime_locator.py"
    if _path_is_link_or_reparse(locator) or not locator.is_file():
        raise SkillShimError(
            "SKILL_SHIM_RUNTIME_REQUIRED",
            f"canonical Runtime Locator is unavailable or unsafe: {locator}",
        )
    try:
        locator_payload = locator.read_bytes()
    except OSError as exc:
        raise SkillShimError(
            "SKILL_SHIM_RUNTIME_REQUIRED", f"canonical Runtime Locator is unreadable: {locator}"
        ) from exc
    return {
        OWNED_RELATIVE: render_shim(plugin_root),
        LOCATOR_RELATIVE: locator_payload,
    }


def _manifest_payload(
    scope: str,
    target: Path,
    plugin_version: str,
    owned_files: dict[str, bytes],
    adapter: str = DEFAULT_ADAPTER,
) -> dict[str, Any]:
    if tuple(owned_files) != OWNED_RELATIVES:
        raise SkillShimError("SKILL_SHIM_RUNTIME_REQUIRED", "managed shim owned file set is not exact")
    return {
        "schema_version": 1,
        "installer": INSTALLER_ID,
        "plugin_version": plugin_version,
        "scope": scope,
        "adapter": adapter,
        "target": str(target),
        "owned_files": [
            {"path": relative, "sha256": _sha256(owned_files[relative])}
            for relative in OWNED_RELATIVES
        ],
    }


def _json_bytes(payload: dict[str, Any]) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _owned_path(target: Path, relative: str = OWNED_RELATIVE) -> Path:
    path = target
    for part in PurePosixPath(relative).parts:
        path /= part
    return path


def _assert_exact_owned_tree(target: Path, manifest: dict[str, Any]) -> None:
    skill_root = _owned_path(target).parent
    allowed_files = {item["path"] for item in manifest["owned_files"]}
    allowed_directories = {
        str(PurePosixPath(relative).parent)
        for relative in allowed_files
        if str(PurePosixPath(relative).parent) != "."
    }
    for item in skill_root.rglob("*"):
        if _path_is_link_or_reparse(item):
            raise SkillShimError("SKILL_SHIM_CONFLICT", f"unsafe content exists in managed Skill directory: {item}")
        relative = item.relative_to(target).as_posix()
        if item.is_file() and relative not in allowed_files:
            raise SkillShimError("SKILL_SHIM_CONFLICT", f"unknown content exists in managed Skill directory: {item}")
        if item.is_dir() and relative not in allowed_directories:
            raise SkillShimError("SKILL_SHIM_CONFLICT", f"unknown directory exists in managed Skill directory: {item}")


def _load_owned_manifest(
    plugin_root: Path, target: Path, scope: str, adapter: str = DEFAULT_ADAPTER
) -> dict[str, Any]:
    manifest_path = target / MANIFEST_NAME
    if _path_is_link_or_reparse(manifest_path) or not manifest_path.is_file():
        raise SkillShimError("SKILL_SHIM_OWNERSHIP_INVALID", f"ownership manifest is missing or unsafe: {manifest_path}")
    try:
        manifest = _strict_json(manifest_path.read_text(encoding="utf-8"))
        validate_instance(
            manifest,
            plugin_root / "schemas" / "universal-skill-install.schema.json",
            instance_name="universal_skill_install",
        )
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError, SchemaValidationError) as exc:
        raise SkillShimError("SKILL_SHIM_OWNERSHIP_INVALID", f"ownership manifest is invalid: {exc}") from exc
    if manifest["target"] != str(target) or manifest["scope"] != scope:
        raise SkillShimError("SKILL_SHIM_OWNERSHIP_INVALID", "ownership target or scope does not match")
    if manifest.get("adapter", DEFAULT_ADAPTER) != adapter:
        raise SkillShimError("SKILL_SHIM_OWNERSHIP_INVALID", "ownership adapter does not match")
    if [item.get("path") for item in manifest["owned_files"]] != list(OWNED_RELATIVES):
        raise SkillShimError("SKILL_SHIM_OWNERSHIP_INVALID", "ownership file set must be exact")
    for owned in manifest["owned_files"]:
        path = _owned_path(target, owned["path"])
        if _path_is_link_or_reparse(path) or not path.is_file():
            raise SkillShimError("SKILL_SHIM_DRIFT", f"owned shim file is missing or unsafe: {path}")
        actual = _sha256(path.read_bytes())
        if actual != owned["sha256"]:
            raise SkillShimError("SKILL_SHIM_DRIFT", f"owned shim hash drift: {path}")
    _assert_exact_owned_tree(target, manifest)
    return manifest


def _inspect_install_state(
    plugin_root: Path, target: Path, scope: str, adapter: str = DEFAULT_ADAPTER
) -> dict[str, Any] | None:
    manifest_path = target / MANIFEST_NAME
    skill_root = _owned_path(target).parent
    if not target.exists():
        return None
    if _path_is_link_or_reparse(target) or not target.is_dir():
        raise SkillShimError("SKILL_SHIM_TARGET_INVALID", f"target is not a regular directory: {target}")
    if manifest_path.exists() or manifest_path.is_symlink():
        return _load_owned_manifest(plugin_root, target, scope, adapter)
    if skill_root.exists() or skill_root.is_symlink():
        raise SkillShimError("SKILL_SHIM_CONFLICT", f"unmanaged Loader Skill conflicts with install: {skill_root}")
    return None


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _assert_no_reparse_components(path.parent)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def manage(
    operation: str,
    scope: str,
    workspace: str | None,
    explicit_target: str | None,
    plugin_root: Path,
    plugin_version: str,
    root_role: str,
    standards_dirty: bool,
    apply: bool = False,
    allow_test_fixture: bool = False,
    adapter: str = DEFAULT_ADAPTER,
) -> dict[str, Any]:
    if operation not in {"preview", "install", "verify", "uninstall"}:
        raise SkillShimError("SKILL_SHIM_TARGET_INVALID", f"unsupported operation: {operation}")
    target, workspace_root = resolve_target(
        scope, workspace, explicit_target, plugin_root, allow_test_fixture, adapter
    )
    owned_files = render_owned_files(plugin_root)
    desired_manifest = _manifest_payload(scope, target, plugin_version, owned_files, adapter)
    manifest_bytes = _json_bytes(desired_manifest)
    owned_paths = {relative: _owned_path(target, relative) for relative in OWNED_RELATIVES}
    manifest_path = target / MANIFEST_NAME
    existing = _inspect_install_state(plugin_root, target, scope, adapter)

    requires_runtime = apply or operation == "verify"
    if requires_runtime and (root_role != "runtime-release" or standards_dirty):
        raise SkillShimError(
            "SKILL_SHIM_RUNTIME_REQUIRED",
            "shim verification or mutation requires a clean runtime release",
            {"standards_root": str(plugin_root), "target": str(target)},
        )

    base = {
        "command": "skill-shims",
        "operation": operation,
        "scope": scope,
        "adapter": adapter,
        "target": str(target),
        "workspace_root": str(workspace_root) if workspace_root else None,
        "standards_root": str(plugin_root),
        "plugin_version": plugin_version,
        "apply": apply,
    }

    if operation == "verify":
        if existing is None:
            raise SkillShimError("SKILL_SHIM_OWNERSHIP_INVALID", f"managed shim is not installed: {target}")
        if existing != desired_manifest or any(
            owned_paths[relative].read_bytes() != payload
            for relative, payload in owned_files.items()
        ):
            raise SkillShimError("SKILL_SHIM_DRIFT", "installed shim does not match the active runtime release")
        return {**base, "status": "VERIFIED", "owned_files": desired_manifest["owned_files"]}

    if operation == "uninstall":
        if existing is None:
            raise SkillShimError("SKILL_SHIM_OWNERSHIP_INVALID", f"managed shim is not installed: {target}")
        actions = [
            {
                "action": "remove",
                "path": str(owned_paths[owned["path"]]),
                "sha256": owned["sha256"],
            }
            for owned in existing["owned_files"]
        ] + [
            {"action": "remove", "path": str(manifest_path), "sha256": _sha256(manifest_path.read_bytes())},
        ]
        if apply:
            _assert_no_reparse_components(target)
            if any(_path_is_link_or_reparse(path) for path in owned_paths.values()) or _path_is_link_or_reparse(manifest_path):
                raise SkillShimError("SKILL_SHIM_TARGET_INVALID", "owned uninstall path became unsafe")
            for relative in reversed(OWNED_RELATIVES):
                owned_paths[relative].unlink()
            manifest_path.unlink()
            for directory in (owned_paths[LOCATOR_RELATIVE].parent, owned_paths[OWNED_RELATIVE].parent):
                try:
                    directory.rmdir()
                except OSError:
                    pass
        return {**base, "status": "UNINSTALLED" if apply else "PREVIEW", "actions": actions}

    file_actions = {
        relative: "create" if existing is None else (
            "unchanged" if owned_paths[relative].read_bytes() == payload else "update"
        )
        for relative, payload in owned_files.items()
    }
    manifest_action = "create" if existing is None else (
        "unchanged" if existing == desired_manifest else "update"
    )
    actions = [
        {
            "action": file_actions[relative],
            "path": str(owned_paths[relative]),
            "sha256": _sha256(payload),
        }
        for relative, payload in owned_files.items()
    ] + [
        {"action": manifest_action, "path": str(manifest_path), "sha256": _sha256(manifest_bytes)},
    ]
    files_changed = any(action != "unchanged" for action in file_actions.values())
    if operation == "install" and apply and (files_changed or manifest_action != "unchanged"):
        _assert_no_reparse_components(target)
        for relative, payload in owned_files.items():
            if file_actions[relative] != "unchanged":
                _atomic_write(owned_paths[relative], payload)
        if manifest_action != "unchanged":
            _atomic_write(manifest_path, manifest_bytes)
    status = "PREVIEW" if operation == "preview" or not apply else (
        "UNCHANGED" if not files_changed and manifest_action == "unchanged" else "APPLIED"
    )
    return {**base, "status": status, "actions": actions, "owned_files": desired_manifest["owned_files"]}
