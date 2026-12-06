"""SQLite 仓储层：快照缓存、防重请求登记、任务领取提交、首演缓存与玩家进度。"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from time import time
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple, Union
from uuid import uuid4

from generation.contracts import (
    STATUS_ERROR,
    STATUS_INSUFFICIENT,
    STATUS_READY,
    GenerationReport,
)
from generation.validators import validate_output_contract
from sources.models import MaterialSnapshot, SOURCE_MODE_CURATED
from storage.db import connect_sqlite, init_db

REQUEST_STATUS_QUEUED = "queued"
REQUEST_STATUS_RUNNING = "running"


class RequestConflictError(Exception):
    """同一请求标识携带了不同材料版本或首票输入。"""


@dataclass(frozen=True)
class ClaimedJob:
    """消费者领取到的待生成任务快照（在事务外调用大模型）。"""

    request_id: str
    claim_batch: str
    material_version: str
    stance_id: str
    reason: Optional[str]
    snapshot: MaterialSnapshot


@dataclass(frozen=True)
class StoredRequest:
    """按匿名会话隔离查询得到的完整请求视图。"""

    request_id: str
    session_id: str
    status: str
    snapshot: MaterialSnapshot
    vote: Dict[str, Any]
    outcome: Dict[str, Any]
    sources_by_id: Dict[str, Dict[str, Any]]
    progress: Optional[Dict[str, Any]]


def compute_input_fingerprint(
    material_version: str,
    stance_id: str,
    reason: Optional[str],
) -> str:
    payload = json.dumps(
        [material_version, stance_id, reason or ""],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _row_to_snapshot(row: sqlite3.Row) -> MaterialSnapshot:
    return MaterialSnapshot(
        material_version=row["material_version"],
        canonical_url=row["canonical_url"],
        source_mode=row["source_mode"],
        question=json.loads(row["question_json"]),
        evidence=json.loads(row["evidence_json"]),
        cache_hit=True,
    )


class SQLiteRepository:
    """线程安全的 SQLite 仓储（每个方法独立开短连接并在结束时关闭）。"""

    def __init__(self, db_path: Union[str, Path, None] = None) -> None:
        self.db_path = init_db(db_path)

    def _connect(self) -> sqlite3.Connection:
        return connect_sqlite(self.db_path)

    def _save_snapshot_tx(self, conn: sqlite3.Connection, snapshot: MaterialSnapshot) -> None:
        now = time()
        conn.execute(
            """
            INSERT INTO material_snapshots (
                material_version, canonical_url, source_mode,
                question_json, evidence_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(material_version) DO UPDATE SET
                question_json = excluded.question_json,
                evidence_json = excluded.evidence_json
            """,
            (
                snapshot.material_version,
                snapshot.canonical_url,
                snapshot.source_mode,
                json.dumps(snapshot.question, ensure_ascii=False),
                json.dumps(snapshot.evidence, ensure_ascii=False),
                now,
            ),
        )

    def save_snapshot(self, snapshot: MaterialSnapshot) -> None:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            self._save_snapshot_tx(conn, snapshot)
            conn.execute("COMMIT;")
        except Exception:
            conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def get_snapshot_by_url(self, canonical_url: str) -> Optional[MaterialSnapshot]:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT * FROM material_snapshots
                WHERE canonical_url = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (canonical_url,),
            ).fetchone()
            return _row_to_snapshot(row) if row is not None else None
        finally:
            conn.close()

    def get_snapshot_by_version(self, material_version: str) -> Optional[MaterialSnapshot]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM material_snapshots WHERE material_version = ?",
                (material_version,),
            ).fetchone()
            return _row_to_snapshot(row) if row is not None else None
        finally:
            conn.close()

    def import_validated_seed(
        self,
        *,
        snapshot: MaterialSnapshot,
        stance_id: str,
        ready_payload: Mapping[str, Any],
    ) -> str:
        """校验并导入一份首演标准首票（reason=null）预热成品，供首演接近零等待复用。"""
        req_id = str(ready_payload.get("request_id") or f"seed_{uuid4().hex[:8]}")
        input_pkg = snapshot.to_generation_input(
            request_id=req_id,
            stance_id=stance_id,
            reason=None,
        )
        errors = validate_output_contract(ready_payload, input_pkg)
        if errors:
            raise ValueError(f"预热种子未通过契约校验：{'; '.join(errors[:3])}")

        game_id = str(ready_payload["game_id"])
        now = time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            self._save_snapshot_tx(conn, snapshot)
            conn.execute(
                """
                INSERT INTO fixed_games (
                    game_id, material_version, stance_id, reason_is_empty,
                    game_json, sources_json, ready_payload_json, is_seed, created_at
                ) VALUES (?, ?, ?, 1, ?, ?, ?, 1, ?)
                ON CONFLICT(game_id) DO NOTHING
                """,
                (
                    game_id,
                    snapshot.material_version,
                    stance_id,
                    json.dumps(ready_payload["game"], ensure_ascii=False),
                    json.dumps(ready_payload["sources"], ensure_ascii=False),
                    json.dumps(dict(ready_payload), ensure_ascii=False),
                    now,
                ),
            )
            conn.execute("COMMIT;")
            return game_id
        except Exception:
            conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def has_prewarmed_for_stances(
        self,
        material_version: str,
        stance_ids: Sequence[str],
    ) -> bool:
        """检查指定材料版本的每个立场是否均已有可用的空理由预热成品。"""
        expected = {sid for sid in stance_ids if sid}
        if not expected:
            return False
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT DISTINCT stance_id FROM fixed_games
                WHERE material_version = ? AND reason_is_empty = 1
                """,
                (material_version,),
            ).fetchall()
            available = {row["stance_id"] for row in rows}
            return expected.issubset(available)
        finally:
            conn.close()

    def register_vote_request(
        self,
        *,
        session_id: str,
        snapshot: MaterialSnapshot,
        stance_id: str,
        reason: Optional[str],
        idempotency_key: Optional[str] = None,
    ) -> Tuple[str, bool]:
        """登记生成请求；返回 (request_id, needs_worker)。

        - 同 (session_id, idempotency_key) 且同指纹 -> 复用原请求；不同指纹 -> 抛 RequestConflictError。
        - 同 (session_id, input_fingerprint) 若已有在途 queued/running 任务 -> 直接复用。
        - 首演题 curated 且 reason 为空时，若已有已验证 ready 成品 -> 直接复用，零等待开幕。
        """
        fingerprint = compute_input_fingerprint(
            snapshot.material_version, stance_id, reason
        )
        clean_idem = (idempotency_key or "").strip() or None
        now = time()

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            self._save_snapshot_tx(conn, snapshot)

            if clean_idem is not None:
                existing = conn.execute(
                    """
                    SELECT request_id, input_fingerprint, status
                    FROM generation_requests
                    WHERE session_id = ? AND idempotency_key = ?
                    """,
                    (session_id, clean_idem),
                ).fetchone()
                if existing is not None:
                    if existing["input_fingerprint"] != fingerprint:
                        conn.execute("ROLLBACK;")
                        raise RequestConflictError(
                            "同一提交标识携带了不同的首票或材料版本。"
                        )
                    conn.execute("COMMIT;")
                    return existing["request_id"], False

            inflight = conn.execute(
                """
                SELECT request_id FROM generation_requests
                WHERE session_id = ? AND input_fingerprint = ?
                  AND status IN (?, ?)
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (
                    session_id,
                    fingerprint,
                    REQUEST_STATUS_QUEUED,
                    REQUEST_STATUS_RUNNING,
                ),
            ).fetchone()
            if inflight is not None:
                conn.execute("COMMIT;")
                return inflight["request_id"], False

            reusable_game_id: Optional[str] = None
            if snapshot.source_mode == SOURCE_MODE_CURATED and reason is None:
                reusable = conn.execute(
                    """
                    SELECT game_id FROM fixed_games
                    WHERE material_version = ? AND stance_id = ? AND reason_is_empty = 1
                    ORDER BY is_seed DESC, created_at DESC, rowid DESC
                    LIMIT 1
                    """,
                    (snapshot.material_version, stance_id),
                ).fetchone()
                if reusable is not None:
                    reusable_game_id = reusable["game_id"]

            req_id = f"req_{uuid4().hex[:12]}"
            if reusable_game_id is not None:
                conn.execute(
                    """
                    INSERT INTO generation_requests (
                        request_id, session_id, material_version, stance_id, reason,
                        input_fingerprint, idempotency_key, status, game_id,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        req_id,
                        session_id,
                        snapshot.material_version,
                        stance_id,
                        reason,
                        fingerprint,
                        clean_idem,
                        STATUS_READY,
                        reusable_game_id,
                        now,
                        now,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO player_progress (
                        request_id, session_id, current_node, opt1_id, opt2_id,
                        version, updated_at
                    ) VALUES (?, ?, 'act1', NULL, NULL, 0, ?)
                    """,
                    (req_id, session_id, now),
                )
                conn.execute("COMMIT;")
                return req_id, False

            conn.execute(
                """
                INSERT INTO generation_requests (
                    request_id, session_id, material_version, stance_id, reason,
                    input_fingerprint, idempotency_key, status,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    req_id,
                    session_id,
                    snapshot.material_version,
                    stance_id,
                    reason,
                    fingerprint,
                    clean_idem,
                    REQUEST_STATUS_QUEUED,
                    now,
                    now,
                ),
            )
            conn.execute("COMMIT;")
            return req_id, True
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def claim_next_job(self, *, stale_lease_seconds: float = 180.0) -> Optional[ClaimedJob]:
        """原子领取一条排队中或已超时卡死的任务，并在写事务外执行模型调用。"""
        now = time()
        stale_cutoff = now - stale_lease_seconds
        batch_id = f"batch_{uuid4().hex[:12]}"

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            row = conn.execute(
                """
                SELECT r.request_id, r.material_version, r.stance_id, r.reason,
                       s.canonical_url, s.source_mode, s.question_json, s.evidence_json
                FROM generation_requests r
                JOIN material_snapshots s ON s.material_version = r.material_version
                WHERE r.status = ?
                   OR (r.status = ? AND (r.claimed_at IS NULL OR r.claimed_at <= ?))
                ORDER BY r.created_at ASC
                LIMIT 1
                """,
                (REQUEST_STATUS_QUEUED, REQUEST_STATUS_RUNNING, stale_cutoff),
            ).fetchone()
            if row is None:
                conn.execute("COMMIT;")
                return None

            conn.execute(
                """
                UPDATE generation_requests
                SET status = ?, claim_batch = ?, claimed_at = ?, updated_at = ?
                WHERE request_id = ?
                """,
                (REQUEST_STATUS_RUNNING, batch_id, now, now, row["request_id"]),
            )
            conn.execute("COMMIT;")
            snapshot = MaterialSnapshot(
                material_version=row["material_version"],
                canonical_url=row["canonical_url"],
                source_mode=row["source_mode"],
                question=json.loads(row["question_json"]),
                evidence=json.loads(row["evidence_json"]),
                cache_hit=True,
            )
            return ClaimedJob(
                request_id=row["request_id"],
                claim_batch=batch_id,
                material_version=row["material_version"],
                stance_id=row["stance_id"],
                reason=row["reason"],
                snapshot=snapshot,
            )
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def commit_job_result(
        self,
        *,
        job: ClaimedJob,
        report: GenerationReport,
    ) -> bool:
        """按 claim_batch 条件单事务写入终态，确保旧批次结果不会覆盖新批次。"""
        response = report.response
        status = response["status"]
        telemetry_json = json.dumps(report.telemetry.to_dict(), ensure_ascii=False)
        now = time()

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            current = conn.execute(
                """
                SELECT session_id, claim_batch, status
                FROM generation_requests
                WHERE request_id = ?
                """,
                (job.request_id,),
            ).fetchone()
            if current is None or current["claim_batch"] != job.claim_batch:
                conn.execute("COMMIT;")
                return False

            if status == STATUS_READY:
                game_id = str(response["game_id"])
                reason_is_empty = 1 if job.reason is None else 0
                conn.execute(
                    """
                    INSERT INTO fixed_games (
                        game_id, material_version, stance_id, reason_is_empty,
                        game_json, sources_json, ready_payload_json, is_seed, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                    ON CONFLICT(game_id) DO NOTHING
                    """,
                    (
                        game_id,
                        job.material_version,
                        job.stance_id,
                        reason_is_empty,
                        json.dumps(response["game"], ensure_ascii=False),
                        json.dumps(response["sources"], ensure_ascii=False),
                        json.dumps(response, ensure_ascii=False),
                        now,
                    ),
                )
                conn.execute(
                    """
                    UPDATE generation_requests
                    SET status = ?, game_id = ?, outcome_json = NULL,
                        telemetry_json = ?, updated_at = ?
                    WHERE request_id = ? AND claim_batch = ?
                    """,
                    (
                        STATUS_READY,
                        game_id,
                        telemetry_json,
                        now,
                        job.request_id,
                        job.claim_batch,
                    ),
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO player_progress (
                        request_id, session_id, current_node, opt1_id, opt2_id,
                        version, updated_at
                    ) VALUES (?, ?, 'act1', NULL, NULL, 0, ?)
                    """,
                    (job.request_id, current["session_id"], now),
                )
            else:
                conn.execute(
                    """
                    UPDATE generation_requests
                    SET status = ?, outcome_json = ?, telemetry_json = ?, updated_at = ?
                    WHERE request_id = ? AND claim_batch = ?
                    """,
                    (
                        status,
                        json.dumps(response, ensure_ascii=False),
                        telemetry_json,
                        now,
                        job.request_id,
                        job.claim_batch,
                    ),
                )
            conn.execute("COMMIT;")
            return True
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def get_request_for_session(
        self,
        *,
        request_id: str,
        session_id: str,
    ) -> Optional[StoredRequest]:
        """仅返回归属于当前匿名 session_id 的请求、固定剧本与进度。"""
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT r.*,
                       s.canonical_url, s.source_mode, s.question_json, s.evidence_json,
                       g.ready_payload_json,
                       p.current_node, p.opt1_id, p.opt2_id, p.version AS progress_version
                FROM generation_requests r
                JOIN material_snapshots s ON s.material_version = r.material_version
                LEFT JOIN fixed_games g ON g.game_id = r.game_id
                LEFT JOIN player_progress p ON p.request_id = r.request_id
                WHERE r.request_id = ? AND r.session_id = ?
                """,
                (request_id, session_id),
            ).fetchone()
            if row is None:
                return None

            snapshot = MaterialSnapshot(
                material_version=row["material_version"],
                canonical_url=row["canonical_url"],
                source_mode=row["source_mode"],
                question=json.loads(row["question_json"]),
                evidence=json.loads(row["evidence_json"]),
                cache_hit=True,
            )
            status = row["status"]
            if status == STATUS_READY and row["ready_payload_json"]:
                outcome = json.loads(row["ready_payload_json"])
                outcome["request_id"] = request_id
                sources_by_id = {src["id"]: src for src in outcome.get("sources", ())}
            elif status in (STATUS_INSUFFICIENT, STATUS_ERROR) and row["outcome_json"]:
                outcome = json.loads(row["outcome_json"])
                sources_by_id = {item["id"]: item for item in snapshot.evidence}
            else:
                outcome = {"status": status}
                sources_by_id = {item["id"]: item for item in snapshot.evidence}

            progress = (
                {
                    "current_node": row["current_node"],
                    "opt1_id": row["opt1_id"],
                    "opt2_id": row["opt2_id"],
                    "version": row["progress_version"],
                }
                if row["current_node"] is not None
                else None
            )
            return StoredRequest(
                request_id=request_id,
                session_id=session_id,
                status=status,
                snapshot=snapshot,
                vote={"stance_id": row["stance_id"], "reason": row["reason"]},
                outcome=outcome,
                sources_by_id=sources_by_id,
                progress=progress,
            )
        finally:
            conn.close()

    def retry_request_for_session(
        self,
        *,
        request_id: str,
        session_id: str,
    ) -> Optional[bool]:
        """将归属于当前会话的可重试 error 请求重新入队；返回 True 表示已重新入队。"""
        now = time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            row = conn.execute(
                """
                SELECT status, outcome_json FROM generation_requests
                WHERE request_id = ? AND session_id = ?
                """,
                (request_id, session_id),
            ).fetchone()
            if row is None:
                conn.execute("COMMIT;")
                return None

            if row["status"] != STATUS_ERROR or not row["outcome_json"]:
                conn.execute("COMMIT;")
                return False

            outcome = json.loads(row["outcome_json"])
            err = outcome.get("error") or {}
            if not err.get("retryable"):
                conn.execute("COMMIT;")
                return False

            conn.execute(
                """
                UPDATE generation_requests
                SET status = ?, claim_batch = NULL, claimed_at = NULL,
                    outcome_json = NULL, updated_at = ?
                WHERE request_id = ? AND session_id = ? AND status = ?
                """,
                (REQUEST_STATUS_QUEUED, now, request_id, session_id, STATUS_ERROR),
            )
            conn.execute("COMMIT;")
            return True
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def save_progress(
        self,
        *,
        request_id: str,
        session_id: str,
        current_node: str,
        opt1_id: Optional[str] = None,
        opt2_id: Optional[str] = None,
        allowed_from_nodes: Optional[Sequence[str]] = None,
    ) -> bool:
        """按会话归属与节点条件推进或更新玩家进度，供刷新、后退与进程重启续玩。"""
        now = time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            existing = conn.execute(
                """
                SELECT current_node, version FROM player_progress
                WHERE request_id = ? AND session_id = ?
                """,
                (request_id, session_id),
            ).fetchone()
            if existing is None:
                req = conn.execute(
                    """
                    SELECT status FROM generation_requests
                    WHERE request_id = ? AND session_id = ?
                    """,
                    (request_id, session_id),
                ).fetchone()
                if req is None or req["status"] != STATUS_READY:
                    conn.execute("COMMIT;")
                    return False
                conn.execute(
                    """
                    INSERT INTO player_progress (
                        request_id, session_id, current_node, opt1_id, opt2_id,
                        version, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 1, ?)
                    """,
                    (request_id, session_id, current_node, opt1_id, opt2_id, now),
                )
                conn.execute("COMMIT;")
                return True

            if allowed_from_nodes and existing["current_node"] not in allowed_from_nodes:
                conn.execute("COMMIT;")
                return False

            cursor = conn.execute(
                """
                UPDATE player_progress
                SET current_node = ?, opt1_id = ?, opt2_id = ?,
                    version = version + 1, updated_at = ?
                WHERE request_id = ? AND session_id = ? AND version = ?
                """,
                (
                    current_node,
                    opt1_id,
                    opt2_id,
                    now,
                    request_id,
                    session_id,
                    existing["version"],
                ),
            )
            conn.execute("COMMIT;")
            return cursor.rowcount == 1
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()
