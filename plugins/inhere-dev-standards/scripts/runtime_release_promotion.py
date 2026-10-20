#!/usr/bin/env python3
"""Create one immutable IDEV-STD runtime without overwriting existing state."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any, NoReturn

from native_atomic_publish import (
    CreateNewResult,
    NativeAtomicPublishError,
    atomic_rename_create_new,
)


CONTRACT = "inhere-dev-standards://runtime-release-promotion/v1"
STRICT_SEMVER = re.compile(
    r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)
REVISION = re.compile(r"[0-9a-f]{40}")
REQUIRED_PLUGIN_FILES = (
    ".codex-plugin/plugin.json",
    "standards-catalog.json",
    "skills/inhere-load-standards/SKILL.md",
    "skills/inhere-load-standards/scripts/standards.py",
    "skills/inhere-load-standards/scripts/trusted_launcher.py",
)


RULE_PACK_MANIFEST = "rule-pack.json"
RULE_PACK_NAME = re.compile(r"[a-z][a-z0-9-]*")


class PromotionError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        resolved_paths: dict[str, str] | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.resolved_paths = resolved_paths or {}
        self.details = details or {}


class PromotionArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise PromotionError("STANDARDS_PROMOTION_INPUT_INVALID", message)


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _read_json(path: Path, code: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_strict_object)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise PromotionError(code, f"invalid JSON: {path}") from exc
    if not isinstance(value, dict):
        raise PromotionError(code, f"JSON root must be an object: {path}")
    return value


def _canonical_bytes(value: dict[str, Any]) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _emit(value: dict[str, Any]) -> None:
    sys.stdout.write(_canonical_bytes(value).decode("utf-8") + "\n")


def _error_payload(error: PromotionError) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "promotion_contract": CONTRACT,
        "status": error.code,
        "error": {"code": error.code, "message": error.message},
        "resolved_paths": error.resolved_paths,
        "actions": [],
    }
    if error.details:
        payload["details"] = error.details
    return payload


def _is_reparse(path: Path) -> bool:
    try:
        metadata = path.lstat()
    except OSError:
        return False
    if stat.S_ISLNK(metadata.st_mode):
        return True
    attributes = getattr(metadata, "st_file_attributes", 0)
    flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(attributes & flag)


def _reject_reparse_chain(path: Path, code: str) -> None:
    absolute = path.absolute()
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current /= part
        if current.exists() or current.is_symlink():
            if _is_reparse(current):
                raise PromotionError(
                    code,
                    f"reparse path component is forbidden: {current}",
                    resolved_paths={"unsafe_path": str(current)},
                )


def _absolute_directory(value: str, label: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise PromotionError(
            "STANDARDS_RUNTIME_PATH_UNSAFE",
            f"{label} must be an absolute directory",
            resolved_paths={label: value},
        )
    _reject_reparse_chain(path, "STANDARDS_RUNTIME_PATH_UNSAFE")
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise PromotionError(
            "STANDARDS_RUNTIME_PATH_UNSAFE",
            f"{label} is unavailable: {path}",
            resolved_paths={label: str(path)},
        ) from exc
    if not resolved.is_dir():
        raise PromotionError(
            "STANDARDS_RUNTIME_PATH_UNSAFE",
            f"{label} is not a directory: {resolved}",
            resolved_paths={label: str(resolved)},
        )
    return resolved


def _is_strict_child(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return path != root


def _git(repository: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", "-C", str(repository), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            timeout=60,
            check=check,
        )
    except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
        raise PromotionError(
            "STANDARDS_RUNTIME_GIT_INVALID",
            f"Git command failed for runtime: {repository}",
            resolved_paths={"runtime_repository": str(repository)},
        ) from exc


def _git_path(repository: Path, *args: str) -> Path:
    raw = _git(repository, *args).stdout.strip()
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = repository / candidate
    try:
        return candidate.resolve(strict=True)
    except OSError as exc:
        raise PromotionError(
            "STANDARDS_RUNTIME_NOT_SELF_CONTAINED",
            f"Git path is unavailable: {candidate}",
        ) from exc


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _inspect_runtime(
    repository: Path,
    *,
    release: str,
    revision: str,
    doctor_cwd: Path,
    run_doctor: bool = True,
    kind: str = "runtime",
) -> dict[str, Any]:
    _reject_reparse_chain(repository, "STANDARDS_RUNTIME_PATH_UNSAFE")
    if not repository.is_dir():
        raise PromotionError(
            "STANDARDS_RUNTIME_NOT_FOUND",
            f"runtime repository is missing: {repository}",
        )
    git_marker = repository / ".git"
    if not git_marker.is_dir() or _is_reparse(git_marker):
        raise PromotionError(
            "STANDARDS_RUNTIME_NOT_SELF_CONTAINED",
            "runtime .git must be a real directory",
            resolved_paths={"runtime_repository": str(repository)},
        )
    top = Path(_git(repository, "rev-parse", "--show-toplevel").stdout.strip()).resolve()
    if top != repository.resolve():
        raise PromotionError(
            "STANDARDS_RUNTIME_NOT_SELF_CONTAINED",
            "runtime repository root differs from Git top-level",
        )
    git_dir = _git_path(repository, "rev-parse", "--absolute-git-dir")
    common_dir = _git_path(repository, "rev-parse", "--git-common-dir")
    objects_dir = _git_path(repository, "rev-parse", "--git-path", "objects")
    if not all(_inside(path, repository) for path in (git_dir, common_dir, objects_dir)):
        raise PromotionError(
            "STANDARDS_RUNTIME_NOT_SELF_CONTAINED",
            "Git admin/common/object path escapes runtime repository",
        )
    alternates = objects_dir / "info" / "alternates"
    if alternates.exists():
        try:
            if alternates.read_text(encoding="utf-8").strip():
                raise PromotionError(
                    "STANDARDS_RUNTIME_NOT_SELF_CONTAINED",
                    "Git object alternates are forbidden",
                )
        except UnicodeError as exc:
            raise PromotionError(
                "STANDARDS_RUNTIME_NOT_SELF_CONTAINED",
                "Git object alternates are unreadable",
            ) from exc
    symbolic = _git(repository, "symbolic-ref", "-q", "HEAD", check=False)
    if symbolic.returncode != 1 or symbolic.stdout.strip():
        raise PromotionError(
            "STANDARDS_RUNTIME_NOT_DETACHED", "runtime HEAD must be detached"
        )
    actual_revision = _git(repository, "rev-parse", "HEAD").stdout.strip().lower()
    if actual_revision != revision:
        raise PromotionError(
            "STANDARDS_RUNTIME_REVISION_MISMATCH",
            f"runtime revision {actual_revision} differs from expected {revision}",
        )
    if _git(repository, "status", "--porcelain").stdout:
        raise PromotionError("STANDARDS_RUNTIME_DIRTY", "runtime repository is dirty")

    if kind == "pack":
        # A rule pack carries no Plugin; its content is checked by the
        # validator runtime, so only the manifest identity is read here.
        if not (repository / RULE_PACK_MANIFEST).is_file():
            raise PromotionError(
                "STANDARDS_RUNTIME_ENTRY_MISSING", f"required rule pack file is missing: {RULE_PACK_MANIFEST}"
            )
        pack_manifest = _read_json(repository / RULE_PACK_MANIFEST, "STANDARDS_RUNTIME_VERSION_MISMATCH")
        if pack_manifest.get("version") != release:
            raise PromotionError(
                "STANDARDS_RUNTIME_VERSION_MISMATCH",
                "rule pack version differs from requested release",
                details={"pack_version": pack_manifest.get("version"), "expected_release": release},
            )
        return {
            "runtime_repository": str(repository),
            "pack_name": pack_manifest.get("name"),
            "release": release,
            "revision": actual_revision,
            "root_role": "rule-pack",
            "detached": True,
            "clean": True,
            "self_contained": True,
            "doctor": "NOT_RUN",
        }

    plugin = repository / "plugins" / "inhere-dev-standards"
    for relative in REQUIRED_PLUGIN_FILES:
        if not (plugin / relative).is_file():
            raise PromotionError(
                "STANDARDS_RUNTIME_ENTRY_MISSING",
                f"required runtime file is missing: {relative}",
            )
    manifest = _read_json(
        plugin / ".codex-plugin" / "plugin.json", "STANDARDS_RUNTIME_VERSION_MISMATCH"
    )
    catalog = _read_json(
        plugin / "standards-catalog.json", "STANDARDS_RUNTIME_VERSION_MISMATCH"
    )
    if manifest.get("version") != release or catalog.get("plugin_version") != release:
        raise PromotionError(
            "STANDARDS_RUNTIME_VERSION_MISMATCH",
            "runtime Plugin/Catalog version differs from requested release",
            details={
                "manifest_version": manifest.get("version"),
                "catalog_version": catalog.get("plugin_version"),
                "expected_release": release,
            },
        )
    if run_doctor:
        # Runtime validation belongs to the release collection, not to whichever
        # bound workspace happened to invoke the producer.
        doctor = subprocess.run(
            [
                sys.executable,
                str(plugin / "skills" / "inhere-load-standards" / "scripts" / "standards.py"),
                "doctor",
                "--consumer",
                "--standards-root",
                str(plugin),
                "--workspace",
                str(doctor_cwd),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=doctor_cwd,
            timeout=120,
            check=False,
        )
        if doctor.returncode != 0:
            raise PromotionError(
                "STANDARDS_RUNTIME_DOCTOR_FAILED",
                "runtime consumer doctor failed",
                details={
                    "doctor_exit_code": doctor.returncode,
                    "doctor_stdout": doctor.stdout,
                    "doctor_stderr": doctor.stderr,
                },
            )
    return {
        "runtime_repository": str(repository),
        "plugin_root": str(plugin),
        "release": release,
        "revision": actual_revision,
        "root_role": "runtime-release",
        "detached": True,
        "clean": True,
        "self_contained": True,
        "doctor": "PASS" if run_doctor else "NOT_RUN",
    }


def _target_state(
    target: Path, *, release: str, revision: str, doctor_cwd: Path, kind: str = "runtime"
) -> tuple[str, dict[str, Any]]:
    if not target.exists() and not target.is_symlink():
        return "ABSENT", {}
    if _is_reparse(target):
        raise PromotionError(
            "STANDARDS_RUNTIME_PATH_UNSAFE", "target runtime is a reparse path"
        )
    try:
        identity = _inspect_runtime(
            target, release=release, revision=revision, doctor_cwd=doctor_cwd, kind=kind
        )
    except PromotionError as exc:
        if exc.code == "STANDARDS_RUNTIME_PATH_UNSAFE":
            raise
        return "CONFLICT", {"conflict_code": exc.code, "conflict_message": exc.message}
    return "SAME", identity


def _pack_releases_root(releases_root_value: str) -> tuple[Path, Path]:
    """Resolve ``<rr>/packs/<name>`` without requiring it to exist yet.

    Only the collection root ``rr`` must already exist; ``packs`` and
    ``packs/<name>`` are checked for reparse points and created by apply.
    """
    candidate = Path(releases_root_value)
    if (
        not candidate.is_absolute()
        or candidate.parent.name != "packs"
        or RULE_PACK_NAME.fullmatch(candidate.name) is None
    ):
        raise PromotionError(
            "STANDARDS_RUNTIME_PATH_UNSAFE",
            "pack mode needs --releases-root <collection>/packs/<name>",
            resolved_paths={"releases_root": releases_root_value},
        )
    collection = _absolute_directory(str(candidate.parents[1]), "collection_root")
    pack_root = collection / "packs" / candidate.name
    for path in (collection / "packs", pack_root):
        _reject_reparse_chain(path, "STANDARDS_RUNTIME_PATH_UNSAFE")
        if path.exists() and not path.is_dir():
            raise PromotionError(
                "STANDARDS_RUNTIME_PATH_UNSAFE", f"not a directory: {path}", resolved_paths={"path": str(path)}
            )
    return collection, pack_root


def _validate_pack_content(collection: Path, validator_release: str, source: Path) -> dict[str, Any]:
    """Run the published validator runtime's ``validate --rule-pack``.

    A FAIL with RULE_PACK_INVALID or RULE_PACK_CORE_TOO_OLD is the pack's fault; anything else (missing
    or broken validator) is an input problem of this promotion.
    """
    if STRICT_SEMVER.fullmatch(validator_release) is None:
        raise PromotionError("STANDARDS_PROMOTION_INPUT_INVALID", "validator release must be strict SemVer")
    plugin = collection / validator_release / "plugins" / "inhere-dev-standards"
    script = plugin / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
    if not script.is_file():
        raise PromotionError(
            "STANDARDS_PROMOTION_INPUT_INVALID",
            f"validator runtime {validator_release} is not published under {collection}",
            resolved_paths={"validator_root": str(plugin)},
        )
    completed = subprocess.run(
        [sys.executable, str(script), "validate", "--rule-pack", str(source),
         "--standards-root", str(plugin), "--consumer-mode"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=collection, timeout=120, check=False,
    )
    details = {"validate_exit_code": completed.returncode, "validate_stdout": completed.stdout,
               "validate_stderr": completed.stderr}
    try:
        result = json.loads(completed.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        result = {}
    if completed.returncode == 0 and result.get("status") == "PASS":
        return {"validator_release": validator_release, "status": "PASS"}
    errors = result.get("errors") if isinstance(result, dict) else None
    if (
        result.get("status") == "FAIL"
        and isinstance(errors, list) and errors
        and isinstance(errors[0], dict) and errors[0].get("code") in {"RULE_PACK_INVALID", "RULE_PACK_CORE_TOO_OLD"}
    ):
        code = errors[0]["code"]
        raise PromotionError(
            code,
            "rule pack failed validation" if code == "RULE_PACK_INVALID"
            else "rule pack needs a newer core than the validator release",
            details=details,
        )
    raise PromotionError(
        "STANDARDS_PROMOTION_INPUT_INVALID", "validator runtime could not validate the rule pack", details=details
    )


def _selection(
    source_value: str,
    releases_root_value: str,
    release: str,
    revision: str,
    *,
    kind: str = "runtime",
    validator_release: str | None = None,
) -> tuple[Path, Path, Path, dict[str, Any], str, str]:
    if STRICT_SEMVER.fullmatch(release) is None:
        raise PromotionError(
            "STANDARDS_RELEASE_INVALID", "release must be strict SemVer"
        )
    revision = revision.lower()
    if REVISION.fullmatch(revision) is None:
        raise PromotionError(
            "STANDARDS_RUNTIME_REVISION_MISMATCH", "revision must be 40 lowercase hex"
        )
    source = _absolute_directory(source_value, "source")
    if kind == "pack":
        if validator_release is None:
            raise PromotionError("STANDARDS_PROMOTION_INPUT_INVALID", "--pack requires --validator-release")
        collection, releases_root = _pack_releases_root(releases_root_value)
        doctor_cwd = collection
    else:
        releases_root = _absolute_directory(releases_root_value, "releases_root")
        doctor_cwd = releases_root
    target = releases_root / release
    if not _is_strict_child(target, releases_root) or target.parent != releases_root:
        raise PromotionError(
            "STANDARDS_RUNTIME_PATH_UNSAFE", "target is not a direct collection child"
        )
    source_identity = _inspect_runtime(
        source, release=release, revision=revision, doctor_cwd=doctor_cwd, kind=kind
    )
    token_payload = {
        "promotion_contract": CONTRACT,
        "source": str(source),
        "releases_root": str(releases_root),
        "release": release,
        "revision": revision,
        "target": str(target),
    }
    if kind == "pack":
        if source_identity.get("pack_name") != releases_root.name:
            raise PromotionError(
                "STANDARDS_RUNTIME_VERSION_MISMATCH",
                "rule pack name differs from the packs/<name> target",
                details={"pack_name": source_identity.get("pack_name"), "target_name": releases_root.name},
            )
        source_identity["validation"] = _validate_pack_content(collection, str(validator_release), source)
        token_payload.update(pack=True, validator_release=validator_release)
    token = hashlib.sha256(_canonical_bytes(token_payload)).hexdigest()[:24]
    return source, releases_root, target, source_identity, token, revision


def preview(
    source_value: str,
    releases_root_value: str,
    release: str,
    revision: str,
    *,
    kind: str = "runtime",
    validator_release: str | None = None,
) -> dict[str, Any]:
    source, root, target, source_identity, token, revision = _selection(
        source_value, releases_root_value, release, revision, kind=kind, validator_release=validator_release
    )
    state, target_identity = _target_state(
        target, release=release, revision=revision, doctor_cwd=root, kind=kind
    )
    if state == "CONFLICT":
        raise PromotionError(
            "STANDARDS_RUNTIME_VERSION_CONFLICT",
            "canonical runtime target exists with a different identity",
            resolved_paths={"target": str(target)},
            details=target_identity,
        )
    return {
        "promotion_contract": CONTRACT,
        "status": "PREVIEW",
        "planned_result": "ALREADY_PRESENT" if state == "SAME" else "CREATED",
        "run_id": f"promotion-{token}",
        "staging_token": token,
        "source": str(source),
        "releases_root": str(root),
        "release": release,
        "revision": revision,
        "target_path": str(target),
        "source_identity": source_identity,
        "target_identity": target_identity or None,
        "actions": [],
    }


def _exclusive_write(path: Path, payload: dict[str, Any]) -> None:
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise PromotionError(
            "STANDARDS_PROMOTION_STAGING_CONFLICT",
            f"promotion owner claim already exists: {path}",
        ) from exc
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(_canonical_bytes(payload) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        try:
            path.unlink()
        except OSError:
            pass
        raise


def _read_owner(path: Path) -> dict[str, Any] | None:
    if not path.is_file() or _is_reparse(path):
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_strict_object)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _force_writable_then_retry(func, path, exc) -> None:
    """rmtree onexc hook: Git object files are read-only (notably on Windows);
    clear the read-only bit once and retry, otherwise re-raise the original error."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        raise exc


def _cleanup_owned_staging(
    staging: Path,
    owner_path: Path,
    *,
    root: Path,
    token: str,
    run_id: str,
) -> None:
    owner = _read_owner(owner_path)
    if owner != {"promotion_contract": CONTRACT, "run_id": run_id, "staging_token": token}:
        raise PromotionError(
            "STANDARDS_PROMOTION_CLEANUP_FAILED",
            "staging ownership cannot be proven; preserving staging",
            resolved_paths={"staging": str(staging), "owner_claim": str(owner_path)},
        )
    if not _is_strict_child(staging, root) or staging.parent != root:
        raise PromotionError(
            "STANDARDS_PROMOTION_CLEANUP_FAILED", "staging path escaped collection root"
        )
    if staging.exists() or staging.is_symlink():
        if _is_reparse(staging):
            raise PromotionError(
                "STANDARDS_PROMOTION_CLEANUP_FAILED",
                "staging became a reparse path; preserving it",
            )
        try:
            shutil.rmtree(staging, onexc=_force_writable_then_retry)
        except OSError as exc:
            raise PromotionError(
                "STANDARDS_PROMOTION_CLEANUP_FAILED",
                f"staging removal failed: {exc}",
                resolved_paths={"staging": str(staging)},
            ) from exc
    try:
        owner_path.unlink()
    except OSError as exc:
        raise PromotionError(
            "STANDARDS_PROMOTION_CLEANUP_FAILED",
            f"owner claim removal failed: {exc}",
            resolved_paths={"owner_claim": str(owner_path)},
        ) from exc


def _promotion_create_new(source: Path, target: Path) -> CreateNewResult:
    try:
        return atomic_rename_create_new(source, target)
    except NativeAtomicPublishError as exc:
        code = (
            "STANDARDS_PROMOTION_ATOMIC_RENAME_UNAVAILABLE"
            if exc.code == "NATIVE_ATOMIC_PUBLISH_UNAVAILABLE"
            else "STANDARDS_PROMOTION_ATOMIC_RENAME_FAILED"
        )
        raise PromotionError(code, str(exc)) from exc


def apply(
    source_value: str,
    releases_root_value: str,
    release: str,
    revision: str,
    staging_token: str | None,
    *,
    kind: str = "runtime",
    validator_release: str | None = None,
) -> dict[str, Any]:
    source, root, target, source_identity, expected_token, revision = _selection(
        source_value, releases_root_value, release, revision, kind=kind, validator_release=validator_release
    )
    if staging_token is None or staging_token != expected_token:
        raise PromotionError(
            "STANDARDS_PROMOTION_TOKEN_INVALID",
            "apply requires the exact token from preview with identical inputs",
        )
    run_id = f"promotion-{expected_token}"
    state, target_identity = _target_state(
        target, release=release, revision=revision, doctor_cwd=root, kind=kind
    )
    if state == "SAME":
        return {
            "promotion_contract": CONTRACT,
            "status": "ALREADY_PRESENT",
            "run_id": run_id,
            "staging_token": expected_token,
            "source": str(source),
            "releases_root": str(root),
            "release": release,
            "revision": revision,
            "target_path": str(target),
            "source_identity": source_identity,
            "target_identity": target_identity,
            "actions": [],
        }
    if state == "CONFLICT":
        raise PromotionError(
            "STANDARDS_RUNTIME_VERSION_CONFLICT",
            "canonical runtime target exists with a different identity",
            resolved_paths={"target": str(target)},
            details=target_identity,
        )

    if kind == "pack":
        # packs/<name> was only path-checked by the selection; create it now.
        for path in (root.parent, root):
            _reject_reparse_chain(path, "STANDARDS_RUNTIME_PATH_UNSAFE")
            path.mkdir(exist_ok=True)
    staging = root / f".{release}.staging-{expected_token}"
    owner_path = root / f".{release}.staging-{expected_token}.owner.json"
    if staging.exists() or staging.is_symlink() or owner_path.exists() or owner_path.is_symlink():
        raise PromotionError(
            "STANDARDS_PROMOTION_STAGING_CONFLICT",
            "staging or owner claim already exists; preserving it",
            resolved_paths={"staging": str(staging), "owner_claim": str(owner_path)},
        )
    owner = {
        "promotion_contract": CONTRACT,
        "run_id": run_id,
        "staging_token": expected_token,
    }
    _exclusive_write(owner_path, owner)
    promoted = False
    try:
        clone = subprocess.run(
            [
                "git",
                "clone",
                "--quiet",
                "--no-local",
                "--no-hardlinks",
                "--no-checkout",
                str(source),
                str(staging),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            check=False,
        )
        if clone.returncode != 0:
            raise PromotionError(
                "STANDARDS_PROMOTION_MATERIALIZATION_FAILED",
                "self-contained runtime clone failed",
                details={"git_exit_code": clone.returncode, "git_stderr": clone.stderr},
            )
        checkout = _git(staging, "checkout", "-q", "--detach", revision, check=False)
        if checkout.returncode != 0:
            raise PromotionError(
                "STANDARDS_PROMOTION_MATERIALIZATION_FAILED",
                "detached checkout failed",
                details={"git_exit_code": checkout.returncode, "git_stderr": checkout.stderr},
            )
        staging_identity = _inspect_runtime(
            staging, release=release, revision=revision, doctor_cwd=root, kind=kind
        )
        state, target_identity = _target_state(
            target, release=release, revision=revision, doctor_cwd=root, kind=kind
        )
        if state == "SAME":
            _cleanup_owned_staging(
                staging, owner_path, root=root, token=expected_token, run_id=run_id
            )
            return {
                "promotion_contract": CONTRACT,
                "status": "ALREADY_PRESENT",
                "run_id": run_id,
                "staging_token": expected_token,
                "source": str(source),
                "releases_root": str(root),
                "release": release,
                "revision": revision,
                "target_path": str(target),
                "source_identity": source_identity,
                "target_identity": target_identity,
                "actions": ["materialize", "reconcile-existing"],
            }
        if state == "CONFLICT":
            raise PromotionError(
                "STANDARDS_RUNTIME_VERSION_CONFLICT",
                "canonical target appeared with a different identity",
                details=target_identity,
            )
        create_new_result = _promotion_create_new(staging, target)
        promoted = create_new_result is CreateNewResult.CREATED
        if create_new_result is CreateNewResult.EXISTS:
            state, target_identity = _target_state(
                target, release=release, revision=revision, doctor_cwd=root, kind=kind
            )
            if state == "SAME":
                _cleanup_owned_staging(
                    staging, owner_path, root=root, token=expected_token, run_id=run_id
                )
                return {
                    "promotion_contract": CONTRACT,
                    "status": "ALREADY_PRESENT",
                    "run_id": run_id,
                    "staging_token": expected_token,
                    "source": str(source),
                    "releases_root": str(root),
                    "release": release,
                    "revision": revision,
                    "target_path": str(target),
                    "source_identity": source_identity,
                    "target_identity": target_identity,
                    "actions": ["materialize", "atomic-create-race-reconciled"],
                }
            raise PromotionError(
                "STANDARDS_RUNTIME_VERSION_CONFLICT",
                "canonical target appeared during atomic promotion",
                details=target_identity,
            )
        owner_path.unlink()
        target_identity = _inspect_runtime(
            target, release=release, revision=revision, doctor_cwd=root, kind=kind
        )
        return {
            "promotion_contract": CONTRACT,
            "status": "CREATED",
            "run_id": run_id,
            "staging_token": expected_token,
            "source": str(source),
            "releases_root": str(root),
            "release": release,
            "revision": revision,
            "target_path": str(target),
            "source_identity": source_identity,
            "staging_identity": staging_identity,
            "target_identity": target_identity,
            "actions": ["claim-staging", "materialize", "detach", "atomic-create"],
        }
    except BaseException as exc:
        if not promoted:
            try:
                _cleanup_owned_staging(
                    staging, owner_path, root=root, token=expected_token, run_id=run_id
                )
            except PromotionError as cleanup_error:
                if isinstance(exc, PromotionError) and exc.code == cleanup_error.code:
                    raise
                raise cleanup_error from exc
        raise


def _parser() -> argparse.ArgumentParser:
    parser = PromotionArgumentParser(
        description="Create one immutable IDEV-STD runtime without replacement."
    )
    parser.add_argument("operation", choices=("preview", "apply"))
    parser.add_argument("--source", required=True)
    parser.add_argument("--releases-root", required=True)
    parser.add_argument("--release", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--staging-token")
    parser.add_argument("--pack", action="store_true", help="promote a rule pack to <collection>/packs/<name>")
    parser.add_argument("--validator-release", help="published runtime that validates the rule pack (with --pack)")
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        arguments = _parser().parse_args(argv)
        if arguments.operation == "preview":
            if arguments.staging_token is not None:
                raise PromotionError(
                    "STANDARDS_PROMOTION_TOKEN_INVALID",
                    "preview does not accept a staging token",
                )
            result = preview(
                arguments.source,
                arguments.releases_root,
                arguments.release,
                arguments.revision,
                kind="pack" if arguments.pack else "runtime",
                validator_release=arguments.validator_release,
            )
        else:
            result = apply(
                arguments.source,
                arguments.releases_root,
                arguments.release,
                arguments.revision,
                arguments.staging_token,
                kind="pack" if arguments.pack else "runtime",
                validator_release=arguments.validator_release,
            )
        _emit(result)
        return 0
    except PromotionError as exc:
        _emit(_error_payload(exc))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
