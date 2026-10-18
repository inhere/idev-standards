<!-- template_id: runbook; template_version: 1.0.0 -->
# idevstd 二进制安装与 PATH 接入 Runbook

## 目的、范围与所有权

- 所有者: IDEV-STD 中央仓库维护者（本文档由实施计划 P4-T7 起草）
- 状态: Draft 0.1
- 最后验证: 2026-09-15
- 范围: 把 `scripts/build-idevstd.sh`（或 `scripts\build-idevstd.ps1`）构建出的 `idevstd` 固定入口二进制安装到 Windows、WSL/Linux 主机与 Docker 镜像的 PATH 中，安装后用四个诊断子命令核对路由是否命中工作区当前 pin 的 runtime release，并给出升级、回滚与错误码排障步骤。
- 非目标: 不覆盖二进制本身的构建、`go test`/`go vet` 或跨平台交叉编译细节（见本文「附：idevstd 二进制参考」）；不覆盖 releases root 内容的发布、tag 或 release 生命周期；不覆盖 Plugin/marketplace 的安装或注册（该动作按仓库 CLAUDE.md 单独授权，且与本 runbook 无关）。本 runbook 的编写与阅读**不授权**执行其中任何步骤。

## 前置条件与授权 Gate

1. 构建产物已存在：`tmp/idev-std/dist/linux-amd64/idevstd`、`tmp/idev-std/dist/windows-amd64/idevstd.exe`、`tmp/idev-std/dist/darwin-arm64/idevstd`（三者均由同一次 `bash scripts/build-idevstd.sh` 产出；本仓库当前已实测存在 `linux-amd64` 产物，`idevstd version` 输出 `idevstd 0.1.0 (0de5a5e)`）。产物不提交仓库，每次安装前需按需重新构建。
2. Releases root 已就位且可读：
   - Windows/WSL 主机：`C:\idev\releases`（WSL 下同一目录为 `<releases-root>`）。
   - Docker：镜像内以只读方式挂载在 `/opt/idev-std-releases`（挂载方式本身不受本 runbook 影响）。
3. 操作者对目标安装目录具有写权限：
   - Windows 主机：`D:\env\bin\`（`pwsh.common.ps1` 已将 `D:/env/bin` 置于 Path 首位）；WSL/容器：`/d/env/linux-env/bin/`（由 `D:/env/linux-env` 挂载，`.docker.bashrc` 已将其置于 PATH 首位）。两者都是已有的 PATH 工具目录，不新增目录。
   - Docker：可编辑并重新构建承载 `idevstd` 的镜像（固定路径 `/opt/idev-std-bootstrap/idevstd`）。
4. 不需要修改任何 PATH：安装位置复用已有 PATH 目录（GW-D09，0.3 修订）。只需确认 `echo %PATH%`（Windows）或 `echo $PATH`（WSL）已包含上述目录。
5. 授权 Gate（对齐仓库 CLAUDE.md「Issue 跟踪与 Git」「外部/生命周期动作」条款与本计划人工 Gate 3）：把二进制复制进 PATH 目录、把二进制打入 Docker 镜像重新发布，均属于需要用户逐项单独授权的外部/生命周期动作；批准阅读或批准本 runbook 本身不等于批准执行其中任一步骤，执行前必须先获得该项独立批准。

## 安全与 secret 处理

- 二进制不做任何 release 身份校验（GW-D01/GW-D02）：全部身份核对仍由所选 release 自带的 `runtime_locator.py select` 完成。不要提供或使用任何绕过 Locator、直接 exec `standards.py` 的捷径。
- Docker 中的 releases root 必须保持只读挂载；安装步骤只在 bootstrap 层写入二进制本身，不得对 releases root 写入。
- PATH 写入范围限定在当前用户（Windows 用户 PATH、WSL/Linux 用户 shell profile）；不要以管理员/root 权限把 `idevstd` 写入系统级 PATH，除非另有单独授权。
- 二进制本身不持有、不读取、不写入任何 secret；`IDEV_STD_TRACE=1` 只把最终 exec 的命令行写到 stderr，不落盘、不写入 issue tracker 或 Plugin 缓存。
- 本文档中的路径均为本仓库与本机已确认的实际路径（非示例占位符）；不包含 token、签名 URL 查询串或个人数据。

## 操作步骤

1. 动作: 若尚无当天构建产物，运行 `bash scripts/build-idevstd.sh`（Windows 用 `scripts\build-idevstd.ps1`），在仓库根目录执行。
   预期: 命令打印 `go vet`/`go test` 通过信息，随后依次打印三个产物路径：`tmp/idev-std/dist/linux-amd64/idevstd`、`tmp/idev-std/dist/windows-amd64/idevstd.exe`、`tmp/idev-std/dist/darwin-arm64/idevstd`。
   停止条件: `go vet`、`go test` 或交叉编译任一步骤失败，立即停止，不进入后续安装步骤；先排查 Go 构建问题，不得跳过测试用 `--skip-tests` 掩盖失败。

2. 动作（Windows 主机，需单独授权后执行）: 把 `tmp\idev-std\dist\windows-amd64\idevstd.exe` 复制到 `D:\env\bin\idevstd.exe`（目录已存在且已在 Path 中）。
   预期: `D:\env\bin\idevstd.exe` 存在，文件大小与源文件一致。
   停止条件: 目标目录不可写、或 `D:\env\bin` 不在当前 `echo %PATH%` 中时停止，不改用其他目录、不新增 PATH 条目（GW-D09）。

3. 动作（Windows 主机）: 重启已打开的终端 / Agent 进程，使新文件被命令查找命中。
   预期: 新终端中 `idevstd version` 可执行且无需写全路径。
   停止条件: 新终端仍提示命令未找到，先用 `where idevstd` 核对 `D:\env\bin` 是否真的在 Path 中，再继续。

4. 动作（WSL/容器，需单独授权后执行）: 把 `tmp/idev-std/dist/linux-amd64/idevstd` 复制到 `/d/env/linux-env/bin/idevstd` 并 `chmod +x`。
   预期: `ls -l /d/env/linux-env/bin/idevstd` 显示可执行位；`/d/env/linux-env/bin/idevstd version` 可执行。
   停止条件: 目标目录不可写或已有同名文件属于其他用途时停止，不改用其他目录。

5. 动作（WSL/容器）: 重启 shell / Agent 进程（已加载环境的进程不会重新扫描 PATH 目录中的新文件命中缓存）。
   预期: 新 shell 中 `which idevstd` 指向 `/d/env/linux-env/bin/idevstd`。
   停止条件: `which idevstd` 指向其他路径（例如旧拷贝），先排查 PATH 中更靠前的同名条目再继续。

6. 动作（Docker，需单独授权后执行）: 在承载 bootstrap 层的 Dockerfile 中新增/更新一条 `COPY`，把 `tmp/idev-std/dist/linux-amd64/idevstd` 复制为镜像内 `/opt/idev-std-bootstrap/idevstd` 并设置可执行位（如 `COPY tmp/idev-std/dist/linux-amd64/idevstd /opt/idev-std-bootstrap/idevstd` 之后 `RUN chmod +x /opt/idev-std-bootstrap/idevstd`），releases root 的只读挂载方式不变。
   预期: 重新构建镜像后，容器内 `/opt/idev-std-bootstrap/idevstd version` 可执行；`/opt/idev-std-releases` 仍以只读方式挂载。
   停止条件: 镜像构建失败，或容器内 releases root 挂载模式被意外改为可写，立即停止并回退 Dockerfile 改动，不带着可写挂载继续验证。

7. 动作（可选，按机器单独授权后执行）: 用带内嵌 runtime 的二进制（`build.sh --bundle-tag v<release>` 构建）在该机器安装 runtime：`idevstd install`（或 `--releases-root <dir>`）。
   预期: 首次输出 promotion `apply` 结果（`status=CREATED`），`<releases-root>/<release>` 通过 `doctor --consumer`；再次运行输出一行 `{"status":"ALREADY_INSTALLED",...}`、退出 0；releases root 下无 `.install-*` 残留。
   停止条件: 任一 promotion 错误（版本冲突、原子创建不可用/失败、doctor 未过）或 `INSTALL_*` 错误时停止，不改用手工 clone；只读/9p 挂载上须改到宿主执行。stderr 报 `staging left at <path>` 时安装结果不变，手工删除该目录即可。

## 验证

以下四条命令用于确认安装是否生效、以及路由是否命中工作区当前 pin。命令本身与预期输出已在暂存目录用同一份 `linux-amd64` 构建产物手工验证（证据见「证据保留」一节），正式安装完成后应在真实 PATH 上的 `idevstd`（Windows 为 `idevstd.exe`）重复同样的命令做最终确认：

1. `idevstd version`
   预期（已实测，来自 `tmp/idev-std/dist/linux-amd64/idevstd`）:
   ```
   idevstd 0.1.0 (0de5a5e)
   ```
   （版本号取自 `cmd/idevstd/VERSION`，commit 取自构建时的 `git rev-parse --short HEAD`；正式安装后版本号应与当次构建一致。）

2. `idevstd releases`
   预期（已实测，`IDEV_STD_RELEASES_ROOT=<releases-root>`，`--workspace` 指向本仓库）：单行 JSON，`releases` 为 releases root 下严格 SemVer 目录的排序列表，`workspace_pin` 为当前工作区 `standards.json` 的 `standards_release`：
   ```json
   {"releases":["0.10.0","0.11.0","0.12.0","0.13.0","0.13.1","0.13.2","0.14.0","0.14.1","0.15.0","0.16.0","0.16.1","0.17.0","0.17.1","0.17.2","0.18.0","0.19.0"],"releases_root":"<releases-root>","workspace_pin":"0.19.0"}
   ```

3. `idevstd which --workspace <绑定工作区>`（本仓库实测用 `--workspace <repo>`）
   预期: 单行 JSON 路由计划；关键校验点是 `workspace_pin` 必须等于该工作区 `standards.json` 的 `standards_release`（本仓库为 `0.19.0`），且 `release`、`release_dir`、`plugin_root` 均落在同一 release 目录下：
   ```json
   {"identity_verified_by":"runtime_locator.py select (not by idevstd)","locator":"<releases-root>/0.19.0/plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/runtime_locator.py","manifest":"<repo>/standards.json","plugin_root":"<releases-root>/0.19.0/plugins/inhere-dev-standards","python":["python3"],"release":"0.19.0","release_dir":"<releases-root>/0.19.0","release_override":false,"releases_root":"<releases-root>","resolver_expected":"<releases-root>/0.19.0/plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/standards.py","trusted_launcher_expected":"<releases-root>/0.19.0/plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/trusted_launcher.py","workspace":"<repo>","workspace_pin":"0.19.0"}
   ```
   `workspace_pin` (`0.19.0`) 与本仓库 `standards.json` 中的 `standards_release` (`0.19.0`) 一致，判定通过。

4. `idevstd probe --workspace <绑定工作区>`
   预期: 转交目标 release 的 `standards.py probe`，输出该 release 自己的 JSON（非 idevstd 本地格式），本仓库实测：
   ```json
   {"action": "RESOLVE", "binding_status": "BOUND", "command": "probe", "managed_entry_files": ["<repo>/AGENTS.md", "<repo>/CLAUDE.md"], "manifest_path": "<repo>/standards.json", "workspace_root": "<repo>", "workspace_search_start": "<repo>"}
   ```
   `binding_status` 为 `BOUND` 即表示 probe 判定该工作区已正确绑定到所选 release。

四条命令的退出码在上述实测中均为 `0`。

## 升级

1. 中央仓库按既有 release 流程把新 runtime 发布到 `<releases-root>/<new-version>/`（该动作不属于本 runbook 范围，见仓库既有 release 流程）。
2. 业务工作区把自己的 `standards.json` 中的 `standards_release` 改为 `<new-version>`，并更新 `standards_revision`（此步骤由工作区自己完成，不涉及 `idevstd` 二进制）。
3. 下一次 `idevstd load`（或其他 Loader 子命令）会自动路由到新 pin 指向的 release；`idevstd` 二进制本身**不需要**重新安装或更新，因为二进制版本与 release 版本完全解耦（GW-D04）。
4. 用 `idevstd which --workspace <该工作区>` 确认 `workspace_pin` 与 `release`/`release_dir` 已经落到新版本；Plugin cache 或 Universal shim 是否需要刷新仍由该 release 自己的 `pickup-status` 子命令判断，`idevstd which` 不替代该诊断。
5. 仅当 `cmd/idevstd/`、`internal/` 自身发生变更（例如新增子命令、修复路由 bug）时才需要重新执行「构建 → 复制到已有 PATH 目录」流程；这属于二进制自身的版本升级，独立于上面的 release pin 升级。升级后重新运行「验证」一节的 `idevstd version`，确认版本号/commit 已更新为新构建的值。

## 回滚与恢复

- Windows: 删除 `D:\env\bin\idevstd.exe`；PATH 无需改动。
- WSL/容器: 删除 `/d/env/linux-env/bin/idevstd`；PATH 无需改动，重启 shell 即可。
- Docker: 从 Dockerfile 中移除对应的 `COPY`/`chmod` 指令并重新构建镜像；releases root 的只读挂载配置不受影响，无需回滚。
- `install` 新建的 `<releases-root>/<release>` 属 immutable runtime，删除前须确认无工作区 pin 它，且删除需重新授权；`.install-*` 残留可直接删除。
- 回滚是安全的：`idevstd` 不写任何文件、不持有状态，删除二进制后，原有的直接调用 Python 脚本方式（`python3 <release>/plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/standards.py ...` 等）仍然可用，不受影响。
- 恢复点：任一安装步骤失败后，只需删除已复制的二进制文件即可回到执行前状态；不需要撤销 release 或工作区改动，因为本 runbook 不涉及它们。

## 证据保留

- 手工验证记录（本次 P4-T7 起草时产生，未写入真实安装路径）: `tmp/idev-std/idev-std-plan/runbook-scratch/runbook-evidence.txt`，包含「验证」一节四条命令的完整实测输出，以及六个错误码（`IDEV_STD_RELEASES_ROOT_MISSING`、`WORKSPACE_MANIFEST_NOT_FOUND`、`RELEASE_DIR_MISSING`、`RELEASE_OVERRIDE_REJECTED`、`PYTHON_NOT_FOUND`、`LOCATOR_DISPATCH_FAILED`）的实测触发输出。
- 测试用的二进制拷贝与伪造 releases root/workspace 均位于 `tmp/idev-std/idev-std-plan/runbook-scratch/`（`bin/idevstd`、`fake-releases-root/`、`fake-releases-root2/`、`fake-ws/`），仅用于本 runbook 起草期间的命令核验，不代表真实安装。
- 正式执行安装后，操作者应把当次 `idevstd version`/`releases`/`which`/`probe` 的实际输出另存到执行方工作区自己的 `tmp/idev-std/` 下（按 CLAUDE.md「运行产物写入工作区自身的 `tmp/idev-std/`」的要求），不得写入系统临时目录或本仓库之外的位置。

## 排障与升级

| 错误码 | 触发条件 | 处理 |
|---|---|---|
| `IDEV_STD_RELEASES_ROOT_MISSING` | 未设置 `IDEV_STD_RELEASES_ROOT`，也未传 `--releases-root` | 设置 `IDEV_STD_RELEASES_ROOT` 指向正确的 releases root（Windows/WSL: `C:\idev\releases` / `<releases-root>`；Docker: `/opt/idev-std-releases`），或显式传 `--releases-root` |
| `WORKSPACE_MANIFEST_NOT_FOUND` | 从 `--workspace`（或当前目录）向上找不到含合法 `standards_release` 的 `standards.json` | 确认命令的工作目录/`--workspace` 落在已绑定的工作区内；工作区若尚未绑定，先完成工作区侧的 `standards.json` 接入（不属于本 runbook 范围） |
| `RELEASE_DIR_MISSING` | `<releases-root>/<pin>` 目录不存在 | 核对 `standards.json` 里的 `standards_release` 拼写，以及该版本目录是否确实存在于 releases root 下（用 `idevstd releases` 核对可用版本列表） |
| `PYTHON_NOT_FOUND` | `IDEV_STD_PYTHON` → `python3` → `python` →（Windows）`py -3` 全部不可用 | 安装或修复 Python 3 解释器；或设置 `IDEV_STD_PYTHON` 显式指向可执行的解释器路径 |
| `LOCATOR_DISPATCH_FAILED` | Locator 未返回 `SELECTED`、返回的 `resolver_path` 越出所路由的 Plugin root、或 Locator 进程本身无法启动/输出不是合法 JSON | 用 `idevstd locate --workspace <ws>` 查看 Locator 的原始输出定位具体原因；若是 `--standards-root` 指向了错误的 Plugin root，改用正确路径；若怀疑 release 本身损坏，核对该 release 目录下 `runtime_locator.py` 是否完整 |
| `INSTALL_BUNDLE_UNAVAILABLE` | 对未内嵌 runtime 的二进制执行 `install` | 用 `--bundle-tag` 重新构建 |
| `INSTALL_BUNDLE_CORRUPT` | 内嵌 bundle 与记录的 sha256 不符 | 重新构建二进制，不要绕过校验 |
| `INSTALL_STAGING_FAILED` | git 缺失、建目录、clone/checkout 失败或 preview 输出无法识别 | 按 message 修复环境后重跑；不改用手工 clone |
| `RELEASE_OVERRIDE_REJECTED` | 在 `load`/`resolve`/`trusted`/`script`/`install` 等子命令上传了 `--release` | consumer 路径必须使用工作区 `standards.json` 的 pin，去掉 `--release`；诊断用途改用允许该旗标的子命令（`locate`、`which`、`doctor`、`pickup-status`、`validate`） |

升级路径与本表使用方式：出现上表任一错误码时，按「首个稳定错误即停」的既有纪律处理——不要重试同一类命令，只执行上表给出的唯一恢复动作；仍无法解决时，升级给 IDEV-STD 仓库维护者，并附带 `idevstd which`/`idevstd locate` 的完整输出与 `IDEV_STD_TRACE=1` 下的 stderr 命令行（写入执行方自己的 `tmp/idev-std/`，不得粘贴到本仓库外的系统临时目录或分享含本机路径以外的敏感信息）。

## 附：idevstd 二进制参考

`idevstd` 是 PATH 级别的固定入口二进制：它只负责定位工作区当前 pin 的 IDEV-STD runtime release、发现 Python 解释器，然后把参数原样转交给该 release 自己的 Python 脚本（`runtime_locator.py`、`standards.py`、`plugins/inhere-dev-standards/scripts/*.py`）执行。二进制本身**从不**校验 release 身份、不解析 Profile、不实现 Resolver 或 Trusted Launcher 合同——这些全部仍由所选 release 内的 Locator/Loader 完成。二进制版本（见 `cmd/idevstd/VERSION`）与 release 版本完全解耦，同一份二进制可服务所有历史与未来 release。

结构概览见 `docs/architecture.md`。

### 命令面

子命令名与转交目标与 Loader/Locator 完全一一对应，不引入别名或新语义命令：

| `idevstd` 子命令 | 转交目标 | 说明 |
|---|---|---|
| `probe`、`load`、`resolve`、`validate`、`render`、`audit`、`doctor`、`pickup-status`、`init`、`skill-shims` | `resolver_path`（`standards.py`） | 名称与参数与 Loader 完全一致，零翻译 |
| `trusted ...` | `runtime_locator.py exec-trusted --entry trusted ...` | 保持由 Bootstrap Adapter dispatch 的 Trusted 合同 |
| `script <name> ...` | `plugin_root/scripts/<name>.py` | 例如 `script continuation_check --state ...`；`<name>` 限定为白名单内的 tracked 脚本，其中 `script release_flow <stage> ...` 驱动 AGENTS.md 四阶段发版流程（见下「发版」） |
| `locate` | 直接输出 Locator `select` 的 JSON | 诊断用 |
| `releases` | 无（Go 本地） | 列出 releases root 下严格 SemVer 目录与当前 pin |
| `which` | 无（Go 本地） | 打印本次将使用的 root、pin、release 目录、解释器、目标脚本；不执行 |
| `version` | 无（Go 本地） | 二进制自身版本（`cmd/idevstd/VERSION`）、构建时注入的 commit 与内嵌 runtime（`embedded=<release>@<revision 前 8 位>` 或 `embedded=none`） |
| `install [--releases-root <dir>]` | 内嵌 release 自带的 `runtime_release_promotion.py` | 把内嵌 bundle 安装为 `<releases-root>/<release>`；见下「从内嵌 bundle 安装」 |
| `config set KEY=VALUE` / `get KEY` / `unset KEY` / `list` / `path` | 无（Go 本地） | 全局配置 `~/.config/idev-std/config.json`（Windows 为 `%USERPROFILE%\.config\idev-std\config.json`），键限 `releases_root`、`python` |

### 路由旗标与环境变量

- `IDEV_STD_RELEASES_ROOT`：releases root；也可用 `idevstd config set releases_root=<dir>` 写入全局配置而无需改环境变量（已打开的会话立即可用）。优先级固定为 `--releases-root` 旗标 > 环境变量 > 配置文件；三者都没有时返回 `IDEV_STD_RELEASES_ROOT_MISSING`。二进制会把解析出的 root 以 `IDEV_STD_RELEASES_ROOT` 注入它启动的 Locator/Loader 子进程，Python 侧无需感知配置文件；`which` 的 `releases_root_source` 显示实际来源。
- `IDEV_STD_CONFIG`：覆盖配置文件路径（测试/CI 用）。
- `--workspace <path>`：默认当前目录；向上查找 `standards.json`，找不到返回 `WORKSPACE_MANIFEST_NOT_FOUND`。
- `--release <semver>`：显式覆盖 pin，仅 `locate`、`which`、`doctor`、`pickup-status`、`validate` 接受；`load`、`resolve`、`trusted`、`script` 等 consumer 路径收到该旗标时返回 `RELEASE_OVERRIDE_REJECTED`。接受时会在 stdout 首行前向 stderr 写一行 `release_override=true`。
- `--standards-root <path>`：exact root 兼容，原样透传给 Locator，不由 Go 层解释。
- `IDEV_STD_PYTHON`（或配置键 `python`，环境变量优先）：显式指定解释器；否则按固定顺序发现 `python3` → `python` → （Windows）`py -3`，全部缺失返回 `PYTHON_NOT_FOUND`。
- `IDEV_STD_TRACE=1`：把最终 exec 的命令行写入 stderr 单行，便于记录到 `tmp/idev-std/`。

### 错误码

Go 层只拥有以下十个稳定错误，全部以单行 JSON（`{"error":<code>,"message":...}`）写 stdout，退出码固定为 `3`；目标脚本自身的 stdout/stderr/退出码逐字节透传，不包装、不重试、不回退到其他 root：

| 错误码 | 触发条件 |
|---|---|
| `IDEV_STD_RELEASES_ROOT_MISSING` | 未设置 `IDEV_STD_RELEASES_ROOT` |
| `WORKSPACE_MANIFEST_NOT_FOUND` | 从 `--workspace` 向上找不到含合法 `standards_release` 的 `standards.json` |
| `RELEASE_DIR_MISSING` | `<releases-root>/<pin>` 目录不存在 |
| `PYTHON_NOT_FOUND` | 找不到任何可用 Python 解释器 |
| `LOCATOR_DISPATCH_FAILED` | Locator 未返回 `SELECTED`、`resolver_path` 越界、或目标脚本无法启动 |
| `RELEASE_OVERRIDE_REJECTED` | `--release` 用在不接受该旗标的子命令上（含 `install`） |
| `DEFAULT_RELEASE_UNRESOLVED` | 工作区无 pin 且 `default_release` 无法解析 |
| `INSTALL_BUNDLE_UNAVAILABLE` | 二进制未内嵌 runtime（未用 `--bundle-tag` 构建） |
| `INSTALL_BUNDLE_CORRUPT` | 内嵌 bundle 与记录的 sha256 不符（只防损坏，不认证来源） |
| `INSTALL_STAGING_FAILED` | 调用 promotion 之前失败：git 缺失、建目录、clone/checkout 失败、preview 输出无法识别 |

### 发版

`idevstd script release_flow <stage> ...` 驱动 AGENTS.md「Release 与 Agent Plugin 采用流程」四阶段，六个子命令依次为 `status`（只读报告 source/tag/runtime/cache/shim/pin 各层 MATCH/MISMATCH/UNVERIFIED）、`prepare`（批量升版版本面）、`tag`（打 annotated tag）、`publish`（发布 immutable runtime）、`refresh-cache`（刷新 Codex marketplace/Plugin 与 Loader shim）、`adopt`（工作区采用新 pin）。全部会改变状态的子命令默认 dry-run，只有 `--apply` 才执行，且每个阶段先跑自己的前置 Gate，不通过即返回稳定 `RELEASE_*` 错误码并停止（脚本源码见 `plugins/inhere-dev-standards/scripts/release_flow.py`）。完整的逐阶段命令、预期输出、停止条件、错误码排障与回滚步骤见 `docs/runbook/release.md`。

### 从内嵌 bundle 安装

`idevstd install [--releases-root <dir>]`：releases root 按旗标 > `IDEV_STD_RELEASES_ROOT` > config 解析（不存在则创建），在其下临时目录 `.install-<token>/` 从内嵌 bundle `clone` 并 `checkout --detach <revision>`，再调用该 clone 自带的 `runtime_release_promotion.py preview`：`ALREADY_PRESENT` 时输出一行 `{"status":"ALREADY_INSTALLED",...,"target_path":...}` 并退出 0；`CREATED` 时以 preview 的 staging token 执行 `apply`，其输出与退出码原样透传；其余 promotion 错误同样原样透传。身份、版本冲突、原子创建与 doctor 全部由 promotion 判定，Go 不做身份校验。临时目录在结束时删除；删除失败只在 stderr 报残留路径，不改变结果，残留的 `.install-*` 可手工删除（`releases` 不会列出它们）。

平台：Windows、Linux 支持；macOS 二进制可路由，但 `install` 会透传 promotion 的 `STANDARDS_PROMOTION_ATOMIC_RENAME_UNAVAILABLE`；只读或 9p 挂载（如 Docker 中的 releases root）上与 publish 相同，须在宿主执行。目标机器需要 git 与 Python。

**分发约束**：在公开仓库首版之前，从当前私有仓库构建的二进制内嵌私有仓库的完整历史，只能私有分发；把二进制安装到 PATH、在任何机器执行 `install`、任何分发均需单独授权。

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
bash scripts/build-idevstd.sh --host-only --bundle-tag v0.27.0
```

Windows 宿主使用等价的 PowerShell 脚本：

```powershell
scripts\build-idevstd.ps1
scripts\build-idevstd.ps1 -HostOnly
scripts\build-idevstd.ps1 -SkipTests
scripts\build-idevstd.ps1 -HostOnly -BundleTag v0.27.0
```

两个脚本都会：

1. 读取 `cmd/idevstd/VERSION` 与 `git rev-parse --short HEAD`（Git 不可用时 commit 记为 `unknown`），注入 `-ldflags "-s -w -X main.version=<VERSION> -X main.commit=<commit>"`。
2. 按 SR1210，把 `GOCACHE`、`GOMODCACHE`、`GOTMPDIR` 固定指向本仓库 `tmp/_cache/main/{go-build,go-mod,go-tmp}/`，从不使用系统临时目录。
3. 以 `CGO_ENABLED=0` 静态构建三个目标平台的二进制，输出并打印每个产物路径。
4. 带 `--bundle-tag <tag>` / `-BundleTag <tag>` 时，先 `git bundle create` + `git bundle verify`，把 `runtime.bundle` 与 `bundle.json`（release、`<tag>^{commit}` revision、sha256）写入 `internal/embedded/`（已 gitignore，每次带 tag 构建都覆盖），再以 `-tags idevstd_embedded` 执行 vet/test/build；不带时编译 stub，残留的 bundle 文件不影响构建。

单独运行测试：

```bash
go vet ./cmd/... ./internal/...
go test ./cmd/... ./internal/...
```

### 目录约定

```
go.mod                      # 仓库根 Go module
cmd/idevstd/               # 入口 main.go 与 VERSION（二进制自身 SemVer，独立于 standards release 版本）
internal/                   # 路由与命令面实现（cli、route、embedded）
scripts/build-idevstd.sh / .ps1  # 构建脚本

tmp/_cache/main/            # 构建缓存（gitignored），GOCACHE/GOMODCACHE/GOTMPDIR
  go-build/ go-mod/ go-tmp/

tmp/idev-std/dist/          # 构建产物（gitignored，不提交）
  linux-amd64/idevstd
  windows-amd64/idevstd.exe
  darwin-arm64/idevstd
  host/idevstd[.exe]       # 仅 --host-only / -HostOnly
```

## 附：新工作区接入（onboarding）
# IDEV-STD 新机器/容器 Onboarding Runbook

### 目的、范围与所有权

- 所有者: IDEV-STD 中央仓库维护者
- 状态: Draft 0.1
- 最后验证: 2026-09-15
- 范围: 一台刚 clone 完 `inhere-dev-standards` 的全新机器（Windows 宿主与/或挂载同一 releases root 的 Linux 开发容器），从零把它带到一套可工作的 IDEV-STD 环境：安装 `idevstd` 固定入口二进制、指向 releases root、发布或获取首个 runtime release、刷新 Codex/Claude/Universal 缓存与 shim、把一个业务工作区接入 Profile。本文档只给出命令、预期观察与停止条件，逐条命令的完整排障、回滚细节以 `docs/runbook/install.md`（二进制安装）与 `docs/runbook/release.md`（`release_flow.py` 四阶段）为准，本文档不复制其正文，只在需要跨步骤串联时引用。
- 非目标: 不覆盖 `idevstd` 二进制本身的构建细节、`go vet`/`go test`（见 `docs/runbook/install.md` 附录）；不覆盖 `release_flow.py` 各阶段的完整命令行、错误码表与回滚（见 `docs/runbook/release.md`）；不覆盖 Plugin/marketplace 的手工安装或重装（该动作按仓库 CLAUDE.md 需单独授权，且只能用官方 Codex/plugin-creator 流程）；不覆盖业务工作区内部的 Profile 选择或规则正文解读。本文档的编写与阅读**不授权**执行其中任何步骤。

### 前置条件与授权 Gate

1. 已安装 `git`、Python 3.11 或更高版本；如需要在本机构建 `idevstd` 二进制，另装 Go 1.22 或更高版本；如需要使用 Codex，另装 `codex` CLI。
2. 已 clone 本仓库（`inhere-dev-standards`）到本机，且能访问已发布 releases 所在的 releases root（Windows 宿主可写，Linux/容器至少只读挂载可读）。
3. 明确知道：clone 下来的这份源码仓库本身**不是 runtime**——它是 attached 的 source checkout，只用于中央规范维护；Loader 对 source checkout 执行 mutating 任务会返回 `STANDARDS_RELEASE_REQUIRED`（见 README「开发、运行与发现三层隔离」与 `plugins/inhere-dev-standards/skills/inhere-load-standards/references/runtime-consumer.md`）。业务消费必须落在 releases root 下某个 clean、detached 的 runtime release 目录。
4. 授权 Gate（对齐仓库 CLAUDE.md「Issue 跟踪与 Git」「外部/生命周期动作」条款）：把二进制复制进 PATH 目录（步骤 3）、发布首个 runtime（步骤 5）、刷新 Codex/Claude 缓存与 shim（步骤 7）、把业务工作区 `init --apply`（步骤 8），均属于需要用户逐项单独授权的外部/生命周期动作。批准阅读或批准本 runbook 本身不等于批准执行其中任一步骤，每一步执行前必须先获得该项独立批准；已获批准的某一步骤不自动覆盖同一 onboarding 流程中的其他步骤，也不覆盖其他业务工作区各自的接入授权。

### 安全与 secret 处理

- `idevstd` 二进制本身不做任何 release 身份校验，也不持有、不读取、不写入任何 secret；所有身份核对仍由所选 release 自带的 Locator/Loader/Resolver 完成。不要用绕过 Locator、直接 exec `standards.py` 的捷径。
- Docker/容器场景下 releases root 必须始终保持只读挂载；安装、发布、刷新缓存等动作若在容器内探测到需要写 releases root，预期结果是停在 `RELEASE_HOST_EXECUTION_REQUIRED` 并转到宿主执行，不得在容器内绕过挂载写入。
- PATH 写入范围限定在当前用户已有的 PATH 工具目录，不以管理员/root 权限写入系统级 PATH，除非另有单独授权。
- `IDEV_STD_TRACE=1` 只把最终 exec 的命令行写到 stderr，不落盘、不写入 issue tracker 或 Plugin cache；本文档中所有版本号、工作区路径、Profile 均为占位符（`<version>`、`<workspace>`、`<profile>`、`<releases-root>`），不嵌入某一次具体环境的真实值，也不包含 token、签名 URL 查询串或个人数据。

### 操作步骤

1. 动作: 确认本机工具链就绪：`git --version`、`python3 --version`（Windows 可用 `python --version`）；如本步需要在本机构建二进制再加 `go version`；如需要 Codex 再加 `codex --version`。
   预期: 各命令按需输出版本号；Python 版本 ≥ 3.11，Go（若需要）版本 ≥ 1.22。
   停止条件: 任一必需工具缺失或版本不达标时停止，先安装/升级后再继续；不得用不满足最低版本的解释器或工具继续后续步骤。

2. 动作: 创建（或确认已存在）versioned releases collection 根目录 `<releases-root>`。Windows 宿主示例：`New-Item -ItemType Directory -Force -Path "C:\idev\releases"`；Linux/容器内该目录通常是同一宿主目录的只读挂载（例如 `<releases-root>`），挂载配置见 README「Docker 工作区」，不在容器内另建可写副本。
   预期: `<releases-root>` 目录存在；Windows 宿主上可写；容器内至少可读。
   停止条件: 目录创建失败（权限不足）或容器内预期挂载未生效时停止，先解决宿主权限或挂载配置，不在容器内临时创建替代可写目录。

3. 动作（需单独授权）: 安装 `idevstd` 固定入口二进制到已有 PATH 目录。来源二选一：(a) 在本仓库根目录本机构建——`bash scripts/build-idevstd.sh`（Windows 用 `scripts\build-idevstd.ps1`）；或 (b) 从另一台已装好的机器复制同平台产物。安装目标（复用已有 PATH 目录，不新增 PATH 条目）：Windows 宿主 `D:\env\bin\idevstd.exe`；Linux/容器 `/d/env/linux-env/bin/idevstd`（需 `chmod +x`）。完整命令、预期输出与四条诊断命令的实测样例见 `docs/runbook/install.md`。
   预期: 新终端/新 shell 中 `idevstd version` 可直接执行（无需写全路径），输出形如 `idevstd <binary-version> (<commit>)`。
   停止条件: 新终端仍提示命令未找到，先用 `where idevstd`（Windows）或 `which idevstd`（Linux）核对安装目录是否真的在当前 PATH 中，再按 `idev-std-install-runbook.md`「排障与升级」处理；不得新增 PATH 目录绕过检查。

4. 动作: 不修改任何环境变量，改用 `idevstd` 的全局配置文件把二进制指向 `<releases-root>`：`idevstd config set releases_root=<releases-root>`；随后 `idevstd config get releases_root` 核对已写入的值，`idevstd config path` 确认配置文件位置（Linux/WSL/容器为 `~/.config/idev-std/config.json`，Windows 为 `%USERPROFILE%\.config\idev-std\config.json`）。
   预期: `config get releases_root` 回显刚设置的 `<releases-root>`；`config path` 回显对应平台的配置文件绝对路径且文件存在。生效优先级固定为：显式 `--releases-root` 旗标 > `IDEV_STD_RELEASES_ROOT` 环境变量 > 配置文件；二进制会把最终解析出的 releases root 一并导出给它转交的 Python 脚本，Locator/Loader 本身不需要再单独设置环境变量。仍然设置 `IDEV_STD_RELEASES_ROOT` 环境变量同样有效（其优先级高于配置文件）；两种方式任选其一，按本机既有习惯决定即可，不要求二者同时设置。
   停止条件: `idevstd config set` 报错（例如当前安装的二进制版本尚不支持 `config` 子命令）时，改用设置 `IDEV_STD_RELEASES_ROOT` 环境变量达到同等效果，并在证据记录中注明所用二进制版本号；不得手工编辑配置文件以外的位置伪造该配置生效。

5. 动作（需单独授权）: 发布或获取首个 runtime release。正常路径——在**源码仓库所在的 Windows 宿主**上，从已随 clone 一起获得的 tag 发布：先 dry-run `python plugins/inhere-dev-standards/scripts/release_flow.py publish --version <version>`（核对 `status: DRY_RUN` 与 `planned_result=CREATED`），确认无误后 `python plugins/inhere-dev-standards/scripts/release_flow.py publish --version <version> --apply`；该命令要求 tag `v<version>` 已存在。在容器内执行同一条命令预期直接停在 `RELEASE_HOST_EXECUTION_REQUIRED`，错误 JSON 的 `details.host_command` 会打印一条可在宿主直接运行的等价命令——这是设计好的停止点，不是失败，不要在容器内重试或绕过。替代路径：从另一台机器直接复制一份已发布的 `<releases-root>/<version>` 目录（它本身是一个 self-contained detached git repo），复制后用 `idevstd doctor --consumer --release <version> --standards-root <releases-root>/<version>/plugins/inhere-dev-standards --workspace <central repo>` 核实其完整性。
   预期: `publish --apply` 成功后 `status: APPLIED`，新 runtime 自身的 `doctor --consumer` 为 `PASS`；或替代路径下同一条 `doctor` 命令为 `PASS`。随后 `idevstd releases` 的单行 JSON 输出中 `releases` 列表包含 `<version>`。
   停止条件: 遇到 `RELEASE_TAG_TARGET_MISMATCH`（tag 不存在）、`RELEASE_RUNTIME_EXISTS`（目标版本目录已存在）或 `RELEASE_PROMOTION_GATE_FAILED`（doctor/identity 未通过）中任一，停止，按 `docs/runbook/release.md`「排障与升级」处理；不得手工在 releases root 下创建版本目录绕过 promotion。

6. 动作: 核实中央仓库自身（clone 下来已自带 `standards.json` pin）是否已正确绑定到刚发布/获取的 runtime：`idevstd probe --workspace <central repo>`，再 `idevstd load --workspace <central repo> --task explain --agent claude --consumer-mode --delivery semantic --thinking-mode rigorous`。
   预期: `probe` 返回 `binding_status: BOUND`（`action: RESOLVE`）；`load` 返回 `status: FULL`（或该 revision 已加载过时为 `REUSED`），并给出 `payload_path`；完整读取该 payload 文件后核对其内容的 `payload_sha256` 与 receipt 中的值一致，即模板要求的 hash 校验。
   停止条件: `probe` 返回非 `BOUND`（例如 `WORKSPACE_BINDING_BROKEN`），或 `load` 未达到 `FULL`/`REUSED`、payload hash 核对不一致时停止，回到步骤 5 核对 runtime 是否真的发布/复制成功、本仓库 `standards.json` 的 `standards_release`/`standards_revision` 是否与该 runtime 一致；不得跳过 hash 核对直接视为已绑定。

7. 动作（需单独授权，在运行 codex/Claude 的机器上执行）: 刷新 Codex marketplace/Plugin 缓存与 Claude/Universal Loader shim：先 dry-run `python plugins/inhere-dev-standards/scripts/release_flow.py refresh-cache --version <version> --codex --shims claude,universal --bound-workspace <central repo>`，核对无误后加 `--apply`。脚本内部依次执行：必要时先 `codex plugin marketplace remove` 再 `codex plugin marketplace add` 指向该 runtime 的 marketplace，随后 `codex plugin add <plugin>@<marketplace>` 并用 `codex plugin list` 核对 `installed, enabled` 与版本号，逐文件核对用户 cache 与 runtime Plugin 内容一致；再对 `claude`、`universal` 两个 Adapter 各自执行 `skill-shims preview → install --apply → verify`。若不便运行该脚本，可直接使用其内部调用的官方命令作为回退：`codex plugin marketplace add`/`codex plugin add`/`codex plugin list`，以及对应 release 自带的 `skill-shims install --apply`；不手工编辑 `config.toml` 或 cache 目录。
   预期: `status: APPLIED`；`codex plugin list` 显示目标 Plugin 为 `installed, enabled` 且版本等于 `<version>`；shim `verify` 返回 `status: VERIFIED` 且 `plugin_version` 等于 `<version>`。
   停止条件: 遇到 `RELEASE_CACHE_MISMATCH`（`codex` 不在 PATH、marketplace/plugin 命令失败，或 cache 与 runtime 内容逐文件不一致）或 `RELEASE_SHIM_NOT_VERIFIED`（某 Adapter 未通过 verify 或版本不对）时停止，按 `docs/runbook/release.md` 对应错误码处理；不手工复制文件伪造已刷新。

8. 动作（需单独授权，逐个业务工作区各自单独授权）: 为业务工作区 `<workspace>` 接入 Profile `<profile>`：先预览 `idevstd init --workspace <workspace> --profile <profile> --agent universal --agent claude --pin-current-revision --consumer-mode`，核对返回 JSON 的 `status: PREVIEW`、`canonical_identity: inhere-dev-standards`、`profiles`/`agents` 与目标一致，并记下 preview 中目标 release 的 git head；确认无误后带上 `--expected-revision <preview 中的 git head>` 与 `--apply` 重新执行同一条命令完成写入。
   预期: 预览阶段只输出计划中的 `actions`/`changed_paths`/每个 payload 的 SHA-256，不写任何文件；apply 成功后创建/维护：`standards.json`（绑定 Profile、本地上下文与中央 revision pin）、缺失时创建的 `workspace.md` 中文骨架（含“项目概况”“项目索引”两节；随后按 Loader `references/workspace-init.md` 的“项目索引”说明，把工作区下的子仓库分组整理进去）、`AGENTS.md`/`CLAUDE.md` 中唯一且完整的 IDEV-STD managed block（受管块外的既有内容与 BOM/CRLF 原样保留）。之后用 `idevstd probe --workspace <workspace>` 确认 `BOUND`，再用 `idevstd load --workspace <workspace> --task explain --agent claude --consumer-mode --delivery semantic --thinking-mode rigorous` 复核 `FULL`/`REUSED` 与 payload hash（同步骤 6）。后续升级：直接改该工作区 `standards.json` 里的 pin 值并重新走一遍上述验证，或运行 `idevstd script release_flow adopt --version <new-version> --workspace <workspace> --apply`（同样需单独授权，见 `docs/runbook/release.md` 步骤 9）。
   停止条件: preview 与 apply 之间目标 release 发生变化、`--expected-revision` 缺失或不匹配、已有 manifest 与请求不一致、managed marker 缺失/重复、目标路径存在 symlink/reparse 等情况时返回稳定错误且 `actions=[]`，工作区文件字节不变；停止并按错误信息处理，不手工编辑 managed block 绕过校验。

9. 动作（可选，Docker 工作区）: 在容器内复用同一 `<releases-root>`：宿主设置 `IDEV_STD_RELEASES_ROOT`/`IDEV_WORKSPACE_ROOT` 两个变量，把整个 releases root 只读挂载到容器内固定路径 `/opt/idev-std-releases`，把 `idevstd` 二进制放在容器内 `/opt/idev-std-bootstrap/idevstd`；挂载片段参考 `plugins/inhere-dev-standards/templates/docker-compose.readonly.mount.yml`。若容器内某些动作（步骤 5 的 `publish --apply`、步骤 7 的 codex 刷新）需要在宿主执行，不在容器内尝试写只读挂载。
   预期: 容器内 `idevstd probe --workspace <容器内工作区路径>` 在只读挂载下正常返回 `BOUND`；任何需要写 releases root 的动作在容器内会遇到预期的 `RELEASE_HOST_EXECUTION_REQUIRED`，而不是静默失败或报其他错误码。
   停止条件: 容器内 releases root 挂载被意外改为可写，立即停止并修正挂载配置，不得带着可写挂载继续后续验证。

10. 动作: 重启当前已打开的 Claude Code、Codex 等 Agent 进程，以及任何已加载旧环境变量的 shell。
    预期: 新会话中 `idevstd` 命令直接命中新安装的二进制、新写入的 config 文件、新刷新的 Codex 缓存与 Loader shim；新会话的 `probe`/`load` 命中新绑定的 runtime pin。
    停止条件: 重启后新会话仍提示命令未找到，或 `probe`/`load` 未命中预期 pin，回到步骤 3（PATH）或步骤 4（config/环境变量）逐项核对，不在旧进程里尝试强行刷新缓存，也不新增额外 PATH 条目或环境变量绕过排查。

### 验证

以下五项全部满足才视为该机器/容器已完成 IDEV-STD onboarding；任一项未满足，回到对应步骤重新核对，不得视为已完成：

1. `idevstd version` 有输出且退出码 0。
2. `idevstd releases` 的单行 JSON 中 `releases` 列表包含目标 `<version>`，且 `workspace_pin` 与中央仓库（或目标业务工作区）`standards.json` 的 `standards_release` 一致。
3. `idevstd probe --workspace <central repo 或业务工作区>` 返回 `binding_status: BOUND`。
4. `idevstd load --workspace <workspace> --task explain --agent claude --consumer-mode --delivery semantic --thinking-mode rigorous` 返回 `status: FULL`（或 `REUSED`），且完整读取 `payload_path` 指向的文件后 `payload_sha256` 与 receipt 中的值一致。
5. `idevstd doctor --consumer --release <version> --standards-root <releases-root>/<version>/plugins/inhere-dev-standards --workspace <workspace>` 为 `PASS`。

### 回滚与恢复

- 删除二进制：Windows 删除 `D:\env\bin\idevstd.exe`；Linux/容器删除 `/d/env/linux-env/bin/idevstd`；PATH 本身无需改动（安装时复用已有 PATH 目录，未新增条目）。
- 删除全局配置文件：删除 `~/.config/idev-std/config.json`（Windows `%USERPROFILE%\.config\idev-std\config.json`）即可清除 `releases_root` 等设置，回到只依赖 `IDEV_STD_RELEASES_ROOT` 环境变量或 `--releases-root` 旗标的状态。
- 删除 runtime 目录：仅当该 `<releases-root>/<version>` 从未被任何工作区 adopt（即没有任何 `standards.json` 的 `standards_release` 指向它）时才可以删除；已被采用的 runtime 是 immutable 证据，不得删除，需要下线时按发布方自己的留存策略处理，不属于本 runbook 范围。
- Codex Plugin：需要撤销时执行官方命令 `codex plugin remove <plugin>@<marketplace>`，必要时再 `codex plugin marketplace remove <marketplace>`；不手工删除 cache 目录中的文件。
- 工作区绑定：preview 未加 `--apply` 不产生任何写入，无需回滚；已 `--apply` 写入的 `standards.json`/`workspace.md`/managed block 若需撤销，由该工作区自己按 Git 操作（如 `git checkout --`）处理，不属于本 runbook 范围。
- 回滚安全性说明：`idevstd` 二进制不持有状态，删除后原有的直接调用 Python 脚本方式（例如 `python3 <release>/plugins/inhere-dev-standards/skills/inhere-load-standards/scripts/standards.py ...`）仍然可用。以上删除/移除动作本身仍属于外部/生命周期动作，同样需要用户逐项单独授权，不因为是"回滚"就默认已获批准。

### 证据保留

- 每一步实测的命令行与输出，保存到执行所在工作区自己的 `tmp/idev-std/`（中央仓库自身执行时落在本仓库 `tmp/idev-std/`，业务工作区执行时落在该工作区自己的同名目录），不得写入系统临时目录、issue tracker 或 Plugin cache。
- `release_flow.py` 各阶段（步骤 5、7、8 后续 `adopt`）的结果 JSON 会自动写入 `tmp/idev-std/release/<version>/<stage>-<timestamp>.json`（失败时为 `<stage>-error-<timestamp>.json`），命令行输出本身会打印该文件的绝对路径（`evidence` 字段），无需另行整理。
- `IDEV_STD_TRACE=1` 可把最终 exec 的命令行写到 stderr，便于连同上面的输出一起归档；不落盘、不写入 issue tracker 或 Plugin cache。

### 排障与升级

| 错误码 | 触发条件 | 处理 |
|---|---|---|
| `IDEV_STD_RELEASES_ROOT_MISSING` | 未设置 `IDEV_STD_RELEASES_ROOT`，未传 `--releases-root`，也没有在配置文件中设置 `releases_root` | 设置 `IDEV_STD_RELEASES_ROOT` 环境变量指向正确的 `<releases-root>`，或显式传 `--releases-root`，或运行 `idevstd config set releases_root=<releases-root>` 写入配置文件（三者优先级见步骤 4） |
| `WORKSPACE_MANIFEST_NOT_FOUND` | 从 `--workspace`（或当前目录）向上找不到含合法 `standards_release` 的 `standards.json` | 确认命令的工作目录/`--workspace` 落在已绑定的工作区内；尚未绑定的工作区先完成步骤 8 的初始化 |
| `RELEASE_DIR_MISSING` | `<releases-root>/<pin>` 目录不存在 | 核对 `standards.json` 里的 `standards_release` 拼写；用 `idevstd releases` 核对该版本是否确已发布/复制到 `<releases-root>` 下（回到步骤 5） |
| `STANDARDS_RELEASE_REQUIRED` | consumer 路径的根被识别为 attached 的 source checkout（例如误把本源码仓库当作 runtime 消费），而非 clean、detached 的 runtime release | 改用 `<releases-root>/<version>/plugins/inhere-dev-standards` 这个 runtime release，不要直接对源码仓库执行 mutating 任务；确认已完成步骤 5 的 publish/获取 |
| `SESSION_FINGERPRINT_CHANGED` | 工作区 `standards.json` 记录的 pin（`standards_release`/`standards_revision`）与实际路由到的 runtime 内容不一致 | 用 `idevstd which --workspace <workspace>` 核对 `workspace_pin` 与实际 `release`/`release_dir`；确实要升级则走步骤 8 结尾的 `release_flow adopt`；若是 runtime 本身被意外替换，回到步骤 5、6 重新核实该 runtime 身份 |
| `RELEASE_HOST_EXECUTION_REQUIRED` | 在容器内执行需要写 releases root 的动作（步骤 5 的 `publish --apply`、步骤 7 的 `refresh-cache --apply`） | 预期停止点，不是失败；按错误 JSON 的 `details.host_command` 在 Windows 宿主执行（见步骤 5、7、9） |

出现上表任一错误码时，按「首个稳定错误即停」处理：不重试同一类命令，只执行表格给出的唯一恢复动作；仍无法解决时，升级给 IDEV-STD 仓库维护者，并附带 `idevstd which`/`idevstd locate` 的完整输出与相关证据文件路径（见「证据保留」）。安装（步骤 3）、发布（步骤 5）、刷新缓存（步骤 7）、工作区 `init --apply`（步骤 8）均为生命周期动作，按 CLAUDE.md 要求需要用户逐项明确授权，不得因为已完成排障就默认已获授权继续执行下一个未获批准的 `--apply`。
