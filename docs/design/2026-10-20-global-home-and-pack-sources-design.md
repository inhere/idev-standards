<!-- template_id: design; template_version: 1.1.1 -->
# 全局目录与规则包来源（E4） 设计

> 状态：Draft 0.1 / 待用户批准

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-10-20 | Claude | 初稿，写入用户决定：全局目录 `~/.idevstd`（Windows 同）；规则包来源记在全局配置，不进工作区 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 背景与目标

思考模式 RIGOROUS。1.0.0 的规则包使用门槛过高：使用者要理解 releases root、包仓库 tag、`runtime_release_promotion.py --pack`、`release_flow adopt` 与 revision pin，并手工设置 `IDEV_STD_RELEASES_ROOT`。实际期望是“配置一次包仓库地址，初始化一下就能用”。

2026-10-20 用户决定：

1. 工作区是个人私有的，开发习惯各不相同，不以“团队共享工作区配置”为前提。
2. 新增默认全局目录 `~/.idevstd`，Windows 同样是 `%USERPROFILE%\.idevstd`。
3. 包仓库地址记在全局 idevstd 配置里，不在每个工作区重复记录。

用户可见结果：

```bash
idevstd pack source company <包仓库 git 地址>   # 每台机器一次
idevstd init --profile company:go-backend       # 每个工作区一次，缺包时自动安装
idevstd pack update                             # 想升级时
```

不设任何环境变量即可工作；`idevstd load` 的行为与身份校验不变。

## 范围与非目标

| 项 | 范围 |
|---|---|
| G1 全局目录 | `~/.idevstd/` 成为默认根：`config.json`、`releases/`（默认 releases root）、`cache/` |
| G2 配置 | 配置文件迁到 `~/.idevstd/config.json`，增加 `packs` 段记录包来源；旧位置只读兼容 |
| G3 安装包 | `idevstd pack install <name>[@<version>]`：从全局来源拉取 tag，经现有 `--pack` promotion 发布到 `releases/packs/<name>/<version>` |
| G4 初始化 | `idevstd init` 接受包 Profile，缺包时自动安装并写入 pin |
| G5 升级 | `idevstd pack update`：安装最新 tag，展示规则差异，确认后改 pin 并重新渲染托管块 |
| G6 核心 runtime | `idevstd install` 与 `pack install` 默认装到 `~/.idevstd/releases` |

非目标：`load`/`resolve` 联网；多规则包；trusted 支持规则包；包来源签名校验（以 revision pin 为准）；GUI。

## 已确认事实

| 项 | 事实 |
|---|---|
| 当前配置 | `internal/route/config.go`：`~/.config/idev-std/config.json`（或 `IDEV_STD_CONFIG`），扁平字符串 map，键限 `releases_root`/`python`/`default_release`，环境变量优先 |
| releases root 优先级 | `--releases-root` > `IDEV_STD_RELEASES_ROOT` > 配置；都没有时报 `IDEV_STD_RELEASES_ROOT_MISSING` |
| 子进程环境 | idevstd 把解析出的 releases root 经 `extraEnv` 传给 Loader，因此 Loader 侧 `_load_rule_pack` 读 env 的逻辑无需改 |
| 包位置 | Loader 固定读 `$IDEV_STD_RELEASES_ROOT/packs/<name>/<release>`，校验 clean、detached、HEAD 等于 pin revision |
| 包发布 | `runtime_release_promotion.py --pack --validator-release <核心版本>` 以本地包仓库为来源，preview + `apply --staging-token` 两步 |
| 初始化 | `standards.py init` 拒绝包 Profile（“written by adopt”）；包 pin 只能经 `release_flow adopt --rule-pack` 写入 |

## 设计

### G1 全局目录

```text
~/.idevstd/                       # IDEV_STD_HOME 可覆盖
  config.json
  releases/                       # 默认 releases root
    <version>/                    # 核心 runtime
    packs/<name>/<version>/       # 规则包
    stable                        # 现有 stable 指针
  cache/packs/<name>.git          # 包仓库的 bare 镜像，只用于拉取 tag
```

releases root 优先级变为：`--releases-root` > `IDEV_STD_RELEASES_ROOT` > 配置 `releases_root` > `~/.idevstd/releases`。不再出现 `IDEV_STD_RELEASES_ROOT_MISSING`（home 无法确定时除外）。已设置环境变量或配置的机器行为不变。

### G2 配置

`~/.idevstd/config.json` 从扁平 map 扩展为：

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

- 读取顺序：`IDEV_STD_CONFIG` > `~/.idevstd/config.json` > 旧 `~/.config/idev-std/config.json`（只读，`idevstd config` 输出提示迁移）。
- `idevstd config migrate` 把旧文件内容写到新位置，不删旧文件。
- `idevstd pack source <name> <url>` 写 `packs.<name>.source`；`idevstd pack source` 列出全部。
- 工作区 `standards.json` 的 `rule_pack` 保持 `name`/`release`/`revision`，不记来源：pin 是身份，来源是取货地址。

### G3 安装包

`idevstd pack install <name>[@<version>]`：

1. 读 `packs.<name>.source`，缺失报 `IDEV_STD_PACK_SOURCE_MISSING` 并给出 `idevstd pack source` 命令。
2. `git clone --mirror` 或 `git fetch --tags --prune-tags` 到 `cache/packs/<name>.git`。
3. 版本：显式给出则用 `v<version>` tag；省略时取最高 semver tag。
4. 以缓存镜像为来源，调用当前核心 runtime 的 `runtime_release_promotion.py --pack` 走 preview → apply，结果落到 `releases/packs/<name>/<version>`。目标已存在且 revision 相同视为已安装；revision 不同报错（tag 被移动），不覆盖。
5. 输出 `name`、`version`、`revision`、验证结果。

`idevstd pack install --workspace <dir>` 按工作区 pin 安装（新机器恢复用），并核对 tag 解析出的 revision 等于 pin。

### G4 初始化

`idevstd init --profile company:go-backend [--pack-version <v>]`：

1. 识别包 Profile 前缀 `company`，若该包无已安装版本则执行 G3（init 是显式命令，允许联网）。
2. 用已安装包的 manifest 校验 Profile 存在，写入 `profiles` 与 `rule_pack` pin。
3. 渲染托管块，与现有 init 一致。

`standards.py init` 取消“拒绝包 Profile”，增加 `--rule-pack <name>@<version>`，由 idevstd 传入；核心 Profile 的 init 行为不变。

### G5 升级

`idevstd pack update [--workspace <dir>] [--to <version>] [--yes]`：

1. 拉取 tag，安装目标版本（默认最新）。
2. 用 `rule_snapshot` 比较当前 pin 与目标版本：新增、删除的规则 ID，正文变化的规则 ID。
3. 展示差异；`--yes` 或交互确认后改写 pin 并重新渲染托管块（复用 adopt 的写入逻辑）。
4. 不删除旧版本目录。

### `load` 不联网

`load`/`resolve` 保持离线。包缺失时 `RULE_PACK_MISSING` 的恢复动作改为一条命令：`idevstd pack install <name>@<version>`。核心 runtime 缺失同理指向 `idevstd install`。

## 迁移

- 本机已有 `IDEV_STD_RELEASES_ROOT=D:\work\inhere\runtime\idev-std-releases`，优先级高于默认目录，行为不变；是否改用 `~/.idevstd/releases` 由用户决定（Q2）。
- 旧配置文件只读兼容，至少保留到下一个主版本。
- 现有 6 个工作区的 pin 不变，不需重新 adopt。

## 版本

核心 Standards 1.1.0（init 接受包 Profile、错误恢复动作文本），idevstd 0.4.0。均为新增能力，旧 pin 与旧配置可继续使用。

## 测试

- Go：home 默认目录与优先级、配置读取顺序与迁移、`packs` 段读写、`pack install` 用本地 file:// 仓库做来源（tag 选择、已安装、tag 移动报错）、`init` 缺包自动安装。
- Python：`init --rule-pack` 写 pin、拒绝未知包 Profile；`RULE_PACK_MISSING` 文案。
- 端到端：空 HOME 下 `idevstd install` → `pack source` → `init --profile <pack>:<p>` → `load` 返回 FULL 且含包规则。

## 待用户决定

| 编号 | 问题 | 建议 |
|---|---|---|
| Q1 | `load` 缺包时是否自动拉取 | 不自动，提示一条命令；保持 load 离线、可预测 |
| Q2 | 本机 releases 是否迁到 `~/.idevstd/releases` | 暂不迁，现有环境变量继续生效；新机器用默认目录 |
| Q3 | 配置文件是否迁到 `~/.idevstd/config.json` | 迁，旧位置只读兼容并提示 |
| Q4 | 覆盖变量名 | `IDEV_STD_HOME`，沿用 `IDEV_STD_*` 前缀 |
