"""Real-runtime parity between the idevstd Go binary and the direct scripts.

Builds cmd/idevstd once per module and, for the workspace-pinned release,
asserts the binary and the direct `standards.py` / `runtime_locator.py`
invocations agree byte-for-byte (or receipt-for-receipt, for `load`, whose
`payload_path` may legitimately differ across two separate runs). Skips
cleanly when `go` is not on PATH or the real releases root/release is
unavailable, so the module never fabricates its own fixture runtime.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Sequence


PLUGIN_ROOT = Path(__file__).resolve().parents[3]
REPOSITORY_ROOT = PLUGIN_ROOT.parents[1]
TOOLS_DIR = REPOSITORY_ROOT
CACHE_ROOT = REPOSITORY_ROOT / "tmp" / "_cache" / "main"
BUILD_DIR = CACHE_ROOT / "build"
BINARY_PATH = BUILD_DIR / "idev-std-test"

RELEASES_ROOT_ENV = "IDEV_STD_RELEASES_ROOT"
SEMVER_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")


def _workspace_pin() -> str:
    """The release this repository pins; never hard-coded so that a release
    bump does not turn this test into a version surface."""
    manifest = json.loads((REPOSITORY_ROOT / "standards.json").read_text(encoding="utf-8"))
    return str(manifest["standards_release"])


def _another_release(releases_root: Path, pinned: str) -> str | None:
    candidates = sorted(
        entry.name for entry in releases_root.iterdir()
        if entry.is_dir() and SEMVER_RE.match(entry.name) and entry.name != pinned
    )
    return candidates[-1] if candidates else None


PINNED_RELEASE = _workspace_pin()


def _run(args: Sequence[object], *, cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [str(arg) for arg in args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        check=False,
    )


def _json(completed: subprocess.CompletedProcess[bytes]) -> dict[str, object]:
    return json.loads(completed.stdout.decode("utf-8"))


class IdevStdBinaryIntegrationTests(unittest.TestCase):
    """Compares `idevstd` against the real release this repository pins."""

    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        go = shutil.which("go")
        if go is None:
            raise unittest.SkipTest("go is not on PATH")

        releases_root_value = os.environ.get(RELEASES_ROOT_ENV)
        if not releases_root_value:
            raise unittest.SkipTest(f"{RELEASES_ROOT_ENV} is not set")
        releases_root = Path(releases_root_value).resolve()
        release_dir = releases_root / PINNED_RELEASE
        if not release_dir.is_dir():
            raise unittest.SkipTest(f"{release_dir} is missing")

        cls.releases_root = releases_root
        cls.release_dir = release_dir
        cls.plugin_root = release_dir / "plugins" / "inhere-dev-standards"
        cls.script = (
            cls.plugin_root / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
        )
        cls.locator = (
            cls.plugin_root / "skills" / "inhere-load-standards" / "scripts" / "runtime_locator.py"
        )
        if not cls.script.is_file() or not cls.locator.is_file():
            raise unittest.SkipTest(f"{PINNED_RELEASE} release is missing expected scripts")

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
            cwd=str(TOOLS_DIR),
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

        cls.base_env = {**os.environ, RELEASES_ROOT_ENV: str(releases_root)}

    def _direct(
        self, args: Sequence[object], *, cwd: Path = REPOSITORY_ROOT, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        return _run(["python3", self.script, *args], cwd=cwd, env=env or self.base_env)

    def _binary(
        self, args: Sequence[object], *, cwd: Path = REPOSITORY_ROOT, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        return _run([BINARY_PATH, *args], cwd=cwd, env=env or self.base_env)

    def test_probe_matches_direct_script(self) -> None:
        args = ["probe", "--workspace", str(REPOSITORY_ROOT)]
        direct = self._direct(args)
        binary = self._binary(args)
        self.assertEqual(direct.returncode, binary.returncode)
        self.assertEqual(direct.stdout, binary.stdout)

    def test_doctor_consumer_with_standards_root_matches_direct_script(self) -> None:
        args = ["doctor", "--consumer", "--standards-root", str(self.plugin_root)]
        direct = self._direct(args)
        binary = self._binary(args)
        self.assertEqual(0, direct.returncode, direct.stdout + direct.stderr)
        self.assertEqual(direct.returncode, binary.returncode)
        self.assertEqual(direct.stdout, binary.stdout)

    def test_resolve_matches_direct_script(self) -> None:
        args = [
            "resolve", "--workspace", str(REPOSITORY_ROOT), "--task", "explain",
            "--agent", "claude", "--consumer-mode",
        ]
        direct = self._direct(args)
        binary = self._binary(args)
        self.assertEqual(direct.returncode, binary.returncode)
        self.assertEqual(direct.stdout, binary.stdout)

    def test_load_semantic_receipts_match_ignoring_payload_path(self) -> None:
        args = [
            "load", "--workspace", str(REPOSITORY_ROOT), "--task", "explain",
            "--agent", "claude", "--consumer-mode", "--delivery", "semantic",
            "--thinking-mode", "rigorous",
        ]
        direct = self._direct(args)
        binary = self._binary(args)
        self.assertEqual(0, direct.returncode, direct.stdout + direct.stderr)
        self.assertEqual(0, binary.returncode, binary.stdout + binary.stderr)

        direct_receipt = _json(direct)
        binary_receipt = _json(binary)
        direct_receipt.pop("payload_path", None)
        binary_receipt.pop("payload_path", None)
        self.assertEqual(direct_receipt, binary_receipt)
        for key in ("payload_sha256", "delivery_id", "session_fingerprint", "resolution_scope_digest"):
            self.assertIn(key, direct_receipt)

    def test_locate_matches_runtime_locator_select(self) -> None:
        direct = _run(
            [
                "python3", self.locator, "select", "--workspace", str(REPOSITORY_ROOT),
                "--entry", "universal", "--releases-root", str(self.releases_root),
            ],
            cwd=REPOSITORY_ROOT,
            env=self.base_env,
        )
        binary = self._binary(["locate", "--workspace", str(REPOSITORY_ROOT)])
        self.assertEqual(direct.returncode, binary.returncode)
        self.assertEqual(direct.stdout, binary.stdout)

    def test_which_reports_workspace_pin_and_release_dir(self) -> None:
        completed = self._binary(["which", "--workspace", str(REPOSITORY_ROOT)])
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        payload = _json(completed)
        self.assertEqual(PINNED_RELEASE, payload["workspace_pin"])
        self.assertEqual(str(self.release_dir), payload["release_dir"])

    def test_release_override_rejected_on_load_but_allowed_on_which(self) -> None:
        load_args = [
            "load", "--release", PINNED_RELEASE, "--workspace", str(REPOSITORY_ROOT),
            "--task", "explain", "--agent", "claude", "--consumer-mode",
            "--delivery", "semantic", "--thinking-mode", "rigorous",
        ]
        rejected = self._binary(load_args)
        self.assertEqual(3, rejected.returncode)
        self.assertEqual("RELEASE_OVERRIDE_REJECTED", _json(rejected)["error"])

        which_override = self._binary(["which", "--release", PINNED_RELEASE, "--workspace", str(REPOSITORY_ROOT)])
        self.assertEqual(0, which_override.returncode, which_override.stdout + which_override.stderr)
        self.assertIn(b"release_override=true", which_override.stderr)

    def test_releases_root_without_env_defaults_to_the_global_home(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            env = {key: value for key, value in self.base_env.items() if key != RELEASES_ROOT_ENV}
            env["IDEV_STD_HOME"] = home
            env["IDEV_STD_CONFIG"] = str(Path(home) / "config.json")
            completed = self._binary(["probe", "--workspace", str(REPOSITORY_ROOT)], env=env)
            self.assertEqual(3, completed.returncode)
            payload = _json(completed)
            self.assertEqual("RELEASE_DIR_MISSING", payload["error"])
            self.assertIn(str(Path(home) / "releases"), payload["message"])

    def test_workspace_without_manifest_falls_back_to_the_default_release(self) -> None:
        # The filesystem root has no standards.json and no parent, so cwd alone
        # (no --workspace) has no pin and the binary resolves default_release.
        # Which outcome is correct depends on whether the real releases root
        # carries a stable pointer, so this asserts both halves of the contract
        # rather than assuming one. Nothing is written there either way.
        filesystem_root = Path(REPOSITORY_ROOT.anchor)
        self.assertFalse((filesystem_root / "standards.json").exists())
        pointer = self.releases_root / "stable"
        completed = self._binary(["probe"], cwd=filesystem_root)
        if not pointer.exists():
            self.assertEqual(3, completed.returncode)
            self.assertEqual("DEFAULT_RELEASE_UNRESOLVED", _json(completed)["error"])
            return
        # With a pointer present the unbound directory must select that release
        # and come back with the baseline, never guess a version.
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        payload = _json(completed)
        self.assertEqual("UNBOUND", payload["binding_status"])
        self.assertEqual("BASELINE", payload["action"])
        self.assertRegex(
            pointer.read_text(encoding="utf-8").strip(), r"^\d+\.\d+\.\d+$"
        )

    def test_malformed_manifest_still_reports_the_manifest_error(self) -> None:
        # The pin fallback must not swallow a manifest that exists but is
        # unusable; that stays WORKSPACE_MANIFEST_NOT_FOUND.
        fixture_parent = REPOSITORY_ROOT / "tmp" / "idev-std-binary-tests"
        fixture_parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="bad-manifest-", dir=fixture_parent) as directory:
            workspace = Path(directory)
            (workspace / "standards.json").write_text("{not json", encoding="utf-8")
            completed = self._binary(["probe", "--workspace", str(workspace)], cwd=REPOSITORY_ROOT)
            self.assertEqual(3, completed.returncode)
            self.assertEqual("WORKSPACE_MANIFEST_NOT_FOUND", _json(completed)["error"])

    def test_pin_change_moves_which_release_dir(self) -> None:
        second_release = _another_release(self.releases_root, PINNED_RELEASE)
        if second_release is None:
            self.skipTest("no second release under the releases root")
        second_release_dir = self.releases_root / second_release
        if not second_release_dir.is_dir():
            self.skipTest(f"{second_release_dir} is missing")

        fixture_parent = REPOSITORY_ROOT / "tmp" / "idev-std-binary-tests"
        fixture_parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="pin-change-", dir=fixture_parent) as directory:
            workspace = Path(directory)
            manifest = {
                "$schema": "inhere-dev-standards://workspace-manifest/v1",
                "standards_release": second_release,
                "standards_revision": "0" * 40,
                "exceptions": [],
                "local_context": [],
                "profiles": ["ai-workspace"],
            }
            (workspace / "standards.json").write_text(json.dumps(manifest), encoding="utf-8")

            completed = self._binary(["which", "--workspace", str(workspace)])
            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            payload = _json(completed)
            self.assertEqual(second_release, payload["workspace_pin"])
            self.assertEqual(str(second_release_dir), payload["release_dir"])


if __name__ == "__main__":
    unittest.main()
