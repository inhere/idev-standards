# SUPMODE Supervisor 合同

worker 的普通阻断先上报 Supervisor，不直接请求用户。Supervisor 依次选择：补齐 evidence、同一 owner 内机械修正、串行复核、outcome reconciliation，最后才是 Human Gate。

corrective card 的路径必须是 approved exact owner 子集，并 exact-preserve design、functional goal、budget、validation matrix、approval boundary 与 lifecycle boundary。需要新 path/owner、改变设计或扩大授权时，不生成 corrective；返回 `OWNER_EXPANSION_REQUIRED` 或对应 Human Gate。

run/event ledger 使用 revision CAS 和前一事件 hash 串成唯一链。恢复时先校验链和外部 outcome；terminal只允许 `COMPLETE | HUMAN_GATE | FAILED_TERMINAL`，terminal后不得追加工作事件。

completion 的 Host 止损在既有 `validation.host_guardrail` 中表达：先分别保留
product/consumer/aggregation/lifecycle-persistence 层结果，再按首个失败层、稳定错误码、producer
与 consumer identity 组成 retry class（不得包含 attempt ID）。无 agent-runnable offline focused signal
时只允许 `OFFLINE_CORRECTIVE`；offline corrective PASS 后最多一个 targeted successor，同类失败再次出现
必须 `STOP`，attempt ID 变化不得重置计数。consumer 复用 producer 私有 operation/scratch、typed bundle、
路径重写、sleep/poll 或重算 identity/hash 前必须有 approved capability proven gap，否则返回
`CAPABILITY_REUSE_UNPROVEN`/`CORE_BLOCKING`（评审类别 `AUTHORITY`，错误码不变）。

retrospective 只由 candidate-scoped、首次且唯一成功的 `COMPLETE` transition 触发一次。owner 只能是
SUPMODE completion 或 plan-closure progress；必须先证明 prior COMPLETE 不存在，再完成 CAS/唯一写入，
最后紧邻地询问用户是否需要总结。prior、状态不明、写入失败、render、recovery、second run 与竞争者均
不得提示；未获确认不得创建 review、IDEV-STD feedback、issue 或其他文件。

## 连续推进监督

Supervisor 是唯一的任务派发与验收者。每个 task 完成后必须按顺序完成验收、进度和
状态回写、commit 记录，再选择并派发唯一 `next_task_id`；不得因当前 Agent 轮次结束
而等待用户再次说“继续”。Hook 触发的 `CONTINUE_REMINDER` 仅提供恢复信号，不能让
worker 越过认领、依赖或 owner 检查直接执行下一项。

外层 runner 重新启动监督轮前，必须对账 continuation state 与计划 revision、任务
认领及 ledger CAS。`in_flight_tasks` 非空时等待 worker 结果；`blocked` 或
`waiting_for_user` 时形成中断卡并停止；全部任务完成时写入唯一 terminal。每次未按
上述顺序推进、重复派发、丢弃证据或误触发停止，都必须在 deviation log 记录原因码、
影响、纠正动作和证据链接；纪律记录不能被 hook 自动覆盖。

state 的写入顺序（先原子写入再结束本轮）见
[契约「写入顺序」](../../../../../docs/design/supmode-continuation-hooks-contract.md#写入顺序)。
