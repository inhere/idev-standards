<!-- template_id: plan; template_version: 1.2.0 -->
# 工作区登记表（E5） 实施计划

> 状态：Draft 0.1 / 已批准执行（2026-10-21 用户：“批准”；授权波次 A–C，确认 DV-E1、DV-E2）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-10-21 | Claude | 初稿 |

## 目标与完成定义

思考模式 RIGOROUS；核心目标：按[E5 设计 0.1](../design/2026-10-21-workspace-registry-design.md) 在 idevstd 中实现 W1–W6：本机工作区登记表、`idevstd workspaces` 子命令、写入类命令自动登记、`upgrade --all`/`pack update --all`，以及维护者 `release_flow adopt` 顺带登记。scope freeze：设计 W1–W6、D1–D6 与三项已决事项；review budget：不做独立计划审核（改动只在 idevstd 与一个维护者脚本，不改 runtime）；停止条件：用户批准。

完成定义（波次 A–C，本计划批准的范围）：

1. `python3 scripts/run_tests.py` 全绿、`validate_project.py` PASS、`go vet ./...` 与 `go test ./...` 通过。
2. 端到端（主机 gofer job，目录为本仓库 `tmp/e5/e2e/`，写入仅限该目录）：临时 HOME、清除 `IDEV_STD_*`，用本地构建的 idevstd 0.5.0 完成：`setup` → 两个工作区 `init --yes`（自动登记）→ 第三个已绑定工作区用 `workspaces scan --yes` 补登 → `workspaces` 列出 3 项 → 第三个工作区 pin 文件制造未提交改动 → `upgrade --all --yes --commit`：两个升级并只提交 pin 文件，第三个 `SKIPPED_DIRTY`、退出码 1 → 删除一个工作区目录后 `workspaces` 报 `MISSING`，`workspaces prune --yes` 移除。
3. 现有行为不回退：未登记任何工作区时，`load`、`resolve`、`check` 不创建 `workspaces.json`；现有单工作区命令的测试不改断言即通过。

发版（构建并安装 idevstd 0.5.0）与本机 6 个工作区补登（波次 F）不在本计划批准范围，逐项授权。

## 范围、排除项与授权

运行目录：本仓库 Git root；`P = plugins/inhere-dev-standards`，`R = P/scripts/release_flow.py`，`T = P/scripts/tests`。

范围：`internal/`、`cmd/idevstd/VERSION`、`R`（adopt 成功后登记）、`T/test_release_flow.py`、`README.md`、`docs/runbook/install.md`、`docs/`、对应测试。

排除：runtime（`S`、`L`、catalog、schema）与 workspace manifest 格式；真实 `~/.idevstd`、宿主 releases root、业务工作区；push、tag、发版；规则正文。

授权：本计划批准授权波次 A–C 的本地提交、`tmp/e5/` 下一次性操作，以及完成定义 2 的主机 gofer job（写入仅 `tmp/e5/`，按已有约定不加 hold）。

- `host_or_non_offline_action=REQUIRED`（C2 主机 job、波次 F）

## 输入与批准证据

- 设计 0.1（`0336a96`，批准记录见本计划首个提交）；用户原话：“按建议，批准设计”（scan 默认深度 3；adopt 顺带登记、失败只警告；沿用提交信息）。
- 代码事实：写入类命令入口 `internal/cli/commands.go:165-176`（init、pack、upgrade、sync、setup）；预览/执行公共路径 `previewAndApply`（`internal/cli/orchestrate.go`）；单工作区 `upgrade` `internal/cli/upgrade.go:229-260`、`packUpdate` `internal/cli/upgrade.go`；`boundWorkspace` 向上查找 `standards.json`；全局目录 `a.globalDir()` `internal/cli/commands.go:524`；文件锁 `fetch.Client.Lock` `internal/fetch/lock.go:15`（`locks/<kind>-<name>.lock`，进程退出释放）；主机执行探测 `internal/cli/hostexec.go`；adopt 的 idevstd 选择 `R:892`。
- F4 实测：pin 升级改 `standards.json` 与 `CLAUDE.md`，6 个工作区规则 ID 不变；工作区常有他人未提交改动。

## 对设计的偏离（随本计划批准确认）

- DV-E1：设计写“runtime 不变”。`release_flow.py` 位于 Plugin 目录，但只在中央仓库检出中由维护者运行，不属于使用者 runtime 行为，修改它不需要发新 release；下次发版时随 Plugin 一并带出。
- DV-E2：`workspaces prune --rebuild`（设计“登记表文件”节）只在登记表损坏时可用；登记表正常时报用法错误，避免误清空。

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | 登记表并发写入 | `fetch.Client.Lock` | 是 | 新增锁种类 `workspaces` | DIRECT_REUSE | none | 无 |
| CAP-02 | 单工作区升级 | `upgrade`、`packUpdate` | 部分 | 抽出“对一个工作区预览/执行”函数，单个与 `--all` 共用 | OWNER_EXTENSION | 现有函数直接写 stdout 并返回退出码 | 无，单入口 |
| CAP-03 | 查找工作区 | `boundWorkspace`/`route.FindManifest` | 是 | `add` 直接复用；`scan` 新写目录遍历 | OWNER_EXTENSION | FindManifest 只向上找 | 无 |
| CAP-04 | 登记表存储 | 全局 `config.json` | 否 | — | MINIMAL_NEW_MODULE | 配置是用户设定，登记表是机器生成数据，混放会让 `config set/list` 暴露并可误改 | 见 NEW-01 |

### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NEW-01 | CAP-04 | `internal/registry/`（读写、规范化、原子写入、状态判定所需的纯函数） | `internal/route/config.go` | 配置结构固定且对用户可写 | 加进 config 会改变 `config list` 输出 | 设计 W1 | idevstd | 常驻 |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| 在 `load` 中登记 | CAP-04 | 设计 D2：高频路径、容器 HOME 可能只读 |
| 登记表缓存 pin 内容 | CAP-04 | 设计 D1：第二真源 |
| 命令内对比规则 ID | CAP-02 | 设计：升级的规则变化本就是升级内容 |

## 前置检查与 fail-closed 条件

- 公开仓库 `main`，`git status --short` 为空；HEAD 以 A0 实测为准。
- 测试一律使用临时 `IDEV_STD_HOME`（`run_tests.py` 已隔离）；任何测试或子 agent 触及真实 `~/.idevstd`、宿主 releases root、业务工作区 → 停止并报告。
- 批量命令不得提交 pin 文件以外的路径；测试断言其他脏文件保持原样。
- 新增 `0.5.0` 字面量按版本面登记规则处理；`validate_project` 不过即停。
- 改 `R` 后 golden 或 Plugin 校验变化：在同一提交内处理并列出差异；涉及 runtime 文件 → 停止。

## 波次与依赖

| 波次 | 任务 | 依赖 |
|---|---|---|
| A | A0 基线 → A1 登记表模块 → A2 自动登记 → A3 `workspaces` 子命令 | — |
| B | B1 `upgrade --all` 与 `pack update --all` → B2 adopt 顺带登记 | A |
| C | C1 文档与版本 → C2 端到端（主机）与全量 | B |
| F | F1–F3 发版与补登（逐项授权） | C |

单 Agent（sonnet 子 agent）顺序执行，每任务一个本地提交；A1、B1、C2 跑全量，其余跑相关 focused 测试与 `go test ./...`。我审查每个提交的 diff 并复跑验证。

## 任务

### A0 基线

- 文件: 无
- 动作: 记录 HEAD；`python3 scripts/run_tests.py`、`python3 P/scripts/validate_project.py`、`go vet ./... && go test ./...`。
- 验证: 全绿、PASS。
- 完成标准: 记入进度。
- 依赖: —

### A1 登记表模块（全量）

- 文件: `internal/registry/{registry.go,registry_test.go}`、`internal/route/errors.go`、`internal/fetch/lock.go`（锁种类）
- 动作: `Load/Add/Remove/Save`；路径规范化（绝对、Clean、Windows 正斜杠、比较不区分大小写）；`version: 1` 结构；锁内读—改—写，临时文件 + rename；损坏报 `IDEV_STD_WORKSPACES_INVALID`，`next` 为 `idevstd workspaces prune --rebuild`；`Rebuild` 备份为 `workspaces.json.bad-<UTC 时间>` 后写空表。
- 验证: 读写往返、重复添加只更新 `last_used_at`、大小写与斜杠等价、损坏与重建、并发两个进程写入不丢项。
- 完成标准: `go test ./internal/...` 通过；全量。
- 依赖: A0

### A2 自动登记

- 文件: `internal/cli/{init,upgrade,sync,orchestrate}.go`、对应测试
- 动作: `init`、`pack use`、`pack update`、`upgrade`、`sync` 在 apply 成功（退出 0 且非预览）后登记工作区；失败只在 stderr 打一行警告，不改退出码与 stdout JSON。
- 验证: 每个命令成功后登记、预览与失败不登记、登记表损坏时命令仍成功并警告；`load`/`resolve`/`check`/`which` 不创建登记表。
- 完成标准: 完成定义 3 的测试部分。
- 依赖: A1

### A3 `workspaces` 子命令

- 文件: `internal/cli/workspaces.go`、`internal/cli/workspaces_test.go`、`internal/cli/commands.go`（分发与 usage）
- 动作: `workspaces [--json]`、`add [dir]`、`remove <dir>`、`prune [--yes] [--rebuild]`、`scan <dir>... [--depth N] [--yes]`（默认 3，跳过 `.git`、`node_modules`、`tmp`、`.worktrees`、`vendor`）；状态 `OK`/`OUTDATED`/`NOT_INSTALLED`/`UNBOUND`/`MISSING` 只依据本地已安装内容；表格输出到 stdout，`--json` 时为一个 JSON；未绑定目录 `add` 报 `WORKSPACE_MANIFEST_NOT_FOUND` 带 `next`。
- 验证: 每个状态一例；scan 深度与跳过目录；prune 预览不删；`--rebuild` 仅在损坏时允许（DV-E2）。
- 完成标准: `go test ./...` 通过。
- 依赖: A2

### B1 `upgrade --all` 与 `pack update --all`（全量）

- 文件: `internal/cli/upgrade.go`、新增 `internal/cli/batch.go`、测试
- 动作: 抽出单工作区预览/执行函数（CAP-02），单个命令行为与输出不变；`--all` 读登记表，跳过 `MISSING`/`UNBOUND`；先汇总预览，无 `--yes` 且无终端时只输出预览与 `next`；执行时 pin 文件（`standards.json`、`AGENTS.md`、`CLAUDE.md`）在 git 中有未提交改动则 `SKIPPED_DIRTY`；单个失败标 `FAILED` 继续；`--commit` 用 `git commit -- <本次改动的 pin 文件>` 提交，信息 `release: pin standards workspace to <ver>`；非 git 目录忽略 `--commit`；汇总 JSON 含每项状态与提交号，有 `FAILED`/`SKIPPED_DIRTY` 时退出 1；内嵌核心只安装一次；写入前做一次主机执行探测。
- 验证: 预览不写；脏 pin 跳过且其他脏文件保持；失败后继续；`--commit` 只含 pin 文件；`--all` 与位置参数、`--workspace` 互斥（用法错误）；单个 `upgrade`/`pack update` 现有测试不改断言。
- 完成标准: 全量。
- 依赖: A3

### B2 adopt 顺带登记

- 文件: `R`、`T/test_release_flow.py`
- 动作: `adopt --apply` 检查通过后，若找到 idevstd（`--idevstd-bin` 或 PATH）则执行 `idevstd workspaces add <workspace>`；失败或找不到只在结果中记 `registered: false` 与原因，不改变 APPLIED。
- 验证: 成功登记、idevstd 缺失、登记失败三例（用桩二进制）。
- 完成标准: focused 测试与 `validate_project` 通过。
- 依赖: B1

### C1 文档与版本

- 文件: `README.md`、`docs/runbook/install.md`（命令、错误码表加 `IDEV_STD_WORKSPACES_INVALID`）、`cmd/idevstd/VERSION` 0.5.0、版本面登记
- 动作: 快速开始补 `idevstd workspaces` 与 `upgrade --all` 两行；install.md 补子命令与容器/主机各自一份登记表的说明。
- 验证: install.md 错误码表完整性测试、`validate_project`。
- 完成标准: PASS。
- 依赖: B2

### C2 端到端（主机）与全量

- 文件: `tmp/e5/e2e/`（不提交）
- 动作: 容器内先跑全量。在容器内用 `scripts/build-idevstd.sh` 构建 Windows 版（内嵌 1.1.0，与已发布 runtime 相同）到 `tmp/e5/e2e/`；准备两个空工作区与一个 1.0.0 pin 的工作区副本（均为临时 git 仓库）；主机 gofer job 以临时 HOME/USERPROFILE、清除 `IDEV_STD_*` 执行完成定义 2 的序列，写 `tmp/e5/e2e/report.json`。
- 验证: 完成定义 1–3。
- 完成标准: 报告记入进度。
- 依赖: C1

### F1–F3 发版与补登（逐项授权，不在本计划批准范围）

| 步 | 动作 | 验收 |
|---|---|---|
| F1 | 构建 idevstd 0.5.0 并安装到主机与容器（hold job） | `idevstd version` |
| F2 | 主机 `idevstd workspaces scan <工作区父目录> --depth 1 --yes` 补登 6 个工作区（hold job，写真实 `~/.idevstd`） | `idevstd workspaces` 6 项 OK |
| F3 | 公开仓库 push 与 GitHub Release（随 E3/E4 的 F5） | 用户批准 |

## 回滚与恢复

波次 A–C 全为本地提交，可 `git revert`；`tmp/e5/` 可直接删除。登记表可直接删除，不影响任何工作区与 runtime。恢复点：每个任务提交。

## 人工 Gate

1. 本计划批准：授权波次 A–C 的本地提交、`tmp/e5/` 下一次性操作与 C2 主机 job；确认 DV-E1、DV-E2。
2. 波次 F 每一步单独授权。

## 可追溯性

| 设计项 | 任务 | 验证 |
|---|---|---|
| W1 登记表、D1 | A1 | 登记表用例 |
| W2 自动登记、D2、D3 | A2 | 命令用例、完成定义 3 |
| W3 查看与状态 | A3 | 状态用例 |
| W4 维护、已决事项 1 | A3 | scan/prune 用例 |
| W5 批量升级、D4、D5、D6、已决事项 3 | B1 | 批量用例、C2 |
| 已决事项 2 adopt 登记 | B2 | release_flow 用例 |
| W6 文档 | C1 | 错误码表测试 |
| 容器与主机各一份 | C1 | 文档 |

## 完成 Gate 与剩余工作

C2 满足完成定义 1–3 后，波次 A–C 完成并写完成总结（≤8 行）；波次 F 逐项授权。

## 进度

| 任务 | 提交 | 结果 |
|---|---|---|
| A0 | 基线 `0d6ad9e` | go vet/test、validate PASS；Python 662 全绿（`7e5986d` 实测，其后仅文档提交） |
| A1 | `53ba56d` | `internal/registry`（锁内读—改—写、临时文件 + rename、Windows 路径大小写与斜杠等价、损坏与重建）；`IDEV_STD_WORKSPACES_INVALID`；锁文件为 `locks/workspaces-registry.lock`（沿用 `<kind>-<name>` 格式）；install.md 错误码表随 A1 改为 22 个 |
| A2 | `5939181` | init、pack use、pack update、upgrade、sync 成功后登记；失败只警告；只读命令不创建登记表 |
| A3 | `bcdf028` | `workspaces` 列表/add/remove/prune/`--rebuild`/scan，五种状态与修复命令 |
| 审查修正 | `aa142a9` | scan 只认 strict SemVer pin（模板与 fixture 中未 pin 的 `standards.json` 不登记）；带 `--yes` 且无改动时也登记 |
| B1 | `5b44871`、`9b926d2` | `upgrade --all`、`pack update --all`；批量预览/执行在 `batch.go` 独立实现以保持单工作区输出逐字节不变（偏离 CAP-02 的“抽出共用函数”，两者都经目标 release 的 `pin`，身份校验不分叉）；`pack update --all --commit` 提交信息为 `release: pin rule pack <name>@<ver>`（监督修正） |
| B2 | `c631281` | adopt apply 后 `idevstd workspaces add`，结果带 `registered`/`registered_reason`，失败不改变状态 |
| C1 | `f896682` | README、install.md、architecture；`VERSION` 0.5.0（无版本面登记项） |
| C2 | 主机 job `20261021-121638-3f7aa10d` | idevstd 0.5.0 (f896682) embedded 1.1.0，临时 HOME、无 `IDEV_STD_*`：只读命令不建表 → init/sync 自动登记 → scan 预览/补登 → 列表 OUTDATED/OK → `upgrade --all` 预览不写 → `--yes --commit`：UPGRADED（提交仅 `standards.json`）、SKIPPED_DIRTY、UP_TO_DATE，退出 1，无关脏文件保留 → 删目录后 MISSING、prune → 登记表损坏时 sync 仅警告、`--rebuild` 备份重建；45/45 通过；全量 665 全绿、validate PASS、go test 通过 |

完成总结（波次 A–C）：

1. 本机工作区登记表 `~/.idevstd/workspaces.json` 只记路径与时间，版本实时读工作区 `standards.json`。
2. 写入类命令与维护者 adopt 成功后自动登记；`workspaces scan/add` 补登历史工作区，`prune` 清理失效项。
3. `upgrade --all`/`pack update --all` 逐个预览、执行，跳过 pin 文件有改动的工作区，`--commit` 只提交 pin 文件。
4. 完成定义 1–3 均满足；未改 runtime 与 manifest 格式。
5. 未做（波次 F，逐项授权）：安装 idevstd 0.5.0、主机补登 6 个工作区、push 与 GitHub Release。

| 波次 F | 证据 | 结果 |
|---|---|---|
| F1+F2 | 主机 hold job `20261021-143455-86d2ce63`（用户：“批准 F1、F2”） | 主机与容器 idevstd 0.5.0 (f896682)；`workspaces scan` 预览恰为 6 个业务工作区后 `--yes` 登记，`idevstd workspaces` 6 项均 OK（核心 1.1.0） |
