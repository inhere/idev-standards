# Pre-SUPMODE Preparation 合同

Preparation 只在 `current_explicit_preparation_request == true` 时启动；计划批准、execution request、历史 Readiness 或 Agent 自行判断都不能替代该触发条件。

每个 action 必须由 action registry 固定 class、provider 和 `RUN | ITEM | LIFECYCLE | NO_ACTION_AUTHORITY_REQUIRED`。只有 registry 分类为 `OBSERVATION` 的 action 才能使用 `NO_ACTION_AUTHORITY_REQUIRED`；其余 action 的 authority receipt 必须 exact-cover。run authority、item authority、lifecycle authority相互独立。

single/multi-use authority 的消费只写 RUN_LEDGER CAS；成功消费与 `ITEM_ATTEMPT_PREPARED` 是同一 authoritative event。provider-owned single-use authority稳定返回 `EXTERNAL_AUTHORITY_CONSUMPTION_UNSUPPORTED`，但只读 observation、attestation 和 wait仍可继续。

外部结果先 reconciliation，再判断 drift、deadline 或 retry budget。决策只允许 `WAIT | REPLAN | FAIL`；`UNKNOWN` side effect不得自动重派。Readiness 只在全部 required Preparation items READY 且 receipt exact-cover时产生；PREP-06不包含 execution request或preflight。

进入 SUPMODE 的顺序固定为：PREP-06 READY → Readiness record存在 → freshness PASS → 当前 execution request → preflight PASS。preflight按 plan candidate、run ID、record ID/revision exact reference验证既有 preparation/readiness/authority，不补做 Preparation、不消费 action authority。
