"""SQLite WAL 持久层连接与表结构初始化（每线程短连接，绝不跨线程共享 Connection）。"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, Union

DEFAULT_DB_PATH = "instance/standpoint.db"
SQLITE_TIMEOUT_SECONDS = 20.0

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS material_snapshots (
    material_version TEXT PRIMARY KEY,
    canonical_url TEXT NOT NULL,
    source_mode TEXT NOT NULL,
    question_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    created_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_snapshots_url_created
    ON material_snapshots (canonical_url, created_at DESC);

CREATE TABLE IF NOT EXISTS fixed_games (
    game_id TEXT PRIMARY KEY,
    material_version TEXT NOT NULL,
    stance_id TEXT NOT NULL,
    reason_is_empty INTEGER NOT NULL DEFAULT 0,
    game_json TEXT NOT NULL,
    sources_json TEXT NOT NULL,
    ready_payload_json TEXT NOT NULL,
    is_seed INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    FOREIGN KEY (material_version) REFERENCES material_snapshots(material_version)
);

CREATE INDEX IF NOT EXISTS idx_fixed_games_reusable
    ON fixed_games (material_version, stance_id, reason_is_empty, created_at DESC);

CREATE TABLE IF NOT EXISTS generation_requests (
    request_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    material_version TEXT NOT NULL,
    stance_id TEXT NOT NULL,
    reason TEXT,
    input_fingerprint TEXT NOT NULL,
    idempotency_key TEXT,
    status TEXT NOT NULL,
    claim_batch TEXT,
    claimed_at REAL,
    game_id TEXT,
    outcome_json TEXT,
    telemetry_json TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    FOREIGN KEY (material_version) REFERENCES material_snapshots(material_version),
    FOREIGN KEY (game_id) REFERENCES fixed_games(game_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_requests_session_idempotency
    ON generation_requests (session_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_requests_status_claimed
    ON generation_requests (status, claimed_at, created_at);

CREATE INDEX IF NOT EXISTS idx_requests_session_fp
    ON generation_requests (session_id, input_fingerprint, status);

CREATE TABLE IF NOT EXISTS player_progress (
    request_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    current_node TEXT NOT NULL,
    opt1_id TEXT,
    opt2_id TEXT,
    version INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL,
    FOREIGN KEY (request_id) REFERENCES generation_requests(request_id)
);
"""


def resolve_db_path(db_path: Union[str, Path, None] = None) -> Path:
    raw = str(db_path) if db_path is not None else os.environ.get("DB_PATH", DEFAULT_DB_PATH)
    path = Path(raw.strip() or DEFAULT_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def connect_sqlite(db_path: Union[str, Path]) -> sqlite3.Connection:
    """创建短生命周期的独立 SQLite 连接，带忙等待超时与外键约束。"""
    conn = sqlite3.connect(
        str(db_path),
        timeout=SQLITE_TIMEOUT_SECONDS,
        isolation_level=None,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 20000;")
    return conn


def init_db(db_path: Union[str, Path, None] = None) -> Path:
    """初始化数据库文件、WAL 日志模式与全部数据表。"""
    path = resolve_db_path(db_path)
    conn = connect_sqlite(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.executescript(_SCHEMA_SQL)
    finally:
        conn.close()
    return path


def check_db_health(db_path: Union[str, Path]) -> Dict[str, Any]:
    """健康检查：确认 SQLite 可连接、WAL 已启用且核心表可读。"""
    conn = connect_sqlite(db_path)
    try:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        conn.execute("SELECT COUNT(*) FROM material_snapshots;").fetchone()
        return {"ok": True, "journal_mode": str(mode).lower()}
    except sqlite3.Error as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()
