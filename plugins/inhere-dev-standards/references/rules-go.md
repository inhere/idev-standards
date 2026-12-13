# Go 工程规范

<!-- source-trace: legacy:go-common-dev/std-go-rules.md; legacy SR101-SR106 migrated per approved Q06; GR105/GR106 moved out to the personal rule pack and GR107-GR110 added per E6 design 0.1 -->

## GR101 Go Workspace

使用 Go workspace 开发多个项目时，通过 `go.work` 关联，无需在 `go.mod` 为内部依赖添加 `replace`。

## GR102 文件与类型组织

Go 文件不要求每个文件只定义一个 struct；相关类型可放在同一文件，避免文件过多。

## GR103 构建后启动

启动 Go server 项目时先执行 `go build`，再启动构建产物，避免直接 `go run` 导致重复授权。

## GR104 文件规模（lint：error）

单个 Go 文件不超过 1000 行；超过时按职责分析并合理拆分重构。

```json idevstd-check
{"kind":"max_lines","files":["**/*.go"],"params":{"max":1000},"level":"error","fix":"按职责拆分文件","examples":{"fail":[{"path":"a.go","content":"1\n2\n3\n","params":{"max":2}}],"pass":[{"path":"a.go","content":"1\n2\n","params":{"max":2}}]}}
```

## GR107 入口薄（lint：warn）

`cmd/<app>/main.go` 只做构建信息注入、创建应用并 `os.Exit(app.Run(...))`；命令实现放 `internal/commands`（按命令组分文件），业务逻辑放领域包。

```json idevstd-check
{"kind":"max_lines","files":["**/cmd/*/main.go"],"params":{"max":150},"level":"warn","fix":"命令实现移到 internal/commands","examples":{"fail":[{"path":"cmd/a/main.go","content":"1\n2\n3\n","params":{"max":2}}],"pass":[{"path":"cmd/a/main.go","content":"1\n2\n","params":{"max":2}}]}}
```

## GR108 装配只装配

装配层（wiring/bootstrap）只构造依赖与连线，不内联业务逻辑；多层项目用分层依赖守卫测试固定依赖方向。

## GR109 不吞写入错误（lint：warn）

改变用户可见状态的调用（写文件、写库、发消息、改配置）不得用 `_ =` 或空分支丢弃错误；确属 best-effort 的路径至少记录 Warn 日志并注明可忽略的理由。

```json idevstd-check
{"kind":"forbid_pattern","files":["**/*.go"],"exclude":["**/*_test.go"],"params":{"regex":"_ = os\\.(WriteFile|Remove|RemoveAll|Rename|MkdirAll|Chmod)\\(","scope":"line"},"level":"warn","fix":"处理错误，或记录 Warn 日志并注明可忽略的理由","examples":{"fail":[{"path":"a.go","content":"_ = os.WriteFile(p, b, 0o644)"}],"pass":[{"path":"a.go","content":"err := os.WriteFile(p, b, 0o644)"}]}}
```

## GR110 CLI 经真实分发测试

每个 CLI 至少有一个测试经由真实命令分发（如 `app.Run([]string{...})`）覆盖参数与子命令解析；只直接调用处理函数的测试不算覆盖 CLI。
