# Resolver 契约

## 接口

`scripts/standards.py` 是仅使用 Python 3.11+ 标准库的 CLI，固定提供十个命令：
`probe`、`init`、`skill-shims`、`resolve`、`load`、`validate`、`render`、`audit`、`doctor` 和 `pickup-status`。
成功时机器输出为单个 JSON 对象。失败时返回非零退出码，并输出包含稳定
`code`、`message` 和 `resolved_paths` 的单个 JSON 对象。

有限任务分类为 `explain`、`diagnose`、`bugfix`、`design`、`plan`、`implement`、`test`、
`review`、`git`、`database`、`deploy`、`hardware`、`handoff` 和
`unknown`。`diagnose` 只读，`bugfix` 属于 mutating intent；复合任务使用模块并集。`router-gates` 始终加载。未知的修改意图返回
`TASK_CLASS_UNSAFE_UNKNOWN`。CLI 的 `--task` 是有限 task class/alias 标识，不接受用户原始自然语言；自然语言请求必须留在 prompt 中。任一 token 未知（即使同时有有效 class/alias）都返回 `TASK_CLASS_UNSAFE_UNKNOWN`，消息列出全部 class 与 alias，并提示讨论/问答用 `explain`；不静默丢弃，以免少加载规则。CLI 遇到未知参数（如 `--task-class`）时，argparse 错误后追加一行 `--task <class>` 用法提示，退出码不变。Loader 在 collection dispatch 前先拒绝包含空白、非 ASCII 或其他不符合 task ID 形状的值，并返回一个恢复提示；随后 Resolver 再按 Catalog alias 做完整规范化和未知值校验。

Catalog 顶层 `task_aliases` 是 raw task 规范化的唯一机器真源：`problem-analysis|problem_analysis|diagnosis|analysis -> diagnose`、
`inspect -> diagnose`、`bug-fix|bug_fix|fix -> bugfix`、`explanation|read-only -> explain`、
`execute|implementation|coding|code|code-change -> implement`、`runbook|planning -> plan`、`supmode -> implement`、
`testing|verification|code-verification -> test`、`code-review -> review`、`version-surface|commit|repository-maintenance -> git`。
full/Agent v1 的 `task_classes` 保持 alias 规范化后的 first-seen 顺序；内部 Canonical
Task Set 按中央 taxonomy order 只服务 scope、module、rule 和 reminder 集合语义。

## 双入口边界

固定 `runtime_locator.py` 只做 Bootstrap Parse、runtime selection 和目标 entry dispatch，不选择 Profile/rules/exceptions，也不生成可信 session fingerprint。正常 bound consumer 以 `IDEV_STD_RELEASES_ROOT + standards.json.standards_release` 选择 `{releases-root}/{strict-semver}/plugins/inhere-dev-standards`；exact `--standards-root` / `INHERE_DEV_STANDARDS_ROOT` 只用于兼容、诊断或同 pin recovery。Locator 选中后必须运行目标 release 自己的完整 Loader/Resolver 或 Trusted Launcher，禁止由 outer/discovery 代码跨 revision 解释目标 Catalog/schema。PATH 入口 `idevstd` 只是该固定 Locator 的 dispatcher：子命令与 `standards.py` 一一对应、参数与退出码原样透传，不参与 Profile/rule 选择，也不生成 fingerprint。

Resolver 仍是 `autonomous_resolver` 与 `trusted_launcher` 的唯一规则选择真源。trusted launcher 只能显式消费 `--response full` 的现有 `resolver-output/v1`，不得复制 Profile、module、Skill route、exception 或 fingerprint 算法，也不得改变返回顺序。collection dispatch 必须早于 compatibility 读取和 evidence 目录创建；target launcher 必须以 consumer mode 调用同 release Resolver，并验证 Resolver exit 0、完整 central revision、`standards_identity_source=git`、`standards_root_role=runtime-release`、`consumer_mode=true`、`standards_dirty=false`、workspace/task/agent 输入、fingerprint 与输入 hash；失败后不得重试第二套解析器或自动回退 autonomous。

trusted bundle、manifest 和 evidence 只是在 Resolver 输出外增加 content/transport attestation，不进入 Resolver fingerprint，也不改变 `effective_rules`。bundle 中的 manifest binding digest对 `prompt_sha256` 与 Claude argv digest 做明确归零，以打破 prompt包含bundle而bundle引用manifest的递归；prompt 经 stdin 传入，其确切字节与完整固定 argv 另由 evidence index逐字节绑定。

## 解析

workspace-aware consumer 先执行 selection contract `inhere-dev-standards://runtime-selection/v1`：显式 `--standards-root` 与 `INHERE_DEV_STANDARDS_ROOT` 是 exact Plugin root；否则使用显式 `--releases-root` 或 `IDEV_STD_RELEASES_ROOT` 集合根，并从最近的有效 workspace manifest 读取 strict SemVer `standards_release`。未绑定调用必须显式提供 `--release`。显式 exact 与 collection/release 输入冲突返回 `STANDARDS_SELECTION_CONFLICT`；任一显式无效输入都不得 fallback。

consumer 只传 `--workspace`；manifest + `IDEV_STD_RELEASES_ROOT` 选 runtime；exact root
供维护/诊断/兼容/recovery/shim 使用。

Locator 校验 absolute/containment/reparse safety、Plugin manifest、Catalog、required entries、目录 release 与 Plugin/Catalog version、Git HEAD/revision、clean detached self-contained runtime role和目标 entry origin。workspace-aware `probe|resolve|load|render|workspace validate|doctor --consumer|init|skill-shims` 将 outer-only collection 参数消费后投影为目标 release 支持的 exact-root argv，并原样透传目标 stdout、stderr 与 exit code。catalog-only validate/audit 继续保持 source/exact 语义。

`probe` 先查找最近祖先目录中的 `standards.json`，同时检查路径链上的 IDEV-STD
managed bootstrap marker。普通无 manifest/marker 目录返回 `UNBOUND/BASELINE`；marker
残留返回 `WORKSPACE_BINDING_BROKEN`；`--require-bound` 下未绑定返回
`WORKSPACE_NOT_BOUND`。严格 `resolve` 对已绑定工作区始终要求绑定；完全未绑定（无 manifest、无 marker 残留、遍历无 IO 错误）交付显式标注的 core 基线，fingerprint 带 `binding_status` 分量因而不可能与任何绑定会话相等；marker 残留、manifest 损坏或判定不可用一律 `WORKSPACE_BINDING_BROKEN` 即停，不生成伪 fingerprint。

找到 manifest 后，先展开父 Profile，再展开子 Profile；
按首次出现去重模块；拒绝循环或未知引用。加入全部 `always_load` 模块后才过滤。

返回运行时契约字段：Plugin/standards 版本、revision、dirty 状态、identity source、
root role、consumer mode、fingerprint、roots、task classes、Profiles、modules、required rule files、排除 Loader 的可用
workflow Skills、required Skill files、local context files、结构化 effective rules、
template versions 和 warnings。

## Resolution Snapshot 与响应投影

`resolve_workspace(...)` 保持现有 programmatic 接口并永远返回 full v1。内部唯一
`ResolutionSnapshot` 在一次权威路径中完成 provenance、Catalog/Profile/module、任务、
结构化例外、required resources、raw-byte hash、模板、fingerprint、scope/domain digest
和 reminder 选择；full、agent、verify 都只能从该 snapshot 确定性投影，projection
不得重新读取 manifest 或选择规则。

CLI `resolve` 接受 `--response full|agent|verify`，默认 `full`：

- `full` 保持 `resolver-output/v1` 字段集合和默认行为；`--expected-fingerprint` 不隐式改变响应形态；
- `agent` 返回 `agent-resolution-output/v2`，包含 ordered typed `required_resources`、
  sparse `effective_rule_overlays`、fingerprint、scope/domain digest、reminder IDs、模板和 warnings；
- `verify` 必须同时提供 `--expected-fingerprint` 与 `--expected-scope-digest`，在完整
  重解析后返回 `session-verification-output/v2`；Receipt 只陈述
  `inputs_unchanged=true`，不返回 required resources，也不存在 `reuse_allowed`，并继续受独立的
  1,024 UTF-8 bytes 上限约束；
- `agent`/`verify` 仅支持 JSON；与 `--format text` 组合、未知 response 或 verify 缺少
  expected 值均返回机器可读的 `SESSION_VERIFICATION_INVALID`。

`required_resources` 固定按 Rule、local context、Workflow Skill 主文件及 required
references 排序。Rule/Skill 使用相对 Plugin 根的逻辑路径，local context 使用已验证
绝对路径；每项 `sha256` 都覆盖本次读取的原始 bytes。sparse overlay 只包含确有
`excluded_scopes`、`parameters` 或 `applied_exception_ids` 差异的有效规则，未出现的
已加载规则保持 Markdown 默认语义。full dense 与 agent sparse 必须由测试证明等价。

`resolution_scope_digest` 的 canonical payload 包含 real-path workspace/root、taxonomy
顺序 task classes、canonical Adapter、consumer mode 和最终 mutating；
`resource_reuse_domain_digest` 只包含 workspace/root、canonical Adapter 和 consumer
mode。二者采用 sorted-key compact JSON、UTF-8 无 BOM/尾换行和 `sha256:` lower-hex。
Windows 统一分隔符并大写盘符，但不 case-fold 路径组件；POSIX 保留大小写。
`codex|kimi|pi|universal` 归一化到同一 Universal domain，Claude 独立。物理路径不进入
session fingerprint，因此 host/container 可保持 fingerprint parity，但 scope/domain
只用于当前会话，不是跨机器复用或 release 证据。

Catalog `reminder_policies` 只声明 selector 和 rule IDs，不复制规则标题或正文。所有
selector 字段 AND、数组内部 OR；按 policy/rule 声明顺序 ordered union、首次去重，
过滤为当前 selected/active rules 后截断前 8 项。编号仅用于已加载正文仍驻留时强调，
永远不替代首次规则读取、structured overlay 或 Workflow Skill。

## Semantic delivery

CLI `load`（`--delivery semantic` 是唯一交付模式）与 `resolve` 共享同一
`ResolutionSnapshot` 权威路径和全部 provenance/consumer/bootstrap 检查，然后把全部
semantic 资源按 canonical 顺序拼装为单一确定性 `payload.md`：每个资源用带 kind、路径
和 `sha256` 的分节标记包裹。payload 与 digest-bound `manifest.json` 原子写入工作区
`tmp/idev-std/d/<delivery-id>/`。`delivery_id` 是
active_resources（kind/path/sha256/bytes）、thinking mode、绑定状态与 scope/domain digest
的 canonical JSON sha256 截断 128 位后的 base64url 形式，前缀 `s2:`；目录段取其前缀之后
的 22 字符。它只用于相等比较，内容校验仍由完整 `payload_sha256` 承担。receipt 输出
`FULL|REUSED|DELTA` 状态、`payload_path`、`payload_sha256` 与 `resident_state`，不包含正文；Agent 只读 payload，不读取 machine manifest。相同输入
与 revision 必然产生相同 payload bytes。routing/templates/Catalog/Profile/schema 等
control plane 进入 fingerprint/identity 校验但不进入 payload；document kind 只选择一个
模板正文。

`--resident-delivery-id` 只作同会话优化提示。没有 hint 为 `FULL/NONE`；resident 经
manifest digest 与 payload hash 全量校验且资源集合完全相同为 `REUSED/ACCEPTED`
（0 bytes）；资源集合变化为 `FULL/STALE`；resident 缺失或损坏静默降级 `FULL/UNAVAILABLE`。
调用方显式传 `--accept-delta`，且 resident 校验通过、thinking mode 与 resource reuse domain 相同、
仅集合不同时，返回 `DELTA/STALE`：照常写出完整 payload 与 manifest，另原子写入
`delta-<base22>.md`，receipt 的 `payload_path`/`payload_sha256`/`payload_bytes` 指向它，`delivery_id`
仍是目标完整交付的身份（不形成链）。delta 文件首两行 `base:`/`target:`，随后有效资源清单（`=` 沿用、
`+` 新增或变化且附正文、`-` 旧正文作废；变化的资源同时出现旧 `-` 与新 `+`），只附 `+` 资源的分节。
未传该参数时行为与 v4 相同。
只有完整读取 payload 并核对 `payload_sha256` 后 Agent 才保存 identity；Loader 本身不
推断模型已读。semantic receipt 不超过 1,024 UTF-8 bytes。交付期间资源缺失或不可读返回
`CONTEXT_DELIVERY_IO_ERROR`；snapshot 与交付间内容漂移返回 `SESSION_FINGERPRINT_CHANGED`；
写入或 hash 失败不得返回 reusable identity。payload 是当前会话产物，不是 release 证据，
也不得当作第二规则源提交或分发。

## Source 与 consumer mode

Resolver 根据完整 Git provenance 报告三种 `standards_root_role`：

- `source-checkout`：Git `HEAD` attached 到分支；
- `runtime-release`：Git `HEAD` detached；
- `unavailable`：无法取得完整 Git identity。

业务 `init`、`resolve`、`validate` 和 `render` 使用 `--consumer-mode`，业务健康检查
使用 `doctor --consumer`。consumer mode 对所有任务类别统一要求
`standards_identity_source=git`、`standards_root_role=runtime-release` 和
`standards_dirty=false`：无 Git provenance 返回 `REVISION_UNAVAILABLE`，attached
source checkout 返回 `STANDARDS_RELEASE_REQUIRED`，detached release 内容漂移返回
`STANDARDS_DIRTY`。

consumer CLI 还必须由所选 runtime release 内的 `standards.py` 执行；discovery cache
中的 Loader 只能定位该脚本，不得跨 revision 解析另一 release 的 Catalog/rules。
Resolver 代码根与 `--standards-root` 不同返回 `STANDARDS_RELEASE_REQUIRED`。
`standards.json` 不记录物理 standards root；它只记录 `standards_release` 与可选
`standards_revision`。正常物理路径由 `IDEV_STD_RELEASES_ROOT` 拼接 release 选择；
`INHERE_DEV_STANDARDS_ROOT` 不参与 collection 拼接，只是 exact compatibility/recovery。

非 consumer 的 source mode 仅用于中央规范维护和诊断，保留既有语义：只读任务可在
dirty 时返回 warning，修改型任务仍以 `STANDARDS_DIRTY` fail closed。源码仓 dirty
不会影响位于独立目录的已晋级 runtime release。

只应用 `scope_exclude` 和 Catalog 授权的 `parameter_override` 例外。拒绝绝对路径
或 traversal scope、不支持的类型、未知规则和无效参数。已过期例外对只读工作给出
warning，对修改工作进行阻断。绝不修改中央 Markdown。

依据完整 Catalog 校验工作区例外，避免针对任务过滤模块的例外绕过校验。校验后，
只为已解析 `modules` 中的规则输出 `effective_rules`；其 `source_module` 集合和
`required_rule_files` 不得重新引入所选 Profile 与任务分类已排除的模块。

fingerprint 确定性覆盖版本、revision/dirty 状态、identity source、root role、consumer
mode、Catalog、所选 Profiles/modules、
effective rules、必需 Skill 资源、模板、本地上下文和 workspace manifest。中央状态
dirty 时，只读工作给出 warning；implement、Git、database、deployment、hardware
或 SUPMODE 返回 `STANDARDS_DIRTY`。传入过期 fingerprint 时返回
`SESSION_FINGERPRINT_CHANGED`。

0.6 fingerprint payload 带独立 snapshot contract 标识，并继续只使用逻辑
`plugin/...`、`workspace/...` 文件名。response mode、requested agent 和物理路径不进入
fingerprint；Catalog/content/revision 变化必须改变 fingerprint，同一 snapshot 的三种
投影必须返回相同值。verify 先比较 fingerprint，再比较 scope；scope 不同返回
`SESSION_SCOPE_CHANGED`。provenance、dirty、binding、required resource 和 exception
错误仍保持更具体的既有优先级。

revision provenance 要求包含 Plugin 和其 `.git` object database 的完整 Git
checkout。Resolver 读取 HEAD tree，对照 Git blob digest 校验每个受跟踪 Plugin
文件，检测缺失和额外的受管文件，并从完整比较中推导 Plugin dirty 状态。Windows
CRLF 与已提交 LF 视为相同文本 checkout；不接受其他内容转换。单独的环境变量绝不
提供或覆盖 revision。因此 Docker 必须整体只读挂载 self-contained runtime release
repository 根（包括 `.git`），并选择嵌套 Plugin 根；`.git` 必须是 checkout 内的
真实目录，Git dir/common dir/object database 不得落在 release 外，也不得使用
object alternates。不得把正在开发的 source checkout 或 linked worktree 作为业务
消费根。
无法获得已验证 Git provenance 时，只读工作收到 `REVISION_UNAVAILABLE` warning，
修改工作以该稳定错误码失败。有效 checkout 中的内容漂移仍为 `STANDARDS_DIRTY`，
并阻断修改。

fingerprint 文件条目只使用逻辑名称：Plugin 资源为
`plugin/<relative-path>`，manifest 和本地上下文为
`workspace/<relative-path>`。物理 Windows、host、临时和容器根路径绝不进入
fingerprint payload，因此相同内容和可信 revision 在 host 与 Docker 挂载中得到
相同解析结果。

## Catalog 与路由

`workflow_routes.selectors` 是 required Workflow Skill 选择的唯一机器 seam。Resolver
先产生 canonical tasks 与 matched aliases，再按 Catalog route 声明顺序稳定选择路由和
Skill；源码不得保留平行 task/alias/route map。`diagnose`/`bugfix` 及其 normalization-only alias 不选择额外
Workflow Skill；`runbook` 选择 documentation，只有 `supmode` alias 选择 SUPMODE。SUPMODE route 的
Catalog dependency 显式增加 Doc Workflow implementation-discovery capability；`version-surface` 只选择
Doc Workflow 的同名 capability。
route selector 引用未知 alias、alias 跨 route 重复声明、空 selector、未知 canonical
task 或普通 `implement|execute|implementation` 误选 SUPMODE 均 fail closed。

校验内容包括：全部 Profile 引用、module 文件/namespace、当前 rule ID 唯一性、
scoped legacy alias、必需 Skill 名称，以及 Core 中 `$inhere-*` 路由引用与 Catalog
route group 的双向相等。scoped legacy ID 可以与无关的当前 SR ID 相同；没有其
source scope 时仍有歧义，不得自动改写。

## 规则包

工作区可以 pin 一个外部规则包，只能新增规则模块与 Profile，不能覆盖、排除或修改核心规则、
路由、Gate、Skill 与 exceptions 政策。

- manifest：`rule_pack: {name, release, revision}`；`profiles` 中 `<pack>:<id>` 引用包 Profile，
  前缀必须等于 `rule_pack.name`。包 Profile 的 `extends` 只能是核心 Profile，`modules` 只能是本包模块。
  `rule_pack` 与包 Profile 由 adopt 写入，`init` 不接受 `<pack>:`。
- 位置：包在 `<releases-root>/packs/<name>/<release>`。releases root 取 `IDEV_STD_RELEASES_ROOT`；
  未设置且没有 exact root（`--standards-root`/`INHERE_DEV_STANDARDS_ROOT`）时，按与 `idevstd` 相同的顺序回落：
  配置 `releases_root`（`IDEV_STD_CONFIG` > `$IDEV_STD_HOME/config.json` > 旧 `~/.config/idev-std/config.json`）>
  `$IDEV_STD_HOME/releases` > `~/.idevstd/releases`（内置默认目录存在才生效）。
  `standards.py` 消费 `--releases-root` 时把绝对路径导出到该变量。
- 包仓库：根目录 `rule-pack.json`（`schemas/rule-pack.schema.json`），`rule_namespace` 限
  `SR/GR/JR/FR/PR`，`load_for` 不含 `baseline`/`all`；每个模块至少一条规则，包内与核心的当前规则 ID
  都不得重复（带 scope 的 legacy alias 可以重合）；包内文件不得含 `$inhere-*` 路由提及或 payload 段落标记。
- 身份：与 runtime 同级——包必须是自身仓库根、HEAD 等于 pin revision；consumer 或修改任务要求干净；
  consumer 还要求 detached、self-contained。非 consumer 只读任务的 dirty 只告警。
- 交付：包模块排在核心模块之后，命名 `pack:<name>/<module>`；资源 kind `pack_rule`、路径
  `pack/<name>/references/...`；fingerprint 文件键 `pack/<name>/...`，并含包身份；full 响应增
  `rule_pack` 与 `pack_rule_files`。semantic payload 在第一个包规则前插入 `pack_notice`
  伪资源，说明与核心规则冲突时以核心为准；它与 overlay 一样进入 delta 和 delivery_id。
- trusted 模式不支持规则包：manifest 含 `rule_pack`/`<pack>:`，或 Resolver 输出含包，均返回
  `TRUSTED_RULE_PACK_UNSUPPORTED`。
- 发布前用目标核心版本校验：`standards.py validate --rule-pack <dir> --consumer-mode`。

## 受管渲染与审计

只向已解析工作区内的显式路径渲染。已有输出必须以
`<!-- GENERATED FILE: DO NOT EDIT -->` 开头，否则返回
`RENDER_TARGET_UNMANAGED`。只对确定性内容计算 hash，并通过同目录临时文件替换。

audit 只读；不跟随指向显式根目录外的 symlink；不打印文件内容；只报告显式根内的
legacy rule files 和旧 AGENTS/CLAUDE references。历史规则迁移已经完成，迁移 source、
snapshot、approval ledger 和 sibling repository 扫描不再属于 Loader 或 project validator
的运行时合同；历史证据由 Git 保存。

## 稳定错误码

v1 稳定集合包括 `STANDARDS_ROOT_MISSING`、`STANDARDS_RELEASES_ROOT_MISSING`、
`STANDARDS_RELEASE_PIN_REQUIRED`、`STANDARDS_SELECTION_CONFLICT`、
`STANDARDS_RUNTIME_NOT_FOUND`、`STANDARDS_RUNTIME_PATH_UNSAFE`、
`STANDARDS_RUNTIME_VERSION_MISMATCH`、`STANDARDS_ENTRYPOINT_MISMATCH`、
`STANDARDS_DISPATCH_LOOP`、`CATALOG_INVALID`、
`PROFILE_INVALID`、`PROFILE_CYCLE`、`WORKSPACE_MANIFEST_INVALID`、
`WORKSPACE_NOT_BOUND`、`WORKSPACE_BINDING_BROKEN`、`WORKSPACE_PROBE_OUTPUT_INVALID`、
`REQUIRED_RULE_FILE_MISSING`、`REQUIRED_SKILL_MISSING`、
`WORKFLOW_ROUTE_MISMATCH`、`EXCEPTION_NOT_APPLICABLE`、`STANDARDS_DIRTY`、
`STANDARDS_RELEASE_REQUIRED`、
`SESSION_FINGERPRINT_CHANGED`、`SESSION_SCOPE_CHANGED`、
`SESSION_VERIFICATION_INVALID`、`TASK_CLASS_UNSAFE_UNKNOWN`、
`AMBIGUOUS_LEGACY_RULE_ID`、
`UNSAFE_PATH`、`RENDER_TARGET_UNMANAGED`、`REVISION_UNAVAILABLE`、
`CONTEXT_DELIVERY_INVALID`、`CONTEXT_DELIVERY_IO_ERROR`。

规则包错误码与唯一恢复动作：`RULE_PACK_MISSING`——把已发布的包放到
`<releases-root>/packs/<name>/<release>`（包发布需单独授权）；`RULE_PACK_IDENTITY_MISMATCH`——
把包目录恢复为已发布的 revision；`RULE_PACK_INVALID`——按 `validate --rule-pack` 输出修包并发布新版本。
`RULE_PACK_CORE_TOO_OLD`——包的可选 `core_min`（`x.y.z`）高于所用核心版本，改用不低于 `core_min` 的核心
（`validate --rule-pack` 与 promotion `--pack` 同样以此码失败）。不含该字段的旧核心其 schema 拒绝未知字段，
带 `core_min` 的包只能由支持该字段的核心验证与加载。

本地规则：manifest 可选字段 `local_rules`（工作区相对路径数组，校验同 `local_context`）。文件只能定义 `LR` 编号的规则，
`LR` 编号在核心与规则包文件中保留；编号不符、重号、检查块（`` ```json idevstd-check ``）非法时报 `LOCAL_RULES_INVALID`，
唯一恢复动作是按报错中的文件与编号修正该规则文件。输出新增可选 `local_rule_files`，资源类型 `local_rule`（语义投递前附 `local_notice`）。
