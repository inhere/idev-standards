<!-- template_id: design; template_version: 1.1.1 -->
# 工作区登记表（E5） 设计

> 状态：Draft 0.1 / 已批准进入计划（2026-10-21 用户：“按建议，批准设计”）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-10-21 | Claude | 初稿：`~/.idevstd/workspaces.json`、`idevstd workspaces` 子命令、`upgrade --all`、写入类命令自动登记、已有工作区用 `workspaces scan` 补登 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 背景与目标

思考模式 RIGOROUS。E4 之后，使用者升级核心要逐个进入工作区执行 `idevstd upgrade`；E4 的 F4 阶段就是靠一次性脚本遍历 6 个工作区完成的。被问到“哪些项目使用了 IDEV-STD”时，全局配置里没有任何记录，只能靠人记。scope freeze：W1–W6；review budget：独立易用性审核 1 轮；停止条件：用户批准。

2026-10-20 用户批准：F4 之后写 E5 设计，内容为工作区登记表、`idevstd workspaces`、`upgrade --all`，并补登已有工作区。

用户可见结果：

```bash
idevstd workspaces                 # 列出本机已绑定的工作区、pin 的核心与包、是否落后
idevstd workspaces scan ~/work     # 一次性补登某目录下已绑定的工作区
idevstd upgrade --all              # 预览全部工作区的升级；--yes 执行
```

## 范围与非目标

| 项 | 范围 |
|---|---|
| W1 登记表 | `<IDEV_STD_HOME>/workspaces.json`，每个使用者、每台机器（每个 HOME）一份，只记路径与登记时间 |
| W2 自动登记 | `init`、`pack use`、`pack update`、`upgrade`、`sync` 成功后登记当前工作区；登记失败只在 stderr 警告，不改变命令结果 |
| W3 查看 | `idevstd workspaces [--json]`：实时读取各工作区 `standards.json`，显示核心、包、状态 |
| W4 维护 | `workspaces add [dir]`、`workspaces remove <dir>`、`workspaces prune`、`workspaces scan <dir>... [--depth N]` |
| W5 批量升级 | `upgrade --all [--to <ver>] [--yes] [--commit]`，`pack update --all` 同形 |
| W6 文档 | README 快速开始补一行；install.md 补命令与错误码 |

非目标：

- 不在 `load`、`resolve`、`check` 等只读或高频路径写登记表（容器中 HOME 可能只读，且不应拖慢会话开场）。
- 不跨机器、不跨 HOME 同步登记表；主机与容器各自一份（容器 HOME 下的 `~/.idevstd` 与主机的不同）。
- 不修改 runtime（Python Loader/Locator）与 workspace manifest 格式；不需要新的 release capability。
- 不自动 push，不改变业务工作区的提交策略（`--commit` 只做本地提交）。

## 已确认事实

1. E4 的全局目录为 `~/.idevstd`（`IDEV_STD_HOME` 可覆盖），已有 `config.json`、`releases/`、`cache/`、`locks/`；`internal/fetch` 已有按文件锁实现（`locks/<kind>-<name>.lock`，进程退出即释放）。
2. 写入类命令已做主机执行探测：容器内对主机 releases root 写入报 `IDEV_STD_HOST_EXECUTION_REQUIRED` 并给出 `next`。
3. `upgrade` 由目标 release 的 `pin` 预览与执行，只写 `standards.json` 与已有托管块（`AGENTS.md`、`CLAUDE.md`）。
4. F4 实测：6 个工作区升级各改 `standards.json` 与 `CLAUDE.md`，规则 ID 不变；工作区里常有他人未提交的改动，批量操作必须只碰 pin 文件。
5. 当前本机绑定的工作区（6 个）是 E3/E4 用 `release_flow adopt` 或脚本绑定的，没有走过会自动登记的命令。

## 总体方案

登记表只记“哪些目录绑定过”，不缓存 pin 内容；所有显示的版本信息实时从工作区 `standards.json` 读取，避免第二真源。自动登记挂在已有写入类命令的成功路径上；历史工作区用 `scan` 或 `add` 补登。批量升级复用单个工作区的 `upgrade` 逻辑，逐个执行并汇总。

## 架构

### 登记表文件

```json
{
  "version": 1,
  "workspaces": [
    {"path": "C:/Users/alice/work/app", "added_at": "2026-10-21T08:00:00Z", "last_used_at": "2026-10-21T08:00:00Z"}
  ]
}
```

- `path` 为绝对、清理后的路径（Windows 统一正斜杠，比较时不区分大小写），即 `standards.json` 所在目录。
- 写入：在 `locks/workspaces.lock` 锁内读—改—写，写临时文件后 rename；文件损坏时报 `IDEV_STD_WORKSPACES_INVALID`，`next` 为 `idevstd workspaces prune --rebuild`（备份原文件为 `workspaces.json.bad-<时间>` 后重建为空表）。
- 只读命令不加锁，读到损坏文件时同样报上述错误码。

### 状态

`idevstd workspaces` 对每个登记项给出一个状态：

| 状态 | 含义 | 修复命令 |
|---|---|---|
| `OK` | pin 的核心与包均已安装，核心为已安装中最新 | — |
| `OUTDATED` | 有更高的已安装核心（或已登记包有更高 tag 已安装） | `idevstd upgrade --all` |
| `NOT_INSTALLED` | pin 的核心或包未安装 | `idevstd sync --workspace <dir>` |
| `UNBOUND` | 目录存在但已没有 `standards.json` | `idevstd workspaces prune` |
| `MISSING` | 目录不存在（或在本环境不可见） | `idevstd workspaces prune` |

只看本地已安装内容，不访问网络。

### idevstd 命令

| 命令 | 行为 |
|---|---|
| `workspaces [--json]` | 列表：路径、核心、包、profiles、状态；`--json` 为一个 JSON |
| `workspaces add [dir]` | 登记 `dir`（默认当前目录向上找到的 `standards.json` 所在目录）；未绑定报 `WORKSPACE_MANIFEST_NOT_FOUND` 并给 `idevstd init` |
| `workspaces remove <dir>` | 取消登记，不碰工作区文件 |
| `workspaces prune [--yes]` | 列出 `MISSING`/`UNBOUND` 项，`--yes` 才删除 |
| `workspaces scan <dir>... [--depth N] [--yes]` | 在给定目录下找 `standards.json`（默认深度 3，跳过 `.git`、`node_modules`、`tmp`、`.worktrees`、`vendor`），预览新增项，`--yes` 才写入 |
| `upgrade --all [--to <ver>] [--yes] [--commit]` | 见下节 |
| `pack update --all [--yes] [--commit]` | 对登记表中 pin 了包的工作区逐个执行 `pack update`，规则同 `upgrade --all` |

### `upgrade --all`

1. 读登记表，跳过 `MISSING`/`UNBOUND`（在汇总中列出）。
2. 对每个工作区先做与单个 `upgrade` 相同的预览，汇总成一张表（工作区、核心 X → Y、将改动的文件）；已是最新的标 `UP_TO_DATE`。
3. 没有 `--yes`（且无终端确认）时只输出预览与 `next`。
4. 执行时逐个处理，每个工作区：
   - 若是 git 仓库且 pin 文件（`standards.json`、`AGENTS.md`、`CLAUDE.md`）已有未提交改动，跳过并标 `SKIPPED_DIRTY`；
   - 执行 `pin` apply；失败标 `FAILED` 并继续下一个；
   - 有 `--commit` 时只提交本次改动的 pin 文件，提交信息 `release: pin standards workspace to <ver>`；非 git 目录忽略 `--commit`。
5. 结束输出汇总 JSON（每项状态与提交号），任一 `FAILED`/`SKIPPED_DIRTY` 时退出码 1。
6. 核心只安装一次（与单个 `upgrade` 相同：先离线安装内嵌核心），之后各工作区复用。

规则 ID 前后对比（F4 脚本做过）不放进命令：`pin` 只改核心版本，规则变化本身就是升级内容；需要时用现有 `resolve --response full` 自行对比。

## 关键流程

### 新使用者

`setup` → `init`（自动登记）→ 之后 `upgrade --all` 即可覆盖本机全部工作区。

### 已有工作区（本机现状）

一次性执行 `idevstd workspaces scan <工作区父目录> --depth 2 --yes`（或对每个目录 `workspaces add`）补登。`setup` 结束时若登记表为空，提示这条命令，不自动扫描。

### 容器

容器的 HOME 与主机不同，登记表各自独立。容器内的写入类命令会因主机执行探测失败而不登记（命令本身已失败）；`workspaces add`/`scan` 在容器内可写容器自己的登记表，但 `upgrade --all` 仍需在主机执行。

## 决策

| 决策 | 选择 | 理由 |
|---|---|---|
| D1 记什么 | 只记路径与时间 | 版本以工作区 `standards.json` 为准，不制造第二真源 |
| D2 何时登记 | 写入类命令成功后 + 显式 add/scan | 只读与高频路径不写；容器 HOME 可能只读 |
| D3 登记失败 | stderr 警告，不改变退出码 | 登记是便利功能，不应阻断绑定 |
| D4 批量失败策略 | 继续执行其余工作区，最后汇总并非零退出 | 一个工作区的问题不应挡住其他工作区 |
| D5 他人改动 | pin 文件脏则跳过，不提交其他文件 | 与“保留他人 dirty work”一致，F4 已验证 |
| D6 提交 | 默认不提交，`--commit` 才本地提交 | 业务工作区的提交策略各不相同 |

## 安全与回滚

- 登记表只在 `~/.idevstd` 下，属于个人本地数据，不进任何仓库。
- 批量升级每个工作区都经目标 release 的 `pin`，身份校验不变；回滚为对单个工作区 `upgrade --to <旧版本> --yes` 或 git revert 本地提交。
- 删除登记表不影响任何工作区与 runtime。

## 版本

idevstd 0.5.0；runtime 不变（无需新 release）。新增错误码 `IDEV_STD_WORKSPACES_INVALID`，install.md 错误码表同步。

## 测试

- Go 单测：登记表读写、锁、损坏重建、路径规范化（Windows 大小写/斜杠）、各状态判定、scan 跳过目录与深度。
- 写入类命令成功后登记、失败不登记；登记失败只警告。
- `upgrade --all`：预览不写；`--yes` 跳过脏 pin 文件；`FAILED` 后继续；`--commit` 只提交 pin 文件、保留其他脏文件。
- 主机端到端（只写 tmp/）：临时 HOME 下 init 两个工作区、scan 第三个、`upgrade --all --yes --commit`。

## 待确认事项

已按建议决定（2026-10-21 用户：“按建议，批准设计”）：

1. `scan` 默认深度 3。
2. `release_flow adopt` 成功后经 `--idevstd-bin`（或 PATH 上的 idevstd）调用 `workspaces add` 顺带登记，失败只警告。
3. `upgrade --all --commit` 沿用提交信息 `release: pin standards workspace to <ver>`。

## 结论与人工计划 Gate

批准本设计后写 E5 计划（任务拆分、验收命令），计划批准后由 sonnet 子 agent 实施、我审核验收；发版（idevstd 0.5.0 安装）与本机 6 个工作区补登作为单独阶段授权。
