# 交接保存目标策略

## 优先级

1. 工作区有 `.gofer/tracker/`（自 cwd 向上最近的目录，含 `config.yaml`）且
   `gofer memory` 可用时，使用 gofer memory。
2. 否则当工作区使用 Beads 且 `bd remember` 可用时，使用 Beads memory。
3. 仅当两者都不可用、不适合当前工作区，或用户明确拒绝时，才使用文件。

工作区同时存在两种 tracker 时，以 gofer tracker 为准，不双写。

## gofer memory

用 `gofer memory set <key> <content> --tag handoff` 保存；用 `gofer memory ls`
和 `gofer memory show <key>` 查找并更新已有恢复记录，不要创建一串相互冲突的
key。key 稳定且与任务相关；内容简短并链接权威文档。

## Beads memory

在支持时使用稳定且与任务相关的 key。更新已有恢复记录，不要创建一串相互冲突的
memory。内容应足够简短、便于快速浏览，并链接权威文档。记录恢复时必须重新验证
当前状态。

## 文件回退

在适用的工作区/项目根目录下写入 `tmp/handoff/YYYYMMDD-HHmmss.md`。写入前解析并
打印精确路径。不得使用系统 temp、全局 memory 目录或受版本控制的文档目录。绝不
覆盖已有的时间戳文件。

## 权限与时效性

handoff 是恢复指针，不是规范源、approval record，也不是当前仓库/环境状态的证明。
恢复时，读取当前工作区说明，再次解析规范，检查实际任务/仓库状态，并在行动前处理
差异。
