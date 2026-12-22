# 安全核对规范

## SR1301 安全核对清单（lint：error）

实施、修复与评审在改动触及对应面时逐项核对：鉴权（认证与授权）、注入防护（SQL/命令参数化）、
秘密不进日志/输出/仓库、入参校验、资源归属校验（防越权访问他人资源）。评审报告逐项写“已核对”或
“不适用”；违反按 `SECURITY` 阻塞。具体鉴权方式以项目领域规则为准，不在此重复。

```json idevstd-check
{"kind":"forbid_pattern","files":["**/*"],"exclude":["**/*_test.*","**/tests/**","**/testdata/**","docs/**","**/*.md"],"params":{"regex":"-----\u0042EGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----|\\b(?:\u0041KIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{82})\\b","scope":"line"},"level":"error","fix":"移除硬编码密钥/私钥，改用环境变量或安全凭据存储","examples":{"fail":[{"path":"src/config.go","content":"const pem = \"-----\u0042EGIN PRIVATE KEY-----\""},{"path":"src/config.go","content":"const id = \"\u0041KIA0000000000000000\""}],"pass":[{"path":"src/config.go","content":"key := os.Getenv(\"API_KEY\")"}]}}
```
