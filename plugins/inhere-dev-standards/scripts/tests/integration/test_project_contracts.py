from __future__ import annotations

import errno
import hashlib
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    from ._support import (
        FIXTURES,
        PLUGIN_ROOT,
        VALIDATOR,
        isolated_copy,
        isolated_repository_with_plugin,
    )
except ImportError:
    from _support import (  # type: ignore[no-redef]
        FIXTURES,
        PLUGIN_ROOT,
        VALIDATOR,
        isolated_copy,
        isolated_repository_with_plugin,
    )


SPEC = importlib.util.spec_from_file_location("inhere_validate_project", VALIDATOR)
assert SPEC and SPEC.loader
validator = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = validator
SPEC.loader.exec_module(validator)
REPOSITORY_ROOT = PLUGIN_ROOT.parents[1]
STARTUP_FIXTURE = (
    PLUGIN_ROOT / "scripts" / "tests" / "fixtures" / "startup-session-cases.json"
)


class SemanticDeliveryV2DockerIntegrationTests(unittest.TestCase):
    """Exercise the same source checkout on Host and readonly Docker mounts."""

    def roots(self) -> tuple[Path, Path, Path | None, bool]:
        source = Path(
            os.environ.get("IDEV_STD_DOCKER_SOURCE_ROOT", str(REPOSITORY_ROOT))
        ).resolve(strict=True)
        workspace = Path(
            os.environ.get(
                "IDEV_STD_DOCKER_WORKSPACE_ROOT",
                str(REPOSITORY_ROOT / "tmp" / "idev-std" / "docker-workspace-host"),
            )
        ).resolve(strict=False)
        runtime_value = os.environ.get("IDEV_STD_DOCKER_RUNTIME_ROOT")
        runtime = Path(runtime_value).resolve(strict=True) if runtime_value else None
        readonly = os.environ.get("IDEV_STD_EXPECT_READONLY_MOUNTS") == "1"
        return source, workspace, runtime, readonly

    def assert_readonly(self, root: Path) -> None:
        probe = root / f".idev-std-readonly-probe-{os.getpid()}"
        try:
            descriptor = os.open(probe, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except OSError as exc:
            self.assertIn(exc.errno, {errno.EACCES, errno.EPERM, errno.EROFS}, exc)
            return
        os.close(descriptor)
        probe.unlink(missing_ok=True)
        self.fail(f"readonly mount accepted a write probe: {root}")

    def test_readonly_mounts_and_writable_workspace_tmp(self) -> None:
        source, workspace, runtime, readonly = self.roots()
        self.assertTrue((source / "plugins" / "inhere-dev-standards").is_dir())
        if readonly:
            self.assertEqual("Linux", platform.system())
            self.assertEqual("1", os.environ.get("PYTHONDONTWRITEBYTECODE"))
            self.assertIsNotNone(runtime)
            self.assert_readonly(source)
            self.assert_readonly(runtime)  # type: ignore[arg-type]

        writable = workspace / "tmp" / "idev-std"
        writable.mkdir(parents=True, exist_ok=True)
        probe = writable / f"docker-acceptance-write-probe-{os.getpid()}"
        descriptor = os.open(probe, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(descriptor, b"writable\n")
        finally:
            os.close(descriptor)
            probe.unlink(missing_ok=True)

    def test_semantic_loader_single_payload_vector(self) -> None:
        source, workspace, _, _ = self.roots()
        plugin = source / "plugins" / "inhere-dev-standards"
        loader = plugin / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
        catalog = json.loads((plugin / "standards-catalog.json").read_text(encoding="utf-8"))
        revision = subprocess.run(
            ["git", "-C", str(source), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        ).stdout.strip()

        scratch = workspace / "tmp" / "idev-std"
        scratch.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="semantic-docker-", dir=scratch) as directory:
            smoke = Path(directory)
            (smoke / "workspace.md").write_bytes(b"# Docker acceptance\n")
            manifest = {
                "$schema": "inhere-dev-standards://workspace-manifest/v1",
                "standards_release": catalog["plugin_version"],
                "standards_revision": revision,
                "profiles": ["ai-workspace"],
                "exceptions": [],
                "local_context": ["workspace.md"],
            }
            (smoke / "standards.json").write_bytes(
                json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                .encode("utf-8")
                + b"\n"
            )
            completed = subprocess.run(
                [
                    sys.executable,
                    str(loader),
                    "load",
                    "--workspace",
                    str(smoke),
                    "--task",
                    "explain",
                    "--agent",
                    "universal",
                    "--delivery",
                    "semantic",
                    "--thinking-mode",
                    "rigorous",
                    "--standards-root",
                    str(plugin),
                ],
                cwd=smoke,
                capture_output=True,
                check=False,
            )
            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            receipt = json.loads(completed.stdout)
            self.assertEqual("FULL", receipt["status"])
            payload_path = smoke / str(receipt["payload_path"])
            payload_raw = payload_path.read_bytes()
            self.assertEqual(
                receipt["payload_sha256"],
                "sha256:" + hashlib.sha256(payload_raw).hexdigest(),
            )
            self.assertEqual(receipt["payload_bytes"], len(payload_raw))
            self.assertIn(b"# Router", payload_raw)
            vector = {
                key: receipt[key]
                for key in (
                    "delivery_id",
                    "payload_sha256",
                    "payload_bytes",
                    "resource_count",
                )
            }
            print(
                "SEMANTIC_ACCEPTANCE_VECTOR="
                + json.dumps(vector, sort_keys=True, separators=(",", ":"))
            )


class ProjectContractIntegrationTests(unittest.TestCase):
    def test_repository_json_fences_links_templates_routes_and_secrets(self) -> None:
        findings = validator.validate_project(PLUGIN_ROOT)
        self.assertEqual([], [item.as_dict() for item in findings])

    def test_plugin_only_validator_recognizes_frozen_v1_registry_as_legacy_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = Path(directory)
            plugin = repository / "plugins" / "inhere-dev-standards"
            shutil.copytree(PLUGIN_ROOT, plugin)

            findings = validator.validate_legacy_version_surface_evidence(plugin)
            self.assertEqual([], [item.as_dict() for item in findings])

            registry_path = (
                plugin
                / "skills"
                / "inhere-doc-workflow"
                / "references"
                / "version-surfaces.json"
            )
            registry = json.loads(registry_path.read_text(encoding="utf-8"))
            registry["artifact_type"] = "not-a-version-surface-registry"
            registry_path.write_text(json.dumps(registry), encoding="utf-8")
            findings = validator.validate_legacy_version_surface_evidence(plugin)
            self.assertIn(
                "LEGACY_VERSION_SURFACE_EVIDENCE_INVALID",
                [item.code for item in findings],
            )

    def test_git_native_version_surface_registry_has_no_hash_baseline(self) -> None:
        registry_path = (
            PLUGIN_ROOT
            / "skills"
            / "inhere-doc-workflow"
            / "references"
            / "version-surfaces-v2.json"
        )
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        self.assertEqual("2.1.0", registry["registry_version"])
        self.assertNotIn("artifact_sha256", registry)
        self.assertNotIn("discovery_sha256", registry)
        for surface in registry["surfaces"]:
            self.assertFalse(any("hash" in key for key in surface))
        self.assertEqual([], [
            item.as_dict()
            for item in validator.validate_version_surface_registry_v2(PLUGIN_ROOT)
        ])

    def test_project_default_registry_consumer_is_v2_only(self) -> None:
        calls: list[str] = []
        active = validator.validate_version_surface_registry_v2
        legacy_evidence = validator.validate_legacy_version_surface_evidence

        def observe_active(plugin_root: Path):
            calls.append("v2")
            return active(plugin_root)

        def observe_legacy_evidence(plugin_root: Path):
            calls.append("v1-evidence-only")
            return legacy_evidence(plugin_root)

        validator.validate_version_surface_registry_v2 = observe_active
        validator.validate_legacy_version_surface_evidence = observe_legacy_evidence
        try:
            self.assertEqual([], [
                item.as_dict() for item in validator.validate_project(PLUGIN_ROOT)
            ])
        finally:
            validator.validate_version_surface_registry_v2 = active
            validator.validate_legacy_version_surface_evidence = legacy_evidence
        self.assertEqual(["v1-evidence-only", "v2"], calls)
        self.assertFalse(hasattr(validator, "validate_version_surface_registry"))
        self.assertEqual([], [
            item.as_dict()
            for item in validator.validate_legacy_version_surface_evidence(PLUGIN_ROOT)
        ])

    def test_unrelated_literal_count_must_match_exactly(self) -> None:
        with isolated_repository_with_plugin(PLUGIN_ROOT, "unrelated-literal-count") as (repository, plugin):
            target = repository / "README.md"
            shutil.copy2(REPOSITORY_ROOT / "README.md", target)
            registry_path = plugin / "skills" / "inhere-doc-workflow" / "references" / "version-surfaces-v2.json"
            registry = json.loads(registry_path.read_text(encoding="utf-8"))
            entry = registry["unrelated_literals"][0]
            self.assertEqual([], [item.as_dict() for item in validator.validate_version_surface_registry_v2(plugin)])
            path = repository / entry["path"]
            original = path.read_text(encoding="utf-8")
            stale = json.loads(json.dumps(registry))
            stale["unrelated_literals"][0]["count"] = entry["count"] + 1
            cases = (
                ("registered-too-high", stale, original),
                ("extra-occurrence", registry, original + f"\n{entry['literal']}\n"),
            )
            for name, candidate, text in cases:
                with self.subTest(case=name):
                    registry_path.write_text(
                        json.dumps(candidate, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                        encoding="utf-8",
                    )
                    path.write_text(text, encoding="utf-8")
                    findings = validator.validate_version_surface_registry_v2(plugin)
                    self.assertTrue(
                        any(item.code == "VERSION_SURFACE_UNKNOWN" and entry["path"] in item.path for item in findings),
                        [item.as_dict() for item in findings],
                    )
            path.write_text(original, encoding="utf-8")

    def test_same_target_surface_can_join_git_native_registry_without_rehash(self) -> None:
        with isolated_repository_with_plugin(
            PLUGIN_ROOT,
            "git-native-version-surface",
        ) as (repository, plugin):
            for relative in ("README.md",):
                source = REPOSITORY_ROOT / relative
                target = repository / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)

            registry_path = (
                plugin
                / "skills"
                / "inhere-doc-workflow"
                / "references"
                / "version-surfaces-v2.json"
            )
            registry = json.loads(registry_path.read_text(encoding="utf-8"))
            same_target = next(
                surface["target_value"]
                for surface in registry["surfaces"]
                if surface["surface_id"] == "version-surface-plugin-manifest"
            )
            added_relative = "plugins/inhere-dev-standards/references/git-native-version-surface.txt"
            added_path = repository / added_relative
            added_path.write_text(f"Git-native same target {same_target}\n", encoding="utf-8")

            before = validator.validate_version_surface_registry_v2(plugin)
            self.assertIn("VERSION_SURFACE_UNKNOWN", [item.code for item in before])

            escaped_target = same_target.replace(".", r"\.")
            locator = rf"regex:^Git-native same target (?P<version>{escaped_target})$"
            registry["surfaces"].append({
                "surface_id": "version-surface-git-native-same-target",
                "owner": "FP-PSR-04",
                "stage": "W7",
                "kind": "markdown-active-statement",
                "path": added_relative,
                "locator": locator,
                "current_value": same_target,
                "target_value": same_target,
                "producer": validator.V2_VERSION_SURFACE_PRODUCER,
                "consumers": ["project validator"],
                "validator": "validate_project.py",
                "scanner": locator,
            })
            registry["surfaces"].sort(key=lambda surface: surface["surface_id"])
            registry_path.write_text(
                json.dumps(registry, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )

            after = validator.validate_version_surface_registry_v2(plugin)
            self.assertEqual([], [item.as_dict() for item in after])

    def test_loader_progressive_disclosure_budget_links_and_single_owners(self) -> None:
        skill_root = PLUGIN_ROOT / "skills" / "inhere-load-standards"
        loader = skill_root / "SKILL.md"
        measurement = validator.context_budget.measure_file(loader, kind="text", logical_path="loader")
        normalized = validator.context_budget.normalize_text(loader.read_bytes())
        self.assertLessEqual(measurement["characters"], 2200)
        self.assertLessEqual(len(normalized.splitlines()), 75)

        routes = {
            "references/resolver-contract.md": "resolver-output/v1",
            "references/workspace-init.md": "--pin-current-revision",
            "references/skill-shims.md": "SKILL_SHIM_OWNERSHIP_INVALID",
            "references/runtime-consumer.md": "/opt/inhere-dev-standards",
            "references/trusted-launcher-contract.md": "TRUSTED_LAUNCH_ATTESTATION_MISSING",
            "references/session-reuse.md": "inputs_unchanged=true",
        }
        for relative, owner_marker in routes.items():
            with self.subTest(relative=relative):
                self.assertEqual(1, normalized.count(f"({relative})"))
                reference = skill_root / relative
                self.assertTrue(reference.is_file())
                self.assertNotIn(owner_marker, normalized)
                self.assertIn(owner_marker, reference.read_text(encoding="utf-8"))

        for moved_heading in (
            "## 初始化新工作区",
            "## 管理 Universal Loader Shim",
            "## 使用十个命令",
            "## 使用 Trusted Launcher",
            "## 根目录与安全规则",
        ):
            self.assertNotIn(moved_heading, normalized)

    def test_bootstrap_templates_split_minimal_universal_and_detailed_claude_contracts(self) -> None:
        agents = (PLUGIN_ROOT / "templates" / "AGENTS.bootstrap.md").read_text(encoding="utf-8")
        claude = (PLUGIN_ROOT / "templates" / "CLAUDE.bootstrap.md").read_text(encoding="utf-8")
        loader = (PLUGIN_ROOT / "skills/inhere-load-standards/SKILL.md").read_text(encoding="utf-8")
        session = (PLUGIN_ROOT / "skills/inhere-load-standards/references/session-reuse.md").read_text(encoding="utf-8")
        normalized_agents = validator.context_budget.normalize_text(agents.encode("utf-8"))
        self.assertLessEqual(len(normalized_agents), 650)
        self.assertLessEqual(len(normalized_agents.splitlines()), 16)
        for required in ("canonical `inhere-load-standards`", "`BOUND`", "fail closed", "semantic delivery", "before every mutation", "do not authorize",
                         "Skill of the pinned runtime and follow it"):
            with self.subTest(universal_required=required):
                self.assertIn(required, agents)
        for omitted in (
            "--response agent", "--response verify", "context pack", "pack_sha256",
            "resource_reuse_domain_digest", "Context Miss", "inputs_unchanged=true",
            "reminder_rule_ids", "same-domain task change", "domain change",
            "semantic-v2",
        ):
            with self.subTest(universal_omitted=omitted):
                self.assertNotIn(omitted, agents)
        for required in ("payload hash", "no downgrade", "partial"):
            with self.subTest(universal_payload_required=required):
                self.assertIn(required, agents)
        for required in (
            "--delivery semantic", "payload_path", "payload_sha256",
            "resident_delivery_id", "machine manifest", "--response verify",
            "Context Miss", "inputs_unchanged=true", "runtime-release",
            "no downgrade", "--accept-delta", "`DELTA`",
        ):
            with self.subTest(claude_required=required):
                self.assertIn(required, claude)
        for omitted in ("semantic-v2", "semantic_delivery_v2_reader.py", "semantic_parts"):
            with self.subTest(claude_omitted=omitted):
                self.assertNotIn(omitted, claude)
        for text in (agents, claude):
            self.assertNotIn("required_rule_files", text)
            self.assertNotIn("local_context_files", text)
        self.assertIn("autonomous_resolver", claude)
        self.assertIn("trusted_launcher", claude)
        self.assertIn("silent fallback is forbidden", claude)
        self.assertIn("Do not pass `--standards-root`", claude)
        for marker in (
            "各最多一次", "`--help`", "≤6行摘要", "hash=VERIFIED",
            "首个稳定错误", "一个恢复动作", "tmp/idev-std/",
        ):
            with self.subTest(loader_startup_marker=marker):
                self.assertIn(marker, loader)
        for marker in (
            "at most once each", "`--help`", "at most 6 lines", "not residency proof",
            "first stable error", "exactly one recovery action", "tmp/idev-std/",
        ):
            with self.subTest(claude_startup_marker=marker):
                self.assertIn(marker, claude)
        # The universal Loader keeps its fixed surface concise; the detailed
        # session contract carries machine-field and residency terminology.
        for required in ("--delivery semantic", "payload_path", "核对 hash", "machine manifest", "partial"):
            self.assertIn(required, loader)
        self.assertNotIn("--standards-root <selected-release-plugin-root>", loader)
        self.assertIn("正常 load 不传", loader)
        for required in ("--delivery semantic", "payload_path", "payload_sha256", "resident_delivery_id", "Context Miss", "machine manifest", "partial"):
            self.assertIn(required, session)
        for text in (loader, session):
            self.assertNotIn("semantic-v2", text)
            self.assertNotIn("semantic_delivery_v2_reader.py", text)
        self.assertIn("全部成功", session)
        # verify must repeat the load's selection inputs or the fingerprint differs.
        self.assertIn("并带与 load 相同的 `--workspace`、`--task`、`--mutating`、`--agent`、\n`--consumer-mode`", session)

        resolver_contract = (
            PLUGIN_ROOT / "skills/inhere-load-standards/references/resolver-contract.md"
        ).read_text(encoding="utf-8")
        capabilities = (
            PLUGIN_ROOT / "references/platform-agent-capabilities.md"
        ).read_text(encoding="utf-8")
        readme = (REPOSITORY_ROOT / "README.md").read_text(encoding="utf-8")
        for text in (resolver_contract, capabilities, readme):
            self.assertIn("payload_sha256", text)
            self.assertNotIn("semantic-v2", text)
            self.assertNotIn("semantic_delivery_v2_reader", text)
        for text in (capabilities, readme):
            self.assertIn("fresh Process", text)
            self.assertIn("workspace adoption", text)

    def test_invalid_json_is_rejected_by_strict_parser(self) -> None:
        with isolated_copy(FIXTURES / "go-tools", "invalid-json") as workspace:
            manifest = workspace / "standards.json"
            manifest.write_text('{"profiles": ["go-tools",], "exceptions": []}\n', encoding="utf-8")
            findings: list[object] = []
            self.assertIsNone(validator._load_json(manifest, workspace, findings))
            self.assertEqual("JSON_INVALID", findings[0].code)

    def test_stale_generated_artifact_is_reported(self) -> None:
        catalog = json.loads((PLUGIN_ROOT / "standards-catalog.json").read_text(encoding="utf-8"))
        findings = validator.validate_generated_artifact(
            FIXTURES / "generated-stale" / "stale-render-fixture.md",
            catalog["standards_version"],
        )
        self.assertEqual(["GENERATED_ARTIFACT_STALE"], [item.code for item in findings])

    def test_dynamic_secret_material_is_detected_without_committing_a_secret(self) -> None:
        with isolated_copy(FIXTURES / "go-tools", "secret-scan") as workspace:
            sample = workspace / "unsafe.md"
            key_name = "to" + "ken"
            sample.write_text(f"{key_name} = '0123456789abcdefghijklmnop'\n", encoding="utf-8")
            findings = validator.validate_secrets(workspace)
            self.assertIn("SECRET_MATERIAL_DETECTED", [item.code for item in findings])

    def test_machine_specific_workspace_path_is_rejected(self) -> None:
        with isolated_copy(FIXTURES / "go-tools", "machine-path-scan") as workspace:
            sample = workspace / "unsafe.py"
            sample.write_text(r"root = r'E:\work\inhere\repo'" + "\n", encoding="utf-8")
            findings = validator.validate_secrets(workspace)
            self.assertIn("MACHINE_WORKSPACE_PATH_DETECTED", [item.code for item in findings])

    def test_supmode_positive_and_negative_trigger_contract(self) -> None:
        cases = json.loads((FIXTURES / "supmode-trigger-cases.json").read_text(encoding="utf-8"))["cases"]
        self.assertTrue(any(case["current_explicit_execution_request"] for case in cases))
        self.assertTrue(any(not case["current_explicit_execution_request"] for case in cases))
        skill = (PLUGIN_ROOT / "skills" / "inhere-run-supmode" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("current_explicit_execution_request == true", skill)
        self.assertIn("不得用于评审、总结、解释或查看计划", skill)
        self.assertIn("不得仅因计划存在或已批准而触发", skill)

    def test_startup_session_golden_cases_are_bounded_and_fail_closed(self) -> None:
        payload = json.loads(STARTUP_FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual(
            "inhere-dev-standards://startup-session-golden/v1", payload["contract"]
        )
        self.assertEqual(
            [
                "binding", "selected runtime", "Profile/task", "delivery state",
                "resource count", "hash=VERIFIED",
            ],
            payload["summary_fields"],
        )
        cases = {case["id"]: case for case in payload["cases"]}
        self.assertEqual(
            {
                "full", "reused", "context-miss", "task-drift", "mode-drift",
                "mutating-drift", "domain-drift", "payload-hash-mismatch",
                "entrypoint-selection-conflict",
            },
            set(cases),
        )
        for case in cases.values():
            with self.subTest(case=case["id"]):
                self.assertEqual(0, case["events"]["help"])
                self.assertLessEqual(case["events"]["summary_lines"], 6)
                self.assertEqual(0, case["same_class_retries"])
                if case["path"] == "normal":
                    self.assertEqual(1, case["events"]["locator"])
                    self.assertEqual(0, case["events"]["probe"])  # load reports binding; no probe on the normal path
                    self.assertEqual(1, case["events"]["load"])
                    self.assertEqual([], case["recovery_actions"])
                else:
                    self.assertEqual(1, case["stable_error_count"])
                    self.assertEqual(1, len(case["recovery_actions"]))

    def test_trusted_launcher_attestation_surface_is_required(self) -> None:
        catalog = json.loads((PLUGIN_ROOT / "standards-catalog.json").read_text(encoding="utf-8"))
        trusted = catalog["agent_entrypoints"]["claude"]["trusted_launcher"]
        self.assertEqual("forbidden", trusted["fallback"])
        self.assertIn("TRUSTED_LAUNCH_ATTESTATION_MISSING", trusted["stable_errors"])
        self.assertTrue((PLUGIN_ROOT / trusted["verifier"]).is_file())

    def test_universal_skill_shim_cli_preview_is_read_only(self) -> None:
        fixture_parent = (
            REPOSITORY_ROOT / "tmp" / "idev-std"
            / "universal-agent-adapter" / "fixtures"
        )
        fixture_parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="cli-shim-", dir=fixture_parent) as directory:
            workspace = Path(directory) / "workspace"
            workspace.mkdir()
            script = PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
            completed = subprocess.run(
                [
                    sys.executable, str(script), "skill-shims", "preview",
                    "--scope", "workspace", "--workspace", str(workspace),
                    "--standards-root", str(PLUGIN_ROOT),
                ],
                cwd=REPOSITORY_ROOT,
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
                env={
                    key: value for key, value in os.environ.items()
                    if key not in {"IDEV_STD_RELEASES_ROOT", "INHERE_DEV_STANDARDS_ROOT"}
                },
            )
            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertEqual("PREVIEW", payload["status"])
            self.assertEqual(str(workspace / ".agents" / "skills"), payload["target"])
            self.assertFalse((workspace / ".agents").exists())


if __name__ == "__main__":
    unittest.main()
