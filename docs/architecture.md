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
| 工作区 | 业务项目根下的 `standards.json`：pin `standards_release` 与 `standards_revision`，选择 Profile | `release_flow adopt` |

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

- 发布：`runtime_release_promotion.py --pack --validator-release <核心版本>` 把包的 tag 发布到
  `<releases-root>/packs/<name>/<version>`，同样是 clean、detached、不可覆盖。
- 使用：工作区 `standards.json` 的 `rule_pack` pin 包名、版本与 revision，Profile 写成
  `<包名>:<profile>`；`release_flow adopt --rule-pack <name>@<version> --profiles <list>` 负责写入。
- 包规则与核心规则同等身份校验，进入 fingerprint 与 payload；只有 manifest 声明的文件会被读取。
- 一个工作区最多 pin 一个规则包；trusted 模式不支持规则包。

## idevstd 二进制

- Go 源码在 `cmd/idevstd`（入口）与 `internal/`（`route` 路由、`cli` 本地命令、`embedded` 内嵌 runtime）。
- 用 `--bundle-tag v<release>` 构建时，二进制内嵌该 release 的 Git bundle；`idevstd install` 经该
  release 自带的 promotion 把它安装成 `<releases-root>/<release>`，不需要先有源码仓库。
- 不带 bundle 构建（含 `go install`）得到的二进制只做路由。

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
