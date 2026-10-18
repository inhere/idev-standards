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
- tag 与 release 的 `--apply` 阶段按下文「Release 一次性授权」执行。
- 提交前必须核对 `git status --short`，仅纳入当前任务拥有的文件，并保留无关 dirty work。

## 验证

- 所有 JSON 必须通过严格解析；Catalog、Profile、workspace manifest 与 Resolver 输出还需通过对应 schema/fixture。
- 每个 Skill 分别运行 skill-creator `quick_validate.py`，整个 Plugin 运行 plugin-creator `validate_plugin.py`。
- Plugin validator 因尚未完成的 Skill TODO 失败时，准确报告失败项，不得越界修改其他 Agent 拥有的 Skill。
- Bootstrap、Claude Adapter 与 Docker fixture 必须验证 required files、稳定错误码、`effective_rules` 和 session fingerprint；缺少 required 内容时 fail closed。

## Release 与 Agent Plugin 采用流程

发布必须严格按以下顺序执行，四个阶段分别记录证据，不得把开发源码、runtime、用户缓存和业务工作区混为同一层：

```text
source checkout
  → tag
  → publish runtime
  → update Codex/Claude cache
  → user project upgrade
```

1. **Tag：固定 source identity**
   - 在中央仓库完成实现、测试、validator、版本面和 release commit；保留无关 dirty work，不纳入 release。
   - 先确认 `Plugin version`、`Standards version`、`standards_revision`、release commit 和 tag 目标一致。
   - tag 只能指向已验证的 release source commit；不得先改 manifest 再用另一个后续 commit 作为 tag，避免 `standards_revision` 与 HEAD 漂移。
   - tag 创建后不得移动或强制覆盖；发现 identity 错误时停止发布并记录修复，不 push 错误 tag。
   - 脚本：`idevstd script release_flow prepare --version <release> …` 与 `idevstd script release_flow tag --version <release> …`（默认 dry-run，`--apply` 才执行；stage 门禁失败返回 `RELEASE_*` 并停止）。
   - prepare 与 tag 会执行维护者私有词扫描：`IDEV_STD_PRIVATE_TERMS` 指向维护者私有词表（不在本仓库中），未提供或有命中即停止（`RELEASE_PRIVATE_TERMS_MISSING`/`RELEASE_PRIVATE_TERMS_FOUND`）。

2. **Publish runtime：从 tag/source 创建 immutable runtime**
   - runtime source 必须是 clean、detached、self-contained Git repository；attached 开发 checkout 不得直接作为 promotion source。
   - 使用 `scripts/runtime_release_promotion.py preview`，确认 `planned_result=CREATED`、`doctor=PASS`、`clean=true`、`detached=true`、`self_contained=true` 后，才执行 `apply`。
   - `apply` 的 `source` 必须是 tag 对应的 detached clone，`--revision` 必须等于该 clone 的 HEAD；目标为 `IDEV_STD_RELEASES_ROOT/<release>`，只允许原子创建，不覆盖已有不同 identity 的 runtime。
   - apply 后重新检查 target identity、Plugin manifest、Catalog、Trusted Launcher 和 runtime doctor；未通过不得进入 cache refresh。
   - 脚本：`idevstd script release_flow publish --version <release> …`（默认 dry-run，`--apply` 才执行；stage 门禁失败返回 `RELEASE_*` 并停止）。

3. **Update cache：只从已发布 runtime 刷新 Agent Plugin**
   - 正常消费来源必须是已发布 runtime 的 marketplace，例如 `<releases-root>/<release>`；开发 checkout 只用于中央维护，不作为用户运行来源。
   - 通过官方 `plugin-creator` 更新流程读取 marketplace name、注册或切换到 runtime marketplace，再执行 `codex plugin add <plugin>@<marketplace>`；不得手工编辑用户 cache、`config.toml` 或 marketplace 文件。
   - 更新后用 `codex plugin list` 核对 `installed, enabled`、版本和 source path；逐文件核对用户 cache 与 runtime Plugin 内容一致。
   - cachebuster 仅用于开发迭代刷新；发布 runtime 消费默认使用稳定 SemVer，不把 `+codex.*` 当作新的 release 版本。
   - 脚本：`idevstd script release_flow refresh-cache --version <release> …`（默认 dry-run，`--apply` 才执行；stage 门禁失败返回 `RELEASE_*` 并停止）。

4. **User project upgrade：业务工作区采用 runtime pin**
   - 用户项目先更新自身 `standards.json` 的 `standards_release` 与对应 `standards_revision`，再重新执行 Locator/Probe/semantic Load 和 fingerprint/payload hash Gate。
   - adoption 只读取 `IDEV_STD_RELEASES_ROOT/<release>` 选择的完整 runtime；不得把 `INHERE_DEV_STANDARDS_ROOT`、开发 checkout 或 Plugin discovery cache 当成 runtime provenance。
   - 验证业务工作区 BOUND、selected release、Plugin/Skill 版本、session fingerprint 和 payload hash；通过后才允许新会话消费新规范。
   - 脚本：`idevstd script release_flow adopt --version <release> …`（默认 dry-run，`--apply` 才执行；stage 门禁失败返回 `RELEASE_*` 并停止）。

5. **（可选）构建内嵌 runtime 的二进制**
   - tag 之后可用 `scripts/build-idevstd.sh --bundle-tag v<release>`（Windows `scripts\build-idevstd.ps1 -BundleTag v<release>`）构建内嵌该 release 的 `idevstd`；`idevstd install` 把它经 release 自带 promotion 安装到 releases root。
   - 构建是本地动作；把二进制安装到 PATH、在任何机器执行 `install`、任何分发都需单独授权，不在下文一次性授权内（结构见 `docs/architecture.md`）。

### Release 一次性授权

- 只读动作不需要授权。只读动作包括 `status`、各子命令的 dry-run、doctor、probe、validator 和测试。
- 用户可以用一次明确授权批准一个版本的完整发布。授权必须点名版本号，可以在当前会话中用一句话给出。
- 该授权覆盖该版本流水线中的以下 `--apply` 阶段：`prepare --apply --commit`、`tag --apply`、`publish --apply`、中央仓库 `adopt --apply`、`refresh-cache --apply`。
- `refresh-cache --apply` 内通过官方 `codex plugin` 流程完成的更新也在覆盖范围内。手工安装或重装 Plugin 仍需单独授权。
- 授权同时点名业务工作区清单时，该授权也覆盖这些工作区的 `adopt --apply` 和对应的本地 release commit。
- 授权只对点名的版本和当前会话有效。授权不跨版本，也不跨会话。计划批准或历史批准不构成授权。
- 任一阶段返回 `RELEASE_*` 错误码时，立即停止并向用户报告。identity、hash 或 pin 不一致时同样处理。
- 需要偏离本流程时，先停止并重新取得授权。偏离包括重试以外的修复、修改 registry、跳过阶段和回滚。
- 以下动作始终禁止，一次性授权也不能放开：`--force`、移动或重写已发布 tag、覆盖已存在的 runtime、手工编辑 Plugin cache 或 `config.toml`。
- push 到远端仍需维护者另行明确要求。
- 每个 `--apply` 阶段照常保留证据。全部阶段结束后，向用户一次性汇报各阶段结果。

### Release 阻断与回滚

- 任一阶段的 source/tag/revision、runtime doctor、target identity、cache source 或 user project pin 不一致，立即停止后续阶段并报告首个失败边界。
- 不得通过重新计算 hash、修改旧 tag、强制覆盖 runtime、从开发 checkout 刷 cache 或跳过 user project adoption 来绕过 identity 检查。
- 脚本报错即为首个失败边界，不得改用手工步骤绕过同一门禁。
- 回滚按阶段处理：未 publish 的 tag/runtime 不进入用户 cache；已发布 runtime 保留 immutable evidence；用户项目恢复到上一个已验证 release pin。回滚不在一次性授权范围内，执行前必须重新取得授权。远端 push、release 页面、安装和业务部署仍需单独授权。

<!-- BEGIN INHERE DEV STANDARDS v:1 -->
## Central Development Standards

Before workspace work (local read-only lookups excepted), load the canonical `inhere-load-standards` Skill of the pinned runtime and follow it. It gives the exact semantic delivery command, task choice, and when to read more.

1. Workspace rules need `BOUND`. Unbound gives the baseline. Broken must fail closed.
2. Verify the payload hash. After a partial read, keep no resident id (no downgrade).
3. Pass the fingerprint Gate before every mutation.
4. Loader and Workflow Skills do not authorize changes beyond the current request.
<!-- END INHERE DEV STANDARDS -->
