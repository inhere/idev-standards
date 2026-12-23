<!-- template_id: runbook; template_version: 1.0.0 -->
# idevstd 安装与使用 Runbook

## 目的、范围与所有权

- 所有者: IDEV-STD 中央仓库维护者
- 状态: Draft 0.4
- 最后验证: 2026-12-22
- 范围: 分两部分。**使用者**部分：在一台机器上获取并装好 `idevstd`，只用 `setup`、`init`、`pack use`、`skills`、`update`、`check` 几条命令就能使用中央规范与外部规则包，出错时按错误里的 `next` 恢复。**维护者**部分：构建并打包 5 平台内嵌核心的 `idevstd` 二进制、发布核心与规则包、把二进制放进 PATH 与 Docker 镜像、排查路由问题。
- 非目标: 不覆盖 `release_flow` 各阶段的完整命令行、错误码与回滚（见 [`docs/runbook/release.md`](release.md)）；不覆盖 Plugin/marketplace 的安装或注册（按仓库 [`AGENTS.md`](../../AGENTS.md) 单独授权，只能用官方 Codex/plugin-creator 流程）；不覆盖业务工作区内部的 Profile 选择或规则正文解读。本 runbook 的编写与阅读**不授权**执行其中任何步骤。

## 前置条件与授权 Gate

通用：

1. 机器上有 `git` 与 Python 3.11 或更高版本；Windows 可用 `py -3` 启动器，也可用 `idevstd config set python=<python 3.11+ 可执行文件>` 指定。
2. 已拿到带内嵌核心的 `idevstd` 二进制（`idevstd version` 输出 `embedded=<release>@<revision 前 8 位>`；显示 `embedded=none` 的二进制只能路由，不能直接 `setup`）。获取方式见操作步骤第 1 步。

使用者：

3. 规则包在一个 git 仓库里，仓库根有 `rule-pack.json`，并按 `v<major>.<minor>.<patch>` 打了 tag。拉取只用 `git`（SSH 用 `ssh -T git@<host>` 能通，HTTPS 配好凭据助手）；`load`/`resolve` 从不联网。
4. 全局目录 `~/.idevstd`（Windows 为 `%USERPROFILE%\.idevstd`，可用 `IDEV_STD_HOME` 改位置）可写，含 `config.json`、`runtime/`、`packs/<name>/`、`cache/`、`locks/`。容器里不要写容器内的 `~/.idevstd`：只读挂载主机 runtime（和可选 packs）并用 `IDEV_STD_RUNTIME_ROOT` / `IDEV_STD_PACKS_ROOT` 指向它们；写入类命令在主机执行。
5. Agent Skills 目标目录（默认 `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills`，以及已存在的已知 Agent 目录）可写；Skill 由 `idevstd skills` 物理复制管理，不依赖 Codex plugin marketplace 缓存。

维护者：

6. 构建产物（`tmp/idev-std/dist/<os>-<arch>/idevstd[.exe]` 与 `tmp/idev-std/release/`）不提交仓库，每次安装前按需重新构建；构建需要 Go 1.22 或更高版本。
7. 授权 Gate（对齐 [`AGENTS.md`](../../AGENTS.md)「Issue 跟踪与 Git」「Release 一次性授权」条款）：把二进制复制进 PATH 目录、打入 Docker 镜像、发布核心或规则包、业务工作区的 `init`/`pack use` 写入，都是需要用户逐项单独授权的外部/生命周期动作；批准阅读本 runbook 不等于批准执行其中任一步骤。

## 安全与 secret 处理

- `idevstd` 直接定位单一 `~/.idevstd/runtime/` 并派发其中的 Python 脚本，不启动二次 Locator；runtime 来源必须是 clean 的 checkout（`doctor --consumer` 在安装与更新替换前强制校验），dirty 的开发 checkout 不作为消费来源。任何一步校验失败都 fail closed，不放宽。
- 规则包来源只记录在全局配置（`packs.<name>.source`），不写进工作区；包仓库地址里不要内嵌密码或 token，用 SSH 密钥或 Git 凭据助手。所有 git 调用设置 `GIT_TERMINAL_PROMPT=0` 且 SSH 加 `BatchMode=yes`，缺凭据时直接失败而不是卡在提示上。
- Skills 安装器拒绝根目录、`$HOME` 本身和含 symlink/reparse point 的 target；只写入 `.idevstd-skills.json` 清单声明的 4 个 `inhere-*` 目录，不触碰用户自己的 Skill；目标目录内出现未受管同名目录时 fail closed，需 `--force` 显式接管。
- Docker 中的 runtime 与 packs 目录必须只读挂载；写入类命令一律在主机执行。
- PATH 写入范围限定在当前用户已有的 PATH 工具目录，不以管理员/root 权限写系统级 PATH，除非另有单独授权。
- `IDEV_STD_TRACE=1` 只把最终 exec 的命令行写到 stderr，不落盘；本文档中的路径、版本号与地址均为占位符（`<bin-dir>`、`<runtime-root>`、`<packs-root>`、`<workspace>`、`<git 地址>`），不嵌入具体环境的真实值，也不含 token 或个人数据。

## 操作步骤

### 使用者

1. 动作: 获取 `idevstd` 二进制并放入 PATH 中的用户工具目录 `<bin-dir>`：
   - 方式 A（推荐，GitHub Releases 预编译包，内嵌核心 runtime）：从 `https://github.com/inhere/idev-standards/releases` 下载对应平台归档（支持 `linux/amd64`、`linux/arm64`、`darwin/amd64`、`darwin/arm64`、`windows/amd64`；Unix 为 `idevstd-<version>-<os>-<arch>.tar.gz`，Windows 为 `idevstd-<version>-windows-amd64.zip`）与 `checksums.txt`。核对哈希后解压到 `<bin-dir>`：
     ```bash
     # Linux / macOS
     sha256sum -c checksums.txt --ignore-missing
     tar -xzf idevstd-<version>-<os>-<arch>.tar.gz
     install -m 0755 idevstd <bin-dir>/idevstd
     ```
     ```powershell
     # Windows
     Get-FileHash idevstd-<version>-windows-amd64.zip -Algorithm SHA256
     Expand-Archive idevstd-<version>-windows-amd64.zip -DestinationPath <bin-dir>
     ```
   - 方式 B（[eget](https://github.com/inherelab/eget) 一键安装）：`eget i --add inhere/idev-standards`（同样拉取 Release 中的内嵌归档）。
   - 方式 C（`go install`，仅路由壳）：`go install github.com/inhere/idev-standards/cmd/idevstd@latest`（输出 `embedded=none`，需再通过维护者提供的源码仓库执行 `idevstd install --from <repo-dir>` 安装 runtime）。
   预期: 新终端中 `idevstd version` 输出 `idevstd <二进制版本> (<commit>) embedded=<release>@<revision 前 8 位>`（方式 C 在 `install --from` 前为 `embedded=none`）。
   停止条件: 校验 `checksums.txt` 不通过立即删除下载文件并停止，不得忽略哈希 mismatch。

2. 动作: 每台机器一次：`idevstd setup --pack <规则包 git 地址>`（不用规则包可省略 `--pack`；暂不安装 Agent Skills 加 `--no-skills`；指定目标 Agent 加 `--agent <列表>`）。
   预期: stderr 依次报告内嵌核心已安装、规则包已登记（含最新 tag）、Skill 目标安装结果，最后是 `check` 的表格；stdout 是一个 JSON 文档。`~/.idevstd` 下出现 `config.json`、`runtime/`、`packs/`、`cache/`、`locks/`；各目标 Agent 的 `skills/` 目录出现 4 个 `inhere-*` Skill 与 `.idevstd-skills.json`。
   停止条件: 任一错误按 `next` 处理；`IDEV_STD_PACK_FETCH_FAILED` 先用其 `next` 给出的命令检查凭据；`check` 有 FAIL 时退出码为 3，先按该行的修复命令处理再继续。

3. 动作: 新工作区：`cd <workspace>` 后 `idevstd init --profile <包名>:<profile>`（只用核心 Profile 时写 `--profile go-tools` 等；可重复 `--profile`）。
   预期: stderr 摘要列出 Profile、规则包与将写入的文件；stdout 是 preview JSON。交互终端会问 `Apply these changes? [y/N]`；非交互且未带 `--yes` 时只预览并退出 0，JSON 里的 `next` 是加了 `--yes` 的同一命令。写入的 `standards.json` 不记录版本号与 revision，`rule_pack` 为包名字符串。
   停止条件: 工作区已绑定且与请求不同时报 `INIT_TARGET_CONFLICT`，`next` 指向 `idevstd pack use`；不要手改 `standards.json`。

4. 动作: 已绑定的工作区加规则包或换 Profile：`idevstd pack use <包名>:<profile>`（同样先预览，再 `--yes` 或交互确认）。
   预期: 摘要显示 `runtime`（当前单一 runtime）、`profiles`、`rule pack`；规则包 Profile 被替换，核心 Profile 保留。缺规则包时自动拉取最新 tag 并安装到 `~/.idevstd/packs/<name>/`。
   停止条件: 规则包要求的 `core_min` 高于当前 runtime 时报 `RULE_PACK_CORE_TOO_OLD`，先运行 `idevstd update` 更新核心。

5. 动作: 注册/更新规则包：`idevstd pack add <git 地址> [--replace]`、`idevstd pack install <name>`、`idevstd pack update [name]`、`idevstd pack list`。
   预期: `pack add` 从最高 tag 的 `rule-pack.json` 读取包名并写入 `packs.<name>.source`，同时保留 bare 镜像；`pack install`/`pack update` 拉取最高 SemVer tag，经当前 runtime 校验后原子替换 `~/.idevstd/packs/<name>/`，输出 `INSTALLED` 或 `UPDATED`（无变化输出 `UNCHANGED`）；`pack list` 列出已登记来源与已安装版本/revision。
   停止条件: `IDEV_STD_PACK_TAG_MISSING`（仓库没有 SemVer tag 或 `rule-pack.json`）时联系包维护者补 tag，不手工替换目录。

6. 动作: 一站式更新本机：`idevstd update`（可加 `--core-only`、`--packs-only`、`--skills-only` 单选）。
   预期: 依次更新 core（配置了 `core.source` 时与内嵌 bundle 比较取更高 SemVer tag，否则用内嵌 bundle；revision 一致则保持 `UNCHANGED`）、逐个更新已登记的规则包、自动把 4 个 Skill 同步到全部目标 Agent 目录；stdout 输出单行 JSON 摘要（`status` 为 `UPDATED`/`UP_TO_DATE`/`SKIPPED`，`core`/`packs`/`skills` 各自状态）。
   停止条件: 任一阶段报错按 `next` 处理；容器内写只读挂载失败时转主机执行。

7. 动作: 管理 Agent Skills：`idevstd skills sync`（`install` 与 `sync` 同义）、`idevstd skills verify`、`idevstd skills uninstall`（可用 `--agent <列表>`、`--target <绝对目录>` 覆盖目标，`--force` 接管未受管同名目录）。
   预期: `sync` 把 4 个完整 Skill（排除 `scripts/`）物理复制到各目标目录并刷新 `.idevstd-skills.json`，输出 `INSTALLED`/`UPDATED`/`UNCHANGED`；`verify` 逐文件核对 hash，全部一致为 `OK`（退出 0），不一致报 `IDEV_STD_SKILL_VERIFY_FAILED`（退出 3）；`uninstall` 只删除受管文件与 `.idevstd-skills.json`，保留用户其他 Skill。
   停止条件: `IDEV_STD_SKILL_INSTALL_CONFLICT` 时先处理冲突目录，或确认后用 `idevstd skills sync --force` 接管；不要手工删除 `.idevstd-skills.json`。

8. 动作: 自检：`idevstd check [--workspace <workspace>]`。
   预期: stdout 一个 JSON（`status` 与 `items` 数组，每项含 `name`、`status`、`detail`、`fix`），stderr 一张表；检查项依次为 idevstd 版本、git、配置路径、Python ≥ 3.11、全局目录可写、runtime 路径与内容、已登记规则包的访问（`git ls-remote`，带超时，失败只给 WARN）、各目标 Agent 目录的 Skills 校验、当前工作区 manifest 与所需 pack。任一 FAIL 时退出码 3。
   停止条件: 按每行的 `fix` 命令处理；`check` 只读，不会替你修复。

### 维护者

9. 动作: 构建与打包：在仓库根目录运行 `bash scripts/build-idevstd.sh`（Windows 用 `scripts\build-idevstd.ps1`）；要带内嵌核心加 `--bundle-tag v<release>`（PowerShell 为 `-BundleTag v<release>`）；要生成发布归档与 `checksums.txt` 再加 `--archive`（PowerShell 为 `-Archive`），详见「附」。
   预期: 先 `go vet`/`go test` 通过，随后依次打印 5 个平台产物路径（`linux/amd64`、`linux/arm64`、`darwin/amd64`、`darwin/arm64`、`windows/amd64`）；带 `--archive`/`-Archive` 时同时在 `tmp/idev-std/release/` 生成对应 `.tar.gz`/`.zip` 归档与 `checksums.txt`。
   停止条件: `go vet`、`go test` 或交叉编译任一步失败立即停止，不得用 `--skip-tests`/`-SkipTests` 掩盖失败。

10. 动作（需单独授权）: 把对应平台产物复制到已有的 PATH 用户目录 `<bin-dir>`（Windows 为 `idevstd.exe`，Linux/macOS 需 `chmod +x`），重启终端或 Agent 进程。
    预期: 新终端中 `which idevstd`（Windows 用 `where idevstd`）指向 `<bin-dir>`，`idevstd version` 可直接执行。
    停止条件: `<bin-dir>` 不在 PATH 中或不可写时停止，不改用其他目录、不新增 PATH 条目。

11. 动作（需单独授权）: Docker：在调用方镜像里把 Linux 产物 `COPY` 为镜像内 PATH 上的 `/usr/local/bin/idevstd` 并设可执行位；只读挂载主机 `~/.idevstd/runtime` 到 `/opt/idev-std/runtime`，可选挂载 `~/.idevstd/packs` 到 `/opt/idev-std/packs`，并设 `IDEV_STD_RUNTIME_ROOT`、`IDEV_STD_PACKS_ROOT`（挂载片段见 [`plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml`](../../plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml)）。
    预期: 容器内 `idevstd version` 可执行，`idevstd probe --workspace <容器内工作区路径>` 返回 `BOUND`，`idevstd load`/`lint` 可用；需要写入 runtime/packs 的动作在容器中失败，请在主机执行 `idevstd update`。
    停止条件: 镜像构建失败，或 runtime/packs 挂载被改成可写时停止并回退 Dockerfile，不带着可写挂载验证。

12. 动作（需单独授权）: 发布核心：按 [`docs/runbook/release.md`](release.md) 的 `status → prepare → tag` 固定 source identity，推送 tag 后由 `.github/workflows/release.yml` 自动构建发布 5 平台内嵌归档与 `checksums.txt`（也可在本地用 `-BundleTag v<release>` 构建）；发布规则包：在包仓库打 `v<version>` tag 即可，使用者 `pack update` 时自行拉取。
    预期: `python plugins/inhere-dev-standards/scripts/validate_project.py` 为 PASS；`release_flow status` 的 `source`/`tag` 两层为 `MATCH`。
    停止条件: 遇到 `RELEASE_TAG_EXISTS`、`RELEASE_VERSION_SURFACE_MISMATCH`、`RELEASE_VALIDATOR_FAILED`、`RELEASE_TREE_DIRTY` 时停止，按 [`docs/runbook/release.md`](release.md) 处理；不得移动或强制覆盖已发布 tag。

13. 动作（需单独授权，在运行 Agent 的机器上执行）: 用新构建或新下载的二进制覆盖 PATH 中的 `idevstd`，然后运行一次 `idevstd update`。`update` 会安装内嵌的新 runtime、更新已登记规则包，并把 4 个最新 Skill 同步覆盖到全部目标 Agent 目录。
    预期: `idevstd update` 输出 `status: UPDATED`（或 `UP_TO_DATE`），`idevstd check` 全部 OK，`idevstd skills verify` 返回 `OK`。
    停止条件: `IDEV_STD_SKILL_INSTALL_CONFLICT`、`INSTALL_STAGING_FAILED` 或 `check` 出现 FAIL 时停止并按其 `fix` 命令处理，不手工复制 Skill 或 runtime 文件伪造已更新。

## 验证

使用者在一台装好的机器上依次运行，全部满足才算完成：

1. `idevstd version`: 单行 `idevstd <二进制版本> (<commit>) embedded=<release>@<revision 前 8 位>`，退出码 0。
2. `idevstd check`: 没有 FAIL（WARN 可按 `fix` 逐项处理），退出码 0。
3. `idevstd which --workspace <workspace>`: 单行 JSON；`runtime_root`、`packs_root`、`plugin_root` 都在当前 `~/.idevstd`（或覆盖路径）下，`runtime_root_source` 显示来源（`flag`、`env`、`config` 或 `default`）。
4. `idevstd skills verify`: `status` 为 `OK`，每个目标目录的 4 个 Skill 与当前 runtime 一致。
5. `idevstd probe --workspace <workspace>`: 返回 `BOUND`。
6. `idevstd load --workspace <workspace> --task explain --agent claude --consumer-mode --delivery semantic`: `status` 为 `FULL`（或 `REUSED`），完整读取 `payload_path` 指向的文件后 `payload_sha256` 与 receipt 一致。

维护者另需核对：`idevstd doctor --consumer --workspace <workspace>` 为 `PASS`；`idevstd script release_flow status --version <release> --workspace <repo>` 的 `source`/`tag` 为 `MATCH`。

## 回滚与恢复

- 工作区绑定：`init`、`pack use` 写入前都有 preview，写入是原子的；撤销用工作区自己的 Git（如 `git revert`）。
- 规则包：从全局配置移除登记用 `idevstd config unset packs.<name>.source`；`~/.idevstd/packs/<name>/` 是当前版本副本，需要回退时对包仓库 checkout 上一个 tag 后 `idevstd pack install <name>`（实际安装取决于来源最高 tag，必要时联系维护者发新 tag）。`cache/` 下的镜像可随时删除，下次需要时重新拉取。
- runtime：`~/.idevstd/runtime/` 在更新时以同父目录备份（`.<name>-old-<token>`）方式替换，成功后删除备份；需要回退时用旧版 `idevstd`（或 `idevstd install --from <旧 checkout>`）重新安装。
- 全局配置：删除 `~/.idevstd/config.json` 即回到默认值。
- Agent Skills：`idevstd skills uninstall` 删除受管的 4 个 Skill 与 `.idevstd-skills.json`，用户自己的 Skill 保留。
- 二进制：删除 `<bin-dir>` 中的 `idevstd`（Windows 为 `idevstd.exe`）即可，PATH 无需改动；Docker 删除对应 `COPY`/`chmod` 并重新构建。
- `.runtime-new-*`、`.runtime-old-*` 是安装与更新的临时/备份目录，正常结束即删除；残留可直接删除。
- 以上删除/移除本身仍属生命周期动作，需用户逐项授权。

## 证据保留

- 每一步实测的命令行与输出保存到执行所在工作区自己的 `tmp/idev-std/`，不写入系统临时目录、issue tracker 或 Plugin cache。
- `release_flow` 各阶段的结果 JSON 自动写入 `tmp/idev-std/release/<version>/<stage>-<timestamp>.json`，命令输出会打印路径（`evidence` 字段）。
- `IDEV_STD_TRACE=1` 把最终 exec 的命令行写到 stderr，便于连同输出一起归档。

## 排障与升级

Go 层的错误以单行 JSON 写 stdout：`{"error":"<code>","message":"...","next":"<命令>"}`，退出码固定为 `3`；`next` 是唯一的恢复命令，没有固定恢复动作时省略。按「首个稳定错误即停」处理：不重试同一类命令，只执行 `next`。目标脚本自身的 stdout/stderr/退出码逐字节透传，不包装、不重试、不回退到其他 root。

| 错误码 | 触发条件 | `next` |
|---|---|---|
| `IDEV_STD_RUNTIME_MISSING` | 单一 runtime 目录不存在，或其下找不到 `standards.py` | `idevstd setup` |
| `WORKSPACE_MANIFEST_NOT_FOUND` | 向上找不到 `standards.json` | `idevstd init --profile <profile>` |
| `PYTHON_NOT_FOUND` | `IDEV_STD_PYTHON` → 配置 → `python3` → `python` →（Windows）`py -3` 都不可用 | `idevstd config set python=<python 3.11+ 可执行文件>` |
| `IDEV_STD_CONFIG_INVALID` | 配置文件不是 JSON、含未知键或类型错误；`IDEV_STD_HOME`/`runtime_root`/`packs_root` 不是绝对路径 | `idevstd config list` |
| `IDEV_STD_SKILL_INSTALL_CONFLICT` | 目标 skills 目录已有未受管的同名 `inhere-*` 目录，或路径含 symlink/reparse point | `idevstd skills sync --force` |
| `IDEV_STD_SKILL_VERIFY_FAILED` | 目标目录的 Skill 文件缺失、内容 hash 不一致或清单不匹配 | `idevstd skills sync` |
| `IDEV_STD_PACK_SOURCE_MISSING` | 规则包没有登记来源 | `idevstd pack add <git 地址>` |
| `IDEV_STD_PACK_SOURCE_CONFLICT` | 同名规则包已登记了另一个地址 | 同一命令加 `--replace` |
| `IDEV_STD_PACK_FETCH_FAILED` | git 访问失败 | 访问检查命令（SSH 为 `ssh -T <user>@<host>`，HTTPS 为 `git ls-remote <url>` 并配置凭据助手） |
| `IDEV_STD_PACK_TAG_MISSING` | 仓库没有 SemVer tag，或 tag 上没有合法的 `rule-pack.json` | 让包维护者补 tag；已登记后重跑 `idevstd pack update <name>` |
| `IDEV_STD_PACK_NOT_PINNED` | 需要工作区所需规则包但当前工作区尚未选用它 | `idevstd pack use <pack>:<profile>` |
| `IDEV_STD_CORE_SOURCE_MISSING` | 需要从非内嵌核心更新但未配置 `core.source` | `idevstd config set core.source=<git 地址>` |
| `INSTALL_BUNDLE_UNAVAILABLE` | 对未内嵌核心的二进制执行 `install`/`setup`/`update` 且没有可用 runtime | 下载带内嵌核心的构建，或用 `--bundle-tag` 重新构建 |
| `INSTALL_BUNDLE_CORRUPT` | 内嵌 bundle 与记录的 sha256 不符（只防损坏，不认证来源） | 重新构建二进制，不要绕过校验 |
| `INSTALL_STAGING_FAILED` | 替换单一目录前失败：git 缺失、建目录、clone/checkout 失败、`doctor --consumer` 未通过 | 按 message 修复环境后重跑；不改用手工 clone 或手工覆盖目录 |

另有 Go 本地错误码：`SCRIPT_NOT_ALLOWED`（`idevstd script <name>` 不在白名单）、`LINT_RUNTIME_UNSUPPORTED`（当前 runtime 不含 `rule_lint.py`，`next` 为 `idevstd update`）、`DISPATCH_FAILED`（无法启动目标脚本）、`GIT_UNAVAILABLE`、`GIT_HOOKS_DIR_UNAVAILABLE`、`GIT_HOOKS_WRITE_FAILED`（`hooks --git` 相关）。目标 Python 脚本自身的稳定错误码（如 `RULE_PACK_CORE_TOO_OLD`、`INIT_TARGET_CONFLICT`、`STANDARDS_DIRTY`、`STANDARDS_RELEASE_REQUIRED`、`REVISION_UNAVAILABLE`）原样透传。

升级给 IDEV-STD 仓库维护者时，附 `idevstd check` 与 `idevstd which` 的完整输出及 `IDEV_STD_TRACE=1` 下的 stderr 命令行（写入执行方自己的 `tmp/idev-std/`，不要把含本机路径的内容贴到本仓库之外）。

## SUPMODE 续跑 hook

SUPMODE 运行中 Agent 想结束本轮但计划未完成时，Stop hook（`idevstd script continuation_hook --agent <claude|codex|suga>`）会让它继续。Supervisor 把状态写入 `<ws>/.idevstd/supmode/state.json`，续跑记录在同目录 `continuation.json`。该目录不应被 git 跟踪：`hooks check` 发现已跟踪会警告，但 idevstd 不改 `.gitignore`，请自行忽略。

| Agent | 安装 | 说明 |
|---|---|---|
| Claude | `idevstd hooks install --agent claude [--yes]` | 合并写入 `<ws>/.claude/settings.json`，保留已有 Stop hook；无 `--yes` 时先预览，交互确认后写入 |
| Codex | `idevstd hooks install --agent codex` | 续跑 hook 由 IDEV-STD Codex 插件携带，该命令不写文件；加 `--project` 才写 `<ws>/.codex/hooks.json` |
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

排障：没有续跑时设置 `IDEV_SUPMODE_DEBUG=1` 重启会话，停止码会写到 stderr。常见码：`NO_PROGRESS`（state 与上次提醒相同，Supervisor 尚未推进）、`COOLDOWN`（`IDEV_SUPMODE_COOLDOWN_SEC`，默认 30）、`MAX_CONTINUATIONS`（连续提醒达到 state 的 `max_continuations`，默认 8；人工发起的轮次或 `IDEV_SUPMODE_COUNT_WINDOW_SEC`（默认 3600）后重新计数）。路径可用 `IDEV_SUPMODE_STATE_FILE`、`IDEV_SUPMODE_COOLDOWN_FILE` 覆盖。契约见
[`continuation-hooks-contract.md`](../../plugins/inhere-dev-standards/skills/inhere-run-supmode/references/continuation-hooks-contract.md)。

## 附：idevstd 二进制参考

`idevstd` 是 PATH 级别的固定入口：它解析单一 `runtime/` 与 `packs/` 根、发现 Python，再把参数原样转交给 runtime 自己的脚本；Go 本地命令负责安装、更新、Skills 同步、规则包、工作区初始化与诊断。二进制版本（`cmd/idevstd/VERSION`）与 runtime 的 Plugin/Standards 版本解耦。结构概览见 [`docs/architecture.md`](../architecture.md)。

### 命令面

| `idevstd` 子命令 | 转交目标 | 说明 |
|---|---|---|
| `probe`、`load`、`resolve`、`validate`、`render`、`audit`、`doctor` | `~/.idevstd/runtime/.../standards.py` | 名称与参数与 Loader 完全一致，零翻译 |
| `script <name> ...` | 白名单内的 tracked 脚本 | 例如 `script validate_document --kind design <doc>`、`script continuation_check --state ...`、`script validate_preflight`、`script validate_handoff`、`script release_flow <stage> ...` |
| `lint [args...]` | `rule_lint.py` | 退出码 0 clean、1 errors、2 tool error，原样透传 |
| `which` / `version` | 无（Go 本地，只读） | 路由计划 JSON、二进制与内嵌 runtime 版本 |
| `install [--from <repo-dir>] [--runtime-root <dir>]` | 内嵌 bundle 或本地源码仓 HEAD | 校验 bundle/检出并运行 `doctor --consumer` 后原子替换单一 runtime；输出 `INSTALLED`/`ALREADY_INSTALLED` |
| `setup [--pack <url>] [--agent <list>] [--no-skills] [--force]` | 编排 | 建全局目录、安装内嵌 runtime、可选登记并安装规则包、全量安装 4 个 Skill、运行 `check` |
| `update [--core-only\|--packs-only\|--skills-only] [--agent <list>] [--force]` | 编排 | 更新 runtime、已登记规则包，并同步全部 Agent Skills；输出 JSON 摘要 |
| `skills install\|sync\|verify\|uninstall [--agent <list>] [--target <dir>] [--force]` | Go 本地 | 管理 4 个 Skill 在各 Agent 目录的落盘、校验与卸载 |
| `check [--workspace <dir>]` | 无（Go 本地，只读） | 逐项 `OK|WARN|FAIL` 与修复命令，FAIL 退出 3 |
| `init --profile <p>... [--workspace <dir>] [--agent <a>] [--rule-pack <name>] [--yes]` | 编排（runtime 的 `standards.py init`） | preview → 摘要 → 确认 → apply，写入无版本 pin 的 `standards.json` 与受管块 |
| `pack add <url> [--replace]` / `install <name>` / `update [name]` / `list` | 编排 | 登记来源（包名取自 `rule-pack.json`）、拉取最高 tag 到 `packs/<name>`、列出登记与已安装版本 |
| `pack use <name>:<profile>... [--yes]` | 编排（runtime 的 `standards.py` pack-use） | 切换工作区的 `rule_pack` 与规则包 Profile，保留核心 Profile |
| `hooks install\|check\|uninstall --agent <a>\|--git` | Go 本地 | 管理续跑 Stop hook 与 git hooks |
| `config set KEY=VALUE` / `get KEY` / `unset KEY` / `list` / `path` | 无（Go 本地） | 全局配置 |

### 路由旗标、环境变量与全局目录

- 全局目录 `~/.idevstd`（`IDEV_STD_HOME` 覆盖；Windows 为 `%USERPROFILE%\.idevstd`）：`config.json`、`runtime/`、`packs/<name>/`、`cache/core.git`、`cache/packs/<name>.git`、`locks/`。
- Runtime 根优先级：`--runtime-root` > `IDEV_STD_RUNTIME_ROOT` > 配置 `runtime_root` > `$IDEV_STD_HOME/runtime`；`which` 的 `runtime_root_source` 显示来源。二进制把解析结果以 `IDEV_STD_RUNTIME_ROOT` 与 `IDEV_STD_PACKS_ROOT` 注入它启动的子进程。
- Packs 根优先级：`IDEV_STD_PACKS_ROOT` > `$IDEV_STD_HOME/packs`。
- 配置文件位置：`IDEV_STD_CONFIG` > `$IDEV_STD_HOME/config.json`。允许的键：`runtime_root`、`python`、`core.source`、`packs.<name>.source`、`skills.targets`、`skip_env_vars`；未知键或类型错误报 `IDEV_STD_CONFIG_INVALID`。
- 委派子任务跳过加载：`IDEV_STD_SKIP=1`（或 `true`）或全局配置 `skip_env_vars` 中任一环境变量非空（如 `idevstd config set skip_env_vars=WORKER_JOB_ID`）时，`load` / `resolve` / `probe` 在 Go 层直接返回单行 JSON（`status: "SKIPPED"`）并退出 0，不启动 Python；`IDEV_STD_SKIP=0`（或 `false`）可覆盖 `skip_env_vars` 强制加载。`lint`、`check`、`script`、`validate`、`doctor` 等校验与管理命令不受影响。
- `--workspace <path>`：默认当前目录；向上查找 `standards.json`。
- `--standards-root <path>`：exact Plugin root，仅用于中央维护/诊断，原样透传给 runtime 脚本。
- `IDEV_STD_PYTHON`（或配置键 `python`，环境变量优先）：显式指定解释器。
- `IDEV_STD_TRACE=1`：把最终 exec 的命令行写入 stderr。

### 错误码

Go 层拥有 15 个 `route` 稳定错误码（上表前 15 行），加上若干本地子命令错误码（`SCRIPT_NOT_ALLOWED` 等，见排障节），全部写成单行 JSON，字段 `error`、`message` 与可选的 `next`。`next` 取调用点给出的具体命令，没有则取该码的固定恢复命令。

### 发版

`idevstd script release_flow <stage> ...` 驱动 [`AGENTS.md`](../../AGENTS.md)「Release 与运行时更新流程」，子命令依次为 `status`（只读分层报告）、`prepare`（批量升版版本面并提交）、`tag`（打 `v<release>` annotated tag）。会改变状态的子命令默认 dry-run，只有 `--apply` 才执行；完整命令行、预期输出、错误码与回滚见 [`docs/runbook/release.md`](release.md)。推送 tag 后由 `.github/workflows/release.yml` 自动构建发布 5 平台归档与 `checksums.txt`。

### 从内嵌 bundle 安装与更新

`idevstd install`：校验内嵌 bundle 的 sha256 后在 `<runtime-root>` 同父目录建 `.runtime-new-<token>`，`git clone` bundle 并 `checkout --detach <revision>`，运行该副本的 `standards.py doctor --consumer` 校验通过后，用同父目录备份方式原子替换 `<runtime-root>`（目标已存在则先改名为 `.runtime-old-<token>`，替换失败还原），输出 `INSTALLED` 或 `ALREADY_INSTALLED`。`idevstd update` 在 `core.source` 已配置时拉取最高 SemVer tag 与内嵌 bundle 比较，取更高者安装；否则使用内嵌 bundle。

平台：`linux/amd64`、`linux/arm64`、`darwin/amd64`、`darwin/arm64`、`windows/amd64`。目标机器需要 git 与 Python 3.11+。

**分发约束**：把二进制安装到 PATH、在任何机器执行 `setup`/`install` 或对外分发，均需对应授权；若从私有仓库构建，内嵌 bundle 会携带仓库完整历史，仅限私有分发。

### 非内嵌核心与规则包的来源

- 规则包：`pack add` 登记的 git 地址。拉取先到 `cache/packs/<name>.git` 的 bare 镜像（已有所需 tag 则不联网），再在同父目录 staging 里做非 bare detached clone（`--no-hardlinks`，不用 `--shared`/`--reference`），交给当前 runtime 的 `standards.py validate --rule-pack <staged>` 校验后原子替换 `packs/<name>`。
- 核心：内嵌版本离线安装；更新时若配置了 `core.source`，从该地址的 bare 镜像拉取最高 SemVer tag，与内嵌 bundle 比较取更高者。
- `core_min`：规则包 `rule-pack.json` 的可选字段，写核心最低版本；核心低于它时加载报 `RULE_PACK_CORE_TOO_OLD`。

### 构建与测试

源码为仓库根 Go module（`module github.com/inhere/idev-standards`，入口 `cmd/idevstd`，实现 `internal/`，仅标准库，`go.mod` 无 `require`）。

```bash
# 全 5 平台交叉编译（linux/amd64、linux/arm64、darwin/amd64、darwin/arm64、windows/amd64），默认先跑 go vet + go test
bash scripts/build-idevstd.sh

# 仅构建当前宿主平台，输出到 tmp/idev-std/dist/host/
bash scripts/build-idevstd.sh --host-only

# 跳过 go vet/go test，只构建
bash scripts/build-idevstd.sh --skip-tests

# 内嵌 tag 对应的 runtime，并打包 .tar.gz / .zip 与 checksums.txt 到 tmp/idev-std/release/
bash scripts/build-idevstd.sh --bundle-tag v<release> --archive
```

Windows 宿主使用等价的 PowerShell 脚本：

```powershell
scripts\build-idevstd.ps1
scripts\build-idevstd.ps1 -HostOnly
scripts\build-idevstd.ps1 -SkipTests
scripts\build-idevstd.ps1 -BundleTag v<release> -Archive
```

两个脚本都会：

1. 读取 `cmd/idevstd/VERSION` 与 `git rev-parse --short HEAD`（Git 不可用时 commit 记为 `unknown`），注入 `-ldflags "-s -w -X main.version=<VERSION> -X main.commit=<commit>"`。
2. 按 SR1210，把 `GOCACHE`、`GOMODCACHE`、`GOTMPDIR` 固定指向本仓库 `tmp/_cache/main/{go-build,go-mod,go-tmp}/`，从不使用系统临时目录。
3. 以 `CGO_ENABLED=0` 静态构建目标平台的二进制，输出并打印每个产物路径。
4. 带 `--bundle-tag <tag>` / `-BundleTag <tag>` 时，先 `git bundle create` + `git bundle verify`，把 `runtime.bundle` 与 `bundle.json`（release、`<tag>^{commit}` revision、sha256）写入 `internal/embedded/`（已 gitignore，每次带 tag 构建都覆盖），再以 `-tags idevstd_embedded` 执行 vet/test/build；不带时编译 stub。
5. 带 `--archive` / `-Archive` 时，重建 `tmp/idev-std/release/`，按平台生成 `idevstd-<version>-<os>-<arch>.tar.gz`（Unix，顶层 `idevstd`，mode `0755`）或 `.zip`（Windows，顶层 `idevstd.exe`），并按文件名排序写入 `checksums.txt`（LF 换行）。

单独运行测试：

```bash
go vet ./cmd/... ./internal/...
go test ./cmd/... ./internal/...
```

### 目录约定

```
go.mod                           # 仓库根 Go module
cmd/idevstd/                     # 入口 main.go 与 VERSION（二进制自身 SemVer）
internal/                        # 路由与命令面实现（cli、route、fetch、embedded）
scripts/build-idevstd.sh / .ps1  # 5 平台构建与打包脚本

tmp/_cache/main/                 # 构建缓存（gitignored），GOCACHE/GOMODCACHE/GOTMPDIR
  go-build/ go-mod/ go-tmp/

tmp/idev-std/dist/               # 构建产物（gitignored，不提交）
  linux-amd64/idevstd
  linux-arm64/idevstd
  darwin-amd64/idevstd
  darwin-arm64/idevstd
  windows-amd64/idevstd.exe
  host/idevstd[.exe]             # 仅 --host-only / -HostOnly

tmp/idev-std/release/            # 归档与 checksums.txt（仅 --archive / -Archive，gitignored）
```
