<!-- template_id: plan; template_version: 1.2.0 -->
# Go 代码结构规则与个人规则包（E6） 实施计划

> 状态：已完成（2026-10-31）/ Draft 0.1 已批准执行（2026-10-31 用户：“批准 E6 计划 0.1”；授权 A–C 与按 Release 一次性授权执行 F1–F5，确认 DV-6a）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-10-31 | Claude | 初稿 |

## 目标与完成定义

思考模式 RIGOROUS；核心目标：按[E6 设计 0.1](../design/2026-10-31-go-structure-rules-and-inhere-pack-design.md) 落地 R1–R5，并发布 runtime 1.2.0 与 `inhere` 规则包 v0.1.0，迁移个人与业务工作区。R6（gookit skill 整理）已完成（gookit-skills `9cc33ff`、`0a10630`、`4650b88`，已推送）。scope freeze：设计 R1–R5、D1–D6 与已决事项；review budget：不做独立计划审核；停止条件：用户批准。

完成定义：

1. 本地（波次 A–B）：`python3 scripts/run_tests.py` 全绿、`validate_project.py` PASS、`go vet ./...` 与 `go test ./...` 通过；`inhere-rules` 用 Loader 的 `_read_rule_pack_dir` 对 HEAD Plugin 与已发布 1.1.0 校验均通过，且与中央规则无重号。
2. 端到端（C1，主机 gofer job，写入仅本仓库 `tmp/e6/`）：一次性 clone 内 `prepare 1.2.0` 并构建内嵌 1.2.0 的 idevstd；临时 HOME 下 `init --profile go-tools --yes` → `pack add file://<inhere-rules>` → `pack use inhere:go-tools --yes` → `load --task implement`：payload 含 GR107–GR110 与 SR2001–SR2004，不含 GR105、GR106，hash 核对通过；`load --task plan` 的 payload 含新版 plan 模板的“代码组织”要求。
3. 发布与迁移（波次 F）：runtime 1.2.0 已 publish、中央仓库 adopt、refresh-cache、`stable` → 1.2.0；主机与容器 idevstd 为内嵌 1.2.0 的新版本；两个 `go-tools` 个人工作区 pin `inhere@0.1.0`；`idevstd workspaces` 全部 OK 且核心为 1.2.0。

## 范围、排除项与授权

运行目录：本仓库 Git root；`P = plugins/inhere-dev-standards`，`T = P/scripts/tests`，`DW = P/skills/inhere-doc-workflow`，`R = P/scripts/release_flow.py`；规则包仓库 `PK = ../idev-std/inhere-rules`。

范围：`P/references/{rules-go,rules-ai-collaboration}.md`、`P/standards-catalog.json`、`DW/assets/templates/{design,plan}.md`、`DW/references/review-contract.md`、版本面登记与 golden、对应测试、`docs/`；`PK` 全部文件。

排除：Loader/Locator/idevstd Go 代码与 manifest、rule-pack 格式；多规则包；新增 `CORE_BLOCKING` 类别；改业务项目代码；push 公开仓库与 GitHub Release（另行授权）。

授权：

- 本计划批准授权波次 A–C 的本地提交、`PK` 的本地提交、`tmp/e6/` 下一次性操作与 C1 主机 job（写入仅 `tmp/e6/`，不加 hold）。
- 波次 F 的发版与迁移阶段按 AGENTS.md「Release 一次性授权」：本计划批准即授权 F1–F5 依次执行；任一阶段返回 `RELEASE_*` 错误码、身份不符或需偏离流程（重试以外的修复、修改 registry、跳过阶段、回滚）时立即停止并报告。用户在终端时主机 job 不走 web 审批（2026-10-31 用户：“我在终端，这些无需走web审批”）。

- `host_or_non_offline_action=REQUIRED`（C1、波次 F）

## 输入与批准证据

- 设计 0.1（`0a7435f`，批准记录见本计划首个提交）；用户原话：“E6 批准”。
- 代码事实：Go 模块 `P/standards-catalog.json:253`（`go` 模块，namespace GR）；alias `SR101`–`SR106` `P/standards-catalog.json:373-410`，status 枚举 `migrated | removed`（`P/schemas/catalog.schema.json:166`）；`T/test_resolver_core.py:1743` 引用 GR105；包规则与中央重号报 `RULE_PACK_INVALID`（`_merge_rule_pack`）；模板版本 design 1.1.1、plan 1.2.0；`CORE_BLOCKING` 五类与 Standards/Governance 轴 `DW/references/review-contract.md:15-19,35`；SR1403.1 `P/references/rules-ai-collaboration.md:14-16`。
- R6 核实结果见设计“待确认事项”。

## 对设计的偏离（随本计划批准确认）

- DV-6a：设计“版本”只写 runtime 1.2.0。内嵌 runtime 变化需要新的 idevstd 构建，版本定为 0.5.1（Go 代码不变）。

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | 移出中央规则并保留旧 ID 解析 | catalog `rule_aliases` status `removed` | 是 | — | DIRECT_REUSE | none | 无 |
| CAP-02 | 个人规则分发 | E4 外部规则包机制 | 是 | — | DIRECT_REUSE | none | 无 |
| CAP-03 | 结构违规进入评审 | review contract disposition | 是 | 合同措辞补充 | OWNER_EXTENSION | 现有分类未覆盖结构核对 | 无 |

### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NONE | none | none | none | none | none | none | none | none |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| 第六类 `CORE_BLOCKING`（`STANDARDS`） | CAP-03 | 设计 D4：需改 schema 与测试，必须修正的 `CORE_CORRECTIVE` 已足够 |
| 规则正文复制 skill 内容 | CAP-02 | 设计 D3：用法细节随 skill 维护 |

## 前置检查与 fail-closed 条件

- 公开仓库 `main` 工作树干净；先提交再跑 `validate_project` 与 `run_tests.py`。
- 新增 `1.2.0`、`0.5.1` 字面量与模板版本递增按版本面登记规则在同一提交处理；`validate_project` 不过即停。
- 规则正文只在 `P/references/` 与 `PK/references/`；Profile、模板不得复制规则正文。
- 子 agent 不得触及真实 `~/.idevstd`、宿主 releases root、业务工作区。
- 提交后跑私有词扫描（`scripts/scan_private_terms.py`），命中即修正后再继续。

## 波次与依赖

| 波次 | 任务 | 依赖 |
|---|---|---|
| A | A0 基线 → A1 Go 规则与 catalog → A2 评审合同、模板与 SR1403.1 | — |
| B | B1 `inhere` 规则包 v0.1.0 内容 | A1 |
| C | C1 端到端（主机）与全量 | A、B |
| F | F1 prepare/tag/构建 → F2 publish/adopt/refresh-cache/promote-stable → F3 安装 idevstd → F4 规则包发版与 pack use → F5 `upgrade --all` | C |

单 Agent（sonnet 子 agent）顺序执行 A–B，每任务一个本地提交；我审查 diff 并复跑验证；C 与 F 由我执行。

## 任务

### A0 基线

- 文件: 无
- 动作: 记录 HEAD；全量测试、`validate_project`、`go vet/test`。
- 验证: 全绿、PASS。
- 完成标准: 记入进度。
- 依赖: —

### A1 Go 规则与 catalog（全量）

- 文件: `P/references/rules-go.md`、`P/standards-catalog.json`、`T/test_resolver_core.py` 与受影响测试、golden
- 动作: 删除 GR105、GR106；按设计草案新增 GR107–GR110；alias `SR105`、`SR106` status 改为 `removed`（target 保持原值，若 schema/Loader 要求 target 存在则按 Loader 现有 removed 语义调整并在报告说明）；`source-trace` 注释补充 E6 来源。
- 验证: 旧 ID `SR105`/`GR105` 的解析结果为 removed（用例）；`load --task implement` 含 GR107–GR110；全量。
- 完成标准: 全绿、validate PASS。
- 依赖: A0

### A2 评审合同、模板与 SR1403.1

- 文件: `DW/references/review-contract.md`、`DW/assets/templates/{design,plan}.md`、`P/references/rules-ai-collaboration.md`、版本面登记、golden、`T/test_rule_contracts.py` 等
- 动作: 按设计 R4、R5 措辞修改；design 模板 1.1.1 → 1.2.0、plan 模板 1.2.0 → 1.3.0（语义变化，按 minor 递增），登记版本面；Skill context budget 不超限。
- 验证: `validate_document` 对新模板生成的示例通过；合同测试断言新句子存在；全量。
- 完成标准: 全绿、validate PASS。
- 依赖: A1

### B1 `inhere` 规则包 v0.1.0 内容

- 文件: `PK/rule-pack.json`、`PK/references/{rules-go.md,profile-go-tools.json}`、`PK/README.md`（删除 `rules-common.md`、`profile-ai-workspace.json`）
- 动作: `go` 模块（namespace SR，load_for 同中央 `go` 模块）含 SR2001–SR2004，措辞按设计草案与 R6 核实结果，每条末尾一句 skill 引导；Profile `go-tools` 继承中央 `go-tools`；`version` 0.1.0、`core_min` 1.1.0；`PK` 本地提交（不打 tag，tag 属 F4）。
- 验证: `_read_rule_pack_dir` 对 HEAD Plugin 与 releases root 1.1.0 均通过；`_merge_rule_pack` 无重号。
- 完成标准: 两次校验 OK。
- 依赖: A1

### C1 端到端（主机）与全量

- 文件: `tmp/e6/`（不提交）
- 动作: 容器内全量；一次性 clone HEAD 到 `tmp/e6/clone`，clone 内 `prepare 1.2.0 --apply --commit` 并打 `v1.2.0`，构建内嵌 1.2.0 的 Windows idevstd；`PK` 一次性 clone 并打 `v0.1.0`；主机 job 以临时 HOME、清除 `IDEV_STD_*` 执行完成定义 2。
- 验证: 完成定义 1–2。
- 完成标准: 报告记入进度。
- 依赖: A2、B1

### F1–F5 发布与迁移（按 Release 一次性授权）

| 步 | 动作 | 验收 |
|---|---|---|
| F1 | `release_flow prepare --version 1.2.0 --apply --commit`、`tag --apply`；`VERSION` 0.5.1 并构建三平台 idevstd（内嵌 1.2.0） | 扫描无命中、全绿 |
| F2 | 主机 `publish 1.2.0`；中央仓库 `adopt --version 1.2.0 --apply --commit`；`refresh-cache --version 1.2.0 --codex --shims claude,universal`；`promote-stable --version 1.2.0` | doctor PASS、shims VERIFIED、stable=1.2.0 |
| F3 | 主机与容器安装 idevstd 0.5.1 | `idevstd version` |
| F4 | `PK` 打 `v0.1.0`；主机 `idevstd pack add <PK 路径或远端>`；两个 `go-tools` 个人工作区 `pack use inhere:go-tools --yes` 并只提交 pin 文件 | `idevstd workspaces` 显示 `inhere@0.1.0` |
| F5 | 主机 `idevstd upgrade --all --yes --commit` | 全部工作区 OK、核心 1.2.0 |

公开仓库、规则包仓库的 push 与 GitHub Release 不在本计划内。

## 回滚与恢复

A–C 为本地提交可 revert，`tmp/e6/` 可删。F：工作区 `upgrade --to 1.1.0 --yes` 或 git revert pin 提交；`pack use` 改回原 Profile；`promote-stable --version 1.1.0`；已发布 runtime 不删除。

## 人工 Gate

1. 本计划批准：授权 A–C 本地提交与 C1 主机 job；按 Release 一次性授权执行 F1–F5；确认 DV-6a。
2. 任一 `RELEASE_*` 错误或流程偏离：停止并请求新授权。

## 可追溯性

| 设计项 | 任务 | 验证 |
|---|---|---|
| R1 中央 Go 结构条目、D1、D5 | A1 | 用例、C1 payload |
| R2 移出 GR105/GR106、CAP-01 | A1 | removed alias 用例、C1 payload |
| R3 规则包内容、D2、D3 | B1 | pack 校验、C1 payload |
| R4 代码组织合同、D4 | A2 | 合同测试、C1 plan payload |
| R5 SR1403.1 | A2 | 合同测试 |
| D6 版本、DV-6a | F1、F3 | version |
| 工作区迁移 | F4、F5 | `idevstd workspaces` |

## 完成 Gate 与剩余工作

C1 通过后进入 F；F5 完成后写完成总结（≤8 行），并把编号（GR107–GR110、SR2001–SR2004）发给提出建议的会话。剩余：公开仓库与规则包仓库 push、GitHub Release。

## 进度

| 任务 | 提交 | 结果 |
|---|---|---|
| A1 | `610974d` | GR107–GR110 加入中央 Go 模块；GR105/GR106 移出 |
| A2 | `e9bd7da`、`ba34f2b` | SR1403.1 补句；design 模板 1.2.0、plan 模板 1.3.0 写入“代码组织”；结构违规按 `CORE_CORRECTIVE` 评审；SR105/SR106 不保留别名 |
| B1 | 规则包 `d093441`、`eb38155` | inhere 0.1.0：SR2001–SR2004，模块 `inhere-go`，Profile `inhere:go-tools` |
| C1 | job `job-20261031-131429-7546e451` | 主机临时 HOME 端到端 24/24 通过 |
| F1 | `7cc2dae`、`935f756`、`401faab`、`152c0d6` | prepare 后 exact-cover 测试误计模板版本面，经用户授权（“修复，再发版”）以只改测试的修正提交 `401faab` 修复；tag `v1.2.0` → `401faab`；idevstd 0.5.1 内嵌 1.2.0 |
| F2 | `87081a1`；job `job-20261031-142503-2c09ed18`、`job-20261031-142539-7adb5c4a` | publish doctor=PASS；中央仓库 adopt；refresh-cache codex 与 shims VERIFIED；stable 1.1.0 → 1.2.0 |
| F3 | — | 主机 Windows 与 Linux 环境的 idevstd 均为 0.5.1 |
| F4 | 规则包 tag `v0.1.0`；两个工作区各提交一个只含 `standards.json` 的提交 | `pack add file://<inhere-rules 本地路径>`；两个 go-tools 工作区 pin `inhere@0.1.0` |
| F5 | — | `upgrade --all --yes --commit` 退出码 0；`idevstd workspaces` 6/6 OK，core 1.2.0；全量测试 668 项 0 失败 |

完成总结：GR107–GR110 进入中央规范 1.2.0；miglite、goutil 与 gcli 约定以 SR2001–SR2004 放入个人规则包 inhere 0.1.0，并引导到对应的 gookit skill。design/plan 模板要求写代码组织，评审把结构违规列为必修项。1.2.0 已发布并设为 stable，6 个工作区全部升级，两个 go-tools 工作区接入 inhere 包。未完成：公开仓库与规则包 push、GitHub Release、规则包远端地址（当前为本地 `file://` 源）。
