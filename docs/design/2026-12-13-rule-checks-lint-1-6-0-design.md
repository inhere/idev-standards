<!-- template_id: design; template_version: 1.2.0 -->
# 规则落到命令：声明式规则检查与 idevstd lint（1.6.0） 设计

> 状态：Draft 0.2 / 待人工计划批准

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-12-13 | Claude | 初稿（发散模式，含候选方向与待确认事项） |
| 0.2 | 2026-12-13 | Claude | 补充“本地规则（local_rules）”一节：文件位置、加载、编号、豁免、嵌套仓库与新增规则流程 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 思考模式、scope freeze 与停止条件

- 发散型（用户 2026-12-12：“可以开始设计吧，你要帮助思考完善”）。本文把**候选方向**、**建议结论**和**待确认事项**分开写，形成设计候选后，计划阶段切回严谨型并重新冻结范围。
- 核心目标：可程序化检验的规则交给一条命令去检查，并在合适时机自动触发，模型不必记住这些规则的细节。新增或修改这类规则时不需要改 idevstd（用户 2026-12-12 补充）。
- 范围：检查的定义格式、执行引擎、`idevstd lint` 命令、触发方式、豁免机制、规则文字与检查的关系，以及首批试点规则。
- 非目标：不检查语义类规则（最小方案、不扩范围等）；不自研 Go AST 分析器；不替代项目自己的测试与 linter。
- review budget：本机工具档，一轮合并轴评审；有 `CORE_BLOCKING` 时修订后做一轮闭合确认。发散上限 15 轮，实际以上述为准。
- 停止条件：如果“新增规则不改 idevstd”只能靠执行规则包里的任意脚本才能实现，而用户不接受这一安全面，就回到用户决策。

## 背景与目标

现状：
- 中央规则约 60 条，加载时以文字形式整体交给模型。规则越多，模型越容易遗忘或不遵循，这正是用户关心的问题。
- 部分规则其实已经由 validator 执行，模型不需要记住细节，只要照报错修改，例如修订记录表（`REVISION_TABLE_MISSING`）、评审轮数（`REVIEW_*`）、1.5.0 的 `DOC_REF_NOT_LINKED`。但这些检查散在各个脚本里，一律写在 Python 中：每加一个检查都要改核心、发版，触发时机也只有“写文档时记得跑 validator”。

目标：
- G1：规则作者在规则旁边写一个声明式检查块，就能让这条规则可执行。中央规则、规则包和工作区本地规则都用同一种写法。
- G2：统一入口 `idevstd lint`，输出规则编号、位置、问题和修复提示，有错误时退出码非零。
- G3：在 Agent 不需要记住的时机自动运行。
- G4：常见的检查种类只靠数据描述，新增规则不改 idevstd，也不必为核心发版。
- G5：豁免需要有理由、有批准人，并且可以过期复审，不能由 Agent 自行静默跳过。

## 名词

- 检查块：规则 Markdown 中紧跟规则正文的 `` ```json idevstd-check `` 代码块，描述这条规则如何被检查。
- 检查种类（kind）：引擎内置的检查类型，例如行数上限、正则禁止、提交信息格式、外部命令。
- 本地规则：工作区自己的规则文件，写法与中央规则相同，编号前缀为 `LR`。
- 发现（finding）：一次检查产生的一条结果，包含级别（`error` 或 `warn`）、规则编号、位置、消息和修复提示。

## 范围与非目标

见「思考模式、scope freeze 与停止条件」。受影响的仓库：本仓（引擎、schema、命令、试点检查块）、inhere 规则包（试点检查块）、WP（试用本地规则）。company 规则包不在本版范围内。

## 已确认事实与规范

- 规则写在 `references/rules-*.md` 与规则包的 `references/*.md` 中，格式统一为 `## <编号> <标题>` 加正文。规则包用 `rule-pack.json` 的 `modules[].load_for` 决定在哪些任务类型下加载。
- 规则 Markdown 里已经有嵌入 JSON 块的先例：`` ```json semantic-contract ``，由 `scripts/validate_semantic_contracts.py` 解析。
- manifest 已有 `exceptions`（`exception.schema.json`）：字段为 `id`、`rule_id`、`type`（`scope_exclude` 或 `parameter_override`）、`scope.path_globs`、`parameters`、`reason`、`approved_by`、`review_after`。目前没有任何执行端消费它。
- `idevstd script <name>` 会派发到 pin 的 runtime 里的脚本，所以引擎放在 runtime 中，idevstd 二进制只负责转发。
- 规则包单独发布到 `<releases-root>/packs/<name>/<version>`，工作区用 `idevstd pack update` 升级。修改规则包不需要为核心发版。
- `idevstd hooks install|check|uninstall` 已支持为 claude/codex/suga 安装 Stop 续跑 hook，可以作为第二种 hook 的参照。
- 1.4.1 的 Loader 会拒收 manifest 里的未知字段。1.5.0 处理 `path_placeholders` 时已经遇到过这个约束，新增字段时必须随 pin 一起升级。
- 适用规则：SR1403/SR1405（最小充分、无证据不抽象）、SR1405.1（两个以上已验证用例才平台化），SR1409（暴露度）。

可检查性盘点（中央规则加 inhere 规则包，共约 64 条）：

| 类别 | 规则 | 适合的检查种类 |
|---|---|---|
| 可完全检查 | GR104 单文件不超过 1000 行 | `max_lines` |
| 可完全检查 | SR1206 提交信息前缀 | `commit_message` |
| 可完全检查 | SR2002 不用 `testutil/assert` | `forbid_pattern` |
| 可完全检查 | SR1103 修订记录、`DOC_REF_NOT_LINKED` | 已有 validator，以 `command` 接入 |
| 启发式（`warn`） | GR107 `main.go` 薄（行数上限） | `max_lines` |
| 启发式（`warn`） | GR109 `_ = os.WriteFile(...)` 等 | `forbid_pattern` |
| 启发式（`warn`） | GR110 CLI 测试里出现 `app.Run(` | `require_pattern` |
| 启发式（`warn`） | GR101 有 `go.work` 时 `go.mod` 不写本地 `replace` | `forbid_pattern` |
| 不可检查 | SR14xx 协作类、SR1101/1102/1106 文档质量、GR102/GR108 等 | 保留文字 |

结论：约 10 条可以落到命令，其中一半是启发式，只能作为警告。所以这个机制的价值主要在两处：一是工作区和规则包里不断新增的**项目约定**（禁止某个导入、目录约定、命名约定），二是已有 validator 的统一入口。它解决不了“规则太多、模型记不住”的全部问题，需要在预期上说清楚。

暴露度：本机工具档（与 1.5.0 相同的事实）。远端 `inhere/idev-standards` 为 PRIVATE，0 star、0 fork（2026-12-12 主机 `gh` 核实）；只有维护者自己安装；可退回 1.5.0；不迁移数据；不涉及 Secret。`command` 种类会执行规则包声明的命令，属于新增的执行面，单独作为待确认事项 Q2 处理。

## 总体方案

“规则 + 检查块”同处一个文件。引擎内置少量通用种类，规则作者只写数据；复杂检查用 `command` 种类调用规则包或项目自带的脚本。`idevstd lint` 汇总所有已加载规则的检查块并执行，豁免沿用 manifest 的 `exceptions`。默认触发点是 git pre-commit hook，所有 Agent 和人都会经过这一步。

~~~~text
规则文件（中央 / 规则包 / 本地 LR）
  ## GR104 文件规模
  正文……
  ```json idevstd-check
  {"kind":"max_lines","files":["**/*.go"],"params":{"max":1000},"level":"error","fix":"按职责拆分"}
  ```
        │ 解析（与 Loader 同一套模块选择）
        ▼
idevstd lint [--changed | --staged | 路径…] ──► 引擎：按 kind 执行 ──► exceptions 过滤 ──► 输出发现 / 退出码
        ▲
  触发：git pre-commit hook（默认）；validator / 文档工作流内调用；（后续）Agent Stop hook
~~~~

## 架构

候选方向与建议（★ 为建议）：

1. 检查定义放在哪里
   - ★ A：检查块嵌在规则正文后面（`` ```json idevstd-check ``）。规则文字与检查一起评审、一起发版；删除规则时检查也随之删除，不会漂移。
   - B：集中写在一个 `checks.json` 里，用规则编号关联。查找方便，但规则和检查会分开演化。
2. 新增规则的路径（对应 G4）
   - 工作区本地：在 manifest 中新增 `local_rules`，指向工作区内的规则文件，编号前缀为 `LR`。不发任何版本，改文件即生效。细节见下文“本地规则（local_rules）”。★
   - 规则包：在包内规则后加检查块，经包的 tag 和 publish、工作区 `pack update` 生效，不需要为核心发版。
   - 中央规则：随核心发版。
3. 检查种类（引擎内置，首版只做 5 种）★
   - `max_lines`：`files`/`exclude` glob，参数 `max`。
   - `forbid_pattern`、`require_pattern`：`files` glob，参数为 `regex`（Python `re`）与 `scope`（`line` 或 `file`）。
   - `commit_message`：对检查范围内的提交信息首行做正则匹配，参数为 `regex`。
   - `command`：执行一条命令（参数列表，不经 shell），工作目录为仓库根；退出码非零即为发现；可选 `output_regex` 从输出中解析 `file:line: message`。
   - 其他种类（JSON 路径断言、目录结构断言等）等两个以上真实用例出现后再加（SR1405.1）。
4. 自测：检查块可以带 `examples: {"pass": [...], "fail": [...]}`，每个例子是 `{path, content}` 或 `{message}`。`idevstd lint --self-test` 和规则包 validator 会逐例验证，规则作者不用写 Python 测试。★
5. 引擎位置：放在 runtime 的 `scripts/rule_lint.py`（标准库实现），由 `idevstd lint` 转发给 `idevstd script rule_lint`。模块选择复用 Loader 的 profile 与 `load_for` 逻辑，但不按任务类型过滤：lint 检查所有已绑定的规则。★

代码组织：引擎与 `validate_document.py`、`git_candidate_revision.py` 并列，放在 `plugins/inhere-dev-standards/scripts/`；Go 侧只在 `internal/cli` 增加 `lint` 子命令转发与 `hooks install --git`。参照 1.4.1 的 hooks 实现方式。

## 本地规则（local_rules）

已核实的现状（`standards.py`）：
- `local_context` 的每个文件经 `safe_join` 限定在工作区内，缺失时报 `WORKSPACE_MANIFEST_INVALID`；整文件作为资源投递给每个任务，并计入工作区指纹。
- 规则编号由 `RULE_ID_PATTERN = (?:SR|GR|JR|FR|PR)\d+(?:\.\d+)?` 识别，目前没有 `LR`。
- `apply_exceptions` 只允许 catalog `rule_policies` 中为该规则声明过的 `override_types`；没有 policy 的规则不能加豁免。

### 声明与文件位置

```json
"local_rules": ["docs/rules/local-rules.md"]
```

- 值为工作区相对路径数组，元素唯一、非空；路径校验与 `local_context` 相同（`safe_join`，文件必须存在）。
- 建议默认位置为 `docs/rules/local-rules.md`，一个文件起步；规则多了再按主题拆成多个文件。
- `idevstd init` 不自动创建该文件；runtime 提供 `templates/local-rules.md` 样例（含一条带检查块和一条纯文字的示例规则）。

### 文件写法

与规则包规则文件相同：每条规则一个二级标题 `## LR001 标题`，下面写正文，可选地跟一个 `` ```json idevstd-check `` 块。

~~~~markdown
# 本工作区规则

## LR001 测试断言不用已弃用的 testutil/assert

单元测试导入 `github.com/gookit/goutil/x/assert`，不再导入 `testutil/assert`。
```json idevstd-check
{"kind":"forbid_pattern","files":["**/*_test.go"],
 "params":{"regex":"\"github.com/gookit/goutil/testutil/assert\"","scope":"line"},
 "level":"warn","fix":"改为 github.com/gookit/goutil/x/assert",
 "examples":{"fail":[{"path":"a_test.go","content":"import \"github.com/gookit/goutil/testutil/assert\""}],
             "pass":[{"path":"a_test.go","content":"import \"github.com/gookit/goutil/x/assert\""}]}}
```
~~~~

- 编号：`LR` 加数字（允许 `LR001.1` 子条），在所有本地规则文件中唯一。本地文件里出现非 `LR` 编号，或中央 / 规则包里出现 `LR` 编号，都报 `LOCAL_RULES_INVALID`。
- 不带检查块的纯文字规则同样允许，用来写不适合放进 `workspace.md` 的本地约定，并获得可引用的编号。
- 检查块里的 `files` glob 相对于 manifest 所在目录。

### 加载

- Loader：`RULE_ID_PATTERN` 增加 `LR`；用 `extract_rules` 解析本地规则文件，以 `local:<相对路径>` 为来源模块并入 `all_rules`，所以会出现在 `effective_rules` 中，豁免也能引用到。
- 投递：每个任务都投递，不按任务过滤，资源类型为 `local_rule`，计入工作区指纹。所以编辑文件后，下次 `load` 得到 DELTA，`resolve --response verify` 报不一致，不需要额外的缓存失效机制。
- 冲突：本地规则不能放宽中央或规则包规则，冲突时以核心为准；投递时附带一行说明，与 `pack_notice` 的处理相同。放宽只能走 `exceptions`。
- 检查块不投递给模型：渲染资源时把检查块替换为标记 `（lint：warn）` 或 `（lint：error）`，资源哈希按渲染后的字节计算。中央和规则包规则也照此处理，避免 `examples` 占用上下文。计划阶段要核实这对 Trusted Launcher bundle 的哈希约定有没有影响。
- lint：`rule_lint.py` 读取同一组文件里的检查块，不经过任务过滤。

### 豁免

- 本地规则默认允许 `scope_exclude` 与 `parameter_override`（工作区自己负责）；`parameter_override` 的键必须是该检查块 `params` 中已有的键。
- 中央规则加上检查块时，需要在 catalog `rule_policies` 中同时声明允许的豁免类型（例如 GR104 允许 `scope_exclude`），否则工作区无法对其加豁免。

### 嵌套仓库

WP 根下有很多独立 git 仓库。规则的生效范围沿用 Loader 的绑定规则：
- 没有自己 `standards.json` 的子仓库向上找到 WP manifest，使用 WP 的本地规则；
- 有自己 manifest 的子仓库只用自己的规则。

pre-commit hook 按仓库安装；hook 把暂存文件路径换算为相对 manifest 目录的路径后再匹配 glob。

### 新增或修改一条本地规则

1. 用 `idevstd lint --list` 查看已用编号，在 `docs/rules/local-rules.md` 末尾写 `## LR00N 标题` 和正文。
2. 需要程序检查时，加检查块：选 kind，写 `files` 与 `params`，至少一个 `fail` 例子和一个 `pass` 例子，`level` 先用 `warn`。
3. `idevstd lint --self-test`：校验检查块 schema 并逐例验证。
4. `idevstd lint --rule LR00N --all`：查看现有代码命中情况，修复存量问题或在 manifest 中加豁免。
5. 提交。下次 `load` 时规则生效，pre-commit 开始检查；观察一段时间、误报可以接受后，把 `level` 改为 `error`。

修改或删除规则也只是编辑这个文件，不涉及 idevstd 发版。首版不提供 `idevstd lint new` 脚手架，用样例模板代替（SR1405.1）。

## 关键流程

`idevstd lint` 的执行过程：
1. 定位工作区：bound 时读 manifest，unbound 时只执行中央基线规则中的检查。
2. 收集规则模块：中央规则按 profile 选取，加上规则包模块和 `local_rules`；解析所有检查块，用 schema 校验。块非法时报 `LINT_CHECK_INVALID`，并指明规则编号和文件。
3. 确定检查范围：
   - `--staged` 取暂存区文件（pre-commit 默认）；
   - `--changed [--base <ref>]` 取工作树相对 base 的改动；
   - 给出路径时检查这些路径；
   - `--all` 取全部已跟踪文件。
   提交信息检查只在给出 `--commits <range>` 或由 commit-msg hook 触发时运行。
4. 逐个检查执行，产生发现。
5. 应用 `exceptions`：`scope_exclude` 去掉匹配路径上的发现；`parameter_override` 替换检查参数（例如某目录的 `max` 改为 1500）；`review_after` 已过期的例外不生效，并另报 `LINT_EXCEPTION_EXPIRED`（`warn`）。
6. 输出：默认是人读的表格，`--json` 输出机器可读结果。任一 `error` 级发现时退出码为 1，只有 `warn` 时为 0。

触发方式（候选）：
- ★ T1 git pre-commit hook：`idevstd hooks install --git` 写入 `.git/hooks/pre-commit`（已有 hook 时只给出追加片段，与 suga 的处理方式相同），内容为 `idevstd lint --staged`。不依赖哪个 Agent，也覆盖人。
- T2 文档工作流：`validate_document` 在 1.6.0 中改为 lint 引擎的内置 `command` 检查之一；SKILL 文字只保留“运行 `idevstd lint`”。
- T3 Agent Stop hook：Stop 时对改动文件跑 lint，有 `error` 时 block 并把发现作为 reason 回给模型。效果最强，但每次停下都要跑一遍，误报会直接打断工作，建议观察一个版本后再做（deferred）。
- T4 gofer stage 关卡：在阶段推进前调用 lint，由 gofer 侧实现，本设计只提供 `--json` 输出（deferred）。

规则文字的变化：带检查块的规则，在 Loader 输出中追加一个标记 `（lint：error）`，正文暂不缩短。等观察到误报率可以接受后，再考虑把正文缩成一句（Q4）。

## 安全、数据、运维与回滚

- 安全：
  - 前 4 种检查只读文件和 git 数据，不执行代码。`command` 会执行规则包或本地规则声明的命令，与运行项目测试同级。限制为：参数列表执行、不经 shell、工作目录固定为仓库根、有超时；中央和规则包的 `command` 只允许调用 runtime 或包内的脚本或已安装的工具名，本地规则可以调用任意命令（Q2）。
  - 正则使用 Python `re`，每个文件有超时与大小上限，防止灾难性回溯拖住提交。
- 数据：不写任何业务文件；hook 安装只写 `.git/hooks/`。
- 运维：新增的 manifest 字段 `local_rules` 与 1.5.0 的情况相同，必须和 pin 升到 1.6.0 放在同一个提交里。
- 回滚：卸载 hook（`hooks uninstall --git`），pin 退回 1.5.0 前先删掉 `local_rules`。

## 决策

建议结论（待用户确认 Q1–Q5 后定稿）：
- D1：检查块嵌在规则正文后（方向 1A）。
- D2：首版只做 5 种检查，`examples` 自测为必需项：没有 `fail` 例子的检查块报 `LINT_CHECK_UNTESTED`。
- D3：新增 manifest 字段 `local_rules`，本地规则编号为 `LR<数字>`；每个任务都投递，计入指纹，默认允许两类豁免（详见“本地规则（local_rules）”）。
- D4：豁免只走 manifest 的 `exceptions`，不支持行内注释豁免，避免 Agent 自行添加豁免。
- D5：默认触发点为 git pre-commit（T1）；T3 和 T4 deferred。
- D6：新检查默认为 `warn`，观察后由规则作者改为 `error`。GR104、SR1206 这类确定性检查可以直接用 `error`。
- D7：试点规则：
  - 中央：GR104（`error`）、GR107 行数（`warn`）、GR109 正则（`warn`）、SR1206（`error`）、文档 validator 的 `command` 接入；
  - inhere 规则包：SR2002（`error`）；
  - WP：试写一条本地 LR 规则。

## 待确认事项

- Q1：本地规则放在 manifest 的 `local_rules` 指向的文件里（D3），还是直接允许 `local_context` 中的文件带检查块？建议前者：本地事实和本地规则分开，规则编号可查。
- Q2：`command` 种类的边界。规则包里的 `command` 能否执行任意命令？建议中央和规则包只能调用包内脚本或白名单工具（go、git、golangci-lint 等），本地规则不限（工作区自己负责）。也可以首版不做 `command`，只做 4 种纯数据检查，更安全，但已有 validator 就无法接入，复杂检查也写不了。
- Q3：pre-commit 有 `error` 时是否阻止提交？建议阻止（这正是让规则生效的地方），紧急情况可用 `git commit --no-verify`，并在规则文字中写明 Agent 不得自行使用 `--no-verify`。
- Q4：带检查的规则，正文是否缩短为一句？建议本版只加标记，下个版本按误报情况再定。
- Q5：Stop hook（T3）是否进入 1.6.0？建议 deferred：先用 pre-commit 观察误报，再把 lint 放进对话循环。

## 结论与人工计划 Gate

本设计在用户回复 Q1–Q5 并批准后进入规划；批准设计不授权实施。
