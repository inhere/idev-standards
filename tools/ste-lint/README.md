# ste-lint（vendored）

ASD-STE100 简化技术英语的结构规则检查器，用于检查 IDEV-STD 发给 agent 读的英文文本。

- 上游：`danyuchn/asd-ste100-skill`，commit `7d4a135`，文件 `scripts/ste-lint.py`
- 许可：MIT，见同目录 `LICENSE`
- 本地改动：无，仅把文件名中的 `-` 改为 `_`，以便测试按模块导入
- 内容摘要：`sha256:73bbd3de05b6517428ff6df73b789248a2d11f9eaf8d413fee56bbe71b5f863b`

只在本仓库开发期使用，不属于 Plugin，不随 runtime release 分发给业务工作区。

检查范围与基线在 `plugins/inhere-dev-standards/scripts/tests/test_english_surfaces.py`。基线只能下降：
修好违规后同步调低对应数值，新增违规会让测试失败。

单独运行：

```text
python3 tools/ste-lint/ste_lint.py plugins/inhere-dev-standards/templates/CLAUDE.bootstrap.md
```

升级上游版本时，更新本文件中的 commit 与摘要，并重新核对基线。
