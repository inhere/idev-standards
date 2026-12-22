# 编排合同

- 协调者应专注于顺序、Gate、范围、证据和集成决策。
- 仅在 Agent 能力可用且允许委派时，委派边界明确、依赖已就绪的工作。为每个工作者明确文件或职责所有权、输入、验收标准和验证方式。
- 告知工作者代码库由多人共享，必须保留无关改动并适配并发变化。
- 不得向独立验证任务泄露预期答案；应提供原始产物和合同标准。
- 独立任务可并行；共享文件、状态、迁移、环境或批准 Gate 的任务必须串行。
- 工作者报告完成只是一项声明；关闭阶段前必须验证必需产物和集成证据，并按 SR1433 复核。
- 使用 Loader 返回的中央平台能力 reference 选择 Agent/模型能力；不得在此复制容易漂移的模型列表。
- 不得利用编排扩大授权。子 Agent 继承相同范围和安全边界。
- worker 只能消费已由 action registry 和 RUN_LEDGER CAS 固定的 item authority；run authority不自动覆盖 item、lifecycle 或 provider-owned authority。
- worker 普通阻断先提交 evidence 给 Supervisor；只有 Supervisor确认设计、scope、approval、lifecycle 或安全 Gate无法自治收口时，才进入 Human Gate。

## 执行方式选择

- 多阶段计划优先推荐 `SUPERVISED_DELEGATION`：Supervisor 将边界清晰的 task 派发给具备干净上下文的 Worker/子 Agent 逐任务隔离执行；完成后由 Supervisor 独立黑盒核验并原子提交，天然规避长会话上下文退化。
- `DIRECT_CONTINUOUS` 与续跑 hook 是单会话连续执行的可选路径；不强制派发子 Agent，也不强制安装续跑 hook。
- 方式仍由用户在首次 task 执行前明确选择并写入 `execution_mode`；推荐不替代用户选择，用户未选择时停止在 Human Gate。

## Hook 与 runner 续跑边界

- 续跑 hook 仅作为单会话连续执行（`DIRECT_CONTINUOUS`）的可选路径；未安装 hook 不改变计划范围、验证或授权边界。
- Codex/Claude adapter 只消费中央 continuation-check 结果；不得在 adapter 内复制计划解析、依赖计算或授权规则。
- `CONTINUE_REMINDER` 必须包含 `reason_code`、唯一下一项、state 文件和恢复动作。runner 收到后重新读取最新 state、计划和 SUPMODE，确认仍为 `CONTINUE` 才开启下一轮。
- reminder 不是任务授权、owner 授权或外部 action 授权；下一轮仍由 Supervisor 先认领并派发 worker。
- runner 必须丢弃过期 reminder，防止同一 task 重复派发；状态漂移、损坏或认领冲突先进入恢复对账。
- `blocked`、`waiting_for_user`、`in_flight_tasks`、`all_tasks_complete` 和 `FAILED_TERMINAL` 是允许停止或等待的状态，不得被 watchdog 强行唤醒。
- 每轮续跑、停止和偏离均写入 decision/deviation log；日志记录不改变原有 approval、lifecycle 或 scope 边界。
