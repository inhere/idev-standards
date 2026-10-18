from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_PATH = Path(__file__).parent / "fixtures" / "planning-reliability" / "runtime-pickup-cases.json"
SCHEMA_PATH = PLUGIN_ROOT / "schemas" / "runtime-pickup-output.schema.json"
PRODUCER_PATH = PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts" / "runtime_pickup.py"


def strict_json_loads(raw: str) -> object:
    def reject_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
        value: dict[str, object] = {}
        for key, item in pairs:
            if key in value:
                raise ValueError(f"duplicate key: {key}")
            value[key] = item
        return value

    return json.loads(raw, object_pairs_hook=reject_duplicates)


def load_json(path: Path) -> dict[str, object]:
    value = strict_json_loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise AssertionError(f"{path} must contain an object")
    return value


class RuntimePickupSchemaFixtureTests(unittest.TestCase):
    def test_runtime_schema_is_single_artifact_oneof(self) -> None:
        schema = load_json(SCHEMA_PATH)
        self.assertEqual(
            "inhere-dev-standards://schema/inhere-load-standards/runtime-pickup-output/v1",
            schema["$id"],
        )
        definitions = schema["$defs"]
        self.assertIn("runtime_pickup_output", definitions)
        self.assertIn("layer", definitions)
        self.assertEqual([{"$ref": "#/$defs/runtime_pickup_output"}], schema["oneOf"])
        artifact = definitions["runtime_pickup_output"]
        self.assertFalse(artifact["additionalProperties"])
        self.assertEqual("runtime_pickup_output", artifact["properties"]["artifact_type"]["const"])
        self.assertEqual("1.0.0", artifact["properties"]["schema_version"]["const"])

    def test_runtime_fixture_contract_and_truth_table_boundaries(self) -> None:
        payload = load_json(FIXTURE_PATH)
        self.assertEqual("1.0.0", payload["schema_version"])
        ids: set[str] = set()
        reasons: set[str] = set()
        for case in payload["cases"]:
            self.assertEqual(
                {"case_id", "artifact_type", "input", "expected", "allowed_mutation", "forbidden_result"},
                set(case),
            )
            self.assertNotIn(case["case_id"], ids)
            ids.add(case["case_id"])
            reasons.add(case["expected"]["reason"])
            self.assertEqual([], case["allowed_mutation"])
        self.assertIn("REQUIRED_FOUNDATION_UNVERIFIED", reasons)
        self.assertIn("REQUIRED_LAYER_MISMATCH", reasons)
        self.assertIn("NOT_APPLICABLE_IGNORED", reasons)
        self.assertIn("PATH_TRAVERSAL", reasons)
        self.assertEqual(8, len(ids))


class RuntimePickupContractTests(unittest.TestCase):
    def load_producer(self):
        if not PRODUCER_PATH.is_file():
            self.fail("RUNTIME_PICKUP_PRODUCER_MISSING")
        spec = importlib.util.spec_from_file_location("runtime_pickup", PRODUCER_PATH)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def layers(self, *, process="MATCH", conversation="MATCH", release="MATCH"):
        values = []
        for layer_id in (
            "source", "tag", "release", "persisted-root", "plugin-cache", "universal-shim",
            "process-root", "conversation-inventory", "resolver-identity",
        ):
            status = release if layer_id == "release" else process if layer_id == "process-root" else conversation if layer_id == "conversation-inventory" else "MATCH"
            values.append({"layer_id": layer_id, "status": status, "evidence": {"id": layer_id}, "freshness": "fresh", "reason": "OBSERVED"})
        return values

    def test_runtime_pickup_public_interface_exists(self) -> None:
        module = self.load_producer()
        self.assertTrue(callable(getattr(module, "pickup_status", None)), "RUNTIME_PICKUP_PRODUCER_MISSING")

    def test_required_truth_table_does_not_infer_process_or_conversation(self) -> None:
        module = self.load_producer()
        current = module.pickup_status(
            expected_release="C:/idev/runtime/idev-std-releases/target",
            adapter="universal", layers=self.layers(),
        )
        self.assertEqual(("MATCH", 0, "NONE"), (current["overall_status"], current["exit_code"], current["restart_disposition"]))
        process_old = module.pickup_status(
            expected_release="C:/idev/runtime/idev-std-releases/target",
            adapter="universal", layers=self.layers(process="MISMATCH"),
        )
        self.assertEqual(("MISMATCH", "RESTART_PROCESS"), (process_old["overall_status"], process_old["restart_disposition"]))
        conversation_old = module.pickup_status(
            expected_release="/opt/inhere/runtime/idev-std-releases/target",
            adapter="universal", layers=self.layers(conversation="MISMATCH"),
        )
        self.assertEqual("REOPEN_CONVERSATION", conversation_old["restart_disposition"])

    def test_foundation_unverified_wins_over_restart_hint(self) -> None:
        module = self.load_producer()
        result = module.pickup_status(
            expected_release="/opt/inhere/runtime/idev-std-releases/target",
            adapter="universal", layers=self.layers(process="MISMATCH", release="UNVERIFIED"),
        )
        self.assertEqual(("UNVERIFIED", "VERIFY_FOUNDATION_FIRST"), (result["overall_status"], result["restart_disposition"]))

    def test_not_applicable_and_path_guards(self) -> None:
        module = self.load_producer()
        layers = self.layers()
        next(item for item in layers if item["layer_id"] == "universal-shim")["status"] = "NOT_APPLICABLE"
        with self.assertRaisesRegex(module.PickupError, "NOT_APPLICABLE_INVALID"):
            module.pickup_status(expected_release="/opt/release", adapter="universal", layers=layers)
        with self.assertRaisesRegex(module.PickupError, "PATH_TRAVERSAL"):
            module.pickup_status(expected_release="/opt/../release", adapter="universal", layers=self.layers())

    def test_strict_direct_and_shared_inputs_fail_with_stable_bytes(self) -> None:
        module = self.load_producer()
        bad_inputs = (
            (b'[{"layer_id":"source","layer_id":"tag"}]', "DUPLICATE_JSON_KEY"),
            (b'[NaN]', "CANONICAL_JSON_INVALID"),
            (b'\xef\xbb\xbf[]', "CANONICAL_JSON_INVALID"),
            (b'\xff', "CANONICAL_JSON_INVALID"),
        )
        for raw, code in bad_inputs:
            with self.subTest(code=code, raw=raw):
                try:
                    module.pickup_status_from_json(expected_release="/opt/release", adapter="universal", raw_layers=raw)
                except module.PickupError as exc:
                    shared = module.error_json_bytes(exc)
                else:
                    self.fail("strict shared input unexpectedly passed")
                parsed = module.strict_json_loads(shared)
                self.assertEqual(code, parsed["code"])
                self.assertEqual(shared, module.canonical_json_bytes(parsed))

    def test_non_string_evidence_is_rejected_and_output_stays_sealed(self) -> None:
        module = self.load_producer()
        layers = self.layers()
        layers[0]["evidence"] = {"count": 1}
        with self.assertRaisesRegex(module.PickupError, "EVIDENCE_VALUE_NOT_STRING"):
            module.pickup_status(expected_release="/opt/release", adapter="universal", layers=layers)
        result = module.pickup_status(
            expected_release="/opt/release", adapter="universal", layers=self.layers(),
        )
        self.assertIn("artifact_sha256", result)
        module.validate_output(result, sealed=True)


if __name__ == "__main__":
    unittest.main()
