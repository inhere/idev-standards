#!/usr/bin/env python3
"""Snapshot the effective rules of a workspace as ``rule_id -> body sha256``.

The snapshot answers one question for migrations and golden re-records: did the
set of effective rules, or the text of any of them, change?  It runs the given
Plugin's own ``standards.py resolve --response full`` and slices each effective
rule body with that same Plugin's ``extract_rules``, so an old runtime release is
measured with its own parser.

Usage:
  python3 scripts/rule_snapshot.py --workspace <ws> --task explain,implement \
      [--standards-root <plugin>] [--releases-root <rr>] [--consumer-mode] \
      --output <json>

Output: ``{"<task>": {"<rule_id>": "sha256:<hex>"}}``.  A missing rule body
exits 1; a failed resolve exits 2.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PLUGIN = REPO_ROOT / "plugins" / "inhere-dev-standards"
LOADER_REL = Path("skills/inhere-load-standards/scripts/standards.py")


def _load_extractor(plugin: Path):
    spec = importlib.util.spec_from_file_location(f"_snapshot_standards_{abs(hash(str(plugin)))}", plugin / LOADER_REL)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    sys.path.insert(0, str((plugin / LOADER_REL).parent))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    return module.extract_rules


def _resolve(plugin: Path, workspace: Path, task: str, releases_root: str | None, consumer_mode: bool) -> dict:
    command = [sys.executable, str(plugin / LOADER_REL), "resolve", "--workspace", str(workspace),
               "--task", task, "--standards-root", str(plugin), "--response", "full", "--format", "json"]
    if consumer_mode:
        command.append("--consumer-mode")
    env = dict(os.environ)
    if releases_root:
        env["IDEV_STD_RELEASES_ROOT"] = releases_root
    completed = subprocess.run(command, capture_output=True, text=True, env=env, check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"resolve {task} failed ({completed.returncode}): {completed.stdout[-400:]}{completed.stderr[-400:]}")
    return json.loads(completed.stdout)


def _rule_files(response: dict, plugin: Path, releases_root: str | None) -> list[Path]:
    root = Path(response.get("standards_root") or plugin)
    files = [root / rel for rel in response.get("required_rule_files", [])]
    pack = response.get("rule_pack")
    if pack:
        if not releases_root:
            raise RuntimeError("rule pack present but no releases root given")
        pack_root = Path(releases_root) / "packs" / pack["name"] / pack["release"]
        prefix = f"pack/{pack['name']}/"
        for logical in response.get("pack_rule_files", []):
            files.append(pack_root / (logical[len(prefix):] if logical.startswith(prefix) else logical))
    return files


def snapshot_task(plugin: Path, workspace: Path, task: str, releases_root: str | None, consumer_mode: bool, extract_rules) -> dict[str, str]:
    response = _resolve(plugin, workspace, task, releases_root, consumer_mode)
    bodies: dict[str, str] = {}
    for path in _rule_files(response, plugin, releases_root):
        for rule in extract_rules(path.read_text(encoding="utf-8")):
            bodies.setdefault(rule["rule_id"], rule["normalized_hash"])
    result: dict[str, str] = {}
    missing = []
    for item in response["effective_rules"]:
        rule_id = item["rule_id"]
        if rule_id not in bodies:
            missing.append(rule_id)
            continue
        digest = bodies[rule_id]
        result[rule_id] = digest if digest.startswith("sha256:") else f"sha256:{digest}"
    if missing:
        raise LookupError(f"{task}: rule body missing for {', '.join(sorted(missing))}")
    return dict(sorted(result.items()))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--task", required=True, help="comma separated task classes")
    parser.add_argument("--standards-root", default=str(DEFAULT_PLUGIN))
    parser.add_argument("--releases-root")
    parser.add_argument("--consumer-mode", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    plugin = Path(args.standards_root).resolve()
    extract_rules = _load_extractor(plugin)
    out: dict[str, dict[str, str]] = {}
    try:
        for task in [t for t in args.task.split(",") if t]:
            out[task] = snapshot_task(plugin, Path(args.workspace).resolve(), task, args.releases_root, args.consumer_mode, extract_rules)
    except LookupError as error:
        print(str(error), file=sys.stderr)
        return 1
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 2
    Path(args.output).write_text(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
