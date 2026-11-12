from __future__ import annotations

import base64
import contextlib
import importlib.util
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path, PurePosixPath
from unittest import mock


SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "skills"
    / "inhere-load-standards"
    / "scripts"
    / "standards.py"
)
PLUGIN_ROOT = Path(__file__).resolve().parents[2]
DIGEST_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "session-context-digests.json"
SPEC = importlib.util.spec_from_file_location("standards_resolver", SCRIPT)
assert SPEC and SPEC.loader
resolver = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = resolver
SPEC.loader.exec_module(resolver)


class ResolverCoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._runtime_selection_environment = {
            name: os.environ.pop(name, None)
            for name in ("IDEV_STD_RELEASES_ROOT", "INHERE_DEV_STANDARDS_ROOT")
        }

    def tearDown(self) -> None:
        for name, value in self._runtime_selection_environment.items():
            if value is not None:
                os.environ[name] = value
            else:
                # A test (or the in-process dispatch path) may have exported it.
                os.environ.pop(name, None)

    def _bound_dispatch_args(self, directory: str, releases_root: str | None) -> object:
        workspace = Path(directory) / "ws"
        workspace.mkdir()
        (workspace / "standards.json").write_text(json.dumps({
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools"], "local_context": [], "exceptions": [],
            "standards_release": "0.19.0", "standards_revision": "a" * 40,
        }), encoding="utf-8")
        import argparse
        return argparse.Namespace(
            command="load", workspace=str(workspace), releases_root=releases_root, release=None,
            standards_root=None, expected_revision=None,
        )

    def test_in_process_dispatch_exports_absolute_releases_root(self) -> None:
        selected = mock.Mock(dispatch_required=False, plugin_root="/runtime/plugin")
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("IDEV_STD_RELEASES_ROOT", None)
            relative = os.path.relpath(directory)
            args = self._bound_dispatch_args(directory, relative)
            with mock.patch.object(resolver.runtime_locator.RuntimeLocator, "resolve", return_value=selected):
                self.assertIsNone(resolver._dispatch_collection_target([], args))
            self.assertEqual(str(Path(relative).resolve()), os.environ["IDEV_STD_RELEASES_ROOT"])
            self.assertEqual("/runtime/plugin", args.standards_root)

    def test_subprocess_dispatch_passes_releases_root_in_child_environment(self) -> None:
        selected = mock.Mock(dispatch_required=True, plugin_root="/runtime/plugin", resolver_path="/runtime/s.py")
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("IDEV_STD_RELEASES_ROOT", None)
            args = self._bound_dispatch_args(directory, directory)
            completed = mock.Mock(returncode=0)
            with mock.patch.object(resolver.runtime_locator.RuntimeLocator, "resolve", return_value=selected), \
                    mock.patch.object(resolver.subprocess, "run", return_value=completed) as run:
                self.assertEqual(0, resolver._dispatch_collection_target(["load", "--releases-root", directory], args))
            env = run.call_args.kwargs["env"]
            self.assertEqual(str(Path(directory).resolve()), env["IDEV_STD_RELEASES_ROOT"])
            self.assertNotIn("IDEV_STD_RELEASES_ROOT", os.environ)

    def test_user_scope_skill_shims_ignore_the_working_directory_pin(self) -> None:
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {}, clear=False):
            os.environ["IDEV_STD_RELEASES_ROOT"] = directory
            args = self._bound_dispatch_args(directory, directory)
            args.command, args.scope, args.workspace = "skill-shims", "user", None
            with mock.patch.object(resolver.runtime_locator.RuntimeLocator, "resolve") as locate:
                self.assertIsNone(resolver._dispatch_collection_target([], args))
            locate.assert_not_called()
            args.scope = "workspace"
            self.assertTrue(resolver._collection_dispatch_applicable(args))

    def test_dispatch_without_collection_input_exports_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("IDEV_STD_RELEASES_ROOT", None)
            args = self._bound_dispatch_args(directory, None)
            self.assertIsNone(resolver._dispatch_collection_target([], args))
            self.assertNotIn("IDEV_STD_RELEASES_ROOT", os.environ)

    def isolated_plugin_and_workspace(self, directory: str, profile: str = "go-tools") -> tuple[Path, Path]:
        root = Path(directory)
        plugin = root / "plugin"
        shutil.copytree(PLUGIN_ROOT, plugin)
        workspace = root / "workspace"
        workspace.mkdir()
        (workspace / "workspace.md").write_text("# Fixture workspace\n", encoding="utf-8")
        (workspace / "standards.json").write_text(
            json.dumps({
                "$schema": "inhere-dev-standards://workspace-manifest/v1",
                "profiles": [profile],
                "local_context": ["workspace.md"],
                "exceptions": [],
            }),
            encoding="utf-8",
        )
        (plugin / ".gitignore").write_text("__pycache__/\n*.py[cod]\n", encoding="utf-8")
        subprocess.run(["git", "init", "--quiet"], cwd=plugin, check=True)
        subprocess.run(["git", "config", "user.name", "Resolver Test"], cwd=plugin, check=True)
        subprocess.run(["git", "config", "user.email", "resolver@example.invalid"], cwd=plugin, check=True)
        subprocess.run(["git", "add", "--all"], cwd=plugin, check=True)
        subprocess.run(["git", "commit", "--quiet", "-m", "test: fixture"], cwd=plugin, check=True)
        return plugin, workspace

    def test_catalog_and_current_commands_are_registered(self) -> None:
        validated = resolver.validate_catalog(PLUGIN_ROOT)
        self.assertEqual(11, len(validated["catalog"]["modules"]))
        parser = resolver.build_parser()
        subparsers = next(action for action in parser._actions if action.dest == "command")
        self.assertEqual(
            {"probe", "init", "pin", "pack-diff", "skill-shims", "resolve", "load", "validate", "render", "audit", "doctor", "pickup-status"},
            set(subparsers.choices),
        )

    def test_probe_distinguishes_unbound_bound_required_and_broken_binding(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            unbound = Path(PLUGIN_ROOT.anchor) / f"idev-std-unbound-core-{uuid.uuid4().hex}"
            self.assertFalse(unbound.exists())
            result = resolver.probe_workspace(unbound, str(PLUGIN_ROOT))
            self.assertEqual("UNBOUND", result["binding_status"])
            self.assertEqual("BASELINE", result["action"])
            self.assertIsNone(result["manifest_path"])
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.probe_workspace(unbound, str(PLUGIN_ROOT), require_bound=True)
            self.assertEqual("WORKSPACE_NOT_BOUND", caught.exception.code)
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.find_workspace(unbound)
            self.assertEqual("WORKSPACE_NOT_BOUND", caught.exception.code)

            bound_fixture = root / "bound-fixture"
            bound_fixture.mkdir()
            plugin, workspace = self.isolated_plugin_and_workspace(str(bound_fixture))
            nested = workspace / "nested"
            nested.mkdir()
            result = resolver.probe_workspace(nested, str(plugin))
            self.assertEqual("BOUND", result["binding_status"])
            self.assertEqual("RESOLVE", result["action"])
            self.assertEqual(str(workspace / "standards.json"), result["manifest_path"])

            broken = Path(PLUGIN_ROOT.anchor) / f"idev-std-broken-core-{uuid.uuid4().hex}"
            self.assertFalse(broken.exists())
            with mock.patch.object(
                resolver, "_managed_entry_files", return_value=[broken / "AGENTS.md"]
            ), self.assertRaises(resolver.StandardsError) as caught:
                resolver.probe_workspace(broken, str(PLUGIN_ROOT))
            self.assertEqual("WORKSPACE_BINDING_BROKEN", caught.exception.code)

            invalid = root / "invalid"
            invalid.mkdir()
            (invalid / "standards.json").write_text("{invalid", encoding="utf-8")
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.probe_workspace(invalid, str(PLUGIN_ROOT))
            self.assertEqual("WORKSPACE_MANIFEST_INVALID", caught.exception.code)

    def test_profile_inheritance_is_parent_first_deduplicated_and_cycles_fail(self) -> None:
        profiles = {
            "base": {"extends": [], "modules": ["development", "go"]},
            "left": {"extends": ["base"], "modules": ["go", "documentation"]},
            "right": {"extends": ["base"], "modules": ["database"]},
            "joined": {"extends": ["left", "right"], "modules": ["go"]},
        }
        modules = {name: {} for name in ("development", "go", "documentation", "database")}
        self.assertEqual(
            ["development", "go", "documentation", "database"],
            resolver.expand_profiles(["joined"], profiles, modules),
        )
        profiles["base"]["extends"] = ["joined"]
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver.expand_profiles(["joined"], profiles, modules)
        self.assertEqual("PROFILE_CYCLE", caught.exception.code)

    def test_resolve_always_loads_router_gates_and_fingerprint_is_stable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            first = resolver.resolve_workspace(workspace, ["explain"], str(plugin))
            second = resolver.resolve_workspace(workspace, ["explain"], str(plugin))
            self.assertEqual("router-gates", first["modules"][0])
            self.assertEqual(first["session_fingerprint"], second["session_fingerprint"])
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace(
                    workspace, ["explain"], str(plugin), expected_fingerprint="sha256:stale"
                )
            self.assertEqual("SESSION_FINGERPRINT_CHANGED", caught.exception.code)

    def test_universal_agent_aliases_are_semantically_equivalent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            results = {
                agent: resolver.resolve_workspace(
                    workspace, ["implement", "test"], str(plugin), agent=agent
                )
                for agent in ("universal", "codex", "kimi", "pi")
            }
            comparable = (
                "profiles", "modules", "effective_rules", "required_rule_files",
                "required_skill_files", "template_versions", "session_fingerprint",
            )
            universal = results["universal"]
            for agent, result in results.items():
                with self.subTest(agent=agent):
                    self.assertEqual(agent, result["requested_agent"])
                    self.assertEqual("universal", result["agent_adapter"])
                    for field in comparable:
                        self.assertEqual(universal[field], result[field])

            claude = resolver.resolve_workspace(
                workspace, ["implement", "test"], str(plugin), agent="claude"
            )
            self.assertEqual("claude", claude["agent_adapter"])
            self.assertEqual(universal["session_fingerprint"], claude["session_fingerprint"])

            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace(workspace, ["explain"], str(plugin), agent="unknown-agent")
            self.assertEqual("AGENT_ADAPTER_UNKNOWN", caught.exception.code)

    def test_digest_golden_vectors_and_windows_path_contract(self) -> None:
        fixture = json.loads(DIGEST_FIXTURE.read_text(encoding="utf-8"))
        for vector in fixture["digest_vectors"]:
            with self.subTest(vector=vector["id"]):
                canonical = json.dumps(
                    vector["payload"], sort_keys=True, ensure_ascii=False, separators=(",", ":")
                ).encode("utf-8")
                self.assertEqual(bytes.fromhex(vector["canonical_utf8_hex"]), canonical)
                self.assertEqual(
                    vector["digest"], "sha256:" + hashlib.sha256(canonical).hexdigest()
                )
                self.assertEqual(canonical, resolver._canonical_json_bytes(vector["payload"]))
                self.assertEqual(vector["digest"], resolver._digest_payload(vector["payload"]))
        for vector in fixture["path_vectors"]:
            with self.subTest(path=vector["input"]):
                self.assertEqual(
                    vector["expected"], resolver._canonical_windows_path_text(vector["input"])
                )
        for value in fixture["invalid_windows_device_paths"]:
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver._canonical_windows_path_text(value)
            self.assertEqual("SESSION_VERIFICATION_INVALID", caught.exception.code)
        digests = {vector["id"]: vector["digest"] for vector in fixture["digest_vectors"]}
        for left, right in fixture["distinct_digest_pairs"]:
            with self.subTest(left=left, right=right):
                self.assertNotEqual(digests[left], digests[right])

    def test_real_path_scope_resolves_link_or_junction_to_final_target(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            real = root / "real"
            real.mkdir()
            plugin, workspace = self.isolated_plugin_and_workspace(str(real))
            alias = root / "alias"
            if sys.platform == "win32":
                created = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(alias), str(real)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                )
                self.assertEqual(0, created.returncode, created.stdout + created.stderr)
            else:
                alias.symlink_to(real, target_is_directory=True)
            try:
                direct = resolver.resolve_workspace_response(
                    workspace, ["explain"], str(plugin), agent="universal", response="agent"
                )
                through_alias = resolver.resolve_workspace_response(
                    alias / "workspace",
                    ["explain"],
                    str(alias / "plugin"),
                    agent="universal",
                    response="agent",
                )
                self.assertEqual(direct["resolution_scope_digest"], through_alias["resolution_scope_digest"])
                self.assertEqual(
                    direct["resource_reuse_domain_digest"],
                    through_alias["resource_reuse_domain_digest"],
                )
            finally:
                if sys.platform == "win32":
                    alias.rmdir()
                else:
                    alias.unlink()

    def test_full_agent_verify_share_one_snapshot_and_resources(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            snapshot = resolver._build_resolution_snapshot(
                workspace, ["implement", "test"], str(plugin), agent="codex"
            )
            fingerprint_bytes = json.dumps(
                snapshot.fingerprint_payload,
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            # Recomputed independently of the Loader: a sha256 truncated to its
            # leading 128 bits, base64url encoded without padding.
            expected_identity = "s2:" + base64.urlsafe_b64encode(
                hashlib.sha256(fingerprint_bytes).digest()[:16]
            ).decode("ascii").rstrip("=")
            self.assertEqual(
                snapshot.full_response["session_fingerprint"], expected_identity
            )
            self.assertRegex(
                snapshot.full_response["session_fingerprint"], r"^s2:[A-Za-z0-9_-]{22}$"
            )
            full = resolver.resolve_workspace(workspace, ["implement", "test"], str(plugin), agent="codex")
            agent = resolver.resolve_workspace_response(
                workspace, ["implement", "test"], str(plugin), agent="codex", response="agent"
            )
            self.assertEqual(full["session_fingerprint"], agent["session_fingerprint"])
            self.assertEqual("universal", agent["agent_adapter"])
            grouped = {
                kind: [item["path"] for item in agent["required_resources"] if item["kind"] == kind]
                for kind in ("rule", "local_context", "skill")
            }
            self.assertEqual(full["required_rule_files"], grouped["rule"])
            self.assertEqual(full["local_context_files"], grouped["local_context"])
            self.assertEqual(full["required_skill_files"], grouped["skill"])
            for resource in agent["required_resources"]:
                path = Path(resource["path"])
                physical = path if path.is_absolute() else plugin / path
                self.assertEqual(
                    resource["sha256"], "sha256:" + hashlib.sha256(physical.read_bytes()).hexdigest()
                )
            receipt = resolver.resolve_workspace_response(
                workspace,
                ["implement", "test"],
                str(plugin),
                expected_fingerprint=agent["session_fingerprint"],
                agent="codex",
                response="verify",
                expected_scope_digest=agent["resolution_scope_digest"],
            )
            self.assertEqual(agent["session_fingerprint"], receipt["session_fingerprint"])
            self.assertEqual(agent["resolution_scope_digest"], receipt["resolution_scope_digest"])
            self.assertTrue(receipt["inputs_unchanged"])
            self.assertNotIn("reuse_allowed", receipt)
            self.assertLessEqual(len(resolver._canonical_json_bytes(receipt)), 1024)

    def test_reminders_are_catalog_ordered_profile_filtered_and_receipt_stable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            agent = resolver.resolve_workspace_response(
                workspace, ["supmode"], str(plugin), agent="universal", response="agent"
            )
            self.assertEqual(["SR1430.1", "SR1430.2"], agent["reminder_rule_ids"])
            receipt = resolver.resolve_workspace_response(
                workspace,
                ["supmode"],
                str(plugin),
                expected_fingerprint=agent["session_fingerprint"],
                agent="universal",
                response="verify",
                expected_scope_digest=agent["resolution_scope_digest"],
            )
            self.assertEqual(agent["reminder_rule_ids"], receipt["reminder_rule_ids"])

    def test_catalog_task_aliases_and_routes_are_exact(self) -> None:
        catalog = resolver.validate_catalog(PLUGIN_ROOT)["catalog"]
        cases = {
            "analysis": (["diagnose"], {"analysis"}, []),
            "problem_analysis": (["diagnose"], {"problem_analysis"}, []),
            "fix": (["bugfix"], {"fix"}, []),
            "bug_fix": (["bugfix"], {"bug_fix"}, []),
            "explanation": (["explain"], {"explanation"}, []),
            "execute": (["implement"], {"execute"}, []),
            "implementation": (["implement"], {"implementation"}, []),
            "runbook": (["plan"], {"runbook"}, ["documentation"]),
            "supmode": (["implement"], {"supmode"}, ["supmode"]),
            "implement": (["implement"], set(), []),
        }
        for raw, (expected_classes, expected_aliases, expected_routes) in cases.items():
            with self.subTest(raw=raw):
                classes, aliases = resolver.parse_task_classes(catalog, [raw])
                self.assertEqual(expected_classes, classes)
                self.assertEqual(expected_aliases, aliases)
                self.assertEqual(
                    expected_routes,
                    resolver._selected_workflow_routes(
                        catalog, resolver._canonical_task_classes(classes), aliases
                    ),
                )
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver.parse_task_classes(catalog, ["not-a-task"])
        self.assertEqual("TASK_CLASS_UNSAFE_UNKNOWN", caught.exception.code)
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver.parse_task_classes(catalog, ["documentation,not-a-task"])
        self.assertEqual("TASK_CLASS_UNSAFE_UNKNOWN", caught.exception.code)
        self.assertIn("documentation, not-a-task", str(caught.exception))

    def test_partially_unknown_task_classes_fail_with_the_allowed_names(self) -> None:
        # Dropping the unknown token would silently load fewer rules (e.g. no
        # git rules for "commit"), so a mixed request fails closed instead.
        catalog = resolver.validate_catalog(PLUGIN_ROOT)["catalog"]
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver.parse_task_classes(catalog, ["implement", "documentation"])
        self.assertEqual("TASK_CLASS_UNSAFE_UNKNOWN", caught.exception.code)
        message = str(caught.exception)
        self.assertIn("unknown task class: documentation", message)
        self.assertIn("explain, diagnose, bugfix", message)
        self.assertIn("use explain for discussion", message)

    def test_observed_agent_synonyms_are_aliases(self) -> None:
        catalog = resolver.validate_catalog(PLUGIN_ROOT)["catalog"]
        cases = {
            "testing": "test", "verification": "test", "code-verification": "test",
            "coding": "implement", "code": "implement", "code-change": "implement",
            "planning": "plan", "commit": "git", "repository-maintenance": "git",
            "code-review": "review", "inspect": "diagnose", "read-only": "explain",
        }
        for raw, canonical in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual([canonical], resolver.parse_task_classes(catalog, [raw])[0])
        self.assertEqual(
            ["implement", "git"], resolver.parse_task_classes(catalog, ["implement", "commit"])[0]
        )

    def test_unknown_cli_argument_names_the_task_flag(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as caught:
            resolver.build_parser().parse_args(["load", "--task-class", "implement"])
        self.assertEqual(2, caught.exception.code)
        self.assertIn("unrecognized arguments", stderr.getvalue())
        self.assertIn("hint: pass work classes as --task <class> (repeatable): explain,", stderr.getvalue())
        self.assertNotIn("baseline", stderr.getvalue().split("hint:")[1])

    def test_task_argument_shape_rejects_natural_language_before_runtime_dispatch(self) -> None:
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver._preflight_task_argument_shape(["修复 export 对 Git ignored/untracked target"])
        self.assertEqual("TASK_CLASS_UNSAFE_UNKNOWN", caught.exception.code)
        self.assertIn("keep the natural-language request in the prompt", str(caught.exception))

    def test_task_argument_shape_accepts_finite_ids_and_alias_forms(self) -> None:
        resolver._preflight_task_argument_shape(["diagnose", "bug-fix,implementation"])

    def test_diagnose_and_bugfix_are_explicit_readonly_and_mutating_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            diagnose = resolver._build_resolution_snapshot(
                workspace, ["diagnosis"], str(plugin), agent="universal"
            )
            bugfix = resolver._build_resolution_snapshot(
                workspace, ["bug-fix"], str(plugin), agent="universal"
            )
            combined = resolver.resolve_workspace_response(
                workspace, ["fix", "problem-analysis"], str(plugin), response="agent"
            )

            self.assertFalse(diagnose.mutating)
            self.assertEqual(["diagnose"], diagnose.full_response["task_classes"])
            self.assertEqual(["router-gates", "go"], diagnose.full_response["modules"])
            self.assertEqual([], diagnose.full_response["required_skill_files"])

            self.assertTrue(bugfix.mutating)
            self.assertEqual(["bugfix"], bugfix.full_response["task_classes"])
            self.assertEqual(
                [
                    "router-gates", "development", "ai-interaction",
                    "ai-interaction-detail", "development-commit", "security", "go",
                ],
                bugfix.full_response["modules"],
            )
            self.assertEqual([], bugfix.full_response["required_skill_files"])
            self.assertEqual(["bugfix", "diagnose"], combined["task_classes"])

    def test_document_resource_routing_is_exact_and_hash_bound(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            base = "skills/inhere-doc-workflow/"
            expected = {
                "design": [
                    base + "SKILL.md",
                    base + "resource-routing.json",
                    base + "references/document-routing.md",
                    base + "references/gates.md",
                    base + "references/design-contract.md",
                    base + "references/planning-core-rigorous.md",
                ],
                "plan": [
                    base + "SKILL.md",
                    base + "resource-routing.json",
                    base + "references/document-routing.md",
                    base + "references/gates.md",
                    base + "references/plan-contract.md",
                    base + "references/planning-core-rigorous.md",
                    base + "references/plan-closure.md",
                ],
                "review": [
                    base + "SKILL.md",
                    base + "resource-routing.json",
                    base + "references/document-routing.md",
                    base + "references/gates.md",
                    base + "references/review-contract.md",
                    base + "references/planning-core-rigorous.md",
                    base + "references/review-candidate-loop.md",
                ],
                "runbook": [
                    base + "SKILL.md",
                    base + "resource-routing.json",
                    base + "references/document-routing.md",
                    base + "references/gates.md",
                    base + "references/runbook-contract.md",
                ],
            }
            for task, files in expected.items():
                with self.subTest(task=task):
                    result = resolver.resolve_workspace(workspace, [task], str(plugin))
                    self.assertEqual(files, result["required_skill_files"])

            agent = resolver.resolve_workspace_response(
                workspace, ["plan"], str(plugin), response="agent"
            )
            (plugin / base / "references/plan-contract.md").write_text(
                "# changed routed contract\n", encoding="utf-8"
            )
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace_response(
                    workspace,
                    ["plan"],
                    str(plugin),
                    expected_fingerprint=agent["session_fingerprint"],
                    response="verify",
                    expected_scope_digest=agent["resolution_scope_digest"],
                )
            self.assertEqual("SESSION_FINGERPRINT_CHANGED", caught.exception.code)

            subprocess.run(["git", "add", "--all"], cwd=plugin, check=True)
            subprocess.run(
                ["git", "commit", "--quiet", "-m", "test: routed contract drift"],
                cwd=plugin,
                check=True,
            )

            compound = resolver.resolve_workspace(
                workspace, ["review", "plan"], str(plugin)
            )
            self.assertTrue(any(
                path.endswith("references/review-contract.md")
                for path in compound["required_skill_files"]
            ))
            self.assertTrue(any(path.endswith("references/review-candidate-loop.md") for path in compound["required_skill_files"]))
            self.assertTrue(any(path.endswith("references/plan-closure.md") for path in compound["required_skill_files"]))

            supmode = resolver.resolve_workspace(workspace, ["supmode"], str(plugin))
            doc_files = [path for path in supmode["required_skill_files"] if path.startswith(base)]
            self.assertEqual([
                base + "SKILL.md",
                base + "resource-routing.json",
                base + "references/implementation-discovery.md",
            ], doc_files)

            version_surface = resolver.resolve_workspace(
                workspace, ["version-surface"], str(plugin)
            )
            self.assertEqual([
                base + "SKILL.md",
                base + "resource-routing.json",
                base + "references/version-surface.md",
            ], version_surface["required_skill_files"])

    def test_document_resource_routing_missing_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            (plugin / "skills/inhere-doc-workflow/resource-routing.json").unlink()
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace(workspace, ["design"], str(plugin))
            self.assertEqual("SKILL_RESOURCE_ROUTING_INVALID", caught.exception.code)

    def test_pickup_status_is_available_through_shared_cli(self) -> None:
        layers = [
            {
                "layer_id": layer_id,
                "status": "MATCH",
                "evidence": {"id": layer_id},
                "freshness": "fresh",
                "reason": "OBSERVED",
            }
            for layer_id in (
                "source", "tag", "release", "persisted-root", "plugin-cache",
                "universal-shim", "process-root", "conversation-inventory",
                "resolver-identity",
            )
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "layers.json"
            path.write_text(json.dumps(layers), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                exit_code = resolver.main([
                    "pickup-status",
                    "--expected-release", "C:/idev/runtime/idev-std-releases/target",
                    "--adapter", "universal",
                    "--layers", str(path),
                ])
            self.assertEqual(0, exit_code)
            payload = json.loads(output.getvalue())
            self.assertEqual("runtime_pickup_output", payload["artifact_type"])
            self.assertEqual("MATCH", payload["overall_status"])

    def test_shared_pickup_cli_reuses_strict_canonical_json_parser(self) -> None:
        invalid_inputs = [
            (b"[NaN]", "CANONICAL_JSON_INVALID"),
            (b"[Infinity]", "CANONICAL_JSON_INVALID"),
            (b"\xef\xbb\xbf[]", "CANONICAL_JSON_INVALID"),
            (b"[\xff]", "CANONICAL_JSON_INVALID"),
            (b'[{"layer_id":"source","layer_id":"duplicate"}]', "DUPLICATE_JSON_KEY"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "layers.json"
            for raw, expected_code in invalid_inputs:
                with self.subTest(raw=raw):
                    path.write_bytes(raw)
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        exit_code = resolver.main([
                            "pickup-status",
                            "--expected-release", "C:/idev/runtime/idev-std-releases/target",
                            "--adapter", "universal",
                            "--layers", str(path),
                        ])
                    self.assertEqual(2, exit_code)
                    self.assertEqual(expected_code, json.loads(output.getvalue())["code"])

    def test_alias_order_preserves_v1_arrays_but_not_set_semantics(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            execute_first = resolver.resolve_workspace_response(
                workspace, ["execute", "test"], str(plugin), response="agent"
            )
            test_first = resolver.resolve_workspace_response(
                workspace, ["test", "execute"], str(plugin), response="agent"
            )
            self.assertEqual(["implement", "test"], execute_first["task_classes"])
            self.assertEqual(["test", "implement"], test_first["task_classes"])
            for field in (
                "resolution_scope_digest", "required_resources",
                "reminder_rule_ids", "template_versions",
            ):
                self.assertEqual(execute_first[field], test_first[field], field)
            execute_full = resolver.resolve_workspace(
                workspace, ["execute", "test"], str(plugin)
            )
            test_full = resolver.resolve_workspace(
                workspace, ["test", "execute"], str(plugin)
            )
            self.assertEqual(["implement", "test"], execute_full["task_classes"])
            self.assertEqual(["test", "implement"], test_full["task_classes"])
            for field in ("modules", "required_rule_files", "required_skill_files"):
                self.assertEqual(execute_full[field], test_full[field], field)

            runbook = resolver.resolve_workspace(workspace, ["runbook"], str(plugin))
            plan = resolver.resolve_workspace(workspace, ["plan"], str(plugin))
            self.assertEqual(["plan"], runbook["task_classes"])
            for field in (
                "task_classes", "modules", "required_rule_files", "required_skill_files",
                "effective_rules", "template_versions",
            ):
                if field != "required_skill_files":
                    self.assertEqual(plan[field], runbook[field], field)
                else:
                    self.assertNotEqual(plan[field], runbook[field], field)
            self.assertTrue(
                any(path.endswith("skills/inhere-doc-workflow/SKILL.md") for path in runbook["required_skill_files"])
            )

            deduplicated = resolver.resolve_workspace(
                workspace, ["runbook", "plan"], str(plugin)
            )
            self.assertEqual(["plan"], deduplicated["task_classes"])
            self.assertEqual(runbook["required_skill_files"], deduplicated["required_skill_files"])

            ordinary = resolver.resolve_workspace(workspace, ["implement"], str(plugin))
            execute = resolver.resolve_workspace(workspace, ["execute"], str(plugin))
            supmode = resolver.resolve_workspace(workspace, ["supmode"], str(plugin))
            self.assertEqual([], ordinary["required_skill_files"])
            self.assertEqual([], execute["required_skill_files"])
            self.assertTrue(
                any(path.endswith("skills/inhere-run-supmode/SKILL.md") for path in supmode["required_skill_files"])
            )

    def test_scope_domain_alias_task_and_error_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            aliases = {
                name: resolver.resolve_workspace_response(
                    workspace, ["explain"], str(plugin), agent=name, response="agent"
                )
                for name in ("universal", "codex", "kimi", "pi")
            }
            canonical = aliases["universal"]
            for payload in aliases.values():
                self.assertEqual(canonical["resolution_scope_digest"], payload["resolution_scope_digest"])
                self.assertEqual(
                    canonical["resource_reuse_domain_digest"], payload["resource_reuse_domain_digest"]
                )
            changed_task = resolver.resolve_workspace_response(
                workspace, ["implement"], str(plugin), agent="codex", response="agent"
            )
            self.assertNotEqual(canonical["resolution_scope_digest"], changed_task["resolution_scope_digest"])
            self.assertEqual(
                canonical["resource_reuse_domain_digest"], changed_task["resource_reuse_domain_digest"]
            )
            ordered = resolver.resolve_workspace_response(
                workspace, ["implement", "test"], str(plugin), agent="codex", response="agent"
            )
            reordered = resolver.resolve_workspace_response(
                workspace, ["test", "implement"], str(plugin), agent="codex", response="agent"
            )
            self.assertEqual(ordered["resolution_scope_digest"], reordered["resolution_scope_digest"])
            claude = resolver.resolve_workspace_response(
                workspace, ["explain"], str(plugin), agent="claude", response="agent"
            )
            self.assertNotEqual(
                canonical["resource_reuse_domain_digest"], claude["resource_reuse_domain_digest"]
            )
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace_response(
                    workspace, ["explain"], str(plugin), response="verify"
                )
            self.assertEqual("SESSION_VERIFICATION_INVALID", caught.exception.code)
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace_response(
                    workspace,
                    ["explain"],
                    str(plugin),
                    expected_fingerprint="sha256:" + "0" * 64,
                    response="verify",
                )
            self.assertEqual("SESSION_VERIFICATION_INVALID", caught.exception.code)
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace_response(
                    workspace,
                    ["explain"],
                    str(plugin),
                    expected_fingerprint="sha256:" + "0" * 64,
                    response="verify",
                    expected_scope_digest="sha256:" + "0" * 64,
                )
            self.assertEqual("SESSION_FINGERPRINT_CHANGED", caught.exception.code)
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace_response(
                    workspace,
                    ["explain"],
                    str(plugin),
                    expected_fingerprint=canonical["session_fingerprint"],
                    response="verify",
                    expected_scope_digest="sha256:" + "0" * 64,
                )
            self.assertEqual("SESSION_SCOPE_CHANGED", caught.exception.code)

    def test_revision_unavailable_warns_readonly_and_blocks_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = root / "plugin"
            shutil.copytree(PLUGIN_ROOT, plugin, ignore=shutil.ignore_patterns(".git"))
            workspace = root / "workspace"
            workspace.mkdir()
            (workspace / "workspace.md").write_text("# Fixture workspace\n", encoding="utf-8")
            (workspace / "standards.json").write_text(json.dumps({
                "$schema": "inhere-dev-standards://workspace-manifest/v1",
                "profiles": ["go-tools"], "local_context": ["workspace.md"], "exceptions": [],
            }), encoding="utf-8")
            with mock.patch.dict("os.environ", {"INHERE_DEV_STANDARDS_REVISION": "0" * 40}):
                readonly = resolver.resolve_workspace(workspace, ["explain"], str(plugin))
                self.assertEqual("unavailable", readonly["standards_revision"])
                self.assertIn("REVISION_UNAVAILABLE", "\n".join(readonly["warnings"]))
                with self.assertRaises(resolver.StandardsError) as caught:
                    resolver.resolve_workspace(workspace, ["implement"], str(plugin))
            self.assertEqual("REVISION_UNAVAILABLE", caught.exception.code)

    def test_git_revision_is_content_bound_and_tampering_blocks_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            revision, dirty, source = resolver._git_identity(plugin)
            self.assertRegex(revision, r"^[0-9a-f]{40,64}$")
            self.assertFalse(dirty)
            self.assertEqual("git", source)
            with mock.patch.dict("os.environ", {"INHERE_DEV_STANDARDS_REVISION": "0" * 40}):
                resolved = resolver.resolve_workspace(workspace, ["implement"], str(plugin))
            self.assertEqual(revision, resolved["standards_revision"])
            self.assertNotEqual("0" * 40, resolved["standards_revision"])
            rule_file = plugin / "references" / "rules-router-gates.md"
            rule_file.write_text(rule_file.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace(workspace, ["implement"], str(plugin))
            self.assertEqual("STANDARDS_DIRTY", caught.exception.code)

    def test_dirty_source_checkout_does_not_block_detached_runtime_consumer(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, workspace = self.isolated_plugin_and_workspace(str(root / "source-fixture"))
            runtime = root / "runtime-release"
            subprocess.run(
                ["git", "clone", "--quiet", "--no-local", str(source), str(runtime)],
                check=True,
            )
            subprocess.run(
                ["git", "checkout", "--quiet", "--detach", "HEAD"],
                cwd=runtime,
                check=True,
            )

            source_rule = source / "references" / "rules-router-gates.md"
            source_rule.write_text(
                source_rule.read_text(encoding="utf-8") + "\nsource development\n",
                encoding="utf-8",
            )

            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace(
                    workspace, ["implement"], str(source), consumer_mode=True
                )
            self.assertEqual("STANDARDS_RELEASE_REQUIRED", caught.exception.code)

            first = resolver.resolve_workspace(
                workspace, ["implement"], str(runtime), consumer_mode=True
            )
            second = resolver.resolve_workspace(
                workspace, ["implement"], str(runtime), consumer_mode=True
            )
            self.assertEqual("runtime-release", first["standards_root_role"])
            self.assertEqual("git", first["standards_identity_source"])
            self.assertTrue(first["consumer_mode"])
            self.assertFalse(first["standards_dirty"])
            self.assertEqual(first["session_fingerprint"], second["session_fingerprint"])

            source_cli = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "resolve",
                    "--workspace",
                    str(workspace),
                    "--task",
                    "implement",
                    "--standards-root",
                    str(runtime),
                    "--consumer-mode",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertNotEqual(0, source_cli.returncode)
            self.assertEqual("STANDARDS_RELEASE_REQUIRED", json.loads(source_cli.stdout)["code"])

            runtime_script = runtime / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
            runtime_cli = subprocess.run(
                [
                    sys.executable,
                    str(runtime_script),
                    "resolve",
                    "--workspace",
                    str(workspace),
                    "--task",
                    "implement",
                    "--standards-root",
                    str(runtime),
                    "--consumer-mode",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(0, runtime_cli.returncode, runtime_cli.stdout + runtime_cli.stderr)
            self.assertEqual("runtime-release", json.loads(runtime_cli.stdout)["standards_root_role"])

            runtime_rule = runtime / "references" / "rules-router-gates.md"
            runtime_rule.write_text(
                runtime_rule.read_text(encoding="utf-8") + "\nruntime tamper\n",
                encoding="utf-8",
            )
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace(
                    workspace, ["explain"], str(runtime), consumer_mode=True
                )
            self.assertEqual("STANDARDS_DIRTY", caught.exception.code)

    def test_bootstrap_source_tier_permits_read_only_before_first_release(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            resolved = resolver.resolve_workspace(
                workspace, ["explain"], str(plugin), bootstrap_source=True
            )
            self.assertEqual("source-checkout", resolved["standards_root_role"])
            self.assertFalse(resolved["consumer_mode"])
            self.assertTrue(
                any(item.startswith("STANDARDS_BOOTSTRAP_SOURCE") for item in resolved["warnings"])
            )

            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace(
                    workspace, ["implement"], str(plugin), consumer_mode=True, bootstrap_source=True
                )
            self.assertEqual("STANDARDS_RELEASE_REQUIRED", caught.exception.code)

            source_script = plugin / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
            own_cli = subprocess.run(
                [
                    sys.executable, str(source_script), "resolve",
                    "--workspace", str(workspace), "--task", "explain",
                    "--standards-root", str(plugin), "--bootstrap-source",
                ],
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(0, own_cli.returncode, own_cli.stdout + own_cli.stderr)
            self.assertFalse(json.loads(own_cli.stdout)["consumer_mode"])
            foreign_cli = subprocess.run(
                [
                    sys.executable, str(SCRIPT), "resolve",
                    "--workspace", str(workspace), "--task", "explain",
                    "--standards-root", str(plugin), "--bootstrap-source",
                ],
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertNotEqual(0, foreign_cli.returncode)
            self.assertEqual("STANDARDS_RELEASE_REQUIRED", json.loads(foreign_cli.stdout)["code"])

            rule = plugin / "references" / "rules-router-gates.md"
            rule.write_text(rule.read_text(encoding="utf-8") + "\nwip\n", encoding="utf-8")
            dirty_resolved = resolver.resolve_workspace(
                workspace, ["explain"], str(plugin), bootstrap_source=True
            )
            self.assertTrue(dirty_resolved["standards_dirty"])
            self.assertIn("central standards checkout is dirty", "\n".join(dirty_resolved["warnings"]))

    def test_bootstrap_source_flag_is_inert_on_an_active_runtime_release(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, workspace = self.isolated_plugin_and_workspace(str(root / "source-fixture"))
            runtime = root / "runtime-release"
            subprocess.run(
                ["git", "clone", "--quiet", "--no-local", str(source), str(runtime)],
                check=True,
            )
            subprocess.run(
                ["git", "checkout", "--quiet", "--detach", "HEAD"], cwd=runtime, check=True
            )
            resolved = resolver.resolve_workspace(
                workspace, ["implement"], str(runtime), bootstrap_source=True
            )
            self.assertTrue(resolved["consumer_mode"])
            self.assertEqual("runtime-release", resolved["standards_root_role"])
            self.assertFalse(any("BOOTSTRAP" in item for item in resolved["warnings"]))

    def test_resolve_verify_receipt_is_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            snapshot = resolver._build_resolution_snapshot(
                workspace,
                ["explain"],
                str(plugin),
            )
            fingerprint = snapshot.full_response["session_fingerprint"]
            scope_digest = snapshot.resolution_scope_digest
            with mock.patch.object(
                resolver,
                "_canonical_json_bytes",
                return_value=b"x" * 1024,
            ):
                receipt = resolver._project_verification_response(
                    snapshot,
                    fingerprint,
                    scope_digest,
                )
            self.assertEqual("UNCHANGED", receipt["status"])

            with mock.patch.object(
                resolver,
                "_canonical_json_bytes",
                return_value=b"x" * 1025,
            ), self.assertRaises(resolver.StandardsError) as caught:
                resolver._project_verification_response(
                    snapshot,
                    fingerprint,
                    scope_digest,
                )
            self.assertEqual("SESSION_VERIFICATION_INVALID", caught.exception.code)

    def test_semantic_receipt_budget_accepts_exact_bytes_and_rejects_one_less(self) -> None:
        receipt = {"status": "FULL", "resident_state": "NONE"}
        exact_bytes = len(resolver._canonical_json_bytes(receipt))
        self.assertEqual(
            exact_bytes,
            resolver._enforce_semantic_receipt_budget(receipt, max_bytes=exact_bytes),
        )
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver._enforce_semantic_receipt_budget(receipt, max_bytes=exact_bytes - 1)
        self.assertEqual("CONTEXT_DELIVERY_INVALID", caught.exception.code)

    def test_semantic_delivery_full_reused_stale_and_context_miss(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            first = resolver.load_semantic_delivery(
                workspace, ["implement", "test"], str(plugin), thinking_mode="rigorous"
            )
            self.assertEqual(("FULL", "NONE"), (first["status"], first["resident_state"]))
            self.assertLessEqual(len(resolver._canonical_json_bytes(first)), 1024)
            payload_path = workspace / PurePosixPath(first["payload_path"])
            self.assertTrue(payload_path.is_file())
            payload_raw = payload_path.read_bytes()
            self.assertEqual(first["payload_sha256"], resolver._sha256(payload_raw))
            self.assertEqual(first["payload_bytes"], len(payload_raw))
            manifest = json.loads(
                (payload_path.parent / "manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(first["resource_count"], len(manifest["active_resources"]))
            text = payload_raw.decode("utf-8")
            router = (plugin / "references" / "rules-router-gates.md").read_text(encoding="utf-8")
            self.assertIn(router.rstrip("\n"), text)
            for resource in manifest["active_resources"]:
                self.assertIn(
                    f"<!-- BEGIN IDEV-STD SEMANTIC RESOURCE {resource['kind']} "
                    f"{resource['path']} {resource['sha256']} -->",
                    text,
                )

            reused = resolver.load_semantic_delivery(
                workspace,
                ["implement", "test"],
                str(plugin),
                resident_delivery_id=first["delivery_id"],
                thinking_mode="rigorous",
            )
            self.assertEqual(("REUSED", "ACCEPTED"), (reused["status"], reused["resident_state"]))
            self.assertEqual(first["delivery_id"], reused["delivery_id"])
            self.assertEqual(first["payload_sha256"], reused["payload_sha256"])

            stale = resolver.load_semantic_delivery(
                workspace,
                ["design"],
                str(plugin),
                resident_delivery_id=first["delivery_id"],
                thinking_mode="rigorous",
            )
            self.assertEqual(("FULL", "STALE"), (stale["status"], stale["resident_state"]))
            self.assertNotEqual(first["delivery_id"], stale["delivery_id"])
            self.assertLessEqual(len(resolver._canonical_json_bytes(stale)), 1024)

            context_miss = resolver.load_semantic_delivery(
                workspace, ["implement", "test"], str(plugin), thinking_mode="rigorous"
            )
            self.assertEqual("FULL", context_miss["status"])
            self.assertEqual(first["delivery_id"], context_miss["delivery_id"])

            payload_path.write_bytes(payload_raw + b"tampered\n")
            tampered = resolver.load_semantic_delivery(
                workspace,
                ["implement", "test"],
                str(plugin),
                resident_delivery_id=first["delivery_id"],
                thinking_mode="rigorous",
            )
            self.assertEqual(
                ("FULL", "UNAVAILABLE"), (tampered["status"], tampered["resident_state"])
            )
            payload_repaired = workspace / PurePosixPath(tampered["payload_path"])
            self.assertEqual(
                tampered["payload_sha256"], resolver._sha256(payload_repaired.read_bytes())
            )

            (payload_path.parent / "manifest.json").write_text("{invalid", encoding="utf-8")
            recovered = resolver.load_semantic_delivery(
                workspace,
                ["implement", "test"],
                str(plugin),
                resident_delivery_id=first["delivery_id"],
                thinking_mode="rigorous",
            )
            self.assertEqual(
                ("FULL", "UNAVAILABLE"), (recovered["status"], recovered["resident_state"])
            )

            # An old-release delivery id shape (full sha256, no s2: prefix) is a
            # Context Miss carrier this release does not issue: it is ignored
            # and degrades to FULL/UNAVAILABLE rather than raising.
            missing = resolver.load_semantic_delivery(
                workspace,
                ["implement", "test"],
                str(plugin),
                resident_delivery_id="sha256:" + "0" * 64,
                thinking_mode="rigorous",
            )
            self.assertEqual(
                ("FULL", "UNAVAILABLE"), (missing["status"], missing["resident_state"])
            )

            garbage_shape = resolver.load_semantic_delivery(
                workspace,
                ["implement", "test"],
                str(plugin),
                resident_delivery_id="not-a-digest",
                thinking_mode="rigorous",
            )
            self.assertEqual(
                ("FULL", "UNAVAILABLE"), (garbage_shape["status"], garbage_shape["resident_state"])
            )

    def test_semantic_delivery_delta_on_opt_in_same_domain_task_change(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            base = resolver.load_semantic_delivery(
                workspace, ["implement", "test"], str(plugin), thinking_mode="rigorous"
            )
            base_manifest = json.loads(
                (workspace / PurePosixPath(base["payload_path"])).parent.joinpath("manifest.json").read_text(encoding="utf-8")
            )

            # Without the opt-in the change stays FULL/STALE, as in v4.
            plain = resolver.load_semantic_delivery(
                workspace, ["design"], str(plugin),
                resident_delivery_id=base["delivery_id"], thinking_mode="rigorous",
            )
            self.assertEqual(("FULL", "STALE"), (plain["status"], plain["resident_state"]))

            delta = resolver.load_semantic_delivery(
                workspace, ["design"], str(plugin),
                resident_delivery_id=base["delivery_id"], thinking_mode="rigorous", accept_delta=True,
            )
            self.assertEqual(("DELTA", "STALE"), (delta["status"], delta["resident_state"]))
            self.assertEqual(plain["delivery_id"], delta["delivery_id"])
            self.assertLessEqual(len(resolver._canonical_json_bytes(delta)), 1024)
            delta_path = workspace / PurePosixPath(delta["payload_path"])
            self.assertEqual(f"delta-{base['delivery_id'][3:]}.md", delta_path.name)
            delta_raw = delta_path.read_bytes()
            self.assertEqual(delta["payload_sha256"], resolver._sha256(delta_raw))
            self.assertEqual(delta["payload_bytes"], len(delta_raw))
            # The full bundle still exists, so a later REUSED or Context Miss reread works.
            target_dir = delta_path.parent
            target_manifest = json.loads((target_dir / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(target_manifest["payload_sha256"], resolver._sha256((target_dir / "payload.md").read_bytes()))

            lines = delta_raw.decode("utf-8").splitlines()
            self.assertEqual([f"base: {base['delivery_id']}", f"target: {delta['delivery_id']}"], lines[:2])
            key = lambda item: f"{item['kind']} {item['path']} {item['sha256']}"
            base_keys = {key(item) for item in base_manifest["active_resources"]}
            target_keys = {key(item) for item in target_manifest["active_resources"]}
            listing = lines[lines.index("<!-- BEGIN IDEV-STD ACTIVE RESOURCES -->") + 1:
                            lines.index("<!-- END IDEV-STD ACTIVE RESOURCES -->")]
            self.assertEqual(
                {"+ " + k for k in target_keys - base_keys} | {"= " + k for k in target_keys & base_keys}
                | {"- " + k for k in base_keys - target_keys},
                set(listing),
            )
            self.assertTrue(base_keys - target_keys, "fixture must drop at least one implement-only resource")
            self.assertTrue(target_keys & base_keys, "fixture must keep at least one shared resource")
            sections = [line for line in lines if line.startswith("<!-- BEGIN IDEV-STD SEMANTIC RESOURCE ")]
            self.assertEqual(
                sorted(f"<!-- BEGIN IDEV-STD SEMANTIC RESOURCE {k} -->" for k in target_keys - base_keys),
                sorted(sections),
            )
            self.assertLess(len(delta_raw), target_manifest["payload_bytes"])

            # The DELTA identity is the full target identity: as the next hint
            # with the same task set it is accepted outright.
            reused = resolver.load_semantic_delivery(
                workspace, ["design"], str(plugin),
                resident_delivery_id=delta["delivery_id"], thinking_mode="rigorous", accept_delta=True,
            )
            self.assertEqual(("REUSED", "ACCEPTED"), (reused["status"], reused["resident_state"]))

            # A thinking-mode change is a different reuse frame: FULL, never DELTA.
            other_mode = resolver.load_semantic_delivery(
                workspace, ["design"], str(plugin),
                resident_delivery_id=base["delivery_id"], thinking_mode="exploratory", accept_delta=True,
            )
            self.assertEqual("FULL", other_mode["status"])

            # A damaged resident cannot anchor a delta.
            (workspace / PurePosixPath(base["payload_path"])).write_bytes(b"tampered\n")
            damaged = resolver.load_semantic_delivery(
                workspace, ["design"], str(plugin),
                resident_delivery_id=base["delivery_id"], thinking_mode="rigorous", accept_delta=True,
            )
            self.assertEqual(("FULL", "UNAVAILABLE"), (damaged["status"], damaged["resident_state"]))

    def test_semantic_delivery_delta_with_other_reuse_domain_is_full(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            base = resolver.load_semantic_delivery(workspace, ["implement"], str(plugin), thinking_mode="rigorous")
            manifest_path = (workspace / PurePosixPath(base["payload_path"])).parent / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            # Rebind the resident to another reuse domain while keeping it
            # internally consistent, so only the domain comparison can reject it.
            manifest["resource_reuse_domain_digest"] = "s2:" + "Z" * 22
            identity = resolver._identity(resolver._delivery_identity_payload(
                manifest["active_resources"], manifest["thinking_mode"],
                manifest["resolution_scope_digest"], manifest["resource_reuse_domain_digest"],
            ))
            manifest["delivery_id"] = identity
            moved = manifest_path.parent.parent / identity[3:]
            moved.mkdir()
            (moved / "payload.md").write_bytes((manifest_path.parent / "payload.md").read_bytes())
            (moved / "manifest.json").write_bytes(resolver._canonical_json_bytes(manifest) + b"\n")
            receipt = resolver.load_semantic_delivery(
                workspace, ["design"], str(plugin),
                resident_delivery_id=identity, thinking_mode="rigorous", accept_delta=True,
            )
            self.assertEqual(("FULL", "STALE"), (receipt["status"], receipt["resident_state"]))

    def test_semantic_delta_lists_a_changed_overlay_as_replaced(self) -> None:
        old = {"kind": "overlay", "path": "effective-rule-overlays", "sha256": "sha256:" + "1" * 64, "bytes": 3}
        kept = {"kind": "rule", "path": "references/a.md", "sha256": "sha256:" + "2" * 64, "bytes": 3}
        new = {"kind": "overlay", "path": "effective-rule-overlays", "sha256": "sha256:" + "3" * 64, "bytes": 3}
        raw = resolver._semantic_delta("s2:" + "a" * 22, "s2:" + "b" * 22, [kept, old], [(kept, b"a\n"), (new, b"o\n")])
        listing = raw.decode("utf-8").split("<!-- BEGIN IDEV-STD ACTIVE RESOURCES -->\n")[1].split("\n<!-- END")[0].splitlines()
        self.assertEqual([
            f"= rule references/a.md {kept['sha256']}",
            f"+ overlay effective-rule-overlays {new['sha256']}",
            f"- overlay effective-rule-overlays {old['sha256']}",
        ], listing)
        self.assertIn(b"o\n<!-- END IDEV-STD SEMANTIC RESOURCE -->", raw)
        self.assertNotIn(b"a\n<!-- END IDEV-STD SEMANTIC RESOURCE -->", raw)

    def test_semantic_delivery_routes_thinking_mode_and_exact_template(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)

            def manifest_for(tasks: list[str], mode: str = "rigorous") -> tuple[dict[str, object], dict[str, object]]:
                receipt = resolver.load_semantic_delivery(
                    workspace, tasks, str(plugin), thinking_mode=mode
                )
                manifest = json.loads(
                    (workspace / PurePosixPath(receipt["payload_path"])).parent.joinpath(
                        "manifest.json"
                    ).read_text(encoding="utf-8")
                )
                return receipt, manifest

            rigorous_receipt, rigorous = manifest_for(["design"])
            rigorous_paths = [item["path"] for item in rigorous["active_resources"]]
            self.assertIn(
                "skills/inhere-doc-workflow/references/planning-core-rigorous.md",
                rigorous_paths,
            )
            self.assertNotIn(
                "skills/inhere-doc-workflow/references/planning-exploratory.md",
                rigorous_paths,
            )
            self.assertNotIn(
                "skills/inhere-doc-workflow/resource-routing.json", rigorous_paths
            )
            self.assertNotIn(
                "skills/inhere-doc-workflow/templates.json", rigorous_paths
            )
            templates = [
                item for item in rigorous["active_resources"] if item["kind"] == "template"
            ]
            self.assertEqual(
                ["skills/inhere-doc-workflow/assets/templates/design.md"],
                [item["path"] for item in templates],
            )

            _, exploratory = manifest_for(["design"], "exploratory")
            exploratory_paths = [item["path"] for item in exploratory["active_resources"]]
            self.assertIn(
                "skills/inhere-doc-workflow/references/planning-exploratory.md",
                exploratory_paths,
            )
            self.assertNotIn(
                "skills/inhere-doc-workflow/references/planning-core-rigorous.md",
                exploratory_paths,
            )

            for tasks in (["plan"], ["implement"], ["supmode"], ["version-surface"]):
                with self.subTest(tasks=tasks):
                    with self.assertRaises(resolver.StandardsError) as caught:
                        resolver.load_semantic_delivery(
                            workspace, tasks, str(plugin), thinking_mode="exploratory"
                        )
                    self.assertEqual("CONTEXT_DELIVERY_INVALID", caught.exception.code)

            _, supmode = manifest_for(["supmode"])
            self.assertFalse(any(item["kind"] == "template" for item in supmode["active_resources"]))

            unselected = plugin / "skills/inhere-doc-workflow/assets/templates/review.md"
            unselected.write_text(
                unselected.read_text(encoding="utf-8") + "\n<!-- unselected drift -->\n",
                encoding="utf-8",
            )
            unchanged, _ = manifest_for(["design"])
            self.assertEqual(rigorous_receipt["delivery_id"], unchanged["delivery_id"])

            selected = plugin / "skills/inhere-doc-workflow/assets/templates/design.md"
            selected.write_text(
                selected.read_text(encoding="utf-8") + "\n<!-- selected drift -->\n",
                encoding="utf-8",
            )
            changed, _ = manifest_for(["design"])
            self.assertNotEqual(rigorous_receipt["delivery_id"], changed["delivery_id"])

            (plugin / "skills/inhere-doc-workflow/templates.json").unlink()
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.load_semantic_delivery(workspace, ["design"], str(plugin))
            self.assertEqual("REQUIRED_SKILL_MISSING", caught.exception.code)


    def test_load_cli_supports_explicit_semantic_delivery(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            script = plugin / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
            environment = os.environ.copy()
            environment.pop("IDEV_STD_RELEASES_ROOT", None)
            environment.pop("INHERE_DEV_STANDARDS_ROOT", None)
            completed = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "load",
                    "--workspace",
                    str(workspace),
                    "--task",
                    "explain",
                    "--standards-root",
                    str(plugin),
                    "--delivery",
                    "semantic",
                    "--thinking-mode",
                    "rigorous",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                env=environment,
            )
            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertEqual("FULL", payload["status"])
            self.assertEqual("inhere-dev-standards://context-delivery-output/v5", payload["delivery_contract"])
            payload_file = workspace / PurePosixPath(payload["payload_path"])
            self.assertEqual(
                payload["payload_sha256"], resolver._sha256(payload_file.read_bytes())
            )

    def test_semantic_delivery_fails_closed_on_source_drift_and_write_failure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            snapshot = resolver._build_resolution_snapshot(
                workspace, ["explain"], str(plugin)
            )
            router = plugin / "references" / "rules-router-gates.md"
            router.write_text(
                router.read_text(encoding="utf-8") + "\nsource drift\n",
                encoding="utf-8",
            )
            with mock.patch.object(
                resolver, "_build_resolution_snapshot", return_value=snapshot
            ), self.assertRaises(resolver.StandardsError) as caught:
                resolver.load_semantic_delivery(workspace, ["explain"], str(plugin))
            self.assertEqual("SESSION_FINGERPRINT_CHANGED", caught.exception.code)

        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            with mock.patch.object(
                resolver, "_atomic_write", side_effect=OSError("injected write failure")
            ), self.assertRaises(resolver.StandardsError) as caught:
                resolver.load_semantic_delivery(workspace, ["explain"], str(plugin))
            self.assertEqual("CONTEXT_DELIVERY_IO_ERROR", caught.exception.code)

    def test_load_cli_delivery_flag_only_accepts_semantic(self) -> None:
        parser = resolver.build_parser()
        load_parser = next(
            action for action in parser._actions if action.dest == "command"
        ).choices["load"]
        delivery_action = next(
            action for action in load_parser._actions if action.dest == "delivery"
        )
        self.assertEqual(("semantic",), delivery_action.choices)
        self.assertEqual("semantic", delivery_action.default)
        self.assertFalse(hasattr(resolver, "load_semantic_delivery_v2"))
        self.assertFalse(hasattr(resolver, "load_context_pack"))

    def test_load_cli_composes_with_bootstrap_source_and_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            script = plugin / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
            bootstrap_cli = subprocess.run(
                [
                    sys.executable, str(script), "load",
                    "--workspace", str(workspace), "--task", "explain",
                    "--agent", "claude", "--standards-root", str(plugin),
                    "--bootstrap-source",
                ],
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(0, bootstrap_cli.returncode, bootstrap_cli.stdout + bootstrap_cli.stderr)
            result = json.loads(bootstrap_cli.stdout)
            self.assertEqual(("FULL", "NONE"), (result["status"], result["resident_state"]))

            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.load_semantic_delivery(
                    workspace, ["implement"], str(plugin), bootstrap_source=True
                )
            self.assertEqual("STANDARDS_RELEASE_REQUIRED", caught.exception.code)

            (plugin / "references" / "rules-development.md").unlink()
            with self.assertRaises(resolver.StandardsError):
                resolver.load_semantic_delivery(
                    workspace, ["implement", "test"], str(plugin), bootstrap_source=True
                )

    def test_linked_worktree_cannot_masquerade_as_self_contained_runtime_release(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, workspace = self.isolated_plugin_and_workspace(str(root / "source-fixture"))
            linked = root / "linked-runtime"
            subprocess.run(
                ["git", "-C", str(source), "worktree", "add", "--quiet", "--detach", str(linked), "HEAD"],
                check=True,
            )
            revision, dirty, identity_source = resolver._git_identity(linked)
            self.assertRegex(revision, r"^[0-9a-f]{40,64}$")
            self.assertFalse(dirty)
            self.assertEqual("git", identity_source)
            self.assertEqual("unavailable", resolver._git_root_role(linked, identity_source))
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace(
                    workspace, ["implement"], str(linked), consumer_mode=True
                )
            self.assertEqual("STANDARDS_RELEASE_REQUIRED", caught.exception.code)

    def test_consumer_doctor_requires_detached_clean_runtime_release(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, _ = self.isolated_plugin_and_workspace(str(root / "source-fixture"))
            runtime = root / "runtime-release"
            subprocess.run(
                ["git", "clone", "--quiet", "--no-local", str(source), str(runtime)],
                check=True,
            )
            subprocess.run(
                ["git", "checkout", "--quiet", "--detach", "HEAD"],
                cwd=runtime,
                check=True,
            )
            self.assertEqual("FAIL", resolver.doctor(str(source), consumer_mode=True)["status"])
            report = resolver.doctor(str(runtime), consumer_mode=True)
            self.assertEqual("PASS", report["status"])
            self.assertEqual("runtime-release", report["standards_root_role"])

    def test_fingerprint_file_names_are_root_independent_logical_names(self) -> None:
        with tempfile.TemporaryDirectory() as first_dir, tempfile.TemporaryDirectory() as second_dir:
            first_plugin = Path(first_dir) / "plugin"
            second_plugin = Path(second_dir) / "plugin"
            first_workspace = Path(first_dir) / "workspace"
            second_workspace = Path(second_dir) / "workspace"
            for plugin, workspace in ((first_plugin, first_workspace), (second_plugin, second_workspace)):
                plugin.mkdir()
                workspace.mkdir()
                (plugin / "resource.md").write_text("same plugin content\n", encoding="utf-8")
                (workspace / "workspace.md").write_text("same workspace content\n", encoding="utf-8")
            first = resolver._fingerprint_file_hashes(
                first_plugin, first_workspace, [first_plugin / "resource.md"], [first_workspace / "workspace.md"]
            )
            second = resolver._fingerprint_file_hashes(
                second_plugin, second_workspace, [second_plugin / "resource.md"], [second_workspace / "workspace.md"]
            )
            self.assertEqual(first, second)
            self.assertEqual(["plugin/resource.md", "workspace/workspace.md"], list(first))

    def test_structured_exception_and_unsafe_scope(self) -> None:
        rules = {"SR1204": "development"}
        policies = {"SR1204": {"override_types": ["scope_exclude"], "parameters": {}}}
        manifest = {"exceptions": [{
            "id": "generated", "rule_id": "SR1204", "type": "scope_exclude",
            "scope": {"path_globs": ["generated/**"]}, "reason": "generated",
            "approved_by": "owner",
        }]}
        effective, warnings = resolver.apply_exceptions(manifest, rules, policies, False)
        self.assertFalse(warnings)
        self.assertEqual(["generated/**"], effective[0]["excluded_scopes"])
        manifest["exceptions"][0]["scope"]["path_globs"] = ["../outside/**"]
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver.apply_exceptions(manifest, rules, policies, False)
        self.assertEqual("EXCEPTION_NOT_APPLICABLE", caught.exception.code)

    def test_render_is_deterministic_and_protects_unmanaged_target(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            result = resolver.resolve_workspace(workspace, ["explain"], str(plugin))
            output = workspace / "std-rules.generated.md"
            first = resolver.render_workspace(result, output)
            first_bytes = output.read_bytes()
            second = resolver.render_workspace(result, output)
            self.assertEqual(first, second)
            self.assertEqual(first_bytes, output.read_bytes())
            unmanaged = workspace / "manual.md"
            unmanaged.write_text("human content\n", encoding="utf-8")
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.render_workspace(result, unmanaged)
            self.assertEqual("RENDER_TARGET_UNMANAGED", caught.exception.code)

    def test_init_dry_run_apply_and_idempotence_preserve_unmanaged_content(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, _ = self.isolated_plugin_and_workspace(directory)
            workspace = Path(directory) / "new-workspace"
            workspace.mkdir()
            (workspace / "AGENTS.md").write_text("# 项目 Agent 说明\n", encoding="utf-8")

            preview = resolver.init_workspace(
                str(workspace), ["go-tools"], ["codex", "claude"], str(plugin), True, False
            )
            self.assertEqual("PREVIEW", preview["status"])
            self.assertEqual(4, len(preview["changed_paths"]))
            self.assertEqual(["AGENTS.md"], [item.name for item in workspace.iterdir()])

            applied = resolver.init_workspace(
                str(workspace), ["go-tools"], ["codex", "claude"], str(plugin), True, True
            )
            revision, _, _ = resolver._git_identity(plugin)
            self.assertEqual("APPLIED", applied["status"])
            manifest = json.loads((workspace / "standards.json").read_text(encoding="utf-8"))
            self.assertEqual(["go-tools"], manifest["profiles"])
            self.assertEqual(revision, manifest["standards_revision"])
            self.assertTrue((workspace / "workspace.md").is_file())
            local_context = (workspace / "workspace.md").read_text(encoding="utf-8")
            self.assertIn("## 项目概况", local_context)
            self.assertIn("## 项目索引", local_context)
            self.assertIn("按所在目录分组", local_context)
            self.assertTrue((workspace / "CLAUDE.md").is_file())
            self.assertTrue((workspace / "AGENTS.md").read_text(encoding="utf-8").startswith("# 项目 Agent 说明\n"))

            second = resolver.init_workspace(
                str(workspace), ["go-tools"], ["codex", "claude"], str(plugin), True, True
            )
            self.assertEqual("UNCHANGED", second["status"])
            self.assertEqual([], second["changed_paths"])
            self.assertEqual(4, len(second["unchanged_paths"]))

    def test_release_pin_resolves_by_version_and_reports_versions_on_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            catalog = json.loads((plugin / "standards-catalog.json").read_text(encoding="utf-8"))
            manifest_path = workspace / "standards.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

            manifest["standards_release"] = catalog["plugin_version"]
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            resolved = resolver.resolve_workspace(workspace, ["explain"], str(plugin))
            self.assertEqual(catalog["plugin_version"], resolved["plugin_version"])

            manifest["standards_release"] = "0.1.0"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace(workspace, ["explain"], str(plugin))
            self.assertEqual("SESSION_FINGERPRINT_CHANGED", caught.exception.code)
            self.assertIn("0.1.0", str(caught.exception))
            self.assertIn(catalog["plugin_version"], str(caught.exception))

            manifest["standards_release"] = "not-a-version"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.resolve_workspace(workspace, ["explain"], str(plugin))
            self.assertEqual("WORKSPACE_MANIFEST_INVALID", caught.exception.code)

    def test_init_pin_flags_write_release_and_revision(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, _ = self.isolated_plugin_and_workspace(directory)
            catalog = json.loads((plugin / "standards-catalog.json").read_text(encoding="utf-8"))
            revision, _, _ = resolver._git_identity(plugin)

            exact = Path(directory) / "exact-workspace"
            exact.mkdir()
            resolver.init_workspace(str(exact), ["go-tools"], None, str(plugin), True, True)
            manifest = json.loads((exact / "standards.json").read_text(encoding="utf-8"))
            self.assertEqual(catalog["plugin_version"], manifest["standards_release"])
            self.assertEqual(revision, manifest["standards_revision"])

            versioned = Path(directory) / "versioned-workspace"
            versioned.mkdir()
            resolver.init_workspace(
                str(versioned), ["go-tools"], None, str(plugin), False, True, pin_release=True
            )
            manifest = json.loads((versioned / "standards.json").read_text(encoding="utf-8"))
            self.assertEqual(catalog["plugin_version"], manifest["standards_release"])
            self.assertNotIn("standards_revision", manifest)
            resolved = resolver.resolve_workspace(versioned, ["explain"], str(plugin))
            self.assertEqual(catalog["plugin_version"], resolved["plugin_version"])

    def test_init_aliases_share_one_universal_managed_entry(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, _ = self.isolated_plugin_and_workspace(directory)
            workspace = Path(directory) / "new-workspace"
            workspace.mkdir()

            preview = resolver.init_workspace(
                str(workspace), ["go-tools"],
                ["codex", "universal", "kimi", "pi"], str(plugin), False, False,
            )
            self.assertEqual(["universal"], preview["agents"])
            self.assertEqual(
                ["codex", "universal", "kimi", "pi"], preview["requested_agents"]
            )
            entry_actions = [item for item in preview["actions"] if item["path"] == "AGENTS.md"]
            self.assertEqual(1, len(entry_actions))

            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.init_workspace(
                    str(workspace), ["go-tools"], ["unknown-agent"], str(plugin), False, False
                )
            self.assertEqual("AGENT_ADAPTER_UNKNOWN", caught.exception.code)

    def test_init_rejects_unsafe_workspace_unknown_profile_and_conflicts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, _ = self.isolated_plugin_and_workspace(directory)
            workspace = Path(directory) / "new-workspace"
            workspace.mkdir()

            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.init_workspace("relative/workspace", ["go-tools"], ["codex"], str(plugin), False, False)
            self.assertEqual("INIT_WORKSPACE_INVALID", caught.exception.code)

            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.init_workspace(str(workspace), ["missing-profile"], ["codex"], str(plugin), False, False)
            self.assertEqual("PROFILE_INVALID", caught.exception.code)

            (workspace / "standards.json").write_text("{}\n", encoding="utf-8")
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.init_workspace(str(workspace), ["go-tools"], ["codex"], str(plugin), False, False)
            self.assertEqual("INIT_TARGET_CONFLICT", caught.exception.code)

            (workspace / "standards.json").unlink()
            (workspace / "AGENTS.md").write_text("<!-- BEGIN INHERE DEV STANDARDS v:1 -->\n", encoding="utf-8")
            with self.assertRaises(resolver.StandardsError) as caught:
                resolver.init_workspace(str(workspace), ["go-tools"], ["codex"], str(plugin), False, False)
            self.assertEqual("INIT_TARGET_CONFLICT", caught.exception.code)

    def test_init_preserves_unmanaged_entry_bytes_with_bom_and_crlf(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, _ = self.isolated_plugin_and_workspace(directory)
            workspace = Path(directory) / "new-workspace"
            workspace.mkdir()
            prefix = b"\xef\xbb\xbf# User heading\r\nUser text\r\n"
            agents = workspace / "AGENTS.md"
            agents.write_bytes(prefix)

            resolver.init_workspace(
                str(workspace), ["go-tools"], ["codex"], str(plugin), False, True
            )
            appended = agents.read_bytes()
            self.assertTrue(appended.startswith(prefix))

            begin = resolver.MANAGED_BLOCK_BEGIN.encode("ascii")
            end = resolver.MANAGED_BLOCK_END.encode("ascii")
            suffix = b"\r\nUser suffix\r\n"
            agents.write_bytes(prefix + begin + b"\r\nold managed body\r\n" + end + suffix)
            resolver.init_workspace(
                str(workspace), ["go-tools"], ["codex"], str(plugin), False, True
            )
            replaced = agents.read_bytes()
            self.assertEqual(prefix, replaced[: replaced.index(begin)])
            self.assertEqual(suffix, replaced[replaced.index(end) + len(end) :])

    def test_init_rejects_link_or_reparse_workspace_component(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, _ = self.isolated_plugin_and_workspace(directory)
            workspace = Path(directory) / "new-workspace"
            workspace.mkdir()
            original = resolver._path_is_link_or_reparse

            def classify(path: Path) -> bool:
                return path == workspace or original(path)

            with mock.patch.object(resolver, "_path_is_link_or_reparse", side_effect=classify):
                with self.assertRaises(resolver.StandardsError) as caught:
                    resolver.init_workspace(
                        str(workspace), ["go-tools"], ["codex"], str(plugin), False, False
                    )
            self.assertEqual("INIT_WORKSPACE_INVALID", caught.exception.code)

    def test_init_rejects_dangling_manifest_link_before_dry_run_or_apply(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, _ = self.isolated_plugin_and_workspace(directory)
            workspace = Path(directory) / "new-workspace"
            workspace.mkdir()
            manifest = workspace / "standards.json"
            original = resolver._path_is_link_or_reparse

            def classify(path: Path) -> bool:
                return path == manifest or original(path)

            for apply in (False, True):
                with self.subTest(apply=apply), mock.patch.object(
                    resolver, "_path_is_link_or_reparse", side_effect=classify
                ):
                    with self.assertRaises(resolver.StandardsError) as caught:
                        resolver.init_workspace(
                            str(workspace), ["go-tools"], ["codex"], str(plugin), False, apply
                        )
                self.assertEqual("INIT_TARGET_CONFLICT", caught.exception.code)
                self.assertFalse(manifest.exists())

    def test_idev_std_alias_maps_only_to_canonical_identity(self) -> None:
        skill = (PLUGIN_ROOT / "skills" / "inhere-load-standards" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("IDEV-STD", skill)
        self.assertIn("inhere-dev-standards", skill)
        self.assertIn("人类可读别名", skill)
        self.assertEqual("inhere-dev-standards", resolver.canonical_standards_identity("IDEV-STD"))
        self.assertEqual("inhere-dev-standards", resolver.canonical_standards_identity("inhere-dev-standards"))

    def test_windows_and_posix_absolute_and_traversal_detection(self) -> None:
        self.assertTrue(resolver._is_absolute_any_platform(r"C:\idev\repo"))
        self.assertTrue(resolver._is_absolute_any_platform("/workspace/repo"))
        for value in ("../outside", r"..\outside", r"D:\outside", "/outside"):
            with self.subTest(value=value), self.assertRaises(resolver.StandardsError):
                resolver._safe_relative(value)

    def test_scoped_alias_resolves_and_unscoped_legacy_id_is_ambiguous(self) -> None:
        validated = resolver.validate_catalog(PLUGIN_ROOT)
        aliases = validated["catalog"]["rule_aliases"]
        self.assertEqual(
            "GR104",
            resolver.resolve_rule_reference(
                "SR104", "legacy:std-go-rules.md", validated["rules"], aliases
            ),
        )
        with self.assertRaises(resolver.StandardsError) as caught:
            resolver.resolve_rule_reference("SR104", None, validated["rules"], aliases)
        self.assertEqual("AMBIGUOUS_LEGACY_RULE_ID", caught.exception.code)

    def test_retired_go_rules_have_no_alias_and_are_no_longer_current(self) -> None:
        # GR105/GR106 moved to a rule pack: their legacy IDs must not resolve to
        # any other core rule, so the aliases are gone rather than retargeted.
        validated = resolver.validate_catalog(PLUGIN_ROOT)
        aliases = validated["catalog"]["rule_aliases"]
        by_legacy = {item["legacy_id"]: item for item in aliases}
        for legacy, current in (("SR105", "GR105"), ("SR106", "GR106")):
            with self.subTest(legacy=legacy):
                self.assertNotIn(legacy, by_legacy)
                self.assertNotIn(current, validated["rules"])
                for ref in (current, legacy):
                    with self.assertRaises(resolver.StandardsError):
                        resolver.resolve_rule_reference(ref, "legacy:std-go-rules.md", validated["rules"], aliases)
        for legacy in ("SR101", "SR102", "SR103", "SR104"):
            self.assertEqual("migrated", by_legacy[legacy]["status"])

    def test_go_structure_rules_are_delivered_for_implement_in_go_tools_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            result = resolver.resolve_workspace(workspace, ["implement"], str(plugin))
            self.assertIn("go", result["modules"])
            text = json.dumps(result, ensure_ascii=False)
            go_rules = (plugin / "references" / "rules-go.md").read_text(encoding="utf-8")
            for rule_id in ("GR107", "GR108", "GR109", "GR110"):
                with self.subTest(rule_id=rule_id):
                    self.assertIn(f"## {rule_id} ", go_rules)
            for rule_id in ("GR105", "GR106"):
                with self.subTest(rule_id=rule_id):
                    self.assertNotIn(f"## {rule_id} ", go_rules)
            self.assertIn("references/rules-go.md", text)
            self.assertEqual(
                {"GR101", "GR102", "GR103", "GR104", "GR107", "GR108", "GR109", "GR110"},
                {rid for rid in resolver.validate_catalog(plugin)["rules"] if rid.startswith("GR")},
            )

    def test_historical_migration_is_not_a_runtime_warning(self) -> None:
        self.assertEqual([], resolver.validate_catalog(PLUGIN_ROOT)["warnings"])

    def test_cli_smoke_current_commands(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            output = workspace / "std-rules.generated.md"
            audit_root = workspace
            commands = [
                ["probe", "--workspace", str(workspace), "--standards-root", str(plugin)],
                ["init", "--workspace", str(workspace), "--profile", "go-tools", "--standards-root", str(plugin)],
                ["skill-shims", "preview", "--scope", "workspace", "--workspace", str(workspace), "--standards-root", str(plugin)],
                ["resolve", "--workspace", str(workspace), "--standards-root", str(plugin), "--task", "explain"],
                ["validate", "--catalog", str(plugin)],
                ["render", "--workspace", str(workspace), "--standards-root", str(plugin), "--task", "explain", "--output", str(output)],
                ["audit", "--root", str(audit_root)],
                ["doctor", "--standards-root", str(plugin)],
            ]
            for command in commands:
                with self.subTest(command=command[0]):
                    completed = subprocess.run(
                        [sys.executable, str(SCRIPT), *command],
                        capture_output=True,
                        text=True,
                        timeout=30,
                        encoding="utf-8",
                        errors="replace",
                    )
                    self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
                    payload = json.loads(completed.stdout)
                    self.assertNotIn("code", payload)

    def test_cli_response_matrix_is_explicit_and_machine_readable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)

            def invoke(*extra: str) -> tuple[subprocess.CompletedProcess[str], dict[str, object]]:
                completed = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPT),
                        "resolve",
                        "--workspace",
                        str(workspace),
                        "--standards-root",
                        str(plugin),
                        "--task",
                        "explain",
                        *extra,
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                )
                return completed, json.loads(completed.stdout)

            default, default_payload = invoke()
            explicit, explicit_payload = invoke("--response", "full")
            self.assertEqual(0, default.returncode, default.stdout + default.stderr)
            self.assertEqual(default_payload, explicit_payload)
            agent, agent_payload = invoke("--response", "agent")
            self.assertEqual(0, agent.returncode, agent.stdout + agent.stderr)
            self.assertEqual("RESOLVED", agent_payload["status"])
            for args in (
                ("--response", "agent", "--format", "text"),
                ("--response", "unknown"),
                ("--response", "verify"),
            ):
                completed, payload = invoke(*args)
                self.assertEqual(2, completed.returncode, completed.stdout + completed.stderr)
                self.assertEqual("SESSION_VERIFICATION_INVALID", payload["code"])

    def test_cli_resolve_accepts_thinking_mode_without_changing_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)

            def invoke(*extra: str) -> tuple[int, dict[str, object]]:
                completed = subprocess.run(
                    [sys.executable, str(SCRIPT), "resolve", "--workspace", str(workspace),
                     "--standards-root", str(plugin), "--task", "explain", *extra],
                    capture_output=True, text=True, encoding="utf-8", check=False,
                )
                return completed.returncode, json.loads(completed.stdout)

            baseline = invoke()
            self.assertEqual(0, baseline[0])
            for mode in ("rigorous", "exploratory"):
                self.assertEqual(baseline, invoke("--thinking-mode", mode))
            verify = invoke("--response", "verify")
            self.assertEqual(verify, invoke("--response", "verify", "--thinking-mode", "rigorous"))

    def test_skill_shim_verify_rejects_attached_source_before_inspecting_target(self) -> None:
        target = Path(PLUGIN_ROOT.anchor) / f"idev-std-shim-target-{uuid.uuid4().hex}" / ".agents" / "skills"
        self.assertFalse(target.exists())
        completed = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "skill-shims",
                "verify",
                "--scope",
                "user",
                "--target",
                str(target),
                "--standards-root",
                str(PLUGIN_ROOT),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            encoding="utf-8",
            errors="replace",
        )
        self.assertNotEqual(0, completed.returncode)
        self.assertEqual("SKILL_SHIM_RUNTIME_REQUIRED", json.loads(completed.stdout)["code"])
        self.assertFalse(target.exists())

    def test_trusted_launcher_does_not_change_resolver_output_contract(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin, workspace = self.isolated_plugin_and_workspace(directory)
            result = resolver.resolve_workspace(workspace, ["explain"], str(plugin))
            self.assertNotIn("entry_mode", result)
            self.assertNotIn("bundle", result)
            self.assertNotIn("launcher", result)
            self.assertEqual("2.0.0", result["standards_version"])


if __name__ == "__main__":
    unittest.main()
