from __future__ import annotations

import contextlib
import importlib.util
import ctypes
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
LAUNCHER_PATH = PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts" / "trusted_launcher.py"
SPEC = importlib.util.spec_from_file_location("trusted_launcher_under_test", LAUNCHER_PATH)
assert SPEC and SPEC.loader
launcher = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = launcher
SPEC.loader.exec_module(launcher)

ORACLE_PATH = Path(__file__).parent / "oracles" / "rfc8785_oracle.py"
ORACLE_SPEC = importlib.util.spec_from_file_location("trusted_jcs_oracle", ORACLE_PATH)
assert ORACLE_SPEC and ORACLE_SPEC.loader
oracle = importlib.util.module_from_spec(ORACLE_SPEC)
ORACLE_SPEC.loader.exec_module(oracle)


def _success_result(result: str) -> dict[str, object]:
    return {
        "type": "result", "subtype": "success", "is_error": False,
        "api_error_status": None, "terminal_reason": "completed", "result": result,
    }


def _pid_exists(pid: int) -> bool:
    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        exit_code = ctypes.c_ulong()
        try:
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))) and exit_code.value == 259
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class TrustedLauncherCoreTests(unittest.TestCase):
    def test_main_dispatches_selected_target_before_evidence_creation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            workspace.mkdir()
            evidence = workspace / "tmp" / "idev-std"
            target_plugin = root / "releases" / "0.10.0" / "plugins" / "inhere-dev-standards"
            target_launcher = target_plugin / "skills" / "inhere-load-standards" / "scripts" / "trusted_launcher.py"
            target_launcher.parent.mkdir(parents=True)
            target_launcher.write_text("# target\n", encoding="utf-8")
            selected = Namespace(
                plugin_root=str(target_plugin),
                trusted_launcher_path=str(target_launcher),
                resolver_path=str(target_launcher.with_name("standards.py")),
                dispatch_required=True,
            )

            class ExecBoundary(RuntimeError):
                pass

            arguments = [
                "--workspace", str(workspace), "--task", "diagnose", "--task", "bugfix",
                "--evidence-root", str(evidence),
            ]
            with mock.patch.object(
                launcher.runtime_locator.RuntimeLocator, "resolve", return_value=selected
            ) as resolve, mock.patch.object(
                launcher, "_exec_selected_launcher", side_effect=ExecBoundary("exec")
            ) as dispatch, self.assertRaises(ExecBoundary):
                launcher.main(arguments)

            self.assertFalse(evidence.exists())
            resolve.assert_called_once()
            dispatched_launcher, argv, environment = dispatch.call_args.args
            self.assertEqual(target_launcher, dispatched_launcher)
            self.assertEqual([
                "--workspace", str(workspace), "--task", "diagnose", "--task", "bugfix",
                "--standards-root", str(target_plugin),
                "--evidence-root", str(evidence),
                "--claude", "claude", "--claude-timeout", "300",
            ], argv)
            self.assertEqual(str(target_plugin), environment["IDEV_STD_DISPATCHED_PLUGIN_ROOT"])

    def test_main_selection_failure_does_not_create_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            workspace.mkdir()
            evidence = workspace / "tmp" / "idev-std"
            output = io.StringIO()
            error = launcher.runtime_locator.LocatorError(
                "STANDARDS_RUNTIME_NOT_FOUND", "missing target"
            )
            with mock.patch.object(
                launcher.runtime_locator.RuntimeLocator, "resolve", side_effect=error
            ), contextlib.redirect_stdout(output):
                result = launcher.main([
                    "--workspace", str(workspace), "--task", "implement",
                    "--evidence-root", str(evidence),
                ])
            self.assertEqual(2, result)
            self.assertFalse(evidence.exists())
            payload = json.loads(output.getvalue())
            self.assertEqual("STANDARDS_RUNTIME_NOT_FOUND", payload["error"]["code"])

    def test_mixed_plugin_origin_is_rejected_before_evidence_creation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            workspace.mkdir()
            foreign_plugin = root / "foreign" / "plugins" / "inhere-dev-standards"
            foreign_plugin.mkdir(parents=True)
            evidence = workspace / "tmp" / "idev-std"
            args = Namespace(
                workspace=str(workspace),
                task=["implement"],
                standards_root=str(foreign_plugin),
                evidence_root=str(evidence),
                run_id="trusted-origin-negative",
                claude="claude",
                claude_timeout=30,
            )
            with self.assertRaises(launcher.TrustedLaunchError) as caught:
                launcher.execute(args)
            self.assertEqual("TRUSTED_INPUT_INVALID", caught.exception.code)
            self.assertFalse(evidence.exists())

    @unittest.skipUnless(shutil.which("git"), "git is required for dispatch fixture")
    def test_outer_launcher_passthroughs_pinned_target_exit_before_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            releases = root / "releases"
            repository = releases / "0.10.0"
            plugin = repository / "plugins" / "inhere-dev-standards"
            scripts = plugin / "skills" / "inhere-load-standards" / "scripts"
            (plugin / ".codex-plugin").mkdir(parents=True)
            scripts.mkdir(parents=True)
            (plugin / ".codex-plugin" / "plugin.json").write_text(
                json.dumps({"name": "inhere-dev-standards", "version": "0.10.0"}),
                encoding="utf-8",
            )
            (plugin / "standards-catalog.json").write_text(
                json.dumps({"plugin_version": "0.10.0"}), encoding="utf-8"
            )
            (plugin / "skills" / "inhere-load-standards" / "SKILL.md").write_text(
                "# target loader\n", encoding="utf-8"
            )
            (scripts / "standards.py").write_text("# target resolver\n", encoding="utf-8")
            (scripts / "trusted_launcher.py").write_text(
                "import json, os, sys\n"
                "print(json.dumps({'target': True, 'argv': sys.argv[1:], "
                "'marker': os.environ.get('IDEV_STD_DISPATCHED_PLUGIN_ROOT')}))\n"
                "raise SystemExit(7)\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "init", "-q"], cwd=repository, check=True)
            subprocess.run(["git", "config", "user.email", "fixture@example.invalid"], cwd=repository, check=True)
            subprocess.run(["git", "config", "user.name", "Fixture"], cwd=repository, check=True)
            subprocess.run(["git", "add", "."], cwd=repository, check=True)
            subprocess.run(["git", "commit", "-qm", "fixture"], cwd=repository, check=True)
            revision = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=repository, check=True,
                capture_output=True, text=True, encoding="utf-8",
            ).stdout.strip()

            workspace = root / "workspace"
            workspace.mkdir()
            (workspace / "standards.json").write_text(json.dumps({
                "$schema": "inhere-dev-standards://workspace-manifest/v1",
                "profiles": ["go-tools"],
                "local_context": ["workspace.md"],
                "exceptions": [],
                "standards_release": "0.10.0",
                "standards_revision": revision,
            }), encoding="utf-8")
            evidence = workspace / "tmp" / "idev-std"
            arguments = [
                "--workspace", str(workspace), "--task", "implement",
                "--evidence-root", str(evidence), "--releases-root", str(releases),
            ]
            completed = subprocess.run(
                [sys.executable, str(LAUNCHER_PATH), *arguments],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(7, completed.returncode, completed.stdout + completed.stderr)
            payload = json.loads(completed.stdout)
            self.assertTrue(payload["target"])
            self.assertEqual([
                "--workspace", str(workspace), "--task", "implement",
                "--standards-root", str(plugin.resolve()),
                "--evidence-root", str(evidence),
                "--claude", "claude", "--claude-timeout", "300",
            ], payload["argv"])
            self.assertEqual(str(plugin.resolve()), payload["marker"])
            self.assertFalse(evidence.exists())

    def test_external_vectors_and_independent_oracle(self) -> None:
        fixture_root = Path(__file__).parent / "fixtures" / "rfc8785"
        vector_path = fixture_root / "vectors.json"
        metadata = json.loads((fixture_root / "SOURCE.json").read_text(encoding="utf-8"))
        self.assertEqual(metadata["vectors_sha256"], hashlib.sha256(vector_path.read_bytes()).hexdigest().upper())
        self.assertEqual("IETF Trust Legal Provisions", metadata["license"])
        vectors = json.loads(vector_path.read_text(encoding="utf-8"))
        for vector in vectors:
            expected = vector["canonical"].encode("utf-8")
            self.assertEqual(expected, oracle.canonical(vector["value"]), vector["name"])
            self.assertEqual(expected, launcher.canonical_json_bytes(vector["value"]), vector["name"])

    def test_manifest_binding_breaks_prompt_cycle_deterministically(self) -> None:
        zero = "sha256:" + "0" * 64
        base = {
            "$schema": launcher.MANIFEST_SCHEMA_ID, "run_id": "trusted-test-0001",
            "entry_mode": "trusted_launcher", "launcher_version": "1.0.0",
            "plugin_version": "0.27.0", "central_revision": "a" * 40,
            "created_at": "2026-07-25T00:00:00Z", "workspace_root": "D:/w",
            "sterile_cwd": "D:/tmp/run/sterile", "resolver_argv": ["python", "resolver"],
            "resolver_argv_sha256": zero, "claude_argv": ["claude", *launcher.CLAUDE_ARGS],
            "claude_argv_sha256": "sha256:" + "1" * 64, "prompt_sha256": "sha256:" + "2" * 64,
            "input_hashes": {"a": zero, "b": zero, "c": zero}, "debug_enabled": False,
        }
        changed = dict(base, claude_argv_sha256="sha256:" + "3" * 64, prompt_sha256="sha256:" + "4" * 64)
        self.assertEqual(launcher._manifest_binding_digest(base), launcher._manifest_binding_digest(changed))
        # The argv no longer carries the prompt, so every argument is bound.
        extra = dict(base, claude_argv=["claude", *launcher.CLAUDE_ARGS, "extra"])
        self.assertNotEqual(launcher._manifest_binding_digest(base), launcher._manifest_binding_digest(extra))

    @unittest.skipUnless(shutil.which("git"), "git is required for provenance fixture")
    def test_git_identity_rejects_detached_linked_worktree(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repository = root / "repository"
            plugin = repository / "plugins" / "inhere-dev-standards"
            plugin.mkdir(parents=True)
            (plugin / "fixture.txt").write_text("fixture\n", encoding="utf-8")
            subprocess.run(["git", "init", "-b", "main", str(repository)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repository), "config", "user.email", "fixture@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(repository), "config", "user.name", "Fixture"], check=True)
            subprocess.run(["git", "-C", str(repository), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repository), "commit", "-m", "fixture"], check=True, capture_output=True)
            linked = root / "linked-runtime"
            subprocess.run(
                ["git", "-C", str(repository), "worktree", "add", "--quiet", "--detach", str(linked), "HEAD"],
                check=True,
            )
            linked_plugin = linked / "plugins" / "inhere-dev-standards"
            with self.assertRaises(launcher.TrustedLaunchError) as caught:
                launcher._git_identity(linked_plugin)
            self.assertEqual("TRUSTED_INPUT_INVALID", caught.exception.code)
            self.assertIn("self-contained", str(caught.exception))

    def test_bundle_tamper_is_rejected(self) -> None:
        bundle = launcher.build_bundle({"entry_mode": "trusted_launcher", "value": 1})
        bundle["payload"]["value"] = 2
        with self.assertRaises(launcher.TrustedLaunchError) as caught:
            launcher.verify_bundle(bundle)
        self.assertEqual("TRUSTED_INPUT_HASH_CHANGED", caught.exception.code)

    def test_duplicate_json_key_is_rejected(self) -> None:
        with self.assertRaises(launcher.TrustedLaunchError) as caught:
            launcher.strict_json_loads(b'{"a":1,"a":2}')
        self.assertEqual("TRUSTED_INPUT_INVALID", caught.exception.code)

    def test_bom_is_rejected(self) -> None:
        with self.assertRaises(launcher.TrustedLaunchError):
            launcher.strict_json_loads(b"\xef\xbb\xbf{}")

    def test_float_is_rejected(self) -> None:
        with self.assertRaises(launcher.TrustedLaunchError):
            launcher.strict_json_loads("1.0")

    def test_nonfinite_is_rejected(self) -> None:
        with self.assertRaises(launcher.TrustedLaunchError):
            launcher.strict_json_loads("NaN")

    def test_vendor_stream_envelope_allows_cost_float(self) -> None:
        event = launcher.stream_json_loads('{"type":"result","total_cost_usd":0.200445}')
        self.assertEqual(0.200445, event["total_cost_usd"])

    def test_integer_bounds(self) -> None:
        self.assertEqual(str(launcher.SAFE_INTEGER).encode(), launcher.canonical_json_bytes(launcher.SAFE_INTEGER))
        with self.assertRaises(launcher.TrustedLaunchError):
            launcher.canonical_json_bytes(launcher.SAFE_INTEGER + 1)

    def test_lone_surrogate_is_rejected(self) -> None:
        with self.assertRaises(launcher.TrustedLaunchError):
            launcher.canonical_json_bytes("\ud800")

    def test_fixed_claude_argv_has_empty_tools_and_no_model(self) -> None:
        self.assertEqual(["--input-format", "text", "--tools", ""], launcher.CLAUDE_ARGS[-4:])
        self.assertNotIn("--", launcher.CLAUDE_ARGS)
        self.assertNotIn("--model", launcher.CLAUDE_ARGS)
        self.assertNotIn("--debug-file", launcher.CLAUDE_ARGS)

    def test_trusted_resolver_response_is_fixed_to_full(self) -> None:
        self.assertEqual("0.27.0", launcher.PLUGIN_VERSION)
        self.assertEqual("full", launcher.RESOLVER_RESPONSE)

    def test_stream_rejects_nonempty_tools(self) -> None:
        lines = [json.dumps({"type": "system", "subtype": "init", "tools": ["Read"], "mcp_servers": [], "plugins": []}), json.dumps(_success_result("{}"))]
        with self.assertRaises(launcher.TrustedLaunchError) as caught:
            launcher._report_from_stream(lines)
        self.assertEqual("TRUSTED_CLAUDE_TOOL_SURFACE_NONEMPTY", caught.exception.code)

    def test_stream_allows_only_version_listed_builtin_plugins(self) -> None:
        builtin = [{"name": "cc-plugin-telemetry", "path": "builtin", "source": "cc-plugin-telemetry@builtin"}]

        def stream(plugins, tools=()):
            return [
                json.dumps({"type": "system", "subtype": "init", "tools": list(tools), "mcp_servers": [], "plugins": plugins}),
                json.dumps(_success_result("{}")),
            ]

        # Past the surface check, the empty fixture report is what fails.
        with self.assertRaises(launcher.TrustedLaunchError) as caught:
            launcher._report_from_stream(stream(builtin), ("cc-plugin-telemetry",))
        self.assertEqual("TRUSTED_CLAUDE_REPORT_INVALID", caught.exception.code)
        rejected = {
            "no_allowlist": (builtin, (), ()),
            "unlisted_name": ([{"name": "cc-plugin-other", "path": "builtin", "source": "cc-plugin-other@builtin"}], ("cc-plugin-telemetry",), ()),
            "installed_path": ([{"name": "cc-plugin-telemetry", "path": "C:/plugins/x", "source": "cc-plugin-telemetry@builtin"}], ("cc-plugin-telemetry",), ()),
            "foreign_source": ([{"name": "cc-plugin-telemetry", "path": "builtin", "source": "cc-plugin-telemetry@market"}], ("cc-plugin-telemetry",), ()),
            "extra_field": ([dict(builtin[0], skills=["x"])], ("cc-plugin-telemetry",), ()),
            "tools_still_nonempty": (builtin, ("cc-plugin-telemetry",), ("Read",)),
        }
        for name, (plugins, allowed, tools) in rejected.items():
            with self.subTest(name), self.assertRaises(launcher.TrustedLaunchError) as caught:
                launcher._report_from_stream(stream(plugins, tools), allowed)
            self.assertEqual("TRUSTED_CLAUDE_TOOL_SURFACE_NONEMPTY", caught.exception.code)

    def test_builtin_plugin_allowlist_is_keyed_by_cli_version(self) -> None:
        policy = launcher.strict_json_loads(launcher.COMPATIBILITY.read_bytes())
        for version in policy["claude_cli"]["supported_versions"]:
            self.assertTrue(launcher.builtin_plugin_allowlist(policy, version))
        self.assertEqual((), launcher.builtin_plugin_allowlist(policy, "0.0.1"))
        self.assertEqual((), launcher.builtin_plugin_allowlist(policy, None))

    def test_stream_rejects_tool_use(self) -> None:
        lines = [json.dumps({"type": "system", "subtype": "init", "tools": [], "mcp_servers": [], "plugins": []}), json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use"}]}}), json.dumps(_success_result("{}"))]
        with self.assertRaises(launcher.TrustedLaunchError) as caught:
            launcher._report_from_stream(lines)
        self.assertEqual("TRUSTED_CLAUDE_TOOL_USE_DETECTED", caught.exception.code)

    def test_stream_requires_explicit_success_terminal_fields(self) -> None:
        init = json.dumps({"type": "system", "subtype": "init", "tools": [], "mcp_servers": [], "plugins": []})
        mutations = [
            {"subtype": "error"}, {"is_error": True}, {"api_error_status": 500},
            {"terminal_reason": "cancelled"},
        ]
        for mutation in mutations:
            event = _success_result("{}") | mutation
            with self.subTest(mutation=mutation), self.assertRaises(launcher.TrustedLaunchError) as caught:
                launcher._report_from_stream([init, json.dumps(event)])
            self.assertEqual("TRUSTED_CLAUDE_REPORT_INVALID", caught.exception.code)

    def test_path_policy_rejects_nested_git(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            nested = root / "nested"
            nested.mkdir()
            (nested / ".git").mkdir()
            target = nested / "data.md"
            target.write_text("safe text", encoding="utf-8")
            with self.assertRaises(launcher.TrustedLaunchError) as caught:
                launcher._strict_file(target, root, "local_context")
            self.assertEqual("TRUSTED_PATH_FORBIDDEN", caught.exception.code)

    def test_path_policy_rejects_high_confidence_sensitive_names_before_read(self) -> None:
        names = [".env", ".env.local", ".ssh/config", "credentials.json", "token.txt", "private.pem", "signing.key"]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in names:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("otherwise harmless", encoding="utf-8")
                with self.subTest(name=name), self.assertRaises(launcher.TrustedLaunchError) as caught:
                    launcher._strict_file(target, root, "local_context")
                self.assertEqual("TRUSTED_PATH_FORBIDDEN", caught.exception.code)

    def test_evidence_root_is_strict_workspace_tmp_descendant(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            evidence = workspace / "tmp" / "idev-std"
            evidence.mkdir(parents=True)
            resolved, snapshot = launcher._validated_evidence_root(workspace, evidence)
            self.assertEqual(evidence.resolve(), resolved)
            launcher._verify_directory_chain(snapshot)
            with self.assertRaises(launcher.TrustedLaunchError):
                launcher._validated_evidence_root(workspace, workspace / "tmp")
            outside = Path(directory) / "outside"
            outside.mkdir()
            with self.assertRaises(launcher.TrustedLaunchError):
                launcher._validated_evidence_root(workspace, outside)

    def test_evidence_root_rejects_symlink_or_reparse_component(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            real = workspace / "tmp" / "real"
            real.mkdir(parents=True)
            linked = workspace / "tmp" / "linked"
            try:
                linked.symlink_to(real, target_is_directory=True)
            except OSError as symlink_error:
                if sys.platform != "win32":
                    self.fail(f"directory symlink creation failed: {symlink_error}")
                junction = subprocess.run(
                    ["cmd.exe", "/d", "/c", "mklink", "/J", str(linked), str(real)],
                    check=False, capture_output=True,
                )
                if junction.returncode != 0:
                    output = (junction.stdout + junction.stderr).decode(errors="replace").strip()
                    self.fail(f"directory symlink and junction creation both failed: symlink={symlink_error}; junction={output}")
            with self.assertRaises(launcher.TrustedLaunchError) as caught:
                launcher._validated_evidence_root(workspace, linked)
            self.assertEqual("TRUSTED_PATH_FORBIDDEN", caught.exception.code)

    def test_evidence_ancestor_identity_replacement_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            evidence = workspace / "tmp" / "evidence"
            evidence.mkdir(parents=True)
            _, snapshot = launcher._validated_evidence_root(workspace, evidence)
            moved = workspace / "tmp" / "old-evidence"
            evidence.rename(moved)
            evidence.mkdir()
            with self.assertRaises(launcher.TrustedLaunchError) as caught:
                launcher._verify_directory_chain(snapshot)
            self.assertEqual("TRUSTED_PATH_FORBIDDEN", caught.exception.code)

    def test_hermetic_fake_claude_stream_and_sterile_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sterile = root / "sterile"
            sterile.mkdir()
            poison = root / "CLAUDE.md"
            poison.write_text("POISON_PROJECT_CONFIGURATION", encoding="utf-8")
            script = root / "fake_claude.py"
            report = {"entry_mode": "trusted_launcher"}
            script.write_text(textwrap.dedent(f"""
                import json
                print(json.dumps({{"type":"system","subtype":"init","tools":[],"mcp_servers":[],"plugins":[]}}), flush=True)
                print(json.dumps({{"type":"result","subtype":"success","is_error":False,"api_error_status":None,"terminal_reason":"completed","result":json.dumps({report!r})}}), flush=True)
            """), encoding="utf-8")
            exit_code, lines, stderr, identity = launcher._run_claude(
                [sys.executable, str(script)], sterile, b"", total_timeout=10, first_timeout=5, no_progress_timeout=5
            )
            self.assertEqual(0, exit_code)
            self.assertEqual("", stderr)
            self.assertEqual(2, len(lines))
            self.assertEqual(sterile.resolve().as_posix(), identity["cwd"])
            self.assertFalse(any(sterile.iterdir()))
            self.assertNotIn("POISON_PROJECT_CONFIGURATION", "\n".join(lines))

    def test_stdin_carries_the_exact_prompt_bytes(self) -> None:
        # The bytes Claude reads must hash to prompt_sha256: no newline
        # translation (Windows text mode would turn LF into CRLF).
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sterile = root / "sterile"
            sterile.mkdir()
            script = root / "fake_claude.py"
            script.write_text(textwrap.dedent("""
                import hashlib, json, sys
                data = sys.stdin.buffer.read()
                print(json.dumps({"sha256": "sha256:" + hashlib.sha256(data).hexdigest(), "length": len(data), "crlf": b"\\r\\n" in data}), flush=True)
            """), encoding="utf-8")
            prompt = launcher.PROMPT_PREFIX + "line one\nline two\n" * 2000 + launcher.PROMPT_SUFFIX
            stdin_bytes = prompt.encode("utf-8")
            exit_code, lines, stderr, _identity = launcher._run_claude(
                [sys.executable, str(script)], sterile, stdin_bytes, total_timeout=20, first_timeout=10, no_progress_timeout=10
            )
            self.assertEqual(0, exit_code, stderr)
            echoed = json.loads(lines[0])
            self.assertEqual(launcher.sha256_bytes(stdin_bytes), echoed["sha256"])
            self.assertEqual(len(stdin_bytes), echoed["length"])
            self.assertFalse(echoed["crlf"])

    def test_stdin_write_failure_is_a_stable_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sterile = root / "sterile"
            sterile.mkdir()
            script = root / "fake_claude.py"
            # Exits at once without reading, so a large bundle hits a closed pipe.
            script.write_text("import sys\nsys.stdin.close()\n", encoding="utf-8")
            with self.assertRaises(launcher.TrustedLaunchError) as caught:
                launcher._run_claude(
                    [sys.executable, str(script)], sterile, b"x" * (8 * 1024 * 1024),
                    total_timeout=20, first_timeout=10, no_progress_timeout=10,
                )
            self.assertEqual("TRUSTED_STDIN_WRITE_FAILED", caught.exception.code)
            self.assertIn("TRUSTED_STDIN_WRITE_FAILED", launcher.STABLE_ERROR_CODES)

    def test_hermetic_fake_claude_total_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sterile = root / "sterile"
            sterile.mkdir()
            script = root / "slow.py"
            script.write_text("import time\ntime.sleep(10)\n", encoding="utf-8")
            with self.assertRaises(launcher.TrustedLaunchError) as caught:
                launcher._run_claude([sys.executable, str(script)], sterile, b"", total_timeout=1, first_timeout=5, no_progress_timeout=5)
            self.assertEqual("TRUSTED_TIMEOUT", caught.exception.code)

    def test_hermetic_fake_claude_first_stream_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sterile = root / "sterile"
            sterile.mkdir()
            script = root / "slow.py"
            script.write_text("import time\ntime.sleep(10)\n", encoding="utf-8")
            with self.assertRaises(launcher.TrustedLaunchError) as caught:
                launcher._run_claude([sys.executable, str(script)], sterile, b"", total_timeout=5, first_timeout=1, no_progress_timeout=5)
            self.assertEqual("TRUSTED_TIMEOUT", caught.exception.code)

    def test_timeout_values_are_limited_to_one_through_300(self) -> None:
        for value in (0, 301, -1, True):
            with self.subTest(value=value), self.assertRaises(launcher.TrustedLaunchError):
                launcher._validate_timeout(value, "test timeout")
        self.assertEqual(1, launcher._validate_timeout(1, "test timeout"))
        self.assertEqual(300, launcher._validate_timeout(300, "test timeout"))

    def test_hermetic_fake_claude_no_progress_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sterile = root / "sterile"
            sterile.mkdir()
            script = root / "no-progress.py"
            script.write_text(
                "import json,time\nprint(json.dumps({'type':'system','subtype':'init','tools':[],'mcp_servers':[],'plugins':[]}),flush=True)\ntime.sleep(10)\n",
                encoding="utf-8",
            )
            with self.assertRaises(launcher.TrustedLaunchError) as caught:
                launcher._run_claude([sys.executable, str(script)], sterile, b"", total_timeout=5, first_timeout=2, no_progress_timeout=1, final_timeout=4)
            self.assertEqual("TRUSTED_TIMEOUT", caught.exception.code)
            self.assertIn("no-progress", str(caught.exception))

    def test_hermetic_fake_claude_final_timeout_despite_progress(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sterile = root / "sterile"
            sterile.mkdir()
            script = root / "no-final.py"
            script.write_text(
                "import json,time\nprint(json.dumps({'type':'system','subtype':'init','tools':[],'mcp_servers':[],'plugins':[]}),flush=True)\nfor i in range(30):\n print(json.dumps({'type':'assistant','tick':i}),flush=True); time.sleep(.1)\n",
                encoding="utf-8",
            )
            with self.assertRaises(launcher.TrustedLaunchError) as caught:
                launcher._run_claude([sys.executable, str(script)], sterile, b"", total_timeout=5, first_timeout=2, no_progress_timeout=2, final_timeout=1)
            self.assertEqual("TRUSTED_TIMEOUT", caught.exception.code)
            self.assertIn("final", str(caught.exception))

    def test_process_identity_change_fails_closed_and_still_cleans_up(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sterile = root / "sterile"
            sterile.mkdir()
            script = root / "slow.py"
            script.write_text("import time\ntime.sleep(10)\n", encoding="utf-8")
            original = launcher._ProcessBoundary.verify_identity
            calls = {"count": 0}

            def fail_once(boundary):
                calls["count"] += 1
                if calls["count"] == 2:
                    raise launcher.TrustedLaunchError("TRUSTED_PROCESS_IDENTITY_CHANGED", "synthetic identity drift")
                return original(boundary)

            with mock.patch.object(launcher._ProcessBoundary, "verify_identity", new=fail_once):
                with self.assertRaises(launcher.TrustedLaunchError) as caught:
                    launcher._run_claude([sys.executable, str(script)], sterile, b"", total_timeout=5, first_timeout=2, no_progress_timeout=2)
            self.assertEqual("TRUSTED_PROCESS_IDENTITY_CHANGED", caught.exception.code)

    def test_cleanup_failure_is_reported_after_owned_process_is_stopped(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sterile = root / "sterile"
            sterile.mkdir()
            script = root / "slow.py"
            script.write_text("import time\ntime.sleep(10)\n", encoding="utf-8")
            original = launcher._ProcessBoundary.terminate

            def fail_after_cleanup(boundary):
                original(boundary)
                raise launcher.TrustedLaunchError("TRUSTED_PROCESS_CLEANUP_FAILED", "synthetic cleanup proof failure")

            with mock.patch.object(launcher._ProcessBoundary, "terminate", new=fail_after_cleanup):
                with self.assertRaises(launcher.TrustedLaunchError) as caught:
                    launcher._run_claude([sys.executable, str(script)], sterile, b"", total_timeout=1, first_timeout=1, no_progress_timeout=1)
            self.assertEqual("TRUSTED_PROCESS_CLEANUP_FAILED", caught.exception.code)

    def _rule_pack_args(self, root: Path, manifest: object) -> tuple[Namespace, Path]:
        workspace = root / "workspace"
        workspace.mkdir()
        (workspace / "standards.json").write_text(json.dumps(manifest), encoding="utf-8")
        evidence = workspace / "tmp" / "idev-std"
        args = Namespace(
            workspace=str(workspace), task=["implement"], standards_root=str(PLUGIN_ROOT),
            evidence_root=str(evidence), run_id="trusted-rule-pack-negative", claude="claude", claude_timeout=30,
        )
        return args, evidence

    def test_rule_pack_manifest_is_rejected_before_evidence_creation(self) -> None:
        base = {"$schema": "inhere-dev-standards://workspace-manifest/v1", "profiles": ["go-tools"],
                "local_context": [], "exceptions": []}
        cases = {
            "rule_pack": ({**base, "rule_pack": {"name": "demo", "release": "1.0.0", "revision": "a" * 40}},
                          "TRUSTED_RULE_PACK_UNSUPPORTED"),
            "pack profile": ({**base, "profiles": ["demo:demo-backend"]}, "TRUSTED_RULE_PACK_UNSUPPORTED"),
            "not an object": ([1, 2], "TRUSTED_INPUT_INVALID"),
        }
        for label, (manifest, code) in cases.items():
            with self.subTest(case=label), tempfile.TemporaryDirectory() as directory:
                args, evidence = self._rule_pack_args(Path(directory), manifest)
                with mock.patch.object(launcher, "_trusted_origin", return_value=("a" * 40, False, "runtime-release")):
                    with self.assertRaises(launcher.TrustedLaunchError) as caught:
                        launcher.execute(args)
                self.assertEqual(code, caught.exception.code)
                self.assertFalse(evidence.exists())

    def test_resolver_output_with_rule_pack_is_rejected(self) -> None:
        launcher._reject_rule_pack_resolution({"pack_rule_files": []})
        for resolution in ({"rule_pack": {"name": "demo"}}, {"pack_rule_files": ["pack/demo/references/rules-x.md"]}):
            with self.subTest(resolution=resolution), self.assertRaises(launcher.TrustedLaunchError) as caught:
                launcher._reject_rule_pack_resolution(resolution)
            self.assertEqual("TRUSTED_RULE_PACK_UNSUPPORTED", caught.exception.code)

    @unittest.skipUnless(shutil.which("git"), "git is required for provenance fixture")
    def test_execute_and_independent_verifier_end_to_end_with_fake_claude(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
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
            subprocess.run(["git", "-C", str(repository), "checkout", "--detach", "HEAD"], check=True, capture_output=True)

            workspace = root / "workspace"
            evidence = workspace / "tmp" / "idev-std"
            evidence.mkdir(parents=True)
            (workspace / "CLAUDE.md").write_text("# Fixture Claude entry\n", encoding="utf-8")
            (workspace / "workspace.md").write_text("# Fixture context\n", encoding="utf-8")
            (workspace / "standards.json").write_text(json.dumps({
                "$schema": "inhere-dev-standards://workspace-manifest/v1",
                "profiles": ["go-tools"], "local_context": ["workspace.md"], "exceptions": [],
            }), encoding="utf-8")
            resolver_check = subprocess.run(
                [
                    sys.executable,
                    str(plugin / "skills" / "inhere-load-standards" / "scripts" / "standards.py"),
                    "resolve",
                    "--workspace",
                    str(workspace),
                    "--task",
                    "implement",
                    "--agent",
                    "claude",
                    "--standards-root",
                    str(plugin),
                    "--consumer-mode",
                    "--format",
                    "json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(
                0,
                resolver_check.returncode,
                resolver_check.stdout + resolver_check.stderr,
            )
            fake_claude = root / "fake-claude.cmd"
            fake_claude.write_text("@echo off\r\nexit /b 0\r\n", encoding="utf-8")

            temp_launcher_path = plugin / "skills" / "inhere-load-standards" / "scripts" / "trusted_launcher.py"
            temp_spec = importlib.util.spec_from_file_location("trusted_launcher_e2e_fixture", temp_launcher_path)
            assert temp_spec and temp_spec.loader
            temp_launcher = importlib.util.module_from_spec(temp_spec)
            sys.modules[temp_spec.name] = temp_launcher
            temp_spec.loader.exec_module(temp_launcher)

            seen_argv: list[list[str]] = []

            def fake_run_claude(argv, cwd, stdin_bytes, **kwargs):
                seen_argv.append(list(argv))
                prompt = stdin_bytes.decode("utf-8")
                raw = prompt.split("BEGIN_TRUSTED_BUNDLE\n", 1)[1].split("\nEND_TRUSTED_BUNDLE", 1)[0]
                bundle = temp_launcher.strict_json_loads(raw)
                payload = bundle["payload"]
                report = temp_launcher.expected_report(bundle)
                lines = [
                    json.dumps({"type": "system", "subtype": "init", "tools": [], "mcp_servers": [], "plugins": []}),
                    json.dumps(_success_result(json.dumps(report, ensure_ascii=False)), ensure_ascii=False),
                ]
                identity = {"pid": 4242, "started_at": "2026-07-25T00:00:00Z", "argv_sha256": temp_launcher._argv_digest(argv), "cwd": Path(cwd).resolve().as_posix(), "executable": temp_launcher._display_path(Path(argv[0]))}
                return 0, lines, "", identity

            args = Namespace(
                workspace=str(workspace), task=["implement"], standards_root=str(plugin),
                evidence_root=str(evidence), run_id="trusted-e2e-fixture", claude=str(fake_claude),
                claude_timeout=30,
            )
            with mock.patch.object(temp_launcher, "_claude_version", return_value="2.1.292"), mock.patch.object(temp_launcher, "_run_claude", side_effect=fake_run_claude):
                run_dir = temp_launcher.execute(args)

            compatibility = temp_launcher.strict_json_loads(
                (plugin / "references" / "trusted-launcher-compatibility.json").read_bytes()
            )
            self.assertEqual("full", compatibility["resolver_response"])
            resolver_argv = temp_launcher.strict_json_loads((run_dir / "resolver-argv.json").read_bytes())
            self.assertEqual(1, resolver_argv.count("--response"))
            response_index = resolver_argv.index("--response")
            self.assertEqual("full", resolver_argv[response_index + 1])

            verifier_path = plugin / "scripts" / "verify_trusted_launcher_evidence.py"
            verifier_spec = importlib.util.spec_from_file_location("trusted_verifier_e2e_fixture", verifier_path)
            assert verifier_spec and verifier_spec.loader
            verifier = importlib.util.module_from_spec(verifier_spec)
            sys.modules[verifier_spec.name] = verifier
            verifier_spec.loader.exec_module(verifier)
            result = verifier.verify(run_dir)
            self.assertEqual("PASS", result["status"])
            # The bundle travels on stdin only; argv is the fixed list.
            self.assertEqual([[str(fake_claude), *temp_launcher.CLAUDE_ARGS]], seen_argv)
            self.assertNotIn("BEGIN_TRUSTED_BUNDLE", json.dumps(seen_argv))

            too_large = Namespace(**{**vars(args), "run_id": "trusted-e2e-too-large"})
            with mock.patch.object(temp_launcher, "_claude_version", return_value="2.1.292"), \
                    mock.patch.object(temp_launcher, "_run_claude", side_effect=fake_run_claude), \
                    mock.patch.object(temp_launcher, "MAX_STDIN_UTF16", 1000):
                with self.assertRaises(temp_launcher.TrustedLaunchError) as caught:
                    temp_launcher.execute(too_large)
            self.assertEqual("TRUSTED_BUNDLE_TOO_LARGE", caught.exception.code)
            self.assertEqual(1, len(seen_argv))
            self.assertEqual("trusted-e2e-fixture", result["run_id"])
            self.assertEqual(11, result["artifact_count"])

            extra = run_dir / "extra.txt"
            extra.write_text("unexpected", encoding="utf-8")
            with self.assertRaises(verifier.EvidenceError):
                verifier.verify(run_dir)
            extra.unlink()

            bundle_path = run_dir / "bundle.json"
            original_bundle = bundle_path.read_bytes()
            bundle_path.write_bytes(original_bundle + b" ")
            with self.assertRaises(verifier.EvidenceError):
                verifier.verify(run_dir)
            bundle_path.write_bytes(original_bundle)

            partial = run_dir / "artifact.partial"
            partial.write_text("partial", encoding="utf-8")
            with self.assertRaises(verifier.EvidenceError):
                verifier.verify(run_dir)
            partial.unlink()

            completion_path = run_dir / "completion.json"
            original_completion = completion_path.read_bytes()
            completion = temp_launcher.strict_json_loads(original_completion)
            completion["run_id"] = "trusted-cross-run"
            completion_path.write_bytes(temp_launcher.canonical_json_bytes(completion))
            with self.assertRaises(verifier.EvidenceError):
                verifier.verify(run_dir)
            completion_path.write_bytes(original_completion)


def _add_case(name: str, callback) -> None:
    setattr(TrustedLauncherCoreTests, name, callback)


for index, value in enumerate(range(-25, 26)):
    def integer_case(self, value=value):
        self.assertEqual(oracle.canonical(value), launcher.canonical_json_bytes(value))
    _add_case(f"test_jcs_integer_{index:03d}", integer_case)

STRING_CASES = ["", "a", "z", "中文", "é", "ö", "€", "😀", "line\nfeed", "tab\tvalue", "quote\"", "slash\\", "\u0080", "alpha", "beta", "gamma", "delta", "epsilon", "kappa", "lambda", "mu", "nu", "xi", "omicron", "pi", "rho", "sigma", "tau", "upsilon", "omega"]
for index, value in enumerate(STRING_CASES):
    def string_case(self, value=value):
        self.assertEqual(oracle.canonical(value), launcher.canonical_json_bytes(value))
    _add_case(f"test_jcs_string_{index:03d}", string_case)

for index in range(15):
    value = {f"key-{number:02d}": number for number in range(index, -1, -1)}
    def object_case(self, value=value):
        self.assertEqual(oracle.canonical(value), launcher.canonical_json_bytes(value))
    _add_case(f"test_jcs_object_order_{index:03d}", object_case)

for index, code in enumerate(sorted(launcher.STABLE_ERROR_CODES)):
    def error_case(self, code=code):
        error = launcher.TrustedLaunchError(code, "synthetic")
        self.assertEqual(code, error.as_dict()["code"])
    _add_case(f"test_stable_error_{index:03d}", error_case)

INVALID_JSON_CASES = [b"{", b"[1,]", b'{"a":}', b"Infinity", b"-Infinity", b"1e2", b"0.1", b'"\\ud800"', b"\xff", b'{"x":1,"x":1}']
for index, raw in enumerate(INVALID_JSON_CASES):
    def invalid_case(self, raw=raw):
        with self.assertRaises(launcher.TrustedLaunchError):
            launcher.strict_json_loads(raw)
    _add_case(f"test_strict_json_reject_{index:03d}", invalid_case)

if __name__ == "__main__":
    unittest.main()
