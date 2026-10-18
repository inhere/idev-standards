---
name: inhere-create-handoff
description: 为 Inhere 工作创建简洁、可恢复且已脱敏的会话交接；已绑定工作区加载完整 IDEV-STD，未绑定工作区仅在用户明确请求且能安全确定目标时使用受限 standalone。按工作区 tracker 选择 gofer memory 或 Beads memory，均不可用时回退到工作区 tmp/handoff 下的时间戳 Markdown 文件；不得把交接当作新的规范源，也不得仅凭交接开始、恢复或授权实施。
---

# 创建 Inhere 会话交接

只保存让新会话能够安全恢复所必需的状态。

## 加载策略

先使用 `$inhere-load-standards` 执行 `probe`。`BOUND` 时以 `handoff` 任务严格
解析并读取返回的本地上下文；`BROKEN_BINDING` 时停止。`UNBOUND` 时仅在用户明确
请求 handoff 时进入受限 standalone，必须使用用户显式指定的工作区根/目标或当前
Git 根，不生成伪 fingerprint，并在产物中披露 `standards_binding: UNBOUND`；无法
安全确定目标时停止写入。然后完整阅读[交接目标策略](references/destination-policy.md)和
[脱敏检查清单](references/redaction-checklist.md)。缺失必需策略时必须 fail closed。

## 只选择一个目标

1. 如果工作区有 `.gofer/tracker/` 且 `gofer memory` 可用，使用 `gofer-memory` 模板，
   通过 `gofer memory set` 保存简洁的恢复记录。
2. 否则，如果工作区使用 Beads 且 `bd remember` 可用，使用 `beads-memory` 模板，
   通过 Beads 保存简洁的恢复记录。
3. 两者都不可用时使用 `handoff-file` 模板，在适用的工作区/项目根目录下写入
   `tmp/handoff/YYYYMMDD-HHmmss.md`。
4. 除非用户明确要求两个目标都写，否则不得同时写入两处。
5. 交接正文不替代项目事实库；项目特有关键事实按 SR1212 写项目目录 `MEMORY.md`，任务状态留在工作区的 issue tracker（gofer tracker 或 Beads）。
   不写 Agent 全局 memory 存储，不把交接当作规范或批准来源。

## 捕获可恢复状态

包含目标、权威 plan/design 链接、当前状态、已完成工作、下一项精确操作、
blocker/decision、仓库/任务状态、可用时适用的规范 fingerprint，以及必要的证据
链接。链接较长的产物，不要复制全文。明确区分已验证的当前状态与记忆中的或未验证的声明。

不得使用交接来声称工作完成、触发 SUPMODE、恢复执行、创建后续工作，或扩大
commit/push/deploy 权限。恢复后的会话必须重新读取当前规则并验证实际状态。

## 脱敏与校验

移除凭据、access/refresh token、cookie、私钥、签名 URL 查询参数、个人数据和
不必要的内部标识。只保留安全的逻辑资源路径，并把秘密替换为 `[REDACTED]`。

校验已渲染的文件，或 gofer/Beads memory 内容的临时渲染：

```text
python scripts/validate_handoff.py <handoff-path>
```

持久化前解决全部 finding。然后返回简短的恢复提示，说明保存目标和下个会话的
第一项安全操作；不得回显已脱敏的值。
