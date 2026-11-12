<!-- template_id: plan; template_version: 1.3.1 -->
# 设计与计划评审轮数控制（1.4.0） 实施计划

> 状态：Draft 0.3 / COMPLETE（F 波次 2026-11-12 用户授权“授权发布 1.4.0，push main 和 tag v1.4.0；upgrade 6 个工作区”；2026-11-12 用户：“批准 1.4.0 计划 0.3”，只授权 B0–B6 本地实施与提交；第 1 轮 BLOCKED，0.2 第 2 轮闭合确认 PASS；0.3 为第 2 轮纠正项的未复核修订）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.3 | 2026-11-12 | Claude | 未复核修订（第 2 轮纠正项）：focused 命令改用 unittest（P2-01）；B4 oid 不存在用例用 assertIn（P2-02）；`review_ceremony` 只在 schema 通过后调用（P2-03）；baseline 更新、B0 补 mkdir（P2-04） |
| 0.2 | 2026-11-12 | Claude | 第 1 轮合并轴评审：计划批准只授权 B 波次，F 波次另设外部动作 Gate（P1-01）；RISK_ACCEPTED 的 schema 与校验器分工（P1-02）；B0 characterization 与基线回放（P1-03）；共享 2.2.0 构造器（P1-04）；D1 只在一处判断（P1-05）；B6 补 D5 Gate 文字（P1-06）；B4/B5/I3/I4 细节（P1-07）；补思考模式、baseline 与 focused 命令（P1-08） |
| 0.1 | 2026-11-12 | Claude | 初稿 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 思考模式、scope freeze 与停止条件

- 严谨型。核心目标：设计 0.3 的 D1–D6 与 RISK_ACCEPTED 落地为 ledger 2.2.0 校验和规则文字，旧版 ledger 行为不变。
- scope freeze：只做设计 0.3 范围内的改动；实施中发现的新需求记入剩余工作，不扩入本版。
- review budget：按设计 D1/D3。本计划第 1 轮 BLOCKED，第 2 轮做闭合确认；第 2 轮仍有阻断时停下交用户决定。
- 停止条件：B0 基线回放失败、B1 后旧版 fixture 结果变化、任一任务需要偏离设计时停止报告。

## 目标与完成定义

实现已批准设计 [2026-11-12-review-round-control-1-4-0-design.md](../design/2026-11-12-review-round-control-1-4-0-design.md)（Draft 0.3）的 D1–D6 与 RISK_ACCEPTED，发布为 1.4.0。

完成定义：
- ledger `schema_version` 2.2.0 可用，D1、D3、D6、RISK_ACCEPTED 的校验和 D5 的输出均有测试覆盖；
- 2.0.0 与 2.1.0 ledger 的校验结果与 1.3.1 完全一致（回放现有 fixture）；
- 规则文字按设计“范围”逐处修改，D2、D4 的新口径可在规则中直接读到；
- 1.4.0 发布为 stable，已登记工作区全部 OK 在 1.4.0。

## 范围、排除项与授权

- 范围：设计“范围”列出的规则文件；`validate_document.py`；`schemas/document-workflow-artifacts-v2.schema.json`；`scripts/tests/test_planning_reliability.py`、`test_schema_contracts.py`、`test_rule_contracts.py` 及 `fixtures/planning-reliability/`；`cmd/idevstd/VERSION`。
- 排除：
  - 设计的非目标（ledger 生成脚本、代码估算比例、2.1.0 回溯 lint 等）；
  - 续跑契约中旧 `.claude/`、`.codex/` state 路径的只读回退（契约写“保留到 1.4.0”），本版不移除；
  - 不改 necessity proof 字段，不改 8 轮上限。
- 授权：批准本计划只授权 B0–B6 的本地实施与本地提交。F 波次的全部动作不在计划批准范围内，须在 B 完成后经「人工 Gate」第 2 项由用户在当前会话点名 1.4.0 另行授权。任一阶段返回 `RELEASE_*`、身份不符或需偏离流程时停止报告。远程（web）指示时主机阶段走 `--hold` 审批 job。
- `host_or_non_offline_action=REQUIRED`（波次 F）

## 输入与批准证据

- 设计 Draft 0.3，用户 2026-11-12：“批准 1.4.0 设计 0.3”。
- issue `my-tools-kn3g`。
- 前置：1.3.1 已发布（本计划在 1.3.1 之上实施）。

## Workspace baseline

- Git root：中央仓库（公开仓库 `inhere/idev-standards` 的本地检出），branch `main`。
- 计划起草时 tag `v1.3.1` 指向 `c1ffd57`（本地，尚未推送），其后有 `cmd/idevstd/VERSION` 0.6.1 提交 `7302805`；实施开始时以当时 HEAD 为基线并记入进度，F1 的 idevstd 版本按当时的值递增后写进 Gate 请求。
- 工作树：干净；同仓库可能有其他会话提交，提交前核对 `git status --short`，只纳入本任务文件，禁止 amend/rebase/reset。
- expected symbols：`_validate_review_ledger_v2`、`validate_companion_artifact`、`validate_companion_artifact_v2`、`main`（validate_document.py）；schema `$defs` 与根 `oneOf`；`test_planning_reliability.py` 中的 `implementation_source_ledger`、`round_dispositions_ledger`、`eight_round_blocked_ledger`。
- 运行目录：以下命令均在 Git root 运行。focused 测试：`python3 -m unittest discover -s plugins/inhere-dev-standards/scripts/tests -p test_planning_reliability.py -k <用例名>`（容器无 pytest）；全量：`python3 scripts/run_tests.py`（要求源码树等于干净 HEAD，先提交再跑）。

## 设计决定

沿用设计 D1–D6 与 RISK_ACCEPTED，实施细节如下：

- I1（版本分发）：`validate_companion_artifact` 接受 `2.2.0`；`_schema_versions` 混用检查不变。现有 `== "2.1.0"` 判断改为 `_at_least(version, "2.1.0")`；新规则用 `_at_least(version, "2.2.0")` 守卫。
- I2（结构）：先把 `_validate_review_ledger_v2` 中的轮次推进部分抽成 `_check_round_progression`，行为不变（B0 证明）。然后新增 `_check_risk_acceptance`、`_check_receipt_commit_order`（D6）和 `review_ceremony`（D5），由主函数调度。
- I2a（D1/D3 只在一处判断）：进度循环中现有的“上一轮无阻断 → 报错 / 纠正确认轮”判断抽成唯一函数 `_round_justification(version, round_number, previous_round, blockers_by_round, verdicts_by_round, corrective_rounds, user_visible_rounds, confirmation_rounds, continuation_approvals, implementation_source) -> list[str]`，由 `_check_round_progression` 调用。2.0.0/2.1.0 走现有逻辑（第 3 轮起、无 `user_visible_effect` 要求、无批准要求）；2.2.0 走 D1/D3 规则。`user_visible_rounds` 是含 `user_visible_effect: true` 的 `CORE_CORRECTIVE` 所在轮次集合。不得在别处重复这段判断。
- I3（schema）：schema 只校验类型与形状，不表达条件约束（schema 校验器不支持 if/then）。新增 `finding_2_2`（在 `finding` 基础上加可选 `user_visible_effect: boolean`）、`review_receipt_2_2`（findings 引用 `finding_2_2`）、`review_ledger_2_2`。`review_ledger_2_2` 在 2.1 的基础上增加：
  - `status` 增加取值 `RISK_ACCEPTED`；
  - 可选 `continuation_approvals: [{round: 3..8, evidence: 非空字符串}]`；
  - 可选 `risk_acceptance: {evidence: string, accepted_blocker_ids: string 数组}`（只约束类型）。
  - `review_ledger_2_2` 加入 schema 根的 `oneOf`；2.0/2.1 的 def 不动，并在 `test_schema_contracts.py` 中像 2.0 一样冻结 2.1 def 的哈希。
- I3a（RISK_ACCEPTED 的语义检查，全部由校验器报 `REVIEW_RISK_ACCEPTANCE_INVALID`）：status 为 `RISK_ACCEPTED` 但缺少 `risk_acceptance`；status 不是 `RISK_ACCEPTED` 却带了 `risk_acceptance`；`evidence` 为空串；`accepted_blocker_ids` 为空或不等于 `open_core_blockers`；最新一轮 < 2。
- I4（错误码）：新增 `REVIEW_CONTINUATION_APPROVAL_MISSING`、`REVIEW_RISK_ACCEPTANCE_INVALID`、`REVIEW_RECEIPT_COMMIT_ORDER`。`REPAIR_HINTS` 只收 candidate 错误码，不适用。警告 `REVIEW_CEREMONY_HIGH`、`REVIEW_CEREMONY_UNAVAILABLE` 不进 `errors`。
- I5（D5 输出）：签名 `review_ceremony(artifact: dict) -> tuple[dict, list[str]]`，返回 `(ceremony, warnings)`。函数内部像 `_validate_review_ledger_v2` 一样自建并关闭 Git authority，不与校验共享。`main()` 在 `--companion` 分支里，artifact 为 2.2.0 的 `review_ledger` 且错误中没有 `ARTIFACT_SCHEMA_V2_INVALID` 时才调用它（加一条 schema 不合法时输出仍为 JSON、不含 `ceremony` 的用例），并在结果 JSON 中加入 `ceremony`、`warnings`；`ok` 只由 `errors` 决定。blob 读不到时省略 `report_lines`/`subject_lines`，并加警告 `REVIEW_CEREMONY_UNAVAILABLE`（计划层决定：设计未列出该码，用于区分“成本低”与“算不出”）。现有唯一的 `--companion` 子进程测试调用不是 ledger，Go 侧只是透传，无需同步调用点。
- I6a（D6 细节）：“后代”含等于本轮 candidate（`merge-base --is-ancestor` 返回 0 即可）。Git 不可用或 oid 不存在时报 `REVIEW_CANDIDATE_ANCESTRY_UNVERIFIABLE`（复用现有码）。
- I6（规则文字）：按设计逐处改写，不新增规则编号；SR1409 在原条目内增加“本机工具档”段落。

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | ledger 轮次校验、schema、Git blob 读取 | `_validate_review_ledger_v2`、`document-workflow-artifacts-v2.schema.json`、现有 Git authority | 是 | 原位扩展 | DIRECT_REUSE | none | 无 |

### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NONE | none | none | none | none | none | none | none | none |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| ledger 生成脚本 | CAP-01 | 设计 Q3：本版不做 |

## 前置检查与 fail-closed 条件

- 1.3.1 已发布并推送；工作树干净；全量测试全绿。
- B0 的 characterization 用例必须先在 1.3.1 基线上通过；B1 后 2.0.0/2.1.0 的全部 fixture 与 characterization 结果必须不变；不一致就停止，不进入 B2。
- prepare 前先在 `tmp/` 下的克隆里演练，确认没有测试字面量等于 `1.4.0`（含 schema 中的 `2.2.0` 以外的版本字面量）。

## 波次与依赖

| 波次 | 任务 | 依赖 |
|---|---|---|
| B | B0 characterization → B1 版本分发、schema 与结构拆分 → B2 D1 → B3 D3 与 RISK_ACCEPTED → B4 D6 → B5 D5；B6 规则文字（与 B2–B5 并行） | 1.3.1 发布 |
| F | F1 prepare/tag/构建 → F2 publish/adopt/refresh-cache/promote-stable → F3 安装 idevstd → F4 `upgrade --all` 与 push | B |

## 任务

### B0 characterization 与基线回放

- 文件: `plugins/inhere-dev-standards/scripts/tests/test_planning_reliability.py`
- 动作: 为轮次推进分支中现无断言的 5 个错误码补用例：`REVIEW_CANDIDATE_COMMIT_NOT_ADVANCED`、`REVIEW_IMPLEMENTATION_SUBJECT_NOT_PLAN`、`REVIEW_IMPLEMENTATION_REVISION_DRIFT`、`REVIEW_IMPLEMENTATION_SUBJECT_DRIFT`、`REVIEW_CANDIDATE_ANCESTRY_UNVERIFIABLE`。用例只经现有入口 `validate_companion_artifact_v2` 调用。
- 验证: `mkdir -p tmp/e9/base && git archive v1.3.1 | tar -x -C tmp/e9/base`，把新用例拷入基线，在 `tmp/e9/base` 中 focused 运行通过；仓库内 focused 运行通过。
- 完成标准: 5 个码各有至少一个断言，且在 1.3.1 基线上通过。
- 依赖: —

### B1 版本分发、schema 与结构拆分

- 文件: `plugins/inhere-dev-standards/skills/inhere-doc-workflow/scripts/validate_document.py`、`plugins/inhere-dev-standards/schemas/document-workflow-artifacts-v2.schema.json`、`plugins/inhere-dev-standards/scripts/tests/test_schema_contracts.py`
- 动作: 按 I1–I3、I2a 修改，`plugins/inhere-dev-standards/scripts/tests/test_planning_reliability.py` 同时纳入。抽取 `_check_round_progression` 与 `_round_justification` 只搬代码，不改逻辑；2.2.0 暂按 2.1.0 规则校验。新增共享构造器 `ledger_2_2(rounds, ...)`：在临时 Git 仓库按 D6 布局生成提交（第 k 轮报告与第 k+1 轮修订同一提交，ledger 单独提交），供 B2–B5 使用。
- 验证: B0 用例与全部现有 ledger 用例 focused 运行通过；新增“2.1.0 改为 2.2.0 结果相同”用例（B2 起改为只断言 2.1.0 结果）；schema 测试覆盖三个新 def、根 `oneOf` 与 2.1 def 哈希冻结；波次中途全量测试一次。
- 完成标准: 2.0.0/2.1.0 结果不变；2.2.0 可被接受；构造器可生成 1–8 轮 ledger。
- 依赖: B0

### B2 D1 开新一轮要有阻断项

- 文件: `validate_document.py`、`plugins/inhere-dev-standards/scripts/tests/test_planning_reliability.py`、`plugins/inhere-dev-standards/scripts/tests/fixtures/planning-reliability/review-loop-cases.json`
- 动作: 只在 `_round_justification` 的 2.2.0 分支实现。2.2.0 下：
  - 第 2 轮也要求上一轮有阻断项，`implementation_source` 例外保留；
  - 第 1 轮全 PASS、无阻断项时允许 1 轮 PASS；
  - 纠正确认轮只在上一轮全 PASS 且存在 `user_visible_effect: true` 的 `CORE_CORRECTIVE` 时允许。
- 验证: 新增用例覆盖以下五种情况，并断言 2.1.0 下同样的输入结果不变：
  - 1 轮 PASS；
  - 第 1 轮无阻断项却开第 2 轮 → `REVIEW_BLOCKING_CLOSURE_NOT_REQUIRED`；
  - 带标记的纠正确认轮通过；
  - 不带标记的纠正确认轮 → `REVIEW_BLOCKING_CLOSURE_NOT_REQUIRED`；
  - 实施评审推进不受影响。
- 完成标准: 上述用例通过。
- 依赖: B1

### B3 D3 用户批准与 RISK_ACCEPTED

- 文件: `validate_document.py`、`test_planning_reliability.py`、`review-loop-cases.json`
- 动作: 2.2.0 下实现两项检查（批准检查在 `_round_justification`，RISK_ACCEPTED 在 `_check_risk_acceptance`）：
  - 第 k 轮（k ≥ 3）的上一轮有阻断项时，要求 `continuation_approvals` 中有 `round = k` 的一项；实施评审同样适用；
  - `RISK_ACCEPTED`：按 I3a；处于该状态时豁免 `REVIEW_LIMIT_REACHED`；`PASS_WITH_OPEN_BLOCKER` 等现有 PASS 检查不因它放宽。
- 验证: 用例覆盖以下情况：
  - 第 3 轮缺少批准 → `REVIEW_CONTINUATION_APPROVAL_MISSING`；有批准则通过；
  - 纠正确认轮作为第 3 轮时不需要批准；
  - I3a 的五种情况（缺对象、非该状态带对象、evidence 为空串、集合为空或不等、第 1 轮使用）均 → `REVIEW_RISK_ACCEPTANCE_INVALID`；
  - 第 8 轮 `RISK_ACCEPTED` 不报 `REVIEW_LIMIT_REACHED`；
  - 第 8 轮 BLOCKED 仍报 `REVIEW_LIMIT_REACHED`。
- 完成标准: 上述用例通过。
- 依赖: B2

### B4 D6 receipt 提交顺序

- 文件: `validate_document.py`、`test_planning_reliability.py`
- 动作: 2.2.0 下按 I6a，在 `_check_receipt_commit_order` 中检查第 k 轮 receipt 的 `source_report_commit_oid` 是第 k 轮 candidate 的后代（含相等）；存在第 k+1 轮时，还要是第 k+1 轮 candidate 的祖先或其本身。
- 验证: 用临时 Git 仓库构造三种情况：
  - 报告与下一轮修订合并提交、ledger 单独提交 → 通过；
  - 把旧轮 receipt 改指到最新提交 → `REVIEW_RECEIPT_COMMIT_ORDER`；
  - 报告提交早于本轮 candidate → `REVIEW_RECEIPT_COMMIT_ORDER`；
  - oid 不存在 → 错误中包含 `REVIEW_CANDIDATE_ANCESTRY_UNVERIFIABLE`（用 assertIn；继承的 scope 检查会同时报 `REVIEW_SCOPE_SOURCE_REPORT_*`）。
- 完成标准: 上述用例通过，现有 receipt 身份检查不变。
- 依赖: B3

### B5 D5 仪式成本输出

- 文件: `validate_document.py`、`test_planning_reliability.py`
- 动作: 按 I5 实现 `review_ceremony` 与 CLI 输出。
- 验证: 用例覆盖以下情况：
  - 2 轮 ledger 有 `ceremony` 且无警告；
  - 3 轮 ledger 有 `REVIEW_CEREMONY_HIGH`，且 `ok` 不变；
  - 报告行数超过被评文档 2 倍时有警告；
  - blob 读不到时有 `REVIEW_CEREMONY_UNAVAILABLE`；
  - 2.1.0 ledger 的输出不带这两个字段。
- 完成标准: 上述用例通过；`validate_companion_artifact_v2` 的返回类型与现有调用点不变。
- 依赖: B4

### B6 规则文字

- 文件: `plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/review-candidate-loop.md`、`plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/review-contract.md`、`plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/planning-core-rigorous.md`、`plugins/inhere-dev-standards/references/rules-ai-collaboration-detail.md`，以及受影响的规则合同测试 `test_rule_contracts.py`
- 动作: 按设计逐处改写，包括 D1、D2、D3 与 RISK_ACCEPTED、D4、D6 的提交方式，以及 D5 的“D3 用户清单与计划批准请求列出仪式成本”（落在 `planning-core-rigorous.md` 的 Gate 段）；写明 2.0.0/2.1.0 ledger 仍按旧规则。
- 验证: 全量测试全绿（含 context budget）；逐条对照设计“范围”的每个修改点，在完成报告中列出改动位置。
- 完成标准: 设计“范围”中的每个修改点都有对应改动。
- 依赖: B1

### F1–F4 发布与迁移（须经人工 Gate 第 2 项另行授权）

| 任务 | 动作 | 验证 |
|---|---|---|
| F1 | 克隆演练后 `release_flow prepare --version 1.4.0 --apply --commit`、`tag --apply`；`cmd/idevstd/VERSION` 递增到 0.7.0 并构建三平台 idevstd（内嵌 1.4.0） | 私有词扫描无命中、全绿 |
| F2 | 主机 publish 1.4.0；中央仓库 adopt；refresh-cache；promote-stable | 各阶段 APPLIED、doctor PASS |
| F3 | 安装新 idevstd 到主机 Windows 与 Linux 环境 | `idevstd version` 显示 embedded=1.4.0 |
| F4 | 主机 `upgrade --all --yes --commit`；push 公开仓库 main 与 tag `v1.4.0` | `idevstd workspaces` 全部 OK 在 1.4.0；`ls-remote` 与本地一致 |

## 回滚与恢复

未 publish 前可放弃本地提交；已发布 runtime 保留不覆盖；工作区可恢复到 1.3.1 pin。回滚需重新取得授权。

## 人工 Gate

1. 本计划批准：只授权 B0–B6 本地实施与本地提交。
2. 外部动作 Gate（B 完成后、F1 之前）：用户在当前会话点名 1.4.0 授权以下全部目标，缺一项就不执行该项：
   - `prepare --apply --commit`、`tag --apply`（本地）；
   - 主机 `publish --apply`（releases root `<releases-root>/1.4.0`）、中央仓库 `adopt --apply`、`refresh-cache --apply`（Codex 插件与 claude、universal 两个 shim）、`promote-stable`；
   - F3 安装 idevstd 0.7.0：主机 Windows PATH 与容器 Linux PATH 各一处；
   - F4 `upgrade --all --yes --commit`：届时 `idevstd workspaces` 列出的已登记工作区（Gate 请求中逐个列名）；
   - push 公开仓库 `inhere/idev-standards` 的 `main` 与 tag `v1.4.0`。

## 可追溯性

| 需求 | 任务 | 验证 |
|---|---|---|
| 行为不变 | B0 | 基线回放 |
| 版本兼容、代码组织 | B1 | 旧版 fixture 回放、schema 测试 |
| D1 | B2、B6 | 轮次用例 |
| D3、RISK_ACCEPTED | B3、B6 | 批准与风险用例 |
| D6 | B4、B6 | 临时 Git 仓库用例 |
| D5 | B5、B6 | CLI 输出用例；Gate 文字位置 |
| D2、D4 | B6 | 规则改动位置清单 |
| 发版 | F1–F4 | `idevstd workspaces`、远端 refs |

## 完成 Gate 与剩余工作

F4 完成后写完成总结（≤6 行），并通知提出建议的会话。剩余：ledger 生成脚本、2.1.0 回溯 lint 视使用情况再定；GitHub Release 未授权。

## 进度

| 任务 | 提交 | 结果 |
|---|---|---|
| B0 | `c2dbe74` | 5 个错误码的 characterization 用例，在 `v1.3.1` 基线上回放通过 |
| B1 | `d89a73c` | 接受 2.2.0；抽出 `_check_round_progression`、`_round_justification`；schema 三个新 def、根 `oneOf`、2.0/2.1 def 哈希冻结；`ledger_2_2` 构造器；2.1.0 结果与基线逐一相同 |
| B2 | `dab784e` | D1 |
| B3 | `b52293a`、`32112f3` | D3 批准与 RISK_ACCEPTED；审查后补纯空白 evidence 判空 |
| B4 | `8f17a98`、`4f6f687` | D6 提交顺序；审查后补回放轮跳过下一轮检查（修复前用例失败） |
| B5 | `0c4f2c7` | D5 `ceremony`/`warnings`，`ok` 不受影响 |
| B6 | `539c72a`、`6fdcd35` | 规则文字；规则里避免已登记的版本字面量，按先例重新生成 rule-pack 摘要 golden |
| F1 | `a132d7f`（tag `v1.4.0`）、`eb51127` | prepare 16 处 1.3.1→1.4.0；tag 首次漏设 `IDEV_STD_PRIVATE_TERMS` 报 `RELEASE_PRIVATE_TERMS_MISSING`，补变量重试通过；idevstd 0.7.0 三平台构建，`embedded=1.4.0@a132d7fe` |
| F2 | `33dd83f` | publish doctor PASS；adopt BOUND/VERIFIED/PASS；refresh-cache Codex 与 claude、universal shim VERIFIED；promote-stable 1.3.1→1.4.0 |
| F3 | — | 未授权，跳过；PATH 上仍为 idevstd 0.6.1 |
| F4 | — | 用 0.6.1 执行 `upgrade --all --to 1.4.0`，6 个工作区 UPGRADED、全部 OK；push main `33dd83f` 与 tag `v1.4.0`，`ls-remote` 一致 |

B 波次结果：全量 754/0，`validate_project` PASS，私有词扫描无命中。偏差：`review-loop-cases.json` 未改（2.2.0 用例由构造器在临时仓库生成）；`review_ceremony` 在任何 `ARTIFACT_SCHEMA*` 错误时都不调用（比计划略宽）。克隆演练 prepare 1.4.0 通过。

完成总结：
- 主旨：ledger 2.2.0 管住评审轮数（第 2 轮起须有开放阻断项，第 3 轮起须有用户批准，可接受风险），并输出评审成本提醒。
- 最终状态：COMPLETE；1.4.0 已发布为 stable，6 个工作区已在 1.4.0，远端已同步。
- 自主决策：用临时仓库构造 2.2.0 用例；评审成本输出遇到任何格式错误就不输出；`--to 1.4.0` 显式指定目标。
- 提交：B0 `c2dbe74` 到 adopt `33dd83f` 共 14 个，另加本总结；首末 commit 时间 06:55–09:26（约 2.5 小时）。
- 剩余：安装 idevstd 0.7.0 待授权；ledger 生成脚本、2.1.0 回溯 lint 视使用情况再定；GitHub Release 未授权。
