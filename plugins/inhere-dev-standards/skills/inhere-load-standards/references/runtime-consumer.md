# Runtime Consumer

仅在定位 runtime root、运行 consumer doctor、更新本机 runtime/规则包或配置 Docker 时读取本文件。PATH 入口 `idevstd` 直接派发到本机唯一的 runtime，不再经过 Locator 二次启动，也不核对 release 身份或解析 Profile。二进制放在宿主已有的 PATH 工具目录（Docker 镜像内同样提供 `idevstd`），不新增 PATH 项。

## 单版本目录布局

本机只保留一份最新核心 runtime 与每个规则包一份最新副本：

```text
~/.idevstd/                 # IDEV_STD_HOME 可覆盖
  config.json               # 全局配置
  runtime/                  # 唯一最新核心 checkout（含 plugins/inhere-dev-standards/）
  packs/<name>/             # 每个外部规则包唯一最新 checkout
  cache/                    # bare mirror（仅 core.source / packs.<name>.source 更新时用）
  locks/                    # 更新串行锁
```

路径解析优先级（Go 与 Python 一致）：

- Runtime 根：`--runtime-root` > `IDEV_STD_RUNTIME_ROOT` > `config.json` 的 `runtime_root` > `$IDEV_STD_HOME/runtime` > `~/.idevstd/runtime`。
- Packs 根：`IDEV_STD_PACKS_ROOT` > `$IDEV_STD_HOME/packs` > `~/.idevstd/packs`；规则包目录为 `<PacksRoot>/<name>`。

`config.json` 允许 `python`、`runtime_root`、`core.source`、`packs.<name>.source`、`skills.targets`；旧键 `releases_root`、`default_release` 读取时忽略，由 `idevstd check` 输出清理 WARN。`--release` 与 `stable` 指针已废弃。

## 生命周期命令

- `idevstd setup [--pack <url>] [--agent <list>] [--no-skills]`：首次初始化 `~/.idevstd`，安装内嵌最新 `runtime/`，可选登记并拉取 pack，全量安装 4 个 Skills 到目标 Agent 目录，最后运行 `check`。
- `idevstd install [--from <dir>]`：安装或替换 `runtime/`（默认内嵌 bundle；`--from` 支持维护者从本地源码仓库安装），先 staging 校验再原子替换。
- `idevstd update [--core-only | --packs-only | --skills-only]`：一站式更新 core、已登记 packs，并同步全部目标 Agent 目录的 Skills。
- `idevstd skills install|sync|verify|uninstall [--agent <list>] [--target <dir>] [--force]`：Go 原生把 4 个自包含 Skill（跳过 `scripts/`）物理复制到目标 Agent skills 目录，并以目录根的 `.idevstd-skills.json` 清单校验所有权；首次运行自动接管旧 `.inhere-dev-standards-loader.json` shim；未受管的同名 `inhere-*` 目录按冲突拒写（`IDEV_STD_SKILL_INSTALL_CONFLICT`），只写清单内文件，不触碰用户其他 Skill。
- `idevstd pack add|update|use|list`、`idevstd init`、`idevstd check`：管理规则包、初始化工作区与只读自检；`check` 逐项给出修复命令。

先运行 `idevstd doctor --consumer --standards-root <runtime-plugin-root>`（等价于直接调用该 runtime 的 `standards.py doctor`）。consumer 对所有任务都要求 Git identity、clean tree、自包含真实 `.git` object database，以及 Resolver code root 与 standards root 一致。`source-checkout` 只用于中央维护；`unavailable` 或 linked/外部 object store 均不能消费。`--consumer-mode` 依然要求干净副本，防止开发态脏改动污染会话；已经加载的 conversation/context 不会自动替换，必须新加载并重做 session Gate。

`standards.json` 不再记录核心或规则包的版本号/revision：旧 `standards_release`、`standards_revision` 与对象型 `rule_pack` 读取时忽略并零修改兼容，新工作区写入 `rule_pack` 包名字符串。

`load`/`resolve` 等只读命令从不联网、不探测目录；`setup`/`install`/`update`/`skills`/`init`/`pack add|update|use` 在写入前先做原子创建探测，只读挂载或容器目录不支持时（如只读挂载的 runtime）报 `IDEV_STD_HOST_EXECUTION_REQUIRED`，`next` 是主机上可直接运行的同一命令，不得在容器内绕过。缺核心或规则包的唯一恢复是 `idevstd update`（规则包用 `idevstd pack update [name]`）；自检用 `idevstd check`。

## Docker

镜像只需放入 `idevstd` 二进制；主机只读挂载 `~/.idevstd/runtime` 到 `/opt/idev-std/runtime`（可选挂载 `~/.idevstd/packs` 到 `/opt/idev-std/packs`），并设置：

```text
IDEV_STD_RUNTIME_ROOT=/opt/idev-std/runtime
IDEV_STD_PACKS_ROOT=/opt/idev-std/packs
```

不要挂载开发中的 source checkout。工作区与中央目录分离，运行产物仅写工作区 `tmp/idev-std/`。host/container 可有不同物理 scope/domain digest，但相同可信内容应保持既定 fingerprint parity；不得用环境变量、mtime 或目录 hash 替代 Resolver 校验。
