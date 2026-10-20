# Inhere Dev Standards Development Rules(IDEV-STD)

本仓库维护 IDEV-STD 中央开发规范、Profile、Resolver、Bootstrap 模板与 Codex Plugin。规则正文只能在 Plugin 的 `references/` 中维护；Profile、模板和生成文件不得复制规则正文成为第二真源。

## 开发边界

- IDEV-STD 的设计、计划、审核和后续开发调整统一在本仓维护；业务工作区只保留自身接入计划、工作区事实和运行证据，不再维护中央规范设计副本。
- 本仓库由多个 Agent 并行开发。保留并适配他人的在途修改，不回退、不覆盖不属于当前任务的文件。
- Plugin 根固定为 `plugins/inhere-dev-standards/`；repo-local marketplace 固定为 `.agents/plugins/marketplace.json`。
- 不手工安装、注册或重新安装 marketplace/Plugin；此类操作必须获得单独授权，并使用官方 Codex/plugin-creator 流程。
- 不在 manifest 中虚构 repository、homepage、license、邮箱、URL、图标、MCP、App 或 Hook；未知字段省略。
- 临时报告、迁移盘点和可人工核验的中间产物写入本仓库 `tmp/`，不得写入系统临时目录。
- 中央目录在 Docker 中必须只读挂载；运行产物写入工作区自身的 `tmp/idev-std/`。

## Issue 跟踪与 Git

- 任务跟踪使用本仓库的 GitHub Issues。
- 默认分支为 `main`。push、建分支和其他远端变更需维护者明确授权；未 push 前不声称远端已同步。
- 对已授权内容，exact-owner 本地原子提交默认允许，不另设人工 Gate；每个功能点或可独立验证的
  子任务完成后及时提交，阶段阻断可使用如实命名的 checkpoint/corrective commit，不得冒充完成。
- 分支、remote、push、安装、部署和其他外部生命周期动作仍需各自明确授权。
- tag 与 release 的 `--apply` 阶段按 AGENTS.md「Release 一次性授权」执行。
- 提交前必须核对 `git status --short`，仅纳入当前任务拥有的文件，并保留无关 dirty work。

## 验证

- 所有 JSON 必须通过严格解析；Catalog、Profile、workspace manifest 与 Resolver 输出还需通过对应 schema/fixture。
- 每个 Skill 分别运行 skill-creator `quick_validate.py`，整个 Plugin 运行 plugin-creator `validate_plugin.py`。
- Plugin validator 因尚未完成的 Skill TODO 失败时，准确报告失败项，不得越界修改其他 Agent 拥有的 Skill。
- Bootstrap、Claude Adapter 与 Docker fixture 必须验证 required files、稳定错误码、`effective_rules` 和 session fingerprint；缺少 required 内容时 fail closed。

<!-- BEGIN INHERE DEV STANDARDS v:1 -->
## Central Development Standards

Use exactly one caller-selected entry mode. An ordinary prompt or model claim cannot select trusted mode. After any trusted failure, silent fallback is forbidden.

### `autonomous_resolver`

1. Load the canonical `inhere-load-standards` Skill first and follow it (local read-only lookups excepted). It gives the exact commands, how to pick tasks, and when to read more. On a normal path, run the managed Locator and semantic load at most once each via the PATH entry `idevstd` (`idevstd load|resolve …`). The receipt `binding_status` is the binding result. Use probe only for init or diagnosis. It routes only to the pinned release's own Locator and Loader. If `idevstd` is absent or fails with `IDEV_STD_*`, run the managed Locator directly. Use `--help` only for a real command/argument mismatch or explicit user diagnosis. Select the workspace-pinned clean runtime from the releases root (`IDEV_STD_RELEASES_ROOT`, default `~/.idevstd/releases`). Use that release's canonical Loader. `INHERE_DEV_STANDARDS_ROOT` is exact-root compatibility/recovery only. An unbound directory receives the baseline rules inline. Report the directory as unbound. A broken binding fails closed.
2. Run `idevstd load --delivery semantic --accept-delta` with workspace, finite tasks, `--agent claude --consumer-mode`, and thinking mode. Do not pass `--standards-root`. Locator uses the workspace pin and `IDEV_STD_RELEASES_ROOT` to dispatch the clean, detached, self-contained `runtime-release`. A discovery-cache Resolver cannot resolve another revision.
3. Require exit 0. Read the receipt's `payload_path` file completely and verify `payload_sha256`. Do not read the machine manifest or re-read a logical resource through a platform cache. Save `delivery_id` as `resident_delivery_id` only after the full payload read succeeds.
4. For a same-session task/mode change, pass the trusted resident identity. Any Context Miss (new session, handoff, summary/context loss, partial or unverifiable residency) omits the hint and requires FULL. `REUSED` reads zero bytes. For `DELTA`, verify that its `base` equals the resident. Read the delta file completely and verify its hash. `-` resources no longer apply. `=` resources stay. `+` sections are new. Then save the new `delivery_id`. Any DELTA failure voids both identities, and the next load omits the hint. Other states return FULL and require reading the new payload. A partial read or hash mismatch stops with no downgrade and never saves a resident identity.
5. Before every mutating stage, call `idevstd resolve --response verify` with the saved fingerprint and scope digest. `inputs_unchanged=true` is an input fact, not semantic residency proof. Any mismatch or missing/failed payload requires fail-closed FULL reload without a resident hint.
6. Receipt reminder IDs only emphasize already loaded unchanged rules. IDs never replace Rule text, overlays, or Workflow Skills.
7. The next `load` selects a workspace pin change. An already-loaded conversation or context never reloads itself.
8. After the complete payload read and `payload_sha256` verification, locally emit one summary of at most 6 lines. The summary contains binding, selected runtime, Profile/task, delivery state (FULL/REUSED/DELTA), resource count, and `hash=VERIFIED`. The summary is not residency proof.
9. After the first stable error, stop same-class retries and expose exactly one recovery action. Put verbose command/stdout/stderr under the workspace `tmp/idev-std/`, never in system temp, the issue tracker (gofer tracker or Beads), handoff, or Plugin cache.

### `trusted_launcher`

Accept trusted mode only after the managed Bootstrap Adapter dispatches to the selected release's tracked `trusted_launcher.py`. The adapter is `idevstd trusted …` or its `exec-trusted` fallback. The dispatch comes before any compatibility read or evidence creation. Require that clean runtime's consumer-mode content-bound bundle and complete attestation. Follow the canonical Loader's linked Trusted Launcher contract. Do not invoke Resolver or read host files. Consume only `resources.order` and emit one strict report. Require safe mode, strict MCP, sterile cwd, empty model tool surface, zero tool use, external evidence verification, and atomic completion. Any Gate failure stops. Autonomous use requires a new explicit caller selection.
<!-- END INHERE DEV STANDARDS -->
