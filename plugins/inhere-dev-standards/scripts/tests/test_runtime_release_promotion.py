from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
PRODUCER = PLUGIN_ROOT / "scripts" / "runtime_release_promotion.py"
RELEASE = "2.4.6"


class RuntimeReleasePromotionCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source, self.revision = self.create_runtime(self.root / "legacy", RELEASE)
        self.releases = self.root / "releases"
        self.releases.mkdir()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def git(self, repository: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(repository), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=check,
        )

    def create_runtime(
        self,
        repository: Path,
        release: str,
        *,
        doctor_exit: int = 0,
        doctor_reject_bound_cwd: bool = False,
        marker: str = "source",
    ) -> tuple[Path, str]:
        plugin = repository / "plugins" / "inhere-dev-standards"
        (plugin / ".codex-plugin").mkdir(parents=True)
        scripts = plugin / "skills" / "inhere-load-standards" / "scripts"
        scripts.mkdir(parents=True)
        (plugin / ".codex-plugin" / "plugin.json").write_text(
            json.dumps({"name": "inhere-dev-standards", "version": release}),
            encoding="utf-8",
        )
        (plugin / "standards-catalog.json").write_text(
            json.dumps({"plugin_version": release, "standards_version": "7.8.9"}),
            encoding="utf-8",
        )
        (plugin / "skills" / "inhere-load-standards" / "SKILL.md").write_text(
            "# loader\n", encoding="utf-8"
        )
        (scripts / "trusted_launcher.py").write_text("# trusted\n", encoding="utf-8")
        doctor_source = "import json, sys\nfrom pathlib import Path\n"
        if doctor_reject_bound_cwd:
            doctor_source += (
                "if (Path.cwd() / 'standards.json').is_file():\n"
                "    print(json.dumps({'code': 'STANDARDS_RUNTIME_VERSION_MISMATCH'}))\n"
                "    raise SystemExit(2)\n"
            )
        doctor_source += (
            f"print(json.dumps({{'status': 'PASS', 'marker': {marker!r}}}))\n"
            f"raise SystemExit({doctor_exit})\n"
        )
        (scripts / "standards.py").write_text(doctor_source, encoding="utf-8")
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repository, check=True)
        self.git(repository, "config", "user.email", "fixture@example.invalid")
        self.git(repository, "config", "user.name", "Fixture")
        self.git(repository, "add", ".")
        self.git(repository, "commit", "-q", "-m", marker)
        revision = self.git(repository, "rev-parse", "HEAD").stdout.strip()
        self.git(repository, "checkout", "-q", "--detach", revision)
        return repository, revision

    def command(
        self,
        operation: str,
        *,
        source: Path | None = None,
        release: str = RELEASE,
        revision: str | None = None,
        token: str | None = None,
    ) -> list[str]:
        result = [
            sys.executable,
            str(PRODUCER),
            operation,
            "--source",
            str(source or self.source),
            "--releases-root",
            str(self.releases),
            "--release",
            release,
            "--revision",
            revision or self.revision,
        ]
        if token is not None:
            result.extend(["--staging-token", token])
        return result

    def run_cli(
        self, *args: str, cwd: Path | None = None
    ) -> tuple[subprocess.CompletedProcess[str], dict[str, object]]:
        completed = subprocess.run(
            list(args),
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertTrue(completed.stdout.strip(), completed.stderr)
        return completed, json.loads(completed.stdout)

    def preview(self) -> dict[str, object]:
        completed, payload = self.run_cli(*self.command("preview"))
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertEqual("PREVIEW", payload["status"])
        return payload

    def test_preview_is_read_only_and_returns_bound_token(self) -> None:
        before = sorted(path.name for path in self.releases.iterdir())
        payload = self.preview()
        self.assertEqual(before, sorted(path.name for path in self.releases.iterdir()))
        self.assertEqual("CREATED", payload["planned_result"])
        self.assertRegex(str(payload["staging_token"]), r"^[0-9a-f]{24}$")
        self.assertEqual([], payload["actions"])

    def test_promotion_doctor_is_independent_of_invoking_workspace(self) -> None:
        source, revision = self.create_runtime(
            self.root / "cwd-sensitive",
            RELEASE,
            doctor_reject_bound_cwd=True,
            marker="cwd-sensitive",
        )
        bound_caller = self.root / "bound-caller"
        bound_caller.mkdir()
        (bound_caller / "standards.json").write_text(
            json.dumps({"standards_release": "0.0.1"}), encoding="utf-8"
        )

        completed, payload = self.run_cli(
            *self.command("preview", source=source, revision=revision), cwd=bound_caller
        )

        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertEqual("PREVIEW", payload["status"])
        completed, payload = self.run_cli(
            *self.command(
                "apply",
                source=source,
                revision=revision,
                token=str(payload["staging_token"]),
            ),
            cwd=bound_caller,
        )
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertEqual("CREATED", payload["status"])

    def test_apply_creates_detached_clean_self_contained_runtime(self) -> None:
        preview = self.preview()
        completed, payload = self.run_cli(
            *self.command("apply", token=str(preview["staging_token"]))
        )
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertEqual("CREATED", payload["status"])
        target = self.releases / RELEASE
        self.assertTrue((target / ".git").is_dir())
        self.assertEqual(self.revision, self.git(target, "rev-parse", "HEAD").stdout.strip())
        self.assertEqual(1, self.git(target, "symbolic-ref", "-q", "HEAD", check=False).returncode)
        self.assertEqual("", self.git(target, "status", "--porcelain").stdout)
        self.assertEqual(str(target.resolve()), str(Path(str(payload["target_path"])).resolve()))

    def test_apply_same_identity_returns_already_present_without_staging(self) -> None:
        target = self.releases / RELEASE
        shutil.copytree(self.source, target)
        preview = self.preview()
        self.assertEqual("ALREADY_PRESENT", preview["planned_result"])
        completed, payload = self.run_cli(
            *self.command("apply", token=str(preview["staging_token"]))
        )
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertEqual("ALREADY_PRESENT", payload["status"])
        self.assertEqual([], list(self.releases.glob(f".{RELEASE}.staging-*")))

    def test_target_appearing_after_preview_is_reconciled_without_replacement(self) -> None:
        preview = self.preview()
        target = self.releases / RELEASE
        shutil.copytree(self.source, target)
        completed, payload = self.run_cli(
            *self.command("apply", token=str(preview["staging_token"]))
        )
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertEqual("ALREADY_PRESENT", payload["status"])
        self.assertEqual(self.revision, self.git(target, "rev-parse", "HEAD").stdout.strip())

    def test_different_existing_target_returns_conflict_without_overwrite(self) -> None:
        other, other_revision = self.create_runtime(self.root / "other", RELEASE, marker="other")
        target = self.releases / RELEASE
        shutil.copytree(other, target)
        completed, payload = self.run_cli(*self.command("preview"))
        self.assertEqual(2, completed.returncode)
        self.assertEqual("STANDARDS_RUNTIME_VERSION_CONFLICT", payload["status"])
        self.assertEqual(other_revision, self.git(target, "rev-parse", "HEAD").stdout.strip())

    def test_apply_rejects_wrong_or_missing_preview_token(self) -> None:
        for token in (None, "0" * 24):
            with self.subTest(token=token):
                completed, payload = self.run_cli(*self.command("apply", token=token))
                self.assertEqual(2, completed.returncode)
                self.assertEqual("STANDARDS_PROMOTION_TOKEN_INVALID", payload["status"])
                self.assertFalse((self.releases / RELEASE).exists())

    def test_invalid_cli_input_is_one_stable_json_error(self) -> None:
        completed, payload = self.run_cli(sys.executable, str(PRODUCER), "unknown")
        self.assertEqual(2, completed.returncode)
        self.assertEqual("STANDARDS_PROMOTION_INPUT_INVALID", payload["status"])
        self.assertEqual("", completed.stderr)

    def test_foreign_staging_is_preserved_and_fails_closed(self) -> None:
        preview = self.preview()
        token = str(preview["staging_token"])
        staging = self.releases / f".{RELEASE}.staging-{token}"
        staging.mkdir()
        (staging / "foreign.txt").write_text("preserve", encoding="utf-8")
        completed, payload = self.run_cli(*self.command("apply", token=token))
        self.assertEqual(2, completed.returncode)
        self.assertEqual("STANDARDS_PROMOTION_STAGING_CONFLICT", payload["status"])
        self.assertEqual("preserve", (staging / "foreign.txt").read_text(encoding="utf-8"))

    def test_wrong_release_revision_and_doctor_failure_are_rejected(self) -> None:
        bad_doctor, bad_revision = self.create_runtime(
            self.root / "bad-doctor", RELEASE, doctor_exit=7, marker="bad-doctor"
        )
        cases = (
            (self.command("preview", release="0.10", revision=self.revision), "STANDARDS_RELEASE_INVALID"),
            (self.command("preview", release="9.9.9", revision=self.revision), "STANDARDS_RUNTIME_VERSION_MISMATCH"),
            (self.command("preview", revision="f" * 40), "STANDARDS_RUNTIME_REVISION_MISMATCH"),
            (self.command("preview", source=bad_doctor, revision=bad_revision), "STANDARDS_RUNTIME_DOCTOR_FAILED"),
        )
        for command, code in cases:
            with self.subTest(code=code):
                completed, payload = self.run_cli(*command)
                self.assertEqual(2, completed.returncode)
                self.assertEqual(code, payload["status"])

    def test_linked_worktree_and_shared_clone_are_not_sources(self) -> None:
        worktree = self.root / "linked"
        self.git(self.source, "worktree", "add", "--detach", str(worktree), self.revision)
        shared = self.root / "shared"
        subprocess.run(["git", "clone", "-q", "--shared", str(self.source), str(shared)], check=True)
        self.git(shared, "checkout", "-q", "--detach", self.revision)
        for source in (worktree, shared):
            with self.subTest(source=source):
                completed, payload = self.run_cli(*self.command("preview", source=source))
                self.assertEqual(2, completed.returncode)
                self.assertEqual("STANDARDS_RUNTIME_NOT_SELF_CONTAINED", payload["status"])

    @unittest.skipUnless(os.name == "nt", "Windows reparse behavior")
    def test_reparse_source_is_rejected(self) -> None:
        linked = self.root / "source-link"
        try:
            os.symlink(self.source, linked, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"cannot create directory symlink: {exc}")
        completed, payload = self.run_cli(*self.command("preview", source=linked))
        self.assertEqual(2, completed.returncode)
        self.assertEqual("STANDARDS_RUNTIME_PATH_UNSAFE", payload["status"])



RULE_PACK_FIXTURE = PLUGIN_ROOT / "scripts" / "tests" / "fixtures" / "rule-packs" / "demo"
VALIDATOR_RELEASE = "3.0.0"


class RulePackPromotionCliTests(unittest.TestCase):
    """Pack mode: <collection>/packs/<name>/<release>, validated by a published runtime."""

    git = RuntimeReleasePromotionCliTests.git
    run_cli = RuntimeReleasePromotionCliTests.run_cli

    def tearDown(self) -> None:
        self.temp.cleanup()

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.collection = self.root / "releases"
        self.collection.mkdir()
        self.create_validator(self.collection / VALIDATOR_RELEASE)
        self.pack_source, self.pack_revision = self.create_pack(self.root / "pack-src")

    def create_validator(self, runtime: Path) -> None:
        scripts = runtime / "plugins" / "inhere-dev-standards" / "skills" / "inhere-load-standards" / "scripts"
        scripts.mkdir(parents=True)
        (scripts / "standards.py").write_text(
            "import json, sys\nfrom pathlib import Path\n"
            "pack = Path(sys.argv[sys.argv.index('--rule-pack') + 1])\n"
            "if (pack / 'BROKEN-VALIDATOR').exists():\n"
            "    print(json.dumps({'code': 'STANDARDS_RELEASE_REQUIRED'}))\n    raise SystemExit(2)\n"
            "if (pack / 'BAD').exists():\n"
            "    print(json.dumps({'status': 'FAIL', 'errors': [{'code': 'RULE_PACK_INVALID', 'message': 'bad'}]}))\n"
            "    raise SystemExit(2)\n"
            "if (pack / 'OLD-CORE').exists():\n"
            "    print(json.dumps({'status': 'FAIL', 'errors': [{'code': 'RULE_PACK_CORE_TOO_OLD', 'message': 'old'}]}))\n"
            "    raise SystemExit(2)\n"
            "print(json.dumps({'status': 'PASS', 'cwd': str(Path.cwd())}))\n",
            encoding="utf-8",
        )

    def create_pack(self, repository: Path, *, extra: str | None = None) -> tuple[Path, str]:
        shutil.copytree(RULE_PACK_FIXTURE, repository)
        if extra:
            (repository / extra).write_text("x\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repository, check=True)
        self.git(repository, "config", "user.email", "fixture@example.invalid")
        self.git(repository, "config", "user.name", "Fixture")
        self.git(repository, "add", ".")
        self.git(repository, "commit", "-q", "-m", "pack")
        revision = self.git(repository, "rev-parse", "HEAD").stdout.strip()
        self.git(repository, "checkout", "-q", "--detach", revision)
        return repository, revision

    def pack_command(self, operation: str, *, source: Path | None = None, revision: str | None = None,
                     releases_root: Path | None = None, token: str | None = None) -> list[str]:
        result = [
            sys.executable, str(PRODUCER), operation, "--pack", "--validator-release", VALIDATOR_RELEASE,
            "--source", str(source or self.pack_source),
            "--releases-root", str(releases_root or self.collection / "packs" / "demo"),
            "--release", "1.0.0", "--revision", revision or self.pack_revision,
        ]
        if token is not None:
            result.extend(["--staging-token", token])
        return result

    def test_first_pack_preview_writes_nothing_and_apply_creates_packs_tree(self) -> None:
        completed, preview = self.run_cli(*self.pack_command("preview"))
        self.assertEqual(0, completed.returncode, completed.stdout)
        self.assertEqual("CREATED", preview["planned_result"])
        self.assertFalse((self.collection / "packs").exists())
        self.assertEqual("PASS", preview["source_identity"]["validation"]["status"])
        completed, applied = self.run_cli(*self.pack_command("apply", token=str(preview["staging_token"])))
        self.assertEqual(0, completed.returncode, completed.stdout)
        self.assertEqual("CREATED", applied["status"])
        target = self.collection / "packs" / "demo" / "1.0.0"
        self.assertTrue((target / "rule-pack.json").is_file())
        self.assertEqual("rule-pack", applied["target_identity"]["root_role"])
        self.assertEqual(["1.0.0"], sorted(path.name for path in target.parent.iterdir()))
        completed, again = self.run_cli(*self.pack_command("preview"))
        self.assertEqual("ALREADY_PRESENT", again["planned_result"])

    def test_pack_failing_validation_is_rule_pack_invalid(self) -> None:
        source, revision = self.create_pack(self.root / "bad-src", extra="BAD")
        completed, payload = self.run_cli(*self.pack_command("preview", source=source, revision=revision))
        self.assertEqual(2, completed.returncode)
        self.assertEqual("RULE_PACK_INVALID", payload["status"])

    def test_pack_needing_a_newer_core_is_rule_pack_core_too_old(self) -> None:
        source, revision = self.create_pack(self.root / "old-core-src", extra="OLD-CORE")
        completed, payload = self.run_cli(*self.pack_command("preview", source=source, revision=revision))
        self.assertEqual(2, completed.returncode)
        self.assertEqual("RULE_PACK_CORE_TOO_OLD", payload["status"])

    def test_broken_or_missing_validator_is_input_invalid(self) -> None:
        source, revision = self.create_pack(self.root / "broken-src", extra="BROKEN-VALIDATOR")
        completed, payload = self.run_cli(*self.pack_command("preview", source=source, revision=revision))
        self.assertEqual("STANDARDS_PROMOTION_INPUT_INVALID", payload["status"])
        shutil.rmtree(self.collection / VALIDATOR_RELEASE)
        completed, payload = self.run_cli(*self.pack_command("preview"))
        self.assertEqual("STANDARDS_PROMOTION_INPUT_INVALID", payload["status"])

    def test_pack_target_shape_and_name_are_checked(self) -> None:
        completed, payload = self.run_cli(*self.pack_command("preview", releases_root=self.collection / "demo"))
        self.assertEqual("STANDARDS_RUNTIME_PATH_UNSAFE", payload["status"])
        completed, payload = self.run_cli(*self.pack_command("preview", releases_root=self.collection / "packs" / "other"))
        self.assertEqual("STANDARDS_RUNTIME_VERSION_MISMATCH", payload["status"])

    def test_pack_requires_validator_release(self) -> None:
        command = [item for item in self.pack_command("preview") if item not in ("--validator-release", VALIDATOR_RELEASE)]
        completed, payload = self.run_cli(*command)
        self.assertEqual("STANDARDS_PROMOTION_INPUT_INVALID", payload["status"])

if __name__ == "__main__":
    unittest.main()
