<!-- template_id: design; template_version: 1.1.1 -->
# Go 代码结构规则与个人规则包（E6） 设计

> 状态：Draft 0.1 / 已批准进入计划（2026-10-31 用户：“E6 批准”）

## 修订记录

| 版本 | 日期 | 作者 | 摘要 |
|---|---|---|---|
| 0.1 | 2026-10-31 | Claude | 初稿：中央 `rules-go` 新增 GR107–GR110；GR105、GR106 移入个人规则包 `inhere`；规则包新增 gcli 用法与 CLI 结构条目，并引导到对应 gookit skill；design/plan 模板加“代码组织”，评审 Standards 轴核对；SR1403.1 澄清结构条目为必查项 |

> 仅语义变化递增版本；纯 identity/provenance/元数据纠正沿用原版本，并在 Git/进度记录中留痕。

## 背景与目标

思考模式 RIGOROUS。一个 Go CLI 项目一期实施后出现结构失控：`cmd/<app>/main.go` 堆了约 500 行命令实现；gcli 位置参数没有声明，子命令分发报 `subcommand '<x>' is not found`；约 40 处写入错误被 `_ =` 丢弃；CLI 测试只直接调用处理函数，没有经过真实分发。核查结论：

1. 规范缺口：`rules-go.md` 只有 GR101–GR106，没有入口、分层、错误处理、CLI 测试条目；作者在其他 Go 项目里一贯的写法没有成文。
2. 评审缺口：plan review 的 `CORE_BLOCKING` 只限五类，结构问题不属于任何一类；设计与计划没有“代码组织”一节可供核对。
3. SR1403.1“不顺带审计相邻架构”让实施与审核都不主动提结构问题。

scope freeze：R1–R6；review budget：不做独立设计审核（条文与模板措辞改动）；停止条件：用户批准。

2026-10-31 用户决定：按建议拆分（通用条目进中央、gookit 与个人项目惯例进个人规则包）；⑦⑧ 也做；GR105 miglite、GR106 goutil 也移入 inhere 规则包；规则只写简明描述，合适处引导到对应 gookit skill；gookit skill 内容有错误与过时，另派子 agent 基于代码重新整理。

## 名词

- 中央规范：本仓库 Plugin `references/` 下的规则，随 runtime release 发布。
- 个人规则包：`inhere`（外部规则包，仓库 `idev-std/inhere-rules`），只给个人项目使用。
- gookit skill：`gookit/skills` 仓库中的 `gookit-gcli`、`gookit-goutil`、`gookit-miglite` 等 Agent Skill。

## 范围与非目标

| 项 | 范围 |
|---|---|
| R1 中央 Go 结构条目 | `rules-go.md` 新增 GR107–GR110（与框架无关） |
| R2 移出 GR105、GR106 | 从中央 `rules-go.md` 与 catalog 移除；legacy alias `SR105`、`SR106` 改为 `removed`；正文移入个人规则包 |
| R3 个人规则包内容 | `inhere` 包 `go` 模块：miglite 迁移、goutil 断言、gcli 参数与选项、CLI 目录结构；每条一段简述并指向对应 skill |
| R4 代码组织合同 | design/plan 模板加“代码组织”要求；评审 Standards 轴核对 |
| R5 SR1403.1 澄清 | 已加载的结构条目属于必查项，不算“相邻架构” |
| R6 gookit skill 整理 | `gookit-gcli`、`gookit-goutil`、`gookit-miglite` 基于代码重写（另一仓库，子 agent 执行，不随 runtime 发布） |

非目标：

- 不新增第六类 `CORE_BLOCKING`（见决策 D4）。
- 不改 Loader、Locator、manifest 与 rule-pack 格式；多规则包仍不支持。
- 不在 runtime 内安装 gookit skill；skill 的分发与安装另行处理。
- 不回溯修改已有项目代码；被这些条目覆盖的项目各自出整改计划。

## 已确认事实与规范

1. 中央 `rules-go.md`：GR101 go.work、GR102 文件与类型组织、GR103 构建后启动、GR104 文件规模、GR105 miglite、GR106 goutil assert；catalog 有 `SR101`–`SR106` → `GR101`–`GR106` 的 alias，status 枚举为 `migrated | removed`。
2. 包规则与中央规则重号时 Loader 报 `RULE_PACK_INVALID`（`_merge_rule_pack`）；中央占用 SR1101–SR1433 与 GR1xx，company 包占用 SR001–SR905。
3. `company:go-backend` 继承中央 `go-tools`；GR105、GR106 移出后，公司 Go 项目不再收到这两条（用户已接受）。
4. review contract：`CORE_BLOCKING` 只限 BUG/SECURITY/DATA/MISSING_FUNCTION/AUTHORITY；另有 `CORE_CORRECTIVE`；Standards/Governance 轴与 Spec/Executability 轴独立。
5. design 模板有“架构”一节，plan 模板有“任务”的文件范围；两者都没有代码组织对照要求。
6. 6 个已登记工作区中，Go 个人项目为 `go-tools` Profile 的两个工作区；另两个 `ai-workspace` 工作区不是 Go 项目。
7. gookit skill 当前未安装到容器 Agent 环境；规则引用 skill 时须给出未安装时的读取位置。

## 总体方案

通用、与框架无关的结构要求进中央 `rules-go`，所有 Go 工作区（含公司项目）生效；作者个人的库与项目惯例（gookit 工具链、CLI 目录结构参照）进 `inhere` 规则包，只在个人项目生效；规则只写“做什么”，“怎么用”交给 gookit skill。评审侧用“代码组织”一节把结构核对前移到设计与计划阶段。

## 架构

### 中央条文（R1，草案）

```markdown
## GR107 入口薄

`cmd/<app>/main.go` 只做构建信息注入、创建应用并 `os.Exit(app.Run(...))`；命令实现放
`internal/commands`（按命令组分文件），业务逻辑放领域包。

## GR108 装配只装配

装配层（wiring/bootstrap）只构造依赖与连线，不内联业务逻辑；多层项目用分层依赖守卫测试固定
依赖方向。

## GR109 不吞写入错误

改变用户可见状态的调用（写文件、写库、发消息、改配置）不得用 `_ =` 或空分支丢弃错误；
确属 best-effort 的路径至少记录 Warn 日志并注明可忽略的理由。

## GR110 CLI 经真实分发测试

每个 CLI 至少有一个测试经由真实命令分发（如 `app.Run([]string{...})`）覆盖参数与子命令解析；
只直接调用处理函数的测试不算覆盖 CLI。
```

`GR104` 措辞不变。GR105、GR106 删除，catalog 中 `SR105`、`SR106` 的 alias status 改为 `removed`。

### 个人规则包（R3，草案）

`inhere` 包只保留一个 `go` 模块与一个 `go-tools` Profile（继承中央 `go-tools`），去掉骨架中的 `common` 模块与 `ai-workspace` Profile（暂无适用规则）。条文从 SR2001 起：

```markdown
## SR2001 数据库迁移用 miglite

Go 项目默认用 `miglite` 执行迁移，DSN 通常取自项目 `.env`；文件命名与 `-- Migrate:UP` /
`-- Migrate:DOWN` 分段以 `gookit-miglite` skill 为准。

## SR2002 单元测试断言用 goutil

单元测试用 `github.com/gookit/goutil/x/assert`；同一方法的多个用例用 `t.Run()` 分组，需终止当前
测试时用该包的终止式断言。具体 API 见 `gookit-goutil` skill。

## SR2003 gcli 参数与选项

gookit/gcli 命令的位置参数先声明再按名取值，不读未声明的剩余参数；选项绑定到命令自己的结构体，
不用包级可变全局。用法见 `gookit-gcli` skill。

## SR2004 CLI 目录结构参照

新 CLI 的入口、`internal/commands` 与装配层布局参照 gofer（`cmd/gofer/main.go` +
`internal/commands/`）与 suga（`internal/wiring`、分层守卫测试）；偏离须在设计“代码组织”中写理由。
```

SR2001、SR2002 的具体措辞（文件名模式、终止式断言的确切 API）以 R6 整理后的 skill 核实结果为准，计划阶段定稿。

skill 引导写法（每条末尾一句）：“用法见 `<skill>` skill；未安装时读 `gookit/skills` 仓库 `<skill>/SKILL.md`。”

### 代码组织合同（R4）

- design 模板“架构”一节增加说明：涉及代码时写“代码组织”：入口、命令、领域、装配各放在哪个目录或包；列出同工作区同类项目作为参照（仓库与路径），偏离须写理由。
- plan 模板“任务”说明增加：任务文件范围须与设计“代码组织”一致；入口文件（如 `cmd/*/main.go`）只允许装配类改动。
- review contract：Standards/Governance 轴核对“代码组织”一节与已加载的结构条目（中央 GR107–GR110 与规则包同类条目）；违反按 `CORE_CORRECTIVE` 记录，且计划批准前必须修正，不得标 `DEFERRED_ENHANCEMENT`。
- 模板版本按 `template_version` 规则递增，版本面登记随之更新。

### SR1403.1 澄清（R5）

在 SR1403.1 后追加一句：“已加载的语言结构条目（如 GR107–GR110 及规则包同类条目）属于实施与评审的必查项，不属于相邻架构。”

### gookit skill 整理（R6）

三个子 agent 已分别基于 gcli、goutil、miglite 源码重写对应 skill（只改各自目录，不提交）；我审核后在 gookit-skills 仓库本地提交，推送另行授权。整理结果用于确定 SR2001–SR2003 的措辞。

## 关键流程

1. 计划批准后：中央改动在本仓库实施、全量测试、发 runtime 1.2.0（prepare/tag/publish/adopt/refresh-cache，逐阶段按 Release 授权）。
2. 规则包：`inhere-rules` 提交 v0.1.0 并打 tag；主机 `idevstd pack add`、两个 `go-tools` 个人工作区 `idevstd pack use inhere:go-tools --yes`（hold job）。
3. 工作区升级：`idevstd upgrade --all --yes --commit`（hold job），所有工作区收到 GR107–GR110 与新模板。
4. 编号定稿后通知提出建议的会话，在其项目设计与整改计划中引用。

## 安全、数据、运维与回滚

- 只改规则文本、模板与 catalog；Loader 行为不变，身份校验不变。
- 回滚：工作区 `upgrade --to 1.1.0 --yes`；规则包 `pack use` 改回或移除；本地提交可 revert。
- 公开仓库不出现私有路径与私有词（提交后扫描）；个人规则包为本地仓库，远端另定。

## 决策

| 决策 | 选择 | 理由 |
|---|---|---|
| D1 通用条目位置 | 中央 `rules-go` | 与框架无关，公司 Go 项目同样适用 |
| D2 gookit 与个人惯例位置 | `inhere` 规则包 | 用户决定；只影响个人项目 |
| D3 规则写法 | 一段简述 + 指向 skill | 规则正文保持精简，用法细节随 skill 维护 |
| D4 评审分类 | 不新增第六类 `CORE_BLOCKING`，结构违规按必须修正的 `CORE_CORRECTIVE` | 保持五类守卫与现有 schema、测试不变，同时不能被延后 |
| D5 编号 | 中央续用 GR107 起；规则包 SR2001 起 | 与中央、company 包均不重号 |
| D6 版本 | runtime 1.2.0（规则与模板语义变化）；规则包 v0.1.0 | 按版本规则 |

## 待确认事项

已决定（2026-10-31 用户：“E6 批准”）：

1. D4 按建议：结构违规记 `CORE_CORRECTIVE`，计划批准前必须修正，不新增第六类。
2. `inhere-rules` 远端在规则包发版前另定；v0.1.0 先本地打 tag。

R6 核实结果（gookit-skills `9cc33ff`、`0a10630`、`4650b88`，已推送）用于定稿：

- SR2001：miglite 生成与识别的文件名为 `YYYYMMDD-HHMMSS-{name}.sql`（默认目录 `./migrations`）；`-- Migrate:UP` 必需、`-- Migrate:DOWN` 可选，均区分大小写。
- SR2002：导入 `github.com/gookit/goutil/x/assert`（`testutil/assert` 已弃用）；终止当前测试用 `assert.Require(t, assert.Eq(t, want, got))`，`assert.Must` 为别名。
- SR2003：gcli 未声明的位置参数直接报 `subcommand '<x>' is not found` 并以退出码 2 结束，命令函数不执行；`ExitOnEnd` 默认关闭，入口须 `os.Exit(app.Run(nil))`。

## 结论与人工计划 Gate

批准本设计后写 E6 计划（中央改动、规则包 v0.1.0、发版与工作区迁移分阶段），计划批准后由 sonnet 子 agent 实施、我审核验收；发版与改业务工作区逐阶段授权。
