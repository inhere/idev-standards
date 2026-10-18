# SUPMODE Gate

## 触发 Gate

仅当用户当前请求明确要求实施、执行、跑完计划、启动 SUPMODE 或进入监督执行时，才将 `current_explicit_execution_request` 设为 true。计划存在、已批准、被评审、被总结或历史执行请求都不能满足此 Gate。

## 计划 Gate

必须有具名、可读的实施计划，以及该计划 revision 的明确人工计划批准证据。确认范围、任务顺序、文件、验证、完成标准、回滚和人工计划 Gate 均可执行。仍有重大设计决策未确认时停止。

## 前置检查 Gate

preflight 的 PASS 和 validator 退出码必须来自真实校验，禁止预填成功。未知的上下文使用率应明确标为
unknown；不编造百分比，记录工具未提供度量及简短恢复点，不能仅因无度量阻断普通执行。

若计划声明 Preparation，必须先有当前明确 preparation request，并按 [preparation.md](preparation.md) 完成 action registry/authority exact-cover、Manifest、Readiness 和 freshness。随后仍需新的当前 execution request；preflight不得在缺项时补做 Preparation。

创建并验证 `plan-checking.md`。检查规范指纹、仓库状态、依赖、环境、访问权限、外部服务、适用的 DB/MQ/硬件前置条件和全部 fail-closed 条件后，必须得到 `Outcome: PASS`。warning 只有在明确归类为非阻断且给出理由时才可接受。所有严重阻断必须已解决，或有明确批准的安全暂避方案，才能判 PASS；否则在实施前停止。

所有 singleton 字段（含中英文 alias）在同一产物中必须恰好出现一次；重复相同值或矛盾值都 fail closed。授权账本中每个 canonical action 也必须恰好出现一次，行顺序不影响判定，但任何正序、反序或冲突重复都拒绝。

`Severe blocker status` 为 `resolved` 或 `approved-safe-workaround` 时，`Blocking issues` 必须只包含一个或多个 ``json blocker-record`` 结构化块，不接受“已批准”“已解决”等自由文本。每条记录必须包含 `blocker_id`、匹配状态的 `disposition`、`resolution_or_workaround`，以及且仅有一个 `rationale`/`why_safe`。`resolved` 还必须包含 `resolution_evidence`；`approved-safe-workaround` 必须包含 `why_safe`、`approved_by`，以及且仅有一个 `approval_evidence`/`reference`。

在 plan-checking 中记录当前上下文使用率。超过 40% 时，应建议先 clear 上下文并从已记录的恢复材料继续，再进入连续 SUPMODE 执行。该建议不构成忽略任何其他 Gate 的许可。

```json semantic-contract
{"contract_id":"SR1430.2","context_gate":{"action":"recommend-clear-before-continuous-execution","operator":">","percent":40},"preflight":{"artifact":"plan-checking.md","authority_action_cardinality":"exactly-once","required_outcome":"PASS","severe_blocker_policy":{"approved-safe-workaround":{"required":["blocker_id","disposition","resolution_or_workaround","why_safe","approved_by"],"required_one_of":["approval_evidence","reference"]},"resolved":{"required":["blocker_id","disposition","resolution_or_workaround","resolution_evidence"],"required_one_of":["rationale","why_safe"]}},"singleton_cardinality":"exactly-once-across-aliases"},"role":"skill-detail","supmode_entry":{"allowed_only_after_preflight_pass":true}}
```

## 阶段 Gate

每个阶段前后都重新解析规范并比较会话指纹。计划规定的验证和可观察完成标准必须通过。遇到 `SESSION_FINGERPRINT_CHANGED`、范围漂移、重大设计冲突或缺少授权时停止。

## 完成 Gate

所有计划阶段和强制质量 Gate 必须通过，跟踪状态必须符合事实，剩余工作/阻断必须明确。即使其他实施工作已完成，提交、推送、部署、迁移、外部动作和硬件操作仍分别需要独立授权。
