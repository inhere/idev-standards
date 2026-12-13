# 本工作区规则

本文件由 manifest 的 `local_rules` 声明，每条规则一个二级标题，编号为 `LR` 加数字。带检查块的规则标题加 `（lint：error）` 或 `（lint：warn）`，级别与检查块中最高的 `level` 一致。

## LR001 测试断言不用已弃用的 testutil/assert（lint：warn）

单元测试导入 `github.com/gookit/goutil/x/assert`，不再导入 `testutil/assert`。

```json idevstd-check
{"kind":"forbid_pattern","files":["**/*_test.go"],"params":{"regex":"\"github\\.com/gookit/goutil/testutil/assert\"","scope":"line"},"level":"warn","fix":"改为 github.com/gookit/goutil/x/assert","examples":{"fail":[{"path":"a_test.go","content":"import \"github.com/gookit/goutil/testutil/assert\""}],"pass":[{"path":"a_test.go","content":"import \"github.com/gookit/goutil/x/assert\""}]}}
```

## LR002 变更前先说明影响范围

提交说明或评审记录中写明本次变更影响的模块与调用方。这条规则只有文字，不带检查块，由人和 Agent 自行遵守。
