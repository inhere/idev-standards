#!/usr/bin/env python3
"""Shared, fail-closed proof for Git-native document candidates."""

from __future__ import annotations

import hashlib
import argparse
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import path_placeholders


REGISTRY_CONTRACT = "inhere-dev-standards://git-candidate-revision-compatibility/v1"
HISTORICAL_REGISTRY_RELEASE = "0.11.1"
REGISTRY_PATH = Path("references/git-candidate-revision-compatibility.json")
MODULE_PATH = Path("scripts/git_candidate_revision.py")
GIT_TIMEOUT_SECONDS = 10
_WINDOWS_ENV_ALLOWLIST = ("SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "PATHEXT")
PROOF_MODES = {"VERSIONED_STATUS", "LEGACY_RELEASE_REGISTRY"}
PROOF_CODES = {
    "OK",
    "CANDIDATE_INVALID",
    "SUBJECT_PATH_INVALID",
    "ROOT_INVALID",
    "PATH_PLACEHOLDER_INVALID",
    "COMMIT_NOT_FOUND",
    "SUBJECT_NOT_FOUND",
    "DOCUMENT_KIND_INVALID",
    "REGISTRY_INVALID",
    "GIT_IO",
    "INTERNAL_ERROR",
    "STATUS_MISSING_OR_AMBIGUOUS",
    "REVISION_INVALID",
    "REVISION_MISMATCH",
    "TEMPLATE_METADATA_INVALID",
    "REVISION_TABLE_INVALID",
    "CANDIDATE_NOT_REGISTERED",
    "SUBJECT_BLOB_MISMATCH",
}
_CANDIDATE_FIELDS = {"git_root", "commit", "subject_path", "document_revision"}
_REGISTRY_FIELDS = {"contract", "release", "entries"}
_ENTRY_FIELDS = {
    "commit",
    "subject_path",
    "document_revision",
    "document_kind",
    "template_version",
    "subject_blob_oid",
}
_REVISION_RE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
_METADATA_RE = re.compile(
    r"<!-- template_id: (design|plan); template_version: ((?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)) -->"
)
_STATUS_RE = re.compile(r"^>\s*(?:状态|Status)\s*[:：]", re.IGNORECASE)
_LEGACY_STATUS = "> 状态：Draft / 待人工计划批准"


@dataclass(frozen=True)
class CandidateProof:
    ok: bool
    code: str
    proof_mode: str | None = None
    document_kind: str | None = None
    canonical_revision: str | None = None
    subject_blob_oid: str | None = None
    registry_entry_id: str | None = None
    git_root: str | None = None
    commit: str | None = None
    subject_path: str | None = None
    detail: str | None = None


def _proof(code: str, **values: str | None) -> CandidateProof:
    if code not in PROOF_CODES:
        code = "INTERNAL_ERROR"
    if code != "OK":
        return CandidateProof(False, code)
    proof = CandidateProof(True, code, **values)
    if (
        proof.proof_mode not in PROOF_MODES
        or proof.document_kind not in {"design", "plan"}
        or _canonical_revision(proof.canonical_revision) is None
        or not re.fullmatch(r"[0-9a-f]{40,64}", proof.subject_blob_oid or "")
        or not proof.git_root
        or not re.fullmatch(r"[0-9a-f]{40,64}", proof.commit or "")
        or not _is_repo_relative_path(proof.subject_path)
        or (proof.proof_mode == "LEGACY_RELEASE_REGISTRY" and not proof.registry_entry_id)
    ):
        return CandidateProof(False, "INTERNAL_ERROR")
    return proof


def _strict_json_loads(raw: str) -> object:
    def reject_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
        value: dict[str, object] = {}
        for key, item in pairs:
            if key in value:
                raise ValueError(f"duplicate key: {key}")
            value[key] = item
        return value

    return json.loads(raw, object_pairs_hook=reject_duplicates)


def _canonical_revision(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    raw = value.removeprefix("Draft ")
    return raw if _REVISION_RE.fullmatch(raw) else None


def _revision_tuple(value: str) -> tuple[int, int]:
    major, minor = value.split(".")
    return int(major), int(minor)


def _is_repo_relative_path(value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False
    return not (
        value.startswith("/")
        or re.match(r"^[A-Za-z]:", value)
        or "\\" in value
        or ":" in value
        or "//" in value
        or any(part in {"", ".", ".."} for part in value.split("/"))
    )


@dataclass(frozen=True)
class _RepositoryState:
    root: Path
    common_dir: Path
    object_dir: Path
    partial_promisor: tuple[str, ...]


class _GitAuthority:
    """One fixed executable and minimal child authority for read-only Git proof."""

    def __init__(self, executable: Path, executable_identity: tuple[int, int, int, int]) -> None:
        self.executable = executable
        self.executable_identity = executable_identity
        inherited = {}
        if os.name == "nt":
            inherited = {
                key: os.environ[key]
                for key in _WINDOWS_ENV_ALLOWLIST
                if key in os.environ
            }
        self.environment = {
            **inherited,
            "GIT_NO_REPLACE_OBJECTS": "1",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_GRAFT_FILE": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
            "LC_ALL": "C",
            "LANG": "C",
            # These proofs are read-only and deliberately hermetic (no HOME, no
            # user gitconfig), so ownership-based repository trust cannot come
            # from the user's safe.directory entries. Mounted volumes
            # (container/WSL) are often owned by another uid; trust every
            # directory explicitly instead of failing with dubious ownership.
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "safe.directory",
            "GIT_CONFIG_VALUE_0": "*",
        }
        self._repositories: dict[str, _RepositoryState] = {}

    @classmethod
    def create(cls) -> _GitAuthority | None:
        located = shutil.which("git")
        if not located:
            return None
        try:
            executable = Path(located).resolve(strict=True)
            if not executable.is_file():
                return None
            stat = executable.stat()
        except OSError:
            return None
        return cls(
            executable,
            (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns),
        )

    def _executable_unchanged(self) -> bool:
        try:
            stat = self.executable.stat()
        except OSError:
            return False
        return (
            stat.st_dev,
            stat.st_ino,
            stat.st_size,
            stat.st_mtime_ns,
        ) == self.executable_identity

    def _run_raw(self, root: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
        if not self._executable_unchanged():
            return None
        try:
            return subprocess.run(
                [str(self.executable), "-C", str(root), *args],
                cwd=root,
                env=self.environment,
                shell=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=GIT_TIMEOUT_SECONDS,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None

    @staticmethod
    def _resolve_git_path(root: Path, value: str) -> Path | None:
        try:
            path = Path(value)
            return (path if path.is_absolute() else root / path).resolve(strict=True)
        except OSError:
            return None

    def _ensure_repository(self, root: Path) -> _RepositoryState | None:
        key = os.path.normcase(os.path.normpath(str(root)))
        if key in self._repositories:
            return self._repositories[key]
        top = self._run_raw(root, "rev-parse", "--show-toplevel")
        common = self._run_raw(root, "rev-parse", "--git-common-dir")
        objects = self._run_raw(root, "rev-parse", "--git-path", "objects")
        partial = self._run_raw(
            root,
            "config",
            "--local",
            "--get-regexp",
            r"^(remote\..*\.promisor|extensions\.partialClone)$",
        )
        if any(result is None for result in (top, common, objects, partial)):
            return None
        assert top is not None and common is not None and objects is not None and partial is not None
        if top.returncode != 0 or not _same_path(top.stdout.strip(), root):
            return None
        if common.returncode != 0 or objects.returncode != 0 or partial.returncode not in {0, 1}:
            return None
        common_dir = self._resolve_git_path(root, common.stdout.strip())
        object_dir = self._resolve_git_path(root, objects.stdout.strip())
        if common_dir is None or object_dir is None or not common_dir.is_dir() or not object_dir.is_dir():
            return None
        if not _same_path(object_dir, common_dir / "objects"):
            return None
        alternates = object_dir / "info" / "alternates"
        try:
            if alternates.exists() and alternates.read_bytes().strip():
                return None
        except OSError:
            return None
        state = _RepositoryState(
            root=root,
            common_dir=common_dir,
            object_dir=object_dir,
            partial_promisor=tuple(line for line in partial.stdout.splitlines() if line),
        )
        self._repositories[key] = state
        return state

    def run(self, root: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
        return self._run_raw(root, *args) if self._ensure_repository(root) is not None else None

    def resolve_repository_root(self, start: Path) -> Path | None:
        discovered = self._run_raw(start, "rev-parse", "--show-toplevel")
        if discovered is None or discovered.returncode != 0:
            return None
        try:
            root = Path(discovered.stdout.strip()).resolve(strict=True)
        except OSError:
            return None
        return root if self._ensure_repository(root) is not None else None

    def finish(self) -> bool:
        # Read-only git commands are trusted not to mutate the object store;
        # only the executable identity is re-checked.
        return self._executable_unchanged()

    def receipt(self) -> dict[str, object]:
        return {
            "git_executable": str(self.executable),
            "environment_keys": sorted(self.environment),
            "repositories": [
                {
                    "git_root": str(state.root),
                    "git_common_dir": str(state.common_dir),
                    "object_dir": str(state.object_dir),
                    "partial_promisor": list(state.partial_promisor),
                }
                for state in self._repositories.values()
            ],
        }


def _same_path(left: str | Path, right: str | Path) -> bool:
    return os.path.normcase(os.path.normpath(str(left))) == os.path.normcase(
        os.path.normpath(str(right))
    )


def _tracked_clean_bytes(
    authority: _GitAuthority, plugin_root: Path, relative_path: Path
) -> str | None:
    repository_root = authority.resolve_repository_root(plugin_root)
    if repository_root is None:
        return None
    try:
        tracked_path = (plugin_root / relative_path).resolve().relative_to(repository_root).as_posix()
    except ValueError:
        return None
    tracked = authority.run(repository_root, "ls-files", "--error-unmatch", "--", tracked_path)
    unstaged = authority.run(repository_root, "diff", "--quiet", "--", tracked_path)
    staged = authority.run(repository_root, "diff", "--cached", "--quiet", "--", tracked_path)
    blob = authority.run(repository_root, "show", f"HEAD:{tracked_path}")
    if any(result is None for result in (tracked, unstaged, staged, blob)):
        return None
    if any(result.returncode != 0 for result in (tracked, unstaged, staged, blob)):
        return None
    try:
        local = (plugin_root / relative_path).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None
    return local if local == blob.stdout else None


def _load_registry(
    authority: _GitAuthority, plugin_root: Path
) -> list[dict[str, str]] | None:
    if plugin_root.resolve() != Path(__file__).resolve().parents[1]:
        return None
    registry_raw = _tracked_clean_bytes(authority, plugin_root, REGISTRY_PATH)
    module_raw = _tracked_clean_bytes(authority, plugin_root, MODULE_PATH)
    if registry_raw is None or module_raw is None:
        return None
    try:
        registry = _strict_json_loads(registry_raw)
    except (ValueError, json.JSONDecodeError):
        return None
    if (
        not isinstance(registry, dict)
        or set(registry) != _REGISTRY_FIELDS
        or registry.get("contract") != REGISTRY_CONTRACT
        or registry.get("release") != HISTORICAL_REGISTRY_RELEASE
    ):
        return None
    entries = registry.get("entries")
    if not isinstance(entries, list) or len(entries) != 4:
        return None
    normalized: list[dict[str, str]] = []
    identities: set[tuple[str, ...]] = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != _ENTRY_FIELDS:
            return None
        if not all(isinstance(entry.get(field), str) and entry[field] for field in _ENTRY_FIELDS):
            return None
        if (
            not re.fullmatch(r"[0-9a-f]{40}", entry["commit"])
            or not re.fullmatch(r"[0-9a-f]{40,64}", entry["subject_blob_oid"])
            or not _is_repo_relative_path(entry["subject_path"])
            or _canonical_revision(entry["document_revision"]) != entry["document_revision"]
            or entry["document_kind"] not in {"design", "plan"}
            or entry["template_version"] != "1.1.0"
        ):
            return None
        identity = tuple(entry[field] for field in sorted(_ENTRY_FIELDS))
        if identity in identities:
            return None
        identities.add(identity)
        normalized.append(entry)
    return normalized


def _metadata(lines: list[str]) -> tuple[str, str] | None:
    if not lines:
        return None
    match = _METADATA_RE.fullmatch(lines[0])
    return (match.group(1), match.group(2)) if match else None


def _revision_rows(lines: list[str]) -> list[str] | None:
    headings = [index for index, line in enumerate(lines) if line.strip() == "## 修订记录"]
    if len(headings) != 1:
        return None
    index = headings[0] + 1
    while index < len(lines) and not lines[index].strip():
        index += 1
    if index + 2 >= len(lines):
        return None
    header = [cell.strip() for cell in lines[index].strip().strip("|").split("|")]
    separator = [cell.strip() for cell in lines[index + 1].strip().strip("|").split("|")]
    if len(header) < 2 or header[0] not in {"版本", "Version"}:
        return None
    if len(separator) != len(header) or any(not re.fullmatch(r":?-{3,}:?", cell) for cell in separator):
        return None
    revisions: list[str] = []
    for line in lines[index + 2 :]:
        stripped = line.strip()
        if not stripped:
            if revisions:
                break
            continue
        if not stripped.startswith("|"):
            break
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) != len(header):
            return None
        revision = _canonical_revision(cells[0])
        if revision is None or revision != cells[0]:
            return None
        revisions.append(revision)
    if not revisions:
        return None
    pairs = list(zip(revisions, revisions[1:]))
    # Revision-table row order is presentation-only. Accept either strict
    # monotonic direction while rejecting duplicates and mixed ordering.
    ascending = all(_revision_tuple(left) < _revision_tuple(right) for left, right in pairs)
    descending = all(_revision_tuple(left) > _revision_tuple(right) for left, right in pairs)
    if not (ascending or descending):
        return None
    return revisions


def _entry_id(entry: dict[str, str]) -> str:
    encoded = json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


def validate_document_identity(text: str, allowed_document_kinds: Iterable[str]) -> list[str]:
    """Check an uncommitted draft using the same identity parsers as Git proof.

    Gather independent failures at once. Historical unversioned documents still
    require the immutable compatibility registry in validate_candidate.
    """
    lines = text.splitlines()
    errors: list[str] = []
    metadata = _metadata(lines)
    if metadata is None:
        errors.append("TEMPLATE_METADATA_INVALID")
    elif metadata[0] not in set(allowed_document_kinds):
        errors.append("DOCUMENT_KIND_INVALID")
    statuses = [line for line in lines[:40] if _STATUS_RE.match(line)]
    revision = None
    if len(statuses) != 1:
        errors.append("STATUS_MISSING_OR_AMBIGUOUS")
    else:
        match = re.search(r"\bDraft ((?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))\b", statuses[0])
        if match:
            revision = match.group(1)
        else:
            errors.append("REVISION_INVALID")
    revisions = _revision_rows(lines)
    if revisions is None:
        errors.append("REVISION_TABLE_INVALID")
    elif revision is not None and max(revisions, key=_revision_tuple) != revision:
        errors.append("REVISION_MISMATCH")
    return errors


REPAIR_HINTS = {
    "TEMPLATE_METADATA_INVALID": "首行保留所用官方模板的注释 <!-- template_id: plan; template_version: X.Y.Z -->（版本取自模板文件首行，design 同理）；无需增加语义修订。",
    "DOCUMENT_KIND_INVALID": "从相应 design/plan 模板恢复类型；不要复制另一类型正文来填充必需章节。",
    "STATUS_MISSING_OR_AMBIGUOUS": "前 40 行保留唯一状态行，例如 > 状态：Draft 0.1 / 待人工计划批准。",
    "REVISION_INVALID": "使用数字修订号 0.1 或 Draft 0.1，不添加 v 前缀。",
    "REVISION_MISMATCH": "核对提交 blob 的唯一状态行和修订表最大版本；只在语义变化时升版。",
    "REVISION_TABLE_INVALID": "修订表使用合法数字版本、唯一行和一致顺序，最大版本与状态一致。",
    "CANDIDATE_NOT_REGISTERED": "旧无版本文档需要既有兼容登记；新文档使用带版本模板，不能自行登记批准。",
    "SUBJECT_BLOB_MISMATCH": "重新读取批准的提交与文档 blob，禁止用当前工作树替换历史证据。",
    "COMMIT_NOT_FOUND": "从目标仓库 git rev-parse HEAD 读取完整提交号，不猜测 hash。",
    "SUBJECT_NOT_FOUND": "确认文件已提交且路径相对于目标 Git 根；已有本地提交授权时精确提交后重取 candidate。",
    "ROOT_INVALID": "传入该文档所属独立仓库的绝对 Git 根；`<WP>` 这类占位符须先展开为绝对路径。",
    "PATH_PLACEHOLDER_INVALID": "校验函数只接收绝对 Git 根；`<NAME>` 占位符须先用 path_placeholders 展开。",
    "SUBJECT_PATH_INVALID": "使用 Git 根下的相对文件路径，不使用绝对路径或父目录跳转。",
    "CANDIDATE_INVALID": "使用 candidate CLI 生成 git_root、commit、subject_path、document_revision 四字段对象。",
}


def _worktree_dirty(candidate: dict) -> bool:
    """Best effort: True only when git reports uncommitted changes for the subject."""
    git_root, subject_path = candidate.get("git_root"), candidate.get("subject_path")
    if not isinstance(git_root, str) or not isinstance(subject_path, str):
        return False
    if not git_root or not _is_repo_relative_path(subject_path):
        return False
    authority = _GitAuthority.create()
    if authority is None:
        return False
    try:
        root = Path(git_root).resolve(strict=True)
    except (OSError, ValueError):
        return False
    done = authority._run_raw(root, "status", "--porcelain", "--", subject_path)
    if done is None:
        return False
    return done.returncode == 0 and bool(done.stdout.strip())


def candidate_diagnostic(candidate: object, kinds: Iterable[str], plugin_root: str | Path) -> dict[str, object]:
    """Expose the actual failure without changing existing public error codes."""
    proof = validate_candidate(candidate, kinds, plugin_root)
    result: dict[str, object] = {"cause_code": proof.code}
    if isinstance(candidate, dict):
        for key in ("git_root", "commit", "subject_path", "document_revision"):
            if isinstance(candidate.get(key), str):
                result[key] = candidate[key]
    if isinstance(candidate, dict):
        result["subject_source"] = "committed"
        dirty = _worktree_dirty(candidate)
        if dirty:
            result["worktree_dirty"] = True
            result["worktree_hint"] = "校验读取的是 commit 中的版本；工作树改动需先提交并使用新 candidate。"
    if not proof.ok:
        result["repair_hint"] = REPAIR_HINTS.get(proof.code, "检查该目标的只读 Git/provenance 证据；不要放宽批准或真实性校验。")
    return result


def _validate_candidate_with_authority(
    candidate: object,
    allowed_document_kinds: Iterable[str],
    plugin_root: str | Path,
    authority: _GitAuthority,
) -> CandidateProof:
    """Validate one candidate while reusing the caller's fixed Git authority."""

    try:
        if not isinstance(candidate, dict) or set(candidate) != _CANDIDATE_FIELDS:
            return _proof("CANDIDATE_INVALID")
        git_root = candidate.get("git_root")
        commit = candidate.get("commit")
        subject_path = candidate.get("subject_path")
        supplied_revision = candidate.get("document_revision")
        if not all(
            isinstance(value, str) and value
            for value in (git_root, commit, subject_path, supplied_revision)
        ):
            return _proof("CANDIDATE_INVALID")
        if git_root.startswith("<"):
            return _proof("PATH_PLACEHOLDER_INVALID")
        if not _is_repo_relative_path(subject_path):
            return _proof("SUBJECT_PATH_INVALID")
        canonical_revision = _canonical_revision(supplied_revision)
        if canonical_revision is None:
            return _proof("REVISION_INVALID")
        if not re.fullmatch(r"[0-9a-f]{40,64}", commit):
            return _proof("COMMIT_NOT_FOUND")
        allowed = set(allowed_document_kinds)
        if not allowed or not allowed <= {"design", "plan"}:
            return _proof("DOCUMENT_KIND_INVALID")

        root = Path(git_root).resolve(strict=True)
        resolved_root = authority.run(root, "rev-parse", "--show-toplevel")
        if resolved_root is None:
            return _proof("GIT_IO")
        if resolved_root.returncode != 0 or not _same_path(resolved_root.stdout.strip(), root):
            return _proof("ROOT_INVALID")
        commit_type = authority.run(root, "cat-file", "-t", commit)
        if commit_type is None:
            return _proof("GIT_IO")
        if commit_type.returncode != 0 or commit_type.stdout != "commit\n":
            return _proof("COMMIT_NOT_FOUND")
        tree_entry = authority.run(root, "ls-tree", "-z", commit, "--", subject_path)
        if tree_entry is None:
            return _proof("GIT_IO")
        if tree_entry.returncode != 0 or not tree_entry.stdout.endswith("\0"):
            return _proof("SUBJECT_NOT_FOUND")
        records = tree_entry.stdout[:-1].split("\0")
        if len(records) != 1 or "\t" not in records[0]:
            return _proof("SUBJECT_NOT_FOUND")
        metadata, resolved_subject_path = records[0].split("\t", 1)
        fields = metadata.split(" ")
        if len(fields) != 3 or resolved_subject_path != subject_path:
            return _proof("SUBJECT_NOT_FOUND")
        git_mode, object_type, subject_blob_oid = fields
        subject_blob_oid = subject_blob_oid.lower()
        if (
            git_mode not in {"100644", "100755"}
            or object_type != "blob"
            or not re.fullmatch(r"[0-9a-f]{40,64}", subject_blob_oid)
        ):
            return _proof("SUBJECT_NOT_FOUND")
        subject = authority.run(root, "cat-file", "blob", subject_blob_oid)
        if subject is None:
            return _proof("GIT_IO")
        if subject.returncode != 0:
            return _proof("SUBJECT_NOT_FOUND")
        lines = subject.stdout.splitlines()
        metadata = _metadata(lines)
        if metadata is None:
            return _proof("TEMPLATE_METADATA_INVALID")
        document_kind, template_version = metadata
        if document_kind not in allowed:
            return _proof("DOCUMENT_KIND_INVALID")
        status_lines = [line for line in lines[:40] if _STATUS_RE.match(line)]
        if len(status_lines) != 1:
            return _proof("STATUS_MISSING_OR_AMBIGUOUS")

        versioned = re.search(r"\bDraft ((?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))\b", status_lines[0])
        if versioned:
            if versioned.group(1) != canonical_revision:
                return _proof("REVISION_MISMATCH")
            revisions = _revision_rows(lines)
            if revisions is None or max(revisions, key=_revision_tuple) != canonical_revision:
                return _proof("REVISION_TABLE_INVALID")
            return _proof(
                "OK",
                proof_mode="VERSIONED_STATUS",
                document_kind=document_kind,
                canonical_revision=canonical_revision,
                subject_blob_oid=subject_blob_oid,
                git_root=str(root),
                commit=commit,
                subject_path=subject_path,
            )
        if status_lines[0] != _LEGACY_STATUS:
            return _proof("REVISION_MISMATCH")

        plugin_path = Path(plugin_root).resolve()
        entries = _load_registry(authority, plugin_path)
        if entries is None:
            return _proof("REGISTRY_INVALID")
        matches = [
            entry
            for entry in entries
            if entry["commit"] == commit
            and entry["subject_path"] == subject_path
            and entry["document_revision"] == canonical_revision
            and entry["document_kind"] == document_kind
            and entry["template_version"] == template_version
        ]
        if len(matches) != 1:
            return _proof("CANDIDATE_NOT_REGISTERED")
        entry = matches[0]
        if entry["subject_blob_oid"] != subject_blob_oid:
            return _proof("SUBJECT_BLOB_MISMATCH")
        revisions = _revision_rows(lines)
        if revisions is None or max(revisions, key=_revision_tuple) != canonical_revision:
            return _proof("REVISION_TABLE_INVALID")
        return _proof(
            "OK",
            proof_mode="LEGACY_RELEASE_REGISTRY",
            document_kind=document_kind,
            canonical_revision=canonical_revision,
            subject_blob_oid=subject_blob_oid,
            registry_entry_id=_entry_id(entry),
            git_root=str(root),
            commit=commit,
            subject_path=subject_path,
        )
    except Exception as exc:
        # Fail closed, but keep a bounded diagnostic summary instead of a
        # silent swallow so environment failures stay attributable.
        return CandidateProof(False, "INTERNAL_ERROR", detail=repr(exc)[:300])


def validate_candidate(
    candidate: object,
    allowed_document_kinds: Iterable[str],
    plugin_root: str | Path,
) -> CandidateProof:
    """Validate one immutable Git candidate through the shared historical proof contract."""

    authority = _GitAuthority.create()
    if authority is None:
        return _proof("GIT_IO")
    proof = _validate_candidate_with_authority(
        candidate,
        allowed_document_kinds,
        plugin_root,
        authority,
    )
    return proof if authority.finish() else _proof("GIT_IO")


def discover_candidate(git_root: str, subject_path: str, kind: str, commit: str = "HEAD") -> dict[str, object]:
    """Read one committed document; never stage, commit, or infer approval."""
    if not _is_repo_relative_path(subject_path):
        return {"ok": False, "cause_code": "SUBJECT_PATH_INVALID"}
    # Only HEAD or literal hex object names are accepted, never arbitrary Git options.
    if commit != "HEAD" and re.fullmatch(r"[0-9a-f]{7,64}", commit) is None:
        return {"ok": False, "cause_code": "COMMIT_NOT_FOUND"}
    authority = _GitAuthority.create()
    if authority is None:
        return {"ok": False, "cause_code": "GIT_IO"}
    try:
        root = Path(git_root).resolve(strict=True)
        resolved = authority.run(root, "rev-parse", "--verify", commit + "^{commit}")
        if resolved is None or resolved.returncode:
            return {"ok": False, "cause_code": "COMMIT_NOT_FOUND"}
        oid = resolved.stdout.strip()
        blob = authority.run(root, "show", oid + ":" + subject_path)
        if blob is None or blob.returncode:
            return {"ok": False, "cause_code": "SUBJECT_NOT_FOUND"}
        errors = validate_document_identity(blob.stdout, {kind})
        if errors:
            return {"ok": False, "errors": errors, "diagnostics": [
                {"cause_code": code, "subject_path": subject_path, "repair_hint": REPAIR_HINTS.get(code, code)}
                for code in errors]}
        revision = max(_revision_rows(blob.stdout.splitlines()), key=_revision_tuple)
        candidate = dict(git_root=str(root), commit=oid, subject_path=subject_path, document_revision=revision)
        proof = _validate_candidate_with_authority(candidate, {kind}, Path(__file__).resolve().parents[1], authority)
        if not proof.ok:
            return {"ok": False, "cause_code": proof.code, "repair_hint": REPAIR_HINTS.get(proof.code, proof.code)}
        if not authority.finish():
            return {"ok": False, "cause_code": "GIT_IO"}
        candidate["git_root"] = path_placeholders.contract_root(candidate["git_root"])
        return {"ok": True, "candidate": candidate, "subject_blob_oid": proof.subject_blob_oid}
    except (OSError, ValueError):
        return {"ok": False, "cause_code": "ROOT_INVALID"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Read a verified Git document candidate; does not mutate or authorize execution.")
    parser.add_argument("--git-root", required=True)
    parser.add_argument("--subject-path", required=True)
    parser.add_argument("--kind", choices=("design", "plan"), required=True)
    parser.add_argument("--commit", default="HEAD")
    args = parser.parse_args()
    try:
        git_root = path_placeholders.expand_root(args.git_root, Path.cwd())
    except path_placeholders.PlaceholderError as exc:
        print(json.dumps({"ok": False, "cause_code": exc.code, "message": exc.message}, ensure_ascii=False, indent=2))
        return 1
    result = discover_candidate(git_root, args.subject_path, args.kind, args.commit)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
