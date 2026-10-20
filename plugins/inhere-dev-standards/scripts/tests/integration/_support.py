from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Sequence


PLUGIN_ROOT = Path(__file__).resolve().parents[3]
REPOSITORY_ROOT = PLUGIN_ROOT.parents[1]
FIXTURES = PLUGIN_ROOT / "tests" / "fixtures"
RESOLVER = PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
VALIDATOR = PLUGIN_ROOT / "scripts" / "validate_project.py"
TEST_RUN_ROOT = REPOSITORY_ROOT / "tmp" / "integration-tests"


def _json_from_output(stdout: str, stderr: str) -> dict[str, object]:
    for stream in (stdout, stderr):
        text = stream.strip()
        if not text:
            continue
        try:
            payload = json.loads(text)
            if isinstance(payload, dict):
                return payload
        except json.JSONDecodeError:
            pass
        for line in reversed(text.splitlines()):
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                return payload
    raise AssertionError(f"resolver did not emit a JSON object\nstdout={stdout}\nstderr={stderr}")


def run_resolver(
    command: str,
    *,
    workspace: Path | None = None,
    standards_root: Path | None = PLUGIN_ROOT,
    task: str | None = None,
    agent: str | None = None,
    extra: Sequence[str] = (),
) -> tuple[int, dict[str, object]]:
    args = [sys.executable, str(RESOLVER), command]
    if workspace is not None:
        args += ["--workspace", str(workspace)]
    if standards_root is not None:
        args += ["--standards-root", str(standards_root)]
    if task is not None:
        args += ["--task", task]
    if agent is not None:
        args += ["--agent", agent]
    args += ["--format", "json", *extra]
    resolver_env = {**os.environ, "PYTHONUTF8": "1"}
    resolver_env.pop("IDEV_STD_RELEASES_ROOT", None)
    resolver_env.pop("INHERE_DEV_STANDARDS_ROOT", None)
    completed = subprocess.run(
        args,
        cwd=REPOSITORY_ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
        env=resolver_env,
    )
    return completed.returncode, _json_from_output(completed.stdout, completed.stderr)


def commit_clean_baseline(path: Path) -> None:
    # The real repository ignores interpreter caches at its root. Isolated
    # Plugin copies must preserve that behavior so imports do not manufacture
    # a false STANDARDS_DIRTY result after the fixture commit.
    ignore_path = path / ".gitignore"
    existing = ignore_path.read_text(encoding="utf-8") if ignore_path.is_file() else ""
    additions = [pattern for pattern in ("__pycache__/", "*.py[cod]") if pattern not in existing.splitlines()]
    if additions:
        separator = "" if not existing or existing.endswith("\n") else "\n"
        ignore_path.write_text(existing + separator + "\n".join(additions) + "\n", encoding="utf-8")
    commands = (
        ["git", "init", "--quiet"],
        ["git", "config", "user.name", "Inhere Integration Fixture"],
        ["git", "config", "user.email", "integration-fixture@example.invalid"],
        ["git", "add", "--all"],
        ["git", "commit", "--quiet", "-m", "test: create clean integration fixture"],
    )
    for command in commands:
        subprocess.run(command, cwd=path, check=True, capture_output=True, text=True, encoding="utf-8")


@contextmanager
def isolated_copy(
    source: Path, name: str, *, clean_git: bool = False, without_git: bool = False
) -> Iterator[Path]:
    TEST_RUN_ROOT.mkdir(parents=True, exist_ok=True)
    target = TEST_RUN_ROOT / f"{name}-{uuid.uuid4().hex}"
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(".git") if without_git else None)
    if clean_git:
        commit_clean_baseline(target)
    try:
        yield target
    finally:
        resolved = target.resolve(strict=False)
        allowed = TEST_RUN_ROOT.resolve(strict=True)
        if allowed not in resolved.parents:
            raise RuntimeError(f"refusing cleanup outside integration test root: {resolved}")
        def make_writable_and_retry(function: object, path: str, _error: object) -> None:
            os.chmod(path, stat.S_IWRITE)
            function(path)  # type: ignore[operator]

        shutil.rmtree(resolved, onexc=make_writable_and_retry)


@contextmanager
def isolated_repository_with_plugin(
    source: Path, name: str, *, detached: bool = False
) -> Iterator[tuple[Path, Path]]:
    TEST_RUN_ROOT.mkdir(parents=True, exist_ok=True)
    repository = TEST_RUN_ROOT / f"{name}-{uuid.uuid4().hex}"
    plugin = repository / "plugins" / "inhere-dev-standards"
    plugin.parent.mkdir(parents=True)
    shutil.copytree(source, plugin, ignore=shutil.ignore_patterns(".git"))
    commit_clean_baseline(repository)
    if detached:
        subprocess.run(
            ["git", "checkout", "--quiet", "--detach", "HEAD"],
            cwd=repository,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    try:
        yield repository, plugin
    finally:
        resolved = repository.resolve(strict=False)
        allowed = TEST_RUN_ROOT.resolve(strict=True)
        if allowed not in resolved.parents:
            raise RuntimeError(f"refusing cleanup outside integration test root: {resolved}")

        def make_writable_and_retry(function: object, path: str, _error: object) -> None:
            os.chmod(path, stat.S_IWRITE)
            function(path)  # type: ignore[operator]

        shutil.rmtree(resolved, onexc=make_writable_and_retry)


RULE_PACK_FIXTURE = PLUGIN_ROOT / "scripts" / "tests" / "fixtures" / "rule-packs" / "demo"


def create_rule_pack_repo(
    releases_root: Path, name: str = "demo", release: str = "1.0.0", *, source: Path = RULE_PACK_FIXTURE,
    detached: bool = True,
) -> tuple[Path, str]:
    """Publish a rule pack fixture as ``<releases_root>/packs/<name>/<release>``.

    The checkout is its own clean, self-contained repository, detached at its
    only commit unless ``detached`` is False. Returns (pack root, revision).
    """
    root = releases_root / "packs" / name / release
    root.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, root)
    commit_clean_baseline(root)
    if detached:
        subprocess.run(
            ["git", "checkout", "--quiet", "--detach", "HEAD"],
            cwd=root, check=True, capture_output=True, text=True, encoding="utf-8",
        )
    revision = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True, encoding="utf-8",
    ).stdout.strip()
    return root, revision


def _git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=path, check=True, capture_output=True, text=True, encoding="utf-8",
    ).stdout.strip()


def _commit_detached(path: Path) -> str:
    """Make ``path`` a clean, self-contained repository detached at its only commit."""
    commit_clean_baseline(path)
    _git(path, "checkout", "--quiet", "--detach", "HEAD")
    return _git(path, "rev-parse", "HEAD")


def _rewrite_json(path: Path, update: dict[str, object]) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    document.update(update)
    path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


DEFAULT_CAPABILITIES = ("pin", "pack-diff", "init-rule-pack", "migration-target")
LEGACY_RELEASE_TAG = "v1.0.0"


def create_legacy_release(
    releases_root: Path, release: str = "1.0.0", *, tag: str = LEGACY_RELEASE_TAG
) -> tuple[Path, str]:
    """Export the real ``tag`` with ``git archive`` as ``<releases_root>/<release>``.

    The export is re-initialised as its own clean, detached repository, so the
    real repository and its tag are never modified. Returns (plugin root,
    revision). Raises unittest.SkipTest when the tag is not available.
    """
    import io
    import tarfile
    import unittest

    probe = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"{tag}^{{commit}}"],
        cwd=REPOSITORY_ROOT, capture_output=True, text=True, encoding="utf-8", check=False,
    )
    if probe.returncode != 0:
        raise unittest.SkipTest(f"real tag {tag} is not available in this checkout")
    root = releases_root / release
    root.mkdir(parents=True)
    archive = subprocess.run(
        ["git", "archive", "--format=tar", tag], cwd=REPOSITORY_ROOT, check=True, capture_output=True,
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
        bundle.extractall(root, filter="data")
    revision = _commit_detached(root)
    return root / "plugins" / "inhere-dev-standards", revision


def create_modern_release(
    releases_root: Path, release: str = "9.1.0", *, capabilities: Sequence[str] = DEFAULT_CAPABILITIES,
) -> tuple[Path, str]:
    """Copy the current Plugin as ``<releases_root>/<release>`` with a self-consistent version.

    Only the fields the Locator and Loader validate are rewritten: the Plugin
    manifest ``version``, the catalog ``plugin_version`` and the catalog
    ``capabilities`` (the catalog schema declares it since E4 B2). Other version surfaces (trusted launcher constants,
    documentation literals) keep their current values; they are not part of
    consumer identity checks. Returns (plugin root, revision).
    """
    root = releases_root / release
    plugin = root / "plugins" / "inhere-dev-standards"
    plugin.parent.mkdir(parents=True)
    shutil.copytree(
        PLUGIN_ROOT, plugin,
        ignore=shutil.ignore_patterns(".git", "__pycache__", "*.py[cod]"),
    )
    _rewrite_json(plugin / ".codex-plugin" / "plugin.json", {"version": release})
    catalog_update: dict[str, object] = {"plugin_version": release}
    if capabilities:
        catalog_update["capabilities"] = list(capabilities)
    _rewrite_json(plugin / "standards-catalog.json", catalog_update)
    revision = _commit_detached(root)
    return plugin, revision


def create_tagged_pack_repo(
    base: Path, name: str = "demo", versions: Sequence[str] = ("1.0.0",), *, source: Path = RULE_PACK_FIXTURE,
) -> tuple[Path, str, dict[str, str]]:
    """Create a rule pack repository with one commit and tag ``v<version>`` per version.

    Returns (repository path, ``file://`` URL, {tag: revision}).
    """
    repo = base / f"{name}-pack-src"
    shutil.copytree(source, repo)
    commit_clean_baseline(repo)
    revisions: dict[str, str] = {}
    for version in versions:
        _rewrite_json(repo / "rule-pack.json", {"version": version})
        _git(repo, "add", "--all")
        _git(repo, "commit", "--quiet", "--allow-empty", "-m", f"pack {version}")
        _git(repo, "tag", f"v{version}")
        revisions[f"v{version}"] = _git(repo, "rev-parse", "HEAD")
    return repo, repo.resolve().as_uri(), revisions


def write_workspace_pin(
    workspace: Path, release: str, revision: str, profiles: Sequence[str] = ("ai-workspace",)
) -> Path:
    """Write a minimal consumer ``standards.json`` pinning ``release``@``revision``."""
    workspace.mkdir(parents=True, exist_ok=True)
    manifest = workspace / "standards.json"
    manifest.write_text(
        json.dumps({
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "standards_release": release,
            "standards_revision": revision,
            "exceptions": [],
            "local_context": ["workspace.md"],
            "profiles": list(profiles),
        }, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def consumer_environment(releases_root: Path, home: Path | None = None) -> dict[str, str]:
    """Environment for a consumer process: no inherited IDEV_STD_* or exact root, one releases root.

    ``home`` isolates HOME/IDEV_STD_HOME/IDEV_STD_CONFIG so a developer's real
    global home never leaks into a fixture run.
    """
    environment = {key: value for key, value in os.environ.items() if not key.startswith("IDEV_STD_")}
    environment.pop("INHERE_DEV_STANDARDS_ROOT", None)
    environment["IDEV_STD_RELEASES_ROOT"] = str(releases_root)
    environment["PYTHONUTF8"] = "1"
    if home is not None:
        environment.update({
            "HOME": str(home), "USERPROFILE": str(home),
            "IDEV_STD_HOME": str(home / ".idevstd"),
            "IDEV_STD_CONFIG": str(home / "no-config.json"),
        })
    return environment


def run_json(
    script: Path, arguments: Sequence[str], environment: dict[str, str], cwd: Path | None = None,
) -> tuple[int, dict[str, object]]:
    """Run a Python script and parse its JSON object output (stdout, else stderr)."""
    completed = subprocess.run(
        [sys.executable, str(script), *arguments], cwd=cwd or REPOSITORY_ROOT, text=True,
        encoding="utf-8", capture_output=True, check=False, env=environment,
    )
    return completed.returncode, _json_from_output(completed.stdout, completed.stderr)


def error_code(payload: dict[str, object]) -> str | None:
    direct = payload.get("code")
    if isinstance(direct, str):
        return direct
    errors = payload.get("errors")
    if isinstance(errors, list) and errors and isinstance(errors[0], dict):
        value = errors[0].get("code")
        return value if isinstance(value, str) else None
    return None


_PLAN_CANDIDATES: dict[tuple[str, str], dict[str, str]] = {}


def create_plan_candidate(
    declaration: str = "",
    template_version: str = "9.1.0",
) -> dict[str, str]:
    """Commit a minimal Draft 0.3 plan in a throwaway repository and return its candidate.

    Tests used to point at plans in this repository's own history; a fresh clone
    without that history (the public export) must still exercise the same
    Git-native candidate checks, so the plan is synthesised here. Results are
    cached per (declaration, template_version) for the life of the process.
    """

    key = (declaration, template_version)
    if key in _PLAN_CANDIDATES:
        return dict(_PLAN_CANDIDATES[key])
    import atexit
    import tempfile

    root = Path(tempfile.mkdtemp(prefix="idev-std-plan-candidate-"))
    atexit.register(shutil.rmtree, root, True)

    def git(*args: str) -> str:
        completed = subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", check=False
        )
        if completed.returncode != 0:
            raise RuntimeError(completed.stderr)
        return completed.stdout.strip()

    git("init", "-q", "-b", "main")
    git("config", "user.name", "IDEV-STD Test")
    git("config", "user.email", "idev-std-test@example.invalid")
    subject_path = "docs/plans/candidate-plan.md"
    target = root / subject_path
    target.parent.mkdir(parents=True)
    scope = f"## 范围、排除项与授权\n\n{declaration}\n\n" if declaration else "## 范围、排除项与授权\n\n"
    target.write_text(
        f"<!-- template_id: plan; template_version: {template_version} -->\n"
        "# Candidate plan\n\n> 状态：Draft 0.3 / 待人工计划批准\n\n"
        "## 修订记录\n\n| 版本 | 日期 | 作者 |\n|---|---|---|\n| 0.3 | 2026-08-05 | Test |\n\n"
        f"{scope}",
        encoding="utf-8",
    )
    git("add", "--", subject_path)
    git("commit", "-q", "-m", "test: candidate plan")
    _PLAN_CANDIDATES[key] = {
        "git_root": root.as_posix(),
        "commit": git("rev-parse", "HEAD"),
        "subject_path": subject_path,
        "document_revision": "Draft 0.3",
    }
    return dict(_PLAN_CANDIDATES[key])


def substitute_plan_candidate(text: str, candidate: dict[str, str]) -> str:
    return (
        text.replace("@REPO_ROOT@", candidate["git_root"])
        .replace("@PLAN_COMMIT@", candidate["commit"])
        .replace("@PLAN_PATH@", candidate["subject_path"])
    )
