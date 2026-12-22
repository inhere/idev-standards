<!-- template_id: design; template_version: 1.2.0 -->
# 单版本 Runtime 与全量直装 Skills 设计

> 状态：Draft 0.1 / 已批准（2026-12-22 用户：“批准本设计 0.1，进入规划（Q1/Q2 按建议）”；设计批准只授权进入规划，不授权实施；Q1 移除 `trusted_launcher`、Q2 定版 `2.0.0`）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-12-22 | Antigravity | 初稿：去掉多版本 runtime 与工作区 pin，改为单版本最新 runtime + Go 直装全量 Skills 到各 Agent 目录 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 思考模式、scope freeze 与停止条件

- 思考模式：`RIGOROUS`（用户已确认按推荐方向出调整设计）。
- 核心目标：彻底去掉 `idevstd` 的多版本 runtime 集合与工作区版本 pin，本机只维护一份最新 runtime 与规则包，并将全部最新 Skills 直接物理复制到各 Agent 的 skills 目录，解决部分 Agent 找不到 `inhere-*` Workflow Skills 的问题，同时大幅降低维护与发版复杂度。
- 范围（`allowed_scope`）：本机存储布局、Go 全量 Skills 安装器、4 个 Skill 的自包含改造（消除 `PLUGIN_ROOT` 与越界相对路径依赖）、工作区 `standards.json` 去 pin 且向下兼容、Go CLI 路由与命令集重构、Python Runtime 与发版脚本瘦身、Docker 单目录挂载适配、旧环境迁移策略。
- 非目标（`non_goals`）：不改动中央规则正文语义与规则编号体系；不改动 `load --delivery semantic` 的 `FULL`/`DELTA`/`REUSED` 协议与 `session_fingerprint` 机制；不改动 `idevstd lint`（1.6.0）规则检查引擎与 `hooks install --git` / `hooks install --agent`；不改动规则包仓库自身结构（`rule-pack.json` + `references/`）；不自动删除用户已有的历史 `idev-std-releases` 目录。
- `expansion_policy`：`DEFER_OR_REQUEST`。
- review budget：本机工具档，一轮合并轴评审；若有 `CORE_BLOCKING` 则修订后做一轮闭合确认。
- 停止条件：若任一核心 Workflow Skill 无法在不引入复杂运行期耦合的前提下独立复制到 Agent 目录，或存量工作区 `standards.json` 无法做到零改动兼容，则停止并回交用户决策。

## 背景与目标

现状问题：
- 当前架构（见 [architecture.md](../architecture.md)）以“不可变多版本 `<releases-root>/<SemVer>/` + 工作区 `standards.json` 逐个 pin 版本与 revision”为核心。
- 为兼容多版本路由，`skill-shims` 只在 `~/.agents/skills` 与 `~/.claude/skills` 安装了一个 12 行的 `inhere-load-standards` discovery shim + `runtime_locator.py`，刻意不安装其余 3 个 Workflow Skills（`inhere-doc-workflow`、`inhere-run-supmode`、`inhere-create-handoff`）。
- 这导致依赖各自 `skills/` 目录自动发现的 Agent（Claude、Cursor、Suga、Kimi、Antigravity，以及未装 Codex plugin 的 Codex 环境）根本找不到 3 个 Workflow Skills；每次加载还要经历 `idevstd` → `runtime_locator.py select` → `standards.py` 的两次 Python 启动；本机 `idev-std-releases` 已堆积 40+ 历史目录，且每次更新都要对所有工作区执行 `upgrade --all` 改 pin 提交。

用户可见目标：
- **G1 全 Agent 可见**：`inhere-load-standards`、`inhere-doc-workflow`、`inhere-run-supmode`、`inhere-create-handoff` 四个完整最新版 Skill 直接安装到各对应 Agent 的 skills 目录，无需 shim 跳转，也不再依赖 Codex plugin marketplace 缓存。
- **G2 本机单版本更新**：只保留一份最新核心 `runtime/` 与每个规则包的最新目录 `packs/<name>/`，运行 `idevstd update` 即可一站式更新核心、规则包并同步全部 Agent 目录的 Skills。
- **G3 工作区零维护成本**：新工作区 `standards.json` 不再记录核心或规则包版本号/revision，升级规范不再需要修改和提交各业务工作区；存量带 pin 字段的 `standards.json` 零修改直接兼容。
- **G4 链路更短、代码更轻**：移除多版本选路、批量升 pin、工作区注册表与多版本晋级仪式，`idevstd load|resolve|lint|script` 少一次 Python 启动。

## 名词

- **Runtime（单一当前运行时）**：位于 `~/.idevstd/runtime/`（或覆盖路径）的唯一最新核心副本，包含 `plugins/inhere-dev-standards/`，更新时整体原子替换。
- **Rule Pack（单版本规则包）**：位于 `~/.idevstd/packs/<name>/` 的唯一最新外部规则包副本（如 `inhere`、`company`）。
- **Agent Skill Target（Agent Skill 目标目录）**：具体 Agent 扫描用户级 Skills 的目录，例如 `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills`、`~/.cursor/skills`、`~/.suga/skills`、`~/.kimi-code/skills`。
- **Managed Skills Manifest（受管 Skills 清单）**：写入每个目标目录根下的 `.idevstd-skills.json`，记录 `idevstd` 托管的 Skill 名称、文件列表与 sha256，防止覆盖或误删用户自己的 Skill。

## 范围与非目标

详见「思考模式、scope freeze 与停止条件」。

受影响项目：
- 主仓库：`idev-standards-public`（Go CLI、Python Runtime、Skills、Schemas、Templates、发版脚本、文档与测试）。
- 关联规则包仓库（`idev-std/inhere-rules`、`idev-std/company-rules`）：仓库结构不变，仅本机消费路径改为单版本目录，无需破坏性改动。
- 业务工作区（如 WP 根及各子项目）：向下兼容存量 `standards.json`，零必需改动；后续可按需清理旧 pin 字段。

## 已确认事实与规范

已核实的代码与环境事实（2026-12-22）：
- 当前 `standards-catalog.json` 注册了 4 个 Skill：[inhere-load-standards](../../plugins/inhere-dev-standards/skills/inhere-load-standards/SKILL.md)、[inhere-doc-workflow](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/SKILL.md)、[inhere-run-supmode](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/SKILL.md)、[inhere-create-handoff](../../plugins/inhere-dev-standards/skills/inhere-create-handoff/SKILL.md)。
- 当前 [universal_skill_shims.py](../../plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/universal_skill_shims.py) 仅支持 `universal`（`.agents/skills`）和 `claude`（`.claude/skills`），且只写入 `inhere-load-standards/SKILL.md` shim 与 `runtime_locator.py`。
- 直接复制 4 个 Skill 到外部 Agent 目录存在 3 处已核实的路径耦合：
  1. `inhere-doc-workflow/scripts/validate_document.py`、`inhere-run-supmode/scripts/validate_preflight.py`、`inhere-run-supmode/scripts/supmode_reliability.py` 通过 `Path(__file__).resolve().parents[3]` 定位 `PLUGIN_ROOT`（依赖 `schemas/` 与 `scripts/git_candidate_revision.py`）。
  2. [inhere-run-supmode/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/SKILL.md) 第 77 行和 [supervision.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/references/supervision.md) 第 36 行用相对路径向上跳出 `plugins/` 引用 [supmode-continuation-hooks-contract.md](supmode-continuation-hooks-contract.md)。
  3. [inhere-create-handoff/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-create-handoff/SKILL.md) 与 [inhere-run-supmode/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/SKILL.md) 直接指示运行 `python scripts/validate_handoff.py` 和 `python scripts/validate_preflight.py`，而 `internal/route/dispatch.go` 的 `ScriptPaths` 白名单尚未收录这两个脚本。
- 当前本机 `$HOME` 实际存在多个含 `skills/` 的 Agent 目录（`.agents`、`.claude`、`.codex`、`.cursor`、`.kimi-code`、`.suga` 等），仅 `.agents/skills` 与 `.claude/skills` 装有 `inhere-load-standards` shim。
- 适用规范：`SR1101`–`SR1103`、`SR1106`–`SR1108`、`SR1403`、`SR1405`、`SR1408`、`SR1409`、`SR1410`。本项目本地上下文 [workspace.md](../../workspace.md) 明确要求“让 Agent 遵守少量硬性规则，加上文档与实施流程规范……避免流程治理过重”。

暴露度：本机工具档。可核实正向事实（2026-12-22 主机 `gh repo view inhere/idev-standards` 实测）：
- 远端仓库 `inhere/idev-standards` 为 `isPrivate: true`，`stargazerCount: 0`，`forkCount: 0`，仅维护者个人使用；安装渠道为本机 `scripts/build-idevstd.ps1` / `build-idevstd.sh` 构建二进制放入 `D:/env/bin/idevstd.exe`。
- 可廉价回滚：保留旧二进制或 `git revert` 即可退回 `v1.6.0`；不自动删除现有 `D:\work\inhere\runtime\idev-std-releases`。
- 不迁移不可逆持久数据：存量 `standards.json` 向下兼容，Agent 目录写入受 `.idevstd-skills.json` 清单约束且可 `skills uninstall` 还原。
- 不新增或改变对 Secret、凭据的处理，不新增出机器动作（`git` 拉取 `core.source`/`packs.<name>.source` 为既有行为）。
- 边界说明：本次移除了多版本 pin 校验与（拟移除）`trusted_launcher`，但保留了核心防篡改边界（`session_fingerprint`、payload `sha256`、`local_rules` 命令显式授权 `--allow-local-commands`、目标目录 reparse/symlink 拒绝检查）；因仅限维护者本机使用，按本机工具档执行一轮合并轴评审。

## 总体方案

将架构从“三层多版本集合 + 工作区 pin + 双跳 shim”收敛为“**单份本地 Runtime + 全量直装 Skills + 轻量工作区配置**”：

```text
idevstd（PATH 固定入口，Go）
  ├── 管理 ~/.idevstd/runtime/（唯一最新核心，来自内嵌 bundle 或 core.source）
  ├── 管理 ~/.idevstd/packs/<name>/（每个规则包唯一最新副本）
  ├── Go 原生同步全部 4 个自包含 Skills ──► ~/.agents/skills/
  │                                       ~/.claude/skills/
  │                                       ~/.codex/skills/
  │                                       + 已存在/已配置的其他 Agent skills/
  └── 直接派发（无 Locator 二次启动）──► runtime/plugins/inhere-dev-standards/
                                         ├── standards.py（load/resolve/probe/init/doctor/...）
                                         ├── rule_lint.py（lint）
                                         └── scripts/*（validate_document/preflight/handoff/...）
```

核心原则：
1. **数据单真源**：规则、Schema、Python 脚本只保存在 `~/.idevstd/runtime/`，不复制进 Agent 目录。
2. **Skill 自包含发现**：4 个 Skill 的说明、参考文档、模板与路由表物理复制到各 Agent 目录，Agent 零跳转直接发现和阅读；所有需要执行脚本的动作统一走 `idevstd load` / `idevstd script <name>`。
3. **工作区只声明意图**：`standards.json` 只声明 `profiles`、`rule_pack`（仅包名）、`local_context`、`local_rules`、`path_placeholders`、`exceptions`，不再耦合具体版本或 Git commit。

## 架构

### 1. 本机目录布局与配置

```text
~/.idevstd/                         # IDEV_STD_HOME 可覆盖
  config.json                       # 全局配置
  runtime/                          # 单一最新 core checkout（含 plugins/inhere-dev-standards/）
  packs/
    <name>/                         # 单一最新 rule pack checkout（如 packs/inhere/）
  cache/
    core.git                        # bare mirror（仅从 core.source 更新时用）
    packs/<name>.git                # bare mirror
  locks/                            # 更新串行锁
```

路径解析优先级（Go 与 Python 一致）：
- Runtime 根：`--runtime-root` > `IDEV_STD_RUNTIME_ROOT` > `config.json` 的 `runtime_root` > `$IDEV_STD_HOME/runtime` > `~/.idevstd/runtime`。
- Packs 根：默认取 `$IDEV_STD_HOME/packs`（或 `IDEV_STD_PACKS_ROOT` 覆盖，方便 Docker 只读挂载）。

`config.json` 允许的键：
- `python`：Python 3.11+ 解释器路径（环境变量 `IDEV_STD_PYTHON` 优先）。
- `runtime_root`：可选自定义单一 runtime 目录。
- `core.source`：核心仓库 Git URL（无内嵌 bundle 或显式拉最新时使用）。
- `packs.<name>.source`：外部规则包 Git URL。
- `skills.targets`：可选字符串数组，显式覆盖要安装的 Agent 名称或绝对路径（例如 `["agents", "claude", "codex", "cursor", "suga"]`）。
- 移除旧键：`releases_root`、`default_release`（读取旧 `config.json` 时忽略并由 `idevstd check` 给出一次性清理 WARN，避免直接报错阻断）。

### 2. 全量 Skills 安装器（Go 原生实现）

用 Go 新建 `internal/cli/skills.go`（取代 [universal_skill_shims.py](../../plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/universal_skill_shims.py) 与 `skill-shims` 子命令）。

#### Agent 目标目录解析规则

内置已知 Agent 映射表：

| 名称 | 默认用户目录（相对 `$HOME`） | 默认行为（未配置 `skills.targets` 时） |
|---|---|---|
| `agents`（别名 `universal`） | `.agents/skills` | 必选默认目标 |
| `claude` | `.claude/skills` | 必选默认目标 |
| `codex` | `.codex/skills` | 必选默认目标 |
| `cursor` | `.cursor/skills` | 仅当 `$HOME/.cursor` 存在时自动纳入 |
| `kimi` | `.kimi-code/skills` | 仅当 `$HOME/.kimi-code` 存在时自动纳入 |
| `suga` | `.suga/skills` | 仅当 `$HOME/.suga` 存在时自动纳入 |
| `pi` | `.pi/skills` | 仅当 `$HOME/.pi` 存在时自动纳入 |
| `gemini` | `.gemini/skills` | 仅当 `$HOME/.gemini` 存在时自动纳入 |

- 当 `config.json` 配置了 `skills.targets` 或命令行传了 `--agent <a,b>` / `--target <abs-dir>` 时，按显式列表执行，不做自动探测。
- 仅在配置目录存在（或属于 3 个必选默认目标 / 显式指定）时创建 `skills/` 子目录，不替未安装的 Agent 在 `$HOME` 下制造冗余隐藏目录。

#### 安装内容与过滤规则

遍历 `runtime/plugins/inhere-dev-standards/standards-catalog.json` 的 `skills` 映射（4 个目录）：
- **复制**：`SKILL.md`、`references/**`、`assets/**`、`agents/**`、`templates.json`、`resource-routing.json`。
- **跳过**：`scripts/**`、`__pycache__/**`、`*.pyc`（所有脚本均留在 `runtime/` 内，经 `idevstd` 统一调用）。
- **物理复制而非软链接**：确保 Windows（无管理员权限）、macOS、Linux、容器及不跟随跨目录 symlink 的沙箱 Agent 全部稳定工作。

#### 受管清单与安全边界

每个目标 `skills/` 目录下维护 `.idevstd-skills.json`：

```json
{
  "schema_version": 2,
  "installer": "idevstd/skills@2.0.0",
  "runtime_version": "2.0.0",
  "runtime_revision": "<40-hex>",
  "target": "<abs-path>",
  "skills": {
    "inhere-load-standards": [
      {"path": "inhere-load-standards/SKILL.md", "sha256": "sha256:..."}
    ],
    "inhere-doc-workflow": [...],
    "inhere-run-supmode": [...],
    "inhere-create-handoff": [...]
  }
}
```

安全与冲突规则：
- 沿用原有安全底线：拒绝根目录/`$HOME` 本身作为 target；检查 target 及受管 skill 目录路径上不存在 symlink/reparse point。
- 若目标目录内已存在同名 `inhere-*` 目录但不在 `.idevstd-skills.json` 记录中：
  - 若同目录存在旧版 `.inhere-dev-standards-loader.json`（1.x shim 清单），且 `inhere-load-standards` 校验匹配旧清单，**自动识别并平滑迁移**：删除旧 shim 文件与旧清单，升级写入新版 4 个完整 Skill 与 `.idevstd-skills.json`。
  - 否则按冲突拒写（`SKILL_INSTALL_CONFLICT`），提示用户先处理或传 `--force` 接管。
- 更新时按新清单覆盖变化文件，并清理该受管 Skill 目录中已废弃的旧文件；不触碰任何非清单内的用户 Skill 目录。
- `skills uninstall` 只删除 `.idevstd-skills.json` 中记录的文件与变空的受管 Skill 目录，然后删除清单本身。

### 3. Skill 自包含改造（解决 3 处路径耦合）

1. **消除 `inhere-run-supmode` 越界链接**：
   - 将 [supmode-continuation-hooks-contract.md](supmode-continuation-hooks-contract.md) 移至 `plugins/inhere-dev-standards/skills/inhere-run-supmode/references/continuation-hooks-contract.md`（原位置可删除或改为一行指向说明，避免双真源）。
   - 更新 [inhere-run-supmode/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/SKILL.md#L77) 与 [supervision.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/references/supervision.md#L36) 为 skill 内部相对链接。
2. **所有 Skill 脚本统一经 `idevstd script` 调用**：
   - 在 `internal/route/dispatch.go` 的 `ScriptPaths` 白名单中补齐：
     - `"validate_preflight": "skills/inhere-run-supmode/scripts/validate_preflight.py"`
     - `"validate_handoff": "skills/inhere-create-handoff/scripts/validate_handoff.py"`
   - 更新 [inhere-run-supmode/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/SKILL.md)、[inhere-create-handoff/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-create-handoff/SKILL.md)、[inhere-doc-workflow/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/SKILL.md) 中的命令示例，统一写作 `idevstd script validate_preflight`、`idevstd script validate_handoff`、`idevstd script validate_document`、`idevstd script git_candidate_revision`，去掉对 `<plugin-root>` 物理路径和 `python scripts/...` 的依赖。
3. **`inhere-load-standards` 去 shim 化**：
   - 删除 `templates/UNIVERSAL.skill-shim.md` 与 `skills/inhere-load-standards/references/skill-shims.md`、`runtime-pickup.md`、`runtime-consumer.md` 中过时的多版本/shim 段落。
   - 精简 [inhere-load-standards/SKILL.md](../../plugins/inhere-dev-standards/skills/inhere-load-standards/SKILL.md)、[AGENTS.bootstrap.md](../../plugins/inhere-dev-standards/templates/AGENTS.bootstrap.md)、[CLAUDE.bootstrap.md](../../plugins/inhere-dev-standards/templates/CLAUDE.bootstrap.md)：去掉 `pinned runtime`、`IDEV_STD_RELEASES_ROOT`、`managed Locator`、`discovery shim` 描述，直接指示调用 `idevstd load --delivery semantic ...`。

### 4. 工作区 `standards.json` 与向下兼容

新工作区 `idevstd init` 生成的 `standards.json`：

```json
{
  "$schema": "inhere-dev-standards://workspace-manifest/v1",
  "profiles": ["go-tools", "inhere:go-tools"],
  "rule_pack": "inhere",
  "local_context": ["workspace.md"],
  "exceptions": []
}
```

兼容策略（保证存量工作区零改动可用）：
- `workspace-manifest.schema.json` 保持 `$id: inhere-dev-standards://workspace-manifest/v1` 不变；
- `standards_release`、`standards_revision` 保留为可选字段，Loader 读取时**忽略**（不再执行 `_check_manifest_pins` 阻断）；
- `rule_pack` 的 schema 接受 `oneOf: [string, {name, release?, revision?}]`；Loader 统一提取包名 `name`，忽略旧对象里的 `release`/`revision`，固定从 `<packs-root>/<name>` 加载最新包；
- `idevstd init` 与 `idevstd pack use` 写入新格式（不写版本号与 revision）。

### 5. Go CLI 命令面与代码组织

#### 命令变更总览

| 命令 | 状态 | 职责 |
|---|---|---|
| `idevstd setup [--pack <url>] [--agent <list>] [--no-skills]` | 重构 | 首次初始化 `~/.idevstd`，安装内嵌最新 `runtime/`，可选注册并拉取 pack，**全量安装 4 个 skills 到目标 Agent 目录**，最后运行 `check` |
| `idevstd update [--core-only \| --packs-only \| --skills-only]` | **新增** | 一站式更新本机：安装内嵌或 `core.source` 最新 core 到 `runtime/` → 拉取已注册 packs 最新版 → **同步覆盖全部 Agent 目录的 Skills** |
| `idevstd install [--from <dir>]` | 重构 | 安装/替换 `~/.idevstd/runtime/`（默认用内嵌 bundle；`--from <repo-dir>` 支持维护者从本地源码仓库打包并安装最新 runtime） |
| `idevstd skills install\|sync\|verify\|uninstall [--agent <list>] [--target <dir>] [--force]` | **新增** | 替代 `skill-shims`：管理 4 个完整 Skill 在所有目标 Agent 目录的同步、完整性校验与卸载 |
| `idevstd pack add\|update\|use\|list` | 简化 | 每个包只存 `~/.idevstd/packs/<name>/` 一份最新；`pack update [name]` 更新全部或指定包；`pack use` 直接修改当前工作区 `standards.json` 的 `rule_pack` 与 `profiles`（无需 `pack-diff` / `pin`） |
| `idevstd init --profile <p>... [--workspace <dir>] [--agent <a>] [--yes]` | 简化 | 直接调单一 runtime 的 `standards.py init` 写入无版本 `standards.json` 与 `AGENTS.md`/`CLAUDE.md` 托管块 |
| `idevstd check [--workspace <dir>]` | 简化 | 检查 `idevstd`、`git`、`python`、`global_dir`、`runtime`、已注册 `packs`、每个目标 Agent 目录的 `skills` 同步状态、当前工作区 manifest 与所需 pack；移除 `stable`、`codex_cache`、工作区 pin 版本不匹配检查 |
| `load / resolve / probe / validate / render / audit / doctor / lint / script / hooks / config / which / version` | 保留并简化 | Go 直接定位唯一 `runtime/` 执行目标脚本，去掉 `runtime_locator.py select` 二次启动；`--release` 参数废弃 |
| `releases / locate / sync / upgrade / workspaces / skill-shims / trusted` | **移除** | 多版本集合、批量改 pin、shim 机制与（待确认）trusted launcher 退出历史舞台 |

#### 代码组织（参照仓库现有 `cmd/idevstd` + `internal/{cli,route,fetch,embedded}` 分层）

- **保留并精简**：
  - `cmd/idevstd/main.go`（入口不变）
  - `internal/route/`：`root.go`（单一 `RuntimeRoot` / `PacksRoot`）、`config.go`（新增 `skills.targets`，移除 `default_release`/`stable`）、`dispatch.go`（直连 `standards.py`，补齐 `validate_preflight`/`validate_handoff`）、`python.go`、`errors.go`（清理多版本错误码）、`semver.go`（仅保留给 `fetch` 选最新 tag 用）。
  - `internal/fetch/`：保留 git bare mirror、非交互拉取、tag 选取与文件锁。
  - `internal/embedded/`：保留单份内嵌 `runtime.bundle`（用于离线 `setup`/`install`/`update`）。
  - `internal/cli/`：`commands.go`、`setup.go`、`install.go`、`pack.go`、`init.go`、`check.go`、`hooks.go`、`hooks_git.go`、`orchestrate.go`。
- **新增**：
  - `internal/cli/skills.go` + `skills_test.go`（目标探测、全量复制、`.idevstd-skills.json` 清单管理、旧 shim 平滑迁移）。
  - `internal/cli/update.go` + `update_test.go`（`idevstd update` 编排：core + packs + skills）。
- **删除**：
  - `internal/route/pin.go`
  - `internal/registry/`（`registry.go`、`registry_test.go`）
  - `internal/cli/batch.go`、`target.go`、`upgrade.go`、`sync.go`、`workspaces.go`、`workspace_register.go` 及对应测试
  - `internal/cli/atomic_*.go`、`hostexec.go`（替换为 `install.go` 内的常规同目录临时 staging + 原子/安全切换）

### 6. Python Runtime、Docker 与发版流程瘦身

- **`standards.py`**：
  - 删除 `_check_manifest_pins`、`_collection_dispatch_applicable`、`_dispatch_collection_target`、`pin_workspace`、`pack_diff`、`skill-shims` 子命令。
  - `_rule_pack_dir(name)` 改为直接解析 `<packs-root>/<name>`（优先 `IDEV_STD_PACKS_ROOT` > `<home>/packs`）。
  - `_require_runtime_release` 简化为校验 `runtime/` 完整有效（`validate_catalog` 通过且非 dirty；`--consumer-mode` 依然要求干净副本，防止开发态脏改动污染会话）。
  - `init_workspace` 不再写入 `standards_release`、`standards_revision` 和 `rule_pack.release`/`revision`。
  - 保留核心能力：规则解析、Profile 继承、Rule Pack 合并、`local_rules`、`exceptions`、`path_placeholders`、语义交付（`FULL`/`DELTA`/`REUSED`）、`session_fingerprint`、`rule_lint.py`。
- **删除冗余 Python 模块**：
  - `skills/inhere-load-standards/scripts/runtime_locator.py`
  - `skills/inhere-load-standards/scripts/universal_skill_shims.py`
  - `skills/inhere-load-standards/scripts/runtime_pickup.py`
  - `scripts/runtime_release_promotion.py`、`scripts/native_atomic_publish.py`
  - （拟删）`skills/inhere-load-standards/scripts/trusted_launcher.py`、`scripts/verify_trusted_launcher_evidence.py` 及 4 个 `trusted-launcher-*.schema.json`、`references/trusted-launcher-compatibility.json`
- **发版脚本 [release_flow.py](../../plugins/inhere-dev-standards/scripts/release_flow.py)**：
  - 移除 `publish`（多版本 promotion）、`adopt`（批量改工作区 pin）、`refresh-cache`（Codex marketplace 缓存刷新）、`promote-stable`。
  - 保留 `status`、`prepare`（改版本面 + 私有词扫描 + 提交）、`tag`（打 `vX.Y.Z` tag）。
  - 维护者发版后运行 `scripts/build-idevstd.ps1 -HostOnly -BundleTag vX.Y.Z` 覆盖 `idevstd.exe`，再执行一次 `idevstd update` 即完成本机 runtime 与全部 Agent Skills 更新。
- **Docker 兼容模式简化**：
  - 不再需要镜像内嵌 `/opt/idev-std-bootstrap/runtime_locator.py` 与多版本集合挂载；
  - 容器只需放入 `idevstd` 二进制，只读挂载主机 `~/.idevstd/runtime` 到 `/opt/idev-std/runtime`（可选挂载 `~/.idevstd/packs` 到 `/opt/idev-std/packs`），设 `IDEV_STD_RUNTIME_ROOT=/opt/idev-std/runtime`（和 `IDEV_STD_PACKS_ROOT=/opt/idev-std/packs`）即可直接 `idevstd load` / `idevstd lint`。
  - 同步更新 `templates/docker-compose.readonly.mount.yml`。

### 7. 契约与 Schema 变更清单

| 位置 | 变更 |
|---|---|
| `schemas/workspace-manifest.schema.json` | `rule_pack` 支持字符串或旧对象；`standards_release`/`standards_revision` 保持可选并标注 deprecated |
| `schemas/catalog.schema.json`、`standards-catalog.json` | 移除 `capabilities`（或置空）与（若删 trusted）`agent_entrypoints.claude.trusted_launcher`；保留 `skills` 作为全量安装真源 |
| 新增 `schemas/skills-install.schema.json`（可选，或 Go struct 强校验） | 替代 `universal-skill-install.schema.json`，描述 `.idevstd-skills.json` |
| 删除废弃 Schema | `runtime-selection.schema.json`、`runtime-pickup-output.schema.json`、`universal-skill-install.schema.json`；若移除 trusted 一并删除 4 个 `trusted-launcher-*.schema.json` |
| `internal/route/dispatch.go` | `ScriptPaths` 新增 `validate_preflight`、`validate_handoff`，移除 `runtime_release_promotion` |
| `internal/route/errors.go` | 移除多版本相关错误码，新增 `IDEV_STD_RUNTIME_MISSING`、`IDEV_STD_SKILL_INSTALL_CONFLICT`、`IDEV_STD_SKILL_VERIFY_FAILED` |
| `scripts/validate_project.py` & `version-surfaces-v2.json` | 同步移除对已删脚本/多版本文面的检查，新增 4 个 Skill 自包含检查（禁止 `../../../../` 越界链接与直接 `python scripts/` 裸调用） |

## 关键流程

### 1. 首次安装（`idevstd setup`）

```text
idevstd setup [--pack <url>] [--agent <list>]
  1. 创建 ~/.idevstd/{cache,locks,packs}
  2. 将内嵌 runtime.bundle 解压到临时目录 .runtime-new-<tok> → 校验 catalog → 原子替换为 ~/.idevstd/runtime
  3. 若传 --pack <url>：登记 packs.<name>.source 并安装最新 tag 到 ~/.idevstd/packs/<name>
  4. 解析目标 Agent 目录列表（显式/配置/默认+探测），对每个目录执行 skills sync：
     - 检测到旧 .inhere-dev-standards-loader.json 时自动清理旧 shim
     - 物理复制 4 个最新自包含 Skill 并写入 .idevstd-skills.json
  5. 执行 idevstd check 输出各项 OK/WARN/FAIL
```

### 2. 日常更新（`idevstd update`）

```text
idevstd update
  1. 更新 core：
     - 若配置了 core.source：从 mirror 拉取最高 SemVer tag（或与内嵌 bundle 取更新者）
     - 否则使用当前二进制内嵌 bundle
     - 若目标 revision 与现有 runtime HEAD 一致则跳过，否则 staging 校验后原子替换 ~/.idevstd/runtime
  2. 更新所有已登记 packs：逐个拉取最高 SemVer tag，revision 变化时原子替换 ~/.idevstd/packs/<name>
  3. 自动执行 skills sync：将最新 4 个 Skill 同步覆盖到所有目标 Agent 目录并刷新 .idevstd-skills.json
  4. 输出更新摘要 JSON（core/packs/skills 各自 UPDATED|UNCHANGED）
```

### 3. 运行时加载（`idevstd load` / `idevstd lint`）

```text
Agent 读取本地 ~/.claude/skills/inhere-load-standards/SKILL.md（或其他 3 个 Skill）
  └─► 直接调用 idevstd load --delivery semantic --agent <universal|claude> --consumer-mode --task <class>
        └─► Go 定位唯一的 ~/.idevstd/runtime/plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/standards.py
              └─► 直接 exec（仅启动 1 次 Python）
                    ├─ 读取最近 standards.json（忽略旧 pin 字段；rule_pack 只取包名，读 ~/.idevstd/packs/<name>）
                    └─ 输出语义 payload + receipt（保留 FULL/DELTA/REUSED 与 session_fingerprint）
```

### 4. 单一目录更新的跨平台原子替换（含 Windows 处理）

在更新 `~/.idevstd/runtime` 或 `~/.idevstd/packs/<name>` 时：
1. 在同父目录下建 `.staging-<token>`，检出干净 detached commit，运行目标的 `standards.py doctor --consumer`（或 rule pack 校验）确保新副本有效。
2. 替换目录：
   - 先将旧 `runtime` 重命名为 `.old-<token>`，再将 `.staging-<token>` 重命名为 `runtime`，最后删除 `.old-<token>`；
   - 若第二步失败则回滚把 `.old-<token>` 改回 `runtime`；
   - Windows 上若旧目录被并发进程占用导致重命名失败，直接报错返回明确提示，不留下半残目录。

## 安全、数据、运维与回滚

- **安全**：
  - Skills 安装器拒绝根目录/`$HOME`/symlink/reparse 路径，只写入清单声明的 4 个 Skill 目录，绝不触碰用户其他 Skill；发现未知同名 `inhere-*` 目录默认 fail closed（除非显式 `--force`）。
  - 保留 `session_fingerprint`、payload `sha256`、`local_rules` 命令显式授权（`--allow-local-commands`）及发布前私有词扫描（`scan_private_terms.py`）。
  - 物理复制时排除 `scripts/`，避免 Agent 目录里残留可被直接误调的半完整脚本。
- **数据与迁移**：
  - **存量工作区**：无需立即修改 `standards.json`，新版直接兼容旧 pin 字段；用户可按需清理多余字段。
  - **旧 shim 迁移**：首次运行 `idevstd setup` / `idevstd update` / `idevstd skills sync` 自动识别 `.inhere-dev-standards-loader.json`，验证后移除旧 shim 并升级为全量 4 个 Skill。
  - **历史 releases 目录**：`idevstd` 不自动删除 `D:\work\inhere\runtime\idev-std-releases`；`idevstd check` 若检测到环境变量 `IDEV_STD_RELEASES_ROOT` 仍存在，输出一条提示性 `WARN` 引导清理。
  - **Codex 旧 plugin 缓存**：不再强依赖；若本机曾安装 Codex plugin，可在迁移后手动 `codex plugin remove inhere-dev-standards@...` 避免 Codex 里出现双份同名 Skill。
- **运维**：
  - 维护者日常改完规范后：`release_flow prepare --apply` → `tag --apply` → `build-idevstd.ps1 -HostOnly -BundleTag vX.Y.Z` → 覆盖 `idevstd.exe` → `idevstd update`，不再需要维护多版本目录和几十个工作区的 pin 提交。
- **回滚**：
  - 换回 `v1.6.0` 的 `idevstd.exe`（历史 `idev-std-releases` 仍在）+ 运行一次旧版 `idevstd setup` 即可完全回退；或执行 `idevstd skills uninstall` 清理已安装的全部 4 个 Skill。

## 决策

已按用户确认（2026-12-22：“可以，按推荐，出个调整设计”）定稿的核心决策：
- **D1 单版本存储**：本机核心与规则包均改为单份最新副本（`~/.idevstd/runtime/` 与 `~/.idevstd/packs/<name>/`），移除 `<SemVer>` 多版本集合与 `stable` 指针。
- **D2 Go 原生全量物理复制 Skills**：4 个完整最新 Skill 物理复制到目标 Agent 目录，排除依赖 `PLUGIN_ROOT` 的 `scripts/`，由 `.idevstd-skills.json` 追踪所有权并自动平滑接管旧版 `.inhere-dev-standards-loader.json` shim。
- **D3 目标目录策略**：默认覆盖 `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills` + 自动探测 `$HOME` 下已存在的已知 Agent 目录（`.cursor`、`.kimi-code`、`.suga`、`.pi`、`.gemini`），并允许通过 `config.json` 的 `skills.targets` 或命令行 `--agent` 显式覆写。
- **D4 统一 `idevstd` 脚本入口与 Skill 自包含**：把 [supmode-continuation-hooks-contract.md](supmode-continuation-hooks-contract.md) 迁入 `inhere-run-supmode/references/`，把 `validate_preflight` / `validate_handoff` 加入 `idevstd script` 白名单，4 个 `SKILL.md` 统一走 `idevstd` 命令。
- **D5 工作区 `standards.json` 向下兼容**：新写入去版本 pin，`rule_pack` 写包名字符串；读取时兼容旧版 `standards_release`/`standards_revision` 与对象型 `rule_pack`。
- **D6 Docker 单目录简化**：容器改为只读挂载单一 `/opt/idev-std/runtime`（和可选 `/opt/idev-std/packs`）并放入 `idevstd` 二进制，移除镜像内 `runtime_locator.py`。

## 待确认事项

- **Q1 `trusted_launcher` 是否一并移除**（默认按推荐：**一并移除**）：移除 `trusted_launcher.py`（1160 行）、`verify_trusted_launcher_evidence.py`、4 个 trusted schema 和 `idevstd trusted` 子命令，可使代码与测试量大幅下降。如你仍有依赖 `idevstd trusted` 的场景，批准时说明“保留 trusted_launcher”，计划阶段改为直连单一 `runtime/` 即可。
- **Q2 版本号定为 `2.0.0` 还是 `1.7.0`**：因移除了 `upgrade`/`sync`/`workspaces`/`releases`/`locate`/`skill-shims` 等子命令并变更了本机存储布局，建议定为 `2.0.0`（Go `cmd/idevstd/VERSION` 同步升级）。

## 结论与人工计划 Gate

本设计把 `idevstd` 从“多版本集合 + 工作区 pin + 双跳 discovery shim”收敛为“单版本最新 Runtime + 全量直装自包含 Skills + 无 pin 轻量工作区”，彻底解决多 Agent 找不到 `inhere-*` Workflow Skills 的问题，并大幅精简 Go/Python 代码与发版流程，同时保持对存量工作区 `standards.json` 的零改动兼容。

- 当前状态：`Draft 0.1`，尚未进入规划或实施。
- 按 `SR1107` 与 `SR1409`（本机工具档），本设计需完成一轮合并轴评审并获你明确批准后，再进入实施计划（Planning）阶段；批准设计仅授权进入规划，不授权实施。
- 若你认可本设计（及 Q1/Q2 建议），回复如「批准本设计，进入规划（Q1/Q2 按建议）」即可进入规划阶段。
