<!-- template_id: plan; template_version: 1.3.1 -->
# 续跑 hook 安装、分卷计划与修订判定（1.3.0） 实施计划

> 状态：Draft 0.1 / 已批准执行（2026-11-12 用户经 web：“批准 1.3.0 计划”；授权 A0–A5、C1 与 F1–F4 含公开仓库 push）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-11-12 | Claude | 初稿 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 目标与完成定义

按已批准设计 0.1 实现 G1–G3 并发布 1.3.0：

- 三方共用的续跑适配器 `continuation_hook`，统一 state 与 cooldown 文件，“状态前进”防打转。
- `idevstd hooks install|check|uninstall`（idevstd 0.6.0）。
- `plan-part` 文档类型与主计划跟进链接校验；plan-contract 判定表。
- 合同、SKILL 与 runbook 同步。

完成定义：各任务验证通过；主机端到端 C1 通过；Codex 续跑行为经真实会话核实（A0）；1.3.0 发布为 stable，已登记工作区全部 OK 在 1.3.0。

## 范围、排除项与授权

- 范围：设计“代码组织”表列出的文件与其测试。
- 排除：不改 suga、Codex；不读写 Codex `config.toml`；不改检查器判定顺序与停止码；不自动改使用方 `.gitignore`；suga 多命令（Q2）等 suga 会话结论，本版只做冲突检测。
- 授权：批准本计划即按 AGENTS.md「Release 一次性授权」执行 F1–F4，含公开仓库 `inhere/idev-standards` 的 main 与 tag `v1.3.0` push。A0、C1 为只写 `tmp/` 的主机 job，不需 hold。任一阶段返回 `RELEASE_*`、身份不符或需偏离流程时停止报告。远程（web）指示时主机发布阶段走 `--hold` 审批 job。
- `host_or_non_offline_action=REQUIRED`（A0、C1、波次 F）

## 输入与批准证据

- 设计：`docs/design/2026-11-12-continuation-hooks-split-plans-1-3-0-design.md` 0.1，已批准（2026-11-12 用户经 web：“Q2 提给suga 会话，另外的按推荐”）。

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | 续跑判定 | `continuation_check.py` | 是 | 适配器调用其判定函数 | DIRECT_REUSE | none | 不复制判定逻辑 |
| CAP-02 | 续跑 hook 输出 | `claude-stop-hook.js`、`codex_continuation_wrapper.py` | 否 | 新 Python 适配器取代 JS | OWNER_EXTENSION | JS 版 exit 2 不被 suga 接受、无测试、依赖 Node | 删除 JS，避免两套 |
| CAP-03 | hook 安装 | `idevstd setup/check`（只装 skill shim） | 部分 | `internal/cli/hooks.go` 沿用 check/setup 的预览-确认模式 | OWNER_EXTENSION | 现无 hook 安装 | 无 |
| CAP-04 | 分卷计划校验 | `split-index` kind、`validate_document.py` | 部分 | 新增 `plan-part` kind 与链接跟进 | OWNER_EXTENSION | split-index 要求子文档为完整 plan | 二者选择条件写入 SKILL.md |

### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NONE | none | none | none | none | none | none | none | none |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| `codex exec resume` 执行器 | CAP-02 | Codex 原生 Stop hook 已满足（设计 D4），删除后核心验收仍成立 |

## 前置检查与 fail-closed 条件

- 公开仓库工作树干净、与 `origin/main` 同步；全量测试基线 679/0。
- A0 若证实 Codex 不接受 `decision:block` 续跑，A2 按设计 Q1 为 codex 改用 exit 2 输出；若两者都不续跑，停止并报告，不进入发布。

## 波次与依赖

| 波次 | 任务 | 依赖 |
|---|---|---|
| A | A0 Codex 核实；A1 state/cooldown；A2 适配器与插件 hook；A3 `hooks` 子命令；A4 分卷计划；A5 文档 | A2 依赖 A0、A1；A3 依赖 A2；A5 依赖 A1–A4 |
| C | C1 主机端到端 | A |
| F | F1 prepare/tag/构建 → F2 publish/adopt/refresh-cache/promote-stable → F3 安装 idevstd 0.6.0 → F4 `upgrade --all` 与 push | C |

## 任务

### A0 Codex 续跑行为核实

- 文件: 仅本仓库 `tmp/e7/`
- 动作: 主机临时工作区放项目级 `.codex/hooks.json`，Stop 命令为一个打印 `{"decision":"block","reason":"say DONE2"}`（仅首次）的测试脚本；以 `codex exec` 与交互会话各跑一次（`--dangerously-bypass-hook-trust` 只用于该临时工作区），观察是否出现第二轮；再以 exit 2 + stderr 重复一次。
- 验证: 记录两种输出各自是否续跑。
- 完成标准: 得出 codex 适配输出形式的结论并写入进度。
- 依赖: —

### A1 统一 state 与 cooldown

- 文件: `plugins/inhere-dev-standards/scripts/continuation_check.py`、`codex_continuation_wrapper.py` 及测试
- 动作: 默认 state 路径 `.idevstd/supmode/state.json`，旧路径只读回退；cooldown 统一为 `.idevstd/supmode/continuation.json`（`schema_version, state_fingerprint, last_at, count, agent`）；camelCase 读取时输出 `deprecated_casing: true`；判定与停止码不变。
- 验证: 新旧路径、两种 casing、cooldown 格式测试；现有 11 + 5 个测试继续通过。
- 完成标准: 两个脚本读写同一 cooldown 格式。
- 依赖: —

### A2 通用适配器与插件 hook

- 文件: `plugins/inhere-dev-standards/scripts/continuation_hook.py`（新）、`hooks/hooks.json`、删除 `hooks/claude-stop-hook.js`、`internal/route/dispatch.go` 白名单
- 动作: 按设计“适配器决策”1–5 实现；`hooks.json` Stop 命令改为 `idevstd script continuation_hook --agent claude`；codex 输出形式按 A0 结论。
- 验证: 测试覆盖非 Stop 事件、非 CONTINUE、`NO_PROGRESS`、`COOLDOWN`、`MAX_CONTINUATIONS`、正常续跑、内部错误 fail open；三种 agent 的 stdin 样例。
- 完成标准: 适配器在三种样例下输出符合设计。
- 依赖: A0、A1

### A3 `idevstd hooks` 子命令

- 文件: `internal/cli/hooks.go`、`internal/cli/hooks_test.go`、`internal/route` 登记、`cmd/idevstd/VERSION`（0.6.0）
- 动作: `install --agent claude|codex|suga [--workspace] [--yes] [--project]`、`check`、`uninstall`，行为按设计“安装命令”；入口文件不变（GR107）。
- 验证: `go test ./...`、`go vet ./...`；至少一个测试经真实命令分发（GR110）；claude 合并保留已有 Stop hook；suga 只打印命令且检测冲突。
- 完成标准: 三种 agent 的 install/check/uninstall 行为可测试复现。
- 依赖: A2

### A4 分卷计划与判定表

- 文件: `skills/inhere-doc-workflow/scripts/validate_document.py`、`assets/templates/plan-part.md`（新）、`templates.json`、版本面 registry、`references/plan-contract.md`、`SKILL.md`
- 动作: `plan-part` kind 与模板；`--kind plan` 跟进“任务包”链接，错误码按设计；判定表写入 plan-contract；SKILL.md 写明 `plan-part` 与 `split-index` 的选择条件。
- 验证: 通过用例（主计划 + 两个子计划）与四个错误码各一个拒绝用例；`docs/plans` 现有计划仍通过。
- 完成标准: 分卷计划可校验，判定表可见。
- 依赖: —

### A5 合同与文档

- 文件: `docs/design/supmode-continuation-hooks-contract.md`、`skills/inhere-run-supmode/SKILL.md`、`docs/runbook/install.md`、`README.md`
- 动作: 合同升到 0.4：新 state/cooldown 路径、适配器协议、`NO_PROGRESS`、去掉失效链接；SKILL 指明 Supervisor 写 `.idevstd/supmode/state.json`；runbook 写三方安装、核对、卸载与 Codex trust 确认步骤。
- 验证: `validate_project` PASS；私有词扫描无命中。
- 完成标准: 合同与实现一致，无失效链接。
- 依赖: A1–A4

### C1 主机端到端

- 文件: 仅本仓库 `tmp/e7/`
- 动作: 临时 HOME 与临时工作区：`init`、`hooks install --agent claude --yes`、`hooks check`；写入一个可续跑 state，以三种 agent 的 Stop 样例调用已安装的 hook 命令，核对输出；推进 state 前后核对 `NO_PROGRESS`；`hooks uninstall` 后 check 报告未安装；分卷计划样例经已构建 idevstd 校验通过。
- 验证: 报告全部 PASS。
- 完成标准: 端到端通过。
- 依赖: A

### F1–F4 发布与迁移（按 Release 一次性授权）

| 任务 | 动作 | 验证 |
|---|---|---|
| F1 | `release_flow prepare --version 1.3.0 --apply --commit`、`tag --apply`；构建三平台 idevstd 0.6.0（内嵌 1.3.0） | 扫描无命中、全绿 |
| F2 | 主机 publish 1.3.0；中央仓库 adopt；refresh-cache；promote-stable | 各阶段 APPLIED、doctor PASS |
| F3 | 安装 idevstd 0.6.0 到主机 Windows 与 Linux 环境 | `idevstd version` 显示 0.6.0 embedded=1.3.0 |
| F4 | 主机 `upgrade --all --yes --commit`；push 公开仓库 main 与 tag `v1.3.0` | `idevstd workspaces` 全部 OK 在 1.3.0；`ls-remote` 与本地一致 |

## 回滚与恢复

未 publish 前可放弃本地提交；已发布 runtime 保留不覆盖；工作区可恢复到 1.2.2 pin；hook 由 `idevstd hooks uninstall` 移除。回滚需重新取得授权。

## 人工 Gate

1. 本计划批准：授权 A0–A5、C1 与 F1–F4（含公开仓库 push）。
2. 各工作区实际安装 hook（`idevstd hooks install`）不在本计划内，发布后由用户按需执行或另行授权。

## 可追溯性

| 需求 | 任务 | 验证 |
|---|---|---|
| G1、D1、D3、D6 | A1、A2 | 适配器与检查器测试 |
| G1、D2、D4、Q1 | A0、A2 | Codex 核实、三种 agent 样例 |
| G1、D5、Q2、Q3 | A3 | `hooks` 子命令测试 |
| G2、D7 | A4 | 分卷计划用例 |
| G3 | A4 | plan-contract 判定表 |
| D8、发版 | F1–F4 | `idevstd workspaces`、远端 refs |

## 完成 Gate 与剩余工作

F4 完成后写完成总结（≤8 行），通知提出反馈的会话（其 skill 可退役自建 watchdog）与 suga 维护会话。剩余：suga 多命令 hook（Q2，suga 侧）；GitHub Release 未授权。

## 进度

| 任务 | 提交 | 结果 |
|---|---|---|
| A0 | — | 交互式 Codex 0.167.2：Stop hook 输出 `decision:block` + exit 0 会续跑（第二次 Stop 带 `stop_hook_active=true`）；exit 2 不续跑；`codex exec` 不触发任何 hook。三方统一 block + exit 0 |
| A1 | `280789a` | 默认 `.idevstd/supmode/state.json`，旧路径只读回退；统一 `continuation.json`；camelCase 标记 `deprecated_casing` |
| A2 | `11ff047`、`c300226`、`ee2c851` | 通用适配器 `continuation_hook`；删除 Node 版 Stop hook；两个 pytest 风格测试改为 unittest（原先未被套件执行）；审查修正：用户发起的回合（`stop_hook_active=false`）重置连续续跑计数 |
| A3 | `376cb61`、`e80e0b1` | `idevstd hooks install|check|uninstall`，idevstd 0.6.0；审查修正：suga 配置按 `SUGA_HOME` 定位 |
| A4 | `291f74c`、`4fd76be` | `plan-part` 类型、任务包链接校验与四个错误码；plan-contract 判定表 |
| A5 | `a07f876` | 续跑合同 0.4、supmode SKILL、runbook “SUPMODE 续跑 hook”、README |
| C1 | `d82dc06`；主机 job | 一次性克隆预演发现两个测试含 `1.3.0` 字面量，正式 prepare 前修正；主机临时 HOME 端到端 27/27 |
| F1 | `ca6200c` | prepare 16 处版本面；tag `v1.3.0`；idevstd 0.6.0 内嵌 1.3.0 |
| F2 | job `job-20261112-140316-20cb1fe5`；adopt 提交 | publish doctor=PASS；中央仓库 adopt；全量 723/0 |

完成总结：三方共用的 SUPMODE 续跑 hook 可由 `idevstd hooks install` 安装与核对；分卷计划只批准主计划并由校验器跟进子计划；plan-contract 有修订判定表。1.3.0 发布、stable、工作区升级与公开仓库 push 由后续主机 job 完成。剩余：suga 多命令 hook（suga-5xmf）；各工作区实际安装 hook 由用户决定；GitHub Release 未授权。
