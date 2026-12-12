<!-- template_id: design; template_version: 1.2.0 -->
# 工作区路径占位符与文档引用链接检查（1.5.0） 设计

> 状态：Draft 0.2 / 已批准（2026-12-12 用户：“批准 1.5.0 设计 0.2 与计划 0.2”；设计批准只授权进入规划）（0.1 第 1 轮合并轴评审 BLOCKED：R1-01、R1-02；0.2 闭合确认 PASS，R2-01/R2-03 为措辞纠正，R2-02 转入计划）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.2 | 2026-12-12 | Claude | 第 1 轮评审：`source_root` 一并展开（R1-01）；列全展开入口、比较在展开后做（R1-02）；收缩从 git_root 向上查找（R1-03）；补规则文字范围（R1-04）；D4 操作顺序（R1-05）；L 只认已跟踪文件、裸文件名只按文档目录解析、跳过修订记录表、链接文字整段判断（R1-06/R1-07）；L 在 bundle 校验下也执行（R1-08）；生成报告用收缩形式（R1-09） |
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
- 根路径字段：artifact 中键为 `git_root` 或 `source_root` 的字段，两者在 schema 里共用 `$defs/git_root`。
- 文档引用：行内代码 span 的内容是一个以 `.md` 结尾的相对路径，且该文件已被 Git 跟踪。

## 范围与非目标

范围（均在 `plugins/inhere-dev-standards/` 下）：
- `schemas/workspace-manifest.schema.json`：新增可选的 `path_placeholders`；
- `skills/inhere-load-standards/scripts/standards.py`：manifest 允许的字段集合加入 `path_placeholders`，并校验其取值；
- `schemas/document-workflow-artifacts-v2.schema.json`、`schemas/supmode-reliability-artifacts-v2.schema.json`：`$defs/git_root` 同时接受占位符形式（同时作用于 `git_root` 和 `source_root`）；
- 新模块 `scripts/path_placeholders.py`：查找 manifest 并展开占位符；
- 展开入口（全部在比较之前展开，manifest 查找起点写在括号里）：
  - `skills/inhere-doc-workflow/scripts/validate_document.py`：companion 文件（artifact 所在目录）；
  - `scripts/git_candidate_revision.py`：读入的 candidate（candidate 所在文件的目录；CLI 参数用 cwd）；
  - `skills/inhere-run-supmode/scripts/validate_preflight.py`：读入的 artifact（artifact 所在目录）、preflight 正文「Plan and revision」字段（preflight 文档所在目录）、`--expected-plan-git-root`（cwd）；
  - `skills/inhere-run-supmode/scripts/supmode_reliability.py`：读入的 artifact 与 artifact set（artifact 所在目录）、`--expected-plan-git-root`（cwd）；
- 收缩：`git_candidate_revision.py` 生成 candidate 时，以及 `supmode_reliability.py` 渲染 completion markdown 的 `{{plan_git_root}}` 时；
- `validate_document.py` 的 `--kind` 检查增加文档引用链接（L）；
- 规则文字：`inhere-doc-workflow` 的 design/plan/review/runbook 合同各加一行“仓库内文档用相对链接”，并说明这一条由 validator 检查；`inhere-doc-workflow/SKILL.md` 的 candidate CLI 说明、`inhere-run-supmode/assets/templates/plan-checking.md` 第 8 行“git_root 为绝对路径”改为允许占位符；
- 测试与 fixture。

非目标：
- 不支持在根路径字段以外的字段使用占位符。suga 只在 `git_root` 用了占位符，其他路径字段本来就是仓库相对路径；
- 不允许 `path_placeholders` 的值写绝对路径，也不按平台分别配置；
- L 不检查链接是否指向已存在的文件，也不检查 `.md` 以外的文件和目录（deferred）；
- 不批量改写历史文档；
- 不新增 `idevstd lint` 命令或通用规则-检查注册表（Q3）。

## 已确认事实与规范

- `document-workflow-artifacts-v2.schema.json` 的 `$defs/git_root` pattern 为 `^(?:[A-Za-z]:[/\\]|/)[^\r\n]+$`，被 plan_candidate、git_candidate、`GIT_PATH_AT_COMMIT`、workspace_baseline 的 `git_root` 以及 filesystem report declaration / snapshot receipt 的 `source_root`（第 226、244 行）引用。
- `validate_document.py`、`git_candidate_revision.py` 和 `validate_preflight.py` 都直接对 `git_root` 调用 `Path(...).resolve()` 或 `git -C`；`source_root` 在 `validate_document.py` 第 343–346、396–398 行与其他路径做等值比较。
- `validate_preflight.py` 第 467 行用 dict 严格比较 artifact 的 `plan_candidate` 与 preflight 正文解析出的 candidate；`validate_preflight.py` 第 1048–1059 行和 `supmode_reliability.py` 第 382–391 行用 `--expected-plan-git-root` 组成期望 candidate 做比较。
- 没有对 artifact 原文做 hash；现有 sha256 都作用于外部文件或 excerpt。
- `standards.py` 的 pin 命令（约第 2950 行）先用当前 runtime 校验 manifest，再写入新 pin，并保留已有字段。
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
1. 递归遍历 artifact，只处理根路径字段（`git_root`、`source_root`）中以 `<` 开头的字符串；CLI 参数和 preflight 正文字段单独调用同一函数；
2. 从入口对应的起点（见「范围」）向上查找 `standards.json`。找不到时报 `PATH_PLACEHOLDER_NO_MANIFEST`；
3. 在 `path_placeholders` 中查 `NAME`，未声明时报 `PATH_PLACEHOLDER_UNDECLARED: <NAME>`；
4. 结果为 `manifest 目录 / 值 / 子路径`，经 resolve 后必须位于 manifest 目录之内，否则报 `PATH_PLACEHOLDER_INVALID`；
5. 用绝对路径替换原值后继续 schema 校验。错误统一以 `ARTIFACT_*` 同级的错误码输出，不再落到 `oneOf matched 0 branches`。

收缩（`contract`，用于 candidate 输出和 completion markdown 渲染）：从 `git_root` 自身向上查找 manifest；其声明的某个占位符目录是 `git_root` 的祖先时，输出 `<NAME>/相对路径`。多个占位符都匹配时取最长的；没有 manifest 或未声明时保持绝对路径。因此同一 CLI 在 WP 内外输出形式不同，这是预期行为；相关测试的临时仓库须放在没有 manifest 的目录下。

文档引用（L）：
1. 跳过围栏代码块和「修订记录」一节，逐行找出行内代码 span；整个链接文字 `[...]` 范围内的 span 不查；
2. span 内容匹配 `^[A-Za-z0-9_.-][A-Za-z0-9_./-]*\.md$`，且不含 `..` 越出仓库根；
3. 含 `/` 的路径依次相对于文档所在目录和 Git 根解析；裸文件名（不含 `/`）只相对于文档所在目录解析，避免 `README.md`、`AGENTS.md`、`MEMORY.md` 这类用作概念名的写法误报；
4. 只认 `git ls-files` 中已跟踪的文件。计划里待新建的文件建成并提交后，重验旧计划会报错，这种漂移可以接受，按替换文本修即可；
5. 命中时报 `DOC_REF_NOT_LINKED: <行号>: <span> → [<span>](<相对文档的路径>)`；
6. 「文件 / owner」清单中 `.md` 写成链接、源码文件保留行内代码，混列是允许的形式；
7. 模板 bundle 校验（`allow_placeholders`）下同样执行，并加模板回归用例。

## 安全、数据、运维与回滚

- 安全：D2 防止通过占位符把校验指向 manifest 目录以外；值不能写绝对路径，避免 manifest 泄露本机路径。
- 数据：已有 ledger 不变；schema 只放宽根路径字段（`git_root`、`source_root`）。
- 运维：WP 的 `standards.json` 须在同一个提交里升 pin 到 1.5.0 并加 `path_placeholders`，顺序见 D4。其他工作区不加该字段，不受影响。
- L 对已有文档的影响：只在重新运行 `validate_document --kind` 时报错。历史文档不会被自动重验；需要重验的旧文档由作者按替换文本修复。
- 回滚：pin 退回 1.4.1 前须先删掉 `path_placeholders`，并把 ledger 换回绝对路径（或接受这些 ledger 在 1.4.1 下校验失败）。

## 决策

- D1：只有根路径字段（`git_root`、`source_root`）支持占位符，二者共用同一 schema 定义和展开逻辑。`<NAME>` 和 `<NAME>/子路径` 两种形式都可以，原有绝对路径继续有效。
- D2：`path_placeholders` 的值只允许相对 manifest 所在目录的路径（`.` 表示 manifest 目录本身），展开结果不得越出该目录。
- D3：在每个入口读入后、schema 校验和任何比较之前统一展开，schema 的 `$defs/git_root` 同时接受占位符形式。这样直接用 schema 校验的工具也不会误报；不展开就无法通过后续 git 检查。生成给人看的输出（candidate、completion markdown）用收缩形式，避免展开后的绝对路径重新进入公开仓库。
- D4：1.4.1 Loader 会拒收新字段，所以加 `path_placeholders` 与把 pin 升到 1.5.0 必须放在同一个提交里。顺序：先用 1.5.0 runtime 执行 pin `--apply`，再手工加 `path_placeholders`；顺序反了 1.4.1 runtime 会在 pin 前的校验里拒收。
- D5：L 报错误而不是警告，因为用户要求的就是强制执行。只对已跟踪的 `.md` 文件报错，裸文件名只按文档目录解析，以控制误报。
- D6：1.5.0 为 minor 版本：manifest 和 artifact schema 各新增一个可选形式，没有破坏性改动。

## 待确认事项

- Q1：L 的范围是否只限 `.md`？建议先只做 `.md`；源码文件、目录的链接化列为 deferred，用一个版本观察误报后再决定。
- Q2：L 是否也覆盖 review 报告和 runbook？建议覆盖，四类受治理文档统一执行。
- Q3：把“可程序化检验的规则”统一收进命令（`idevstd lint`、规则到检查的注册、hook 自动触发）另立 1.6.0 设计。本版 L 是这一做法的第一个实例，不在本版建框架。

## 结论与人工计划 Gate

本设计需要用户批准 Q1–Q3 后才能进入规划；设计批准不授权实施。
