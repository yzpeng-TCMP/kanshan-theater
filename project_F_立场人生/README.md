# 立场人生 · 生成版底座

知乎黑客松 S3（**AI × 知识与探索**）参赛项目。旧版「社团投诉」Demo 已停用并归档于[旧版归档摘要](docs/old_version.md)；当前目录已瘦身为生成版精简底座，等待按[技术架构与并行开发](docs/技术架构与并行开发.md)接入四大模块（`sources/`、`generation/`、`templates/generated/`、SQLite 持久化）。

- **产品与决策**：[产品设计书](产品设计书.md) · [产品决策](docs/decisions-product.md) · [技术选型（方案 A）](docs/decisions-tech.md)
- **开发契约与分工**：[开发流程](开发流程.md) · [AI 两幕生成任务书](docs/开发任务书_AI生成两幕.md) · [高额彩礼首演材料](docs/首演取材_高额彩礼.md)
- **项目交接**：[handoff.md](handoff.md)

## 启动

需要 Python 3.9+（本机 3.9 验证，公网容器用 3.12）。

```bash
cd "project_F_立场人生"

# 首次
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 运行骨架
python app.py
```

浏览器打开 <http://127.0.0.1:8000>，健康检查地址为 <http://127.0.0.1:8000/healthz>。端口可用 `PORT=8080 python app.py` 调整。

## 测试与本地联调

```bash
# 全套离线单元测试（含 generation 契约、player_web 页面与小剧场素材）
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:capture -p no:cacheprovider

# DeepSeek 真模型联调（需先在终端临时导出 OPENAI_API_KEY、OPENAI_BASE_URL=https://api.deepseek.com、MODEL_NAME=deepseek-flash）
# DeepSeek 端点默认采用 DEEPSEEK_THINKING=low（轻思考）与 max_tokens=16384
.venv/bin/python -m generation --preset high-bride-price-pay --output instance/low_pay.json
.venv/bin/python -m generation --preset high-bride-price-talk --output instance/low_talk.json
.venv/bin/python -m generation --preset gap-example-01 --output instance/low_gap.json
```

注：本机默认 pytest 输出捕获在 `readline` 初始化阶段会崩溃，需加 `-p no:capture -p no:cacheprovider`。本地联调前端预览可直接访问 <http://127.0.0.1:8000/play> 与 <http://127.0.0.1:8000/play/preview/theater-slots>。

## 当前目录

```text
app.py                      Flask 最小骨架（create_app、/、/healthz）
templates/base.html         通用 HTML 壳
templates/index.html        生成版待接入占位页
static/style.css            360px 移动优先样式表
tests/test_app.py           骨架冒烟测试
docs/                       产品/技术决策、开发任务书、架构分工、首演取材与验收记录
requirements.txt            当前仅含 Flask 3.1.3、pytest 8.4.2
.env.example                服务端环境变量示例（不写密钥）
.dockerignore               构建容器镜像时排除素材、文档与本地缓存
```

## 安全与配置

- 模型密钥（`OPENAI_API_KEY`）与知乎密钥（`ZHIHU_ACCESS_SECRET`）仅经服务端环境变量注入，`.env` 已被 `.gitignore` 忽略。
- 本地 Mac 调试知乎开放平台统一使用仓库根目录包装器 `../tools/zhihu-cli.sh <子命令>`。
