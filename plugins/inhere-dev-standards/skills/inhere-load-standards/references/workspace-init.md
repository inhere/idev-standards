# 工作区初始化

仅在用户明确要求 `init` 或绑定新工作区时读取本文件。必须使用本机干净 runtime（`~/.idevstd/runtime/` 或 `IDEV_STD_RUNTIME_ROOT`）内的 Resolver；开发中的 source checkout 不能作为 revision 真源。

`init` 默认只输出 preview。检查 workspace 为已存在绝对目录、Profile/Agent 选择、`actions`、runtime revision 和冲突后，只有获得应用授权才加 `--yes`：

```text
idevstd init --profile <profile> --workspace <workspace> --agent universal --agent claude
idevstd init --profile <profile> --workspace <workspace> --agent universal --agent claude --yes
```

新 `standards.json` 不记录 `standards_release` / `standards_revision`，`rule_pack` 写包名字符串；旧版带 pin 字段或对象型 `rule_pack` 的 manifest 读取时忽略 pin 并零修改兼容。

应用只创建 `standards.json`、缺失的 `workspace.md`，并只更新 `AGENTS.md`/`CLAUDE.md` 中唯一且完整的 IDEV-STD managed block。已有 manifest 与请求不一致、managed marker 残缺或重复、目标越界/reparse、runtime 不可验证、dirty 或并发内容变化都必须 fail closed。命令不修改 `~/.idevstd/runtime/`、不执行 Git、不删除旧规则文件；preview 不得写工作区。

## idevstd 编排命令

使用者与 Agent 优先用 `idevstd` 的编排命令而不是手写 Resolver 调用：`idevstd init --profile <profile>`（新工作区，可用 `<pack>:<profile>`）、`idevstd pack use <pack>:<profile>`（已绑定工作区加规则包或换 Profile，只改写 `standards.json` 的 `rule_pack` 与 `profiles`）、`idevstd pack update [name]`（更新规则包）、`idevstd setup`（每台机器一次）、`idevstd update`（更新核心、规则包与全部 Agent Skills）、`idevstd check`（只读自检）。它们只编排，身份仍由唯一 runtime 的 Resolver 校验。

Agent 执行这些写入类命令的规则：

1. 先**不带** `--yes` 运行，读取 stderr 的摘要（Profile、规则包、将写入的文件、规则差异）和 stdout 的 preview JSON；非交互时该次运行只预览，退出码 0，输出的 `next` 是带 `--yes` 的同一命令。
2. 把摘要交给用户确认；只有用户明确同意后才运行带 `--yes` 的同一命令。不要在没有确认的情况下直接加 `--yes`，也不要手改 `standards.json` 或托管块绕过 preview。
3. 出错时只执行错误 JSON 里 `next` 给出的唯一恢复命令，并停止同类重试；缺核心或规则包的恢复统一是 `idevstd update`（规则包用 `idevstd pack update [name]`），容器里发现目录不可写时报 `IDEV_STD_HOST_EXECUTION_REQUIRED`，把 `next` 交给用户在主机执行。

规则包的 `rule-pack.json` 可声明 `core_min`；低于它时报 `RULE_PACK_CORE_TOO_OLD`，`next` 为 `idevstd update`。

## 项目索引

`init` 新建的 `workspace.md` 带“项目索引”章节。apply 后（或已有 `workspace.md` 缺少该章节、子仓库增减时），列出工作区下的子 Git 仓库（含 `.git` 的目录，不深入仓库内部），按所在目录分组写入“项目索引”，每项一句从该仓库 README 或描述得来的简短说明，例如：

```markdown
## 项目索引

- `inhere-tools/`
  - `eget` 从 GitHub 等定位并下载解压预编译二进制
```

只记录事实，不复制规范；工作区根本身是仓库时注明。写入 `workspace.md` 属于工作区内容改动，按该工作区的授权与提交纪律处理。
