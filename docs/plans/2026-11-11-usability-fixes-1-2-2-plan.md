<!-- template_id: plan; template_version: 1.3.0 -->
# 诊断与模板易用性修补（1.2.2 补丁） 实施计划

> 状态：Draft 0.1 / 已批准执行（2026-11-11 用户：“批准 1.2.2 计划”；授权 A1–A3 与 F1–F4 含公开仓库 push）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-11-11 | Claude | 初稿 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 目标与完成定义

处理一个长 SUPMODE 计划使用反馈中改动小、不改语义的四项，发布补丁版 1.2.2：

- U1（反馈 #1）：git candidate 校验只读已提交 blob；失败诊断要说明读取来源，并在工作树对该文件有未提交改动时提示。
- U2（反馈 #2）：`plan-checking.md` 的三条隐含约束（candidate 只能是 CLI 输出的四字段对象且 `git_root` 为绝对路径；WARN 行须含 rationale/non-blocking/原因/理由；singleton 字段恰好一次）写进模板注释。
- U3（反馈 #3）：`resolve` 与 `load` 的参数不对称、`validate_document` 无可用帮助。
- U4（反馈 #8）：plan 模板任务块增加可选字段“推荐执行者”和“共享文件负责人”。

完成定义：四项各有测试或模板合同测试覆盖；1.2.2 发布为 stable，已登记工作区全部 OK 在 1.2.2。

## 范围、排除项与授权

- 范围：`scripts/git_candidate_revision.py` 的诊断输出；`skills/inhere-run-supmode/assets/templates/plan-checking.md`；`skills/inhere-load-standards/scripts/standards.py` 的 `resolve` 参数；`idevstd script` 的帮助转发或 `validate_document.py` 的 `--help`；plan 模板与 `templates.json`、版本面 registry 中 plan 模板条目；对应测试。
- 排除：不改任何错误码的判定条件，不放宽 candidate 校验，不读取工作树内容作为校验依据；反馈 #4、#6、#7 进入 1.3.0，#5、#10 暂缓，#9 已有（`UNRESOLVED_PLACEHOLDER`）。
- 授权：批准本计划即按 AGENTS.md「Release 一次性授权」执行 F1–F4，含公开仓库 `inhere/idev-standards` 的 main 与 tag `v1.2.2` push。任一阶段返回 `RELEASE_*`、身份不符或需偏离流程时停止报告。远程（web）指示时主机阶段走 `--hold` 审批 job。
- `host_or_non_offline_action=REQUIRED`（波次 F）

## 输入与批准证据

- 来源：另一工作区会话 2026-11-11 转交的 10 条反馈；本会话分类结果。
- 用户 2026-11-11：“#4 还需补 codex, suga 的 hook 支持，放 1.3.0; 选几个简单的先做 1.2.2 补丁，再做 1.3.0”。

## 设计决定

- D1（U1）：候选诊断增加 `subject_source: "committed"`；若 `git status --porcelain -- <subject_path>` 显示该文件有未提交改动，增加 `worktree_dirty: true` 与一句提示（“校验读取的是 commit 中的版本；工作树改动需先提交并使用新 candidate”）。只增字段，不改 `cause_code`；Git 不可用时省略 `worktree_dirty`，不报错。
- D2（U2）：只加 HTML 注释，不改模板结构；模板版本按其现行版本递增一个 patch 位，同步 `templates.json` 与 registry。
- D3（U3）：`resolve` 接受 `--thinking-mode` 并忽略于 verify 投影（与 `load` 对称，不改变输出）；`idevstd script <name> --help` 把 `--help` 转发给白名单脚本，`validate_document.py` 使用 argparse 已有的帮助。如转发涉及 Go 侧改动，`cmd/idevstd/VERSION` 一并递增。
- D4（U4）：plan 模板任务块增加两行可选注释字段：`推荐执行者`、`共享文件负责人`；validator 不强制，模板版本 1.3.0 → 1.3.1。

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | 候选诊断、模板注释、参数解析 | `candidate_diagnostic`、`REPAIR_HINTS`、`standards.py` argparse、`idevstd script` 分发、现有模板 | 是 | 原位扩展 | DIRECT_REUSE | none | 无 |

### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NONE | none | none | none | none | none | none | none | none |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| NONE | none | none |

## 前置检查与 fail-closed 条件

- 公开仓库工作树干净、与 `origin/main` 同步；全量测试基线 676/0。
- 模板版本变更必须同时更新 `templates.json` 与 version-surface registry，`validate_project` PASS。

## 波次与依赖

| 波次 | 任务 | 依赖 |
|---|---|---|
| A | A1 诊断（U1）、A2 模板（U2、U4）、A3 参数与帮助（U3） | — |
| F | F1 prepare/tag/构建 → F2 publish/adopt/refresh-cache/promote-stable → F3 安装 idevstd → F4 `upgrade --all` 与 push | A |

## 任务

### A1 候选诊断读取来源

- 文件: `plugins/inhere-dev-standards/scripts/git_candidate_revision.py` 及其测试
- 动作: 按 D1 在 `candidate_diagnostic` 与 `validate_document` 输出的候选诊断中增加字段。
- 验证: 测试覆盖 clean 与 dirty 两种工作树；错误码不变。
- 完成标准: dirty 时诊断含 `worktree_dirty: true` 与提示，clean 时只有 `subject_source`。
- 依赖: —

### A2 模板注释与可选字段

- 文件: `skills/inhere-run-supmode/assets/templates/plan-checking.md`、`skills/inhere-doc-workflow/assets/templates/plan.md`、两个 `templates.json`、`version-surfaces-v2.json`
- 动作: 按 D2、D4 修改；模板版本递增并同步登记。
- 验证: 模板合同测试与 `validate_project` PASS；`validate_preflight` 现有 fixture 不变。
- 完成标准: 三条约束与两个可选字段可在模板中直接看到。
- 依赖: —

### A3 参数对称与帮助

- 文件: `skills/inhere-load-standards/scripts/standards.py`；如需要 `internal/` 下 `script` 分发与 `cmd/idevstd/VERSION`
- 动作: 按 D3 修改。
- 验证: `resolve --response verify --thinking-mode rigorous` 退出码 0 且输出与不带该参数时相同；`idevstd script validate_document --help` 打印用法。
- 完成标准: 两条命令行为如上，有测试覆盖。
- 依赖: —

### F1–F4 发布与迁移（按 Release 一次性授权）

| 任务 | 动作 | 验证 |
|---|---|---|
| F1 | `release_flow prepare --version 1.2.2 --apply --commit`、`tag --apply`；`cmd/idevstd/VERSION` 递增并构建三平台 idevstd（内嵌 1.2.2） | 扫描无命中、全绿 |
| F2 | 主机 publish 1.2.2；中央仓库 adopt；refresh-cache；promote-stable | 各阶段 APPLIED、doctor PASS |
| F3 | 安装新 idevstd 到主机 Windows 与 Linux 环境 | `idevstd version` 显示 embedded=1.2.2 |
| F4 | 主机 `upgrade --all --yes --commit`；push 公开仓库 main 与 tag `v1.2.2` | `idevstd workspaces` 全部 OK 在 1.2.2；`ls-remote` 与本地一致 |

## 回滚与恢复

未 publish 前可放弃本地提交；已发布 runtime 保留不覆盖；工作区可恢复到 1.2.1 pin。回滚需重新取得授权。

## 人工 Gate

1. 本计划批准：授权 A1–A3 本地提交与 F1–F4（含公开仓库 push）。

## 可追溯性

| 需求 | 任务 | 验证 |
|---|---|---|
| U1、D1 | A1 | dirty/clean 诊断测试 |
| U2、U4、D2、D4 | A2 | 模板合同测试、`validate_project` |
| U3、D3 | A3 | 参数与帮助测试 |
| 发版 | F1–F4 | `idevstd workspaces`、远端 refs |

## 完成 Gate 与剩余工作

F4 完成后写完成总结（≤6 行）并通知提出反馈的会话。剩余：1.3.0（#4 Claude/Codex/suga hook 安装支持、#6 分卷计划、#7 修订与进度判定表）另行设计；GitHub Release 未授权。

## 进度

| 任务 | 提交 | 结果 |
|---|---|---|
| A1 | `e4acb96` | 候选诊断增加 `subject_source`，工作树有未提交改动时增加 `worktree_dirty` 与提示；错误码不变 |
| A2 | `197df10` | plan-checking 模板写明三条约束；plan 模板增加两个可选字段；两个模板 1.3.0 → 1.3.1 |
| A3 | `e4779bb` | `resolve` 接受 `--thinking-mode`，输出不变；`idevstd script <name> --help` 原本已转发，补 Go 测试 |
| F1 | `a32f4df`、`2895722` | prepare 16 处版本面（模板未被带动）；tag `v1.2.2`；idevstd 0.5.3 |
| F2–F4 | adopt 提交见 `git log`；主机 job | publish doctor=PASS；refresh-cache、stable、安装、`upgrade --all` 与 push 见完成总结 |

完成总结：四项易用性修补已发布为 1.2.2（stable），工作区升级与公开仓库 push 由主机 job 完成。剩余：1.3.0（#4 hook 安装支持、#6 分卷计划、#7 判定表）。
