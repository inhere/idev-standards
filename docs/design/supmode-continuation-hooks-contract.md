# SUPMODE Continuation Contract

> 关联设计：[2026-11-12-continuation-hooks-split-plans-1-3-0-design.md](2026-11-12-continuation-hooks-split-plans-1-3-0-design.md)
> 状态：Draft 0.5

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

检查器合法停止 reason code：`NO_ACTIVE_SUPMODE`、`EXECUTION_REQUEST_MISSING`、`INVALID_STATE`、`BLOCKED`、`WAITING_FOR_USER`、`FAILED_TERMINAL`、`ALL_TASKS_COMPLETE`、`IN_FLIGHT_TASKS`、`LAST_TASK_NOT_CLOSED`。适配器/runner 附加的停止码：`NO_PROGRESS`、`COOLDOWN`、`MAX_CONTINUATIONS`、`STALE_REMINDER`、`INVALID_REMINDER`。上表所有“必需”字段缺失或类型错误一律返回 `INVALID_STATE`，不得以默认值推断可继续。

## Runner 消费协议

收到 `CONTINUE_REMINDER` 后，runner 必须重新读取 state、主计划和 SUPMODE 文档，检查 state revision/更新时间及 task 认领状态；只有仍然满足 `CONTINUE` 才启动下一轮 Supervisor。提醒过期或状态变化时，以最新状态为准，不得直接派发。

runner 应记录 reminder 消费结果、设置 cooldown 和最大连续轮次；达到上限后进入 `FAILED_TERMINAL` 或 Human Gate，并保留证据。

## Hook 适配器协议

入口 `idevstd script continuation_hook --agent <claude|codex|suga>`，读取 stdin 的 Stop 事件。判定顺序：非 Stop 事件 → 无 state → 检查器结果不是 `CONTINUE` → `NO_PROGRESS`（state 指纹与上次提醒相同，无论 `stop_hook_active`）→ `COOLDOWN`（`IDEV_SUPMODE_COOLDOWN_SEC`，默认 30）→ `MAX_CONTINUATIONS`（连续提醒次数；人工发起的轮次即 `stop_hook_active=false` 会重新计数，记录在 `IDEV_SUPMODE_COUNT_WINDOW_SEC`（默认 3600）后也会重新开始）。需要续跑时输出 `{"decision":"block","reason":…}` 并退出 0；其余路径一律静默退出 0，内部错误 fail open。`IDEV_SUPMODE_DEBUG=1` 把停止码写到 stderr。

## 写入顺序

Supervisor 在每个 task 完成后按固定顺序操作：

1. task 验收；
2. 进度回写与 commit；
3. 先写临时文件，再 rename 覆盖 state，一次性更新 `completed_tasks`、`next_task_id`、`last_task`；
4. 结束本轮。

hook 对 `next_task_id`、`completed_tasks`、`last_task` 三个字段（snake_case 与旧 camelCase 均识别）求 sha256 作为指纹，与上次提醒相同即 `NO_PROGRESS`；三者任一变化即算推进。先结束本轮、后写 state，hook 读到的仍是旧指纹，会被判 `NO_PROGRESS` 而停止。分多次写入三字段会让 hook 读到中间状态，因此用 rename 一次替换。

## 兼容性

状态文件默认 `<ws>/.idevstd/supmode/state.json`，Supervisor 只写该文件；`.claude/supmode/state.json` 与 `.codex/supmode/state.json` 仅作只读回退，保留到 1.4.0；`IDEV_SUPMODE_STATE_FILE` 可覆盖。续跑记录默认 `<ws>/.idevstd/supmode/continuation.json`（给定显式 state 文件时在其同目录），`IDEV_SUPMODE_COOLDOWN_FILE` 可覆盖。字段统一 snake_case；旧 camelCase 仍可读取，但检查结果带 `deprecated_casing: true`，2.0 移除。可选 state 字段 `max_continuations`（默认 8）。适配器不再因 `stop_hook_active=true` 直接放行，改由 `NO_PROGRESS` 与 `MAX_CONTINUATIONS` 约束同轮重复提醒。输出 `block` 且退出 0 才会让 Codex 续跑，退出 2 不续跑；`codex exec` 非交互模式不运行任何 hook，续跑只在交互会话生效。旧状态只要缺少新字段，必须 fail closed 或由显式迁移步骤补齐，不得静默推断“可继续”。两种模式都必须逐 task 验收、回写状态/进度并记录 commit；仅 SUPERVISED_DELEGATION 强制要求派发子 Agent。

## 验收矩阵

| 场景 | 预期 |
|---|---|
| 有 next task、无 in-flight、无阻断 | `CONTINUE/NEXT_TASK_AVAILABLE` |
| 有 in-flight task | `STOP/IN_FLIGHT_TASKS` |
| blocked 或 waiting_for_user | 对应 `STOP`，不唤醒 |
| 全部完成 | `STOP/ALL_TASKS_COMPLETE` |
| 状态损坏/缺字段 | `STOP/INVALID_STATE` |
| 同一 next task 高频触发 | cooldown 抑制重复提醒 |
| state 指纹与上次提醒相同（无论 `stop_hook_active`） | 静默放行，`NO_PROGRESS` |
| 人工发起的轮次（`stop_hook_active=false`） | 连续提醒计数重新开始 |
| 非 Stop 事件 | 静默放行，不读 state |
| reminder 后状态改变 | runner 重新对账，不使用旧 reminder |
| 缺失/非法 execution_mode | STOP/INVALID_STATE，等待用户选择 |

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.5 | 2026-11-12 | Claude | 新增「写入顺序」：先原子写 state 再结束本轮，指纹字段说明 |
| 0.4 | 2026-11-12 | Claude | 统一 state/cooldown 路径；新增 Hook 适配器协议与 `NO_PROGRESS`；修正失效链接、exit-2 与 `stop_hook_active` 说明 |
| 0.3 | 2026-09-15 | Claude | 必需字段缺失一律 INVALID_STATE；补全 status 枚举映射、reason code 全集、环境变量与 stop_hook_active 约定 |
| 0.2 | 2026-09-13 | Codex | 增加两种执行方式选择和验证纪律 |
| 0.1 | 2026-09-12 | Codex | 初稿：状态、decision、runner 消费和兼容字段 |