# AI 协作细则

## SR1406 评审收敛与实施连续性

Quick 任务最多一次 correctness review；没有开放的核心 blocker 即实施或交付，建议项和纯
metadata/identity 修正不得启动新候选或新轮次，也不得单独递增文档 revision。已批准实施中的 owner 内 operational discovery 和
corrective 应继续；只有实质改变用户结果、授权、接口或 Schema、安全或数据、lifecycle 或
不可逆动作时才暂停并请求确认。

## SR1408 严谨与发散模式边界

设计思考和设计审核可使用 `RIGOROUS` 或 `EXPLORATORY`，默认 `RIGOROUS`；实施计划的编写、
审核和问题修复只能使用 `RIGOROUS`。严谨模式必须遵循 SR1402–SR1407，围绕核心目标收敛，
不得扩散主旨、验收或实施范围；只有发现属于五类（BUG/SECURITY/DATA/MISSING_FUNCTION/AUTHORITY）的 `CORE_BLOCKING`
问题时才纠正设计，纠正若改变用户结果、授权、Interface、Schema、安全或数据、lifecycle，按
SR1401 停止并请求确认。

`EXPLORATORY` 只用于当前请求明确属于开放型工具/应用的方向收集，或用户明确要求发散思考、
补充论点或参考方向；仍须围绕主旨，将候选方向、未决项和 deferred 与确定结论分开，不得据此
扩大实施范围或授权计划、修复及 lifecycle 动作。进入实施计划前必须切回 `RIGOROUS` 并冻结范围。

## SR1409 治理暴露度与仪式上限

治理成本必须与错误代价成比例，按暴露度而非表面特征定档。候选同时满足：未投产且无生产用户/
生产数据、错误可通过重建或回滚廉价恢复、不含 Secret/部署/放量等出机器动作时，属于低暴露度：
其 Full 评审封顶为一轮合并轴评审，不要求 review ledger、candidate commit 定位或两轴独立评审；
design/plan 与人工计划 Gate 保留。生产暴露、安全边界或不可逆动作候选才使用完整两轴独立评审
与 ledger；暴露度 unknown 时按高暴露处理。评审仪式产物不是交付进度，其体量不得超过所保护的
变更本体所需；发现仪式成本反超时按 SR1403 先删除仪式而非补齐仪式。
内部等价重构（只改内部接口，不改外部 Interface/Schema/数据/部署/用户可见行为）在计划把每个改动站点
的 characterization 覆盖与基线回放列为必含验收、评审者核对覆盖后，评审同样封顶一轮合并轴；
design/plan 与人工计划 Gate 保留；实施中回放缺失或失败属 Semantic Amendment，回到 plan review 并按原
暴露度补齐评审。暴露度判定须引用可核实的仓库/发布事实（tag、发布流水线、安装方式、生产配置），
项目文档自述不能单独作为低暴露证据。

## SR1432 Subagent 模型选择

文件检索、机械修改、测试与单点事实查询使用适合确定性工作的 Agent；架构权衡、排障、对抗审核和跨系统契约分析使用适合深度推理的 Agent。具体可用能力以平台能力 reference 为准。
