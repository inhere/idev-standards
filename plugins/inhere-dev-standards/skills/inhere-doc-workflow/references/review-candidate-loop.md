# Review Candidate Loop（RRLoop）合同

`RRLoop` 是 `Revision + Review Loop` 的日常快捷称呼，等价于本合同的 Review Candidate Loop，
不建立新的 machine canonical task 或 Loader CLI alias。用户明确要求启动、继续或执行 `RRLoop` 时，
表示在当前授权的 exact subject owner 内按“修订候选 → 独立评审 → 仅对开放 `CORE_BLOCKING` 再修订”
循环，并在无开放 blocker 时停止；它不替代 Human Approval，也不授权 plan、implementation、push、
tag、release、安装、adoption 或 deployment。

Draft revision 使用整数 `major.minor` tuple；`0.10 > 0.9`，没有语义变化不得推进 round。纯
candidate/path/commit、作者、日期、状态或其他 identity/元数据纠正不递增 revision，也不单独启动
新的 review round；若同时包含语义变化，revision 仅反映语义变化。按
SR1409，低暴露度候选（未投产、无生产用户/数据、错误可廉价恢复、无出机器动作；含满足 SR1409
条件的内部等价重构）封顶一轮
合并轴评审，不创建 review ledger 或 candidate commit 定位；SR1409 的本机工具档同样一轮合并轴
评审、不建 ledger；本合同下述 ledger/exact-cover 要求只适用于生产暴露、安全边界或不可逆动作的
Full subject。适用时，可复用 review candidate 必须
是本地 Git commit，并由以下四项唯一定位：

```text
Git root + candidate commit + subject path + document revision
```

候选变化时创建新的文档 revision 和 exact-owner 本地 atomic commit；旧 review 继续指向旧 candidate，
不回填或联锁更新。若用户明确禁止本地 commit、路径归属不清，或工作区另设 commit Gate，只能输出
advisory findings，不得产生可复用 `REVIEW_PASS`。

大型或 Full subject 的跟踪评审文件固定为 `docs/review/<subject>/review-ledger.json` 与每轴一个固定报告
`<axis>-review.md`（如 `standards-review.md`、`spec-review.md`）：每轮由主 Agent 原样覆盖写入该轴报告并提交，
schema 2.1.0 起 receipt 的 `source_report` 指向该路径、`source_report_commit_oid` 指向含该报告的提交，
旧轮原文由 Git 历史保留；schema 2.1.0 及更早的报告随该轮提交，ledger 另行提交。schema 2.2.0 下第 k 轮报告
可与第 k+1 轮的修订合成一个提交，ledger 引用报告所在提交的 oid，所以必须单独提交（每轮 2 个提交；最后一轮
报告、ledger 各一个提交）；第 k 轮 receipt 的 `source_report_commit_oid` 须是第 k 轮 candidate 的后代
（含其本身），存在第 k+1 轮时还须是第 k+1 轮 candidate 的祖先或其本身，否则 `REVIEW_RECEIPT_COMMIT_ORDER`（第 k+1 轮回放更早轮的 candidate 时，不检查与下一轮的先后）；不新建按轮报告或 round-log 等汇总文件。子 Agent 原始输出可另存未跟踪的
`tmp/review/<subject>/`。ledger 记录 candidate、实际读取范围、required axes、reviewer、
finding、verdict、剩余风险和 round progress；普通 design/plan/review 不记录 candidate、criteria、
package、section 或 artifact 的通用文件摘要。增量复核时 receipt `sections` 仍列全量（已评审或沿用），
`actual_read_scope` 记录实际所读 diff 与章节，依赖变更按 `dependency_edges` 判定。进行中的 ledger（`IN_REVIEW`/`BLOCKED`，可只有 1 轮）每轮随提交，schema 2.1.0 及更早的 `PASS` 要求至少 2 轮。
2.1.0 及更早：全 PASS 但含 `CORE_CORRECTIVE` 的一轮之后，可有且仅有一轮纠正确认轮：candidate 必须变化，不得连续出现；
该轮若出现 `CORE_BLOCKING` 则回到 blocking closure 规则，总数仍受 8 轮上限约束。
2.2.0：第 1 轮全 PASS 且无 `CORE_BLOCKING` 时 1 轮即可 `PASS`；第 2 轮起每开一轮都须对应上一轮仍开放的
`CORE_BLOCKING`（实施评审的 `IMPLEMENTATION_SOURCE` 推进除外）；纠正确认轮仅在上一轮全 PASS 且某条
`CORE_CORRECTIVE` 带 reviewer 标记的 `user_visible_effect: true`（该纠正改变用户可见结果或外部接口）时允许，
candidate 必须变化、不得连续，不需要用户批准；第 3 轮起上一轮有开放 `CORE_BLOCKING` 时须有用户批准
（见 [严谨规划核心合同](planning-core-rigorous.md)）。最后一轮之后的纠正项直接写入文档，按“未复核修订”披露。

finding 必须同时记录 severity 和 disposition：

- `CORE_BLOCKING`：仅用于阻断核心验收、安全/授权或可执行唯一性的 `BLOCKER/HIGH`（可执行唯一性仅指几种
  实现会导致不同的用户可见结果或违反接口契约；其余实现细节不唯一记 `CORE_CORRECTIVE`），并须标注
  [评审报告合同](review-contract.md) 的五类之一（`BUG/SECURITY/DATA/MISSING_FUNCTION/AUTHORITY`）；
- `CORE_CORRECTIVE`：改善核心目标但不构成 blocker，不单独触发新 round；
- `DEFERRED_ENHANCEMENT`：未来增强，不修改当前 candidate；
- `OUT_OF_SCOPE`：超出 scope freeze，不修改当前 candidate。

`CORE_BLOCKING` finding 必须额外携带 necessity proof：`core_acceptance`（被阻断的具体核心验收）、
`necessary_causal_chain`（从“不采纳此项”到核心验收错误、不安全或不可执行的最短因果链，须以具体场景
收尾：照文档实施 → 某个用户可见的结果错误或核心验收失败）、
`minimal_owner`（关闭该 blocker 的最小 owner）、`deletion_alternative`（删除或绕开新增机制能否
同样关闭，`PASS|FAIL|UNKNOWN`）与 `scope_effect`（是否新增 Module、Interface、Schema、state、
lifecycle、authority 或 external action）。缺少必要因果链时不得判为 `CORE_BLOCKING`，应降为
`CORE_CORRECTIVE`、`DEFERRED_ENHANCEMENT` 或 `OUT_OF_SCOPE`。

两轴 reviewer 对每个新增机制先回答 scope necessity——它是否为当前核心目标所必需；仅当答案为
“是”，才评审 internal validity（完整、可执行、安全）。necessity 为“否”或未证明时，internal
validity 缺口不得推动候选扩张，应归入 deferred 或支持删除该机制。

blocker closure 按删除优先顺序选择：先验证删除该机制后核心验收是否仍可满足；其次复用现有
owner/lifecycle；再次收窄为 target-locked corrective；只有三者均有证据不成立才补齐或扩张机制。
评审发现 proposed mechanism 不完整时，默认动作是质疑其必要性，而不是继续补字段、状态和恢复
路径。人工选择收敛时使用 scope-reset candidate：指定回退的 approved baseline，列出撤销的未批准
owner/contract，保留历史 review artifact 不回填；新候选只评审 reset 后的核心范围，review budget
重新以一轮 confirmation 计；reviewer 再建议恢复被撤销机制必须重新提交 necessity proof。scope-reset
也是 `REVIEW_LIMIT_REACHED` 后继续评审的唯一途径。

普通 review 为 `REPORT_ONLY`；`AUTHOR_AND_REVIEW` 必须绑定当前用户原话、exact subject、mutation
owner 和禁止范围。design 与 plan 的高暴露 Full subject 都适用两轴；两轴 reviewer 必须相互独立，不能评审自己对同一 candidate 的修订。
`review_ledger` 必须 exact-cover Standards/Governance 与 Spec/Executability required axes、required
sections、dependency edges、global invariants 和逐轴 verdict。任一 candidate identity、axis、section、
dependency、reviewer isolation 或 open blocker 状态 unknown 时禁止 PASS。
