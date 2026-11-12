<!-- template_id: plan-part; template_version: 1.0.1 -->
# {{title}} 任务包

> 所属计划: [{{master_plan_title}}]({{master_plan_relative_path}})

<!-- 单独校验本卷（plan-part）时，每个 `###` 标题到下一个 1–3 级标题都按任务块校验，必须含 文件/动作/验证/完成标准/依赖 五项，缺项报 PLAN_PART_TASK_INCOMPLETE；阶段说明写在 `##` 标题下、第一个 `###` 之前，或任务块内的 `####` 小节。不得出现「版本/Version」表头或 `> 状态:` 行（PLAN_PART_KIND_INVALID）。 -->

### {{task_id}} {{task_title}}

- 文件: {{owned_files}}
- 动作: {{concrete_actions}}
- 验证: {{commands_and_evidence}}
- 完成标准: {{observable_done_criteria}}
- 依赖: {{dependencies}}
