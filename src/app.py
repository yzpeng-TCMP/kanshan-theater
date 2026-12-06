"""《立场人生》Web 应用主入口（SQLite WAL 持久层 + 后台消费线程 + 知乎取材 + 两幕生成）。"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Mapping, Optional, Union

from flask import Flask, jsonify, render_template

from generation.client import ModelClient
from player_web import (
    StaticPreviewBackend,
    build_theater_context,
    create_generated_blueprint,
)
from player_web.blueprint import PlayerBackend
from sources import SourceService, ZhihuCLIAdapter
from storage import (
    GenerationWorker,
    SQLitePlayerBackend,
    SQLiteRepository,
    check_db_health,
    load_seeds_from_dir,
    should_start_worker_in_process,
)


def create_app(
    test_config: Optional[Mapping[str, Any]] = None,
    *,
    backend: Optional[PlayerBackend] = None,
    model_client: Optional[ModelClient] = None,
    zhihu_adapter: Optional[ZhihuCLIAdapter] = None,
    start_worker: Optional[bool] = None,
) -> Flask:
    """创建并配置《立场人生》Flask 应用实例。"""
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY", "standpoint-dev-secret-change-me")
    if test_config:
        app.config.update(test_config)

    preview_requested = bool(app.config.get("PREVIEW_MODE")) or (
        os.environ.get("PREVIEW_MODE") == "1" and backend is None
    )

    repository: Optional[SQLiteRepository] = None
    source_service: Optional[SourceService] = None
    worker: Optional[GenerationWorker] = None

    if backend is not None:
        active_backend: PlayerBackend = backend
    elif preview_requested:
        active_backend = StaticPreviewBackend()
    else:
        db_path: Union[str, Path, None] = app.config.get("DB_PATH")
        repository = SQLiteRepository(db_path)
        source_service = SourceService(
            store=repository,
            zhihu_adapter=zhihu_adapter or ZhihuCLIAdapter(),
        )
        source_service.get_debut_snapshot()

        seeds_dir = app.config.get("PREWARM_SEEDS_DIR") or os.environ.get(
            "PREWARM_SEEDS_DIR"
        )
        if seeds_dir:
            load_seeds_from_dir(repository, seeds_dir)

        worker = GenerationWorker(repository, model_client=model_client)
        should_start = (
            start_worker
            if start_worker is not None
            else (not app.config.get("TESTING") and should_start_worker_in_process())
        )
        if should_start:
            worker.start()

        active_backend = SQLitePlayerBackend(
            repository=repository,
            source_service=source_service,
            worker=worker,
        )

    app.extensions["standpoint"] = {
        "backend": active_backend,
        "repository": repository,
        "source_service": source_service,
        "worker": worker,
    }
    app.register_blueprint(create_generated_blueprint(backend=active_backend))

    @app.get("/")
    def index():
        view = {
            "title": "两幕换位小剧场",
            "fictional_note": "当事人的原话出处与演练推演边界将随具体议题分别标明。",
            "curtain_open": False,
            "curtain_label": "",
            "stage_tag": "STANDPOINT",
        }
        return render_template(
            "index.html",
            view=view,
            theater=build_theater_context(),
            text_byte_limits={},
        )

    @app.get("/healthz")
    def healthz():
        if repository is None:
            return jsonify(
                {
                    "ok": True,
                    "mode": "preview" if active_backend.is_preview else "custom-backend",
                }
            )
        db_status = check_db_health(repository.db_path)
        payload = {
            "ok": bool(db_status.get("ok")),
            "mode": "sqlite-wal",
            "db": db_status,
            "worker_running": bool(worker and worker.is_running),
        }
        return jsonify(payload), (200 if payload["ok"] else 503)

    return app


def _build_module_app() -> Flask:
    if "pytest" in sys.modules:
        return create_app({"TESTING": True, "PREVIEW_MODE": True}, start_worker=False)
    return create_app()


app = _build_module_app()


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
        debug=os.environ.get("FLASK_DEBUG") == "1",
    )
