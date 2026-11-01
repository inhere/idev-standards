<!-- template_id: blocker-report; template_version: 1.2.1 -->
# SUPMODE 阻断报告

- 阶段: {{stage}}
- 阻断分类: {{class}}
- 首次发现时间: {{time}}
- 规范指纹: {{fingerprint}}
- Supervisor disposition: {{supervisor_disposition}}
- External outcome reconciliation: {{reconciliation_status}}

## 证据

{{evidence}}

## 影响

{{affected_scope_and_tasks}}

## 已尝试的安全替代方案

{{attempts}}

## 已保留状态

{{repository_task_and_artifact_state}}

## 所需决策或授权

{{exact_user_or_external_action_needed}}

## 恢复入口

{{first_safe_next_step}}

## 用户中断卡（<=6 行）

状态：{{status}}
进度-已完成：{{completed}}
进度-当前/已验证：{{current_and_verified}}
进度-未完成：{{remaining}}
阻断-首个失败边界/影响：{{first_failure_and_impact}}
下一步：{{next_action_or_waiting_decision}}
