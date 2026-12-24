# 更新日志

本文件记录 IDEV-STD（inhere-dev-standards）的所有重要变更。

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [2.1.2] - 2026-12-24

### 新增

- 支持通过环境变量 `IDEV_STD_SKIP` 或全局配置 `skip_env_vars`（如 `idevstd config set skip_env_vars=WORKER_JOB_ID`）在委派子任务中自动跳过 `load` / `resolve` / `probe`，返回单行 JSON `status: "SKIPPED"`（退出码 0）且不启动 Python；`IDEV_STD_SKIP=0` 可覆盖 `skip_env_vars` 强制加载，`lint` / `check` / `script` / `validate` / `doctor` 等命令不受影响。
- `idevstd which` 在配置或命中跳过条件时展示 `skip_env_vars`、`skip_active` 与 `skip_reason`；同步更新 `AGENTS.bootstrap.md`、`CLAUDE.bootstrap.md` 与 `inhere-load-standards/SKILL.md` 说明。

## [2.1.1] - 2026-12-22

### 修复

- 修复 `internal/cli/skills_test.go` 在 Linux 下的大小写去重用例路径假设，改为跨平台绝对路径。
- 修复 `validate_document.py` 分卷计划回链比对在 Windows 8.3 短路径（如 `RUNNER~1`）下的误报。
- 修复 `scripts/run_tests.py` 在 Windows CI Runner 上的 8.3 临时目录与编码问题（展开仓库外系统临时目录、固定 `PYTHONUTF8=1` 并在失败时输出尾部 traceback）。
- 修复 `.github/workflows/ci.yml` 与 `release.yml` 在 detached HEAD 检出时的分支挂载问题，确保 `validate_project.py` 在 PR 与 Tag Release 场景稳定通过。

### 变更

- 升级 GitHub Actions（`actions/checkout`、`actions/setup-go`、`actions/setup-python`）至 `v7`（适配 Node.js 24 运行时）。

## [2.1.0] - 2026-12-22

### 新增

- `SR1301` 安全密钥扫描 Lint 规则：以 `idevstd-check`（`error`）检测高置信私钥头与常见凭据前缀（AKIA、GitHub token 等），排除测试、testdata、文档与 Markdown 文件。
- `.github/` 开源基础设施：`ci.yml`（Ubuntu / Windows 双平台矩阵，覆盖 Go vet/test、项目校验、Python 测试与规则 Lint）、`release.yml`（Tag 触发，校验版本与 `CHANGELOG.md` 章节，构建并发布 5 平台归档与 `checksums.txt`）、Dependabot 配置以及 Issue / PR 模板。

### 变更

- 工作流体验增强：
  - `inhere-doc-workflow` 增加可选的前置澄清（Grill）：需求模糊或存在关键架构分叉时，先用聚焦选择题与用户收敛核心决策，再落盘设计文档。
  - `inhere-run-supmode` 将 `SUPERVISED_DELEGATION`（独立上下文 Worker 逐任务隔离执行、独立黑盒核验与原子提交）确立为推荐主路径，并补充完成前黑盒核对要求。
  - 清理 `rules-router-gates.md` 中过时的 launcher / 完整 attestation 表述。
- 模板与 Validator 减负：
  - `plan-checking.md` 与 `validate_preflight.py` 允许在不含 Preparation 时省略 4 行 `NOT_REQUIRED` 占位。
  - `plan.md` 与 `validate_document.py` 允许在无 `MINIMAL_NEW_MODULE` 时省略两张全 `NONE` 占位表。
- 构建与分发：`scripts/build-idevstd.sh` / `scripts/build-idevstd.ps1` 扩展为 5 平台交叉构建，并支持 `--archive` / `-Archive` 输出 `.tar.gz` / `.zip` 归档与 `checksums.txt`（含 `--host-only --archive` 本地冒烟路径）。
- 文档门面：重写中文主 `README.md` 并同步完整英文版 `README.en.md`，收口版本面约束，更新安装、发版 runbook 与 runtime consumer 文档。

### 移除

- 清理 0.x / 1.x 历史兼容包袱：删除 v1 文档工作流与 SUPMODE schema、v1 `version-surfaces.json`、0.11.1 候选版本兼容注册表；移除 Go CLI 的旧 `~/.config/idev-std/config.json` 回退、`IDEV_STD_RELEASES_ROOT` 兼容路径、旧 `.inhere-dev-standards-loader.json` shim 自动迁移以及本仓库旧 pin 字段。
- 移除 SUPMODE 旧 `.claude` / `.codex` 状态路径与 camelCase 别名，统一使用 `.idevstd/supmode/state.json` 与 `snake_case` 字段。

### 修复

- 修复 Windows 宿主下既有 Python 测试失败，双端测试全部通过（路径规范化、行尾差异与清理逻辑）。

## [2.0.0] - 2026-12-22

> **破坏性变更（Breaking Changes）**：本版本切换到单一版本 runtime 与 Go 原生 4-Skill 直装模型，
> 移除多版本 releases 集合、工作区版本 pin 和 trusted launcher / locator / shim。请阅读下方升级说明。

### 破坏性变更

- 移除不可变多版本 `~/.idevstd/releases/` 集合与工作区版本 pin（`standards_release` / `standards_revision`）；本机只保留一份最新 `~/.idevstd/runtime/`，每个规则包只保留一份最新 `~/.idevstd/packs/<name>/`。
- 移除 trusted launcher / locator / shim 模型及其相关 schema 与模块；`idevstd` 直接派发到所选 runtime 中的脚本，不再二次启动。
- 4 个 Skill 改为自包含：说明、参考文档、模板与路由表物理复制到各 Agent 的 skills 目录，需要执行脚本时统一走 `idevstd load` / `idevstd script <name>`。
- 简化 catalog / manifest schema，移除多版本与 trusted 相关 schema；工作区 `standards.json` 只声明意图（`profiles`、`rule_pack`、`local_context`、`local_rules`、`path_placeholders`、`exceptions`），不再记录版本号或 revision。

### 新增

- 一站式 `idevstd update`：一次更新本机 runtime、已登记规则包，并同步覆盖全部 Agent Skills。
- Go 原生全量 Skill 安装器：`idevstd skills install | sync | verify | uninstall`，以 `.idevstd-skills.json` 记录受管 Skill、路径与 `sha256`，支持 `skills.targets`、`--agent`、`--target`，并识别迁移旧版 1.x loader shim。
- `idevstd setup` 承担首次设置与环境自检，`idevstd check` 输出逐项状态与修复命令。

### 变更

- `standards.py` 改为单一版本加载，对存量工作区 `standards.json` 中历史 pin 字段静默忽略以保持零修改兼容；支持 `pack use` 切换规则包与 Profile。
- CLI 改为直接单版本分发，安装采用整目录替换；简化 `init` 与 `pack` 子命令。
- 精简 `release_flow` 与 `validate_project`；集成测试与 Docker 契约切换到单版本 runtime 挂载模型。
- 同步架构文档、README、安装/发布 runbook 与仓库入口说明。

### 修复

- `release: prepare` 在 `plugin_version` 与 `standards_version` 相同时按 key 正确筛选版本读取。

### 升级说明

- 存量 `standards.json` 无需修改即可加载，旧 pin 字段被忽略，可按需清理。
- 更新到 `idevstd 2.0.0` 后运行一次 `idevstd update` 完成 runtime、规则包与各 Agent Skills 的同步；
- 旧的 `~/.idevstd/releases/` 多版本目录与 trusted shim 不再使用，旧 `.inhere-dev-standards-loader.json` shim 会在 Skill 安装时被识别并清理迁移。

## [1.6.0] - 2026-12-13

### 新增

- 规则检查引擎 `rule_lint.py`：支持正则检查与命令检查、作用域/数据检查、`exceptions`、`--list`、稳定目录顺序与 `--self-test`，单个检查超时不会令整轮失败；自测示例可降低检查参数。
- `idevstd lint` 子命令：转发到所选 runtime 的 `rule_lint.py`。
- Loader `local_rules`（`LR` 编号）与 `idevstd-check` JSON 块支持；规则检查示例 schema 通过 `$ref` 共享；提供规则包本地规则模板，在 GR104 / GR107 / GR109 / SR1206 / SR1103 试点 `idevstd-check` 并在 Skill 中提示 lint。
- `idevstd hooks install | check | uninstall --git`：管理仓库 pre-commit 与 commit-msg 钩子。

### 变更

- Loader 抽取 `_merge_local_rules` 与 `_select_modules`；本地规则指纹纳入规则文件 hash。

### 修复

- 检查异常与豁免效果统一由 Loader 提供；修正规则 Lint 引擎测试作用域，使其仅使用自身本地规则。

## [1.5.0] - 2026-12-12

### 新增

- 路径占位符能力：新增 `path_placeholders` 模块、清单字段与 `git_root` 占位符 schema；校验和比较前展开根占位符。
- `DOC_REF_NOT_LINKED` 检查：检测行内代码引用已跟踪 `.md` 文件但未建立链接的情况。
- 候选 `git_root` 与完成报告根路径统一契约到 `<NAME>` 占位形式。

### 变更

- 文档规则补充相对链接要求；`plan-checking` 模板与候选 CLI 文档补充占位符说明；刷新规则包黄金摘要以匹配契约文本变化。

### 修复

- 测试中避免固化字面量版本号，保持与发布版本解耦。

## [1.4.1] - 2026-11-13

### 变更

- 续跑（continuation）hook 改用 `suga hooks.commands` 配置方式管理。
- Runbook 补充 `suga hooks.commands` 安装流程说明；记录 suga 配置读取输出格式。

## [1.4.0] - 2026-11-12

### 新增

- Review ledger 2.2.0：支持分轮推进与轮次控制；第 3 轮起要求用户批准并支持 `RISK_ACCEPTED`；开启新一轮必须存在未关闭 blocker；校验 receipt 提交顺序；报告 review ceremony 开销。
- 规则补充轮次控制、风险接受与本地工具暴露层级说明。

### 变更

- 刷新规则包黄金摘要并避免规则文本中出现已登记版本字面量。

### 修复

- 重放候选时跳过下一轮顺序检查；空白批准与风险证据按空值处理。

## [1.3.1] - 2026-11-12

### 新增

- 模板补充分卷校验范围、`unrelated_literals` 计数与前置检查说明（`plan-part` 1.0.1、`plan-checking` 1.3.2）。
- SUPMODE 文档补充状态写入顺序与 hooks 安装示例。

### 变更

- 计划与模板注释说明可选任务字段；测试移除与 release 版本相等的字面量。

### 修复

- `idevstd hooks preview next` 的可用命令提示包含 hooks 子命令。

## [1.3.0] - 2026-11-11

### 新增

- 续跑 hooks：统一 `.idevstd` 状态与冷却路径及共享记录助手；新增共享 `continuation_hook` 适配器并移除 Node Stop hook。
- `idevstd hooks install | check | uninstall`（idevstd 0.6.0）。
- 计划分卷 `plan-part` 类型、任务包链接校验与修订决策表。
- 文档：续跑 hooks 契约 0.4、相关 runbook 与 Skill 更新；续跑测试迁移到 `unittest` 以便 `run_tests.py` 执行。

### 修复

- 人工发起的对话回合重置续跑计数；按 `SUGA_HOME` 读取 suga 配置。

## [1.2.2] - 2026-11-11

### 新增

- `idevstd resolve` 支持 `--thinking-mode`；`pin` 脚本透传 `--help`。
- 模板补充 preflight 约束与可选计划任务字段；candidate 诊断区分已提交源与脏工作树。

### 修复

- 修复工作流可用性问题并补充对应回归测试。

## [1.2.1] - 2026-10-31

### 修复

- Review ledger 允许在途单轮记录及一次纠正性确认轮。
- `release: prepare` 不再递增与本次发布版本相等的模板版本号。

### 变更

- 刷新规则包黄金摘要以匹配更新后的 review 契约；补充单轮 ledger 与纠正确认轮测试。

## [1.2.0] - 2026-10-30

### 新增

- 工作区注册表与批量操作：`idevstd workspaces`、`upgrade --all`、`pack update --all`；成功 apply 后登记工作区，仅扫描真实 pin 并记录已确认的空操作运行。
- 设计与计划流程要求说明代码组织并纳入结构审查；新增 Go 结构规则 GR107–GR110，退役 GR105 / GR106。

### 变更

- 移除 SR105 / SR106 别名而非重定向；模板版本排除于精确覆盖当前值检查；测试避免固化发布版本字面量。

## [1.1.0] - 2026-10-20

### 新增

- 全局 `~/.idevstd` 目录与结构化 `config.json`；二进制与 Loader 的 releases root 回退支持配置文件和 `~/.idevstd/releases` 默认值。
- `idevstd` 命令与能力增强：
  - 脚本白名单按名称映射到 Plugin 相对路径，并新增 `validate_document`；
  - 错误增加 `next` 恢复命令字段；安装写入缺失的稳定指针；`check` 报告环境状态，`setup` 完成首次设置；
  - `init` 由 `idevstd` 统筹执行；写命令探测 releases root 以原子创建；
  - `mirrors` 拉取规则包与核心源，新增 `pack add / install / list`；`pack use`、`pack update` 与 `upgrade` 通过目标 release pin；`sync` 安装工作区 pin 所需的核心与规则包；
  - `pack-diff` 比较两个规则包目录；规则包 `core_min` 声明。
- Loader 能力目录新增 `pin`、`init-rule-pack`、`migration-target`、`pack-diff` 声明；实现 `pin` 子命令重写已绑定工作区 pin、`init --rule-pack` 固定已安装规则包，以及 `pin` / `init` 的 `migration-target` 选择模式。
- 文档：五命令快速开始、用户与维护者 runbook、Agent 确认规则。

### 修复

- 用户域 shim release 的选择与 setup 不再依赖工作目录 pin；校验在跨工作区路径下测量 resolver 响应。
- 避免 1.1.0 版本字面量与下一版本冲突；测试隔离 `IDEV_STD_HOME` 与 `IDEV_STD_CONFIG`，并新增双版本 runtime 与带 tag 规则包 fixture。

## [1.0.0] - 2026-10-18

### 新增

- IDEV-STD 首次公开发布：
  - 中央开发规范参考与项目类型 Profile；
  - 规范 Resolver / Loader 与 JSON schema；
  - 4 个场景化 Skill、工作区 Bootstrap 模板与 Docker 挂载模板；
  - Plugin manifest、repo-local Codex marketplace 与项目校验/迁移脚本；
  - 架构文档、安装与发布 runbook、许可证。
- 初始发行准备：`release: prepare plugin 1.0.0` 与本仓库 standards 工作区 pin 1.0.0。
