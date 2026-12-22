"""Characterization golden for workspaces without a rule pack (E2 T1).

The golden was recorded on the pre-E2 resolver. Every E2 change must keep it
byte-for-byte: a workspace that does not configure ``rule_pack`` resolves and
delivers exactly as before. Set IDEV_STD_REGENERATE_GOLDEN=1 only when the
golden is first recorded.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent / "integration"))
from _support import FIXTURES, PLUGIN_ROOT, isolated_repository_with_plugin  # noqa: E402

SCRIPT = PLUGIN_ROOT / "skills" / "inhere-load-standards" / "scripts" / "standards.py"
SPEC = importlib.util.spec_from_file_location("standards_rule_pack_characterization", SCRIPT)
assert SPEC and SPEC.loader
resolver = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = resolver
SPEC.loader.exec_module(resolver)

GOLDEN = Path(__file__).resolve().parent / "fixtures" / "rule-pack-characterization.json"
REGENERATE_ENV = "IDEV_STD_REGENERATE_GOLDEN"
WORKSPACES = ("go-tools", "plc-hmi")
TASKS = {"explain": ["explain"], "implement": ["implement"], "design+plan": ["design", "plan"]}


def _normalize(text: str, plugin: Path, workspace: Path) -> str:
    for path, token in ((workspace, "<WS>"), (plugin, "<ROOT>")):
        for form in {str(path), str(path.resolve()), path.as_posix(), path.resolve().as_posix()}:
            text = text.replace(form, token)
    # Normalize separator right after path tokens so Windows and POSIX match.
    return text.replace("<WS>\\", "<WS>/").replace("<ROOT>\\", "<ROOT>/")


def _case(plugin: Path, workspace: Path, tasks: list[str]) -> dict[str, object]:
    root = str(plugin)
    snapshot = resolver._build_resolution_snapshot(workspace, tasks, root, consumer_mode=True, agent="claude")
    full = resolver._project_full_response(snapshot)
    agent = resolver._project_agent_response(snapshot)
    resources = []
    for item in agent["required_resources"]:
        entry = dict(item)
        entry["path"] = _normalize(str(entry["path"]), plugin, workspace).replace("\\", "/")
        resources.append(entry)
    verify = resolver.resolve_workspace_response(
        workspace, tasks, root, consumer_mode=True, agent="claude", response="verify",
        expected_fingerprint=full["session_fingerprint"],
        expected_scope_digest=snapshot.resolution_scope_digest,
    )
    probe = resolver.probe_workspace(workspace, root)
    receipt = resolver.load_semantic_delivery(workspace, tasks, root, consumer_mode=True, agent="claude")
    payload = (workspace / str(receipt["payload_path"])).read_text(encoding="utf-8")
    normalized = _normalize(payload, plugin, workspace)
    return {
        "full_keys": sorted(full),
        "agent_keys": sorted(agent),
        "resources": resources,
        "fingerprint_payload_keys": sorted(snapshot.fingerprint_payload),
        "verify_keys": sorted(verify),
        "probe_keys": sorted(probe),
        "receipt_status": receipt["status"],
        "payload_sha256": hashlib.sha256(normalized.encode("utf-8")).hexdigest(),
    }


def collect() -> dict[str, object]:
    observed: dict[str, object] = {}
    with mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("IDEV_STD_PACKS_ROOT", None)
        os.environ.pop("INHERE_DEV_STANDARDS_ROOT", None)
        with isolated_repository_with_plugin(PLUGIN_ROOT, "rule-pack-characterization", detached=True) as (_, plugin):
            for name in WORKSPACES:
                with tempfile.TemporaryDirectory() as directory:
                    workspace = Path(directory) / name
                    shutil.copytree(FIXTURES / name, workspace)
                    for label, tasks in TASKS.items():
                        observed[f"{name}/{label}"] = _case(plugin, workspace, tasks)
    return observed


class RulePackCharacterizationTests(unittest.TestCase):
    def test_workspaces_without_rule_pack_resolve_as_before(self) -> None:
        observed = collect()
        if os.environ.get(REGENERATE_ENV) == "1":
            GOLDEN.write_text(json.dumps(observed, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
        self.assertEqual(sorted(golden), sorted(observed))
        for key in golden:
            with self.subTest(case=key):
                self.assertEqual(golden[key], observed[key])


if __name__ == "__main__":
    unittest.main()
