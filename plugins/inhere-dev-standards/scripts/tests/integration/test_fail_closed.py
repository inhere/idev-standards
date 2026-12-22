from __future__ import annotations

import os
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path

from ._support import (
    FIXTURES,
    PLUGIN_ROOT,
    commit_clean_baseline,
    error_code,
    isolated_copy,
    run_resolver,
)


class FailClosedIntegrationTests(unittest.TestCase):
    def assert_failure(self, expected: str, **kwargs: object) -> dict[str, object]:
        code, payload = run_resolver("resolve", **kwargs)
        self.assertNotEqual(0, code, payload)
        self.assertEqual(expected, error_code(payload), payload)
        return payload

    def test_unbound_workspace_delivers_the_baseline(self) -> None:
        # Once this repository is itself bound, any in-tree fixture inherits the
        # repository-level standards.json, so an unbound fixture has to live
        # outside the tree. A confirmed-missing root-level path performs no
        # writes while still exercising the complete ancestor search.
        with isolated_copy(PLUGIN_ROOT, "unbound-baseline-plugin", clean_git=True) as plugin, \
                tempfile.TemporaryDirectory(prefix="idev-std-unbound-") as directory:
            workspace = Path(directory)
            self.assertFalse((workspace / "standards.json").exists())
            code, payload = run_resolver(
                "resolve", workspace=workspace, standards_root=plugin,
                task="implement", agent="codex",
            )
            self.assertEqual(0, code, payload)
            self.assertEqual("UNBOUND", payload["binding_status"])
            self.assertEqual(["baseline"], payload["task_classes"])
            self.assertEqual([], payload["profiles"])
            self.assertEqual([], payload["local_context_files"])
            self.assertEqual([], payload["required_skill_files"])
            self.assertIn("router-gates", payload["modules"])
            for detail in ("ai-collaboration-detail", "development-commit",
                           "development-build", "ai-interaction-detail", "security"):
                self.assertNotIn(detail, payload["modules"])
            self.assertTrue(any(item.startswith("BASELINE_ONLY") for item in payload["warnings"]),
                            payload["warnings"])

    def test_unbound_verify_still_requires_its_expected_inputs(self) -> None:
        workspace = Path(PLUGIN_ROOT.anchor) / f"idev-std-unbound-{uuid.uuid4().hex}"
        with isolated_copy(PLUGIN_ROOT, "unbound-verify-plugin", clean_git=True) as plugin:
            self.assert_failure(
                "SESSION_VERIFICATION_INVALID",
                workspace=workspace, standards_root=plugin, task="implement",
                agent="codex", extra=("--response", "verify"),
            )

    def test_managed_marker_without_manifest_still_fails_closed(self) -> None:
        # A managed block with no standards.json is a damaged binding, not an
        # unbound directory, and must never reach the baseline branch.
        with isolated_copy(PLUGIN_ROOT, "marker-residue-plugin", clean_git=True) as plugin:
            with tempfile.TemporaryDirectory(prefix="idev-std-marker-") as directory:
                workspace = Path(directory)
                (workspace / "CLAUDE.md").write_text(
                    "<!-- BEGIN INHERE DEV STANDARDS v:1 -->\nx\n<!-- END INHERE DEV STANDARDS -->\n",
                    encoding="utf-8",
                )
                self.assert_failure(
                    "WORKSPACE_BINDING_BROKEN",
                    workspace=workspace, standards_root=plugin, task="implement", agent="codex",
                )

    def test_unreadable_managed_entry_fails_closed(self) -> None:
        # An entry we cannot read must not look like an absent one.
        if os.name == "nt":
            self.skipTest("POSIX chmod(0o000) does not make files unreadable on Windows")
        if os.geteuid() == 0:
            self.skipTest("root bypasses the permission bits this case relies on")
        with isolated_copy(PLUGIN_ROOT, "locked-marker-plugin", clean_git=True) as plugin:
            with tempfile.TemporaryDirectory(prefix="idev-std-locked-") as directory:
                workspace = Path(directory)
                entry = workspace / "CLAUDE.md"
                entry.write_text(
                    "<!-- BEGIN INHERE DEV STANDARDS v:1 -->\nx\n<!-- END INHERE DEV STANDARDS -->\n",
                    encoding="utf-8",
                )
                entry.chmod(0o000)
                try:
                    self.assert_failure(
                        "WORKSPACE_BINDING_BROKEN",
                        workspace=workspace, standards_root=plugin, task="implement", agent="codex",
                    )
                finally:
                    entry.chmod(0o644)

    def test_missing_central_root_fails_closed(self) -> None:
        missing = PLUGIN_ROOT.parent / "definitely-missing-standards-root"
        self.assertFalse(missing.exists())
        self.assert_failure(
            "STANDARDS_ROOT_MISSING",
            workspace=FIXTURES / "go-tools",
            standards_root=missing,
            task="implement",
            agent="claude",
        )

    def test_required_skill_missing_fails_closed(self) -> None:
        with isolated_copy(PLUGIN_ROOT, "missing-skill") as plugin:
            skill = plugin / "skills" / "inhere-doc-workflow"
            self.assertTrue(skill.is_dir())
            shutil.rmtree(skill)
            commit_clean_baseline(plugin)
            self.assert_failure(
                "REQUIRED_SKILL_MISSING",
                workspace=FIXTURES / "go-tools",
                standards_root=plugin,
                task="design",
                agent="codex",
            )
            self.assert_failure(
                "REQUIRED_SKILL_MISSING",
                workspace=FIXTURES / "go-tools",
                standards_root=plugin,
                task="design",
                agent="codex",
                extra=("--response", "agent"),
            )

    def test_expired_exception_warns_readonly_and_blocks_mutation(self) -> None:
        workspace = FIXTURES / "expired-exception"
        with isolated_copy(PLUGIN_ROOT, "expired-exception", clean_git=True) as plugin:
            code, payload = run_resolver(
                "resolve", workspace=workspace, standards_root=plugin, task="test", agent="claude"
            )
            self.assertEqual(0, code, payload)
            warnings = payload.get("warnings", [])
            warning_codes = {item.get("code") for item in warnings if isinstance(item, dict)}
            warning_text = "\n".join(item for item in warnings if isinstance(item, str)).lower()
            self.assertTrue(
                warning_codes.intersection({"EXCEPTION_NOT_APPLICABLE", "EXCEPTION_EXPIRED"})
                or "expired exception" in warning_text,
                payload,
            )
            code, agent_payload = run_resolver(
                "resolve",
                workspace=workspace,
                standards_root=plugin,
                task="test",
                agent="claude",
                extra=("--response", "agent"),
            )
            self.assertEqual(0, code, agent_payload)
            self.assertEqual(
                [{
                    "rule_id": "SR1204",
                    "excluded_scopes": ["generated/**"],
                    "parameters": {},
                    "applied_exception_ids": ["expired-generated-scope"],
                }],
                agent_payload["effective_rule_overlays"],
            )
            self.assert_failure(
                "EXCEPTION_NOT_APPLICABLE",
                workspace=workspace,
                standards_root=plugin,
                task="implement",
                agent="codex",
            )


if __name__ == "__main__":
    unittest.main()
