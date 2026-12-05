"""SQLite WAL 持久层、防重幂等、首演预热复用、后台消费线程与租约恢复测试。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List

import pytest

from generation.contracts import (
    ERROR_TIMEOUT,
    ModelResponse,
    ProviderCallError,
    STATUS_ERROR,
    STATUS_INSUFFICIENT,
    STATUS_READY,
    TokenUsage,
)
from player_web.preview_samples import build_preview_ready_payload
from sources.curated import get_curated_debut_snapshot
from sources.models import MaterialSnapshot, SOURCE_MODE_ZHIHU_ONLINE
from storage.db import check_db_health
from storage.repository import (
    REQUEST_STATUS_QUEUED,
    REQUEST_STATUS_RUNNING,
    RequestConflictError,
    SQLiteRepository,
)
from storage.seed import import_seed_file, load_seeds_from_dir, main as seed_cli_main
from storage.worker import GenerationWorker, should_start_worker_in_process
from tests.generation_fixtures import FakeModelClient


def _build_review_pass_for_game(game: Dict[str, Any]) -> Dict[str, Any]:
    claims_by_id = {c["id"]: c for c in game["claims"]}
    role_ev_ids = sorted(
        {
            eid
            for cid in game["role"]["claim_ids"]
            for eid in claims_by_id[cid]["evidence_ids"]
        }
    )
    branch_effects: List[Dict[str, Any]] = []
    for opt1 in game["act1"]["options"]:
        act2 = opt1["act2"]
        branch_claim_ids = list(
            dict.fromkeys(
                opt1["change"]["claim_ids"]
                + act2["claim_ids"]
            )
        )
        ev_ids = sorted(
            {
                eid
                for cid in branch_claim_ids
                for eid in claims_by_id[cid]["evidence_ids"]
            }
        ) or role_ev_ids
        branch_effects.append(
            {
                "act1_option_id": opt1["id"],
                "act2_id": act2["id"],
                "uses_change_id": act2["uses_change_id"],
                "claim_ids": branch_claim_ids,
                "evidence_ids": ev_ids,
                "substantive_difference": f"选择 {opt1['id']} 后，第二幕面对：{act2['constraint']}",
                "is_substantive": True,
            }
        )
    return {
        "verdict": "pass",
        "perspective_support": {
            "claim_ids": list(game["role"]["claim_ids"]),
            "evidence_ids": role_ev_ids,
            "reason": "角色顾虑由可回查当事人片段直接支撑。",
        },
        "branch_effects": branch_effects,
        "issues": [],
    }


def _make_online_snapshot(evidence: List[Dict[str, Any]]) -> MaterialSnapshot:
    return MaterialSnapshot(
        material_version="zhihu-q100001-abc123",
        canonical_url="https://www.zhihu.com/question/100001",
        source_mode=SOURCE_MODE_ZHIHU_ONLINE,
        question={
            "url": "https://www.zhihu.com/question/100001",
            "title": "测试陌生问题",
            "background": "来自在线取材。",
            "ballot_prompt": "你更倾向哪一边？",
            "stances": [
                {"id": "side_support", "label": "支持"},
                {"id": "side_oppose", "label": "反对"},
            ],
        },
        evidence=evidence,
        cache_hit=False,
    )


def test_sqlite_wal_mode_and_health_check(tmp_path: Path):
    repo = SQLiteRepository(tmp_path / "wal_check.db")
    health = check_db_health(repo.db_path)
    assert health["ok"] is True
    assert health["journal_mode"] == "wal"

    conn = sqlite3.connect(str(repo.db_path))
    try:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        assert str(mode).lower() == "wal"
    finally:
        conn.close()


def test_register_vote_idempotency_conflict_and_inflight_dedup(tmp_path: Path):
    repo = SQLiteRepository(tmp_path / "idem.db")
    debut = get_curated_debut_snapshot()

    req1, needs1 = repo.register_vote_request(
        session_id="sid_a",
        snapshot=debut,
        stance_id="pay_first",
        reason=None,
        idempotency_key="tok_001",
    )
    assert needs1 is True

    # 同 session + 同 idempotency_key + 同输入 -> 返回原请求且不重复入队
    req1_dup, needs_dup = repo.register_vote_request(
        session_id="sid_a",
        snapshot=debut,
        stance_id="pay_first",
        reason=None,
        idempotency_key="tok_001",
    )
    assert req1_dup == req1
    assert needs_dup is False

    # 同 session + 同 idempotency_key + 不同立场 -> 抛 RequestConflictError
    with pytest.raises(RequestConflictError):
        repo.register_vote_request(
            session_id="sid_a",
            snapshot=debut,
            stance_id="renegotiate",
            reason=None,
            idempotency_key="tok_001",
        )

    # 同 session + 不同 idempotency_key 但已有在途相同指纹 -> 复用在途请求
    req1_inflight, needs_inflight = repo.register_vote_request(
        session_id="sid_a",
        snapshot=debut,
        stance_id="pay_first",
        reason=None,
        idempotency_key="tok_002",
    )
    assert req1_inflight == req1
    assert needs_inflight is False

    # 另一会话不受影响，获得独立请求
    req_b, needs_b = repo.register_vote_request(
        session_id="sid_b",
        snapshot=debut,
        stance_id="pay_first",
        reason=None,
        idempotency_key="tok_001",
    )
    assert req_b != req1
    assert needs_b is True


def test_curated_seed_import_and_zero_wait_fast_path(tmp_path: Path):
    repo = SQLiteRepository(tmp_path / "seed.db")
    debut = get_curated_debut_snapshot()

    valid_ready = build_preview_ready_payload(stance_id="pay_first")
    seed_dir = tmp_path / "seeds"
    seed_dir.mkdir()
    good_file = seed_dir / "debut_pay_first.json"
    good_file.write_text(json.dumps(valid_ready, ensure_ascii=False), encoding="utf-8")

    # 写入一个损坏/伪造引用的种子，确认会被拒绝
    bad_ready = json.loads(good_file.read_text(encoding="utf-8"))
    bad_ready["game"]["claims"][0]["evidence_ids"] = ["e999"]
    bad_file = seed_dir / "bad_seed.json"
    bad_file.write_text(json.dumps(bad_ready, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError):
        import_seed_file(repo, bad_file)

    imported = load_seeds_from_dir(repo, seed_dir)
    assert imported == [valid_ready["game_id"]]

    # CLI 导入同样支持且幂等
    assert seed_cli_main(["--db", str(repo.db_path), "--file", str(good_file)]) == 0

    # 标准首演首票（reason=None）直接命中预热池，零等待 ready
    req_fast, needs_worker = repo.register_vote_request(
        session_id="sid_fast",
        snapshot=debut,
        stance_id="pay_first",
        reason=None,
    )
    assert needs_worker is False
    stored = repo.get_request_for_session(request_id=req_fast, session_id="sid_fast")
    assert stored is not None
    assert stored.status == STATUS_READY
    assert stored.outcome["request_id"] == req_fast
    assert stored.progress is not None
    assert stored.progress["current_node"] == "act1"

    # 带自定义理由 -> 走实时生成队列
    _, needs_custom = repo.register_vote_request(
        session_id="sid_fast",
        snapshot=debut,
        stance_id="pay_first",
        reason="我想看看对方婚前真正顾虑什么。",
    )
    assert needs_custom is True

    # 陌生在线问题（非 curated）即使 reason=None 也走实时生成队列
    online_snap = _make_online_snapshot([])
    _, needs_online = repo.register_vote_request(
        session_id="sid_fast",
        snapshot=online_snap,
        stance_id="side_support",
        reason=None,
    )
    assert needs_online is True


def test_worker_runs_model_outside_write_lock_and_handles_stale_lease(tmp_path: Path):
    repo = SQLiteRepository(tmp_path / "worker.db")
    debut = get_curated_debut_snapshot()
    ready_payload = build_preview_ready_payload(stance_id="pay_first")
    candidate = {"status": "ready", "game": ready_payload["game"]}
    review_pass = _build_review_pass_for_game(ready_payload["game"])

    concurrent_db_ok: List[bool] = []

    class _LockProbingModelClient(FakeModelClient):
        def complete_json(self, **kwargs: Any) -> ModelResponse:
            # 在大模型调用期间，另一连接必须能够无阻塞读写 SQLite（证明未持写锁）
            other_req, _ = repo.register_vote_request(
                session_id="sid_concurrent",
                snapshot=debut,
                stance_id="renegotiate",
                reason="并发验证",
            )
            concurrent_db_ok.append(bool(other_req))
            return super().complete_json(**kwargs)

    req_id, needs = repo.register_vote_request(
        session_id="sid_main",
        snapshot=debut,
        stance_id="pay_first",
        reason=None,
    )
    assert needs is True

    client = _LockProbingModelClient([candidate, review_pass])
    worker = GenerationWorker(repo, model_client=client)
    processed = worker.run_once()
    assert processed == req_id
    assert len(concurrent_db_ok) == 2

    stored = repo.get_request_for_session(request_id=req_id, session_id="sid_main")
    assert stored is not None
    assert stored.status == STATUS_READY
    assert stored.outcome["status"] == STATUS_READY
    # 跨会话不可见
    assert repo.get_request_for_session(request_id=req_id, session_id="sid_other") is None

    # 验证过期租约重领 & 旧 claim_batch 提交被拒绝
    req_stale, _ = repo.register_vote_request(
        session_id="sid_stale",
        snapshot=debut,
        stance_id="renegotiate",
        reason="租约测试",
    )
    # 先消费掉刚才并发验证产生的任务，直到领到 req_stale
    claimed_stale = None
    for _ in range(5):
        job = repo.claim_next_job(stale_lease_seconds=180.0)
        assert job is not None
        if job.request_id == req_stale:
            claimed_stale = job
            break
        repo.commit_job_result(
            job=job,
            report=GenerationWorker(
                repo,
                model_client=FakeModelClient(
                    [
                        ProviderCallError(
                            code=ERROR_TIMEOUT, retryable=True, message="timeout"
                        )
                    ]
                ),
            ).generator_fn(
                job.snapshot.to_generation_input(
                    request_id=job.request_id,
                    stance_id=job.stance_id,
                    reason=job.reason,
                ),
                client=FakeModelClient(
                    [
                        ProviderCallError(
                            code=ERROR_TIMEOUT, retryable=True, message="timeout"
                        )
                    ]
                ),
            ),
        )
    assert claimed_stale is not None
    assert (
        repo.get_request_for_session(request_id=req_stale, session_id="sid_stale").status
        == REQUEST_STATUS_RUNNING
    )

    # stale_lease_seconds=0 模拟进程崩溃后租约过期，被新批次重领
    reclaimed = repo.claim_next_job(stale_lease_seconds=0.0)
    assert reclaimed is not None
    assert reclaimed.request_id == req_stale
    assert reclaimed.claim_batch != claimed_stale.claim_batch

    # 旧批次尝试写入必须返回 False
    err_report = GenerationWorker(repo).generator_fn(
        claimed_stale.snapshot.to_generation_input(
            request_id=claimed_stale.request_id,
            stance_id=claimed_stale.stance_id,
            reason=claimed_stale.reason,
        ),
        client=FakeModelClient(
            [ProviderCallError(code=ERROR_TIMEOUT, retryable=True, message="old timeout")]
        ),
    )
    assert repo.commit_job_result(job=claimed_stale, report=err_report) is False

    # 新批次写入成功
    assert repo.commit_job_result(job=reclaimed, report=err_report) is True
    final_rec = repo.get_request_for_session(request_id=req_stale, session_id="sid_stale")
    assert final_rec is not None
    assert final_rec.status == STATUS_ERROR

    # 同会话重试后重新回到 queued，异会话重试返回 None
    assert repo.retry_request_for_session(request_id=req_stale, session_id="sid_other") is None
    assert repo.retry_request_for_session(request_id=req_stale, session_id="sid_stale") is True
    after_retry = repo.get_request_for_session(request_id=req_stale, session_id="sid_stale")
    assert after_retry is not None
    assert after_retry.status == REQUEST_STATUS_QUEUED


def test_worker_empty_evidence_produces_insufficient_material_with_zero_llm_calls(
    tmp_path: Path,
):
    repo = SQLiteRepository(tmp_path / "empty_ev.db")
    online_empty = _make_online_snapshot([])
    req_id, needs = repo.register_vote_request(
        session_id="sid_empty",
        snapshot=online_empty,
        stance_id="side_support",
        reason=None,
    )
    assert needs is True

    fake_model = FakeModelClient([])
    worker = GenerationWorker(repo, model_client=fake_model)
    assert worker.run_once() == req_id
    assert fake_model.calls == []

    stored = repo.get_request_for_session(request_id=req_id, session_id="sid_empty")
    assert stored is not None
    assert stored.status == STATUS_INSUFFICIENT
    assert stored.outcome["gaps"][0]["type"] == "perspective"


def test_should_start_worker_reloader_guard(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("FLASK_DEBUG", "1")
    monkeypatch.delenv("WERKZEUG_RUN_MAIN", raising=False)
    assert should_start_worker_in_process() is False

    monkeypatch.setenv("WERKZEUG_RUN_MAIN", "true")
    assert should_start_worker_in_process() is True

    monkeypatch.delenv("FLASK_DEBUG", raising=False)
    monkeypatch.delenv("WERKZEUG_RUN_MAIN", raising=False)
    assert should_start_worker_in_process() is True
