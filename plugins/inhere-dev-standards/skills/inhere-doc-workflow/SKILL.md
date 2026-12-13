---
name: inhere-doc-workflow
description: 按规定的路由、命名、结构、拆分、修订记录和人工计划 Gate，创建或修订 Inhere 设计文档、实施计划、评审报告和操作 runbook；支持以 RRLoop（Revision + Review Loop）快捷称呼既有 review candidate loop。用于生成或修改 design、plan、review 或 runbook；已绑定工作区加载完整 IDEV-STD，未绑定工作区仅在用户明确请求时使用受限 standalone；不得用于普通代码修改、一般解释、handoff 或参考笔记编写。
---

# Inhere 文档工作流

创建四类受治理文档之一，同时避免把模板变成第二规范源。

## 加载上下文

1. 起草前使用 `$inhere-load-standards` 执行 `probe`。
2. `BOUND` 时针对任务类别运行严格 Resolver，并完整读取返回的每个规则文件和
   本地上下文文件；`BROKEN_BINDING` 时停止。
3. `UNBOUND` 时仅在用户明确请求本 Skill 或文档工作流时进入受限 standalone：
   明确披露 `standards_binding: UNBOUND`，不得声称中央规则 Gate PASS；使用显式
   目标路径或当前项目自身 `AGENTS.md`/`CLAUDE.md` 确定归属；无法确定写入目标时
   停止写入；不推断中央 Profile、例外或 fingerprint。
4. 完整读取 [document-routing.md](references/document-routing.md)。
5. 读取 [resource-routing.json](resource-routing.json)，并按 canonical task、explicit alias、文档类型和
   thinking mode exact-map 选择资源；该 JSON 是 control plane，不作为语义正文交付。
6. 判断是否需要 design/plan 文档或能否开始实施时，完整读取 [gates.md](references/gates.md)。
7. 完整读取且仅读取一个类型合同：
   - design: [design-contract.md](references/design-contract.md)
   - plan: [plan-contract.md](references/plan-contract.md)
   - review: [review-contract.md](references/review-contract.md)
   - runbook: [runbook-contract.md](references/runbook-contract.md)
8. 按 routing v2 仅读取被选择的 planning capability：严谨核心、发散设计、candidate loop、plan
   closure、implementation discovery 或 version surface。普通严谨 design 不加载后四类低频正文；
   plan、实施/修复、SUPMODE 和 version-surface 拒绝 `EXPLORATORY`。
9. 任何必需文件或路由 Skill 缺失/无效时停止。不得根据简短 Core 路由 stub 自行重建。

## 路由与选择

写入前确定文档类型、所有权范围、Git 根、目标目录和文件名。影响至少两个项目的内容路由到工作区级 `docs/`；仅服务一个项目的内容路由到该项目的 `docs/`。无法确定时优先放项目级目录。将 `docs/refer/` 视为不可信参考材料，而非事实源。

从 [templates.json](templates.json) 选择匹配文档类型的恰好一个模板；无文档类型的 SUPMODE 或
version-surface route 不选择模板。将资源复制到路由后的目标位置，替换 `{{name}}` 占位符并删除
可选空章节。不得把工作流模板放在 Plugin 根，也不得把公司特定事实复制进模板。

## 起草与拆分

保留现有用户文本和无关 dirty 改动。新文档使用所选模板；现有文档保留已建立的有效结构，并补充合同要求的字段。

设计思考或设计审核前，先通过规划可靠性 Interface 输出公开的思考模式、核心目标、scope freeze、
review budget 和停止条件；默认 `RIGOROUS`，只有中央规则允许的开放型请求才能选择
`EXPLORATORY`。实施计划的编写和审核强制 `RIGOROUS`。该声明不包含隐藏推理。

为 design 和 plan 文档维护修订记录，但仅在文档语义变化时递增版本。目标、范围、决策、流程、约束、
验收或其他会改变理解/执行结果的内容属于语义变化；纯 identity、provenance、状态或格式元数据纠正
不递增版本、不启动新的 review round，沿用原版本并在 Git/进度记录中留痕。一次修改同时包含两者时，
版本只因语义变化递增，摘要只写语义变化。按路由合同，功能级 design/plan 使用带日期名称，项目级文档使用稳定名称。
design 或 plan 超过 1200 行，或作为单文件无法安全执行时，创建目录并使用 `split-index.md` 建立简短索引；索引与子文档必须保留双向链接。
选择：一份计划、多卷任务（只有主计划带修订号与批准）用 `plan-part` 模板，主计划任务写 `- 任务包:` 链接；各子文档本身是完整 plan/design 时用 `split-index`。

## 执行 Gate

- design 用于确立决策，不授权规划或实施。
- plan 在需要时消费已批准的 design，但不授权实施。
- review 报告证据和结论；除非另有授权，不修复发现。
- runbook 描述操作；起草 runbook 不授权执行这些操作。
- 在每个必需人工计划 Gate 停止。明确记录批准证据，不得从文档存在或既往评审推断批准。

## 验证

设计/计划从对应官方模板生成，保留第一行 template_id/template_version；状态使用 `Draft 0.1`，不加 v。
提交前 validator 共享 Git candidate 的身份解析，同时报告可独立发现的静态错误。结构通过不等于任务可执行：
每个任务还需具体动作、owner、依赖和可观察验收，不能复制 design 正文拼接章节冒充计划。
有本地提交授权时，先验证并精确提交文档，再从选定 runtime 生成 candidate：

```text
idevstd script git_candidate_revision --git-root <absolute-repo> --subject-path <relative-document> --kind plan
```

没有 `idevstd` 时回退为直接运行 `python <plugin-root>/scripts/git_candidate_revision.py`（参数相同）。

在工作区 manifest 声明了 `path_placeholders` 的目录内，输出的 `git_root` 为 `<WP>/...` 形式（`--git-root` 也可写占位符）；其他位置输出绝对路径。

使用输出的 candidate 四字段，不手填 hash，不为无语义变化的身份修正升级版本或重复索取批准（SR1412）。
approval evidence 仍来自用户，命令成功不产生批准。历史无版本文档继续走原有只读兼容证明。

对生成文件运行随附 validator：

```text
idevstd script validate_document --kind <design|plan|review|runbook> <document-path>
```

没有 `idevstd` 时回退为直接运行 `python <plugin-root>/skills/inhere-doc-workflow/scripts/validate_document.py`（参数相同）。

拆分文档使用 `--kind split-index` 验证索引（分卷计划用 `--kind plan` 验证主计划、`--kind plan-part` 验证子计划），并按类型验证每个子文档。解决所有报告错误后才能称文档完成。报告路由路径、所选合同/模板版本、验证结果，以及仍待处理的人工计划 Gate。

提交前运行 `idevstd lint --staged`（装了 hook 时自动运行），Agent 不得使用 `--no-verify` 跳过。
