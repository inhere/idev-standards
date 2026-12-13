# inhere-dev-standards（IDEV-STD）

IDEV-STD 是面向 AI 编码 Agent（Codex、Claude Code 等）的中央开发规范与加载工具。
它将公共规则、项目类型 Profile、规范解析器和低频长流程 Skill 集中维护，各工作区只
pin 一个已发布的 runtime release，避免每个工作区复制规则文件后逐渐漂移。

- 核心目标：让 Agent 遵守少量硬性规则与文档、实施流程规范，减少设计误差和实施偏离；
  不追求流程治理本身。
- 结构概览：[`docs/architecture.md`](docs/architecture.md)。
- 安装：[`docs/runbook/install.md`](docs/runbook/install.md)；发版：[`docs/runbook/release.md`](docs/runbook/release.md)。
- 领域规则（后端服务、数据库、中间件等）可放在外部规则包中按工作区 pin，核心只保留通用规则。
- 许可证：[MIT](LICENSE)。

`IDEV-STD` 是面向人的简称；Plugin 名、目录、schema URI、生成器标识和机器输出
统一使用 canonical 名称 `inhere-dev-standards`。

## 快速开始

使用者只需要下面几条命令（机器上有 `git` 与 Python 3.11 或更高版本，`idevstd` 已在 PATH 中）：

```bash
idevstd setup --pack <规则包 git 地址>      # 每台机器一次：建 ~/.idevstd、装内嵌核心与 skill shim、登记规则包
idevstd init --profile <包名>:<profile>      # 新工作区：绑定 Profile
idevstd pack use <包名>:<profile>            # 已绑定的工作区：加上规则包或换 Profile
idevstd pack update                          # 升级规则包：先看规则差异，确认后更新
idevstd sync                                 # 换机器后：按工作区的 pin 装齐所需版本
idevstd workspaces                           # 列出本机已登记的工作区及状态（OK/OUTDATED/...）与修复命令
idevstd upgrade --all                        # 预览全部已登记工作区的核心升级；加 --yes 执行
```

- 写入类命令先显示摘要；交互终端会询问确认，非交互环境不带 `--yes` 只预览，并在输出的 `next`
  里给出带 `--yes` 的同一命令。
- 出错时单行 JSON 里的 `next` 是唯一的恢复命令；`idevstd check` 逐项自检并给出修复命令。
- 不需要设置环境变量。构建、分发与发版等维护者流程见 [`docs/runbook/install.md`](docs/runbook/install.md)。

当前版本：

| 组件 | 版本 |
|---|---|
| Plugin | `1.6.0` |
| Standards | `2.0.0` |
| Catalog schema | `1` |

## 核心结构

```text
inhere-dev-standards/
├── .agents/plugins/marketplace.json       # repo-local Codex marketplace
├── plugins/inhere-dev-standards/
│   ├── .codex-plugin/plugin.json          # Plugin manifest
│   ├── standards-catalog.json             # 模块、Profile、Skill 和路由目录
│   ├── references/                        # 唯一规则真源和结构化治理证据
│   ├── schemas/                           # Catalog/Profile/Resolver 等 JSON schema
│   ├── skills/                            # 4 个场景化 Skill
│   ├── templates/                         # 工作区 Bootstrap 和 Docker 挂载模板
│   ├── scripts/                           # 项目验证、迁移和 evidence 工具
│   └── tests/                             # Resolver 集成 fixture
└── docs/                                  # 设计、计划、试点和独立审核历史
```

规则正文只能在 `plugins/inhere-dev-standards/references/` 中维护。Profile、模板、
README、工作区入口和生成文件不得复制规则正文成为第二真源。

## 开发、运行与发现三层隔离

IDEV-STD 使用三个职责互不替代的目录：

```text
source checkout（中央规范开发，可 dirty）
    -> 经显式验证与晋级
versioned releases collection/{standards_release}
    -> runtime release（detached、clean、自包含 .git，业务 Resolver 真源）
    -> Plugin/managed shim 中的固定 Locator 选择完整目标入口
Plugin discovery cache（只负责发现 Skill/Locator，不单独证明运行 revision）
```

- `source-checkout`：Git `HEAD` 附着在分支上，只用于中央规范维护和诊断；它可以
  在开发中 dirty，不会影响已晋级的 runtime release。
- `runtime-release`：Git `HEAD` detached，目录 clean，且 `.git` object database
  自包含；所有业务工作区均通过 consumer mode 使用它。
- `unavailable`：不能取得完整 Git provenance。已安装的 Plugin cache 即使能发现
  Skill，也不能单独充当业务 Resolver 的 revision 真源。

runtime release 晋级、User-scope collection root、Plugin/managed shim 刷新、fresh
Process、Resolver/conversation pickup 和业务工作区接入都是独立状态，相关生命周期动作
分别授权。普通中央源码编辑不会自动改变其中任何一层。

## 新工作区初始化

> 本节是维护者与诊断用的底层路径：不经 `idevstd`，直接调用 Resolver。使用者请看上面的“快速开始”。

### 1. 准备路径

要求：

- Python 3.11 或更高版本；
- 已晋级 runtime release 必须是带自包含 `.git` 的 clean、detached checkout；
- 目标工作区目录必须已经存在且使用绝对路径；
- 初始化会只读调用 Git 校验中央 provenance，但不会修改 Git 状态，也不会安装
  Plugin、push、部署或删除 legacy 文件。

PowerShell：

```powershell
$idevStdReleasesRoot = "C:\idev\releases"
$idevStdRelease = "<standards-release>"
$idevStdRepoRoot = Join-Path $idevStdReleasesRoot $idevStdRelease
$idevStdRoot = Join-Path $idevStdRepoRoot "plugins\inhere-dev-standards"
$resolver = Join-Path $idevStdRoot "skills\inhere-load-standards\scripts\standards.py"
$workspaceRoot = "C:\src\new-project"

New-Item -ItemType Directory -Force -Path $workspaceRoot
```

`$idevStdRoot` 指向 Plugin 根，而 `$idevStdRepoRoot` 指向包含自包含 `.git` 的
runtime release repository 根；两者不要混用，也不要把正在开发的 source checkout
作为业务消费根。

`standards.json` 只保存 `standards_release` 与可选 `standards_revision`，不保存物理
root。正常 consumer 由 `IDEV_STD_RELEASES_ROOT` 拼接
`{standards_release}/plugins/inhere-dev-standards`；`--standards-root` 与
`INHERE_DEV_STANDARDS_ROOT` 保持 exact Plugin root 语义，只用于中央维护、显式诊断、
单 release compatibility 或同 pin recovery。固定 Locator 选中目标后，所有 consumer
命令必须执行该 runtime release 自己的完整 Loader/Resolver/Trusted 入口。

### 2. 先预览

`init` 默认 dry-run，不写文件。collection 入口先输出独立 selection JSON，再输出目标
release 自己的 init preview；下面的 exact-root 形式保留为兼容/维护示例：

```powershell
python $resolver init `
  --workspace $workspaceRoot `
  --profile go-tools `
  --agent universal `
  --agent claude `
  --pin-current-revision `
  --consumer-mode `
  --standards-root $idevStdRoot
```

检查 JSON 返回中的：

- `status` 是否为 `PREVIEW`；
- `canonical_identity` 是否为 `inhere-dev-standards`；
- `profiles` 和 `agents` 是否符合目标项目；
- `actions`、`changed_paths` 和每个 payload SHA-256 是否符合预期。

### 3. 显式应用

确认预览后增加 `--apply`。collection apply 还必须原样带回 selection preview 的
`--expected-revision`；identity 在 target 启动或 workspace 写入前变化时返回零 actions：

```powershell
python $resolver init `
  --workspace $workspaceRoot `
  --profile go-tools `
  --agent universal `
  --agent claude `
  --pin-current-revision `
  --consumer-mode `
  --standards-root $idevStdRoot `
  --apply
```

不传 `--agent` 时默认同时初始化 Universal 和 Claude。`codex`、`kimi`、`pi`
均是 `universal` 的兼容 alias；同时传入 alias 和 `universal` 时只管理一个
`AGENTS.md`。成功后创建或维护：

| 文件 | 行为 |
|---|---|
| `standards.json` | 绑定 Profile、本地上下文和可选中央 revision pin |
| `workspace.md` | 缺失时创建中文骨架；已存在时原样保留 |
| `AGENTS.md` | 只创建或更新精确的 IDEV-STD 受管块 |
| `CLAUDE.md` | 只创建或更新精确的 IDEV-STD 受管块 |

受管块外的 BOM、CRLF 和用户字节保持不变。manifest 冲突、marker 缺失/重复、
未知 Profile、中央 dirty、revision 不可验证以及 symlink、junction、dangling link
或其他 reparse point 都会 fail closed。

## Universal Agent Adapter 与 Loader Shim

Codex、Kimi、Pi 以及其他支持 `AGENTS.md + .agents/skills` 的 Agent 共用
`universal` Adapter。Claude 继续使用专用 `CLAUDE.md`、`autonomous_resolver` 和
`trusted_launcher` 合同。Adapter 或品牌 alias 只影响入口诊断字段，不影响 Profile、
Rules、required Skills、exceptions 或 session fingerprint。

`.agents/skills` 只安装一个生成式 `inhere-load-standards` discovery shim；其他三个
Workflow Skills 仍由 Resolver 的 `required_skill_files` 显式返回。shim 不包含 Rules、
Workflow 正文、固定 revision 或物理 runtime 路径，也不能代替 clean runtime release。
其 exact-owned set 是 `SKILL.md + scripts/runtime_locator.py`；后者是 stdlib-only 的固定
Bootstrap Adapter，只选择目标完整入口，不实现 Rules/Profile/Resolver。
shim 使用独立的短 discovery description；安装前预算使用正式 `render_shim()` 输出，不以
模板字符数或 canonical Loader description 代替实际内容。

只读预览：

```powershell
python $resolver skill-shims preview `
  --scope workspace `
  --workspace $workspaceRoot `
  --standards-root $idevStdRoot

python $resolver skill-shims preview `
  --scope user `
  --standards-root $idevStdRoot
```

user scope 默认目标是解析后的绝对路径 `~/.agents/skills`。`install` 和 `uninstall`
没有 `--apply` 时也只返回预览；真实写入必须从 clean runtime release 运行并显式增加
`--apply`。安装器用 ownership manifest、内容 hash、原子写和 link/reparse/path 检查
fail closed；卸载只删除精确 owned 文件，不递归清空 `.agents/skills`。创建 runtime
release、真实全局安装、环境切换和 Plugin 刷新始终是相互独立的授权 Gate。

首次启用 collection 模式需要正式 Plugin/managed shim refresh 和读取 User env 的 fresh
Process。完成这次 Bootstrap 后，普通工作区 pin 变化会在下一次 `load` 重新选择，通常
不需要仅为 pin 变化重启 App；已经加载的 conversation/context 不会自动重载。

## SUPMODE 续跑 hook

Claude、Codex、suga 的续跑 Stop hook 用 `idevstd hooks install|check|uninstall` 管理，见 [install runbook](docs/runbook/install.md) 的「SUPMODE 续跑 hook」。

## 会话上下文效率

Plugin `0.6.0` 在不删减 Rules、local context、Workflow Skills 或结构化例外的前提下，
为同一 Resolution Snapshot 提供三种投影：`full` 保持旧调用方兼容，`agent` 返回带 hash
的完整资源 manifest，`verify` 返回阶段复核 receipt。同一 reuse domain 内的 task 变化
按 `kind + path + sha256` 补读差集；domain 变化或 Context Miss 必须重读全部资源。
`inputs_unchanged=true` 与 reminder IDs 都不能授权跳过正文。

Plugin `1.6.0` 新增发版脚本 `release_flow`（四阶段一键流程）、`idev-std config` 全局配置与 onboarding runbook；`idev-std` PATH 入口自 0.20.0 起提供，仍由 Locator 自动选择 bound runtime：
`load --delivery semantic` 是唯一交付模式：同一 Resolution Snapshot 交付短 receipt
（不超过 1,024 UTF-8 bytes）与单一 `payload.md`，状态为 `FULL|REUSED`；每个资源分节
带 kind、路径与 `sha256`，control-plane JSON 保留在 digest-bound machine manifest 中，
不要求 Agent 阅读。只有完整读取 payload 并核对 `payload_sha256` 后才能保存 resident
delivery identity，`REUSED` 重读 0 bytes，Context Miss、STALE 或不可信 resident 必须
回到 `FULL`。Doc Workflow 同时按严谨/发散模式和文档类型精确选择单一 owner reference
与恰好一个模板；Trusted Launcher 的 `full` evidence 路径保持兼容。source、tag、
runtime promotion、Adapter refresh后的fresh Process和workspace adoption仍是互相独立的证据层。

Plugin 根的 Bootstrap 是未来 init/render 输入。中央源码仓根 `AGENTS.md` 已在 current/
candidate 双 runtime 入口链通过后只更新受管块；`CLAUDE.md` 与业务工作区均未刷新。这不
表示已创建 tag/runtime release，或已完成安装、环境切换和业务 adoption。

## Profile

一个工作区通过 `standards.json.profiles` 选择所需规则组合：

| Profile | 适用范围 | 主要模块 |
|---|---|---|
| `ai-workspace` | 通用 AI 协作工作区 | documentation、development、ai-collaboration |
| `go-tools` | Go CLI/工具项目 | 继承 `ai-workspace`，增加 go |

领域规则（后端服务、数据库、中间件、部署等）由外部规则包提供：工作区在 `standards.json.rule_pack` pin 一个规则包，并用 `<包名>:<profile>` 引用包内 Profile。

多个 Profile 可重复传入：

```powershell
python $resolver init `
  --workspace $workspaceRoot `
  --profile ai-workspace `
  --profile go-tools `
  --consumer-mode `
  --standards-root $idevStdRoot
```

## 探测并加载有效规范

没有 `standards.json` 的普通目录不自动接入 IDEV-STD。先执行只读探测：

```powershell
python $resolver probe --workspace $workspaceRoot --standards-root $idevStdRoot
```

`UNBOUND/SKIP` 表示 IDEV-STD 不适用，不是门禁失败；`BOUND/RESOLVE` 才继续下述
严格解析。存在受管入口但 manifest 缺失时返回 `WORKSPACE_BINDING_BROKEN`。

工作区初始化后，根据任务分类解析本次真正需要加载的规则和 Skill：

```powershell
python $resolver resolve `
  --workspace $workspaceRoot `
  --task implement `
  --task test `
  --agent universal `
  --response agent `
  --consumer-mode `
  --standards-root $idevStdRoot
```

Agent 必须消费严格 JSON，按 `required_resources` 顺序核对 `sha256` 并读取本上下文中
尚未加载的资源，再应用 `effective_rule_overlays`。首次加载或 Context Miss 时完整读取
全部资源；同 `resource_reuse_domain_digest` 的任务变化只补读 resource hash 差集。

每个修改阶段前执行：

```powershell
python $resolver resolve `
  --workspace $workspaceRoot `
  --task implement `
  --task test `
  --agent universal `
  --response verify `
  --expected-fingerprint $sessionFingerprint `
  --expected-scope-digest $scopeDigest `
  --consumer-mode `
  --standards-root $idevStdRoot
```

Verification Receipt 只证明解析输入未变；它不能证明正文仍在当前上下文，也不能授权
跨新会话、handoff、摘要/压缩或 Agent 边界复用 Loaded Resource Set。

业务 consumer mode 对只读和修改任务都必须使用 clean、detached、可验证的 runtime
release，并在阶段边界重新核对 `session_fingerprint`。attached source checkout 返回
`STANDARDS_RELEASE_REQUIRED`；无 Git provenance 返回 `REVISION_UNAVAILABLE`；runtime
release 内容漂移返回 `STANDARDS_DIRTY`。非 consumer 的 source mode 只用于中央规范
维护/诊断，仍保留只读 dirty warning、修改型 dirty fail-closed 的既有行为。

支持的有限任务分类：

```text
explain, design, plan, implement, test, review, git,
database, deploy, hardware, handoff, unknown
```

## 场景化 Skills

长、低频且带模板的流程不放进核心规则正文，由 Catalog 按场景路由：

| Skill | 触发场景 | 内容 |
|---|---|---|
| `inhere-load-standards` | 初始化、进入工作区、规范解析、shim 或采用状态诊断 | probe、init、skill-shims、resolve、validate、render、audit、scan、diff、doctor、pickup-status |
| `inhere-doc-workflow` | 设计、计划、评审和 runbook | 严谨/发散声明、单类型资源路由、Review Loop、计划闭包、Gate 和模板 |
| `inhere-run-supmode` | 明确 Preparation 或 SUPMODE/受监督实施 | Readiness、preflight、Supervisor、分层验证、偏差/恢复和完成报告 |
| `inhere-create-handoff` | 暂停、换会话或交接 | 目标位置、脱敏清单和 handoff 模板 |

核心规则只保留路由说明；触发后必须完整读取 Resolver 返回的 Skill 和 reference，
不能仅依赖 Agent 自动发现。

## Resolver 命令

```text
probe     只读探测可选工作区绑定
init      安全预览或初始化工作区，默认不写入
skill-shims 预览、安装、验证或受控卸载 Universal Loader shim
resolve   解析工作区的有效规则、Skill 和 fingerprint
validate  校验中央 Catalog 或已绑定工作区
render    生成受管兼容规则文件
audit     审计 legacy 规则副本和引用
scan      只读扫描 allowlist 中的迁移源
diff      生成迁移差异报告
doctor    检查 Python、Plugin 根和 Catalog 健康状态
pickup-status 只读诊断 runtime release、active root、Plugin/shim、Process/conversation 分层采用状态
```

查看帮助：

```powershell
python $resolver --help
python $resolver init --help
python $resolver skill-shims --help
python $resolver resolve --help
python $resolver pickup-status --help
```

健康检查：

```powershell
python $resolver doctor --standards-root $idevStdRoot --consumer
```

## Docker 工作区

调用方使用两个宿主机变量：

```powershell
$env:IDEV_STD_RELEASES_ROOT = "C:\idev\releases"
$env:IDEV_WORKSPACE_ROOT = "C:\src\new-project"
```

| 变量 | 含义 |
|---|---|
| `IDEV_STD_RELEASES_ROOT` | 宿主机 versioned releases collection；每个 strict SemVer 子目录是 self-contained、clean、detached runtime repository |
| `IDEV_WORKSPACE_ROOT` | 宿主机目标工作区根 |
| `IDEV_STD_RELEASES_ROOT`（容器） | 固定为 `/opt/idev-std-releases`；由 `/opt/idev-std-bootstrap/runtime_locator.py` 选择目标完整入口 |
| `INHERE_DEV_STANDARDS_ROOT` | 仅保留单 release exact-root compatibility/recovery，不是正常 collection 路径 |

挂载片段见
[`plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml`](plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml)。
releases collection 在容器中必须整体只读挂载（每个 release 包括自包含 `.git`）；运行证据写到业务工作区自己的
`tmp/idev-std/`。模板不拉取镜像，也不规定调用方的 image、command、
凭据或业务环境。

## Plugin 与 marketplace

Plugin manifest：
[`plugins/inhere-dev-standards/.codex-plugin/plugin.json`](plugins/inhere-dev-standards/.codex-plugin/plugin.json)

repo-local marketplace：
[`/.agents/plugins/marketplace.json`](.agents/plugins/marketplace.json)

`init` 只初始化工作区文件，不负责晋级 runtime release，也不负责安装或重新安装
Plugin。runtime release 晋级是一项独立发布操作；Plugin 安装、缓存刷新、marketplace
注册和发布是另一组独立操作。二者都必须分别授权，Plugin discovery cache 不能替代
runtime release 的 Git provenance。

## 验证

项目合同验证：

```powershell
python plugins/inhere-dev-standards/scripts/validate_project.py --format json
```

完整测试（推荐）：

```bash
python3 scripts/run_tests.py              # 本地文件系统副本 + 按文件并行，约 30 秒
python3 scripts/run_tests.py -p resolver  # 只跑路径含 resolver 的测试文件
```

脚本把 HEAD 克隆到 `~/.cache/idev-std-tests/<repo>`（可用 `IDEV_TEST_SNAPSHOT_ROOT` 或 `--snapshot-dir` 改），
再套上工作区的未提交改动与未跟踪文件，按测试文件并行运行；共用 `tmp/_cache/<branch>/` 预算工作区的文件
在同一组串行。日志写入 `tmp/test-runs/<时间戳>/`。在 9p/drvfs 挂载（WSL2、挂载 Windows 盘的 dev 容器）上，
原地运行约 400 秒，副本运行约 30 秒。已在本地磁盘上时可加 `--in-place` 原地运行。

原地串行运行（等价但慢）：

```powershell
python -m unittest discover `
  -s plugins/inhere-dev-standards/scripts/tests `
  -p "test_*.py"
```

Resolver Profile 的 Docker parity 是显式 opt-in 测试，默认不会探测 Docker。
但 migration-retirement 测试包含 Linux create-only primitive 和 recovery matrix
容器用例；运行完整测试前应确保 Docker 与所需本地镜像可用，并留意这些用例可能
按 Docker 默认策略获取缺失镜像。每个 Skill 还应通过 skill-creator 的
`quick_validate.py`，整个 Plugin 应通过 plugin-creator 的 `validate_plugin.py`。

## 开发边界

- 仓库开发规则见 [`AGENTS.md`](AGENTS.md) 和 [`CLAUDE.md`](CLAUDE.md)。
- 公共规则只在 `references/rules-*.md` 修改。
- Profile 只组合模块，不复制规则正文。
- 生成兼容文件不是规范真源，不得反向覆盖中央规则。
- 临时报告和迁移候选写入仓库 `tmp/`，该目录不提交。
- 未获单独授权时不安装、不发布、不部署、不创建 remote、不 push。

## 许可证

[MIT](LICENSE)
