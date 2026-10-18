# Go 工程规范

<!-- source-trace: legacy:go-common-dev/std-go-rules.md; legacy SR101-SR106 migrated per approved Q06 -->

## GR101 Go Workspace

使用 Go workspace 开发多个项目时，通过 `go.work` 关联，无需在 `go.mod` 为内部依赖添加 `replace`。

## GR102 文件与类型组织

Go 文件不要求每个文件只定义一个 struct；相关类型可放在同一文件，避免文件过多。

## GR103 构建后启动

启动 Go server 项目时先执行 `go build`，再启动构建产物，避免直接 `go run` 导致重复授权。

## GR104 文件规模

单个 Go 文件不超过 1000 行；超过时按职责分析并合理拆分重构。

## GR105 SQL 迁移

Go 项目默认使用已安装的 `miglite` 执行迁移；通常从项目 `.env` 读取 DB DSN。迁移文件命名为 `migrations/yyyymmdd-HHIISS-{name}.sql`，并使用 `-- Migrate:UP` 与可选 `-- Migrate:DOWN` 分段。

## GR106 单元测试

单元测试使用 `github.com/gookit/goutil/x/assert`，里面有各种常用断言方法；同一方法的多个用例可用 `t.Run()` 分组，需终止当前测试的断言用 `assert.Require(t, assert.Eq(...))` 包装。
