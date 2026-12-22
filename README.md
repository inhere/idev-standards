# inhere-dev-standards（IDEV-STD）

IDEV-STD 是面向 AI 编码 Agent（Codex、Claude Code 等）的中央开发规范与加载工具。
它将公共规则、项目类型 Profile、规范解析器和低频长流程 Skill 集中维护；每台机器只保留
一份最新的本机 runtime 与规则包，并把全部最新 Skill 直接安装到各 Agent 的 skills 目录，
业务工作区只需声明自己使用哪些 Profile，不再 pin 版本。

- 核心目标：让 Agent 遵守少量硬性规则与文档、实施流程规范，减少设计误差和实施偏离；
  不追求流程治理本身。
- 结构概览：[`docs/architecture.md`](docs/architecture.md)。
- 安装：[`docs/runbook/install.md`](docs/runbook/install.md)；发版：[`docs/runbook/release.md`](docs/runbook/release.md)。
- 领域规则（后端服务、数据库、中间件等）可放在外部规则包中按工作区选用，核心只保留通用规则。
- 许可证：[MIT](LICENSE)。

`IDEV-STD` 是面向人的简称；Plugin 名、目录、schema URI、生成器标识和机器输出
统一使用 canonical 名称 `inhere-dev-standards`。

## 快速开始

使用者只需要下面几条命令（机器上有 `git` 与 Python 3.11 或更高版本，`idevstd` 已在 PATH 中）：

```bash
idevstd setup --pack <规则包 git 地址>      # 每台机器一次：建 ~/.idevstd、装内嵌 runtime、登记规则包、直装 4 个 Skill
idevstd init --profile <包名>:<profile>      # 新工作区：绑定 Profile，写入无版本 pin 的 standards.json
idevstd pack use <包名>:<profile>            # 已绑定的工作区：加规则包或换 Profile
idevstd update                               # 本机一站式更新：runtime + 已登记规则包 + 全部 Agent Skills
idevstd skills verify                        # 核对各 Agent 目录的 Skill 与当前 runtime 一致
idevstd check                                # 逐项自检（idevstd/git/python/runtime/packs/skills/工作区）
```

- 出错时单行 JSON 里的 `next` 是唯一的恢复命令；`idevstd check` 逐项自检并给出修复命令。
- 不需要设置环境变量；常用覆盖变量有 `IDEV_STD_HOME`、`IDEV_STD_RUNTIME_ROOT`、
  `IDEV_STD_PACKS_ROOT`、`IDEV_STD_PYTHON`、`IDEV_STD_CONFIG` 与 `IDEV_STD_TRACE=1`。
- 构建、分发与发版等维护者流程见 [`docs/runbook/install.md`](docs/runbook/install.md)。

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
│   ├── standards-catalog.json             # 模块、Profile、Skill 和路由目录（skills 是全量安装真源）
│   ├── references/                        # 唯一规则真源和结构化治理证据
│   ├── schemas/                           # Catalog/Profile/Resolver 等 JSON schema
│   ├── skills/                            # 4 个自包含 Skill
│   ├── templates/                         # 工作区 Bootstrap 和 Docker 挂载模板
│   ├── scripts/                           # 项目验证、发版与 evidence 工具
│   └── tests/                             # Resolver 集成 fixture
└── docs/                                  # 设计、计划、试点和独立审核历史
```

规则正文只能在 `plugins/inhere-dev-standards/references/` 中维护。Profile、模板、
README、工作区入口和生成文件不得复制规则正文成为第二真源。

## 运行模型

本机只保留一份最新 runtime 与每个规则包一份最新副本：

```text
~/.idevstd/                       # IDEV_STD_HOME 可覆盖
  config.json                     # runtime_root、python、core.source、packs.<name>.source、skills.targets
  runtime/                        # 单一最新核心（含 plugins/inhere-dev-standards/），更新时整体原子替换
  packs/<name>/                   # 每个规则包单一最新副本
  cache/                          # core.git 与 packs/<name>.git 的 bare 镜像，仅在从 Git 源更新时使用
  locks/                          # 更新串行锁

idevstd（PATH 固定入口，Go）
  ├── 管理 ~/.idevstd/runtime/ 与 ~/.idevstd/packs/<name>/
  ├── 原生同步 4 个自包含 Skill ──► ~/.agents/skills、~/.claude/skills、~/.codex/skills
  │                                  + 已存在/已配置的其他 Agent skills 目录
  └── 直接派发（无 Locator 二次启动）──► runtime/plugins/inhere-dev-standards/
                                         standards.py、rule_lint.py、scripts/*
```

- 数据单真源：规则、Schema、Python 脚本只保存在 `~/.idevstd/runtime/`，不复制进 Agent 目录。
- Skill 自包含发现：4 个 Skill 的说明、参考文档、模板与路由表物理复制到各 Agent 目录
  （复制时排除 `scripts/` 与 `__pycache__/`），Agent 零跳转直接发现和阅读；需要执行脚本的
  动作统一走 `idevstd load` / `idevstd script <name>`。
- 工作区只声明意图：`standards.json` 只声明 `profiles`、`rule_pack`（包名）、
  `local_context`、`local_rules`、`path_placeholders`、`exceptions`，不记录版本号或 revision。

路径解析优先级：

- Runtime 根：`--runtime-root` > `IDEV_STD_RUNTIME_ROOT` > `config.json` 的 `runtime_root` > `$IDEV_STD_HOME/runtime`。
- Packs 根：`IDEV_STD_PACKS_ROOT` > `$IDEV_STD_HOME/packs`。
- 全局目录：`IDEV_STD_HOME` > `~/.idevstd`（Windows 为 `%USERPROFILE%\.idevstd`）。

### 全量 Skill 安装

`idevstd skills install|sync|verify|uninstall` 管理 4 个 Skill 在各 Agent 目录中的落盘：

| Agent 名称 | 默认目录（相对 `$HOME`） | 默认行为 |
|---|---|---|
| `agents`（别名 `universal`） | `.agents/skills` | 必选默认目标 |
| `claude` | `.claude/skills` | 必选默认目标 |
| `codex` | `.codex/skills` | 必选默认目标 |
| `cursor` | `.cursor/skills` | 仅当该 Agent 目录已存在时纳入 |
| `kimi` | `.kimi-code/skills` | 仅当该 Agent 目录已存在时纳入 |
| `suga` | `.suga/skills` | 仅当该 Agent 目录已存在时纳入 |
| `pi` / `gemini` | `.pi/skills` / `.gemini/skills` | 仅当该 Agent 目录已存在时纳入 |

- 每个目标目录由 `.idevstd-skills.json` 记录受管 Skill、文件路径与 `sha256`；安装器不触碰清单外的用户 Skill。
- 目标目录内已存在未受管的同名 `inhere-*` 目录时默认报 `IDEV_STD_SKILL_INSTALL_CONFLICT`，
  需要 `--force` 才会接管；旧版 1.x `.inhere-dev-standards-loader.json` shim 会被自动识别、清理并平滑迁移。
- 用 `config.json` 的 `skills.targets` 或命令行 `--agent <列表>` / `--target <绝对目录>` 显式覆盖目标列表。
- 拒绝根目录、`$HOME` 本身作为 target；目标路径含 symlink/reparse point 时 fail closed。

## 工作区初始化与加载

新工作区：

```bash
idevstd init --profile go-tools --profile inhere:go-tools
```

`init` 默认先预览，交互终端会询问确认，非交互环境不带 `--yes` 只预览并在输出的 `next` 里给出
带 `--yes` 的同一命令。写入 `standards.json` 的形态：

```json
{
  "$schema": "inhere-dev-standards://workspace-manifest/v1",
  "profiles": ["go-tools", "inhere:go-tools"],
  "rule_pack": "inhere",
  "local_context": ["workspace.md"],
  "exceptions": []
}
```

`init` 还会创建或维护工作区入口：

| 文件 | 行为 |
|---|---|
| `standards.json` | 绑定 Profile、规则包名、本地上下文与 exceptions |
| `workspace.md` | 缺失时创建中文骨架；已存在时原样保留 |
| `AGENTS.md` | 只创建或更新精确的 IDEV-STD 受管块（Universal/Codex/Kimi/Pi 等） |
| `CLAUDE.md` | 只创建或更新精确的 IDEV-STD 受管块（Claude） |

受管块外的 BOM、CRLF 和用户字节保持不变。manifest 冲突、marker 缺失或重复、未知 Profile、
symlink/junction/reparse point 都会 fail closed。

加载与复核统一走 `idevstd`：

```bash
idevstd probe   --workspace <ws>                                  # 只读探测绑定（BOUND/UNBOUND）
idevstd load    --workspace <ws> --task explain --agent claude --consumer-mode --delivery semantic
idevstd resolve --workspace <ws> --task implement --agent claude --response verify --expected-fingerprint <fp> --expected-scope-digest <digest> --consumer-mode
idevstd lint    --all --workspace <ws>                            # 规则 lint（exit 0 clean / 1 errors / 2 tool error）
```

`load --delivery semantic` 是唯一交付模式：同一 Resolution Snapshot 交付短 receipt（不超过
1,024 UTF-8 bytes）与单一 `payload.md`，状态为 `FULL|REUSED|DELTA`；每个资源分节带 kind、路径
与 `sha256`，control-plane JSON 保留在 digest-bound machine manifest 中，不要求 Agent 阅读。
只有完整读取 payload 并核对 `payload_sha256` 后才能保存 resident delivery identity，`REUSED`
重读 0 bytes，Context Miss、STALE 或不可信 resident 必须回到 `FULL`。每个修改阶段前用
`resolve --response verify` 复核 fingerprint 与 scope digest；Verification Receipt 只证明解析
输入未变，不能证明正文仍在当前上下文。business consumer mode 使用 `~/.idevstd/runtime/` 的
clean 副本，源 checkout 的 dirty 改动不作为消费来源。

`idevstd` 的常驻子命令集：

```text
setup   update   install   skills   pack   init   check   hooks   config   which   version   lint   script
probe   resolve  load   validate   render   audit   doctor
```

## 外部规则包

领域规则（后端服务、数据库、中间件、部署等）不进入核心，可放在独立的规则包仓库：

```text
<rule-pack-repo>/
  rule-pack.json            # name、version、可选 core_min、modules、profiles
  references/rules-*.md     # 包规则，规则 ID 与核心不冲突
  references/profile-*.json # 只能继承核心 Profile、只能列包内模块
```

- 来源：使用者把包仓库地址登记在全局配置（`packs.<name>.source`，包名取自 `rule-pack.json`），
  不写进工作区；`idevstd pack add` 校验并登记来源，`idevstd pack install <name>` / `pack update [name]`
  拉取最高 SemVer tag 的干净 detached checkout 到 `~/.idevstd/packs/<name>/`（单版本、整体原子替换）。
- 使用：工作区 `standards.json` 的 `rule_pack` 写包名字符串，Profile 写成 `<包名>:<profile>`；
  用 `idevstd init` 或 `idevstd pack use` 写入。
- `rule-pack.json` 的可选 `core_min` 声明所需核心的最低版本；核心低于它时加载报
  `RULE_PACK_CORE_TOO_OLD`。
- 包规则与核心规则同等进入 fingerprint 与 payload；只有 manifest 声明的文件会被读取。
- 一个工作区最多使用一个规则包。

## 场景化 Skills

长、低频且带模板的流程不放进核心规则正文，由 Catalog 按场景路由，并由 Go 原生安装器全量
直装到各 Agent 的 skills 目录：

| Skill | 触发场景 | 内容 |
|---|---|---|
| `inhere-load-standards` | 初始化、进入工作区、规范解析与诊断 | probe、init、resolve、validate、render、audit、doctor、语义交付 |
| `inhere-doc-workflow` | 设计、计划、评审和 runbook | 严谨/发散声明、单类型资源路由、Review Loop、计划闭包、Gate 和模板 |
| `inhere-run-supmode` | 明确 Preparation 或 SUPMODE/受监督实施 | Readiness、preflight、Supervisor、分层验证、偏差/恢复和完成报告 |
| `inhere-create-handoff` | 暂停、换会话或交接 | 目标位置、脱敏清单和 handoff 模板 |

核心规则只保留路由说明；触发后必须完整读取 Resolver 返回的 Skill 和 reference，不能仅依赖
Agent 自动发现。Skill 内涉及脚本的命令统一写 `idevstd script <name>`（例如 `validate_document`、
`validate_preflight`、`validate_handoff`、`git_candidate_revision`），不依赖仓库内物理路径。

## 从 1.x 多版本升级 / 迁移

2.0 起不再维护多版本 releases 集合与工作区版本 pin，存量环境按下述规则平滑迁移：

- **存量 `standards.json`**：带 `standards_release`、`standards_revision` 或对象型 `rule_pack`
  （`{"name": ..., "release": ..., "revision": ...}`）的旧清单零修改即可被新版加载；这些字段被忽略，
  `rule_pack` 只取包名并从 `~/.idevstd/packs/<name>/` 加载最新包。可按需清理冗余字段。
- **旧 Skill shim**：首次运行 `idevstd setup`、`idevstd update` 或 `idevstd skills sync` 时自动识别
  `.inhere-dev-standards-loader.json`，校验后移除旧 shim 并升级为 4 个完整 Skill 与 `.idevstd-skills.json`。
- **旧全局配置键**：`config.json` 中残留的 `releases_root`、`default_release` 被兼容忽略；
  `idevstd check` 给出 `WARN` 并提示用 `idevstd config unset <key>` 清理。
- **旧目录与环境变量**：历史 `idev-std-releases` 目录不会被自动删除；`IDEV_STD_RELEASES_ROOT`
  仍被设置时 `idevstd check` 只报提示性 `WARN`。确认稳定后可手工清理。
- **Codex plugin 缓存**：不再作为 Skill 发现来源；若本机曾安装 Codex plugin，可在迁移后按官方流程
  `codex plugin remove` 避免出现双份同名 Skill。

## Docker 工作区

容器内放入 `idevstd` 二进制，并把宿主机 `~/.idevstd/runtime` 只读挂载到 `/opt/idev-std/runtime`
（可选把 `~/.idevstd/packs` 挂载到 `/opt/idev-std/packs`）：

| 变量 | 含义 |
|---|---|
| `IDEV_STD_RUNTIME_ROOT`（容器） | 固定为 `/opt/idev-std/runtime` |
| `IDEV_STD_PACKS_ROOT`（容器） | 固定为 `/opt/idev-std/packs` |
| `IDEV_STD_HOST_RUNTIME_ROOT` | 宿主机 runtime 目录（`~/.idevstd/runtime`） |
| `IDEV_STD_HOST_PACKS_ROOT` | 宿主机 packs 目录（默认 `${IDEV_STD_HOST_RUNTIME_ROOT}/../packs`） |
| `IDEV_WORKSPACE_ROOT` | 宿主机目标工作区根 |

挂载片段见
[`plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml`](plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml)。
runtime 与 packs 在容器中必须只读挂载（都是普通目录，不是源码 checkout）；运行证据写到业务
工作区自己的 `tmp/idev-std/`。模板不拉取镜像，也不规定调用方的 image、command、凭据或业务环境。
写入类命令在容器中写只读挂载会失败，请在主机执行 `idevstd update` 或 `idevstd skills sync`。

## Plugin 与 marketplace

Plugin manifest：
[`plugins/inhere-dev-standards/.codex-plugin/plugin.json`](plugins/inhere-dev-standards/.codex-plugin/plugin.json)

repo-local marketplace：
[`/.agents/plugins/marketplace.json`](.agents/plugins/marketplace.json)

`init` 只初始化工作区文件；Plugin 安装、缓存刷新、marketplace 注册和发布是独立操作，必须
分别授权，并使用官方 Codex/plugin-creator 流程。Plugin discovery cache 不再充当 Skill 的消费来源，
本机消费以 `~/.idevstd/runtime/` 与各 Agent skills 目录的全量直装为准。

## 会话上下文效率

Plugin `0.6.0` 在不删减 Rules、local context、Workflow Skills 或结构化例外的前提下，
为同一 Resolution Snapshot 提供三种投影：`full` 保持旧调用方兼容，`agent` 返回带 hash
的完整资源 manifest，`verify` 返回阶段复核 receipt。同一 reuse domain 内的 task 变化
按 `kind + path + sha256` 补读差集；domain 变化或 Context Miss 必须重读全部资源。
`inputs_unchanged=true` 与 reminder IDs 都不能授权跳过正文。

Plugin `1.6.0` 新增发版脚本 `release_flow`（`status`/`prepare`/`tag` 精简流程）、`idevstd config` 全局配置与 onboarding runbook；
`idevstd` PATH 入口自 0.20.0 起提供，`load --delivery semantic` 是唯一交付模式：同一
Resolution Snapshot 交付短 receipt（不超过 1,024 UTF-8 bytes）与单一 `payload.md`，状态为
`FULL|REUSED|DELTA`；每个资源分节带 kind、路径与 `sha256`，control-plane JSON 保留在
digest-bound machine manifest 中，不要求 Agent 阅读。只有完整读取 payload 并核对
`payload_sha256` 后才能保存 resident delivery identity，`REUSED` 重读 0 bytes，Context Miss、
STALE 或不可信 resident 必须回到 `FULL`。Doc Workflow 同时按严谨/发散模式和文档类型精确选择
单一 owner reference 与恰好一个模板。source、tag、本机 runtime 替换、fresh Process 与
workspace adoption 仍是互相独立的证据层。

## Profile

一个工作区通过 `standards.json.profiles` 选择所需规则组合：

| Profile | 适用范围 | 主要模块 |
|---|---|---|
| `ai-workspace` | 通用 AI 协作工作区 | documentation、development、ai-collaboration |
| `go-tools` | Go CLI/工具项目 | 继承 `ai-workspace`，增加 go |

领域规则由外部规则包提供：工作区在 `standards.json.rule_pack` 选用规则包（包名字符串），并用
`<包名>:<profile>` 引用包内 Profile。多个 Profile 可重复传入。

## 支持的有限任务分类

```text
explain, design, plan, implement, test, review, git,
database, deploy, hardware, handoff, unknown
```

## 命令参考

```text
idevstd setup [--pack <git url>] [--agent <list>] [--no-skills]        首次初始化 ~/.idevstd 并直装 Skills
idevstd update [--core-only|--packs-only|--skills-only]                一站式更新 runtime、规则包与 Skills
idevstd install [--from <repo-dir>]                                    安装/替换单一 runtime（内嵌 bundle 或本地源码仓）
idevstd skills install|sync|verify|uninstall [--agent <list>] [--target <dir>] [--force]
idevstd pack add <url> | install <name> | update [name] | list | use <name>:<profile>...
idevstd init --profile <p>... [--workspace <dir>] [--agent <a>] [--rule-pack <name>] [--yes]
idevstd check [--workspace <dir>]                                      逐项 OK/WARN/FAIL 自检（FAIL 退出 3）
idevstd hooks install|check|uninstall --agent claude|codex|suga| --git
idevstd config set KEY=VALUE | get KEY | unset KEY | list | path
idevstd script <name> [args...]                                        运行白名单内的 tracked 脚本
idevstd lint [args...]                                                 运行 runtime 的 rule_lint.py
idevstd which | version                                                打印路由计划 / 二进制与内嵌 runtime 版本
probe resolve load validate render audit doctor                        直接转发给 runtime 的 standards.py
```

全局配置键：`runtime_root`、`python`、`core.source`、`packs.<name>.source`、`skills.targets`。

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

每个 Skill 还应通过 skill-creator 的 `quick_validate.py`，整个 Plugin 应通过 plugin-creator 的
`validate_plugin.py`。

## 开发边界

- 仓库开发规则见 [`AGENTS.md`](AGENTS.md) 和 [`CLAUDE.md`](CLAUDE.md)。
- 公共规则只在 `references/rules-*.md` 修改。
- Profile 只组合模块，不复制规则正文。
- 生成兼容文件不是规范真源，不得反向覆盖中央规则。
- 临时报告和迁移候选写入仓库 `tmp/`，该目录不提交。
- 未获单独授权时不安装、不发布、不部署、不创建 remote、不 push。

## 许可证

[MIT](LICENSE)
