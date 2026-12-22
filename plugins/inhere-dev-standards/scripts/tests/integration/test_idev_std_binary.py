"""End-to-end integration tests for the single-version `idevstd` binary.

Builds cmd/idevstd with the repository-local Go cache and exercises the complete
single-version workflow in an isolated IDEV_STD_HOME and temporary HOME:

  install --from <repo> -> skills sync/verify -> init -> load -> lint
  -> update --skills-only -> check -> legacy standards.json load/lint
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Sequence


PLUGIN_ROOT = Path(__file__).resolve().parents[3]
REPOSITORY_ROOT = PLUGIN_ROOT.parents[1]
CACHE_ROOT = REPOSITORY_ROOT / "tmp" / "_cache" / "main"
BUILD_DIR = CACHE_ROOT / "build"
BINARY_PATH = BUILD_DIR / "idev-std-test"
FIXTURE_ROOT = REPOSITORY_ROOT / "tmp" / "idev-std-binary-tests"
RULE_PACK_FIXTURE = PLUGIN_ROOT / "scripts" / "tests" / "fixtures" / "rule-packs" / "demo"
SKILL_NAMES = (
    "inhere-create-handoff",
    "inhere-doc-workflow",
    "inhere-load-standards",
    "inhere-run-supmode",
)


def _rmtree(path: Path) -> None:
    def retry(function: object, target: str, _error: object) -> None:
        try:
            os.chmod(target, stat.S_IWRITE)
            function(target)  # type: ignore[operator]
        except OSError:
            pass

    if not path.exists():
        return
    try:
        shutil.rmtree(path, onexc=retry)
    except TypeError:  # Python < 3.12
        shutil.rmtree(path, onerror=retry)


@contextmanager
def temp_dir(prefix: str) -> Iterator[Path]:
    FIXTURE_ROOT.mkdir(parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(prefix=prefix, dir=FIXTURE_ROOT))
    try:
        yield path
    finally:
        _rmtree(path)


def _git(path: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-c", "user.name=idevstd test", "-c", "user.email=idevstd-test@example.invalid", "-C", str(path), *args],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    if completed.returncode != 0:
        raise AssertionError(f"git {args} failed: {completed.stdout}\n{completed.stderr}")
    return completed.stdout.strip()


def init_git_repo(path: Path) -> None:
    _git(path, "init", "--quiet")
    _git(path, "add", "--all")
    _git(path, "commit", "--quiet", "-m", "test fixture")


def init_pack_repo(path: Path, source: Path, version: str = "1.0.0") -> str:
    shutil.copytree(source, path)
    manifest = path / "rule-pack.json"
    document = json.loads(manifest.read_text(encoding="utf-8"))
    document["version"] = version
    manifest.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    init_git_repo(path)
    _git(path, "tag", f"v{version}")
    return path.resolve().as_uri()


class IdevStdBinaryIntegrationTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        go = shutil.which("go")
        if go is None:
            raise unittest.SkipTest("go is not on PATH")

        go_build = CACHE_ROOT / "go-build"
        go_mod = CACHE_ROOT / "go-mod"
        go_tmp = CACHE_ROOT / "go-tmp"
        for directory in (go_build, go_mod, go_tmp, BUILD_DIR):
            directory.mkdir(parents=True, exist_ok=True)
        build_env = {
            **os.environ,
            "GOCACHE": str(go_build),
            "GOMODCACHE": str(go_mod),
            "GOTMPDIR": str(go_tmp),
        }
        completed = subprocess.run(
            [go, "build", "-o", str(BINARY_PATH), "./cmd/idevstd"],
            cwd=str(REPOSITORY_ROOT),
            env=build_env,
            capture_output=True,
            check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError(
                "go build failed:\n"
                + completed.stdout.decode("utf-8", "replace")
                + completed.stderr.decode("utf-8", "replace")
            )

    def _env(self, home: Path, userhome: Path) -> dict[str, str]:
        env = {key: value for key, value in os.environ.items() if not key.startswith("IDEV_STD_")}
        env.pop("INHERE_DEV_STANDARDS_ROOT", None)
        env.update({
            "HOME": str(userhome),
            "USERPROFILE": str(userhome),
            "IDEV_STD_HOME": str(home),
            "IDEV_STD_PYTHON": sys.executable,
            "PYTHONUTF8": "1",
        })
        return env

    def _run(
        self, args: Sequence[object], *, env: dict[str, str], cwd: Path = REPOSITORY_ROOT
    ) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [str(BINARY_PATH), *(str(arg) for arg in args)],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            check=False,
        )

    def _ok(self, args: Sequence[object], *, env: dict[str, str], cwd: Path = REPOSITORY_ROOT) -> dict[str, object]:
        completed = self._run(args, env=env, cwd=cwd)
        self.assertEqual(
            0,
            completed.returncode,
            f"idevstd {' '.join(str(a) for a in args)} failed\n"
            f"stdout={completed.stdout.decode('utf-8', 'replace')}\n"
            f"stderr={completed.stderr.decode('utf-8', 'replace')}",
        )
        text = completed.stdout.decode("utf-8").strip()
        return json.loads(text) if text else {}

    def test_single_version_end_to_end_flow(self) -> None:
        with temp_dir("flow-") as root:
            userhome = root / "userhome"
            home = root / "idevstd-home"
            userhome.mkdir()
            env = self._env(home, userhome)

            # Pre-seed a 1.x shim in ~/.claude/skills and a user-owned skill.
            claude_skills = userhome / ".claude" / "skills"
            legacy_skill = claude_skills / "inhere-load-standards"
            legacy_skill.mkdir(parents=True)
            (legacy_skill / "SKILL.md").write_text("old shim\n", encoding="utf-8")
            legacy_manifest = claude_skills / ".inhere-dev-standards-loader.json"
            legacy_manifest.write_text(json.dumps({
                "schema_version": 1,
                "target": str(claude_skills),
                "owned_files": [
                    {"path": "inhere-load-standards/SKILL.md", "sha256": "sha256:legacy"}
                ],
            }), encoding="utf-8")
            custom_skill = userhome / ".agents" / "skills" / "my-custom" / "SKILL.md"
            custom_skill.parent.mkdir(parents=True)
            custom_skill.write_text("user skill\n", encoding="utf-8")

            installed = self._ok(["install", "--from", REPOSITORY_ROOT], env=env)
            self.assertEqual("INSTALLED", installed["status"])
            runtime_root = home / "runtime"
            self.assertTrue((runtime_root / "plugins" / "inhere-dev-standards" / "standards-catalog.json").is_file())

            synced = self._ok(["skills", "sync"], env=env)
            self.assertIn(synced["status"], {"INSTALLED", "UPDATED"})
            verified = self._ok(["skills", "verify"], env=env)
            self.assertEqual("OK", verified["status"])
            self.assertFalse(legacy_manifest.exists())

            for agent_dir in (".agents", ".claude", ".codex"):
                skills_dir = userhome / agent_dir / "skills"
                manifest = json.loads((skills_dir / ".idevstd-skills.json").read_text(encoding="utf-8"))
                self.assertEqual(4, len(manifest["skills"]), agent_dir)
                for skill in SKILL_NAMES:
                    skill_dir = skills_dir / skill
                    self.assertTrue((skill_dir / "SKILL.md").is_file(), f"{agent_dir}/{skill}/SKILL.md")
                    self.assertFalse((skill_dir / "scripts").exists(), f"{agent_dir}/{skill}/scripts must not be copied")
                    self.assertIn(skill, manifest["skills"])
            self.assertEqual("user skill\n", custom_skill.read_text(encoding="utf-8"))

            ws = root / "workspace"
            ws.mkdir()
            initialized = self._ok(
                ["init", "--profile", "ai-workspace", "--workspace", ws, "--yes"], env=env
            )
            self.assertEqual("APPLIED", initialized["status"])
            manifest = json.loads((ws / "standards.json").read_text(encoding="utf-8"))
            self.assertEqual(["ai-workspace"], manifest["profiles"])
            self.assertNotIn("standards_release", manifest)
            self.assertNotIn("standards_revision", manifest)

            loaded = self._ok(
                [
                    "load", "--workspace", ws, "--task", "explain", "--agent", "claude",
                    "--consumer-mode", "--delivery", "semantic",
                ],
                env=env,
                cwd=ws,
            )
            for key in ("payload_sha256", "session_fingerprint", "delivery_id"):
                self.assertIn(key, loaded)
            init_git_repo(ws)
            linted = self._ok(["lint", "--workspace", ws, "--all", "--json"], env=env, cwd=ws)
            self.assertTrue(linted.get("ok", False))

            drift = userhome / ".agents" / "skills" / "inhere-load-standards" / "SKILL.md"
            drift.write_text("drifted content\n", encoding="utf-8")
            updated = self._ok(["update", "--skills-only"], env=env)
            self.assertEqual("SKIPPED", updated["core"])
            self.assertEqual("SKIPPED", updated["packs"])
            self.assertEqual("UPDATED", updated["status"])
            self.assertNotEqual("drifted content\n", drift.read_text(encoding="utf-8"))

            checked = self._ok(["check", "--workspace", ws], env=env)
            self.assertEqual("OK", checked["status"])
            items = {item["name"]: item for item in checked["items"]}
            for name in ("idevstd", "git", "config", "python", "global_dir", "runtime", "workspace"):
                self.assertEqual("OK", items[name]["status"], items.get(name))
            for label in ("agents", "claude", "codex"):
                self.assertEqual("OK", items[f"skill:{label}"]["status"], items.get(f"skill:{label}"))

            # Legacy workspace manifest: old pin fields + object rule_pack must work unchanged.
            pack_source = init_pack_repo(root / "demo-pack", RULE_PACK_FIXTURE)
            self._ok(["pack", "add", pack_source], env=env)
            self._ok(["pack", "install", "demo"], env=env)
            legacy_ws = root / "legacy-workspace"
            legacy_ws.mkdir()
            (legacy_ws / "standards.json").write_text(
                json.dumps({
                    "$schema": "inhere-dev-standards://workspace-manifest/v1",
                    "standards_release": "0.99.0",
                    "standards_revision": "a" * 40,
                    "profiles": ["ai-workspace", "demo:demo-backend"],
                    "rule_pack": {
                        "name": "demo",
                        "release": "1.0.0",
                        "revision": "b" * 40,
                    },
                    "local_context": ["workspace.md"],
                    "exceptions": [],
                }, indent=2) + "\n",
                encoding="utf-8",
            )
            (legacy_ws / "workspace.md").write_text("# Legacy workspace\n", encoding="utf-8")
            init_git_repo(legacy_ws)

            legacy_loaded = self._ok(
                [
                    "load", "--workspace", legacy_ws, "--task", "explain", "--agent", "claude",
                    "--consumer-mode", "--delivery", "semantic",
                ],
                env=env,
                cwd=legacy_ws,
            )
            self.assertIn("payload_sha256", legacy_loaded)
            legacy_linted = self._ok(["lint", "--workspace", legacy_ws, "--all", "--json"], env=env, cwd=legacy_ws)
            self.assertTrue(legacy_linted.get("ok", False))
            legacy_checked = self._ok(["check", "--workspace", legacy_ws], env=env)
            legacy_items = {item["name"]: item for item in legacy_checked["items"]}
            self.assertEqual("OK", legacy_items["workspace"]["status"])


if __name__ == "__main__":
    unittest.main()
