from __future__ import annotations

import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


PLUGIN_ROOT = Path(__file__).resolve().parents[2]


def _import(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class TrustedEvidenceVerifierTests(unittest.TestCase):
    def _fixture(self, root: Path):
        repository = root / "repository"
        plugin = repository / "plugins" / "inhere-dev-standards"
        shutil.copytree(PLUGIN_ROOT, plugin, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        (repository / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
        subprocess.run(["git", "init", "-b", "main", str(repository)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repository), "config", "user.email", "fixture@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(repository), "config", "user.name", "Fixture"], check=True)
        subprocess.run(["git", "-C", str(repository), "config", "core.autocrlf", "false"], check=True)
        subprocess.run(["git", "-C", str(repository), "add", ".gitignore", "plugins/inhere-dev-standards"], check=True)
        subprocess.run(["git", "-C", str(repository), "commit", "-m", "fixture"], check=True, capture_output=True)
        subprocess.run(
            ["git", "-C", str(repository), "checkout", "--detach", "HEAD"],
            check=True,
            capture_output=True,
        )

        workspace = root / "workspace"
        evidence = workspace / "tmp" / "idev-std"
        evidence.mkdir(parents=True)
        (workspace / "CLAUDE.md").write_text("# Fixture Claude entry\n", encoding="utf-8")
        (workspace / "workspace.md").write_text("# Fixture context\n", encoding="utf-8")
        (workspace / "standards.json").write_text(json.dumps({
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools"],
            "local_context": ["workspace.md"],
            "exceptions": [],
        }), encoding="utf-8")
        fake_claude = root / "fake-claude.cmd"
        fake_claude.write_text("@echo off\r\nexit /b 0\r\n", encoding="utf-8")

        launcher_path = plugin / "skills" / "inhere-load-standards" / "scripts" / "trusted_launcher.py"
        launcher = _import(launcher_path, f"trusted_launcher_fixture_{id(root)}")

        def fake_run_claude(argv, cwd, stdin_bytes, **kwargs):
            prompt = stdin_bytes.decode("utf-8")
            raw = prompt.split("BEGIN_TRUSTED_BUNDLE\n", 1)[1].split("\nEND_TRUSTED_BUNDLE", 1)[0]
            bundle = launcher.strict_json_loads(raw)
            report = launcher.expected_report(bundle)
            lines = [
                json.dumps({"type": "system", "subtype": "init", "tools": [], "mcp_servers": [], "plugins": []}),
                json.dumps({
                    "type": "result",
                    "subtype": "success",
                    "is_error": False,
                    "api_error_status": None,
                    "terminal_reason": "completed",
                    "result": json.dumps(report, ensure_ascii=False),
                }, ensure_ascii=False),
            ]
            identity = {
                "pid": 4242,
                "started_at": "2026-07-25T00:00:00Z",
                "argv_sha256": launcher._argv_digest(argv),
                "cwd": Path(cwd).resolve().as_posix(),
                "executable": launcher._display_path(Path(argv[0])),
            }
            return 0, lines, "", identity

        args = Namespace(
            workspace=str(workspace),
            task=["implement"],
            standards_root=str(plugin),
            evidence_root=str(evidence),
            run_id="trusted-verifier-fixture",
            claude=str(fake_claude),
            claude_timeout=30,
        )
        with mock.patch.object(launcher, "_claude_version", return_value="2.1.292"), mock.patch.object(
            launcher, "_run_claude", side_effect=fake_run_claude
        ):
            run_dir = launcher.execute(args)

        verifier = _import(
            plugin / "scripts" / "verify_trusted_launcher_evidence.py",
            f"trusted_verifier_fixture_{id(root)}",
        )
        return repository, plugin, run_dir, launcher, verifier

    @staticmethod
    def _rewrite_index(run_dir: Path, launcher, mutate) -> None:
        index_path = run_dir / "evidence-index.json"
        index = launcher.strict_json_loads(index_path.read_bytes())
        mutate(index)
        index["evidence_index_sha256"] = launcher.sha256_bytes(launcher.canonical_json_bytes(index["payload"]))
        index_path.write_bytes(launcher.canonical_json_bytes(index))
        completion = {
            "$schema": "inhere-dev-standards://trusted-launcher-completion/v1",
            "run_id": index["payload"]["run_id"],
            "evidence_index_sha256": index["evidence_index_sha256"],
            "outcome": "PASS",
        }
        (run_dir / "completion.json").write_bytes(launcher.canonical_json_bytes(completion))

    def test_reparse_artifact_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            artifact = root / "artifact.json"
            artifact.write_text("{}", encoding="utf-8")
            verifier = _import(
                PLUGIN_ROOT / "scripts" / "verify_trusted_launcher_evidence.py",
                f"trusted_verifier_reparse_{id(root)}",
            )
            with mock.patch.object(verifier, "_is_reparse", return_value=True):
                with self.assertRaisesRegex(verifier.EvidenceError, "safe regular file"):
                    verifier._safe_artifact(root, artifact.name)

    def test_directory_and_special_artifacts_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            verifier = _import(
                PLUGIN_ROOT / "scripts" / "verify_trusted_launcher_evidence.py",
                f"trusted_verifier_special_{id(root)}",
            )
            artifact_directory = root / "artifact.json"
            artifact_directory.mkdir()
            with self.assertRaisesRegex(verifier.EvidenceError, "safe regular file"):
                verifier._safe_artifact(root, artifact_directory.name)

            artifact_directory.rmdir()
            artifact = root / "artifact.json"
            artifact.write_text("{}", encoding="utf-8")
            fake_special = SimpleNamespace(st_file_attributes=0, st_mode=stat.S_IFIFO)
            with mock.patch.object(type(artifact), "lstat", return_value=fake_special):
                with self.assertRaisesRegex(verifier.EvidenceError, "safe regular file"):
                    verifier._safe_artifact(root, artifact.name)

    def test_resolver_response_policy_negative_matrix(self) -> None:
        verifier = _import(
            PLUGIN_ROOT / "scripts" / "verify_trusted_launcher_evidence.py",
            "trusted_verifier_response_policy",
        )
        compatibility = {"resolver_response": "full"}
        verifier._verify_resolver_response_policy(
            compatibility, ["python", "standards.py", "resolve", "--response", "full"]
        )
        cases = {
            "missing": ["python", "standards.py", "resolve"],
            "agent": ["python", "standards.py", "resolve", "--response", "agent"],
            "verify": ["python", "standards.py", "resolve", "--response", "verify"],
            "duplicate": [
                "python", "standards.py", "resolve", "--response", "full", "--response", "full",
            ],
        }
        for name, argv in cases.items():
            with self.subTest(name=name), self.assertRaises(verifier.EvidenceError):
                verifier._verify_resolver_response_policy(compatibility, argv)
        with self.assertRaisesRegex(verifier.EvidenceError, "policy is not full"):
            verifier._verify_resolver_response_policy({"resolver_response": "agent"}, ["--response", "full"])

    @unittest.skipUnless(shutil.which("git"), "git is required for provenance fixtures")
    def test_completed_evidence_and_h4_negative_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repository, plugin, run_dir, launcher, verifier = self._fixture(root)

            result = verifier.verify(run_dir)
            self.assertEqual("PASS", result["status"])
            self.assertEqual(11, result["artifact_count"])
            resolver_argv = launcher.strict_json_loads((run_dir / "resolver-argv.json").read_bytes())
            self.assertEqual(1, resolver_argv.count("--response"))
            self.assertEqual("full", resolver_argv[resolver_argv.index("--response") + 1])

            index_path = run_dir / "evidence-index.json"
            completion_path = run_dir / "completion.json"
            original_index = index_path.read_bytes()
            original_completion = completion_path.read_bytes()

            with self.subTest("role_path_swap"):
                def swap(index):
                    artifacts = index["payload"]["artifacts"]
                    artifacts[0]["path"], artifacts[1]["path"] = artifacts[1]["path"], artifacts[0]["path"]

                self._rewrite_index(run_dir, launcher, swap)
                with self.assertRaisesRegex(verifier.EvidenceError, "role/path mapping"):
                    verifier.verify(run_dir)
                index_path.write_bytes(original_index)
                completion_path.write_bytes(original_completion)

            with self.subTest("artifact_symlink"):
                artifact = run_dir / "resolver-stderr.txt"
                original_artifact = artifact.read_bytes()
                target = root / "same-bytes.txt"
                target.write_bytes(original_artifact)
                artifact.unlink()
                try:
                    artifact.symlink_to(target)
                except OSError:
                    artifact.write_bytes(original_artifact)
                    with mock.patch.object(type(artifact), "is_symlink", return_value=True):
                        with self.assertRaisesRegex(verifier.EvidenceError, "safe regular file"):
                            verifier._safe_artifact(run_dir.resolve(), artifact.name)
                else:
                    with self.assertRaisesRegex(verifier.EvidenceError, "safe regular file"):
                        verifier.verify(run_dir)
                    artifact.unlink()
                    artifact.write_bytes(original_artifact)

            with self.subTest("compatibility_drift"):
                compatibility = plugin / "references" / "trusted-launcher-compatibility.json"
                original_compatibility = compatibility.read_bytes()
                compatibility.write_bytes(original_compatibility + b"\n")
                with mock.patch.object(verifier, "_verify_plugin_provenance"):
                    with self.assertRaisesRegex(verifier.EvidenceError, "compatibility policy hash mismatch"):
                        verifier.verify(run_dir)
                compatibility.write_bytes(original_compatibility)

            with self.subTest("compatibility_tuple_drift"):
                catalog = plugin / "standards-catalog.json"
                original_catalog = catalog.read_bytes()
                catalog_payload = launcher.strict_json_loads(original_catalog)
                catalog_payload["standards_version"] = "9.9.9"
                catalog.write_bytes(launcher.canonical_json_bytes(catalog_payload))
                with mock.patch.object(verifier, "_verify_plugin_provenance"):
                    with self.assertRaisesRegex(verifier.EvidenceError, "compatibility tuple mismatch"):
                        verifier.verify(run_dir)
                catalog.write_bytes(original_catalog)

            with self.subTest("fallback_forbidden"):
                catalog = plugin / "standards-catalog.json"
                original_catalog = catalog.read_bytes()
                catalog_payload = launcher.strict_json_loads(original_catalog)
                catalog_payload["agent_entrypoints"]["claude"]["trusted_launcher"]["fallback"] = "autonomous_resolver"
                catalog.write_bytes(launcher.canonical_json_bytes(catalog_payload))
                with mock.patch.object(verifier, "_verify_plugin_provenance"):
                    with self.assertRaisesRegex(verifier.EvidenceError, "fallback is not forbidden"):
                        verifier.verify(run_dir)
                catalog.write_bytes(original_catalog)

            with self.subTest("candidate_head_mismatch"):
                def alter_candidate(index):
                    index["payload"]["candidate_revision"] = "0" * 40

                self._rewrite_index(run_dir, launcher, alter_candidate)
                with self.assertRaisesRegex(verifier.EvidenceError, "HEAD does not match candidate"):
                    verifier.verify(run_dir)
                index_path.write_bytes(original_index)
                completion_path.write_bytes(original_completion)

            with self.subTest("dirty_plugin"):
                catalog = plugin / "standards-catalog.json"
                original_catalog = catalog.read_bytes()
                catalog.write_bytes(original_catalog + b"\n")
                with self.assertRaisesRegex(verifier.EvidenceError, "Plugin tree is dirty"):
                    verifier.verify(run_dir)
                catalog.write_bytes(original_catalog)

            with self.subTest("untracked_plugin_file"):
                untracked = plugin / "untracked-verifier-negative.txt"
                untracked.write_text("must fail closed\n", encoding="utf-8")
                try:
                    with self.assertRaisesRegex(verifier.EvidenceError, "Plugin tree is dirty"):
                        verifier.verify(run_dir)
                finally:
                    untracked.unlink(missing_ok=True)

            def rewrite_artifacts(changes):
                # Rewrite artifacts and re-seal the index, so only the semantic
                # stdin/argv checks can reject the run.
                originals = {name: (run_dir / name).read_bytes() for name in changes}
                for name, data in changes.items():
                    (run_dir / name).write_bytes(data)

                def reseal(index):
                    for artifact in index["payload"]["artifacts"]:
                        if artifact["path"] in changes:
                            artifact["byte_length"] = len(changes[artifact["path"]])
                            artifact["sha256"] = launcher.sha256_bytes(changes[artifact["path"]])
                    if "launcher-manifest.json" in changes:
                        index["payload"]["cross_references"]["prompt_sha256"] = launcher.strict_json_loads(
                            changes["launcher-manifest.json"])["prompt_sha256"]

                self._rewrite_index(run_dir, launcher, reseal)
                return originals

            def restore(originals):
                for name, data in originals.items():
                    (run_dir / name).write_bytes(data)
                index_path.write_bytes(original_index)
                completion_path.write_bytes(original_completion)

            manifest = launcher.strict_json_loads((run_dir / "launcher-manifest.json").read_bytes())
            manifest_binding = launcher._manifest_binding_digest(manifest)

            with self.subTest("stdin_digest_tampered"):
                tampered = dict(manifest, prompt_sha256="sha256:" + "f" * 64)
                originals = rewrite_artifacts({"launcher-manifest.json": launcher.canonical_json_bytes(tampered)})
                try:
                    with self.assertRaisesRegex(verifier.EvidenceError, "stdin digest mismatch"):
                        verifier.verify(run_dir)
                finally:
                    restore(originals)

            with self.subTest("extra_positional_argument"):
                argv = [*manifest["claude_argv"], "smuggled prompt"]
                tampered = dict(manifest, claude_argv=argv)
                originals = rewrite_artifacts({
                    "launcher-manifest.json": launcher.canonical_json_bytes(tampered),
                    "claude-argv.json": launcher.canonical_json_bytes(argv),
                })
                try:
                    with self.assertRaises(verifier.EvidenceError):
                        verifier.verify(run_dir)
                    with mock.patch.object(verifier.launcher, "_manifest_binding_digest", return_value=manifest_binding):
                        with self.assertRaisesRegex(verifier.EvidenceError, "fixed trusted argument list"):
                            verifier.verify(run_dir)
                finally:
                    restore(originals)

            with self.subTest("cross_revision_verifier"):
                self.assertEqual("PASS", verifier.verify(run_dir)["status"])
            marker = plugin / "cross-revision-marker.txt"
            marker.write_text("new candidate\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repository), "add", marker.relative_to(repository).as_posix()], check=True)
            subprocess.run(["git", "-C", str(repository), "commit", "-m", "new candidate"], check=True, capture_output=True)
            with self.assertRaisesRegex(verifier.EvidenceError, "HEAD does not match candidate"):
                verifier.verify(run_dir)


if __name__ == "__main__":
    unittest.main()
