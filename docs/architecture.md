# IDEV-STD 架构概览

IDEV-STD 把面向 AI 编码 Agent 的开发规范集中维护，以“已发布、不可变的 runtime
release + 工作区 pin”的方式交付给各个工作区。本文说明各部分的职责与边界；命令细节见
[`README.md`](../README.md)，安装与发版见 [`runbook/install.md`](runbook/install.md)、
[`runbook/release.md`](runbook/release.md)。

## 三层隔离

| 层 | 是什么 | 谁写 |
|---|---|---|
| 源码仓库 | 本仓库的开发 checkout：规则、Profile、Loader、Skill、测试 | 维护者 |
| runtime release | `<releases-root>/<SemVer>`：从 release tag 克隆出的 clean、detached、自包含 Git 仓库，只读、不可覆盖 | `release_flow publish`（经 promotion 原子创建） |
| 工作区 | 业务项目根下的 `standards.json`：pin `standards_release` 与 `standards_revision`，选择 Profile | 使用者：`idevstd init`/`pack use`/`pack update`/`upgrade`；维护者：`release_flow adopt` |

Agent 只消费 runtime release，不消费开发 checkout，也不把插件缓存当作规范来源。

## 规范内容

- **规则**：`plugins/inhere-dev-standards/references/rules-*.md`，每条规则有稳定 ID（如 `SR1301`、`GR101`），
  正文只在这里维护。
- **模块**：`standards-catalog.json` 把规则文件登记为模块，并声明它在哪些任务类（`explain`、`design`、
  `implement`、`review` 等）加载。
- **Profile**：`profile-*.json` 只组合模块，可继承其他 Profile，不复制正文。核心提供 `ai-workspace`
  与 `go-tools`。
- **Workflow Skill**：`skills/` 下的低频长流程（设计、计划、评审、交接、长时执行），由规则在需要时路由过去。

## 加载链路

```text
idevstd（PATH 固定入口，Go）
  → runtime_locator.py（按工作区 pin 在 releases root 中选定 release，校验身份）
  → 该 release 自己的 standards.py（Loader/Resolver）
  → semantic payload（单一 payload.md + 短 receipt，带 sha256）
```

- `idevstd` 只负责定位与转交，不解析规则，不校验身份；身份由所选 release 的 Locator 与 Loader 判定。
- Loader 按 Profile 与任务类解析出有效规则集合，生成 session fingerprint；Agent 完整读取 payload
  并核对 hash 后才算加载成功，变更前用 `resolve --response verify` 复核。
- 同一会话内任务变化可走 `REUSED`/`DELTA` 交付，避免重复读取；任何上下文丢失都回到 `FULL`。

## 外部规则包

领域规则（后端服务、数据库、中间件、部署等）不进入核心，可放在独立的规则包仓库：

```text
<rule-pack-repo>/
  rule-pack.json            # name、version、可选 core_min、modules、profiles
  references/rules-*.md     # 包规则，规则 ID 与核心不冲突
  references/profile-*.json # 只能继承核心 Profile、只能列包内模块
```

- 来源：使用者把包仓库地址登记在全局配置（`packs.<name>.source`，包名取自 `rule-pack.json`），
  不写进工作区。`idevstd` 用非交互 git 拉取 tag，在 staging 里做非 bare detached clone，再交给
  `runtime_release_promotion.py --pack` 发布到 `<releases-root>/packs/<name>/<version>`，同样是 clean、
  detached、不可覆盖；同一版本的 tag 被移动时不覆盖已安装版本（`IDEV_STD_PACK_TAG_MOVED`）。
- 使用：工作区 `standards.json` 的 `rule_pack` pin 包名、版本与 revision，Profile 写成
  `<包名>:<profile>`；使用者用 `idevstd init`、`pack use`、`pack update` 写入，维护者仍可用
  `release_flow adopt --rule-pack <name>@<version> --profiles <list>`。pin 是身份，来源只是取货地址。
- `rule-pack.json` 的可选 `core_min` 声明所需核心的最低版本；仅 1.1.0 以上的核心能验证和加载带
  `core_min` 的包，核心更低时报 `RULE_PACK_CORE_TOO_OLD`。
- 包规则与核心规则同等身份校验，进入 fingerprint 与 payload；只有 manifest 声明的文件会被读取。
- 一个工作区最多 pin 一个规则包；trusted 模式不支持规则包。

## 全局目录与 idevstd 二进制

```text
~/.idevstd/                  # IDEV_STD_HOME 可覆盖；Windows 为 %USERPROFILE%\.idevstd
  config.json                # releases_root、python、default_release、core.source、packs.<name>.source
  releases/                  # 默认 releases root：<version>/ 核心、packs/<name>/<version>/ 规则包、stable 指针
  cache/packs/<name>.git     # bare 镜像，只用于取 tag 与对象
  locks/                     # 同一包的拉取与安装串行化
  workspaces.json            # 本机工作区登记表：只记路径与时间，版本实时读各工作区 standards.json
```

releases root 优先级（Go 与 Python 相同）：`--releases-root` > `IDEV_STD_RELEASES_ROOT` > 配置 `releases_root` >
`$IDEV_STD_HOME/releases` > `~/.idevstd/releases`。已设置环境变量的机器行为不变。

- Go 源码在 `cmd/idevstd`（入口）与 `internal/`（`route` 路由与配置、`cli` 命令、`fetch` 非交互 git 与镜像、
  `embedded` 内嵌 runtime）。
- 用 `--bundle-tag v<release>` 构建时，二进制内嵌该 release 的 Git bundle；`idevstd setup`/`install` 经该
  release 自带的 promotion 把它安装成 `<releases-root>/<release>`，不需要先有源码仓库。
- 不带 bundle 构建（含 `go install`）得到的二进制只做路由。

## 编排与分层

使用者只和 `idevstd` 打交道：`setup`、`init`、`pack use`、`pack update`、`sync`，另有 `upgrade` 与只读的 `check`。
这些命令在 Go 里只做编排（取 tag、选目标 release、串联 preview → 摘要 → 确认 → apply），**身份校验全部留在
runtime Python**：目标 release 的 Locator 以“迁移目标模式”校验目标完整身份，其 `init`、`pin`、`pack-diff`
执行实际改写与比较。目标 release 按 `standards-catalog.json` 声明的 capability 选择（`pin`、`pack-diff`、
`init-rule-pack`、`migration-target`），而不是比较版本号；工作区 pin 在较旧核心（如 1.0.0）时也能迁移。

- 写入类命令先 preview；`--yes` 或交互确认后用 preview 的 revision apply。非交互且没有 `--yes` 时只预览，
  退出 0，输出里的 `next` 是加了 `--yes` 的同一命令。
- 写 releases 目录前先做原子创建探测，不支持（容器里的只读或挂载目录）时报
  `IDEV_STD_HOST_EXECUTION_REQUIRED`，`next` 给出主机上可直接运行的命令。`load`/`resolve` 从不探测、从不联网。
- 每个 Go 错误是单行 JSON（`error`、`message`、可选 `next`），`next` 是唯一的恢复命令；缺规则包或核心的恢复
  统一为 `idevstd sync`。
- `check` 逐项报告 `OK|WARN|FAIL` 与修复命令，不修复任何东西。
- 写入类命令成功后登记工作区；`idevstd workspaces` 列出登记项及状态，`upgrade --all`、`pack update --all`
  批量处理（pin 文件有未提交改动则跳过，`--commit` 只提交 pin 文件）。主机与容器各有一份登记表。

## 发版流程

`release_flow.py` 按固定顺序推进，每个阶段默认 dry-run，`--apply` 才执行，门禁失败返回稳定的
`RELEASE_*` 错误码并停止：

```text
prepare（改写版本面并提交）→ tag → publish（创建 runtime）
  → 中央仓库自身 adopt → refresh-cache（刷新 Codex 插件缓存与 Loader shim）→ 业务工作区 adopt
```

- 版本面：所有出现版本号的位置登记在 `version-surfaces-v2.json`，`prepare` 按登记批量改写，
  `validate_project.py` 发现未登记的版本号字面量即失败；数字相同但含义不同的字面量单独按次数登记。
- 维护者私有词扫描：`prepare`、`tag` 会用 `scripts/scan_private_terms.py` 扫描仓库内容、路径、
  提交与 tag 信息，词表由维护者在仓库外提供（`IDEV_STD_PRIVATE_TERMS`）。

## 验证

- `python3 scripts/run_tests.py`：全量测试（复制到本地缓存目录并按文件并行）。
- `python3 plugins/inhere-dev-standards/scripts/validate_project.py`：项目合同、schema、版本面、
  context budget 与 tag/版本一致性。
- `python3 scripts/rule_snapshot.py`：输出“规则 ID → 正文 sha256”快照，用于升级前后比对有效规则。

## 设计取舍

- 规则正文单一真源，Profile 与模板不复制正文。
- runtime 不可变、按 SemVer 寻址；工作区只 pin，不 vendor。
- 加载结果可验证（hash、fingerprint），失败即停，不静默降级。
- 治理流程服务于“减少设计误差与实施偏离”，不以流程本身为目标。
