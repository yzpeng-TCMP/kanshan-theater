"""《立场人生》生成版玩家网页蓝图与 Session D 集成适配器边界。"""

from __future__ import annotations

from dataclasses import dataclass
import inspect
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Protocol, Tuple
from uuid import uuid4

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from generation.contracts import (
    STATUS_ERROR,
    STATUS_INSUFFICIENT,
    STATUS_READY,
    TERMINAL_STATUSES,
    normalize_reason,
)
from generation.presets import GAP_EXAMPLE_01_INPUT
from sources.models import SOURCE_ERROR_INVALID_URL, SourceError
from player_web.preview_samples import (
    ERROR_PREVIEW_CATALOG,
    HIGH_BRIDE_PRICE_BALLOT_QUESTION,
    PREVIEW_MODES,
    build_preview_error_payload,
    build_preview_gap_payload,
    build_preview_gap_sources,
    build_preview_ready_payload,
)
from player_web.theater_assets import resolve_theater_assets
from player_web.view_models import (
    FICTIONAL_NOTE,
    build_act1_view,
    build_act2_view,
    build_ballot_view,
    build_ending_view,
    build_error_view,
    build_gap_view,
    build_waiting_view,
)

_SESSION_REQUESTS_KEY = "generated_preview_requests"
_MAX_SESSION_REQUESTS = 4


@dataclass(frozen=True)
class PreviewSubmission:
    """单次生成请求对应的题面、首票与终态（D 集成时由 SQLite 记录替换）。"""

    request_id: str
    question: Dict[str, Any]
    vote: Dict[str, Any]
    outcome: Dict[str, Any]
    sources_by_id: Dict[str, Dict[str, Any]]
    preview_mode: str = "ready"
    source_mode: str = "curated"
    progress: Optional[Dict[str, Any]] = None


class PlayerBackend(Protocol):
    """玩家网页后端数据边界：C 用静态样例实现，D 用 SQLite + 消费者线程替换。"""

    is_preview: bool

    def get_ballot_question(self) -> Dict[str, Any]:
        ...

    def register_vote(
        self,
        *,
        stance_id: str,
        reason: Optional[str],
        preview_mode: str = "ready",
    ) -> str:
        ...

    def get_submission(self, req_id: str) -> Optional[PreviewSubmission]:
        ...

    def retry_submission(self, req_id: str) -> Optional[str]:
        ...


class StaticPreviewBackend:
    """不接数据库、不调真实模型的本地可点击预览后端。"""

    is_preview = True

    def get_ballot_question(self) -> Dict[str, Any]:
        return HIGH_BRIDE_PRICE_BALLOT_QUESTION

    def register_vote(
        self,
        *,
        stance_id: str,
        reason: Optional[str],
        preview_mode: str = "ready",
    ) -> str:
        valid_modes = {item["id"] for item in PREVIEW_MODES}
        mode = preview_mode if preview_mode in valid_modes else "ready"
        req_id = f"preview_{uuid4().hex[:10]}"
        records = dict(session.get(_SESSION_REQUESTS_KEY) or {})
        if len(records) >= _MAX_SESSION_REQUESTS:
            oldest_key = next(iter(records))
            records.pop(oldest_key, None)
        records[req_id] = {
            "stance_id": stance_id,
            "reason": reason,
            "mode": mode,
        }
        session[_SESSION_REQUESTS_KEY] = records
        return req_id

    def get_submission(self, req_id: str) -> Optional[PreviewSubmission]:
        records = session.get(_SESSION_REQUESTS_KEY) or {}
        rec = records.get(req_id)
        if not isinstance(rec, Mapping):
            return None

        stance_id = rec.get("stance_id") or "pay_first"
        reason = rec.get("reason")
        mode = rec.get("mode") or "ready"
        question = HIGH_BRIDE_PRICE_BALLOT_QUESTION

        if mode == "gap":
            outcome = build_preview_gap_payload(request_id=req_id)
            sources_by_id = build_preview_gap_sources()
        elif mode in ERROR_PREVIEW_CATALOG:
            outcome = build_preview_error_payload(mode, request_id=req_id)
            sources_by_id = {}
        else:
            outcome = build_preview_ready_payload(
                stance_id=stance_id,
                request_id=req_id,
            )
            sources_by_id = {s["id"]: s for s in outcome["sources"]}

        return PreviewSubmission(
            request_id=req_id,
            question=question,
            vote={"stance_id": stance_id, "reason": reason},
            outcome=outcome,
            sources_by_id=sources_by_id,
            preview_mode=mode,
        )

    def retry_submission(self, req_id: str) -> Optional[str]:
        records = dict(session.get(_SESSION_REQUESTS_KEY) or {})
        rec = records.get(req_id)
        if not isinstance(rec, Mapping):
            return None
        updated = dict(rec)
        if updated.get("mode") in ERROR_PREVIEW_CATALOG and updated.get("mode") != "configuration_error":
            updated["mode"] = "ready"
        records[req_id] = updated
        session[_SESSION_REQUESTS_KEY] = records
        return req_id


def build_theater_context() -> Dict[str, Any]:
    """解析小剧场静态图与转场 GIF 槽位并补全 Flask 静态 URL。"""
    static_folder = current_app.static_folder
    static_dir = Path(static_folder) if static_folder else None
    resolved = resolve_theater_assets(static_dir)
    for group_name in ("stage", "transitions"):
        for slot in resolved[group_name].values():
            sf = slot["static_filename"]
            slot["url"] = url_for("static", filename=sf) if sf else None
    return resolved


def create_generated_blueprint(
    backend: Optional[PlayerBackend] = None,
    *,
    url_prefix: str = "/play",
) -> Blueprint:
    """创建玩家网页蓝图；可通过 backend 参数接入 Session D 的真实存储实现。"""
    store: PlayerBackend = backend or StaticPreviewBackend()
    bp = Blueprint("generated", __name__, url_prefix=url_prefix)

    @bp.context_processor
    def inject_theater_assets() -> Dict[str, Any]:
        return {"theater": build_theater_context()}

    def _missing_submission_redirect():
        flash("未找到对应的演练记录，请先在带题页投出首票。")
        return redirect(url_for("generated.ballot"))

    def _current_vote_or_default() -> Tuple[Dict[str, Any], Dict[str, Any]]:
        records = session.get(_SESSION_REQUESTS_KEY) or {}
        if records:
            last_rec = list(records.values())[-1]
            return (
                HIGH_BRIDE_PRICE_BALLOT_QUESTION,
                {
                    "stance_id": last_rec.get("stance_id", "pay_first"),
                    "reason": last_rec.get("reason"),
                },
            )
        return GAP_EXAMPLE_01_INPUT["question"], GAP_EXAMPLE_01_INPUT["vote"]

    def _resolve_ballot_snapshot(material_version: Optional[str] = None) -> Dict[str, Any]:
        getter = getattr(store, "get_ballot_snapshot", None)
        if callable(getter):
            snap = getter(material_version)
            prewarm_getter = getattr(store, "get_prewarmed_debut_games", None)
            prewarmed_game_ids = prewarm_getter(snap) if callable(prewarm_getter) else {}
            stance_ids = {s["id"] for s in snap.question["stances"]}
            has_prewarmed = bool(stance_ids and stance_ids <= prewarmed_game_ids.keys())
            return {
                "question": snap.question,
                "material_version": snap.material_version,
                "source_mode": snap.source_mode,
                "evidence_count": len(snap.evidence),
                "cache_hit": bool(snap.cache_hit),
                "has_prewarmed_debut": has_prewarmed,
                "prewarmed_game_ids": prewarmed_game_ids,
            }
        return {
            "question": store.get_ballot_question(),
            "material_version": material_version or "bride-price-checked-v1",
            "source_mode": "curated",
            "evidence_count": 5,
            "cache_hit": True,
            "has_prewarmed_debut": bool(store.is_preview),
            "prewarmed_game_ids": {},
        }

    def _call_register_vote(
        *,
        stance_id: str,
        reason: Optional[str],
        preview_mode: str,
        material_version: Optional[str],
        idempotency_key: Optional[str],
    ) -> str:
        sig = inspect.signature(store.register_vote)
        kwargs: Dict[str, Any] = {
            "stance_id": stance_id,
            "reason": reason,
            "preview_mode": preview_mode,
        }
        if "material_version" in sig.parameters:
            kwargs["material_version"] = material_version
        if "idempotency_key" in sig.parameters:
            kwargs["idempotency_key"] = idempotency_key
        return store.register_vote(**kwargs)

    @bp.get("/", strict_slashes=False)
    @bp.get("/ballot", strict_slashes=False)
    def ballot():
        snapshot_ver = (request.args.get("snapshot") or "").strip() or None
        snap_info = _resolve_ballot_snapshot(snapshot_ver)
        mode = request.args.get("mode", "ready")
        valid_modes = {item["id"] for item in PREVIEW_MODES}
        if mode not in valid_modes:
            mode = "ready"
        view = build_ballot_view(
            snap_info["question"],
            preview_mode=mode,
            preview_modes=PREVIEW_MODES if store.is_preview else (),
            is_preview=store.is_preview,
            material_version=snap_info["material_version"],
            source_mode=snap_info["source_mode"],
            evidence_count=snap_info["evidence_count"],
            cache_hit=snap_info["cache_hit"],
            has_prewarmed_debut=snap_info["has_prewarmed_debut"],
            prewarmed_game_ids=snap_info["prewarmed_game_ids"],
            submission_token=uuid4().hex,
            can_import_url=callable(getattr(store, "load_question_url", None)),
        )
        return render_template(
            "generated/ballot.html",
            view=view,
            text_byte_limits={},
        )

    @bp.post("/load-question")
    def load_question():
        loader = getattr(store, "load_question_url", None)
        if not callable(loader):
            return redirect(url_for("generated.ballot"), code=303)

        raw_url = (request.form.get("question_url") or "").strip()
        custom_title = (request.form.get("custom_title") or "").strip() or None
        try:
            snap = loader(raw_url, custom_title=custom_title)
        except SourceError as exc:
            snap_info = _resolve_ballot_snapshot(None)
            view = build_ballot_view(
                snap_info["question"],
                preview_mode="ready",
                preview_modes=PREVIEW_MODES if store.is_preview else (),
                is_preview=store.is_preview,
                material_version=snap_info["material_version"],
                source_mode=snap_info["source_mode"],
                evidence_count=snap_info["evidence_count"],
                cache_hit=snap_info["cache_hit"],
                has_prewarmed_debut=snap_info["has_prewarmed_debut"],
                prewarmed_game_ids=snap_info["prewarmed_game_ids"],
                submission_token=uuid4().hex,
                can_import_url=True,
                import_url_value=raw_url,
                import_title_value=custom_title or "",
                source_error={
                    "code": exc.code,
                    "retryable": exc.retryable,
                    "message": exc.message,
                },
            )
            status_code = 400 if exc.code == SOURCE_ERROR_INVALID_URL else 502
            return (
                render_template(
                    "generated/ballot.html",
                    view=view,
                    text_byte_limits={},
                ),
                status_code,
            )

        return redirect(
            url_for("generated.ballot", snapshot=snap.material_version),
            code=303,
        )

    @bp.post("/vote")
    def submit_vote():
        material_version = (request.form.get("material_version") or "").strip() or None
        submission_token = (request.form.get("submission_token") or "").strip() or None
        snap_info = _resolve_ballot_snapshot(material_version)
        question = snap_info["question"]
        valid_stance_ids = {item["id"] for item in question["stances"]}
        stance_id = (request.form.get("stance_id") or "").strip()
        raw_reason = request.form.get("reason")
        preview_mode = (request.form.get("preview_mode") or "ready").strip()

        try:
            clean_reason = normalize_reason(raw_reason)
        except TypeError:
            clean_reason = None

        if stance_id not in valid_stance_ids:
            view = build_ballot_view(
                question,
                selected_stance_id=None,
                reason_text=raw_reason or "",
                preview_mode=preview_mode,
                preview_modes=PREVIEW_MODES if store.is_preview else (),
                is_preview=store.is_preview,
                material_version=snap_info["material_version"],
                source_mode=snap_info["source_mode"],
                evidence_count=snap_info["evidence_count"],
                cache_hit=snap_info["cache_hit"],
                has_prewarmed_debut=snap_info["has_prewarmed_debut"],
                prewarmed_game_ids=snap_info["prewarmed_game_ids"],
                submission_token=submission_token or uuid4().hex,
                can_import_url=callable(getattr(store, "load_question_url", None)),
            )
            return (
                render_template(
                    "generated/ballot.html",
                    view=view,
                    text_byte_limits={},
                    form_error="请先选一项，再换位入戏。",
                    error_section="ballot",
                ),
                400,
            )

        try:
            req_id = _call_register_vote(
                stance_id=stance_id,
                reason=clean_reason,
                preview_mode=preview_mode,
                material_version=snap_info["material_version"],
                idempotency_key=submission_token,
            )
        except Exception as exc:
            if type(exc).__name__ == "RequestConflictError":
                view = build_ballot_view(
                    question,
                    selected_stance_id=stance_id,
                    reason_text=raw_reason or "",
                    preview_mode=preview_mode,
                    preview_modes=PREVIEW_MODES if store.is_preview else (),
                    is_preview=store.is_preview,
                    material_version=snap_info["material_version"],
                    source_mode=snap_info["source_mode"],
                    evidence_count=snap_info["evidence_count"],
                    cache_hit=snap_info["cache_hit"],
                    has_prewarmed_debut=snap_info["has_prewarmed_debut"],
                    prewarmed_game_ids=snap_info["prewarmed_game_ids"],
                    submission_token=uuid4().hex,
                    can_import_url=callable(getattr(store, "load_question_url", None)),
                )
                return (
                    render_template(
                        "generated/ballot.html",
                        view=view,
                        text_byte_limits={},
                        form_error="该提交标识已用于另一组选择，已刷新表单，请重新点击提交。",
                        error_section="ballot",
                    ),
                    409,
                )
            raise
        return redirect(url_for("generated.waiting", req_id=req_id), code=303)

    @bp.get("/waiting/<req_id>")
    def waiting(req_id: str):
        sub = store.get_submission(req_id)
        if sub is None:
            return _missing_submission_redirect()
        view = build_waiting_view(
            sub.question,
            sub.vote,
            request_id=req_id,
            preview_mode=sub.preview_mode,
            is_preview=store.is_preview,
            initial_status=str(sub.outcome.get("status") or "queued"),
        )
        return render_template(
            "generated/waiting.html",
            view=view,
            text_byte_limits={},
        )

    @bp.get("/api/status/<req_id>")
    def status_api(req_id: str):
        sub = store.get_submission(req_id)
        if sub is None:
            return jsonify({"ok": False, "error": "not_found"}), 404
        status = sub.outcome["status"]
        next_url = (
            url_for("generated.result", req_id=req_id)
            if status in TERMINAL_STATUSES
            else url_for("generated.waiting", req_id=req_id)
        )
        return jsonify(
            {
                "ok": True,
                "request_id": req_id,
                "status": status,
                "next_url": next_url,
            }
        )

    @bp.get("/result/<req_id>")
    def result(req_id: str):
        sub = store.get_submission(req_id)
        if sub is None:
            return _missing_submission_redirect()
        status = sub.outcome["status"]
        if status not in TERMINAL_STATUSES:
            return redirect(url_for("generated.waiting", req_id=req_id))
        if status == STATUS_READY:
            return redirect(url_for("generated.act1", req_id=req_id))
        if status == STATUS_INSUFFICIENT:
            view = build_gap_view(
                sub.question,
                sub.vote,
                sub.outcome,
                sub.sources_by_id,
                request_id=req_id,
                preview_mode=sub.preview_mode,
                is_preview=store.is_preview,
            )
            return render_template(
                "generated/gap.html",
                view=view,
                text_byte_limits={},
            )
        view = build_error_view(
            sub.question,
            sub.vote,
            sub.outcome,
            request_id=req_id,
            preview_mode=sub.preview_mode,
            is_preview=store.is_preview,
        )
        return render_template(
            "generated/error.html",
            view=view,
            text_byte_limits={},
        )

    @bp.get("/game/<req_id>/act1")
    def act1(req_id: str):
        sub = store.get_submission(req_id)
        if sub is None:
            return _missing_submission_redirect()
        if sub.outcome["status"] != STATUS_READY:
            return redirect(url_for("generated.result", req_id=req_id))
        view = build_act1_view(
            sub.question,
            sub.vote,
            sub.outcome,
            request_id=req_id,
            preview_mode=sub.preview_mode,
            is_preview=store.is_preview,
        )
        return render_template(
            "generated/act1.html",
            view=view,
            text_byte_limits={},
        )

    @bp.post("/game/<req_id>/act1")
    def act1_choose(req_id: str):
        sub = store.get_submission(req_id)
        if sub is None:
            return _missing_submission_redirect()
        if sub.outcome["status"] != STATUS_READY:
            return redirect(url_for("generated.result", req_id=req_id))
        opt1_id = (request.form.get("option_id") or "").strip()
        valid_ids = {opt["id"] for opt in sub.outcome["game"]["act1"]["options"]}
        if opt1_id not in valid_ids:
            flash("请选择第一幕的一个有效行动。")
            return redirect(url_for("generated.act1", req_id=req_id), code=303)
        recorder = getattr(store, "record_act1_choice", None)
        if callable(recorder):
            recorder(req_id, opt1_id)
        return redirect(
            url_for("generated.act2", req_id=req_id, opt1=opt1_id),
            code=303,
        )

    @bp.get("/game/<req_id>/act2")
    def act2(req_id: str):
        sub = store.get_submission(req_id)
        if sub is None:
            return _missing_submission_redirect()
        if sub.outcome["status"] != STATUS_READY:
            return redirect(url_for("generated.result", req_id=req_id))
        opt1_id = (request.args.get("opt1") or "").strip()
        if not opt1_id and isinstance(sub.progress, Mapping):
            opt1_id = str(sub.progress.get("opt1_id") or "")
        view = build_act2_view(
            sub.question,
            sub.vote,
            sub.outcome,
            opt1_id,
            request_id=req_id,
            preview_mode=sub.preview_mode,
            is_preview=store.is_preview,
        )
        if view is None:
            flash("请先完成第一幕的选择，再进入第二幕。")
            return redirect(url_for("generated.act1", req_id=req_id))
        return render_template(
            "generated/act2.html",
            view=view,
            text_byte_limits={},
        )

    @bp.post("/game/<req_id>/act2")
    def act2_choose(req_id: str):
        sub = store.get_submission(req_id)
        if sub is None:
            return _missing_submission_redirect()
        if sub.outcome["status"] != STATUS_READY:
            return redirect(url_for("generated.result", req_id=req_id))
        opt1_id = (request.form.get("opt1") or "").strip()
        opt2_id = (request.form.get("option_id") or "").strip()
        act2_view = build_act2_view(
            sub.question,
            sub.vote,
            sub.outcome,
            opt1_id,
            request_id=req_id,
            preview_mode=sub.preview_mode,
            is_preview=store.is_preview,
        )
        if act2_view is None:
            flash("第一幕行动编号无效，请重新选择。")
            return redirect(url_for("generated.act1", req_id=req_id), code=303)
        valid_opt2 = {opt["id"] for opt in act2_view["act2"]["options"]}
        if opt2_id not in valid_opt2:
            flash("请选择第二幕的一个有效行动。")
            return redirect(
                url_for("generated.act2", req_id=req_id, opt1=opt1_id),
                code=303,
            )
        recorder = getattr(store, "record_act2_choice", None)
        if callable(recorder):
            recorder(req_id, opt1_id, opt2_id)
        return redirect(
            url_for("generated.ending", req_id=req_id, opt1=opt1_id, opt2=opt2_id),
            code=303,
        )

    @bp.get("/game/<req_id>/ending")
    def ending(req_id: str):
        sub = store.get_submission(req_id)
        if sub is None:
            return _missing_submission_redirect()
        if sub.outcome["status"] != STATUS_READY:
            return redirect(url_for("generated.result", req_id=req_id))
        opt1_id = (request.args.get("opt1") or "").strip()
        opt2_id = (request.args.get("opt2") or "").strip()
        if (not opt1_id or not opt2_id) and isinstance(sub.progress, Mapping):
            opt1_id = opt1_id or str(sub.progress.get("opt1_id") or "")
            opt2_id = opt2_id or str(sub.progress.get("opt2_id") or "")
        view = build_ending_view(
            sub.question,
            sub.vote,
            sub.outcome,
            opt1_id,
            opt2_id,
            request_id=req_id,
            preview_mode=sub.preview_mode,
            is_preview=store.is_preview,
        )
        if view is None:
            flash("路径节点参数不完整，已回到第一幕。")
            return redirect(url_for("generated.act1", req_id=req_id))
        return render_template(
            "generated/ending.html",
            view=view,
            text_byte_limits={},
        )

    @bp.post("/retry/<req_id>")
    def retry(req_id: str):
        updated_id = store.retry_submission(req_id)
        if updated_id is None:
            return _missing_submission_redirect()
        return redirect(url_for("generated.waiting", req_id=updated_id), code=303)

    @bp.get("/preview/gap")
    def preview_gap():
        gap_payload = build_preview_gap_payload()
        sources_by_id = build_preview_gap_sources()
        view = build_gap_view(
            GAP_EXAMPLE_01_INPUT["question"],
            GAP_EXAMPLE_01_INPUT["vote"],
            gap_payload,
            sources_by_id,
            request_id=gap_payload["request_id"],
            preview_mode="gap",
            is_preview=True,
        )
        return render_template(
            "generated/gap.html",
            view=view,
            text_byte_limits={},
        )

    @bp.get("/preview/error/<error_code>")
    def preview_error(error_code: str):
        question, vote = _current_vote_or_default()
        err_payload = build_preview_error_payload(error_code)
        view = build_error_view(
            question,
            vote,
            err_payload,
            request_id=err_payload["request_id"],
            preview_mode=err_payload["error"]["code"],
            is_preview=True,
        )
        return render_template(
            "generated/error.html",
            view=view,
            text_byte_limits={},
        )

    @bp.get("/preview/theater-slots")
    def preview_theater_slots():
        view = {
            "title": "小剧场美工素材接口预览",
            "fictional_note": FICTIONAL_NOTE,
            "is_preview": True,
            "preview_mode": "theater_slots",
            "request_id": None,
            "curtain_open": False,
            "curtain_label": "",
            "stage_tag": "SLOTS",
        }
        return render_template(
            "generated/theater_slots.html",
            view=view,
            text_byte_limits={},
        )

    @bp.get("/api/theater-manifest")
    def theater_manifest_api():
        return jsonify({"ok": True, **build_theater_context()})

    return bp
