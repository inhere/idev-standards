# 恢复合同

只在一致性边界创建恢复点：风险阶段前、阶段结果后、压缩/clear 前或遇到阻断时。优先使用 `$inhere-create-handoff`，不得另造并行记忆格式。

恢复点必须标明已批准计划及 revision、当前阶段、已完成和待处理任务、规范指纹、仓库/工作树状态、决策/偏差、阻断项、下一项精确动作和证据链接。不得复制冗长的计划或设计正文。
面向用户的中断卡固定为最多 6 行：L1 状态；L2 进度-已完成；L3 进度-当前/已验证；L4 进度-未完成；L5 阻断-首个失败边界/影响；L6 下一步-一个动作。需要用户选择时复用 L6 的“等待决断：…”，不另增行；详细命令、stderr 和 artifact 只给路径/标识。

恢复时重新加载当前工作区规则，验证计划批准和指纹，检查实际仓库/任务状态，并与恢复点比较。不得假设过期 handoff 能证明当前状态；如状态存在实质差异，必须先停止并对账，再执行。

外部 action 恢复必须先 reconciliation；`UNKNOWN` side effect不得自动重派或借 replan 绕过。RUN_LEDGER revision/CAS、provider identity、receipt freshness 任一漂移都先停止当前 action。

durable run恢复还必须验证 event hash chain、terminal唯一性、corrective owner和 validation receipt trust inputs；任何一项漂移都不得从旧 checkpoint直接续跑。

## 连续实施恢复

持续实施运行必须同时保存 `active/status/execution_request`、唯一
`next_task_id`、`in_flight_tasks`、合法停止标记以及最近 task 的验收、进度回写和
commit 证据。`CONTINUE_REMINDER` 是可丢弃的恢复提示，不是授权；外层 runner 消费
前必须重新读取 state、计划和 SUPMODE，并以最新 revision 对账。若 reminder 对应的
task 已被认领、完成、阻断或计划 revision 已变化，直接丢弃 reminder 并生成新的恢复点。

只有 `NEXT_TASK_AVAILABLE` 且无在途、阻断、人工决策或完成标记时才可续派。状态文件
缺失、损坏、字段不完整、任务认领冲突或恢复证据漂移均 fail closed，进入
`BLOCKED`/Human Gate；不得通过 replan、重启 hook 或复用旧 checkpoint 绕过对账。
