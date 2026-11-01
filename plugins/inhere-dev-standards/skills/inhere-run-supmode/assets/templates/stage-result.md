<!-- template_id: stage-result; template_version: 1.2.1 -->
# 阶段 {{stage_id}} 结果

- 状态: {{PASS_or_BLOCKED}}
- 计划任务: {{task_ids}}
- 阶段前指纹: {{fingerprint_before}}
- 阶段后指纹: {{fingerprint_after}}
- Run event head: {{run_event_record_id}}@{{run_event_revision}}
- Stage validation record: {{validation_record_id}}@{{validation_revision}}

## 变更与所有权

{{changed_files_and_workers}}

## 验证证据

{{commands_results_and_artifacts}}

## 决策与偏差

{{decision_log_links}}

## 剩余 Gate 与下一阶段

{{gates_and_next_action}}

## 用户中断卡（<=6 行）

状态：{{status}}
进度-已完成：{{completed}}
进度-当前/已验证：{{current_and_verified}}
进度-未完成：{{remaining}}
阻断-首个失败边界/影响：{{first_failure_and_impact}}
下一步：{{next_action_or_waiting_decision}}
