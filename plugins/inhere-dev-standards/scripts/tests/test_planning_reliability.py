from __future__ import annotations

import base64
import copy
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "planning-reliability"
REPO_CONTENT_ROOT = FIXTURE_ROOT / "repo-content"
SUBJECT_PLAN_PATH = "docs/plans/2026-08-05-planning-workflow-git-native-simplification-plan.md"
SUBJECT_DESIGN_PATH = "docs/design/2026-08-05-planning-workflow-git-native-simplification-design.md"
IMPL_PLAN_PATH = "docs/plans/2026-08-07-git-candidate-revision-compatibility-hotfix-plan.md"
IMPL_REPORT_PATHS = (
    "docs/review/git-candidate-revision-compatibility-hotfix-implementation/r01-0.3-standards-review.md",
    "docs/review/git-candidate-revision-compatibility-hotfix-implementation/r01-0.3-spec-review.md",
    "docs/review/git-candidate-revision-compatibility-hotfix-implementation/r02-0.3-standards-review.md",
    "docs/review/git-candidate-revision-compatibility-hotfix-implementation/r02-0.3-spec-review.md",
)
R01_DEPENDENCY_EXCERPT = (
    "- 证据：`tmp/_cache/main/git-candidate-revision-hotfix/w5-processes-attempt1/"
    "skill-load.stderr.txt` 首次运行明确因 `ModuleNotFoundError: No module named 'yaml'` "
    "失败。final `w5-tests.json` 中四个 `quick_validate.py` 与一个 `validate_plugin.py` record虽"
    "exit `0`，却统一注入 `PYTHONPATH=C:/idev/other-workspace/tool/tmp/"
    "skill-validate-deps`；该路径位于另一Git workspace的mutable `tmp/`，不属于candidate root。"
    "receipt未绑定dependency bytes/hash、安装来源、lock identity、复现命令或该foreign workspace"
    "的授权依据。"
)
PRODUCER_PATH = PLUGIN_ROOT / "skills/inhere-doc-workflow/scripts/planning_reliability.py"
VALIDATOR_PATH = PLUGIN_ROOT / "skills/inhere-doc-workflow/scripts/validate_document.py"
PROJECT_VALIDATOR_PATH = PLUGIN_ROOT / "scripts/validate_project.py"
V2_SCHEMA_PATH = PLUGIN_ROOT / "schemas/document-workflow-artifacts-v2.schema.json"
V2_REGISTRY_PATH = PLUGIN_ROOT / "skills/inhere-doc-workflow/references/version-surfaces-v2.json"
FIXTURE_FILES = (
    "document-workflow-cases.json",
    "review-loop-cases.json",
    "plan-closure-cases.json",
)
FORBIDDEN_V1_EXPORTS = {
    "build_subject_manifest",
    "build_change_surface",
    "build_frontier_closure",
    "build_binder_coverage",
    "build_approval_binding",
    "build_task_packages",
    "build_plan_closure",
    "validate_bootstrap_companion",
    "verify_version_surface_gate",
    "validate_version_surface_lifecycle",
}


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_json(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise AssertionError(f"{path} must be an object")
    return value


def run_git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8",
        errors="replace", check=False,
    )
    if result.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {result.stderr}")
    return result.stdout.strip()


class GitNativeDocumentWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.producer = load_module("planning_reliability_v2", PRODUCER_PATH)
        cls.validator = load_module("validate_document_v2", VALIDATOR_PATH)
        cls.project_validator = load_module("validate_project_hotfix", PROJECT_VALIDATOR_PATH)
        cls._build_history_repository()

    @staticmethod
    def capability_plan_text() -> str:
        return """## 范围、排除项与授权

- `host_or_non_offline_action=REQUIRED`

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | reuse | existing owner | yes | none | `DIRECT_REUSE` | none | owner=one;lifecycle=existing |
| CAP-02 | adapter | existing owner | partial | thin adapter | `THIN_ADAPTER` | none | owner=one;lifecycle=existing |
| CAP-03 | extension | existing owner | partial | owner extension | `OWNER_EXTENSION` | none | owner=one;lifecycle=existing |
| CAP-04 | new module | existing owner | no | no | `MINIMAL_NEW_MODULE` | current acceptance gap | owner=one;lifecycle=existing |

### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| MOD-01 | CAP-04 | minimal module | owner and stdlib | no direct seam | no safe extension | current acceptance gap | owner=one;lifecycle=existing | delete superseded helper |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| extra wrapper | CAP-01 | deletion test proves direct reuse |
"""

    def mutate_capability_plan(self, text: str, mutation: str) -> str:
        if mutation == "none":
            return text
        if mutation == "candidate-sentinel-only":
            text = text.replace(
                "| CAP-04 | new module | existing owner | no | no | `MINIMAL_NEW_MODULE` | current acceptance gap | owner=one;lifecycle=existing |",
                "| CAP-04 | new module | existing owner | partial | owner extension | `OWNER_EXTENSION` | none | owner=one;lifecycle=existing |",
            )
            return re.sub(
                r"(?ms)(### New module candidates\s+\n\|[^\n]+\|\n\|[^\n]+\|\n)\| MOD-01[^\n]+\|",
                r"\1| NONE | none | none | none | none | none | none | none | none |",
                text,
            )
        if mutation == "remove-capability-section":
            return text.split("## Capability Discovery", 1)[0]
        heading_for = {
            "remove-decisions-table": "Capability decisions",
            "remove-candidates-table": "New module candidates",
            "remove-rejected-table": "Rejected new tools",
        }
        if mutation in heading_for:
            heading = heading_for[mutation]
            return re.sub(
                rf"(?ms)^### {re.escape(heading)}\s*$.*?(?=^### |\Z)", "", text
            )
        if mutation == "candidate-link-missing":
            return text.replace("| MOD-01 | CAP-04 |", "| MOD-01 | CAP-99 |")
        if mutation == "candidate-none-conflict":
            return text.replace(
                "| MOD-01 | CAP-04 | minimal module | owner and stdlib | no direct seam | no safe extension | current acceptance gap | owner=one;lifecycle=existing | delete superseded helper |",
                "| MOD-01 | CAP-04 | minimal module | owner and stdlib | no direct seam | no safe extension | current acceptance gap | owner=one;lifecycle=existing | delete superseded helper |\n| NONE | none | none | none | none | none | none | none | none |",
            )
        if mutation == "minimal-new-gap-none":
            return text.replace(
                "`MINIMAL_NEW_MODULE` | current acceptance gap", "`MINIMAL_NEW_MODULE` | none"
            )
        if mutation == "rejected-link-missing":
            return text.replace("| extra wrapper | CAP-01 |", "| extra wrapper | CAP-99 |")
        if mutation == "applicability-not-applicable":
            return text.replace("host_or_non_offline_action=REQUIRED", "host_or_non_offline_action=NOT_APPLICABLE")
        if mutation == "applicability-missing":
            return text.replace("- `host_or_non_offline_action=REQUIRED`\n", "")
        if mutation == "applicability-invalid":
            return text.replace("host_or_non_offline_action=REQUIRED", "host_or_non_offline_action=AUTO")
        if mutation == "applicability-duplicate":
            return text.replace(
                "- `host_or_non_offline_action=REQUIRED`",
                "- `host_or_non_offline_action=REQUIRED`\n- `host_or_non_offline_action=NOT_APPLICABLE`",
            )
        raise AssertionError(f"unknown mutation: {mutation}")

    def test_plan_capability_discovery_and_external_action_markdown_cases(self) -> None:
        fixture = self.load_fixture("document-workflow-cases.json")
        for case in fixture["plan_markdown_cases"]:
            with self.subTest(case=case["case_id"]):
                text = self.mutate_capability_plan(self.capability_plan_text(), case["mutation"])
                errors = self.validator._validate_plan_capability_discovery(text, False)
                errors.extend(self.validator._validate_plan_external_action_applicability(text, False))
                self.assertEqual(case["expected_errors"], errors)

    def test_plan_new_module_candidate_every_field_is_required(self) -> None:
        fixture = self.load_fixture("document-workflow-cases.json")
        text = self.capability_plan_text()
        table = self.validator._table_after_heading(
            self.validator._heading_section(text, 2, "Capability Discovery"),
            "New module candidates",
        )
        self.assertIsNotNone(table)
        header, rows = table
        self.assertEqual(fixture["plan_candidate_required_fields"], header)
        for field in fixture["plan_candidate_required_fields"]:
            with self.subTest(field=field):
                cells = rows[0].copy()
                cells[header.index(field)] = ""
                missing_row = "| " + " | ".join(cells) + " |"
                mutated = text.replace(
                    "| " + " | ".join(rows[0]) + " |", missing_row
                )
                self.assertEqual(
                    ["CAPABILITY_REUSE_UNPROVEN"],
                    self.validator._validate_plan_capability_discovery(mutated, False),
                )

    def test_supervisor_host_and_retrospective_fixture_is_bounded(self) -> None:
        fixture = load_json(FIXTURE_ROOT / "supervisor-cases.json")
        contract = fixture["host_guardrail_contract"]
        self.assertEqual(
            {
                "applicable", "product_status", "consumer_status", "first_failure_layer",
                "first_failure_code", "retry_class", "same_class_attempt_count",
                "offline_corrective_status", "targeted_successor_count", "next_action",
            },
            set(contract["required_fields"]),
        )
        self.assertEqual(
            {"product", "consumer", "aggregation", "lifecycle-persistence"},
            set(contract["failure_layers"]),
        )
        self.assertEqual(1, contract["max_targeted_successors"])
        self.assertIn("attempt_id", contract["retry_class_forbidden_dimensions"])
        cases = fixture["retrospective_cases"]
        self.assertEqual(1, sum(case["expected_prompt_count"] for case in cases))
        self.assertEqual(
            {"prior-complete", "prior-ambiguous", "unique-write-failure", "render", "recovery", "second-run", "competitor"},
            {case["case_id"] for case in cases if case["expected_prompt_count"] == 0},
        )

    def test_plan_closure_retrospective_prompt_is_one_shot(self) -> None:
        candidate = {
            "git_root": "D:/repo",
            "commit": "2" * 40,
            "subject_path": "docs/plans/example.md",
            "document_revision": "Draft 0.3",
        }
        self.assertEqual(
            {"status": "ASK_RETROSPECTIVE", "prompt_count": 1},
            self.producer.evaluate_retrospective_prompt(
                plan_candidate=candidate,
                trigger_owner="PLAN_CLOSURE_PROGRESS",
                trigger_source="FIRST_COMPLETE_TRANSITION",
                prior_complete_state="ABSENT",
                unique_complete_write_succeeded=True,
            ),
        )
        self.assertEqual(
            {"status": "PRIOR_COMPLETE", "prompt_count": 0},
            self.producer.evaluate_retrospective_prompt(
                plan_candidate=candidate,
                trigger_owner="PLAN_CLOSURE_PROGRESS",
                trigger_source="FIRST_COMPLETE_TRANSITION",
                prior_complete_state="EXISTS",
                unique_complete_write_succeeded=True,
            ),
        )
        self.assertEqual(
            {"status": "NO_PROMPT", "prompt_count": 0},
            self.producer.complete_progress_transition(
                {"status": "IN_PROGRESS"}, plan_candidate=candidate,
                prior_complete_state="ABSENT", unique_complete_write_succeeded=True,
            ),
        )
        self.assertEqual(
            {"status": "ASK_RETROSPECTIVE", "prompt_count": 1},
            self.producer.complete_progress_transition(
                {"status": "COMPLETE"}, plan_candidate=candidate,
                prior_complete_state="ABSENT", unique_complete_write_succeeded=True,
            ),
        )

    @classmethod
    def _build_history_repository(cls) -> None:
        """Materialize the fixture Git history at runtime so no host path or
        commit ID is baked into the repository fixtures."""
        root = Path(tempfile.mkdtemp(prefix="planning-fixture-repo-")).resolve()
        cls.addClassCleanup(shutil.rmtree, root, True)
        run_git(root, "init", "-q", "-b", "main")
        run_git(root, "config", "user.name", "IDEV-STD Fixture")
        run_git(root, "config", "user.email", "idev-std-fixture@example.invalid")

        def commit(files: dict[str, str], message: str) -> str:
            for relative, content in files.items():
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
            run_git(root, "add", "-A")
            run_git(root, "commit", "-q", "-m", message)
            return run_git(root, "rev-parse", "HEAD")

        def content(name: str) -> str:
            return (REPO_CONTENT_ROOT / name).read_text(encoding="utf-8")

        def report_body(label: str, extra: str = "") -> str:
            return f"# 评审报告 {label}\n\n- 结论：PASS\n{extra}"

        commit_plan_01 = commit({SUBJECT_PLAN_PATH: content("plan-0.1.md")}, "plan 0.1")
        commit_plan_02 = commit({SUBJECT_PLAN_PATH: content("plan-0.2.md")}, "plan 0.2")
        commit_plan_03 = commit({SUBJECT_PLAN_PATH: content("plan-0.3.md")}, "plan 0.3")
        commit_design_01 = commit({SUBJECT_DESIGN_PATH: content("design-0.1.md")}, "design 0.1")
        impl_previous = commit(
            {
                IMPL_PLAN_PATH: content("hotfix-plan-0.3.md"),
                IMPL_REPORT_PATHS[0]: report_body(
                    "r01 standards", R01_DEPENDENCY_EXCERPT + "\n"
                ),
                IMPL_REPORT_PATHS[1]: report_body("r01 spec"),
                IMPL_REPORT_PATHS[2]: report_body("r02 standards"),
                IMPL_REPORT_PATHS[3]: report_body("r02 spec"),
            },
            "impl base: approved plan and reports",
        )
        impl_current = commit(
            {"src/source-change.txt": "implementation source advance\n"},
            "impl source advance",
        )
        report_blobs = [
            run_git(root, "rev-parse", f"{impl_previous}:{path}")
            for path in IMPL_REPORT_PATHS
        ]
        cls.history_root = root
        cls.impl_plan_blob = run_git(root, "rev-parse", f"{impl_previous}:{IMPL_PLAN_PATH}")
        cls.impl_tree_oid = run_git(root, "rev-parse", f"{impl_previous}^{{tree}}")
        cls.repo_tokens = {
            "@GIT_ROOT@": root.as_posix(),
            "@COMMIT_PLAN_0_1@": commit_plan_01,
            "@COMMIT_PLAN_0_2@": commit_plan_02,
            "@COMMIT_PLAN_0_3@": commit_plan_03,
            "@COMMIT_DESIGN_0_1@": commit_design_01,
            "@IMPL_PREVIOUS_COMMIT@": impl_previous,
            "@IMPL_CURRENT_COMMIT@": impl_current,
            "@IMPL_REPORT_COMMIT@": impl_previous,
            "@IMPL_R01_STANDARDS_BLOB@": report_blobs[0],
            "@IMPL_R01_SPEC_BLOB@": report_blobs[1],
            "@IMPL_R02_STANDARDS_BLOB@": report_blobs[2],
            "@IMPL_R02_SPEC_BLOB@": report_blobs[3],
        }

    @classmethod
    def load_fixture(cls, filename: str) -> dict[str, object]:
        text = (FIXTURE_ROOT / filename).read_text(encoding="utf-8")
        for token, value in cls.repo_tokens.items():
            text = text.replace(token, value)
        value = json.loads(text)
        if not isinstance(value, dict):
            raise AssertionError(f"{filename} must be an object")
        return value

    def implementation_source_ledger(self) -> dict[str, object]:
        fixture = self.load_fixture("review-loop-cases.json")[
            "implementation_source_case"
        ]
        candidates = {
            1: {
                "git_root": fixture["git_root"],
                "commit": fixture["previous_commit"],
                "subject_path": fixture["subject_path"],
                "document_revision": fixture["document_revision"],
            },
            2: {
                "git_root": fixture["git_root"],
                "commit": fixture["current_commit"],
                "subject_path": fixture["subject_path"],
                "document_revision": fixture["document_revision"],
            },
        }
        receipts = []
        for index, report in enumerate(fixture["reports"]):
            round_number = report["round"]
            blocker = {
                "finding_id": f"ILCP-W3-{report['axis'].split('/')[0].upper()}",
                "severity": "HIGH",
                "disposition": "CORE_BLOCKING",
                "evidence": "the old validator rejects source-only candidate progression",
                "impact": "the truthful implementation ledger cannot close",
                "recommendation": "validate blocker-driven source descendants",
            }
            direct_paths = sorted([fixture["subject_path"], report["path"]])
            receipts.append({
                "round": round_number,
                "candidate": copy.deepcopy(candidates[round_number]),
                "axis": report["axis"],
                "reviewer_id": f"reviewer-{index}",
                "session_id": f"session-{index}",
                "author_id": "author",
                "coordinator_relationship": "INDEPENDENT",
                "actual_read_scope": direct_paths,
                "scope_evidence": {
                    "projection_contract": "inhere-dev-standards://review-read-scope/v1",
                    "source_report": report["path"],
                    "source_report_commit_oid": fixture["source_report_commit"],
                    "source_report_blob_oid": report["blob"],
                    "direct_repo_paths": direct_paths,
                    "expanded_repo_manifests": [],
                    "external_inputs": [],
                },
                "sections": ["implementation-source"],
                "dependency_edges": [],
                "global_invariants": ["approved plan identity remains immutable"],
                "findings": [blocker] if round_number == 1 else [],
                "verdict": "BLOCKED" if round_number == 1 else "PASS",
            })
        return {
            "artifact_type": "review_ledger",
            "schema_version": "2.1.0",
            "candidate_progression": "IMPLEMENTATION_SOURCE",
            "candidate": candidates[2],
            "author_id": "author",
            "required_rounds": [1, 2],
            "required_sections": ["implementation-source"],
            "required_axes": ["Standards/Governance", "Spec/Executability"],
            "receipts": receipts,
            "dependency_edges": [],
            "global_invariants": ["approved plan identity remains immutable"],
            "open_core_blockers": [],
            "status": "PASS",
        }

    @staticmethod
    def plan_text_for_revision(number: int) -> str:
        # The status line and the revision table must agree on each candidate.
        base = (REPO_CONTENT_ROOT / "plan-0.3.md").read_text(encoding="utf-8")
        rows = "".join(f"| 0.{index} | 2026-08-0{index} | fixture |\n" for index in range(1, number + 1))
        return re.sub(
            r"(\| --- \| --- \| --- \|\n)(?:\|.*\|\n)+",
            lambda match: match.group(1) + rows,
            base.replace("> 状态：Draft 0.3", f"> 状态：Draft 0.{number}"),
        )

    def eight_round_blocked_ledger(self, last_round: int) -> dict[str, object]:
        root = Path(tempfile.mkdtemp(prefix="idev-std-round-limit-")).resolve()
        self.addCleanup(shutil.rmtree, root, True)
        run_git(root, "init", "-q", "-b", "main")
        run_git(root, "config", "user.name", "IDEV-STD Fixture")
        run_git(root, "config", "user.email", "idev-std-fixture@example.invalid")
        subject = "docs/plans/round-limit-plan.md"
        candidates: dict[int, dict[str, str]] = {}
        for number in range(1, 9):
            revision = f"0.{number}"
            text = self.plan_text_for_revision(number)
            target = root / subject
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            run_git(root, "add", "-A")
            run_git(root, "commit", "-q", "-m", f"plan {revision}")
            candidates[number] = {
                "git_root": root.as_posix(),
                "commit": run_git(root, "rev-parse", "HEAD"),
                "subject_path": subject,
                "document_revision": revision,
            }
        receipts = []
        for number in range(1, last_round + 1):
            for axis, reviewer in (("Standards/Governance", "a"), ("Spec/Executability", "b")):
                receipts.append({
                    "round": number,
                    "candidate": copy.deepcopy(candidates[number]),
                    "axis": axis,
                    "reviewer_id": f"reviewer-{reviewer}",
                    "session_id": f"session-{reviewer}-{number}",
                    "author_id": "author",
                    "coordinator_relationship": "INDEPENDENT",
                    "actual_read_scope": [subject],
                    "sections": ["scope", "tasks"],
                    "dependency_edges": [{"from": "scope", "to": "tasks"}],
                    "global_invariants": ["approved scope stays frozen"],
                    "findings": [{
                        "finding_id": f"B-{reviewer}-{number}",
                        "severity": "HIGH",
                        "disposition": "CORE_BLOCKING",
                        "evidence": "plan task",
                        "impact": "[BUG] the task is not executable",
                        "recommendation": "fix the task",
                    }],
                    "verdict": "BLOCKED",
                })
        return {
            "artifact_type": "review_ledger",
            "schema_version": "2.0.0",
            "candidate": copy.deepcopy(candidates[last_round]),
            "author_id": "author",
            "required_rounds": list(range(1, last_round + 1)),
            "required_sections": ["scope", "tasks"],
            "required_axes": ["Standards/Governance", "Spec/Executability"],
            "receipts": receipts,
            "dependency_edges": [{"from": "scope", "to": "tasks"}],
            "global_invariants": ["approved scope stays frozen"],
            "open_core_blockers": [f"B-a-{last_round}", f"B-b-{last_round}"],
            "status": "BLOCKED",
        }

    def ledger_2_2(
        self,
        rounds: list[str | None],
        status: str | None = None,
        extra: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """Build a 2.2.0 ledger in a temporary Git repository with the D6 layout.

        Each entry of `rounds` is "BLOCKING", "CORRECTIVE", "USER_VISIBLE_CORRECTIVE" or
        None (clean PASS). Round k's reports share a commit with round k+1's revision;
        the last round's reports have their own commit, and the ledger is committed last.
        `extra` adds or overrides top-level ledger fields. Commit ids are kept in
        `self.ledger_2_2_commits` for tests that re-point receipts.
        """
        root = Path(tempfile.mkdtemp(prefix="idev-std-ledger-2-2-")).resolve()
        self.addCleanup(shutil.rmtree, root, True)
        run_git(root, "init", "-q", "-b", "main")
        run_git(root, "config", "user.name", "IDEV-STD Fixture")
        run_git(root, "config", "user.email", "idev-std-fixture@example.invalid")
        subject = "docs/plans/ledger-2-2-plan.md"
        axes = (("Standards/Governance", "a", "standards"), ("Spec/Executability", "b", "spec"))

        def commit(files: dict[str, str], message: str) -> str:
            for relative, content in files.items():
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
            run_git(root, "add", "-A")
            run_git(root, "commit", "-q", "-m", message)
            return run_git(root, "rev-parse", "HEAD")

        def reports(number: int) -> dict[str, str]:
            return {
                f"docs/review/r{number:02d}-{name}-review.md": f"# round {number} {name}\n"
                for _, _, name in axes
            }

        count = len(rounds)
        candidate_commits: dict[int, str] = {}
        report_commits: dict[int, str] = {}
        candidate_commits[1] = commit({subject: self.plan_text_for_revision(1)}, "plan 0.1")
        for number in range(1, count + 1):
            if number < count:
                # D6: this round's reports ride along with the next revision.
                candidate_commits[number + 1] = commit(
                    {**reports(number), subject: self.plan_text_for_revision(number + 1)},
                    f"round {number} reports and plan 0.{number + 1}",
                )
                report_commits[number] = candidate_commits[number + 1]
            else:
                report_commits[number] = commit(reports(number), f"round {number} reports")
        candidates = {
            number: {
                "git_root": root.as_posix(),
                "commit": candidate_commits[number],
                "subject_path": subject,
                "document_revision": f"0.{number}",
            }
            for number in range(1, count + 1)
        }
        receipts = []
        for number, kind in enumerate(rounds, start=1):
            for axis, reviewer, name in axes:
                report_path = f"docs/review/r{number:02d}-{name}-review.md"
                direct_paths = sorted([subject, report_path])
                if kind == "BLOCKING":
                    findings = [{
                        "finding_id": f"B-{reviewer}-{number}",
                        "severity": "HIGH",
                        "disposition": "CORE_BLOCKING",
                        "evidence": "plan task",
                        "impact": "[BUG] the task is not executable",
                        "recommendation": "fix the task",
                    }]
                elif kind is None:
                    findings = []
                else:
                    findings = [{
                        "finding_id": f"C-{reviewer}-{number}",
                        "severity": "LOW",
                        "disposition": "CORE_CORRECTIVE",
                        "evidence": "plan task",
                        "impact": "[BUG] a minor wording defect",
                        "recommendation": "fix the wording",
                        **({"user_visible_effect": True} if kind == "USER_VISIBLE_CORRECTIVE" else {}),
                    }]
                receipts.append({
                    "round": number,
                    "candidate": copy.deepcopy(candidates[number]),
                    "axis": axis,
                    "reviewer_id": f"reviewer-{reviewer}",
                    "session_id": f"session-{reviewer}-{number}",
                    "author_id": "author",
                    "coordinator_relationship": "INDEPENDENT",
                    "actual_read_scope": direct_paths,
                    "scope_evidence": {
                        "projection_contract": "inhere-dev-standards://review-read-scope/v1",
                        "source_report": report_path,
                        "source_report_commit_oid": report_commits[number],
                        "source_report_blob_oid": run_git(
                            root, "rev-parse", f"{report_commits[number]}:{report_path}"
                        ),
                        "direct_repo_paths": direct_paths,
                        "expanded_repo_manifests": [],
                        "external_inputs": [],
                    },
                    "sections": ["scope", "tasks"],
                    "dependency_edges": [{"from": "scope", "to": "tasks"}],
                    "global_invariants": ["approved scope stays frozen"],
                    "findings": findings,
                    "verdict": "BLOCKED" if kind == "BLOCKING" else "PASS",
                })
        blocking = rounds[-1] == "BLOCKING"
        ledger = {
            "artifact_type": "review_ledger",
            "schema_version": "2.2.0",
            "candidate_progression": "DOCUMENT_REVISION",
            "candidate": copy.deepcopy(candidates[count]),
            "author_id": "author",
            "required_rounds": list(range(1, count + 1)),
            "required_sections": ["scope", "tasks"],
            "required_axes": ["Standards/Governance", "Spec/Executability"],
            "receipts": receipts,
            "dependency_edges": [{"from": "scope", "to": "tasks"}],
            "global_invariants": ["approved scope stays frozen"],
            "open_core_blockers": [f"B-a-{count}", f"B-b-{count}"] if blocking else [],
            "status": status or ("BLOCKED" if blocking else "PASS"),
            **(extra or {}),
        }
        commit({"docs/review/ledger.json": json.dumps(ledger, indent=2)}, "ledger")
        self.ledger_2_2_commits = {"candidates": candidate_commits, "reports": report_commits}
        return ledger

    def test_review_limit_reached_only_at_round_eight(self) -> None:
        self.assertEqual(
            ["REVIEW_LIMIT_REACHED"],
            self.validator.validate_companion_artifact_v2(self.eight_round_blocked_ledger(8)),
        )
        self.assertEqual(
            [],
            self.validator.validate_companion_artifact_v2(self.eight_round_blocked_ledger(7)),
        )

    def round_dispositions_ledger(
        self, rounds: list[str | None], status: str, candidate_numbers: list[int] | None = None
    ) -> dict[str, object]:
        # Each entry: "BLOCKING" (BLOCKED round), "CORRECTIVE" (PASS round with a corrective finding) or None (clean PASS).
        base = self.eight_round_blocked_ledger(8)
        by_number = {r["round"]: r["candidate"] for r in base["receipts"]}
        numbers = candidate_numbers or list(range(1, len(rounds) + 1))
        receipts = []
        for number, kind in enumerate(rounds, start=1):
            for template in [r for r in base["receipts"] if r["round"] == number]:
                receipt = copy.deepcopy(template)
                receipt["candidate"] = copy.deepcopy(by_number[numbers[number - 1]])
                if kind == "BLOCKING":
                    pass
                else:
                    receipt["verdict"] = "PASS"
                    receipt["findings"] = [] if kind is None else [{
                        "finding_id": f"C-{receipt['reviewer_id']}-{number}",
                        "severity": "LOW",
                        "disposition": "CORE_CORRECTIVE",
                        "evidence": "plan task",
                        "impact": "[BUG] a minor wording defect",
                        "recommendation": "fix the wording",
                    }]
                receipts.append(receipt)
        last = rounds[-1]
        return {
            **base,
            "candidate": copy.deepcopy(by_number[numbers[-1]]),
            "required_rounds": list(range(1, len(rounds) + 1)),
            "receipts": receipts,
            "open_core_blockers": [f"B-a-{len(rounds)}", f"B-b-{len(rounds)}"] if last == "BLOCKING" else [],
            "status": status,
        }

    @staticmethod
    def approvals_through(count: int) -> dict[str, object]:
        return {"continuation_approvals": [
            {"round": number, "evidence": f"user approved round {number}"}
            for number in range(3, count + 1)
        ]}

    def test_ledger_2_2_builder_produces_one_to_eight_round_ledgers(self) -> None:
        for count in range(1, 8):
            with self.subTest(rounds=count):
                self.assertEqual(
                    [],
                    self.validator.validate_companion_artifact_v2(
                        self.ledger_2_2(["BLOCKING"] * count, extra=self.approvals_through(count))
                    ),
                )
        self.assertEqual(
            ["REVIEW_LIMIT_REACHED"],
            self.validator.validate_companion_artifact_v2(
                self.ledger_2_2(["BLOCKING"] * 8, extra=self.approvals_through(8))
            ),
        )
        self.assertEqual(
            [],
            self.validator.validate_companion_artifact(self.ledger_2_2(["BLOCKING", None])),
        )

    def validate_as(self, ledger: dict[str, object], version: str) -> list[str]:
        copied = {**copy.deepcopy(ledger), "schema_version": version}
        if version != "2.2.0":
            # `continuation_approvals` and `user_visible_effect` exist only from 2.2.0.
            copied.pop("continuation_approvals", None)
            for receipt in copied["receipts"]:
                for finding in receipt["findings"]:
                    finding.pop("user_visible_effect", None)
        return self.validator.validate_companion_artifact_v2(copied)

    def test_ledger_2_1_round_pattern_results_are_unchanged(self) -> None:
        closure = ["REVIEW_BLOCKING_CLOSURE_NOT_REQUIRED"]
        expected = (
            (["BLOCKING", "BLOCKING"], []),
            (["BLOCKING", None], []),
            (["BLOCKING", "CORRECTIVE", None], []),
            (["BLOCKING", "USER_VISIBLE_CORRECTIVE", None], []),
            (["BLOCKING", None, None], closure),
            (["BLOCKING", "CORRECTIVE", "CORRECTIVE", None], closure),
            (["USER_VISIBLE_CORRECTIVE", None], []),
            ([None, None], []),
            ([None], ["REVIEW_ROUND_COVERAGE_GAP"]),
        )
        for pattern, errors in expected:
            with self.subTest(pattern=pattern):
                self.assertEqual(errors, self.validate_as(self.ledger_2_2(pattern), "2.1.0"))

    def test_ledger_2_2_single_round_pass_is_accepted(self) -> None:
        self.assertEqual([], self.validator.validate_companion_artifact_v2(self.ledger_2_2([None])))
        self.assertEqual([], self.validator.validate_companion_artifact_v2(self.ledger_2_2(["CORRECTIVE"])))

    def test_ledger_2_2_round_two_requires_open_blocker(self) -> None:
        closure = ["REVIEW_BLOCKING_CLOSURE_NOT_REQUIRED"]
        ledger = self.ledger_2_2([None, None])
        self.assertEqual(closure, self.validator.validate_companion_artifact_v2(ledger))
        self.assertEqual([], self.validate_as(ledger, "2.1.0"))
        self.assertEqual(
            closure,
            self.validator.validate_companion_artifact_v2(self.ledger_2_2(["CORRECTIVE", None])),
        )

    def test_ledger_2_2_confirmation_round_needs_user_visible_corrective(self) -> None:
        closure = ["REVIEW_BLOCKING_CLOSURE_NOT_REQUIRED"]
        for pattern in (["BLOCKING", "USER_VISIBLE_CORRECTIVE", None], ["USER_VISIBLE_CORRECTIVE", None]):
            with self.subTest(pattern=pattern):
                self.assertEqual(
                    [], self.validator.validate_companion_artifact_v2(self.ledger_2_2(pattern))
                )
        unmarked = self.ledger_2_2(["BLOCKING", "CORRECTIVE", None])
        self.assertEqual(closure, self.validator.validate_companion_artifact_v2(unmarked))
        self.assertEqual([], self.validate_as(unmarked, "2.1.0"))
        chained = self.ledger_2_2(
            ["BLOCKING", "USER_VISIBLE_CORRECTIVE", "USER_VISIBLE_CORRECTIVE", None]
        )
        self.assertEqual(closure, self.validator.validate_companion_artifact_v2(chained))

    def implementation_ledger_2_2(self) -> dict[str, object]:
        ledger = {**self.implementation_source_ledger(), "schema_version": "2.2.0"}
        # D6: round 2's reports are committed after its candidate.
        self.repoint_receipts(ledger, 2, self.repo_tokens["@IMPL_CURRENT_COMMIT@"])
        return ledger

    def test_ledger_2_2_implementation_source_progression_is_unaffected(self) -> None:
        self.assertEqual([], self.validator.validate_companion_artifact_v2(self.implementation_ledger_2_2()))
        unnecessary = self.implementation_ledger_2_2()
        for receipt in unnecessary["receipts"][:2]:
            receipt["findings"] = []
            receipt["verdict"] = "PASS"
        self.assertEqual(
            ["REVIEW_IMPLEMENTATION_SOURCE_ADVANCE_NOT_REQUIRED"],
            self.validator.validate_companion_artifact_v2(unnecessary),
        )

    def test_ledger_2_2_round_three_needs_user_approval_after_open_blocker(self) -> None:
        missing = ["REVIEW_CONTINUATION_APPROVAL_MISSING"]
        three = ["BLOCKING"] * 3
        self.assertEqual(missing, self.validator.validate_companion_artifact_v2(self.ledger_2_2(three)))
        self.assertEqual(
            [],
            self.validator.validate_companion_artifact_v2(
                self.ledger_2_2(three, extra=self.approvals_through(3))
            ),
        )
        # An approval covers one round only.
        four = ["BLOCKING"] * 4
        self.assertEqual(
            missing,
            self.validator.validate_companion_artifact_v2(
                self.ledger_2_2(four, extra=self.approvals_through(3))
            ),
        )
        self.assertEqual(
            [],
            self.validator.validate_companion_artifact_v2(
                self.ledger_2_2(four, extra=self.approvals_through(4))
            ),
        )
        # Rounds 1 and 2 never need one, and 2.1.0 ledgers are not asked for it.
        self.assertEqual([], self.validator.validate_companion_artifact_v2(self.ledger_2_2(["BLOCKING"] * 2)))
        self.assertEqual([], self.validate_as(self.ledger_2_2(three), "2.1.0"))

    def test_ledger_2_2_blank_approval_evidence_does_not_count(self) -> None:
        blank = {"continuation_approvals": [{"round": 3, "evidence": "   "}]}
        self.assertEqual(
            ["REVIEW_CONTINUATION_APPROVAL_MISSING"],
            self.validator.validate_companion_artifact_v2(self.ledger_2_2(["BLOCKING"] * 3, extra=blank)),
        )

    def test_ledger_2_2_blank_risk_acceptance_evidence_is_invalid(self) -> None:
        accepted = {"evidence": "  \t", "accepted_blocker_ids": ["B-a-2", "B-b-2"]}
        self.assertEqual(
            ["REVIEW_RISK_ACCEPTANCE_INVALID"],
            self.validator.validate_companion_artifact_v2(
                self.ledger_2_2(["BLOCKING", "BLOCKING"], "RISK_ACCEPTED", {"risk_acceptance": accepted})
            ),
        )

    def test_ledger_2_2_confirmation_round_three_needs_no_approval(self) -> None:
        self.assertEqual(
            [],
            self.validator.validate_companion_artifact_v2(
                self.ledger_2_2(["BLOCKING", "USER_VISIBLE_CORRECTIVE", None])
            ),
        )

    def replayed_implementation_ledger_2_2(self) -> dict[str, object]:
        # Round 2 is blocked and round 3 replays round 1's candidate.
        ledger = self.implementation_ledger_2_2()
        ledger["required_rounds"] = [1, 2, 3]
        replay_candidate = copy.deepcopy(ledger["receipts"][0]["candidate"])
        for receipt in ledger["receipts"][2:]:
            receipt["findings"] = [{**copy.deepcopy(ledger["receipts"][0]["findings"][0]),
                                    "finding_id": f"ILCP-R2-{receipt['reviewer_id']}"}]
            receipt["verdict"] = "BLOCKED"
        for index, source in enumerate(ledger["receipts"][:2], start=4):
            receipt = copy.deepcopy(source)
            receipt["round"] = 3
            receipt["candidate"] = copy.deepcopy(replay_candidate)
            receipt["session_id"] = f"session-{index}"
            receipt["findings"] = []
            receipt["verdict"] = "PASS"
            ledger["receipts"].append(receipt)
        ledger["candidate"] = replay_candidate
        return ledger

    def test_ledger_2_2_implementation_source_round_three_needs_user_approval(self) -> None:
        errors = self.validator.validate_companion_artifact_v2(self.replayed_implementation_ledger_2_2())
        self.assertIn("REVIEW_CONTINUATION_APPROVAL_MISSING", errors)
        approved = {**self.replayed_implementation_ledger_2_2(), **self.approvals_through(3)}
        errors = self.validator.validate_companion_artifact_v2(approved)
        self.assertNotIn("REVIEW_CONTINUATION_APPROVAL_MISSING", errors)

    def test_ledger_2_2_receipt_commit_order_skips_next_round_check_on_replay(self) -> None:
        approved = {**self.replayed_implementation_ledger_2_2(), **self.approvals_through(3)}
        self.assertEqual(
            ["REVIEW_CANDIDATE_REPLAY"], self.validator.validate_companion_artifact_v2(approved)
        )

    def test_ledger_2_2_risk_acceptance_matrix(self) -> None:
        invalid = ["REVIEW_RISK_ACCEPTANCE_INVALID"]
        accepted = {"evidence": "user accepted the open blockers", "accepted_blocker_ids": ["B-a-2", "B-b-2"]}
        two = ["BLOCKING", "BLOCKING"]
        self.assertEqual(
            [],
            self.validator.validate_companion_artifact_v2(
                self.ledger_2_2(two, "RISK_ACCEPTED", {"risk_acceptance": accepted})
            ),
        )
        cases = {
            "object missing": self.ledger_2_2(two, "RISK_ACCEPTED"),
            "object on another status": self.ledger_2_2(two, "BLOCKED", {"risk_acceptance": accepted}),
            "empty evidence": self.ledger_2_2(
                two, "RISK_ACCEPTED", {"risk_acceptance": {**accepted, "evidence": ""}}
            ),
            "empty set": self.ledger_2_2(
                two, "RISK_ACCEPTED", {"risk_acceptance": {**accepted, "accepted_blocker_ids": []}}
            ),
            "partial set": self.ledger_2_2(
                two, "RISK_ACCEPTED",
                {"risk_acceptance": {**accepted, "accepted_blocker_ids": ["B-a-2"]}},
            ),
            "extra id": self.ledger_2_2(
                two, "RISK_ACCEPTED",
                {"risk_acceptance": {**accepted, "accepted_blocker_ids": ["B-a-2", "B-b-2", "B-a-1"]}},
            ),
            "first round": self.ledger_2_2(
                ["BLOCKING"], "RISK_ACCEPTED",
                {"risk_acceptance": {**accepted, "accepted_blocker_ids": ["B-a-1", "B-b-1"]}},
            ),
        }
        for name, ledger in cases.items():
            with self.subTest(name):
                self.assertEqual(invalid, self.validator.validate_companion_artifact_v2(ledger))

    def test_ledger_2_2_risk_acceptance_does_not_relax_pass_checks(self) -> None:
        accepted = {"evidence": "user accepted", "accepted_blocker_ids": ["B-a-2", "B-b-2"]}
        errors = self.validator.validate_companion_artifact_v2(
            self.ledger_2_2(["BLOCKING", "BLOCKING"], "PASS", {"risk_acceptance": accepted})
        )
        self.assertEqual(["REVIEW_PASS_WITH_OPEN_BLOCKER", "REVIEW_RISK_ACCEPTANCE_INVALID"], errors)

    def test_ledger_2_2_round_limit_is_exempt_only_for_risk_accepted(self) -> None:
        eight = ["BLOCKING"] * 8
        accepted = {
            "evidence": "user accepted the open blockers",
            "accepted_blocker_ids": ["B-a-8", "B-b-8"],
        }
        self.assertEqual(
            [],
            self.validator.validate_companion_artifact_v2(self.ledger_2_2(
                eight, "RISK_ACCEPTED", {**self.approvals_through(8), "risk_acceptance": accepted}
            )),
        )
        self.assertEqual(
            ["REVIEW_LIMIT_REACHED"],
            self.validator.validate_companion_artifact_v2(
                self.ledger_2_2(eight, extra=self.approvals_through(8))
            ),
        )

    def repoint_receipts(self, ledger: dict[str, object], round_number: int, commit: str) -> None:
        for receipt in ledger["receipts"]:
            if receipt["round"] == round_number:
                receipt["scope_evidence"]["source_report_commit_oid"] = commit

    def test_ledger_2_2_receipt_commit_order(self) -> None:
        approvals = self.approvals_through(3)
        valid = self.ledger_2_2(["BLOCKING"] * 3, extra=approvals)
        self.assertEqual([], self.validator.validate_companion_artifact_v2(valid))
        commits = self.ledger_2_2_commits
        # Round k's reports ride with round k+1's revision; the last round's follow its candidate.
        self.assertEqual(commits["candidates"][2], commits["reports"][1])
        self.assertNotEqual(commits["candidates"][3], commits["reports"][3])

        # An old round re-pointed at the latest commit (the historical mistake).
        repointed = self.ledger_2_2(["BLOCKING"] * 3, extra=approvals)
        self.repoint_receipts(repointed, 1, self.ledger_2_2_commits["reports"][3])
        self.assertEqual(
            ["REVIEW_RECEIPT_COMMIT_ORDER"], self.validator.validate_companion_artifact_v2(repointed)
        )
        # The check is not applied to 2.1.0 ledgers.
        self.assertEqual([], self.validate_as(repointed, "2.1.0"))

        # A report commit that is older than its own candidate.
        early = self.ledger_2_2(["BLOCKING"] * 3, extra=approvals)
        self.repoint_receipts(early, 3, self.ledger_2_2_commits["candidates"][1])
        self.assertIn("REVIEW_RECEIPT_COMMIT_ORDER", self.validator.validate_companion_artifact_v2(early))

    def test_ledger_2_2_receipt_commit_order_with_unknown_oid_is_unverifiable(self) -> None:
        ledger = self.ledger_2_2(["BLOCKING", "BLOCKING"])
        self.repoint_receipts(ledger, 1, "0" * 40)
        errors = self.validator.validate_companion_artifact_v2(ledger)
        # The inherited scope check reports the same receipts too.
        self.assertIn("REVIEW_CANDIDATE_ANCESTRY_UNVERIFIABLE", errors)

    def run_companion_cli(self, ledger: dict[str, object]) -> tuple[int, dict[str, object]]:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ledger.json"
            path.write_text(json.dumps(ledger), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(VALIDATOR_PATH), "--companion", str(path)],
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
        return result.returncode, json.loads(result.stdout)

    def test_ledger_2_2_cli_reports_ceremony_without_warnings_for_two_rounds(self) -> None:
        code, output = self.run_companion_cli(self.ledger_2_2(["BLOCKING", None]))
        self.assertEqual(0, code, output)
        self.assertEqual([], output["warnings"])
        ceremony = output["ceremony"]
        self.assertEqual(2, ceremony["rounds"])
        self.assertEqual({"CORE_BLOCKING": 2}, ceremony["findings"])
        self.assertEqual(4, ceremony["report_lines"])
        self.assertEqual(len(self.plan_text_for_revision(2).splitlines()), ceremony["subject_lines"])

    def test_ledger_2_2_cli_warns_on_three_rounds_without_changing_ok(self) -> None:
        code, output = self.run_companion_cli(
            self.ledger_2_2(["BLOCKING"] * 3, extra=self.approvals_through(3))
        )
        self.assertEqual(0, code, output)
        self.assertTrue(output["ok"])
        self.assertEqual(["REVIEW_CEREMONY_HIGH"], output["warnings"])
        self.assertEqual(3, output["ceremony"]["rounds"])

    def test_review_ceremony_warns_when_reports_exceed_twice_the_subject(self) -> None:
        ledger = self.ledger_2_2(["BLOCKING", None])
        root = Path(ledger["candidate"]["git_root"])
        big = subprocess.run(
            ["git", "hash-object", "-w", "--stdin"], cwd=root, input="line\n" * 500,
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        for receipt in ledger["receipts"]:
            receipt["scope_evidence"]["source_report_blob_oid"] = big
        ceremony, warnings = self.validator.review_ceremony(ledger)
        self.assertEqual(2000, ceremony["report_lines"])
        self.assertEqual(["REVIEW_CEREMONY_HIGH"], warnings)

    def test_review_ceremony_marks_unreadable_blob_as_unavailable(self) -> None:
        ledger = self.ledger_2_2(["BLOCKING", None])
        ledger["receipts"][0]["scope_evidence"]["source_report_blob_oid"] = "0" * 40
        ceremony, warnings = self.validator.review_ceremony(ledger)
        self.assertEqual(["REVIEW_CEREMONY_UNAVAILABLE"], warnings)
        self.assertNotIn("report_lines", ceremony)
        self.assertNotIn("subject_lines", ceremony)
        code, output = self.run_companion_cli(ledger)
        self.assertEqual(1, code)
        self.assertFalse(output["ok"])
        self.assertIn("REVIEW_CEREMONY_UNAVAILABLE", output["warnings"])
        self.assertNotIn("REVIEW_CEREMONY_UNAVAILABLE", output["errors"])

    def test_ledger_2_1_and_schema_invalid_outputs_have_no_ceremony(self) -> None:
        older = {**self.ledger_2_2(["BLOCKING", None]), "schema_version": "2.1.0"}
        code, output = self.run_companion_cli(older)
        self.assertEqual(0, code, output)
        self.assertNotIn("ceremony", output)
        self.assertNotIn("warnings", output)
        broken = self.ledger_2_2(["BLOCKING", None])
        broken["status"] = "ACCEPTED"
        code, output = self.run_companion_cli(broken)
        self.assertEqual(1, code)
        self.assertTrue(output["errors"][0].startswith("ARTIFACT_SCHEMA_V2_INVALID"))
        self.assertNotIn("ceremony", output)

    def test_single_round_blocked_ledger_is_accepted(self) -> None:
        self.assertEqual(
            [], self.validator.validate_companion_artifact_v2(self.round_dispositions_ledger(["BLOCKING"], "BLOCKED"))
        )

    def test_single_round_in_review_ledger_is_accepted(self) -> None:
        self.assertEqual(
            [], self.validator.validate_companion_artifact_v2(self.round_dispositions_ledger([None], "IN_REVIEW"))
        )

    def test_single_round_pass_ledger_is_rejected(self) -> None:
        self.assertEqual(
            ["REVIEW_ROUND_COVERAGE_GAP"],
            self.validator.validate_companion_artifact_v2(self.round_dispositions_ledger([None], "PASS")),
        )

    def test_corrective_confirmation_round_is_accepted_once(self) -> None:
        self.assertEqual(
            [],
            self.validator.validate_companion_artifact_v2(
                self.round_dispositions_ledger(["BLOCKING", "CORRECTIVE", None], "PASS")
            ),
        )

    def test_corrective_confirmation_round_cannot_chain(self) -> None:
        self.assertEqual(
            ["REVIEW_BLOCKING_CLOSURE_NOT_REQUIRED"],
            self.validator.validate_companion_artifact_v2(
                self.round_dispositions_ledger(["BLOCKING", "CORRECTIVE", "CORRECTIVE", None], "PASS")
            ),
        )

    def test_round_three_without_corrective_finding_still_not_required(self) -> None:
        self.assertEqual(
            ["REVIEW_BLOCKING_CLOSURE_NOT_REQUIRED"],
            self.validator.validate_companion_artifact_v2(
                self.round_dispositions_ledger(["BLOCKING", None, None], "PASS")
            ),
        )

    def test_corrective_confirmation_round_requires_changed_candidate(self) -> None:
        errors = self.validator.validate_companion_artifact_v2(
            self.round_dispositions_ledger(["BLOCKING", "CORRECTIVE", None], "PASS", [1, 2, 2])
        )
        self.assertIn("REVIEW_CORRECTIVE_CONFIRMATION_CANDIDATE_UNCHANGED", errors)

    def test_implementation_source_progression_accepts_blocker_driven_descendant(self) -> None:
        self.assertEqual(
            [],
            self.validator.validate_companion_artifact_v2(self.implementation_source_ledger()),
        )

    def test_implementation_source_progression_negative_matrix(self) -> None:
        unchanged = self.implementation_source_ledger()
        previous = copy.deepcopy(unchanged["receipts"][0]["candidate"])
        unchanged["candidate"] = copy.deepcopy(previous)
        for receipt in unchanged["receipts"][2:]:
            receipt["candidate"] = copy.deepcopy(previous)
        self.assertEqual(
            ["BLOCKER_CLOSURE_CANDIDATE_UNCHANGED"],
            self.validator.validate_companion_artifact_v2(unchanged),
        )

        unnecessary = self.implementation_source_ledger()
        for receipt in unnecessary["receipts"][:2]:
            receipt["findings"] = []
            receipt["verdict"] = "PASS"
        self.assertEqual(
            ["REVIEW_IMPLEMENTATION_SOURCE_ADVANCE_NOT_REQUIRED"],
            self.validator.validate_companion_artifact_v2(unnecessary),
        )

        ancestor = self.implementation_source_ledger()
        previous_commit = ancestor["receipts"][0]["candidate"]["commit"]
        current_commit = ancestor["receipts"][2]["candidate"]["commit"]
        for receipt in ancestor["receipts"][:2]:
            receipt["candidate"]["commit"] = current_commit
        for receipt in ancestor["receipts"][2:]:
            receipt["candidate"]["commit"] = previous_commit
        ancestor["candidate"]["commit"] = previous_commit
        self.assertEqual(
            ["REVIEW_CANDIDATE_COMMIT_NOT_DESCENDANT"],
            self.validator.validate_companion_artifact_v2(ancestor),
        )

        replay = self.implementation_source_ledger()
        replay["required_rounds"] = [1, 2, 3]
        replay_candidate = copy.deepcopy(replay["receipts"][0]["candidate"])
        for index, source in enumerate(replay["receipts"][:2], start=4):
            receipt = copy.deepcopy(source)
            receipt["round"] = 3
            receipt["candidate"] = copy.deepcopy(replay_candidate)
            receipt["session_id"] = f"session-{index}"
            receipt["findings"] = []
            receipt["verdict"] = "PASS"
            replay["receipts"].append(receipt)
        replay["candidate"] = replay_candidate
        self.assertEqual(
            ["REVIEW_CANDIDATE_REPLAY"],
            self.validator.validate_companion_artifact_v2(replay),
        )

    def retargeted_implementation_ledger(
        self, commit: str, subject_path: str, revision: str
    ) -> dict[str, object]:
        # Round 2 is re-pointed at another (real) candidate of the fixture history.
        ledger = self.implementation_source_ledger()
        replacement = {
            "git_root": ledger["candidate"]["git_root"],
            "commit": commit,
            "subject_path": subject_path,
            "document_revision": revision,
        }
        ledger["candidate"] = copy.deepcopy(replacement)
        for receipt in ledger["receipts"]:
            if receipt["round"] == 2:
                receipt["candidate"] = copy.deepcopy(replacement)
                receipt["actual_read_scope"] = sorted(
                    {subject_path, receipt["scope_evidence"]["source_report"]}
                )
                receipt["scope_evidence"]["direct_repo_paths"] = list(
                    receipt["actual_read_scope"]
                )
        return ledger

    def test_characterization_candidate_commit_not_advanced(self) -> None:
        ledger = self.round_dispositions_ledger(["BLOCKING", "BLOCKING"], "BLOCKED")
        first = ledger["receipts"][0]["candidate"]
        for receipt in ledger["receipts"]:
            if receipt["round"] == 2:
                receipt["candidate"]["commit"] = first["commit"]
        ledger["candidate"]["commit"] = first["commit"]
        errors = self.validator.validate_companion_artifact_v2(ledger)
        self.assertIn("REVIEW_CANDIDATE_COMMIT_NOT_ADVANCED", errors)

    def test_characterization_implementation_subject_not_plan(self) -> None:
        ledger = self.retargeted_implementation_ledger(
            self.repo_tokens["@COMMIT_DESIGN_0_1@"], SUBJECT_DESIGN_PATH, "Draft 0.1"
        )
        errors = self.validator.validate_companion_artifact_v2(ledger)
        self.assertIn("REVIEW_IMPLEMENTATION_SUBJECT_NOT_PLAN", errors)

    def test_characterization_implementation_revision_drift(self) -> None:
        ledger = self.retargeted_implementation_ledger(
            self.repo_tokens["@COMMIT_PLAN_0_1@"], SUBJECT_PLAN_PATH, "Draft 0.1"
        )
        errors = self.validator.validate_companion_artifact_v2(ledger)
        self.assertIn("REVIEW_IMPLEMENTATION_REVISION_DRIFT", errors)
        self.assertNotIn("REVIEW_IMPLEMENTATION_SUBJECT_DRIFT", errors)

    def test_characterization_implementation_subject_drift(self) -> None:
        # Same revision label, different plan blob.
        ledger = self.retargeted_implementation_ledger(
            self.repo_tokens["@COMMIT_PLAN_0_3@"], SUBJECT_PLAN_PATH, "Draft 0.3"
        )
        errors = self.validator.validate_companion_artifact_v2(ledger)
        self.assertIn("REVIEW_IMPLEMENTATION_SUBJECT_DRIFT", errors)
        self.assertNotIn("REVIEW_IMPLEMENTATION_REVISION_DRIFT", errors)

    def test_characterization_candidate_ancestry_unverifiable(self) -> None:
        authority_class = self.validator.git_candidate_revision._GitAuthority
        original = authority_class.run

        def failing_merge_base(authority, root, *args):
            if args and args[0] == "merge-base":
                return None
            return original(authority, root, *args)

        with unittest.mock.patch.object(authority_class, "run", failing_merge_base):
            errors = self.validator.validate_companion_artifact_v2(
                self.implementation_source_ledger()
            )
        self.assertEqual(["REVIEW_CANDIDATE_ANCESTRY_UNVERIFIABLE"], errors)

    def test_review_ledger_2_1_document_progression_matches_2_0_semantics(self) -> None:
        explicit = self.implementation_source_ledger()
        explicit["candidate_progression"] = "DOCUMENT_REVISION"
        expected = ["REVIEW_CANDIDATE_REVISION_NOT_INCREASING"]
        self.assertEqual(expected, self.validator.validate_companion_artifact_v2(explicit))
        self.assertEqual(expected, self.validator.validate_companion_artifact(explicit))
        self.assertEqual(expected, self.validator.validate_default_companion_artifact(explicit))

        legacy = copy.deepcopy(explicit)
        legacy["schema_version"] = "2.0.0"
        legacy.pop("candidate_progression")
        for receipt in legacy["receipts"]:
            receipt.pop("scope_evidence")
        self.assertEqual(expected, self.validator.validate_companion_artifact_v2(legacy))

    def test_review_scope_external_git_and_report_declaration_matrix(self) -> None:
        ledger = self.implementation_source_ledger()
        git_input = {
            "kind": "GIT_PATH_AT_COMMIT",
            "git_root": self.repo_tokens["@GIT_ROOT@"],
            "commit_oid": self.repo_tokens["@IMPL_PREVIOUS_COMMIT@"],
            "subject_path": IMPL_PLAN_PATH,
            "git_mode": "100644",
            "blob_oid": self.impl_plan_blob,
            "purpose": "bind the approved historical plan",
        }
        ledger["receipts"][0]["scope_evidence"]["external_inputs"] = [git_input]
        self.assertEqual([], self.validator.validate_companion_artifact_v2(ledger))

        wrong_mode = copy.deepcopy(ledger)
        wrong_mode["receipts"][0]["scope_evidence"]["external_inputs"][0][
            "git_mode"
        ] = "100755"
        self.assertEqual(
            ["REVIEW_SCOPE_EXTERNAL_GIT_PATH_IDENTITY_MISMATCH"],
            self.validator.validate_companion_artifact_v2(wrong_mode),
        )
        tree_object = copy.deepcopy(ledger)
        tree_object["receipts"][0]["scope_evidence"]["external_inputs"][0][
            "commit_oid"
        ] = self.impl_tree_oid
        self.assertEqual(
            ["REVIEW_SCOPE_EXTERNAL_GIT_COMMIT_TYPE_MISMATCH"],
            self.validator.validate_companion_artifact_v2(tree_object),
        )

        report = self.implementation_source_ledger()
        root = "C:/idev/other-workspace/tool/tmp/skill-validate-deps"
        excerpt = R01_DEPENDENCY_EXCERPT
        declaration = {
            "kind": "FILESYSTEM_REPORT_DECLARATION",
            "source_root": root,
            "identity_claims": [{"claim_key": "PYTHONPATH_ROOT", "claim_value": root}],
            "evidence_excerpt": excerpt,
            "evidence_excerpt_sha256": "sha256:" + hashlib.sha256(excerpt.encode("utf-8")).hexdigest(),
            "purpose": "bind the R01 dependency-root declaration",
        }
        report["receipts"][0]["scope_evidence"]["external_inputs"] = [declaration]
        self.assertEqual([], self.validator.validate_companion_artifact_v2(report))
        wrong_excerpt = copy.deepcopy(report)
        wrong_excerpt["receipts"][0]["scope_evidence"]["external_inputs"][0][
            "evidence_excerpt_sha256"
        ] = "sha256:" + "0" * 64
        self.assertEqual(
            ["REVIEW_SCOPE_EXTERNAL_FILESYSTEM_REPORT_IDENTITY_MISMATCH"],
            self.validator.validate_companion_artifact_v2(wrong_excerpt),
        )

        projection = self.implementation_source_ledger()
        projection["receipts"][0]["scope_evidence"]["direct_repo_paths"].append("README.md")
        self.assertEqual(
            ["REVIEW_SCOPE_PROJECTION_MISMATCH"],
            self.validator.validate_companion_artifact_v2(projection),
        )

        report_blob = self.implementation_source_ledger()
        report_blob["receipts"][0]["scope_evidence"]["source_report_blob_oid"] = "0" * 40
        self.assertEqual(
            [
                "REVIEW_SCOPE_SOURCE_REPORT_IDENTITY_MISMATCH",
                "REVIEW_SCOPE_SOURCE_REPORT_UNVERIFIABLE",
            ],
            self.validator.validate_companion_artifact_v2(report_blob),
        )

    def test_implementation_source_sibling_and_merge_range_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            run_git(root, "init", "-b", "main")
            run_git(root, "config", "user.name", "IDEV-STD Test")
            run_git(root, "config", "user.email", "idev-std-test@example.invalid")
            plan_path = "docs/plans/fixture-plan.md"
            plan = root / plan_path
            plan.parent.mkdir(parents=True)
            plan.write_text(
                "<!-- template_id: plan; template_version: 1.1.0 -->\n"
                "# Fixture plan\n\n> 状态：Draft 0.3 / 待实施\n\n## 修订记录\n\n"
                "| 版本 | 日期 | 作者 | 摘要 |\n|---|---|---|---|\n"
                "| 0.3 | 2026-08-08 | Test | active |\n| 0.2 | 2026-08-07 | Test | prior |\n",
                encoding="utf-8",
            )
            report_paths = [
                "docs/review/r01-standards.md", "docs/review/r01-spec.md",
                "docs/review/r02-standards.md", "docs/review/r02-spec.md",
            ]
            for path in report_paths:
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(f"# {path}\n", encoding="utf-8")
            source_root = "D:/historical/dependencies"
            files = [{"path": "yaml/__init__.py", "bytes": 12, "sha256": "a" * 64}]
            dependency_receipt = {
                "artifact_type": "gcrc_validation_dependency_receipt",
                "schema_version": "1.0.0",
                "status": "PASS",
                "source_snapshot": {
                    "authority": "NON_AUTHORITATIVE_COPY_SOURCE_ONLY",
                    "file_count": 1,
                    "files": files,
                    "path": source_root,
                },
            }
            raw_receipt = json.dumps(
                dependency_receipt, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            receipt_digest = "sha256:" + hashlib.sha256(raw_receipt).hexdigest()
            projection = {
                "source_root": source_root,
                "entries": [{
                    "path": files[0]["path"], "size_bytes": files[0]["bytes"],
                    "sha256": "sha256:" + files[0]["sha256"],
                }],
            }
            projection_digest = "sha256:" + hashlib.sha256(
                json.dumps(projection, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            snapshot_path = "docs/review/evidence/dependency-receipt.snapshot.json"
            snapshot = root / snapshot_path
            snapshot.parent.mkdir(parents=True, exist_ok=True)
            snapshot.write_text(
                json.dumps({
                    "artifact_type": "external_receipt_snapshot",
                    "schema_version": "1.0.0",
                    "encoding": "BASE64_RFC4648_PADDED",
                    "decoded_sha256": receipt_digest,
                    "raw_bytes_base64": base64.b64encode(raw_receipt).decode("ascii"),
                }, sort_keys=True, separators=(",", ":")),
                encoding="utf-8",
            )
            (root / "reference.txt").write_text("reviewed\n", encoding="utf-8")
            manifest_path = "docs/review/evidence/commit-diff.scope.json"
            manifest_payload = {
                "artifact_type": "review_scope_manifest",
                "schema_version": "1.0.0",
                "scope_kind": "COMMIT_DIFF",
                "entries": ["reference.txt"],
            }
            manifest_raw = json.dumps(
                manifest_payload, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            (root / manifest_path).write_bytes(manifest_raw)
            manifest_digest = "sha256:" + hashlib.sha256(manifest_raw).hexdigest()
            run_git(root, "add", "--", "docs")
            run_git(root, "commit", "-m", "test: add immutable plan and reports")
            base = run_git(root, "rev-parse", "HEAD")
            report_blobs = [run_git(root, "rev-parse", f"{base}:{path}") for path in report_paths]

            (root / "source.txt").write_text("main\n", encoding="utf-8")
            run_git(root, "add", "--", "source.txt")
            run_git(root, "commit", "-m", "test: main source advance")
            main_advance = run_git(root, "rev-parse", "HEAD")

            run_git(root, "switch", "-c", "side", base)
            (root / "side.txt").write_text("side\n", encoding="utf-8")
            run_git(root, "add", "--", "side.txt")
            run_git(root, "commit", "-m", "test: sibling source advance")
            sibling = run_git(root, "rev-parse", "HEAD")

            def ledger(previous: str, current: str) -> dict[str, object]:
                value = self.implementation_source_ledger()
                for index, receipt in enumerate(value["receipts"]):
                    round_number = receipt["round"]
                    receipt["candidate"] = {
                        "git_root": str(root),
                        "commit": previous if round_number == 1 else current,
                        "subject_path": plan_path,
                        "document_revision": "Draft 0.3",
                    }
                    direct = sorted([plan_path, report_paths[index]])
                    receipt["actual_read_scope"] = direct
                    evidence = receipt["scope_evidence"]
                    evidence["source_report"] = report_paths[index]
                    evidence["source_report_commit_oid"] = base
                    evidence["source_report_blob_oid"] = report_blobs[index]
                    evidence["direct_repo_paths"] = direct
                value["candidate"] = copy.deepcopy(value["receipts"][2]["candidate"])
                return value

            snapshot_ledger = ledger(base, main_advance)
            snapshot_input = {
                "kind": "FILESYSTEM_SNAPSHOT_RECEIPT",
                "source_root": source_root,
                "receipt_snapshot_path": snapshot_path,
                "receipt_sha256": receipt_digest,
                "snapshot_pointer": "/source_snapshot",
                "projection_sha256": projection_digest,
                "entry_count": 1,
                "authority": "NON_AUTHORITATIVE_COPY_SOURCE_ONLY",
                "purpose": "bind historical dependency bytes",
            }
            snapshot_ledger["receipts"][0]["scope_evidence"]["external_inputs"] = [
                snapshot_input
            ]
            for receipt in snapshot_ledger["receipts"]:
                self.assertEqual(
                    receipt["actual_read_scope"], receipt["scope_evidence"]["direct_repo_paths"]
                )
            self.assertEqual([], self.validator.validate_companion_artifact_v2(snapshot_ledger))
            wrong_projection = copy.deepcopy(snapshot_ledger)
            wrong_projection["receipts"][0]["scope_evidence"]["external_inputs"][0][
                "projection_sha256"
            ] = "sha256:" + "0" * 64
            self.assertEqual(
                ["REVIEW_SCOPE_EXTERNAL_FILESYSTEM_SNAPSHOT_MISMATCH"],
                self.validator.validate_companion_artifact_v2(wrong_projection),
            )
            wrong_raw = copy.deepcopy(snapshot_ledger)
            wrong_raw["receipts"][0]["scope_evidence"]["external_inputs"][0][
                "receipt_sha256"
            ] = "sha256:" + "0" * 64
            self.assertEqual(
                ["REVIEW_SCOPE_EXTERNAL_FILESYSTEM_RECEIPT_INVALID"],
                self.validator.validate_companion_artifact_v2(wrong_raw),
            )
            wrong_count = copy.deepcopy(snapshot_ledger)
            wrong_count["receipts"][0]["scope_evidence"]["external_inputs"][0][
                "entry_count"
            ] = 2
            self.assertEqual(
                ["REVIEW_SCOPE_EXTERNAL_FILESYSTEM_SNAPSHOT_MISMATCH"],
                self.validator.validate_companion_artifact_v2(wrong_count),
            )
            envelope_text = snapshot.read_text(encoding="utf-8")
            envelope = json.loads(envelope_text)
            envelope["raw_bytes_base64"] += "\n"
            snapshot.write_text(json.dumps(envelope, separators=(",", ":")), encoding="utf-8")
            self.assertEqual(
                ["REVIEW_SCOPE_EXTERNAL_FILESYSTEM_RECEIPT_INVALID"],
                self.validator.validate_companion_artifact_v2(snapshot_ledger),
            )
            snapshot.write_text(envelope_text, encoding="utf-8")

            manifest_ledger = ledger(base, main_advance)
            evidence = manifest_ledger["receipts"][0]["scope_evidence"]
            evidence["expanded_repo_manifests"] = [{
                "path": manifest_path,
                "sha256": manifest_digest,
                "entry_count": 1,
                "scope_kind": "COMMIT_DIFF",
            }]
            manifest_ledger["receipts"][0]["actual_read_scope"] = sorted(
                [*evidence["direct_repo_paths"], "reference.txt"]
            )
            self.assertEqual([], self.validator.validate_companion_artifact_v2(manifest_ledger))
            for field, value in (
                ("sha256", "sha256:" + "0" * 64),
                ("entry_count", 2),
                ("scope_kind", "PROCESS_RECEIPT"),
            ):
                invalid_manifest = copy.deepcopy(manifest_ledger)
                invalid_manifest["receipts"][0]["scope_evidence"][
                    "expanded_repo_manifests"
                ][0][field] = value
                self.assertEqual(
                    ["REVIEW_SCOPE_MANIFEST_INVALID"],
                    self.validator.validate_companion_artifact_v2(invalid_manifest),
                )

            self.assertEqual(
                ["REVIEW_CANDIDATE_COMMIT_NOT_DESCENDANT"],
                self.validator.validate_companion_artifact_v2(ledger(main_advance, sibling)),
            )

            run_git(root, "switch", "main")
            run_git(root, "merge", "--no-ff", "side", "-m", "test: merge source range")
            merge_commit = run_git(root, "rev-parse", "HEAD")
            self.assertEqual(
                ["REVIEW_IMPLEMENTATION_MERGE_RANGE_UNSUPPORTED"],
                self.validator.validate_companion_artifact_v2(ledger(base, merge_commit)),
            )

    def test_active_version_surface_registry_exact_cover(self) -> None:
        # The registry moves to every release; read the current version
        # instead of a literal (a literal here is itself an unregistered surface).
        current = json.loads((PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
        findings = self.project_validator.validate_version_surface_registry_v2(PLUGIN_ROOT)
        self.assertEqual([], [item.as_dict() for item in findings])

        registry = self.producer.strict_json_loads(V2_REGISTRY_PATH.read_bytes())
        # Template versions are independent surfaces whose value may happen to
        # equal the plugin release (review/blocker/decision templates are 1.1.0).
        plugin_surfaces = [
            surface for surface in registry["surfaces"]
            if surface["kind"] not in {"template-header", "template-index"}
        ]
        active_plugin_surfaces = {
            surface["surface_id"]
            for surface in plugin_surfaces
            if surface["target_value"] == current
        }
        self.assertEqual(13, len(active_plugin_surfaces))
        active_plugin_paths = {
            surface["path"]
            for surface in plugin_surfaces
            if surface["target_value"] == current
        }
        self.assertEqual(
            {
                "README.md",
                "plugins/inhere-dev-standards/.claude-plugin/plugin.json",
                "plugins/inhere-dev-standards/.codex-plugin/plugin.json",
                "plugins/inhere-dev-standards/scripts/tests/test_resolver_core.py",
                "plugins/inhere-dev-standards/scripts/tests/test_schema_contracts.py",
                "plugins/inhere-dev-standards/scripts/validate_project.py",
                "plugins/inhere-dev-standards/standards-catalog.json",
            },
            active_plugin_paths,
        )
        self.assertEqual(
            {current},
            {
                surface["current_value"]
                for surface in plugin_surfaces
                if surface["target_value"] == current
            },
        )
        active_template_paths = {
            surface["path"]
            for surface in registry["surfaces"]
            if (
                surface["surface_id"]
                in {
                    "version-surface-doc-design-header",
                    "version-surface-doc-design-index",
                    "version-surface-doc-plan-header",
                    "version-surface-doc-plan-index",
                }
                and surface["target_value"] in {"1.2.0", "1.3.0", "1.3.1"}
            )
        }
        self.assertEqual(
            {
                "plugins/inhere-dev-standards/skills/inhere-doc-workflow/assets/templates/design.md",
                "plugins/inhere-dev-standards/skills/inhere-doc-workflow/assets/templates/plan.md",
                "plugins/inhere-dev-standards/skills/inhere-doc-workflow/templates.json",
            },
            active_template_paths,
        )

        repository_root = PLUGIN_ROOT.parents[1]
        historical_target = "plugins/inhere-dev-standards/scripts/git_candidate_revision.py"
        text = (repository_root / historical_target).read_text(encoding="utf-8")
        self.assertEqual(
            0,
            len(self.project_validator._v2_historical_plugin_version_spans(historical_target, text)),
            historical_target,
        )
        self.assertEqual(
            {},
            self.project_validator._v2_unclassified_version_counts(
                historical_target, text, {"0.11.1", "0.13.1", "0.13.2"}
            ),
            historical_target,
        )
        stale = text + '\nACTIVE_PLUGIN_VERSION = "0.13.1"\n'
        self.assertEqual(
            {"0.13.1": 1},
            self.project_validator._v2_unclassified_version_counts(
                historical_target, stale, {"0.13.1", "0.13.2"}
            ),
        )

    def test_v2_schema_and_active_fixtures_have_no_generic_hash_identity(self) -> None:
        schema = load_json(V2_SCHEMA_PATH)
        self.assertEqual("2.0.0", schema["$defs"]["git_candidate"]["properties"]["schema_version"]["const"])
        serialized = json.dumps(schema, sort_keys=True)
        for forbidden in (
            "artifact_sha256", "candidate_sha256", "criteria_sha256",
            "package_hashes", "baseline_sha256", "member_hashes",
        ):
            self.assertNotIn(forbidden, serialized)
        for filename in FIXTURE_FILES:
            payload = self.load_fixture(filename)
            self.assertEqual("1.0.0", payload["schema_version"])
            self.assertEqual("2.0.0", payload["active_schema_version"])
            self.assertTrue(payload["v2_artifact_cases"])

    def test_all_v2_fixture_cases_dispatch_with_expected_errors(self) -> None:
        for filename in FIXTURE_FILES:
            payload = self.load_fixture(filename)
            materialized: dict[str, dict[str, object]] = {}
            for case in payload["v2_artifact_cases"]:
                if "artifact" in case:
                    artifact = copy.deepcopy(case["artifact"])
                else:
                    artifact = copy.deepcopy(materialized[case["base_case"]])
                    mutations = (
                        case["mutations"]
                        if "mutations" in case
                        else [case["mutation"]]
                    )
                    for mutation in mutations:
                        if "receipt_index" in mutation:
                            target = artifact["receipts"][mutation["receipt_index"]]
                            if "candidate_field" in mutation:
                                target["candidate"][mutation["candidate_field"]] = mutation["value"]
                            elif "finding_index" in mutation:
                                target["findings"][mutation["finding_index"]][mutation["field"]] = mutation["value"]
                            else:
                                target[mutation["field"]] = mutation["value"]
                        elif "surface_index" in mutation:
                            target = artifact["surfaces"][mutation["surface_index"]]
                            if "delete_field" in mutation:
                                del target[mutation["delete_field"]]
                            else:
                                target[mutation["field"]] = mutation["value"]
                        elif "discovery_index" in mutation:
                            artifact["discoveries"][mutation["discovery_index"]][mutation["field"]] = mutation["value"]
                        else:
                            artifact[mutation["field"]] = mutation["value"]
                materialized[case["case_id"]] = artifact
                errors = self.validator.validate_companion_artifact(artifact)
                codes = {error.split(":", 1)[0] for error in errors}
                with self.subTest(case_id=case["case_id"]):
                    self.assertEqual(set(case["expected_errors"]), codes)

    def test_default_builders_round_trip_all_v2_artifact_types(self) -> None:
        sources: list[dict[str, object]] = []
        for filename, case_ids in (
            ("document-workflow-cases.json", {"v2-git-candidate-valid", "v2-version-surface-registry-valid"}),
            ("review-loop-cases.json", {"v2-review-ledger-subject-round-closure-valid"}),
            ("plan-closure-cases.json", {"v2-workspace-baseline-valid", "v2-progress-operational-discovery-valid"}),
        ):
            payload = self.load_fixture(filename)
            sources.extend(
                copy.deepcopy(case["artifact"])
                for case in payload["v2_artifact_cases"]
                if case["case_id"] in case_ids
            )
        self.assertEqual(5, len(sources))
        for expected in sources:
            payload = {
                key: value for key, value in expected.items()
                if key not in {"artifact_type", "schema_version"}
            }
            produced = self.producer.build_default_document_artifact(
                expected["artifact_type"], payload
            )
            with self.subTest(artifact_type=expected["artifact_type"]):
                self.assertEqual(expected, produced)
                self.assertEqual([], self.validator.validate_default_companion_artifact(produced))
                self.assertNotIn("artifact_sha256", json.dumps(produced, sort_keys=True))

    def test_companion_cli_is_v2_only_and_bootstrap_cli_is_absent(self) -> None:
        candidate = copy.deepcopy(self.load_fixture(
            "document-workflow-cases.json"
        )["v2_artifact_cases"][0]["artifact"])
        request = {
            "artifact_type": "git_candidate",
            "payload": {
                key: value for key, value in candidate.items()
                if key not in {"artifact_type", "schema_version"}
            },
        }
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            input_path = root / "request.json"
            output_path = root / "candidate.json"
            input_path.write_text(json.dumps(request), encoding="utf-8")
            self.assertEqual(0, self.producer.main([
                "companion", "--input", str(input_path), "--output", str(output_path),
            ]))
            self.assertEqual(candidate, load_json(output_path))
            with self.assertRaises(SystemExit):
                self.producer.main([
                    "bootstrap-companion", "--input", str(input_path), "--output", str(output_path),
                ])

    def test_validate_document_cli_routes_companion_to_active_strict_validator(self) -> None:
        active = copy.deepcopy(self.load_fixture(
            "document-workflow-cases.json"
        )["v2_artifact_cases"][0]["artifact"])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            active_path = root / "active.json"
            active_path.write_text(json.dumps(active), encoding="utf-8")
            accepted = subprocess.run(
                [sys.executable, str(VALIDATOR_PATH), "--companion", str(active_path)],
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(0, accepted.returncode, accepted.stdout + accepted.stderr)
            self.assertEqual({"ok": True, "errors": []}, json.loads(accepted.stdout))

            legacy_path = root / "legacy.json"
            legacy_path.write_text(json.dumps({"schema_version": "1.0.0"}), encoding="utf-8")
            legacy = subprocess.run(
                [sys.executable, str(VALIDATOR_PATH), "--companion", str(legacy_path)],
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(1, legacy.returncode, legacy.stdout + legacy.stderr)
            self.assertEqual(
                ["ARTIFACT_SCHEMA_VERSION_UNSUPPORTED"],
                json.loads(legacy.stdout)["errors"],
            )

            positional = subprocess.run(
                [sys.executable, str(VALIDATOR_PATH), str(active_path)],
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(2, positional.returncode)
            self.assertIn(
                "provide --check-bundle, --companion PATH, or --kind KIND DOCUMENT",
                positional.stderr,
            )

    def test_v1_artifact_is_rejected_and_production_exports_are_absent(self) -> None:
        errors = self.validator.validate_default_companion_artifact({"schema_version": "1.0.0"})
        self.assertEqual(["ARTIFACT_SCHEMA_VERSION_UNSUPPORTED"], errors)
        self.assertEqual([], sorted(
            name for name in FORBIDDEN_V1_EXPORTS if hasattr(self.producer, name)
        ))
        source = PRODUCER_PATH.read_text(encoding="utf-8")
        self.assertNotIn("bootstrap-companion", source)
        self.assertNotIn("verify_version_surface_gate", source)

    def test_plan_capability_discovery_allows_omitting_placeholder_tables_without_new_module(self) -> None:
        reuse_only = """## 范围、排除项与授权

- `host_or_non_offline_action=NOT_APPLICABLE`

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | reuse | existing owner | yes | none | `DIRECT_REUSE` | none | owner=one;lifecycle=existing |
| CAP-02 | extension | existing owner | partial | owner extension | `OWNER_EXTENSION` | none | owner=one;lifecycle=existing |
"""
        self.assertEqual([], self.validator._validate_plan_capability_discovery(reuse_only, False))

        with_candidates_only = reuse_only + """
### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NONE | none | none | none | none | none | none | none | none |
"""
        self.assertEqual(
            [], self.validator._validate_plan_capability_discovery(with_candidates_only, False)
        )

        # Kept optional table with invalid header or row must still fail closed.
        broken_optional = reuse_only + """
### Rejected new tools

| wrong_column |
|---|
| NONE |
"""
        self.assertEqual(
            ["CAPABILITY_DISCOVERY_MISSING"],
            self.validator._validate_plan_capability_discovery(broken_optional, False),
        )

        # Complete three-table legacy plan with MINIMAL_NEW_MODULE still passes,
        # while omitting either subtable with MINIMAL_NEW_MODULE fails closed.
        full = self.capability_plan_text()
        self.assertEqual([], self.validator._validate_plan_capability_discovery(full, False))
        for mutation in ("remove-candidates-table", "remove-rejected-table"):
            with self.subTest(mutation=mutation):
                self.assertEqual(
                    ["CAPABILITY_DISCOVERY_MISSING"],
                    self.validator._validate_plan_capability_discovery(
                        self.mutate_capability_plan(full, mutation), False
                    ),
                )

    def test_v2_registry_rebuilds(self) -> None:
        active = self.producer.strict_json_loads(V2_REGISTRY_PATH.read_bytes())
        rebuilt = self.producer.build_version_surface_registry_v2(
            registry_version=active["registry_version"],
            surfaces=active["surfaces"],
            unrelated_literals=active.get("unrelated_literals"),
        )
        self.assertEqual(active, rebuilt)

    def test_strict_json_rejects_duplicate_keys_and_nonfinite_numbers(self) -> None:
        with self.assertRaisesRegex(Exception, "JSON_DUPLICATE_KEY"):
            self.producer.strict_json_loads('{"owner":"a","owner":"b"}')
        with self.assertRaisesRegex(Exception, "JSON_NON_FINITE_NUMBER"):
            self.producer.strict_json_loads('{"value":NaN}')


if __name__ == "__main__":
    unittest.main()
