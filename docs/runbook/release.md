<!-- template_id: runbook; template_version: 1.0.0 -->
# IDEV-STD 发版脚本 release_flow Runbook

## 目的、范围与所有权

- 所有者: IDEV-STD 中央仓库维护者（脚本见 [`plugins/inhere-dev-standards/scripts/release_flow.py`](../../plugins/inhere-dev-standards/scripts/release_flow.py)）
- 状态: Draft 0.3
- 最后验证: 2026-12-22
- 范围: 用 `release_flow.py`（通过 `idevstd script release_flow` 或直接 `python3` 调用）走完 [`AGENTS.md`](../../AGENTS.md)「Release 与运行时更新流程」的精简流水线——`status → prepare → tag → [推送触发 GitHub Release] → 构建/获取内嵌二进制 → 覆盖 idevstd → idevstd update`——给出每个子命令的命令行、预期输出、停止条件、`RELEASE_*` 错误码排障、回滚与证据位置。本文档只描述脚本如何驱动 `release_flow` 三阶段与后续交付；流水线顺序与阻断/回滚正文规则仍以 [`AGENTS.md`](../../AGENTS.md) 对应章节为唯一真源，本文档不复制、不改写其正文。
- 非目标: 不覆盖 `release_flow.py` 自身的实现细节或单元测试（见脚本模块 docstring 与 [`test_release_flow.py`](../../plugins/inhere-dev-standards/scripts/tests/test_release_flow.py)）；不覆盖 `idevstd` 二进制安装或 PATH 接入（见 [`docs/runbook/install.md`](install.md)）；不覆盖 Plugin/marketplace 的手工安装或重装（该动作按 [`AGENTS.md`](../../AGENTS.md) 需单独授权，只能使用官方 Codex/plugin-creator 流程）。本文档的编写与阅读**不授权**执行其中任何步骤，也不替代 [`AGENTS.md`](../../AGENTS.md)「Release 一次性授权」要求的用户授权。

## 前置条件与授权 Gate

1. 已完成实现、测试、validator 与 release commit，且 `git status --short` 只剩允许的无关 dirty work（脚本默认只容忍 `.beads/interactions.jsonl` 与 `.gofer/tracker/.local/` 下的文件，可用 `--ignore-dirty` 追加，但不得用它掩盖属于本次发版范围的改动）。
2. 维护者私有词表 `IDEV_STD_PRIVATE_TERMS` 指向仓库外的词表文件；`prepare` 与 `tag` 都会扫描仓库内容、路径、提交信息，未提供即停止（`RELEASE_PRIVATE_TERMS_MISSING`），有命中即停止（`RELEASE_PRIVATE_TERMS_FOUND`）。
3. **入口说明（中央仓库发版的正常路径）**：`idevstd script <name>` 转交的是当前 `~/.idevstd/runtime/` 自带的那份脚本，不是本仓库开发 checkout 中正在改动的版本。中央仓库给自己发下一个版本（`<new-version>`）时，`release_flow.py` 恰恰就是**这次要发布**的改动之一，当前 runtime 里自然没有新改的脚本。因此**中央仓库维护者给本仓库自己发版时，正常路径就是在开发 checkout 内直接跑 `python3 plugins/inhere-dev-standards/scripts/release_flow.py ...`**；`idevstd script release_flow ...` 可用于只消费已发布 runtime 的其他场景（本仓库在下下一次发版时也可用）。本 runbook 之后的每个步骤都同时给出两种形式。
4. 需要在宿主执行的后续动作（覆盖 PATH 里的 `idevstd.exe`、运行 `idevstd update`、`idevstd skills sync` 写入 `$HOME` 各 Agent 目录）需要一条能把命令送到宿主执行的通道（宿主终端，或你使用的远程执行工具）。
5. 授权 Gate（对齐 [`AGENTS.md`](../../AGENTS.md)「Release 一次性授权」）：只读动作（`status`、各子命令 dry-run、`doctor`、validator、测试）不需要授权。用户点名版本号给出一次明确授权后，该授权覆盖该版本的 `prepare --apply --commit` 与 `tag --apply`。**推送 commit 与 tag 到远端（触发 GitHub Release）仍是独立的外部动作 Gate，需要用户另行明确授权**。把新二进制复制进 PATH 覆盖已有 `idevstd`、在本机执行 `idevstd update`（写入 `~/.idevstd/runtime/`、`packs/` 与各 Agent `skills/` 目录）属于安装动作，不在版本号一次性授权内，需单独点名授权。授权只对该版本和当前会话有效。计划批准或历史批准不构成授权。任一阶段返回 `RELEASE_*`、identity/hash 不一致或需要偏离本 runbook（含回滚）时，立即停止并重新取得授权。`--force`、移动或重写 tag、手工编辑 Plugin cache 或 `config.toml` 始终禁止。

## 安全与 secret 处理

- 脚本从不 `--force`、从不重算 hash、从不移动或覆盖已存在 tag（`RELEASE_TAG_EXISTS` 即拒绝）；任何一层 identity 不一致（source/tag、版本面）立即返回对应 `RELEASE_*` 错误码并停止，不自动修复。
- 每次运行的完整命令、stdout/stderr 与结果 JSON 会写入本工作区自己的 `tmp/idev-std/release/<version>/`（见「证据保留」），不得改写为写入系统临时目录、issue tracker 或 Plugin cache。
- 脚本与本文档都不持有、不读取任何 secret；`standards.json`、`marketplace.json`、tag message 等不包含 token、签名 URL 或个人数据。本文档中的版本号均为占位符 `<version>`/`<new-version>`，不嵌入某一次具体发版的真实版本号。
- `prepare --commit` 会创建本地 `release: prepare plugin <new-version>` commit，提交前脚本核对“只有目标文件是 dirty”。操作者仍应在 `--commit` 前核对 `git status --short`。
- 内嵌二进制构建是本地动作，产物落在 `tmp/idev-std/dist/`（带 `--archive`/`-Archive` 时归档与 `checksums.txt` 落在 `tmp/idev-std/release/`）；推送 tag 发布 GitHub Release、把二进制安装到 PATH 与运行 `idevstd update` 属于外部/安装动作，均需单独授权。

## 操作步骤

以下步骤按一次完整发版的实际执行顺序排列（`status`/`prepare`/`tag` 对应 [`AGENTS.md`](../../AGENTS.md) 的 source identity 阶段；推送 tag 触发 GitHub Actions 发布阶段；构建/获取、覆盖二进制与 `idevstd update` 对应本机交付阶段）。每一步先给 `idevstd script release_flow` 形式，再给开发 checkout 的 `python3` 回退形式。所有命令未加 `--apply` 前均为只读 dry-run。

1. 动作: 发版前确认当前状态（中央仓库给自己发版时，正常入口是开发 checkout 内的 `python3` 回退形式）。
   ```
   idevstd script release_flow status --version <new-version> --workspace <repo>
   # 回退（本仓库自我发版的正常入口）：
   python3 plugins/inhere-dev-standards/scripts/release_flow.py status --version <new-version> --workspace <repo>
   ```
   预期: 摘要列出 `source`、`tag` 两层各自 `MATCH`/`MISMATCH`；发布新版本前 `tag` 应为 `MISMATCH`（尚未存在），`source` 若已完成实现与版本面应为 `MATCH`（不干净则 `MISMATCH`）。`--json` 输出完整结构：
   ```json
   {"layers": {"source": {"status": "MATCH", "head": "<commit>", "dirty": [], "versions": {}},
     "tag": {"status": "MISMATCH", "name": "v<new-version>", "commit": ""}}, "overall": "MISMATCH"}
   ```
   停止条件: 任一层报 `MISMATCH` 且不是本次要推进的那一层（例如 `source` 已经 `MISMATCH` 说明实现、版本面或工作树还没就绪），停止并先解决该层，不带着已知 `MISMATCH` 进入下一步。

2. 动作: `prepare` dry-run，核对将要改动的版本面。
   ```
   idevstd script release_flow prepare --version <new-version> [--standards-version <new-standards-version>]
   # 回退：
   python3 plugins/inhere-dev-standards/scripts/release_flow.py prepare --version <new-version> [--standards-version <new-standards-version>]
   ```
   预期: `status: DRY_RUN`，摘要给出 `surfaces: N in M files; mapping={...}`；不写任何文件——运行后 `git status --short` 与运行前逐字节一致。`--standards-version` 只在**规则正文（`Standards version`）本次确有语义变化**时才传；纯 Plugin/工具改动、不涉及规则正文时不要传它，否则会把无变化的 standards 版本面一起改掉。
   停止条件: dry-run 报错（例如 `RELEASE_VERSION_SURFACE_MISMATCH`：目标版本与当前一致，或某个 registry locator 在文件里匹配不到）时先修 registry/文件，不得跳过直接 `--apply`。

3. 动作（在一次性授权范围内）: `prepare --apply --commit`，真正改写版本面并提交。
   ```
   idevstd script release_flow prepare --version <new-version> [--standards-version <new-standards-version>] --apply --commit
   # 回退：
   python3 plugins/inhere-dev-standards/scripts/release_flow.py prepare --version <new-version> [--standards-version <new-standards-version>] --apply --commit
   ```
   预期: `status: APPLIED`；脚本按 registry 改写每个 surface 的值与 locator/scanner 正则，随后自动跑 `validate_project.py` 与聚焦 pytest（`tests/test_schema_contracts.py`，除非传 `--no-focused-tests`），全部通过后才用 `git commit -m "release: prepare plugin <new-version>"` 创建 commit（摘要给出 commit 短 hash）。`--commit` 时先提交再严格校验，失败会留下 commit 供 corrective commit，不 reset。
   停止条件: `validate_project.py` 未 `PASS`（返回 `RELEASE_VALIDATOR_FAILED`）或聚焦测试失败时，脚本**不回滚**已写的文件（未 `--commit` 时留在原地供排查；已 `--commit` 时留下 commit 供 corrective commit），此时先按报错里的 `findings`/`tail` 修复，修好后重新从步骤 2 的 dry-run 开始，不直接重跑 `--apply`。

4. 动作: `tag` dry-run，核对 HEAD 与版本面一致后再打 tag。
   ```
   idevstd script release_flow tag --version <new-version>
   # 回退：
   python3 plugins/inhere-dev-standards/scripts/release_flow.py tag --version <new-version>
   ```
   预期: `status: DRY_RUN`，摘要给出 `head=<短 hash> tag=v<new-version> message="Release v<new-version>"`；前置条件是树 clean、HEAD 携带的 Plugin 版本恰好等于 `<new-version>`（即步骤 3 已提交）、`validate_project.py` PASS、私有词扫描通过、且该 tag 尚不存在。若在完成步骤 3 之前直接跑 `tag`，会立即收到 `RELEASE_VERSION_SURFACE_MISMATCH`（"HEAD carries plugin X, not Y; run prepare first"）并停止，退出码 3——这是设计要求的“先 prepare 再 tag”门禁，不是异常。
   停止条件: 报 `RELEASE_TREE_DIRTY`（树不干净）、`RELEASE_VERSION_SURFACE_MISMATCH`（HEAD 版本不对，需先完成 `prepare`）、`RELEASE_VALIDATOR_FAILED`、`RELEASE_PRIVATE_TERMS_*` 或 `RELEASE_TAG_EXISTS`（该 tag 已存在）中任一，停止并按表格处理，不改用 `git tag` 手工打 tag 绕过。

5. 动作（在一次性授权范围内）: `tag --apply`，创建 annotated tag。
   ```
   idevstd script release_flow tag --version <new-version> --apply
   # 回退：
   python3 plugins/inhere-dev-standards/scripts/release_flow.py tag --version <new-version> --apply
   ```
   预期: `status: APPLIED`，在当前 HEAD 上创建 `git tag -a v<new-version> -m "Release v<new-version>"`（tag 统一为 `v<SemVer>`，与 `validate_project.py` 的 tag/manifest 校验一致）；摘要与结果 JSON 的 `tag_commit` 等于 HEAD。tag 创建后不得移动或强制覆盖。
   停止条件: 命令非 0 退出，停止，不用 `git tag -f` 强改。

6. 动作（**独立外部动作 Gate，需用户单独授权**）: 推送 commit 与 `v<new-version>` tag，触发 `.github/workflows/release.yml` 自动发布 GitHub Release（确保 [`CHANGELOG.md`](../../CHANGELOG.md) 已包含对应 `## [<new-version>]` 章节，且 `cmd/idevstd/VERSION` 等于 `<new-version>`）。
   ```
   git push origin main && git push origin v<new-version>
   ```
   预期: GitHub Actions `Release` workflow（也可通过 `workflow_dispatch` 指定 `tag` 触发）自动依次完成：
   1. 校验 tag 符合 `vMAJOR.MINOR.PATCH` 且 `cmd/idevstd/VERSION` 等于 `<new-version>`；
   2. 运行 `python plugins/inhere-dev-standards/scripts/validate_project.py --format json`；
   3. 运行 `bash scripts/build-idevstd.sh --bundle-tag v<new-version> --archive`，构建 5 平台内嵌归档（`linux/amd64`、`linux/arm64`、`darwin/amd64`、`darwin/arm64`、`windows/amd64`）与 `checksums.txt`；
   4. 执行 `linux-amd64` 产物 `version` 冒烟校验（确认包含 `embedded=<new-version>@`）与 `sha256sum -c checksums.txt`；
   5. 从 [`CHANGELOG.md`](../../CHANGELOG.md) 截取 `## [<new-version>]` 章节作为 Release Notes（未找到时回退为 GitHub 自动生成）；
   6. 发布 `tmp/idev-std/release/*` 到对应 tag 的 GitHub Release。
   停止条件: Workflow 任一步失败即停止排查，不得移动或强制覆盖已推送的 tag；需要修正时按新版本处理。

7. 动作（本地动作，可重复构建）: 如需在本地构建或离线打包内嵌该 release runtime 的 5 平台 `idevstd`：
   ```
   # Windows 宿主：
   scripts\build-idevstd.ps1 -BundleTag v<new-version> -Archive
   # Linux/macOS 宿主：
   bash scripts/build-idevstd.sh --bundle-tag v<new-version> --archive
   # 只构建宿主平台可加 -HostOnly / --host-only；不打包归档可省略 -Archive / --archive
   ```
   预期: 脚本先按 SR1210 固定仓内 Go 缓存，执行 `go vet`/`go test`（含 `-tags idevstd_embedded`），生成 `runtime.bundle` 与 `bundle.json`（release、`<tag>^{commit}` revision、sha256），交叉构建 5 个平台产物至 `tmp/idev-std/dist/<os>-<arch>/`，并在 `tmp/idev-std/release/` 输出 `.tar.gz`/`.zip` 归档与 `checksums.txt`；运行对应平台产物的 `version` 显示 `idevstd <二进制版本> (<commit>) embedded=<new-version>@<revision 前 8 位>`。
   停止条件: `go vet`、`go test`、`git bundle create/verify` 或交叉编译任一步失败立即停止，不得用 `-SkipTests`/`--skip-tests` 掩盖失败；tag 不存在时脚本报 `tag not found`，回到步骤 5 先打 tag，不在构建脚本里补打。

8. 动作（需单独授权）: 把新构建或从 GitHub Release 下载校验后的宿主平台二进制复制到 PATH 目录覆盖已有 `idevstd`（备份旧二进制为 `<bin-dir>/idevstd-<旧版本>.exe.bak` 或等效位置），重启终端或 Agent 进程。
   ```
   tmp\idev-std\dist\host\idevstd.exe version
   Copy-Item tmp\idev-std\dist\host\idevstd.exe <bin-dir>\idevstd.exe
   ```
   预期: 新终端 `idevstd version` 显示 `embedded=<new-version>@<revision 前 8 位>`；`which idevstd`（Windows 为 `where idevstd`）仍指向 `<bin-dir>`。
   停止条件: `<bin-dir>` 不在 PATH 中或不可写时停止，不改用其他目录、不新增 PATH 条目。

9. 动作（需单独授权）: 本机更新 runtime、已登记规则包与全部 Agent Skills。
   ```
   idevstd update
   idevstd check
   idevstd skills verify
   ```
   预期: `update` 输出单行 JSON 摘要，`status` 为 `UPDATED`（或 `UP_TO_DATE`），`core` 状态为 `INSTALLED`/`UPDATED`（revision 等于 `v<new-version>^{commit}`），`packs`、`skills` 各自 `UPDATED`/`UNCHANGED`；`check` 全部 OK；`skills verify` 返回 `OK`。随后在中央仓库与各业务工作区分别实测 `idevstd load --delivery semantic ...`、`idevstd lint --all`。
   停止条件: `INSTALL_BUNDLE_UNAVAILABLE`/`INSTALL_BUNDLE_CORRUPT`/`INSTALL_STAGING_FAILED`/`IDEV_STD_SKILL_INSTALL_CONFLICT`/`IDEV_STD_SKILL_VERIFY_FAILED` 或 `check` FAIL 时任一项出现即停止，按其 `next`/`fix` 处理，不手工复制 runtime、Skill 或 `.idevstd-skills.json` 绕过校验。

10. 动作: 重启所有已打开的 Agent 进程（Claude Code、Codex 会话等）。
    预期: 新会话直接读取目标 Agent skills 目录中的最新 Skill，`idevstd load` 走新 `runtime/`；已打开的旧会话内存中的 resident identity 仍是旧版本，不会自动感知新规范。
    停止条件: 无——这是收尾动作；若重启后新会话 `probe` 仍不是 `BOUND` 或 `load` 未落在新 runtime，回到 `idevstd which` / `idevstd check` 排查。

11. 动作（发布规则包；点名包名与版本的单独授权，含包仓库打 tag；核心版本的一次性授权不覆盖它）: 在规则包仓库打 `v<version>` tag 并推送（push 另行授权）；使用者机器上运行 `idevstd pack update <name>`（或 `idevstd update`）即可拉到 `~/.idevstd/packs/<name>/`。
    预期: `idevstd pack list` 显示新版本与 revision；`idevstd check` 中该 pack 为 OK。
    停止条件: `IDEV_STD_PACK_TAG_MISSING`（包仓库没有 SemVer tag 或 `rule-pack.json`）时先修包仓库；`RULE_PACK_CORE_TOO_OLD` 时先升级核心 runtime。不手工替换 `~/.idevstd/packs/<name>/`。

## 验证

- 每个 `--apply` 步骤成功后，其自身输出已经是该步骤的验证（`prepare` 靠 `validate_project.py` + 聚焦测试，`tag` 靠 `tag_commit`，GitHub Release 靠 workflow 冒烟校验与 `sha256sum -c checksums.txt`，本地构建靠 `idevstd version` 的 `embedded=` 字段，`idevstd update` 靠 JSON 摘要 + `idevstd check` + `idevstd skills verify`）；这些都证明“结果确实生效”而不只是“命令被接受”。
- 全部阶段完成后，再跑一次步骤 1 的 `status --version <new-version> --workspace <repo>`，确认 `source`/`tag` 两层均为 `MATCH`；在宿主上跑 `idevstd which` 确认 `runtime_root` 与 `plugin_root` 指向新 runtime，`idevstd skills verify` 返回 `OK`。
- `python3 plugins/inhere-dev-standards/scripts/validate_project.py`（从仓库根运行）必须 PASS。

## 回滚与恢复

- `status` 无副作用，无需回滚。
- `prepare` 未 `--apply`：无副作用，无需回滚。
- `prepare --apply` 但未 `--commit`：`git checkout -- <registry 列出的被改文件与 registry 本身>` 由人工执行恢复到改动前；脚本不自动回滚。
- `tag`：只有确认这是错误 tag 后才由人工 `git tag -d v<new-version>`；已发布/已推送的 tag 不在本 runbook 的自动回滚范围内，按 [`AGENTS.md`](../../AGENTS.md)「不得移动或强制覆盖」处理。
- 构建：`tmp/idev-std/dist/`、`tmp/idev-std/release/` 与 `internal/embedded/{runtime.bundle,bundle.json}` 是本地构建产物（gitignored），可直接重跑构建覆盖，无需回滚仓库文件。
- 覆盖二进制与 `idevstd update`：恢复备份的旧 `idevstd` 二进制后运行旧版 `idevstd setup` 即可退回上一版本；旧 `~/.idevstd/runtime/` 在替换成功后被删除，必要时用旧版二进制或 `idevstd install --from <旧 checkout>` 重新安装。Agent Skills 用 `idevstd skills uninstall` 清理。任何回滚需重新取得授权。
- 恢复点：`prepare --commit` 与 `tag --apply` 各自是一个可回退的 commit/tag 边界；发版中断时优先回到上一个已成功且已留证据的阶段，而不是跨阶段回滚。

## 证据保留

- 每次运行（无论成功还是报错）都会在**执行所在工作区**自己的 `tmp/idev-std/release/<version>/<stage>-<timestamp>.json` 或 `<stage>-error-<timestamp>.json` 留一份完整结果 JSON；命令行结果本身也会打印该文件的绝对路径（`evidence` 字段）。
- 中央仓库发版时，上述证据落在本仓库 `tmp/idev-std/release/<new-version>/`（该目录不提交仓库，属于运行产物）；宿主执行的步骤（构建、覆盖二进制、`idevstd update`）证据落在**执行命令的那台机器**对应工作区的 `tmp/idev-std/`，不额外拷贝到容器。
- `status` 命令本身不改变任何状态，可随时重复运行留痕，不需要额外清理。

## 排障与升级

| 错误码 | 触发阶段 | 典型原因 | 处理 |
|---|---|---|---|
| `RELEASE_TREE_DIRTY` | prepare、tag | 仓库树不干净（超出 `.beads/interactions.jsonl` 与 `.gofer/tracker/.local/` 默认容忍） | 先分类归属 dirty 文件；不属于本次发版的改动先归位或用 `--ignore-dirty` 明确列出，不得默认忽略 |
| `RELEASE_VERSION_SURFACE_MISMATCH` | prepare、tag | 目标版本已是当前版本；registry locator 在文件中匹配 0 次或改写后不再匹配；HEAD 版本面与 `--version` 不一致（未先 `prepare`）；Plugin manifest 与 catalog 互相矛盾 | 核对 `--version` 取值；核对 [`version-surfaces-v2.json`](../../plugins/inhere-dev-standards/skills/inhere-doc-workflow/references/version-surfaces-v2.json) 中对应 locator/scanner 是否与文件实际内容匹配；先完成 `prepare --apply --commit` 再 `tag` |
| `RELEASE_VALIDATOR_FAILED` | prepare --apply、tag | `validate_project.py` 未 PASS，或 prepare 后的聚焦 pytest 失败 | 读取错误 JSON 的 `findings`/`tail` 字段定位具体问题并修复；修好后从 dry-run 重新开始，不直接重跑 `--apply` |
| `RELEASE_TAG_EXISTS` | tag | 该版本 tag 已存在 | 确认是否发错版本号；如需要重新发布，换一个新版本号，不得覆盖已存在 tag |
| `RELEASE_PRIVATE_TERMS_MISSING` | prepare、tag | 未设置 `IDEV_STD_PRIVATE_TERMS`，或扫描脚本无法运行 | 按维护者本地约定设置私有词表路径后重跑同一命令；不要把词表写进本仓库 |
| `RELEASE_PRIVATE_TERMS_FOUND` | prepare、tag | 仓库内容、路径、提交或 tag 信息命中私有词 | 按 `details.hits` 定位并脱敏（或改用占位符/外部引用），修复后从 dry-run 重新开始 |
| `RELEASE_INPUT_INVALID` | 任意阶段 | `--version` 不是严格 SemVer；git 子命令失败 | 按错误信息修正命令行参数，不重试同一条错误命令 |

出现上表任一错误码时，按「首个稳定错误即停」处理：不重试同一类命令，只执行表格给出的唯一恢复动作；仍无法解决时，升级给 IDEV-STD 仓库维护者，并附带对应 `evidence` JSON 路径（见「证据保留」）与 `status --json` 的完整输出。
