#!/usr/bin/env python3
"""Select and dispatch one workspace-pinned IDEV-STD runtime.

This file is intentionally Python-stdlib-only and self-contained.  Installed
Plugins, managed shims, and container images copy this exact Adapter before a
versioned runtime has been selected; full trust remains owned by the selected
release's Loader, Resolver, and Trusted Launcher.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Sequence


SELECTION_CONTRACT = "inhere-dev-standards://runtime-selection/v1"
BOOTSTRAP_ADAPTER_VERSION = "1.0.0"
PLUGIN_NAME = "inhere-dev-standards"
RELEASES_ROOT_ENV = "IDEV_STD_RELEASES_ROOT"
EXACT_ROOT_ENV = "INHERE_DEV_STANDARDS_ROOT"
HOME_ENV = "IDEV_STD_HOME"
CONFIG_ENV = "IDEV_STD_CONFIG"
HOME_DIR_NAME = ".idevstd"
CONFIG_FILE_NAME = "config.json"
DEFAULT_RELEASES_DIR = "releases"
DISPATCH_MARKER_ENV = "IDEV_STD_DISPATCHED_PLUGIN_ROOT"
MIGRATION_TARGET_COMMANDS = frozenset({"pin", "init"})
USER_SCOPE_COMMANDS = frozenset({"skill-shims"})
CAPABILITY_RE = re.compile(r"^[a-z][a-z0-9-]*$")
CONFIG_SCALAR_KEYS = ("releases_root", "python", "default_release")
CONFIG_PACK_NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")
SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
REVISION_RE = re.compile(r"^[0-9a-f]{40}$")
MANAGED_BLOCK_BEGIN = b"<!-- BEGIN INHERE DEV STANDARDS v:1 -->"


class LocatorError(ValueError):
    def __init__(
        self, code: str, message: str, resolved_paths: dict[str, str] | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.resolved_paths = resolved_paths or {}


@dataclass(frozen=True)
class SelectedRuntime:
    status: str
    binding_status: str
    workspace_root: str
    manifest_path: str | None
    selection_source: str
    standards_release: str
    standards_revision_pin: str | None
    runtime_repository_root: str
    plugin_root: str
    resolver_path: str
    loader_skill_path: str
    trusted_launcher_path: str
    entry_mode: str
    command_mode: str
    dispatch_required: bool
    selection_contract: str = SELECTION_CONTRACT
    bootstrap_adapter_version: str = BOOTSTRAP_ADAPTER_VERSION
    capabilities: tuple[str, ...] = ()


def _json_object(raw: bytes, code: str, subject: str) -> dict[str, Any]:
    def reject_constant(value: str) -> None:
        raise ValueError(f"non-finite JSON number: {value}")

    def reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    try:
        value = json.loads(
            raw.decode("utf-8-sig"),
            object_pairs_hook=reject_duplicates,
            parse_constant=reject_constant,
        )
    except (UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise LocatorError(code, f"invalid JSON in {subject}: {exc}") from exc
    if not isinstance(value, dict):
        raise LocatorError(code, f"JSON root must be an object: {subject}")
    return value


def _read_json(path: Path, code: str) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise LocatorError(code, f"cannot read JSON file: {path}") from exc
    return _json_object(raw, code, str(path))


def _is_absolute(value: str) -> bool:
    return PureWindowsPath(value).is_absolute() or PurePosixPath(value).is_absolute()


def _absolute_directory(value: str | None, code: str, label: str) -> Path:
    if not value or not _is_absolute(value):
        raise LocatorError(code, f"{label} must be an absolute directory", {label: value or ""})
    path = Path(value)
    _assert_no_reparse(path, include_missing_tail=False, code=code)
    if not path.is_dir():
        raise LocatorError(code, f"{label} is not a directory: {value}", {label: value})
    return path.resolve(strict=True)


def _is_reparse(path: Path) -> bool:
    try:
        metadata = path.lstat()
    except OSError:
        return False
    return path.is_symlink() or bool(
        getattr(metadata, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _assert_no_reparse(
    path: Path, *, include_missing_tail: bool, code: str = "STANDARDS_RUNTIME_PATH_UNSAFE"
) -> None:
    candidate = path.absolute()
    parts = candidate.parts
    if not parts:
        raise LocatorError(code, f"empty path is unsafe: {path}")
    current = Path(parts[0])
    for part in parts[1:]:
        current /= part
        if not os.path.lexists(current):
            if include_missing_tail:
                continue
            break
        if _is_reparse(current):
            raise LocatorError(code, f"reparse path component is forbidden: {current}")


def _strict_semver(value: Any) -> str:
    if not isinstance(value, str) or SEMVER_RE.fullmatch(value) is None:
        raise LocatorError(
            "WORKSPACE_MANIFEST_INVALID", "standards_release must be strict major.minor.patch"
        )
    return value


def _strict_revision(value: Any, *, required: bool = False) -> str | None:
    if value is None and not required:
        return None
    if not isinstance(value, str) or REVISION_RE.fullmatch(value) is None:
        raise LocatorError(
            "WORKSPACE_MANIFEST_INVALID", "standards_revision must be a lowercase 40-hex Git revision"
        )
    return value


def _managed_entries(candidates: Sequence[Path]) -> list[Path]:
    result: list[Path] = []
    for candidate in candidates:
        for name in ("AGENTS.md", "CLAUDE.md"):
            entry = candidate / name
            try:
                if entry.is_file() and MANAGED_BLOCK_BEGIN in entry.read_bytes():
                    result.append(entry)
            except OSError:
                continue
    return result


def _binding(start: str | Path | None) -> dict[str, Any]:
    path = Path(start or Path.cwd()).resolve(strict=False)
    if path.is_file():
        path = path.parent
    candidates = (path, *path.parents)
    managed = _managed_entries(candidates)
    for candidate in candidates:
        manifest = candidate / "standards.json"
        if not os.path.lexists(manifest):
            continue
        _assert_no_reparse(manifest, include_missing_tail=False, code="WORKSPACE_MANIFEST_INVALID")
        if not manifest.is_file():
            raise LocatorError(
                "WORKSPACE_MANIFEST_INVALID", f"standards.json is not a regular file: {manifest}"
            )
        return {
            "binding_status": "BOUND",
            "workspace_root": candidate.resolve(strict=True),
            "manifest_path": manifest.resolve(strict=True),
        }
    if managed:
        raise LocatorError(
            "WORKSPACE_BINDING_BROKEN",
            "managed IDEV-STD entry exists but standards.json is missing",
            {"managed_entry_files": "; ".join(str(item) for item in managed)},
        )
    return {"binding_status": "UNBOUND", "workspace_root": path, "manifest_path": None}


def _manifest_pin(path: Path) -> tuple[str | None, str | None]:
    manifest = _read_json(path, "WORKSPACE_MANIFEST_INVALID")
    if manifest.get("$schema") != "inhere-dev-standards://workspace-manifest/v1":
        raise LocatorError("WORKSPACE_MANIFEST_INVALID", "unsupported workspace manifest schema")
    release = manifest.get("standards_release")
    revision = manifest.get("standards_revision")
    return (_strict_semver(release) if release is not None else None, _strict_revision(revision))


def _git_head(repository: Path) -> str:
    try:
        completed = subprocess.run(
            ["git", "-C", str(repository), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise LocatorError(
            "STANDARDS_ENTRYPOINT_MISMATCH",
            f"selected runtime is not a readable Git repository: {repository}; "
            "do not execute standards.py from the Plugin cache; use the managed "
            "runtime_locator.py to select the workspace-pinned runtime",
        ) from exc
    revision = completed.stdout.strip().lower()
    if completed.returncode != 0 or REVISION_RE.fullmatch(revision) is None:
        raise LocatorError(
            "STANDARDS_ENTRYPOINT_MISMATCH",
            f"selected runtime is not a readable Git repository: {repository}; "
            "do not execute standards.py from the Plugin cache; use the managed "
            "runtime_locator.py to select the workspace-pinned runtime",
        )
    return revision


def _global_home(environ: dict[str, str] | os._Environ[str]) -> Path:
    """The global idevstd directory: IDEV_STD_HOME, else ~/.idevstd (Go route.Home)."""
    explicit = environ.get(HOME_ENV)
    if explicit:
        if not _is_absolute(explicit):
            raise LocatorError(
                "STANDARDS_RELEASES_ROOT_MISSING", f"{HOME_ENV} must be an absolute path: {explicit}"
            )
        return Path(os.path.normpath(explicit))
    try:
        return Path.home() / HOME_DIR_NAME
    except (RuntimeError, KeyError) as exc:
        raise LocatorError(
            "STANDARDS_RELEASES_ROOT_MISSING", f"cannot determine the home directory: {exc}"
        ) from exc


def _config_file(environ: dict[str, str] | os._Environ[str]) -> Path | None:
    """The config file to read, in the same order as Go route.LocateConfig.

    IDEV_STD_CONFIG > $IDEV_STD_HOME/config.json > the legacy
    ~/.config/idev-std/config.json (read only). None means no file exists.
    """
    explicit = environ.get(CONFIG_ENV)
    if explicit:
        path = Path(os.path.normpath(explicit))
        return path if path.is_file() else None
    current = _global_home(environ) / CONFIG_FILE_NAME
    if current.is_file():
        return current
    try:
        legacy = Path.home() / ".config" / "idev-std" / CONFIG_FILE_NAME
    except (RuntimeError, KeyError):
        return None
    return legacy if legacy.is_file() else None


def _config_releases_root(path: Path | None) -> str:
    """The config's releases_root, validating the file like Go route.LoadConfig."""
    if path is None:
        return ""

    def invalid(detail: str) -> LocatorError:
        return LocatorError("STANDARDS_RELEASES_ROOT_MISSING", f"config {path}: {detail}")

    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise invalid(f"cannot be read as JSON: {exc}") from exc
    if not isinstance(document, dict):
        raise invalid("is not a JSON object")
    for key, value in document.items():
        if key == "core":
            if not isinstance(value, dict) or not all(isinstance(v, str) for v in value.values()):
                raise invalid("core must be an object of strings")
            unknown = sorted(set(value) - {"source"})
            if unknown:
                raise invalid(f"unknown key core.{unknown[0]}")
        elif key == "packs":
            if not isinstance(value, dict) or not all(
                isinstance(entry, dict) and all(isinstance(v, str) for v in entry.values())
                for entry in value.values()
            ):
                raise invalid("packs must map pack names to objects of strings")
            for name, entry in value.items():
                for sub in entry:
                    if sub != "source" or not CONFIG_PACK_NAME_RE.match(name):
                        raise invalid(f"unknown key packs.{name}.{sub}")
        elif key in CONFIG_SCALAR_KEYS:
            if not isinstance(value, str):
                raise invalid(f"{key} must be a string")
        else:
            raise invalid(f"unknown key {key!r}")
    return document.get("releases_root", "")


def default_releases_root(
    explicit: str | None = None, environ: dict[str, str] | os._Environ[str] | None = None
) -> tuple[str, str] | None:
    """Resolve the releases root with the same chain as the Go binary.

    Returns (root, source) with source one of flag, env, config, default, or
    None when nothing is configured. Priority: explicit argument >
    IDEV_STD_RELEASES_ROOT > config releases_root > $IDEV_STD_HOME/releases
    (default ~/.idevstd/releases). The built-in default only counts while the
    directory exists, so an installed Plugin without a global home keeps its
    previous behaviour. Callers apply this only when no environment variable
    and no exact root selected a runtime.
    """
    environ = os.environ if environ is None else environ
    chosen: tuple[str, str] | None = None
    if explicit:
        chosen = explicit, "flag"
    elif environ.get(RELEASES_ROOT_ENV):
        chosen = environ[RELEASES_ROOT_ENV], "env"
    else:
        from_config = _config_releases_root(_config_file(environ))
        if from_config:
            chosen = from_config, "config"
        else:
            default = _global_home(environ) / DEFAULT_RELEASES_DIR
            if default.is_dir():
                chosen = str(default), "default"
    if chosen is None:
        return None
    if not _is_absolute(chosen[0]):
        raise LocatorError(
            "STANDARDS_RELEASES_ROOT_MISSING", f"releases root must be an absolute path: {chosen[0]}"
        )
    return os.path.normpath(chosen[0]), chosen[1]


def _catalog_capabilities(catalog_path: Path) -> tuple[str, ...]:
    """The catalog's declared capabilities; a missing or malformed field means none.

    Only identity checks are fail closed. A runtime that declares nothing (or
    something unreadable) is simply never chosen for capability-gated work.
    """
    declared = _read_json(catalog_path, "STANDARDS_RUNTIME_VERSION_MISMATCH").get("capabilities")
    if not isinstance(declared, list):
        return ()
    names = [item for item in declared if isinstance(item, str) and CAPABILITY_RE.match(item)]
    if len(names) != len(declared):
        return ()
    return tuple(dict.fromkeys(names))


def _target_paths(plugin_root: Path) -> dict[str, Path]:
    loader = plugin_root / "skills" / "inhere-load-standards"
    return {
        "plugin_manifest": plugin_root / ".codex-plugin" / "plugin.json",
        "catalog": plugin_root / "standards-catalog.json",
        "loader_skill_path": loader / "SKILL.md",
        "resolver_path": loader / "scripts" / "standards.py",
        "trusted_launcher_path": loader / "scripts" / "trusted_launcher.py",
    }


def _bootstrap_plugin_root(adapter_path: Path | None = None) -> Path | None:
    script = (adapter_path or Path(__file__)).resolve(strict=False)
    try:
        candidate = script.parents[3]
    except IndexError:
        return None
    entries = _target_paths(candidate)
    if all(entries[key].is_file() for key in ("plugin_manifest", "catalog", "resolver_path")):
        return candidate.resolve(strict=True)
    return None


def _validate_target(
    plugin_root: Path,
    release: str | None,
    revision_pin: str | None,
    expected_revision: str | None,
) -> tuple[str, str, Path, dict[str, Path]]:
    _assert_no_reparse(plugin_root, include_missing_tail=False)
    if not plugin_root.is_dir():
        raise LocatorError(
            "STANDARDS_RUNTIME_NOT_FOUND", f"selected Plugin root does not exist: {plugin_root}"
        )
    resolved_plugin = plugin_root.resolve(strict=True)
    entries = _target_paths(resolved_plugin)
    missing = [str(path) for path in entries.values() if not path.is_file()]
    if missing:
        raise LocatorError(
            "STANDARDS_RUNTIME_NOT_FOUND",
            "selected runtime is missing required entries",
            {"missing": "; ".join(missing)},
        )
    plugin_manifest = _read_json(entries["plugin_manifest"], "STANDARDS_RUNTIME_VERSION_MISMATCH")
    catalog = _read_json(entries["catalog"], "STANDARDS_RUNTIME_VERSION_MISMATCH")
    plugin_version = plugin_manifest.get("version")
    catalog_version = catalog.get("plugin_version")
    actual_release = _strict_semver(plugin_version)
    if release is not None and release != actual_release:
        raise LocatorError(
            "STANDARDS_RUNTIME_VERSION_MISMATCH",
            f"runtime release {actual_release} does not match selected {release}",
        )
    if catalog_version != actual_release:
        raise LocatorError(
            "STANDARDS_RUNTIME_VERSION_MISMATCH",
            f"Plugin and Catalog versions differ: {actual_release} != {catalog_version}",
        )
    repository = resolved_plugin.parents[1]
    actual_revision = _git_head(repository)
    compare_revision = expected_revision or revision_pin
    if compare_revision is not None and actual_revision != compare_revision:
        raise LocatorError(
            "SESSION_FINGERPRINT_CHANGED",
            f"expected runtime revision {compare_revision}, selected {actual_revision}",
        )
    return actual_release, actual_revision, repository, entries


class RuntimeLocator:
    @staticmethod
    def resolve(
        workspace: str | Path | None,
        explicit_plugin_root: str | None = None,
        releases_root: str | None = None,
        requested_release: str | None = None,
        expected_revision: str | None = None,
        entry_mode: str = "universal",
        command_mode: str = "consumer",
        migration_target: bool = False,
        user_scope: bool = False,
    ) -> SelectedRuntime:
        if user_scope:
            # A user-scope command belongs to the user, not to a workspace: the
            # release is named explicitly and no workspace pin is read or
            # compared. Every identity check of the target still applies.
            if command_mode not in USER_SCOPE_COMMANDS:
                raise LocatorError(
                    "STANDARDS_SELECTION_CONFLICT",
                    "--user-scope is only accepted by: " + ", ".join(sorted(USER_SCOPE_COMMANDS)),
                )
            if requested_release is None or explicit_plugin_root or migration_target:
                raise LocatorError(
                    "STANDARDS_SELECTION_CONFLICT",
                    "--user-scope requires --release and excludes --standards-root and --migration-target",
                )
            if entry_mode != "universal":
                raise LocatorError(
                    "STANDARDS_SELECTION_CONFLICT", "--user-scope is not available to the trusted entry"
                )
        if migration_target:
            # The target of a pin migration is chosen by version, never by the
            # workspace pin, so only the commands that rewrite the pin may ask
            # for it. Every identity check below still applies to the target.
            if command_mode not in MIGRATION_TARGET_COMMANDS:
                raise LocatorError(
                    "STANDARDS_SELECTION_CONFLICT",
                    "--migration-target is only accepted by: " + ", ".join(sorted(MIGRATION_TARGET_COMMANDS)),
                )
            if requested_release is None or explicit_plugin_root:
                raise LocatorError(
                    "STANDARDS_SELECTION_CONFLICT",
                    "--migration-target requires --release and excludes --standards-root",
                )
            if entry_mode != "universal":
                raise LocatorError(
                    "STANDARDS_SELECTION_CONFLICT", "--migration-target is not available to the trusted entry"
                )
        if explicit_plugin_root and requested_release:
            raise LocatorError(
                "STANDARDS_SELECTION_CONFLICT",
                "--standards-root and --release are mutually exclusive",
            )
        if entry_mode not in {"universal", "trusted"}:
            raise LocatorError("STANDARDS_SELECTION_CONFLICT", f"unsupported entry mode: {entry_mode}")
        expected_revision = _strict_revision(expected_revision)
        if user_scope:
            binding = {
                "binding_status": "UNBOUND",
                "workspace_root": Path(workspace or Path.cwd()).resolve(strict=False),
                "manifest_path": None,
            }
        else:
            binding = _binding(workspace)
        manifest_release: str | None = None
        manifest_revision: str | None = None
        if binding["manifest_path"] is not None:
            manifest_release, manifest_revision = _manifest_pin(binding["manifest_path"])

        environment_collection = os.environ.get(RELEASES_ROOT_ENV)
        selected_collection = releases_root if releases_root is not None else environment_collection
        if (
            releases_root is None
            and not environment_collection
            and not explicit_plugin_root
            and not os.environ.get(EXACT_ROOT_ENV)
        ):
            fallback = default_releases_root()
            selected_collection = fallback[0] if fallback else None
        selected_release: str | None = None
        selection_source: str
        if explicit_plugin_root:
            plugin_root = _absolute_directory(
                explicit_plugin_root, "STANDARDS_RUNTIME_NOT_FOUND", "standards_root"
            )
            selection_source = "explicit-plugin-root"
            selected_release = manifest_release
        elif requested_release is not None:
            selected_release = _strict_semver(requested_release)
            collection = _absolute_directory(
                selected_collection,
                "STANDARDS_RELEASES_ROOT_MISSING",
                "releases_root",
            )
            plugin_root = collection / selected_release / "plugins" / PLUGIN_NAME
            selection_source = "migration-target" if migration_target else "explicit-release"
        elif selected_collection is not None and binding["binding_status"] == "BOUND":
            if manifest_release is None:
                raise LocatorError(
                    "STANDARDS_RELEASE_PIN_REQUIRED",
                    "bound collection consumer requires standards_release",
                )
            selected_release = manifest_release
            collection = _absolute_directory(
                selected_collection,
                "STANDARDS_RELEASES_ROOT_MISSING",
                "releases_root",
            )
            plugin_root = collection / selected_release / "plugins" / PLUGIN_NAME
            selection_source = "workspace-release-pin"
        elif selected_collection is not None:
            _absolute_directory(
                selected_collection,
                "STANDARDS_RELEASES_ROOT_MISSING",
                "releases_root",
            )
            raise LocatorError(
                "STANDARDS_RELEASE_PIN_REQUIRED",
                "unbound collection selection requires --release",
            )
        else:
            exact_environment = os.environ.get(EXACT_ROOT_ENV)
            if exact_environment:
                plugin_root = _absolute_directory(
                    exact_environment, "STANDARDS_RUNTIME_NOT_FOUND", "standards_root"
                )
                selection_source = "exact-environment"
                selected_release = manifest_release
            else:
                installed_root = _bootstrap_plugin_root()
                if installed_root is None:
                    raise LocatorError(
                        "STANDARDS_RELEASES_ROOT_MISSING",
                        "fixed Bootstrap Adapter requires IDEV_STD_RELEASES_ROOT or an exact root",
                    )
                plugin_root = installed_root
                selection_source = "installed-plugin"
                selected_release = manifest_release

        actual_release, actual_revision, repository, entries = _validate_target(
            plugin_root, selected_release, None if migration_target else manifest_revision, expected_revision
        )
        if manifest_release is not None and actual_release != manifest_release and not migration_target:
            raise LocatorError(
                "STANDARDS_RUNTIME_VERSION_MISMATCH",
                "exact recovery root does not match the workspace release pin",
            )
        marker = os.environ.get(DISPATCH_MARKER_ENV)
        resolved_plugin = plugin_root.resolve(strict=True)
        if marker:
            if Path(marker).resolve(strict=False) != resolved_plugin:
                raise LocatorError(
                    "STANDARDS_DISPATCH_LOOP",
                    "an exact target attempted to dispatch to a different runtime",
                )
            dispatch_required = False
        else:
            dispatch_required = resolved_plugin != _bootstrap_plugin_root()
        return SelectedRuntime(
            status="SELECTED",
            binding_status=binding["binding_status"],
            workspace_root=str(binding["workspace_root"]),
            manifest_path=str(binding["manifest_path"]) if binding["manifest_path"] else None,
            selection_source=selection_source,
            standards_release=actual_release,
            standards_revision_pin=manifest_revision,
            runtime_repository_root=str(repository),
            plugin_root=str(resolved_plugin),
            resolver_path=str(entries["resolver_path"]),
            loader_skill_path=str(entries["loader_skill_path"]),
            trusted_launcher_path=str(entries["trusted_launcher_path"]),
            entry_mode=entry_mode,
            command_mode=command_mode,
            dispatch_required=dispatch_required,
            capabilities=_catalog_capabilities(entries["catalog"]),
        )


def _selection_payload(selected: SelectedRuntime) -> dict[str, Any]:
    return asdict(selected)


def _error_payload(error: LocatorError) -> dict[str, Any]:
    return {
        "selection_contract": SELECTION_CONTRACT,
        "bootstrap_adapter_version": BOOTSTRAP_ADAPTER_VERSION,
        "status": "ERROR",
        "error": {"code": error.code, "message": str(error)},
        "resolved_paths": error.resolved_paths,
    }


def _add_selection_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--workspace")
    parser.add_argument("--standards-root")
    parser.add_argument("--releases-root")
    parser.add_argument("--release")
    parser.add_argument("--expected-revision")
    parser.add_argument("--entry", choices=("universal", "trusted"), default="universal")
    parser.add_argument("--command-mode", default="consumer")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="runtime_locator", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    select = sub.add_parser("select", help="select one runtime and emit runtime-selection/v1")
    _add_selection_args(select)
    select.add_argument(
        "--migration-target", action="store_true",
        help="select --release as the target of a pin migration instead of requiring the workspace pin",
    )
    select.add_argument(
        "--user-scope", action="store_true",
        help="select --release for a user-scope command without reading any workspace pin",
    )
    trusted = sub.add_parser("exec-trusted", help="exec the selected release Trusted Launcher")
    _add_selection_args(trusted)
    trusted.set_defaults(entry="trusted")
    trusted.add_argument("launcher_args", nargs=argparse.REMAINDER)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        selected = RuntimeLocator.resolve(
            args.workspace,
            explicit_plugin_root=args.standards_root,
            releases_root=args.releases_root,
            requested_release=args.release,
            expected_revision=args.expected_revision,
            entry_mode=args.entry,
            command_mode=args.command_mode,
            migration_target=getattr(args, "migration_target", False),
            user_scope=getattr(args, "user_scope", False),
        )
        if args.command == "select":
            print(json.dumps(_selection_payload(selected), ensure_ascii=False, sort_keys=True))
            return 0
        launcher_args = list(args.launcher_args)
        if launcher_args[:1] == ["--"]:
            launcher_args = launcher_args[1:]
        environment = os.environ.copy()
        environment[DISPATCH_MARKER_ENV] = selected.plugin_root
        # subprocess.run instead of os.execv: exec on Windows spawns a child
        # and returns console control immediately, losing the exit status.
        completed = subprocess.run(
            [sys.executable, selected.trusted_launcher_path, *launcher_args],
            env=environment,
            check=False,
        )
        return completed.returncode
    except LocatorError as exc:
        print(json.dumps(_error_payload(exc), ensure_ascii=False, sort_keys=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())
