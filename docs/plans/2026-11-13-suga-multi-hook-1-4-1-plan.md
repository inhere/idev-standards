<!-- template_id: plan; template_version: 1.3.1 -->
# suga 多命令 hook 适配（1.4.1） 实施计划

> 状态：Draft 0.1 / COMPLETE（F 波次 2026-11-13 用户经 web 授权“授权发布 1.4.1：…安装 idevstd 0.7.1；upgrade 6 个工作区…；push main 和 tag v1.4.1”，主机阶段走 hold 审批 job；2026-11-13 用户：“批准 1.4.1 计划 0.1，真实 suga 验证做，推送等发布一起”；只授权 A1–A3 本地实施与提交、A3 只写 tmp 的主机验证）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-11-13 | Claude | 初稿 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 思考模式、scope freeze 与停止条件

- 严谨型。核心目标：`idevstd hooks install|check|uninstall --agent suga` 改用 suga v0.56.0 的 `hooks.commands`，续跑 hook 与已有的 `hooks.command`（例如 gofer hook）同时生效。
- scope freeze：只改 suga 分支与相关文档；Claude、Codex 分支和 `continuation_hook.py` 的判定不动。
- review budget：本计划一轮评审；第 1 轮有阻断时修订后做一次闭合确认，仍有阻断交用户决定。
- 停止条件：suga 的实际行为与下文「输入」不符（键名、形状、受保护规则）时停止报告。

## 目标与完成定义

现状：`hooks install --agent suga` 打印 `suga config set hooks.command '[…continuation_hook…]'`。照做会替换掉原有的 `hooks.command`（通常是 gofer hook）；已被占用时 idevstd 只报冲突、不给命令。suga v0.56.0 新增 `hooks.commands` 条目列表，可与 `hooks.command` 共存。

完成定义：

- S1：未安装时，install 打印的命令把续跑 hook 写进 `hooks.commands`，不碰 `hooks.command`；`hooks.command` 被其他工具占用不再算冲突。
- S2：`hooks.commands` 已有其他条目时，不给会整体覆盖的 `set` 命令，改为给出要追加的 YAML 片段，提示编辑 config.yaml 或先 `get` 再 `set`。
- S3：check 在 `hooks.commands` 或旧的 `hooks.command` 中找到续跑 hook 都报已安装；旧位置另提示可迁移。
- S4：uninstall 对两个位置分别给出移除办法。
- S5：输出与文档写明需要 suga v0.56.0 及以上。
- S6：用构造的 SUPMODE 状态验证续跑 hook 在 `--agent suga` 下返回 `{"decision":"block",…}`；条件允许时再用真实 suga 跑一次。
- 全量测试、Go 测试、`validate_project` PASS；1.4.1 发布为 stable，已登记工作区全部 OK 在 1.4.1。

## 范围、排除项与授权

- 范围：`internal/cli/hooks.go` 的 suga 部分与 `hooks_test.go`；`docs/runbook/install.md`「SUPMODE 续跑 hook」；`docs/design/supmode-continuation-hooks-contract.md` 中 suga 的描述（如有）。
- 排除：不替用户执行 `suga config set`，不写 suga 配置文件；不改 Claude、Codex 分支；不改 `continuation_hook.py`；不引入 YAML 依赖。
- 授权：批准本计划只授权 A1–A3 的本地实施与本地提交。F 波次须在 A 完成后经「人工 Gate」第 2 项由用户点名 1.4.1 另行授权。任一阶段返回 `RELEASE_*`、身份不符或需偏离流程时停止报告。
- `host_or_non_offline_action=REQUIRED`（波次 F；A3 的真实 suga 验证在主机执行，只写 `tmp/`）

## 输入与批准证据

- suga 会话 2026-11-13 的说明（suga v0.56.0，issue `suga-5xmf`）：`hooks.commands` 为条目列表，每条只有 `command`（参数列表）和可选 `timeout_ms`；与 `hooks.command` 共存；Stop 时任一条返回 block 即续跑；该键受保护，在 suga 会话内或 stdin 非终端时 `config set` 退出 2；`set` 整体替换原值，`get` 返回单行 flow YAML；≤ v0.55.0 不认该键。
- 主机已装 suga 0.56.0（`suga version`，2026-11-13）。
- 用户 2026-11-13：“1.4.1 suga 多命令 hook 补丁先出计划”。

## Workspace baseline

- Git root：中央仓库（公开仓库 `inhere/idev-standards` 的本地检出），branch `main`，起草时 HEAD `86650ab`（1.4.0 完成总结，本地）；`origin/main` 为 `33dd83f`。
- 工作树：干净；提交前核对 `git status --short`，只纳入本任务文件，禁止 amend/rebase/reset。
- expected symbols：`sugaState`、`readSuga`、`parseSugaHooksCommand`、`sugaReport`、`hooksCheck` 的 suga 分支，常量 `sugaSetCommand`、`sugaSetTimeout`、`sugaUnsetCommand`、`sugaNote`；测试 `TestHooksSugaPrintsCommandsDetectsConflictAndWritesNothing`。
- `cmd/idevstd/VERSION` 为 0.7.0（已构建未安装）；F1 递增到 0.7.1。
- 运行目录：以下命令均在 Git root 运行。focused：`go test ./internal/cli/ -run Suga`；全量：`python3 scripts/run_tests.py`（要求干净 HEAD）。

## 设计决定

- D1 读取：扩展现有逐行读取器，新增 `parseSugaHooksCommands(text) []sugaEntry`，读 `hooks:` 下的 `commands:`。条目支持 `- command: [..]` 与 `- command:` 加缩进块列表两种写法，以及 flow 形式 `commands: [{command: [..], timeout_ms: N}]`（`config get`/`set` 产生的形状）。`sugaEntry{tokens []string, timeoutMS int}`。无法识别的写法视为“有条目但不可解析”，不猜测。
- D2 判定：`sugaState` 增加 `entries`、`entriesUnparsed`。`ours` 拆为 `inCommands`（某条目 tokens 等于 `hookCommand("suga")`）与 `inLegacy`（现有逻辑）。
- D3 install 输出（只打印，`status` 取值不变：`installed|not installed`，删去 `conflict`）：
  - 已在任一位置：`installed`，`location` 为 `commands` 或 `command`；后者附迁移提示。
  - `hooks.commands` 为空：`commands` 字段给一条 `suga config set hooks.commands '[{command: [idevstd, script, continuation_hook, --agent, suga], timeout_ms: 10000}]'`。
  - `hooks.commands` 已有条目或不可解析：不给 `set`；`snippet` 字段给出要追加的两行 YAML，`note` 提示编辑 config.yaml，或用 `suga config get hooks.commands` 取出现值、追加后整体 `set`。
  - 所有输出都带 `requires: "suga >= 0.56.0"` 与原有在 suga 外运行的提示。
- D4 uninstall：在 `commands` 且只有本条 → `suga config unset hooks.commands`；在 `commands` 且还有其他条目 → 给出要删除的片段与编辑提示；在旧 `command` → 沿用 `suga config unset hooks.command`。
- D5 check：两处都没有 → 按现有缺失规则（单独检查时 FAIL，全量检查时 WARN）；只在旧位置 → OK 并附迁移说明。
- D6 文档：install.md 表格与「suga 注意」改写为新行为，删去“多命令支持待 suga 侧实现”。

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | 读取 suga `hooks.commands` 并打印安装命令 | `internal/cli/hooks.go` 现有 suga 读取器与 `sugaReport` | 部分 | 原位扩展 | OWNER_EXTENSION | 现有读取器只认 `hooks.command` | 无新模块 |

### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NONE | none | none | none | none | none | none | none | none |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| NONE | none | none |

## 前置检查与 fail-closed 条件

- 工作树干净；全量测试基线全绿。
- A3 前确认 suga 的 `SUGA_CONFIG` 能把配置整体换成 `tmp/` 下的文件，且模型凭据不在需要复制的配置里；不满足就只做脚本级验证，真实 suga 验证记为未做。
- prepare 前在 `tmp/` 下的克隆里演练，确认没有字面量等于 `1.4.1`。

## 波次与依赖

| 波次 | 任务 | 依赖 |
|---|---|---|
| A | A1 读取与输出 → A2 文档 → A3 续跑 block 验证 | — |
| F | F1 prepare/tag/构建 → F2 publish/adopt/refresh-cache/promote-stable → F3 安装 idevstd → F4 `upgrade --all` 与 push | A |

## 任务

### A1 suga 分支改用 hooks.commands

- 文件: `internal/cli/hooks.go`、`internal/cli/hooks_test.go`
- 动作: 按 D1–D5 修改；现有 suga 测试改写为新行为。
- 验证: `go test ./internal/cli/ -run Suga` 通过。用例覆盖：未设置；只有 gofer 的 `hooks.command`（不再冲突，给 `hooks.commands` 命令）；`commands` 已有其他条目（只给片段）；`commands` 中已有本条的块列表与 flow 两种写法；旧位置已安装；不可解析；uninstall 三种情况；check 的 OK/WARN/FAIL；任何情况下配置文件字节不变。
- 完成标准: 输出中不再出现会覆盖 `hooks.command` 或整体覆盖非空 `hooks.commands` 的命令。
- 依赖: —

### A2 文档

- 文件: `docs/runbook/install.md`、`docs/design/supmode-continuation-hooks-contract.md`（仅在其 suga 描述与新行为冲突时）
- 动作: 按 D6 修改；示例取自 A1 测试的实际输出。
- 验证: 全量测试通过；`rg -n "多命令支持待" docs plugins < /dev/null` 无结果。
- 完成标准: 读者照 install.md 操作不会替换掉 gofer hook。
- 依赖: A1

### A3 续跑 block 验证

- 文件: 只写 `tmp/e12/`（不提交）
- 动作: 在临时工作区写一份 SUPMODE `state.json`（检查器结果为 CONTINUE），用 Stop 事件 JSON 经 stdin 调 `idevstd script continuation_hook --agent suga`；随后改动三个指纹字段之一再跑一次，再不改字段跑一次。满足前置条件时，在主机用 `tmp/` 下的 suga 配置（含 `hooks.commands` 本条与一个记录事件的条目）跑一次 `suga chat`，确认 Stop 时续跑发生。
- 验证: 第一次输出 `{"decision":"block","reason":…}` 且退出 0；改字段后再次 block；不改字段时静默（`NO_PROGRESS`）。真实 suga 验证的结果（或未做的原因）记入进度并告知 suga 会话。
- 完成标准: block 路径有可复查的输出存档。
- 依赖: A1

### F1–F4 发布与迁移（须经人工 Gate 第 2 项另行授权）

| 任务 | 动作 | 验证 |
|---|---|---|
| F1 | 克隆演练后 `release_flow prepare --version 1.4.1 --apply --commit`、`tag --apply`；`cmd/idevstd/VERSION` 0.7.0 → 0.7.1 并构建三平台 idevstd（内嵌 1.4.1） | 私有词扫描无命中、全绿 |
| F2 | 主机 publish 1.4.1；中央仓库 adopt；refresh-cache；promote-stable | 各阶段 APPLIED、doctor PASS |
| F3 | 安装 idevstd 0.7.1 到主机 Windows 与容器 Linux | `idevstd version` 显示 embedded=1.4.1 |
| F4 | 主机 `upgrade --all --yes --commit`；push 公开仓库 main 与 tag `v1.4.1` | `idevstd workspaces` 全部 OK 在 1.4.1；`ls-remote` 与本地一致 |

## 回滚与恢复

未 publish 前可放弃本地提交；已发布 runtime 保留不覆盖；工作区可恢复到 1.4.0 pin。回滚需重新取得授权。

## 人工 Gate

1. 本计划批准：只授权 A1–A3 本地实施、本地提交，以及 A3 只写 `tmp/` 的主机验证（含一次真实 suga 模型调用）。
2. 外部动作 Gate（A 完成后、F1 之前）：用户在当前会话点名 1.4.1 授权以下目标，缺一项就不执行该项：
   - `prepare --apply --commit`、`tag --apply`；
   - 主机 `publish --apply`、中央仓库 `adopt --apply`、`refresh-cache --apply`（Codex 插件与 claude、universal 两个 shim）、`promote-stable`；
   - F3 安装 idevstd 0.7.1：主机 Windows PATH 与容器 Linux PATH 各一处；
   - F4 `upgrade --all --yes --commit`：届时 `idevstd workspaces` 列出的工作区（Gate 请求中逐个列名）；
   - push 公开仓库 `inhere/idev-standards` 的 `main` 与 tag `v1.4.1`。

## 可追溯性

| 需求 | 任务 | 验证 |
|---|---|---|
| S1–S5、D1–D5 | A1 | `go test ./internal/cli/ -run Suga` |
| S1、S2、D6 | A2 | 全量测试、文档检索 |
| S6 | A3 | `tmp/e12/` 输出存档 |
| 发版 | F1–F4 | `idevstd workspaces`、远端 refs |

## 完成 Gate 与剩余工作

F4 完成后写完成总结（≤8 行），并把 A3 结果告知 suga 会话。剩余：GitHub Release 未授权；工作区安装续跑 hook 仍需各自授权。

## 进度

| 任务 | 提交 | 结果 |
|---|---|---|
| A1 | `a000b01` | `hooks.commands` 读取（flow、块列表两种写法，不可解析不猜测）；install/uninstall/check 按 D3–D5；`conflict` 状态删除；旧 `hooks.command` 读取只认 hooks 直接子级（避免误读条目里的 `command:`）；`go test ./...` 通过，全量 754/0 |
| A2 | `e366cce`，Corrective 见下 | install.md 改为新行为；契约文档无冲突描述，未改。`rg "多命令支持待"` 只命中本计划自身引用 |
| A3 | —（`tmp/e12/`） | 脚本级：首次 Stop 与推进后均输出 block、退出 0，未推进时 `NO_PROGRESS`（`tmp/e12/script-level.txt`）。主机直接以 suga 实发的 Stop 载荷调用 `idevstd script continuation_hook --agent suga` 输出 block。真实 suga 0.56.0（非 TTY stdin，`SUGA_CONFIG` 指向 `tmp/` 副本，凭据为 `${ENV}` 引用不随副本复制）：第 1 条记录器收到 Interrupt 后的 Stop，第 2 条（续跑 hook）未收到 Stop，未续跑，且 suga 未退出至 job 超时；suga 会话确认为 suga 缺陷（非 TTY stdin 下误发 Interrupt 冻结后续条目，与 `suga-b8ag` 同根），根因为管道 CRLF 行未提交、EOF 打断 Stop。suga 0.56.1 重跑通过（`tmp/e12/suga-e2e-0561.txt`）：两条 hook 都收到 Stop；第 1 次 Stop 续跑 hook 返回 block，suga 带 reason 续跑一轮；第 2 次 Stop（`stop_hook_active=true`）为 `NO_PROGRESS` 停止；`:quit` 正常退出 |

Corrective（A2 后）：实测 `suga config get hooks.commands` 输出带 `hooks.commands = ` 前缀和一行 `source = …`，install.md 补一句只取 `=` 右侧列表。

| F 波次 | 提交 | 结果 |
|---|---|---|
| F1 | `7adfc47`（tag `v1.4.1`）、`146a58e` | prepare 16 处 1.4.0→1.4.1；idevstd 0.7.1 三平台构建，`embedded=1.4.1@7adfc474` |
| F2 | `7088a1a`；审批 job | publish doctor PASS；adopt BOUND/VERIFIED/PASS；refresh-cache Codex 与两个 shim VERIFIED；promote-stable 1.4.0→1.4.1 |
| F3 | — | idevstd 0.7.1 装入主机 Windows 与容器 Linux |
| F4 | 审批 job | 6 个工作区 UPGRADED 并 OK 在 1.4.1；push 退出 0，远端 main `7088a1a`、tag `v1.4.1` 与本地一致 |

完成总结：
- 主旨：`idevstd hooks install --agent suga` 改用 suga `hooks.commands`，续跑 hook 与 gofer hook 共存。
- 最终状态：COMPLETE；1.4.1 为 stable，6 个工作区在 1.4.1，idevstd 0.7.1 已安装，远端已同步。
- 自主决策：不可解析的 `hooks.commands` 只给片段不猜测；补写 `config get` 输出形状。
- 验证：真实 suga 续跑先因 suga 缺陷失败，suga 0.56.1 修复后重跑通过。
- 提交：`dc4bbc0` 到 `7088a1a` 共 10 个，另加本总结；剩余：GitHub Release 未授权，工作区安装 hook 各自授权。
