<!-- template_id: plan; template_version: 1.3.1 -->
# 单版本 Runtime 与全量直装 Skills（2.0.0） 实施计划

> 状态：Draft 0.1 / 已批准（2026-12-22 用户：“批准本计划 0.1，开始实施 A–D 波次”；授权 A–D 波次本地实施、本地验证与本地提交；执行模式：`SUPERVISED_DELEGATION`；F 波次外部动作另行授权）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-12-22 | Antigravity | 初稿：按已批准设计 0.1（Q1 移除 `trusted_launcher`、Q2 定版 `2.0.0`）拆解 A–D、F 波次任务 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 思考模式、scope freeze 与停止条件

- 思考模式：`RIGOROUS`（SR1408：计划阶段强制严谨型）。
- 核心目标：落地已批准设计的 D1–D6 与 Q1/Q2（`2.0.0`），彻底去掉多版本 runtime 与工作区版本 pin，由 Go 原生将 4 个最新自包含 Skills 物理复制到各对应 Agent 目录，简化 CLI / Python Runtime / 发版流程，并保持对存量工作区 `standards.json` 的零修改兼容。
- scope freeze：只实施设计中明确的目录布局、Go 全量 Skills 安装器、4 个 Skill 自包含改造、工作区 manifest 兼容简化、Go CLI 路由与命令集重构、Python Runtime 与 `trusted_launcher` 清理、发版脚本瘦身、Docker 单目录适配与文档测试更新。不改动规则正文语义、语义交付 `FULL`/`DELTA`/`REUSED` 协议、`idevstd lint` 引擎、`hooks install --git` / `--agent`、外部规则包仓库结构；不自动删除用户已有的 `idev-std-releases` 目录。
- review budget：本机工具档（SR1409），一轮合并轴评审；有 `CORE_BLOCKING` 时修订后做一轮闭合确认，仍有阻断项交用户决定。
- 停止条件：
  - 任一核心功能测试（`test_rule_lint.py`、`test_local_rules.py`、`test_path_placeholders.py`、`test_supmode_preflight.py`、`test_supmode_reliability.py`、`test_continuation_check.py`、`test_continuation_hook.py`、`test_handoff_bundle.py`）因本重构产生非预期语义破坏；
  - 存量工作区（含本仓与 WP 根的旧版带 `standards_release`/`standards_revision`/对象型 `rule_pack` 的 `standards.json`）在新版 `idevstd load` 或 `idevstd lint` 下报错；
  - Windows 主机上单一 `runtime/` 替换或 4 个 Skill 物理复制到多 Agent 目录时出现无法安全恢复的文件锁/路径冲突。

## 目标与完成定义

- S1：4 个核心 Skill（`inhere-load-standards`、`inhere-doc-workflow`、`inhere-run-supmode`、`inhere-create-handoff`）自包含，无越界 `../../../../docs/` 链接，所有脚本调用统一经 `idevstd load` 或 `idevstd script <name>` 执行。
- S2：`idevstd skills sync|install|verify|uninstall` 将 4 个最新 Skill（不含 `scripts/`）物理复制到目标 Agent 目录（默认 `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills` + 已存在的已知 Agent 目录，支持 `skills.targets` 与 `--agent`/`--target` 覆盖），以 `.idevstd-skills.json` 校验所有权，自动平滑接管旧版 `.inhere-dev-standards-loader.json` shim，不触碰用户其他 Skill。
- S3：本机只保留单一 `~/.idevstd/runtime/` 与 `~/.idevstd/packs/<name>/`；`idevstd setup`、`idevstd install`、`idevstd update`、`idevstd pack`、`idevstd init`、`idevstd check` 均按单版本语义工作；`idevstd load|resolve|lint|script` 直接派发唯一 `runtime/`（不再启动 `runtime_locator.py`）。
- S4：新工作区 `idevstd init` 生成无版本 pin 的 `standards.json`（`rule_pack` 为包名字符串）；存量带 `standards_release`/`standards_revision` 与对象型 `rule_pack` 的工作区零修改可直接 `load` 与 `lint`。
- S5：多版本与 `trusted_launcher` 废弃代码（Go `releases`/`locate`/`sync`/`upgrade`/`workspaces`/`skill-shims`/`trusted` 及对应 Python 模块、Schema、测试）清理干净，`python3 scripts/run_tests.py`、`validate_project.py`、`go vet ./...`、`go test ./...` 全部通过。
- S6（外部动作 Gate 授权后）：发布 `2.0.0`（`cmd/idevstd/VERSION` 升至 `2.0.0`），本机安装新版 `idevstd.exe`，执行 `idevstd setup`/`update` 在本机全部目标 Agent 目录落盘 4 个 Skill，并在本仓与 WP 实测 `check`、`load`、`lint` 全绿。

## 范围、排除项与授权

- 范围：中央仓库 `idev-standards-public` 内的 Skill 文件、Templates、Schemas、Python Runtime/脚本/测试、Go CLI 源码/测试、发版与项目校验脚本、架构与运维文档。
- 排除项：不修改 `idev-std/inhere-rules` 与 `idev-std/company-rules` 仓库源码；不修改业务工作区（含 WP）的 `standards.json`；不自动删除本机历史 `<releases-root>` 目录；不修改 `hooks.go` / `hooks_git.go` 与 `rule_lint.py` 的既有核心语义。
- 授权边界：批准本计划仅授权波次 A、B、C、D 在 `idev-standards-public` 内的本地代码/文档实施、本地测试验证（含只写 `tmp/` 的演练）及按功能点本地提交。波次 F（打 `2.0.0` tag、覆盖安装主机 `D:/env/bin/idevstd.exe`、写入 `$HOME/.idevstd` 及各 Agent 全局 skills 目录、push 远端）须经「人工 Gate」第 2 项另行点名授权。
- `host_or_non_offline_action=REQUIRED`

## 输入与批准证据

- 设计文档：[2026-12-22-single-version-direct-skills-design.md](../design/2026-12-22-single-version-direct-skills-design.md)（`Draft 0.1` / 已批准）。
- 用户批准原话（2026-12-22）：`批准本设计 0.1，进入规划（Q1/Q2 按建议）`。
- 确认事项：Q1 一并移除 `trusted_launcher`；Q2 定版为 `2.0.0`；设计批准仅授权进入规划，不授权实施。

## Workspace baseline

- Git root：中央仓库（远端 `origin = https://github.com/inhere/idev-standards.git` 的本地检出）。
- Branch / HEAD：`main`，`9ddfafa`（`docs(plans): record 1.6.0 implementation and release results`）；`cmd/idevstd/VERSION` 当前为 `0.8.0`；`standards-catalog.json` 当前 `plugin_version = 1.6.0`、`standards_version = 2.0.0`。
- `git status --short`：仅含本轮新建的 `?? docs/design/2026-12-22-single-version-direct-skills-design.md`（in-scope）及本计划文件；无其他 dirty / untracked 文件。
- Expected paths / symbols：
  - Skills：`plugins/inhere-dev-standards/skills/{inhere-load-standards,inhere-doc-workflow,inhere-run-supmode,inhere-create-handoff}/`；越界文档 [supmode-continuation-hooks-contract.md](../design/supmode-continuation-hooks-contract.md)。
  - Python Runtime：`plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/{standards.py,runtime_locator.py,universal_skill_shims.py,runtime_pickup.py,trusted_launcher.py}`；`plugins/inhere-dev-standards/scripts/{release_flow.py,validate_project.py,runtime_release_promotion.py,native_atomic_publish.py,verify_trusted_launcher_evidence.py}`；`scripts/run_tests.py`。
  - Schemas / Catalog：`plugins/inhere-dev-standards/{standards-catalog.json,schemas/*,templates/*}`；`skills/inhere-doc-workflow/references/version-surfaces-v2.json`。
  - Go CLI：`cmd/idevstd/main.go`、`internal/route/{root.go,config.go,dispatch.go,errors.go,pin.go,python.go,semver.go}`、`internal/cli/{commands.go,setup.go,install.go,init.go,pack.go,check.go,orchestrate.go,hooks.go,hooks_git.go,batch.go,target.go,upgrade.go,sync.go,workspaces.go,workspace_register.go,hostexec.go,atomic_*.go}`、`internal/registry/`、`internal/fetch/`、`internal/embedded/`。
- 运行命令基准（均在 `idev-standards-public` Git root 运行）：
  - Go 缓存遵循 `SR1210`：使用 `scripts/build-idevstd.ps1` 的同仓 `tmp/_cache/main/{go-build,go-mod,go-tmp}` 或设置 `GOCACHE`/`GOMODCACHE`/`GOTMPDIR` 指向仓内 `tmp/_cache/`，执行 `go test ./internal/...`。
  - Python focused 测试：`python -m unittest discover -s plugins/inhere-dev-standards/scripts/tests -t plugins/inhere-dev-standards/scripts/tests -p <file> [-k <pat>]`（下文简写 `UT <file> [-k pat]`）；全量测试：`python scripts/run_tests.py`；项目校验：`python plugins/inhere-dev-standards/scripts/validate_project.py`。

## 设计决定

以下实现细则锁定跨模块契约，消除实施歧义：

- **I1 路径解析与环境变量（Go 与 Python 同构）**：
  - `Home`：`IDEV_STD_HOME` > `~/.idevstd`。
  - `RuntimeRoot`：`--runtime-root` > `IDEV_STD_RUNTIME_ROOT` > `config.json["runtime_root"]` > `$IDEV_STD_HOME/runtime`。
  - `PacksRoot`：`IDEV_STD_PACKS_ROOT` > `$IDEV_STD_HOME/packs`（规则包目录为 `<PacksRoot>/<name>`）。
  - 旧 `config.json` 中若残留 `releases_root` / `default_release`：Go `LoadConfig` 兼容忽略并记录 `LegacyKeys []string`（不报 `IDEV_STD_CONFIG_INVALID`），`idevstd check` 对其报 `WARN` 并提示 `idevstd config unset <key>`；`config set` 不允许新写这两个键。
  - `config.json` 新增 `skills.targets`（JSON 字符串数组，命令行通过 `idevstd config set skills.targets=agents,claude,codex` 以逗号分隔设置，或 `unset` 恢复默认自动探测）。
- **I2 Go Skills 安装器接口（`internal/cli/skills.go`）**：
  - 入口命令：`idevstd skills <install|sync|verify|uninstall> [--agent <a,b>] [--target <abs-dir>] [--runtime-root <dir>] [--force]`（`install` 与 `sync` 语义相同，均保证目标目录与当前 `runtime/` 的 4 个 Skill 一致；`verify` 只读校验返回 0 或 3）。
  - 已知 Agent 映射：`agents`（别名 `universal`）→ `.agents/skills`，`claude` → `.claude/skills`，`codex` → `.codex/skills`（以上 3 个为必选默认）；`cursor` → `.cursor/skills`，`kimi` → `.kimi-code/skills`，`suga` → `.suga/skills`，`pi` → `.pi/skills`，`gemini` → `.gemini/skills`（仅 `$HOME/<agent-dir>` 已存在时默认纳入）。
  - 源 Skill 清单从 `<RuntimeRoot>/plugins/inhere-dev-standards/standards-catalog.json` 的 `skills` 字段动态读取（按 key 排序）；复制时跳过首段目录名为 `scripts` 或任意段为 `__pycache__`、后缀 `.pyc` 的文件。
  - 清单文件：`<target>/.idevstd-skills.json`，字段为 `schema_version`（2）、`installer`（`"idevstd/skills@2.0.0"`）、`runtime_version`、`runtime_revision`、`target`、`skills`（map：`skillName -> []{path, sha256}`，按 path 排序）。
  - 旧 shim 接管条件：目标目录不存在 `.idevstd-skills.json` 但存在 `.inhere-dev-standards-loader.json`，校验旧清单内 `owned_files` 均位于 `inhere-load-standards/` 且未含 symlink/reparse 后，先移除旧 shim 文件与旧清单，再执行全量写入；若目标目录已存在未受管的同名 `inhere-*` 且未传 `--force`，返回 `IDEV_STD_SKILL_INSTALL_CONFLICT`（exit 3）。
- **I3 单目录安全替换（`internal/cli/install.go`）**：
  - 抽出共享函数 `replaceDir(parentDir, name, stagedDir string) error`（供 `runtime` 与 `packs/<name>` 共用）：
    1. 校验 `stagedDir` 与目标路径均无 symlink/reparse；
    2. 目标不存在时直接 `os.Rename(stagedDir, target)`；
    3. 目标存在时先 `os.Rename(target, backup)`（`backup = .<name>-old-<tok>`），再 `os.Rename(stagedDir, target)`；若第二步失败则尝试 `os.Rename(backup, target)` 还原并返回错误；成功后 `removeTree(backup)`（失败仅写 stderr 警告不覆盖成功结果）。
  - `idevstd install [--from <repo-dir>] [--runtime-root <dir>]`：默认解压内嵌 `runtime.bundle`；`--from <dir>` 克隆指定本地仓库 HEAD（detached）到 staging，经 `standards.py doctor --consumer --standards-root <staged>/plugins/inhere-dev-standards` 验收通过后再调用 `replaceDir`。
- **I4 `standards.py` 兼容与瘦身**：
  - `validate_workspace_manifest`：接受 `rule_pack` 为非空合法包名字符串，或旧对象 `{"name": "<name>", "release"?: ..., "revision"?: ...}`；新增统一辅助函数 `_manifest_pack_name(manifest) -> str | None`；忽略 `standards_release`、`standards_revision`。
  - `_load_rule_pack`：不再比对 `pin["revision"]` 或 `pin["release"]`；仅校验 `<PacksRoot>/<name>` 是干净、自包含的 Git 仓库（`--consumer-mode` 时要求 clean）并通过 `_read_rule_pack_dir` 结构与 `core_min` 检查。
  - `init_workspace`：写入的 `standards.json` 不含 `standards_release`/`standards_revision`，若指定 `--rule-pack <name>`（兼容接受旧 `<name>@<ver>` 写法并只取 `<name>`）则写 `"rule_pack": "<name>"`。
  - `pack_use`（新增轻量子命令或在 `init`/Go 侧直接校验更新）：Go 侧 `idevstd pack use <name>:<profile>...` 调用 `standards.py init`/新 `pack-use` 校验 profile 存在后只改写 `standards.json` 的 `rule_pack` 与 `profiles`（保留核心 profile 与其余字段）。
  - 删除 `pin_workspace`、`pack_diff`、`skill-shims`、`_check_manifest_pins`、`_collection_dispatch_applicable`、`_dispatch_collection_target`。
- **I5 Go 直接派发（`internal/cli/commands.go` & `internal/route/dispatch.go`）**：
  - 去掉 `route.Locate` 与 `runtime_locator.py` 子进程调用；`plan()` 解析 `RuntimeRoot` → `PluginRoot = filepath.Join(RuntimeRoot, "plugins/inhere-dev-standards")` → 检查 `standards.py` 存在（缺则报 `IDEV_STD_RUNTIME_MISSING`，next 为 `idevstd setup`）→ 直接 `execTarget` 调 Python 执行 `standards.py` / `rule_lint.py` / `ScriptPaths[name]`，并向子进程注入 `IDEV_STD_HOME`、`IDEV_STD_RUNTIME_ROOT`、`IDEV_STD_PACKS_ROOT`（当与当前 env 不同时）。
  - `ScriptPaths` 补齐 `validate_preflight`、`validate_handoff`，移除 `runtime_release_promotion`。
- **I6 `idevstd update` 编排（`internal/cli/update.go`）**：
  - 支持 `--core-only`、`--packs-only`、`--skills-only`（互斥，默认三者全做）。
  - Core 更新源选择：配置了 `core.source` 时从 mirror 拉最新 SemVer tag，与内嵌 bundle 版本比较取更高者（同版本优先内嵌）；未配置 `core.source` 时直接用内嵌 bundle；若目标 revision 与当前 `<RuntimeRoot>` HEAD 相同则报 `UNCHANGED` 跳过替换。
  - Packs 更新：遍历 `config.json` 中所有 `packs.<name>.source`，逐个拉取最新 SemVer tag 并按需调用 `replaceDir` 更新 `<PacksRoot>/<name>`（先用当前 runtime 的 `standards.py validate --rule-pack <staged>` 校验）。
  - Skills 同步：最后自动调用 `skillsSync` 同步全部目标 Agent 目录。

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | 单版本 runtime 与 packs 路由定位 | `internal/route/root.go`、`config.go`、`dispatch.go` | 是 | 原位精简 `route` 包去掉 pin 与 Locator | OWNER_EXTENSION | 现有 `route` 强耦合 `<root>/<SemVer>` 与 `runtime_locator.py` | 删掉旧路由文件，无双路径并存 |
| CAP-02 | 多 Agent 全量 Skills 物理安装、清单校验与旧 shim 迁移 | `universal_skill_shims.py`、`internal/cli/setup.go`、`check.go` | 否 | 既有 Python shim 只装 2 文件且依赖 `runtime_locator.py` | MINIMAL_NEW_MODULE | 需在无 Python 依赖下管理 4 个完整目录、多 Agent 目标探测与 `.idevstd-skills.json` 清单 | 见 `NM-01`；删除旧 `universal_skill_shims.py` 避免双实现 |
| CAP-03 | 一站式本机更新（core + packs + skills） | `internal/cli/install.go`、`pack.go`、`setup.go`、`upgrade.go` | 否 | `upgrade.go` 面向工作区改 pin，无法复用为本机单版本更新 | MINIMAL_NEW_MODULE | 缺少统一编排 core 更新、全部已注册 pack 更新与 skills 同步的单入口 | 见 `NM-02`；删除 `upgrade.go`/`sync.go`/`batch.go` |
| CAP-04 | 工作区 manifest 解析、规则加载、lint 与校验 | `standards.py`、`rule_lint.py`、`validate_project.py` | 是 | 原位简化 `standards.py` 与 `validate_project.py` | OWNER_EXTENSION | 需忽略旧 pin 字段、改单版本 pack 路径并清理多版本/trusted 检查 | 复用既有 Loader 与语义交付主干，无重复引擎 |
| CAP-05 | 4 个 Skill 自包含与脚本入口统一 | `skills/*/SKILL.md`、`internal/route/dispatch.go` | 是 | 在 `ScriptPaths` 补齐 2 个脚本并更新 Markdown 链接 | DIRECT_REUSE | 已有 `idevstd script <name>` 机制，仅缺 2 个白名单项与 1 个越界文档内迁 | 无新增模块，消除越界路径与双跳转 |

### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NM-01 | CAP-02 | `internal/cli/skills.go` | `universal_skill_shims.py`、`internal/cli/setup.go`、`internal/cli/check.go` | `universal_skill_shims.py` 硬编码 2 个文件（shim + locator）且依赖 Python 与多版本选路 | 塞进 `setup.go` 或 `check.go` 会让安装、校验、卸载、旧 shim 迁移混杂在初始化/诊断逻辑中 | 需要独立的 Go 原生 Skills 同步、所有权清单与冲突保护实现，供 `skills`/`setup`/`update`/`check` 共同调用 | 归属 `idev-standards-public` 的 `internal/cli` 包，随 `idevstd` 二进制发版 | 若未来不再内置 skills 同步，删除 `skills.go` 及 `commands.go` 一处分派即可 |
| NM-02 | CAP-03 | `internal/cli/update.go` | `internal/cli/install.go`、`internal/cli/pack.go`、`internal/cli/upgrade.go` | `upgrade.go` 编排工作区 pin 迁移，与本机单版本更新职责不同 | 把 core+packs+skills 全部逻辑堆进 `install.go` 会使单职责安装与多步骤更新耦合 | 需独立编排 `idevstd update` 的 `--core-only`/`--packs-only`/`--skills-only` 汇总与 JSON 报告 | 归属 `idev-standards-public` 的 `internal/cli` 包，随 `idevstd` 二进制发版 | 可直接删除 `update.go` 退回分别执行 `install` + `pack update` + `skills sync` |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| 独立的 Python `skill_installer.py` | CAP-02 | Go 已是固定入口且可直接操作文件系统与 hash，再写 Python 安装器会引入双实现与 Python 环境前置依赖 |
| 保留 `runtime_locator.py` 兼容薄层 | CAP-01 | 单版本架构无多版本选路需求，Go 直接派发唯一 `runtime/`，保留 locator 只会多一次进程启动与维护面 |
| 新建 `idevstd migrate` 一次性迁移子命令 | CAP-02 | 旧 shim 由 `skills sync` 自动接管、旧 `standards.json` 零改动兼容、旧 `config.json` 键由 `check` 提醒即可，无需再造一次性子命令（SR1403） |

## 前置检查与 fail-closed 条件

- 实施前确认 `git status --short`（中央仓库根）只含本设计与本计划文档；先在干净基线上跑一次 `go test ./internal/...` 与 `python scripts/run_tests.py` 记录基线通过数。
- 实施期间本仓仍 pin `1.6.0`，工作树脚本测试一律直接调用 `python <脚本路径>` 或 `go test`，不通过已安装的旧版 `idevstd` 跑新逻辑。
- 涉及 `git` 操作的测试全部在临时目录（`t.TempDir()` 或 `tmp/`）创建独立仓库，禁止操作真实 `$HOME`、真实历史 `<releases-root>` 或业务工作区。
- 任何波次开始前遵守 `SR1210`（Go 缓存固定到仓内 `tmp/_cache/main/`）与单仓库精确 pathspec 提交（禁止 `git add -A` / `--no-verify` / amend / reset）。

## 波次与依赖

| 波次 | 任务 | 依赖 | 说明 |
|---|---|---|---|
| A | A1 Skill 自包含与模板去 shim 化 | — | 解除 3 处路径耦合，为全量复制铺路 |
| B | B1 Schema/Catalog 精简 → B2 `standards.py` 单版本改造 → B3 清理废弃 Python 模块与校验/发版脚本 | A1 | 完成 Python 侧单版本化与全量测试通过 |
| C | C1 `internal/route` 重构 → C2 Go 直接派发与单版本安装/包管理 → C3 Go 全量 Skills 安装器 → C4 `update`/`setup`/`check` 与二进制集成测试 | B3（C1 依赖 `ScriptPaths` 与新 `standards.py` 契约） | 完成 Go CLI 完整重构与测试通过 |
| D | D1 文档同步 → D2 全量本地验证与存量兼容性演练 | C4 | 全绿并通过 `validate_project` 与私有词扫描 |
| F | F1 `2.0.0` 发版准备/tag/构建 → F2 本机安装与全 Agent Skills 落盘实测 → F3（可选）远端 push 与旧环境清理 | D2 + 人工 Gate 第 2 项 | 外部动作，须单独点名授权 |

## 任务

### A1 Skill 自包含改造与模板去 shim 化

- 文件:
  - 移动：[docs/design/supmode-continuation-hooks-contract.md](../design/supmode-continuation-hooks-contract.md) → [continuation-hooks-contract.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/references/continuation-hooks-contract.md)（原位置留 3 行指针说明避免旧设计文档链接断裂）
  - 修改：[inhere-run-supmode/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/SKILL.md)、[supervision.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/references/supervision.md)、[inhere-create-handoff/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-create-handoff/SKILL.md)、[inhere-doc-workflow/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/SKILL.md)、[inhere-load-standards/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-load-standards/SKILL.md)
  - 修改：[AGENTS.bootstrap.md](../../plugins/inhere-dev-standards/templates/AGENTS.bootstrap.md)、[CLAUDE.bootstrap.md](../../plugins/inhere-dev-standards/templates/CLAUDE.bootstrap.md)
  - 删除：[UNIVERSAL.skill-shim.md](../../plugins/inhere-dev-standards/templates/UNIVERSAL.skill-shim.md)、[skill-shims.md](../../plugins/inhere-dev-standards/skills/inhere-load-standards/references/skill-shims.md)、[runtime-pickup.md](../../plugins/inhere-dev-standards/skills/inhere-load-standards/references/runtime-pickup.md)、[trusted-launcher-contract.md](../../plugins/inhere-dev-standards/skills/inhere-load-standards/references/trusted-launcher-contract.md)
  - 更新：[runtime-consumer.md](../../plugins/inhere-dev-standards/skills/inhere-load-standards/references/runtime-consumer.md)、`session-reuse.md`、`workspace-init.md`、`resolver-contract.md`、[platform-agent-capabilities.md](../../plugins/inhere-dev-standards/references/platform-agent-capabilities.md)
- 动作:
  - 将续跑 hook 契约迁入 `inhere-run-supmode/references/continuation-hooks-contract.md`，修正 `inhere-run-supmode/SKILL.md` 与 `references/supervision.md` 的相对链接，消除所有 `../../../../docs/` 越界引用；
  - 将 `inhere-create-handoff/SKILL.md`、`inhere-run-supmode/SKILL.md`、`inhere-doc-workflow/SKILL.md` 的脚本命令统一为 `idevstd script validate_handoff`、`idevstd script validate_preflight`、`idevstd script validate_document`、`idevstd script git_candidate_revision`；
  - 重写 `inhere-load-standards/SKILL.md` 与两个 bootstrap 模板，去除 discovery shim、Locator 二跳、多版本 `releases-root`、`trusted_launcher` 描述，直接指向单一 `runtime/` 与 `idevstd load`。
- 验证: 在 Git root 运行 `rg -n "\.\./\.\./\.\./|UNIVERSAL\.skill-shim|runtime_locator|trusted_launcher" plugins/inhere-dev-standards/skills/ plugins/inhere-dev-standards/templates/`（预期 0 命中）；运行 `UT test_handoff_bundle.py`、`UT test_supmode_preflight.py`、`UT test_doc_links.py`。
- 完成标准: 4 个 Skill 目录内零越界相对链接、零 shim/locator/trusted 残留引用，上述 focused 测试通过。
- 依赖: —

### B1 Schema 与 Catalog 精简

- 文件:
  - 修改：`plugins/inhere-dev-standards/schemas/workspace-manifest.schema.json`、`plugins/inhere-dev-standards/schemas/catalog.schema.json`、`plugins/inhere-dev-standards/standards-catalog.json`、`plugins/inhere-dev-standards/templates/standards.json`
  - 删除：`plugins/inhere-dev-standards/schemas/runtime-selection.schema.json`、`runtime-pickup-output.schema.json`、`universal-skill-install.schema.json`、`trusted-launcher-bundle.schema.json`、`trusted-launcher-compatibility.schema.json`、`trusted-launcher-evidence-index.schema.json`、`trusted-launcher-manifest.schema.json`、`trusted-launcher-report.schema.json`、`plugins/inhere-dev-standards/references/trusted-launcher-compatibility.json`
  - 更新：`plugins/inhere-dev-standards/scripts/tests/test_schema_contracts.py`
- 动作:
  - 按设计第 4/7 节与 I4 更新 `workspace-manifest.schema.json`：`rule_pack` 改为 `oneOf`（字符串包名或旧对象 `{name, release?, revision?}`），`standards_release`/`standards_revision` 保持可选；
  - 更新 `standards-catalog.json` 与 `catalog.schema.json`：移除 `capabilities` 与 `agent_entrypoints`（trusted launcher 配置），保持 `skills` 4 项与 `modules`/`profiles`/`workflow_routes`/`rule_policies` 完整；
  - 更新 `test_schema_contracts.py` 移除已删 schema 用例，新增新旧两种 `rule_pack` 格式与无 pin manifest 的 schema 校验用例。
- 验证: 在 Git root 运行 `UT test_schema_contracts.py`。
- 完成标准: `test_schema_contracts.py` 全绿，新旧 `standards.json` 形态均能通过 schema 校验。
- 依赖: A1

### B2 `standards.py` 单版本改造与向下兼容

- 文件:
  - 修改：`plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/standards.py`
  - 更新：`plugins/inhere-dev-standards/scripts/tests/test_resolver_core.py`、`test_rule_packs.py`、`test_rule_pack_characterization.py`、`test_local_rules.py`、`integration/test_resolver_profiles.py`、`integration/test_fail_closed.py`、`integration/test_root_managed_block_compatibility.py`
- 动作:
  - 按 I1、I4 改造 `standards.py`：
    - 移除对 `runtime_locator` 与 `universal_skill_shims` 的导入及 `skill-shims`、`pin`、`pack-diff` 子命令；
    - 移除 `_check_manifest_pins`、`_collection_dispatch_applicable`、`_dispatch_collection_target`、`pin_workspace`、`pack_diff`；
    - 实现 `_manifest_pack_name(manifest)` 与单版本 `_rule_pack_dir(name)`（`IDEV_STD_PACKS_ROOT` > `$IDEV_STD_HOME/packs` > `~/.idevstd/packs`），`_load_rule_pack` 忽略旧对象里的 `release`/`revision`；
    - 简化 `init_workspace`（不再写 `standards_release`/`standards_revision`，`rule_pack` 写包名字符串，支持 `--rule-pack <name>` 且兼容 `<name>@<ver>`）；新增轻量 `pack-use` 子命令只更新 `rule_pack` 与 pack profiles；
    - 简化 `_require_runtime_release` / `doctor --consumer`：不再校验多版本目录命名与 `runtime-release` 特殊角色约束，保留 clean Git checkout 与 `validate_catalog` 检查；
    - 同步更新 `test_local_rules.py` 移除对 `trusted_launcher` 的单一断言，保持其余本地规则与 `collect_lint_sources` 断言不变。
- 验证: 在 Git root 运行 `UT test_resolver_core.py`、`UT test_rule_packs.py`、`UT test_rule_pack_characterization.py`、`UT test_local_rules.py`、`UT test_rule_lint.py`。用例必须覆盖：无 pin 新格式 `standards.json`、旧版带 `standards_release`/`standards_revision`/对象型 `rule_pack` 的 `standards.json` 零修改 `load` 与 `lint`、`init` 不再写版本号、`pack-use` 替换 pack profiles。
- 完成标准: 上述 5 个测试文件全绿，`rule_lint.py` 全部既有测试不改断言通过。
- 依赖: B1

### B3 清理废弃 Python 模块、测试与校验/发版脚本瘦身

- 文件:
  - 删除脚本：`plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/{runtime_locator.py,universal_skill_shims.py,runtime_pickup.py,trusted_launcher.py}`、`plugins/inhere-dev-standards/scripts/{runtime_release_promotion.py,native_atomic_publish.py,verify_trusted_launcher_evidence.py}`
  - 删除测试与夹具：`plugins/inhere-dev-standards/scripts/tests/{test_pin.py,test_runtime_locator.py,test_runtime_pickup.py,test_runtime_release_promotion.py,test_universal_skill_shims.py,test_trusted_launcher.py,test_verify_trusted_launcher_evidence.py}`、`integration/{test_dual_release_fixture.py,test_migration_target.py,test_trusted_launcher_contracts.py}`、`fixtures/releases-root-cases.json`、`fixtures/runtime-locator-image/Dockerfile`、`fixtures/planning-reliability/runtime-pickup-cases.json`
  - 修改：`plugins/inhere-dev-standards/scripts/validate_project.py`、`plugins/inhere-dev-standards/scripts/release_flow.py`、`plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/version-surfaces-v2.json`、`plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml`、`scripts/run_tests.py`
  - 更新测试：`plugins/inhere-dev-standards/scripts/tests/{test_release_flow.py,test_context_budget.py,test_tag_version_consistency.py,test_workflow_usability.py,test_rule_contracts.py,test_english_surfaces.py}`、`integration/{_support.py,test_project_contracts.py}`
- 动作:
  - 删除上述废弃脚本、测试与夹具；
  - 改造 `validate_project.py`：移除 `validate_trusted_launcher_contracts`、`_load_shim_renderer` 及 shim budget 检查，更新 context budget 为校验直装的 `inhere-load-standards/SKILL.md`，新增检查确保 4 个 Skill 目录内无越界 `../../../../` 相对链接；
  - 瘦身 `release_flow.py`：移除 `publish`、`adopt`、`refresh-cache`、`promote-stable`，保留 `status`、`prepare`、`tag`，更新 `test_release_flow.py`；
  - 同步清理 `version-surfaces-v2.json` 中已删文件的条目，清理 `scripts/run_tests.py` 的 `SHARED_CACHE_FILES` 中已删测试项；
  - 更新 `templates/docker-compose.readonly.mount.yml` 为单一只读挂载 `/opt/idev-std/runtime`（和可选 `/opt/idev-std/packs`）并设 `IDEV_STD_RUNTIME_ROOT`。
- 验证: 在 Git root 运行 `python plugins/inhere-dev-standards/scripts/validate_project.py`；运行 `UT test_release_flow.py`、`UT test_context_budget.py`、`UT test_project_contracts.py`、`UT test_tag_version_consistency.py`。
- 完成标准: `validate_project.py` 退出码 0，上述测试全绿，Python 测试套件中无对已删模块的残留 import。
- 依赖: B2

### C1 `internal/route` 单版本路由与配置重构

- 文件:
  - 修改：`internal/route/root.go`、`internal/route/config.go`、`internal/route/dispatch.go`、`internal/route/errors.go`、`internal/route/route_test.go`
  - 删除：`internal/route/pin.go`
- 动作:
  - 按 I1、I5 重写 `root.go`：提供 `RuntimeRoot(flag, getenv, config, globalDir)` 与 `PacksRoot(getenv, globalDir)`、`PluginRoot(runtimeRoot)`；
  - 更新 `config.go`：移除 `default_release` / `stable` 常量与 `DefaultRelease()`；新增 `skills.targets`（JSON 数组读写与校验）；兼容读取旧 `releases_root`/`default_release`（记录到 `LegacyKeys` 不报错，禁止新写）；
  - 更新 `dispatch.go`：移除 `LocatorPath`/`Locate`/`Selection`，保留 `ResolverPath`、`PluginScriptPath`，在 `ScriptPaths` 补齐 `validate_preflight` 与 `validate_handoff`、移除 `runtime_release_promotion`；
  - 清理 `errors.go` 中多版本专用错误码，新增 `IDEV_STD_RUNTIME_MISSING`、`IDEV_STD_SKILL_INSTALL_CONFLICT`、`IDEV_STD_SKILL_VERIFY_FAILED`。
- 验证: 在 Git root（按 SR1210 设仓内 Go 缓存）运行 `go test -v ./internal/route/...`。
- 完成标准: `internal/route` 单元测试全绿，覆盖路径优先级、`skills.targets` 序列化、旧 config 键兼容忽略及新 `ScriptPaths`。
- 依赖: B3

### C2 Go 直接派发、单版本安装与精简 `init`/`pack`

- 文件:
  - 修改：`internal/cli/commands.go`、`internal/cli/commands_test.go`、`internal/cli/install.go`、`internal/cli/install_test.go`、`internal/cli/init.go`、`internal/cli/init_test.go`、`internal/cli/pack.go`、`internal/cli/pack_test.go`、`internal/cli/orchestrate.go`、`cmd/idevstd/main_test.go`
  - 删除：`internal/registry/registry.go`、`internal/registry/registry_test.go`、`internal/cli/{batch.go,batch_test.go,target.go,upgrade.go,upgrade_test.go,sync.go,sync_test.go,workspaces.go,workspaces_test.go,workspace_register.go,workspace_register_test.go,hostexec.go,hostexec_test.go,atomic_linux.go,atomic_linux_amd64.go,atomic_linux_arm64.go,atomic_other.go,atomic_windows.go}`
- 动作:
  - 重写 `commands.go`：移除 `releases`/`locate`/`sync`/`upgrade`/`workspaces`/`trusted`/`--release`，新增 `skills`/`update` 分派；`plan()` 直接定位单一 `RuntimeRoot` 并 exec `standards.py` / `rule_lint.py` / `script`，不启动 Locator；`which` 打印单一 `runtime_root`、`packs_root`、`plugin_root`、`python`；
  - 重写 `install.go`：按 I3 实现 `replaceDir` 与 `idevstd install [--from <dir>] [--runtime-root <dir>]`，解压内嵌 bundle（或克隆 `--from`）→ 跑 `doctor --consumer` → 原子替换 `<RuntimeRoot>`；
  - 简化 `init.go`：去掉 `selectTarget`/`capabilities`/`--migration-target`/`--pin-current-revision`，直接调唯一 runtime 的 `standards.py init`；
  - 简化 `pack.go`：`pack install <name>`、`pack update [name]`、`pack list`、`pack use <name>:<profile>...` 全部按单版本 `<PacksRoot>/<name>` 运作（经 `replaceDir` 更新，`pack list` 列出已注册源与已安装 revision/version）。
- 验证: 在 Git root 运行 `go test ./cmd/... ./internal/cli -run 'Test(Main|Commands|Lint|Install|Init|Pack|Hooks)'`。
- 完成标准: 上述测试全绿，无已删包/文件引用，单文件行数均 ≤1000 行（GR104）。
- 依赖: C1

### C3 Go 原生全量 Skills 安装器（`internal/cli/skills.go`）

- 文件:
  - 新增：`internal/cli/skills.go`、`internal/cli/skills_test.go`
- 动作:
  - 按 I2 实现 `idevstd skills install|sync|verify|uninstall [--agent <a,b>] [--target <abs-dir>] [--runtime-root <dir>] [--force]`；
  - 实现目标解析（3 个必选默认 + `$HOME` 存在性探测 + `skills.targets` 配置 + `--agent`/`--target` 显式覆盖）；
  - 实现从 `standards-catalog.json` 读取 4 个 Skill、过滤 `scripts/` 与 `__pycache__`、物理复制、清理过期文件、写 `.idevstd-skills.json`；
  - 实现安全检查（拒绝根目录/`$HOME`/symlink/reparse、未受管冲突报 `IDEV_STD_SKILL_INSTALL_CONFLICT`）与旧 `.inhere-dev-standards-loader.json` shim 自动接管迁移。
- 验证: 在 Git root 运行 `go test -v ./internal/cli -run 'TestSkills'`。用例覆盖：4 个 Skill 全量复制到多 Agent 目录、排除 `scripts/`、只探测已存在的扩展 Agent 目录不乱建隐藏目录、修改已装文件后 `verify` 失败且 `sync` 修复、未受管同名目录冲突拒写与 `--force` 接管、旧 `.inhere-dev-standards-loader.json` 自动迁移、`uninstall` 只删受管 4 个 Skill 保留用户自定义 Skill、reparse/symlink 拒绝。
- 完成标准: `TestSkills*` 全绿，`skills.go` ≤1000 行。
- 依赖: C2

### C4 一站式 `update`、重构 `setup`/`check` 与二进制集成测试

- 文件:
  - 新增：`internal/cli/update.go`、`internal/cli/update_test.go`
  - 修改：`internal/cli/setup.go`、`internal/cli/check.go`、`internal/cli/check_test.go`、`plugins/inhere-dev-standards/scripts/tests/integration/test_idev_std_binary.py`
- 动作:
  - 按 I6 实现 `internal/cli/update.go`（`idevstd update [--core-only | --packs-only | --skills-only]`），统一编排 core 更新、packs 更新与 skills 同步；
  - 重构 `setup.go`：`idevstd setup [--pack <url>] [--agent <list>] [--no-skills]` 创建 `~/.idevstd`、安装内嵌 core 到 `runtime/`、可选注册并安装 pack、调用 `skillsSync` 安装 4 个 Skill、运行 `check`；
  - 重构 `check.go`：检查 `idevstd`、`git`、`python`、`global_dir`、`runtime`、`packs`、每个目标 Agent 目录的 `skills` 校验、当前工作区 manifest 与 pack 可用性；若检测到旧 `config.json` 遗留键或 `IDEV_STD_RELEASES_ROOT` 环境变量则报 `WARN`；移除 `stable` 与 `codex_cache` 检查；
  - 更新 `integration/test_idev_std_binary.py` 端到端覆盖新命令链（`setup` → `skills verify` → `init` → `load` → `lint` → `update` → `check`）及存量带 pin `standards.json` 兼容。
- 验证: 在 Git root 运行 `go test -v ./internal/cli -run 'Test(Update|Setup|Check)'` 与 `UT integration/test_idev_std_binary.py`。
- 完成标准: 上述单测与二进制集成测试全绿。
- 依赖: C3

### D1 架构、README 与 Runbook 文档同步

- 文件: [docs/architecture.md](../architecture.md)、[README.md](../../README.md)、[docs/runbook/install.md](../runbook/install.md)、[docs/runbook/release.md](../runbook/release.md)、[AGENTS.md](../../AGENTS.md)、[CLAUDE.md](../../CLAUDE.md)
- 动作:
  - 更新上述文档以反映单版本 `runtime/`、`packs/<name>/`、Go 原生全量直装 Skills、`idevstd setup`/`update`/`skills` 新命令集、无 pin `standards.json`（及存量兼容说明）、精简发版流与 Docker 单目录挂载；
  - 核对仓库内文档引用均为相对链接（`DOC_REF_NOT_LINKED`），并确保 `README.md` 版本面与 `version-surfaces-v2.json` 保持同步。
- 验证: 在 Git root 运行 `python plugins/inhere-dev-standards/scripts/validate_project.py` 与 `UT test_doc_links.py`、`UT test_english_surfaces.py`。
- 完成标准: `validate_project.py` 与两个测试通过，文档无过期多版本命令（`upgrade`/`sync`/`workspaces`/`skill-shims`/`locate`）作为现行推荐入口。
- 依赖: C4

### D2 全量本地验证与存量兼容性演练

- 文件: 仅写入 `tmp/single-ver-2-0/`（不提交）
- 动作:
  - 在干净工作树上运行 `go vet ./...`、`go test ./cmd/... ./internal/...`、`python scripts/run_tests.py`、`python plugins/inhere-dev-standards/scripts/validate_project.py`；
  - 若 `IDEV_STD_PRIVATE_TERMS` 已配置，运行 `python scripts/scan_private_terms.py`；
  - 编译临时 `tmp/single-ver-2-0/idevstd.exe`（不覆盖主机 `D:/env/bin/idevstd.exe`），用隔离 `IDEV_STD_HOME=tmp/single-ver-2-0/home` 与伪造 `HOME=tmp/single-ver-2-0/userhome`（内含预置的旧版 `.inhere-dev-standards-loader.json` shim 与一个用户自定义 Skill）执行：`install --from .` → `skills sync` → `skills verify` → 对本仓与 WP 存量 `standards.json` 执行 `load` 与 `lint` → `check` → `skills uninstall`，记录完整实测输出到 `tmp/single-ver-2-0/verify.log`。
  - 真实 `$HOME` 与 `D:/env/bin/idevstd.exe` 尚未变更，在 D2 阶段记为 `UNVERIFIED_REAL_ENV`（待 F2 实测闭环）。
- 验证: 上述全部命令退出码 0，演练日志证实旧 shim 自动迁移、4 个 Skill 完整落盘且无 `scripts/`、用户自定义 Skill 完好保留、本仓与 WP 存量 `standards.json` 零修改通过 `load` 与 `lint`。
- 完成标准: 全量测试 0 失败，`tmp/single-ver-2-0/verify.log` 覆盖 S1–S5 全部验收项。
- 依赖: D1

### F1 `2.0.0` 发版准备、打 Tag 与三平台构建（需 Gate 2 授权）

- 文件: `cmd/idevstd/VERSION`（`0.8.0` → `2.0.0`）、`version-surfaces-v2.json` 登记的版本面文件、构建产物 `tmp/idev-std/dist/`
- 动作: 在临时克隆演练 `release_flow prepare --version 2.0.0` 无遗漏后，执行 `release_flow prepare --version 2.0.0 --apply --commit`、`release_flow tag --apply`，更新 `cmd/idevstd/VERSION` 为 `2.0.0` 并提交，运行 `scripts/build-idevstd.ps1 -BundleTag v2.0.0` 构建带内嵌 `2.0.0` runtime 的二进制。
- 验证: `python scripts/scan_private_terms.py` 无命中；`tmp/idev-std/dist/windows-amd64/idevstd.exe version` 显示 `idevstd 2.0.0 (...) embedded=2.0.0@...`；全量测试全绿。
- 完成标准: `v2.0.0` tag 就绪，三平台构建成功。
- 依赖: D2 与人工 Gate 第 2 项

### F2 本机安装 `idevstd 2.0.0` 与全 Agent Skills 落盘实测（需 Gate 2 授权）

- 文件: 主机 `D:/env/bin/idevstd.exe`、`$HOME/.idevstd/`、各目标 Agent `skills/` 目录（`~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills` 及探测到的已存在 Agent 目录）
- 动作: 备份旧 `D:/env/bin/idevstd.exe` 为 `D:/env/bin/idevstd-1.6.0.exe.bak` 后覆盖安装新版；执行 `idevstd setup`（及注册现有 `inhere` 规则包源后 `idevstd update`），自动迁移旧 shim 并全量安装 4 个 Skill；执行 `idevstd check`、在本仓与 WP 分别执行 `idevstd load --delivery semantic --agent universal --consumer-mode --task explain` 与 `idevstd lint --all`。
- 验证: `idevstd check` 全项 OK（旧 `IDEV_STD_RELEASES_ROOT` 仅报预期 WARN）；检查 `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills` 等目标目录均含全部 4 个 `inhere-*` Skill 与 `.idevstd-skills.json`；本仓与 WP 的 `load`、`lint` 正常通过。
- 完成标准: S6 全部实测闭环，主机全部目标 Agent 均可直接发现 4 个最新版 Skill。
- 依赖: F1

### F3 远端推送与可选旧环境清理（需 Gate 2 单独点名）

- 文件: 远端 `origin/main` 与 `v2.0.0` tag（仅点名时执行）
- 动作: 推送 `main` 与 `v2.0.0` tag；如用户另行点名，再执行移除旧 Codex plugin 缓存（`codex plugin remove`）或清理本机 `IDEV_STD_RELEASES_ROOT` 环境变量（不删除历史目录文件除非用户明确指定）。
- 验证: `git ls-remote origin refs/heads/main refs/tags/v2.0.0` 与本地一致。
- 完成标准: 远端引用同步完成。
- 依赖: F2

## 回滚与恢复

- **波次 A–D（本地实施期）**：未改动主机 `D:/env/bin/idevstd.exe`、`$HOME/.idevstd` 和任何 Agent skills 目录；按波次原子提交，任意问题直接 `git revert` 对应提交或切回基线 `9ddfafa` 即可。
- **波次 F（本机安装后）**：
  - 保留备份 `D:/env/bin/idevstd-1.6.0.exe.bak` 与历史 `<releases-root>` 目录不删除；
  - 若需回退，执行 `idevstd skills uninstall` 清理 4 个受管 Skill，恢复旧 `idevstd.exe`，重新运行旧版 `idevstd setup` 恢复旧 shim 即可完整退回 `1.6.0`。
- 任何回滚操作均需单独取得用户确认。

## 人工 Gate

1. **计划批准 Gate（当前等待）**：批准本计划仅授权波次 A、B、C、D 在 `idev-standards-public` 仓库内的本地实施、本地验证（含 `tmp/` 隔离演练）与按功能点本地提交。本计划与已批准设计 0.1 无语义偏离（Q1 移除 `trusted_launcher`、Q2 定版 `2.0.0` 均已按建议纳入）。
2. **外部动作 Gate（D2 完成、F1 之前单独申请）**：用户在当前会话点名 `2.0.0` 并逐项授权以下动作（缺项不执行）：
   - F1：`release_flow prepare --version 2.0.0 --apply --commit`、`tag --apply` 及构建 `idevstd 2.0.0`；
   - F2：备份并替换主机 `D:/env/bin/idevstd.exe`，写入 `$HOME/.idevstd/`，并向本机目标 Agent 目录（届时列出探测到的精确目录清单）迁移旧 shim、写入全部 4 个 Skill；
   - F3（可选项，单独点名）：`git push origin main v2.0.0` 及移除旧 Codex plugin 缓存。

## 可追溯性

| 设计决策 / 目标 / 验收 | 对应任务 | 验证证据 |
|---|---|---|
| G1、D2、D3、S2（全 Agent 物理直装 4 个 Skill + 清单 + 旧 shim 迁移） | C3、C4、D2、F2 | `TestSkills*`、`test_idev_std_binary.py`、`tmp/single-ver-2-0/verify.log`、F2 主机目录核对 |
| G2、D1、S3（单一 `runtime/` 与 `packs/<name>/` + `setup`/`update`/`install`/`check`） | C1、C2、C4、D2、F2 | `go test ./internal/...`、`TestUpdate*`、`TestCheck*`、F2 `idevstd check` |
| G3、D5、S4（无 pin `standards.json` + 存量零修改兼容） | B1、B2、C2、D2、F2 | `test_schema_contracts.py`、`test_resolver_core.py`、`test_rule_packs.py`、WP 存量 `load`/`lint` |
| G4、Q1、S5（去多版本/Locator/shim/trusted 瘦身 + 少一次 Python 启动） | B1、B2、B3、C1、C2、D2 | `validate_project.py`、`scripts/run_tests.py`、`go test ./...` |
| D4、S1（4 个 Skill 自包含 + 统一 `idevstd script` 入口） | A1、B3、C1 | `rg` 零越界检查、`validate_project.py`、`TestRoute*`、`test_handoff_bundle.py`、`test_supmode_preflight.py` |
| D6（Docker 单目录只读挂载） | B3、D1 | `validate_project.py`、`docker-compose.readonly.mount.yml` 核对 |
| Q2、S6（`2.0.0` 发版、构建与主机实测） | F1、F2、F3 | `idevstd version`、`idevstd check`、本仓与 WP 实测、远端 `ls-remote` |

## 完成 Gate 与剩余工作

- D2 全绿后汇报 A–D 波次成果与 `tmp/single-ver-2-0/verify.log` 摘要，进入外部动作 Gate（F1–F3）。
- F2（及已授权的 F3）完成后，在进度记录中写不超过 8 行的完成总结（主旨、最终状态、自主决策、commit 数与区间、耗时、剩余项），并在首次唯一 `COMPLETE` 时按 `plan-closure.md` 询问一次 retrospective。
- 剩余项（deferred）：存量业务工作区 `standards.json` 中冗余旧 pin 字段的按需清理；历史 `<releases-root>` 目录的手动删除（留给用户观察确认稳定后再删）。

## 实施记录

| 波次 / 任务 | 执行者 | 提交 | 结果 |
|---|---|---|---|
| A1 | `gofer` `suga` (`oc-go` ds4.1) | `a892a80` | 4 个 Skill 自包含、迁入续跑契约、去 shim/locator 模板与文档；`test_handoff_bundle` 3/3、`test_doc_links` 10/10 PASS |
| B1 | `gofer` `suga` (`cmdc` ds4.1) | `5ce4609` | 精简 `workspace-manifest`/`catalog` schema，删除 9 个废弃 schema/trusted 文件；`test_schema_contracts` 38/38 PASS |
| B2 | `Gemini Helium (High)` | `30be67d` | `standards.py` 单版本改造、旧 pin 兼容、新增 `pack-use`；`test_resolver_core` 59/59、`test_rule_packs` 40/40、`test_local_rules` 19/19、`test_rule_lint` 40/40 PASS |
| B3 | `gofer` `suga` (`oc-go` ds4.1) | `39899bf` | 删 20 个废弃脚本/测试（-9,180 行），瘦身 `release_flow`/`validate_project` 与 Docker 模板；`validate_project` 0 findings PASS、`test_project_contracts` 16/16 PASS |
| C1 | `gofer` `suga` (`cmdc` ds4.1) | `245d00f` | `internal/route` 单版本 `RuntimeRoot`/`PacksRoot`/`skills.targets` 与 `ScriptPaths`；`route`+`fetch` 19/19 PASS |
| C2 | `Gemini Helium (High)` | `179ebe1` | Go 直接派发、`replaceDir` 单目录替换、精简 `init`/`pack`、删 19 个旧文件/包；5/5 Go 包 PASS |
| C3 | `Gemini Helium (High)` | `873e18c` | Go 原生全量 Skills 安装器 `internal/cli/skills.go`（995 行）+ `skills_test.go`；`TestSkills*` 11/11 PASS |
| C4 | `gofer` `suga` (`oc-go` ds4.1) + Supervisor 复核 | `a3fe6dd` | 新增 `idevstd update`、重构 `setup`/`check` 与 `test_idev_std_binary.py`；复核修正 `GOOS` 默认值改用 `runtime.GOOS` |
| D1 | `gofer` `suga` (`cmdc` ds4.1) | `ef090cc` | 同步 `architecture.md`、`README.md`、`install.md`、`release.md`、`AGENTS.md`、`CLAUDE.md`；修正 `test_idev_std_binary.py` 版本面字面量 |
| D2 | Supervisor | `9d16902`、`3962df6`、`057f979` | 同步 Docker 单目录测试、设计/计划脱敏（私有词扫描 0 hits）；隔离演练（`tmp/single-ver-2-0/verify.log`）13/13 退出 0，`validate_project` PASS |
| F1 | Supervisor | `18b0d02`、`c401463`、`5b0c556` | `prepare 2.0.0`、修复 `_head_plugin_version` 同版本号 bug、`tag v2.0.0`、`VERSION 2.0.0`、三平台内嵌构建与测试全绿 |
| F2 | Supervisor | — | 备份旧二进制并安装 `idevstd 2.0.0`，`setup` 自动迁移旧 shim 并向全部 8 个 Agent 目录落盘 4 个 Skill，`pack update` 同步 `inhere`/`company`，本仓与 WP 实测 `check`/`load`/`lint` 通过 |
| F3 | Supervisor | — | 移除 Codex 两个旧版插件缓存（`0.27.0`/`1.6.0`），推送 `main`（`5b0c556`）与 `v2.0.0` tag 至 `origin` 并核对 `ls-remote` 一致 |
