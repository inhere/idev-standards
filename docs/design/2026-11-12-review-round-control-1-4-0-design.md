<!-- template_id: design; template_version: 1.2.0 -->
# 设计与计划评审轮数控制（1.4.0） 设计

> 状态：Draft 0.3 / 已批准（2026-11-12 用户：“批准 1.4.0 设计 0.3”；设计批准只授权进入规划，不授权实施。0.1 于 2026-11-12 经用户批准：“批准 1.4.0 设计，Q1–Q4 按建议”；0.2 按第 1 轮评审修订，第 2 轮闭合确认 PASS；0.3 为第 2 轮纠正项的未复核修订；D6、RISK_ACCEPTED 与 scope-reset 有语义变化，需重新批准）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.3 | 2026-11-12 | Claude | 未复核修订（第 2 轮纠正项）：scope-reset 新建 ledger（R2-01）；计划评审的 RISK_ACCEPTED 由实施批准逐项引用（R2-02）；`accepted_blocker_ids` 非空（R2-03）；D4 公开 release 须附事实记录、本机工具档的 D3 批准记录位置（R2-04）；实施评审适用 D3（R2-05） |
| 0.2 | 2026-11-12 | Claude | 第 1 轮评审：D6 改为每轮 2 个提交（R1-01）；补 RISK_ACCEPTED 规格（R1-02）；2.2.0 继承 2.1.0 全部检查（R1-03）；D3 触发条件（R1-04）；`user_visible_effect` 落点（R1-05）；D5 输出通道（R1-06）；D4 判定改为正向事实、回放更正（R1-07）；范围补全（R1-08）；事实更正（R1-09）；代码组织（R1-10） |
| 0.1 | 2026-11-12 | Claude | 初稿 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 背景与目标

一个个人工具仓库在 2026-11-11 至 11-12 的 86 个提交里，有 67 个是 docs 或 tracker。两个功能（安全配置键、多命令 hook）的设计与计划合计评了 16 轮，文档约 1200 行，实际代码约 2500 行。用户原话：“设计、计划文档的治理流程过重了，git log 60%都是docs，hooks的功能很难吗？”该仓库的会话转来 6 条改进建议（issue `my-tools-kn3g`）。

目标：在不削弱真正阻断项（安全、数据、越权、核心功能缺失）的前提下，让评审轮数可预期、由用户掌控，并让仪式成本可见。

## 名词

- 纠正确认轮：全部轴 PASS 但带 `CORE_CORRECTIVE` 的一轮之后，为确认纠正而再开的一轮（1.2.1 引入）。
- 本机工具档：SR1409 新增的中间暴露档，见 D4。
- 仪式成本：评审轮数、评审报告行数相对于被评文档的体量。

## 范围与非目标

- 范围（规则文字，均在 `plugins/inhere-dev-standards/` 下）：
  - `skills/inhere-doc-workflow/references/review-candidate-loop.md`：2 轮下限与纠正确认轮（约 33–35 行）、“可执行唯一性”（约 39 行）、报告随该轮提交（约 28 行）。
  - `skills/inhere-doc-workflow/references/review-contract.md`：`BUG` 定义（约 16 行）、第 3～8 轮例外（约 41 行）。
  - `skills/inhere-doc-workflow/references/planning-core-rigorous.md`：轮次说明（约 12–15 行）、Gate 选项（约 17–20 行）、Full 的“两轮独立 review”（约 38 行）、SR1409 摘要（约 40–43 行）。
  - `references/rules-ai-collaboration-detail.md`：SR1409。
- 范围（校验与 schema）：`skills/inhere-doc-workflow/scripts/validate_document.py` 的 review ledger 检查；`schemas/document-workflow-artifacts-v2.schema.json`；对应测试。
- 非目标：
  - 不改两轴独立评审本身，也不改 necessity proof 的五个字段；
  - 不改 8 轮上限；
  - 不提供 ledger 生成脚本（Q3）；
  - 不按计划估算的代码行数算比例（估算不可靠）；
  - `REVIEW_RECEIPT_COMMIT_ORDER` 不回溯到 2.1.0 ledger（观察一个版本后再定是否提供可选 lint）。

## 已确认事实与规范

逐轮统计四份 ledger（该仓库 `docs/review/` 下 2026-11-11 至 11-12 的四个主题），每格为“轴 A / 轴 B”的结论：

| 主题 | 轮数 | 第 1 轮 | 第 2 轮 | 第 3 轮 | 第 4 轮 | 第 5 轮 | 第 6 轮 |
|---|---|---|---|---|---|---|---|
| 安全配置键·设计 | 6 | 阻断/阻断 | 阻断/阻断 | PASS/阻断 | 阻断/PASS | PASS/PASS | PASS/PASS（纠正确认） |
| 安全配置键·计划 | 3 | 阻断/阻断 | PASS/PASS | PASS/PASS（纠正确认） | | | |
| 多命令 hook·设计 | 4 | PASS/阻断 | PASS/阻断 | PASS/PASS | PASS/PASS（纠正确认） | | |
| 多命令 hook·计划 | 3 | PASS/阻断 | PASS/PASS | PASS/PASS（纠正确认） | | | |

- 安全配置键设计的第 1–4 轮，每轮都新出一类 `CORE_BLOCKING`（第 1、2 轮两轴各报 1 个），都出现在上一轮新写的文字里。
- 四个主题都以一轮纠正确认收尾，合计多出 4 轮。
- 计划评审第 1 轮的阻断项多为 `[BUG]`，例如“打断侧无测试”“T2 反向验证……”，属于“实现细节或测试没写死”。
- `review-contract.md` 的 `BUG` 定义包含“实现不唯一”。
- SR1409 的低暴露档要求“未投产且无生产用户”。该仓库发过 tag，所以全部按 Full 两轴加 ledger 处理。
- 每轮的提交顺序始终是：报告提交 → ledger 提交 → 下一轮修订（candidate）提交，即每轮 3 个提交。
- 校验器现状：
  - PASS 至少需要 2 轮（`required_rounds`）。
  - 第 3 轮起，上一轮没有阻断项就报 `REVIEW_BLOCKING_CLOSURE_NOT_REQUIRED`。例外有两个：纠正确认轮，以及 `implementation_source` 的实施评审推进。
  - 第 8 轮仍有阻断项报 `REVIEW_LIMIT_REACHED`，与 status 无关。
  - receipt 的 `source_report_commit_oid` 必须是一个含该报告 blob 的提交（`ls-tree` 核对）。ledger 本身记录这个 oid，所以 ledger 不能与它引用的报告在同一个提交里。
  - `schema_version` 2.0.0 与 2.1.0 两种 ledger 并存，部分检查只对 2.1.0 生效（`scope_evidence` 投影、`implementation_source`）。
- 该仓库复用 ledger 生成脚本时，把旧轮 receipt 的 `source_report_commit_oid` 改指到了最新提交（已在该仓库修正）。

## 总体方案

六条建议对应六个决定。前四个是主体：D1 收紧开轮条件；D2 收紧阻断项认定；D3 在第 2 轮后交给用户决定；D4 给 SR1409 加本机工具档。D5、D6 是辅助：D5 让仪式成本可见；D6 减少提交数，并检查 receipt 提交顺序。

按上表回放（两个主题都涉及受保护配置或拒绝门，按 D4 仍走 Full）：

| 主题 | 原轮数 | 新规则下 |
|---|---|---|
| 安全配置键·设计 | 6 | 第 2 轮后仍有阻断 → D3 由用户决定 |
| 安全配置键·计划 | 3 | 2（无纠正确认轮） |
| 多命令 hook·设计 | 4 | 第 2 轮后仍有阻断 → D3 由用户决定 |
| 多命令 hook·计划 | 3 | 2 |

不再自动发生的轮次共 8 轮，其中 2 次交由用户决定是否继续。

## 架构

### 代码组织

- 规则文字只改“范围”里列出的文件。
- 校验仍在 `validate_document.py`，不新建模块。`_validate_review_ledger_v2` 已约 245 行，新增检查拆成同一模块内的私有辅助函数：`_check_round_justification`（D1、D3）、`_check_risk_acceptance`（RISK_ACCEPTED）、`_check_receipt_commit_order`（D6）、`review_ceremony`（D5），主函数只做调度。遵循已加载的结构规则（单一职责、函数长度、不复制已有逻辑）。
- schema 新增 `review_ledger_2_2`、`review_receipt_2_2`、`finding_2_2` 三个 def；2.0/2.1 的 def 不动。

### 版本兼容

- `schema_version` 2.0.0 与 2.1.0 的 ledger 完全按现行规则校验，包括 2 轮下限和纠正确认轮。
- 2.2.0 继承 2.1.0 的全部检查，包括 `scope_evidence` 投影、`candidate_progression`、`implementation_source`。现在写死 `== "2.1.0"` 的判断改成“2.1.0 或更高”，再叠加 D1、D3、D6 与 RISK_ACCEPTED。
- 正在进行的评审继续用原版本 ledger，不受影响。

### D1 开新一轮要有阻断项（2.2.0）

- 第 2 轮起，每一轮都必须对应上一轮仍未关闭的 `CORE_BLOCKING`，否则报 `REVIEW_BLOCKING_CLOSURE_NOT_REQUIRED`。这条在 2.1.0 只约束第 3 轮起，2.2.0 扩展到第 2 轮。`implementation_source` 的例外保留。
- PASS 不再一律要求 2 轮：第 1 轮全部轴 PASS、没有 `CORE_BLOCKING` 时，1 轮即可 PASS。
- 纠正确认轮只在一种情况下允许：上一轮全部轴 PASS，且某条 `CORE_CORRECTIVE` 带 `user_visible_effect: true`，即该纠正会改变用户可见的结果或外部接口。该字段只在 `finding_2_2` 中存在。“由 reviewer 标记”是规则要求，校验器不能核实标记人；receipt 里保留 reviewer 原文，供人工核对。
- 最后一轮之后的纠正项直接写进文档，不再复核，按已有的「未复核修订」披露。计划阶段的纠正项也可以写进任务书。

### D2 阻断项必须落在用户可见的结果上

- `review-contract.md` 的 `BUG` 定义：“结果错误、不可执行”保留；“实现不唯一”只在几种实现会导致不同的用户可见结果，或违反接口契约时才算 `BUG`。`review-candidate-loop.md` 的“可执行唯一性”同步改为同样口径。
- `necessary_causal_chain` 必须以一个具体场景收尾：“照文档实施 → 某个用户可见的结果错误，或核心验收失败”。
- 计划评审中，“缺少某个测试或验证细节”只在某项核心验收完全没有验证手段时才算阻断；其余算纠正。
- 只改规则文字，校验器不判断语义。

### D3 第 2 轮后交给用户（2.2.0）

- 第 2 轮或之后某一轮结束时仍有 `CORE_BLOCKING`，不能自动进入下一轮。作者先给用户一张清单，内容包括：
  - 每个开放阻断项的 ID 和一句话场景；
  - 再评一轮能防住什么；
  - 仪式成本（D5）。
- 用户三选一：
  - 再评一轮：每次批准只放行一轮。
  - scope-reset：沿用现有规则，新建 ledger 并从第 1 轮开始计；新 ledger 从第 3 轮起照常按本条取得批准。
  - 接受风险：见下面的 RISK_ACCEPTED。
- ledger 增加 `continuation_approvals: [{round, evidence}]`，`evidence` 写用户原话或可核对的引用。
- 校验条件：第 k 轮（k ≥ 3）的上一轮有 `CORE_BLOCKING` 时，`continuation_approvals` 中必须有 `round = k` 的一项，否则报 `REVIEW_CONTINUATION_APPROVAL_MISSING`。纠正确认轮（上一轮无阻断）不需要批准。
- 实施评审 ledger（`implementation_source`）同样适用：从第 3 轮起，每推进一轮都需要用户批准。
- 8 轮上限不变。

### RISK_ACCEPTED（2.2.0，Q1）

- ledger `status` 新增取值 `RISK_ACCEPTED`，同时必须有 `risk_acceptance: {evidence, accepted_blocker_ids}`：
  - `evidence`：用户原话或可核对的引用，非空；
  - `accepted_blocker_ids`：非空，且恰好等于 `open_core_blockers`，也就是最新一轮的阻断项集合。
- 只允许在最新一轮 ≥ 2 时使用；第 1 轮之后要接受风险，先完成第 2 轮。违反时报 `REVIEW_RISK_ACCEPTANCE_INVALID`。
- 处于 `RISK_ACCEPTED` 时豁免 `REVIEW_LIMIT_REACHED`，与 `planning-core-rigorous.md` Gate 选项 ①（带开放阻断项批准）一致。
- 设计评审 ledger 处于 `RISK_ACCEPTED` 时，计划必须在“风险”一节逐项引用被接受的 ID，并给出处理方式（转为任务或明确接受），由人工计划 Gate 核对。计划评审 ledger 处于 `RISK_ACCEPTED` 时，实施批准必须逐项引用被接受的 ID。两者都是规则要求；plan 校验读不到 ledger，本版不做机器检查。
- 下游把 `RISK_ACCEPTED` 视同“可进入规划”，不视同 PASS：任何要求 `REVIEW_PASS` 的地方不接受它。

### D4 SR1409 本机工具档

在低暴露档和 Full 之间新增一档。设计文档必须写一行“暴露度：本机工具档”，并逐条给出依据。依据必须是可核实的正向事实：

- 发布渠道与安装方式只供维护者自用：本机构建或私有仓库，设计里列出渠道清单与安装命令。公开 release 只有附上事实记录（发布渠道、安装方式、为何没有已知外部用户的依据）才能入档；已对外宣传或有已知外部用户的不能入档。
- 退回上一版本或 revert 就能恢复。
- 本次候选不迁移持久数据，或者迁移可逆。
- 本次候选不新增或改变对 Secret、凭据的处理。
- 本次候选不新增或改变出机器的动作（工具本身原有的外部调用不算）。
- 本次候选不改变安全边界（权限、沙箱、受保护配置、认证、拒绝门）。

本机工具档的评审规则：

- 一轮合并轴评审，不建 ledger，不定位 candidate。
- 该轮如有 `CORE_BLOCKING`，修订后再做一轮闭合确认；确认轮仍有阻断项时，按 D3 交给用户决定。本机工具档没有 ledger，用户的决定记在设计或计划文档的修订记录里，并在 Gate 中披露。
- design、plan 与人工计划 Gate 照旧保留。

“发过 tag”本身不构成高暴露。改变安全边界的候选走 Full，同样受 D1–D3 约束。暴露度不明时按 Full。

### D5 仪式成本可见（2.2.0）

- 输出通道：`validate_companion_artifact_v2` 的返回类型不变。新增 `review_ceremony(artifact, authority)`，由 review ledger 的命令行入口调用，在输出 JSON 顶层增加 `ceremony` 与 `warnings` 两个字段。`ok` 只由 `errors` 决定。需要同步的测试调用点在实施计划中列出。
- `ceremony` 字段：
  - `rounds`：轮数；
  - `findings`：各 disposition 的计数；
  - `report_lines`：报告总行数，取各 receipt 的 `source_report_blob_oid`，按 (round, axis) 去重后求和；
  - `subject_lines`：最新 candidate 的被评文档 blob 行数。
- 轮数 ≥ 3，或 `report_lines` 超过 `subject_lines` 的 2 倍时，`warnings` 中加 `REVIEW_CEREMONY_HIGH`。
- D3 的用户清单和计划批准请求都要列出这组数字。

### D6 每轮两个提交与 receipt 顺序（2.2.0）

- 第 k 轮的报告可以与第 k+1 轮的修订合成一个提交；ledger 引用报告所在提交的 oid，所以必须另成一个提交。这样每轮从 3 个提交降为 2 个。最后一轮是报告一个提交、ledger 一个提交。`review-candidate-loop.md` 中“随该轮提交”的说法同步改写。
- 新增检查 `REVIEW_RECEIPT_COMMIT_ORDER`：第 k 轮 receipt 的 `source_report_commit_oid` 必须满足两个条件：
  - 是第 k 轮 candidate 的后代；
  - 存在第 k+1 轮时，是第 k+1 轮 candidate 的祖先，或者就是它本身。
- 这条检查能拦住把旧轮 receipt 改指到最新提交的错误。

## 关键流程

1. 第 1 轮全部轴 PASS → ledger PASS，可以进入计划（D1）。
2. 第 1 轮有阻断项 → 修订后开第 2 轮。第 2 轮 PASS → 结束；如有 `user_visible_effect` 纠正，可再开一轮确认，不需要批准。
3. 第 2 轮仍有阻断项 → 进入 Human Gate（D3）。用户选择：批准下一轮（写入 `continuation_approvals`）、scope-reset，或接受风险（`RISK_ACCEPTED`）。
4. 本机工具档：1 轮，必要时再做 1 轮闭合确认，无 ledger；确认轮仍有阻断项时进入 D3（D4）。

## 安全、数据、运维与回滚

- 安全：`SECURITY`、`DATA`、`AUTHORITY` 三类阻断项的定义不变。D2 只收紧 `BUG` 与 `MISSING_FUNCTION` 下的“实现细节”。改变安全边界的候选不能进本机工具档。`RISK_ACCEPTED` 只能由带用户原话的记录产生，且必须恰好覆盖开放阻断项。
- 兼容：见“版本兼容”。
- 回滚：工作区可退回 1.3.x 的 pin。新规则只增加字段、状态与错误码，不改已有错误码的含义。

## 决策

| ID | 决策 | 理由 |
|---|---|---|
| D1 | 第 2 轮起必须对应开放阻断项；第 1 轮无阻断项即可 PASS；纠正确认轮只在有用户可见影响时才开 | 数据中 4 个纠正确认轮都没有发现阻断项 |
| D2 | 阻断项必须以用户可见的失败场景收尾；“实现不唯一”默认算纠正 | 计划评审的阻断项大多是实现细节 |
| D3 | 第 2 轮后仍有阻断项时由用户决定，每次批准一轮 | 新阻断项总出在新写的文字里，轮次自己停不下来 |
| D4 | SR1409 增加本机工具档，依据须为正向事实，安全边界除外 | “发过 tag”把个人工具推到了 Full |
| D5 | 输出仪式成本与警告，`ok` 不受影响 | 让成本可见即可 |
| D6 | 报告与下一轮修订合并提交，ledger 单独提交；检查 receipt 提交顺序 | 每轮 3 个提交降为 2 个；拦住已发生过的改指错误；ledger 无法与其引用的提交合并 |
| Q1 | 新增 `RISK_ACCEPTED`，规格见上 | 让“带阻断项进入规划”对校验器可见 |
| Q2 | 本机工具档排除安全边界 | 已批准 |
| Q3 | 本版不做 ledger 生成脚本 | 已批准 |
| Q4 | 先评一轮再规划 | 已批准；第 1 轮评审结果见修订记录 0.2 |

## 待确认事项

无。0.2/0.3 的语义变化需要用户重新批准：D6 每轮改为 2 个提交；RISK_ACCEPTED 的使用条件与豁免；scope-reset 新建 ledger；实施评审适用 D3。0.3 的修改未经复核（第 2 轮已 PASS，按 D1 不再开轮）。

## 结论与人工计划 Gate

批准本设计只授权进入规划，不授权实施。计划将按 1.4.0 发版。
