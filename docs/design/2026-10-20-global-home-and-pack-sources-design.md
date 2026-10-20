<!-- template_id: design; template_version: 1.1.1 -->
# 全局目录与规则包来源（E4） 设计

> 状态：Draft 0.2 / 已批准进入计划（2026-10-20 用户：“批准 E4 设计 0.2”）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-10-20 | Claude | 初稿，写入用户决定：全局目录 `~/.idevstd`（Windows 同）；规则包来源记在全局配置，不进工作区 |
| 0.2 | 2026-10-20 | Claude | 按独立易用性审核 E4R-1..14 修订：init 改由 idevstd 编排（E4R-1）；install 写 stable、init 缺核心时离线自装（E4R-2）；新增 `pack use` 与 runtime 内 `pin` 命令，用目标 release 执行（E4R-3、E4R-4）；包安装改为 staging 非 bare detached clone（E4R-5）；`pack add <url>` 从 manifest 取包名（E4R-6）；Python 侧同样回落默认目录（E4R-7）；新增 `setup`、`check`（E4R-8）；git 非交互与错误码（E4R-9）；容器与主机分工（E4R-10）；validator 版本与 `core_min`（E4R-11）；配置结构化与新错误码（E4R-12）；`pack-diff` 比较已安装包（E4R-13）；文件锁与 tag 删除（E4R-14）；`idevstd script validate_document`；补齐模板必需章节 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 背景与目标

思考模式 RIGOROUS。1.0.0 的规则包使用门槛过高：使用者要理解 releases root、包仓库 tag、`runtime_release_promotion.py --pack`、`release_flow adopt` 与 revision pin，并手工设置 `IDEV_STD_RELEASES_ROOT`。实际期望是“配置一次包仓库地址，初始化一下就能用”。scope freeze：G1–G9；review budget：独立易用性审核已用 1 轮；停止条件：用户批准。

2026-10-20 用户决定：

1. 工作区是个人私有的，开发习惯各不相同，不以“团队共享工作区配置”为前提。
2. 新增默认全局目录 `~/.idevstd`，Windows 同样是 `%USERPROFILE%\.idevstd`。
3. 包仓库地址记在全局 idevstd 配置里，不在每个工作区重复记录。
4. 审核目标：降低使用门槛，方便使用者。

用户可见结果：使用者只需知道下面几条命令，不需要理解 releases root、revision、promotion、staging token、托管块：

```bash
idevstd setup --pack <包仓库 git 地址>        # 每台机器一次
idevstd init --profile company:go-backend      # 新工作区
idevstd pack use company:go-backend            # 已绑定的工作区加包
idevstd pack update                            # 升级包
idevstd sync                                   # 换机器后按工作区 pin 装齐
```

## 范围与非目标

| 项 | 范围 |
|---|---|
| G1 全局目录 | `~/.idevstd/`：`config.json`、`releases/`（默认 releases root）、`cache/`、`locks/`；Go 与 Python 同一解析规则 |
| G2 配置 | 结构化配置，增加 `packs` 段；旧 `~/.config/idev-std/config.json` 首次写配置时自动迁移 |
| G3 首次配置 | `idevstd setup`：建目录、离线安装内嵌核心并写 stable、登记包、装用户级 shim、运行 `check` |
| G4 包来源与安装 | `idevstd pack add <url>`、`pack install`、`sync` |
| G5 绑定 | `idevstd init` 由 Go 编排；`idevstd pack use` 给已绑定工作区加包或换 Profile |
| G6 升级 | `idevstd pack update`（规则差异 + 确认）；`idevstd upgrade` 升级核心 pin |
| G7 自检 | `idevstd check`：逐项检查并给出一条修复命令 |
| G8 脚本入口 | `idevstd script validate_document` |
| G9 容器 | 写入类命令在只读或不可写的 releases root 上给出主机命令 |

非目标：`load`/`resolve` 联网；多规则包；trusted 支持规则包；包签名校验（以 revision pin 为准）；Codex Plugin 自动安装（仍走官方流程，`check` 只报告）；GUI；放宽 clean、detached、revision pin、fail closed 任一身份校验。

## 已确认事实

| 项 | 事实 |
|---|---|
| 配置 | `internal/route/config.go:35-60`：`~/.config/idev-std/config.json`（或 `IDEV_STD_CONFIG`），纯字符串 map，键限 `releases_root`/`python`/`default_release`；解析错误复用 `IDEV_STD_RELEASES_ROOT_MISSING`（:42-100） |
| releases root | `--releases-root` > `IDEV_STD_RELEASES_ROOT` > 配置，都没有报 `IDEV_STD_RELEASES_ROOT_MISSING`（`internal/route/root.go:10-25`）；Python 侧 Locator（`runtime_locator.py:333`）与 `_load_rule_pack`（`standards.py:1272-1277`）只读环境变量 |
| 无 pin 目录 | `commands.go:236-243` 回落 `default_release`，默认 `stable` 指针文件；只有 `release_flow` 写它（`release_flow.py:953`），`idevstd install`（`install.go`）不写 |
| 路由 | idevstd 把 Loader 命令按工作区 pin 选 release 后零翻译转发（`commands.go:229-249,316-321`） |
| init | `standards.py:2881-2895`：`--workspace` 必须绝对路径，默认 dry-run，从 releases root apply 需 `--expected-revision` 与 `--pin-current-revision`；拒绝包 Profile（:2623）；已存在且不同的 `standards.json` 报 `INIT_TARGET_CONFLICT`（:2700-2712） |
| adopt | `release_flow adopt` 依赖中央源码仓库的 tag，并改写 `standards_release`（`release_flow.py:714-728`），不适合使用者 |
| 包加载 | `$IDEV_STD_RELEASES_ROOT/packs/<name>/<release>`，独立仓库根、clean、detached、HEAD 等于 pin revision（`standards.py:1259-1310`）；包名须等于 manifest `name`，Profile 前缀须等于包名（:1201、:1350） |
| promotion | 来源须为真实 `.git` 目录、detached、clean、HEAD 等于 `--revision`、无 alternates（`runtime_release_promotion.py:224-270`）；`--pack` 校验 `packs/<name>` 与 manifest 一致（:499-504） |
| 内嵌安装 | `install.go:82-90` 在 staging 里做非 bare detached clone 再交给 promotion |
| 脚本白名单 | `commands.go:31-34` 只含 `<plugin-root>/scripts/` 下 6 个脚本；`validate_document.py` 位于 `skills/inhere-doc-workflow/scripts/`，`SKILL.md:80` 以相对 Skill 目录的路径书写，2026-10-20 有会话因此误判“未随附” |
| 前置依赖 | 二进制需自行 `--bundle-tag` 构建（`install.md:227`）；agent 发现规范需 shim 与 Codex 缓存（`install.md:305`）；Python ≥ 3.11 |

## 总体方案

一句话：**使用者只和 idevstd 打交道，idevstd 在内部把现有的 promotion、init、pin、身份校验串起来**。所有身份校验仍由所选 release 的 Python 代码执行，idevstd 只负责编排、默认值和提示。

原则：

- 默认值优先：工作区默认当前目录；releases root 默认 `~/.idevstd/releases`；init 默认 pin revision；包名从 manifest 读。
- 一次确认：写入类命令内部先 preview，展示人能看懂的摘要，确认（或 `--yes`）后用 preview 得到的 revision apply，不暴露 staging token。
- 每个失败一条恢复命令：错误输出的最后一行固定为 `next: <命令>`。
- 离线可预测：`load`/`resolve` 不联网；联网只发生在 `setup`、`pack add/install/update`、`sync`、需要装包的 `init`/`pack use`。

## 架构

### 全局目录

```text
~/.idevstd/                       # IDEV_STD_HOME 可覆盖
  config.json                     # IDEV_STD_CONFIG 只覆盖这个文件的位置
  releases/                       # 默认 releases root
    <version>/                    # 核心 runtime
    packs/<name>/<version>/       # 规则包
    stable                        # stable 指针
  cache/packs/<name>.git          # bare 镜像，只用于取 tag 和对象
  locks/                          # 文件锁
```

releases root 优先级（Go 与 Python 相同）：`--releases-root` > `IDEV_STD_RELEASES_ROOT` > 配置 `releases_root` > `$IDEV_STD_HOME/releases` > `~/.idevstd/releases`。Python 侧在 `runtime_locator.py` 与 `_load_rule_pack` 实现同一回落，托管块里“直接运行 Locator”的回退路径因此在不设环境变量时仍可用。

### 配置

```json
{
  "releases_root": "...",
  "python": "...",
  "default_release": "stable",
  "packs": {
    "company": { "source": "git@<host>:<group>/<rules-repo>.git" }
  }
}
```

- Go 侧改为结构体解析；未知键、类型错误报新错误码 `IDEV_STD_CONFIG_INVALID`。
- 读取：`IDEV_STD_CONFIG` > `$IDEV_STD_HOME/config.json` > 旧 `~/.config/idev-std/config.json`（只读）。第一次写配置时把旧内容一并写入新文件，不删旧文件；`check` 提示旧文件可删。
- 工作区 `standards.json` 的 `rule_pack` 仍只有 `name`/`release`/`revision`：pin 是身份，来源是取货地址。

### 新增 runtime 能力（Standards 1.1.0）

| 命令 | 作用 |
|---|---|
| `standards.py init --rule-pack <name>@<ver>` | 接受包 Profile，写入 `rule_pack` pin |
| `standards.py pin` | 对已绑定工作区改写 `standards_release`/`standards_revision`/`profiles`/`rule_pack` 并重新渲染托管块；preview/apply 两步，apply 需 preview 的 revision |
| `standards.py pack-diff --from <dir> --to <dir>` | 比较两个已安装包：新增、删除、正文变化的规则 ID |

idevstd 执行 `pack use`、`upgrade`、`pack update` 时，路由到**目标 release**（已安装的最高版本或 `--to` 指定版本，且 ≥ 1.1.0），不是工作区当前 pin 的 release。工作区 pin 在 1.0.0 也能直接迁移，不会因为旧 Loader 不认识新参数而失败。

`rule-pack.json` 增加可选 `core_min`；安装和 pin 时若核心版本低于它，报错并给出 `idevstd upgrade`。

### idevstd 命令

| 命令 | 内部步骤 |
|---|---|
| `setup [--pack <url>]` | 建目录；内嵌核心未安装则离线 install 并写 stable；有 `--pack` 则 `pack add`；装用户级 skill shim；运行 `check` |
| `pack add <url>` | `git ls-remote` 验证可访问；取最新 semver tag 的 `rule-pack.json` 读包名；写 `packs.<name>.source`；同名不同地址需 `--replace` |
| `pack install <name>[@<ver>]` | 加锁；fetch 到 bare 镜像（已有所需 tag 则不联网）；在 staging 做非 bare detached clone（不用 `--shared`/`--reference`）；交给 `runtime_release_promotion.py --pack` preview/apply；validator 用工作区 pin 的核心，独立安装时用 stable |
| `init [--profile ...] [--yes]` | 缺核心则离线 install；有包 Profile 且缺包则 `pack install`；preview → 摘要 → 确认 → apply（带 revision，默认 pin） |
| `pack use <name>:<profile>... [--yes]` | 缺包则安装；目标 release 的 `pin` preview → 摘要 → 确认 → apply |
| `pack update [--to <ver>] [--yes]` | 安装目标版本；`pack-diff` 展示差异；确认后 `pin` |
| `upgrade [--to <ver>] [--yes]` | 核心升级：安装内嵌或指定版本，`pin` 改写核心 pin |
| `sync` | 按当前工作区 pin 安装核心与包并核对 revision |
| `check` | 见“关键流程” |
| `script validate_document ...` | 映射到 `skills/inhere-doc-workflow/scripts/validate_document.py` |

## 关键流程

### 新机器首次使用

```text
下载 idevstd（内嵌核心）放进 PATH
idevstd setup --pack git@<host>:<group>/<rules-repo>.git
cd <工作区>; idevstd init --profile company:go-backend
```

`setup` 后不需要任何环境变量。内嵌核心离线安装；只有包需要联网。

### 已有工作区

- 未绑定：`idevstd init --profile company:go-backend`。
- 已绑定（含本机现有 6 个工作区）：`idevstd pack use company:go-backend`。

### 换机器

`idevstd setup --pack <url>`，然后在工作区里 `idevstd sync`。上游删除了 pin 对应的 tag 时报 `IDEV_STD_PACK_TAG_MISSING`，说明 pin 的版本已不可取，`next:` 给出 `idevstd pack update`。

### git 访问

- 所有 git 调用设置 `GIT_TERMINAL_PROMPT=0`，SSH 设置 `BatchMode=yes`，agent 环境不会卡在凭据提示上。
- 失败报 `IDEV_STD_PACK_FETCH_FAILED`，附“SSH 用 `ssh -T git@<host>` 检查密钥，HTTPS 配置凭据助手”。
- `locks/pack-<name>.lock` 串行化同一包的 fetch 与 install。

### `check`

逐项检查并给出修复命令：idevstd 版本、git 可用、Python ≥ 3.11、全局目录可写、releases root 来源（flag/env/config/默认）、stable 指针、已登记包的访问、当前工作区 pin 的核心与包是否已安装、shim 是否就位、Codex 缓存是否匹配（只报告，修复走官方流程）、旧配置文件。

### 容器

容器里通过 `IDEV_STD_RELEASES_ROOT` 指向挂载的主机目录，不使用容器内的 `~/.idevstd`。写入类命令发现 releases root 只读或不可写时，报 `IDEV_STD_HOST_EXECUTION_REQUIRED`，`next:` 给出可在主机直接运行的命令。

### 错误恢复

| 错误 | `next:` |
|---|---|
| `RULE_PACK_MISSING` | `idevstd sync` |
| 核心 runtime 缺失 | `idevstd sync`（内嵌版本则离线） |
| `IDEV_STD_PACK_SOURCE_MISSING` | `idevstd pack add <url>` |
| `IDEV_STD_PACK_FETCH_FAILED` | 访问检查命令 |
| `IDEV_STD_PACK_TAG_MOVED` | 联系包维护者；不覆盖已安装版本 |
| `IDEV_STD_CONFIG_INVALID` | 指出文件与键 |
| 核心低于包的 `core_min` | `idevstd upgrade` |

## 决策

| 编号 | 决策 | 理由 |
|---|---|---|
| E4-D1 | 编排放在 Go，身份校验留在 runtime Python | 使用者面对一个命令；校验逻辑不复制 |
| E4-D2 | 迁移命令路由到目标 release | 旧 pin 的 Loader 不认识新参数 |
| E4-D3 | 包名来自 manifest，不让用户起名 | promotion 与 Loader 都以 manifest 名为准 |
| E4-D4 | `load` 不联网，恢复统一为 `idevstd sync` | 加载可预测；一条命令覆盖核心与包 |
| E4-D5 | 新增 `check` 而不扩展现有 `doctor` | `doctor` 是转发给 Loader 的 consumer 诊断，语义不混 |
| E4-D6 | 本机现有 releases root 不迁 | 环境变量优先级更高，行为不变 |
| E4-D7 | 配置首次写入时自动迁移 | 用户不必知道有迁移这回事 |
| E4-D8 | 覆盖变量 `IDEV_STD_HOME` | 沿用 `IDEV_STD_*` 前缀 |
| E4-D9 | `release_flow adopt` 保留给维护者 | 使用者用 `pack use`/`upgrade` |

## 安全与回滚

- clean、detached、self-contained、revision pin、fail closed 均不变；新命令只是用默认值和编排调用现有 promotion 与 Loader。
- tag 被移动：已安装版本不覆盖，报 `IDEV_STD_PACK_TAG_MOVED`。
- `pin`/`init` 写入前都有 preview；写入失败不留下半改的 `standards.json`（沿用现有原子写）。
- 回滚：工作区 `git revert` pin 提交即可；已安装的 release 与包目录不删除。

## 版本

Standards 1.1.0（`init --rule-pack`、`pin`、`pack-diff`、Python 默认目录、`core_min`、托管块文本），idevstd 0.4.0（内嵌 1.1.0）。旧 pin、旧配置、旧环境变量均继续有效。

## 测试

- Go：home 与优先级、配置结构化与自动迁移、`IDEV_STD_CONFIG_INVALID`、`pack add`（file:// 仓库：取名、同名冲突）、`pack install`（tag 选择、已安装、tag 移动、tag 删除、锁、`GIT_TERMINAL_PROMPT`）、`init`/`pack use` 的 preview→apply 编排与 `--yes`、只读 releases root 的主机命令、`script validate_document`。
- Python：`init --rule-pack`、`pin`（含从 1.0.0 pin 迁移）、`pack-diff`、默认目录回落、`core_min`。
- 端到端：空 HOME、无环境变量：`setup --pack file://...` → `init --profile <pack>:<p> --yes` → `load` FULL 含包规则 → `pack update --yes` → `load` 新 fingerprint。

## 待确认事项

| 编号 | 问题 | 建议 |
|---|---|---|
| Q1 | `load` 缺包时是否自动拉取 | 不自动，`next: idevstd sync`（E4-D4） |
| Q2 | 本机 releases 是否迁到 `~/.idevstd/releases` | 暂不迁（E4-D6） |
| Q3 | 配置文件迁到 `~/.idevstd/config.json` | 迁，首次写入时自动（E4-D7） |
| Q4 | 覆盖变量名 | `IDEV_STD_HOME`（E4-D8） |
| Q5 | 同事如何获得二进制 | GitHub Release 发布内嵌核心的三平台二进制；包地址只在各人全局配置，不进公开二进制 |
| Q6 | `setup` 是否默认安装用户级 skill shim | 默认安装，`--no-shims` 关闭 |

## 结论与人工计划 Gate

本设计在用户批准后进入实施计划。实施中的 tag、release、publish、push 与业务工作区迁移（`pack use`/`upgrade`）仍按 AGENTS.md 逐项授权。
