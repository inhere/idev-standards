# Plan Closure 合同

Plan Closure 判断计划是否足够安全、唯一且可验证地执行，不建立普通规划产物的 content-addressed
fixed point。每个 plan task 必须含 expected owner paths/symbols、具体动作、依赖、验证和可观察完成
标准，并追溯到核心目标或验收；无法追溯的 task 不得进入实施范围。

正式 plan closure 还要求唯一、可解析的 `Capability Discovery` 三表 grammar：Capability decisions 证明
现有能力搜索与选择层级；New module candidates 仅在前序层级不足且 proven gap 成立时声明最小新
Module；Rejected new tools 记录删除测试。缺章节/固定表返回 `CAPABILITY_DISCOVERY_MISSING`，列、关联、
sentinel 或 reuse/gap/owner/lifecycle/deletion 论证不闭合返回 `CAPABILITY_REUSE_UNPROVEN`。纯列名、枚举、
格式或身份缺项按 SR1412 局部修正；只有复用决策、owner、生命周期或验收内容变化才作为
`Semantic Amendment` 返回 plan review 与人工计划 Gate。Validator 只校验结构，不代替技术判断。

正式 plan 的 scope 内必须恰有一个 approved-candidate 声明
`host_or_non_offline_action=NOT_APPLICABLE|REQUIRED`；缺失/非法分别为
`PLAN_EXTERNAL_ACTION_APPLICABILITY_MISSING/INVALID`。completion 只能消费该值，不能自行改变适用性。

实施前 workspace baseline 记录 Git root、branch、HEAD、`git status --short`、in-scope dirty/untracked
分类、preserved unrelated dirty paths、expected paths/symbols、依赖/能力和授权/lifecycle 边界。它是
mutation 保护快照，不生成 design、plan、criteria、review ledger、baseline 或 after-image 的通用文件
摘要，也不冻结未来所有合法路径。

progress record 独立记录 task/stage 状态、同范围实际路径、validation command/result、atomic commit
和 lifecycle 状态；这些进度不修改已批准 candidate。expected paths 是 planning evidence，不是封闭
白名单。实施发现使用 [implementation-discovery.md](implementation-discovery.md) 分类，不能仅因新路径
本身触发 plan amendment。
非 SUPMODE 计划在 BLOCKED/PAUSED/FAILED_TERMINAL 时沿用统一 6 行用户中断卡：状态、已完成、当前/已验证、未完成、首个失败边界/影响、唯一下一步；详细 progress/validation artifact 仅以路径或标识引用。

Full 计划在非 SUPMODE 的 terminal `COMPLETE` progress transition 也必须执行一次性 retrospective
判定：由 `PLAN_CLOSURE_PROGRESS` owner 先按 `(git_root, plan_commit, subject_path, document_revision)`
证明不存在 prior `COMPLETE`，再以既有 progress/CAS 完成首次且唯一写入；仅该次唯一写入成功的 owner
紧邻提示用户一次。prior 状态不明、写入失败、已有 COMPLETE、恢复/重渲染/第二次运行或竞争 owner
均不写、不提示。提示未获确认时不得生成 review、issue、IDEV-STD 反馈或中央修改；SUPMODE completion
与本 owner 互斥，不得形成第二状态机。

普通 design、plan、review、progress 和代码修改不建立通用 Approval Binding Graph。批准对象由
document revision、Git candidate commit 和 subject path 固定，批准范围来自文档 scope/non-goals/
lifecycle boundary，批准证据来自用户明确原话或权威系统记录。Loader/runtime resource、供应链、
不可逆 content-bound approval、事件链、防重放、幂等、CAS、validation cache/trust 等专用完整性协议
可由其 own schema/Validator 保留必要的 hash、signature、receipt 或 key，不得泛化为普通 planning
必填字段。
