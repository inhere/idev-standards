# Universal Loader Skill Shims

仅在管理 discovery shim 时读取本文件。`skill-shims` 按 `--adapter` 选择落点：`universal`（默认）为 workspace 的 `<workspace>/.agents/skills` 或 user 的 `~/.agents/skills`；`claude` 为 `<workspace>/.claude/skills` 或 user 的 `~/.claude/skills`。两种落点渲染同一 canonical Loader shim，ownership manifest 记录 adapter，跨 adapter 的 manifest 不互认。显式 target 必须是受允许 scope 内的绝对路径。受管 owned set 精确为 `inhere-load-standards/SKILL.md` 与 `inhere-load-standards/scripts/runtime_locator.py`；后者是与 source 字节一致、Python stdlib-only 的固定 Bootstrap Adapter。shim 不复制 Rules、Workflow Skills、references、其他 scripts 或模板。PATH 上的 `idevstd` 二进制不属于 shim 受管集合，二者互不替代；二进制缺失时 shim 内的 Locator 仍是入口。

先运行 `preview`，真实 `install`/`uninstall` 只有在用户授权、clean runtime release 和显式 `--apply` 同时成立时执行；`verify` 始终只读。每次操作都核对 resolved target、ownership manifest、精确 file hash、未知内容、link/reparse 和 root/home 边界。ownership 无效使用 `SKILL_SHIM_OWNERSHIP_INVALID`；其他冲突、漂移或无有效 provenance 也以稳定 `SKILL_SHIM_*` 错误 fail closed，不得覆盖 unmanaged 文件。

卸载只删除 manifest 精确拥有的两个文件和本任务创建且已为空的 `scripts/`/Skill 目录，不递归清空 `.agents/skills` 或 `.claude/skills`。部分写入不得声明 ownership；后续操作必须先处置冲突。首次 collection Bootstrap 需要单独授权刷新受管 shim，并由 fresh Process 读取用户环境；实现或预览 shim 能力不等于获得全局写入、Plugin 安装、Process 切换或 conversation 重载授权。
