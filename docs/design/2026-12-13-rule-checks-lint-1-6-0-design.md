<!-- template_id: design; template_version: 1.2.0 -->
# 规则落到命令：声明式规则检查与 idevstd lint（1.6.0） 设计

> 状态：Draft 0.3 / 已批准（2026-12-13 用户：“批准 1.6.0 设计 0.3”；设计批准只授权进入规划）（0.2 第 1 轮合并轴评审 FAIL：R1-01、R1-02；0.3 闭合确认 PASS-with-fixes，N2/N3 为措辞补充）
>
> issue：`my-tools-5hlu`

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-12-13 | Claude | 初稿（发散模式，含候选方向与待确认事项） |
| 0.2 | 2026-12-13 | Claude | 补充“本地规则（local_rules）”一节：文件位置、加载、编号、豁免、嵌套仓库与新增规则流程 |
| 0.3 | 2026-12-13 | Claude | 记录 Q1–Q5 确认；第 1 轮合并轴评审修订：`parameter_override` 只做整条规则级（R1-01）；lint 复用 Loader 豁免语义、为 LR 合成 policy（R1-02）；不渲染检查块，标记写在规则原文（R1-03、Q4）；补契约与 schema 变更清单（R1-04）；同时安装 commit-msg hook（R1-05）；hook 路径与 Windows（R1-06）；`--staged` 读暂存区内容（R1-07）；正则在子进程中限时（R1-08）；收紧 `command`（R1-09）；`command` 免例子、例子路径校验（R1-10）；规则包检查块的校验入口（R1-11）；检查块 schema 与 glob 语义（R1-12）；检查块计入规则哈希、只用三个反引号（R1-13）；旧 pin 报稳定错误、更正 validator 位置（R1-14）；unbound、`--all`、私有词扫描（R1-15） |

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
- manifest 已有 `exceptions`（`exception.schema.json`）：字段为 `id`、`rule_id`、`type`（`scope_exclude` 或 `parameter_override`）、`scope.path_globs`、`parameters`、`reason`、`approved_by`、`review_after`。schema 规定 `parameter_override` 不能带 `scope`。Loader 的 `apply_exceptions` 已经消费它：只允许 catalog `rule_policies` 中声明过的类型，`parameter_override` 还要求 policy 中有参数类型；过期例外在 mutating 加载时直接报 `EXCEPTION_NOT_APPLICABLE`，非 mutating 时只警告。结果写进 `effective_rules` 交给模型，但没有任何程序按它去检查代码。
- `idevstd script <name>` 会派发到 pin 的 runtime 里的脚本，脚本名白名单写在二进制里（`internal/route/dispatch.go`），例如 `validate_document` 对应 `skills/inhere-doc-workflow/scripts/validate_document.py`。所以引擎放在 runtime 中，二进制新增白名单项并负责转发；pin 低于 1.6.0 的 runtime 中没有引擎。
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
  ## GR104 文件规模（lint：error）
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
   - `command`：执行一条命令（参数列表，不经 shell），工作目录为仓库根；退出码非零即为发现；可选 `output_regex` 从输出中解析 `file:line: message`。执行面的限制见“安全”。
   - 其他种类（JSON 路径断言、目录结构断言等）等两个以上真实用例出现后再加（SR1405.1）。
4. 自测：检查块带 `examples: {"pass": [...], "fail": [...]}`，每个例子是 `{path, content}` 或 `{message}`。`path` 必须是安全的相对路径（不能是绝对路径，不能含 `..`）。自测把例子写进工作区 `tmp/idev-std/lint-selftest/` 下的一次性目录后逐例验证，规则作者不用写 Python 测试。`command` 种类不要求例子，它执行的脚本由各自的测试负责。★
   - 运行入口：`idevstd lint --self-test`；中央规则在本仓 `scripts/run_tests.py` 中跑；规则包在包的 tag/publish 流程中跑。`load` 时不执行自测。
5. 引擎位置：放在 runtime 的 `scripts/rule_lint.py`（标准库实现），由 `idevstd lint` 转发给 `idevstd script rule_lint`。模块选择复用 Loader 的 profile 与 `load_for` 逻辑，但不按任务类型过滤：lint 检查所有已绑定的规则。★
6. 检查块格式：新增 `schemas/rule-check.schema.json`（字段 `kind`、`files`、`exclude`、`params`、`level`、`fix`、`examples`），每种 kind 的 `params` 用 `oneOf` 区分。检查块只能用三个反引号的 fence，因为 `_fenced_lines` 不比较 fence 长度。
7. glob 语义：自己实现匹配（`fnmatch` 不支持 `**`，`PurePath.full_match` 需要 Python 3.13）。规则为 `/` 分隔、相对 manifest 目录、`**` 匹配零到多级目录、`*` 不跨目录。exceptions 的 `path_globs` 用同一套实现。

代码组织：引擎放在 `plugins/inhere-dev-standards/scripts/rule_lint.py`（`validate_document.py` 在 `skills/inhere-doc-workflow/scripts/` 下，引擎通过 `command` 调用它，不移动它）；Go 侧只在 `internal/cli` 增加 `lint` 子命令转发与 `hooks install --git`。参照 1.4.1 的 hooks 实现方式。

## 本地规则（local_rules）

已核实的现状（`standards.py`）：
- `local_context` 的每个文件经 `safe_join` 限定在工作区内，缺失时报 `WORKSPACE_MANIFEST_INVALID`；整文件作为资源投递给每个任务，并计入工作区指纹。
- 规则编号由 `RULE_ID_PATTERN = (?:SR|GR|JR|FR|PR)\d+(?:\.\d+)?` 识别，目前没有 `LR`。
- `apply_exceptions` 只允许 catalog `rule_policies` 中为该规则声明过的 `override_types`；没有 policy 的规则不能加豁免。
- `extract_rules` 会忽略 fence 内像标题的行，所以检查块不会被误认为新规则；但检查块属于规则正文，计入 `content` 与 `normalized_hash`。给已有规则加检查块后，`pack-diff` 会把它报为已变更，这是预期行为。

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

## LR001 测试断言不用已弃用的 testutil/assert（lint：warn）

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
- 检查块原样投递：本版不做渲染。资源哈希、工作区指纹、DELTA 键和 Trusted Launcher bundle 都按原始文件计算，渲染会让这四处不一致（R1-03），所以推迟到后续版本单独设计。代价是检查块占用一些上下文，所以 `examples` 写得越短越好。
- 标记（Q4）：标记由规则作者写在规则标题末尾，例如 `## GR104 文件规模（lint：error）`，不由 Loader 追加。lint 检查标记与检查块的 `level` 是否一致，不一致报 `LINT_MARKER_MISMATCH`。
- lint：`rule_lint.py` 读取同一组文件里的检查块，不经过任务过滤。

### 豁免

- lint 以非 mutating 模式调用 Loader 的 `apply_exceptions`，复用它的结果，不另写一套豁免逻辑（mutating 模式遇到过期例外会直接报错，与 lint 只报警告的语义不符）。
- 本地规则：Loader 为每条 LR 规则合成 policy，允许 `scope_exclude` 与 `parameter_override`。参数类型从检查块 `params` 的值推导（数字、字符串、布尔），`parameter_override` 只能覆盖已有的键。没有检查块的 LR 规则只允许 `scope_exclude`。为此 Loader 要解析 LR 文件中的检查块（只取 `params` 及其类型，是“`load` 不解析检查块”的唯一例外），检查块 JSON 或 schema 非法时报 `LOCAL_RULES_INVALID`。
- `parameter_override` 只在整条规则级生效，schema 不允许它带 `scope`，本版不扩 schema。要对某个目录放宽，用 `scope_exclude` 排除该目录。
- 过期例外：Loader 的语义不变。lint 中过期例外不生效（发现照常报出），并另报 `LINT_EXCEPTION_EXPIRED`（`warn`）。
- 中央规则加上检查块时，需要在 catalog `rule_policies` 中同时声明允许的豁免类型（例如 GR104 允许 `scope_exclude`），否则工作区无法对其加豁免。

### 嵌套仓库

WP 根下有很多独立 git 仓库。规则的生效范围沿用 Loader 的绑定规则：
- 没有自己 `standards.json` 的子仓库向上找到 WP manifest，使用 WP 的本地规则；
- 有自己 manifest 的子仓库只用自己的规则。

pre-commit hook 按仓库安装；hook 把暂存文件路径换算为相对 manifest 目录的路径后再匹配 glob。`--all` 指当前所在 git 仓库的已跟踪文件（`git ls-files`），不跨进其他嵌套仓库。

### 新增或修改一条本地规则

1. 用 `idevstd lint --list` 查看已用编号，在 `docs/rules/local-rules.md` 末尾写 `## LR00N 标题` 和正文。
2. 需要程序检查时，加检查块：选 kind，写 `files` 与 `params`，至少一个 `fail` 例子和一个 `pass` 例子，`level` 先用 `warn`。
3. `idevstd lint --self-test`：校验检查块 schema 并逐例验证。
4. `idevstd lint --rule LR00N --all`：查看现有代码命中情况，修复存量问题或在 manifest 中加豁免。
5. 提交。下次 `load` 时规则生效，pre-commit 开始检查；观察一段时间、误报可以接受后，把 `level` 改为 `error`。

修改或删除规则也只是编辑这个文件，不涉及 idevstd 发版。首版不提供 `idevstd lint new` 脚手架，用样例模板代替（SR1405.1）。

## 关键流程

`idevstd lint` 的执行过程：
1. 定位工作区：bound 时读 manifest；unbound 时使用 `load` 对 unbound 目录选择的同一 runtime（`default_release`），只执行中央基线规则中的检查。runtime 中没有 `rule_lint.py`（pin 低于 1.6.0）时报 `LINT_RUNTIME_UNSUPPORTED`，唯一恢复动作是把 pin 升到 1.6.0 或更高。
2. 收集规则模块：中央规则按 profile 选取，加上规则包模块和 `local_rules`；解析所有检查块，用 schema 校验。块非法时报 `LINT_CHECK_INVALID`，并指明规则编号和文件。
3. 确定检查范围：
   - `--staged` 取暂存区文件（pre-commit 默认），文件内容从暂存区读取（`git show :<path>`），不读工作树，避免部分暂存时误报或漏报；
   - `--changed [--base <ref>]` 取工作树相对 base 的改动；
   - 给出路径时检查这些路径；
   - `--all` 取全部已跟踪文件。
   提交信息检查只在给出 `--commits <range>` 或 `--commit-msg-file <path>`（commit-msg hook 使用）时运行。
4. 逐个检查执行，产生发现。正则类检查放在一个子进程里批量执行，整体有超时，超时报 `LINT_CHECK_TIMEOUT` 并指明规则编号（Python `re` 没有超时，`signal.alarm` 在 Windows 上不可用）。单文件超过 1 MiB 或单行超过 10000 字符时跳过并报 `warn`。
5. 应用 `exceptions`（语义见“豁免”）：`scope_exclude` 去掉匹配路径上的发现；`parameter_override` 在执行前替换整条规则的检查参数；过期例外不生效，并另报 `LINT_EXCEPTION_EXPIRED`（`warn`）。
6. 输出：默认是人读的表格，`--json` 输出机器可读结果。任一 `error` 级发现时退出码为 1，只有 `warn` 时为 0。

触发方式（候选）：
- ★ T1 git hook：`idevstd hooks install --git` 安装两个 hook，不依赖哪个 Agent，也覆盖人。
  - `pre-commit`：`idevstd lint --staged`；`commit-msg`：`idevstd lint --commit-msg-file "$1"`，SR1206 由它检查。
  - hook 目录用 `git rev-parse --git-path hooks` 得出，兼容 worktree 与子模块（`.git` 是文件的情况）。设置了 `core.hooksPath`，或者目标 hook 已存在时，不写文件，只输出追加片段。
  - 脚本以 `#!/bin/sh` 开头（Git for Windows 用自带的 sh 执行 hook）。找不到 `idevstd` 时打印明确提示并放行，exit 0：缺少工具不阻断提交。lint 报 `error` 时 exit 1，阻断提交（Q3）。
  - 验收要在 Windows 主机上实际提交一次，确认 hook 能找到 `idevstd.exe` 并按退出码放行或阻断。
- T2 文档工作流：中央规则 SR1103 的检查块用 `command` 调用 runtime 内的 `validate_document`，只检查范围内的 `docs/design/*.md` 与 `docs/plans/*.md`；SKILL 原有的“运行 validator”文字本版保留不删。
- T3 Agent Stop hook：Stop 时对改动文件跑 lint，有 `error` 时 block 并把发现作为 reason 回给模型。效果最强，但每次停下都要跑一遍，误报会直接打断工作，建议观察一个版本后再做（deferred）。
- T4 gofer stage 关卡：在阶段推进前调用 lint，由 gofer 侧实现，本设计只提供 `--json` 输出（deferred）。

规则文字的变化：带检查块的规则在标题末尾写标记 `（lint：error）` 或 `（lint：warn）`（见“加载”），正文暂不缩短。等观察到误报率可以接受后，再考虑把正文缩成一句（Q4）。

### 契约与 schema 变更清单

| 位置 | 变更 |
|---|---|
| `schemas/workspace-manifest.schema.json`、`standards.py` 的 `allowed` 集合 | 新增 `local_rules`（字符串数组，唯一、非空） |
| `standards.py` | `RULE_ID_PATTERN` 增加 `LR`；新增资源类型 `local_rule`；为 LR 合成 policy；错误码表登记 `LOCAL_RULES_INVALID` |
| `schemas/resolver-output.schema.json`、`agent-resolution-output.schema.json` 及 context-delivery 输出 | 新增可选字段 `local_rule_files`，提升对应契约版本号（计划阶段核实各自的当前版本） |
| `trusted_launcher.py` 与 `trusted-launcher-bundle.schema.json` | 增加 `local_rule` 角色，按原始文件进 bundle |
| 新增 `schemas/rule-check.schema.json` | 检查块格式 |
| `internal/route/dispatch.go`、`internal/cli` | 白名单加 `rule_lint`；新增 `lint` 子命令；`hooks install/check/uninstall --git` |
| 错误码（lint 输出，不进 Loader） | `LINT_CHECK_INVALID`、`LINT_CHECK_UNTESTED`、`LINT_CHECK_TIMEOUT`、`LINT_MARKER_MISMATCH`、`LINT_EXCEPTION_EXPIRED`、`LINT_RUNTIME_UNSUPPORTED` |

规则包的检查块：`_read_rule_pack_dir` 和 `load` 都不解析检查块，所以检查块非法不会让 `load` 报 `RULE_PACK_INVALID`。检查块由 lint 解析，非法时报 `LINT_CHECK_INVALID`；包发布流程中的自测负责在发布前发现问题。

## 安全、数据、运维与回滚

- 安全：
  - 前 4 种检查只读文件和 git 数据，不执行代码。`command` 会执行声明的命令，与运行项目测试同级。通用限制：参数列表执行、不经 shell、工作目录固定为仓库根、有超时。
  - 中央和规则包的 `command`：`argv[0]` 只能是 runtime 或包内脚本的相对路径，用 `safe_join` 校验，禁止绝对路径、`..` 和经符号链接逃出目录；由 lint 用当前 Python 解释器执行。不开放“已安装工具名”：`go run`、`go generate` 之类的参数一样能执行任意代码，工具名白名单只是名义上的边界（R1-09，比 Q2 原建议更严）。需要调用 go、golangci-lint 时，由包内脚本包一层，脚本随包评审。
  - 本地规则的 `command` 可以执行任意命令，但默认不运行：要求显式开启，方式是 `hooks install --git --allow-local-commands`（写进 hook 的命令行），或手动运行时加 `--allow-local-commands`。未开启时这类检查报一条 `warn`，说明已跳过。这样克隆一个自带 `standards.json` 的第三方仓库，并不会在提交时执行它声明的命令。
  - 正则检查在子进程中执行、整体限时，并有文件大小与行长上限（见“关键流程”第 4 步）。
  - 中央规则里的 `examples` 属于 `references/` 内容，发版前同样要通过 `scan_private_terms.py`。
- 数据：不写任何业务文件；hook 安装只写 git hook 目录；自测只写工作区 `tmp/idev-std/lint-selftest/`。
- 运维：新增的 manifest 字段 `local_rules` 与 1.5.0 的情况相同，必须和 pin 升到 1.6.0 放在同一个提交里。
- 回滚：卸载 hook（`hooks uninstall --git`），pin 退回 1.5.0 前先删掉 `local_rules`。

## 决策

用户于 2026-12-13 回复“Q1–Q5 按建议”，以下结论按建议定稿：
- D1：检查块嵌在规则正文后（方向 1A）。
- D2：首版只做 5 种检查。除 `command` 外，`examples` 自测为必需项：没有 `fail` 例子的检查块报 `LINT_CHECK_UNTESTED`。
- D3：新增 manifest 字段 `local_rules`，本地规则编号为 `LR<数字>`；每个任务都投递，计入指纹；Loader 为 LR 合成豁免 policy（详见“本地规则（local_rules）”）。
- D4：豁免只走 manifest 的 `exceptions`，不支持行内注释豁免，避免 Agent 自行添加豁免。
- D5：默认触发点为 git pre-commit 与 commit-msg（T1）；T3 和 T4 deferred。
- D8：`command` 的边界比 Q2 原建议更严：中央和规则包只能调用包内脚本；本地规则可以执行任意命令，但需要显式开启（R1-09）。
- D9：本版不渲染检查块，标记写在规则原文中（R1-03）；渲染留待后续版本。
- D10：`parameter_override` 只做整条规则级（R1-01）。
- D6：新检查默认为 `warn`，观察后由规则作者改为 `error`。GR104、SR1206 这类确定性检查可以直接用 `error`。
- D7：试点规则：
  - 中央：GR104（`error`）、GR107 行数（`warn`）、GR109 正则（`warn`）、SR1206（`error`）、文档 validator 的 `command` 接入；
  - inhere 规则包：SR2002（`error`）；
  - WP：试写一条本地 LR 规则。

## 待确认事项

以下 Q1–Q5 已按建议确认（用户原话：“Q1–Q5 按建议”），保留原文供追溯。

- Q1：本地规则放在 manifest 的 `local_rules` 指向的文件里（D3），还是直接允许 `local_context` 中的文件带检查块？建议前者：本地事实和本地规则分开，规则编号可查。
- Q2：`command` 种类的边界。规则包里的 `command` 能否执行任意命令？建议中央和规则包只能调用包内脚本或白名单工具（go、git、golangci-lint 等），本地规则不限（工作区自己负责）。也可以首版不做 `command`，只做 4 种纯数据检查，更安全，但已有 validator 就无法接入，复杂检查也写不了。
- Q3：pre-commit 有 `error` 时是否阻止提交？建议阻止（这正是让规则生效的地方），紧急情况可用 `git commit --no-verify`，并在规则文字中写明 Agent 不得自行使用 `--no-verify`。
- Q4：带检查的规则，正文是否缩短为一句？建议本版只加标记，下个版本按误报情况再定。
- Q5：Stop hook（T3）是否进入 1.6.0？建议 deferred：先用 pre-commit 观察误报，再把 lint 放进对话循环。

## 结论与人工计划 Gate

第 1 轮合并轴评审（0.2）：FAIL。blocker 为 R1-01、R1-02，另有 major R1-03 至 R1-11、minor R1-12 至 R1-16；0.3 已逐条修订。R1-16 建议收缩范围：其中渲染改造已推迟（D9）；validator 接入保留，因为在收紧后的 `command` 下它只是调用 runtime 内脚本，改动很小。0.3 闭合确认：PASS-with-fixes，R1-01 至 R1-16 全部关闭；N1（标题标记不影响解析）无需改动，N2（LR 检查块由 Loader 解析、lint 用非 mutating 模式）与 N3（`command` 路径用 `safe_join` 校验）已作为措辞补充写入本版。

本设计在闭合确认通过、用户批准后进入规划；批准设计不授权实施。
