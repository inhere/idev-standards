# 文档设计规范

## SR1101 事实标准不重复

方案文档不重复已由中央规范规定的事实；偏离时显式引用规则编号并说明原因。

## SR1102 保持设计简洁

设计文档避免繁琐描述和重复赘述，围绕核心需求表达。

## SR1103 修订记录（lint：warn）

方案文档顶部维护修订记录，至少包含版本、日期、修改人和调整说明；重大决策必须留痕。
只有文档语义发生变化时才新增版本：语义包括目标、范围、决策、流程、约束、验收或其他会改变读者
理解/执行结果的内容。纯 identity、provenance 或其他元数据纠正（例如 candidate/path/commit、作者、
日期、状态标识或格式性字段的校正）不新增版本、不重开修订轮次；在原版本对应的 Git 变更或进度记录中
保留可追溯说明即可。若一次修改同时包含语义变化与 identity 纠正，版本只因前者递增，摘要仅描述语义变化。

```json idevstd-check
{"kind":"command","files":["**/docs/design/*.md"],"params":{"argv":["skills/inhere-doc-workflow/scripts/validate_document.py","--kind","design","{file}"],"output_regex":"^\\s*\"(?P<message>[A-Z][A-Z_]+[^\"]*)\",?$"},"level":"warn","fix":"按 validator 提示修正文档"}
```

```json idevstd-check
{"kind":"command","files":["**/docs/plans/*.md"],"params":{"argv":["skills/inhere-doc-workflow/scripts/validate_document.py","--kind","plan","{file}"],"output_regex":"^\\s*\"(?P<message>[A-Z][A-Z_]+[^\"]*)\",?$"},"level":"warn","fix":"按 validator 提示修正文档"}
```

## SR1104 后端详细方案骨架

后端详细方案按需使用“概览、名词、范围、已确认事项、架构、模块、关键流程、数据模型、中间件、API、安全、部署、待确认、结论”骨架。

## SR1106 核心优先

从基础需求提炼核心流程和关键点，先明确产品核心；不清楚的核心点立即确认，非核心点记录，不在初步设计阶段猜测或过早进入详细设计。

## SR1107 DPI-flow

大型设计和重大功能调整必须遵循 Design → Planning → Implement；设计和计划至少各经过一轮审核，并在人工确认后才解除实施 Gate。

## SR1108 文档思考模式与范围收敛

文档思考模式及适用边界遵循 SR1408；开始设计、计划或审核前，必须使用
`$inhere-doc-workflow` 公开声明适用模式、核心目标和 scope freeze；不得静默扩大范围，
review budget 到达即停止。
