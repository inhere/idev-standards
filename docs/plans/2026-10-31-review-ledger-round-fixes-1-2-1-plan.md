<!-- template_id: plan; template_version: 1.3.0 -->
# 评审 ledger 轮次缺口修复（1.2.1 补丁） 实施计划

> 状态：Draft 0.1 / 已批准执行（2026-10-31 用户经 web：“批准 1.2.1 计划”；确认 D2 方案 a+b，授权 A1–A2 与 F1–F4 含公开仓库 push）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-10-31 | Claude | 初稿 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 目标与完成定义

修复 1.2.0 下两轴 Full subject 评审 ledger 的两个无合法表达的状态，发布补丁版 1.2.1：

- G1 进行中 ledger：第 1 轮 `BLOCKED` 后按合同“每轮随该轮提交”的 ledger（`required_rounds=[1]`，status `IN_REVIEW|BLOCKED`）当前必然报 `REVIEW_ROUND_COVERAGE_GAP`；schema 本身允许 `minItems: 1`。
- G2 PASS 后纠正：最后一轮两轴 PASS 但带有批准前必须修正的 `CORE_CORRECTIVE`（E6 起结构违规即属此类）时，修正后的修订既不能作为新一轮进入 ledger（`REVIEW_BLOCKING_CLOSURE_NOT_REQUIRED`），也没有披露路径，ledger candidate 停在旧 revision。

完成定义：G1、G2 各有通过与拒绝的 fixture；合同写明两种路径；1.2.1 发布为 stable，已登记工作区全部 OK 在 1.2.1。

## 范围、排除项与授权

- 范围：`review-candidate-loop.md`、`planning-core-rigorous.md`、`review-contract.md` 的相关段落；`validate_document.py` 的轮次检查；对应测试与 fixture；1.2.1 发版。
- 排除：schema 不变（2.0.0/2.1.0 定义保持不可变，现有 `test_review_ledger_2_0_schema_definitions_remain_immutable` 继续成立）；`CORE_BLOCKING` 的 3～8 轮规则不变；不改 disposition 枚举。
- 授权：批准本计划即按 AGENTS.md「Release 一次性授权」执行 F1–F4；公开仓库 `inhere/idev-standards` 的 push 一并授权（main 与 tag `v1.2.1`）。任一阶段返回 `RELEASE_*`、身份不符或需偏离流程时停止报告。用户在终端时主机 job 不走 web 审批。
- `host_or_non_offline_action=REQUIRED`（波次 F）

## 输入与批准证据

- 来源：另一会话 2026-10-31 两次反馈（suga rewind/fork 设计第 1 轮 BLOCKED；rewind/fork 计划 r3 PASS 后 r4–r8 收口 CORE_CORRECTIVE）。
- 用户 2026-10-31：“做 1.2.1 补丁版，你建议哪种”。方案选择（D2）随本计划批准确认。

## 设计决定

- D1（G1）：`len(required_rounds) < 2` 只在 ledger `status == PASS` 时报 `REVIEW_ROUND_COVERAGE_GAP`；“从 1 连续编号”的检查对所有 status 保留。PASS 仍须至少一轮 confirmation。
- D2（G2，建议方案 a+b）：
  - b：最后一轮两轴全 PASS、无开放 `CORE_BLOCKING`、且含 `CORE_CORRECTIVE` finding 时，允许恰好一轮“纠正确认轮”（post-PASS corrective confirmation）：candidate 必须变化，只评审 changed/dependent scope（沿用第 2 轮起的 diff 读取规则）。validator 对 `round >= 3` 且上一轮无 blocker 的情况，仅当上一轮全 PASS 且含 `CORE_CORRECTIVE`、并且上一轮本身不是纠正确认轮时放行；纠正确认轮之后不得再有轮次。
  - a：纠正确认轮仍有 `CORE_CORRECTIVE`，或选择不做确认轮时，之后的修订为“未复核修订”；人工 Gate 按 `planning-core-rigorous.md` 现有 `REVIEW_LIMIT_REACHED` 的披露格式列出最后已评审 revision 与每个未复核修订摘要，用户选择按最后已评审 revision 批准或点名接受未复核修订。
  - 纠正确认轮中出现新的 `CORE_BLOCKING` 时回到 blocking closure 规则（受 8 轮上限约束）。
- D3：不新增 schema 字段；纠正确认轮由上一轮 receipt 中的 finding disposition 推导，不需要标记。

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | ledger 轮次判定 | `validate_document.py` 轮次与 blocker 检查、`git_candidate_revision.py` | 是 | 原位扩展现有轮次检查 | DIRECT_REUSE | none | 无 |

### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NONE | none | none | none | none | none | none | none | none |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| NONE | none | none |

## 前置检查与 fail-closed 条件

- 公开仓库工作树干净、与 `origin/main` 同步；全量测试基线 668/0。
- 两个反馈场景先写成失败 fixture（修复前在 1.2.0 下复现原错误码），修复后转为通过。

## 波次与依赖

| 波次 | 任务 | 依赖 |
|---|---|---|
| A | A1 合同与 validator、A2 测试 | — |
| F | F1 prepare/tag/构建 → F2 publish/adopt/refresh-cache/promote-stable → F3 安装 idevstd → F4 `upgrade --all` 与 push | A |

## 任务

### A1 合同与 validator

- 文件: `plugins/inhere-dev-standards/skills/inhere-doc-workflow/scripts/validate_document.py`、`references/review-candidate-loop.md`、`references/planning-core-rigorous.md`、`references/review-contract.md`
- 动作: 按 D1–D3 修改轮次检查；三份合同各补一两句（进行中 ledger 每轮提交；纠正确认轮的条件与上限；未复核修订披露路径扩展到 PASS 后纠正）。
- 验证: `python3 scripts/run_tests.py` 全绿；`validate_project` PASS；私有词扫描无命中。
- 完成标准: 合同措辞与 validator 行为一致，无第二真源。
- 依赖: —

### A2 fixture 与测试

- 文件: `plugins/inhere-dev-standards/scripts/tests/test_planning_reliability.py` 及其 ledger 构造辅助
- 动作: 新增用例：G1 第 1 轮 BLOCKED/IN_REVIEW 单轮 ledger 通过；单轮 PASS 仍拒绝；G2 r2 PASS+CORRECTIVE → r3 纠正确认轮通过；r3 之后再加 r4 拒绝；上一轮无 CORRECTIVE 时 r3 仍拒绝；r3 candidate 未变拒绝。
- 验证: 新用例在 A1 之前失败、之后通过。
- 完成标准: 六个用例全部覆盖。
- 依赖: A1

### F1–F4 发布与迁移（按 Release 一次性授权）

| 任务 | 动作 | 验证 |
|---|---|---|
| F1 | `release_flow prepare --version 1.2.1 --apply --commit`、`tag --apply`；`cmd/idevstd/VERSION` 0.5.2 并构建三平台 idevstd（内嵌 1.2.1） | 扫描无命中、全绿 |
| F2 | 主机 publish 1.2.1；中央仓库 adopt；refresh-cache；promote-stable | 各阶段 APPLIED、doctor PASS |
| F3 | 安装 idevstd 0.5.2 到主机 Windows 与 Linux 环境 | `idevstd version` 显示 0.5.2 embedded=1.2.1 |
| F4 | 主机 `upgrade --all --yes --commit`；push 公开仓库 main 与 tag `v1.2.1` | `idevstd workspaces` 全部 OK 在 1.2.1；远端 refs 与本地一致 |

## 回滚与恢复

未 publish 前可放弃本地提交；已发布 runtime 保留不覆盖；工作区可恢复到 1.2.0 pin。回滚需重新取得授权。

## 人工 Gate

1. 本计划批准：确认 D2 方案（a+b），授权 A1–A2 本地提交与 F1–F4（含公开仓库 push）。

## 可追溯性

| 需求 | 任务 | 验证 |
|---|---|---|
| G1、D1 | A1、A2 | 单轮 ledger 用例 |
| G2、D2、D3 | A1、A2 | 纠正确认轮用例 |
| 发版 | F1–F4 | `idevstd workspaces`、远端 refs |

## 完成 Gate 与剩余工作

F4 完成后写完成总结（≤6 行）并通知提出反馈的会话两条路径的最终写法。剩余：GitHub Release（未授权）。

## 进度

| 任务 | 提交 | 结果 |
|---|---|---|
| A1 | `d1ffa8d` | 单轮进行中 ledger 只在 PASS 时要求 ≥2 轮；PASS+`CORE_CORRECTIVE` 后允许唯一一轮纠正确认轮，新增 `REVIEW_CORRECTIVE_CONFIRMATION_CANDIDATE_UNCHANGED`；三份合同补句 |
| A2 | `a9c20e7`、`e2837e2` | 7 个用例；合同正文变化带来的 rule-pack golden digest 更新 |
| F1 | `a9ff190`→撤回 `2404f02`、`690f3da`、`cbc1ba5`、`cc00022` | 首次 prepare 把恰好等于 1.2.0 的模板版本一并改为 1.2.1；经用户授权（“按 B 做，继续发版”）撤回并修 release_flow：模板版本面不随插件版本改值、不改定位正则；重做 prepare 16 处版本面；tag `v1.2.1` → `cbc1ba5`；idevstd 0.5.2 |
| F2 | `b6fcbc1`；job `job-20261101-114610-a1eb8d6e` | publish doctor=PASS；中央仓库 adopt；全量 676 项 0 失败 |
| F2–F4 | job `job-20261101-115717-d360714c` | refresh-cache codex 与 shims VERIFIED；stable 1.2.0 → 1.2.1；主机与 Linux 环境 idevstd 0.5.2；`upgrade --all` 6 个工作区 UPGRADED、`idevstd workspaces` 全部 OK 在 1.2.1；公开仓库 main 与 tag `v1.2.1` 已推送（job 因脚本把 git 的 stderr 当错误而报 exit=1，`ls-remote` 核对远端与本地一致） |

完成总结：单轮进行中 ledger 与 PASS 后的唯一纠正确认轮有了合法表达，未确认的纠正修订按“未复核修订”披露；release_flow 不再因数值巧合改模板版本。1.2.1 已发布为 stable，6 个工作区全部升级，公开仓库已推送。未完成：GitHub Release（未授权）。
