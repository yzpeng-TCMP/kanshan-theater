# 备份说明（冷数据）

`project_J_demo_2026-12-02_1737.tar.gz` 是 2026-12-02 17:38（本次实测后快照） 的只读快照，含：

- `demo/`：服务端、引擎、题库、前端、测试、模型/隔离验收、文档与 11 张状态截图
- `CONTEXT_HOT.md` / `CONTEXT_COLD.md` / `project_handoff.md`：当时的冷热交接

恢复示例（在项目根目录执行，恢复到独立目录避免覆盖工作区）：

```bash
mkdir -p /tmp/project_J_restore
tar -xzf backups/project_J_demo_2026-12-02_1737.tar.gz -C /tmp/project_J_restore
```

**日常以工作区 `demo/` 为唯一事实来源**，此快照只用于回滚与交付留证，不参与开发；
热数据见 `../CONTEXT_HOT.md`，背景与决策见 `../CONTEXT_COLD.md`。
