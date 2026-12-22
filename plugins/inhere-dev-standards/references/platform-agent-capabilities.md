# Platform Agent Capabilities

This file is the single owner for platform-specific, drift-prone Agent capabilities used by the standards workflows. Stable development rules belong in `rules-*.md`; Catalog entries may index this file but must not copy its lists.

## Capability discovery contract

At the start of a workflow that depends on delegation, desktop control, containers, or another Agent product, inspect the capabilities exposed by the current session. Do not infer a model, sub-Agent role, tool, concurrency limit, automatic Skill discovery behavior, or filesystem/network permission from an earlier run.

Record only the facts needed for the current gate:

- Agent product and version when available;
- available delegation roles/models and the effective concurrency limit;
- required filesystem, shell, Docker, network, UI, and approval capabilities;
- host or container execution context and the resolved workspace path;
- capabilities that were unavailable, denied, or not verified.

If a required capability is unavailable or cannot be verified, fail the affected mutating gate and report the missing capability. A technical capability never expands authorization to commit, push, install, deploy, change data, or operate hardware.

## Current adapters

### Universal Adapter

- `universal` is the canonical capability Adapter for Codex, Kimi, Pi, and other
  products that consume `AGENTS.md + .agents/skills`; `codex`, `kimi`, and `pi`
  are aliases and must not change Rules, required Skills, exceptions, or fingerprint.
- The workspace `AGENTS.md` managed block is the correctness entry. `idevstd skills`
  physically installs all four self-contained Skills (`inhere-load-standards`,
  `inhere-doc-workflow`, `inhere-run-supmode`, `inhere-create-handoff`) into
  `~/.agents/skills` and the other target Agent skill directories, skipping each
  Skill's `scripts/`; there is no shim or fixed release path.
- Installed Skills call `idevstd load` and `idevstd script <name>` for every
  executable action; the single runtime at `~/.idevstd/runtime/` owns scripts, rules,
  and schemas.
- Semantic delivery emits one payload file; a hash mismatch or partial read means
  no downgrade and no resident identity.
- Kimi Code `0.28.1` exposed `--skills-dir` when checked on 2026-07-28. This is a
  drift-prone convenience capability and must be reverified in the active session;
  it is not runtime provenance or proof that the Agent followed required files.

### Codex Plugin

- The Plugin manifest exposes Skills from `./skills/`.
- Core routes use explicit `$inhere-*` Skill names.
- `idevstd skills` installs the same four Skills directly into `~/.codex/skills`, so
  consumption no longer depends on the Plugin marketplace cache.
- Resolver requests using `agent=codex` normalize to the `universal` Adapter.
- Plugin installation, marketplace registration, cachebusting, and reinstall are separate authorized operations; the standards Resolver does not perform them.

### Claude Adapter

Claude does not rely on reading the Codex manifest or automatic Skill discovery. The workspace `CLAUDE.md` Bootstrap must:

1. read the nearest `standards.json`;
2. call `idevstd load` with workspace, the finite task classes that apply to the current request, and `agent=claude`; the CLI verifies every resource hash and emits one verified semantic payload;
3. check both process exit status and the stable JSON error code;
4. read the emitted payload completely and verify the receipt's `payload_sha256`;
5. apply the delivered rule overlays and verify `session_fingerprint` before each mutating stage;
6. fail closed when a required resource is missing, a route does not match, or the fingerprint changes.

A hash mismatch, corrupt payload, or partial read has no downgrade and cannot establish resident state.
`idevstd skills` installs the four self-contained Skills directly into `~/.claude/skills`.

Catalog name-to-path mapping is the Claude equivalent of Codex `$skill-name` routing.

### Docker Claude

The image needs only the `idevstd` binary in `PATH`; it no longer embeds a Bootstrap
Adapter or Locator. Mount the host runtime read-only at `/opt/idev-std/runtime`
(optionally mount `~/.idevstd/packs` at `/opt/idev-std/packs`) and set:

```text
IDEV_STD_RUNTIME_ROOT=/opt/idev-std/runtime
IDEV_STD_PACKS_ROOT=/opt/idev-std/packs
```

The mounted runtime must be a complete clean runtime repository, including its `.git`
object database. Universal selection starts with `idevstd load --delivery semantic
--agent universal --workspace /workspace`; Claude uses `--agent claude`. The runtime's
own Loader then owns schema, Resolver, Git provenance, and delivery.

Do not mount a development source checkout as the runtime. Mount the caller's
workspace separately at its normal development path. Resolver output and other
inspectable artifacts must go to the workspace's `tmp/idev-std/`, never to the
read-only runtime mount or container system `/tmp`.

Do not pass Windows host paths to container Claude. The Resolver must emit
container-visible paths. Adapter acceptance evidence records the Agent/container/Python
versions, actual bind mounts, Resolver command and exit code, required files, and
session fingerprint. Automatic Skill discovery is not a v1 prerequisite.

The reusable Compose merge fragment is `templates/docker-compose.readonly.mount.yml`;
it intentionally does not invent an image, command, credential source, or container
lifecycle policy.
