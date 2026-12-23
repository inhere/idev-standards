# inhere-dev-standards (IDEV-STD)

中文 · [English](README.en.md) · [更新日志](CHANGELOG.md)

[![CI](https://github.com/inhere/idev-standards/actions/workflows/ci.yml/badge.svg)](https://github.com/inhere/idev-standards/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/inhere/idev-standards)](https://github.com/inhere/idev-standards/releases)
[![Go 1.22+](https://img.shields.io/badge/Go-1.22+-00ADD8?logo=go&logoColor=white)](go.mod)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](docs/runbook/install.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

面向 AI 编码 Agent 的中央开发规范基础设施：单一真源管理规则与流程，语义 DELTA 加载省上下文，Go 单二进制直装 8 大 Agent 目录，声明式 `idevstd-check` 将规则变成可执行的 Lint 与 Git 门禁。

> `IDEV-STD` 是面向人的简称；Plugin 名、目录、schema URI 与机器输出统一使用 `inhere-dev-standards`。

## 核心亮点

- **规则单一真源与语义 DELTA 加载**：规范正文只在 `references/` 维护。`idevstd load --delivery semantic` 以短 receipt（≤ 1,024 UTF-8 bytes）与单一 `payload.md` 按 `FULL | REUSED | DELTA` 交付，校验 `payload_sha256` 与阶段 fingerprint Gate，显著降低多轮会话的上下文开销。
- **4 个场景化工作流 Skill（自动按需路由，无需手动 `/命令`）**：把长、低频且带模板与门禁的研发流程抽成独立 Skill——`inhere-load-standards`（绑定探测与加载诊断）、`inhere-doc-workflow`（前置澄清 Grill、设计/计划/评审/Runbook 与人工 Gate）、`inhere-run-supmode`（推荐干净上下文委派的受监督多阶段实施与完成前黑盒核对）、`inhere-create-handoff`（跨会话脱敏交接）；无需记住或手动输入 `/命令` 指定流程，Agent 根据当前任务自动加载对应规则与 Skill，告别“该选哪个命令”的选择困难。
- **单版本 Runtime + 8 大 Agent 原生直装**：本机只保留一份最新 `~/.idevstd/runtime/` 与规则包副本，Go 原生安装器把这 4 个自包含 Skill 物理同步到 `.agents`、`.claude`、`.codex`、`.cursor`、`.kimi-code`、`.suga`、`.pi`、`.gemini` 的 `skills/` 目录，并用 `.idevstd-skills.json` 校验文件 `sha256`。
- **规则即 Lint 与自动门禁**：通过 `idevstd-check` JSON 块声明式执行规则检查，内置 Go 结构规则（`GR104` / `GR107` / `GR109`）、`SR1206` Commit 风格、`SR1103` 文档结构与 `SR1301` 高置信私钥/密钥扫描，配合 `idevstd hooks --git` 自动接入 `pre-commit` / `commit-msg`。
- **外部规则包（轻量核心）**：核心仓库只保留通用规范；领域/团队规则放在独立 Git 仓库中，按 `<pack>:<profile>` 组合使用，并通过 `core_min` 声明最低核心版本。

## 与社区同类工作流的定位对比

IDEV-STD 不是另一个单一的 Prompt 模板集合，而是底层规范与约束基础设施；它吸收了前置澄清（Grill）、干净上下文委派和完成前黑盒核对等实践，既可独立使用，也可与外部编排器（如 `gofer`）配合。

> **使用方式上的最大差异**：同类流程大多依赖用户手动输入 `/command`（如 `/opsx:...`、`/gsd:...`、`/grill-me` 等）来逐阶段切换；IDEV-STD 绑定工作区后由 Agent 根据任务规模与场景**自动探测、加载规则并路由对应 Skill**（小改直达、复杂任务自动走设计/计划/Gate），用户只需自然对话，避免记住一堆斜杠命令与选择困难。

| 方案 | 核心侧重 | 与 IDEV-STD 的关系 |
|---|---|---|
| **OpenSpec** | 规范驱动的变更提案、delta spec 与任务归档 | 聚焦“单个变更的 spec 生命周期”；IDEV-STD 聚焦跨仓库规则真源、多 Agent 分发、语义加载与可执行的 Lint 门禁，可互补使用 |
| **Superpowers** | 技能化研发方法论（TDD、头脑风暴、子 Agent 协作） | 方法论丰富但偏 Prompt 约定；IDEV-STD 吸收了干净上下文委派与完成前黑盒核对，并用 fingerprint Gate、schema 与 `idevstd lint` 固化硬约束 |
| **GSD** | 面向单项目的阶段规划与上下文工程编排 | 偏轻量流程编排；IDEV-STD 偏团队/多仓规范治理、规则包组合与跨 Agent 同步，也可接入外部编排器 |
| **grill-me** | 设计前通过连续追问澄清模糊需求与边界 | IDEV-STD 在 `inhere-doc-workflow` 中内建可选的前置澄清（Pre-design Grill），收敛决策后再进入设计与计划文档 |
| **IDEV-STD** | 规则单一真源 + 语义加载器 + 声明式 Lint + 门禁约束 + 多 Agent 分发 | 作为 AI 编码协作的底层规范基础设施自动按场景触发，无需手动 `/命令` 指定，持续约束设计误差与实施偏离 |

## 安装与 3 分钟快速开始

前置要求：`git`、`Python 3.11+`。

### 方式 1：下载预编译 Release（推荐，内嵌 runtime）

从 [GitHub Releases](https://github.com/inhere/idev-standards/releases) 下载对应平台归档（`linux/amd64`、`linux/arm64`、`darwin/amd64`、`darwin/arm64`、`windows/amd64`），或使用 [eget](https://github.com/inherelab/eget)：

```bash
eget i --add inhere/idev-standards
```

手动下载后校验 `checksums.txt`（Unix 为 `.tar.gz`，Windows 为 `.zip`）：

```bash
# Linux / macOS 示例（替换 <version>、<os>、<arch>）
sha256sum -c checksums.txt --ignore-missing
tar -xzf idevstd-<version>-<os>-<arch>.tar.gz
install -m 0755 idevstd ~/.local/bin/idevstd
```

```powershell
# Windows 示例（核对哈希后解压到 PATH 中的工具目录）
Get-FileHash idevstd-<version>-windows-amd64.zip -Algorithm SHA256
Expand-Archive idevstd-<version>-windows-amd64.zip -DestinationPath <bin-dir>
```

### 方式 2：从源码构建（内嵌 runtime）

需要 Go 1.22+。构建脚本会将指定 tag 对应的核心打包进 `idevstd`：

```bash
# Linux / macOS（只构建当前宿主平台）
bash scripts/build-idevstd.sh --bundle-tag v2.0.0 --host-only
```

```powershell
# Windows
scripts\build-idevstd.ps1 -BundleTag v2.0.0 -HostOnly
```

产物位于 `tmp/idev-std/dist/host/`。去掉 `--host-only` / `-HostOnly` 可交叉构建全部 5 个平台；加 `--archive` / `-Archive` 会同时在 `tmp/idev-std/release/` 生成归档与 `checksums.txt`。

### 方式 3：`go install`（仅路由壳）

```bash
go install github.com/inhere/idev-standards/cmd/idevstd@latest
```

> 注意：`go install` 编译的二进制**不含**内嵌 runtime（`idevstd version` 显示 `embedded=none`），需配合 `idevstd install --from <repo-dir>` 使用；日常使用建议直接下载 Release 预编译包。

### 4 步上手

> **偷懒推荐**：装好 `idevstd` 后，也可以直接让你的 AI Agent 自己完成初始化与工作区配置（例如直接说「帮我初始化并配置好 `idevstd`」），无需手动逐条执行下面命令。

```bash
# 1. 每台机器一次：初始化 ~/.idevstd、安装内嵌 runtime、直装 4 个 Skill（可选 --pack 登记规则包）
idevstd setup
# 如需同时登记外部规则包：
# idevstd setup --pack <规则包 git 地址>

# 2. 在目标工作区绑定 Profile（默认先预览；加 --yes 直接写入无版本 pin 的 standards.json）
cd <workspace>
idevstd init --profile go-tools --yes

# 3. 语义化加载规范上下文（返回短 receipt + payload.md，状态为 FULL|REUSED|DELTA）
idevstd load --workspace . --task implement --agent claude --consumer-mode --delivery semantic

# 4. 执行规则 Lint 与环境自检
idevstd lint --all --workspace .
idevstd check --workspace .
```

出错时单行 JSON 输出中的 `next` 是唯一推荐恢复命令。完整安装与排障见 [`docs/runbook/install.md`](docs/runbook/install.md)。

## 架构与运行模型

```text
~/.idevstd/                         # 可通过 IDEV_STD_HOME 覆盖
├── config.json                     # runtime_root、python、core.source、packs.<name>.source、skills.targets
├── runtime/                        # 单一最新核心副本（含 plugins/inhere-dev-standards/），更新时原子替换
├── packs/<name>/                   # 每个外部规则包的单一最新副本
├── cache/                          # bare 镜像，仅在从 Git 源更新时使用
└── locks/                          # 更新串行锁

idevstd（PATH 固定入口，Go，零外部依赖）
├── 管理 ~/.idevstd/runtime/ 与 ~/.idevstd/packs/<name>/
├── 原生同步 4 个自包含 Skill ──► ~/.agents/skills、~/.claude/skills、~/.codex/skills
│                                 + 已存在的 .cursor / .kimi-code / .suga / .pi / .gemini skills 目录
└── 直接派发 ──────────────────► runtime/plugins/inhere-dev-standards/
                                 standards.py / rule_lint.py / scripts/*
```

- **默认安装策略**：`agents`（别名 `universal`）、`claude`、`codex` 为默认必选目标；`cursor`（`.cursor/skills`）、`kimi`（`.kimi-code/skills`）、`suga`（`.suga/skills`）、`pi`（`.pi/skills`）、`gemini`（`.gemini/skills`）仅在对应目录已存在时自动纳入。可通过 `config.json` 的 `skills.targets` 或 `--agent` / `--target` 显式指定。
- **所有权保护**：安装器排除 `scripts/` 与 `__pycache__/`，用 `.idevstd-skills.json` 记录受管文件与 `sha256`；不触碰用户自己的 Skill，遇到未受管的同名 `inhere-*` 目录默认报错（`--force` 接管），路径含 symlink / reparse point 时 fail closed。
- **路径优先级**：
  - Runtime 根：`--runtime-root` > `IDEV_STD_RUNTIME_ROOT` > `config.json` 的 `runtime_root` > `$IDEV_STD_HOME/runtime`
  - Packs 根：`IDEV_STD_PACKS_ROOT` > `$IDEV_STD_HOME/packs`
  - 配置键（严格校验未知键）：`runtime_root`、`python`、`core.source`、`packs.<name>.source`、`skills.targets`、`skip_env_vars`
  - 委派任务跳过加载：设置 `IDEV_STD_SKIP=1` 或在全局配置登记 `skip_env_vars`（如 `idevstd config set skip_env_vars=WORKER_JOB_ID`）时，`load` / `resolve` / `probe` 直接返回 `status: "SKIPPED"`（退出 0）；`IDEV_STD_SKIP=0` 可覆盖强制加载，`lint` / `check` / `script` 不受影响。
- **工作区只声明意图**：`init` 创建或更新 `standards.json`、`workspace.md` 以及 `AGENTS.md` / `CLAUDE.md` 中精确的 IDEV-STD 受管块，受管块外字节保持不变。

### 4 个场景化 Skills

| Skill | 触发场景 | 核心职责 |
|---|---|---|
| `inhere-load-standards` | 进入工作区、初始化、规范解析与诊断 | `probe`、`init`、`load --delivery semantic`、`resolve --response verify`、`doctor` |
| `inhere-doc-workflow` | 创建或修订 design / plan / review / runbook | 可选前置澄清（Pre-design Grill）、单类型合同与精简模板、Review Loop、人工计划 Gate 与 `validate_document` |
| `inhere-run-supmode` | 明确授权的多阶段计划监督执行 | 推荐 `SUPERVISED_DELEGATION` 干净上下文委派主路径（可选 `DIRECT_CONTINUOUS` + 续跑 hook）、`validate_preflight`、偏差日志、完成前黑盒核对与完成报告 |
| `inhere-create-handoff` | 暂停、换会话或交接 | 脱敏清单、目标位置路由与精简 handoff 模板 |

### 声明式 `idevstd-check` 规则示例

规则正文可直接内嵌机器可执行的 `idevstd-check` JSON 块，由 `idevstd lint` 执行（退出码：`0` 通过、`1` 存在 error、`2` 配置/工具错误）：

```json idevstd-check
{
  "kind": "commit_message",
  "params": { "regex": "^[a-z]+(\\([^)]+\\))?!?: \\S" },
  "level": "error",
  "fix": "首行改为 type(scope): 说明",
  "examples": {
    "fail": [{ "message": "update stuff" }],
    "pass": [{ "message": "feat(x): add y" }]
  }
}
```

内置检查覆盖 Go 结构规则（`GR104` / `GR107` / `GR109`）、`SR1206` Commit 风格、`SR1103` 文档结构以及 `SR1301` 高置信私钥/密钥拦截（排除测试、`testdata`、`docs/` 与 Markdown 文件）。工作区也可通过 `standards.json` 的 `local_rules` 添加本地 `LR` 规则，并用 `idevstd hooks install --git` 安装 `pre-commit` / `commit-msg` 钩子。

### 外部规则包

领域规则（后端服务、数据库、中间件等）放在独立 Git 仓库，核心保持精简：

```text
<rule-pack-repo>/
├── rule-pack.json              # name、version、可选 core_min、modules、profiles
├── references/rules-*.md       # 规则正文（ID 不与核心冲突）
└── references/profile-*.json   # 继承核心 Profile，组合包内模块
```

```bash
idevstd pack add <规则包 git 地址>
idevstd pack use <pack>:<profile> --yes
```

## 当前版本

| 组件 | 版本 |
|---|---|
| Plugin | `2.1.1` |
| Standards | `2.1.1` |
| Catalog schema | `1` |

## 常用命令速查

| 命令 | 说明 |
|---|---|
| `idevstd setup [--pack <url>] [--agent <list>] [--no-skills]` | 首次初始化 `~/.idevstd`、安装内嵌 runtime、可选规则包与 Skills |
| `idevstd update [--core-only\|--packs-only\|--skills-only]` | 一站式更新 runtime、已登记规则包与全部 Agent Skills |
| `idevstd install [--from <repo-dir>] [--runtime-root <dir>]` | 从内嵌 bundle 或本地仓库 HEAD 原子替换 runtime |
| `idevstd skills install\|sync\|verify\|uninstall [--agent <list>] [--target <dir>] [--force]` | 管理 4 个自包含 Skill 的落盘、哈希校验与卸载 |
| `idevstd pack add <url> \| install <name> \| update [name] \| list \| use <name>:<profile>...` | 管理外部规则包并切换工作区 Profile |
| `idevstd init --profile <p>... [--workspace <dir>] [--agent <a>] [--rule-pack <name>] [--yes]` | 初始化工作区 `standards.json`、入口受管块与 `workspace.md` |
| `idevstd probe \| load \| resolve \| validate \| render \| audit \| doctor` | 直接转发给 runtime 的 `standards.py` |
| `idevstd lint [args...]` | 运行规则 Lint（如 `--all`、`--staged`、`--self-test`、`--list`） |
| `idevstd script <name> [args...]` | 运行白名单内的 tracked 脚本（如 `validate_document`、`release_flow`） |
| `idevstd hooks install\|check\|uninstall --agent claude\|codex\|suga \| --git` | 管理 SUPMODE 续跑 Stop hook 或 Git lint hooks |
| `idevstd config set KEY=VALUE \| get KEY \| unset KEY \| list \| path` | 管理 `~/.idevstd/config.json` 全局配置 |
| `idevstd check [--workspace <dir>]` | 只读自检（`OK` / `WARN` / `FAIL`，FAIL 退出码 `3`） |
| `idevstd which` / `idevstd version` | 查看路由计划 JSON / 二进制与内嵌 runtime 版本 |

支持的任务分类（`--task`）：`explain`、`diagnose`、`bugfix`、`design`、`plan`、`implement`、`test`、`review`、`git`、`database`、`deploy`、`hardware`、`handoff`、`unknown`。

## 本地验证

```bash
# Go CLI 静态检查与单元测试
go vet ./cmd/... ./internal/...
go test ./cmd/... ./internal/...

# 项目契约验证
python plugins/inhere-dev-standards/scripts/validate_project.py --format json

# Python 全量测试（自动使用本地快照并行运行；已在本地磁盘可加 --in-place）
python scripts/run_tests.py

# 规则 Lint 自测与全仓检查
python plugins/inhere-dev-standards/scripts/rule_lint.py --self-test
python plugins/inhere-dev-standards/scripts/rule_lint.py --all --workspace .
```

## Docker 只读挂载

在容器镜像中放入 `idevstd` 二进制，并将宿主机 `~/.idevstd/runtime`（可选 `~/.idevstd/packs`）**只读挂载**到容器：

```text
IDEV_STD_RUNTIME_ROOT=/opt/idev-std/runtime
IDEV_STD_PACKS_ROOT=/opt/idev-std/packs
```

挂载片段见 [`plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml`](plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml)。更新 runtime、规则包与 Agent Skills 一律在宿主机执行。

## 仓库结构

```text
.
├── .github/                              # CI（Ubuntu/Windows）、Release（5 平台归档）与模板
├── .agents/plugins/marketplace.json      # repo-local Codex marketplace
├── cmd/idevstd/                          # Go CLI 入口与 VERSION
├── internal/                             # CLI、路由、拉取与内嵌 bundle 实现
├── plugins/inhere-dev-standards/
│   ├── .codex-plugin/plugin.json         # Plugin manifest
│   ├── standards-catalog.json            # 模块、Profile、Skill 与路由目录
│   ├── references/                       # 唯一规则正文真源与内置 Profile
│   ├── schemas/                          # JSON Schema 契约
│   ├── skills/                           # 4 个自包含 Skill
│   ├── templates/                        # Bootstrap 与 Docker 模板
│   └── scripts/                          # Resolver、Lint、验证与发版脚本
├── scripts/                              # build-idevstd.{sh,ps1} 与并行测试运行器
└── docs/                                 # 架构、设计、计划与 Runbook
```

## 文档导航

- 架构概览：[`docs/architecture.md`](docs/architecture.md)
- 安装与使用 Runbook：[`docs/runbook/install.md`](docs/runbook/install.md)
- 发版 Runbook：[`docs/runbook/release.md`](docs/runbook/release.md)
- 更新日志：[`CHANGELOG.md`](CHANGELOG.md)
- 仓库开发规范：[`AGENTS.md`](AGENTS.md) / [`CLAUDE.md`](CLAUDE.md)
- Plugin manifest：[`plugins/inhere-dev-standards/.codex-plugin/plugin.json`](plugins/inhere-dev-standards/.codex-plugin/plugin.json)
- repo-local marketplace：[`.agents/plugins/marketplace.json`](.agents/plugins/marketplace.json)

## 许可证

[MIT](LICENSE)
