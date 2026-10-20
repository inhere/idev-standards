<!-- template_id: plan; template_version: 1.2.0 -->
# 全局目录与规则包来源（E4） 实施计划

> 状态：Draft 0.2 / 已批准执行（2026-10-20 用户：“批准 E4 计划 0.2”；授权波次 A–E）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-10-20 | Claude | 初稿 |
| 0.2 | 2026-10-20 | Claude | 按独立审核 E4PR-1..14 修订：Locator 增加迁移目标选择、`pin` 不走按 pin 的 collection dispatch（E4PR-1）；以 capability 代替版本判断、测试用临时双 release fixture、E1 改在主机 gofer job 执行（E4PR-2）；`core_min` 与 1.0.0 兼容策略（E4PR-3）；Python 默认目录只在无 env 与无 exact root 时生效，并读取配置（E4PR-4）；错误 JSON 增加 `next` 字段（E4PR-5）；主机执行检测复用原子创建探测（E4PR-6）；C2 写明目标 release 与注入参数（E4PR-7）；`pin` 写入格式与 adopt 等价测试（E4PR-8）；非内嵌核心来源（DV-P1，E4PR-9）；可追溯性补全（E4PR-10）；完成定义 4 改为新旧 idevstd 对比（E4PR-11）；A1 完成标准（E4PR-12）；连带修改（E4PR-13）；`pack use` 语义、非交互与 Skill 确认指引（E4PR-14） |

## 目标与完成定义

思考模式 RIGOROUS；核心目标：按[E4 设计 0.2](../design/2026-10-20-global-home-and-pack-sources-design.md) 在本地实现 G1–G9，使使用者只用 `setup`、`init`、`pack use`、`pack update`、`sync` 即可使用规则包，不设环境变量、不接触 releases root、revision、promotion、staging token。scope freeze：设计 G1–G9、E4-D1..D9、Q1–Q6 与本计划 DV-P1..P3；review budget：独立审核 1 轮（已用）；停止条件：用户批准。

完成定义（波次 A–E，本计划批准的范围）：

1. `python3 scripts/run_tests.py` 全绿、`validate_project.py` PASS、`go vet ./...` 与 `go test ./...` 通过。
2. 端到端（E1，主机 gofer job，目录为本仓库 `tmp/e4/e2e/`）：临时 HOME（Windows 以 `USERPROFILE`）、清除全部 `IDEV_STD_*` 环境变量，用一次性 clone 构建的 idevstd 0.4.0（内嵌 1.1.0）与 `file://` 包仓库，依次完成 `setup --pack` → `init --profile <pack>:<p> --yes` → `load`（FULL，含包规则，hash 核对通过）→ 包仓库新 tag → `pack update --yes` → `load`（新 fingerprint）→ 删除 releases 后 `sync` → `load` 恢复；另在 1.0.0 pin 的工作区副本上 `pack use --yes` 成功。
3. 设计“错误恢复”表中每个错误都有用例，断言错误码与 `next` 字段。
4. 现有行为不回退：在设置了 `IDEV_STD_RELEASES_ROOT` 的环境下，对 6 个业务工作区分别用 idevstd 0.3.0 与新 0.4.0 执行 `which` 与 `resolve --response full`（只读），选中的 release、revision 与 `effective_rules` 相同。

发布 1.1.0、业务工作区迁移、二进制分发（波次 F）不在本计划批准范围，逐项授权。

## 范围、排除项与授权

运行目录：本仓库 Git root；`P = plugins/inhere-dev-standards`，`T = P/scripts/tests`，`S = P/skills/inhere-load-standards/scripts/standards.py`，`L = P/skills/inhere-load-standards/scripts/runtime_locator.py`，`PR = P/scripts/runtime_release_promotion.py`，`R = P/scripts/release_flow.py`。

范围：`internal/`、`cmd/idevstd/`（含 `VERSION`）、`scripts/build-idevstd.{sh,ps1}`、`S`、`L`、`PR`、`P/standards-catalog.json`（capabilities）、`P/schemas/`、`P/templates/`、`P/skills/inhere-doc-workflow/SKILL.md`、`P/skills/inhere-load-standards/{SKILL.md,references/}`、`README.md`、`CLAUDE.md`/`AGENTS.md` 托管块、`docs/`、对应测试、golden 与 fixture、版本面登记。

排除：真实仓库的 tag、prepare/publish/adopt 的 `--apply`、写宿主 releases root、改业务工作区、refresh-cache、push、GitHub Release、包仓库 tag（均为波次 F）；规则正文修订；多规则包；trusted 支持规则包。

授权：本计划批准授权波次 A–E 的本地提交；只在本仓库 `tmp/e4/` 下一次性目录中的操作（临时 HOME、临时 releases root、临时包仓库及其 tag、一次性 clone 内的 `prepare --apply --commit` 与 tag、端到端用的工作区副本）；以及为 E1 与完成定义 4 提交的主机 gofer job（写入范围仅 `tmp/e4/`，只读访问业务工作区）。这些不属于发布流水线，不构成 AGENTS.md「Release 一次性授权」。

- `host_or_non_offline_action=REQUIRED`（E1 主机 job、波次 F）

## 输入与批准证据

- 设计 0.2（`31db2c7`，批准记录见本计划首个提交）；用户原话：“批准 E4 设计 0.2”。
- 设计审核 E4R-1..14、计划审核 E4PR-1..14（本版逐项处理）。
- 代码事实（除设计“已确认事实”外）：`loaderCommands`/`releaseOverrideAllowed` `internal/cli/commands.go:20-28,188-191`；Locator 对工作区 pin 的版本与 revision 比较 `L:299-304,397-401`，未绑定目录在有 collection 时要求 `--release` `L:366-375`；`S` 的 collection dispatch 判定 `S:2992-3008`、`S:3087-3105`；init apply 门禁 `S:3093`；init 拒绝包 Profile `S:2623`；adopt 的 manifest 写入 `R:849-858`（两空格缩进、保留键序）与托管块替换 `R:874-877`；`_probe_atomic_create` `R:414`、`_host_path` `R:142-146`、staging clone `--no-hardlinks` `R:467`；rule-pack schema 根 `additionalProperties:false`（`P/schemas/rule-pack.schema.json:83`）；Go 错误为单行 JSON（`internal/route/errors.go:32-45`，`docs/runbook/install.md:168`，`internal/cli/commands_test.go:85`）；构建脚本 `release="${bundle_tag#v}"`（`scripts/build-idevstd.sh:72`）；HEAD plugin_version 1.0.0（`P/standards-catalog.json:4`）；promotion 要求目录版本等于 release（`PR:311`）。
- 审核过程中的一次越界写入：计划审核子 agent 在宿主 releases root 下创建后立即删除了空文件 `.w`；已复核目录内无残留。

## 对设计的偏离（随本计划批准确认）

- DV-P1：设计只写“安装内嵌或指定版本”核心。非内嵌核心的来源定为配置 `core.source`（默认公开仓库地址），由与包相同的 fetch 机制取 tag 安装；未配置或不可达时报 `IDEV_STD_CORE_SOURCE_MISSING`/`IDEV_STD_PACK_FETCH_FAILED` 并给出 `next`。
- DV-P2：设计的“错误输出最后一行 `next:`”改为在现有单行 JSON 中增加 `next` 字段，保持 Go 错误输出契约不变。
- DV-P3：设计的“≥ 1.1.0”判断改为 capability 判断：runtime 在 `standards-catalog.json` 声明 `capabilities`（`pin`、`pack-diff`、`init-rule-pack`、`migration-target`），Locator 的 select 输出透传，Go 按 capability 选目标 release。

## Capability Discovery

### Capability decisions

| capability_id | required_capability | searched_candidates | direct_reuse | thin_adapter_or_owner_extension | decision | proven_gap | duplication_and_lifecycle_risk |
|---|---|---|---|---|---|---|---|
| CAP-01 | 安装包为 clean detached 目录 | `PR --pack`、`install.go` staging clone | 是 | Go 侧取 tag + staging clone（`--no-hardlinks`），复用 promotion | OWNER_EXTENSION | none | 无 |
| CAP-02 | 写包 pin / 改核心 pin | `release_flow adopt`、`S init` | 部分 | `S` 新增 `pin`，manifest 写入与托管块替换按 adopt 同一格式实现 | OWNER_EXTENSION | adopt 在 `R`，`S` 不能导入；adopt 依赖中央源码 tag | 小段重复（JSON 两空格写入、托管块替换），以等价测试锁定 |
| CAP-03 | 两个包版本的规则差异 | `scripts/rule_snapshot.py`、`S` 的 `_read_rule_pack_dir`/`extract_rules` | 部分 | `S` 新增 `pack-diff` | OWNER_EXTENSION | rule_snapshot 按工作区、不在 Plugin 内 | 无 |
| CAP-04 | 默认 releases root | Go `route.ReleasesRoot`、Python `L` | 是 | 两侧加同一回落 | OWNER_EXTENSION | none | 共用优先级用例表 |
| CAP-05 | 环境自检 | `idevstd doctor`（转发 Loader）、`release_flow status` | 否 | 新 Go 子命令 `check` | MINIMAL_NEW_MODULE | doctor 是 consumer 诊断；status 面向维护者 | 见 NEW-01 |
| CAP-06 | 从 git 远端取 tag（非交互、镜像、锁） | `install.go` staging、`release_flow publish` 的 clone | 否 | install 只处理内嵌 bundle，publish 依赖中央源码 | MINIMAL_NEW_MODULE | 需要远端 fetch、镜像缓存、并发锁与非交互凭据处理 | 见 NEW-02 |
| CAP-07 | 迁移目标 release 选择 | `L` select、`S` collection dispatch | 部分 | `L` 增加 `--migration-target` 模式，校验目标完整身份但不要求等于工作区 pin | OWNER_EXTENSION | 现有 select 要求目标等于 pin（`L:397-401`） | 只供 `pin`/`init` 使用，用例锁定 |

### New module candidates

| candidate_id | capability_id | proposed_module | searched_candidates | direct_reuse_gap | thin_adapter_or_owner_extension_gap | proven_gap | unique_owner_and_lifecycle | deletion_or_merge_handling |
|---|---|---|---|---|---|---|---|---|
| NEW-01 | CAP-05 | `internal/cli/check.go` | doctor、status | 语义不同（E4-D5） | 扩展 doctor 会混淆两种诊断 | 首次使用门槛必需 | idevstd | 常驻 |
| NEW-02 | CAP-06 | `internal/fetch/`（git 非交互调用、镜像、锁、staging clone） | `install.go` | install 只处理内嵌 bundle | 放进 install.go 会混杂两种来源 | 远端包与非内嵌核心必需 | idevstd | 常驻；install 的 staging 逻辑抽到共用函数 |

### Rejected new tools

| rejected_candidate | capability_id | deletion_test_and_reason |
|---|---|---|
| Go 侧重写规则解析做 diff | CAP-03 | 会复制 Python 规则解析，违反单一真源 |
| 使用者版 adopt | CAP-02 | adopt 依赖中央源码仓库（E4-D9） |
| 放开 `releaseOverrideAllowed` 让 init 带 `--release` | CAP-07 | 会让普通路由绕过 pin；迁移目标只走专用模式 |

## 前置检查与 fail-closed 条件

- 公开仓库 branch `main`，`git status --short` 为空（`tmp/` 已忽略）；HEAD 以 A0 实测为准。
- 先提交再跑 `validate_project` 与 `run_tests.py`（脏树下部分测试必然失败）。
- 容器内只做单元与集成测试；需要真实 promotion 原子创建的端到端在主机 job 执行（容器 9p 上预期失败）。
- 任何一步需要写宿主 releases root、改业务工作区、push、真实仓库 tag → 停止，属波次 F。子 agent 与 job 说明中写明此禁令，包括“不做可写性探测”。
- 新增 `1.1.0`、`0.4.0` 字面量的任务在同一提交内按版本面登记规则处理；`validate_project` 不过即停。
- 托管块文本变化导致 golden 变化：只在 B1 专用提交中重录，并列出预期差异。
- 迁移目标模式必须对目标执行与 consumer 相同的 clean、detached、self-contained、revision 校验；任何身份校验被放宽 → 停止。

## 波次与依赖

| 波次 | 任务 | 依赖 |
|---|---|---|
| A | A0 基线 → A1 全局目录与配置 → A2 `next` 字段与 stable 写入 → A3 `script validate_document` | — |
| B | B0 测试 fixture：临时双 release → B1 Python 默认目录与托管块文本 → B2 capabilities 与 `core_min` → B3 迁移目标模式 → B4 `init --rule-pack` → B5 `pin` → B6 `pack-diff` | A1 |
| C | C1 `internal/fetch` 与 `pack add/install` → C2 `init` 编排 → C3 `pack use`/`pack update`/`upgrade` → C4 `sync` → C5 主机执行检测 → C6 `check` 与 `setup` | A、B |
| D | D1 文档与 Skill | C |
| E | E1 端到端（主机）与全量 → E2 不回退核对（主机，只读） | D |
| F | F1–F5 发布与迁移（逐项授权） | E |

单 Agent 顺序执行，每任务一个本地提交；A1、B1、B3、B5、C2、E1 跑全量测试，其余跑相关 focused 测试与 `validate_project`。

## 任务

### A0 基线

- 文件: 无
- 动作: 记录 HEAD；`python3 scripts/run_tests.py`、`python3 P/scripts/validate_project.py`、`go vet ./... && go test ./...`。
- 验证: 全绿、PASS。
- 完成标准: 记入进度。
- 依赖: —

### A1 全局目录与配置（全量）

- 文件: `internal/route/{root,config,errors}.go`、`internal/route/route_test.go`、`internal/cli/commands.go`（config 子命令）、`internal/cli/commands_test.go`
- 动作: 新增 `IDEV_STD_HOME`，`Home()` 默认 `~/.idevstd`；releases root 回落链加 `$IDEV_STD_HOME/releases`；配置改为结构体（`releases_root`、`python`、`default_release`、`core.source`、`packs.<name>.source`），未知键与类型错误报 `IDEV_STD_CONFIG_INVALID`；读取顺序 `IDEV_STD_CONFIG` > `$IDEV_STD_HOME/config.json` > 旧位置只读；任一写入时若新文件不存在而旧文件存在，先合并旧内容再写；`config get/set` 支持点号键。
- 验证: 优先级 5 级、旧位置读取、写入迁移、非法配置用例；`go test ./...`；全量。
- 完成标准: 无环境变量、无配置时 `idevstd config path` 输出 `~/.idevstd/config.json`，`idevstd which` 的错误 JSON 中 `releases_root` 为 `~/.idevstd/releases`、`releases_root_source` 为 `default`。
- 依赖: A0

### A2 `next` 字段与 stable 写入

- 文件: `internal/route/errors.go`、`internal/cli/commands.go`、`internal/cli/install.go`、`docs/runbook/install.md`（错误契约与计数）、测试
- 动作: 错误 JSON 增加可选 `next` 字段（DV-P2），现有 Go 错误码补齐；`install` 成功后若 `stable` 不存在，原子写入所装版本；已存在不改。
- 验证: install 用例断言 stable 写入与不覆盖；`commands_test` 的单行 JSON 断言仍成立并断言 `next`。
- 完成标准: 空 releases root 上 `install` 后，无 pin 目录的 `idevstd which` 能解析到 release。
- 依赖: A1

### A3 `script validate_document`

- 文件: `internal/cli/commands.go`（白名单改为 name → 相对 Plugin 根的路径）、`internal/route/dispatch.go`、`P/skills/inhere-doc-workflow/SKILL.md`、测试
- 动作: 白名单加入 `validate_document` → `skills/inhere-doc-workflow/scripts/validate_document.py`；SKILL.md 中的脚本命令统一写成 `idevstd script <name> …`，并给出相对 Plugin 根的直接路径作为回退。
- 验证: 映射用例；`validate_project`；Skill `quick_validate.py`。
- 完成标准: `idevstd script validate_document --kind design <doc>` 可运行。
- 依赖: A0

### B0 测试 fixture：临时双 release

- 文件: `T/integration/_support.py`、`internal/cli/testdata` 或 Go 测试 helper
- 动作: helper 在测试临时目录中由当前 Plugin 构造两个 runtime release：一个保持 1.0.0 能力（去掉 capabilities 声明并让 `S` 不含新子命令的最小桩，或用真实 `v1.0.0` tag 的 `git archive`），一个改写版本面为 1.1.0 并声明 capabilities；均为 clean、detached、self-contained 仓库；另构造带 tag 的 `file://` 包仓库。
- 验证: helper 自测：两个 release 均通过 consumer doctor。
- 完成标准: B3–C4 的用例可复用。
- 依赖: A1

### B1 Python 默认目录与托管块文本（全量）

- 文件: `L`、`S`（`_load_rule_pack`）、`P/templates/*.md`、`P/skills/inhere-load-standards/references/*.md`、本仓库 `CLAUDE.md`/`AGENTS.md` 托管块、golden 与 fixture、`T` 下相关测试
- 动作: 新增 `runtime_locator.default_releases_root()`：显式参数 > `IDEV_STD_RELEASES_ROOT` > 配置 `releases_root`（按 Go 同一顺序读取 `IDEV_STD_CONFIG`、`$IDEV_STD_HOME/config.json`、旧位置）> `$IDEV_STD_HOME/releases` > `~/.idevstd/releases`。只在 Locator 选择与 `_load_rule_pack` 中使用，且仅当没有 env、没有 exact root（`INHERE_DEV_STANDARDS_ROOT`/`--standards-root`）时生效；`_collection_dispatch_applicable` 不变，源码维护路径不受影响。托管块中“from `IDEV_STD_RELEASES_ROOT`”改为“from the releases root (`IDEV_STD_RELEASES_ROOT`, default `~/.idevstd/releases`)”。
- 验证: Go/Python 共用优先级用例表；exact root 与源码 checkout 用例不变；context budget 测试；golden 重录只含托管块文本差异；全量。
- 完成标准: 不设环境变量时直接运行 Locator 能找到 `~/.idevstd/releases` 下 pin 的 release。
- 依赖: A1、B0

### B2 capabilities 与 `core_min`

- 文件: `P/standards-catalog.json`、`P/schemas/`（catalog 与 rule-pack）、`L`（select 输出透传 capabilities）、`S`（`_read_rule_pack_dir`）、`PR`（`--pack` 校验）、`T/test_rule_packs.py`、`T/test_runtime_release_promotion.py`、`T/test_runtime_locator.py`
- 动作: catalog 增加 `capabilities`（DV-P3）；rule-pack 增加可选 `core_min`，核心低于它报 `RULE_PACK_CORE_TOO_OLD`。1.0.0 的 schema 拒绝未知字段，因此带 `core_min` 的包只能由 1.1.0 以上验证与加载；文档写明，Go 在选 validator 时取满足 `core_min` 且有 capability 的最高已安装核心。
- 验证: 用例：缺省、满足、不满足；select 输出含 capabilities。
- 完成标准: focused 通过。
- 依赖: B0

### B3 迁移目标模式（全量）

- 文件: `L`、`S`（`pin` 与 `init --rule-pack` 的 dispatch 豁免与 `_require_runtime_release`）、`T/test_runtime_locator.py`
- 动作: `L select --migration-target --release <ver> [--expected-revision <rev>]`：对目标执行完整 consumer 身份校验，不要求等于工作区 pin，输出中标明 `selection_source=migration-target`；只有 `pin` 与 `init` 接受该模式。`S` 中 `pin` 不进入按 pin 的 collection dispatch，而由执行它的 release 自行 `_require_runtime_release`。
- 验证: 用例：1.0.0 pin 工作区选择 1.1.0 目标成功；目标 dirty、attached、revision 不符均拒绝；普通 `load`/`resolve` 仍要求等于 pin；全量。
- 完成标准: focused 与全量通过。
- 依赖: B2

### B4 `init --rule-pack`

- 文件: `S`（init 解析与实现，约 :2600-2720、:2881-2902、:3093）、`T/test_resolver_core.py`、`T/test_rule_packs.py`
- 动作: init 接受 `--rule-pack <name>@<ver>`；有该参数时允许 `<name>:<profile>`，从已安装包读取 revision 写入 `rule_pack`；无该参数时包 Profile 仍报原错误。
- 验证: 用例：写 pin、未知包 Profile、包缺失、包 revision 与目录不符。
- 完成标准: focused 通过。
- 依赖: B3

### B5 `pin`（全量）

- 文件: `S`（新子命令）、`T/test_pin.py`（新）
- 动作: `standards.py pin --workspace <abs> [--release <ver> --expected-revision <rev>] [--profile …] [--rule-pack <name>@<ver>] [--apply]`：在已有 `standards.json` 上改写 `standards_release`/`standards_revision`/`profiles`/`rule_pack`，保留其他键与键序；写入格式与 `R:849-858` 相同（两空格、`ensure_ascii=False`、末尾换行）；以执行它的 release 的模板替换托管块（与 `R:874-877` 同一语义）；默认 preview 输出新旧对比与 `expected_revision`，`--apply` 需该 revision。`--profile` 语义：替换全部包 Profile，保留核心 Profile；只给核心 Profile 时替换核心 Profile。
- 验证: 用例：B0 的 1.0.0 工作区副本迁到 1.1.0、加包、换 Profile、revision 不符拒绝、托管块之外内容不变；与 adopt 等价测试（同一输入，`pin` 与 `R` adopt 的写入字节相同）；全量。
- 完成标准: 1.0.0 工作区副本 pin 后 `load` 成功。
- 依赖: B4

### B6 `pack-diff`

- 文件: `S`（新子命令）、`T/test_rule_packs.py`
- 动作: `standards.py pack-diff --from <pack-dir> --to <pack-dir>`，输出 JSON：`added`、`removed`、`changed`（规则 ID）、`profiles_changed`；只读 manifest 声明的文件。
- 验证: 用例覆盖三类差异与 Profile 变化。
- 完成标准: focused 通过。
- 依赖: B2

### C1 `internal/fetch` 与 `pack add/install`

- 文件: `internal/fetch/`（新）、`internal/cli/pack.go`（新）、`internal/cli/install.go`（抽出 staging clone 共用函数）、测试（`file://` 仓库）
- 动作: git 调用统一设 `GIT_TERMINAL_PROMPT=0`、`GIT_SSH_COMMAND` 追加 `-o BatchMode=yes`；`locks/<kind>-<name>.lock`；bare 镜像 `cache/{packs,core}/<name>.git`，已有所需 tag 不联网；staging 非 bare detached clone（`--no-hardlinks`，禁 `--shared`/`--reference`）；`pack add <url>`：ls-remote、取最高 semver tag 的 `rule-pack.json` 读 `name`、写配置，同名不同地址需 `--replace`；`pack install <name>[@<ver>]`：首次安装时创建 `releases/packs/<name>`（promotion 要求父目录存在）→ promotion preview/apply（validator 按 B2 规则选择）；同 revision 视为成功；不同 revision `IDEV_STD_PACK_TAG_MOVED`；tag 不存在 `IDEV_STD_PACK_TAG_MISSING`；拉取失败 `IDEV_STD_PACK_FETCH_FAILED`；来源未登记 `IDEV_STD_PACK_SOURCE_MISSING`。非内嵌核心安装（DV-P1）复用同一机制，来源 `core.source`。
- 验证: 用例覆盖上述错误码与 `next`、锁、离线命中缓存、git 环境变量断言。
- 完成标准: focused 与 `go test ./...` 通过。
- 依赖: A2、B2

### C2 `init` 编排（全量）

- 文件: `internal/cli/init.go`（新）、`internal/cli/commands.go`（`init` 从 `loaderCommands` 的零翻译转发改为编排，其余 Loader 命令不变）、测试
- 动作: 工作区默认当前目录并转绝对路径；目标 release = 已安装中具备 `init-rule-pack` capability 的最高版本，没有则离线安装内嵌核心（不改已有 stable）；含包 Profile 且缺包则 `pack install`（最新版）；以迁移目标模式调用目标 release 的 init preview（注入 `--workspace <abs> --release <ver> --releases-root <rr> --consumer-mode`，有包时 `--rule-pack`），打印摘要（release、Profile、包、将写入的文件）；有 `--yes` 或 TTY 确认后注入 `--apply --expected-revision <preview 值> --pin-current-revision`；非交互且无 `--yes` 时只输出 preview，退出码 0，`next` 为同一命令加 `--yes`。
- 验证: 用例：无核心、无包、stable 为 1.0.0 时仍选 1.1.0、已绑定（`INIT_TARGET_CONFLICT` 的 `next` 指向 `pack use`）、非交互；全量。
- 完成标准: 空 HOME 下 `setup` 之后一条 `init --yes` 完成绑定。
- 依赖: C1、B4

### C3 `pack use`、`pack update`、`upgrade`

- 文件: `internal/cli/pack.go`、`internal/cli/upgrade.go`（新）、测试
- 动作: 目标 release 取 `--to` 或已安装中具备 `pin` capability 的最高版本；没有则自动离线安装内嵌核心（不要求用户先跑 `upgrade`）。`pack use <name>:<profile>…`：缺包安装 → 目标 release 的 `pin` preview → 摘要 → 确认 → apply（替换包 Profile、保留核心 Profile）；`pack update [--to]`：安装目标包 → `pack-diff` 摘要 → 确认 → `pin`，无差异时报告已是最新；`upgrade [--to]`：内嵌或 `core.source` 版本 install → `pin --release`。三者非交互规则与 C2 相同。
- 验证: 用例：1.0.0 pin 工作区、`core_min` 不满足、无差异、非交互。
- 完成标准: focused 通过。
- 依赖: C2、B5、B6

### C4 `sync`

- 文件: `internal/cli/sync.go`（新）、`S`（`RULE_PACK_MISSING` 详情加提示）、测试
- 动作: 读当前工作区 pin；缺核心则安装（内嵌版本离线，否则走 `core.source`）；有包则 `pack install <name>@<ver>` 并核对 revision 等于 pin；`RULE_PACK_MISSING` 与核心缺失的 `next` 为 `idevstd sync`。
- 验证: 用例：全缺、只缺包、revision 不符、tag 已删。
- 完成标准: focused 通过。
- 依赖: C3

### C5 主机执行检测

- 文件: `internal/cli/hostexec.go`（新）、写入类命令接入、测试
- 动作: 写入类命令（install、pack install、init、pack use/update、upgrade、sync、setup）在写入前按 `R:414` `_probe_atomic_create` 的语义探测 releases root（在其下创建并原子重命名探测目录，结束即删）；不支持时报 `IDEV_STD_HOST_EXECUTION_REQUIRED`，`next` 为同一命令，路径按 `R:142-146` 的盘符规则换算为主机路径。
- 验证: 用例：探测失败模拟、换算后的命令文本。
- 完成标准: focused 通过。
- 依赖: C4

### C6 `check` 与 `setup`

- 文件: `internal/cli/check.go`、`internal/cli/setup.go`（新）、测试
- 动作: `check` 按设计“关键流程/check”逐项输出 `OK|WARN|FAIL` 与修复命令，FAIL 时退出非 0；`setup [--pack <url>] [--no-shims]`：建目录 → 内嵌离线 install（stable 不存在时写入）→ `pack add` → 用目标 release 的 `skill-shims` 装用户级 shim → `check`。
- 验证: 用例：空 HOME 全流程、Python 版本过低、git 缺失（模拟）、`--no-shims`。
- 完成标准: focused 与 `go test ./...` 通过。
- 依赖: C5

### D1 文档与 Skill

- 文件: `README.md`（快速开始改为 5 条命令）、`docs/runbook/install.md`（使用者与维护者路径分开、错误码表与计数）、`docs/architecture.md`、`P/skills/inhere-load-standards/SKILL.md` 与 `references/{workspace-init,runtime-consumer}.md`、`cmd/idevstd/VERSION`（0.4.0）、版本面登记
- 动作: 使用者路径与维护者路径分开写；Skill 写明 agent 执行写入类命令时先不带 `--yes` 取得 preview 摘要，交用户确认后再带 `--yes`；新增错误码与 `next` 表；`core_min` 仅 1.1.0 以上可用。
- 验证: `validate_project`；私有词扫描；Skill `quick_validate.py`。
- 完成标准: README 快速开始不出现 releases root、revision、promotion、staging token。
- 依赖: C6

### E1 端到端（主机）与全量

- 文件: `tmp/e4/e2e/`（不提交）、`tmp/e4/e2e/report.md`
- 动作: 容器内先跑全量。主机 gofer job（cwd 本仓库）：在 `tmp/e4/e2e/clone` 一次性 clone HEAD，设置私有词表变量后 `release_flow prepare --version 1.1.0 --apply --commit`，在该 clone 内打 `v1.1.0`，`scripts/build-idevstd.sh --host-only --skip-tests --bundle-tag v1.1.0`（Windows 用 `.ps1`）；准备 `file://` 包仓库与 1.0.0 工作区副本；以临时 HOME/USERPROFILE、清除 `IDEV_STD_*` 执行完成定义 2 的序列。脚本放 `tmp/e4/e2e/run.*`，job 前在回复中列出供用户审阅。
- 验证: 完成定义 1–3。
- 完成标准: 报告记入进度。
- 依赖: D1

### E2 不回退核对（主机，只读）

- 文件: `tmp/e4/compat/`（不提交）
- 动作: 主机 gofer job：保持现有 `IDEV_STD_RELEASES_ROOT`，对 6 个业务工作区分别用已安装的 idevstd 0.3.0 与 E1 构建的 0.4.0 执行 `which` 与 `resolve --response full --task explain,implement`，输出写 `tmp/e4/compat/`，比较 release、revision 与 `effective_rules`。
- 验证: 完成定义 4。
- 完成标准: 全部相同，记入进度。
- 依赖: E1

### F1–F5 发布与迁移（逐项授权，不在本计划批准范围）

| 步 | 动作 | 验收 |
|---|---|---|
| F1 | `release_flow prepare --version 1.1.0` + tag + 构建 idevstd 0.4.0 | 扫描无命中、全绿 |
| F2 | publish 1.1.0 + 中央仓库 adopt + refresh-cache（主机 hold job） | doctor PASS、shims VERIFIED |
| F3 | 主机与容器安装 idevstd 0.4.0 | `idevstd version`、`check` |
| F4 | 6 个业务工作区 `idevstd upgrade --yes`（hold job） | 快照规则 ID 不变 |
| F5 | 公开仓库 push 与 GitHub Release（随 E3 的 D2） | 用户批准 |

## 回滚与恢复

波次 A–E 全为本地提交，可 `git revert`；`tmp/e4/` 可直接删除。波次 F：工作区 `git revert` pin 提交；已安装的 release 与包目录不删除。恢复点：每个任务提交。

## 人工 Gate

1. 本计划批准：授权波次 A–E 的本地提交、`tmp/e4/` 下一次性操作与 E1/E2 的主机 job（写入仅 `tmp/e4/`）；确认 DV-P1、DV-P2、DV-P3。
2. 波次 F 每一步单独授权，按 AGENTS.md 与 gofer hold job 执行。

## 可追溯性

| 设计项 / 审核项 | 任务 | 验证 |
|---|---|---|
| G1 全局目录、E4R-7、E4-D8、Q4、E4PR-4 | A1、B1 | 优先级用例表 |
| G2 配置、E4R-12、E4-D7、Q3 | A1 | 配置用例 |
| E4R-2 stable、E4PR-12 | A2、C6 | install 用例、E1 |
| G8 validate_document | A3 | 映射用例 |
| E4R-11 core_min、E4PR-3 | B2、C1 | 用例 |
| E4-D2、E4R-3、E4R-4、E4PR-1、DV-P3 | B2、B3、B5、C3 | 1.0.0 副本迁移 |
| E4PR-2 测试 runtime | B0、E1 | helper 自测、主机 E2E |
| E4R-1 init 编排、G5、E4PR-7 | B4、C2 | 用例、E1 |
| CAP-02 写入格式、E4PR-8 | B5 | 与 adopt 等价测试 |
| G6 升级、E4R-13 | B6、C3 | 用例 |
| G4、E4R-5、E4R-6、E4R-9、E4R-14、E4-D3、DV-P1、E4PR-9 | C1 | 错误码与 `next` 用例 |
| E4-D4、Q1 sync | C4 | 用例、E1 |
| G9、E4R-10、E4PR-6 | C5 | 探测用例 |
| G3、G7、E4R-8、E4-D5、Q6 | C6 | 空 HOME 用例 |
| E4-D1 编排与校验分层 | C1–C6 | Go 不实现身份校验（审查） |
| E4-D6、Q2 不迁本机目录 | E2 | 不回退核对 |
| E4-D9 维护者路径、E4PR-14 Skill 确认 | D1 | 文档 |
| DV-P2 next 字段、E4PR-5 | A2 | JSON 断言 |
| E4PR-11 不回退 | E2 | 新旧对比 |
| E4PR-13 连带修改 | A2、B1、D1 | validate_project |
| Q5 二进制分发 | F3、F5 | 授权后执行 |

## 完成 Gate 与剩余工作

E2 满足完成定义 1–4 后，波次 A–E 完成并写完成总结（≤8 行）；波次 F 逐项授权。剩余：GitHub CI、包签名（deferred）。

## 进度

| 任务 | 提交 | 结果 |
|---|---|---|
| A0 | 基线 `db7ddf2` | 603 全绿，validate PASS，go vet/test 通过 |
| A1 | `213da1e`、`af493ad` | `~/.idevstd` 与结构化配置、旧位置只读并在首次写入时迁移、`IDEV_STD_CONFIG_INVALID`；全量 603 全绿 |
| A2 | `6723424` | 错误 JSON 增加 `next`（DV-P2）；install 只在 stable 缺失时写入；install.md 契约改动并入 D1 |
| A3 | `694702c`、golden `8de1c0d` | `idevstd script validate_document`；SKILL.md 改用 `idevstd script`，golden 仅 SKILL.md 哈希变化 |
| B0 | `66fc9f5`、`b69b37c` | 双 release（真实 v1.0.0 导出 + 1.1.0 声明 capabilities）与带 tag 的 file:// 包仓库；均通过 consumer doctor |
| B1 | `3e27400`、`c2fc7fb`、`cfb9a94` | Go/Python 共用 16 条优先级用例；偏差：Python 的内置默认目录仅在存在时生效，配置错误仍报 `STANDARDS_RELEASES_ROOT_MISSING` |
| B2 | `ea0d5a4` | schema capabilities、`core_min` 与 `RULE_PACK_CORE_TOO_OLD`；真实 catalog 在对应能力实现后再声明；全量 614 全绿（监督复跑） |
| B3 | `bf37cf1`、`91c6955` | Locator `--migration-target`（仅 pin/init，拒绝 trusted 与 exact root）；Locator 只校验版本与 revision，clean/detached/self-contained 由目标 Resolver 检查；普通 load/resolve 仍要求等于 pin（回归用例） |
| 测试隔离 | `5fbfd68` | `run_tests.py` 为每次运行隔离 `IDEV_STD_HOME`/`IDEV_STD_CONFIG` |
| B4 | `b119113`、`4a7a297` | `init --rule-pack`；包身份校验同 `_load_rule_pack` |
| B5 | `f5e6488`、`d53a790`、`ea723f2` | `pin`：无条件要求执行它的 release 为 clean/detached/self-contained；带 `--release` 须等于执行中的 release，apply 须带 expected revision；与 adopt 写入字节等价测试；只替换已有托管块 |
| B6 | `d22c792`、`7ce2ccb` | `pack-diff`（规范化内容哈希；包名不同报 `RULE_PACK_INVALID`）；catalog capabilities 四项齐全；全量 658 全绿（监督复跑） |
| C1 | `a48f0d6` | `internal/fetch`（非交互 git、镜像、锁、`--no-hardlinks` staging）；`pack add/install/list`；新增 `IDEV_STD_PACK_SOURCE_CONFLICT`；validator 只按 `core_min` 选 |
| C2 | `191756e`、`6fe6c98` | init 由 Go 编排；`init --migration-target` 强制 consumer 校验（加固，含反向用例）；preview 也带 `--pin-current-revision` 使摘要与写入一致；stdout 恒为一个 JSON，摘要在 stderr |
| C3 | `24fe78b` | `pack use`/`pack update`/`upgrade`；新增 `IDEV_STD_CORE_CAPABILITY_MISSING`、`IDEV_STD_PACK_NOT_PINNED`；全量 659 全绿（监督复跑）；监督决定：`pack use`/`pack update` 改为优先使用工作区当前 pin 的 release（已具备 `pin` 能力时不顺带升级核心），在 C4 批次修正 |
| C3 修正 | `7726b99` | `pack use`/`pack update` 优先用工作区当前 pin 的核心（已安装且具备 `pin` 能力时不升级核心）；否则取已安装中具备能力的最高版本或离线安装内嵌核心，stderr 写明“核心将从 X 升到 Y”；`upgrade` 不变 |
| C4 | `4dcd993` | `sync`：缺核心（内嵌离线，否则 `core.source`）与缺包按 pin 安装，安装来源的提交须等于 pin，否则新增 `IDEV_STD_REVISION_MISMATCH`；已就位的包用 `git rev-parse` 离线核对；Python 侧 `RULE_PACK_MISSING` 的 message 与详情带 `idevstd sync` |
| C5 | `3b9dbc0` | 写入类命令（install、pack install、init、pack use/update、upgrade、sync、setup）写 releases root 前做原子创建探测（`.probe-` 目录，Linux `renameat2(RENAME_NOREPLACE)`、Windows `MoveFileExW` 无替换标志），失败报 `IDEV_STD_HOST_EXECUTION_REQUIRED`，`next` 为同一命令并按 `/x/…`→`X:/…` 换算；只读命令不探测；新增该码 |
| C6 | `6696c8d` | `check`（OK/WARN/FAIL，JSON + 表，FAIL 退出 3，只读）与 `setup`（建目录、内嵌核心离线安装、登记包、对 universal/claude 做 `skill-shims` preview→install --apply、运行 check）；偏差：setup 本身即同意，shim 不再二次确认，shim 失败只警告 |
| D1 | `69f735d` | README 快速开始五条命令；install.md 分使用者/维护者并更新错误契约与 21 个码（有测试守住表格完整）；architecture、Skill 与 references、`VERSION` 0.4.0；SKILL.md 受 context budget 限制只加一行，细则在 references |
| E1 前置修正 | `c661e7c`、`866b84e` | 一次性 clone 中 `prepare 1.1.0` 首次失败：1.1.0 与 trusted launcher 等既有无关字面量冲突（测试示例版本改 9.1.0、文档去字面量、6 条无关字面量登记）；context budget 测量含检出路径（clone 更深多 34 字符），改为以 `<workspace>` 占位测量，上限不变；重演 prepare APPLIED，全量 659 全绿 |
| E1 修正 | `9b7b383`、`c1ef68d` | 首次主机 E1 发现：setup 在已绑定（pin 其他版本）目录下安装 user-scope shim 时被工作区 pin 拦下（`SESSION_FINGERPRINT_CHANGED`）；user-scope `skill-shims` 不做按 pin 的派发，Locator 新增仅限 `skill-shims` 的 `--user-scope`（不读工作区 pin，目标完整校验）；全量 662 全绿 |
| E1 | 主机 job `20261020-215135-ad9391f2` | 一次性 clone 构建 `idevstd 0.4.0 (50f2a14) embedded=1.1.0`，临时 HOME、无 `IDEV_STD_*`：setup（shim APPLIED）→ init 预览/`--yes` → load（hash、包规则下发）→ 包 v1.0.1 → `pack update`（核心不变、fingerprint 变化）→ 删 releases 后 load 提示 `idevstd sync` → sync → 1.0.0 工作区经 `core.source` sync、load、`pack use`（核心升 1.1.0、包已 pin）→ 不可达来源报 `IDEV_STD_PACK_FETCH_FAILED` 带 next → check；38/38 通过（前两次失败为脚本问题与上行 bug） |
| E2 | 主机 job `20261020-212536-8b29d7b7` | 6 个业务工作区 idevstd 0.3.0 与 0.4.0 的 `which`、`resolve --response full`（explain/implement）完全相同（release 1.0.0、revision、effective_rules） |
| F1 | `fc0a716`、`f1e6bd9`，tag `v1.1.0`（本地） | `prepare 1.1.0` APPLIED；纠正提交（用户批准）：版本面计数排除恰好等于 1.1.0 的模板版本面，仅改测试；构建 `idevstd 0.4.0 (f1e6bd9) embedded=1.1.0` 三平台 |
| F2 | 主机 job `20261020-231526-f277ff0f`、`7e5986d`、主机 job `20261021-001131-f33b7fad` | publish 1.1.0 APPLIED（doctor PASS）；中央仓库 adopt 1.1.0（probe BOUND、hash VERIFIED、doctor PASS）；refresh-cache APPLIED（Codex 经 release_flow 重新注册，shims claude/universal VERIFIED）；全量 662 全绿 |
| F3 | 主机 job `20261021-002211-30bdad1f` | 主机 `D:\env\bin\idevstd.exe` 与容器 `idevstd` 均为 0.4.0；旧 `idev-std` 未动 |
| F4 | 主机 job `20261021-002332-12069b4a` | 6 个业务工作区 `idevstd upgrade --yes` 1.0.0 → 1.1.0，各自提交仅含 `standards.json`、`CLAUDE.md`（托管块默认 releases root 一句）；explain/implement 规则 ID 前后相同 |

完成总结（波次 A–E）：

1. 使用者路径为 `setup`、`init`、`pack use`、`pack update`、`sync` 五条命令，不需要环境变量；默认目录 `~/.idevstd`。
2. Python Loader/Locator 新增 `pin`、`pack-diff`、`init --rule-pack`、迁移目标与 user-scope 选择、默认目录回落、`core_min`；身份校验未放宽。
3. idevstd 新增 fetch、pack、init 编排、upgrade、sync、check、setup、主机执行检测与错误 `next` 字段。
4. 一次性 clone 中 `prepare 1.1.0` 演练通过；发版前置修正已合入主仓库。
5. 完成定义 1–4 均满足：全量 662 全绿、validate PASS、go test 通过；E1 38/38；E2 6/6 相同。
6. 波次 F1–F4 已完成（见进度表）；未做（F5，逐项授权）：push、tag 推送与 GitHub Release、包仓库远端。
