<!-- template_id: plan; template_version: 1.3.1 -->
# IDEV-STD 工作流体验增强、遗留兼容清理与开源公开就绪 实施计划

> 状态：Draft 0.1 / 待人工计划批准

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-12-22 | AI / 维护者 | 初稿：依据已批准设计 0.1（Q1–Q3 按推荐）与用户“清理遗留兼容减负”指令，拆分 A–D 四波次 10 个可执行任务 |

> 仅任务合同、范围、风险、验证、生命周期或其他执行语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 目标与完成定义

### 思考模式与范围冻结声明

- `thinking_mode`: `RIGOROUS`
- `core_objective`: 按已批准设计 0.1 与用户关于清理遗留兼容的指示，在仓库内落地四个交付成果：（1）彻底清理 0.x/1.x 历史兼容包袱并实现 Windows 测试 100% 绿灯；（2）完成工作流体验增强、模板与 Validator 减负及 `SR1301` 安全 Lint 规则；（3）建成 5 平台内嵌 runtime 归档构建脚本与 `.github/` 双平台 CI + Tag Releases 流水线；（4）补齐公开级 `README.md`、`CHANGELOG.md` 与同步 runbook。
- `allowed_scope`: 仅限本仓库（`inhere-dev-standards`）内列明的文件增删改、本地单元测试、契约校验、Lint 自测与本地构建打包冒烟。
- `non_goals`: 不改动核心 2.0.0 单一 runtime 与 4-Skill 直装模型；不新增第 5 个 Skill；不修改宿主机 `~/.idevstd`、PATH 二进制或父工作区文件；不执行 `git push`、打 `v2.1.0` tag、发布 GitHub Release 或切换仓库 Public 可见性。
- `expansion_policy`: `DEFER_OR_REQUEST`
- `review_budget`: 按设计 0.1 的 `Full` 暴露度执行严谨计划评审（上限 8 轮，第 1 轮全 PASS 且无 `CORE_BLOCKING` 即停止）。
- 停止条件：本计划仅在获得人工计划批准后才锁定；实施需单独的当前明确执行请求。

### 完成定义（DoD）

1. Wave A–D 全部任务均已按任务粒度的原子提交落地，且工作树干净（无遗留未提交改动或临时构建残留）。
2. `go vet ./cmd/... ./internal/...` 与 `go test ./cmd/... ./internal/...` 全通过（Go 缓存固定在 `tmp/_cache/main/`）。
3. `python plugins/inhere-dev-standards/scripts/validate_project.py --format json` 返回 `PASS`；`python scripts/run_tests.py --in-place` 在 Windows 宿主 0 failures（100% 绿灯）。
4. `python plugins/inhere-dev-standards/scripts/rule_lint.py --selftest` 与 `rule_lint.py --all --workspace .` 返回 0 errors；`scan_private_terms.py` 返回 0 hits。
5. 构建脚本本地冒烟生成归档与 `checksums.txt` 且校验通过；`CHANGELOG.md` 版本提取脚本对 `2.0.0` 提取成功。

## 范围、排除项与授权

- **实施范围**：
  - Wave A（遗留兼容清理 + Windows 全绿）：删除 v1 历史 schema（`document-workflow-artifacts.schema.json`、`supmode-reliability-artifacts.schema.json`）、v1 `version-surfaces.json`、0.11.1 `LEGACY_RELEASE_REGISTRY`、SUPMODE 旧 `.claude`/`.codex` 状态路径与 camelCase 别名、Go CLI 旧 `~/.config/idev-std/config.json` 回退、`releases_root`/`default_release`/`IDEV_STD_RELEASES_ROOT` 兼容告警及旧 `.inhere-dev-standards-loader.json` shim 自动迁移；清理本仓库 `standards.json` 旧 pin 字段；修复 Windows 宿主 6 个既有测试失败。
  - Wave B（工作流增强 + 模板/Validator 减负 + 安全 Lint）：清理 `rules-router-gates.md` 残留；`inhere-doc-workflow` 增补可选前置澄清（Grill）；`inhere-run-supmode` 扶正 `SUPERVISED_DELEGATION` 干净上下文委派主路径并强化完成前黑盒核对；`plan-checking.md`/`validate_preflight.py` 允许无 Preparation 时省略 4 行 `NOT_REQUIRED`；`plan.md`/`validate_document.py` 允许无 `MINIMAL_NEW_MODULE` 时省略两张 `NONE` 占位表；`SR1301` 新增密钥/私钥头 `idevstd-check`（`error`）。
  - Wave C（`.github/` CI & Releases）：扩展 `scripts/build-idevstd.sh`/`.ps1` 支持 5 平台与 `--archive`/`-Archive` + `checksums.txt`；新增 `.github/workflows/ci.yml`、`.github/workflows/release.yml`、`.github/dependabot.yml`、`.github/ISSUE_TEMPLATE/`、[.github/pull_request_template.md](../../.github/pull_request_template.md)。
  - Wave D（门面文档与总验收）：补齐覆盖 `v1.0.0`–`v2.0.0` 的 `CHANGELOG.md`；重写中文主 `README.md` 并同步编写完整英文版 `README.en.md`，按 Q3 收口 `version-surfaces-v2.json`；同步 [docs/runbook/install.md](../runbook/install.md)、[docs/runbook/release.md](../runbook/release.md) 与 `runtime-consumer.md`；全量回归与冒烟验收。
- **兼容性边界说明**：`standards.py` 保留约 10 行对外部工作区 `standards.json` 中历史字段的静默忽略，确保同机其他尚未手工清理 `standards.json` 的工作区仍可正常加载，不引入破坏性回归。
- **明确排除项**：不提供 `scripts/install.sh`/`install.ps1`（Q2 按推荐）；不新增第 5 个 Skill；不执行宿主机安装/更新、打 `v2.1.0` tag、push、触发远端 Release 或切换仓库 Public 可见性。
- **授权边界**：
  - 当前阶段：规划阶段（仅起草计划，不修改业务代码、不提交）。
  - 获批进入实施后：仅授权仓内编辑与按功能点本地原子提交（`SR1211`）；所有外部/生命周期动作（`git push`、打 tag、宿主 `idevstd` 覆盖与 `idevstd update`、GitHub 仓库切 Public）均保持 `denied`，须在实施完成后另行单独授权。
- `host_or_non_offline_action=NOT_APPLICABLE`

## 输入与批准证据

- **上游设计**：[2026-12-22-workflow-enhancement-and-public-release-design.md](../design/2026-12-22-workflow-enhancement-and-public-release-design.md)（`Draft 0.1`）
- **人工批准原话**（2026-12-22 13:15）：
  > `批准本设计 0.1，进入规划（Q1–Q3 按推荐）；遗留的兼容等都可以清理减负，现在只有我自己在使用。`
- **已确认设计选项**：
  - Q1：中文主 `README.md`（头部附简短英文定位简介）。
  - Q2：不额外新增 `install.sh`/`install.ps1`，主推 GitHub Releases 归档 + `eget`。
  - Q3：移除 `version-surfaces-v2.json` 对历史句子的强绑定，仅保留 `README.md` 版本表 2 行。
  - 补充指令：清理 0.x/1.x 历史兼容包袱减负（本计划 Wave A 承载）。
- **Workspace Baseline（2026-12-22）**：
  - Git root：`<repo>`（`inhere-dev-standards` 仓库根目录）
  - Branch：`main`
  - HEAD：`d524312`（`chore: ignore .idevstd, fix Windows rmtree in run_tests, add tag regression test and plan log`）
  - Working tree status：`?? docs/design/2026-12-22-workflow-enhancement-and-public-release-design.md`（本轮待一并纳入首个规划/实施提交，无他人 dirty work）
  - 依赖能力：Go 1.22+、Python 3.11+、git、`idevstd 2.0.0`（消费者 runtime 已就绪）

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | 5 平台内嵌 runtime 归档构建、双平台 CI 与 Tag Releases | `scripts/build-idevstd.sh`、`scripts/build-idevstd.ps1`、`validate_project.py`、`rule_lint.py`、同作者项目 `inhere/gofer` 与 `inhere/skillc` 的 `.github/workflows/` | 复用既有构建与校验脚本，原位扩展 5 目标与 `--archive` 归档输出；新增仓库缺失的 `.github/` 配置 | 原位扩展构建脚本 + 标准 GitHub Actions 配置 | OWNER_EXTENSION | 仓库当前缺少 `.github/` 工作流与归档打包参数 | 无重复模块；归档逻辑集中在既有构建脚本内维护 |
| CAP-02 | 工作流引导增强、模板/Validator 减负与遗留兼容清理 | `inhere-doc-workflow`、`inhere-run-supmode`、`validate_document.py`、`validate_preflight.py`、`continuation_check.py`、`git_candidate_revision.py`、`internal/route`、`internal/cli` | 原位精简既有脚本、模板与规则文档 | 直接在既有 owner 文件内删除死代码并放宽可选占位检查 | DIRECT_REUSE | none | 无新模块；直接净减少旧 schema 与兼容代码行数 |
| CAP-03 | 安全密钥扫描 Lint 规则与 Windows 测试修复 | `plugins/inhere-dev-standards/scripts/rule_lint.py`、`rules-security.md`、`path_placeholders.py` | 直接复用 `rule_lint.py` 已有 `forbid_pattern` 引擎 | 在 `rules-security.md` 声明 `idevstd-check` 块并在既有脚本/测试修复路径规范化 | DIRECT_REUSE | none | 零新引擎代码；规则由 `rule_lint.py --selftest` 自动兜底 |

### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NONE | none | none | none | none | none | none | none | none |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| NONE | none | none |

## 前置检查与 fail-closed 条件

1. 实施启动前必须收到用户明确的当前执行请求（批准计划不等于授权实施）。
2. 开始 Wave A 前须执行 `idevstd resolve --response verify` 核对规范指纹未漂移，并检查 `git status --short` 仅含本轮文档与预期文件；若发现未预期他人 dirty work 立即停止（`Ownership Conflict`）。
3. 所有 `go vet`/`go test`/`go build` 命令必须按 `SR1210` 固定仓内 Go 缓存环境变量：`GOCACHE=<repo>/tmp/_cache/main/go-build`、`GOMODCACHE=<repo>/tmp/_cache/main/go-mod`、`GOTMPDIR=<repo>/tmp/_cache/main/go-tmp`。
4. 任一任务验证失败、私有词扫描命中（`hits` 非空）或 `validate_project.py` 失败时立即停止，不得跳过校验或使用 `--no-verify` 提交。
5. 若实际改动触及 `standards.py` 对外部工作区 `standards.json` 的兼容语义或新增外部动作，归类为 `Semantic Amendment` 并停止返回人工 Gate。

## 波次与依赖

```text
Wave A（遗留兼容清理 + Windows 全绿）
  ├── A1: 清理 v1 schema / v1 version-surfaces / 0.11.1 LEGACY_RELEASE_REGISTRY ──┐
  │                                                                                ├──► A2: 清理 SUPMODE 遗留状态与 camelCase + 修 Windows 6 测
  └── A3: 清理 Go CLI 历史 1.x 兼容层与本仓库 standards.json（可与 A1 并行）         │
                                                                                   ▼
Wave B（工作流增强 + 模板/Validator 减负 + 安全 Lint）
  ├── B1: 规则残留清理 + 前置澄清 Grill + 委派主路径与完成前黑盒核对（依赖 A1, A2）
  ├── B2: plan-checking / plan 模板与 Validator 减负（依赖 A1, A2）
  └── B3: SR1301 高信噪比安全密钥 Lint 规则增补（独立，可与 A/B 并行）

Wave C（构建打包与 .github/ 基础设施）
  ├── C1: 扩展 build-idevstd.sh/.ps1 支持 5 平台与 --archive + checksums.txt（独立，可并行）
  └── C2: 新增 .github/workflows/{ci,release}.yml 与社区模板（依赖 A2, A3, C1）

Wave D（公开文档门面与全量验收）
  ├── D1: 补齐覆盖 v1.0.0–v2.0.0 的 CHANGELOG.md（独立，可与 Wave C 并行）
  ├── D2: 重写中文主 README.md 与同步 Runbooks / runtime-consumer.md（依赖 A1, A3, B1, B3, C1, D1）
  └── D3: 全量 Go/Python/Lint/私有词/打包冒烟验收与收尾（依赖 A1–D2）
```

## 任务

### A1 清理 v1 历史 Schema、v1 版本面与 0.11.1 历史兼容注册表

- 文件:
  - 删除：`plugins/inhere-dev-standards/schemas/document-workflow-artifacts.schema.json`、`plugins/inhere-dev-standards/schemas/supmode-reliability-artifacts.schema.json`、`plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/version-surfaces.json`
  - 修改：`plugins/inhere-dev-standards/scripts/git_candidate_revision.py`、`plugins/inhere-dev-standards/scripts/validate_project.py`、[plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/planning-core-rigorous.md](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/planning-core-rigorous.md)、`plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/version-surfaces-v2.json`、`plugins/inhere-dev-standards/scripts/tests/test_planning_reliability.py`、`plugins/inhere-dev-standards/scripts/tests/test_supmode_reliability.py`、`plugins/inhere-dev-standards/scripts/tests/integration/test_project_contracts.py`、`plugins/inhere-dev-standards/scripts/tests/fixtures/planning-reliability/review-loop-cases.json`
- 动作:
  1. 删除 2 个 v1 schema 文件与 v1 `version-surfaces.json`。
  2. 在 `git_candidate_revision.py` 中移除 `LEGACY_RELEASE_REGISTRY`、`REGISTRY_CONTRACT`、`HISTORICAL_REGISTRY_RELEASE`、`_LEGACY_STATUS` 等 0.11.1 历史兼容分支，仅保留 `VERSIONED_STATUS` 校验路径。
  3. 在 `validate_project.py` 中移除对已删 v1 schema 与 v1 `version-surfaces.json` 的读取/断言；保留 `version-surfaces-v2.json` 唯一版本面校验。
  4. 在 `version-surfaces-v2.json` 中移除已删 `supmode-reliability-artifacts.schema.json` 的 `unrelated_literals` 条目，并按已批准 Q3 移除耦合在历史段落的 `version-surface-readme-plugin-behavior`（保留 `README.md` 版本表 `Plugin` 与 `Standards` 两行 surface）。
  5. 更新 `planning-core-rigorous.md` 删除 `LEGACY_RUNTIME_REQUIRED` 过时说明；清理 `test_planning_reliability.py`、`test_supmode_reliability.py`、`test_project_contracts.py` 与 fixture 中依赖 v1 schema / v1 version-surfaces / `LEGACY_RELEASE_REGISTRY` 的旧用例。
- 验证: 运行目录 `.`：`python plugins/inhere-dev-standards/scripts/validate_project.py --format json`；`python scripts/run_tests.py --in-place -p "test_planning_reliability|test_project_contracts"`
- 完成标准: 上述 3 个历史文件已删除，仓库代码与文档中不再存在 `version-surfaces.json` 或 `LEGACY_RELEASE_REGISTRY` 引用，`validate_project.py` 与聚焦测试全 PASS。
- 依赖: 无
- 推荐执行者: 深度推理执行者（触及契约与多测试联动）

### A2 清理 SUPMODE 遗留状态路径与 camelCase 别名，并修复 Windows 6 个既有测试失败

- 文件:
  - `plugins/inhere-dev-standards/scripts/continuation_check.py`
  - [plugins/inhere-dev-standards/skills/inhere-run-supmode/references/continuation-hooks-contract.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/references/continuation-hooks-contract.md)
  - `plugins/inhere-dev-standards/scripts/path_placeholders.py`
  - `plugins/inhere-dev-standards/scripts/git_candidate_revision.py`
  - `plugins/inhere-dev-standards/scripts/tests/test_continuation_check.py`
  - `plugins/inhere-dev-standards/scripts/tests/test_codex_continuation_wrapper.py`
  - `plugins/inhere-dev-standards/scripts/tests/test_workflow_usability.py`
  - `plugins/inhere-dev-standards/scripts/tests/test_supmode_preflight.py`
  - `plugins/inhere-dev-standards/scripts/tests/test_supmode_reliability.py`
- 动作:
  1. 在 `continuation_check.py` 中移除 `LEGACY_STATES`（`.claude/supmode/state.json`、`.codex/supmode/state.json`）、`_uses_camel`、`deprecated_casing` 及所有 `camelCase` 别名，统一仅支持 `.idevstd/supmode/state.json`（及显式 override）与规范 `snake_case` 字段；`resolve_state_path` 的 `source` 仅返回 `"override" | "default"`。同步更新 `continuation-hooks-contract.md` 与 `test_continuation_check.py` / `test_codex_continuation_wrapper.py`（断言路径使用跨平台 `Path` 比较，消除 `/` 与 `\` 差异）。
  2. 修复 `test_workflow_usability.py::test_diagnostic_reports_committed_source_clean_and_dirty` 在 Windows 下的误报：定位 `git_candidate_revision.py` 比较已提交内容与工作树内容（或 `git status`/`write_text` 换行符）产生 `worktree_dirty=True` 的根因，确保刚 commit 的干净文件在 Windows 上稳定返回 clean、真实修改后返回 dirty。
  3. 修复 `path_placeholders.py` / `validate_preflight.py` / `supmode_reliability.py`（如触及 `validate_preflight.py` 或 `supmode_reliability.py` 的路径规范化函数，在对应对比处统一使用 `os.path.normcase(os.path.normpath(...))` 或规范化 `Path.resolve()` 字符串），消除 Windows 下 `abs` 与 `<CAND>` 混用触发的 4 处 `PLAN_CANDIDATE_DRIFT`（`test_supmode_preflight.py` 3 处、`test_supmode_reliability.py` 1 处）。
- 验证: 运行目录 `.`：`python scripts/run_tests.py --in-place -p "test_continuation_check|test_codex_continuation_wrapper|test_workflow_usability|test_supmode_preflight|test_supmode_reliability"`
- 完成标准: 5 个测试文件在 Windows 宿主 0 failures、0 errors；`continuation_check.py` 无 `LEGACY_STATES` / `camelCase` 残留。
- 依赖: A1
- 推荐执行者: 深度推理执行者

### A3 清理 Go CLI 历史 1.x 兼容层与本仓库旧 pin

- 文件:
  - `internal/route/config.go`
  - `internal/route/root.go`
  - `internal/cli/check.go`
  - `internal/cli/skills.go`
  - `internal/route/route_test.go`
  - `internal/cli/check_test.go`
  - `internal/cli/skills_test.go`
  - `internal/cli/update_test.go`
  - `plugins/inhere-dev-standards/scripts/tests/integration/test_idev_std_binary.py`
  - `scripts/run_tests.py`
  - `standards.json`
  - `AGENTS.md`
  - `CLAUDE.md`
- 动作:
  1. 在 `internal/route/config.go` 中移除 `ConfigLocation.Legacy`（`~/.config/idev-std/config.json` 回退读取）与 `legacyConfigKeys` / `LegacyConfigKeys`；`config.json` 遇到未知键直接按 `IDEV_STD_CONFIG_INVALID` 拒绝。
  2. 在 `internal/route/root.go` 与 `internal/cli/check.go` 中移除 `ReleasesRootEnv`（`IDEV_STD_RELEASES_ROOT`）常量及对应的 legacy env / legacy config key / legacy config file 检查项。
  3. 在 `internal/cli/skills.go` 中移除 `.inhere-dev-standards-loader.json` 旧 shim 自动识别与清理分支（仅保留 `.idevstd-skills.json` 清单管理）。
  4. 清理本仓库 `standards.json` 中的 `standards_release` 与 `standards_revision`（保留 `$schema`、`profiles`、`local_context`、`exceptions`）；清理 `scripts/run_tests.py`、`AGENTS.md`、`CLAUDE.md` 中的旧路径/旧 shim/旧环境变量描述。
  5. 同步更新 Go 单测与 `test_idev_std_binary.py` 中针对已移除旧兼容分支的用例。
- 验证: 运行目录 `.`（按 `SR1210` 设仓内 Go 缓存）：`go vet ./cmd/... ./internal/... && go test ./cmd/... ./internal/...`；`python scripts/run_tests.py --in-place -p "test_idev_std_binary"`
- 完成标准: Go 全部单测与二进制集成测试全 PASS；`internal/` 下不再有 `LegacyConfigKeys`、`ReleasesRootEnv`、`legacyShim` 或 `.config/idev-std` 引用；`idevstd probe --workspace .` 仍返回 `BOUND`。
- 依赖: 无（与 A1 路径完全不重叠，可并行）
- 推荐执行者: 常规编码执行者

### B1 规则残留清理、前置澄清（Grill）、委派主路径与完成前黑盒核对

- 文件:
  - [plugins/inhere-dev-standards/references/rules-router-gates.md](../../plugins/inhere-dev-standards/references/rules-router-gates.md)
  - [plugins/inhere-dev-standards/skills/inhere-doc-workflow/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/SKILL.md)
  - [plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/design-contract.md](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/design-contract.md)
  - [plugins/inhere-dev-standards/skills/inhere-run-supmode/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/SKILL.md)
  - [plugins/inhere-dev-standards/skills/inhere-run-supmode/references/orchestration-contract.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/references/orchestration-contract.md)
  - [plugins/inhere-dev-standards/skills/inhere-run-supmode/references/validation-evidence.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/references/validation-evidence.md)
- 动作:
  1. 更新 `rules-router-gates.md` 第 3 行，将过时的 `tracked launcher/clean revision/content-bound bundle/完整 attestation` 替换为 `clean runtime/已校验 bundle；失败不回退、不触发 SUPMODE。`
  2. 在 `inhere-doc-workflow/SKILL.md` 与 `design-contract.md` 新增简短「前置澄清（Pre-design Grill）」小节：需求模糊或存在关键架构/边界分叉时，起草设计文档前先用 2–3 轮聚焦选择题（每题附推荐项）与用户收敛核心决策再落盘；目标明确或小改直接跳过。
  3. 在 `inhere-run-supmode/SKILL.md` 与 `orchestration-contract.md` 明确推荐多阶段计划优先采用 `SUPERVISED_DELEGATION`（Supervisor 派发独立上下文 Worker 逐任务隔离执行、独立黑盒核验与原子提交，天然规避长会话上下文退化），并将 `DIRECT_CONTINUOUS` 与续跑 hook 定位为单会话连续执行的可选路径；同步移除 `SKILL.md` 中旧 `.claude`/`.codex` 只读回退说明。
  4. 在 `inhere-run-supmode/SKILL.md` 与 `validation-evidence.md` 增加显式「完成前黑盒核对（Verification Before Completion）」要求：标记 task/stage 完成前必须基于本轮改动后刚运行的真实命令输出作证，禁止以推理或历史结果宣称通过。
- 验证: 运行目录 `.`：`python plugins/inhere-dev-standards/scripts/validate_project.py --format json`；`python scripts/run_tests.py --in-place -p "test_rule_snapshot|test_skill"`
- 完成标准: 6 个文件语义清晰简洁（遵守 `SR1102`），无退役 `tracked launcher` 或旧状态路径残留，`validate_project.py` 与相关测试全 PASS。
- 依赖: A1, A2
- 推荐执行者: 常规编码执行者

### B2 模板与 Validator 减负（`plan-checking.md` 与 `plan.md`）

- 文件:
  - `plugins/inhere-dev-standards/skills/inhere-run-supmode/scripts/validate_preflight.py`
  - [plugins/inhere-dev-standards/skills/inhere-run-supmode/assets/templates/plan-checking.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/assets/templates/plan-checking.md)
  - `plugins/inhere-dev-standards/skills/inhere-doc-workflow/scripts/validate_document.py`
  - [plugins/inhere-dev-standards/skills/inhere-doc-workflow/assets/templates/plan.md](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/assets/templates/plan.md)
  - `plugins/inhere-dev-standards/scripts/tests/test_supmode_preflight.py`
  - `plugins/inhere-dev-standards/scripts/tests/test_planning_reliability.py`
- 动作:
  1. 在 `validate_preflight.py` 中移除残留的 `LEGACY_RUNTIME_REQUIRED` / `LEGACY_RELEASE_REGISTRY` 分支；放宽 4 个 Preparation 相关字段规则：当未传 `--reliability-artifact-set` 且文档省略 `Preparation record`/`Readiness record`/`Execution authority record` 时，默认等价于三者 `NOT_REQUIRED`、`Readiness Freshness` 等价于 `PASS`；一旦任一字段显式提供或传了 `--reliability-artifact-set`，全部 4 字段按原严格合同校验。
  2. 精简 `plan-checking.md` 模板：将该 4 个字段移入注释说明「仅计划含 Preparation/Readiness/Execution authority 时按需填写」，保持模板版本号与 `templates.json`、`version-surfaces-v2.json` 一致（或同步更新）。
  3. 在 `validate_document.py` 中移除残留的 `LEGACY_RUNTIME_REQUIRED` / `LEGACY_RELEASE_REGISTRY` 分支；在 `Capability Discovery` 校验中：当 `Capability decisions` 表内不含 `MINIMAL_NEW_MODULE` 时，允许省略 `New module candidates` 与 `Rejected new tools` 两张子表（保留时继续按原列校验）；当存在任一 `MINIMAL_NEW_MODULE` 时仍强制要求完整三表与引用闭环。
  4. 更新 `plan.md` 模板注释，说明无 `MINIMAL_NEW_MODULE` 时可省略后两张全 `NONE` 占位表。
  5. 在 `test_supmode_preflight.py` 与 `test_planning_reliability.py` 补齐正反回归测试：省略可选字段/占位表 PASS、显式填写非法值或含 `MINIMAL_NEW_MODULE` 缺子表 FAIL、旧版完整写法仍 PASS。
- 验证: 运行目录 `.`：`python scripts/run_tests.py --in-place -p "test_supmode_preflight|test_planning_reliability"`；`python plugins/inhere-dev-standards/skills/inhere-doc-workflow/scripts/validate_document.py --check-bundle`
- 完成标准: 新增正反回归用例与既有测试全 PASS，bundle 校验通过，无 `LEGACY_RUNTIME_REQUIRED` 残留。
- 依赖: A1, A2
- 推荐执行者: 深度推理执行者

### B3 增补 `SR1301` 高信噪比安全密钥 `idevstd-check` 规则

- 文件:
  - [plugins/inhere-dev-standards/references/rules-security.md](../../plugins/inhere-dev-standards/references/rules-security.md)
  - `plugins/inhere-dev-standards/scripts/tests/test_rule_lint.py`
- 动作:
  1. 在 `rules-security.md` 的 `## SR1301 安全核对清单` 标题补充 `（lint：error）`，并添加 1 个 `idevstd-check` JSON 块：
     - `kind`: `"forbid_pattern"`，`level`: `"error"`，`scope`: `"line"`
     - `files`: `["**/*"]`
     - `exclude`: `["**/*_test.*", "**/tests/**", "**/testdata/**", "docs/**", "**/*.md"]`
     - `regex`: 匹配高置信私钥头与凭据前缀（`-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----|\b(?:AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{82})\b`）
     - 附带 `examples.pass` 与 `examples.fail`（用例使用构造的合成样例串，不命中私有词表）。
  2. 在 `test_rule_lint.py` 验证内置规则包含 `SR1301` 且 `--selftest` 与全仓运行均为 0 error、0 warning。
- 验证: 运行目录 `.`：`python plugins/inhere-dev-standards/scripts/rule_lint.py --selftest`；`python plugins/inhere-dev-standards/scripts/rule_lint.py --all --workspace .`；`python scripts/run_tests.py --in-place -p "test_rule_lint"`
- 完成标准: `rule_lint.py --selftest` 全 PASS，全仓 `--all` 0 errors/0 warnings，`test_rule_lint.py` 全 PASS。
- 依赖: 无（与 Wave A/B1/B2 无文件冲突，可并行）
- 推荐执行者: 常规编码执行者

### C1 扩展构建脚本支持 5 平台与 `--archive` 归档打包及 `checksums.txt`

- 文件:
  - `scripts/build-idevstd.sh`
  - `scripts/build-idevstd.ps1`
- 动作:
  1. 将默认交叉编译目标扩展为 5 平台：`linux/amd64`、`linux/arm64`、`darwin/amd64`、`darwin/arm64`、`windows/amd64`。
  2. 为 `scripts/build-idevstd.sh` 新增 `--archive` 参数（`scripts/build-idevstd.ps1` 新增 `-Archive` 开关）：
     - 将已构建的各平台二进制打包到 `tmp/idev-std/release/`：
       - Unix 平台：`idevstd-<version>-<os>-<arch>.tar.gz`（包内顶层单文件 `idevstd`，保留可执行权限位）
       - Windows 平台：`idevstd-<version>-windows-amd64.zip`（包内顶层单文件 `idevstd.exe`）
     - 生成 `tmp/idev-std/release/checksums.txt`（标准 `<64位小写sha256>  <filename>` 格式，按文件名排序）。
     - 支持 `--host-only --archive`（`-HostOnly -Archive`）仅打包当前宿主平台以方便本地冒烟验证。
  3. 保持原有不带 `--archive` 的输出路径 `tmp/idev-std/dist/<os>-<arch>/idevstd[.exe]` 完全不变；继续遵守 `SR1210` 固定仓内 Go 缓存。
- 验证: 运行目录 `.`：`bash -n scripts/build-idevstd.sh`（如环境有 bash）；Windows PowerShell 运行 `scripts\build-idevstd.ps1 -HostOnly -SkipTests -Archive`，核对 `tmp/idev-std/release/` 产出 `.zip` 与 `checksums.txt` 且 SHA256 与文件实测一致（验证后清理 `tmp/idev-std/release/`）。
- 完成标准: 两份脚本语法无误，本地 `-HostOnly -Archive` 冒烟生成正确命名归档与校验和。
- 依赖: 无（可与 Wave B 并行）
- 推荐执行者: 常规编码执行者

### C2 新增 `.github/` CI、Tag Releases 工作流与开源社区模板

- 文件:
  - `.github/workflows/ci.yml`
  - `.github/workflows/release.yml`
  - `.github/dependabot.yml`
  - [.github/pull_request_template.md](../../.github/pull_request_template.md)
  - `.github/ISSUE_TEMPLATE/bug_report.yml`
  - `.github/ISSUE_TEMPLATE/feature_request.yml`
  - `.github/ISSUE_TEMPLATE/config.yml`
- 动作:
  1. 编写 `.github/workflows/ci.yml`：
     - 触发：`pull_request`、`push`（`branches: ['**']`）；`permissions: { contents: read }`。
     - 矩阵：`os: [ubuntu-latest, windows-latest]`，使用 `actions/checkout@v4`、`actions/setup-go@v5`（`go-version-file: go.mod`）、`actions/setup-python@v5`（`python-version: '3.12'`）。
     - 步骤：`go vet ./cmd/... ./internal/...`、`go test ./cmd/... ./internal/...`、`python plugins/inhere-dev-standards/scripts/validate_project.py --format json`、`python scripts/run_tests.py --in-place`、`python plugins/inhere-dev-standards/scripts/rule_lint.py --selftest`、`python plugins/inhere-dev-standards/scripts/rule_lint.py --all --workspace .`；Linux 额外跑 `bash scripts/build-idevstd.sh --host-only --skip-tests` 冒烟。
  2. 编写 `.github/workflows/release.yml`：
     - 触发：`push.tags: ['v*.*.*']` 与 `workflow_dispatch`（输入 `tag`）；`permissions: { contents: write }`。
     - 步骤：`actions/checkout@v4`（`fetch-depth: 0`）、setup Go/Python、核对 `tag` 格式与 `cmd/idevstd/VERSION` 及 `validate_project.py` PASS、执行 `bash scripts/build-idevstd.sh --bundle-tag "${RELEASE_TAG}" --archive`、执行 `./tmp/idev-std/dist/linux-amd64/idevstd version` 断言含 `embedded=${VERSION}@`、执行 `(cd tmp/idev-std/release && sha256sum -c checksums.txt)`、内联 Python 从 `CHANGELOG.md` 提取 `## [${VERSION}]` 章节写入 `tmp/idev-std/release-notes.md`（若无匹配则回退 `generate_release_notes: true`）、通过 `softprops/action-gh-release@v2` 创建 Release 并上传 `tmp/idev-std/release/*`。
  3. 编写 `.github/dependabot.yml`（`gomod` + `github-actions`，周频）、[.github/pull_request_template.md](../../.github/pull_request_template.md) 与 `.github/ISSUE_TEMPLATE/{bug_report.yml,feature_request.yml,config.yml}`（参照 `inhere/gofer` 精简适配 IDEV-STD 的版本号/平台/Agent/复现命令字段，含脱敏提醒）。
- 验证: 运行目录 `.`：用 Python 校验 `.github/` 下全部 YAML 文件可解析且无语法错误；使用 `release.yml` 中相同的 Python 截取逻辑验证 YAML 字段与 `permissions` 最小权限声明。
- 完成标准: 7 个 `.github/` 文件全部就位，YAML 语法合法，权限最小化，无外部未校验二进制 `curl` 下载。
- 依赖: A2, A3, C1
- 推荐执行者: 常规编码执行者

### D1 补齐完整 `CHANGELOG.md`

- 文件:
  - `CHANGELOG.md`
- 动作:
  1. 按 Keep a Changelog 中文格式创建 `CHANGELOG.md`，包含 `## [Unreleased]` 以及从 `## [2.0.0] - 2026-12-22` 回溯到 `## [1.0.0] - 2026-10-18` 的全部 12 个已发布版本章节（严格依据 `git log` / `git tag` 实际提交整理，不虚构未发生的功能）。
  2. `## [Unreleased]` 概括本轮增强、遗留兼容清理与 CI/Releases 基础设施；`## [2.0.0]` 醒目标注单版本 runtime、Go 原生 4-Skill 直装、破坏性变更与升级指引。
  3. 确认每个版本标题严格采用 `## [X.Y.Z] - YYYY-MM-DD` 格式，与 `release.yml` 的版本章节提取正则完全一致。
- 验证: 运行目录 `.`：用 `release.yml` 同款 Python 截取片段分别测试提取 `2.0.0` 与 `1.6.0` 章节，确认输出非空且边界准确；运行 `scan_private_terms.py` 确认 0 命中。
- 完成标准: `CHANGELOG.md` 覆盖全部 12 个历史 tag 与 `[Unreleased]`，提取脚本验证通过，无私有词命中。
- 依赖: 无（可与 Wave C 并行）
- 推荐执行者: 常规编码执行者

### D2 重写面向公开读者的 `README.md`、`README.en.md` 与同步 Runbooks

- 文件:
  - `README.md`
  - `README.en.md`
  - [docs/runbook/install.md](../runbook/install.md)
  - [docs/runbook/release.md](../runbook/release.md)
  - [plugins/inhere-dev-standards/skills/inhere-load-standards/references/runtime-consumer.md](../../plugins/inhere-dev-standards/skills/inhere-load-standards/references/runtime-consumer.md)
- 动作:
  1. 重写中文主 `README.md` 并同步创建完整英文版 `README.en.md`（两份互链 `中文 · English · Changelog`，带 CI/Release/License 徽章）：
     - 一句话价值主张与 4 大核心亮点（规则单一真源与语义 DELTA 加载、8 Agent 统一 4-Skill 直装、规则即 Lint、外部规则包按需扩展）；
     - 「与同类工作流（OpenSpec / Superpowers / GSD / grill-me）的定位区别」简洁对比表；
     - 「安装与 3 分钟快速开始」：主推 `eget inhere/idev-standards` 与 GitHub Releases 归档下载（附 `checksums.txt` 验证），附源码构建与 `go install`（注明无内嵌 bundle）；随后 4 条命令走通 `setup → init → load → lint`；
     - 「核心架构与能力」：单版本 runtime + Agent 目录示意图、4 个场景化 Skills 职责表（含前置澄清 Grill 与干净上下文委派主路径）、声明式 `idevstd-check` 示例、外部规则包简介；
     - `README.md` 保留 `| Plugin | \`2.0.0\` |` 与 `| Standards | \`2.0.0\` |` 两行版本表（与 A1 收口后的 `version-surfaces-v2.json` 精确匹配）；`README.en.md` 同步展示当前版本与英文对照结构；
     - 精简命令速查与文档导航（链向 [docs/architecture.md](../architecture.md)、[docs/runbook/install.md](../runbook/install.md)、[docs/runbook/release.md](../runbook/release.md) 与 `CHANGELOG.md`），移除过时的 0.x/1.x 历史兼容细则。
  2. 更新 [docs/runbook/install.md](../runbook/install.md)：增加 GitHub Releases / `eget` 下载安装指引；移除已清理的 `~/.config/idev-std/config.json`、旧 `IDEV_STD_RELEASES_ROOT` 与旧 shim 自动迁移描述。
  3. 更新 [docs/runbook/release.md](../runbook/release.md)：在 `tag --apply` 之后补充“推送 `v<version>` tag 触发 `.github/workflows/release.yml` 自动产出 5 平台归档”的衔接说明，明确 `git push` 仍属独立外部动作 Gate。
  4. 更新 `runtime-consumer.md`：移除已删旧 shim 描述。
- 验证: 运行目录 `.`：`python plugins/inhere-dev-standards/scripts/validate_project.py --format json`；`idevstd script --workspace . validate_document --kind runbook docs/runbook/install.md`；`idevstd script --workspace . validate_document --kind runbook docs/runbook/release.md`
- 完成标准: `validate_project.py` PASS（含 README 版本面正则校验）、两份 runbook 通过 `validate_document`、文档链接有效且无私有词。
- 依赖: A1, A3, B1, B3, C1, D1
- 推荐执行者: 深度推理执行者（门面质量与多文档一致性）

### D3 全量闭环验收、冒烟与收尾

- 文件:
  - 仅更新本计划进度记录（[2026-12-22-workflow-enhancement-and-public-release-plan.md](2026-12-22-workflow-enhancement-and-public-release-plan.md)）
- 动作:
  1. 按 `SR1210` 固定仓内 Go 缓存，运行全量 Go 检查：`go vet ./cmd/... ./internal/... && go test ./cmd/... ./internal/...`。
  2. 运行全量契约与测试：`python plugins/inhere-dev-standards/scripts/validate_project.py --format json` 与 `python scripts/run_tests.py --in-place`。
  3. 运行 Lint 自测与全仓检查：`python plugins/inhere-dev-standards/scripts/rule_lint.py --selftest && python plugins/inhere-dev-standards/scripts/rule_lint.py --all --workspace .`。
  4. 运行私有词全仓扫描：`python scripts/scan_private_terms.py --repo . --terms <private-terms-file>`。
  5. 运行宿主本地打包冒烟：`scripts\build-idevstd.ps1 -HostOnly -SkipTests -Archive`，验证 `tmp/idev-std/release/` 归档与 `checksums.txt` 无误后清理临时产物；验证 `CHANGELOG.md` 章节提取片段输出正确。
  6. 检查 `git status --short` 与 `git log --oneline` 确认按功能点原子提交、无残留未提交文件，在本计划底部记录实施结果与完成摘要。
- 验证: 运行目录 `.`：上述 5 项验收命令全部实测通过并保留输出摘要。
- 完成标准: Go/Python 100% 绿灯（0 failures）、`validate_project.py` PASS、`rule_lint` 0 errors、`scan_private_terms` 0 hits、归档冒烟 PASS、工作树干净。
- 依赖: A1, A2, A3, B1, B2, B3, C1, C2, D1, D2
- 推荐执行者: Supervisor（主 Agent 独立黑盒核验）

## 回滚与恢复

- 每个任务（A1–D2）完成后按精确文件列表创建本地原子 commit（`SR1211`）；任一任务验收不通过或出现跨模块回归时，直接对该提交执行 `git revert`（不使用 `git reset --hard` 销毁历史）。
- Wave A 清理历史兼容层属于高覆盖改动，若 A1/A2 引发未预料契约回归，暂停进入 Wave B，先在当前波次修复或按 `Semantic Amendment` 上报。
- 本地打包冒烟仅写入 `.gitignore` 已忽略的 `tmp/idev-std/`，可直接删除目录恢复干净工作树。

## 人工 Gate

1. **计划批准 Gate（当前）**：批准本计划 0.1 仅锁定实施范围与任务合同，**不授权**直接实施。
2. **实施执行 Gate（下一步）**：用户明确提出执行请求后方可启动 Wave A–D 实施与本地原子提交。
3. **外部动作 Gate（Wave D 完成后另行逐项授权）**：以下动作不在本计划实施授权内，须在 D3 验收完成后由用户逐项明确授权：
   - 使用 `release_flow` 为 `v2.1.0` 执行 `prepare`/`tag`；
   - `git push` 与推送 `v2.1.0` tag（触发 GitHub Actions Release 流水线）；
   - 将新构建的 `idevstd` 覆盖本机 PATH 并执行 `idevstd update`；
   - 在通过全历史私有词审查后将 GitHub 仓库从 Private 切换为 Public。

## 可追溯性

| 设计需求 / 用户指令 | 对应任务 | 验证方式 |
|---|---|---|
| 用户补充指令：清理遗留兼容减负（v1 schema/version-surfaces/0.11.1 registry/旧状态/旧 CLI 兼容） | A1, A2, A3 | `validate_project.py` + Go/Python 全量测试 |
| P4：修复 Windows 宿主 6 个既有测试失败 | A2 | `run_tests.py --in-place` 0 failures |
| P1：清理 `rules-router-gates.md` 残留、前置澄清 Grill、委派主路径与完成前黑盒核对 | B1 | `validate_project.py` + `test_rule_snapshot` |
| P2：`plan-checking.md` 与 `plan.md` 模板及 Validator 减负 | B2 | `test_supmode_preflight` + `test_planning_reliability` + `--check-bundle` |
| P3：`SR1301` 高信噪比安全密钥 `idevstd-check` | B3 | `rule_lint.py --selftest` + `--all` + `test_rule_lint` |
| P5：5 平台内嵌构建打包归档 + `.github/` CI/Releases/模板 | C1, C2 | `-HostOnly -Archive` 冒烟 + YAML 解析校验 |
| P6：补齐 `CHANGELOG.md` + 重写中文主 `README.md`（Q1）+ 版本面收口（Q3）+ 同步 Runbooks | A1, D1, D2 | `validate_project.py` + `validate_document` + CHANGELOG 提取冒烟 + `scan_private_terms` |
| 全量闭环验收（不越权执行外部动作） | D3 | 全量 Go/Python/Lint/私有词/打包冒烟全 PASS |

## 完成 Gate 与剩余工作

- **完成 Gate**：D3 全部 5 项检查项均实测 PASS、所有 A1–D2 原子提交就绪、工作树干净后，在进度记录写入 ≤8 行完成总结（主旨、最终状态、自主决策、commit 区间、耗时、剩余外部动作），并停止于外部动作 Gate。
- **已知剩余工作（Deferred / 外部动作）**：
  - `v2.1.0` 发版、push tag 验证 GitHub Actions Releases、本机 `idevstd` 升级更新；
  - 仓库公开前的全提交历史私有词核查与 GitHub 仓库可见性切换；
  - 后续按需评估英文版 `README.en.md`、一键安装脚本或 Homebrew/Scoop 分发渠道（`SR1405.1`）。（注：本次实施已按用户批准指令同步完成 `README.en.md`。）

## 实施记录（Progress）

| 任务 | 执行者 | 提交 | 状态 | 备注 |
|---|---|---|---|---|
| 基线文档 | Supervisor | `cbad19c` | DONE | 提交设计 0.1 与计划 0.1 |
| A3 | `gofer suga oc-go` | `5c5a78e` | DONE | 移除 1.x Go CLI 兼容层与仓库旧 pin（`+30/-373`） |
| A1 | `Gemini Helium (High)` | `016521e` | DONE | 删除 v1 schema/version-surfaces/0.11.1 registry 并按 Q3 收口版本面（`+36/-744`） |
| C1 | `gofer suga cmdc` | `af907e3` | DONE | 5 平台构建与 `--archive`/`-Archive` + `checksums.txt` |
| B3 | `gofer suga oc-go` | `270fc97`、`4aca1ec` | DONE | 新增 `SR1301` 密钥/私钥头 Lint 规则；`4aca1ec` 补充 Unicode 转义避免触发项目与 GitHub 秘密扫描 |
| A2 | `Gemini Helium (High)` | `34ee78e` | DONE | 移除 SUPMODE 旧路径与 camelCase 别名；根治 Windows 6 个路径/CRLF 测试失败 |
| D1 | `gofer suga cmdc` | `7cba925` | DONE | 补齐 `v1.0.0`–`v2.0.0` + `[Unreleased]` `CHANGELOG.md` |
| C2 | `gofer suga oc-go` | `099717d` | DONE | 新增 `.github/` 双平台 CI、5 平台 Release 工作流与社区模板；修正 `--self-test` 参数 |
| B2 | `Gemini Helium (High)` | `54eaa4a` | DONE | `plan-checking`/`plan` 模板与 Validator 减负并清零 `LEGACY_RUNTIME_REQUIRED` |
| B1 | `gofer suga cmdc` | `d91eefb` | DONE | 清理 router 残留，补前置澄清 Grill、`SUPERVISED_DELEGATION` 推荐主路径与完成前核对 |
| D2 | `Gemini Helium (High)` | `49f9bd0` | DONE | 重写中文 `README.md` 与英文 `README.en.md`，同步 `install.md`/`release.md`/`runtime-consumer.md` |
| D3 | Supervisor | `b74a249` + 本次进度提交 | DONE | 刷新规则包黄金摘要与移除旧 README 句子断言；全量 Go/Python（522/522 in 31 files, 0 failing）/`validate_project`（0 findings）/`rule_lint`（0 errors）/`scan_private_terms`（0 hits）/打包与 CHANGELOG 冒烟全 PASS |

### 完成总结

- 主旨：完成 IDEV-STD 工作流体验增强、0.x/1.x 遗留兼容清理、Windows 全绿与开源公开就绪（`.github/` CI & 5 平台 Releases、中英文 README、`CHANGELOG.md`）。
- 最终状态：`COMPLETE`（Wave A–D 11 任务全部独立黑盒验收通过，工作树干净）。
- 自主决策：`SR1301` 规则与测试合成样例改用 `\uXXXX`/字符串拼接以零降级通过秘密扫描；`ci.yml` 补全 `rules-go.md --self-test` 并按实际 CLI 使用 `--self-test`；移除 `test_project_contracts.py` 两条过时旧 README 句子断言并刷新规则包黄金摘要。
- 提交区间：`cbad19c..HEAD`（13 个原子提交，净清理逾千行历史兼容代码）。
- 耗时：约 31 分钟（2026-12-22 13:39–14:10）。
- 剩余项（外部动作 Gate，未执行）：`v2.1.0` 发版（`release_flow prepare/tag`）、`git push` 及推送 tag 验证 GitHub Actions Releases、本机 `idevstd` 升级与 `idevstd update`、全历史私有词核查后切换仓库 Public 可见性。
