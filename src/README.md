# 逆转辩驳-看山小剧场

知乎黑客松 S3（**AI × 知识与探索**）参赛项目（原内部开发代号「立场人生」）。读者可从首演议题（高额彩礼）或粘贴任意知乎问题链接出发，先投首票，再由服务端调用 DeepSeek 生成并独立复核另一方视角下的两幕抉择与出处回查。旧版「社团投诉」Demo 已停用并归档于[旧版归档摘要](docs/old_version.md)。

- **参赛资料**：[仓库总览](../README.md) · [产品说明计划书（S3 提报版）](../产品说明计划书.md)
- **产品与决策**：[产品设计书](产品设计书.md) · [产品决策](docs/decisions-product.md) · [技术选型（方案 A）](docs/decisions-tech.md)
- **开发契约与分工**：[开发流程](开发流程.md) · [技术架构与并行开发](docs/技术架构与并行开发.md) · [AI 两幕生成任务书](docs/开发任务书_AI生成两幕.md) · [高额彩礼首演材料](docs/首演取材_高额彩礼.md)
- **项目交接与验收**：[handoff.md](handoff.md) · [验收记录](docs/验收记录.md)

## 本地运行

需要 Python 3.9+（本机 3.9 验证，公网容器用 Python 3.12）。

```bash
cd src

# 首次安装依赖
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 临时导出模型配置（不写入代码库，不读取 .env）
export OPENAI_BASE_URL="https://api.deepseek.com"
export MODEL_NAME="deepseek-flash"
export DEEPSEEK_THINKING="low"
export OPENAI_API_KEY="<你的 DeepSeek 密钥>"
export DB_PATH="instance/standpoint.db"

# （可选）启用仓库内置的首演预热成品，让高额彩礼两侧标准空理由首票接近零等待开场
export PREWARM_SEEDS_DIR="sources/seeds"

# 启动应用（默认启用 SQLite WAL 持久化 + 单后台消费线程）
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python app.py
```

- 打开 <http://127.0.0.1:8000/> 或直达 <http://127.0.0.1:8000/play>，健康检查为 <http://127.0.0.1:8000/healthz>（返回 SQLite WAL 与消费线程状态）。
- 仅想本地无密钥试看界面样例时，可加 `PREVIEW_MODE=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python app.py`；可直达缺口样例页 `/play/preview/gap`、故障降级样例页 `/play/preview/error/timeout` 及美工素材槽位核验页 <http://127.0.0.1:8000/play/preview/theater-slots>。
- 本地 Mac 粘贴陌生知乎链接取材时，服务端会自动优先调用仓库包装器 `../tools/zhihu-cli.sh`（先调 `question answers`，缺失正文节选或标题时最多补调 1 次 `search zhihu` 合并高赞正文并缓存入 SQLite）；若未配置模型或知乎密钥，页面会优雅展示配置提示而不会白屏。

## 测试与模型联调

```bash
# 全套离线单元测试与端到端集成测试（不消耗 DeepSeek / 知乎额度）
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:capture -p no:cacheprovider

# DeepSeek 真模型 CLI 联调
.venv/bin/python -m generation --preset high-bride-price-pay --output instance/low_pay.json
.venv/bin/python -m generation --preset high-bride-price-talk --output instance/low_talk.json
.venv/bin/python -m generation --preset gap-example-01 --output instance/low_gap.json
```

> 注：本机默认 pytest 输出捕获在 `readline` 初始化阶段会崩溃，请始终附带 `-p no:capture -p no:cacheprovider`。

## 云端镜像构建与 Sealos 国内区部署（方案 A · 零本地 Docker）

镜像基于 `python:3.12-slim`，构建时自动校验并安装对应架构的 `zhihu-cli` 至 `/usr/local/bin/zhihu-cli`，并已内置 `ENV PREWARM_SEEDS_DIR=/app/sources/seeds`（首次启动自动将首演两侧已校验成品写入 SQLite 预热池），启动命令为 `gunicorn -w 1 -k gthread --threads 4 -b 0.0.0.0:8000 --timeout 120 app:app`。

### 首选：GitHub Actions 自动构建 GHCR 镜像 → Sealos 直接拉取

本机无需安装 Docker，仓库根目录已配置工作流 [build-standpoint-image.yml](../.github/workflows/build-standpoint-image.yml)：

1. **自动产出镜像**：将代码推送到 GitHub `main` 分支（或到仓库 **Actions → Build and Push Standpoint Life Image** 点 **Run workflow** 手动触发），工作流会自动构建 `linux/amd64` 镜像并推送至（本仓库示例用户名为 `yzpeng-tcmp`）：
   - `ghcr.io/<你的GitHub小写用户名>/standpoint-life:latest`（本仓库为 `ghcr.io/yzpeng-tcmp/standpoint-life:latest`）
   - `ghcr.io/<你的GitHub小写用户名>/standpoint-life:sha-<短提交号>`
2. **设置镜像可读权限（关键）**：首次推送后，在 GitHub 个人主页或仓库右侧进入 **Packages → standpoint-life → Package settings → Change visibility**，将镜像设为 **Public**（若需保持 Private，则在 Sealos 应用管理的镜像配置处填写 GitHub 用户名与具备 `read:packages` 权限的 PAT 凭证）。
3. **在 Sealos 应用管理（App Launchpad）新建应用**：
   - **镜像名**：直接填写 `ghcr.io/<你的GitHub小写用户名>/standpoint-life:latest`
   - **实例数（Replicas）**：**固定为 `1`**（SQLite WAL 持久卷只支持单实例独占挂载）
   - **容器端口**：`8000`，开启公网 HTTPS 访问
   - **持久存储（PVC）**：挂载路径 `/app/instance`（建议 `2 GiB`），确保容器重启或更新镜像后数据库与已固定剧本不丢失
   - **环境变量（仅在 Sealos 网页后台填写，切勿写入仓库）**：
     - `SECRET_KEY`：固定随机值（`python -c "import secrets; print(secrets.token_hex(32))"`）
     - `OPENAI_API_KEY`：DeepSeek API Key
     - `OPENAI_BASE_URL`：`https://api.deepseek.com`
     - `MODEL_NAME`：`deepseek-flash`
     - `DEEPSEEK_THINKING`：`low`
     - `ZHIHU_ACCESS_SECRET`：知乎开放平台 Access Secret
     - `ZHIHU_CLI_BIN`：`/usr/local/bin/zhihu-cli`
     - `DB_PATH`：`/app/instance/standpoint.db`
     - `PREWARM_SEEDS_DIR`：`/app/sources/seeds`（镜像已设为默认，亦可显式填写）
4. **健康检查与公网验收**：健康检查路径 `/healthz`、端口 `8000`；上线后立即在大陆手机 4G/5G 无痕浏览器与微信内置浏览器复验首演零等待开场与陌生知乎链接取材。

### 备选：本机已安装 Docker 时的本地构建试跑

```bash
cd src

# 1. 本地构建镜像
docker build -t standpoint-life:latest .

# 2. 本地容器试跑（挂载持久目录 /app/instance，环境变量现场传入）
docker run --rm -p 8000:8000 \
  -v "$(pwd)/instance:/app/instance" \
  -e SECRET_KEY="<随机64位hex>" \
  -e OPENAI_API_KEY="<你的 DeepSeek 密钥>" \
  -e OPENAI_BASE_URL="https://api.deepseek.com" \
  -e MODEL_NAME="deepseek-flash" \
  -e DEEPSEEK_THINKING="low" \
  -e ZHIHU_ACCESS_SECRET="<你的知乎 Access Secret>" \
  standpoint-life:latest
```

## 目录结构

```text
app.py                      Flask 入口、SQLite WAL 与后台消费线程装配、/ 与 /healthz
sources/                    知乎取材（curated 快照、question answers + search zhihu 补全文与缓存）及预置首演种子 sources/seeds/
storage/                    SQLite WAL 持久层、防重登记、首演缓存复用、预热导入、消费线程与 PlayerBackend
generation/                 Version 1 Schema、领域与独立复核校验、DeepSeek 客户端与 CLI
player_web/                 节点视图组装、小剧场素材槽位解析、Flask 蓝图与本地预览样例
templates/ & static/        360px 移动优先小剧场页面、幕布与转场动效及 11 项美术素材
scripts/install_zhihu_cli.sh 容器内官方 zhihu-cli 下载与 SHA-256 校验脚本
Dockerfile                  Python 3.12 + Gunicorn + zhihu-cli 生产镜像
tests/                      离线单元与端到端集成测试
```
