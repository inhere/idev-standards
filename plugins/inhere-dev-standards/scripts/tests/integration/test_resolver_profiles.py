from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ._support import (
    FIXTURES,
    PLUGIN_ROOT,
    error_code,
    isolated_copy,
    isolated_repository_with_plugin,
    run_resolver,
)


RULE_ID = re.compile(r"^#{1,6}\s+((?:SR|GR|JR|FR|PR)\d+(?:\.\d+)?)\b", re.MULTILINE)


def docker_integration_image() -> str:
    if os.environ.get("INHERE_RUN_DOCKER_INTEGRATION") != "1":
        raise unittest.SkipTest(
            "Docker parity integration is disabled; set INHERE_RUN_DOCKER_INTEGRATION=1 to enable it"
        )

    image = os.environ.get("INHERE_DOCKER_TEST_IMAGE", "").strip()
    if not image:
        raise unittest.SkipTest(
            "Docker parity integration requires INHERE_DOCKER_TEST_IMAGE"
        )

    docker = shutil.which("docker")
    if not docker:
        raise unittest.SkipTest("Docker CLI is unavailable")

    availability = subprocess.run(
        [docker, "info", "--format", "{{.ServerVersion}}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if availability.returncode != 0:
        raise unittest.SkipTest("Docker daemon is unavailable")

    local_image = subprocess.run(
        [docker, "image", "inspect", image],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if local_image.returncode != 0:
        raise unittest.SkipTest(
            f"Configured Docker test image is not available locally: {image}"
        )
    return image


def docker_resolver_command(
    image: str,
    standards_source: Path,
    standards_target: str,
    standards_root: str,
    *,
    fake_revision: bool = False,
    response: str = "full",
    expected_fingerprint: str | None = None,
    expected_scope_digest: str | None = None,
) -> list[str]:
    command = [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--mount",
        f"type=bind,source={standards_source},target={standards_target},readonly",
        "--mount",
        f"type=bind,source={FIXTURES / 'docker-workspace'},target=/workspace,readonly",
        "-e",
        f"INHERE_DEV_STANDARDS_ROOT={standards_root}",
    ]
    if fake_revision:
        command += ["-e", f"INHERE_DEV_STANDARDS_REVISION={'0' * 40}"]
    command += [
        "--entrypoint",
        "python3",
        image,
        f"{standards_root}/skills/inhere-load-standards/scripts/standards.py",
        "resolve",
        "--workspace",
        "/workspace",
        "--standards-root",
        standards_root,
        "--task",
        "implement",
        "--agent",
        "claude",
        "--consumer-mode",
        "--format",
        "json",
        "--response",
        response,
    ]
    if expected_fingerprint is not None:
        command += ["--expected-fingerprint", expected_fingerprint]
    if expected_scope_digest is not None:
        command += ["--expected-scope-digest", expected_scope_digest]
    return command


class ResolverProfileIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._clean_context = isolated_copy(PLUGIN_ROOT, "clean-plugin", clean_git=True)
        cls.clean_plugin = cls._clean_context.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._clean_context.__exit__(None, None, None)

    def resolve(
        self, fixture: str, task: str, agent: str = "codex", response: str = "full"
    ) -> dict[str, object]:
        code, payload = run_resolver(
            "resolve",
            workspace=FIXTURES / fixture,
            standards_root=self.clean_plugin,
            task=task,
            agent=agent,
            extra=("--response", response),
        )
        self.assertEqual(0, code, payload)
        return payload

    def test_go_tools_profile_on_windows_fixture(self) -> None:
        payload = self.resolve("go-tools", "implement")
        self.assertEqual(["go-tools"], payload["profiles"])
        modules = payload["modules"]
        self.assertEqual(
            [
                "router-gates", "development", "ai-collaboration", "ai-interaction",
                "ai-interaction-detail", "development-commit", "development-build", "security", "go",
            ],
            modules,
        )
        required = "\n".join(payload["required_rule_files"])
        self.assertIn("rules-router-gates.md", required)
        self.assertIn("rules-development.md", required)
        self.assertIn("rules-go.md", required)

    def test_ai_workspace_explain_delivers_convergence_and_gate_prompt_rules(self) -> None:
        with isolated_copy(FIXTURES / "go-tools", "ai-workspace-explain") as workspace:
            manifest = {
                "$schema": "inhere-dev-standards://workspace-manifest/v1",
                "profiles": ["ai-workspace"],
                "local_context": ["workspace.md"],
                "exceptions": [],
            }
            (workspace / "standards.json").write_text(
                json.dumps(manifest), encoding="utf-8"
            )
            code, payload = run_resolver(
                "resolve", workspace=workspace, standards_root=self.clean_plugin,
                task="explain", agent="codex",
            )

        self.assertEqual(0, code, payload)
        # explain stays small: no security checklist outside bugfix/implement/review.
        self.assertEqual(
            {"router-gates", "ai-interaction"}, set(payload["modules"])
        )
        self.assertIn(
            "references/rules-ai-interaction.md",
            payload["required_rule_files"],
        )
        rule_ids = {item["rule_id"] for item in payload["effective_rules"]}
        self.assertTrue({"SR1410", "SR1411"}.issubset(rule_ids))

    def test_diagnose_and_bugfix_profile_routing_is_incremental(self) -> None:
        diagnose = self.resolve("go-tools", "diagnosis")
        bugfix = self.resolve("go-tools", "bug_fix")
        self.assertEqual(["diagnose"], diagnose["task_classes"])
        self.assertEqual({"router-gates", "go"}, set(diagnose["modules"]))
        self.assertEqual([], diagnose["required_skill_files"])
        self.assertEqual(["bugfix"], bugfix["task_classes"])
        self.assertEqual(
            {
                "router-gates", "development", "development-commit", "ai-interaction",
                "ai-interaction-detail", "security", "go",
            },
            set(bugfix["modules"]),
        )
        self.assertEqual([], bugfix["required_skill_files"])

    def test_ai_workspace_profile_selects_no_language_module(self) -> None:
        payload = self.resolve("plc-hmi", "plan,implement,test,review,hardware")
        self.assertEqual(["ai-workspace"], payload["profiles"])
        modules = set(payload["modules"])
        self.assertEqual(
            {
                "router-gates", "documentation", "development", "development-build",
                "development-commit", "ai-collaboration", "ai-collaboration-detail",
                "ai-interaction", "ai-interaction-detail", "security",
            },
            modules,
        )
        excluded = {"go"}
        self.assertTrue(modules.isdisjoint(excluded))
        required_modules = self._required_file_modules(payload)
        effective_modules = {item["source_module"] for item in payload["effective_rules"]}
        self.assertTrue(required_modules.isdisjoint(excluded))
        self.assertTrue(effective_modules.isdisjoint(excluded))
        self.assertEqual(modules, required_modules)
        self.assertTrue(effective_modules.issubset(modules))
        self.assertIn("workspace.md", "\n".join(payload["local_context_files"]))

    def test_every_profile_keeps_modules_files_and_effective_rules_aligned(self) -> None:
        profiles = ("ai-workspace", "go-tools")
        with isolated_copy(FIXTURES / "go-tools", "all-profile-alignment") as workspace:
            for profile in profiles:
                with self.subTest(profile=profile):
                    manifest = {
                        "$schema": "inhere-dev-standards://workspace-manifest/v1",
                        "profiles": [profile],
                        "local_context": ["workspace.md"],
                        "exceptions": [],
                    }
                    (workspace / "standards.json").write_text(
                        json.dumps(manifest), encoding="utf-8"
                    )
                    code, payload = run_resolver(
                        "resolve", workspace=workspace, standards_root=self.clean_plugin,
                        task="plan,implement,test,review,hardware", agent="codex",
                    )
                    self.assertEqual(0, code, payload)
                    modules = set(payload["modules"])
                    self.assertEqual(modules, self._required_file_modules(payload))
                    self.assertTrue(
                        {item["source_module"] for item in payload["effective_rules"]}.issubset(modules)
                    )

    def test_runbook_alias_preserves_plan_profile_and_domain_resources(self) -> None:
        cases = (
            ("ai-workspace", "runbook", "plan"),
            ("go-tools", "runbook", "plan"),
        )
        with isolated_copy(FIXTURES / "go-tools", "runbook-profile-parity") as workspace:
            for profile, alias_tasks, canonical_tasks in cases:
                with self.subTest(profile=profile, tasks=alias_tasks):
                    (workspace / "standards.json").write_text(
                        json.dumps({
                            "$schema": "inhere-dev-standards://workspace-manifest/v1",
                            "profiles": [profile],
                            "local_context": ["workspace.md"],
                            "exceptions": [],
                        }),
                        encoding="utf-8",
                    )
                    alias_code, alias_full = run_resolver(
                        "resolve", workspace=workspace, standards_root=self.clean_plugin,
                        task=alias_tasks, agent="universal",
                    )
                    canonical_code, canonical_full = run_resolver(
                        "resolve", workspace=workspace, standards_root=self.clean_plugin,
                        task=canonical_tasks, agent="universal",
                    )
                    agent_code, alias_agent = run_resolver(
                        "resolve", workspace=workspace, standards_root=self.clean_plugin,
                        task=alias_tasks, agent="universal", extra=("--response", "agent"),
                    )
                    self.assertEqual(0, alias_code, alias_full)
                    self.assertEqual(0, canonical_code, canonical_full)
                    self.assertEqual(0, agent_code, alias_agent)
                    for field in (
                        "task_classes", "modules", "required_rule_files",
                        "effective_rules", "template_versions",
                    ):
                        self.assertEqual(canonical_full[field], alias_full[field], field)
                    self.assertNotEqual(
                        canonical_full["required_skill_files"],
                        alias_full["required_skill_files"],
                    )
                    self.assertNotEqual(
                        canonical_full["session_fingerprint"],
                        alias_full["session_fingerprint"],
                    )
                    self.assertTrue(any(
                        path.endswith("references/runbook-contract.md")
                        for path in alias_full["required_skill_files"]
                    ))
                    self.assertTrue(any(
                        path.endswith("references/plan-contract.md")
                        for path in canonical_full["required_skill_files"]
                    ))
                    grouped = {
                        kind: [item["path"] for item in alias_agent["required_resources"] if item["kind"] == kind]
                        for kind in ("rule", "local_context", "skill")
                    }
                    self.assertEqual(alias_full["required_rule_files"], grouped["rule"])
                    self.assertEqual(alias_full["local_context_files"], grouped["local_context"])
                    self.assertEqual(alias_full["required_skill_files"], grouped["skill"])
                    self.assertTrue(
                        any(
                            path.endswith("skills/inhere-doc-workflow/SKILL.md")
                            for path in alias_full["required_skill_files"]
                        )
                    )

    def test_codex_and_claude_outputs_are_semantically_equivalent(self) -> None:
        codex = self.resolve("ai-agent", "design", "codex")
        claude = self.resolve("ai-agent", "design", "claude")
        for field in (
            "standards_version",
            "standards_revision",
            "profiles",
            "modules",
            "required_rule_files",
            "required_skill_files",
            "effective_rules",
            "template_versions",
            "session_fingerprint",
        ):
            self.assertEqual(codex[field], claude[field], field)
        self.assertEqual(self._rule_ids(codex), self._rule_ids(claude))

    def test_universal_and_claude_semantic_delivery_have_resource_and_session_identity_parity(self) -> None:
        with isolated_copy(FIXTURES / "ai-agent", "semantic-adapter-parity") as workspace:
            manifests: dict[str, dict[str, object]] = {}
            receipts: dict[str, dict[str, object]] = {}
            for agent in ("universal", "claude"):
                completed = subprocess.run(
                    [
                        sys.executable,
                        str(self.clean_plugin / "skills/inhere-load-standards/scripts/standards.py"),
                        "load", "--workspace", str(workspace), "--standards-root", str(self.clean_plugin),
                        "--task", "design", "--agent", agent, "--delivery", "semantic",
                        "--thinking-mode", "rigorous",
                    ],
                    cwd=workspace,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                    env={
                        key: value for key, value in os.environ.items()
                        if key not in {"IDEV_STD_RELEASES_ROOT", "INHERE_DEV_STANDARDS_ROOT"}
                    },
                )
                self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
                receipt = json.loads(completed.stdout)
                receipts[agent] = receipt
                payload_path = workspace / str(receipt["payload_path"])
                payload_raw = payload_path.read_bytes()
                self.assertEqual(
                    receipt["payload_sha256"],
                    "sha256:" + hashlib.sha256(payload_raw).hexdigest(),
                )
                self.assertEqual(receipt["payload_bytes"], len(payload_raw))
                manifests[agent] = json.loads(
                    (payload_path.parent / "manifest.json").read_text(encoding="utf-8")
                )

            self.assertEqual("FULL", receipts["universal"]["status"])
            self.assertEqual("FULL", receipts["claude"]["status"])
            self.assertEqual(
                receipts["universal"]["session_fingerprint"],
                receipts["claude"]["session_fingerprint"],
            )
            self.assertEqual(
                receipts["universal"]["payload_sha256"],
                receipts["claude"]["payload_sha256"],
            )
            self.assertEqual(
                manifests["universal"]["active_resources"],
                manifests["claude"]["active_resources"],
            )
            self.assertNotEqual(
                receipts["universal"]["resource_reuse_domain_digest"],
                receipts["claude"]["resource_reuse_domain_digest"],
            )
            self.assertNotEqual(
                receipts["universal"]["delivery_id"],
                receipts["claude"]["delivery_id"],
            )

    def test_agent_projection_is_complete_sparse_and_profile_filtered(self) -> None:
        full = self.resolve("go-tools", "implement,test", "codex")
        agent = self.resolve("go-tools", "implement,test", "codex", "agent")
        self.assertEqual(full["session_fingerprint"], agent["session_fingerprint"])
        resources = agent["required_resources"]
        self.assertEqual(
            full["required_rule_files"],
            [item["path"] for item in resources if item["kind"] == "rule"],
        )
        self.assertEqual(
            full["local_context_files"],
            [item["path"] for item in resources if item["kind"] == "local_context"],
        )
        self.assertEqual(
            full["required_skill_files"],
            [item["path"] for item in resources if item["kind"] == "skill"],
        )
        self.assertEqual([], agent["effective_rule_overlays"])
        active = {item["rule_id"] for item in full["effective_rules"]}
        self.assertTrue(set(agent["reminder_rule_ids"]).issubset(active))

    def _rule_ids(self, payload: dict[str, object]) -> set[str]:
        result: set[str] = set()
        for value in payload["required_rule_files"]:
            path = Path(value)
            if not path.is_absolute():
                path = self.clean_plugin / path
            result.update(RULE_ID.findall(path.read_text(encoding="utf-8")))
        return result

    def _required_file_modules(self, payload: dict[str, object]) -> set[str]:
        catalog = json.loads(
            (self.clean_plugin / "standards-catalog.json").read_text(encoding="utf-8")
        )
        by_path = {metadata["path"]: module for module, metadata in catalog["modules"].items()}
        return {by_path[value] for value in payload["required_rule_files"]}

    def test_docker_path_contract_and_local_equivalent_resolution(self) -> None:
        compose = (PLUGIN_ROOT / "templates" / "docker-compose.readonly.mount.yml").read_text(encoding="utf-8")
        self.assertIn("target: /opt/idev-std-releases", compose)
        self.assertIn("${IDEV_STD_RELEASES_ROOT:", compose)
        self.assertIn("IDEV_STD_RELEASES_ROOT: /opt/idev-std-releases", compose)
        self.assertNotIn("INHERE_DEV_STANDARDS_ROOT:", compose)
        self.assertIn("${IDEV_WORKSPACE_ROOT:", compose)
        self.assertNotIn("INHERE_DEV_STANDARDS_REPOSITORY_ROOT", compose)
        self.assertNotIn("INHERE_WORKSPACE_ROOT", compose)
        self.assertIn("pure-SemVer child repositories", compose)
        self.assertIn("self-contained .git", compose)
        self.assertIn("never point the collection at a source checkout", compose)
        self.assertIn("read_only: true", compose)
        self.assertIn("target: /workspace", compose)
        payload = self.resolve("docker-workspace", "implement", "claude")
        self.assertEqual(["go-tools"], payload["profiles"])
        self.assertTrue(str(payload["session_fingerprint"]).startswith("s2:"))

    def test_docker_image_fixture_copies_only_the_canonical_fixed_adapter(self) -> None:
        dockerfile = (
            PLUGIN_ROOT / "scripts" / "tests" / "fixtures"
            / "runtime-locator-image" / "Dockerfile"
        ).read_text(encoding="utf-8")
        self.assertIn("ARG PYTHON_IMAGE=python:3.14", dockerfile)
        normalized = " ".join(dockerfile.replace("\\\n", "").split())
        self.assertIn(
            "COPY skills/inhere-load-standards/scripts/runtime_locator.py "
            "/opt/idev-std-bootstrap/runtime_locator.py",
            normalized,
        )
        self.assertIn(
            'ENTRYPOINT ["python3", "/opt/idev-std-bootstrap/runtime_locator.py"]',
            dockerfile,
        )
        self.assertNotIn("standards.py", dockerfile)
        self.assertNotIn("trusted_launcher.py", dockerfile)

    @unittest.skipUnless(
        os.environ.get("INHERE_RUN_RUNTIME_LOCATOR_IMAGE") == "1",
        "fixed Adapter image integration is opt-in",
    )
    def test_docker_fixed_adapter_selects_and_execs_pinned_runtime(self) -> None:
        docker = shutil.which("docker")
        if not docker:
            self.skipTest("Docker CLI is unavailable")
        availability = subprocess.run(
            [docker, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        if availability.returncode != 0:
            self.skipTest("Docker daemon is unavailable")

        repository_root = PLUGIN_ROOT.parents[1]
        plugin_version = json.loads(
            (PLUGIN_ROOT / "standards-catalog.json").read_text(encoding="utf-8")
        )["plugin_version"]
        fixture_parent = repository_root / "tmp" / "idev-std" / "runtime-locator-image"
        fixture_parent.mkdir(parents=True, exist_ok=True)
        image_id: str | None = None
        with tempfile.TemporaryDirectory(prefix="fixture-", dir=fixture_parent) as directory:
            root = Path(directory)
            releases = root / "releases"
            runtime = releases / plugin_version
            subprocess.run(
                ["git", "clone", "--quiet", "--no-local", str(repository_root), str(runtime)],
                check=True,
            )
            subprocess.run(["git", "checkout", "--quiet", "--detach", "HEAD"], cwd=runtime, check=True)
            revision = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=runtime, check=True,
                capture_output=True, text=True, encoding="utf-8",
            ).stdout.strip()
            workspace = root / "workspace"
            workspace.mkdir()
            (workspace / "standards.json").write_text(json.dumps({
                "$schema": "inhere-dev-standards://workspace-manifest/v1",
                "profiles": ["go-tools"],
                "local_context": ["workspace.md"],
                "exceptions": [],
                "standards_release": plugin_version,
                "standards_revision": revision,
            }), encoding="utf-8")

            dockerfile = (
                PLUGIN_ROOT / "scripts" / "tests" / "fixtures"
                / "runtime-locator-image" / "Dockerfile"
            )
            built = subprocess.run(
                [docker, "build", "--quiet", "--file", str(dockerfile), str(PLUGIN_ROOT)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
                timeout=300,
            )
            self.assertEqual(0, built.returncode, built.stdout + built.stderr)
            image_id = built.stdout.strip().splitlines()[-1]
            self.assertRegex(image_id, r"^sha256:[0-9a-f]{64}$")

            def remove_fixture_image() -> None:
                removed = subprocess.run(
                    [docker, "image", "rm", image_id],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
                )
                if removed.returncode != 0 and "No such image" not in removed.stderr:
                    raise AssertionError(removed.stdout + removed.stderr)

            self.addCleanup(remove_fixture_image)

            base = [
                docker, "run", "--rm", "--pull=never",
                "--mount", f"type=bind,source={releases},target=/opt/idev-std-releases,readonly",
                "--mount", f"type=bind,source={workspace},target=/workspace,readonly",
                "-e", "IDEV_STD_RELEASES_ROOT=/opt/idev-std-releases",
                image_id,
            ]
            selected = subprocess.run(
                [*base, "select", "--workspace", "/workspace", "--entry", "universal"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
                timeout=60,
            )
            self.assertEqual(0, selected.returncode, selected.stdout + selected.stderr)
            payload = json.loads(selected.stdout)
            self.assertEqual(plugin_version, payload["standards_release"])
            self.assertEqual(revision, payload["standards_revision_pin"])
            self.assertEqual(
                f"/opt/idev-std-releases/{plugin_version}/plugins/inhere-dev-standards",
                payload["plugin_root"],
            )
            self.assertNotIn(str(root), selected.stdout)

            target_failure = subprocess.run(
                [*base, "exec-trusted", "--workspace", "/workspace", "--"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
                timeout=60,
            )
            self.assertEqual(2, target_failure.returncode)
            self.assertIn("--evidence-root", target_failure.stderr)

    def test_docker_parity_is_opt_in_and_does_not_probe_docker_by_default(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
            subprocess, "run"
        ) as run:
            with self.assertRaisesRegex(unittest.SkipTest, "disabled"):
                docker_integration_image()
        run.assert_not_called()

    def test_docker_parity_requires_an_explicit_image(self) -> None:
        with mock.patch.dict(
            os.environ, {"INHERE_RUN_DOCKER_INTEGRATION": "1"}, clear=True
        ), mock.patch.object(subprocess, "run") as run:
            with self.assertRaisesRegex(unittest.SkipTest, "INHERE_DOCKER_TEST_IMAGE"):
                docker_integration_image()
        run.assert_not_called()

    def test_docker_parity_skips_when_the_image_is_not_local(self) -> None:
        completed = subprocess.CompletedProcess([], 0)
        missing = subprocess.CompletedProcess([], 1)
        with mock.patch.dict(
            os.environ,
            {
                "INHERE_RUN_DOCKER_INTEGRATION": "1",
                "INHERE_DOCKER_TEST_IMAGE": "local/example:test",
            },
            clear=True,
        ), mock.patch.object(shutil, "which", return_value="docker"), mock.patch.object(
            subprocess, "run", side_effect=[completed, missing]
        ) as run:
            with self.assertRaisesRegex(unittest.SkipTest, "not available locally"):
                docker_integration_image()
        self.assertEqual(2, run.call_count)
        self.assertEqual(
            ["docker", "image", "inspect", "local/example:test"],
            run.call_args_list[1].args[0],
        )

    def test_docker_resolver_command_never_pulls_the_configured_image(self) -> None:
        image = "local/example:test"
        standards_root = "/opt/inhere-dev-standards"
        command = docker_resolver_command(
            image,
            Path("C:/local/standards"),
            standards_root,
            standards_root,
        )
        self.assertEqual(["docker", "run", "--rm", "--pull=never"], command[:4])
        self.assertNotIn("pull", command)
        self.assertLess(command.index("--pull=never"), command.index(image))
        self.assertLess(
            command.index(image),
            command.index(
                f"{standards_root}/skills/inhere-load-standards/scripts/standards.py"
            ),
        )

    def test_posix_docker_real_paths_preserve_case_and_split_scope_domain(self) -> None:
        image = docker_integration_image()
        script = r'''import importlib.util, json, pathlib, sys, tempfile
resolver_path = pathlib.Path("/opt/idev-plugin/skills/inhere-load-standards/scripts/standards.py")
spec = importlib.util.spec_from_file_location("idev_std_posix_real_path", resolver_path)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
root = pathlib.Path(tempfile.mkdtemp(prefix="idev-scope-"))
upper = root / "Case"
lower = root / "case"
upper.mkdir()
lower.mkdir()
upper_path = module._canonical_existing_session_path(upper)
lower_path = module._canonical_existing_session_path(lower)
base = {"standards_root": "/opt/idev-plugin", "agent_adapter": "universal", "consumer_mode": False}
upper_domain = module._digest_payload({**base, "workspace_root": upper_path})
lower_domain = module._digest_payload({**base, "workspace_root": lower_path})
upper_scope = module._digest_payload({**base, "workspace_root": upper_path, "task_classes": ["explain"], "mutating": False})
lower_scope = module._digest_payload({**base, "workspace_root": lower_path, "task_classes": ["explain"], "mutating": False})
print(json.dumps({"upper": upper_path, "lower": lower_path, "upper_domain": upper_domain, "lower_domain": lower_domain, "upper_scope": upper_scope, "lower_scope": lower_scope}, sort_keys=True))'''
        completed = subprocess.run(
            [
                "docker", "run", "--rm", "--pull=never",
                "-v", f"{PLUGIN_ROOT}:/opt/idev-plugin:ro",
                image, "python3", "-c", script,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=60,
        )
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertTrue(payload["upper"].endswith("/Case"), payload)
        self.assertTrue(payload["lower"].endswith("/case"), payload)
        self.assertNotEqual(payload["upper_scope"], payload["lower_scope"])
        self.assertNotEqual(payload["upper_domain"], payload["lower_domain"])

    def test_real_host_and_readonly_docker_fingerprints_match_and_revision_gates_mutation(self) -> None:
        image = docker_integration_image()
        with isolated_repository_with_plugin(
            PLUGIN_ROOT, "docker-trusted-repository", detached=True
        ) as (repository, trusted_plugin):
            runtime_resolver = (
                trusted_plugin / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
            )

            def host_resolve(
                response: str = "full",
                *,
                expected_fingerprint: str | None = None,
                expected_scope_digest: str | None = None,
            ) -> tuple[int, dict[str, object]]:
                command = [
                    sys.executable,
                    str(runtime_resolver),
                    "resolve",
                    "--workspace",
                    str(FIXTURES / "docker-workspace"),
                    "--standards-root",
                    str(trusted_plugin),
                    "--task",
                    "implement",
                    "--agent",
                    "claude",
                    "--consumer-mode",
                    "--response",
                    response,
                ]
                if expected_fingerprint is not None:
                    command += ["--expected-fingerprint", expected_fingerprint]
                if expected_scope_digest is not None:
                    command += ["--expected-scope-digest", expected_scope_digest]
                completed = subprocess.run(
                    command, capture_output=True, text=True, encoding="utf-8", check=False, timeout=60
                )
                output = completed.stdout.strip() or completed.stderr.strip()
                return completed.returncode, json.loads(output)

            code, host = host_resolve()
            self.assertEqual(0, code, host)
            self.assertEqual("runtime-release", host["standards_root_role"])
            self.assertTrue(host["consumer_mode"])

            def docker_resolve(
                standards_source: Path,
                standards_target: str,
                standards_root: str,
                *,
                fake_revision: bool = False,
                response: str = "full",
                expected_fingerprint: str | None = None,
                expected_scope_digest: str | None = None,
            ) -> tuple[int, dict[str, object]]:
                command = docker_resolver_command(
                    image,
                    standards_source,
                    standards_target,
                    standards_root,
                    fake_revision=fake_revision,
                    response=response,
                    expected_fingerprint=expected_fingerprint,
                    expected_scope_digest=expected_scope_digest,
                )
                completed = subprocess.run(
                    command, capture_output=True, text=True, encoding="utf-8", check=False, timeout=60,
                )
                output = completed.stdout.strip() or completed.stderr.strip()
                try:
                    payload = json.loads(output)
                except json.JSONDecodeError as exc:
                    raise AssertionError(
                        f"Docker Resolver did not emit JSON: stdout={completed.stdout!r} stderr={completed.stderr!r}"
                    ) from exc
                return completed.returncode, payload

            trusted_root = "/opt/inhere-dev-standards-repository/plugins/inhere-dev-standards"
            code, container = docker_resolve(
                repository, "/opt/inhere-dev-standards-repository", trusted_root,
                fake_revision=True,
            )
            self.assertEqual(0, code, container)
            self.assertEqual(host["standards_revision"], container["standards_revision"])
            self.assertEqual(host["session_fingerprint"], container["session_fingerprint"])

            code, host_agent = host_resolve("agent")
            self.assertEqual(0, code, host_agent)
            code, container_agent = docker_resolve(
                repository,
                "/opt/inhere-dev-standards-repository",
                trusted_root,
                fake_revision=True,
                response="agent",
            )
            self.assertEqual(0, code, container_agent)
            self.assertEqual(host_agent["session_fingerprint"], container_agent["session_fingerprint"])
            self.assertEqual(host_agent["reminder_rule_ids"], container_agent["reminder_rule_ids"])
            self.assertNotEqual(
                host_agent["resolution_scope_digest"], container_agent["resolution_scope_digest"]
            )
            self.assertNotEqual(
                host_agent["resource_reuse_domain_digest"],
                container_agent["resource_reuse_domain_digest"],
            )

            code, host_receipt = host_resolve(
                "verify",
                expected_fingerprint=str(host_agent["session_fingerprint"]),
                expected_scope_digest=str(host_agent["resolution_scope_digest"]),
            )
            self.assertEqual(0, code, host_receipt)
            self.assertTrue(host_receipt["inputs_unchanged"])
            code, container_receipt = docker_resolve(
                repository,
                "/opt/inhere-dev-standards-repository",
                trusted_root,
                fake_revision=True,
                response="verify",
                expected_fingerprint=str(container_agent["session_fingerprint"]),
                expected_scope_digest=str(container_agent["resolution_scope_digest"]),
            )
            self.assertEqual(0, code, container_receipt)
            self.assertTrue(container_receipt["inputs_unchanged"])

            with isolated_copy(trusted_plugin, "docker-untrusted-plugin", without_git=True) as untrusted_plugin:
                untrusted_root = "/opt/inhere-dev-standards"
                code, unavailable = docker_resolve(
                    untrusted_plugin, untrusted_root, untrusted_root, fake_revision=True
                )
                self.assertNotEqual(0, code, unavailable)
                self.assertEqual("REVISION_UNAVAILABLE", error_code(unavailable), unavailable)

            tampered = trusted_plugin / "references" / "rules-router-gates.md"
            tampered.write_text(tampered.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            code, dirty = docker_resolve(
                repository, "/opt/inhere-dev-standards-repository", trusted_root
            )
            self.assertNotEqual(0, code, dirty)
            self.assertEqual("STANDARDS_DIRTY", error_code(dirty), dirty)


if __name__ == "__main__":
    unittest.main()
