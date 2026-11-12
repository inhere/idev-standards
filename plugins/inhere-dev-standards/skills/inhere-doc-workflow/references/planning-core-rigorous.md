# 严谨规划核心合同

本文件是 `RIGOROUS` 文档思考、Delivery Track 和 Validator 路由的单一 Skill 级真源。实施计划、
计划审核和问题修复只能使用本模式；Core Rules、Router、模板和类型合同只保留短入口。

## 开始严谨文档工作

调用 `planning_reliability.begin_document_work(request)`，公开声明 `thinking_mode=RIGOROUS`、
`core_objective`、`allowed_scope`、`non_goals`、`expansion_policy=DEFER_OR_REQUEST`、review budget
和停止条件。声明用于冻结可见范围，不要求或记录隐藏推理。

严谨型默认最多 8 轮：第 1 轮 discovery；第 2 轮 confirmation，没有 `CORE_BLOCKING` 即停止；
第 3～8 轮仅在上一轮仍有开放 `CORE_BLOCKING` 时进行（最多 6 轮 blocking closure）。第 8 轮仍有
blocker 返回 `REVIEW_LIMIT_REACHED`。例外：第 2 轮（或 blocking closure 末轮）全 PASS 但含 `CORE_CORRECTIVE`
且已修订时，可增加唯一一轮纠正确认轮（candidate 须变化，不连续）。以上适用于 2.1.0 及更早 schema 的 ledger。

ledger 2.2.0 起：第 1 轮全 PASS 且无 `CORE_BLOCKING` 时 1 轮即可 PASS；第 2 轮起每开一轮都须对应上一轮
仍开放的 `CORE_BLOCKING`；纠正确认轮只在上一轮全 PASS 且含 reviewer 标 `user_visible_effect: true` 的
`CORE_CORRECTIVE`（纠正改变用户可见结果或外部接口）时允许，不需要批准。第 2 轮或之后某轮结束仍有
`CORE_BLOCKING` 时不得自动进入下一轮，作者先给用户清单：每个开放 `CORE_BLOCKING` 的 ID 与一句话场景、
再评一轮能防住什么、仪式成本（`validate_document.py --companion` 输出的 `ceremony`：轮数、报告行数、
被评文档行数；2.2.0 ledger 的输出另带 `warnings`，不影响 `ok`）。用户三选一：①再评一轮，每次批准只放行
一轮，原话或可核对引用写入 ledger `continuation_approvals: [{round, evidence}]`，第 k 轮（k≥3）缺
`round = k` 的批准报 `REVIEW_CONTINUATION_APPROVAL_MISSING`，实施评审同样适用，纠正确认轮不需要；
②scope-reset（见 Review Candidate Loop）：新建 ledger 从第 1 轮计，其第 3 轮起照常取得批准；
③接受风险：ledger `status` 置 `RISK_ACCEPTED` 并带 `risk_acceptance: {evidence, accepted_blocker_ids}`，
`evidence` 为用户原话或可核对引用，`accepted_blocker_ids` 非空且恰好等于 `open_core_blockers`，
最新一轮须 ≥2（违反报 `REVIEW_RISK_ACCEPTANCE_INVALID`），处于该状态时豁免 `REVIEW_LIMIT_REACHED`。
`RISK_ACCEPTED` 下游视同“可进入规划”，不视同 `PASS`，要求 `REVIEW_PASS` 处不接受它。

返回 `REVIEW_LIMIT_REACHED` 后停止评审，之后的修订为“未复核修订”；PASS 后的纠正修订若未做纠正确认轮，
或确认轮仍有 `CORE_CORRECTIVE`，同样按“未复核修订”披露。Gate 须披露最后一轮仍开放的
`CORE_BLOCKING` ID 与未复核修订摘要；用户只能：①按最后已评审 revision 批准；②点名接受未复核
修订并批准其 revision；③scope-reset（见 Review Candidate Loop）。ledger 2.2.0 下选项①对应 `RISK_ACCEPTED`：
设计评审 ledger 处于该状态时，计划须在“风险”一节逐项引用被接受的 ID 并给出处理方式（转为任务或明确
接受），由人工计划 Gate 核对；计划评审 ledger 处于该状态时，实施批准须逐项引用被接受的 ID（均为规则要求，
plan 校验读不到 ledger，不做机器检查）。计划批准请求须列出上述仪式成本数字。

scope freeze 后，新增 Module、Skill、外部协议、部署、数据库、硬件或生命周期动作只有在直接
追溯到核心验收、安全、授权或可执行唯一性时才能进入当前候选；否则记录为 deferred，或请求
用户扩围。

## Delivery Track

调用 `classify_delivery_track(request)`。任何风险、规模或影响面为 unknown 时返回 Full，不得猜测
Quick/Lite。

- Quick：业务逻辑文件 `<=3` 且业务逻辑行 `<=100`，并且不改变外部 Interface、schema、状态机、
  数据、安全、审批、部署、硬件或共享协议；不创建 design/plan，但保留目标、原因、文件、focused
  validation 和授权边界。
- Lite：方向明确且不触发 Full 风险；业务逻辑文件 `>5`、业务逻辑行 `>200` 或简单移动
  `moved_paths >5` 时需要正式 plan，否则使用结构化 Lite brief。
- Full：改变跨 Module/外部 Interface、schema、状态机、数据/安全/审批/部署/硬件、影响两个以上
  项目、需要人类核心选择、实现歧义无法由 Lite package 消除，或用户明确要求完整 design/plan。
  Full 需要 design、plan、独立 review（轮数按上节：2.1.0 及更早至少两轮，2.2.0 第 1 轮全 PASS 即可止）
  和人工计划批准。

Delivery Track 之上按 `SR1409` 评估治理暴露度：候选同时满足未投产且无生产用户/生产数据、
错误可通过重建或回滚廉价恢复、不含 Secret/部署/放量等出机器动作时为低暴露度。低暴露度（含满足
SR1409 条件的内部等价重构）的 Full 仍需要 design、plan 与人工计划批准，但评审封顶为一轮合并轴评审，不创建 review ledger、
candidate commit 定位或两轴独立评审；暴露度 unknown 时按高暴露处理。低暴露度与高暴露之间还有本机工具档：
设计须写“暴露度：本机工具档”并逐条给出 SR1409 要求的正向事实；该档一轮合并轴评审、不建 ledger，该轮有
`CORE_BLOCKING` 时修订后再做一轮闭合确认，确认轮仍有阻断项时交用户决定（决定记在设计或计划文档的修订
记录并在 Gate 披露）；design、plan 与人工计划 Gate 保留，改变安全边界的候选不入该档。

Delivery Track 与 `SR1204` scope confirmation 正交：业务逻辑文件 `>3` 或业务逻辑行 `>100` 仍需
实施前范围确认，即使 classifier 返回 Lite。实现发现规模、风险或授权变化时，在下一次 mutation
前重新分类；实施中的 path/symbol 发现由 [implementation-discovery.md](implementation-discovery.md)
分类。

`SR1137` 的既有 Gate 是新 classifier 的兼容下界，不因 Delivery Track 而失效；新合同可以更严格，
但不能让超过 5 个业务逻辑文件、超过 300 行业务逻辑或超过 5 个简单移动路径的变更绕过正式
plan 和人工计划 Gate。

```json semantic-contract
{"business_logic_gate":{"combine":"any","file_count":{"operator":">","value":5},"logic_line_count":{"operator":">","value":300},"outcome":{"ask_design":true,"human_approval_before_implementation":true,"plan_required":true}},"contract_id":"SR1137","role":"skill-detail","simple_move_gate":{"condition":{"file_count":{"operator":">","value":5},"logical_complexity":"simple-move-only"},"outcome":{"design_required":false,"human_approval_before_implementation":true,"plan_required":true}}}
```

## Validator

Git-native versioned artifact 使用 `validate_document.py --companion <artifact.json>` 进入当前 schema
2.0.0/2.1.0/2.2.0 strict validator。v1 artifact 只由其批准的 historical runtime 只读处理；当前 runtime
对 v1 返回 `LEGACY_RUNTIME_REQUIRED`。人类 Markdown 使用 `--kind`，模板 bundle 使用
`--check-bundle`；versioned JSON 不是位置参数输入。

```text
python scripts/validate_document.py --companion <artifact.json>
python scripts/validate_document.py --kind <design|plan|review|runbook> <document.md>
python scripts/validate_document.py --check-bundle
```

适用层级的 schema、Markdown 或 bundle 验证任一失败，都不能声明文档工作流完成。Validator 验证
结构与合同，不得重新建立普通 design/plan/review 的通用 hash identity。
