# 工作区初始化

仅在用户明确要求 `init` 或绑定新工作区时读取本文件。必须使用 clean、detached、self-contained runtime release 内的 Resolver；安装缓存或 source checkout 不能作为 revision 真源。

`init` 默认只输出 preview。collection 入口先由 Locator 产生独立 `runtime-selection/v1` JSON，再调用目标 release 自己的 `init` 产生独立 init preview；不得把两份 JSON 合并成跨 revision 包装。检查 workspace 为已存在绝对目录、Profile/Agent 选择、`actions`、selected release/revision/source/Adapter version 和冲突后，只有获得应用授权才增加 `--apply`：

```text
python <bootstrap-resolver> init --workspace <workspace> --profile <profile> --agent universal --agent claude --pin-current-revision --consumer-mode --releases-root <collection-root>
python <bootstrap-resolver> init --workspace <workspace> --profile <profile> --agent universal --agent claude --pin-current-revision --consumer-mode --releases-root <collection-root> --expected-revision <preview-git-head> --apply
```

Pin 语义：`--pin-current-revision` 同时写入人类可读的 `standards_release`（当前 Plugin 版本号）和精确的 `standards_revision`；`--pin-release` 只写版本号 pin，release 版本变化即要求重新确认，同版本的新 runtime checkout 不阻断。两种 pin 不匹配都返回带版本号与 revision 的 `SESSION_FINGERPRINT_CHANGED`。

apply 必须携带 preview 的 `--expected-revision`；Locator 在启动目标进程和组装/写入任何 workspace payload 前重新比较 target Git HEAD。缺失、malformed 或 mismatch 返回稳定错误、`actions=[]` 且 workspace 相关文件字节不变。应用只创建 `standards.json`、缺失的 `workspace.md`，并只更新 `AGENTS.md`/`CLAUDE.md` 中唯一且完整的 IDEV-STD managed block。已有 manifest 与请求不一致、managed marker 残缺或重复、目标越界/reparse、中央 revision 不可验证、release dirty 或并发内容变化都必须 fail closed。命令不安装 Plugin、不执行 Git、不删除旧规则文件；preview 不得写工作区。

## idevstd 编排命令

使用者与 Agent 优先用 `idevstd` 的编排命令而不是手写上面的 Resolver 调用：`idevstd init --profile <profile>`（新工作区，可用 `<pack>:<profile>`）、`idevstd pack use <pack>:<profile>`（已绑定工作区加规则包或换 Profile）、`idevstd pack update`（升级规则包）、`idevstd upgrade`（升级核心 pin）、`idevstd sync`（按 pin 装齐核心与规则包）、`idevstd setup`（每台机器一次）。它们只编排，身份仍由目标 release 的 Locator 与 Resolver 校验，且都要求目标是 clean、detached、自包含的 runtime release。

Agent 执行这些写入类命令的规则：

1. 先**不带** `--yes` 运行，读取 stderr 的摘要（核心版本变化、Profile、规则包、将写入的文件、规则差异）和 stdout 的 preview JSON；非交互时该次运行只预览，退出码 0，输出的 `next` 是带 `--yes` 的同一命令。
2. 把摘要交给用户确认；只有用户明确同意后才运行带 `--yes` 的同一命令。不要在没有确认的情况下直接加 `--yes`，也不要手改 `standards.json` 或托管块绕过 preview。
3. 出错时只执行错误 JSON 里 `next` 给出的唯一恢复命令，并停止同类重试；缺核心或规则包的恢复统一是 `idevstd sync`，容器里发现 releases 目录不可写时报 `IDEV_STD_HOST_EXECUTION_REQUIRED`，把 `next` 交给用户在主机执行。

规则包的 `rule-pack.json` 可声明 `core_min`，仅具备 `pin` 能力的核心能验证和加载带 `core_min` 的包；低于它时报 `RULE_PACK_CORE_TOO_OLD`，`next` 为 `idevstd upgrade`。工作区 pin 的核心不具备 `pin` 能力时，`pack use`/`pack update` 会改用已安装中具备 `pin` 能力的最高核心（必要时离线安装内嵌核心），摘要里会写明核心升级。

## 项目索引

`init` 新建的 `workspace.md` 带“项目索引”章节。apply 后（或已有 `workspace.md` 缺少该章节、子仓库增减时），列出工作区下的子 Git 仓库（含 `.git` 的目录，不深入仓库内部），按所在目录分组写入“项目索引”，每项一句从该仓库 README 或描述得来的简短说明，例如：

```markdown
## 项目索引

- `inhere-tools/`
  - `eget` 从 GitHub 等定位并下载解压预编译二进制
```

只记录事实，不复制规范；工作区根本身是仓库时注明。写入 `workspace.md` 属于工作区内容改动，按该工作区的授权与提交纪律处理。
