<!-- template_id: plan; template_version: 1.3.1 -->
# 规则落到命令：声明式规则检查与 idevstd lint（1.6.0） 实施计划

> 状态：Draft 0.1 / 待人工计划批准

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-12-13 | Claude | 初稿 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 思考模式、scope freeze 与停止条件

- 严谨型（SR1408：计划切回 RIGOROUS）。核心目标：实现已批准设计的 D1–D10，使 `idevstd lint` 能按规则旁的检查块检查代码与提交信息，工作区通过 `local_rules` 新增规则而不改 idevstd，并发布 1.6.0。
- scope freeze：只做设计“架构”“本地规则”“关键流程”“契约与 schema 变更清单”所列内容。不做检查块渲染（D9）、Stop hook（T3）、gofer 关卡（T4）、`lint new` 脚手架、JSON 路径或目录结构类检查。
- review budget：本机工具档，一轮合并轴评审；有 `CORE_BLOCKING` 时修订后做一轮闭合确认，仍有阻断项交用户决定。
- 停止条件：
  - 抽出模块选择 helper 后 `test_resolver_core`、`test_rule_packs`、`test_trusted_launcher` 任一断言需要改动（说明不是等价抽取）；
  - 正则子进程限时在 Windows 主机上不能可靠终止；
  - 试点检查在本仓或 WP 上的 `error` 级命中无法用设计内的豁免或参数消除。

## 目标与完成定义

- S1：在已绑定工作区运行 `idevstd lint --staged`，对暂存内容执行全部已绑定规则的检查块，输出规则编号、位置、消息、修复提示；有 `error` 时退出码 1，只有 `warn` 时 0，配置错误时 2。
- S2：在 manifest 中声明 `local_rules` 并写一条 `LR` 规则，不改 idevstd、不发版，下次 `load` 即投递该规则，`lint` 即检查它；`exceptions` 可以引用 `LR` 编号。
- S3：`idevstd hooks install --git` 在普通仓库、worktree 中安装 pre-commit 与 commit-msg；已有 hook 或设置了 `core.hooksPath` 时只输出片段；Windows 主机上真实提交一次，`error` 阻断、找不到 idevstd 时放行。
- S4：`idevstd lint --self-test` 验证所有检查块的例子；缺 `fail` 例子（`command` 除外）报 `LINT_CHECK_UNTESTED`。
- S5：试点规则生效：中央 GR104、GR107、GR109、SR1206、SR1103，inhere 规则包 SR2002，WP 一条 LR 规则。
- S6：不含 `local_rules` 与检查块的工作区，`load` 的输出与 1.5.0 逐字段相同（现有测试全绿）；pin 低于 1.6.0 的工作区运行 `lint` 报 `LINT_RUNTIME_UNSUPPORTED`。
- S7：1.6.0 发布为 stable，idevstd 0.8.0 安装到主机与容器；inhere 规则包发布 0.2.0；WP 在同一提交里 pin 1.6.0 并声明 `local_rules`。

## 范围、排除项与授权

- 范围：本仓 Loader、schema、lint 引擎、Go 命令、试点检查块与规则文字、样例模板及其测试；inhere 规则包的 SR2002 检查块与版本号；WP 的 `standards.json` 与 `docs/rules/local-rules.md`；本计划与进度记录。
- 排除：设计 D9 推迟的渲染；T3、T4；company 规则包；历史代码的存量修复（试点用 `warn` 或豁免吸收）。
- 授权：批准本计划只授权 A、B、C、D 波次在本仓与 inhere 规则包仓库内的本地实施与本地提交，以及 V 波次只写 `tmp/` 的验证（含一次只写 `tmp/` 的主机 job）。F 波次须在人工 Gate 第 2 项另行授权。
- `host_or_non_offline_action=REQUIRED`

## 输入与批准证据

- 设计：[2026-12-13-rule-checks-lint-1-6-0-design.md](../design/2026-12-13-rule-checks-lint-1-6-0-design.md) Draft 0.3（`5c0b7ba` 记录批准）。第 1 轮合并轴评审 FAIL（R1-01、R1-02），0.3 闭合确认 PASS-with-fixes，N2、N3 已写入。
- 用户 2026-12-13：“Q1–Q5 按建议”；“批准 1.6.0 设计 0.3”。设计批准只授权进入规划。
- issue：`my-tools-5hlu`。

## Workspace baseline

- Git root：中央仓库（远端 `inhere/idev-standards` 的本地检出），branch `main`，起草时 HEAD `5c0b7ba`，领先 `origin/main` 5 个提交（本设计的提交）；工作树干净。
- 第二个 Git root：inhere 规则包仓库（WP 下 `idev-std/inhere-rules`，远端 `inhere/inhere-dev-rules`），HEAD `eb38155`，tag `v0.1.0`。
- 提交前核对 `git status --short`，只纳入本任务文件，禁止 amend/rebase/reset。
- expected symbols（`standards.py`）：`RULE_ID_PATTERN`（第 125 行）、`extract_rules`、`validate_workspace_manifest` 的 `allowed`（约 768 行）、`_build_resolution_snapshot` 中的模块选择（约 2000–2060 行）与 `local_context` 处理（约 2068 行）、`apply_exceptions`、`_parameter_valid`、错误码表（第 77 行附近）、语义资源投递（约 2345–2366 行）。
- expected symbols（Go）：`internal/cli/commands.go` 的命令分派与 `script()`（`scriptWhitelist = route.ScriptPaths`），`internal/route/dispatch.go` 的 `ScriptPaths`，`internal/cli/hooks.go` 的 `hooks()`、`hooksInstall`、`hooksUninstall`、`hooksCheck`。
- 版本：`cmd/idevstd/VERSION` 为 0.7.2，F1 升到 0.8.0（新增子命令）。
- 运行目录：以下命令均在 Git root 运行。focused Python 测试用 `python3 -m unittest discover -s plugins/inhere-dev-standards/scripts/tests -t plugins/inhere-dev-standards/scripts/tests -p <文件> -k <名>`（下文简写为 `UT <文件> [-k 名]`）；全量用 `python3 scripts/run_tests.py`（要求 HEAD 干净）。Go 用 `go test ./internal/...`，`TMPDIR=/tmp/gofer-gotmp`。工作区 pin 仍是 1.5.0，所以工作树脚本一律用 `python3 <脚本路径>` 直接运行，不经 `idevstd script`。
- 测试不在导出了 `GIT_DIR`/`GIT_WORK_TREE` 的 shell 中运行；涉及 git 的用例在仓库内 `tmp/` 下 `git init` 临时仓库。

## 设计决定

- I1 Loader 抽取 `_select_modules(catalog, profiles, classes, rule_pack)`：把 `_build_resolution_snapshot` 中“always_load + 按 `load_for` 选模块 + 规则包模块”的一段原样移出，两处调用。属于等价抽取，验收是现有测试断言不变。
- I2 本地规则（`standards.py`）：
  - `RULE_ID_PATTERN` 改为 `(?:SR|GR|JR|FR|PR|LR)\d+(?:\.\d+)?`；
  - manifest 新字段 `local_rules`：校验同 `local_context`（字符串、唯一、非空、`safe_join`、文件存在）；
  - `_load_local_rules(workspace_root, manifest) -> list[LocalRuleFile]`：每个文件用 `extract_rules` 解析；出现非 `LR` 编号、跨文件重号、与核心或规则包重号，或者检查块 JSON 非法、不符合 `rule-check` schema 时，报 `LOCAL_RULES_INVALID`（文案含文件与规则编号）；
  - 合成 policy：有检查块的 LR 规则为 `{"override_types": ["scope_exclude", "parameter_override"], "parameters": {键: {"type": 推导类型}}}`，推导规则为 bool→boolean、int→integer、float→number、str→string，其他类型的参数不进入 `parameters`；无检查块的为 `{"override_types": ["scope_exclude"], "parameters": {}}`。合成 policy 与 catalog policy 合并后传给 `apply_exceptions`，catalog 中不得出现 `LR` 键；
  - LR 规则以来源模块 `local:<相对路径>` 并入 `all_rules` 与 `selected_rules`，不按任务过滤；
  - 资源类型 `local_rule`，路径与 `local_context` 相同（绝对路径），计入 `workspace_fingerprint_paths`；投递时附带一行说明“本地规则：与核心规则冲突时以核心为准。”（同 `pack_notice` 的写法，资源类型 `local_notice`）；
  - 输出新增可选字段 `local_rule_files`。按 `pack_rule_files` 的先例（`resolver-output/v1` 加字段时未升版本），各契约版本号不变，只在枚举与可选字段中加项。
- I3 lint 的规则来源：`standards.collect_lint_sources(workspace) -> dict`，返回 `bound`、`workspace_root`（manifest 目录）、`rule_files: [{path, origin: core|pack|local, base_dir}]`、`effective_rules`（按编号索引）、`warnings`。选择模块时 `classes` 取全部非内部任务类，`apply_exceptions` 固定 `mutating=False`；unbound 时只返回基线模块。复用 I1 与 I2，不复制选择逻辑。
- I4 引擎 `plugins/inhere-dev-standards/scripts/rule_lint.py`（标准库），CLI：

  ```text
  rule_lint.py [--workspace DIR] [--json] [--rule ID]... [--allow-local-commands] [--timeout SEC]
               (--staged | --changed [--base REF] | --all | PATH...)
               [--commits RANGE | --commit-msg-file FILE]
  rule_lint.py [--workspace DIR] --self-test [--file RULE.md]...
  rule_lint.py [--workspace DIR] --list
  ```

  - 退出码：0 无 `error` 发现；1 有 `error` 发现；2 配置或用法错误（`LINT_CHECK_INVALID`、`LINT_CHECK_UNTESTED`（自测时）、Loader 的 `StandardsError`）。
  - `--json` 输出：`{"ok": bool, "findings": [{"rule_id", "level", "path", "line", "message", "fix"}], "diagnostics": [{"code", "level", "message"}]}`；人读输出每条一行 `LEVEL RULE path:line message（修复：fix）`，末尾一行计数。`LINT_*` 诊断的文案归引擎所有。
  - 检查块解析：只认三个反引号的 `` ```json idevstd-check `` fence；一条规则可以有多个检查块，各自独立执行（SR1103 要分别检查 design 与 plan）。检查块归属于其前面最近的规则标题。
  - glob：`glob_match(pattern, rel_path)`，`**/` 匹配零到多级目录，`**` 匹配任意，`*` 与 `?` 不跨 `/`；路径一律相对 manifest 目录、`/` 分隔。exceptions 的 `path_globs` 用同一函数。
  - 范围：`--staged` 用 `git diff --cached --name-only -z --diff-filter=ACMR`，内容用 `git show :<path>`；`--changed` 用 `git diff --name-only -z <base>`（默认 `HEAD`）加未跟踪文件；`--all` 用当前仓库的 `git ls-files -z`。仓库根与 manifest 目录不同时换算路径，落在 manifest 目录之外的文件跳过。
  - 种类：
    - `max_lines`：`params.max`（整数 ≥1），超过时在第 `max+1` 行报一条；
    - `forbid_pattern`：`params.regex`、`params.scope`（`line`|`file`），`line` 每个命中行一条，`file` 报第一个命中位置；
    - `require_pattern`：`params.regex`，只支持 `scope=file`，整文件无命中时报一条（行号 0）；
    - `commit_message`：`params.regex` 对首行 `re.search`；以 `Merge `、`Revert "`、`fixup! `、`squash! ` 开头的信息跳过；
    - `command`：`params.argv`（字符串数组），`{files}` 展开为范围内匹配 `files` 的路径（无匹配则不执行），`params.output_regex` 可选（命名组 `path`、`line`、`message`），无 `output_regex` 时非零退出报一条、消息取输出末行。
  - 正则执行：所有正则类检查打包为一个任务，经 `subprocess` 运行 `python -I rule_lint.py --regex-worker`（stdin 传 JSON），整体超时默认 10 秒（`--timeout`）。超时时终止子进程，报 `LINT_CHECK_TIMEOUT`（级别取最高的待执行检查的级别）。单文件超过 1 MiB 或任一行超过 10000 字符时跳过该文件，报 `warn`。
  - 豁免：从 `effective_rules` 取 `excluded_scopes`（命中路径的发现丢弃）与 `parameters`（执行前覆盖 `params` 同名键）；过期例外由 I3 的 warnings 识别，lint 不应用它并报 `LINT_EXCEPTION_EXPIRED`（`warn`）。
  - 标记：规则标题含 `（lint：error）` 或 `（lint：warn）` 时，必须与其所有检查块中最高的 `level` 一致，否则报 `LINT_MARKER_MISMATCH`（`warn`）；有检查块但没有标记同样报。
- I5 `command` 执行面（D8）：
  - origin 为 core 或 pack 时，`argv[0]` 必须是相对路径，用 `safe_join(base_dir, argv[0])` 校验（拒绝绝对路径、`..`、符号链接越界），以 `sys.executable` 执行；
  - origin 为 local 时，未给 `--allow-local-commands` 则跳过并报 `warn`；给了则原样执行 `argv`；
  - 一律 `shell=False`、`cwd=` 仓库根、超时同 `--timeout`；
  - `command` 读工作树文件而非暂存区内容（被调用的脚本按路径读文件，例如 `validate_document` 还要在原位置查 git）。部分暂存时可能与提交内容不一致，人读输出中注明，并在 SKILL 文字中说明。
- I6 自测：每个例子写入工作区 `tmp/idev-std/lint-selftest/<随机名>/` 后按 `--all` 语义执行该检查块；`fail` 例子必须至少产生一条发现，`pass` 例子不得产生发现；例子 `path` 用 `_safe_relative` 校验。commit 类例子用 `{"message": ...}`。结束后删除该目录。`--file` 用于规则包发布前直接对规则文件自测。
- I7 Go：
  - `ScriptPaths` 加 `"rule_lint": "scripts/rule_lint.py"`；
  - `commands.go` 新增 `case cmd == "lint"`，转发到 `script rule_lint`，参数原样传递。所选 runtime 中脚本不存在时，返回 `route.Error{Code: "LINT_RUNTIME_UNSUPPORTED"}`，文案为“工作区 pin 的 runtime <ver> 不含 lint；把 pin 升到 1.6.0 或更高”；
  - `hooks install|check|uninstall --git [--allow-local-commands] [--workspace DIR]`：`--git` 与 `--agent` 互斥。hook 目录取 `git -C <ws> rev-parse --git-path hooks`。`core.hooksPath` 已设置，或者目标文件存在且不是 idevstd 生成的（首行后第二行有标记 `# idevstd-managed`），只打印片段、exit 0、不写文件。uninstall 只删带标记的文件；check 报告两个 hook 是否存在且带标记。
  - hook 内容（pre-commit；commit-msg 同理，命令为 `lint --commit-msg-file "$1"`）：

    ```sh
    #!/bin/sh
    # idevstd-managed
    if ! command -v idevstd >/dev/null 2>&1; then
      echo "idevstd: not found on PATH, lint skipped" >&2
      exit 0
    fi
    exec idevstd lint --staged
    ```

  - `--allow-local-commands` 写入两条命令行末尾。
- I8 试点（D7），规则标题加标记：
  - GR104：`max_lines`，`files: ["**/*.go"]`，`max: 1000`，`error`；catalog `rule_policies` 增加 `GR104: {"override_types": ["scope_exclude", "parameter_override"], "parameters": {"max": {"type": "integer", "minimum": 1}}}`；
  - GR107：`max_lines`，`files: ["cmd/*/main.go"]`，`max: 80`，`warn`；policy 允许 `scope_exclude`；
  - GR109：`forbid_pattern`，`files: ["**/*.go"]`，`exclude: ["**/*_test.go"]`，正则匹配 `_ = os.(WriteFile|Remove|RemoveAll|Rename|MkdirAll|Chmod)(`，`warn`；policy 允许 `scope_exclude`；
  - SR1206：`commit_message`，正则 `^[a-z]+(\([^)]+\))?!?: \S`（规则文字写“等前缀”，所以只要求小写类型前缀），`error`；
  - SR1103：两个 `command` 检查块，分别对 `docs/design/*.md`、`docs/plans/*.md` 调用 `skills/inhere-doc-workflow/scripts/validate_document.py --kind design|plan {files}`，`error`；
  - inhere SR2002：`forbid_pattern`，`files: ["**/*_test.go"]`，禁止导入 `github.com/gookit/goutil/testutil/assert`，`error`；
  - `templates/local-rules.md`：一条带检查块的示例与一条纯文字示例；
  - `skills/inhere-load-standards/SKILL.md` 与 `skills/inhere-doc-workflow/SKILL.md` 各加一句：提交前运行 `idevstd lint --staged`（装了 hook 时自动运行），Agent 不得使用 `--no-verify` 跳过（Q3）。

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | 按 profile/规则包选规则模块 | `_build_resolution_snapshot` 内的选择段 | 部分（逻辑嵌在快照构建中） | 抽出 `_select_modules`，两处调用 | OWNER_EXTENSION | lint 需要不按任务过滤、非 mutating 的选择结果，快照函数不提供 | 等价抽取，现有测试守住 |
| CAP-02 | 规则解析与豁免 | `extract_rules`、`apply_exceptions`、`_parameter_valid` | 是 | 原位扩展（LR 编号、合成 policy） | DIRECT_REUSE | 无 | 不另写豁免逻辑 |
| CAP-03 | 本地规则加载 | `local_context` 处理、`pack_rule` 资源与 `pack_notice` | 是（同构） | 在 Loader 内新增 `local_rule` 分支 | OWNER_EXTENSION | 现有资源类型不承载规则编号 | 与 `local_context` 共用路径校验 |
| CAP-04 | 检查执行引擎 | `validate_document.py` 逐行检查、`validate_semantic_contracts.py` 的嵌入 JSON 解析、`scan_private_terms.py` 的正则扫描 | 否 | — | MINIMAL_NEW_MODULE | 现有脚本各自服务单一文档或单一扫描，没有按规则数据执行、范围选择、豁免与退出码的入口 | 见 New module candidates |
| CAP-05 | 子命令转发与 hook 安装 | `idevstd script`、`hooks install`（Stop hook） | 是 | 在 `commands.go`、`hooks.go` 内扩展 | OWNER_EXTENSION | `hooks` 只支持 agent 配置文件，不写 git hook | 共用 `hooks` 子命令与参数解析 |

### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NM-01 | CAP-04 | `plugins/inhere-dev-standards/scripts/rule_lint.py` | `validate_document.py`、`validate_semantic_contracts.py`、`scan_private_terms.py` | 三者输入是单一文档或单一词表，不读规则模块 | 塞进 `validate_document.py` 会让文档 validator 承担代码扫描与 git 范围选择，违背其职责 | 设计 D1–D5 需要统一入口与 5 种检查 | 本仓 runtime 脚本，随核心发版；由 `idevstd lint` 转发 | 若后续合并进其他入口，删除脚本与 `ScriptPaths` 一项即可 |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| `schemas/rule-check.schema.json` 之外的第二个检查 registry | CAP-04 | 检查块就在规则文件中，再建 registry 会与规则正文双源 |
| `idevstd lint new` 脚手架 | CAP-04 | 设计已推迟，样例模板足够（SR1405.1） |

## 前置检查与 fail-closed 条件

- 工作树干净；`python3 scripts/run_tests.py` 与 `go test ./internal/...` 基线全绿，计数记入进度。
- 实施前在本仓与 WP 上用一次性原型脚本（写在 `tmp/lint-1-6/`）统计试点规则的命中：GR104 超过 1000 行的 `.go` 文件、`cmd/*/main.go` 行数、GR109 正则命中、最近 50 条提交信息不匹配 SR1206 正则的条数。`error` 级试点在本仓或 WP 有命中时，先停下：要么在计划进度中写明用豁免吸收，要么调参数；不改设计结论。
- F 之前用 `tmp/` 下的克隆演练 prepare，确认没有遗漏的 `1.5.0` 字面量。

## 波次与依赖

| 波次 | 任务 | 依赖 |
|---|---|---|
| A | A1 模块选择抽取 → A2 本地规则与契约 | — |
| B | B1 检查块 schema、解析、glob → B2 范围、四种数据检查、豁免与输出 → B3 正则子进程、`command`、自测 | A2 |
| C | C1 `lint` 转发 → C2 `hooks --git` | B1（C1 需要脚本存在才能测转发） |
| D | D1 中央试点与模板、SKILL 文字 → D2 inhere 规则包 SR2002 | B3 |
| V | V1 全量测试、试点命中存档、主机 Windows hook 真实提交 | A–D |
| F | F1 prepare/tag/构建 → F2 publish/adopt/refresh-cache/promote-stable → F3 安装 idevstd 0.8.0 → F4 规则包 0.2.0 → F5 WP pin 与 `local_rules` 同一提交、hook 安装、其余工作区 upgrade、push | V 与人工 Gate 第 2 项 |

## 任务

### A1 模块选择等价抽取

- 文件: `plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/standards.py`
- 动作: 按 I1 抽出 `_select_modules`，`_build_resolution_snapshot` 改为调用它；不改任何行为。
- 验证: `UT test_resolver_core.py`、`UT test_rule_packs.py`、`UT test_trusted_launcher.py`，三者不改断言。
- 完成标准: 三个测试文件全绿，diff 只有移动与调用。
- 依赖: —

### A2 本地规则加载与契约

- 文件: `standards.py`、`skills/inhere-load-standards/scripts/trusted_launcher.py`、`schemas/workspace-manifest.schema.json`、`schemas/resolver-output.schema.json`、`schemas/agent-resolution-output.schema.json`、`schemas/context-delivery-output.schema.json`（若其中枚举资源类型）、`schemas/trusted-launcher-bundle.schema.json`、新增 `schemas/rule-check.schema.json`、`scripts/tests/test_local_rules.py`（新）、`scripts/tests/test_schema_contracts.py`（路径相对 `plugins/inhere-dev-standards/`）
- 动作: 按 I2、I3 实现；`rule-check.schema.json` 按设计“架构”第 6 项，各 kind 的 `params` 用 `oneOf`（`schema_validator` 不支持 `anyOf`）；`trusted_launcher` 的 bundle 角色加 `local_rule`，按原始文件读入。
- 验证: `UT test_local_rules.py`，用例覆盖：
  - 声明 `local_rules` 后 `resolve_workspace` 输出含 `local_rule_files`，`effective_rules` 含 LR 编号，语义资源含 `local_rule` 与 `local_notice`；
  - 改动本地规则文件后 `session_fingerprint` 变化；
  - 非 `LR` 编号、跨文件重号、文件缺失、路径越界、检查块非法分别报 `LOCAL_RULES_INVALID` 或 `WORKSPACE_MANIFEST_INVALID`；
  - `scope_exclude` 与 `parameter_override` 引用 LR 编号可用，类型不符报 `EXCEPTION_NOT_APPLICABLE`，无检查块的 LR 规则拒绝 `parameter_override`；
  - trusted bundle 包含本地规则文件；
  - `collect_lint_sources` 在 mutating 类任务存在时也不因过期例外报错，并在 warnings 中给出过期项；unbound 时只含基线模块。
  另跑 `UT test_schema_contracts.py`、`UT test_resolver_core.py`、`UT test_trusted_launcher.py`。
- 完成标准: 用例通过；不声明 `local_rules` 的现有用例断言不变（S6）。
- 依赖: A1

### B1 检查块 schema、解析与 glob

- 文件: `plugins/inhere-dev-standards/scripts/rule_lint.py`（新）、`scripts/tests/test_rule_lint.py`（新）
- 动作: 按 I4 实现检查块提取（归属、多块、只认三个反引号）、schema 校验（复用 `schema_validator`）、`glob_match`、`--list`。
- 验证: `UT test_rule_lint.py -k parse`、`-k glob`。用例：多块归属、fence 内的标题不切分规则、四个反引号的块不识别、非法 JSON 报 `LINT_CHECK_INVALID`（含规则编号与文件）、`**/` 零级与多级、`*` 不跨目录。
- 完成标准: 用例通过。
- 依赖: A2

### B2 范围、数据检查、豁免与输出

- 文件: `rule_lint.py`、`test_rule_lint.py`
- 动作: 按 I4 实现 `--staged/--changed/--all/路径`、路径换算、`max_lines`、`forbid_pattern`、`require_pattern`、`commit_message`（`--commits`、`--commit-msg-file`）、豁免、标记检查、人读与 JSON 输出、退出码。
- 验证: `UT test_rule_lint.py -k scope`、`-k kinds`、`-k exceptions`、`-k output`。用例：
  - 部分暂存时按暂存内容判断（工作树超限、暂存未超限不报，反之报）；
  - 嵌套仓库路径换算，manifest 目录之外的文件跳过；
  - 四种检查的命中与不命中；merge 信息跳过；
  - `scope_exclude` 丢弃发现、`parameter_override` 改阈值、过期例外不生效并报 `LINT_EXCEPTION_EXPIRED`；
  - 标记不一致报 `LINT_MARKER_MISMATCH`；
  - 退出码 0/1/2 与 JSON 字段。
- 完成标准: 用例通过。
- 依赖: B1

### B3 正则子进程、command 与自测

- 文件: `rule_lint.py`、`test_rule_lint.py`
- 动作: 按 I4 的正则执行、I5、I6 实现。
- 验证: `UT test_rule_lint.py -k timeout`、`-k command`、`-k selftest`。用例：
  - 灾难性回溯正则（如 `(a+)+$` 对长串）在 `--timeout 2` 下终止并报 `LINT_CHECK_TIMEOUT`，总耗时小于 5 秒；
  - 超过 1 MiB 的文件跳过并报 `warn`；
  - core 来源的 `argv[0]` 为绝对路径、含 `..`、符号链接越界时都拒绝；
  - local 来源未开启时跳过并报 `warn`，开启后执行；
  - `{files}` 展开与无匹配时不执行；`output_regex` 解析；
  - 自测：`fail` 例子不产生发现时报错，`pass` 例子产生发现时报错，缺 `fail` 报 `LINT_CHECK_UNTESTED`，`command` 免例子，例子路径越界拒绝，临时目录在 `tmp/idev-std/lint-selftest/` 下并在结束后删除。
- 完成标准: 用例通过；`python3 plugins/inhere-dev-standards/scripts/rule_lint.py --all` 在本仓运行不报 2。
- 依赖: B2

### C1 lint 转发

- 文件: `internal/route/dispatch.go`、`internal/cli/commands.go`、`internal/cli/commands_test.go`
- 动作: 按 I7 加 `ScriptPaths` 项与 `lint` 分派；脚本缺失报 `LINT_RUNTIME_UNSUPPORTED`；usage 文本加一行。
- 验证: `go test ./internal/cli -run 'Lint'`。用例：参数原样转发；所选 runtime 无 `scripts/rule_lint.py` 时返回该错误码与恢复动作。
- 完成标准: 用例通过；`go vet ./...` 无新增告警。
- 依赖: B1

### C2 hooks --git

- 文件: `internal/cli/hooks.go`、`internal/cli/hooks_git.go`（新，避免 `hooks.go` 超过 1000 行，GR104）、`internal/cli/hooks_test.go`
- 动作: 按 I7 实现 install/check/uninstall 的 `--git` 分支。
- 验证: `go test ./internal/cli -run 'HooksGit'`。用例（临时目录 `git init`，worktree 用 `git worktree add`，只在 `TMPDIR` 下的临时仓库内）：普通仓库写入两个文件且可执行；worktree 写入 `rev-parse --git-path hooks` 指向的目录；`core.hooksPath` 已设置与已有非托管 hook 时只打印片段、不写文件；uninstall 只删托管文件；`--allow-local-commands` 写入命令行；`--git` 与 `--agent` 同时给出时报用法错误。
- 完成标准: 用例通过；`hooks.go` 与新文件均不超过 1000 行。
- 依赖: C1

### D1 中央试点、模板与 SKILL 文字

- 文件: [plugins/inhere-dev-standards/references/rules-go.md](../../plugins/inhere-dev-standards/references/rules-go.md)、`references/rules-development-commit.md`、`references/rules-documentation.md`、`standards-catalog.json`、`templates/local-rules.md`（新）、`skills/inhere-load-standards/SKILL.md`、`skills/inhere-doc-workflow/SKILL.md`，以及 golden digest 等受影响的测试夹具
- 动作: 按 I8 写检查块、标记与 policy；模板与两处 SKILL 文字。
- 验证: `python3 plugins/inhere-dev-standards/scripts/rule_lint.py --self-test` 全部通过；`UT test_rule_contracts.py`、`UT test_semantic_contracts.py`、`UT test_rule_snapshot.py`；`python3 scripts/scan_private_terms.py`（以 `IDEV_STD_PRIVATE_TERMS` 指向私有词表）无命中。
- 完成标准: 自测与上述测试通过；规则正文除标题标记与检查块外不改字。
- 依赖: B3

### D2 inhere 规则包 SR2002

- 文件: inhere 规则包仓库的 `references/rules-go.md`、`rule-pack.json`（`version` 0.1.0 → 0.2.0，`core_min` 不变）、`README.md`（发布步骤加一行自测命令）
- 动作: 按 I8 写 SR2002 检查块与标记；本地提交，不打 tag。
- 验证: `python3 <本仓>/plugins/inhere-dev-standards/scripts/rule_lint.py --self-test --file references/rules-go.md` 通过；在本仓用 `standards._read_rule_pack_dir` 读该目录不报错（检查块不影响包结构校验）。
- 完成标准: 自测通过，规则包本地提交完成。
- 依赖: B3

### V1 全量与真实环境验证

- 文件: 只写本仓 `tmp/lint-1-6/`（不提交）与主机 job 的 `tmp/`
- 动作:
  - 在干净 HEAD 上跑 `python3 scripts/run_tests.py` 与 `go test ./...`；
  - 用工作树引擎对本仓 `--all` 与 WP 根仓库 `--all` 跑一遍，结果存档；
  - 用 `bash scripts/build-idevstd.sh` 构建工作树版本的 Windows 二进制到 `tmp/`，提交一个只写 `tmp/` 的主机 job：把该二进制放在 job 自己的 PATH 前部，在 `tmp/lint-1-6/hookrepo` 中 `git init` 并 `hooks install --git`，然后分别提交一个超过 1000 行的 `.go` 文件（期望阻断）、一个合规文件（期望通过）、一条不合规提交信息（期望阻断），以及在 PATH 中去掉 idevstd 后提交（期望放行并打印提示）。
  - 该临时仓库没有 pin 1.6.0 的 runtime，lint 要派发到工作树 Plugin：实施时先核实 `INHERE_DEV_STANDARDS_ROOT`（exact-root 兼容入口）能否让 `lint` 派发到工作树。不能时，这项 Windows 真实提交验收移到 F3 之后，用已发布的 1.6.0 在同一个 `tmp/` 仓库中完成，并在进度中记为 `UNVERIFIED_REAL_ENV` 直到完成。
- 验证: 全量 0 失败；两份存档中 `error` 级发现为 0 或均已在进度中说明处理方式；主机 job 日志中四种情况与期望一致。
- 完成标准: S1–S6 都有可复查的存档或日志。
- 依赖: A–D

### F1–F5 发布与迁移（须经人工 Gate 第 2 项另行授权）

| 任务 | 动作 | 验证 |
|---|---|---|
| F1 | 克隆演练后执行 `release_flow prepare --version 1.6.0 --apply --commit`、`tag --apply`；`cmd/idevstd/VERSION` 0.7.2 → 0.8.0，构建三平台 idevstd（内嵌 1.6.0） | 私有词扫描无命中；全量测试全绿 |
| F2 | 主机 publish 1.6.0；中央仓库 adopt；refresh-cache（主机与容器 shim）；promote-stable | 各阶段 APPLIED，doctor PASS |
| F3 | 在主机 Windows 与容器 Linux 安装 idevstd 0.8.0 | `idevstd version` 显示 embedded=1.6.0；pin 1.5.0 的工作区运行 `idevstd lint` 报 `LINT_RUNTIME_UNSUPPORTED` |
| F4 | inhere 规则包打 tag `v0.2.0` 并推送远端 `inhere/inhere-dev-rules`；WP 执行 `pack update --all` | WP `load` 投递 SR2002 新文字 |
| F5 | WP 先单独 `upgrade --workspace <WP> --yes` 到 1.6.0，再加 `local_rules` 与 `docs/rules/local-rules.md`（一条 `warn` 级 LR 规则：文档引用不写本机工作区绝对路径，`exclude` 掉规则文件自身），按 pathspec 提交这些文件；在本仓与 WP 根仓库执行 `hooks install --git`；主机 `upgrade --all --yes --commit` 升级其余工作区；push 本仓 `main` 与 tag `v1.6.0` | `idevstd workspaces` 全部 OK 在 1.6.0；WP `idevstd lint --all` 退出码 0 且列出 LR001 的 `warn`；两个仓库各提交一次时 hook 运行；`ls-remote` 与本地一致 |

## 回滚与恢复

- publish 之前：可以放弃本地提交；规则包未打 tag 前同样可以放弃。
- publish 之后：已发布的 runtime 与规则包版本保留，不覆盖、不移动 tag。
- 工作区回退到 1.5.0：先 `hooks uninstall --git`，删掉 `local_rules`，再改 pin。
- hook 误阻断时的临时处理由用户决定（Agent 不得自行 `--no-verify`）：用户可以手动卸载 hook，或在 manifest 中加豁免。
- 回滚需要重新取得授权。

## 人工 Gate

1. 批准本计划：只授权 A、B、C、D 波次在本仓与 inhere 规则包仓库内的本地实施与本地提交，以及 V1 只写 `tmp/` 的验证与主机 job。
2. 外部动作 Gate（V 完成后、F1 之前）：用户在当前会话点名 1.6.0 并授权以下目标，缺哪一项就不执行哪一项：
   - `prepare --apply --commit`、`tag --apply`；
   - 主机 `publish --apply`、中央仓库 `adopt --apply`、`refresh-cache --apply`、`promote-stable`；
   - F3：在主机 Windows 与容器 Linux 安装 idevstd 0.8.0；
   - F4：inhere 规则包 tag `v0.2.0` 推送与 WP `pack update`；
   - F5：WP 的 pin、`local_rules` 本地提交，本仓与 WP 根仓库的 hook 安装，`upgrade --all --yes --commit`（届时逐个列出工作区名），push 本仓 `main` 与 tag `v1.6.0`。

## 可追溯性

| 需求 | 任务 | 验证 |
|---|---|---|
| D1、D2、S4 | B1、B3、D1 | `-k parse`、`-k selftest`、`--self-test` |
| D3、S2、N2 | A2 | `test_local_rules` |
| D4、D10、R1-01、R1-02 | A2、B2 | `-k exceptions`、`test_local_rules` 豁免用例 |
| D5、S3、R1-05、R1-06 | C2、V1 | `-run HooksGit`、主机真实提交 |
| D6、D7、S5 | D1、D2、F4、F5 | 自测、存档、WP `lint --all` |
| D8、R1-09、N3 | B3 | `-k command` |
| D9、R1-03 | A2 | 资源与指纹用例（按原始文件计算） |
| R1-07 | B2 | 部分暂存用例 |
| R1-08 | B3 | `-k timeout` |
| R1-14、S6 | A1、A2、C1、F3 | 现有测试不改断言、`-run Lint`、旧 pin 报错 |
| S1 | B2、V1 | `-k output`、存档 |
| S7 | F1–F5 | `idevstd workspaces`、远端 refs |

## 完成 Gate 与剩余工作

F5 完成后在进度中写完成总结（不超过 8 行），关闭 `my-tools-5hlu`。

剩余（deferred）：检查块渲染（D9）、Stop hook（T3）、gofer 关卡（T4）、规则正文缩短（Q4 下一版评估）、company 规则包试点。
