<!-- template_id: plan; template_version: 1.3.1 -->
# 工作区路径占位符与文档引用链接检查（1.5.0） 实施计划

> 状态：Draft 0.2 / 已批准（2026-12-12 用户：“批准 1.5.0 设计 0.2 与计划 0.2”；只授权 A、B、V 本地实施与本地提交）（0.1 第 1 轮合并轴评审 BLOCKED：P1-01；0.2 闭合确认 PASS，P2-01 为措辞纠正）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.2 | 2026-12-12 | Claude | 第 1 轮评审：V1 改为 tmp 下自建 WP 与 suga clone（P1-01）；验证命令改用 unittest 与工作树脚本（P1-02/P1-03）；I1 改用 `locate_workspace_binding` 并写明异常映射（P1-04）；本仓 manifest 与嵌套遮蔽用例（P1-05）；补 supmode_reliability 用例（P1-06）；F4 提交范围、UP_TO_DATE 确认与中央仓库 pin 提交（P1-07）；记录仓库可见性（P1-08）；L 测试缺口与错误格式（P1-09） |
| 0.1 | 2026-12-12 | Claude | 初稿 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 思考模式、scope freeze 与停止条件

- 严谨型。核心目标：实现设计 D1–D6，即 P（`git_root`/`source_root` 可写 `<WP>/...`）与 L（`DOC_REF_NOT_LINKED`），并发布 1.5.0。
- scope freeze：只做设计「范围」所列文件；不建 `idevstd lint`（转 issue `my-tools-5hlu`，1.6.0）。
- review budget：本机工具档，一轮合并轴评审；有 `CORE_BLOCKING` 时修订后做一轮闭合确认，仍有阻断项交用户决定。
- 停止条件：展开必须改 Go Locator 或 Loader 的 pin 解析；或 L 在本仓 `docs/` 与模板上的误报无法用设计规则消除。

## 目标与完成定义

- S1：suga 的两份 ledger（`docs/review/2026-12-11-suga-web/review-ledger.json`、`docs/review/2026-12-12-session-host-core/review-ledger.json`）保持 `<WP>` 写法，用 1.5.0 的 `validate_document --companion` 校验通过。
- S2：未声明的占位符、找不到 manifest、取值为绝对路径或越出 manifest 目录，分别报 `PATH_PLACEHOLDER_UNDECLARED`、`PATH_PLACEHOLDER_NO_MANIFEST`、`PATH_PLACEHOLDER_INVALID`，不再落到 `oneOf matched 0 branches`。
- S3：绝对路径的旧 ledger 和 artifact 行为不变（现有测试全绿）。
- S4：在 WP 内运行 `git_candidate_revision` 输出 `<WP>/...`；没有 manifest 的目录下仍输出绝对路径。preflight 抄入收缩形式的 candidate 后不报 `PLAN_CANDIDATE_DRIFT`。
- S5：design/plan/review/runbook 中引用已跟踪 `.md` 的行内代码报 `DOC_REF_NOT_LINKED`，并给出替换文本；`--check-bundle` 通过。
- S6：1.5.0 发布为 stable；WP 的 `standards.json` 在同一个提交里 pin 1.5.0 并声明 `"path_placeholders": {"WP": "."}`；其余已登记工作区升到 1.5.0。

## 范围、排除项与授权

- 范围：设计「范围」所列文件及其测试；本计划与进度记录。
- 排除：不改 Go Locator 的 manifest 解析；不批量改写历史文档和其他仓库的 ledger；不建 lint 框架；`.md` 以外的引用不检查。
- 授权：批准本计划只授权 A、B 两个波次的本地实施与本地提交。F 波次（发版、安装、工作区升级、push）须在人工 Gate 第 2 项由用户点名 1.5.0 另行授权。
- `host_or_non_offline_action=REQUIRED`

## 输入与批准证据

- 设计：[2026-12-12-path-placeholders-doc-links-1-5-0-design.md](../design/2026-12-12-path-placeholders-doc-links-1-5-0-design.md) Draft 0.2（`3c96d60`）。第 1 轮合并轴评审 BLOCKED（R1-01、R1-02），0.2 闭合确认 PASS；R2-02 在本计划 A2 落实。
- 用户 2026-12-12：“可以，开始做”；“Q1–Q3 按建议；规则落到命令 - 再补一个可以方便的新增或修改规则，不要每次加个规则都要修改 idevstd”。后半句转入 `my-tools-5hlu`。设计 0.2 的明确批准与本计划一起在人工 Gate 第 1 项请求。
- 来源：suga 会话的需求（issue `my-tools-up96`）。

## Workspace baseline

- Git root：中央仓库（远端 `inhere/idev-standards` 的本地检出），branch `main`，起草时 HEAD `3c96d60`，领先 `origin/main` 3 个提交（本设计的 3 个提交）。
- 工作树：干净；提交前核对 `git status --short`，只纳入本任务文件，禁止 amend/rebase/reset。
- expected symbols：
  - `git_candidate_revision.validate_candidate`、`_validate_candidate_with_authority`、`discover_candidate`、`main`；
  - `validate_document.validate`、`main`（`--companion` 分支）；
  - `validate_preflight.main`，以及解析「Plan and revision」的位置（约 919 行）、第 467 行的比较；
  - `supmode_reliability.main` 与 completion 渲染（约 259 行）；
  - `standards.validate_workspace_manifest`（约 767 行的 `allowed`）、`find_workspace`。
- 版本：idevstd `cmd/idevstd/VERSION` 为 0.7.1，F1 升到 0.7.2。
- 运行目录：以下命令均在 Git root 运行。测试框架为 unittest。focused 测试用 `python3 -m unittest discover -s plugins/inhere-dev-standards/scripts/tests -t plugins/inhere-dev-standards/scripts/tests -p <文件> -k <名>`（下文简写为 `UT <文件> [-k 名]`）；全量用 `python3 scripts/run_tests.py`（要求 HEAD 干净）。`idevstd script` 派发到 pin 的 1.4.1，所以工作树脚本一律用 `python3 <脚本路径>` 直接运行。
- 本仓根有已跟踪的 `standards.json`（pin 1.4.1，没有 `path_placeholders`），现有测试的临时目录在仓库内 `tmp/_cache/...`。因此现有测试的收缩结果保持绝对路径；需要“带占位符的 manifest”的用例在临时目录内自建 manifest。
- 仓库可见性：主机 `gh repo view inhere/idev-standards` 返回 `visibility: PRIVATE`，0 star，0 fork（2026-12-12，gofer job `job-20261212-230718-1edfce9e`），满足设计的本机工具档事实。

## 设计决定

- I1 模块 `plugins/inhere-dev-standards/scripts/path_placeholders.py`，标准库实现：
  - `find_manifest(start: Path) -> Path | None`：复用 `standards.locate_workspace_binding`（导入只往 sys.path 插两项，没有模块级 IO）。UNBOUND 返回 None；`WORKSPACE_BINDING_BROKEN`、`WORKSPACE_MANIFEST_INVALID` 原样抛出。最近的 manifest 优先，不回退到外层；
  - `expand_root(value: str, start: Path) -> str`：非 `<` 开头的值原样返回；
  - `expand_artifact(obj, start: Path) -> obj`：返回深拷贝，只替换根路径字段；
  - `contract_root(abs_root: str) -> str`：从 `abs_root` 向上查找 manifest；
  - 异常 `PlaceholderError(code, message)`，`code` 取设计中的三个错误码之一，文案由本模块负责。
  - 异常映射：展开时 UNBOUND 报 `PATH_PLACEHOLDER_NO_MANIFEST`，BROKEN/INVALID 原样透传其错误码；收缩时任何异常都保留绝对路径。
- I2 调用方先展开、再做 schema 校验和比较（R2-02）：
  - `git_candidate_revision` 的校验函数只接收绝对路径；收到 `<` 开头的值时报 `PATH_PLACEHOLDER_*`，不报 `ROOT_INVALID`；`ROOT_INVALID` 的提示（约 485 行）补一句占位符须先展开；
  - 它的 CLI 读 candidate 参数时，以 cwd 为起点展开；`discover_candidate` 的输出经 `contract_root` 收缩。
- I3 schema：`$defs/git_root` 改为 `anyOf`，一支为原绝对路径 pattern，一支为 `^<[A-Z][A-Z0-9_]*>(?:/[^\r\n]*)?$`。`workspace-manifest.schema.json` 增加 `path_placeholders`：对象，键匹配 `^[A-Z][A-Z0-9_]*$`，值为不含 `:`、不以 `/` 开头的非空字符串。`standards.py` 的 `allowed` 加入同名字段，并做同样的取值检查。
- I4 L：在 `validate_document.validate()` 中新增 `_check_doc_links(path, text)`，按设计「关键流程」第 1–7 步实现，对四类文档和 bundle 都执行。已跟踪文件集合用一次 `git -C <root> ls-files -z '*.md'` 取得；文档不在 Git 仓库内时跳过检查（模板 bundle 走同一路径）。
- I5 错误输出：companion 的展开错误按现有格式进入 `errors`（`PATH_PLACEHOLDER_UNDECLARED: <WP>` 等）。L 的错误为 `DOC_REF_NOT_LINKED: <行号>: \`x.md\` → [x.md](相对路径)`。

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | 查找工作区 manifest | `standards.find_workspace`、Go `internal/route` | 是（若导入无副作用） | 薄包装 | DIRECT_REUSE | 无 | 若改为自写循环，须与 `find_workspace` 同语义 |
| CAP-02 | 展开与收缩占位符 | 三个脚本中现有的 `Path(...).resolve()` 用法 | 否 | 新增共享函数，放在 `scripts/` 与 `git_candidate_revision.py` 并列 | OWNER_EXTENSION | 现有代码没有占位符概念；三处调用方需要同一实现，避免复制 | 共享函数，三处调用方 |
| CAP-03 | 文档引用检查 | `validate_document.validate` 的逐行检查、`_without_code` | 部分 | 原位扩展 | OWNER_EXTENSION | 现有检查不识别行内代码中的路径 | 无新模块 |

### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NONE | none | none | none | none | none | none | none | none |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| `idevstd lint` 命令 | CAP-03 | 本版只有一个检查，放进现有 validator 即可；框架另立 1.6.0（`my-tools-5hlu`） |

## 前置检查与 fail-closed 条件

- 工作树干净；`python3 scripts/run_tests.py` 基线全绿，失败数记入进度。
- 实施前在本仓 `docs/`、模板和 suga 的 `docs/{design,plans}` 上跑一次 L 原型，命中清单写入 `tmp/up96/l-baseline.txt`。如果实际命中超出设计的预期类别，停止并回到设计评审。
- F 前用 `tmp/` 下的克隆演练 prepare，确认没有遗漏 `1.4.1` 字面量。

## 波次与依赖

| 波次 | 任务 | 依赖 |
|---|---|---|
| A | A1 模块与 schema → A2 各入口接线 → A3 收缩与渲染 | — |
| B | B1 L 检查 → B2 规则文字与模板 | A2 |
| V | V1 全量测试与 suga ledger 验证 | A、B |
| F | F1 prepare/tag/构建 → F2 publish/adopt/refresh-cache/promote-stable → F3 安装 idevstd 0.7.2 → F4 WP pin 与占位符同一提交、其余工作区 upgrade、push | V 与人工 Gate 第 2 项 |

## 任务

### A1 占位符模块与 schema

- 文件: `plugins/inhere-dev-standards/scripts/path_placeholders.py`（新）、`scripts/tests/test_path_placeholders.py`（新）、`schemas/document-workflow-artifacts-v2.schema.json`、`schemas/supmode-reliability-artifacts-v2.schema.json`、`schemas/workspace-manifest.schema.json`、`skills/inhere-load-standards/scripts/standards.py`、`scripts/tests/test_schema_contracts.py`（以上路径相对 `plugins/inhere-dev-standards/`，测试文件除外）
- 动作: 按 I1、I3 实现。
- 验证: `UT test_path_placeholders.py`、`UT test_schema_contracts.py`。用例覆盖：`<WP>`、`<WP>/a/b`、`.` 与子目录取值、未声明、无 manifest（临时目录置于仓库外）、绝对取值、`..` 越界、symlink 越界、嵌套 manifest 只用最近一份、最长匹配收缩、无声明时不收缩；manifest 带或不带 `path_placeholders` 都能通过 Loader 校验，非法键和非法值报 `WORKSPACE_MANIFEST_INVALID`。
- 完成标准: 上述用例通过；不含占位符的 schema 实例校验结果不变。
- 依赖: —

### A2 各入口先展开再比较

- 文件: `skills/inhere-doc-workflow/scripts/validate_document.py`、`scripts/git_candidate_revision.py`、`skills/inhere-run-supmode/scripts/validate_preflight.py`、`skills/inhere-run-supmode/scripts/supmode_reliability.py`，以及 `test_workflow_usability.py`、`test_supmode_preflight.py`、`test_supmode_reliability.py`（脚本路径相对 `plugins/inhere-dev-standards/`）
- 动作: 按设计「范围」列出的入口与起点接入 `expand_*`；按 I2 调整 `git_candidate_revision` 的校验函数。
- 验证: 三个测试文件各 `UT <文件> -k placeholder`，新增用例：
  - companion 中 `git_root` 和 `source_root` 用 `<WP>` 时校验通过，与绝对路径版本的结果一致；
  - preflight「Plan and revision」字段用 `<WP>` 而 artifact 用绝对路径时，不报 DRIFT，反过来也一样；
  - `validate_preflight` 与 `supmode_reliability` 的 `--expected-plan-git-root '<WP>/x'` 各与绝对路径版本等价；
  - `supmode_reliability` 的 artifact 与 artifact set 中写 `<WP>` 时与绝对路径版本结果一致；
  - 校验函数直接收到 `<WP>` 时报 `PATH_PLACEHOLDER_*`。
- 完成标准: 上述用例通过，原有用例不改断言。
- 依赖: A1

### A3 收缩输出与渲染

- 文件: `scripts/git_candidate_revision.py`、`skills/inhere-run-supmode/scripts/supmode_reliability.py`、对应测试
- 动作: `discover_candidate` 的输出与 completion markdown 的 `{{plan_git_root}}` 改用 `contract_root`。现有测试最近的 manifest 是本仓那份（无声明），收缩结果不变，无需迁移。
- 验证: `UT test_workflow_usability.py -k candidate`、`UT test_supmode_reliability.py -k completion`。新增用例：临时目录内自建带声明的 manifest 时输出 `<WP>/...`，无声明时输出绝对路径；completion 渲染为收缩形式。
- 完成标准: S4 的两个方向都有用例覆盖。
- 依赖: A2

### B1 DOC_REF_NOT_LINKED

- 文件: `skills/inhere-doc-workflow/scripts/validate_document.py`、`scripts/tests/test_doc_links.py`（新）
- 动作: 按 I4、I5 实现。
- 验证: `UT test_doc_links.py`。用例覆盖：含 `/` 的路径命中；裸文件名只在文档目录命中，不在 Git 根回退；含 `..` 越出仓库根不报；未跟踪文件不报；围栏代码块、修订记录一节、链接文字内的 span 不报；`.md` 与 `.go` 混列清单只报 `.md`；替换文本中的相对路径正确；不在 Git 仓库内时跳过；模板回归（模板里放一个已跟踪 `.md` 的行内代码时 bundle 校验报错）。另跑 `python3 plugins/inhere-dev-standards/skills/inhere-doc-workflow/scripts/validate_document.py --check-bundle`。
- 完成标准: 用例通过；bundle 校验通过；本计划和设计文档自身（用工作树脚本）校验通过。
- 依赖: A2（同改 `validate_document.py`）

### B2 规则文字与模板

- 文件: `skills/inhere-doc-workflow/references/{design,plan,review,runbook}-contract.md`、`skills/inhere-doc-workflow/SKILL.md`、`skills/inhere-run-supmode/assets/templates/plan-checking.md`
- 动作: 四个合同各加一行：“引用仓库内文档写成相对链接（validator：`DOC_REF_NOT_LINKED`）”。SKILL.md 的 candidate 说明补充：在 WP 内输出 `<WP>/...`。`plan-checking.md` 第 8 行改为“git_root 为绝对路径或 manifest 声明的占位符”。
- 验证: 全量测试中 `test_rule_contracts`、`test_semantic_contracts` 通过；每个改动的 Skill 跑 `quick_validate.py`，整个 Plugin 跑 `validate_plugin.py`。
- 完成标准: 规则文字只写一句指向 validator，不复制检查细节。
- 依赖: B1

### V1 全量与真实数据验证

- 文件: 只写 `tmp/up96/`（不提交）
- 动作:
  - 在干净 HEAD 上跑 `python3 scripts/run_tests.py`；
  - 在 `tmp/up96/wp/` 放 `standards.json`（pin 1.4.1 原样，加 `"path_placeholders": {"WP": "."}`），把 suga `git clone` 到 `tmp/up96/wp/inhere-tools/suga`（不用 symlink，resolve 后会越界）；在 clone 内按原相对路径，用工作树脚本就地校验两份 ledger，git 校验找到的是同一批 commit。真实 WP 上的 S1 由 F4 证明；
  - 对本仓 `docs/` 跑 L，结果存档。
- 验证: 全量 0 失败；两份 ledger `ok: true`；L 存档与前置检查中的原型清单一致。
- 完成标准: S1（tmp 复现）至 S5 均有可复查的存档。
- 依赖: A、B

### F1–F4 发布与迁移（须经人工 Gate 第 2 项另行授权）

| 任务 | 动作 | 验证 |
|---|---|---|
| F1 | 克隆演练后执行 `release_flow prepare --version 1.5.0 --apply --commit`、`tag --apply`；`cmd/idevstd/VERSION` 0.7.1 → 0.7.2，构建三平台 idevstd（内嵌 1.5.0） | 私有词扫描无命中；全量测试全绿 |
| F2 | 主机 publish 1.5.0；中央仓库 adopt；refresh-cache；promote-stable | 各阶段 APPLIED，doctor PASS |
| F3 | 在主机 Windows 和容器 Linux 安装 idevstd 0.7.2 | `idevstd version` 显示 embedded=1.5.0 |
| F4 | 先对 WP 单独执行 `upgrade --workspace <WP> --yes`（不加 `--commit`，由 1.5.0 runtime 写 pin），再手工加 `path_placeholders`；按 pathspec 只提交 `standards.json` 与 pin 实际改动的入口文件（WP 根有无关 dirty，不纳入），不使用 amend。提交后跑一次 `upgrade --workspace <WP>`（不加 `--yes`）确认 UP_TO_DATE，再在主机 `upgrade --all --yes --commit` 升级其余工作区（含中央仓库自身的 pin 提交）。然后 push 远端仓库的 main 与 tag `v1.5.0`。用 `idevstd script validate_document --companion` 校验 suga 的两份 ledger，并通知 suga 会话 | `idevstd workspaces` 全部 OK 在 1.5.0；WP `idevstd load` 正常；两份 ledger `ok: true`；`ls-remote` 与本地一致 |

## 回滚与恢复

- publish 之前：可以放弃本地提交。
- publish 之后：已发布的 runtime 保留，不覆盖。
- 工作区回退到 1.4.1：WP 须先删掉 `path_placeholders` 再改 pin，suga 的 ledger 在 1.4.1 下会恢复为校验失败。
- 回滚需要重新取得授权。

## 人工 Gate

1. 批准设计 0.2 与本计划：只授权 A、B、V 波次的本地实施与本地提交，以及 V1 只写 `tmp/` 的验证。
2. 外部动作 Gate（V 完成后、F1 之前）：用户在当前会话点名 1.5.0 并授权以下目标，缺哪一项就不执行哪一项：
   - `prepare --apply --commit`、`tag --apply`；
   - 主机 `publish --apply`、中央仓库 `adopt --apply`、`refresh-cache --apply`、`promote-stable`；
   - F3：在主机 Windows 与容器 Linux 安装 idevstd 0.7.2；
   - F4：WP 单独 upgrade 加占位符的本地提交，以及 `upgrade --all --yes --commit`（届时在 Gate 请求中逐个列出工作区名，含中央仓库自身的 pin 提交，该提交随后进 push）；
   - push 远端仓库 `inhere/idev-standards` 的 `main` 与 tag `v1.5.0`。

## 可追溯性

| 需求 | 任务 | 验证 |
|---|---|---|
| D1–D3、S2、S3 | A1、A2 | `test_path_placeholders`、`-k placeholder` |
| R1-02、R2-02、S4 | A2、A3 | preflight 与 candidate 用例 |
| R1-09 | A3 | completion 渲染用例 |
| D5、S5、Q1、Q2 | B1、B2 | `test_doc_links`、`--check-bundle` |
| S1 | V1、F4 | 两份 suga ledger 校验 |
| D4、D6、S6 | F1–F4 | `idevstd workspaces`、WP load、远端 refs |

## 完成 Gate 与剩余工作

F4 完成后写完成总结（不超过 8 行），通知 suga 会话，并关闭 `my-tools-up96`。

剩余：`my-tools-5hlu`（1.6.0 规则落到命令，含“新增规则不改 idevstd”）；历史文档的链接化由各仓库按需处理。

## 进度

| 任务 | 提交 | 结果 |
|---|---|---|
| A1 | `61ac594` | 模块、三份 schema 与 Loader 字段检查；`test_path_placeholders` 18、`test_schema_contracts` 39 通过 |
| A2 | `3d6fb0e` | 各入口先展开再比较；三个测试文件 `-k placeholder` 4/3/2 通过 |
| A3 | `caa06fc` | candidate 输出与 completion 渲染改用收缩形式；`-k candidate` 6、`-k completion` 4 通过 |
| B1 | `ea60879`、`9a26986` | `DOC_REF_NOT_LINKED`，`test_doc_links` 10 通过；`--check-bundle` 通过 |
| B2 | `6247b0e`、`adbaf26` | 四个合同、SKILL.md、plan-checking.md；规则包 golden digest 刷新 |
| V1 | —（`tmp/up96/`） | 全量 795/0（监督复跑一致）；tmp 自建 WP 中 suga 两份 `<WP>` ledger `ok: true`；L 在本仓 docs 命中 37 处，均属预期类别 |

Discovery：
- Operational：`schema_validator` 不支持 `anyOf`/`propertyNames`，`$defs/git_root` 改用互斥的 `oneOf`；占位符键名由 `standards.py` 校验。
- Operational：容器中没有 `quick_validate.py`/`validate_plugin.py`，以 `validate_project.py` PASS 与全量测试代替，F1 前在主机补跑。
- Corrective：测试中的字面量 `2.0.0` 改为拼接（版本面扫描）；规则包 golden digest 随合同文字刷新。
- 主机 `idevstd workspaces` 列出 6 个工作区（均 1.4.1），中央仓库不在登记列表中，其 pin 由 F2 的 adopt 处理。

| F 波次 | 提交 | 结果 |
|---|---|---|
| F1 | `af049a5`、`582eb29`（tag `v1.5.0`）、`06bde79` | 主机 `quick_validate` 4 个 Skill 全部通过，`validate_plugin.py` 主机与容器均未安装，以 `validate_project.py` PASS 代替；私有词扫描首次命中设计第 26 行的本机路径，改为文字后通过；prepare 16 处 1.4.1→1.5.0；idevstd 0.7.2 三平台构建，`embedded=1.5.0@582eb291` |
| F2 | `c0de87e`；主机 job | publish doctor PASS；adopt BOUND/FULL/VERIFIED/PASS；refresh-cache Codex 与两个 shim VERIFIED（容器 shim 另刷）；promote-stable 1.4.1→1.5.0 |
| F3 | — | idevstd 0.7.2 装入主机 `D:\env\bin` 与容器 Linux PATH |
| F4 | WP `24b761a`；其余工作区各一个 pin 提交 | WP 单独 upgrade 后加 `path_placeholders`，只提交 `standards.json`；复核 UP_TO_DATE 后 `upgrade --all`：5 个 UPGRADED、WP UP_TO_DATE，6 个均 OK 在 1.5.0；真实 WP 上 suga 两份 `<WP>` ledger 经 `idevstd script validate_document` 均 `ok: true` |

完成总结：
- 主旨：ledger 的 `git_root`/`source_root` 支持 `<WP>` 占位符；validator 检查仓库内文档引用须为链接。
- 最终状态：COMPLETE；1.5.0 为 stable，6 个工作区在 1.5.0，idevstd 0.7.2 已安装。
- 自主决策：`oneOf` 代替不支持的 `anyOf`；私有词命中改文字；私有词表路径记入 gofer memory。
- 提交：`1d85aea` 到本总结，含设计 4 个、计划 4 个、实施 7 个、发版 4 个；远端推送见下一行。
- 剩余：`my-tools-5hlu`（1.6.0 规则落到命令）；`validate_plugin.py` 未运行（plugin-creator 未安装）。
