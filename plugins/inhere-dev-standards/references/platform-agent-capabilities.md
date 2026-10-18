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
- The workspace `AGENTS.md` managed block is the correctness entry. An optional
  workspace/user `.agents/skills/inhere-load-standards` shim improves discovery only.
- The shim routes to the active runtime release's canonical Loader. It never carries
  Rules, other Workflow Skills, a fixed revision, or a physical release path.
- Semantic delivery emits one payload file; a hash mismatch or partial read means
  no downgrade and no resident identity.
- Kimi Code `0.28.1` exposed `--skills-dir` when checked on 2026-07-28. This is a
  drift-prone convenience capability and must be reverified in the active session;
  it is not runtime provenance or proof that the Agent followed required files.

### Codex Plugin

- The Plugin manifest exposes Skills from `./skills/`.
- Core routes use explicit `$inhere-*` Skill names.
- Resolver requests using `agent=codex` normalize to the `universal` Adapter; the
  Codex Plugin remains a Codex-specific discovery and distribution surface.
- Plugin installation, marketplace registration, cachebusting, and reinstall are separate authorized operations; the standards Resolver does not perform them.

### Claude Adapter

Claude does not rely on reading the Codex manifest or automatic Skill discovery. The workspace `CLAUDE.md` Bootstrap must:

1. read the nearest `standards.json`;
2. call the central Loader `load` command with workspace, the finite task classes that apply to the current request, and `agent=claude`; the CLI verifies every resource hash and emits one verified semantic payload;
3. check both process exit status and the stable JSON error code;
4. read the emitted payload completely and verify the receipt's `payload_sha256`;
5. apply the delivered rule overlays and verify `session_fingerprint` before each mutating stage;
6. fail closed when a required resource is missing, a route does not match, or the fingerprint changes.

A hash mismatch, corrupt payload, or partial read has no downgrade and cannot establish resident state.
Source, runtime promotion, Adapter refresh with a fresh Process, and workspace adoption are separate
evidence gates.

Catalog name-to-path mapping is the Claude equivalent of Codex `$skill-name` routing.

### Docker Claude

The image must contain the fixed Bootstrap Locator Adapter at
`/opt/idev-std-bootstrap/runtime_locator.py`. Build that Adapter from the Plugin
root using the canonical `skills/inhere-load-standards/scripts/runtime_locator.py`;
do not copy a second implementation or a full Resolver into the image. The
release-independent PATH entry `idevstd` (built from `cmd/idevstd`) may be
added at `/opt/idev-std-bootstrap/idevstd`; it only routes to the selected
release's own Locator and Loader.

Mount the runtime release collection read-only at `/opt/idev-std-releases` and set:

```text
IDEV_STD_RELEASES_ROOT=/opt/idev-std-releases
```

Each pure-SemVer child selected by the workspace pin must be a complete runtime
repository, including its `.git` object database. Universal selection starts
with `idevstd locate --workspace /workspace`, or `python3
/opt/idev-std-bootstrap/runtime_locator.py select --workspace /workspace --entry
universal` when the binary is absent; Trusted mode starts with `idevstd trusted`
or the same Adapter's `exec-trusted` command. The selected release's full Loader or Trusted Launcher
then owns schema, Resolver, compatibility, Git provenance, and evidence.

A caller that can mount only one release may continue to use the exact
`INHERE_DEV_STANDARDS_ROOT` compatibility mode. Exact mode does not turn the
image Adapter or mount path into revision truth and must match the workspace pin.

Mount the caller's workspace separately at its normal development path. Resolver output and other inspectable artifacts must go to the workspace's `tmp/idev-std/`, never to the read-only Plugin mount or container system `/tmp`.

Do not pass Windows host paths to container Claude. The Resolver must emit container-visible paths. Adapter acceptance evidence records the Agent/container/Python versions, actual bind mounts, Resolver command and exit code, required files, and session fingerprint. Automatic Skill discovery is not a v1 prerequisite.

The reusable Compose merge fragment is `templates/docker-compose.readonly.mount.yml`; it intentionally does not invent an image, command, credential source, or container lifecycle policy. The focused image fixture is `scripts/tests/fixtures/runtime-locator-image/Dockerfile`, whose build context is the Plugin root.
