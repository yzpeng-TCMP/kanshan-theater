"""实现 player_web.blueprint.PlayerBackend 协议的 SQLite + 后台消费者真实后端。"""

from __future__ import annotations

from typing import Any, Dict, Optional
from uuid import uuid4

from flask import session

from player_web.blueprint import PreviewSubmission
from sources.models import MaterialSnapshot, SOURCE_MODE_CURATED
from sources.service import SourceService
from storage.repository import SQLiteRepository
from storage.worker import GenerationWorker

_ANON_SESSION_KEY = "standpoint_sid"


def get_or_create_anon_session_id() -> str:
    """在签名 Cookie 中只保存随机匿名会话标识，绝不存入首票原话或剧本内容。"""
    sid = session.get(_ANON_SESSION_KEY)
    if isinstance(sid, str) and sid.strip():
        return sid
    sid = f"sid_{uuid4().hex}"
    session[_ANON_SESSION_KEY] = sid
    return sid


class SQLitePlayerBackend:
    """生产与本地完整闭环后端：is_preview=False，按匿名 session 隔离，持久化于 SQLite。"""

    is_preview = False

    def __init__(
        self,
        *,
        repository: SQLiteRepository,
        source_service: SourceService,
        worker: GenerationWorker,
    ) -> None:
        self.repository = repository
        self.source_service = source_service
        self.worker = worker

    def get_ballot_question(self) -> Dict[str, Any]:
        return self.source_service.get_debut_snapshot().question

    def get_ballot_snapshot(
        self,
        material_version: Optional[str] = None,
    ) -> MaterialSnapshot:
        if material_version:
            found = self.source_service.get_by_version(material_version)
            if found is not None:
                return found
        return self.source_service.get_debut_snapshot()

    def get_prewarmed_debut_games(self, snapshot: MaterialSnapshot) -> Dict[str, str]:
        if snapshot.source_mode != SOURCE_MODE_CURATED:
            return {}
        stance_ids = [s["id"] for s in snapshot.question.get("stances", ())]
        return self.repository.get_reusable_game_ids(
            snapshot.material_version, stance_ids
        )

    def load_question_url(
        self,
        raw_url: str,
        *,
        custom_title: Optional[str] = None,
    ) -> MaterialSnapshot:
        return self.source_service.load_question_url(
            raw_url, custom_title=custom_title
        )

    def register_vote(
        self,
        *,
        stance_id: str,
        reason: Optional[str],
        preview_mode: str = "ready",
        material_version: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> str:
        del preview_mode
        session_id = get_or_create_anon_session_id()
        snapshot = self.get_ballot_snapshot(material_version)
        req_id, needs_worker = self.repository.register_vote_request(
            session_id=session_id,
            snapshot=snapshot,
            stance_id=stance_id,
            reason=reason,
            idempotency_key=idempotency_key,
        )
        if needs_worker:
            self.worker.notify()
        return req_id

    def get_submission(self, req_id: str) -> Optional[PreviewSubmission]:
        session_id = session.get(_ANON_SESSION_KEY)
        if not isinstance(session_id, str) or not session_id.strip():
            return None
        stored = self.repository.get_request_for_session(
            request_id=req_id,
            session_id=session_id,
        )
        if stored is None:
            return None
        return PreviewSubmission(
            request_id=stored.request_id,
            question=stored.snapshot.question,
            vote=stored.vote,
            outcome=stored.outcome,
            sources_by_id=stored.sources_by_id,
            preview_mode="ready",
            source_mode=stored.snapshot.source_mode,
            progress=stored.progress,
        )

    def retry_submission(self, req_id: str) -> Optional[str]:
        session_id = session.get(_ANON_SESSION_KEY)
        if not isinstance(session_id, str) or not session_id.strip():
            return None
        requeued = self.repository.retry_request_for_session(
            request_id=req_id,
            session_id=session_id,
        )
        if requeued is None:
            return None
        if requeued:
            self.worker.notify()
        return req_id

    def record_act1_choice(self, req_id: str, opt1_id: str) -> bool:
        session_id = session.get(_ANON_SESSION_KEY)
        if not isinstance(session_id, str) or not session_id.strip():
            return False
        return self.repository.save_progress(
            request_id=req_id,
            session_id=session_id,
            current_node="act2",
            opt1_id=opt1_id,
            opt2_id=None,
        )

    def record_act2_choice(self, req_id: str, opt1_id: str, opt2_id: str) -> bool:
        session_id = session.get(_ANON_SESSION_KEY)
        if not isinstance(session_id, str) or not session_id.strip():
            return False
        return self.repository.save_progress(
            request_id=req_id,
            session_id=session_id,
            current_node="ending",
            opt1_id=opt1_id,
            opt2_id=opt2_id,
        )
