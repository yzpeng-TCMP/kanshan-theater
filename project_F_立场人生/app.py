"""《立场人生》Web 入口骨架（生成版）。

旧版社团投诉逻辑已清理并归档于 docs/old_version.md；
本文件保留 Flask 入口、健康检查与基础样式壳，供集成会话接入 SQLite 持久层、
知乎取材模块（sources/）与两幕生成模块（generation/）。
"""

from __future__ import annotations

import os
from typing import Any, Mapping, Optional

from flask import Flask, render_template

from player_web import create_generated_blueprint


def create_app(test_config: Optional[Mapping[str, Any]] = None) -> Flask:
    """创建并配置 Flask 应用实例。"""
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY", "standpoint-dev-secret-change-me")
    if test_config:
        app.config.update(test_config)

    # 后续 D 集成时，仅需将 SQLite + 生成任务的 Backend 实现传入 create_generated_blueprint(backend=...)。
    app.register_blueprint(create_generated_blueprint())

    @app.get("/")
    def index():
        view = {
            "title": "生成版底座",
            "fictional_note": "当事人的原话出处与演练推演边界将随具体议题分别标明。",
        }
        return render_template("index.html", view=view, text_byte_limits={})

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "mode": "generation-skeleton"}

    return app


app = create_app()


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
        debug=os.environ.get("FLASK_DEBUG") == "1",
    )
