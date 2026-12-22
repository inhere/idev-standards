from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import copy
from pathlib import Path

from integration._support import create_plan_candidate, substitute_plan_candidate


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = PLUGIN_ROOT.parents[1]
PLAN_CANDIDATE = create_plan_candidate()
SCRIPT = PLUGIN_ROOT / "skills/inhere-run-supmode/scripts/validate_preflight.py"
SPEC = importlib.util.spec_from_file_location("supmode_preflight_validator", SCRIPT)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def load_preparation_fixture() -> dict[str, object]:
    text = (
        PLUGIN_ROOT / "scripts/tests/fixtures/planning-reliability/preparation-cases.json"
    ).read_text(encoding="utf-8")
    return json.loads(substitute_plan_candidate(text, PLAN_CANDIDATE))


def artifact(context: str, guidance: str) -> str:
    return f"""# SUPMODE plan checking

- Outcome: PASS
- Current explicit execution request: true
- Approval evidence: user approval
- Plan candidate: {json.dumps(PLAN_CANDIDATE, ensure_ascii=False, separators=(",", ":"))}
- Run ID: run-1
- Standards fingerprint: sha256:test
- Repository/worktree state: clean
- Preparation record: NOT_REQUIRED
- Readiness record: NOT_REQUIRED
- Readiness freshness: PASS
- Execution authority record: NOT_REQUIRED
- Context usage percent: {context}
- Context guidance: {guidance}
- Severe blocker status: none
- Validator command: python scripts/validate_preflight.py plan-checking.md
- Validator exit code: 0
- Validator result: PASS

## Authority ledger
- edit: authorized
- commit: denied
- push: denied
- deploy: denied
- database-mutation: denied
- external-messaging: denied
- hardware: denied
## Dependencies and environment
- [PASS] dependencies — evidence: verified
## Fail-closed checks
- [PASS] central standards — evidence: clean and pinned
## Blocking issues
- none
"""


def blocker_artifact(status: str, record: dict[str, str]) -> str:
    content = artifact("20", "continue").replace(
        "Severe blocker status: none", f"Severe blocker status: {status}"
    )
    block = "```json blocker-record\n" + json.dumps(record, ensure_ascii=False) + "\n```"
    return content.replace("- none\n", block + "\n")


class SupmodePreflightTests(unittest.TestCase):
    def _validate(
        self,
        content: str,
        reliability_artifacts: list[dict[str, object]] | None = None,
        now: str | None = None,
    ) -> list[str]:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "plan-checking.md"
            path.write_text(content, encoding="utf-8")
            return MODULE.validate_preflight(
                path,
                "sha256:test",
                False,
                reliability_artifacts,
                now,
            )

    def _record_bound_preflight(self) -> tuple[str, list[dict[str, object]]]:
        fixture = load_preparation_fixture()
        artifacts = copy.deepcopy(fixture["v2_set_cases"][0]["artifacts"])
        content = (
            artifact("20", "continue")
            .replace("Preparation record: NOT_REQUIRED", "Preparation record: preparation-1@1")
            .replace("Readiness record: NOT_REQUIRED", "Readiness record: readiness-1@1")
            .replace(
                "Execution authority record: NOT_REQUIRED",
                "Execution authority record: authority-1@1",
            )
        )
        return content, artifacts

    def test_context_above_40_requires_clear_recommendation(self) -> None:
        self.assertIn(
            "CONTEXT_CLEAR_RECOMMENDATION_REQUIRED",
            self._validate(artifact("40.1", "continue")),
        )

    def test_record_bound_preflight_requires_and_validates_the_v2_artifact_set(self) -> None:
        content, artifacts = self._record_bound_preflight()
        self.assertIn("RELIABILITY_ARTIFACT_SET_REQUIRED", self._validate(content))
        self.assertEqual(
            [],
            self._validate(content, artifacts, "2030-08-05T01:00:00Z"),
        )

        forged = content.replace("readiness-1@1", "forged-readiness@1")
        self.assertIn(
            "PREFLIGHT_RECORD_REFERENCE_INVALID: Readiness receipt",
            self._validate(forged, artifacts, "2030-08-05T01:00:00Z"),
        )
        self.assertIn(
            "RECORD_EXPIRED",
            self._validate(content, artifacts, "2030-08-05T03:00:00Z"),
        )

    def test_record_bound_preflight_cli_consumes_the_v2_artifact_set(self) -> None:
        content, artifacts = self._record_bound_preflight()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            preflight_path = root / "plan-checking.md"
            artifact_set_path = root / "records.json"
            preflight_path.write_text(content, encoding="utf-8")
            artifact_set_path.write_text(json.dumps(artifacts), encoding="utf-8")
            completed = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    str(preflight_path),
                    "--expected-fingerprint",
                    "sha256:test",
                    "--reliability-artifact-set",
                    str(artifact_set_path),
                    "--now",
                    "2030-08-05T01:00:00Z",
                ],
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
            )
            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            self.assertTrue(json.loads(completed.stdout)["ok"])

    def _placeholder_workspace(self) -> tuple[Path, dict[str, str], dict[str, str]]:
        """A plan repository that is also a workspace declaring <CAND>."""
        absolute = create_plan_candidate("placeholder fixture")
        root = Path(absolute["git_root"])
        (root / "standards.json").write_text(json.dumps({
            "$schema": "inhere-dev-standards://workspace-manifest/v1", "profiles": ["go-tools"],
            "local_context": [], "exceptions": [], "path_placeholders": {"CAND": "."},
        }), encoding="utf-8")
        return root, absolute, {**absolute, "git_root": "<CAND>"}

    def _placeholder_content_and_artifacts(
        self, absolute: dict[str, str], field: dict[str, str], artifact_candidate: dict[str, str]
    ) -> tuple[str, list[dict[str, object]]]:
        text = (PLUGIN_ROOT / "scripts/tests/fixtures/planning-reliability/preparation-cases.json").read_text(encoding="utf-8")
        artifacts = copy.deepcopy(json.loads(substitute_plan_candidate(text, absolute))["v2_set_cases"][0]["artifacts"])
        for item in artifacts:
            item["plan_candidate"] = dict(artifact_candidate)
        content = (
            artifact("20", "continue")
            .replace("Preparation record: NOT_REQUIRED", "Preparation record: preparation-1@1")
            .replace("Readiness record: NOT_REQUIRED", "Readiness record: readiness-1@1")
            .replace("Execution authority record: NOT_REQUIRED", "Execution authority record: authority-1@1")
            .replace(
                json.dumps(PLAN_CANDIDATE, ensure_ascii=False, separators=(",", ":")),
                json.dumps(field, ensure_ascii=False, separators=(",", ":")),
            )
        )
        return content, artifacts

    def _run(self, *args: str, cwd: Path | None = None) -> dict[str, object]:
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), *args], text=True, encoding="utf-8", capture_output=True,
            check=False, cwd=cwd,
        )
        return json.loads(completed.stdout)

    def test_placeholder_field_and_artifact_set_are_compared_after_expansion(self) -> None:
        root, absolute, shrunk = self._placeholder_workspace()
        for field_name, field in (("abs", absolute), ("ph", shrunk)):
            for set_name, candidate in (("abs", absolute), ("ph", shrunk)):
                with self.subTest(field=field_name, artifact_set=set_name):
                    content, artifacts = self._placeholder_content_and_artifacts(absolute, field, candidate)
                    preflight_path = root / f"pf-{field_name}-{set_name}.md"
                    set_path = root / f"set-{field_name}-{set_name}.json"
                    preflight_path.write_text(content, encoding="utf-8")
                    set_path.write_text(json.dumps(artifacts), encoding="utf-8")
                    result = self._run(
                        str(preflight_path), "--expected-fingerprint", "sha256:test",
                        "--reliability-artifact-set", str(set_path), "--now", "2030-08-05T01:00:00Z",
                    )
                    self.assertNotIn("PLAN_CANDIDATE_DRIFT", " ".join(result["errors"]))
                    self.assertEqual([], result["errors"], result)

    def test_placeholder_expected_plan_git_root_matches_absolute(self) -> None:
        root, absolute, shrunk = self._placeholder_workspace()
        _, artifacts = self._placeholder_content_and_artifacts(absolute, absolute, shrunk)
        path = root / "record.json"
        path.write_text(json.dumps(artifacts[0]), encoding="utf-8")
        results = []
        for git_root in (absolute["git_root"], "<CAND>"):
            results.append(self._run(
                "--reliability-artifact", str(path), "--expected-run-id", "run-1",
                "--expected-plan-git-root", git_root, "--expected-plan-commit", absolute["commit"],
                "--expected-plan-subject-path", absolute["subject_path"],
                "--expected-plan-document-revision", absolute["document_revision"],
                "--now", "2030-08-05T01:00:00Z", cwd=root,
            ))
        self.assertEqual(results[0], results[1])
        self.assertNotIn("PLAN_CANDIDATE_DRIFT", " ".join(results[1]["errors"]))
        self.assertNotIn("ARTIFACT_SCHEMA_V2_INVALID", " ".join(results[1]["errors"]))

    def test_placeholder_errors_are_reported_by_code(self) -> None:
        root, absolute, shrunk = self._placeholder_workspace()
        _, artifacts = self._placeholder_content_and_artifacts(absolute, absolute, dict(shrunk, git_root="<OTHER>/x"))
        path = root / "undeclared.json"
        path.write_text(json.dumps(artifacts[0]), encoding="utf-8")
        result = self._run("--reliability-artifact", str(path), "--expected-run-id", "run-1")
        self.assertTrue(result["errors"][0].startswith("PATH_PLACEHOLDER_UNDECLARED"), result)

    def test_context_equal_40_can_continue(self) -> None:
        self.assertEqual([], self._validate(artifact("40", "continue")))

    def test_context_above_40_with_recommendation_passes(self) -> None:
        self.assertEqual([], self._validate(artifact("75", "recommend-clear")))

    def test_unknown_context_usage_passes_as_gates_md_requires(self) -> None:
        # gates.md: an unavailable metric is recorded as `unknown`, not an
        # invented number, and must not by itself block ordinary execution.
        guidance = "platform reports no usage metric; resume from progress.md T00"
        for token in ("unknown", "Unknown", "UNKNOWN"):
            with self.subTest(token=token):
                self.assertEqual([], self._validate(artifact(token, guidance)))

    def test_unknown_context_usage_still_requires_guidance(self) -> None:
        self.assertIn("CONTEXT_GUIDANCE_MISSING", self._validate(artifact("unknown", "")))

    def test_empty_field_does_not_capture_the_next_line(self) -> None:
        # Regression: the field pattern used \s, which crosses the newline, so
        # an empty guidance silently took "- Severe blocker status: none" as
        # its value and every non-empty check on it was vacuous.
        self.assertIn("CONTEXT_GUIDANCE_MISSING", self._validate(artifact("20", "")))

    def test_context_usage_rejects_anything_but_a_number_or_unknown(self) -> None:
        for value in ("", "n/a", "未知", "~30", "30%", "unknown-ish"):
            with self.subTest(value=value):
                self.assertIn(
                    "CONTEXT_USAGE_PERCENT_MISSING_OR_INVALID",
                    self._validate(artifact(value, "continue")),
                )

    def test_unresolved_severe_blocker_never_passes(self) -> None:
        content = artifact("20", "continue").replace(
            "Severe blocker status: none", "Severe blocker status: unresolved"
        )
        self.assertIn("SEVERE_BLOCKER_UNRESOLVED", self._validate(content))

    def test_authority_ledger_requires_every_independent_action(self) -> None:
        content = artifact("20", "continue").replace("- hardware: denied\n", "")
        self.assertIn("AUTHORITY_ACTION_COUNT_INVALID: hardware: count=0", self._validate(content))

    def test_self_referential_validator_evidence_is_not_policed(self) -> None:
        content = artifact("20", "continue").replace("Validator exit code: 0", "Validator exit code: 1")
        self.assertEqual([], self._validate(content))

    def test_fenced_examples_do_not_break_singleton_fields(self) -> None:
        content = artifact("20", "continue") + (
            "\n## 附录\n\n```markdown\n- Outcome: PASS\n- Run ID: run-9\n```\n"
        )
        errors = self._validate(content)
        self.assertNotIn("SINGLETON_FIELD_COUNT_INVALID: Outcome: count=2", errors)
        self.assertNotIn("SINGLETON_FIELD_COUNT_INVALID: Run ID: count=2", errors)

    def test_fail_closed_section_cannot_contain_failed_check(self) -> None:
        content = artifact("20", "continue").replace(
            "[PASS] central standards", "[FAIL] central standards"
        )
        self.assertIn("FAILED_CHECK_PRESENT: Fail-closed checks", self._validate(content))

    def test_chinese_template_labels_are_accepted(self) -> None:
        content = artifact("20", "continue")
        replacements = {
            "Outcome": "结论",
            "Current explicit execution request": "当前明确执行请求",
            "Approval evidence": "批准证据",
            "Plan candidate": "计划候选",
            "Run ID": "运行 ID",
            "Standards fingerprint": "规范指纹",
            "Repository/worktree state": "仓库/工作树状态",
            "Context usage percent": "上下文使用率",
            "Context guidance": "上下文建议",
            "Severe blocker status": "严重阻断状态",
            "Validator command": "Validator 命令",
            "Validator result": "Validator 结果",
            "Authority ledger": "授权账本",
            "Dependencies and environment": "依赖与环境",
            "Fail-closed checks": "Fail-closed 检查",
            "Blocking issues": "阻断项",
        }
        for old, new in replacements.items():
            content = content.replace(old, new)
        self.assertEqual([], self._validate(content))

    def test_singleton_alias_duplicate_same_value_fails_in_both_orders(self) -> None:
        for duplicate in (
            "- Outcome: PASS\n- 结论: PASS",
            "- 结论: PASS\n- Outcome: PASS",
        ):
            with self.subTest(duplicate=duplicate):
                content = artifact("20", "continue").replace("- Outcome: PASS", duplicate)
                self.assertIn(
                    "SINGLETON_FIELD_COUNT_INVALID: Outcome: count=2",
                    self._validate(content),
                )

    def test_singleton_alias_duplicate_conflicting_value_fails(self) -> None:
        content = artifact("20", "continue").replace(
            "- Outcome: PASS", "- Outcome: PASS\n- 结论: FAIL"
        )
        self.assertIn("SINGLETON_FIELD_COUNT_INVALID: Outcome: count=2", self._validate(content))

    def test_severe_blocker_singleton_duplicate_fails(self) -> None:
        content = artifact("20", "continue").replace(
            "- Severe blocker status: none",
            "- 严重阻断状态: none\n- Severe blocker status: resolved",
        )
        self.assertIn(
            "SINGLETON_FIELD_COUNT_INVALID: Severe blocker status: count=2",
            self._validate(content),
        )

    def test_authority_duplicate_same_value_fails_in_both_orders(self) -> None:
        for ledger in (
            "- edit: authorized\n- edit: authorized\n- commit: denied",
            "- commit: denied\n- edit: authorized\n- edit: authorized",
        ):
            with self.subTest(ledger=ledger):
                content = artifact("20", "continue").replace(
                    "- edit: authorized\n- commit: denied", ledger
                )
                self.assertIn("AUTHORITY_ACTION_COUNT_INVALID: edit: count=2", self._validate(content))

    def test_authority_duplicate_conflicting_values_fails(self) -> None:
        content = artifact("20", "continue").replace(
            "- edit: authorized", "- edit: authorized\n- edit: denied"
        )
        self.assertIn("AUTHORITY_ACTION_COUNT_INVALID: edit: count=2", self._validate(content))

    def test_valid_resolved_blocker_passes(self) -> None:
        record = {
            "blocker_id": "BL-1",
            "disposition": "resolved",
            "resolution_or_workaround": "fixed validator",
            "rationale": "root cause removed",
            "resolution_evidence": "test id 123 PASS",
        }
        self.assertEqual([], self._validate(blocker_artifact("resolved", record)))

    def test_resolved_blocker_missing_each_required_field_fails(self) -> None:
        base = {
            "blocker_id": "BL-1",
            "disposition": "resolved",
            "resolution_or_workaround": "fixed validator",
            "rationale": "root cause removed",
            "resolution_evidence": "test id 123 PASS",
        }
        expected = {
            "blocker_id": "BLOCKER_RECORD_FIELD_MISSING: index=1: blocker_id",
            "resolution_or_workaround": "BLOCKER_RECORD_FIELD_MISSING: index=1: resolution_or_workaround",
            "rationale": "BLOCKER_RATIONALE_FIELD_COUNT_INVALID: index=1: count=0",
            "resolution_evidence": "BLOCKER_RECORD_FIELD_MISSING: index=1: resolution_evidence",
        }
        for field, error in expected.items():
            with self.subTest(field=field):
                record = dict(base)
                record.pop(field)
                self.assertIn(error, self._validate(blocker_artifact("resolved", record)))

    def test_valid_approved_workaround_accepts_evidence_or_reference(self) -> None:
        for evidence_field in ("approval_evidence", "reference"):
            with self.subTest(evidence_field=evidence_field):
                record = {
                    "blocker_id": "BL-2",
                    "disposition": "approved-safe-workaround",
                    "resolution_or_workaround": "use isolated fixture",
                    "why_safe": "no production state mutation",
                    "approved_by": "workspace-owner",
                    evidence_field: "approval-2026-07-25",
                }
                self.assertEqual([], self._validate(blocker_artifact("approved-safe-workaround", record)))

    def test_approved_workaround_missing_each_required_field_fails(self) -> None:
        base = {
            "blocker_id": "BL-2",
            "disposition": "approved-safe-workaround",
            "resolution_or_workaround": "use isolated fixture",
            "why_safe": "no production state mutation",
            "approved_by": "workspace-owner",
            "approval_evidence": "approval-2026-07-25",
        }
        expected = {
            "blocker_id": "BLOCKER_RECORD_FIELD_MISSING: index=1: blocker_id",
            "resolution_or_workaround": "BLOCKER_RECORD_FIELD_MISSING: index=1: resolution_or_workaround",
            "why_safe": "BLOCKER_WHY_SAFE_REQUIRED: index=1",
            "approved_by": "BLOCKER_RECORD_FIELD_MISSING: index=1: approved_by",
            "approval_evidence": "BLOCKER_APPROVAL_FIELD_COUNT_INVALID: index=1: count=0",
        }
        for field, error in expected.items():
            with self.subTest(field=field):
                record = dict(base)
                record.pop(field)
                self.assertIn(error, self._validate(blocker_artifact("approved-safe-workaround", record)))

    def test_free_text_blocker_disposition_is_rejected(self) -> None:
        content = artifact("20", "continue").replace(
            "Severe blocker status: none", "Severe blocker status: resolved"
        ).replace("- none", "- 已解决，证据见测试")
        self.assertIn("BLOCKER_RECORD_STRUCTURE_INVALID", self._validate(content))

    def test_reliability_dispatch_is_explicit_and_does_not_change_markdown_preflight_default(self) -> None:
        fixture = load_preparation_fixture()
        artifact_v2 = copy.deepcopy(fixture["v2_artifact_cases"][0]["artifact"])
        self.assertEqual([], MODULE.validate_reliability_artifact(
            artifact_v2,
            expected_plan_candidate=artifact_v2["plan_candidate"],
            expected_run_id="run-1",
            now="2030-08-05T01:00:00Z",
        ))
        self.assertEqual([], self._validate(artifact("20", "continue")))

    def test_completion_dispatch_derives_not_applicable_from_approved_plan(self) -> None:
        candidate = create_plan_candidate("- `host_or_non_offline_action=NOT_APPLICABLE`。", "1.1.1")
        completion = {
            "schema_version": "2.0.0",
            "plan_candidate": candidate,
            "run_id": "run-1",
            "record_type": "completion_report",
            "record_id": "completion-1",
            "revision": 1,
            "source_status": "COMPLETE",
            "summary": "offline source complete",
            "decisions": [],
            "deviations": [],
            "commits": {"status": "LOCAL_ONLY"},
            "validation": {"host_guardrail": {"applicable": False}},
            "pickup": {"status": "NOT_AUTHORIZED"},
            "lifecycle": {"release": "NOT_AUTHORIZED"},
            "remaining_gates": [],
        }
        self.assertEqual([], MODULE.validate_reliability_artifact(
            completion,
            expected_plan_candidate=candidate,
            expected_run_id="run-1",
        ))
        completion["validation"]["host_guardrail"] = {"applicable": True}
        self.assertIn(
            "HOST_GUARDRAIL_APPLICABILITY_MISMATCH",
            MODULE.validate_reliability_artifact(
                completion,
                expected_plan_candidate=candidate,
                expected_run_id="run-1",
            ),
        )

    def test_reliability_dispatch_rejects_unknown_and_mixed_schema_versions(self) -> None:
        fixture = load_preparation_fixture()
        artifact_v2 = copy.deepcopy(fixture["v2_artifact_cases"][0]["artifact"])
        artifact_v2["schema_version"] = "9.0.0"
        self.assertEqual(
            ["ARTIFACT_SCHEMA_VERSION_UNSUPPORTED"],
            MODULE.validate_reliability_artifact(artifact_v2),
        )
        artifact_v2["schema_version"] = "2.0.0"
        artifact_v2["plan_candidate"]["schema_version"] = "1.0.0"
        self.assertEqual(
            ["ARTIFACT_SCHEMA_VERSION_MIXED"],
            MODULE.validate_reliability_artifact(artifact_v2),
        )

    def test_v1_reliability_artifact_is_rejected_as_unsupported_schema_version(self) -> None:
        errors = MODULE.validate_reliability_artifact({"schema_version": "1.0.0"})
        self.assertEqual(["ARTIFACT_SCHEMA_VERSION_UNSUPPORTED"], errors)
        self.assertFalse(hasattr(MODULE, "_reliability_module"))
        self.assertFalse(hasattr(MODULE, "validate_legacy_v1_reliability_artifact"))

    def test_slim_preflight_omitting_all_four_preparation_fields_passes(self) -> None:
        content = artifact("20", "continue")
        for line in (
            "- Preparation record: NOT_REQUIRED\n",
            "- Readiness record: NOT_REQUIRED\n",
            "- Readiness freshness: PASS\n",
            "- Execution authority record: NOT_REQUIRED\n",
        ):
            content = content.replace(line, "")
        self.assertEqual([], self._validate(content))

    def test_omitted_record_fields_still_enforce_explicit_readiness_freshness(self) -> None:
        content = artifact("20", "continue")
        for line in (
            "- Preparation record: NOT_REQUIRED\n",
            "- Readiness record: NOT_REQUIRED\n",
            "- Execution authority record: NOT_REQUIRED\n",
        ):
            content = content.replace(line, "")
        content = content.replace("- Readiness freshness: PASS", "- Readiness freshness: FAIL")
        self.assertEqual(["READINESS_FRESHNESS_NOT_PASS"], self._validate(content))

    def test_partial_preparation_record_without_other_fields_fails_closed(self) -> None:
        content = artifact("20", "continue").replace(
            "- Preparation record: NOT_REQUIRED",
            "- Preparation record: prep-1@1",
        )
        for line in (
            "- Readiness record: NOT_REQUIRED\n",
            "- Readiness freshness: PASS\n",
            "- Execution authority record: NOT_REQUIRED\n",
        ):
            content = content.replace(line, "")
        errors = self._validate(content)
        self.assertIn("SINGLETON_FIELD_COUNT_INVALID: Readiness receipt: count=0", errors)
        self.assertIn("SINGLETON_FIELD_COUNT_INVALID: Readiness freshness: count=0", errors)
        self.assertIn("SINGLETON_FIELD_COUNT_INVALID: Execution authority receipt: count=0", errors)
        self.assertIn("READINESS_FRESHNESS_NOT_PASS", errors)
        self.assertIn("RELIABILITY_ARTIFACT_SET_REQUIRED", errors)

    def test_legacy_explicit_four_preparation_fields_still_pass(self) -> None:
        self.assertEqual([], self._validate(artifact("20", "continue")))

    def test_reliability_artifact_json_rejects_duplicate_keys(self) -> None:
        with self.assertRaisesRegex(ValueError, "duplicate key: run_id"):
            MODULE._strict_json_loads('{"schema_version":"2.0.0","run_id":"run-1","run_id":"run-2"}')


if __name__ == "__main__":
    unittest.main()
