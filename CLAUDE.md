# Inhere Dev Standards Development Rules(IDEV-STD)

本仓库维护 IDEV-STD 中央开发规范、Profile、Resolver、Bootstrap 模板与 Codex Plugin。规则正文只能在 Plugin 的 `references/` 中维护；Profile、模板和生成文件不得复制规则正文成为第二真源。

## 开发边界

- IDEV-STD 的设计、计划、审核和后续开发调整统一在本仓维护；业务工作区只保留自身接入计划、工作区事实和运行证据，不再维护中央规范设计副本。
- 本仓库由多个 Agent 并行开发。保留并适配他人的在途修改，不回退、不覆盖不属于当前任务的文件。
- Plugin 根固定为 `plugins/inhere-dev-standards/`；repo-local marketplace 固定为 `.agents/plugins/marketplace.json`。
- 不手工安装、注册或重新安装 marketplace/Plugin；此类操作必须获得单独授权，并使用官方 Codex/plugin-creator 流程。
- 不在 manifest 中虚构 repository、homepage、license、邮箱、URL、图标、MCP、App 或 Hook；未知字段省略。
- 临时报告、迁移盘点和可人工核验的中间产物写入本仓库 `tmp/`，不得写入系统临时目录。
- 中央目录在 Docker 中必须只读挂载；本机 runtime 与规则包目录在容器中通过
  `IDEV_STD_RUNTIME_ROOT` / `IDEV_STD_PACKS_ROOT` 只读共享；运行产物写入工作区自身的 `tmp/idev-std/`。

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
- Bootstrap、Skill 自包含与 Docker fixture 必须验证 required files、稳定错误码、`effective_rules` 和 session fingerprint；缺少 required 内容时 fail closed。

## Release 与运行时更新流程

本机只保留一份最新 `~/.idevstd/runtime/` 与每个规则包一份最新 `~/.idevstd/packs/<name>/`，并把
4 个最新 Skill 全量直装到各目标 Agent 目录；不再有不可变多版本 releases 集合、工作区版本 pin 或
Codex marketplace 缓存刷新阶段。发布必须严格按以下顺序执行，各阶段分别记录证据，不得把开发源码、
本机 runtime、Agent skills 目录与业务工作区混为同一层：

```text
source checkout
  → tag（固定 source identity）
  → build（构建内嵌该 release 的 idevstd）
  → install binary（覆盖 PATH 中的 idevstd）
  → idevstd update（更新本机 runtime、规则包与全部 Agent Skills）
```

1. **Tag：固定 source identity**
   - 在中央仓库完成实现、测试、validator、版本面和 release commit；保留无关 dirty work，不纳入 release。
   - 先确认 Plugin version、Standards version、release commit 和 tag 目标一致。
   - tag 只能指向已验证的 release source commit；不得先改 manifest 再用另一个后续 commit 作为 tag。
   - tag 创建后不得移动或强制覆盖；发现 identity 错误时停止发布并记录修复，不 push 错误 tag。
   - 脚本：`idevstd script release_flow status|prepare|tag --version <release> …`（或开发 checkout 内
     `python3 plugins/inhere-dev-standards/scripts/release_flow.py …`；默认 dry-run，`--apply` 才执行；
     门禁失败返回 `RELEASE_*` 并停止）。
   - `prepare` 与 `tag` 会执行维护者私有词扫描：`IDEV_STD_PRIVATE_TERMS` 指向维护者私有词表（不在本仓库中），
     未提供或有命中即停止（`RELEASE_PRIVATE_TERMS_MISSING`/`RELEASE_PRIVATE_TERMS_FOUND`）。

2. **Build：构建内嵌该 release runtime 的二进制**
   - tag 之后运行 `scripts\build-idevstd.ps1 -BundleTag v<release>`（Windows）或
     `scripts/build-idevstd.sh --bundle-tag v<release>`（Linux/macOS）；脚本先 `go vet`/`go test`，
     再 `git bundle create/verify` 并把 `runtime.bundle`、`bundle.json` 注入 `internal/embedded/`。
   - 验证产物 `idevstd version` 显示 `embedded=<release>@<revision 前 8 位>`。
   - 构建是本地动作；把二进制安装到 PATH、在任何机器执行 `install`/`setup`/`update`、任何分发都需
     单独授权，不在下文一次性授权内（结构见架构文档）。

3. **Install binary 与 update：交付到本机**
   - 用新构建的宿主平台产物覆盖 PATH 中已有的 `idevstd`（保留旧二进制备份），重启终端或 Agent 进程。
   - 运行 `idevstd update`：安装内嵌的新 `runtime/`、更新已登记规则包，并自动把 4 个最新 Skill
     同步覆盖到全部目标 Agent 目录（旧版 `.inhere-dev-standards-loader.json` shim 自动迁移）。
   - 验证 `idevstd check` 全部 OK、`idevstd skills verify` 返回 `OK`，并在中央仓库与业务工作区实测
     `idevstd load --delivery semantic`、`idevstd lint`；存量带 `standards_release`/`standards_revision`
     的 `standards.json` 应零修改兼容。
   - 这一步会写入 `~/.idevstd/` 与各 Agent 的 `skills/` 目录，属于安装动作，需单独点名授权。

4. **业务工作区与规则包**
   - 2.0 起业务工作区不再 pin 版本：存量清单零修改即可加载，可按需清理冗余 pin 字段，不需要为升级规范
     修改或提交各业务工作区。
   - 规则包通过 `idevstd pack add`/`pack install`/`pack update` 与 `idevstd pack use` 管理；包仓库打
     `v<version>` tag 后由使用者本机 `idevstd update` 拉取。
   - 历史 `idev-std-releases` 目录不会被自动删除；`IDEV_STD_RELEASES_ROOT` 或旧 `config.json` 键由
     `idevstd check` 报提示性 `WARN`。

### Release 一次性授权

- 只读动作不需要授权。只读动作包括 `status`、各子命令的 dry-run、`doctor`、`probe`、validator 和测试。
- 用户可以用一次明确授权批准一个版本的发布。授权必须点名版本号，可以在当前会话中用一句话给出。
- 该授权覆盖该版本流水线中的以下 `--apply` 阶段：`prepare --apply --commit` 与 `tag --apply`。
- 授权同时点名业务工作区清单时，该授权也覆盖这些工作区下列出的本地动作。
- 把新二进制安装到 PATH、运行 `idevstd setup`/`update`（写入 `~/.idevstd` 与各 Agent skills 目录）、
  安装或重装 Plugin 仍需单独授权。
- 授权只对点名的版本和当前会话有效。授权不跨版本，也不跨会话。计划批准或历史批准不构成授权。
- 任一阶段返回 `RELEASE_*` 错误码时，立即停止并向用户报告。identity、hash 或版本面不一致时同样处理。
- 需要偏离本流程时，先停止并重新取得授权。偏离包括重试以外的修复、修改 registry、跳过阶段和回滚。
- 以下动作始终禁止，一次性授权也不能放开：`--force`、移动或重写已发布 tag、覆盖已存在的 tag、
  手工编辑 Plugin cache 或 `config.toml`、手工复制 Skill 或 `.idevstd-skills.json` 绕过校验。
- push 到远端仍需维护者另行明确要求。
- 每个 `--apply` 阶段照常保留证据。全部阶段结束后，向用户一次性汇报各阶段结果。

### Release 阻断与回滚

- 任一阶段的 source/tag/revision、版本面、validator、runtime `doctor --consumer` 或 Skill 校验不一致，
  立即停止后续阶段并报告首个失败边界。
- 不得通过重新计算 hash、修改旧 tag、手工覆盖 runtime 目录、开发 checkout 直接充当消费来源或跳过
  `idevstd update` 来绕过 identity 检查。
- 脚本报错即为首个失败边界，不得改用手工步骤绕过同一门禁。
- 回滚：保留旧二进制与历史 runtime 备份（`.runtime-old-*`）可退回上一版本；Agent Skills 用
  `idevstd skills uninstall` 清理。回滚不在一次性授权范围内，执行前必须重新取得授权。远端 push、
  release 页面、安装和业务部署仍需单独授权。

<!-- BEGIN INHERE DEV STANDARDS v:1 -->
## Central Development Standards

1. Load the canonical `inhere-load-standards` Skill first and follow it (local read-only lookups excepted). On a normal path run `idevstd load --delivery semantic --accept-delta` at most once with workspace, finite tasks, `--agent claude --consumer-mode`, and thinking mode. The receipt `binding_status` is the binding result. Use probe only for init or diagnosis, and `--help` only for a real command/argument mismatch. An unbound directory receives the baseline rules inline and is reported unbound; a broken binding fails closed.
2. Require exit 0. Read the receipt's `payload_path` file completely and verify `payload_sha256`. Do not read the machine manifest or re-read a logical resource through a platform cache. Save `delivery_id` as `resident_delivery_id` only after the full payload read succeeds.
3. For a same-session task/mode change, pass the saved resident identity. Any Context Miss (new session, handoff, summary/context loss, partial or unverifiable residency) omits the hint and requires FULL. `REUSED` reads zero bytes. For `DELTA`, verify that its `base` equals the resident, read the delta file completely and verify its hash; `-` resources no longer apply, `=` resources stay, `+` sections are new. Then save the new `delivery_id`. Any DELTA failure voids both identities and the next load omits the hint. A partial read or hash mismatch stops with no downgrade and never saves a resident identity.
4. Before every mutating stage, call `idevstd resolve --response verify` with the saved fingerprint and scope digest. `inputs_unchanged=true` is an input fact, not semantic residency proof. Any mismatch or missing/failed payload requires fail-closed FULL reload without a resident hint.
5. Receipt reminder IDs only emphasize already loaded unchanged rules. IDs never replace Rule text, overlays, or Workflow Skills.
6. After the complete payload read and `payload_sha256` verification, locally emit one summary of at most 6 lines: binding, Profile/task, delivery state (FULL/REUSED/DELTA), resource count, and `hash=VERIFIED`. After the first stable error, stop same-class retries and expose exactly one recovery action. Put verbose command output under the workspace `tmp/idev-std/`.
<!-- END INHERE DEV STANDARDS -->
