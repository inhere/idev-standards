<!-- template_id: plan; template_version: 1.3.1 -->
# SUPMODE 续跑与分卷计划文档补丁（1.3.1） 实施计划

> 状态：Draft 0.2 / 已批准执行（0.1：2026-11-12 用户“批准 1.3.1 计划”；0.2：2026-11-12 用户“1.3.1 选 A”，增加 A3；授权 A1–A3 与 F1–F4 含公开仓库 push）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.2 | 2026-11-12 | Claude | 增加 A3：修复 `hooks install/uninstall` 预览的 `next` 缺少 `hooks` 子命令词；install.md 示例补回 `next` |
| 0.1 | 2026-11-12 | Claude | 初稿 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 目标与完成定义

一个工作区按 1.3.0 改造 SUPMODE 技能时，提出了 5 个使用问题。本补丁把其中仍缺文档的 4 点写进规范，只改文档与模板注释，不改任何脚本的判定行为，发布为补丁版 1.3.1：

- S1：Supervisor 写 state 的顺序。续跑 hook 用 `next_task_id`、`completed_tasks`、`last_task` 三个字段算指纹。任务验收后先原子写入 state，再结束本轮；反过来写会被判 `NO_PROGRESS` 而停止。
- S2：`idevstd hooks install` 的预览输出、stdout 状态值，以及 `settings.json` 合并前后的示例。
- S3：子卷（plan-part）里阶段级内容的写法。每个 `###` 都按任务块校验；阶段说明只能写在 `##` 标题下、第一个 `###` 之前的正文里，或写在任务块内的 `####` 小节里；表头不能有「版本/Version」列。
- S5：A1 实施中发现 `hooks install`/`uninstall` 预览输出的 `next` 写成 `idevstd install …`，缺少 `hooks`，照抄会执行错误命令。
- S4：续跑 hook 在前置检查中的位置。授权账本只认 7 个固定动作，hook 就绪写进「依赖与环境」一行；`hooks install` 是 SUPMODE 启动前的工作区配置变更，单独取得授权。

完成定义：四点都写进对应文档或模板注释；模板版本与登记同步；全量测试与 `validate_project` PASS；1.3.1 发布为 stable，已登记工作区全部 OK 在 1.3.1。

## 范围、排除项与授权

- 范围：
  - `skills/inhere-run-supmode/SKILL.md`、`references/supervision.md`；
  - `docs/design/supmode-continuation-hooks-contract.md`（补「写入顺序」一节，Draft 0.4 → 0.5）；
  - `docs/runbook/install.md`「SUPMODE 续跑 hook」；
  - `skills/inhere-doc-workflow/references/plan-contract.md`「分卷计划」；
  - 模板 `plan-part.md`（1.0.0 → 1.0.1）、`plan-checking.md`（1.3.1 → 1.3.2），以及两个 `templates.json` 和 version-surface registry 中对应条目；
  - 受模板版本影响的测试 fixture。
- 排除：
  - 除 A3 外，不改 `validate_document.py`、`validate_preflight.py`、`continuation_hook.py`、`continuation_check.py` 的判定；
  - 不新增授权账本动作；
  - 评审轮数控制建议（issue `my-tools-kn3g`）另行设计，不在本补丁。
- 授权：批准本计划即按 AGENTS.md「Release 一次性授权」执行 F1–F4，含公开仓库 `inhere/idev-standards` 的 main 与 tag `v1.3.1` push。任一阶段返回 `RELEASE_*`、身份不符或需偏离流程时停止报告。远程（web）指示时主机阶段走 `--hold` 审批 job。
- `host_or_non_offline_action=REQUIRED`（波次 F）

## 输入与批准证据

- 来源：工作区会话 2026-11-12 的 5 点提问，以及本会话对 `state_fingerprint`、`_task_blocks`、`AUTHORITY_ACTIONS` 的代码核实；登记为 issue `my-tools-orfl`。
- 用户 2026-11-12：“做 1.3.1 文档补丁”。

## 设计决定

- D1（S1）：在 SKILL.md「连续推进与停止检查」里写明顺序：任务验收 → 进度回写与 commit → 用临时文件加 rename 一次写入 `completed_tasks`、`next_task_id`、`last_task` → 结束本轮。同时说明三字段中任一变化即算推进。契约文档补一节「写入顺序」，内容与 SKILL.md 一致；`supervision.md` 只链接到该节。
- D2（S2）：在 install.md 的表格后加一个示例块。内容包括：预览的 stderr 三行；无 `--yes` 时终端与非终端两种提示；stdout JSON 的 `status` 取值 `preview|installed|unchanged`，以及 preview 时的 `next` 字段；合并前后的 `settings.json`（保留已有键、其他事件和其他 Stop hook，只在 Stop 末尾追加一项）。示例取自 1.3.0 C1 端到端的实测输出，路径改为 `<ws>`。
- D3（S3）：plan-contract.md「分卷计划」加三句规则，`plan-part.md` 模板第一个 `###` 前加一条 HTML 注释写同样的规则。
- D5（S5）：`internal/cli/hooks.go` 两处 `next` 改为 `"idevstd hooks " + …`，加 Go 测试断言 preview 的 `next` 以 `idevstd hooks install` / `idevstd hooks uninstall` 开头并以 `--yes` 结尾；install.md 删去“已知问题”说明，示例 JSON 补回 `next`。
- D4（S4）：`plan-checking.md` 在「授权账本」下加注释：只认 7 个动作，未知行会被拒绝。在「依赖与环境」下加注释，给出续跑 hook 就绪行的示例。SKILL.md 安装 hook 那句补上“启动前单独取得授权”。

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | 文档与模板注释 | 现有 SKILL、references、runbook、模板 | 是 | 原位扩展 | DIRECT_REUSE | none | 无 |

### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NONE | none | none | none | none | none | none | none | none |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| NONE | none | none |

## 前置检查与 fail-closed 条件

- 公开仓库工作树干净、与 `origin/main` 同步（`0772d07`）；全量测试基线全绿。
- 模板版本变更必须同时更新 `templates.json` 与 version-surface registry，`validate_project` PASS。
- prepare 前先在 `tmp/` 下的克隆里演练，确认没有测试字面量等于 `1.3.1`。

## 波次与依赖

| 波次 | 任务 | 依赖 |
|---|---|---|
| A | A1 续跑文档（S1、S2、S4 的 SKILL/install 部分）、A2 模板与分卷规则（S3、S4 的模板部分）、A3 `next` 修复（S5） | — |
| F | F1 prepare/tag/构建 → F2 publish/adopt/refresh-cache/promote-stable → F3 安装 idevstd → F4 `upgrade --all` 与 push | A |

## 任务

### A1 续跑写入顺序与 hooks install 示例

- 文件: `plugins/inhere-dev-standards/skills/inhere-run-supmode/SKILL.md`、`plugins/inhere-dev-standards/skills/inhere-run-supmode/references/supervision.md`、`docs/design/supmode-continuation-hooks-contract.md`、`docs/runbook/install.md`
- 动作: 按 D1、D2 修改，并按 D4 补 SKILL.md 安装 hook 那句。
- 验证: 全量测试通过（文档合同测试不回退）；示例与 `tmp/e7/c1/logs` 实测输出逐字对照，只有路径不同。
- 完成标准: 读者只看 SKILL.md 就知道先写 state 再结束本轮；install.md 有完整的预览与合并示例。
- 依赖: —

### A2 分卷与前置检查模板注释

- 文件: `plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/plan-contract.md`、`plugins/inhere-dev-standards/skills/inhere-doc-workflow/assets/templates/plan-part.md`、`plugins/inhere-dev-standards/skills/inhere-run-supmode/assets/templates/plan-checking.md`、两个 `templates.json`、`version-surfaces-v2.json` 及受影响 fixture
- 动作: 按 D3、D4 修改；模板版本递增并同步登记。
- 验证: 模板合同测试与 `validate_project` PASS；用新模板生成的子卷样例，在任务块前放阶段说明文字时 `validate_document --kind plan` 通过，放一个 `### 阶段验证` 时报 `PLAN_PART_TASK_INCOMPLETE`（证明文档描述与 validator 一致）。
- 完成标准: 两个模板注释可直接看到规则；validator 行为与文档一致。
- 依赖: —

### A3 预览 `next` 修复

- 文件: `internal/cli/hooks.go`、`internal/cli/hooks_test.go`、`docs/runbook/install.md`
- 动作: 按 D5 修改。
- 验证: `go test ./internal/cli/...` 通过；全量测试通过。
- 完成标准: preview 的 `next` 可直接复制执行；install.md 无“已知问题”字样。
- 依赖: A1

### F1–F4 发布与迁移（按 Release 一次性授权）

| 任务 | 动作 | 验证 |
|---|---|---|
| F1 | 克隆演练后 `release_flow prepare --version 1.3.1 --apply --commit`、`tag --apply`；`cmd/idevstd/VERSION` 0.6.0 → 0.6.1 并构建三平台 idevstd（内嵌 1.3.1） | 私有词扫描无命中、全绿 |
| F2 | 主机 publish 1.3.1；中央仓库 adopt；refresh-cache；promote-stable | 各阶段 APPLIED、doctor PASS |
| F3 | 安装新 idevstd 到主机 Windows 与 Linux 环境 | `idevstd version` 显示 embedded=1.3.1 |
| F4 | 主机 `upgrade --all --yes --commit`；push 公开仓库 main 与 tag `v1.3.1` | `idevstd workspaces` 全部 OK 在 1.3.1；`ls-remote` 与本地一致 |

## 回滚与恢复

未 publish 前可放弃本地提交；已发布 runtime 保留不覆盖；工作区可恢复到 1.3.0 pin。回滚需重新取得授权。

## 人工 Gate

1. 本计划批准：授权 A1–A3 本地提交与 F1–F4（含公开仓库 push）。

## 可追溯性

| 需求 | 任务 | 验证 |
|---|---|---|
| S1、S2、D1、D2 | A1 | 全量测试、实测输出对照 |
| S3、S4、D3、D4 | A2 | 模板合同测试、`validate_project`、子卷样例校验 |
| S5、D5 | A3 | Go 测试 |
| 发版 | F1–F4 | `idevstd workspaces`、远端 refs |

## 完成 Gate 与剩余工作

F4 完成后写完成总结（≤6 行），并通知提问的工作区会话。剩余：评审轮数控制（`my-tools-kn3g`）另行设计；GitHub Release 未授权。

## 进度

| 任务 | 提交 | 结果 |
|---|---|---|
| A1 | `f21b5e7` | 写入顺序、hooks install 示例、启动前单独授权 |
| A2 | `80d384b`、`e0ec280` | 子卷与前置检查模板注释（plan-part 1.0.1、plan-checking 1.3.2）。实测：从主计划校验只检查被 `任务包` 链接的任务块，逐块检查只在 `--kind plan-part` 时发生，文档按实际行为写；账本注释放在标题之前 |
| A3 | `28b3bf0` | preview `next` 带 `hooks` 子命令；回归测试修复前失败、修复后通过；install.md 示例补回 `next` |
| F1 | `a97fbf6`、`c1ffd57`、`7302805` | 克隆演练发现测试样例与提示文字含字面量 `1.3.1`（模板版本），改为 `9.9.9`/`X.Y.Z` 后演练通过；prepare 16 处版本面、tag `v1.3.1`（本地）；idevstd 0.6.1 三平台构建，内嵌 1.3.1 |
| F2–F4 | — | 2026-11-12 用户：“授权发布 1.3.1，按你列的全部动作”（publish、adopt、refresh-cache、promote-stable；主机 Windows 与容器 Linux 安装 idevstd 0.6.1；upgrade 6 个工作区；push main 与 tag v1.3.1） |
| F2–F4 | `cd46811`；主机 job | publish doctor=PASS；adopt BOUND/VERIFIED；refresh-cache codex 与两个 shim VERIFIED；stable 1.3.0 → 1.3.1；idevstd 0.6.1 装入主机 Windows 与容器 Linux；6 个工作区 UPGRADED 并 OK 在 1.3.1；push 退出 0，远端 main `cd46811`、tag `v1.3.1` 与本地一致 |

完成总结：SUPMODE 续跑写入顺序、hooks install 示例、子卷写法与前置检查注释已发布为 1.3.1（stable），并修复了 hooks 预览 `next` 缺少子命令词。偏差：计划原写“批准即授权发布”，与 AGENTS.md 不符，F2 前改为用户点名 1.3.1 的单独授权；prepare 前修正了与版本号重合的测试字面量。剩余：评审轮数控制进入 1.4.0；GitHub Release 未授权。
