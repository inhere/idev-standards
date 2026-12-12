# 实施计划合同

## 前置条件

需要 design 时，确认目标范围已完成设计并获批准。读取适用 design、review 发现、工作区指令和当前仓库状态。重大设计歧义必须返回 design Gate，不得在 plan 内自行解决。

## 必需内容

- 独立于 design 的严谨型思考模式、核心目标、scope freeze、review budget 和停止条件声明。
- 修订记录和明确状态；仅任务合同、范围、风险、验证、生命周期或其他执行语义变化递增版本，纯
  identity/provenance/元数据纠正不新增版本或 review round，并在 Git/进度记录中保留追溯说明。
- 目标、完成定义、范围、排除项和授权边界。
- 输入和批准证据。
- 正式 plan 的 `Capability Discovery`：固定三个三级 heading 和精确列名表，按“不做 → 直接复用 →
  薄 Adapter → 既有 owner 扩展 → stdlib/native/已安装依赖 → 最小新 Module”顺序选择，首个满足
  当前验收即停止。每个 required capability 使用唯一 `CAP-[0-9]{2}` 关联键；没有新 Module 或拒绝
  候选时使用唯一 `NONE` sentinel，不得以自由 prose 或 `none` 逃避搜索、gap、owner/lifecycle 与删除测试。
  无新 Module 时，Capability decisions 可只写一行复用结论（如 `DIRECT_REUSE`）。
- 正式 plan 在“范围、排除项与授权”中恰有一个
  `host_or_non_offline_action=NOT_APPLICABLE|REQUIRED`；该 approved candidate 声明是 completion 的
  applicability 来源，completion 不得自报覆盖。
- 前置检查、依赖、环境假设和 fail-closed 条件。
- 按依赖排序的波次或阶段。
- 每个任务的精确所有文件、具体动作、验证命令/证据和可观察完成标准；命令写明运行目录（相对 Git
  root），相对路径以该目录为准；只读命令可选预跑，未预跑不阻断。任务验证写最小 focused 命令（单个
  用例/站点）；包级/全量检查放在波次末或完成 Gate 各一次（SR1407）。
- dirty 工作树保护、Git 根边界、回滚策略和恢复点。
- workspace baseline：Git root、branch、HEAD、status、dirty/untracked 归属、expected paths/symbols、
  依赖/能力和授权边界；不得用通用文件摘要替代这些可读事实。
- 人工 Gate，特别是实施、部署、迁移或硬件操作前。
- 从核心目标/验收与决策/需求到每个任务及其验证的 exact 可追溯性；无法追溯的任务不得进入范围。
- 完成 Gate 和剩余工作处理。非 SUPMODE 的 Full 计划进入 `COMPLETE` 时在 progress 写 ≤8 行完成总结：
  主旨、最终状态、自主决策、commit 数与区间、耗时（首末 commit）、剩余项；不替代 retrospective
  提示，SUPMODE 由 completion-report 承载。
- 引用仓库内文档时写成相对链接（validator：`DOC_REF_NOT_LINKED`）。

避免“完成实施”或“充分测试”等模糊任务。关键代码/协议形态能消除实施歧义时应纳入，但不得重复 design。
任务新增或改变会被其他任务/模块调用的函数、CLI、配置键或数据格式时，写出签名、返回格式、错误类型
与文案归属、输入归一化顺序。

验收声称行为等价时，验证须含基线回放：新增 characterization 用例只经由基线已有入口调用，并在改动前
基线 commit 上通过（如 `git archive <base> | tar -x -C tmp/<dir>` → 拷入用例 → focused 运行）；无法回放
的用例列明并给替代证据。基线回放证明用例刻画原行为，与 SR1433 的反向验证互不替代。

expected paths 是 planning evidence，不是未来 mutation 的封闭白名单。实施发现新 path/symbol 时，
必须在下一次 mutation 前按下列四类记录到 progress：

- `Operational Discovery`：用户结果、Module/Interface 风险、授权和 lifecycle 不变；更新 expected
  paths/验证后继续；
- `Corrective`：已批准 owner 内的一致性修正，不改变验收和风险；记录决定并 focused validation；
- `Semantic Amendment`：产品行为、核心范围、跨 Module/外部 Interface、schema/state/security、
  数据、approval、risk、validation contract/acceptance semantics 或 lifecycle 变化；停止并返回
  design/plan review 与 Human Approval Gate；
- `Ownership Conflict`：命中用户/其他 Agent dirty work或归属不清；停止，不得以 staging 或基线
  更新绕过。

task/stage status、同范围实际路径、validation command/result、atomic commit 与 lifecycle status 是
progress，不改变已批准的 plan candidate；task contract、scope、risk、validation 或 lifecycle 的
语义变化才创建新 revision。

Review finding 必须按 `Ownership Conflict > Semantic Amendment > Corrective > Operational Discovery`
分类。`Corrective` 记录 candidate tuple、approved plan revision、current execution request、exact owner
和 authority evidence；缺任一项保持 `REPORT_ONLY`。修正后只验证 changed/dependent scope，不自动开启完整新一轮 review。

若实施提出新 CLI、runner、verifier、registry、reporter、validator、Adapter、Skill、Schema 或 Module，
下一次 mutation 前必须删除 `New module candidates` 的 `NONE` sentinel，并以既有 `capability_id`
记录 searched candidates、direct reuse gap、thin Adapter/owner extension gap、proven gap、唯一
owner/lifecycle 和 deletion/merge handling。缺任一项是 `Semantic Amendment`，返回 design/plan review
与人工计划 Gate；不得新建 companion schema、ledger 或第二 validator 来关闭此 Gate。

task owner 可以以 Module/目录粒度声明并满足“精确所有文件”要求；预先逐文件枚举是 planning
evidence 而非承诺。重复 mutation 路径的 transfer registry 是可选优化：单 Agent 顺序执行的计划
不要求预计算 exact-cover registry，实施期路径冲突按上述 discovery 四类处理；只有多 Agent 并行
或跨 Git root 并发 mutation 才需要预先冻结 transfer chain。

## Gate

已批准 plan 是监督执行的必要输入，但不是当前执行授权。生成或修订 plan 后停止，并请求明确人工计划批准；后续执行需要单独的当前请求。

人工 Gate 收敛为最小集合：计划批准、当前执行请求、真实 Secret 动作，以及一个覆盖全部出机器
动作（push、release、deploy、migration、device、traffic、外部消息）的外部动作 Gate，批准时逐项
列出目标；不为每类外部动作发明单独命名 Gate，除非工作区已有既定合同。

## 拆分

超过 1200 行或操作上难以管理时，在索引中保留概览、依赖顺序、进度和阶段结果。每个阶段的可执行细节放入已链接子文件，每个子文件都反向链接索引。

## 分卷计划

一份计划、多卷任务时，主计划（`--kind plan`）是唯一带状态行、修订号、修订表与批准的文档；任务可写
`- 任务包:` 行（链接文本加“相对路径#锚点”）代替文件/动作/验证/完成标准/依赖五项。子计划使用 `plan-part`
模板：`> 所属计划: <主计划相对链接>`，无状态行与修订表，含一个或多个完整任务块。校验器跟进链接，
报告 `PLAN_PART_LINK_BROKEN`、`PLAN_PART_KIND_INVALID`、`PLAN_PART_BACKLINK_MISSING`、
`PLAN_PART_TASK_INCOMPLETE`。批准与 candidate 仍属主计划，子计划随同一 commit 固定。
单独校验子卷（`--kind plan-part`）时，每个 `###` 标题（到下一个 1–3 级标题为止）都按任务块校验，必须含五项；阶段级说明只能写在 `##` 标题下、第一个 `###` 之前的正文，或任务块内的 `####` 小节。子卷不得有「版本/Version」表头或 `> 状态:` 行，否则报 `PLAN_PART_KIND_INVALID`。

## 修订判定表

| 改动 | 处理 |
|---|---|
| 勾选任务状态、填写实际路径、验证结果、提交号、阶段结果 | progress，不升版本，不重批 |
| 回写审查结论、修正错别字、链接、格式、identity/provenance 元数据 | 不升版本，Git/进度留痕 |
| 新增或改变实现决定，且改变某任务的文件、动作、验证或完成标准 | 新 revision，重新取 candidate，需重新批准 |
| 增删任务、改变依赖顺序、范围、风险、授权或外部动作 | 新 revision，需重新批准 |
| 子计划（plan-part）中任一任务块的上述语义变化 | 主计划新 revision，需重新批准 |
| 已批准范围内、按 `Corrective` 合同修正且有授权证据的执行偏差 | progress 记录 Corrective，不升版本 |
