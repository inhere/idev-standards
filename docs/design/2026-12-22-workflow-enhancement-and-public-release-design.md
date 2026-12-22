<!-- template_id: design; template_version: 1.2.0 -->
# IDEV-STD 工作流体验增强与开源公开就绪 设计

> 状态：Draft 0.1 / 待人工计划批准

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-12-22 | AI / 维护者 | 初稿：结合 2.0.0 实战复盘提出工作流减负与增强方案，并补齐开源公开推荐所需 `.github` CI/Releases、`README` 重写与 `CHANGELOG` |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 背景与目标

### 思考模式与范围冻结声明

- `thinking_mode`: `RIGOROUS`
- `core_objective`: 在保持 IDEV-STD「规则单一真源 + 语义加载 + 声明式 Lint + 门禁约束」核心优势的前提下，消除 2.0.0 实战中暴露的残留仪式成本与跨平台缺口，并补齐面向开源公开发布的分发流水线、文档门面与变更记录。
- `allowed_scope`: 仅限 `inhere-dev-standards` 仓库内的规则/Skill/模板与对应 validator 减负、Windows 跨平台测试修复、高信噪比 `idevstd lint` 规则增补、`.github/` CI/Release 流水线与社区模板、构建打包脚本扩展、`README.md` 重写与 `CHANGELOG.md` 补齐。
- `non_goals`: 不改变 2.0.0 单一 runtime 与 4-Skill 直装架构；不新增第 5 个 Skill；不引入外部云服务或非 Go/Python 运行时依赖；不在本设计/实施阶段执行仓库可见性切 Public 或推送发布 tag（均留作独立人工外部动作 Gate）。
- `expansion_policy`: `DEFER_OR_REQUEST`
- `review_budget`: 按 `SR1409` 暴露度判定（见「已确认事实与规范」），本次引入面向公开分发的 `.github/workflows/release.yml` 流水线且触及校验契约与公开文档，按标准 **Full** 暴露度处理（严谨模式评审上限 8 轮，第 1 轮全 PASS 且无 `CORE_BLOCKING` 即停止）。
- 停止条件：设计获人工批准后方可进入规划；设计不授权规划或实施。

### 背景与用户可见目标

IDEV-STD `2.0.0` 已完成单版本 runtime 与 Go 原生 4-Skill 直装落地，但对比社区流行工作流（OpenSpec、Superpowers、GSD、grill-me）并复盘 2.0.0 完整实施过程后，暴露出两类待补齐短板：

1. **体验与仪式层**：部分文档/模板仍残留重治理惯性（`rules-router-gates.md` 残留已退役的 `tracked launcher` 表述、`plan-checking.md` 强制填四行 `NOT_REQUIRED`、`plan.md` 强制三张 `Capability Discovery` 占位表）；设计前缺少轻量交互式需求澄清引导；SUPMODE 未将「干净上下文子 Agent 委派 + 独立核验」设为显式推荐主路径；`idevstd lint` 规则基数偏少；Windows 宿主仍有 6 个既有 Python 测试失败。
2. **开源公开推荐就绪层**：仓库尚无 `.github/`（无 CI 矩阵、无打 tag 自动构建并上传 5 平台内嵌 runtime 二进制的 GitHub Releases 流水线、无 Issue/PR 模板与 Dependabot）、无 `CHANGELOG.md`；当前 [README.md](../../README.md) 偏内部规范手册，缺少外部读者视角的一句话定位、与社区同类工具的差异说明及开箱安装指引。

用户可见目标：

- 外部用户可通过 GitHub Releases 归档或 `eget` 直接下载带内嵌 runtime 的 `idevstd`（覆盖 Linux/macOS/Windows 5 平台）并附 SHA256 校验，3 分钟跑通 `setup → init → load / lint`。
- 日常设计/计划/实施仪式进一步贴合真实交付成本，小中规模工作不再被迫填写占位样板，完成前验证与干净上下文委派成为一等实践。
- CI 在 `ubuntu-latest` 与 `windows-latest` 双平台 100% 绿灯，保障后续演进不回归。

## 名词

- **内嵌 runtime 二进制**：使用 `-tags idevstd_embedded` 构建、携带 `runtime.bundle` 与 `bundle.json` 的 `idevstd` 可执行文件，开箱支持 `idevstd setup` 与离线安装。
- **前置澄清（Pre-design Grill）**：起草正式 design 前针对分叉需求进行的 2–3 轮聚焦追问，用选择题快速收敛边界与取舍，避免首稿方向偏差。
- **完成前黑盒核对（Verification Before Completion）**：宣称任务或阶段完成前，必须基于本轮刚执行过的真实命令输出作为证据，不得凭记忆或推理声明通过。
- **版本面注册表（Version Surface Registry）**：[version-surfaces-v2.json](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/version-surfaces-v2.json) 维护的跨文件版本位置清单，由 `validate_project.py` 与 `release_flow.py` 消费。

## 范围与非目标

### 本次范围

| 板块 | 变更内容 | 受影响面 |
|---|---|---|
| P1 规则残留与工作流引导 | 清理 [rules-router-gates.md](../../plugins/inhere-dev-standards/references/rules-router-gates.md) 过时表述；在 [inhere-doc-workflow/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/SKILL.md) 与 [design-contract.md](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/design-contract.md) 增加可选「前置澄清（Grill）」引导；在 [inhere-run-supmode/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/SKILL.md) 与 [orchestration-contract.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/references/orchestration-contract.md) 扶正干净上下文委派主路径并强化完成前黑盒核对 | 规则与 Skill 参考文档 |
| P2 模板与 Validator 减负 | `plan-checking.md` + `validate_preflight.py` 允许无 Preparation 时省略 4 个 `NOT_REQUIRED` 字段；`plan.md` + `validate_document.py` 允许无 `MINIMAL_NEW_MODULE` 时省略两张 `NONE` 占位表 | 模板、Validator 与单测 |
| P3 Lint 规则增补与边界明确 | 在 [rules-security.md](../../plugins/inhere-dev-standards/references/rules-security.md)（`SR1301`）增补高置信密钥/私钥头 `idevstd-check`（带自测 `examples`），并在文档中明确核心 Lint 与规则包/本地规则的分层边界 | 核心规则与 `rule_lint` 测试 |
| P4 Windows 测试 100% 绿灯 | 修复 `test_codex_continuation_wrapper.py`、`test_workflow_usability.py`、`test_supmode_preflight.py`、`test_supmode_reliability.py` 在 Windows 宿主的 6 个既有失败 | Python 脚本与单测 |
| P5 构建打包与 `.github/` 基础设施 | 扩展 `scripts/build-idevstd.sh` / `.ps1` 支持 5 平台 + Release 归档打包与 `checksums.txt`；新增 `.github/workflows/ci.yml`、`.github/workflows/release.yml`、`.github/dependabot.yml`、`.github/ISSUE_TEMPLATE/`、[.github/pull_request_template.md](../../.github/pull_request_template.md) | 构建脚本与 GitHub 工作流 |
| P6 公开文档门面 | 重写 [README.md](../../README.md)（同步维护 [version-surfaces-v2.json](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/version-surfaces-v2.json)）；新增 `CHANGELOG.md` 覆盖 `v1.0.0`–`v2.0.0`；同步 [docs/runbook/install.md](../../docs/runbook/install.md) 与 [docs/runbook/release.md](../../docs/runbook/release.md) 的 Releases 下载与发版衔接说明 | 顶层文档、版本面与 runbook |

### 明确非目标

- 不重构 `cmd/idevstd` 核心命令模型或 `standards.py` 语义加载协议。
- 不拆出独立 `inhere-grill` 新 Skill（继续维持 4 个场景化 Skill，避免 Agent 路由负担膨胀）。
- 不引入 Homebrew Tap / Scoop Bucket / Winget 等第三方包管理仓库（留作后续 deferred 项）。
- 不在当前实施中自动把 GitHub 仓库从 Private 改为 Public，也不自动打新 tag 或 push（均为独立人工外部动作 Gate）。

## 已确认事实与规范

- 适用中央规范：`SR1101`、`SR1102`、`SR1103`、`SR1106`、`SR1107`、`SR1108`、`SR1204`、`SR1210`、`SR1211`、`SR1301`、`SR1401`、`SR1402`、`SR1403`、`SR1405`、`SR1407`、`SR1408`、`SR1409`、`SR1410`、`SR1411`、`SR1412`。
- 暴露度事实（`SR1409`）：当前远端仓库 `inhere/idev-standards` 为 `isPrivate: true`、`stargazerCount: 0`、`forkCount: 0`，已有 `v1.0.0`–`v2.0.0` 共 12 个 tag。因本次新增面向公开分发的 `.github/workflows/release.yml` 流水线并调整 validator 合同，不适用低暴露度或本机工具档，按标准 **Full** 暴露度执行设计与计划评审。
- 规则残留事实：[rules-router-gates.md](../../plugins/inhere-dev-standards/references/rules-router-gates.md) 第 3 行仍写有 `tracked launcher/clean revision/content-bound bundle/完整 attestation`，而 `trusted_launcher` 已在 `2.0.0` 移除。
- Validator 现状事实：
  - `validate_preflight.py` 第 915/931/934 行当前强制要求 `Preparation manifest`、`Readiness receipt`、`Readiness freshness`、`Execution authority receipt` 四个单值字段存在且合法，导致不含 Preparation 的普通计划也必须在 `plan-checking.md` 中填写 3 行 `NOT_REQUIRED` 与 1 行 `PASS`。
  - `validate_document.py` 第 91–103 行当前在 `Capability Discovery` 下固定要求三张子表（`Capability decisions`、`New module candidates`、`Rejected new tools`），即便没有新模块也必须保留两张全 `NONE` 占位表。
- 当前 Lint 基线事实：全仓已有 5 条 `idevstd-check` 规则（`SR1206`、`SR1103`、`GR104`、`GR107`、`GR109`），[rules-security.md](../../plugins/inhere-dev-standards/references/rules-security.md) 尚无机器检查块。
- Windows 6 个既有测试失败根因已实测定位：
  1. `test_codex_continuation_wrapper.py`（1 处）：断言 `state_file.endswith(".codex/supmode/state.json")`，在 Windows 下反斜杠导致失败。
  2. `test_workflow_usability.py`（1 处）：`test_diagnostic_reports_committed_source_clean_and_dirty` 在 Windows 换行/git autocrlf 条件下刚 commit 后即被判 `worktree_dirty=True`。
  3. `test_supmode_preflight.py`（3 处）与 `test_supmode_reliability.py`（1 处）：`path_placeholders.expand_root` 展开后的 Windows 路径与绝对路径基准在分隔符或盘符规范化上不一致，触发 `PLAN_CANDIDATE_DRIFT`。
- 版本面耦合事实：[version-surfaces-v2.json](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/version-surfaces-v2.json) 中存在 3 条指向 [README.md](../../README.md) 的正则（版本表 `Plugin`、`Standards` 两行，以及历史行 `^Plugin \`2.0.0\` 新增发版脚本 \`release_flow\``），由 `validate_project.py` 强校验；重写 [README.md](../../README.md) 必须同步维护该注册表，否则 `validate_project.py` 失败。
- 英文表面 Lint 约束：`test_english_surfaces.py` 仅校验 `templates/AGENTS.bootstrap.md` 与 `templates/CLAUDE.bootstrap.md`，不限制 `README.md` 语言。
- 现有构建脚本事实：`scripts/build-idevstd.sh` 与 `scripts/build-idevstd.ps1` 已支持 `--bundle-tag <tag>` 生成 `internal/embedded/{runtime.bundle,bundle.json}` 并以 `-tags idevstd_embedded` 编译，但当前仅覆盖 `linux/amd64`、`windows/amd64`、`darwin/arm64` 3 个平台，且未打包 `.tar.gz`/`.zip` 与 `checksums.txt`。

## 总体方案

设计按「工作流内功增强（P1–P4）」与「开源分发与门面补齐（P5–P6）」两条正交主线推进，每条主线保持最小充分改动（`SR1403` / `SR1410`）：

### 1. 工作流体验增强与模板减负（P1–P3）

- **P1 残留清理与核心实践升级**：
  - [rules-router-gates.md](../../plugins/inhere-dev-standards/references/rules-router-gates.md)：将第 3 行退役术语更新为 `clean runtime/已校验 bundle；失败不回退、不触发 SUPMODE。`
  - **前置澄清（Grill）**：在 [inhere-doc-workflow/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/SKILL.md)「起草与拆分」与 [design-contract.md](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/design-contract.md) 增加简短「前置澄清」小节：面对模糊或多分叉需求，起草 design 前先进行 2–3 轮聚焦追问（每次给出推荐项），收敛核心架构/接口/边界取舍后再生成设计稿；目标已清晰时直接跳过。
  - **干净上下文委派主路径 + 完成前黑盒核对**：
    - 在 [inhere-run-supmode/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/SKILL.md) 与 [orchestration-contract.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/references/orchestration-contract.md) 明确推荐多阶段计划优先采用 `SUPERVISED_DELEGATION`（Supervisor 拆派边界清晰的 task 给具备干净上下文的 Worker/子 Agent，完成后由 Supervisor 独立验证与提交），降低对单会话长上下文和 Stop Hook 状态机的依赖；`DIRECT_CONTINUOUS` 与续跑 hook 保留为单会话连续执行的可选路径。
    - 在 [inhere-run-supmode/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/SKILL.md) 与 [validation-evidence.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/references/validation-evidence.md) 增加显式「完成前黑盒核对」条款：任何 task 或阶段标记完成前，必须提供本轮改动之后实际运行的验证命令与实测结果，不得用“逻辑上应该通过”或“修复前跑过”替代。
- **P2 模板与 Validator 减负（向后兼容）**：
  - `validate_preflight.py` + `plan-checking.md`：
    - 当计划未提供 `--reliability-artifact-set` 且 `plan-checking.md` 未填写 `Preparation record`/`Readiness record`/`Execution authority record` 时，validator 视同三者为 `NOT_REQUIRED`、且 `Readiness Freshness` 视同 `PASS`；
    - 一旦任一字段被填写（非 `NOT_REQUIRED`）或传入 `--reliability-artifact-set`，全部 4 字段按原严格合同强制校验，不放松任何安全或权威绑定检查；
    - [plan-checking.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/assets/templates/plan-checking.md) 将该 4 行移至注释说明「仅在计划含 Preparation/Readiness/Execution authority 时填写」，模板默认输出更清爽；旧版带 4 行 `NOT_REQUIRED` 的历史文档继续 100% PASS。
  - `validate_document.py` + `plan.md`：
    - 在 `Capability Discovery` 段，`Capability decisions` 表仍为必选（确保至少回答“为什么复用/不建新轮子”）；
    - 当 `Capability decisions` 中**不包含** `MINIMAL_NEW_MODULE` 决策时，`New module candidates` 与 `Rejected new tools` 两张子表变为可选（省略时不再报错；保留时继续按原列校验）；
    - 当存在任一 `MINIMAL_NEW_MODULE` 决策时，仍强制要求完整三表并校验引用闭环。
    - [plan.md](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/assets/templates/plan.md) 补充一行说明，旧版含完整三表的计划继续 100% PASS。
- **P3 高信噪比 `idevstd lint` 增补**：
  - 在 [rules-security.md](../../plugins/inhere-dev-standards/references/rules-security.md) 的 `SR1301` 补加 `（lint：error）` 与 1 个低误报 `forbid_pattern` 检查块：检测非测试代码与非文档中意外提交的 PEM 私钥头（`-----BEGIN (RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----`）及常见云/平台高置信密钥前缀（如 `AKIA[0-9A-Z]{16}`、`ghp_[A-Za-z0-9]{36}`），排除 `**/*_test.*`、`**/tests/**`、`**/testdata/**`、`docs/**`，并附 `examples.pass`/`examples.fail` 供 `rule_lint.py --selftest` 自测。
  - 明确核心 Lint 原则：核心只收跨语言、零/极低误报的确定性规则；业务/框架/团队偏好放外部规则包或项目 `.idevstd/local-rules.md`。

### 2. Windows 跨平台全绿（P4）

针对实测 6 个失败点做最小根因修复（不动业务语义）：
- `test_codex_continuation_wrapper.py`：路径后缀断言统一转为 POSIX 斜杠或 `Path.parts[-3:]` 比较。
- `git_candidate_revision.py` 与 `test_workflow_usability.py`：排查 Windows 下 `worktree_dirty` 误报根因（`git diff` / `git status` 行尾或临时仓库 `core.autocrlf` 影响），保证刚提交且无实质内容变动的仓库在 Windows 上也准确识别为 clean，而真实改动后准确识别为 dirty。
- `path_placeholders.py` / `validate_preflight.py` / `supmode_reliability.py`：在路径展开与对比（`PLAN_CANDIDATE_DRIFT` 判定）处对 Windows 盘符大小写与路径分隔符做规范化比较（`os.path.normcase(os.path.normpath(...))` 或统一 `Path.resolve()` 语义），消除 `abs` 与 `<CAND>` 混用时的假漂移。

### 3. 开源公开分发与门面补齐（P5–P6）

- **P5 构建脚本扩展 + `.github/` CI & Releases**：
  - 扩展 `scripts/build-idevstd.sh`（以及同步扩展 `scripts/build-idevstd.ps1` 的 5 目标列表）：
    - 构建矩阵从 3 平台扩展至 5 平台：`linux/amd64`、`linux/arm64`、`darwin/amd64`、`darwin/arm64`、`windows/amd64`。
    - 为 `scripts/build-idevstd.sh` 新增 `--archive` 参数：在 `tmp/idev-std/release/` 生成标准化发布归档与校验文件：
      - `idevstd-<version>-linux-amd64.tar.gz`（归档内顶层文件为 `idevstd`）
      - `idevstd-<version>-linux-arm64.tar.gz`
      - `idevstd-<version>-darwin-amd64.tar.gz`
      - `idevstd-<version>-darwin-arm64.tar.gz`
      - `idevstd-<version>-windows-amd64.zip`（归档内顶层文件为 `idevstd.exe`）
      - `checksums.txt`（标准 `sha256sum` 格式，列出全部 5 个归档的 SHA256）
    - 命名兼容 `eget` 自动探测规则（`<app>-<ver>-<os>-<arch>.(tar.gz|zip)`，解压内直接是单二进制 `idevstd`/`idevstd.exe`）。
  - `.github/workflows/ci.yml`：
    - 触发：`pull_request`、`push`（分支推送，忽略 tag）。
    - 权限：`permissions: { contents: read }`。
    - 矩阵：`ubuntu-latest` + `windows-latest`（Go `1.22` 或 `go.mod` 版本 + Python `3.12`）。
    - 步骤：
      1. `go vet ./cmd/... ./internal/...` 与 `go test ./cmd/... ./internal/...`；
      2. `python plugins/inhere-dev-standards/scripts/validate_project.py --format json`；
      3. `python scripts/run_tests.py --in-place`；
      4. `python plugins/inhere-dev-standards/scripts/rule_lint.py --selftest`（验证全部内置 `idevstd-check` 规则自测通过）；
      5. Linux 任务额外执行 `bash scripts/build-idevstd.sh --host-only --skip-tests` 验证 CLI 编译可跑通。
  - `.github/workflows/release.yml`：
    - 触发：`push.tags: ['v*.*.*']` 与 `workflow_dispatch`（传入 `tag` 便于补发）。
    - 权限：`permissions: { contents: write }`（仅 release job）。
    - 步骤：
      1. `actions/checkout`（`fetch-depth: 0`，以便 `git bundle create` 包含完整 tag 历史）；
      2. 校验 tag 格式、确认 `validate_project.py` PASS、确认 `v<cmd/idevstd/VERSION>` 与 tag 一致；
      3. 运行 `bash scripts/build-idevstd.sh --bundle-tag "${RELEASE_TAG}" --archive`（自动执行 Go vet/test + 打包内嵌 `runtime.bundle` + 交叉编译 5 平台 + 生成归档与 `checksums.txt`）；
      4. 运行冒烟检查：`./tmp/idev-std/dist/linux-amd64/idevstd version` 断言含 `embedded=<version>@`，并验证 `sha256sum -c checksums.txt`；
      5. 使用仓内少量 Python/awk 片段从 `CHANGELOG.md` 提取对应 `## [x.y.z]` 段落作为 Release Notes（缺失时回退 `generate_release_notes: true`，**不**在 CI 中 `curl` 未校验第三方二进制）；
      6. `softprops/action-gh-release` 创建 GitHub Release 并上传 `tmp/idev-std/release/*`。
  - `.github/` 社区模板：
    - `.github/dependabot.yml`（监控 `gomod` 与 `github-actions`，每周一次）
    - `.github/ISSUE_TEMPLATE/{bug_report.yml,feature_request.yml,config.yml}`
    - [.github/pull_request_template.md](../../.github/pull_request_template.md)
- **P6 `README.md` 重写 + `CHANGELOG.md` 补齐 + 版本面收口**：
  - `README.md` 重构为面向公开读者的清晰分层：
    1. **标题、徽章与一句话价值主张**：CI 状态、最新 Release、Go/Python 版本要求、MIT License；3 句话讲清 IDEV-STD 解决什么问题。
    2. **为什么选择 IDEV-STD & 与同类工具的定位区别**：简洁对比表（IDEV-STD vs OpenSpec / Superpowers / GSD / grill-me），强调「规则单一真源 + 语义 DELTA 加载 + 规则即 Lint + 外部规则包 + 多 Agent 统一分发」的差异化与可互补关系。
    3. **安装与 3 分钟快速开始**：
       - 推荐 1：`eget inhere/idev-standards`（获取带内嵌 runtime 的预编译包）；
       - 推荐 2：从 GitHub Releases 下载对应平台归档并核对 `checksums.txt`；
       - 备选：源码构建（`bash scripts/build-idevstd.sh --bundle-tag v<ver> --host-only`）与 `go install`（明确注明不含内嵌 bundle）。
       - 4 条命令走通：`idevstd setup` → `idevstd init --profile ...` → `idevstd load` → `idevstd lint --all`。
    4. **核心能力与架构一览**：单版本 runtime + 8 个 Agent 目录直装 Skills 示意图、4 个场景化 Skills 职责表、外部规则包与声明式 `idevstd-check` 示例。
    5. **当前版本表、命令速查与文档导航**：保留版本表（与 `version-surfaces-v2.json` 保持同步），将长篇底层协议/升级迁移/Docker 细则精简后链向 [docs/architecture.md](../../docs/architecture.md)、[docs/runbook/install.md](../../docs/runbook/install.md)、[docs/runbook/release.md](../../docs/runbook/release.md) 与 `CHANGELOG.md`。
  - [version-surfaces-v2.json](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/version-surfaces-v2.json) 同步：移除耦合在历史段落上的 `version-surface-readme-plugin-behavior`（或替换为稳定的版本声明锚点），保留 `Plugin` 与 `Standards` 两行版本表 surface，避免今后润色 README 反复打断发版校验。
  - `CHANGELOG.md`：按 Keep a Changelog 格式补齐 `[Unreleased]` 与 `v2.0.0` 到 `v1.0.0` 全部 12 个已发布 tag 的真实变更摘要（基于 git log 整理），重点标注 `v2.0.0` 破坏性变更与迁移说明。
  - 同步更新 [docs/runbook/install.md](../../docs/runbook/install.md)（补充 GitHub Releases / `eget` 安装入口）与 [docs/runbook/release.md](../../docs/runbook/release.md)（补充推送 `v<version>` tag 后 GitHub Actions 自动构建发布 Release 的衔接步骤，并注明 `git push --tags` 仍需用户单独授权）。

## 架构

### 组件协作视图

```mermaid
flowchart LR
    Tag["git push tag vX.Y.Z"] --> GHRel[".github/workflows/release.yml"]
    GHRel --> Build["scripts/build-idevstd.sh --bundle-tag vX.Y.Z --archive"]
    Build --> Dist["5 平台归档 (.tar.gz / .zip) + checksums.txt"]
    Changelog["CHANGELOG.md"] --> GHRel
    Dist --> Release["GitHub Releases"]
    Release --> User["用户: eget / 手动下载 -> idevstd setup"]
    PR["PR / Push"] --> GHCI[".github/workflows/ci.yml (Ubuntu + Windows)"]
    GHCI --> Checks["go vet/test + validate_project + run_tests + rule_lint --selftest"]
```

### 代码组织

本次改动严格复用仓库现有目录布局，不引入新顶级目录或新子项目；`.github/` 结构参照同作者开源 Go CLI 项目 `inhere/gofer` 与 `inhere/skillc` 的既有约定，偏离点为移除对未校验第三方远程 `chlog` 二进制的 `curl` 下载，改为直接读取仓库内 `CHANGELOG.md`（降低供应链风险）：

- `.github/workflows/ci.yml`、`.github/workflows/release.yml`：CI 与 Tag Release 流水线。
- `.github/dependabot.yml`、[.github/pull_request_template.md](../../.github/pull_request_template.md)、`.github/ISSUE_TEMPLATE/`：开源协作模板。
- `scripts/build-idevstd.sh`、`scripts/build-idevstd.ps1`：扩展 5 平台编译与 `--archive` 归档打包 + `checksums.txt`。
- `plugins/inhere-dev-standards/references/`：更新 [rules-router-gates.md](../../plugins/inhere-dev-standards/references/rules-router-gates.md) 与 [rules-security.md](../../plugins/inhere-dev-standards/references/rules-security.md)。
- `plugins/inhere-dev-standards/skills/inhere-doc-workflow/`：更新 `SKILL.md`、`references/design-contract.md`、`assets/templates/plan.md`、`scripts/validate_document.py`、`references/version-surfaces-v2.json`。
- `plugins/inhere-dev-standards/skills/inhere-run-supmode/`：更新 `SKILL.md`、`references/orchestration-contract.md`、`references/validation-evidence.md`、`assets/templates/plan-checking.md`、`scripts/validate_preflight.py`。
- `plugins/inhere-dev-standards/scripts/` 与 `scripts/tests/`：修复 Windows 跨平台 6 个测试失败并补充减负契约与安全 Lint 回归测试。
- 顶层文档：重写 [README.md](../../README.md)，新增 `CHANGELOG.md`，更新 [docs/runbook/install.md](../../docs/runbook/install.md) 与 [docs/runbook/release.md](../../docs/runbook/release.md)。

## 关键流程

### 1. 日常研发流程（增强后）

```text
需求进入
  └─ 需求模糊/多分叉? ──是──► 前置澄清（2–3 轮选择题收敛决策）
  │                              │
  ▼                              ▼
起草 design (validate_document + 人工 Gate)
  ▼
起草 plan（无新模块时 Capability Discovery 仅需 1 张精简表）+ 人工计划 Gate
  ▼
实施（推荐 SUPERVISED_DELEGATION：Supervisor 派发干净上下文 Worker -> 独立黑盒核对 -> 原子提交）
  │  └─ preflight：无 Preparation 时省略 4 行 NOT_REQUIRED
  ▼
idevstd lint --staged / --all + 真实测试输出 -> 完成报告
```

### 2. 发版与公开二进制分发流程

```text
1. 更新 CHANGELOG.md 对应版本段落
2. release_flow prepare --version X.Y.Z --apply --commit（同步版本面 + cmd/idevstd/VERSION）
3. release_flow tag --version X.Y.Z --apply（本地创建 annotated tag vX.Y.Z）
4. 用户单独授权后 git push && git push origin vX.Y.Z
5. GitHub Actions release.yml 自动触发：
   validate_project -> build-idevstd.sh --bundle-tag vX.Y.Z --archive
   -> 冒烟验证 embedded 版本 + checksums -> 提取 CHANGELOG -> 发布 GitHub Release
```

## 安全、数据、运维与回滚

- **GitHub Actions 供应链与最小权限（`SR1301`）**：
  - `ci.yml` 仅声明 `permissions: { contents: read }`；
  - `release.yml` 仅在发布 job 声明 `permissions: { contents: write }`，不读写自定义 secrets，不下载第三方未经校验的可执行脚本；
  - 所有 Release 归档附带 `checksums.txt`，CI 内先跑 `sha256sum -c` 再上传。
- **公开仓库切换前的隐私防线**：
  - 本设计仅落盘代码与文档，**不执行**仓库 Private → Public 切换；
  - 在将仓库转为公开前，必须单独运行 `scan_private_terms.py` 检查全仓及 git 历史提交记录，确认 0 命中且经用户显式授权后再切换可见性。
- **数据与向后兼容**：
  - `validate_preflight.py` 与 `validate_document.py` 的减负改动全部为**放宽冗余占位要求、保留显式声明时的原有严格校验**，存量 `plan.md` 与 `plan-checking.md` 100% 向后兼容；
  - `SR1301` 新增的密钥扫描规则对 `**/*_test.*`、`**/tests/**`、`**/testdata/**`、`docs/**` 默认排除，并经 `rule_lint.py --all` 全仓验证零误报。
- **回滚策略**：
  - 所有变更均在仓库内按功能点原子提交；任一板块出现回归可直接 `git revert` 对应提交；
  - 已推送的 Release 若出现构建异常，可在 GitHub 标记为 prerelease/删除资产并发布补丁版本（禁止移动或重写已发布 tag）。

## 决策

1. **前置澄清内嵌进 `inhere-doc-workflow`，不新增第 5 个 Skill**：避免增加 Agent 路由和安装面复杂度，遵循 `SR1403` 与 `SR1405`。
2. **Release Notes 直接从仓库 `CHANGELOG.md` 提取（缺失时回退 GitHub 自动生成）**：避免在 Release Workflow 中实时 `curl` 外部二进制工具，降低供应链风险并保证 `CHANGELOG.md` 成为唯一发版说明真源。
3. **Validator 减负采用“缺省即 `NOT_REQUIRED` / 仅无新模块时可省占位表”的向后兼容策略**：不推翻现有 schema 主版本，存量文档无需迁移即可继续通过验证。
4. **首推 GitHub Releases 归档 + `eget`，暂不维护 Homebrew/Scoop 第三方 Tap**：与同生态 `inhere/gofer` 保持一致，待公开用户增长后再按需扩展（`SR1405.1`）。
5. **`rules-security.md` 新增 `SR1301` 密钥头检查，核心 Lint 坚持低误报原则**：不把风格类或框架特定检查塞进核心规则。

## 待确认事项

以下非核心选项已有明确推荐，进入规划前请确认是否按推荐执行（或指定调整）：

1. **Q1（README 语言形态）**：`README.md` 以中文为主（与当前仓库规则和文档一致），还是拆分为英文 `README.md` + 中文 `README.zh-CN.md`（参照 `inhere/gofer`）？
   - **推荐**：本次先将 `README.md` 重写为结构清晰的**中文主 README**（头部附简短英文定位简介），避免双份 README 同步维护成本；如准备面向国际社区推广再补 `README.en.md`。
2. **Q2（一键安装脚本）**：在 GitHub Releases 归档 + `eget inhere/idev-standards` 之外，是否需要额外提供 `scripts/install.sh` 与 `scripts/install.ps1`（`curl | sh` / `irm | iex` 一键从 GitHub Releases 下载并核验 SHA256）？
   - **推荐**：**先不加**（或标为可选），GitHub Releases 手动下载 + `eget` 已覆盖绝大多数开发者且无 `curl | sh` 维护/安全顾虑；若希望降低首次尝鲜门槛，也可在计划中加 1 个独立任务提供轻量 `install.sh` / `install.ps1`。
3. **Q3（`version-surfaces-v2.json` 收口）**：是否同意移除 `version-surfaces-v2.json` 中对旧段落 `Plugin 2.0.0 新增发版脚本 release_flow` 的强绑定，仅保留 `README.md` 版本表中的 `Plugin` 与 `Standards` 两行 surface？
   - **推荐**：**同意**，既保持版本面单一真源校验，又解除 README 措辞与历史旧句子的脆弱耦合。
4. **Q4（`v2.1.0` 发版时机）**：本设计实施完成后，是否准备随后发一个 `v2.1.0` tag 来首次验证 `.github/workflows/release.yml` 产出公开可下载的 5 平台归档？（注：实际打 tag、push 与仓库转 Public 均留待实施验收后单独授权，不在本次设计授权范围内。）

## 结论与人工计划 Gate

本设计在不破坏 IDEV-STD 2.0.0 单版本直装架构与门禁严谨性的前提下，完成两项高价值收口：一是吸收实战复盘与社区优秀实践，清理残留治理成本、强化前置澄清/干净上下文委派/完成前核对、补齐安全 Lint 与 Windows 双端全绿测试；二是补齐 `.github/` CI & 5 平台内嵌二进制 Releases 流水线、面向外部读者的 `README.md` 与完整 `CHANGELOG.md`，使项目达到可公开推荐的工程水准。

- **当前状态**：`Draft 0.1`（等待人工设计评审与批准）。
- **人工 Gate**：本设计批准后仅授权进入**实施计划（Planning）**阶段，**不授权**直接实施、发版、推送或修改仓库可见性。
- **推荐批准语句**：`批准本设计 0.1，进入规划（Q1–Q3 按推荐）`（如需调整 Q1/Q2/Q3，请一并注明）。
