# Session 复用合同

本合同只管理当前上下文的 semantic delivery 驻留提示，不是规则真源；交付必须来自 canonical Loader
所在的本机唯一 clean runtime（`~/.idevstd/runtime/` 或 `IDEV_STD_RUNTIME_ROOT`）。

## 阶段复核

每个 mutating stage 前，以保存值调用 `resolve --response verify --expected-fingerprint <value>
--expected-scope-digest <value>`，并带与 load 相同的 `--workspace`、`--task`、`--mutating`、`--agent`、
`--consumer-mode`（缺一项会算出不同指纹，误报 `SESSION_FINGERPRINT_CHANGED`）。provenance、dirty、resource 错误或指纹/scope变化均停止；
`inputs_unchanged=true`不证明模型正文驻留。

## Semantic delivery 复用

基线交付内联返回、不落盘、不产生 delivery 标识，因此从不参与 resident 复用；旧格式 hint 忽略并降级 `FULL`，不报错。

首次或 Context Miss 调用 `load --delivery semantic` 时不传 hint，要求`FULL`；完整读取 receipt
`payload_path` 指向的单一 payload 文件并核对`payload_sha256`，禁止读取machine manifest。全部成功
读取后，才把`delivery_id`保存为同会话`resident_delivery_id`。

task、thinking mode或mutating变化时重新load；仅能证明旧交付全部驻留时传resident hint：资源集合
完全相同为`REUSED`且0 bytes；resident过期(`STALE`)或缺失/损坏(`UNAVAILABLE`)一律`FULL`并重新完整
读取新payload。partial read、hash mismatch或中断均不得保存/继续传该identity。

调用方传`--accept-delta`时，同域、同thinking mode的过期resident返回`DELTA`：payload_path指向
`delta-<base>.md`，首两行`base:`/`target:`，随后有效资源清单——`=`沿用已读正文，`+`为新增或变化
且正文随后给出，`-`的旧正文作废。核对`base`等于保存的resident，完整读取并核对hash后保存新
`delivery_id`；任一失败则新旧identity均作废，下次不传hint。未传该参数时不返回`DELTA`。

resident只存在当前上下文；会话产物不得作为规则真源写入 issue tracker（gofer tracker 或 Beads）、handoff、Plugin cache或跨Agent消息。

## Context Miss

新会话、handoff/摘要恢复、上下文压缩、仅持有verify receipt、模型自报、无法证明完整payload或delta已读或人工
要求重载，均为Context Miss：不传`resident_delivery_id`，重新FULL并完整读取；不得从持久记录恢复
已读信任。
