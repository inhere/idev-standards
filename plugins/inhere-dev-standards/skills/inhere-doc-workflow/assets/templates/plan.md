<!-- template_id: plan; template_version: 1.3.1 -->
# {{title}} 实施计划

> 状态：Draft {{version}} / 待人工计划批准

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| {{version}} | {{date}} | {{author}} | 初稿 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 目标与完成定义

{{goal_and_done}}

## 范围、排除项与授权

{{scope_exclusions_authority}}

- `host_or_non_offline_action={{host_or_non_offline_action}}`

## 输入与批准证据

{{design_and_approval_links}}

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| {{capability_id}} | {{required_capability}} | {{searched_candidates}} | {{direct_reuse}} | {{thin_adapter_or_owner_extension}} | {{decision}} | {{proven_gap}} | {{duplication_and_lifecycle_risk}} |

<!-- 无新 Module 时可只写一行复用结论，例如：CAP-01 | 现有能力 | 已检索的候选 | 是 | 原位扩展 | DIRECT_REUSE | none | 无。 -->

<!-- 若无 `MINIMAL_NEW_MODULE`，可省略以下两张全 `NONE` 占位表（保留时须保持 `NONE` sentinel 与原列名）。 -->
### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NONE | none | none | none | none | none | none | none | none |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| NONE | none | none |

## 前置检查与 fail-closed 条件

{{preflight_dependencies_environment}}

## 波次与依赖

{{wave_overview}}

## 任务

### {{task_id}} {{task_title}}

- 文件: {{owned_files}}
<!-- 文件范围须与设计“代码组织”一致；入口文件（如 cmd/*/main.go）只允许装配类改动。 -->
- 动作: {{concrete_actions}}
- 验证: {{commands_and_evidence}}
<!-- 触及真实边界（外部进程/网络/终端且以 mock 替代对端）时，另列 real-env 验证或 UNVERIFIED_REAL_ENV 披露（SR1402.1）。 -->
- 完成标准: {{observable_done_criteria}}
- 依赖: {{dependencies}}
<!-- 可选（validator 不强制）：`- 推荐执行者: {{recommended_executor}}`；多任务共用文件时 `- 共享文件负责人: {{shared_file_owner}}`（该文件唯一负责人，其他任务只读或经其合并）。 -->

## 回滚与恢复

{{rollback_recovery}}

## 人工 Gate

{{required_approvals}}

## 可追溯性

{{requirements_to_tasks_and_verification}}

## 完成 Gate 与剩余工作

{{completion_gate}}
