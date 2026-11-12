<!-- template_id: design; template_version: 1.2.0 -->
# 续跑 hook 安装、分卷计划与修订判定（1.3.0） 设计

> 状态：Draft 0.1 / 已批准（2026-11-12 用户经 web：“Q2 提给suga 会话，另外的按推荐”；批准 D1–D8，Q1、Q3 按建议；设计批准只授权进入规划，不授权实施）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-11-12 | Claude | 初稿 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 背景与目标

一个使用方工作区用 1.2.1 跑完 32 任务、4 仓、多子 Agent 的 SUPMODE 计划后反馈了 10 条改进；1.2.2 已处理 #1/#2/#3/#8。本设计处理剩余三条中需要设计的部分：

- G1（反馈 #4）：SUPMODE 续跑（continuation）在 Claude、Codex、suga 三个 agent 上可安装、可核对，使用方能退役自建 watchdog。
- G2（反馈 #6）：分卷计划——一份主计划加若干阶段子计划时，修订号与批准只跟主计划走，校验器能跟进链接检查子计划里的任务字段。
- G3（反馈 #7）：一张判定表，区分“只记进度”与“新 revision、需重新批准”。

用户结果：一条命令为当前工作区装好续跑 hook；分卷计划只批准一次；改了计划知道是否需要重新批准。

## 名词

- 续跑：SUPMODE 中 agent 一轮结束后，由 Stop hook 判断计划是否应自动进入下一任务。
- 检查器：`scripts/continuation_check.py`，只读 state 给出 `CONTINUE` 或停止码。
- 适配器：把检查器结果翻译成某个 agent 的 Stop hook 输出的薄层。
- 主计划 / 子计划：分卷计划中带修订号、被批准的那份文档 / 只承载任务块、随主计划一起批准的文档。

## 范围与非目标

- 范围：统一 state 与 cooldown 文件；一个通用 Stop 适配器；`idevstd hooks install|check`；Claude/Codex/suga 安装说明；`plan-part` 文档类型与主计划跟进链接校验；plan-contract 判定表；续跑合同文档修订。
- 非目标：不改 suga 或 Codex 本身；不手工编辑 Codex `config.toml`（含 hook trust）；不改检查器的判定顺序与停止码；#5（自动生成 stage-result 草稿）、#10（设计状态表作为批准证据）不在本版。

## 已确认事实与规范

- 检查器 `continuation_check.py` 已存在，判定顺序与停止码见 `docs/design/supmode-continuation-hooks-contract.md`（Draft 0.3）；它同时接受 snake_case 与 camelCase 字段。
- Claude：插件自带 `hooks/hooks.json`（Stop → `node ${CLAUDE_PLUGIN_ROOT}/hooks/claude-stop-hook.js`），只在经 marketplace 安装插件时生效；使用方工作区通过 skill shim 使用 IDEV-STD，未安装插件，因此 hook 实际不生效，且没有工作区配置写法、没有 JS 测试。现脚本 `stop_hook_active=true` 时直接放行，续跑因此每个用户回合最多一次。
- Codex（主机 `codex-cli 0.167.2` 实测）：原生支持 hook，读取用户级 `~/.codex/hooks.json`、项目级 `<ws>/.codex/hooks.json` 与插件 `hooks/hooks.json`，格式与 Claude 相同（`hooks.<Event>[].hooks[].{type,command}`）；事件含 SessionStart、UserPromptSubmit、PreToolUse、PostToolUse、PermissionRequest、Stop、Interrupt、PreCompact、PostCompact、SessionEnd、SubagentStart。每个 hook 需持久 trust（按内容 hash 记录在 `config.toml`，由用户在 Codex 中确认；`--dangerously-bypass-hook-trust` 仅用于已审核的自动化）。IDEV-STD 插件的 Stop hook 已在 Codex 中登记并被信任。仓库内 `codex_continuation_wrapper.py` 只做判定与过期检查，没有执行器。
- suga：只在 `suga chat` 中运行 hook；全局单条命令 `hooks.command` 接收所有事件（stdin 一行 JSON，字段同 Claude：`hook_event_name, cwd, stop_hook_active, last_assistant_message…`）；Stop 返回 stdout `{"decision":"block","reason":…}` 时以 reason 注入新一轮；任何非 0 退出码视为失败（无 exit 2 语义）；默认超时 3000 ms；配置只在 `~/.suga/config.yaml`，`hooks.command` 为受保护键，须用户亲自 `config set`。
- 三方共同点：Stop 事件 stdout 返回 `{"decision":"block","reason":"…"}`、退出码 0，在 Claude、Codex、suga 上都表示“不要停，按 reason 继续”。Codex 对该输出的续跑行为需在实施中以真实会话核实（见待确认事项 Q1）。
- 现有分卷写法（doc-workflow SKILL.md）：超过 1200 行时用 `split-index` 索引，子文档“按类型验证”，即每个子计划都是完整 plan、各带修订号。
- plan-contract 已有原则：progress 不改变已批准 candidate；task contract、scope、risk、validation、lifecycle 的语义变化才创建新 revision。缺可操作的判定表。
- 结构参照：Go CLI 子命令按 `internal/cli/<command>.go` 组织、经 `internal/route` 分发（参照本仓库 `internal/cli/check.go`、`setup.go`）；Plugin 脚本放 `plugins/inhere-dev-standards/scripts/` 并经 `idevstd script <name>` 白名单调用。规则：SR1403.1（代码组织）、GR107–GR110。

## 总体方案

1. 统一状态：工作区 `.idevstd/supmode/state.json` 为唯一默认 state；`.idevstd/supmode/continuation.json` 为统一 cooldown/计数记录。旧路径 `.claude/supmode/state.json`、`.codex/supmode/state.json` 只读兼容一个 minor 版本；`IDEV_SUPMODE_STATE_FILE` 覆盖保留。
2. 一个通用适配器 `scripts/continuation_hook.py`（经 `idevstd script continuation_hook` 调用），三方共用同一输出格式：只处理 `hook_event_name == "Stop"`；调检查器；结合 cooldown、最大续跑次数与“状态是否前进”决定；需要续跑时 stdout 输出 `{"decision":"block","reason":…}` 并退出 0，否则无输出退出 0。
3. 安装与核对：`idevstd hooks install --agent claude|codex|suga` 与 `idevstd hooks check`。
4. 分卷计划：新增 `plan-part` 文档类型；主计划仍用 `--kind plan`，任务节允许“摘要 + 链接”，校验器跟进链接核对子计划任务块。
5. 判定表写入 plan-contract。

## 架构

### 代码组织

| 部分 | 位置 | 说明 |
|---|---|---|
| 适配器 | `plugins/inhere-dev-standards/scripts/continuation_hook.py` | 新增；复用 `continuation_check.py` 的判定函数，不复制逻辑 |
| 检查器 | `plugins/inhere-dev-standards/scripts/continuation_check.py` | 原位扩展默认路径与 casing 标记，判定不变 |
| Codex 辅助 | `plugins/inhere-dev-standards/scripts/codex_continuation_wrapper.py` | 改用统一 cooldown 记录；保留给外部 runner |
| 插件 hook | `plugins/inhere-dev-standards/hooks/hooks.json` | Stop 命令改为 `idevstd script continuation_hook`；删除 `claude-stop-hook.js` |
| CLI | `internal/cli/hooks.go`（+ 测试），在 `internal/route` 登记 | `idevstd hooks install|check`，入口 `cmd/idevstd/main.go` 不变 |
| 白名单 | `internal/route/dispatch.go` | 加入 `continuation_hook` |
| 文档类型 | `skills/inhere-doc-workflow/scripts/validate_document.py`、`assets/templates/plan-part.md`、`templates.json` | `plan-part` kind 与主计划跟进链接 |
| 合同 | `docs/design/supmode-continuation-hooks-contract.md`、`skills/inhere-run-supmode/SKILL.md`、`skills/inhere-doc-workflow/references/plan-contract.md`、`SKILL.md` | 状态路径、适配器、分卷与判定表 |
| 运维文档 | `docs/runbook/install.md` | 三方安装与核对步骤 |

### 适配器决策

输入：stdin 一行 hook JSON（三方字段一致），cwd 为工作区。

1. `hook_event_name` 不是 `Stop`（大小写不敏感）→ 无输出退出 0。suga 的单命令会收到所有事件，靠这一步过滤。
2. 按“工作区 → state 路径”读 state，交给检查器；非 `CONTINUE` → 无输出退出 0。
3. 计算 state 指纹（`next_task_id`、`completed_tasks`、`last_task` 的规范化 hash）。读 `continuation.json`：
   - 指纹与上次提醒相同 → 状态未前进，停止（`NO_PROGRESS`），不论 `stop_hook_active`。这取代现在“`stop_hook_active` 一律放行”的做法，使 Claude 能跨任务连续续跑，同时杜绝原地打转。
   - 距上次提醒不足 cooldown（默认 30 s）→ `COOLDOWN`。
   - 连续续跑次数达到上限（默认 8，可由 state 字段 `max_continuations` 覆盖）→ `MAX_CONTINUATIONS`，并在 reason 外的 stderr 提示进入 Human Gate。
4. 否则原子写回 `continuation.json`（`{schema_version, state_fingerprint, last_at, count, agent}`），输出 `{"decision":"block","reason":"<CONTINUE_REMINDER 文本：next_task_id、要求重新读取 state 与计划、提醒不授予新权限>"}`，退出 0。
5. 任何内部错误 → stderr 一行诊断、无 stdout、退出 0（fail open 为“停止”，不阻断 agent，不续跑）。

`--agent` 参数只用于记录与文案，不改变输出格式。

### 安装命令

`idevstd hooks install --agent <a> [--workspace <dir>] [--yes]`，先预览后写入，与 `init` 一致：

- claude：幂等合并 `<ws>/.claude/settings.json` 的 `hooks.Stop`，加入 `{"type":"command","command":"idevstd script continuation_hook --agent claude"}`；已有其他 Stop hook 时并列追加，不覆盖。
- codex：IDEV-STD 插件经 `refresh-cache` 安装后即带 Stop hook，默认不再写项目文件，避免与插件重复触发；只提示首次在 Codex 中确认 hook trust。工作区未装插件时，`--project` 选项合并 `<ws>/.codex/hooks.json`。不读写 `config.toml`。
- suga：不写文件（受保护键）。打印用户需执行的命令：`suga config set hooks.command '["idevstd","script","continuation_hook","--agent","suga"]'` 与 `suga config set hooks.timeout_ms 10000`；若 `hooks.command` 已有其他值，提示冲突，不给覆盖命令（见 Q2）。

`idevstd hooks check [--agent …]`：只读核对每个 agent 的登记是否存在且指向 `continuation_hook`、state 路径与 cooldown 文件可写、`.idevstd/supmode/` 未被 Git 跟踪；Codex 只报告插件是否安装，trust 状态显示为“需在 Codex 中确认”，不解析 `config.toml`。

### 分卷计划

- 主计划：`--kind plan`，唯一的状态行、修订号、修订表与批准对象。任务节中一个任务可写为 `### T03 标题` 加一行 `- 任务包: [阶段 2](./parts/phase-2.md#t03)`，此时文件/动作/验证/完成标准不必在主计划重复。
- 子计划：新 `--kind plan-part`，模板 `plan-part.md`；首行模板注释、`> 所属计划: <主计划相对链接>`；没有状态行与修订表；正文为若干完整任务块（文件/动作/验证/完成标准/依赖），锚点与主计划链接对应。
- 校验：`validate_document --kind plan` 发现“任务包”链接时跟进，要求目标存在、为 `plan-part`、回链主计划、锚点对应的任务块字段齐全；`--kind plan-part` 可单独校验格式。错误码：`PLAN_PART_LINK_BROKEN`、`PLAN_PART_KIND_INVALID`、`PLAN_PART_BACKLINK_MISSING`、`PLAN_PART_TASK_INCOMPLETE`。
- 批准与候选：candidate 仍是主计划的 `(git_root, commit, subject_path, document_revision)`；同一 commit 中的子计划随之固定。改动任何子计划都按判定表处理主计划修订号。
- 与 `split-index` 的关系：`split-index` 继续用于“子文档各自是完整 plan/design”的大文档拆分；`plan-part` 用于“一份计划、多卷任务”。SKILL.md 写明二者选择条件。

### 判定表（写入 plan-contract）

| 改动 | 处理 |
|---|---|
| 勾选任务状态、填写实际路径、验证结果、提交号、阶段结果 | progress，不升版本，不重批 |
| 回写审查结论、修正错别字、链接、格式、identity/provenance 元数据 | 不升版本，Git/进度留痕 |
| 新增或改变实现决定，且改变某任务的文件、动作、验证或完成标准 | 新 revision，重新取 candidate，需重新批准 |
| 增删任务、改变依赖顺序、范围、风险、授权或外部动作 | 新 revision，需重新批准 |
| 子计划（plan-part）中任一任务块的上述语义变化 | 主计划新 revision，需重新批准 |
| 已批准范围内、按 `Corrective` 合同修正且有授权证据的执行偏差 | progress 记录 Corrective，不升版本 |

## 关键流程

- 续跑：Supervisor 完成任务、回写 state 并提交 → agent 结束本轮 → Stop hook 调适配器 → 检查器 `CONTINUE` 且状态前进 → 返回 block+reason → agent 重新读取 state 与计划、派发 `next_task_id`。
- 安装：`idevstd hooks install --agent claude` → 预览 → 确认写入 → `idevstd hooks check` 通过。
- 分卷校验：作者写主计划与子计划 → `validate_document --kind plan 主计划` 跟进全部子计划 → 通过后提交并交批准。

## 安全、数据、运维与回滚

- 续跑提醒不授予任何新权限；reason 文案保留“重新读取 state、过期提醒以最新状态为准”。
- 适配器 fail open 为停止：任何错误都不会导致续跑，也不会阻断 agent。
- `NO_PROGRESS`、cooldown、最大次数三重限制防止无限循环。
- 安装只合并自身条目，保留已有 hook；不触碰 Codex `config.toml` 与 suga 配置。
- 回滚：`idevstd hooks uninstall --agent <a>` 删除自身条目（claude/codex 项目文件）；suga 由用户 `config unset`。旧 state 路径在本 minor 内仍可读。

## 决策

- D1 state 默认路径为工作区 `.idevstd/supmode/state.json`（用户 2026-11-12 确认）；旧路径只读兼容到 1.4.0。
- D2 三方共用一个 Python 适配器与同一输出（block+reason、退出 0）；删除 `claude-stop-hook.js`，去掉 Node 依赖。
- D3 用“状态是否前进”取代 `stop_hook_active` 放行，配合 cooldown 30 s 与最大 8 次。
- D4 Codex 优先用插件自带 hook，不另写项目文件；不做 `codex exec resume` 执行器（原生 hook 已满足，用户 2026-11-12 要求先查原生 hook）。
- D5 suga 只打印用户需执行的 `config set` 命令，不修改 suga。
- D6 state 字段 snake_case 为准；camelCase 读取时在检查器输出加 `deprecated_casing: true`，2.0 移除。
- D7 分卷计划只有主计划带修订号与批准；新增 `plan-part` 类型；`split-index` 保留原用途。
- D8 版本：插件 1.3.0（新增能力、新模板）；`idevstd` 0.6.0（新增 `hooks` 子命令）。

## 待确认事项

- Q1 Codex 对 Stop 返回 `decision:block` 的续跑行为需真实会话核实（实施首个任务即做：临时 HOME、项目级 hook、`--dangerously-bypass-hook-trust` 仅用于该次核实）。若 Codex 只认 exit 2，适配器按 `--agent codex` 输出 exit 2 + stderr reason，其余不变。
- Q2 suga 只有一条全局 `hooks.command`；若使用方已为其他工具（如任务控制平面）配置了该命令，需要多路分发。本版只检测冲突并提示；多命令支持已按用户决定提给 suga 维护会话（2026-11-12），落地后 `hooks install --agent suga` 按其配置形态输出命令。
- Q3 `.idevstd/supmode/` 是否由 `hooks install` 写入工作区 `.gitignore`。建议不自动改，由 `hooks check` 报告已被跟踪时警告。

## 结论与人工计划 Gate

建议批准 D1–D8 后写 1.3.0 实施计划。需要的人工决定：本设计批准；Q2、Q3 是否按建议处理。批准设计只授权进入规划，不授权实施。
