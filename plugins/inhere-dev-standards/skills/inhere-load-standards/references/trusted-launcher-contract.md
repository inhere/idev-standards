# Trusted Launcher 合同

## 入口

`trusted_launcher` 是 Claude 非交互入口。固定 Bootstrap Adapter 必须先按 collection pin/exact compatibility 选择目标 release；若目标不是 outer Adapter 所在 release，立即 dispatch 目标 release 自己的 `trusted_launcher.py`。只有目标 launcher 才能在 Claude 进程外调用同一 revision 的唯一 Resolver、读取封闭资源并构造 content-bound bundle。Claude 必须使用 safe mode、严格 MCP 和空工具面，只消费内联 bundle。

`idevstd trusted --workspace <ws> -- <launcher args>` 是等价入口：二进制只 exec 所选 release 的固定 Bootstrap Adapter `exec-trusted`，不读取 bundle、不创建 evidence；二进制缺失时直接运行该 Adapter。`autonomous_resolver` 继续用于交互入口。两种入口必须由调用方显式选择；trusted 失败后禁止静默回退 autonomous。
普通 prompt、手工 JSON 或模型自报 `entry_mode` 都不是 trusted attestation，缺少完整证据链必须返回 `TRUSTED_LAUNCH_ATTESTATION_MISSING`。

## 信任边界

- selection、目标 entry origin、dispatch loop 和 same-revision Gate 必须发生在读取 compatibility、创建 evidence 目录或构造 bundle 之前；失败时零 evidence。
- POSIX 使用进程替换，Windows 等待目标子进程；两者都原样透传目标 stdout、stderr 和 exit code，不包装为 outer PASS。
- 模型不得通过 Bash、Read、Write、MCP、Hook、Plugin 或项目配置摄入 bundle 外业务内容。
- bundle reader 不接受嵌套 Git 仓路径，不扫描目录，不跟随 symlink/reparse point。
- 受信 Claude CLI 为认证、模型 API、缓存和受控证据产生必要 host I/O 不属于模型工具面。
- init 事件的 `tools`、`mcp_servers` 必须为空；`plugins` 必须为空，或只含兼容策略 `claude_cli.builtin_plugins.<CLI 版本>` 逐名列出的 Claude Code 内置插件（`path=builtin`、`source=<name>@builtin`，无其他字段）。safe mode 不关闭内置插件；未列出的版本、名称或来源一律 `TRUSTED_CLAUDE_TOOL_SURFACE_NONEMPTY`。launcher 与 verifier 执行同一规则。
- 本合同不是恶意或受损进程的 OS 沙箱，也不声明全 host 零 I/O。

## 固定启动参数

```text
claude --print --verbose --no-session-persistence --safe-mode --strict-mcp-config --permission-mode dontAsk --output-format stream-json --input-format text --tools ""   < stdin: <bundle-prompt>
```

bundle prompt 不进 argv，而是以 `prompt.encode("utf-8")` 的确切字节经二进制管道写入 Claude stdin 后关闭（不做文本模式换行转换），仍作为同一条内联 user 消息；argv 只含上述固定参数，不受 Windows 命令行长度限制。prompt 上限为 `MAX_STDIN_UTF16`。写入失败返回 `TRUSTED_STDIN_WRITE_FAILED`。不指定模型，不配置 allow/disallow tools，不注入 MCP，不使用 permission bypass。正式模式禁止 debug。

## 稳定错误码

- `TRUSTED_INPUT_INVALID`
- `TRUSTED_STDIN_WRITE_FAILED`
- `TRUSTED_INPUT_HASH_CHANGED`
- `TRUSTED_PATH_FORBIDDEN`
- `TRUSTED_BUNDLE_TOO_LARGE`
- `TRUSTED_BUNDLE_SECRET_DETECTED`
- `TRUSTED_RESOLVER_FAILED`
- `TRUSTED_RESOLVER_OUTPUT_INVALID`
- `TRUSTED_COMPATIBILITY_UNSUPPORTED`
- `TRUSTED_FALLBACK_FORBIDDEN`
- `TRUSTED_CLAUDE_TOOL_SURFACE_NONEMPTY`
- `TRUSTED_CLAUDE_TOOL_USE_DETECTED`
- `TRUSTED_CLAUDE_FINAL_MISSING`
- `TRUSTED_CLAUDE_REPORT_INVALID`
- `TRUSTED_LAUNCH_ATTESTATION_MISSING`
- `TRUSTED_EVIDENCE_INVALID`
- `TRUSTED_PROCESS_IDENTITY_CHANGED`
- `TRUSTED_PROCESS_CLEANUP_FAILED`
- `TRUSTED_TIMEOUT`

Locator 层还可能在 evidence 前返回 `STANDARDS_RELEASES_ROOT_MISSING`、`STANDARDS_RELEASE_PIN_REQUIRED`、`STANDARDS_RUNTIME_NOT_FOUND`、`STANDARDS_RUNTIME_PATH_UNSAFE`、`STANDARDS_RUNTIME_VERSION_MISMATCH`、`STANDARDS_ENTRYPOINT_MISMATCH` 或 `STANDARDS_DISPATCH_LOOP`；这些不是 trusted completed evidence。

## 证据

每个 run 使用不可复用目录。launcher 保存 Resolver argv/stdout/stderr、manifest、bundle、Claude argv/stream/stderr/final；evidence index 对固定 artifact set 做 RFC 8785/JCS hash，最后通过同目录临时文件 atomic rename 创建 `completion.json`。只有独立 verifier exit 0 的 completed run 才能作为 trusted PASS。

为避免 prompt 包含 bundle、bundle 又引用 manifest 所形成的递归，`manifest_binding_sha256` 对 manifest 的 `prompt_sha256`、`claude_argv_sha256` 归零后计算（argv 不含 prompt，按完整值绑定）；`prompt_sha256` 是写入 stdin 的确切字节的 hash，与完整 argv 的 hash 一起写入 manifest 与 evidence index，由 verifier 以 `build_prompt(bundle)` 复算并要求 argv 等于固定参数。bundle 中的 Claude argv hash 绑定完整固定参数。
