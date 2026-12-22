<!-- template_id: plan-checking; template_version: 1.3.2 -->
# SUPMODE 前置检查

- 结论: {{PASS_or_FAIL}}
- 当前明确执行请求: {{true_or_false}}
- 批准证据: {{approval_evidence}}
- 计划候选: {{plan_candidate_json}}
<!-- 计划候选只能是 git_candidate_revision.py CLI 输出 candidate 的四字段对象（git_root、commit、subject_path、document_revision），不得增删字段（如 subject_blob_oid 会得到 CANDIDATE_INVALID）；git_root 为绝对路径或 manifest 声明的占位符。 -->
- 运行 ID: {{run_id}}
- 规范指纹: {{fingerprint}}
- 仓库/工作树状态: {{state}}
<!-- 仅当计划包含 Preparation / Readiness / Execution authority 时按需填写这 4 项（任一项出现或传入 --reliability-artifact-set 时 4 项均按严格合同校验）；无相关记录时可全部省略（等价于三项 NOT_REQUIRED + Readiness Freshness: PASS）：
  - Preparation record: <record_id>@<rev> 或 NOT_REQUIRED
  - Readiness record: <record_id>@<rev> 或 NOT_REQUIRED
  - Readiness Freshness: PASS 或 FAIL
  - Execution authority record: <record_id>@<rev> 或 NOT_REQUIRED
-->
- 上下文使用率: {{context_usage_percent}}
- 上下文建议: {{continue_or_recommend_clear}}
- 严重阻断状态: {{none_or_resolved_or_approved-safe-workaround_or_unresolved}}
- Validator 命令: python scripts/validate_preflight.py {{plan_checking_path}}
- Validator exit code: {{validator_exit_code}}
- Validator 结果: {{PASS_or_FAIL}}

<!-- 授权账本只认 edit、commit、push、deploy、database-mutation、external-messaging、hardware 七个动作，各恰好一行；其他行会被拒绝（AUTHORITY_LEDGER_UNKNOWN_ACTIONS / AUTHORITY_LEDGER_UNSTRUCTURED_CONTENT）。该区内不要加注释或说明。 -->
## 授权账本

- edit: {{authorized_or_denied_or_not-applicable}}
- commit: {{authorized_or_denied_or_not-applicable}}
- push: {{authorized_or_denied_or_not-applicable}}
- deploy: {{authorized_or_denied_or_not-applicable}}
- database-mutation: {{authorized_or_denied_or_not-applicable}}
- external-messaging: {{authorized_or_denied_or_not-applicable}}
- hardware: {{authorized_or_denied_or_not-applicable}}

## 依赖与环境
<!-- WARN 行的说明中必须含 rationale、non-blocking、原因 或 理由 之一，否则 WARN_RATIONALE_MISSING。 -->
<!-- 单值字段（如 结论、计划候选、运行 ID）必须各恰好出现一次，重复或缺失均失败；示例请放在代码围栏内。 -->
<!-- 续跑 hook 就绪写成一行，例如：- [PASS] 续跑 hook 就绪 — idevstd hooks check --agent claude exit 0；配置变更授权证据: <引用> -->

- [{{PASS_or_WARN_or_FAIL}}] {{dependency_or_environment_check}} — {{evidence_or_non_blocking_rationale}}

## Fail-closed 检查

- [{{PASS_or_WARN_or_FAIL}}] {{fail_closed_check}} — {{evidence_or_non_blocking_rationale}}

## 阻断项

<!-- `none` 时最终产物只保留 `- none`。 -->
- none

<!-- `resolved` 时删除其他示例，最终产物只保留下列一个或多个 JSON 块。 -->
```json blocker-record
{"blocker_id":"{{blocker_id}}","disposition":"resolved","resolution_or_workaround":"{{resolution}}","rationale":"{{rationale}}","resolution_evidence":"{{resolution_evidence}}"}
```

<!-- `approved-safe-workaround` 时删除其他示例，最终产物只保留下列一个或多个 JSON 块。 -->
```json blocker-record
{"blocker_id":"{{blocker_id}}","disposition":"approved-safe-workaround","resolution_or_workaround":"{{workaround}}","why_safe":"{{why_safe}}","approved_by":"{{approver}}","approval_evidence":"{{approval_evidence_or_reference}}"}
```
