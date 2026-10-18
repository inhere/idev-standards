# 文档工作流 Gate

使用本合同判断实施前是否需要 design、plan、scope confirmation 或人工计划 Gate。中央 Core
规则只保留路由；Delivery Track、阈值、unknown 和 scope confirmation 进入
[严谨规划核心](planning-core-rigorous.md)，candidate progression 进入
[Review Candidate Loop](review-candidate-loop.md)，实施发现分类进入
[实施发现分类](implementation-discovery.md)。

## Gate 顺序

1. 先建立思考模式与 scope freeze。
2. 使用 canonical classifier 评估风险、规模和 move 边界；unknown 保守为 Full。
3. 独立计算 `SR1204` scope confirmation，不得用 Quick/Lite/Full 吞并该 Gate。
4. 需要 design、plan、review 或批准时逐项停止；上游 PASS 不推导下游授权。
5. 实施发现新 path/symbol 时，按 implementation-discovery route 在下一次 mutation 前分类；不得从
   本短路由重建分类细节。
