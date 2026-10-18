# Runtime Pickup 只读诊断

Runtime pickup 分层报告 source、tag、formal runtime release、persisted `IDEV_STD_RELEASES_ROOT`、Plugin cache、Universal shim、current Process root、conversation inventory 与 Resolver identity。每层独立给出 `MATCH | MISMATCH | UNVERIFIED | NOT_APPLICABLE`、evidence、freshness 和 stable reason。额外 lifecycle 表再独立记录 canonical migration、Plugin/shim refresh、business workspace adoption 与 push；不得把这些状态塞进 v1 layer 或互相推导。

adapter registry决定 required layers；required mismatch使 overall MISMATCH，required unverified使 overall UNVERIFIED。`NOT_APPLICABLE` 只允许 registry明确排除的层。source、tag、runtime、User env、Process、Plugin、shim、Resolver、conversation 和业务 adoption 均是独立事实：上游 release 或 User env MATCH 不推导 Process/conversation pickup，子进程也不能证明父 Agent Process已采用。

诊断只返回 restart disposition，不执行 switch、refresh、restart 或 conversation reopen。首次启用 collection 模式通常需要 Plugin/shim refresh 与 fresh Process；之后普通 workspace pin 变化只需下一次 `load`，但已加载 conversation/context 不会自动重载。foundation 未验证时，即使下游看似需要 restart，也先返回 `VERIFY_FOUNDATION_FIRST`。
