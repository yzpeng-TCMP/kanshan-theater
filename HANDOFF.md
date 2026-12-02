# 知乎黑客松 S3 交接

更新于 2026 年 12 月 3 日。**已定题《立场人生》，赛道为 AI × 知识与探索。** 首演本地 Demo 已可玩，由你负责后续 AI 接入、测试、部署和提交材料。

## 当前入口

- [《立场人生》项目交接](project_F_立场人生/handoff.md)、[开发流程与协作手册](project_F_立场人生/开发流程.md) 和[项目 README](project_F_立场人生/README.md) 是当前入口。首演已定「投诉待核实，要不要先换领队」。[案例说明](project_F_立场人生/首演案例_社团投诉.md)写明双规则、四条处置路径及群公告，[案例 JSON](project_F_立场人生/cases/club_report.json)已接入页面。
- 往届项目和上游设计依据见[换位圆桌复核](<Project planning/知乎黑客松S3_换位圆桌复核与方案.md>)及[参赛定题建议](<Project planning/立场人生_参赛定题建议.md>)。I、J 的早期 Demo 与验收留在各自目录，可按[I 的 README](project_I_这两个数能比吗/README.md)和[J 的 README](project_J_背对背讲图/demo/README.md)复跑。

## 验证与待办

- **阶段 1 完成（2026-12-03）**：本地一题四路径可玩，44 项 pytest 通过，HTTP 复核记录见[验收记录](project_F_立场人生/docs/验收记录.md)。技术栈按方案 A（Flask 3.1 + Jinja2 服务端渲染）落地；启动、测试、手机访问命令见项目 README。知乎官方 skill 与 CLI 已配置（skill 在 `~/.agents/skills/zhihu`，沙箱内调用走 `tools/zhihu-cli.sh`）；额度按自然日重置，12-03 凌晨知乎搜索 10/10。
- 真实 AI 追问（当前为「预写核对提示」）、公网部署、手机真机、真人试玩、两条知乎答主观点仍待完成。[S3 官方规则](https://hackathon-s3.event.zhihu.com/)
- **下一项任务**：阶段 0 收尾（补两条知乎答主观点并核对原页）→ 阶段 2（创建 `ai.py` 接真实追问与降级 + 最小公网入口，按开发流程 §4.3 实测平台）。
- 提报窗口为 12 月 5 日 10:00 至 12 月 7 日 10:00（UTC+8）。必交为可公开操作的网页 Demo 与产品说明计划书。
