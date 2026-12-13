"""Workspace local rules (LR ids), idevstd-check blocks and lint source collection."""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "integration"))
from _support import PLUGIN_ROOT, RULE_PACK_FIXTURE  # noqa: E402

REPO_TMP = PLUGIN_ROOT.parents[1] / "tmp"
SCRIPTS = PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


resolver = _load("standards_local_rules", SCRIPTS / "standards.py")
launcher = _load("trusted_launcher_local_rules", SCRIPTS / "trusted_launcher.py")

CHECK = {
    "kind": "forbid_pattern", "files": ["**/*.go"], "level": "warn",
    "params": {"regex": "TODO", "scope": "line"},
    "examples": {"fail": [{"path": "a.go", "content": "// TODO"}], "pass": [{"path": "a.go", "content": "ok"}]},
}
LINES = {"kind": "max_lines", "files": ["**/*.go"], "level": "error", "params": {"max": 500}}
RULES = f"""# 本工作区规则

## LR001 不留 TODO（lint：warn）

正文。
```json idevstd-check
{json.dumps(CHECK, ensure_ascii=False)}
```

## LR002 纯文字规则

没有检查块。

## LR003 文件规模
```json idevstd-check
{json.dumps(LINES, ensure_ascii=False)}
```
"""


def codes(call) -> str:
    try:
        call()
    except resolver.StandardsError as exc:
        return exc.code
    return ""


class LocalRulesTestCase(unittest.TestCase):
    def setUp(self) -> None:
        REPO_TMP.mkdir(exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=REPO_TMP, prefix="local-rules-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.ws = self.root / "ws"
        (self.ws / "docs").mkdir(parents=True)
        (self.ws / "CLAUDE.md").write_text("# entry\n", encoding="utf-8")
        self.rules_path = self.ws / "docs" / "local-rules.md"
        self.rules_path.write_text(RULES, encoding="utf-8")

    def write_manifest(self, **extra) -> None:
        manifest = {
            "$schema": "inhere-dev-standards://workspace-manifest/v1",
            "profiles": ["go-tools"], "local_context": [], "exceptions": [],
            "local_rules": ["docs/local-rules.md"],
        }
        manifest.update(extra)
        manifest = {key: value for key, value in manifest.items() if value is not None}
        (self.ws / "standards.json").write_text(json.dumps(manifest), encoding="utf-8")

    def resolve(self) -> dict:
        return resolver.resolve_workspace(self.ws, ["explain"], str(PLUGIN_ROOT))

    def snapshot(self):
        return resolver._build_resolution_snapshot(self.ws, ["explain"], str(PLUGIN_ROOT))

    def exception(self, **fields) -> dict:
        return {"id": "ex-1", "reason": "r", "approved_by": "me", **fields}


class LocalRulesLoadTests(LocalRulesTestCase):
    def test_declared_rules_are_resolved_and_delivered(self) -> None:
        self.write_manifest()
        result = self.resolve()
        self.assertEqual([str(self.rules_path)], result["local_rule_files"])
        effective = {item["rule_id"]: item for item in result["effective_rules"]}
        self.assertEqual("local:docs/local-rules.md", effective["LR001"]["source_module"])
        self.assertIn("LR002", effective)
        snapshot = self.snapshot()
        kinds = [item["kind"] for item in snapshot.required_resources]
        self.assertIn("local_rule", kinds)
        payloads = resolver._semantic_resource_payloads(snapshot, PLUGIN_ROOT)
        delivered = [meta["kind"] for meta, _ in payloads]
        self.assertIn("local_rule", delivered)
        self.assertEqual(1, delivered.count("local_notice"))
        self.assertLess(delivered.index("local_notice"), delivered.index("local_rule"))
        raw = dict((meta["kind"], raw) for meta, raw in payloads)
        self.assertEqual(RULES.encode("utf-8"), raw["local_rule"])

    def test_without_declaration_nothing_changes(self) -> None:
        self.write_manifest(local_rules=None)
        result = self.resolve()
        self.assertNotIn("local_rule_files", result)
        self.assertFalse([item for item in result["effective_rules"] if item["rule_id"].startswith("LR")])

    def test_editing_a_local_rule_file_changes_the_fingerprint(self) -> None:
        self.write_manifest()
        before = self.resolve()["session_fingerprint"]
        # Body-only edit: rule IDs and effective_rules stay the same, so only the
        # file hash can move the fingerprint.
        self.rules_path.write_text(RULES + "\n补充说明。\n", encoding="utf-8")
        self.assertNotEqual(before, self.resolve()["session_fingerprint"])

    def test_invalid_declarations(self) -> None:
        cases = {
            "non-LR id": ("## SR9999 x\n\n正文\n", "LOCAL_RULES_INVALID"),
            "duplicate id": ("## LR001 a\n\nx\n\n## LR001 b\n\ny\n", "LOCAL_RULES_INVALID"),
            "bad block json": ("## LR001 a\n```json idevstd-check\n{nope\n```\n", "LOCAL_RULES_INVALID"),
            "bad block schema": (
                '## LR001 a\n```json idevstd-check\n{"kind":"max_lines","files":["*"],"params":{"max":0},"level":"warn"}\n```\n',
                "LOCAL_RULES_INVALID",
            ),
        }
        for label, (text, expected) in cases.items():
            with self.subTest(case=label):
                self.rules_path.write_text(text, encoding="utf-8")
                self.write_manifest()
                self.assertEqual(expected, codes(self.resolve))

    def test_cross_file_duplicate_id(self) -> None:
        (self.ws / "docs" / "more.md").write_text("## LR001 again\n\nx\n", encoding="utf-8")
        self.write_manifest(local_rules=["docs/local-rules.md", "docs/more.md"])
        self.assertEqual("LOCAL_RULES_INVALID", codes(self.resolve))

    def test_missing_escaping_and_malformed_paths(self) -> None:
        for value in (["docs/missing.md"], ["../outside.md"], [""], ["docs/local-rules.md", "docs/local-rules.md"]):
            with self.subTest(value=value):
                self.write_manifest(local_rules=value)
                self.assertEqual("WORKSPACE_MANIFEST_INVALID", codes(self.resolve))

    def test_lr_ids_in_core_or_pack_files_are_rejected(self) -> None:
        references = self.root / "plugin" / "references"
        references.mkdir(parents=True)
        (references / "rules-x.md").write_text("## SR1 a\n\nx\n\n## LR1 b\n\ny\n", encoding="utf-8")
        metadata = {"path": "references/rules-x.md", "rule_namespace": "SR"}
        self.assertEqual(
            "LOCAL_RULES_INVALID", codes(lambda: resolver._module_rules(self.root / "plugin", "x", metadata))
        )
        pack = self.root / "pack"
        shutil.copytree(RULE_PACK_FIXTURE, pack)
        service = pack / "references" / "rules-demo-service.md"
        service.write_text(service.read_text(encoding="utf-8") + "\n## LR1 sneaky\n\nx\n", encoding="utf-8")
        core = resolver.validate_catalog(PLUGIN_ROOT)
        self.assertEqual("LOCAL_RULES_INVALID", codes(lambda: resolver._read_rule_pack_dir(pack, core=core)))


class ExtractRuleChecksTests(unittest.TestCase):
    def test_multiple_blocks_belong_to_the_nearest_preceding_rule(self) -> None:
        second = dict(CHECK, kind="max_lines", params={"max": 5})
        text = (
            "## LR001 a\n```json idevstd-check\n" + json.dumps(CHECK) + "\n```\n"
            "说明\n```json idevstd-check\n" + json.dumps(second) + "\n```\n"
            "## LR002 b\n无\n"
        )
        entries = resolver.extract_rule_checks(text)
        self.assertEqual(["LR001", "LR002"], [item["rule_id"] for item in entries])
        self.assertEqual(["forbid_pattern", "max_lines"], [c["kind"] for c in entries[0]["checks"]])
        self.assertEqual([], entries[1]["checks"])

    def test_heading_inside_fence_does_not_split_a_rule(self) -> None:
        text = "## LR001 a\n```text\n## LR009 fake\n```\n```json idevstd-check\n" + json.dumps(CHECK) + "\n```\n"
        entries = resolver.extract_rule_checks(text)
        self.assertEqual(["LR001"], [item["rule_id"] for item in entries])
        self.assertEqual(1, len(entries[0]["checks"]))

    def test_four_backtick_blocks_are_not_recognized(self) -> None:
        text = "## LR001 a\n````json idevstd-check\n{broken\n````\n"
        self.assertEqual([], resolver.extract_rule_checks(text)[0]["checks"])
        wrapped = "## LR001 a\n````md\n```json idevstd-check\n{broken\n```\n````\n"
        self.assertEqual([], resolver.extract_rule_checks(wrapped)[0]["checks"])

    def test_invalid_blocks_raise(self) -> None:
        self.assertEqual("RULE_CHECK_INVALID", codes(lambda: resolver.extract_rule_checks(
            "## LR001 a\n```json idevstd-check\n{bad\n```\n")))
        self.assertEqual("RULE_CHECK_INVALID", codes(lambda: resolver.extract_rule_checks(
            "```json idevstd-check\n{}\n```\n")))
        self.assertEqual("RULE_CHECK_INVALID", codes(lambda: resolver.extract_rule_checks(
            "## LR001 a\n```json idevstd-check\n{}\n")))

    def test_schema_is_branched_by_kind(self) -> None:
        schema = PLUGIN_ROOT / "schemas" / "rule-check.schema.json"

        def valid(check: dict) -> bool:
            try:
                resolver.validate_instance(check, schema, instance_name="rule_check")
            except resolver.SchemaValidationError:
                return False
            return True

        base = {"level": "error", "fix": "x"}
        self.assertTrue(valid({**base, "kind": "max_lines", "files": ["*.go"], "params": {"max": 10}}))
        self.assertTrue(valid({**base, "kind": "forbid_pattern", "files": ["*"], "params": {"regex": "x", "scope": "file"}}))
        self.assertTrue(valid({**base, "kind": "require_pattern", "files": ["*"], "params": {"regex": "x"}}))
        self.assertTrue(valid({**base, "kind": "commit_message", "params": {"regex": "^feat"},
                               "examples": {"pass": [{"message": "feat: x"}], "fail": [{"message": "x"}]}}))
        self.assertTrue(valid({**base, "kind": "command", "files": ["*.md"], "params": {"argv": ["a.py", "{file}"]}}))
        # Each kind pins its own params shape.
        self.assertFalse(valid({**base, "kind": "max_lines", "files": ["*"], "params": {"regex": "x"}}))
        self.assertFalse(valid({**base, "kind": "max_lines", "files": ["*"], "params": {"max": 0}}))
        self.assertFalse(valid({**base, "kind": "forbid_pattern", "files": ["*"], "params": {"regex": "x"}}))
        self.assertFalse(valid({**base, "kind": "require_pattern", "files": ["*"], "params": {"regex": "x", "scope": "line"}}))
        self.assertFalse(valid({**base, "kind": "commit_message", "files": ["*"], "params": {"regex": "x"}}))
        self.assertFalse(valid({**base, "kind": "nope", "params": {}}))
        self.assertFalse(valid({"kind": "max_lines", "files": ["*"], "params": {"max": 3}}))
        self.assertFalse(valid({**base, "kind": "max_lines", "files": ["*"], "params": {"max": 3},
                                "examples": {"pass": [{"path": "a"}]}}))


class LocalRuleExceptionTests(LocalRulesTestCase):
    def test_policy_is_derived_from_check_params(self) -> None:
        self.write_manifest()
        files = resolver._load_local_rules(self.ws, json.loads((self.ws / "standards.json").read_text()))
        policies = resolver._local_rule_policies(files)
        self.assertEqual(["scope_exclude", "parameter_override"], policies["LR001"]["override_types"])
        # Check params are fixed per kind, so only string and integer types occur today.
        self.assertEqual(
            {"regex": "string", "scope": "string"},
            {key: spec["type"] for key, spec in policies["LR001"]["parameters"].items()},
        )
        self.assertEqual({"max": {"type": "integer"}}, policies["LR003"]["parameters"])
        self.assertEqual({"override_types": ["scope_exclude"], "parameters": {}}, policies["LR002"])

    def test_scope_exclude_and_parameter_override_apply(self) -> None:
        self.write_manifest(exceptions=[
            self.exception(rule_id="LR001", type="scope_exclude", scope={"path_globs": ["vendor/**"]}),
            self.exception(id="ex-2", rule_id="LR003", type="parameter_override", parameters={"max": 9}),
            self.exception(id="ex-3", rule_id="LR002", type="scope_exclude", scope={"path_globs": ["x/**"]}),
        ])
        effective = {item["rule_id"]: item for item in self.resolve()["effective_rules"]}
        self.assertEqual(["vendor/**"], effective["LR001"]["excluded_scopes"])
        self.assertEqual({"max": 9}, effective["LR003"]["parameters"])
        self.assertEqual(["x/**"], effective["LR002"]["excluded_scopes"])

    def test_type_mismatch_unknown_key_and_plain_rule_are_rejected(self) -> None:
        bad = [
            self.exception(rule_id="LR003", type="parameter_override", parameters={"max": "nine"}),
            self.exception(rule_id="LR003", type="parameter_override", parameters={"unknown": 1}),
            self.exception(rule_id="LR002", type="parameter_override", parameters={"max": 1}),
        ]
        for item in bad:
            with self.subTest(item=item["parameters"]):
                self.write_manifest(exceptions=[item])
                self.assertEqual("EXCEPTION_NOT_APPLICABLE", codes(self.resolve))


class TrustedBundleTests(LocalRulesTestCase):
    def test_bundle_contains_the_local_rule_file_as_read(self) -> None:
        self.write_manifest()
        result = self.resolve()
        resolver_path = self.root / "resolver.json"
        raw = json.dumps(result).encode("utf-8")
        resolver_path.write_bytes(raw)
        resources = launcher._build_resources(self.ws, PLUGIN_ROOT, resolver_path, raw, result)
        local = [item for item in resources if item["role"] == "local_rule"]
        self.assertEqual(1, len(local))
        self.assertEqual("docs/local-rules.md", local[0]["logical_path"])
        self.assertEqual(RULES, local[0]["content"])
        self.assertEqual(launcher.sha256_bytes(RULES.encode("utf-8")), local[0]["sha256"])


class CollectLintSourcesTests(LocalRulesTestCase):
    def test_bound_workspace_lists_core_and_local_files(self) -> None:
        self.write_manifest()
        sources = resolver.collect_lint_sources(self.ws, str(PLUGIN_ROOT))
        self.assertTrue(sources["bound"])
        origins = [item["origin"] for item in sources["rule_files"]]
        self.assertIn("core", origins)
        self.assertEqual("local", origins[-1])
        local = sources["rule_files"][-1]
        self.assertEqual(str(self.rules_path), local["path"])
        self.assertEqual(str(self.ws), local["base_dir"])
        self.assertEqual("local:docs/local-rules.md", sources["effective_rules"]["LR001"]["source_module"])
        # Rules are not filtered by task: modules that only some tasks select are present.
        self.assertTrue(any(rule_id.startswith("GR") for rule_id in sources["effective_rules"]))

    def test_expired_exception_is_a_warning_not_an_error(self) -> None:
        self.write_manifest(exceptions=[self.exception(
            rule_id="LR001", type="scope_exclude", scope={"path_globs": ["vendor/**"]}, review_after="2020-01-01",
        )])
        sources = resolver.collect_lint_sources(self.ws, str(PLUGIN_ROOT))
        self.assertIn("expired exception: ex-1", sources["warnings"])
        self.assertEqual([], sources["effective_rules"]["LR001"]["excluded_scopes"])
        self.assertEqual([], sources["effective_rules"]["LR001"]["applied_exception_ids"])
        # The same manifest fails for a mutating resolution (checked on apply_exceptions, so a dirty checkout does not interfere).
        manifest = json.loads((self.ws / "standards.json").read_text(encoding="utf-8"))
        self.assertEqual("EXCEPTION_NOT_APPLICABLE", codes(
            lambda: resolver.apply_exceptions(manifest, {"LR001": "local:x"}, {"LR001": {"override_types": ["scope_exclude"]}}, True)))

    def test_unbound_directory_yields_baseline_modules_only(self) -> None:
        unbound = Path(PLUGIN_ROOT.anchor) / f"idev-std-unbound-lint-{uuid.uuid4().hex}"
        self.assertFalse(unbound.exists())
        sources = resolver.collect_lint_sources(unbound, str(PLUGIN_ROOT))
        self.assertFalse(sources["bound"])
        self.assertNotIn("local", [item["origin"] for item in sources["rule_files"]])
        catalog = resolver.validate_catalog(PLUGIN_ROOT)["catalog"]
        baseline = {
            path for module in catalog["modules"].values()
            if resolver.BASELINE_TASK_CLASS in module.get("load_for", []) or module.get("always_load")
            for path in [str(PLUGIN_ROOT / module["path"])]
        }
        self.assertEqual(baseline, {item["path"] for item in sources["rule_files"]})

    def test_pin_mismatch_is_reported(self) -> None:
        self.write_manifest(standards_release="0.0.1")
        self.assertEqual("SESSION_FINGERPRINT_CHANGED", codes(lambda: resolver.collect_lint_sources(self.ws, str(PLUGIN_ROOT))))


if __name__ == "__main__":
    unittest.main()
