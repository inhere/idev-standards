# 提交与分支细则

## SR1205 Worktree 开发

使用 Git worktree 开发时，在对应项目 `.worktrees` 目录创建分支；合并回主目录后清理开发分支，并提醒完成合并。

## SR1206 Commit 风格（lint：error）

Git 提交信息使用 `feat:`、`fix:`、`docs:`、`test:`、`refactor:` 等前缀，可按模块增加 scope。

```json idevstd-check
{"kind":"commit_message","params":{"regex":"^[a-z]+(\\([^)]+\\))?!?: \\S"},"level":"error","fix":"首行改为 type(scope): 说明","examples":{"fail":[{"message":"update stuff"}],"pass":[{"message":"feat(x): add y"}]}}
```

## SR1211.1 原子提交的校验与 lifecycle 排除

暂存后核对 `git diff --cached --name-only` 与本次 atomic owner 集一致；无法排除 unrelated
tracked/untracked dirty work 时停止，不得通过 hunk staging、重算基线或扩大 owner 绕过。阶段阻断
只可使用如实命名的 checkpoint/corrective commit，不得冒充功能完成。共享工作区禁用 `git stash`、
`git reset`、`git checkout -- <他人路径>`。

SR1211 的默认授权只覆盖当前已授权内容的本地 commit，不授权创建/切换分支、remote 变更、push、
tag、release、安装、激活、Plugin/shim 刷新、部署、数据库变更、外部消息或硬件操作；这些
lifecycle action 仍分别需要明确授权。
