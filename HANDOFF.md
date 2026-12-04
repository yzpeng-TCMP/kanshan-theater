# 知乎黑客松 S3 交接

更新于 2026 年 12 月 3 日。**已定题《立场人生》，赛道为 AI × 知识与探索。** 首演本地 Demo 已可玩。

## 当前入口

- 接手开发时先读[《立场人生》项目交接](project_F_立场人生/handoff.md)，按[后续开发与发布验收](project_F_立场人生/开发流程.md#12-后续开发与发布验收)确认本轮完成条件。[项目 README](project_F_立场人生/README.md)提供启动与测试命令。首演题面和四条路径见[案例说明](project_F_立场人生/首演案例_社团投诉.md)。
- 往届项目和上游设计依据见[换位圆桌复核](<Project planning/知乎黑客松S3_换位圆桌复核与方案.md>)及[参赛定题建议](<Project planning/立场人生_参赛定题建议.md>)。I、J 的早期 Demo 与验收留在各自目录，可按[I 的 README](project_I_这两个数能比吗/README.md)和[J 的 README](project_J_背对背讲图/demo/README.md)复跑。

## 验证与待办

- **已验证**。8000 已加载追问分支校验，浏览器四条路径均显示本分支的预写追问和证据，62 项 pytest 通过。会话、复盘定位和知乎材料已验收。[验收记录](project_F_立场人生/docs/验收记录.md)
- **当前任务**。读者带着知乎问题，独立跟随一个角色经历两个决定，第一次选择影响第二次还能怎么选。局内沿预设路径选择，其他办法留到复盘。比赛可只打磨一道题。下一项讨论新问题的剧本何时准备。当前只做设计与架构，首演待定。[产品设计书](project_F_立场人生/产品设计书.md) · [本轮决策](project_F_立场人生/docs/decisions-product.md#本轮重新确认)
- **技术路线**。已选定**方案 A**（Python + Flask + SQLite 持久盘 + Sealos 中国大陆区 + DeepSeek ¥100 预算；同容器迁香港轻量应用服务器 + 自购域名兜底），待上线前实测默认域名微信/移动网可达性、容器内 `zhihu-cli` 与 DeepSeek 耗时用量。[技术选型](project_F_立场人生/docs/decisions-tech.md) · [技术架构](project_F_立场人生/docs/技术架构与并行开发.md)
- **交付窗口**。作品提报为 12 月 5 日 10:00 至 12 月 7 日 10:00（北京时间）。[S3 官方指南](https://hackathon-s3.event.zhihu.com/)
