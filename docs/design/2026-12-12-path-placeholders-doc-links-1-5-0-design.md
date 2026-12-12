<!-- template_id: design; template_version: 1.2.0 -->
# 工作区路径占位符与文档引用链接检查（1.5.0） 设计

> 状态：Draft 0.1 / 待人工计划批准

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-12-12 | Claude | 初稿 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 思考模式、scope freeze 与停止条件

- 严谨型。核心目标有两个：
  - P：review ledger 等 artifact 的 `git_root` 可以写 `<WP>/...`，validator 和 candidate 工具能照常校验；
  - L：design/plan/review/runbook 引用仓库内文档时写成可点击的相对链接，由 validator 检查，不只靠文字规则。
- scope freeze：只做 P 与 L，不建通用 lint 框架（见「待确认事项」Q3）。
- review budget：本机工具档，一轮合并轴评审；有 `CORE_BLOCKING` 时修订后做一轮闭合确认，仍有阻断项交用户决定。
- 停止条件：发现展开占位符必须改动 Locator（Go）或 Loader 的 pin 解析时，停止并报告。

## 背景与目标

suga、xhen 是公开 GitHub 仓库，用户要求文档里不出现本机工作区路径。suga 会话把 `docs/review/` 下 ledger 的 230 处 `git_root` 从 `/d/work/inhere/my-tools-dev/...` 改成 `<WP>/...` 后，`validate_document --companion` 全部报 `ARTIFACT_SCHEMA_V2_INVALID`；换回绝对路径即通过（issue `my-tools-up96`）。

用户的另一处反馈：生成的设计、计划文档里，大量对仓库内文档的引用写成了行内代码，无法点击跳转。例如 suga 的 design/plan 里写成行内代码的 `.md` 路径有 599 处，写成链接的只有 20 处。

目标：
- P：在公开仓库里提交的 ledger 不含本机路径，仍能通过 validator，`git_candidate_revision` 也能用；
- L：新写的 design/plan/review/runbook 引用仓库内存在的 `.md` 文档时一律写成相对链接；写成行内代码时 validator 报错，并给出替换文本。

## 名词

- 占位符：形如 `<NAME>` 的路径前缀，`NAME` 只允许 `[A-Z][A-Z0-9_]*`。
- 工作区 manifest：`standards.json`（`workspace-manifest/v1`）。从 artifact 所在目录向上查找，取最近的一份；查找规则与 Locator 相同。
- 文档引用：行内代码 span 的内容是一个以 `.md` 结尾的相对路径，且该文件在仓库中存在。

## 范围与非目标

范围（均在 `plugins/inhere-dev-standards/` 下）：
- `schemas/workspace-manifest.schema.json`：新增可选的 `path_placeholders`；
- `skills/inhere-load-standards/scripts/standards.py`：manifest 允许的字段集合加入 `path_placeholders`，并校验其取值；
- `schemas/document-workflow-artifacts-v2.schema.json`、`schemas/supmode-reliability-artifacts-v2.schema.json`：`$defs/git_root` 同时接受占位符形式；
- 新模块 `scripts/path_placeholders.py`：查找 manifest 并展开占位符；
- `skills/inhere-doc-workflow/scripts/validate_document.py`：companion 读入后先展开；`--kind` 检查增加文档引用链接（L）；
- `scripts/git_candidate_revision.py`：读 candidate 时展开；生成 candidate 时，如果路径位于已声明的占位符目录下，则收缩为占位符形式；
- `skills/inhere-run-supmode/scripts/validate_preflight.py`：读入 artifact 后先展开；
- 规则文字：`inhere-doc-workflow` 的 design/plan/review/runbook 合同各加一行“仓库内文档用相对链接”，并说明这一条由 validator 检查；
- 测试与 fixture。

非目标：
- 不支持在 `git_root` 以外的字段使用占位符。suga 只在 `git_root` 用了占位符，其他路径字段本来就是仓库相对路径；
- 不允许 `path_placeholders` 的值写绝对路径，也不按平台分别配置；
- L 不检查链接是否指向已存在的文件，也不检查 `.md` 以外的文件和目录（deferred）；
- 不批量改写历史文档；
- 不新增 `idevstd lint` 命令或通用规则-检查注册表（Q3）。

## 已确认事实与规范

- `document-workflow-artifacts-v2.schema.json` 的 `$defs/git_root` pattern 为 `^(?:[A-Za-z]:[/\\]|/)[^\r\n]+$`，被 plan_candidate、git_candidate、`GIT_PATH_AT_COMMIT` 和 workspace_baseline 引用。
- `validate_document.py`、`git_candidate_revision.py` 和 `validate_preflight.py` 都直接对 `git_root` 调用 `Path(...).resolve()` 或 `git -C`。
- `standards.py` 第 767–771 行只允许 manifest 使用固定的 7 个字段，出现未知字段即报 `WORKSPACE_MANIFEST_INVALID`。因此 1.4.1 的 Loader 读到含 `path_placeholders` 的 manifest 会失败。
- Go 侧（`internal/route`、`internal/cli`）只按需读取 `standards_release` 等字段，不拒收未知字段。
- suga 仓库没有自己的 `standards.json`，管它的是 WP 根那份（pin 1.4.1）。
- `validate()` 已经对 design/plan 逐行检查（`DUPLICATE_SECTION`、`LITERAL_NEWLINE_ESCAPE`），并有 `_without_code()` 等工具函数。
- 适用规则：SR1403/SR1405（最小充分）、SR1409（暴露度）、SR1107（DPI-flow）。

暴露度：本机工具档。
- 发布渠道：GitHub 仓库 `inhere/idev-standards` 上的 tag。安装方式：维护者在本机用 `idevstd` 把 tag 安装到 `~/.idevstd/releases`。`~/.idevstd/workspaces.json` 只登记了维护者的工作区。尚未对外宣传，没有已知外部用户（仓库可见性在计划阶段由主机 `gh` 核实并记入计划）；
- 恢复方式：把 manifest 的 pin 退回 1.4.1，或 revert；
- 不迁移持久数据：已有 ledger 原样有效，`<WP>` 形式是新增的；
- 不涉及 Secret，不新增出机器的动作；
- 不改变安全边界：占位符展开后的路径必须仍在 manifest 所在目录内（见 D2）。

## 总体方案

P：在 `standards.json` 声明占位符映射。artifact 读入后、schema 校验前统一展开一次，下游代码看到的始终是绝对路径。生成 candidate 时自动写成占位符形式。

L：`validate_document --kind` 对正文的行内代码逐个检查。内容是相对 `.md` 路径、并能在仓库中解析到已存在文件的，报 `DOC_REF_NOT_LINKED`，并给出 `[path](相对本文档的路径)` 作为替换文本。

## 架构

```text
standards.json  ──(向上查找)──┐
  path_placeholders           │
                              ▼
artifact JSON ─strict load─► path_placeholders.expand(artifact, artifact_path) ─► schema 校验 ─► 现有检查
                                         ▲
git_candidate_revision ─────────────────┘（读：expand；写：contract）
```

代码组织：`scripts/path_placeholders.py` 与 `scripts/git_candidate_revision.py` 并列，作为三个调用方共享的工具模块，不放进任一 Skill 目录。导入方式与 `validate_document.py` 现在导入 `git_candidate_revision` 相同。

## 关键流程

展开（`expand`）：
1. 递归遍历 artifact，只处理键为 `git_root` 且值以 `<` 开头的字符串；
2. 从 artifact 文件所在目录向上查找 `standards.json`。找不到时报 `PATH_PLACEHOLDER_NO_MANIFEST`；
3. 在 `path_placeholders` 中查 `NAME`，未声明时报 `PATH_PLACEHOLDER_UNDECLARED: <NAME>`；
4. 结果为 `manifest 目录 / 值 / 子路径`，经 resolve 后必须位于 manifest 目录之内，否则报 `PATH_PLACEHOLDER_INVALID`；
5. 用绝对路径替换原值后继续 schema 校验。错误统一以 `ARTIFACT_*` 同级的错误码输出，不再落到 `oneOf matched 0 branches`。

收缩（`contract`，仅 candidate 输出）：manifest 声明的某个占位符目录是 `git_root` 的祖先时，输出 `<NAME>/相对路径`。多个占位符都匹配时取最长的；manifest 未声明时保持现有的绝对路径输出。

文档引用（L）：
1. 跳过围栏代码块，逐行找出行内代码 span；
2. span 内容匹配 `^[A-Za-z0-9_.-][A-Za-z0-9_./-]*\.md$`，且不含 `..` 越出仓库根；
3. 依次相对于文档所在目录和文档所在的 Git 根解析，任一处存在即命中；
4. 命中时报 `DOC_REF_NOT_LINKED: <行号>: <span> → [<span>](<相对文档的路径>)`。已经写在链接文字里的 span（`[`x.md`](...)`）不报。

## 安全、数据、运维与回滚

- 安全：D2 防止通过占位符把校验指向 manifest 目录以外；值不能写绝对路径，避免 manifest 泄露本机路径。
- 数据：已有 ledger 不变；schema 只放宽 `git_root`。
- 运维：WP 的 `standards.json` 须在同一个提交里升 pin 到 1.5.0 并加 `path_placeholders`（D4）。其他工作区不加该字段，不受影响。
- L 对已有文档的影响：只在重新运行 `validate_document --kind` 时报错。历史文档不会被自动重验；需要重验的旧文档由作者按替换文本修复。
- 回滚：pin 退回 1.4.1 前须先删掉 `path_placeholders`，并把 ledger 换回绝对路径（或接受这些 ledger 在 1.4.1 下校验失败）。

## 决策

- D1：只有 `git_root` 支持占位符。`<NAME>` 和 `<NAME>/子路径` 两种形式都可以，原有绝对路径继续有效。
- D2：`path_placeholders` 的值只允许相对 manifest 所在目录的路径（`.` 表示 manifest 目录本身），展开结果不得越出该目录。
- D3：在读入后、schema 校验前统一展开，schema 的 `git_root` 同时接受占位符形式。这样直接用 schema 校验的工具也不会误报；不展开就无法通过后续 git 检查。
- D4：1.4.1 Loader 会拒收新字段，所以加 `path_placeholders` 与把 pin 升到 1.5.0 必须放在同一个提交里。
- D5：L 报错误而不是警告，因为用户要求的就是强制执行。只对“仓库中存在的 `.md` 文件”报错，以控制误报。
- D6：1.5.0 为 minor 版本：manifest 和 artifact schema 各新增一个可选形式，没有破坏性改动。

## 待确认事项

- Q1：L 的范围是否只限 `.md`？建议先只做 `.md`；源码文件、目录的链接化列为 deferred，用一个版本观察误报后再决定。
- Q2：L 是否也覆盖 review 报告和 runbook？建议覆盖，四类受治理文档统一执行。
- Q3：把“可程序化检验的规则”统一收进命令（`idevstd lint`、规则到检查的注册、hook 自动触发）另立 1.6.0 设计。本版 L 是这一做法的第一个实例，不在本版建框架。

## 结论与人工计划 Gate

本设计需要用户批准 Q1–Q3 后才能进入规划；设计批准不授权实施。
