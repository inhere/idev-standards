# inhere-dev-standards (IDEV-STD)

[中文](README.md) · English · [Changelog](CHANGELOG.md)

[![CI](https://github.com/inhere/idev-standards/actions/workflows/ci.yml/badge.svg)](https://github.com/inhere/idev-standards/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/inhere/idev-standards)](https://github.com/inhere/idev-standards/releases)
[![Go 1.22+](https://img.shields.io/badge/Go-1.22+-00ADD8?logo=go&logoColor=white)](go.mod)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](docs/runbook/install.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

Central development-standards infrastructure for AI coding agents: a single source of truth for rules and workflows, semantic DELTA loading to cut token churn, a single Go binary that syncs skills into 8 agent directories, and declarative `idevstd-check` linting wired directly into Git hooks.

> `IDEV-STD` is the human-friendly shorthand. Plugin manifests, directories, schema URIs, and machine outputs use the canonical name `inhere-dev-standards`.

## Why IDEV-STD

- **Single source of truth & semantic DELTA loading**: Rule bodies live only under `references/`. `idevstd load --delivery semantic` returns a compact receipt (≤ 1,024 UTF-8 bytes) and a single `payload.md` with state `FULL | REUSED | DELTA`, verified by `payload_sha256` and phase fingerprint gates so multi-turn sessions stop re-reading unchanged rules.
- **4 scenario-based workflow skills (auto-routed, no manual `/command`)**: Heavy, template- and gate-driven workflows stay out of base context and trigger automatically when needed—`inhere-load-standards` (binding probe, strict load & diagnostics), `inhere-doc-workflow` (Pre-design Grill, design/plan/review/runbook contracts & human gates), `inhere-run-supmode` (supervised multi-stage execution favoring clean-context delegation & verification before completion), and `inhere-create-handoff` (redacted cross-session handoff). You never have to memorize or manually invoke `/commands` to pick a workflow.
- **Single-version runtime & native 8-agent sync**: One latest `~/.idevstd/runtime/` and one copy per rule pack on disk. The Go installer copies these 4 self-contained skills into `.agents`, `.claude`, `.codex`, `.cursor`, `.kimi-code`, `.suga`, `.pi`, and `.gemini` `skills/` directories and tracks ownership with per-file `sha256` hashes in `.idevstd-skills.json`.
- **Rules as lint & automated gates**: Executable `idevstd-check` JSON blocks turn rules into lint checks—covering Go structure (`GR104` / `GR107` / `GR109`), commit style (`SR1206`), document structure (`SR1103`), and high-confidence secret/private-key scanning (`SR1301`)—wired into `pre-commit` / `commit-msg` via `idevstd hooks --git`.
- **External rule packs (lean core)**: Keep domain and team rules in separate Git repos and compose them as `<pack>:<profile>`, with optional `core_min` version checks. The core stays small and universal.

## How It Compares

IDEV-STD is lower-level standards and enforcement infrastructure rather than another prompt pack. It adopts practices like pre-design grilling, clean-context delegation, and verification before completion—and works standalone or alongside external orchestrators such as `gofer`.

> **Biggest day-to-day difference**: Most peer workflows require you to manually invoke `/commands` (e.g., `/opsx:...`, `/gsd:...`, `/grill-me`) at every phase, creating slash-command decision fatigue. Once a workspace is bound with IDEV-STD, the agent **automatically detects context, loads the right rules, and routes into the matching skill**—quick fixes stay fast while complex changes enter design/plan/gate flows naturally through normal conversation.

| Tool | Primary Focus | Relationship to IDEV-STD |
|---|---|---|
| **OpenSpec** | Spec-driven change proposals, delta specs, and archiving | Focuses on a single change's spec lifecycle; IDEV-STD provides cross-repo rule truth, multi-agent distribution, semantic loading, and lint gates. Complementary. |
| **Superpowers** | Skill-based engineering methodology (TDD, brainstorming, subagents) | Rich methodology, mostly prompt-driven; IDEV-STD builds in clean-context delegation and verification before completion, backed by schemas, fingerprint gates, and `idevstd lint`. |
| **GSD** | Lightweight phase planning and context engineering per project | Geared toward single-project orchestration; IDEV-STD targets multi-repo governance, composable rule packs, and cross-agent sync, and pairs cleanly with external orchestrators. |
| **grill-me** | Clarifying ambiguous requirements through structured questioning | IDEV-STD includes an optional Pre-design Grill inside `inhere-doc-workflow` to resolve key trade-offs before writing designs or plans. |
| **IDEV-STD** | Single rule source + semantic loader + declarative lint + gates + multi-agent sync | Auto-routed underlying infrastructure with zero manual `/command` overhead, keeping agents aligned with hard rules and workflow gates. |

## Install & 3-Minute Quick Start

Prerequisites: `git` and `Python 3.11+`.

### Option 1: Prebuilt Release (recommended, embedded runtime)

Download the archive for your platform (`linux/amd64`, `linux/arm64`, `darwin/amd64`, `darwin/arm64`, `windows/amd64`) from [GitHub Releases](https://github.com/inhere/idev-standards/releases), or install with [eget](https://github.com/inherelab/eget):

```bash
eget i --add inhere/idev-standards
```

Verify against `checksums.txt` (`.tar.gz` on Unix, `.zip` on Windows):

```bash
# Linux / macOS (replace <version>, <os>, <arch>)
sha256sum -c checksums.txt --ignore-missing
tar -xzf idevstd-<version>-<os>-<arch>.tar.gz
install -m 0755 idevstd ~/.local/bin/idevstd
```

```powershell
# Windows (verify hash, then extract to a directory on PATH)
Get-FileHash idevstd-<version>-windows-amd64.zip -Algorithm SHA256
Expand-Archive idevstd-<version>-windows-amd64.zip -DestinationPath <bin-dir>
```

### Option 2: Build from source (embedded runtime)

Requires Go 1.22+. Embeds the runtime at the specified release tag into `idevstd`:

```bash
# Linux / macOS (host platform only)
bash scripts/build-idevstd.sh --bundle-tag v2.0.0 --host-only
```

```powershell
# Windows
scripts\build-idevstd.ps1 -BundleTag v2.0.0 -HostOnly
```

Outputs land in `tmp/idev-std/dist/host/`. Omit `--host-only` / `-HostOnly` to cross-compile all 5 platforms, and add `--archive` / `-Archive` to package archives plus `checksums.txt` into `tmp/idev-std/release/`.

### Option 3: `go install` (router shell only)

```bash
go install github.com/inhere/idev-standards/cmd/idevstd@latest
```

> Note: `go install` builds a router-only binary (`idevstd version` prints `embedded=none`). Pair it with `idevstd install --from <repo-dir>`, or prefer the prebuilt release archives above.

### 4-Step Quick Start

> **Hands-free option**: Once `idevstd` is on your `PATH`, you can simply ask your AI agent to initialize and configure `idevstd` for you (e.g., *"Initialize and configure `idevstd` for this workspace"*)—no manual setup required.

```bash
# 1. Once per machine: set up ~/.idevstd, install the embedded runtime, and sync 4 skills
idevstd setup
# Optional: register and install an external rule pack at the same time
# idevstd setup --pack <rule-pack-git-url>

# 2. Bind a workspace (previews by default; --yes writes a versionless standards.json)
cd <workspace>
idevstd init --profile go-tools --yes

# 3. Load standards semantically (compact receipt + payload.md, FULL|REUSED|DELTA)
idevstd load --workspace . --task implement --agent claude --consumer-mode --delivery semantic

# 4. Run declarative rule lint and environment diagnostics
idevstd lint --all --workspace .
idevstd check --workspace .
```

On failure, the single-line JSON error includes a `next` field with the exact recovery command. See [`docs/runbook/install.md`](docs/runbook/install.md) for full setup and troubleshooting details.

## Architecture & Runtime Model

```text
~/.idevstd/                         # override with IDEV_STD_HOME
├── config.json                     # runtime_root, python, core.source, packs.<name>.source, skills.targets
├── runtime/                        # single latest core (contains plugins/inhere-dev-standards/), replaced atomically
├── packs/<name>/                   # single latest copy per external rule pack
├── cache/                          # bare mirrors, used only when updating from Git sources
└── locks/                          # serialization locks for updates

idevstd (fixed PATH entrypoint, Go stdlib only)
├── manages ~/.idevstd/runtime/ and ~/.idevstd/packs/<name>/
├── natively syncs 4 self-contained skills ──► ~/.agents/skills, ~/.claude/skills, ~/.codex/skills
│                                              + existing .cursor / .kimi-code / .suga / .pi / .gemini dirs
└── dispatches directly ─────────────────────► runtime/plugins/inhere-dev-standards/
                                               standards.py / rule_lint.py / scripts/*
```

- **Default skill targets**: `agents` (alias `universal`), `claude`, and `codex` are always targeted. `cursor` (`.cursor/skills`), `kimi` (`.kimi-code/skills`), `suga` (`.suga/skills`), `pi` (`.pi/skills`), and `gemini` (`.gemini/skills`) are included automatically when their parent directory exists. Override via `skills.targets` in `config.json` or `--agent` / `--target`.
- **Ownership safety**: The installer skips `scripts/` and `__pycache__/`, records managed files and `sha256` digests in `.idevstd-skills.json`, never touches user skills, refuses unmanaged `inhere-*` collisions unless `--force` is passed, and fails closed on symlinks or reparse points.
- **Path precedence**:
  - Runtime root: `--runtime-root` > `IDEV_STD_RUNTIME_ROOT` > `config.json` `runtime_root` > `$IDEV_STD_HOME/runtime`
  - Packs root: `IDEV_STD_PACKS_ROOT` > `$IDEV_STD_HOME/packs`
  - Allowed config keys (strictly validated): `runtime_root`, `python`, `core.source`, `packs.<name>.source`, `skills.targets`, `skip_env_vars`
  - Delegated-worker skip: when `IDEV_STD_SKIP=1` is set or any env var listed in `skip_env_vars` (e.g. `idevstd config set skip_env_vars=WORKER_JOB_ID`) is non-empty, `load` / `resolve` / `probe` short-circuit with `status: "SKIPPED"` (exit 0); `IDEV_STD_SKIP=0` overrides `skip_env_vars`, while `lint` / `check` / `script` always run.
- **Intent-only workspaces**: `init` creates or updates `standards.json`, `workspace.md`, and exact managed blocks in `AGENTS.md` / `CLAUDE.md` while leaving bytes outside those blocks untouched.

### The 4 Scenario Skills

| Skill | When It Triggers | What It Covers |
|---|---|---|
| `inhere-load-standards` | Entering a workspace, initialization, resolution, diagnostics | `probe`, `init`, `load --delivery semantic`, `resolve --response verify`, `doctor` |
| `inhere-doc-workflow` | Creating or revising design / plan / review / runbook docs | Optional Pre-design Grill, single-type contracts & lean templates, Review Loop, human plan gates, `validate_document` |
| `inhere-run-supmode` | Explicitly authorized execution of a multi-stage plan | Recommends `SUPERVISED_DELEGATION` (clean-context workers per task; optional `DIRECT_CONTINUOUS` + continuation hook), `validate_preflight`, deviation logs, verification before completion, completion report |
| `inhere-create-handoff` | Pausing, switching sessions, or handing off work | Redaction checklist, destination routing, concise handoff templates |

### Declarative `idevstd-check` Rules

Rules can embed machine-executable `idevstd-check` JSON blocks run by `idevstd lint` (exit codes: `0` clean, `1` errors, `2` config/tool error):

```json idevstd-check
{
  "kind": "commit_message",
  "params": { "regex": "^[a-z]+(\\([^)]+\\))?!?: \\S" },
  "level": "error",
  "fix": "首行改为 type(scope): 说明",
  "examples": {
    "fail": [{ "message": "update stuff" }],
    "pass": [{ "message": "feat(x): add y" }]
  }
}
```

Built-in checks cover Go structure rules (`GR104` / `GR107` / `GR109`), commit style (`SR1206`), document structure (`SR1103`), and high-confidence private-key/secret scanning (`SR1301`, excluding tests, `testdata`, `docs/`, and Markdown files). Workspaces can add local `LR` rules via `local_rules` in `standards.json`, and wire `pre-commit` / `commit-msg` hooks with `idevstd hooks install --git`.

### External Rule Packs

Keep domain-specific rules (backend services, databases, middleware, etc.) in separate Git repos:

```text
<rule-pack-repo>/
├── rule-pack.json              # name, version, optional core_min, modules, profiles
├── references/rules-*.md       # rule bodies (IDs must not collide with core)
└── references/profile-*.json   # extend core profiles and compose pack modules
```

```bash
idevstd pack add <rule-pack-git-url>
idevstd pack use <pack>:<profile> --yes
```

## Current Versions

| Component | Version |
|---|---|
| Plugin | `2.1.2` |
| Standards | `2.1.2` |
| Catalog schema | `1` |

## Command Reference

| Command | Description |
|---|---|
| `idevstd setup [--pack <url>] [--agent <list>] [--no-skills]` | Initialize `~/.idevstd`, install the embedded runtime, optional rule pack, and agent skills |
| `idevstd update [--core-only\|--packs-only\|--skills-only]` | Update runtime, registered rule packs, and synced agent skills in one step |
| `idevstd install [--from <repo-dir>] [--runtime-root <dir>]` | Atomically install/replace runtime from the embedded bundle or a local repo HEAD |
| `idevstd skills install\|sync\|verify\|uninstall [--agent <list>] [--target <dir>] [--force]` | Sync, verify hashes of, or remove the 4 self-contained skills |
| `idevstd pack add <url> \| install <name> \| update [name] \| list \| use <name>:<profile>...` | Manage external rule packs and switch workspace profiles |
| `idevstd init --profile <p>... [--workspace <dir>] [--agent <a>] [--rule-pack <name>] [--yes]` | Bind a workspace with `standards.json`, managed entry blocks, and `workspace.md` |
| `idevstd probe \| load \| resolve \| validate \| render \| audit \| doctor` | Forward directly to the runtime's `standards.py` |
| `idevstd lint [args...]` | Run rule lint (`--all`, `--staged`, `--self-test`, `--list`, etc.) |
| `idevstd script <name> [args...]` | Run a whitelisted tracked script (e.g., `validate_document`, `release_flow`) |
| `idevstd hooks install\|check\|uninstall --agent claude\|codex\|suga \| --git` | Manage SUPMODE continuation Stop hooks or Git lint hooks |
| `idevstd config set KEY=VALUE \| get KEY \| unset KEY \| list \| path` | Manage global config at `~/.idevstd/config.json` |
| `idevstd check [--workspace <dir>]` | Read-only diagnostics (`OK` / `WARN` / `FAIL`; exit code `3` on FAIL) |
| `idevstd which` / `idevstd version` | Print routing plan JSON / binary and embedded runtime versions |

Supported `--task` classes: `explain`, `diagnose`, `bugfix`, `design`, `plan`, `implement`, `test`, `review`, `git`, `database`, `deploy`, `hardware`, `handoff`, `unknown`.

## Local Verification

```bash
# Go CLI vet & tests
go vet ./cmd/... ./internal/...
go test ./cmd/... ./internal/...

# Project contract validation
python plugins/inhere-dev-standards/scripts/validate_project.py --format json

# Python test suite (parallel local snapshot; add --in-place on fast local disks)
python scripts/run_tests.py

# Rule lint self-test & repository check
python plugins/inhere-dev-standards/scripts/rule_lint.py --self-test
python plugins/inhere-dev-standards/scripts/rule_lint.py --all --workspace .
```

## Docker Read-Only Mount

Copy the `idevstd` binary into your image and mount host `~/.idevstd/runtime` (and optionally `~/.idevstd/packs`) **read-only**:

```text
IDEV_STD_RUNTIME_ROOT=/opt/idev-std/runtime
IDEV_STD_PACKS_ROOT=/opt/idev-std/packs
```

See [`plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml`](plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml). Run updates to runtime, rule packs, and agent skills on the host.

## Repository Layout

```text
.
├── .github/                              # CI (Ubuntu/Windows), Release (5-platform archives), templates
├── .agents/plugins/marketplace.json      # repo-local Codex marketplace
├── cmd/idevstd/                          # Go CLI entrypoint & VERSION
├── internal/                             # CLI, routing, fetching, embedded bundle
├── plugins/inhere-dev-standards/
│   ├── .codex-plugin/plugin.json         # Plugin manifest
│   ├── standards-catalog.json            # modules, profiles, skills, and routing catalog
│   ├── references/                       # single source of truth for rules & built-in profiles
│   ├── schemas/                          # JSON Schema contracts
│   ├── skills/                           # 4 self-contained skills
│   ├── templates/                        # workspace bootstrap & Docker templates
│   └── scripts/                          # resolver, lint, validator, and release scripts
├── scripts/                              # build-idevstd.{sh,ps1} & parallel test runner
└── docs/                                 # architecture, designs, plans, and runbooks
```

## Documentation

- Architecture overview: [`docs/architecture.md`](docs/architecture.md)
- Install & usage runbook: [`docs/runbook/install.md`](docs/runbook/install.md)
- Release runbook: [`docs/runbook/release.md`](docs/runbook/release.md)
- Changelog: [`CHANGELOG.md`](CHANGELOG.md)
- Repository rules: [`AGENTS.md`](AGENTS.md) / [`CLAUDE.md`](CLAUDE.md)
- Plugin manifest: [`plugins/inhere-dev-standards/.codex-plugin/plugin.json`](plugins/inhere-dev-standards/.codex-plugin/plugin.json)
- Repo-local marketplace: [`.agents/plugins/marketplace.json`](.agents/plugins/marketplace.json)

## License

[MIT](LICENSE)
