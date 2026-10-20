<!-- template_id: runbook; template_version: 1.0.0 -->
# IDEV-STD 发版脚本 release_flow Runbook

## 目的、范围与所有权

- 所有者: IDEV-STD 中央仓库维护者（脚本见 `plugins/inhere-dev-standards/scripts/release_flow.py`）
- 状态: Draft 0.1
- 最后验证: 2026-09-15
- 范围: 用 `release_flow.py`（通过 `idevstd script release_flow` 或直接 `python3` 调用）完整走一遍 AGENTS.md「Release 与 Agent Plugin 采用流程」四阶段——tag → publish runtime → update Codex/Claude cache → user project upgrade——给出每个子命令的命令行、预期输出、停止条件、`RELEASE_*` 错误码排障、回滚与证据位置。本文档只描述脚本如何驱动既有四阶段流程；四阶段的顺序与阻断/回滚正文规则仍以 `AGENTS.md`「Release 与 Agent Plugin 采用流程」一节为唯一真源，本文档不复制、不改写其正文。
- 非目标: 不覆盖 `release_flow.py` 自身的实现细节或单元测试（见脚本模块 docstring 与 `plugins/inhere-dev-standards/scripts/tests/test_release_flow.py`）；不覆盖 `idevstd` 二进制安装或 PATH 接入（见 `docs/runbook/install.md`）；不覆盖 Plugin/marketplace 的手工安装或重装（该动作按仓库 CLAUDE.md 需单独授权，脚本内部通过官方 `codex plugin` 子命令完成，不手工编辑 `config.toml` 或 cache）。本文档的编写与阅读**不授权**执行其中任何步骤，也不替代 AGENTS.md「Release 一次性授权」要求的用户授权。

## 前置条件与授权 Gate

1. 已完成实现、测试、validator 与 release commit，且 `git status --short` 只剩允许的无关 dirty work（脚本默认只容忍 `.beads/interactions.jsonl`，可用 `--ignore-dirty` 追加，但不得用它掩盖属于本次发版范围的改动）。
2. `IDEV_STD_RELEASES_ROOT` 已设置并指向可写的 releases root（容器内该目录通常是只读或 9p 挂载，见步骤「publish」的宿主执行说明）；诊断用途也可用 `--releases-root` 显式覆盖。
3. **入口说明（中央仓库发版的正常路径）**：`idevstd script <name>` 转交的是*当前工作区 pin 指向的那个 runtime release* 自带的脚本（`route.PluginScriptPath`），不是本仓库开发 checkout 里正在改动的版本。中央仓库给自己发下一个版本（`<new-version>`）时，`release_flow.py` 恰恰就是**这次要发布**的改动之一，此刻工作区仍然 pin 在上一个已发布版本，那个 runtime 里自然没有这次新加/新改的 `release_flow.py`——已实测复现：`idevstd script release_flow ...` 会报 `python3: can't open file '.../<当前 pin 版本>/plugins/inhere-dev-standards/scripts/release_flow.py'`；改用 `--standards-root <本仓库开发 checkout>` 试图指向源码也不可行，Locator 会以 `SESSION_FINGERPRINT_CHANGED` 拒绝（pin 记录的是已发布 release 的 commit，源码 checkout 的 fingerprint 与之不符）。因此**中央仓库维护者给本仓库自己发版时，正常路径就是在开发 checkout 内直接跑 `python3 plugins/inhere-dev-standards/scripts/release_flow.py ...`**，而不是把它当成一次性的引导例外。`idevstd script release_flow ...` 形式要等到"某个已发布 runtime release 自带这份脚本、且当前工作区已经 pin 到该 release"时才可用（最早即本计划产出的这一个版本发布并被采用之后）——例如非本仓库、只消费已发布 runtime 的其他中央维护路径，或本仓库在下下一次发版时。本 runbook 之后的每个步骤都同时给出两种形式：`idevstd script release_flow` 供已 pin 到含脚本 release 的场景使用，`python3 plugins/inhere-dev-standards/scripts/release_flow.py`（回退）是本仓库自我发版时的正常入口。
4. 需要在 Windows 宿主执行的动作（`publish` 的 promotion apply、`refresh-cache` 的 codex/shim 刷新）需要一条能把命令送到宿主执行的通道（宿主终端，或你使用的远程执行工具）。
5. 授权 Gate（对齐仓库 AGENTS.md「Release 一次性授权」）：只读动作（`status`、各子命令 dry-run、doctor、validator、测试）不需要授权。用户点名版本号给出一次明确授权后，该授权覆盖该版本的 `prepare --apply --commit`、`tag --apply`、`publish --apply`、中央仓库 `adopt --apply` 和 `refresh-cache --apply`。授权同时点名业务工作区清单时，也覆盖这些工作区的 `adopt --apply`。授权只对该版本和当前会话有效。计划批准或历史批准不构成授权。任一阶段返回 `RELEASE_*`、identity/hash/pin 不一致或需要偏离本 runbook（含回滚）时，立即停止并重新取得授权。`--force`、移动或重写 tag、覆盖已有 runtime、手工编辑 Plugin cache 或 `config.toml` 始终禁止。push 仍需用户另行明确要求。

## 安全与 secret 处理

- 脚本从不 `--force`、从不重算 hash、从不覆盖已存在的 runtime（`RELEASE_RUNTIME_EXISTS` 即拒绝）；任何一层 identity 不一致（source/tag/revision、promotion doctor、target identity、cache source、pin）立即返回对应 `RELEASE_*` 错误码并停止，不自动修复。
- 容器内的 releases root 必须保持只读/9p 挂载；`publish`、`refresh-cache` 中需要写 releases root 或安装 codex plugin 的动作，脚本会在容器内探测失败后打印精确的宿主命令，不会尝试绕过挂载写入。
- 每次运行的完整命令、stdout/stderr 与结果 JSON 会写入本工作区自己的 `tmp/idev-std/release/<version>/`（见「证据保留」），不得改写为写入系统临时目录、issue tracker 或 Plugin cache。
- 脚本与本文档都不持有、不读取任何 secret；`standards.json`、`marketplace.json`、tag message 等不包含 token、签名 URL 或个人数据。本文档中的版本号均为占位符 `<version>`/`<new-version>`，不嵌入某一次具体发版的真实版本号。
- `prepare --commit` 会创建本地 `release: ...` commit，提交前脚本核对"只有目标文件是 dirty"。`adopt --commit` 只提交 adopt 自己写入的文件（`git commit --only`），工作区其他 dirty 或他人已暂存的内容不会进入 commit，也不阻断；操作者仍应在 `--commit` 前核对 `git status --short`。

## 操作步骤

以下步骤按一次完整发版的实际执行顺序排列（`prepare`/`tag` 对应 AGENTS.md 阶段 1，`publish` 对应阶段 2，`refresh-cache` 对应阶段 3，`adopt` 对应阶段 4；由于 `refresh-cache` 的 shim 校验要求 `--bound-workspace` 已经 pin 到新版本，中央仓库自身的 `adopt` 必须先于 `refresh-cache` 执行——这是脚本自身的 `RELEASE_PIN_MISMATCH` 门禁决定的执行顺序，不改变 AGENTS.md 四阶段的正文定义）。每一步先给 `idevstd script release_flow` 形式，再给开发 checkout 的 `python3` 回退形式（见前置条件 3 的自举限制）。所有命令未加 `--apply` 前均为只读 dry-run。

1. 动作: 发版前确认当前状态（中央仓库给自己发版时，按前置条件 3，`idevstd script release_flow` 形式此刻还不可用——工作区仍 pin 在上一个已发布版本，这次要发布的 `release_flow.py` 改动还不在那个 runtime 里；正常入口是开发 checkout 内的 `python3` 回退形式）。
   ```
   idevstd script release_flow status --version <new-version> --workspace <repo>
   # 回退（本仓库自我发版的正常入口）：
   python3 plugins/inhere-dev-standards/scripts/release_flow.py status --version <new-version> --workspace <repo>
   ```
   预期: 6 行摘要，`source`/`tag`/`runtime`/`pin` 等每层给出 `MATCH`/`MISMATCH`/`UNVERIFIED`；发布新版本前，`tag`、`runtime`、`pin` 应为 `MISMATCH`（尚未存在），`source` 若已完成实现应为 `MATCH`。容器内没有 `codex` 时 `codex_cache`/`shims` 恒为 `UNVERIFIED`，这是预期行为，不是失败。已用当前工作区实测过对已发布版本跑 `status`，四层（source/tag/runtime/pin）均报 `MATCH`，容器内 `codex_cache`/`shims` 报 `UNVERIFIED`，结构如下（版本号与 commit 已替换为占位符）：
   ```json
   {"layers": {"source": {"status": "MATCH"}, "tag": {"status": "MATCH"},
     "runtime": {"status": "MATCH"}, "codex_cache": {"status": "UNVERIFIED", "reason": "codex not on PATH"},
     "shims": {"status": "UNVERIFIED"}, "pin": {"status": "MATCH"}}, "overall": "UNVERIFIED"}
   ```
   停止条件: 任一层报 `MISMATCH` 且不是本次要推进的那一层（例如 `source` 已经 `MISMATCH` 说明实现或 validator 还没就绪），停止并先解决该层，不带着已知 `MISMATCH` 进入下一步。

2. 动作: `prepare` dry-run，核对将要改动的版本面。
   ```
   idevstd script release_flow prepare --version <new-version> [--standards-version <new-standards-version>]
   # 回退：
   python3 plugins/inhere-dev-standards/scripts/release_flow.py prepare --version <new-version> [--standards-version <new-standards-version>]
   ```
   预期: `status: DRY_RUN`，摘要给出 `surfaces: N in M files; mapping={...}`；已实测对当前仓库跑过一次真实 dry-run，改动面覆盖 registry 中登记的全部 Plugin 版本面（约 20 余处，分布在 15 个文件），不写任何文件——运行后 `git status --short` 与运行前逐字节一致。`--standards-version` 只在**规则正文（`Standards version`）本次确有语义变化**时才传；纯 Plugin/工具改动、不涉及规则正文时不要传它，否则会把无变化的 standards 版本面一起改掉。
   停止条件: dry-run 报错（例如 `RELEASE_VERSION_SURFACE_MISMATCH`：目标版本与当前一致，或某个 registry locator 在文件里匹配不到）时先修 registry/文件，不得跳过直接 `--apply`。

3. 动作（在一次性授权范围内）: `prepare --apply --commit`，真正改写版本面并提交。
   ```
   idevstd script release_flow prepare --version <new-version> [--standards-version <new-standards-version>] --apply --commit
   # 回退：
   python3 plugins/inhere-dev-standards/scripts/release_flow.py prepare --version <new-version> [--standards-version <new-standards-version>] --apply --commit
   ```
   预期: `status: APPLIED`；脚本按 registry 改写每个 surface 的值与 locator/scanner 正则，随后自动跑 `validate_project.py` 与一组版本敏感的聚焦 pytest（除非传 `--no-focused-tests`），全部通过后才用 `git commit -m "release: prepare plugin <new-version>"` 创建 commit（摘要给出 commit 短 hash）。
   停止条件: `validate_project.py` 未 `PASS`（返回 `RELEASE_VALIDATOR_FAILED`）或聚焦测试失败时，脚本**不回滚**已写的文件（留在原地供排查），也不创建 commit；此时先按报错里的 `findings`/`tail` 修复，修好后重新从步骤 2 的 dry-run 开始，不直接重跑 `--apply`。

4. 动作: `tag` dry-run，核对 HEAD 与版本面一致后再打 tag。
   ```
   idevstd script release_flow tag --version <new-version>
   # 回退：
   python3 plugins/inhere-dev-standards/scripts/release_flow.py tag --version <new-version>
   ```
   预期: `status: DRY_RUN`，摘要给出 `head=<短 hash> tag=v<new-version> message="Release v<new-version>"`；前置条件是树 clean、HEAD 携带的 Plugin 版本恰好等于 `<new-version>`（即步骤 3 已提交）、`validate_project.py` PASS、且该 tag 尚不存在。已实测：若在完成步骤 3 之前直接跑 `tag`，会立即收到 `RELEASE_VERSION_SURFACE_MISMATCH`（"HEAD carries plugin X, not Y; run prepare first"）并停止，退出码 3——这正是设计要求的"先 prepare 再 tag"门禁，不是异常。
   停止条件: 报 `RELEASE_TREE_DIRTY`（树不干净）、`RELEASE_VERSION_SURFACE_MISMATCH`（HEAD 版本不对，需先完成 `prepare`）、`RELEASE_VALIDATOR_FAILED` 或 `RELEASE_TAG_EXISTS`（该 tag 已存在）中任一，停止并按表格处理，不改用 `git tag` 手工打 tag 绕过。

5. 动作（在一次性授权范围内）: `tag --apply`，创建 annotated tag。
   ```
   idevstd script release_flow tag --version <new-version> --apply
   # 回退：
   python3 plugins/inhere-dev-standards/scripts/release_flow.py tag --version <new-version> --apply
   ```
   预期: `status: APPLIED`，在当前 HEAD 上创建 `git tag -a v<new-version> -m "Release v<new-version>"`（tag 统一为 `v<SemVer>`，与 `validate_project.py` 的 tag/manifest 校验一致）；摘要与结果 JSON 的 `tag_commit` 等于 HEAD。tag 创建后不得移动或强制覆盖（AGENTS.md 阶段 1 正文）。
   停止条件: 命令非 0 退出，停止，不用 `git tag -f` 强改。

6. 动作（在一次性授权范围内，容器内预期在此停止并转宿主执行）: `publish`，从 tag 创建 immutable runtime。
   ```
   idevstd script release_flow publish --version <new-version> --apply
   # 回退：
   python3 plugins/inhere-dev-standards/scripts/release_flow.py publish --version <new-version> --apply
   ```
   预期（容器内）: 脚本先 `git clone --no-hardlinks` 到 `tmp/release-clone-<new-version>` 并 detach 到 tag commit，再在 releases root 下用与 promotion 相同的原子 create-new 方式探测一次。容器里 releases root 是 9p 挂载，探测会失败，脚本返回 `RELEASE_HOST_EXECUTION_REQUIRED` 并在 `details.host_command` 里打印一条**可直接在 Windows 宿主运行**的完整命令（Windows 风格路径，已带上 `--repo-root`/`--plugin-root`/`--releases-root`/`--apply`）。这是预期停止点，不是失败——不要在容器内重试或绕过探测。
   把该 `host_command` 在宿主上执行，例如：
   ```
   <host_command>    # 在宿主 shell 中执行
   ```
   宿主上预期: `status: APPLIED`；`preview` 门禁（`planned_result=CREATED`、`doctor=PASS`、`clean=true`、`detached=true`、`self_contained=true`）通过后才执行 `apply`，`apply` 后的 `target_identity.revision` 必须等于 tag commit 且 `doctor=PASS`，随后对新 runtime 再跑一次 `standards.py doctor --consumer`，同样要求 `PASS`。
   宿主执行完成后回到容器，重新跑步骤 1 的 `status --version <new-version>`，确认 `runtime` 层变为 `MATCH`。
   停止条件: `RELEASE_TAG_TARGET_MISMATCH`（tag 不存在或已有 clone 目录不是该 tag 的干净 checkout——需要先清理 `tmp/release-clone-<new-version>`）、`RELEASE_RUNTIME_EXISTS`（该版本 runtime 已存在，releases 不可覆盖，需换版本号）、`RELEASE_PROMOTION_GATE_FAILED`（preview 或 apply 未通过 doctor/身份核对）中任一出现即停止，不在容器内用其他方式写 releases root，也不在宿主上加 `--force`（脚本本身不提供该旗标）。

7. 动作（在一次性授权范围内，在中央仓库自身工作区执行）: `adopt`，让中央仓库先采用新 runtime。
   ```
   idevstd script release_flow adopt --version <new-version> --workspace <repo> --apply --commit
   # 回退：
   python3 plugins/inhere-dev-standards/scripts/release_flow.py adopt --version <new-version> --workspace <repo> --apply --commit
   ```
   预期: 改写中央仓库自己的 `standards.json`（`standards_release` → `<new-version>`，`standards_revision` → tag commit），再用新 runtime 自带的 bootstrap 模板重渲染工作区里**已有的** managed block（`AGENTS.md`/`CLAUDE.md` 中唯一一段 `BEGIN/END INHERE DEV STANDARDS` 之间的内容；不存在的入口文件或没有 marker 的文件分别报 `SKIPPED_ABSENT`/`SKIPPED_NO_BLOCK` 并保持原样，新建入口是 `init` 的职责），写后逐字节核对 block 外内容未变、block 与模板一致，任一不符即恢复原文件并报错；摘要的 `blocks:` 行给出每个入口是 `UPDATE`/`UNCHANGED`/`SKIPPED_*`。pin 已是目标版本但 block 过期时同样会刷新（`status: APPLIED`），两者都已最新才报 `ALREADY_PINNED`。随后依次核对 `idevstd which`（`workspace_pin` 命中新版本）、`probe`（`BOUND`）、`load --delivery semantic`（`FULL`/`REUSED` 且 payload hash 校验通过）、`doctor --consumer`（`PASS`）；任一检查失败即把 `standards.json` 与入口文件恢复为写前原文。全部通过后 `--commit` 才创建 `release: pin standards workspace to <new-version>`（只刷新 block 时标题为 `release: re-render standards managed blocks for <new-version>`），commit 只含 `standards.json` 与本次重渲染的入口文件；工作区里无关的 dirty 不阻断、也不会被带入。之前未提交的 adopt 写入（如不带 `--commit` 跑过）会在下次 `--commit` 时补上提交。**这一步必须先于步骤 8 的 `refresh-cache`**：`refresh-cache` 的 shim 刷新要求 `--bound-workspace` 已经 pin 到目标版本，否则直接报 `RELEASE_PIN_MISMATCH`。
   停止条件: `RELEASE_PIN_MISMATCH`（`standards.json` 缺失）、`RELEASE_ADOPTION_VERIFY_FAILED`（which/probe/load/doctor 任一未通过）、`RELEASE_MANAGED_BLOCK_INVALID`（marker 缺失/重复/顺序错，或写后核对不符；前者在写任何文件之前就停止）、`RELEASE_TREE_DIRTY`（`--commit` 时 `standards.json` 或要重渲染的入口文件本身已有他人未提交的修改——此时不写任何文件；无关文件的 dirty 不触发）中任一出现，停止并按表格处理，不手工改 `standards.json` 绕过校验。

8. 动作（在一次性授权范围内，须在 codex 与 Claude/universal shim 所在的 Windows 宿主执行）: `refresh-cache`，刷新 Codex marketplace/Plugin 与 Loader shim。
   ```
   idevstd script release_flow refresh-cache --version <new-version> --codex --shims claude,universal --bound-workspace <repo> --apply
   # 回退：
   python3 plugins/inhere-dev-standards/scripts/release_flow.py refresh-cache --version <new-version> --codex --shims claude,universal --bound-workspace <repo> --apply
   ```
   容器内没有 `codex`，此步骤需要在宿主上执行：
   ```
   <上面这条 refresh-cache 命令，路径按 Windows 宿主换算>    # 在宿主 shell 中执行
   ```
   预期: 先处理 `--codex`——如 marketplace 未指向新 runtime 则 `codex plugin marketplace remove/add`，再 `codex plugin add <plugin>@<marketplace>`，用 `codex plugin list` 核对 `installed, enabled` 与版本号，再逐文件 sha256 比对用户 cache 与 runtime Plugin；再处理 `--shims`——只作用于用户级（`~/.agents/skills`、`~/.claude/skills`），从不写入任何工作区目录；对 `claude`、`universal` 各自 `preview → install --apply → verify`，要求 `verify.status=VERIFIED` 且 `verify.plugin_version=<new-version>`。`status: APPLIED`。
   停止条件: `RELEASE_CACHE_MISMATCH`（codex 不在 PATH、marketplace/plugin 命令失败、cache 与 runtime 逐文件不一致）、`RELEASE_SHIM_NOT_VERIFIED`（某 adapter 未 `VERIFIED` 或版本不对）、`RELEASE_PIN_MISMATCH`（`--bound-workspace` 还没 pin 到新版本，回到步骤 7）中任一出现，停止；`RELEASE_CACHE_MISMATCH` 给出的 `diff` 字段列出具体不一致文件，据此排查，不手工编辑 cache 或 `config.toml`。
   容器补刷（仅当在 dev 容器内也运行 Agent 时）: 宿主的 `--shims` 只刷新宿主用户的 `~/.agents/skills`、`~/.claude/skills`；容器有自己的 HOME（如 `/workspace`），其用户级 shim 不会随之更新。宿主这一步完成后，在容器内再跑一次（不带 `--codex`，容器内没有 codex）：
   ```
   python3 plugins/inhere-dev-standards/scripts/release_flow.py refresh-cache --version <new-version> --shims claude,universal --bound-workspace <repo> --apply
   ```
   预期: `claude`、`universal` 均 `VERIFIED` 且版本为 `<new-version>`；之后容器内 `status` 的 shims 层为 `MATCH`（`codex_cache` 因容器无 codex 报 `UNVERIFIED` 属正常）。停止条件: `RELEASE_SHIM_NOT_VERIFIED` 或 `RELEASE_PIN_MISMATCH`，处理方式同上。

9. 动作（业务工作区，在一次性授权点名的工作区清单内执行，未点名的工作区需另行授权）: 对每个要升级的业务工作区分别跑 `adopt`。
   ```
   idevstd script release_flow adopt --version <new-version> --workspace <业务工作区路径> --apply
   # 回退：
   python3 plugins/inhere-dev-standards/scripts/release_flow.py adopt --version <new-version> --workspace <业务工作区路径> --apply
   ```
   预期: 与步骤 7 相同的门禁与检查，只是目标换成业务工作区；`--commit` 是否传由该工作区自己的提交纪律决定（本仓库不代业务工作区提交）。**只有一次性授权中点名的工作区才在授权范围内**。中央仓库的 `adopt` 授权不自动延伸到未点名的工作区，未点名的工作区需另行取得同意。
   停止条件: 同步骤 7；单个工作区失败不影响已成功升级的其他工作区，但不得跳过失败工作区直接继续下一个而不报告。

10. 动作: 重启所有已打开的 Agent 进程（Claude Code、Codex 会话等）。
    预期: 新会话的 `probe`/`load` 命中新 pin 的 release；已打开的旧会话即使工作区 `standards.json` 已更新，其内存中的 resident identity 仍是旧版本，不会自动感知新版本（同 `AGENTS.md` 与 Resolver 合同：workspace pin 变更由下一次 `load` 选中，已加载的会话不会自我重载）。
    停止条件: 无——这是收尾动作；若重启后新会话 `probe` 仍不是 `BOUND` 或 `load` 未落在新版本，回到 `idevstd which --workspace <该工作区>` 排查，而不是继续重启。

11. 动作（发布规则包；点名包名与版本的单独授权，含包仓库打 tag；核心版本的一次性授权不覆盖它）: 把规则包仓库的 tag 发布到 `<releases-root>/packs/<name>/<version>`。
   ```
   git clone --no-checkout <规则包仓库> tmp/pack-clone-<name>-<version> && git -C tmp/pack-clone-<name>-<version> checkout --detach v<version>
   python3 <releases-root>/<核心版本>/plugins/inhere-dev-standards/scripts/runtime_release_promotion.py preview --pack --validator-release <核心版本> --source <clone 绝对路径> --releases-root <releases-root>/packs/<name> --release <version> --revision <clone HEAD>
   # 同一命令把 preview 换成 apply 并带上 --staging-token <preview 返回的 token>
   ```
   预期: preview 报 `planned_result=CREATED`（首次发布时 `packs/` 尚不存在也不会被写入）且 `source_identity.validation.status=PASS`；apply 报 `status=CREATED`，`root_role=rule-pack`。`--validator-release` 必须是目标工作区将要 pin 的核心版本，且已发布在同一 releases root 下。容器内 releases root 为只读/9p 时与 publish 相同，须在宿主执行。
   停止条件: `RULE_PACK_INVALID`（按 validate 输出修包、发新版本）；`RULE_PACK_CORE_TOO_OLD`（包的 `core_min` 高于 validator 核心，换用更新的 `--validator-release`）；`STANDARDS_PROMOTION_INPUT_INVALID`（validator runtime 缺失或不可用）；`STANDARDS_RUNTIME_VERSION_MISMATCH`（`rule-pack.json` 的 name/version 与目标不符）；`STANDARDS_RUNTIME_VERSION_CONFLICT`（同版本已存在不同内容，换版本号）。
   工作区引用规则包只经 `adopt --rule-pack <name>@<version> --profiles <list>` 按工作区清单授权写入 `rule_pack` 与 `<pack>:<profile>`，不手工改 `standards.json`。

## 验证

- 每个 `--apply` 步骤成功后，其自身输出已经是该步骤的验证（`prepare` 靠 `validate_project.py` + 聚焦测试，`tag` 靠 `tag_commit`，`publish` 靠 promotion 的 `target_identity` + 新 runtime `doctor`，`adopt` 靠 `which`/`probe`/`load`/`doctor` 四连击，`refresh-cache` 靠 `codex plugin list` + cache 逐文件 sha256 + shim `verify`）；这些都证明"结果确实生效"而不只是"命令被接受"。
- 全部阶段完成后，再跑一次步骤 1 的 `status --version <new-version> --workspace <该工作区>`，确认 `source`/`tag`/`runtime`/`pin` 四层均为 `MATCH`；在装有 `codex` 与 shim 的宿主上跑同一条 `status` 命令，还应看到 `codex_cache`/`shims` 也变为 `MATCH`（容器内这两层保持 `UNVERIFIED` 属预期，不是失败）。
- `python3 plugins/inhere-dev-standards/scripts/validate_project.py`（从仓库根运行）必须 PASS。

## 回滚与恢复

- `prepare` 未 `--apply`：无副作用，无需回滚。
- `prepare --apply` 但未 `--commit`：`git checkout -- <registry 列出的被改文件与 registry 本身>` 由人工执行恢复到改动前；脚本不自动回滚。
- `tag`：只有确认这是错误 tag 后才由人工 `git tag -d v<new-version>`；已发布/已推送的 tag 不在本 runbook 的自动回滚范围内，按 AGENTS.md「不得移动或强制覆盖」处理。
- `publish` 失败：promotion 自身在 apply 失败时清理其 staging；容器内收到 `RELEASE_HOST_EXECUTION_REQUIRED` 不是失败，无需回滚，按步骤 6 转宿主执行即可；`tmp/release-clone-<new-version>` 可保留复用或人工删除后重跑。
- `refresh-cache` 失败：脚本按"先 add 后 remove"的顺序操作，失败时保留旧 marketplace/cache 不动，不自动回退到更旧状态；若顺序本身不可行（例如新旧 marketplace 同名冲突），需人工处理，不强行用脚本重试同一命令。
- `adopt --apply` 但未 `--commit`：`standards.json` 的改动由人工用 `git checkout -- standards.json` 恢复；已 `--commit` 的 pin commit 若需撤销，按仓库既有 revert 纪律处理（不属于脚本自动能力）。
- 恢复点：`prepare --commit`、`tag --apply`、`adopt --commit` 各自是一个可回退的 commit 边界；发版中断时优先回到上一个已成功且已留证据的阶段，而不是跨阶段回滚。

## 证据保留

- 每次运行（无论成功还是报错）都会在**执行所在工作区**（非中央仓库时即该业务工作区）自己的 `tmp/idev-std/release/<version>/<stage>-<timestamp>.json` 或 `<stage>-error-<timestamp>.json` 留一份完整结果 JSON；命令行结果本身也会打印该文件的绝对路径（`evidence` 字段）。
- 中央仓库发版时，上述证据落在本仓库 `tmp/idev-std/release/<new-version>/`（该目录不提交仓库，属于运行产物）；宿主执行的步骤（`publish`、`refresh-cache`）证据落在**执行命令的那台机器**对应工作区的 `tmp/idev-std/`，不额外拷贝到容器。
- `status` 命令本身不改变任何状态，可随时重复运行留痕，不需要额外清理。

## 排障与升级

| 错误码 | 触发阶段 | 典型原因 | 处理 |
|---|---|---|---|
| `RELEASE_TREE_DIRTY` | prepare、tag、adopt --commit | prepare/tag：仓库树不干净（超出 `.beads/interactions.jsonl` 默认容忍）；adopt --commit：`standards.json` 或入口文件已有他人未提交修改（`details.dirty` 列出） | 先分类归属 dirty 文件；不属于本次发版的改动先归位或用 `--ignore-dirty` 明确列出，不得默认忽略 |
| `RELEASE_VERSION_SURFACE_MISMATCH` | prepare、tag | 目标版本已是当前版本；registry locator 在文件中匹配 0 次或改写后不再匹配；HEAD 版本面与 `--version` 不一致（未先 `prepare`）；Plugin manifest 与 catalog 互相矛盾 | 核对 `--version` 取值；核对 `skills/inhere-doc-workflow/references/version-surfaces-v2.json` 中对应 locator/scanner 是否与文件实际内容匹配；先完成 `prepare --apply --commit` 再 `tag` |
| `RELEASE_VALIDATOR_FAILED` | prepare --apply、tag | `validate_project.py` 未 PASS，或 prepare 后的聚焦 pytest 失败 | 读取错误 JSON 的 `findings`/`tail` 字段定位具体问题并修复；修好后从 dry-run 重新开始，不直接重跑 `--apply` |
| `RELEASE_TAG_EXISTS` | tag | 该版本 tag 已存在 | 确认是否发错版本号；如需要重新发布，换一个新版本号，不得覆盖已存在 tag |
| `RELEASE_TAG_TARGET_MISMATCH` | publish、refresh-cache、adopt | tag 不存在（未先 `tag`）；已存在的 clone 目录不是该 tag 的干净 checkout；clone HEAD 与 tag commit 不一致；runtime 尚不存在（未先 `publish`） | 补跑前置阶段；若是 clone 目录残留导致，人工确认后删除 `tmp/release-clone-<version>` 再重跑 |
| `RELEASE_RUNTIME_EXISTS` | publish | 目标版本 runtime 目录已存在（releases 不可变） | 换一个新版本号；不得删除或覆盖已发布 runtime |
| `RELEASE_HOST_EXECUTION_REQUIRED` | publish | 容器内 releases root 是 9p 挂载，原子创建探测失败 | 这是预期停止点；把错误 JSON 的 `details.host_command` 送到 Windows 宿主执行，完成后回容器重跑 `status` 确认 |
| `RELEASE_PROMOTION_GATE_FAILED` | publish | promotion preview 未满足 `planned_result=CREATED`/`doctor=PASS`/`clean`/`detached`/`self_contained`；apply 后 `target_identity` 未通过核对；新 runtime 的 consumer doctor 未 PASS | 读取 `preview`/`apply`/`doctor` 字段定位具体不通过项；不得绕过 promotion 直接手工创建 runtime 目录 |
| `RELEASE_CACHE_MISMATCH` | refresh-cache | `codex` 不在 PATH；marketplace/plugin 命令失败；`codex plugin list` 未报告已安装该版本；安装后的 cache 与 runtime Plugin 逐文件 sha256 不一致 | 在装有 codex 的宿主上运行；`diff` 字段给出具体不一致文件，据此排查；不手工编辑 cache 目录或 `config.toml` |
| `RELEASE_SHIM_NOT_VERIFIED` | refresh-cache | 某 adapter（`claude`/`universal`）shim preview 失败，或 install 后 verify 未报 `VERIFIED`/版本不对 | 在该 shim 所在机器上运行；核对 `--bound-workspace` 是否已经 pin 到目标版本（否则先回到 adopt） |
| `RELEASE_PIN_MISMATCH` | refresh-cache、adopt | `--bound-workspace` 尚未 pin 到目标版本；目标 `standards.json` 不存在 | 先对该 workspace 跑 `adopt --apply`（refresh-cache 之前）；确认 workspace 路径与 `standards.json` 是否存在 |
| `RELEASE_ADOPTION_VERIFY_FAILED` | adopt | `idevstd which`/`probe`/`load`/`doctor` 中任一未通过（pin 未命中、未 `BOUND`、语义 load 未 `FULL`/`REUSED`、payload hash 不一致、consumer doctor 未 PASS） | 读取 `checks` 字段定位具体哪一环失败；常见原因是 runtime 尚未完成 `publish`，或该工作区 `standards.json` 被手工改坏 |
| `RELEASE_MANAGED_BLOCK_INVALID` | adopt | 入口文件的 managed marker 缺失、重复或顺序错；入口是链接/非普通文件；release 模板不是恰好一段 block；写后发现 block 外内容变化或 block 与模板不一致（已自动恢复原文件） | 人工修正该入口文件的 marker（保留恰好一对 BEGIN/END），再重跑 adopt；不要删掉 marker 绕过刷新 |
| `RELEASE_INPUT_INVALID` | 任意阶段 | `--version` 不是严格 SemVer；git 子命令失败；未知的 `--shims` adapter 名；`adopt --commit` 目标不在 Git 仓库内 | 按错误信息修正命令行参数，不重试同一条错误命令 |

出现上表任一错误码时，按「首个稳定错误即停」处理：不重试同一类命令，只执行表格给出的唯一恢复动作；仍无法解决时，升级给 IDEV-STD 仓库维护者，并附带对应 `evidence` JSON 路径（见「证据保留」）与 `status --json` 的完整输出。
