<!-- template_id: plan; template_version: 1.3.1 -->
# 规则落到命令：声明式规则检查与 idevstd lint（1.6.0） 实施计划

> 状态：Draft 0.3 / 已批准（2026-12-13 用户：“批准计划，开始实施”；含 Gate 1 所列 4 处偏离；授权本仓与 inhere 规则包仓库 A–D、V 的本地实施与本地提交；F 波外部动作另行授权）（0.1 第 1 轮合并轴评审 BLOCKED：P1-01、P1-02；0.2 闭合确认 PASS-with-fixes，N-01..N-03 在 0.3 修正）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.3 | 2026-12-13 | Claude | 闭合确认纠正：B3 完成标准改在去 pin 克隆上运行（N-01）；`consumer_mode` 只作用于规则包（N-02）；未捕获异常统一退出码 2（N-03）；`output_regex` 无匹配时回退为末行（S-1）；F3 写出临时仓库 manifest 全文（S-3） |
| 0.2 | 2026-12-13 | Claude | 第 1 轮评审：SR1103 改为逐文件执行 `{file}` 并定为 `warn`（P1-01、P1-04）；Windows hook 真实提交移到 F3 之后、临时仓库自带 manifest（P1-02）；hook 只在退出码 1 时阻断（P1-03）；WP 装 hook 单列 Gate 并写明影响（P1-04）；前置统计补 SR1103、SR2002、WP 提交信息（P1-05）；契约版本不升列为偏离（P1-06）；`command` 读工作树列为偏离（P1-07）；补全 I1 签名与 `mutating=False`（P1-08）；检查块解析只在 Loader 一处、schema 按 `kind` 分支（P1-09）；中央或规则包出现 LR 编号报错（P1-10）；正则按规则分进程（P1-11）；只给提交参数时只跑提交检查（P1-12）；hook 目录取绝对路径并补子模块用例（P1-13）；自测直接枚举例子文件并进全量测试（P1-14）；投递分支显式处理（P1-15）；`-I` 下自行设置导入路径（P1-16）；SR2002 定为 `warn`（P1-17）；规则包 `main` 推送、policy 带 `parameters`（P1-18）；补全可追溯表（P1-19）；GR107 改为 `**/cmd/*/main.go`、150 行 |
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
- S3：`idevstd hooks install --git` 在普通仓库、worktree、子模块中安装 pre-commit 与 commit-msg；已有 hook 或设置了 `core.hooksPath` 时只输出片段；lint 退出码 1 时阻断，找不到 idevstd 或 lint 以其他非零码退出时放行并提示；Windows 主机上真实提交验证。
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

- I1 Loader 抽取 `_select_modules(catalog, profiles, selected_profiles, classes, rule_pack, baseline_only, all_rules) -> tuple[list[str], dict[str, str]]`：把 `_build_resolution_snapshot` 中从 `baseline_only` 分支、`expand_profiles`/`_expand_with_pack`，到 always_load、按 `load_for` 选模块、规则包模块与 `_merge_rule_pack` 合并的一段（约 1996–2026 行）原样移出，返回模块列表与合并后的规则表，两处调用。属于等价抽取，验收是现有测试断言不变。
- I2 本地规则（`standards.py`）：
  - `RULE_ID_PATTERN` 改为 `(?:SR|GR|JR|FR|PR|LR)\d+(?:\.\d+)?`；
  - manifest 新字段 `local_rules`：校验同 `local_context`（字符串、唯一、非空、`safe_join`、文件存在）；
  - `extract_rule_checks(text) -> list[{rule_id, title, checks: [dict]}]`：检查块解析的唯一实现，放在 `standards.py`，lint 引擎复用。只认三个反引号的 `` ```json idevstd-check `` fence；一条规则可以有多个检查块，归属于其前面最近的规则标题；JSON 非法或不符合 `rule-check` schema 时抛 `StandardsError`，由调用方决定错误码；
  - `_load_local_rules(workspace_root, manifest) -> list[LocalRuleFile]`：每个文件用 `extract_rules` 与 `extract_rule_checks` 解析；出现非 `LR` 编号、跨文件重号、与核心或规则包重号，或者检查块非法时，报 `LOCAL_RULES_INVALID`（文案含文件与规则编号）；
  - 反向检查：中央规则文件或规则包规则文件中出现 `LR` 编号时报 `LOCAL_RULES_INVALID`（`_module_rules` 与 `_read_rule_pack_dir` 中各加一处判断）；
  - 合成 policy：有检查块的 LR 规则为 `{"override_types": ["scope_exclude", "parameter_override"], "parameters": {键: {"type": 推导类型}}}`，推导规则为 bool→boolean、int→integer、float→number、str→string，其他类型的参数不进入 `parameters`；无检查块的为 `{"override_types": ["scope_exclude"], "parameters": {}}`。合成 policy 与 catalog policy 合并后传给 `apply_exceptions`，catalog 中不得出现 `LR` 键；
  - LR 规则以来源模块 `local:<相对路径>` 并入 `all_rules` 与 `selected_rules`，不按任务过滤；
  - 资源类型 `local_rule`，路径与 `local_context` 相同（绝对路径），计入 `workspace_fingerprint_paths`；`_required_resource` 的错误码映射与 `_semantic_resource_payloads` 都加与 `local_context` 同样的显式分支；投递时附带一行说明“本地规则：与核心规则冲突时以核心为准。”（同 `pack_notice` 的写法，资源类型 `local_notice`）；
  - 输出新增可选字段 `local_rule_files`；`agent-resolution-output.schema.json` 的 kind 枚举（约 143 行）加 `local_rule`，`trusted-launcher-bundle.schema.json` 的 role 枚举加 `local_rule`；`context-delivery-output` 不枚举资源类型，不改。
  - 契约版本号不升（偏离设计“提升对应契约版本号”）：现状 `resolver-output/v1` 已带可选的 `pack_rule_files`、`agent-resolution-output/v2` 已为 `pack_rule` 单设分支，同一契约内加可选字段与枚举项的形态与之相符；升版本会牵动所有消费方与夹具，超出本版范围。列入人工 Gate 第 1 项的偏离披露。
- I3 lint 的规则来源：`standards.collect_lint_sources(workspace) -> dict`，返回 `bound`、`workspace_root`（manifest 目录）、`rule_files: [{path, origin: core|pack|local, base_dir}]`、`effective_rules`（按编号索引）、`warnings`。选择模块时 `classes` 取全部非内部任务类；`_load_rule_pack` 与 `apply_exceptions` 都传 `mutating=False`；`consumer_mode=True` 只传给 `_load_rule_pack`，不对核心调用 `_require_runtime_release`（lint 不做核心 runtime 身份检查，源码检出上也能运行）；pin 一致性检查照常执行（当前 runtime 与 pin 不符时抛 `SESSION_FINGERPRINT_CHANGED`）；unbound 时走 `default_release`、只返回基线模块。复用 I1 与 I2，不复制选择逻辑。
- I4 引擎 `plugins/inhere-dev-standards/scripts/rule_lint.py`（标准库），CLI：

  ```text
  rule_lint.py [--workspace DIR] [--json] [--rule ID]... [--allow-local-commands] [--timeout SEC]
               [--staged | --changed [--base REF] | --all | PATH...]
               [--commits RANGE | --commit-msg-file FILE]
  rule_lint.py [--workspace DIR] --self-test [--file RULE.md]...
  rule_lint.py [--workspace DIR] --list
  ```

  - 范围参数与提交参数至少给一个。只给提交参数时只跑 `commit_message` 检查（commit-msg hook 的用法）；只给范围参数时不跑提交检查。`--commit-msg-file` 读取时去掉以 `#` 开头的行和 `# ------------------------ >8 ------------------------` 之后的内容（`git commit -v`）。
  - 退出码：0 无 `error` 发现；1 有 `error` 发现；2 配置或用法错误（`LINT_CHECK_INVALID`、`LINT_CHECK_UNTESTED`（自测时）、Loader 的 `StandardsError`）。`main` 捕获所有未预期异常，打印 `LINT_INTERNAL_ERROR` 后以 2 退出，避免 Python 默认的退出码 1 被 hook 当成发现。
  - `--json` 输出：`{"ok": bool, "findings": [{"rule_id", "level", "path", "line", "message", "fix"}], "diagnostics": [{"code", "level", "message"}]}`；人读输出每条一行 `LEVEL RULE path:line message（修复：fix）`，末尾一行计数。`LINT_*` 诊断的文案归引擎所有。
  - 检查块解析：复用 I2 的 `extract_rule_checks`（非法时报 `LINT_CHECK_INVALID`）；一条规则的多个检查块各自独立执行（SR1103 要分别检查 design 与 plan）。
  - `rule-check.schema.json`：顶层按 `kind` 的 `const` 做 `oneOf`，每个分支固定该 kind 的 `params` 形状，避免 `params` 级 `oneOf` 在 `{"regex": …}` 上同时命中两支。
  - 导入：脚本按 `__file__` 把 plugin 的 `scripts/` 与 `skills/inhere-load-standards/scripts/` 插入 `sys.path`（先例 `validate_document.py` 第 21 行），因为 `-I` 不加脚本目录；`--regex-worker` 分支只用标准库，其他模块延迟导入。
  - glob：`glob_match(pattern, rel_path)`，`**/` 匹配零到多级目录，`**` 匹配任意，`*` 与 `?` 不跨 `/`；路径一律相对 manifest 目录、`/` 分隔。exceptions 的 `path_globs` 用同一函数。
  - 范围：`--staged` 用 `git diff --cached --name-only -z --diff-filter=ACMR`，内容用一次 `git cat-file --batch` 读取 `:<path>`；内容按 UTF-8 解码，失败的文件跳过并报 `warn`；Windows 上换算路径前统一分隔符；`--changed` 用 `git diff --name-only -z <base>`（默认 `HEAD`）加未跟踪文件；`--all` 用当前仓库的 `git ls-files -z`。仓库根与 manifest 目录不同时换算路径，落在 manifest 目录之外的文件跳过。
  - 种类：
    - `max_lines`：`params.max`（整数 ≥1），超过时在第 `max+1` 行报一条；
    - `forbid_pattern`：`params.regex`、`params.scope`（`line`|`file`），`line` 每个命中行一条，`file` 报第一个命中位置；
    - `require_pattern`：`params.regex`，只支持 `scope=file`，整文件无命中时报一条（行号 0）；
    - `commit_message`：`params.regex` 对首行 `re.search`；以 `Merge `、`Revert "`、`fixup! `、`squash! ` 开头的信息跳过；
    - `command`：`params.argv`（字符串数组）。`{files}` 展开为全部匹配路径、执行一次；`{file}` 对每个匹配路径各执行一次。路径以仓库根为基准（`cwd` 是仓库根）。无匹配时不执行。退出码 1 视为发现：有 `params.output_regex`（命名组 `path`、`line`、`message`）时按行解析，缺 `path` 组时取当次的 `{file}`；无 `output_regex`，或有 `output_regex` 但一行都没匹配上时，报一条、消息取输出末行。其他非零退出码报 `LINT_COMMAND_FAILED`（`warn`），不算发现。
  - 正则执行：每条带正则的检查块一个子进程，经 `subprocess` 运行 `python -I rule_lint.py --regex-worker`（stdin 传该检查块与文件内容的 JSON），每个子进程超时默认 10 秒（`--timeout`）。超时时终止该子进程，报 `LINT_CHECK_TIMEOUT`，消息含规则编号，级别取该检查块的 `level`。单文件超过 1 MiB 或任一行超过 10000 字符时跳过该文件，报 `warn`。
  - 豁免：从 `effective_rules` 取 `excluded_scopes`（命中路径的发现丢弃）与 `parameters`（执行前覆盖 `params` 同名键）；过期例外由 I3 的 warnings 识别，lint 不应用它并报 `LINT_EXCEPTION_EXPIRED`（`warn`）。
  - 标记：规则标题含 `（lint：error）` 或 `（lint：warn）` 时，必须与其所有检查块中最高的 `level` 一致，否则报 `LINT_MARKER_MISMATCH`（`warn`）；有检查块但没有标记同样报。
- I5 `command` 执行面（D8）：
  - origin 为 core 或 pack 时，`argv[0]` 必须是相对路径，用 `safe_join(base_dir, argv[0])` 校验（拒绝绝对路径、`..`、符号链接越界），以 `sys.executable` 执行；
  - origin 为 local 时，未给 `--allow-local-commands` 则跳过并报 `warn`；给了则原样执行 `argv`；
  - 一律 `shell=False`、`cwd=` 仓库根、超时同 `--timeout`；
  - `command` 读工作树文件而非暂存区内容（被调用的脚本按路径读文件，例如 `validate_document` 还要在原位置查 git），偏离设计 R1-07“不读工作树”的原文。部分暂存时可能与提交内容不一致，人读输出中注明，并在 SKILL 文字中说明；列入人工 Gate 第 1 项的偏离披露。
- I6 自测：每个例子写入工作区 `tmp/idev-std/lint-selftest/<随机名>/`，以该目录为 base_dir、直接枚举写入的例子文件执行该检查块（不依赖 git）；`fail` 例子必须至少产生一条发现，`pass` 例子不得产生发现；例子 `path` 用 `_safe_relative` 校验。commit 类例子用 `{"message": ...}`。结束后删除该目录。`--file` 用于规则包发布前直接对规则文件自测。中央规则的自测由 `test_rule_lint` 中的一个用例对 `references/` 执行，因此进入 `scripts/run_tests.py`。
- I7 Go：
  - `ScriptPaths` 加 `"rule_lint": "scripts/rule_lint.py"`；
  - `commands.go` 新增 `case cmd == "lint"`，转发到 `script rule_lint`，参数原样传递。所选 runtime 中脚本不存在时，返回 `route.Error{Code: "LINT_RUNTIME_UNSUPPORTED"}`，文案为“工作区 pin 的 runtime <ver> 不含 lint；把 pin 升到 1.6.0 或更高”；
  - `hooks install|check|uninstall --git [--allow-local-commands] [--workspace DIR]`：`--git` 与 `--agent` 互斥。hook 目录取 `git -C <ws> rev-parse --git-path hooks`，结果为相对路径时与 `<ws>` 拼接成绝对路径。`core.hooksPath` 已设置，或者目标文件存在且不是 idevstd 生成的（首行后第二行有标记 `# idevstd-managed`），只打印片段、exit 0、不写文件。uninstall 只删带标记的文件；check 报告两个 hook 是否存在且带标记。
  - hook 内容（pre-commit；commit-msg 同理，命令为 `lint --commit-msg-file "$1"`）：

    ```sh
    #!/bin/sh
    # idevstd-managed
    if ! command -v idevstd >/dev/null 2>&1; then
      echo "idevstd: not found on PATH, lint skipped" >&2
      exit 0
    fi
    idevstd lint --staged
    rc=$?
    if [ "$rc" -eq 1 ]; then
      exit 1
    fi
    if [ "$rc" -ne 0 ]; then
      echo "idevstd: lint failed to run (exit $rc), commit allowed" >&2
    fi
    exit 0
    ```

  - 只有退出码 1（有 `error` 发现）阻断提交。退出码 2（检查块或本地规则非法、Loader 错误）、`LINT_RUNTIME_UNSUPPORTED`、idevstd 低于 0.8.0 没有 `lint` 子命令等情况，一律放行并提示：工具故障不阻断提交，与“找不到工具放行”一致。

  - `--allow-local-commands` 写入两条命令行末尾。
- I8 试点（D7），规则标题加标记：
  - GR104：`max_lines`，`files: ["**/*.go"]`，`max: 1000`，`error`；catalog `rule_policies` 增加 `GR104: {"override_types": ["scope_exclude", "parameter_override"], "parameters": {"max": {"type": "integer", "minimum": 1}}}`；
  - GR107：`max_lines`，`files: ["**/cmd/*/main.go"]`（通过 WP 绑定的嵌套仓库也能匹配），`max: 150`，`warn`；policy 为 `{"override_types": ["scope_exclude"], "parameters": {}}`（`catalog.schema.json` 要求 `parameters`）；
  - GR109：`forbid_pattern`，`files: ["**/*.go"]`，`exclude: ["**/*_test.go"]`，JSON 中的正则原文为 `"_ = os\\.(WriteFile|Remove|RemoveAll|Rename|MkdirAll|Chmod)\\("`，`warn`；policy 同 GR107；
  - SR1206：`commit_message`，正则 `^[a-z]+(\([^)]+\))?!?: \S`（规则文字写“等前缀”，所以只要求小写类型前缀），`error`；
  - SR1103：两个 `command` 检查块，`files` 分别为 `**/docs/design/*.md`、`**/docs/plans/*.md`，`argv` 为 `["skills/inhere-doc-workflow/scripts/validate_document.py", "--kind", "design"|"plan", "{file}"]`（`validate_document` 一次只接受一个文档），`output_regex` 为 `^\s*"(?P<message>[A-Z][A-Z_]+[^"]*)",?$`（取 JSON `errors` 中的每一项），`warn`。用 `warn` 而非 `error`：WP 等仓库有按旧模板写的历史文档，编辑它们时 validator 可能报错，按 D6 新检查先观察；
  - inhere SR2002：`forbid_pattern`，`files: ["**/*_test.go"]`，禁止导入 `github.com/gookit/goutil/testutil/assert`，`warn`。规则包规则没有 `rule_policies`，工作区无法对其加豁免，所以首版用 `warn`；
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
- 实施前在本仓与 WP 上用一次性原型脚本（写在 `tmp/lint-1-6/`）统计试点规则的命中，结果写入进度：GR104 超过 1000 行的 `.go` 文件、`**/cmd/*/main.go` 行数、GR109 正则命中、SR2002 命中、两个仓库最近 200 条提交信息不匹配 SR1206 正则的条数（评审时 WP 有 2 条：一条无前缀、一条工具生成），以及两个仓库已跟踪的 `docs/design`、`docs/plans` 文档经 `validate_document` 的失败数（SR1103）。`error` 级试点（GR104、SR1206）有命中时，先停下：要么在进度中写明用豁免吸收，要么调参数；不改设计结论。
- 已知事实：本仓 profile 为 `ai-workspace`，不含 `go` 模块，GR 系列试点在本仓不生效，只在 `go-tools` 类工作区（如 WP）生效。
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
- 验证: `UT test_resolver_core.py`、`UT test_rule_packs.py`、`UT test_trusted_launcher.py`、`UT test_rule_pack_characterization.py`，四者不改断言。
- 完成标准: 四个测试文件全绿，diff 只有移动与调用。
- 依赖: —

### A2 本地规则加载与契约

- 文件: `standards.py`、`skills/inhere-load-standards/scripts/trusted_launcher.py`、`schemas/workspace-manifest.schema.json`、`schemas/resolver-output.schema.json`、`schemas/agent-resolution-output.schema.json`、`schemas/context-delivery-output.schema.json`（若其中枚举资源类型）、`schemas/trusted-launcher-bundle.schema.json`、新增 `schemas/rule-check.schema.json`、`scripts/tests/test_local_rules.py`（新）、`scripts/tests/test_schema_contracts.py`（路径相对 `plugins/inhere-dev-standards/`）
- 动作: 按 I2、I3 实现；`rule-check.schema.json` 按设计“架构”第 6 项与 I4，顶层按 `kind` 做 `oneOf`（`schema_validator` 不支持 `anyOf`）；`trusted_launcher` 的 bundle 角色加 `local_rule`，按原始文件读入。
- 验证: `UT test_local_rules.py`，用例覆盖：
  - 声明 `local_rules` 后 `resolve_workspace` 输出含 `local_rule_files`，`effective_rules` 含 LR 编号，语义资源含 `local_rule` 与 `local_notice`；
  - 改动本地规则文件后 `session_fingerprint` 变化；
  - 非 `LR` 编号、跨文件重号、文件缺失、路径越界、检查块非法分别报 `LOCAL_RULES_INVALID` 或 `WORKSPACE_MANIFEST_INVALID`；中央或规则包规则文件中出现 `LR` 编号报 `LOCAL_RULES_INVALID`；
  - `extract_rule_checks`：多块归属、fence 内的标题不切分规则、四个反引号的块不识别、`rule-check` schema 按 `kind` 分支校验；
  - `scope_exclude` 与 `parameter_override` 引用 LR 编号可用，类型不符报 `EXCEPTION_NOT_APPLICABLE`，无检查块的 LR 规则拒绝 `parameter_override`；
  - trusted bundle 包含本地规则文件；
  - `collect_lint_sources` 在 mutating 类任务存在时也不因过期例外报错，并在 warnings 中给出过期项；unbound 时只含基线模块。
  另跑 `UT test_schema_contracts.py`、`UT test_resolver_core.py`、`UT test_trusted_launcher.py`。
- 完成标准: 用例通过；不声明 `local_rules` 的现有用例断言不变（S6）。
- 依赖: A1

### B1 检查块 schema、解析与 glob

- 文件: `plugins/inhere-dev-standards/scripts/rule_lint.py`（新）、`scripts/tests/test_rule_lint.py`（新）
- 动作: 按 I4 实现导入路径设置、经 `collect_lint_sources` 与 `extract_rule_checks` 收集检查块、`glob_match`、`--list`。
- 验证: `UT test_rule_lint.py -k parse`、`-k glob`。用例：非法检查块报 `LINT_CHECK_INVALID`（含规则编号与文件）、`**/` 零级与多级、`*` 不跨目录、以 `python -I` 运行脚本时导入正常。
- 完成标准: 用例通过。
- 依赖: A2

### B2 范围、数据检查、豁免与输出

- 文件: `rule_lint.py`、`test_rule_lint.py`
- 动作: 按 I4 实现 `--staged/--changed/--all/路径`、路径换算、`max_lines`、`forbid_pattern`、`require_pattern`、`commit_message`（`--commits`、`--commit-msg-file`）、豁免、标记检查、人读与 JSON 输出、退出码。
- 验证: `UT test_rule_lint.py -k scope`、`-k kinds`、`-k exceptions`、`-k output`。用例：
  - 部分暂存时按暂存内容判断（工作树超限、暂存未超限不报，反之报）；
  - 嵌套仓库路径换算，manifest 目录之外的文件跳过；
  - 四种检查的命中与不命中；merge 信息跳过；`--commit-msg-file` 去掉注释行与 scissors 段；只给提交参数时不跑文件检查；
  - `scope_exclude` 丢弃发现、`parameter_override` 改阈值、过期例外不生效并报 `LINT_EXCEPTION_EXPIRED`；
  - 标记不一致报 `LINT_MARKER_MISMATCH`；
  - 退出码 0/1/2 与 JSON 字段；注入一个未预期异常时退出码为 2 并输出 `LINT_INTERNAL_ERROR`。
- 完成标准: 用例通过。
- 依赖: B1

### B3 正则子进程、command 与自测

- 文件: `rule_lint.py`、`test_rule_lint.py`
- 动作: 按 I4 的正则执行、I5、I6 实现。
- 验证: `UT test_rule_lint.py -k timeout`、`-k command`、`-k selftest`。用例：
  - 灾难性回溯正则（如 `(a+)+$` 对长串）在 `--timeout 2` 下终止并报含规则编号的 `LINT_CHECK_TIMEOUT`，其他规则照常执行，总耗时小于 5 秒；
  - 超过 1 MiB 的文件跳过并报 `warn`；
  - core 来源的 `argv[0]` 为绝对路径、含 `..`、符号链接越界时都拒绝；
  - local 来源未开启时跳过并报 `warn`，开启后执行；
  - `{files}` 与 `{file}` 展开、无匹配时不执行；退出码 1 按 `output_regex` 解析、缺 `path` 组时取 `{file}`；退出码 2 报 `LINT_COMMAND_FAILED`；
  - 自测：`fail` 例子不产生发现时报错，`pass` 例子产生发现时报错，缺 `fail` 报 `LINT_CHECK_UNTESTED`，`command` 免例子，例子路径越界拒绝，临时目录在 `tmp/idev-std/lint-selftest/` 下（不是 git 仓库也能运行）并在结束后删除；
  - 一个用例对 plugin `references/` 执行自测并要求全部通过（D1 之前该目录没有检查块，用例为空通过）。
- 完成标准: 用例通过；在 `tmp/lint-1-6/` 下本仓的去 pin 克隆（做法同 V1）上运行 `rule_lint.py --all` 不报 2。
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
- 验证: `go test ./internal/cli -run 'HooksGit'`。用例（临时目录 `git init`，worktree 用 `git worktree add`，只在 `TMPDIR` 下的临时仓库内）：普通仓库写入两个文件且可执行；worktree 与子模块（`.git` 是文件）写入 `rev-parse --git-path hooks` 指向的目录；`--workspace` 指向仓库子目录时写入正确的绝对路径；hook 脚本在 sh 下对 lint 退出码 0、1、2 分别放行、阻断、放行（用桩 `idevstd` 脚本）；`core.hooksPath` 已设置与已有非托管 hook 时只打印片段、不写文件；uninstall 只删托管文件；`--allow-local-commands` 写入命令行；`--git` 与 `--agent` 同时给出时报用法错误。
- 完成标准: 用例通过；`hooks.go` 与新文件均不超过 1000 行。
- 依赖: C1

### D1 中央试点、模板与 SKILL 文字

- 文件: [plugins/inhere-dev-standards/references/rules-go.md](../../plugins/inhere-dev-standards/references/rules-go.md)、`references/rules-development-commit.md`、`references/rules-documentation.md`、`standards-catalog.json`、`templates/local-rules.md`（新）、`skills/inhere-load-standards/SKILL.md`、`skills/inhere-doc-workflow/SKILL.md`，以及 golden digest 等受影响的测试夹具
- 动作: 按 I8 写检查块、标记与 policy；模板与两处 SKILL 文字。
- 验证: `python3 plugins/inhere-dev-standards/scripts/rule_lint.py --self-test` 全部通过（`UT test_rule_lint.py -k references` 同步覆盖）；`UT test_rule_contracts.py`、`UT test_semantic_contracts.py`、`UT test_rule_snapshot.py`；`python3 scripts/scan_private_terms.py`（以 `IDEV_STD_PRIVATE_TERMS` 指向私有词表）无命中。
- 完成标准: 自测与上述测试通过；规则正文除标题标记与检查块外不改字。
- 依赖: B3

### D2 inhere 规则包 SR2002

- 文件: inhere 规则包仓库的 `references/rules-go.md`、`rule-pack.json`（`version` 0.1.0 → 0.2.0，`core_min` 不变）、`README.md`（发布步骤加一行自测命令）
- 动作: 按 I8 写 SR2002 检查块与标记；本地提交，不打 tag。
- 验证: `python3 <本仓>/plugins/inhere-dev-standards/scripts/rule_lint.py --self-test --file references/rules-go.md` 通过；在本仓用 `standards._read_rule_pack_dir` 读该目录不报错（检查块不影响包结构校验）。
- 完成标准: 自测通过，规则包本地提交完成。
- 依赖: B3

### V1 全量与真实环境验证

- 文件: 只写本仓 `tmp/lint-1-6/`（不提交）
- 动作:
  - 在干净 HEAD 上跑 `python3 scripts/run_tests.py` 与 `go test ./...`；
  - 用工作树引擎对本仓与 WP 根仓库各跑一次 `--all`，结果存档。两者的 manifest 都 pin 了 1.5.0 的 release 与 revision，工作树 runtime 的 pin 一致性检查会拒绝，所以在 `tmp/lint-1-6/` 下 `git clone` 两个仓库，删除克隆中 `standards.json` 的 `standards_release` 与 `standards_revision`（现有测试的 manifest 同样不 pin），WP 克隆再加上 F5 将要提交的 `local_rules` 与规则文件，然后在克隆上运行；
  - Windows 主机上的 hook 真实提交放到 F3 之后执行（见 F3）：发布前没有可被 pin 的 1.6.0 runtime，临时仓库无法绑定到工作树版本。V1 阶段该项记为 `UNVERIFIED_REAL_ENV`。
- 验证: 全量 0 失败；两份存档中 `error` 级发现为 0 或均已在进度中说明处理方式。
- 完成标准: S1、S2、S4–S6 有可复查的存档；S3 的容器侧由 C2 用例覆盖，Windows 侧待 F3。
- 依赖: A–D

### F1–F5 发布与迁移（须经人工 Gate 第 2 项另行授权）

| 任务 | 动作 | 验证 |
|---|---|---|
| F1 | 克隆演练后执行 `release_flow prepare --version 1.6.0 --apply --commit`、`tag --apply`；`cmd/idevstd/VERSION` 0.7.2 → 0.8.0，构建三平台 idevstd（内嵌 1.6.0） | 私有词扫描无命中；全量测试全绿 |
| F2 | 主机 publish 1.6.0；中央仓库 adopt；refresh-cache（主机与容器 shim）；promote-stable | 各阶段 APPLIED，doctor PASS |
| F3 | 在主机 Windows 与容器 Linux 安装 idevstd 0.8.0；然后提交一个只写本仓 `tmp/` 的主机 job：在 `tmp/lint-1-6/hookrepo` 中 `git init`，写入自己的 `standards.json`（全文为 `{"$schema": "inhere-dev-standards://workspace-manifest/v1", "standards_release": "1.6.0", "profiles": ["go-tools"], "local_context": [], "exceptions": []}`，使它不向上绑定到本仓），`hooks install --git` 后分别提交超过 1000 行的 `.go` 文件、合规文件、不合规提交信息，再在 PATH 中去掉 idevstd 提交一次 | `idevstd version` 显示 embedded=1.6.0；pin 1.5.0 的工作区运行 `idevstd lint` 报 `LINT_RUNTIME_UNSUPPORTED`；四次提交依次为阻断、通过、阻断、放行并提示 |
| F4 | inhere 规则包打 tag `v0.2.0`，推送远端 `inhere/inhere-dev-rules` 的 `main` 与 tag；WP 执行 `pack update --all` | WP `load` 投递 SR2002 新文字；`ls-remote` 与本地一致 |
| F5 | WP 先单独 `upgrade --workspace <WP> --yes` 到 1.6.0，再加 `local_rules` 与 `docs/rules/local-rules.md`（一条 `warn` 级 LR 规则：文档引用不写本机工作区绝对路径，`exclude` 掉规则文件自身），按 pathspec 提交这些文件；在本仓执行 `hooks install --git`；WP 根仓库的 hook 仅在人工 Gate 第 2 项单独点名时安装；主机 `upgrade --all --yes --commit` 升级其余工作区；push 本仓 `main` 与 tag `v1.6.0` | `idevstd workspaces` 全部 OK 在 1.6.0；WP `idevstd lint --all` 退出码 0 且列出 LR001 的 `warn`；本仓提交一次时 hook 运行；`ls-remote` 与本地一致 |

## 回滚与恢复

- publish 之前：可以放弃本地提交；规则包未打 tag 前同样可以放弃。
- publish 之后：已发布的 runtime 与规则包版本保留，不覆盖、不移动 tag。
- 工作区回退到 1.5.0：先 `hooks uninstall --git`，删掉 `local_rules`，再改 pin。
- hook 误阻断时的临时处理由用户决定（Agent 不得自行 `--no-verify`）：用户可以手动卸载 hook，或在 manifest 中加豁免。
- 回滚需要重新取得授权。

## 人工 Gate

1. 批准本计划：只授权 A、B、C、D 波次在本仓与 inhere 规则包仓库内的本地实施与本地提交，以及 V1 只写 `tmp/` 的验证。本计划相对已批准设计有四处偏离，随本项一并批准：
   - 契约版本号不升（I2，P1-06）；
   - `command` 检查读工作树而非暂存区（I5，P1-07）；
   - hook 只在退出码 1 时阻断，lint 自身故障放行并提示（I7，P1-03）；
   - inhere SR2002 首版用 `warn`，设计 D7 原定 `error`：规则包规则无法加豁免（I8，P1-17）。
2. 外部动作 Gate（V 完成后、F1 之前）：用户在当前会话点名 1.6.0 并授权以下目标，缺哪一项就不执行哪一项：
   - `prepare --apply --commit`、`tag --apply`；
   - 主机 `publish --apply`、中央仓库 `adopt --apply`、`refresh-cache --apply`、`promote-stable`；
   - F3：在主机 Windows 与容器 Linux 安装 idevstd 0.8.0；
   - F3 之后只写 `tmp/` 的主机 hook 验收 job；
   - F4：推送规则包仓库 `main` 与 tag `v0.2.0`，WP `pack update`；
   - F5：WP 的 pin、`local_rules` 本地提交，本仓的 hook 安装，`upgrade --all --yes --commit`（届时逐个列出工作区名），push 本仓 `main` 与 tag `v1.6.0`；
   - F5 可选项，单独点名才执行：在 WP 根仓库安装 hook。影响：WP 有其他 Agent 会话并发提交，安装后它们的提交也会经过 lint，SR1206（`error`）会阻断无类型前缀的提交信息；恢复动作是在 WP 执行 `idevstd hooks uninstall --git`。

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
| R1-07 | B2、I5 | 部分暂存用例；`command` 读工作树为已披露偏离 |
| R1-04、P1-15 | A2 | schema 与投递分支用例 |
| R1-10、R1-11、P1-14 | B3、D2 | `-k selftest`、`-k references`、规则包 `--file` 自测 |
| R1-12、R1-13、N1、P1-09 | A2、B1 | `extract_rule_checks` 与 glob 用例 |
| R1-15、unbound 走 `default_release` | A2、B2 | `collect_lint_sources` unbound 用例、`--all` 范围用例 |
| R1-16 | — | 渲染已推迟（D9）；validator 接入保留（D1） |
| P1-03、P1-12、P1-13 | C2、B2 | hook 退出码用例、提交参数用例、子模块与子目录用例 |
| R1-08 | B3 | `-k timeout` |
| R1-14、S6 | A1、A2、C1、F3 | 现有测试不改断言、`-run Lint`、旧 pin 报错 |
| S1 | B2、V1 | `-k output`、存档 |
| S7 | F1–F5 | `idevstd workspaces`、远端 refs |

## 完成 Gate 与剩余工作

F5 完成后在进度中写完成总结（不超过 8 行），关闭 `my-tools-5hlu`。

剩余（deferred）：检查块渲染（D9）、Stop hook（T3）、gofer 关卡（T4）、规则正文缩短（Q4 下一版评估）、company 规则包试点。

## 实施记录

| 波次 | 提交 | 结果 |
|---|---|---|
| A | `e21fa2f`、`0cbaab6`、`fa54778` | 等价抽取四个测试文件断言不变；本地规则 20 个用例；复核时补强指纹用例（原用例新增规则会改 `effective_rules`，拦不住文件哈希缺失） |
| B | `d5eca10`、`de206f0`、`d4d6253`、`9109516`、`ab69071`、`87e5bc1`、`3eb2756` | 引擎 39 个用例；复核修正：过期例外由 Loader `skip_expired` 跳过，超时诊断不影响退出码 |
| C | `1479174`、`e4e674a` | `lint` 转发与 `hooks --git`；Go 全量、vet、gofmt 通过 |
| D | `452307e`、`50cca86`、`613b865`；规则包 `4b25743` | 自测例子可带 `params`（偏离 ⑤）；6 个中央检查块与 SR2002；三个引擎用例改用 `--rule` 限定（期望值不变） |
| V1 | — | Python 855、Go 全绿；去 pin 克隆 `--all` 本仓 0 error / 39 warn，WP 0 error / 31 warn；容器真实 git 验证 `--staged` 读暂存区、commit-msg、pin 1.5.0 报 `LINT_RUNTIME_UNSUPPORTED` |
| F1 | `eaa9d6c`（tag `v1.6.0`）、`871fb27` | 主机 `quick_validate` 4 个 Skill 通过；prepare 16 处 1.5.0→1.6.0；idevstd 0.8.0 三平台，`embedded=1.6.0@eaa9d6c1` |
| F2 | `612575b`；主机 job | publish doctor PASS；adopt BOUND/FULL/VERIFIED/PASS；refresh-cache Codex 与两个 shim VERIFIED（容器另刷）；promote-stable 1.5.0→1.6.0 |
| F3 | — | 主机与容器 idevstd 0.8.0；pin 1.5.0 的 WP 报 `LINT_RUNTIME_UNSUPPORTED`（退出码 3）；Windows hookrepo 四次提交依次阻断、通过、阻断、放行 |
| F4 | 规则包 tag `v0.2.0` | 远端 main 与 tag 与本地一致；只对 WP 执行 `pack update`（另一个使用该规则包的工作区仍为 0.1.0，未点名） |
| F5 | WP `69e1136`；各工作区 upgrade 提交 | WP lint `--all` 退出码 0，LR001 warn 4 条（`files` 收窄到 `docs/**/*.md`）；WP load 含 `local_rule`；本仓装 hook；其余 5 个已登记工作区升到 1.6.0；WP 根仓库 hook 未安装（未单独点名） |
