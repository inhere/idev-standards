from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = PLUGIN_ROOT / "scripts"
for entry in (SCRIPTS, PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import path_placeholders as pp  # noqa: E402
import standards  # noqa: E402
from schema_validator import SchemaValidationError, validate_instance  # noqa: E402

MANIFEST_SCHEMA = "inhere-dev-standards://workspace-manifest/v1"


def manifest(placeholders: object | None = None) -> dict:
    data: dict = {"$schema": MANIFEST_SCHEMA, "profiles": ["go-tools"], "local_context": [], "exceptions": []}
    if placeholders is not None:
        data["path_placeholders"] = placeholders
    return data


class PathPlaceholderTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name).resolve()

    def write_manifest(self, directory: Path, placeholders: object | None = None) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "standards.json"
        path.write_text(json.dumps(manifest(placeholders)), encoding="utf-8")
        return path

    def expect_code(self, code: str, value: str, start: Path) -> None:
        with self.assertRaises(pp.PlaceholderError) as caught:
            pp.expand_root(value, start)
        self.assertEqual(caught.exception.code, code)

    def test_expand_wp_and_subpath(self) -> None:
        self.write_manifest(self.root / "wp", {"WP": "."})
        start = self.root / "wp" / "docs" / "review"
        start.mkdir(parents=True)
        self.assertEqual(pp.expand_root("<WP>", start), str(self.root / "wp"))
        self.assertEqual(pp.expand_root("<WP>/a/b", start), str(self.root / "wp" / "a" / "b"))

    def test_expand_subdirectory_value(self) -> None:
        self.write_manifest(self.root / "wp", {"TOOLS": "inhere-tools"})
        self.assertEqual(
            pp.expand_root("<TOOLS>/suga", self.root / "wp"), str(self.root / "wp" / "inhere-tools" / "suga")
        )

    def test_non_placeholder_values_are_unchanged(self) -> None:
        for value in ("/abs/path", "C:/abs", "relative"):
            self.assertEqual(pp.expand_root(value, self.root), value)

    def test_undeclared(self) -> None:
        self.write_manifest(self.root / "wp", {"WP": "."})
        self.expect_code("PATH_PLACEHOLDER_UNDECLARED", "<OTHER>/x", self.root / "wp")
        self.write_manifest(self.root / "wp2")
        self.expect_code("PATH_PLACEHOLDER_UNDECLARED", "<WP>", self.root / "wp2")

    def test_no_manifest(self) -> None:
        bare = self.root / "bare"
        bare.mkdir()
        self.expect_code("PATH_PLACEHOLDER_NO_MANIFEST", "<WP>/x", bare)

    def test_malformed_placeholder(self) -> None:
        self.write_manifest(self.root / "wp", {"WP": "."})
        for value in ("<wp>/x", "<WP", "<WP>x", "<>"):
            with self.subTest(value=value):
                self.expect_code("PATH_PLACEHOLDER_INVALID", value, self.root / "wp")

    def test_absolute_declared_value(self) -> None:
        for value in ("/etc", "C:/x", "a:b", "..\\x", ""):
            with self.subTest(value=value):
                self.write_manifest(self.root / "wp", {"WP": value})
                self.expect_code("PATH_PLACEHOLDER_INVALID", "<WP>/x", self.root / "wp")

    def test_dotdot_escape(self) -> None:
        self.write_manifest(self.root / "wp", {"WP": ".", "UP": ".."})
        self.expect_code("PATH_PLACEHOLDER_INVALID", "<WP>/../outside", self.root / "wp")
        self.expect_code("PATH_PLACEHOLDER_INVALID", "<UP>/x", self.root / "wp")

    def test_symlink_escape(self) -> None:
        outside = self.root / "outside"
        outside.mkdir()
        wp = self.root / "wp"
        self.write_manifest(wp, {"WP": ".", "LINK": "link"})
        try:
            os.symlink(outside, wp / "link")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.expect_code("PATH_PLACEHOLDER_INVALID", "<LINK>/x", wp)
        self.expect_code("PATH_PLACEHOLDER_INVALID", "<WP>/link/x", wp)

    def test_nearest_manifest_wins(self) -> None:
        self.write_manifest(self.root / "wp", {"WP": "."})
        self.write_manifest(self.root / "wp" / "inner", {"INNER": "."})
        start = self.root / "wp" / "inner" / "docs"
        start.mkdir(parents=True)
        self.expect_code("PATH_PLACEHOLDER_UNDECLARED", "<WP>/x", start)
        self.assertEqual(pp.expand_root("<INNER>/x", start), str(self.root / "wp" / "inner" / "x"))

    def test_broken_binding_is_passed_through(self) -> None:
        wp = self.root / "wp"
        wp.mkdir()
        (wp / "AGENTS.md").write_text(standards.MANAGED_BLOCK_BEGIN + "\n", encoding="utf-8")
        self.expect_code("WORKSPACE_BINDING_BROKEN", "<WP>/x", wp)
        self.assertEqual(pp.contract_root(str(wp)), str(wp))

    def test_expand_artifact_only_root_fields_and_deep_copy(self) -> None:
        wp = self.write_manifest(self.root / "wp", {"WP": "."}).parent
        source = {
            "git_root": "<WP>/a",
            "note": "<WP>/untouched",
            "items": [{"source_root": "<WP>", "other": {"git_root": "/abs"}}],
        }
        expanded = pp.expand_artifact(source, wp)
        self.assertEqual(expanded["git_root"], str(wp / "a"))
        self.assertEqual(expanded["note"], "<WP>/untouched")
        self.assertEqual(expanded["items"][0]["source_root"], str(wp))
        self.assertEqual(expanded["items"][0]["other"]["git_root"], "/abs")
        self.assertEqual(source["git_root"], "<WP>/a")

    def test_contract_longest_match_and_round_trip(self) -> None:
        wp = self.write_manifest(self.root / "wp", {"WP": ".", "TOOLS": "inhere-tools"}).parent
        repo = wp / "inhere-tools" / "suga"
        repo.mkdir(parents=True)
        self.assertEqual(pp.contract_root(str(repo)), "<TOOLS>/suga")
        self.assertEqual(pp.contract_root(str(wp / "inhere-tools")), "<TOOLS>")
        other = wp / "docs"
        other.mkdir()
        self.assertEqual(pp.contract_root(str(other)), "<WP>/docs")
        self.assertEqual(pp.contract_root(str(wp)), "<WP>")
        self.assertEqual(pp.expand_root(pp.contract_root(str(repo)), wp), str(repo))

    def test_contract_without_declaration_keeps_absolute(self) -> None:
        wp = self.write_manifest(self.root / "wp").parent
        self.assertEqual(pp.contract_root(str(wp / "x")), str(wp / "x"))
        bare = self.root / "bare"
        bare.mkdir()
        self.assertEqual(pp.contract_root(str(bare)), str(bare))

    def test_contract_ignores_invalid_declarations(self) -> None:
        wp = self.write_manifest(self.root / "wp", {"UP": "..", "BAD": "/abs"}).parent
        self.assertEqual(pp.contract_root(str(wp)), str(wp))

    def test_loader_accepts_manifest_with_and_without_placeholders(self) -> None:
        standards.validate_workspace_manifest(manifest())
        standards.validate_workspace_manifest(manifest({"WP": ".", "TOOLS": "inhere-tools"}))

    def test_loader_rejects_invalid_placeholders(self) -> None:
        for bad in (
            {"wp": "."}, {"WP": "/abs"}, {"WP": "C:/x"}, {"WP": ""}, {"WP": 1}, {"1X": "."}, [".", "x"], {"WP": "a\\b"},
        ):
            with self.subTest(bad=bad), self.assertRaises(standards.StandardsError) as caught:
                standards.validate_workspace_manifest(manifest(bad))
            self.assertEqual(caught.exception.code, "WORKSPACE_MANIFEST_INVALID")

    def test_manifest_schema_shape(self) -> None:
        schema = PLUGIN_ROOT / "schemas" / "workspace-manifest.schema.json"
        validate_instance(manifest({"WP": "."}), schema)
        with self.assertRaises(SchemaValidationError):
            validate_instance(manifest({"WP": "/abs"}), schema)


if __name__ == "__main__":
    unittest.main()
