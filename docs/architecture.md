# IDEV-STD 架构概览

IDEV-STD 把面向 AI 编码 Agent 的开发规范集中维护，每台机器只保留一份最新的本机
runtime 与规则包，并把全部最新 Skill 直接安装到各 Agent 的 skills 目录。本文说明各部分的
职责与边界；命令细节见 [`README.md`](../README.md)，安装与发版见
[`runbook/install.md`](runbook/install.md)、[`runbook/release.md`](runbook/release.md)。

## 分层

| 层 | 是什么 | 谁写 |
|---|---|---|
| 源码仓库 | 本仓库的开发 checkout：规则、Profile、Loader、Skill、测试 | 维护者 |
| 本机 runtime | `~/.idevstd/runtime/`（或 `IDEV_STD_RUNTIME_ROOT`）：唯一最新核心副本，含 `plugins/inhere-dev-standards/`，更新时整体原子替换 | `idevstd setup` / `install` / `update` |
| 本机规则包 | `~/.idevstd/packs/<name>/`（或 `IDEV_STD_PACKS_ROOT/<name>`）：每个外部规则包唯一最新副本 | `idevstd pack install` / `pack update` / `update` |
| Agent Skills 目录 | `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills` 及已存在的已知 Agent 目录：4 个自包含 Skill 的物理副本，由 `.idevstd-skills.json` 记录所有权 | `idevstd skills install|sync|uninstall`、`setup`、`update` |
| 工作区 | 业务项目根下的 `standards.json`：只声明 `profiles`、`rule_pack`（包名）、`local_context`、`exceptions` | 使用者：`idevstd init` / `pack use` |

Agent 只消费 `~/.idevstd/runtime/` 与各 Agent 目录中的 Skill；不消费开发 checkout，也不把
Plugin discovery cache 当作 Skill 的来源。规则、Schema 与 Python 脚本只保存在
`~/.idevstd/runtime/` 一份，不在 Agent 目录复制第二份数据。

## 规范内容

- **规则**：`plugins/inhere-dev-standards/references/rules-*.md`，每条规则有稳定 ID（如 `SR1301`、`GR101`），
  正文只在这里维护。
- **模块**：`standards-catalog.json` 把规则文件登记为模块，并声明它在哪些任务类（`explain`、`design`、
  `implement`、`review` 等）加载。
- **Profile**：`profile-*.json` 只组合模块，可继承其他 Profile，不复制正文。核心提供 `ai-workspace`
  与 `go-tools`。
- **Workflow Skill**：`skills/` 下的 4 个自包含 Skill（`inhere-load-standards`、`inhere-doc-workflow`、
  `inhere-run-supmode`、`inhere-create-handoff`），`standards-catalog.json` 的 `skills` 字段是
  Go 原生全量安装器与简历真源。

## 加载链路

```text
Agent 读取 ~/.agents/skills 或 ~/.claude/skills 中的 inhere-load-standards/SKILL.md
  → idevstd（PATH 固定入口，Go）直接定位单一 runtime
  → ~/.idevstd/runtime/plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/standards.py
  → semantic payload（单一 payload.md + 短 receipt，带 sha256）
```

- Go 不再启动 Locator 或任何二次选路进程：`idevstd load|resolve|lint|script` 直接把参数转交
  唯一 `runtime/` 中的 `standards.py`、`rule_lint.py` 或白名单脚本；脚本缺失时 fail closed 报
  `IDEV_STD_RUNTIME_MISSING`，`next` 为 `idevstd setup`。
- Loader 按 Profile 与任务类解析出有效规则集合，生成 session fingerprint；Agent 完整读取 payload
  并核对 `payload_sha256` 后才算加载成功，变更前用 `resolve --response verify` 复核。
- 同一会话内任务变化可走 `REUSED`/`DELTA` 交付，避免重复读取；任何上下文丢失都回到 `FULL`。
- 4 个 Skill 的说明、references、assets、templates 与路由表被物理复制到 Agent 目录；复制时排除
  `scripts/` 与 `__pycache__/`，Skill 中所有脚本动作统一经 `idevstd script <name>` 执行。

## 工作区清单与向下兼容

- 新工作区 `idevstd init` 写入的 `standards.json` 不含 `standards_release`/`standards_revision`，
  `rule_pack` 为包名字符串。
- 存量带 pin 字段或对象型 `rule_pack`（`{"name", "release", "revision"}`）的清单零修改兼容：
  Loader 忽略版本与 revision，只按包名从 `<packs-root>/<name>` 加载最新包。
- `workspace-manifest.schema.json` 保持 `$id: inhere-dev-standards://workspace-manifest/v1`，
  `rule_pack` 接受字符串或旧对象。

## 外部规则包

领域规则（后端服务、数据库、中间件、部署等）不进入核心，可放在独立的规则包仓库：

```text
<rule-pack-repo>/
  rule-pack.json            # name、version、可选 core_min、modules、profiles
  references/rules-*.md     # 包规则，规则 ID 与核心不冲突
  references/profile-*.json # 只能继承核心 Profile、只能列包内模块
```

- 来源：使用者把包仓库地址登记在全局配置（`packs.<name>.source`，包名取自 `rule-pack.json`），
  不写进工作区。`idevstd` 用非交互 git 拉取最高 SemVer tag 到 bare 镜像，在 staging 中检出干净
  detached 副本，经 runtime 校验后原子替换 `<packs-root>/<name>`。
- 使用：工作区 `standards.json` 的 `rule_pack` 写包名字符串，Profile 写成 `<包名>:<profile>`；
  用 `idevstd init` 或 `idevstd pack use` 写入。一个工作区最多使用一个规则包。
- `rule-pack.json` 的可选 `core_min` 声明所需核心的最低版本，低于它时加载报 `RULE_PACK_CORE_TOO_OLD`。
- 包规则与核心规则同等进入 fingerprint 与 payload；只有 manifest 声明的文件会被读取。

## 全局目录与 idevstd 二进制

```text
~/.idevstd/                  # IDEV_STD_HOME 可覆盖；Windows 为 %USERPROFILE%\.idevstd
  config.json                # runtime_root、python、core.source、packs.<name>.source、skills.targets
  runtime/                   # 单一最新核心（含 plugins/inhere-dev-standards/）
  packs/<name>/              # 每个规则包单一最新副本
  cache/core.git             # bare 镜像，仅从 core.source 更新时使用
  cache/packs/<name>.git     # bare 镜像，仅从 packs.<name>.source 更新时使用
  locks/                     # 更新串行锁
```

路径优先级（Go 与 Python 一致）：Runtime 根 `--runtime-root` > `IDEV_STD_RUNTIME_ROOT` >
`config.json.runtime_root` > `$IDEV_STD_HOME/runtime`；Packs 根 `IDEV_STD_PACKS_ROOT` >
`$IDEV_STD_HOME/packs`。旧键 `releases_root`、`default_release` 被兼容忽略并由 `idevstd check`
给出 `WARN`。

- Go 源码在 `cmd/idevstd`（入口）与 `internal/`（`route` 路由与配置、`cli` 命令、`fetch` 非交互 git
  与镜像、`embedded` 内嵌 runtime bundle）。
- 用 `--bundle-tag v<release>` / `-BundleTag v<release>` 构建时，二进制内嵌该 release 的 Git bundle；
  `idevstd setup`/`install`/`update` 默认从内嵌 bundle 安装单一 `runtime/`，配置了 `core.source`
  时从镜像拉取更高 SemVer tag。不带 bundle 构建的二进制只能路由，不能 `setup`。
- 配置 `python`（或 `IDEV_STD_PYTHON`）指定解释器；`IDEV_STD_TRACE=1` 把最终 exec 的命令行写到 stderr。

## 编排与分层

使用者只和 `idevstd` 打交道：

- `idevstd setup`：首次建全局目录、安装内嵌 runtime、可选登记并安装规则包、全量安装 4 个 Skill、
  运行 `check`。`--no-skills` 跳过 Skill 安装；`--pack <url>` 登记并拉取规则包。
- `idevstd update [--core-only|--packs-only|--skills-only]`：一站式更新 core、已登记 packs，并自动
  同步全部目标 Agent 的 Skill，输出单行 JSON 摘要（`UPDATED`/`UP_TO_DATE`/`SKIPPED`）。
- `idevstd install [--from <repo-dir>]`：安装或替换单一 runtime（内嵌 bundle 或本地源码仓 HEAD）。
- `idevstd skills install|sync|verify|uninstall`：管理 4 个 Skill 的落盘、完整性校验与卸载，自动接管
  旧版 `.inhere-dev-standards-loader.json` shim。
- `idevstd pack add|install|update|list|use`：登记来源、安装/更新单版本规则包、列出已安装版本与
  revision、切换工作区选用的规则包与 Profile。
- `idevstd init`/`check`/`hooks`/`config`/`which`：绑定工作区、自检、续跑 hook、全局配置与路由诊断。
- 写入类命令先预览；`--yes` 或交互确认后 apply，非交互且没有 `--yes` 时只预览，退出 0，输出里的
  `next` 是加了 `--yes` 的同一命令。
- 每个 Go 错误是单行 JSON（`error`、`message`、可选 `next`），`next` 是唯一的恢复命令。
  `check` 逐项报告 `OK|WARN|FAIL` 与修复命令，不修复任何东西。
- 单一目录更新使用同父目录 staging：先检出并运行 `doctor --consumer` 校验，再把旧目录改名为备份、
  新目录改名为目标，失败则还原备份；不会留下半残目录。

## 发版流程

`idevstd script release_flow`（或直接 `python plugins/inhere-dev-standards/scripts/release_flow.py`）
驱动精简后的三阶段，每个阶段默认 dry-run，`--apply` 才执行，门禁失败返回稳定的 `RELEASE_*`
错误码并停止：

```text
status（只读分层报告）→ prepare（改写版本面并提交）→ tag（打 v<release>）
  → build-idevstd.ps1/.sh -BundleTag v<release>（构建内嵌该 release 的二进制）
  → 本机覆盖 idevstd 后运行 idevstd update（更新 runtime、规则包与全部 Agent Skills）
```

- 版本面：所有出现版本号的位置登记在 `version-surfaces-v2.json`，`prepare` 按登记批量改写，
  `validate_project.py` 发现未登记的版本号字面量即失败；数字相同但含义不同的字面量单独按次数登记。
- 维护者私有词扫描：`prepare`、`tag` 会用 `scripts/scan_private_terms.py` 扫描仓库内容、路径、
  提交与 tag 信息，词表由维护者在仓库外提供（`IDEV_STD_PRIVATE_TERMS`），未提供即停止。
- 不再有 `publish`、`adopt`、`refresh-cache`、`promote-stable` 阶段：runtime 由本机 `idevstd`
  从内嵌 bundle 或 `core.source` 安装，Agent Skills 由 `idevstd update` 同步。

## Docker 单目录挂载

容器镜像只放入 `idevstd` 二进制，并只读挂载单一 runtime 目录：

- `/opt/idev-std/runtime` ← 宿主机 `~/.idevstd/runtime`，设 `IDEV_STD_RUNTIME_ROOT=/opt/idev-std/runtime`；
- `/opt/idev-std/packs`（可选）← 宿主机 `~/.idevstd/packs`，设 `IDEV_STD_PACKS_ROOT=/opt/idev-std/packs`；
- `/workspace` ← 宿主机目标工作区根（`IDEV_WORKSPACE_ROOT`）。

挂载片段见
[`plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml`](../plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml)。
不再需要镜像内嵌 Locator 或多版本集合挂载；容器内 `idevstd load`/`lint` 直接可用，写入类命令在主机执行。

## 验证

- `python3 scripts/run_tests.py`：全量测试（复制到本地缓存目录并按文件并行）。
- `python3 plugins/inhere-dev-standards/scripts/validate_project.py`：项目合同、schema、版本面、
  context budget 与 tag/版本一致性。
- `python3 scripts/rule_snapshot.py`：输出“规则 ID → 正文 sha256”快照，用于升级前后比对有效规则。

## 设计取舍

- 规则正文单一真源，Profile 与模板不复制正文。
- 本机只保留一份最新 runtime 与规则包；工作区只声明意图，不 pin 版本，不 vendor。
- Skills 全量物理复制，不依赖 shim 或 marketplace 缓存发现。
- 加载结果可验证（hash、fingerprint），失败即停，不静默降级。
- 治理流程服务于“减少设计误差与实施偏离”，不以流程本身为目标。
