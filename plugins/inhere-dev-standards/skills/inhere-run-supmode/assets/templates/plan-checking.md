<!-- template_id: plan-checking; template_version: 1.3.0 -->
# SUPMODE 前置检查

- 结论: {{PASS_or_FAIL}}
- 当前明确执行请求: {{true_or_false}}
- 批准证据: {{approval_evidence}}
- 计划候选: {{plan_candidate_json}}
- 运行 ID: {{run_id}}
- 规范指纹: {{fingerprint}}
- 仓库/工作树状态: {{state}}
- Preparation record: {{preparation_record_identity_or_NOT_REQUIRED}}
- Readiness record: {{readiness_record_identity_or_NOT_REQUIRED}}
- Readiness Freshness: {{PASS_or_FAIL}}
- Execution authority record: {{authority_record_identity_or_NOT_REQUIRED}}
- 上下文使用率: {{context_usage_percent}}
- 上下文建议: {{continue_or_recommend_clear}}
- 严重阻断状态: {{none_or_resolved_or_approved-safe-workaround_or_unresolved}}
- Validator 命令: python scripts/validate_preflight.py {{plan_checking_path}}
- Validator exit code: {{validator_exit_code}}
- Validator 结果: {{PASS_or_FAIL}}

## 授权账本

- edit: {{authorized_or_denied_or_not-applicable}}
- commit: {{authorized_or_denied_or_not-applicable}}
- push: {{authorized_or_denied_or_not-applicable}}
- deploy: {{authorized_or_denied_or_not-applicable}}
- database-mutation: {{authorized_or_denied_or_not-applicable}}
- external-messaging: {{authorized_or_denied_or_not-applicable}}
- hardware: {{authorized_or_denied_or_not-applicable}}

## 依赖与环境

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
