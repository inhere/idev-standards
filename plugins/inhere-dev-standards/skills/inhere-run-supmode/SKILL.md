---
name: inhere-run-supmode
description: 在有效 IDEV-STD 工作区绑定下，以 fail-closed 前置检查、Agent 编排、决策与偏差日志、逐阶段指纹验证、阻断处理、恢复检查点和完成证据，监督执行已批准的多阶段实施计划。仅当用户当前请求明确要求实施、执行、跑完计划、启动 SUPMODE 或进入监督执行，使 current_explicit_execution_request 为 true 时使用；不得仅因计划存在或已批准而触发，未绑定工作区不得运行，也不得用于评审、总结、解释或查看计划。
---

# Inhere SUPMODE 监督执行

在当前明确授权下执行已锁定计划。唯一触发条件是：

```text
current_explicit_execution_request == true
```

计划已批准、可能使用子 Agent、需要阶段验证或上下文压力，都不是独立触发条件。

## 确认触发条件与授权

引用使触发条件成立的用户当前原话；若不存在，停止且不得实施。分别记录编辑、提交、推送、部署、数据库变更、外部消息和硬件操作授权，禁止从一项授权推导另一项授权。

运行 `$inhere-load-standards probe --require-bound`。只有 `BOUND` 才继续严格解析并
完整读取所有返回文件；`UNBOUND`、`WORKSPACE_NOT_BOUND` 或
`WORKSPACE_BINDING_BROKEN` 均必须停止，standalone 永远不适用于 SUPMODE。随后完整
读取 [gates.md](references/gates.md)、[orchestration-contract.md](references/orchestration-contract.md)、[deviation-policy.md](references/deviation-policy.md) 和 [recovery.md](references/recovery.md)。任何必需资源缺失都必须停止。

若计划包含 Pre-SUPMODE Preparation、Readiness、external wait 或 action authority，还必须完整读取 [preparation.md](references/preparation.md)。Preparation request 与 execution request 是两个独立触发条件，任何一个都不得推导另一个。

若计划包含 durable Supervisor、corrective、validation tier 或 completion report，还必须完整读取 [supervision.md](references/supervision.md) 与 [validation-evidence.md](references/validation-evidence.md)。

Completion report 的 Host guardrail 必须从 approved plan candidate 的唯一
`host_or_non_offline_action=NOT_APPLICABLE|REQUIRED` 声明派生；completion payload 不得覆盖该适用性。
`REQUIRED` 时保留 product/consumer 分层、首个失败层与稳定 retry class，并在 offline corrective 与最多一个
targeted successor 后对同类失败熔断为 `STOP`。retrospective 只在首次唯一 candidate `COMPLETE` transition
成功后询问一次；prior/不明/写入失败及 render/recovery/second-run/竞争者均不提示，未确认不写 review 或反馈。

## 通过前置检查

先读取会话已有授权（SR1412），不要把模板中的 denied 默认值当成用户限制。先用文档 validator
检查计划，再用 `idevstd script git_candidate_revision --git-root <repo> --subject-path <plan> --kind plan`
生成已提交 candidate。失败时读取 `diagnostics[].cause_code/repair_hint`；格式或身份错误局部修正后继续，
不猜 hash、不更改语义版本、不反复请求已有批准。只有真实边界缺失才停止依赖该边界的实施。

普通单 Agent 顺序执行只保留本 Skill 必要 preflight、progress、阶段验证与完成证据；没有 Preparation、
多 Agent 编排、provider single-use authority 或 durable Supervisor 要求时，不额外生成对应 registry/ledger。
一个现有 progress 载体可记录同阶段决定和恢复点，不为纯格式修正复制一套运行材料。

必须有具体实施计划及已记录的人工计划批准。在 `plan-checking.md` 中记录起始规范指纹、仓库/工作树状态、依赖、环境和外部前置条件。运行：

```text
idevstd script validate_preflight <plan-checking-path>
```

只有结果为 `PASS` 才能继续。缺少批准、范围未知、阻断依赖未解决、中央规范 dirty 或前置检查非 PASS 时，停止执行并生成 `blocker-report.md`。

## 分阶段执行

### 启动前选择执行方式

进入 SUPMODE 前必须让用户在以下两种方式中明确选择其一，并将选择写入 durable state 的
`execution_mode`（缺失或非法值必须 fail closed）。多阶段计划优先推荐 `SUPERVISED_DELEGATION`：

* `SUPERVISED_DELEGATION`（推荐）：主 Agent 作为 Supervisor，将边界清晰的 task 派发给具备
  干净上下文的 Worker/子 Agent 逐任务隔离执行；Supervisor 只负责派发、验收、进度回写和
  commit 记录，不得直接实现计划 task。完成后由 Supervisor 独立黑盒核验并原子提交，天然规避
  长会话上下文退化。
* `DIRECT_CONTINUOUS`：当前会话连续执行 task，不强制派发子 Agent；仍必须逐 task 验收、
  回写状态/进度、记录 commit，并在完成后选择唯一下一项。与续跑 hook 共同作为单会话连续执行
  的可选路径。

选择必须在首次 task 执行前完成；用户未选择时停止在 Human Gate，不得自行推断默认方式。
两种方式共用同一计划范围、授权边界、验证和合法停止条件。continuation-check 的结果必须
透传 `execution_mode`；监督派发动作仅适用于 `SUPERVISED_DELEGATION`。

### 连续推进与停止检查

SUPMODE 启动后，Supervisor 必须维护 durable continuation 状态，并在每个 task
完成验收、进度回写及 commit 记录后立即选择唯一 `next_task_id`，写入 `.idevstd/supmode/state.json`。
续跑 hook 是单会话连续执行（`DIRECT_CONTINUOUS`）的可选辅助路径，需要时用
`idevstd hooks install --agent <claude|codex|suga>` 安装（见 runbook「SUPMODE 续跑 hook」）。
`hooks install` 会改工作区配置（如 `.claude/settings.json`），属 SUPMODE 启动前的配置变更，须单独取得授权，不并入授权账本。
该状态和判定遵循
[continuation contract](references/continuation-hooks-contract.md)。

写入顺序：task 验收 → 进度回写与 commit → 用临时文件加 rename 一次性写入 `completed_tasks`、`next_task_id`、`last_task` → 结束本轮。
hook 用这三个字段的指纹判断是否推进，任一变化即算推进；先结束本轮、后写 state 会被判 `NO_PROGRESS` 而停止（详见契约「写入顺序」）。
Agent 准备结束当前轮时，Claude/Codex/suga adapter 可调用中央 continuation-check；
返回 `CONTINUE_REMINDER` 只表示仍有可执行工作，不构成新的任务、owner、路径或外部
action 授权。

收到 reminder 的外层 runner 必须重新读取 state、计划和本文件，核对 revision、
`completed_tasks`、`in_flight_tasks` 及任务认领状态后，才可启动下一轮 Supervisor。
过期或状态已变化的 reminder 必须丢弃。存在 worker 在途、`blocked`、
`waiting_for_user`、`all_tasks_complete`、状态无效或状态漂移时允许本轮停止；状态漂移
必须先进入恢复对账，不得从旧 checkpoint 直接续跑。除这些合法停止原因外，不得输出
“等待用户继续”来结束计划。

使用 [templates.json](templates.json)，在已加载计划/规则要求的工作区位置创建 plan-checking、decision-log、stage-result、blocker-report 和 completion-report 产物。不得把运行期产物存入本 Skill。

对每个依赖已就绪的阶段：

1. 重新解析规范，并要求与已记录指纹一致。
2. 仅在 Agent 可用且计划要求时委派边界明确的任务，并明确文件或职责所有权。
3. 保留无关工作，不允许并行工作者相互回退改动。
4. 执行计划规定的验证和完成标准。
5. 记录自动决策和所有偏差。
6. 编写阶段结果，并按要求更新权威任务跟踪器/计划状态。
7. 遇到阻断条件、授权边界、指纹变化或重大设计冲突时停止。

每次停止或偏离都要在 decision/deviation log 记录稳定 reason code、证据路径和下一
个精确动作；hook/runner 的提醒不得替代 Supervisor 的派发、验收、回写和提交职责。

不得扩大实施范围修复无关发现。不得在此创建初始设计或计划；此类工作必须路由到 `$inhere-doc-workflow` 并等待批准。

## 完成前黑盒核对（Verification Before Completion）

任何 task 或阶段标记完成前，必须基于本轮改动后刚运行的真实命令与输出作证（含失败修复后的
复跑）。禁止仅凭记忆、推理或修改前的历史结果宣称“已完成/已通过”；缺少本轮命令与输出时
不得标记完成。

## 恢复与完成

在安全边界使用 `$inhere-create-handoff` 保存简明恢复状态。遇到阻断时，编写包含证据、影响、已尝试安全替代方案和所需精确决策的阻断报告。不得把普通未完成标为成功。

面向用户的 BLOCKED/PAUSED/FAILED_TERMINAL 回复必须先给最多 6 行中断卡：状态、进度-已完成、进度-当前/已验证、进度-未完成、阻断-首个失败边界/影响、下一步-一个动作。详细 stderr、命令和报告仅引用路径或标识；需要用户决断时将最后一行写为“下一步=等待决断：…”。

仅在所有必需阶段和质量 Gate 通过后编写完成报告。报告必须包含计划覆盖、决策、偏差、验证证据、剩余工作、因授权限制未执行的动作，以及最终仓库/任务状态。技术结果永远不能绕过仍存在的人工计划 Gate。
