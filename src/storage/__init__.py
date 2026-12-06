"""《立场人生》SQLite WAL 持久层、后台生成消费线程与真实 PlayerBackend。"""

from storage.backend import SQLitePlayerBackend, get_or_create_anon_session_id
from storage.db import DEFAULT_DB_PATH, check_db_health, connect_sqlite, init_db, resolve_db_path
from storage.repository import (
    REQUEST_STATUS_QUEUED,
    REQUEST_STATUS_RUNNING,
    ClaimedJob,
    RequestConflictError,
    SQLiteRepository,
    StoredRequest,
    compute_input_fingerprint,
)
from storage.seed import import_seed_file, load_seeds_from_dir
from storage.worker import GenerationWorker, should_start_worker_in_process

__all__ = [
    "ClaimedJob",
    "DEFAULT_DB_PATH",
    "GenerationWorker",
    "REQUEST_STATUS_QUEUED",
    "REQUEST_STATUS_RUNNING",
    "RequestConflictError",
    "SQLitePlayerBackend",
    "SQLiteRepository",
    "StoredRequest",
    "check_db_health",
    "compute_input_fingerprint",
    "connect_sqlite",
    "get_or_create_anon_session_id",
    "import_seed_file",
    "init_db",
    "load_seeds_from_dir",
    "resolve_db_path",
    "should_start_worker_in_process",
]
