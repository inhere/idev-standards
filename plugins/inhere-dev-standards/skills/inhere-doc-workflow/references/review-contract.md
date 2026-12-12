# 评审报告合同

## 目的

对明确的产物或实施给出独立、有证据支撑的结论，不静默修改被评对象。

## 必需内容

- 评审目标、范围和排除项，以及由 Git root、candidate commit、subject path、document revision
  组成的精确候选身份；候选必须已提交，禁止提交时只能形成 advisory review。报告文件位置见
  Review Candidate Loop。
- 使用的输入和方法。
- 验收标准或治理合同、review axis、评审者身份与实际读取范围。
- 按严重级别排序的发现：`BLOCKER`、`HIGH`、`MEDIUM`、`LOW`；每项还需独立标注
  `CORE_BLOCKING | CORE_CORRECTIVE | DEFERRED_ENHANCEMENT | OUT_OF_SCOPE` disposition。
- `CORE_BLOCKING` 只限五类并须标注：`BUG`（结果错误、不可执行，或实现不唯一且不同实现会导致不同的用户可见结果、违反接口契约）、
  `SECURITY`（违反 SR1301 安全核对清单）、`DATA`（数据丢失、损坏或不可回滚）、`MISSING_FUNCTION`（验收要求的功能
  缺失）、`AUTHORITY`（越过授权、范围或治理 Gate，含不可逆/外部动作缺 Gate、能力复用未证明）；
  necessity proof 照旧，ledger 中类别写在 `impact` 前缀 `[类别]`。不属于五类的发现不得标
  `CORE_BLOCKING`。`necessary_causal_chain` 须以具体场景收尾：照文档实施 → 某个用户可见的结果错误或核心
  验收失败。计划评审中“缺少某个测试或验证细节”只在某项核心验收完全没有验证手段时才算 `CORE_BLOCKING`，其余记
  `CORE_CORRECTIVE`。
- `CORE_CORRECTIVE` 若会改变用户可见结果或外部接口，reviewer 在 schema 2.2.0 的 finding 上标
  `user_visible_effect: true`；该标记只用于判定纠正确认轮，校验器无法核实标记人，原文留在 receipt 供人工核对。
- 每项发现的稳定 ID、证据位置、影响和可执行建议。
- 同类穷尽：报告任一发现时列出同类在候选中的全部出现点；后续轮次同类再现时标“上轮未穷尽”，
  不新增 disposition。作者修订摘要写明按类自查的范围。
- 覆盖缺口和限制。
- 结论：仅在没有阻断发现时为 `PASS`，否则为 `BLOCKED`。
- 剩余风险和必需后续。
- 引用仓库内文档时写成相对链接（validator：`DOC_REF_NOT_LINKED`）。

普通评审不记录 candidate、criteria、package、section 或 artifact 的通用文件摘要。候选变化时创建
新 revision/commit并评审 changed/dependent scope；旧报告保持指向旧 candidate，不回填或联锁更新。
第 1 轮与 scope-reset 候选全量读；其后读 `git diff <上轮 candidate>..<本轮 candidate> -- <subject>`
与依赖变更项的章节，评审者可按需扩大，未变章节沿用上轮结论。
普通 review 默认 `REPORT_ONLY`。只有同时具备已批准 plan revision、当前执行请求、exact owner、candidate tuple
和批准原话/authority record 的同 owner `Corrective` 才可立即修正；修正后仅对 changed/dependent scope 做 closure confirmation。
缺任一证据、命中 `Semantic Amendment`、`Ownership Conflict` 或授权变化时必须停止并请求 Human Gate。
Standards/Governance 与 Spec/Executability 两轴必须相互独立；axis coverage、reviewer isolation、
finding disposition 和 open `CORE_BLOCKING` guard 任一 unknown 时不得 PASS。
Standards/Governance 轴须核对设计“代码组织”一节与已加载的结构条目（如 GR107–GR110 及规则包同类条目）；
结构违规按 `CORE_CORRECTIVE` 记录，计划批准前必须修正，不得标 `DEFERRED_ENHANCEMENT`。

区分已验证事实和解释。可用时引用精确文件、行、命令或产物；没有证据位置的发现不得标 CORE_BLOCKING。除非合同如此定义，不得把测试通过、HTTP 200 或调度成功称为端到端证明。
Reviewer 不得通过提高 severity 绕过 scope freeze；非 `CORE_BLOCKING` 不触发第 3～8 轮（唯一例外：全 PASS 且含 `CORE_CORRECTIVE` 后的单个纠正确认轮；
schema 2.2.0 起该例外还要求 `user_visible_effect: true`，且第 2 轮起每轮都须对应上一轮的开放 `CORE_BLOCKING`；
2.1.0 及更早的 ledger 仍按旧规则）。

## 授权边界

review 请求只授权只读检查和报告，不授权修复、提交、推送、部署、数据变更或计划执行。若另行请求修复，应保留原报告并记录处置，不得抹除发现。
