# 交接脱敏检查清单

移除以下内容，或替换为 `[REDACTED]`：

- password、API key、application secret、database credential、bearer/basic
  authorization value、session cookie、access token 和 refresh token；
- private key、recovery code、STS credential 和 secret environment-variable value；
- signed URL query string 和 signature；只保留安全的 scheme/host/path 或逻辑
  bucket/key；
- 个人电话号码、email address、政府身份标识、家庭地址和无关用户数据；
- 嵌入上述任一内容的命令输出。

仅在恢复工作确有需要时保留非秘密标识，并优先链接受控产物。如果精确的
file/line/query 引用已足够，不要粘贴完整日志。同时检查可见文本和 Markdown link。
脱敏后不得留下能够重构秘密的可用 prefix/suffix。

持久化前运行 validator，并人工检查模式检查器无法识别的上下文相关值。持久化后，
只报告保存目标和安全的恢复提示。
