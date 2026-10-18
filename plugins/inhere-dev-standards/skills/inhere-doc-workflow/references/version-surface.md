# Version Surface Discovery 合同

version-surface registry 只记录 version surface 的 path/symbol、producer、consumer、validator 和 scanner，
用于发现漏改与执行 focused/project consistency validation；不生成 aggregate/member hash baseline，也不把
版本修改绑定到独立 hash drift Gate。新增 surface 属于同一批准版本目标时更新 registry、progress 和
测试后继续；引入新的 release/lifecycle 范围时按 `Semantic Amendment` 停止。
