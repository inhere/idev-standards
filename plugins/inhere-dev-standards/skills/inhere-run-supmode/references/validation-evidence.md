# Validation Evidence 合同

验证分为 `task-local | stage | full`。receipt 默认不可复用；只有 tier、全部 input hashes、environment、tool、provider freshness 和 trust domain exact-match，且原结果为 PASS，才能复用。这里的 input hashes 与 cache key 只属于 validation cache/trust 例外，不是 plan、review、progress 或 completion identity。

external、非确定或 freshness 不可证明的输入默认重新验证。完成报告引用 plan candidate、run ID 和 validation record identity；JSON record 是 verdict 真源，Markdown从同一 record/template 渲染，不声明通用 canonical artifact hash。

commit、tag、release、activation、Plugin/shim、Process/conversation pickup、业务工作区与 push 分别报告，不得由 source complete 推导。

## 完成前黑盒核对（Verification Before Completion）

任何 task 或阶段标记完成前，必须基于本轮改动后刚运行的真实命令与输出作证（含失败修复后的复跑）。禁止仅凭记忆、推理或修改前的历史结果宣称“已完成/已通过”；缺少本轮命令与输出时不得标记完成。
