#!/usr/bin/env python3
"""Independently verify a completed trusted-launcher evidence directory."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence


PLUGIN_ROOT = Path(__file__).resolve().parents[1]
LAUNCHER_PATH = PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts" / "trusted_launcher.py"
SPEC = importlib.util.spec_from_file_location("inhere_trusted_launcher", LAUNCHER_PATH)
assert SPEC and SPEC.loader
launcher = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = launcher
SPEC.loader.exec_module(launcher)

SCHEMA_VALIDATOR_PATH = PLUGIN_ROOT / "scripts" / "schema_validator.py"
SCHEMA_SPEC = importlib.util.spec_from_file_location("inhere_schema_validator_for_trusted", SCHEMA_VALIDATOR_PATH)
assert SCHEMA_SPEC and SCHEMA_SPEC.loader
schema_validator = importlib.util.module_from_spec(SCHEMA_SPEC)
sys.modules[SCHEMA_SPEC.name] = schema_validator
SCHEMA_SPEC.loader.exec_module(schema_validator)

COMPATIBILITY_PATH = PLUGIN_ROOT / "references" / "trusted-launcher-compatibility.json"
CATALOG_PATH = PLUGIN_ROOT / "standards-catalog.json"
ARTIFACT_ROLE_FILENAMES = (
    ("resolver_argv", "resolver-argv.json"),
    ("resolver_stdout", "resolver-stdout.json"),
    ("resolver_stderr", "resolver-stderr.txt"),
    ("resolver_process", "resolver-process.json"),
    ("launcher_manifest", "launcher-manifest.json"),
    ("bundle", "bundle.json"),
    ("claude_argv", "claude-argv.json"),
    ("claude_stream", "claude-stream.jsonl"),
    ("claude_stderr", "claude-stderr.txt"),
    ("claude_process", "claude-process.json"),
    ("claude_final", "claude-final.json"),
)
ARTIFACT_FILENAMES = {role: filename for role, filename in ARTIFACT_ROLE_FILENAMES}


class EvidenceError(ValueError):
    pass


def _is_reparse(stat_result: os.stat_result) -> bool:
    return bool(getattr(stat_result, "st_file_attributes", 0) & 0x400)


def _safe_run_root(run_dir: Path) -> Path:
    absolute = Path(os.path.abspath(run_dir))
    try:
        metadata = absolute.lstat()
    except OSError as exc:
        raise EvidenceError("run path is missing or unreadable") from exc
    if absolute.is_symlink() or _is_reparse(metadata) or not stat.S_ISDIR(metadata.st_mode):
        raise EvidenceError("run path is not a safe directory")
    try:
        resolved = absolute.resolve(strict=True)
    except OSError as exc:
        raise EvidenceError("run path cannot be resolved") from exc
    if os.path.normcase(str(resolved)) != os.path.normcase(str(absolute)):
        raise EvidenceError("run path crosses a symlink or reparse point")
    return resolved


def _safe_artifact(root: Path, filename: str) -> Path:
    if not filename or Path(filename).name != filename or "/" in filename or "\\" in filename:
        raise EvidenceError(f"artifact path escapes run root: {filename!r}")
    path = root / filename
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise EvidenceError(f"missing or unsafe artifact: {filename}") from exc
    if path.is_symlink() or _is_reparse(metadata) or not stat.S_ISREG(metadata.st_mode):
        raise EvidenceError(f"artifact is not a safe regular file: {filename}")
    try:
        resolved = path.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise EvidenceError(f"artifact escapes run root: {filename}") from exc
    if resolved.parent != root or resolved.name != filename:
        raise EvidenceError(f"artifact is not a direct run-root child: {filename}")
    return resolved


def _safe_plugin_file(path: Path, role: str) -> tuple[Path, bytes]:
    try:
        return launcher._strict_file(path, PLUGIN_ROOT, role)
    except launcher.TrustedLaunchError as exc:
        raise EvidenceError(f"unsafe Plugin {role}: {exc}") from exc


def _load(path: Path, *, root: Path | None = None) -> Any:
    if root is not None:
        path = _safe_artifact(root, path.name)
    else:
        try:
            metadata = path.lstat()
        except OSError as exc:
            raise EvidenceError(f"missing or unsafe artifact: {path.name}") from exc
        if path.is_symlink() or _is_reparse(metadata) or not stat.S_ISREG(metadata.st_mode):
            raise EvidenceError(f"missing or unsafe artifact: {path.name}")
    try:
        return launcher.strict_json_loads(path.read_bytes())
    except launcher.TrustedLaunchError as exc:
        raise EvidenceError(f"invalid strict JSON: {path.name}: {exc}") from exc


def _git_output(repository: Path, *args: str) -> str:
    try:
        completed = subprocess.run(
            ["git", "-C", str(repository), *args],
            capture_output=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise EvidenceError(f"Plugin Git provenance unavailable: {args[0]}") from exc
    if completed.returncode != 0:
        raise EvidenceError(f"Plugin Git provenance command failed: {args[0]}")
    try:
        return completed.stdout.decode("utf-8", errors="strict").strip()
    except UnicodeDecodeError as exc:
        raise EvidenceError("Plugin Git provenance output is not UTF-8") from exc


def _verify_plugin_provenance(candidate_revision: str) -> None:
    repository = PLUGIN_ROOT.parents[1].resolve(strict=True)
    top = Path(_git_output(repository, "rev-parse", "--show-toplevel")).resolve(strict=True)
    if top != repository:
        raise EvidenceError("Plugin Git toplevel mismatch")
    head = _git_output(repository, "rev-parse", "HEAD")
    if not re.fullmatch(r"[0-9a-f]{40,64}", head):
        raise EvidenceError("Plugin Git HEAD is not a full revision")
    if head != candidate_revision:
        raise EvidenceError("Plugin Git HEAD does not match candidate revision")
    plugin_relative = PLUGIN_ROOT.resolve(strict=True).relative_to(repository).as_posix()
    plugin_status = _git_output(
        repository,
        "status",
        "--porcelain",
        "--",
        plugin_relative,
    )
    if plugin_status:
        raise EvidenceError("Plugin tree is dirty")


def _verify_compatibility(
    index: dict[str, Any], manifest: dict[str, Any], bundle: dict[str, Any], report: dict[str, Any]
) -> dict[str, Any]:
    _, compatibility_raw = _safe_plugin_file(COMPATIBILITY_PATH, "compatibility policy")
    _, catalog_raw = _safe_plugin_file(CATALOG_PATH, "catalog")
    try:
        compatibility = launcher.strict_json_loads(compatibility_raw)
        catalog = launcher.strict_json_loads(catalog_raw)
    except launcher.TrustedLaunchError as exc:
        raise EvidenceError(f"compatibility policy or catalog is invalid strict JSON: {exc}") from exc
    if not isinstance(compatibility, dict) or not isinstance(catalog, dict):
        raise EvidenceError("compatibility policy or catalog is not an object")
    schema_validator.validate_instance(
        compatibility,
        PLUGIN_ROOT / "schemas" / "trusted-launcher-compatibility.schema.json",
        instance_name="trusted_launcher_compatibility",
    )
    compatibility_hash = launcher.sha256_bytes(compatibility_raw)
    if manifest["input_hashes"].get("compatibility") != compatibility_hash:
        raise EvidenceError("compatibility policy hash mismatch")

    trusted_entrypoint = catalog.get("agent_entrypoints", {}).get("claude", {}).get("trusted_launcher", {})
    launcher_identity = bundle["payload"]["launcher"]
    schemas = compatibility["schemas"]
    expected = {
        "plugin_version": (compatibility["plugin_version"], manifest["plugin_version"], catalog.get("plugin_version"), launcher.PLUGIN_VERSION),
        "standards_version": (compatibility["standards_version"], catalog.get("standards_version")),
        "launcher_version": (compatibility["launcher_version"], manifest["launcher_version"], launcher_identity.get("version"), launcher.LAUNCHER_VERSION),
        "bundle_schema": (schemas["bundle"], bundle.get("$schema")),
        "report_schema": (schemas["report"], report.get("$schema")),
        "manifest_schema": (schemas["manifest"], manifest.get("$schema")),
        "evidence_index_schema": (schemas["evidence_index"], index.get("$schema")),
    }
    for name, values in expected.items():
        if not values or any(value != values[0] for value in values[1:]):
            raise EvidenceError(f"compatibility tuple mismatch: {name}")
    claude_version = launcher_identity.get("claude", {}).get("version")
    if claude_version not in compatibility["claude_cli"]["supported_versions"]:
        raise EvidenceError("Claude CLI version is not compatibility-approved")
    if compatibility["claude_cli"].get("unknown_version") != "fail_closed":
        raise EvidenceError("compatibility unknown-version policy is not fail closed")
    if compatibility.get("trusted_failure_fallback") != "forbidden" or trusted_entrypoint.get("fallback") != "forbidden":
        raise EvidenceError("trusted fallback is not forbidden")
    return compatibility


def _verify_resolver_response_policy(compatibility: dict[str, Any], resolver_argv: Any) -> None:
    """Bind trusted evidence to the full Resolver response independently of the launcher."""

    if compatibility.get("resolver_response") != "full":
        raise EvidenceError("compatibility Resolver response policy is not full")
    if not isinstance(resolver_argv, list) or not all(isinstance(value, str) for value in resolver_argv):
        raise EvidenceError("Resolver argv is not a string array")
    response_positions = [index for index, value in enumerate(resolver_argv) if value == "--response"]
    if len(response_positions) != 1:
        raise EvidenceError("Resolver argv must contain exactly one --response full binding")
    response_index = response_positions[0]
    if response_index + 1 >= len(resolver_argv) or resolver_argv[response_index + 1] != "full":
        raise EvidenceError("Resolver argv response binding is not full")


def verify(run_dir: Path) -> dict[str, Any]:
    root = _safe_run_root(run_dir)
    index_path = _safe_artifact(root, "evidence-index.json")
    completion_path = _safe_artifact(root, "completion.json")
    index = _load(index_path, root=root)
    completion = _load(completion_path, root=root)
    schema_validator.validate_instance(index, PLUGIN_ROOT / "schemas" / "trusted-launcher-evidence-index.schema.json")
    payload = index["payload"]
    expected_index_digest = launcher.sha256_bytes(launcher.canonical_json_bytes(payload))
    if index["evidence_index_sha256"] != expected_index_digest:
        raise EvidenceError("evidence index digest mismatch")
    _verify_plugin_provenance(payload["candidate_revision"])
    if completion != {
        "$schema": "inhere-dev-standards://trusted-launcher-completion/v1",
        "run_id": payload["run_id"],
        "evidence_index_sha256": expected_index_digest,
        "outcome": "PASS",
    }:
        raise EvidenceError("completion marker mismatch")
    if completion_path.stat().st_mtime_ns < index_path.stat().st_mtime_ns:
        raise EvidenceError("completion predates evidence index")

    artifacts = payload["artifacts"]
    roles = [item["role"] for item in artifacts]
    paths = [item["path"] for item in artifacts]
    if len(roles) != len(set(roles)) or len(paths) != len(set(paths)):
        raise EvidenceError("duplicate artifact role or path")
    actual_mapping = [(item["role"], item["path"]) for item in artifacts]
    if actual_mapping != list(ARTIFACT_ROLE_FILENAMES):
        raise EvidenceError(f"artifact role/path mapping mismatch: {actual_mapping!r}")
    listed = set(paths)
    actual = {path.name for path in root.iterdir()}
    allowed = listed | {"evidence-index.json", "completion.json", "sterile-cwd"}
    if actual != allowed:
        raise EvidenceError(f"extra or missing artifacts: actual={sorted(actual)} expected={sorted(allowed)}")
    if any(path.name.endswith(".partial") for path in root.iterdir()):
        raise EvidenceError("partial artifact remains")
    for item in artifacts:
        path = _safe_artifact(root, item["path"])
        data = path.read_bytes()
        if len(data) != item["byte_length"] or launcher.sha256_bytes(data) != item["sha256"]:
            raise EvidenceError(f"artifact size/hash mismatch: {path.name}")

    manifest = _load(root / ARTIFACT_FILENAMES["launcher_manifest"], root=root)
    bundle = _load(root / ARTIFACT_FILENAMES["bundle"], root=root)
    report = _load(root / ARTIFACT_FILENAMES["claude_final"], root=root)
    resolver_raw = _safe_artifact(root, ARTIFACT_FILENAMES["resolver_stdout"]).read_bytes()
    schema_validator.validate_instance(manifest, PLUGIN_ROOT / "schemas" / "trusted-launcher-manifest.schema.json")
    schema_validator.validate_instance(bundle, PLUGIN_ROOT / "schemas" / "trusted-launcher-bundle.schema.json")
    schema_validator.validate_instance(report, PLUGIN_ROOT / "schemas" / "trusted-launcher-report.schema.json")
    compatibility = _verify_compatibility(index, manifest, bundle, report)
    launcher.verify_bundle(bundle)
    cross = payload["cross_references"]
    manifest_digest = launcher._manifest_binding_digest(manifest)
    if cross.get("bundle_sha256") != bundle["bundle_sha256"]:
        raise EvidenceError("bundle cross-reference mismatch")
    if cross.get("manifest_binding_sha256") != manifest_digest or bundle["payload"]["launcher"]["manifest_sha256"] != manifest_digest:
        raise EvidenceError("manifest binding mismatch")
    resolver_sha = launcher.sha256_bytes(resolver_raw)
    if cross.get("resolver_output_sha256") != resolver_sha:
        raise EvidenceError("Resolver cross-reference mismatch")
    if cross.get("prompt_sha256") != manifest["prompt_sha256"]:
        raise EvidenceError("prompt cross-reference mismatch")
    if cross.get("session_fingerprint") != bundle["payload"]["resolution"]["session_fingerprint"]:
        raise EvidenceError("fingerprint cross-reference mismatch")
    stream_lines = _safe_artifact(root, ARTIFACT_FILENAMES["claude_stream"]).read_text(encoding="utf-8").splitlines()
    _, streamed_report = launcher._report_from_stream(
        stream_lines, launcher.builtin_plugin_allowlist(compatibility, bundle["payload"]["launcher"]["claude"].get("version"))
    )
    if streamed_report != report:
        raise EvidenceError("saved final differs from raw stream final")
    launcher._validate_report(report, bundle, manifest_digest, resolver_sha)
    process = _load(root / ARTIFACT_FILENAMES["claude_process"], root=root)
    if process.get("exit_code") != 0 or process.get("cwd") != manifest["sterile_cwd"]:
        raise EvidenceError("process identity/exit mismatch")
    launcher_identity = bundle["payload"]["launcher"]
    if process.get("executable") != launcher_identity["claude"].get("path"):
        raise EvidenceError("Claude executable identity mismatch")
    identity_paths = {
        "launcher": launcher_identity.get("path"),
        "resolver": launcher_identity["resolver"].get("path"),
        "python": launcher_identity["python"].get("path"),
        "claude": launcher_identity["claude"].get("path"),
    }
    for key, raw_path in identity_paths.items():
        if not isinstance(raw_path, str):
            raise EvidenceError(f"{key} executable/artifact identity path missing")
        identity_path, identity_raw = _safe_plugin_file(Path(raw_path), f"{key} identity") if key in {"launcher", "resolver"} else (Path(raw_path), None)
        if identity_raw is None:
            try:
                identity_metadata = identity_path.lstat()
            except OSError as exc:
                raise EvidenceError(f"{key} executable/artifact identity path missing") from exc
            if identity_path.is_symlink() or _is_reparse(identity_metadata) or not stat.S_ISREG(identity_metadata.st_mode):
                raise EvidenceError(f"{key} executable/artifact identity path is unsafe")
            identity_raw = identity_path.read_bytes()
        actual_hash = launcher.sha256_bytes(identity_raw)
        if manifest["input_hashes"].get(key) != actual_hash:
            raise EvidenceError(f"{key} identity hash mismatch")
    if payload["candidate_revision"] != manifest["central_revision"] or payload["candidate_revision"] != bundle["payload"]["resolution"]["central_revision"]:
        raise EvidenceError("candidate revision cross-reference mismatch")
    resolver_argv = _load(root / ARTIFACT_FILENAMES["resolver_argv"], root=root)
    if resolver_argv != manifest["resolver_argv"] or launcher._argv_digest(resolver_argv) != manifest["resolver_argv_sha256"]:
        raise EvidenceError("Resolver argv binding mismatch")
    _verify_resolver_response_policy(compatibility, resolver_argv)
    resolver_process = _load(root / ARTIFACT_FILENAMES["resolver_process"], root=root)
    if resolver_process.get("exit_code") != 0 or resolver_process.get("argv_sha256") != manifest["resolver_argv_sha256"]:
        raise EvidenceError("Resolver process binding mismatch")
    claude_argv = _load(root / ARTIFACT_FILENAMES["claude_argv"], root=root)
    if claude_argv != manifest["claude_argv"]:
        raise EvidenceError("Claude argv artifact mismatch")
    # The argv is complete and fixed: the bundle travels on stdin, so any
    # extra positional prompt or changed flag is a different launch.
    if not isinstance(claude_argv, list) or claude_argv[1:] != launcher.CLAUDE_ARGS:
        raise EvidenceError("Claude argv is not the fixed trusted argument list")
    # prompt_sha256 binds the exact UTF-8 bytes written to Claude's stdin.
    if launcher.sha256_bytes(launcher.build_prompt(bundle).encode("utf-8")) != manifest["prompt_sha256"]:
        raise EvidenceError("reconstructed stdin digest mismatch")
    if launcher._argv_digest(claude_argv) != manifest["claude_argv_sha256"] or process.get("argv_sha256") != manifest["claude_argv_sha256"]:
        raise EvidenceError("Claude argv/process binding mismatch")
    sterile = root / "sterile-cwd"
    try:
        sterile_metadata = sterile.lstat()
    except OSError as exc:
        raise EvidenceError("sterile cwd missing or unsafe") from exc
    if sterile.is_symlink() or _is_reparse(sterile_metadata) or not stat.S_ISDIR(sterile_metadata.st_mode) or any(sterile.iterdir()):
        raise EvidenceError("sterile cwd missing or non-empty")
    _verify_plugin_provenance(payload["candidate_revision"])
    return {
        "status": "PASS",
        "run_id": payload["run_id"],
        "candidate_revision": payload["candidate_revision"],
        "evidence_index_sha256": expected_index_digest,
        "artifact_count": len(artifacts),
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    try:
        result = verify(Path(parse_args(argv).run_dir))
    except (EvidenceError, OSError, launcher.TrustedLaunchError, schema_validator.SchemaValidationError) as exc:
        print(json.dumps({"status": "FAIL", "code": "TRUSTED_EVIDENCE_INVALID", "message": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
