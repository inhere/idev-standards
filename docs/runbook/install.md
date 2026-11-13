<!-- template_id: runbook; template_version: 1.0.0 -->
# idevstd 安装与使用 Runbook

## 目的、范围与所有权

- 所有者: IDEV-STD 中央仓库维护者
- 状态: Draft 0.2
- 最后验证: 2026-10-20
- 范围: 分两部分。**使用者**部分：在一台机器上装好 `idevstd`，只用 `setup`、`init`、`pack use`、`pack update`、`sync` 五条命令就能使用中央规范与外部规则包，出错时按错误里的 `next` 恢复。**维护者**部分：构建并分发带内嵌核心的 `idevstd` 二进制、发布核心与规则包、把二进制放进 PATH 与 Docker 镜像、排查路由问题。
- 非目标: 不覆盖 `release_flow` 各阶段的完整命令行、错误码与回滚（见 `docs/runbook/release.md`）；不覆盖 Plugin/marketplace 的安装或注册（按仓库 CLAUDE.md 单独授权，只能用官方 Codex/plugin-creator 流程，`idevstd check` 对 Codex 缓存只报告）；不覆盖业务工作区内部的 Profile 选择或规则正文解读。本 runbook 的编写与阅读**不授权**执行其中任何步骤。

## 前置条件与授权 Gate

通用：

1. 机器上有 `git` 与 Python 3.11 或更高版本；Windows 可用 `py -3` 启动器，也可用 `idevstd config set python=<python 3.11+ 可执行文件>` 指定。
2. 已拿到带内嵌核心的 `idevstd` 二进制（`idevstd version` 的输出里 `embedded=<release>@<revision 前 8 位>`；显示 `embedded=none` 的二进制只能路由，不能 `setup`）。

使用者：

3. 规则包在一个 git 仓库里，仓库根有 `rule-pack.json`，并按 `v<major>.<minor>.<patch>` 打了 tag。拉取只用 `git`（SSH 用 `ssh -T git@<host>` 能通，HTTPS 配好凭据助手）；`load`/`resolve` 从不联网。
4. 全局目录 `~/.idevstd`（Windows 为 `%USERPROFILE%\.idevstd`，可用 `IDEV_STD_HOME` 改位置）可写。容器里不要用容器内的 `~/.idevstd`：把主机目录挂载进来并用 `IDEV_STD_RELEASES_ROOT` 指向它，写入类命令发现该目录不可写时报 `IDEV_STD_HOST_EXECUTION_REQUIRED`，`next` 给出可在主机直接运行的命令。

维护者：

5. 构建产物（`tmp/idev-std/dist/<平台>/idevstd`）不提交仓库，每次安装前按需重新构建；构建需要 Go 1.22 或更高版本。
6. 授权 Gate（对齐仓库 CLAUDE.md「Issue 跟踪与 Git」「外部/生命周期动作」条款）：把二进制复制进 PATH 目录、打入 Docker 镜像、发布核心或规则包、刷新 Codex/Claude 缓存与 shim、业务工作区的 `init`/`pack use`/`upgrade` 写入，都是需要用户逐项单独授权的外部/生命周期动作；批准阅读本 runbook 不等于批准执行其中任一步骤。

## 安全与 secret 处理

- 二进制不做任何 release、规则包或工作区 pin 的身份校验：clean、detached、自包含、revision pin 全部由所选 release 自带的 Locator、Resolver 与 promotion 判定。不要提供或使用绕过 Locator、直接 exec `standards.py` 的捷径；任何一步身份校验失败都 fail closed，不放宽。
- 规则包来源只记录在全局配置（`packs.<name>.source`），不写进工作区；包仓库地址里不要内嵌密码或 token，用 SSH 密钥或 Git 凭据助手。所有 git 调用设置 `GIT_TERMINAL_PROMPT=0` 且 SSH 加 `BatchMode=yes`，缺凭据时直接失败而不是卡在提示上。
- Docker 中的 releases 目录必须只读挂载；写入类命令一律在主机执行（见 `IDEV_STD_HOST_EXECUTION_REQUIRED`）。
- PATH 写入范围限定在当前用户已有的 PATH 工具目录，不以管理员/root 权限写系统级 PATH，除非另有单独授权。
- `IDEV_STD_TRACE=1` 只把最终 exec 的命令行写到 stderr，不落盘；本文档中的路径、版本号与地址均为占位符（`<bin-dir>`、`<releases-root>`、`<workspace>`、`<git 地址>`），不嵌入具体环境的真实值，也不含 token 或个人数据。

## 操作步骤

### 使用者

1. 动作: 每台机器一次：`idevstd setup --pack <规则包 git 地址>`（不用规则包可省略 `--pack`；不想装 skill shim 加 `--no-shims`）。
   预期: stderr 依次报告内嵌核心已安装、规则包已登记（含最新 tag）、用户级 shim 的目标路径，最后是 `check` 的表格；stdout 是一个 JSON 文档。`~/.idevstd` 下出现 `config.json`、`releases/`、`cache/`、`locks/`，`releases/stable` 指向内嵌核心（已存在则不改）。
   停止条件: 任一错误按 `next` 处理；`IDEV_STD_PACK_FETCH_FAILED` 先用其 `next` 给出的命令检查凭据；`check` 有 FAIL 时退出码为 3，先按该行的修复命令处理再继续。

2. 动作: 新工作区：`cd <workspace>` 后 `idevstd init --profile <包名>:<profile>`（只用核心 Profile 时写 `--profile go-tools` 等；可重复 `--profile`）。
   预期: stderr 摘要列出核心版本、Profile、规则包与将写入的文件；stdout 是 preview JSON。交互终端会问 `Apply these changes? [y/N]`；非交互且未带 `--yes` 时只预览并退出 0，JSON 里的 `next` 是加了 `--yes` 的同一命令。缺内嵌核心时自动离线安装，缺规则包时自动拉取最新 tag 并安装。
   停止条件: 工作区已绑定且与请求不同时报 `INIT_TARGET_CONFLICT`，`next` 指向 `idevstd pack use`；不要手改 `standards.json`。

3. 动作: 已绑定的工作区加规则包或换 Profile：`idevstd pack use <包名>:<profile>`（同样先预览，再 `--yes` 或交互确认）。
   预期: 摘要显示 `runtime: 旧核心 -> 新核心`、`profiles`、`rule pack`；规则包 Profile 被替换，核心 Profile 保留。工作区 pin 的核心若已具备 `pin` 能力则沿用，不顺带升级；pin 在更老的核心（如 1.0.0）时用已安装中最高的可用核心，必要时离线安装内嵌核心，stderr 明确写出“核心将从 X 升到 Y”。
   停止条件: 规则包要求的 `core_min` 高于任何可用核心时报 `RULE_PACK_CORE_TOO_OLD`，`next` 为 `idevstd upgrade`。

4. 动作: 升级规则包：`idevstd pack update`（指定版本用 `--to <版本>`）。
   预期: 安装目标 tag 后用 `pack-diff` 列出新增、删除、正文变化的规则 ID 与 Profile 变化；无差异时输出 `UP_TO_DATE`；确认（`--yes` 或交互）后才改写工作区 pin。
   停止条件: `IDEV_STD_PACK_TAG_MOVED`（已安装的版本与 tag 现在指向的提交不同，不覆盖已安装版本）时联系包维护者，不手工替换目录。

5. 动作: 升级核心（少用）：`idevstd upgrade`（指定版本用 `--to <版本>`，非内嵌版本需先 `idevstd config set core.source=<git 地址>`）。
   预期: 工作区核心 pin 改到内嵌核心或所指定版本，规则包 pin 与 Profile 保持不变。
   停止条件: `IDEV_STD_CORE_SOURCE_MISSING` 时按 `next` 配置 `core.source`；目标核心缺少 `pin` 能力时报 `IDEV_STD_CORE_CAPABILITY_MISSING`，`next` 为 `idevstd upgrade`。

6. 动作: 换机器或清理后恢复：先 `idevstd setup --pack <规则包 git 地址>`，再在工作区里 `idevstd sync`。
   预期: 按当前工作区 pin 安装缺失的核心（内嵌版本离线，否则走 `core.source`）与规则包，并核对安装来源的提交等于 pin；全部已在位则输出 `UP_TO_DATE` 且不联网、不改动。
   停止条件: `IDEV_STD_PACK_TAG_MISSING`（pin 的 tag 已被上游删除）时 `next` 为 `idevstd pack update`；`IDEV_STD_REVISION_MISMATCH`（tag 现在指向的提交不是 pin 的那个）时不要强行安装，联系包维护者或用 `pack update` 有意识地迁移。

7. 动作: 自检：`idevstd check [--workspace <workspace>]`。
   预期: stdout 一个 JSON（`status` 与 `items` 数组，每项含 `name`、`status`、`detail`、`fix`），stderr 一张表；检查项依次为 idevstd 版本、git、Python ≥ 3.11、全局目录可写、releases 目录来源（flag/env/config/default）、`stable` 指针、已登记规则包的访问（`git ls-remote`，带超时，失败只给 WARN）、当前工作区 pin 的核心与规则包是否已安装、用户级 shim、Codex 缓存（只报告）、旧配置文件。任一 FAIL 时退出码 3。
   停止条件: 按每行的 `fix` 命令处理；`check` 只读，不会替你修复。

### 维护者

8. 动作: 构建：在仓库根目录运行 `bash scripts/build-idevstd.sh`（Windows 用 `scripts\build-idevstd.ps1`）；要带内嵌核心加 `--bundle-tag v<release>`（见「附」）。
   预期: 先 `go vet`/`go test` 通过，随后依次打印三个平台产物路径。
   停止条件: `go vet`、`go test` 或交叉编译任一步失败立即停止，不得用 `--skip-tests` 掩盖失败。

9. 动作（需单独授权）: 把对应平台产物复制到已有的 PATH 用户目录 `<bin-dir>`（Windows 为 `idevstd.exe`，Linux/容器需 `chmod +x`），重启终端或 Agent 进程。
   预期: 新终端中 `which idevstd`（Windows 用 `where idevstd`）指向 `<bin-dir>`，`idevstd version` 可直接执行。
   停止条件: `<bin-dir>` 不在 PATH 中或不可写时停止，不改用其他目录、不新增 PATH 条目。

10. 动作（需单独授权）: Docker：在承载 bootstrap 层的 Dockerfile 里把 Linux 产物 `COPY` 为 `/opt/idev-std-bootstrap/idevstd` 并设可执行位；releases 目录保持只读挂载到 `/opt/idev-std-releases`（挂载片段见 `plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml`）。
    预期: 容器内 `idevstd version` 可执行，`idevstd probe --workspace <容器内工作区路径>` 返回 `BOUND`；需要写 releases 目录的动作停在 `IDEV_STD_HOST_EXECUTION_REQUIRED` 或 `RELEASE_HOST_EXECUTION_REQUIRED`，转主机执行。
    停止条件: 镜像构建失败，或 releases 挂载被改成可写时停止并回退 Dockerfile，不带着可写挂载验证。

11. 动作（需单独授权）: 发布核心：按 `docs/runbook/release.md` 的 `prepare → tag → publish` 创建 `<releases-root>/<version>`；发布规则包：在包仓库打 `v<version>` tag 即可，使用者 `pack update` 时自行拉取；也可由维护者用 `runtime_release_promotion.py --pack --validator-release <核心版本>` 直接发布到 `<releases-root>/packs/<name>/<version>`。
    预期: 新核心通过 `doctor --consumer`；`idevstd releases` 的 `releases` 列表包含新版本。
    停止条件: 遇到 `RELEASE_TAG_TARGET_MISMATCH`、`RELEASE_RUNTIME_EXISTS`、`RELEASE_PROMOTION_GATE_FAILED` 之一时停止，按 `docs/runbook/release.md` 处理；不得手工在 releases 目录下建版本目录绕过 promotion。

12. 动作（需单独授权，在运行 codex/Claude 的机器上执行）: 刷新 Codex marketplace/Plugin 缓存与 Loader shim：先 dry-run `python plugins/inhere-dev-standards/scripts/release_flow.py refresh-cache --version <version> --codex --shims claude,universal --bound-workspace <central repo>`，核对后加 `--apply`；工作区采用新核心用 `release_flow adopt`（维护者路径，见 `docs/runbook/release.md`），使用者用 `idevstd upgrade`。
    预期: `status: APPLIED`；`codex plugin list` 显示 `installed, enabled` 且版本等于 `<version>`；shim `verify` 返回 `VERIFIED`。
    停止条件: `RELEASE_CACHE_MISMATCH` 或 `RELEASE_SHIM_NOT_VERIFIED` 时停止，不手工复制文件伪造已刷新。

## 验证

使用者在一台装好的机器上依次运行，全部满足才算完成：

1. `idevstd version`: 单行 `idevstd <二进制版本> (<commit>) embedded=<release>@<revision 前 8 位>`，退出码 0。
2. `idevstd check`: 没有 FAIL（WARN 可按 `fix` 逐项处理），退出码 0。
3. `idevstd which --workspace <workspace>`: 单行 JSON；`workspace_pin` 等于该工作区 `standards.json` 的 `standards_release`，且 `release`、`release_dir`、`plugin_root` 在同一个 release 目录下；`releases_root_source` 显示来源（`flag`、`env`、`config` 或 `default`）。
4. `idevstd probe --workspace <workspace>`: 转交所选 release 的 `probe`，`binding_status` 为 `BOUND`。
5. `idevstd load --workspace <workspace> --task explain --agent claude --consumer-mode --delivery semantic --thinking-mode rigorous`: `status` 为 `FULL`（或 `REUSED`），完整读取 `payload_path` 指向的文件后 `payload_sha256` 与 receipt 一致。
6. `idevstd sync` 在已就位的工作区输出 `UP_TO_DATE`。

维护者另需核对：`idevstd releases` 的 `releases` 列表含目标版本；`idevstd doctor --consumer --release <version> --standards-root <releases-root>/<version>/plugins/inhere-dev-standards --workspace <workspace>` 为 `PASS`。

## 回滚与恢复

- 工作区绑定：`init`、`pack use`、`pack update`、`upgrade` 写入前都有 preview，写入是原子的；撤销用工作区自己的 Git（如 `git revert` pin 提交）。已安装的核心与规则包目录不删除。
- 规则包：从全局配置移除登记用 `idevstd config unset packs.<name>.source`；`<releases-root>/packs/<name>/<version>` 是不可覆盖的安装结果，仅当没有任何工作区 pin 它时才可删除，且删除需重新授权。`cache/` 下的镜像可随时删除，下次需要时重新拉取。
- 全局配置：删除 `~/.idevstd/config.json` 即回到默认值；旧位置 `~/.config/idev-std/config.json` 只读，`check` 会提示可删。
- 二进制：删除 `<bin-dir>` 中的 `idevstd`（Windows 为 `idevstd.exe`）即可，PATH 无需改动；Docker 删除对应 `COPY`/`chmod` 并重新构建。回滚是安全的：`idevstd` 不持有状态，删除后直接调用所选 release 的 Python 脚本仍可用。
- `.install-*`、`.probe-*` 是安装与探测的临时目录，正常结束即删除；残留可直接删除。
- Codex Plugin：撤销用官方命令 `codex plugin remove <plugin>@<marketplace>`，必要时再 `codex plugin marketplace remove <marketplace>`；不手工删除 cache 文件。
- 以上删除/移除本身仍属生命周期动作，需用户逐项授权。

## 证据保留

- 每一步实测的命令行与输出保存到执行所在工作区自己的 `tmp/idev-std/`，不写入系统临时目录、issue tracker 或 Plugin cache。
- `release_flow` 各阶段的结果 JSON 自动写入 `tmp/idev-std/release/<version>/<stage>-<timestamp>.json`，命令输出会打印路径（`evidence` 字段）。
- `IDEV_STD_TRACE=1` 把最终 exec 的命令行写到 stderr，便于连同输出一起归档。

## 排障与升级

Go 层的错误以单行 JSON 写 stdout：`{"error":"<code>","message":"...","next":"<命令>"}`，退出码固定为 `3`；`next` 是唯一的恢复命令，没有固定恢复动作时省略。按「首个稳定错误即停」处理：不重试同一类命令，只执行 `next`。目标脚本自身的 stdout/stderr/退出码逐字节透传，不包装、不重试、不回退到其他 root。

| 错误码 | 触发条件 | `next` |
|---|---|---|
| `IDEV_STD_RELEASES_ROOT_MISSING` | 无法确定 releases 目录（无家目录且未配置） | `idevstd config set releases_root=<绝对目录>` |
| `WORKSPACE_MANIFEST_NOT_FOUND` | 向上找不到含合法 `standards_release` 的 `standards.json` | `init`、`pack use`、`pack update`、`upgrade`、`sync` 在未绑定目录里指向 `idevstd init --profile …` |
| `RELEASE_DIR_MISSING` | `<releases-root>/<pin>` 不存在 | `idevstd sync` |
| `PYTHON_NOT_FOUND` | `IDEV_STD_PYTHON` → 配置 → `python3` → `python` →（Windows）`py -3` 都不可用 | `idevstd config set python=<python 3.11+ 可执行文件>` |
| `LOCATOR_DISPATCH_FAILED` | Locator 未返回 `SELECTED`、`resolver_path` 越界、目标脚本无法启动，或 `pin`/`init` 目标 release 不认识迁移目标模式 | 无固定命令；用 `idevstd locate --workspace <ws>` 看原始输出 |
| `RELEASE_OVERRIDE_REJECTED` | 在 `load`/`resolve`/`trusted`/`script`/`install` 等上传了 `--release` | 去掉 `--release`；诊断用 `locate`、`which`、`doctor`、`pickup-status`、`validate` |
| `DEFAULT_RELEASE_UNRESOLVED` | 工作区无 pin 且 `default_release`/`stable` 无法解析 | `idevstd setup` |
| `IDEV_STD_CONFIG_INVALID` | 配置文件不是 JSON、含未知键或类型错误；`IDEV_STD_HOME` 不是绝对路径 | `idevstd config list` |
| `IDEV_STD_WORKSPACES_INVALID` | 工作区登记表 `workspaces.json` 不是有效 JSON、版本不是 1 或有空路径 | `idevstd workspaces prune --rebuild`（备份后重建为空表） |
| `IDEV_STD_PACK_SOURCE_MISSING` | 规则包没有登记来源 | `idevstd pack add <git 地址>` |
| `IDEV_STD_PACK_SOURCE_CONFLICT` | 同名规则包已登记了另一个地址 | 同一命令加 `--replace` |
| `IDEV_STD_PACK_FETCH_FAILED` | git 访问失败 | 访问检查命令（SSH 为 `ssh -T <user>@<host>`，HTTPS 为 `git ls-remote <url>` 并配置凭据助手） |
| `IDEV_STD_PACK_TAG_MISSING` | 请求的 tag 不存在，或仓库没有 SemVer tag / `rule-pack.json` | `idevstd pack update`（pin 的 tag 被删时）或让包维护者补 tag |
| `IDEV_STD_PACK_TAG_MOVED` | 已安装版本与 tag 现在指向的提交不同；不覆盖已安装版本 | 联系包维护者（已发布 tag 不得移动） |
| `IDEV_STD_REVISION_MISMATCH` | `sync` 时来源提供的提交不是工作区 pin 的那个，或已安装副本的提交与 pin 不同 | 包为 `idevstd pack update`，核心为 `idevstd upgrade` |
| `IDEV_STD_CORE_SOURCE_MISSING` | 需要非内嵌核心但未配置 `core.source` | `idevstd config set core.source=<git 地址>` |
| `IDEV_STD_CORE_CAPABILITY_MISSING` | 目标核心缺少 `pin`/`init-rule-pack`/`pack-diff` 能力 | `idevstd upgrade` |
| `IDEV_STD_PACK_NOT_PINNED` | `pack update` 时工作区没有 pin 规则包 | `idevstd pack use <pack>:<profile>` |
| `IDEV_STD_HOST_EXECUTION_REQUIRED` | 写入类命令发现 releases 目录不支持原子创建（容器里的只读或 9p/挂载目录） | 同一命令的主机版本（`/x/…` 盘符路径换算为 `X:/…`） |
| `INSTALL_BUNDLE_UNAVAILABLE` | 对未内嵌核心的二进制执行 `install`/`setup` | 下载带内嵌核心的构建，或用 `--bundle-tag` 重新构建 |
| `INSTALL_BUNDLE_CORRUPT` | 内嵌 bundle 与记录的 sha256 不符（只防损坏，不认证来源） | 重新构建二进制，不要绕过校验 |
| `INSTALL_STAGING_FAILED` | 调用 promotion 之前失败：git 缺失、建目录、clone/checkout 失败、preview 输出无法识别 | 按 message 修复环境后重跑；不改用手工 clone |

另有 `RULE_PACK_CORE_TOO_OLD`：promotion 以该码拒绝时，idevstd 用同样的单行 JSON 输出并带 `next` 为 `idevstd upgrade`（第 22 个会出现在 Go 错误输出里的码）。核心缺失或规则包缺失在 Loader 一侧报 `RELEASE_DIR_MISSING`/`RULE_PACK_MISSING`，`RULE_PACK_MISSING` 的 message 与详情 `next` 也是 `idevstd sync`。

升级给 IDEV-STD 仓库维护者时，附 `idevstd check` 与 `idevstd which` 的完整输出及 `IDEV_STD_TRACE=1` 下的 stderr 命令行（写入执行方自己的 `tmp/idev-std/`，不要把含本机路径的内容贴到本仓库之外）。

8. 动作: 管理多个工作区：`idevstd workspaces`（列表）、`idevstd upgrade --all`、`idevstd pack update --all`。
   预期: `init`、`pack use`、`pack update`、`upgrade`、`sync` 成功写入（或带 `--yes` 确认已是最新）后自动登记当前工作区，登记表是 `~/.idevstd/workspaces.json`（只记路径与时间，版本实时读各工作区 `standards.json`）。`workspaces` 的表格含状态与修复命令，`--json` 输出一个 JSON。`upgrade --all` 先逐个预览并汇总，`--yes`（或交互确认）后才执行；详见附录“工作区登记表与批量命令”。
   停止条件: 汇总里有 `FAILED` 或 `SKIPPED_DIRTY` 时退出码为 1，按该行的 `message` 处理（先提交或还原 pin 文件的未提交改动再重跑）；登记表损坏报 `IDEV_STD_WORKSPACES_INVALID`，`next` 为 `idevstd workspaces prune --rebuild`。

## SUPMODE 续跑 hook

SUPMODE 运行中 Agent 想结束本轮但计划未完成时，Stop hook（`idevstd script continuation_hook --agent <claude|codex|suga>`）会让它继续。Supervisor 把状态写入 `<ws>/.idevstd/supmode/state.json`，续跑记录在同目录 `continuation.json`。该目录不应被 git 跟踪：`hooks check` 发现已跟踪会警告，但 idevstd 不改 `.gitignore`，请自行忽略。

| Agent | 安装 | 说明 |
|---|---|---|
| Claude | `idevstd hooks install --agent claude [--yes]` | 合并写入 `<ws>/.claude/settings.json`，保留已有 Stop hook；无 `--yes` 时先预览，交互确认后写入 |
| Codex | `idevstd hooks install --agent codex` | 续跑 hook 由 IDEV-STD Codex 插件携带（release `refresh-cache` 安装），该命令不写文件；加 `--project` 才写 `<ws>/.codex/hooks.json` |
| suga | `idevstd hooks install --agent suga` | 只打印 `suga config set hooks.commands …` 命令（或要追加的 YAML 片段），不写配置；需要 suga >= 0.56.0 |

示例（Claude，`<ws>` 为工作区根）。先预览，stderr 三行：

```text
hooks install (preview)
  file:    <ws>/.claude/settings.json
  add:     Stop hook `idevstd script continuation_hook --agent claude`
```

不带 `--yes` 时，终端里会追问 `apply? [y/N] `，回答 n 则输出 `not applied`；非终端输出 `no terminal: not applied; run again with --yes`。两种情况都不写文件，stdout 为 JSON，`status` 取 `preview`（未写入，另带 `next` 字段提示加 `--yes` 重跑，形如 `idevstd hooks install … --yes`）、`installed`（已写入）或 `unchanged`（已安装）：

```json
{"agent":"claude","command":"hooks install","next":"idevstd hooks install --agent claude --workspace <ws> --yes","path":"<ws>/.claude/settings.json","status":"preview","workspace":"<ws>"}
```

合并只在 `Stop` 末尾追加一项，保留已有键、其他事件和其他 Stop hook。安装前：

```json
{
  "model": "sonnet",
  "hooks": {
    "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "check-bash.sh"}]}],
    "Stop": [{"hooks": [{"type": "command", "command": "notify-done.sh"}]}]
  }
}
```

安装后：

```json
{
  "model": "sonnet",
  "hooks": {
    "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "check-bash.sh"}]}],
    "Stop": [
      {"hooks": [{"type": "command", "command": "notify-done.sh"}]},
      {"hooks": [{"type": "command", "command": "idevstd script continuation_hook --agent claude"}]}
    ]
  }
}
```

再次运行 stderr 为 `hooks install: already installed in <ws>/.claude/settings.json`，`status` 为 `unchanged`。

核对与卸载：

```text
idevstd hooks check [--agent <a>]       # 未指定 agent 时缺失为 WARN；指定后缺失为 FAIL（退出码非 0）
idevstd hooks uninstall --agent <a> [--yes] [--project]
```

`check` 还报告 state 与记录路径、`.idevstd/supmode/` 是否可写、是否被 git 跟踪。`uninstall` 只移除 idevstd 登记的那一条 Stop hook；Codex 插件携带的 hook 随卸载插件移除。

**Codex 注意**：首次需在交互式 Codex 会话里确认一次 hook 信任。在 codex-cli 0.167.2 上核实：输出 `block` 且退出 0 会续跑，退出 2 不会；`codex exec`（非交互）不运行任何 hook，所以续跑只在交互会话生效。插件 `hooks.json` 把记录的 agent 标为 `claude`（即使由 Codex 加载），只影响记录里的 agent 标签。

**suga 注意**：hook 只在 `suga chat` 中运行，需要 suga >= 0.56.0（更早版本不认 `hooks.commands`）。续跑 hook 登记到 `hooks.commands`（条目列表，每条 `command` 加可选 `timeout_ms`），与原有的 `hooks.command`（例如 gofer hook）共存，Stop 时任一条返回 block 即续跑；idevstd 不会碰 `hooks.command`。配置位于 `SUGA_CONFIG` 或 `SUGA_HOME/config.yaml`（默认 `~/.suga`）。`hooks.commands` 受保护，idevstd 只打印命令，必须由本人在 suga 之外的终端运行：

- `hooks.commands` 为空：打印 `suga config set hooks.commands '[{command: [idevstd, script, continuation_hook, --agent, suga], timeout_ms: 10000}]'`。
- `hooks.commands` 已有其他条目（或写法无法解析）：不给会整体覆盖的 `set`，改为输出要追加的片段（`snippet`）：

  ```yaml
  - command: [idevstd, script, continuation_hook, --agent, suga]
    timeout_ms: 10000
  ```

  请编辑 config.yaml 把它加到 `hooks.commands:` 下，或先 `suga config get hooks.commands` 取出现值（输出形如 `hooks.commands = [...]`，另有一行 `source = …`；只取 `=` 右侧的 flow 列表），追加后整体 `set`。
- `check`：`hooks.commands` 或旧的 `hooks.command` 中任一处有续跑 hook 即报已安装（旧位置另提示可迁移）；两处都没有，单独检查报 FAIL，全量检查报 WARN。
- `uninstall`：只有本条时给 `suga config unset hooks.commands`；还有其他条目时给要删除的片段与编辑提示；在旧 `hooks.command` 中则给 `suga config unset hooks.command`。

排障：没有续跑时设置 `IDEV_SUPMODE_DEBUG=1` 重启会话，停止码会写到 stderr。常见码：`NO_PROGRESS`（state 与上次提醒相同，Supervisor 尚未推进）、`COOLDOWN`（`IDEV_SUPMODE_COOLDOWN_SEC`，默认 30）、`MAX_CONTINUATIONS`（连续提醒达到 state 的 `max_continuations`，默认 8；人工发起的轮次或 `IDEV_SUPMODE_COUNT_WINDOW_SEC`（默认 3600）后重新计数）。路径可用 `IDEV_SUPMODE_STATE_FILE`、`IDEV_SUPMODE_COOLDOWN_FILE` 覆盖。契约见 `docs/design/supmode-continuation-hooks-contract.md`。

## 附：idevstd 二进制参考

`idevstd` 是 PATH 级别的固定入口：它定位 releases 目录与工作区 pin 的核心，发现 Python，再把参数原样转交给该 release 自己的脚本。其中的编排命令（`init`、`pack`、`upgrade`、`sync`、`setup`、`install`）只负责取包、选目标 release、串联 preview/确认/apply，身份判断仍由 release 的 Locator、Resolver 与 promotion 完成。二进制版本（`cmd/idevstd/VERSION`）与 release 版本解耦。结构概览见 `docs/architecture.md`。

### 命令面

| `idevstd` 子命令 | 转交目标 | 说明 |
|---|---|---|
| `probe`、`load`、`resolve`、`validate`、`render`、`audit`、`doctor`、`pickup-status`、`skill-shims` | `resolver_path`（`standards.py`） | 名称与参数与 Loader 完全一致，零翻译 |
| `trusted ...` | `runtime_locator.py exec-trusted --entry trusted ...` | 保持由 Bootstrap Adapter dispatch 的 Trusted 合同 |
| `script <name> ...` | 白名单内的 tracked 脚本 | 例如 `script validate_document --kind design <doc>`、`script continuation_check --state ...`、`script release_flow <stage> ...` |
| `locate` / `releases` / `which` / `version` | 无（Go 本地，只读） | 诊断：Locator 选择 JSON、严格 SemVer 目录列表、路由计划、二进制与内嵌核心版本 |
| `install [--releases-root <dir>]` | 内嵌 release 自带的 promotion | 把内嵌 bundle 安装为 `<releases-root>/<release>`，`stable` 不存在时写入 |
| `setup [--pack <url>] [--no-shims]` | 编排 | 建全局目录、离线安装内嵌核心、登记规则包、装用户级 shim、运行 `check` |
| `check [--workspace <dir>]` | 无（Go 本地，只读） | 逐项 `OK|WARN|FAIL` 与修复命令，FAIL 退出 3 |
| `init --profile <p>... [--yes]` | 编排（目标 release 的 `init`） | 缺核心离线安装，缺规则包拉取；preview → 摘要 → 确认 → apply |
| `pack add <url> [--replace]` / `install <name>[@<ver>]` / `list` | 编排 | 登记来源（包名取自 `rule-pack.json`）、取 tag 并安装、列出登记与已安装版本 |
| `pack use <name>:<profile>... [--yes]` / `pack update [--to <ver>] [--yes]` | 编排（目标 release 的 `pin`、`pack-diff`） | 见使用者步骤 3、4 |
| `upgrade [--to <ver>] [--yes]` | 编排（目标 release 的 `pin`） | 改写工作区核心 pin |
| `sync` | 编排 | 按工作区 pin 安装缺失的核心与规则包并核对提交 |
| `workspaces [--json]` / `add [dir]` / `remove <dir>` / `prune [--yes] [--rebuild]` / `scan <dir>... [--depth N] [--yes]` | 无（Go 本地） | 本机工作区登记表，见下节 |
| `upgrade --all` / `pack update --all` | 编排 | 对全部已登记工作区批量执行，见下节 |
| `config set KEY=VALUE` / `get KEY` / `unset KEY` / `list` / `path` | 无（Go 本地） | 全局配置，键见下 |

写入类命令（`install`、`setup`、`init`、`pack install`、`pack use`、`pack update`、`upgrade`、`sync`）在写 releases 目录前先探测原子创建（建临时目录 `.probe-<token>-src` 并用原生 create-new rename 改名，结束即删）；`load`、`resolve`、`which` 等只读命令从不探测。

### 工作区登记表与批量命令

- 登记表 `<IDEV_STD_HOME>/workspaces.json`：`{"version":1,"workspaces":[{"path","added_at","last_used_at"}]}`，路径为绝对、清理后的形式（Windows 统一正斜杠，比较不区分大小写）。写入在 `locks/workspaces-registry.lock` 内读—改—写，先写临时文件再 rename。主机与容器的 HOME 不同，各有一份登记表，互不同步；容器内的 `upgrade --all` 仍需在主机执行。
- 自动登记：`init`、`pack use`、`pack update`、`upgrade`、`sync` 只在成功后登记（实际 apply 成功；带 `--yes` 且无需改动时也登记，因为绑定已确认）。只预览的运行、失败的运行、`load`/`resolve`/`check`/`which` 都不会登记，也不会创建文件。登记失败只在 stderr 打一行 `warning: could not register the workspace ...`，不改变退出码与 stdout JSON。
- `workspaces [--json]`：状态只依据本机 releases 目录里已安装的内容，不联网；只读，不加锁、不创建文件。

| 状态 | 含义 | 修复命令 |
|---|---|---|
| `OK` | pin 的核心与规则包均已安装，且是已安装中最新 | — |
| `OUTDATED` | 有更高的已安装核心或规则包版本 | `idevstd upgrade --all` |
| `NOT_INSTALLED` | pin 的核心或规则包未安装 | `idevstd sync --workspace <dir>` |
| `UNBOUND` | 目录存在但已没有（可用的）`standards.json` | `idevstd workspaces prune` |
| `MISSING` | 目录不存在（或在本环境不可见） | `idevstd workspaces prune` |

- `workspaces add [dir]`：登记 `dir`（默认当前目录）向上找到的已绑定工作区；未绑定报 `WORKSPACE_MANIFEST_NOT_FOUND`，`next` 为 `idevstd init --profile <profile>`。`workspaces remove <dir>`：取消登记，不碰工作区文件；未登记时输出 `NOT_REGISTERED` 并退出 1。
- `workspaces prune [--yes]`：列出 `MISSING`/`UNBOUND` 项，`--yes` 才删除。`prune --rebuild` 只在登记表损坏时可用（有效或不存在时是用法错误，退出 2）：原文件备份为 `workspaces.json.bad-<UTC 时间>` 后写入空表。
- `workspaces scan <dir>... [--depth N] [--yes]`：在目录下找 pin 了严格 SemVer `standards_release` 的 `standards.json`（模板与 fixture 里未 pin 的不算），默认深度 3，跳过 `.git`、`node_modules`、`tmp`、`.worktrees`、`vendor`，不跟随符号链接；先预览新增项，`--yes` 才写入。
- `upgrade --all [--to <ver>] [--yes] [--commit]` 与 `pack update --all [--yes] [--commit]`：与 `--workspace`、位置参数互斥（用法错误，退出 2）。读登记表，`MISSING`/`UNBOUND` 项标 `SKIPPED_MISSING`/`SKIPPED_UNBOUND`；`pack update --all` 只处理 pin 了规则包的工作区（其余 `SKIPPED_NO_PACK`）。先逐个预览并汇总；没有 `--yes` 且无终端确认时只输出预览与 `next`。执行时，git 工作区里 `standards.json`、`AGENTS.md`、`CLAUDE.md` 有未提交改动的标 `SKIPPED_DIRTY` 并跳过；单个失败标 `FAILED` 后继续其余；有 `FAILED` 或 `SKIPPED_DIRTY` 时退出 1。内嵌核心只安装一次，写入前只做一次主机执行探测。
- `--commit`：仅在 git 工作区里只提交本次改动的 pin 文件（`git commit -- <pin 文件>`，其他已暂存或脏文件不进提交）；非 git 目录忽略。提交信息：`upgrade --all` 为 `release: pin standards workspace to <ver>`，`pack update --all` 为 `release: pin rule pack <name>@<ver>`。汇总 JSON 每项含 `status`、`from`、`to`、`commit`、`message`。
- 维护者 `release_flow adopt --apply` 检查通过后经 `--idevstd-bin`（或 PATH 上的 idevstd）执行 `workspaces add <workspace>`；结果里 `registered` 为 true/false，失败原因在 `registered_reason`，不改变 adopt 的状态。

### 路由旗标、环境变量与全局目录

- 全局目录 `~/.idevstd`（`IDEV_STD_HOME` 覆盖；Windows 为 `%USERPROFILE%\.idevstd`）：`config.json`、`workspaces.json`（工作区登记表）、`releases/`、`cache/packs/<name>.git`（只用于取 tag 与对象的镜像）、`locks/`（同一包的拉取与安装串行化）。
- releases 目录优先级固定为 `--releases-root` > `IDEV_STD_RELEASES_ROOT` > 配置 `releases_root` > `$IDEV_STD_HOME/releases` > `~/.idevstd/releases`；Python 侧 Locator 与规则包加载使用同一规则。二进制把解析结果以 `IDEV_STD_RELEASES_ROOT` 注入它启动的子进程；`which` 的 `releases_root_source` 显示来源。已设置环境变量的机器行为不变。
- 配置文件位置：`IDEV_STD_CONFIG` > `$IDEV_STD_HOME/config.json` > 旧位置 `~/.config/idev-std/config.json`（只读，第一次写配置时把旧内容并入新文件，不删旧文件）。键：`releases_root`、`python`、`default_release`、`core.source`、`packs.<name>.source`；未知键或类型错误报 `IDEV_STD_CONFIG_INVALID`。
- `--workspace <path>`：默认当前目录；向上查找 `standards.json`。
- `--release <semver>`：显式覆盖 pin，仅 `locate`、`which`、`doctor`、`pickup-status`、`validate` 接受；接受时在 stderr 写一行 `release_override=true`。
- `--standards-root <path>`：exact root 兼容，原样透传给 Locator。
- `IDEV_STD_PYTHON`（或配置键 `python`，环境变量优先）：显式指定解释器。
- `IDEV_STD_TRACE=1`：把最终 exec 的命令行写入 stderr。

### 错误码

Go 层拥有 22 个稳定错误码（上表前 22 行），全部写成单行 JSON，字段 `error`、`message` 与可选的 `next`。`next` 取调用点给出的具体命令，没有则取该码的固定恢复命令。

### 发版

`idevstd script release_flow <stage> ...` 驱动 AGENTS.md「Release 与 Agent Plugin 采用流程」，子命令依次为 `status`（只读）、`prepare`（批量升版版本面）、`tag`、`publish`、`refresh-cache`、`adopt`（工作区采用新 pin，维护者路径）。会改变状态的子命令默认 dry-run，只有 `--apply` 才执行；完整命令、预期输出、错误码与回滚见 `docs/runbook/release.md`。

### 从内嵌 bundle 安装

`idevstd install [--releases-root <dir>]`：在 releases 目录下临时目录 `.install-<token>/` 从内嵌 bundle `clone` 并 `checkout --detach <revision>`，再调用该 clone 自带的 `runtime_release_promotion.py preview`：已存在时输出一行 `{"status":"ALREADY_INSTALLED",...}` 并退出 0；否则以 preview 的 staging token 执行 `apply`，输出与退出码原样透传。身份、版本冲突、原子创建与 doctor 全部由 promotion 判定。`stable` 指针不存在时写入所装版本，已存在不改（`stable` 的晋级是维护者动作）。临时目录结束时删除，失败只在 stderr 报残留路径。

平台：Windows、Linux 支持；macOS 二进制可路由，但没有原生 create-new rename，写入类命令的探测会失败。目标机器需要 git 与 Python。

**分发约束**：在公开仓库首版之前，从当前私有仓库构建的二进制内嵌私有仓库的完整历史，只能私有分发；把二进制安装到 PATH、在任何机器执行 `setup`/`install`、任何分发均需单独授权。

### 非内嵌核心与规则包的来源

- 规则包：`pack add` 登记的 git 地址。拉取先到 `cache/packs/<name>.git` 的 bare 镜像（已有所需 tag 则不联网），再在 releases 目录下的 staging 里做非 bare detached clone（`--no-hardlinks`，不用 `--shared`/`--reference`），交给 `runtime_release_promotion.py --pack` 的 preview/apply。验证用的核心取工作区 pin 的核心，满足 `core_min` 时优先，否则取已安装中满足的最高版本。
- 核心：内嵌版本离线安装；其他版本从 `core.source` 以同样机制安装。
- `core_min`：规则包 `rule-pack.json` 的可选字段，写核心最低版本；仅 1.1.0 以上的核心能验证和加载带 `core_min` 的包（旧核心的 schema 拒绝未知字段）。核心低于它时报 `RULE_PACK_CORE_TOO_OLD`。
- 目标 release 选择：`pack use`/`pack update` 优先用工作区当前 pin 的核心（已安装且声明 `pin` 能力时）；否则取已安装中具备所需能力的最高版本，必要时离线安装内嵌核心。`upgrade` 取内嵌核心、最高的可用核心或 `--to`。能力由 runtime 在 `standards-catalog.json` 声明（`pin`、`pack-diff`、`init-rule-pack`、`migration-target`），由 Locator 透传，二进制按能力而不是版本号选择。

### 构建与测试

源码为仓库根 Go module（`module github.com/inhere/idev-standards`，入口 `cmd/idevstd`，实现 `internal/`，仅标准库，`go.mod` 无 `require`）。

```bash
# 全平台交叉编译（linux/amd64、windows/amd64、darwin/arm64），默认先跑 go vet + go test
bash scripts/build-idevstd.sh

# 仅构建当前宿主平台，输出到 tmp/idev-std/dist/host/
bash scripts/build-idevstd.sh --host-only

# 跳过 go vet/go test，只构建
bash scripts/build-idevstd.sh --skip-tests

# 内嵌 tag 对应的 runtime release（可与上面的旗标组合）
bash scripts/build-idevstd.sh --host-only --bundle-tag v<release>
```

Windows 宿主使用等价的 PowerShell 脚本：

```powershell
scripts\build-idevstd.ps1
scripts\build-idevstd.ps1 -HostOnly
scripts\build-idevstd.ps1 -SkipTests
scripts\build-idevstd.ps1 -HostOnly -BundleTag v<release>
```

两个脚本都会：

1. 读取 `cmd/idevstd/VERSION` 与 `git rev-parse --short HEAD`（Git 不可用时 commit 记为 `unknown`），注入 `-ldflags "-s -w -X main.version=<VERSION> -X main.commit=<commit>"`。
2. 按 SR1210，把 `GOCACHE`、`GOMODCACHE`、`GOTMPDIR` 固定指向本仓库 `tmp/_cache/main/{go-build,go-mod,go-tmp}/`，从不使用系统临时目录。
3. 以 `CGO_ENABLED=0` 静态构建三个目标平台的二进制，输出并打印每个产物路径。
4. 带 `--bundle-tag <tag>` / `-BundleTag <tag>` 时，先 `git bundle create` + `git bundle verify`，把 `runtime.bundle` 与 `bundle.json`（release、`<tag>^{commit}` revision、sha256）写入 `internal/embedded/`（已 gitignore，每次带 tag 构建都覆盖），再以 `-tags idevstd_embedded` 执行 vet/test/build；不带时编译 stub。

单独运行测试：

```bash
go vet ./cmd/... ./internal/...
go test ./cmd/... ./internal/...
```

### 目录约定

```
go.mod                      # 仓库根 Go module
cmd/idevstd/               # 入口 main.go 与 VERSION（二进制自身 SemVer，独立于 standards release 版本）
internal/                   # 路由与命令面实现（cli、route、fetch、embedded）
scripts/build-idevstd.sh / .ps1  # 构建脚本

tmp/_cache/main/            # 构建缓存（gitignored），GOCACHE/GOMODCACHE/GOTMPDIR
  go-build/ go-mod/ go-tmp/

tmp/idev-std/dist/          # 构建产物（gitignored，不提交）
  linux-amd64/idevstd
  windows-amd64/idevstd.exe
  darwin-arm64/idevstd
  host/idevstd[.exe]       # 仅 --host-only / -HostOnly
```
