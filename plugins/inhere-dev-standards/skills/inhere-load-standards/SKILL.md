---
name: inhere-load-standards
description: 强制：工作区可见 standards.json 时，本 Skill 须在回答或改动前先完成一次加载（本机离线只读取数除外），不论调用方是否安装 Plugin。解析或校验中央规范、Profile、本地上下文、例外、Workflow Skill 与会话指纹；也用于 IDEV-STD/init/probe/doctor 与 Loader 诊断；Inhere 路径本身不触发严格解析。
---

# 加载 Inhere 开发规范

人类可读别名 IDEV-STD=`inhere-dev-standards`；discovery cache=Locator；pin=clean self-contained `runtime-release`；Codex/Kimi/Pi=`universal`；Claude=`claude`。

## 强制首次加载

免加载：本机离线、不涉秘密的只读命令或读文件；需分析/建议/判断、涉秘密/远程或改动前须加载；trusted 不适用。

1. 直接运行 `idevstd load --delivery semantic --agent <universal|claude> --consumer-mode --thinking-mode rigorous --accept-delta --task <class>`（可重复；改动前加 `--mutating`），receipt `binding_status` 即绑定结论（probe 仅 init/诊断/supmode）；缺二进制则运行 managed Locator；各最多一次，`--help` 只用于参数报错；未绑定交付基线并标注，broken 或 strict 错误即停。
2. task 取最少：讨论/问答 `explain`；按实际工作选 `diagnose`/`bugfix`/`implement`/`test`/`git`；只有写设计/计划/评审文档才选 `design`/`plan`/`review`；拒绝自然语言 task 和伪装只读的 mutation。
3. Locator 与 Loader 锁定同一 release，正常 load 不传 `--standards-root`；selection、provenance 或 hash 不一致即停。
4. 只读 receipt `payload_path` 并核对 hash，不读 machine manifest；保存 `delivery_id` 与 fingerprint/digest，同会话换 task 时传 `--resident-delivery-id`；partial 或 mismatch 不保存 identity。
5. 只投影 ≤6行摘要（binding/runtime/Profile/task/state/count/`hash=VERIFIED`）；首个稳定错误即停同类重试，只给一个恢复动作，冗长输出写 `tmp/idev-std/`。

## 强制 session reference Gate

初始或阶段 mutation、task/mode 变化、resident hint、Context Miss 前读取同 release 的[Session 复用合同](references/session-reuse.md)；缺失或 hash/provenance 不匹配即停。

## 按需参考

按当前请求判断是否需要下列参考，不需要不读。

- Resolver/schema/response/error：[Resolver 合同](references/resolver-contract.md)
- `init`/binding/写入（先预览，确认后 `--yes`）：[工作区初始化](references/workspace-init.md)
- shim 管理：[Skill Shims](references/skill-shims.md)
- runtime root、`doctor --consumer`、Docker：[Runtime Consumer](references/runtime-consumer.md)
- runtime 分层诊断：[Runtime Pickup](references/runtime-pickup.md)
- Claude tracked `trusted_launcher.py`：[Trusted Launcher 合同](references/trusted-launcher-contract.md)

按需 reference 缺失即停；`STANDARDS_RELEASE_REQUIRED` 等错误 fail closed；Trusted 仅认 verify_trusted_launcher_evidence.py 成功，禁止静默回退；不晋级、安装、改 Git 或扩权。

提交前运行 `idevstd lint --staged`（装了 hook 时自动运行），Agent 不得使用 `--no-verify` 跳过。
