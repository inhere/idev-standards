# 实施发现分类合同

实施发现新 path/symbol 时，必须在下一次 mutation 前分类并记录：

- `Operational Discovery`：用户结果、Module/Interface 风险、授权和 lifecycle 均不变，更新 progress
  与 focused validation 后继续；
- `Corrective`：在已批准 owner 内修复实现、测试或文档一致性，且不改变验收和风险，记录决定并
  focused validation 后继续；
- `Semantic Amendment`：改变产品行为、核心范围、跨 Module/外部 Interface、schema/state/security、
  数据、approval、risk、validation contract/acceptance semantics 或 lifecycle，停止 mutation，修订
  design/plan，完成 review 与 Human Approval；
- `Ownership Conflict`：路径属于用户或其他 Agent dirty work，或无法归属，停止并请求处理。

新路径本身不自动触发 plan amendment；语义、风险、验收/验证合同或 lifecycle 改变才触发。
