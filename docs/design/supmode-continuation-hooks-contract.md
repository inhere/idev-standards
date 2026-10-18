# SUPMODE Continuation Contract

> 关联设计：[2026-09-12-supmode-continuation-hooks-design.md](../2026-09-12-supmode-continuation-hooks-design.md)
> 状态：Draft 0.3

## 目的

定义 Codex 和 Claude 共享的 durable 状态、检查结果和外层 runner 消费协议。本文档是设计子文档，不是客户端 hook 实现说明。

## 状态字段

| 字段 | 类型 | 必需 | 语义 |
|---|---|---:|---|
| `schema_version` | string | 是 | 状态合同版本 |
| `active` | boolean | 是 | 是否存在活动 SUPMODE |
| `status` | `running\|blocked\|complete\|failed_terminal` | 是 | 当前运行状态 |
| `execution_request` | string | 是 | 当前实施请求，持续实施使用 `CONTINUE_UNTIL_PLAN_COMPLETE` |
| `execution_mode` | enum | 是 | `SUPERVISED_DELEGATION` 或 `DIRECT_CONTINUOUS`；启动前必须由用户选择 |
| `next_task_id` | string/null | 是 | Supervisor 选出的唯一下一项 |
| `completed_tasks` | string[] | 是 | 已验收任务 |
| `in_flight_tasks` | string[] | 是 | 已派发未验收任务 |
| `blocked` | boolean | 是 | 是否存在真实阻断 |
| `waiting_for_user` | boolean | 是 | 是否等待用户决策 |
| `all_tasks_complete` | boolean | 是 | 是否已完成全部计划 task |
| `last_task` | object | 否 | 最近 task 的验收、progress 和 commit 证据 |

## Decision

检查顺序固定为：状态无效 → 非活动/非持续请求 → blocked/waiting → failed_terminal → all complete → in-flight → 最近 task 关闭证据 → next task。只有最后一种情况返回 `CONTINUE`。`status=blocked|complete|failed_terminal` 与对应布尔标记等价，取先命中者。

```json
{
  "decision": "CONTINUE",
  "reason_code": "NEXT_TASK_AVAILABLE",
  "execution_mode": "SUPERVISED_DELEGATION",
  "next_task_id": "P2-T2",
  "resume_action": "READ_STATE_AND_DISPATCH_NEXT_TASK"
}
```

检查器合法停止 reason code：`NO_ACTIVE_SUPMODE`、`EXECUTION_REQUEST_MISSING`、`INVALID_STATE`、`BLOCKED`、`WAITING_FOR_USER`、`FAILED_TERMINAL`、`ALL_TASKS_COMPLETE`、`IN_FLIGHT_TASKS`、`LAST_TASK_NOT_CLOSED`。适配器/runner 附加的停止码：`COOLDOWN`、`MAX_CONTINUATIONS`、`STALE_REMINDER`、`INVALID_REMINDER`。上表所有“必需”字段缺失或类型错误一律返回 `INVALID_STATE`，不得以默认值推断可继续。

## Runner 消费协议

收到 `CONTINUE_REMINDER` 后，runner 必须重新读取 state、主计划和 SUPMODE 文档，检查 state revision/更新时间及 task 认领状态；只有仍然满足 `CONTINUE` 才启动下一轮 Supervisor。提醒过期或状态变化时，以最新状态为准，不得直接派发。

runner 应记录 reminder 消费结果、设置 cooldown 和最大连续轮次；达到上限后进入 `FAILED_TERMINAL` 或 Human Gate，并保留证据。

## 兼容性

Claude 默认状态路径为 `.claude/supmode/state.json`，Codex 默认路径为 `.codex/supmode/state.json`，均只由 `IDEV_SUPMODE_STATE_FILE` 覆盖；cooldown 文件由 `IDEV_SUPMODE_COOLDOWN_FILE` 覆盖。Claude adapter 在 Stop 事件输入 `stop_hook_active=true` 时直接放行，避免同轮重复阻止。旧状态只要缺少新字段，必须 fail closed 或由显式迁移步骤补齐，不得静默推断“可继续”。两种模式都必须逐 task 验收、回写状态/进度并记录 commit；仅 SUPERVISED_DELEGATION 强制要求派发子 Agent。

## 验收矩阵

| 场景 | 预期 |
|---|---|
| 有 next task、无 in-flight、无阻断 | `CONTINUE/NEXT_TASK_AVAILABLE` |
| 有 in-flight task | `STOP/IN_FLIGHT_TASKS` |
| blocked 或 waitingForUser | 对应 `STOP`，不唤醒 |
| 全部完成 | `STOP/ALL_TASKS_COMPLETE` |
| 状态损坏/缺字段 | `STOP/INVALID_STATE` |
| 同一 next task 高频触发 | cooldown 抑制重复提醒 |
| reminder 后状态改变 | runner 重新对账，不使用旧 reminder |
| 缺失/非法 execution_mode | STOP/INVALID_STATE，等待用户选择 |

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.3 | 2026-09-15 | Claude | 必需字段缺失一律 INVALID_STATE；补全 status 枚举映射、reason code 全集、环境变量与 stop_hook_active 约定 |
| 0.2 | 2026-09-13 | Codex | 增加两种执行方式选择和验证纪律 |
| 0.1 | 2026-09-12 | Codex | 初稿：状态、decision、runner 消费和兼容字段 |