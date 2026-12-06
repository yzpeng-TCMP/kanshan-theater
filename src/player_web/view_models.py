"""节点视图组装器：严格隔离当前节点可见字段，不向浏览器泄露未选分支或未来结局。"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence, Union

from generation.contracts import normalize_reason

FICTIONAL_NOTE = "当事人的原话出处、有依据推演与演练设定均按节点分别标明。"

# 具体角色预告只用于对应的已核首演剧本。
_DEBUT_CAST_HINTS: Mapping[str, str] = {
    "game_debut_pay_v6_9a33": "换位演男方（理由留空即开）：你站先凑齐，开演后换你来当要挪8.8万装修款、还不知回礼多少的筹款男方。",
    "game_debut_talk_e2_v6": "换位演女方（理由留空即开）：你站先重谈，开演后换你来当另一户家庭的女方——已讲清58.8万会退还，却夹在父亲提数与男方借不到钱之间。",
    "game_debut_pay_v5_9a33": "换位演男方（理由留空即开）：你站先凑齐，开演后换你来当要挪8.8万装修款、还不知回礼多少的筹款男方。",
    "game_debut_talk_e2_v5": "换位演女方（理由留空即开）：你站先重谈，开演后换你来当另一户家庭的女方——已讲清58.8万会退还，却夹在父亲提数与男方借不到钱之间。",
}

CLAIM_KIND_LABELS: Mapping[str, str] = {
    "reported": "当事人自述",
    "inferred": "有依据推演",
    "setting": "演练设定",
}

EVIDENCE_KIND_LABELS: Mapping[str, str] = {
    "original_excerpt": "原文节选",
    "checked_paraphrase": "已核转述",
    "search_summary": "搜索摘要",
}

GAP_TYPE_LABELS: Mapping[str, str] = {
    "perspective": "缺少视角顾虑依据",
    "first_choice": "缺少第一幕取舍依据",
    "later_constraint": "缺少第二幕承接依据",
}

ERROR_TITLE_MAP: Mapping[str, str] = {
    "configuration_error": "模型配置未就绪，暂无法生成",
    "invalid_input": "提交的题面或参数无效",
    "timeout": "模型响应超时，可保留首票重试",
    "rate_limited": "当前请求较频繁，触发限流",
    "provider_unavailable": "模型服务暂时不可用",
    "invalid_output": "生成结果未通过结构与来源校验",
}


def _stance_label_map(question: Mapping[str, Any]) -> Dict[str, str]:
    return {item["id"]: item["label"] for item in question.get("stances", ())}


def _build_vote_info(
    question: Mapping[str, Any],
    vote: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    stances = _stance_label_map(question)
    stance_id = (vote or {}).get("stance_id") or ""
    raw_reason = (vote or {}).get("reason")
    try:
        clean_reason = normalize_reason(raw_reason)
    except TypeError:
        clean_reason = None
    return {
        "stance_id": stance_id,
        "stance_label": stances.get(stance_id, stance_id or "未选择"),
        "reason": clean_reason,
        "has_reason": clean_reason is not None,
    }


def _annotate_claims(
    claim_ids: Sequence[str],
    claims_by_id: Mapping[str, Mapping[str, Any]],
    sources_by_id: Mapping[str, Mapping[str, Any]],
    *,
    include_source_links: bool,
) -> List[Dict[str, Any]]:
    annotated: List[Dict[str, Any]] = []
    for cid in claim_ids:
        claim = claims_by_id.get(cid)
        if not claim:
            continue
        kind = claim["kind"]
        src_refs: List[Dict[str, Any]] = []
        for eid in claim.get("evidence_ids", ()):
            src = sources_by_id.get(eid)
            if src:
                ref: Dict[str, Any] = {
                    "id": eid,
                    "attribution": src["attribution"],
                    "kind_label": EVIDENCE_KIND_LABELS.get(src["kind"], src["kind"]),
                }
                if include_source_links:
                    ref["url"] = src["url"]
                src_refs.append(ref)
        annotated.append(
            {
                "id": cid,
                "text": claim["text"],
                "kind": kind,
                "kind_label": CLAIM_KIND_LABELS.get(kind, kind),
                "basis": claim.get("basis"),
                "sources": src_refs,
            }
        )
    return annotated


def _merge_dedup_claims(
    stage_groups: Sequence[tuple[str, Sequence[str]]],
    claims_by_id: Mapping[str, Mapping[str, Any]],
    sources_by_id: Mapping[str, Mapping[str, Any]],
    *,
    include_source_links: bool,
) -> List[Dict[str, Any]]:
    """按阶段顺序去重合并主张，保留所属阶段列表避免页面重复展开。"""
    merged: List[Dict[str, Any]] = []
    seen: set[str] = set()
    stages_map: Dict[str, List[str]] = {}
    for stage_label, cids in stage_groups:
        for cid in cids:
            stages_map.setdefault(cid, [])
            if stage_label not in stages_map[cid]:
                stages_map[cid].append(stage_label)
            if cid in seen:
                continue
            seen.add(cid)
            annotated = _annotate_claims(
                [cid],
                claims_by_id,
                sources_by_id,
                include_source_links=include_source_links,
            )
            if annotated:
                merged.append(annotated[0])
    for item in merged:
        item["stages"] = stages_map.get(item["id"], [])
    return merged


def _summarize_claim_kinds(claims: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """按固定顺序汇总本组去重主张涉及的类型标签（自述 / 推演 / 演练设定）。"""
    counts: Dict[str, int] = {}
    for claim in claims:
        kind = str(claim.get("kind") or "")
        if kind:
            counts[kind] = counts.get(kind, 0) + 1
    ordered_kinds = ("reported", "inferred", "setting")
    summary: List[Dict[str, Any]] = []
    for kind in ordered_kinds:
        if kind in counts:
            summary.append(
                {
                    "kind": kind,
                    "kind_label": CLAIM_KIND_LABELS.get(kind, kind),
                    "count": counts[kind],
                }
            )
    for kind, count in counts.items():
        if kind not in ordered_kinds:
            summary.append(
                {
                    "kind": kind,
                    "kind_label": CLAIM_KIND_LABELS.get(kind, kind),
                    "count": count,
                }
            )
    return summary


def _select_featured_source(
    path_sources: Sequence[Mapping[str, Any]],
    role_claim_ids: Sequence[str],
    ending_claim_ids: Sequence[str],
    claims_by_id: Mapping[str, Mapping[str, Any]],
) -> Optional[Dict[str, Any]]:
    """为终幕核心顾虑挑选本路径最相关的一条知乎原回答（多来源路径按实际引用匹配）。"""
    if not path_sources:
        return None
    if len(path_sources) == 1:
        return dict(path_sources[0])

    def _stage_scores(cids: Sequence[str]) -> Dict[str, int]:
        scores: Dict[str, int] = {}
        for cid in cids:
            claim = claims_by_id.get(cid)
            if not claim:
                continue
            weight = 2 if claim.get("kind") == "reported" else 1
            for eid in claim.get("evidence_ids", ()):
                scores[eid] = scores.get(eid, 0) + weight
        return scores

    role_scores = _stage_scores(role_claim_ids)
    ending_scores = _stage_scores(ending_claim_ids)

    best_idx = 0
    best_key = (-1, -1, -1, -1, -1, 0)
    for idx, src in enumerate(path_sources):
        sid = str(src["id"])
        is_strong = 1 if src.get("kind") in ("original_excerpt", "checked_paraphrase") else 0
        r_score = role_scores.get(sid, 0)
        e_score = ending_scores.get(sid, 0)
        total_hits = len(src.get("used_for") or ())
        rank_key = (is_strong, r_score + e_score, e_score, r_score, total_hits, -idx)
        if rank_key > best_key:
            best_key = rank_key
            best_idx = idx
    return dict(path_sources[best_idx])


def _base_view(
    *,
    title: str,
    is_preview: bool = True,
    preview_mode: str = "ready",
    request_id: Optional[str] = None,
    curtain_open: bool = False,
    curtain_label: str = "",
    stage_tag: str = "STAGE",
) -> Dict[str, Any]:
    return {
        "title": title,
        "fictional_note": FICTIONAL_NOTE,
        "is_preview": is_preview,
        "preview_mode": preview_mode,
        "request_id": request_id,
        "curtain_open": curtain_open,
        "curtain_label": curtain_label,
        "stage_tag": stage_tag,
    }


def build_ballot_view(
    question: Mapping[str, Any],
    *,
    selected_stance_id: Optional[str] = None,
    reason_text: str = "",
    preview_mode: str = "ready",
    preview_modes: Sequence[Mapping[str, str]] = (),
    is_preview: bool = True,
    material_version: str = "",
    source_mode: str = "curated",
    evidence_count: int = 0,
    cache_hit: bool = False,
    has_prewarmed_debut: bool = False,
    prewarmed_game_ids: Optional[Mapping[str, str]] = None,
    submission_token: str = "",
    can_import_url: bool = False,
    import_url_value: str = "",
    import_title_value: str = "",
    source_error: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """构造带题与首票页面的展示视图。"""
    view = _base_view(
        title=f"带题与首票 · {question['title']}",
        is_preview=is_preview,
        preview_mode=preview_mode,
    )
    has_prewarmed_debut = has_prewarmed_debut and source_mode == "curated"
    debut_cast_hints = {}
    if has_prewarmed_debut:
        debut_cast_hints = {
            stance_id: _DEBUT_CAST_HINTS[game_id]
            for stance_id, game_id in (prewarmed_game_ids or {}).items()
            if game_id in _DEBUT_CAST_HINTS
        }
    view.update(
        {
            "question": {
                "url": question["url"],
                "title": question["title"],
                "background": question.get("background") or "",
                "ballot_prompt": question["ballot_prompt"],
                "stances": list(question["stances"]),
            },
            "selected_stance_id": selected_stance_id,
            "reason_text": reason_text,
            "preview_modes": list(preview_modes),
            "material_version": material_version,
            "source_mode": source_mode,
            "evidence_count": evidence_count,
            "cache_hit": cache_hit,
            "has_prewarmed_debut": has_prewarmed_debut,
            "debut_cast_hints": debut_cast_hints,
            "submission_token": submission_token,
            "can_import_url": can_import_url,
            "import_url_value": import_url_value,
            "import_title_value": import_title_value,
            "source_error": dict(source_error) if source_error else None,
        }
    )
    return view


def build_waiting_view(
    question: Mapping[str, Any],
    vote: Mapping[str, Any],
    *,
    request_id: str,
    preview_mode: str = "ready",
    is_preview: bool = True,
    initial_status: str = "queued",
) -> Dict[str, Any]:
    """构造提交首票后的等待态视图。"""
    view = _base_view(
        title="正在准备你的两幕剧本",
        is_preview=is_preview,
        preview_mode=preview_mode,
        request_id=request_id,
    )
    view.update(
        {
            "question": {
                "title": question["title"],
                "url": question["url"],
            },
            "vote": _build_vote_info(question, vote),
            "initial_status": initial_status,
        }
    )
    return view


def _act1_situation_points(situation: Union[str, List[str]]) -> List[str]:
    return [situation] if isinstance(situation, str) else situation


def build_act1_view(
    question: Mapping[str, Any],
    vote: Mapping[str, Any],
    ready_payload: Mapping[str, Any],
    *,
    request_id: str,
    preview_mode: str = "ready",
    is_preview: bool = True,
) -> Dict[str, Any]:
    """只向第一幕模板暴露角色、当前处境、当幕主张标注与两个第一幕行动标签。"""
    game = ready_payload["game"]
    role = game["role"]
    act1 = game["act1"]
    claims_by_id = {c["id"]: c for c in game["claims"]}
    sources_by_id = {s["id"]: s for s in ready_payload["sources"]}
    stances = _stance_label_map(question)

    act1_claim_ids = list(dict.fromkeys(role["claim_ids"] + act1["claim_ids"]))
    merged_act1_claims = _annotate_claims(
        act1_claim_ids,
        claims_by_id,
        sources_by_id,
        include_source_links=False,
    )
    act1_claim_kinds = _summarize_claim_kinds(merged_act1_claims)
    situation = act1["situation"]
    legacy_perspective = None
    if isinstance(situation, str) and role["perspective"].strip() not in situation:
        legacy_perspective = role["perspective"]

    view = _base_view(
        title="第一幕 · 当下的抉择",
        is_preview=is_preview,
        preview_mode=preview_mode,
        request_id=request_id,
        curtain_open=True,
        curtain_label="第一幕 · 幕启",
        stage_tag="ACT I",
    )
    view.update(
        {
            "question": {
                "title": question["title"],
                "url": question["url"],
            },
            "vote": _build_vote_info(question, vote),
            "role": {
                "label": role["label"].removesuffix("（同一议题下的另一户家庭）"),
                "target_stance_id": role["target_stance_id"],
                "target_stance_label": stances.get(
                    role["target_stance_id"], role["target_stance_id"]
                ),
                "is_composite": bool(role["is_composite"]),
                "composite_note": role.get("composite_note")
                or (
                    "你将扮演一个根据多条知乎回答编排的角色，复盘可回看具体来源。"
                    if role["is_composite"]
                    else None
                ),
            },
            "act1": {
                "id": act1["id"],
                "situation_points": _act1_situation_points(situation),
                "legacy_perspective": legacy_perspective,
                "merged_claims": merged_act1_claims,
                "claim_kinds": act1_claim_kinds,
                "options": [
                    {"id": opt["id"], "label": opt["label"]}
                    for opt in act1["options"]
                ],
            },
        }
    )
    return view


def build_act2_view(
    question: Mapping[str, Any],
    vote: Mapping[str, Any],
    ready_payload: Mapping[str, Any],
    opt1_id: str,
    *,
    request_id: str,
    preview_mode: str = "ready",
    is_preview: bool = True,
) -> Optional[Dict[str, Any]]:
    """只向第二幕模板暴露所选分支的行动后变化、专属第二幕与两个新行动。"""
    game = ready_payload["game"]
    role = game["role"]
    act1 = game["act1"]
    chosen_opt1 = next(
        (opt for opt in act1["options"] if opt["id"] == opt1_id), None
    )
    if chosen_opt1 is None:
        return None

    claims_by_id = {c["id"]: c for c in game["claims"]}
    sources_by_id = {s["id"]: s for s in ready_payload["sources"]}
    stances = _stance_label_map(question)
    change = chosen_opt1["change"]
    act2 = chosen_opt1["act2"]

    merged_act2_claims = _merge_dedup_claims(
        [("第一步行动后变化", change["claim_ids"]), ("第二幕处境与约束", act2["claim_ids"])],
        claims_by_id,
        sources_by_id,
        include_source_links=False,
    )
    act2_claim_kinds = _summarize_claim_kinds(merged_act2_claims)

    view = _base_view(
        title="第二幕 · 变化后的权衡",
        is_preview=is_preview,
        preview_mode=preview_mode,
        request_id=request_id,
        curtain_open=True,
        curtain_label="第二幕 · 幕启",
        stage_tag="ACT II",
    )
    view.update(
        {
            "question": {
                "title": question["title"],
                "url": question["url"],
            },
            "vote": _build_vote_info(question, vote),
            "role": {
                "label": role["label"],
                "target_stance_label": stances.get(
                    role["target_stance_id"], role["target_stance_id"]
                ),
                "is_composite": bool(role["is_composite"]),
            },
            "chosen_opt1": {
                "id": chosen_opt1["id"],
            },
            "change": {
                "id": change["id"],
                "description": change["description"],
                "claims": _annotate_claims(
                    change["claim_ids"],
                    claims_by_id,
                    sources_by_id,
                    include_source_links=False,
                ),
            },
            "act2": {
                "id": act2["id"],
                "situation": act2["situation"],
                "constraint": act2["constraint"],
                "uses_change_id": act2["uses_change_id"],
                "claims": _annotate_claims(
                    act2["claim_ids"],
                    claims_by_id,
                    sources_by_id,
                    include_source_links=False,
                ),
                "merged_claims": merged_act2_claims,
                "claim_kinds": act2_claim_kinds,
                "options": [
                    {"id": opt["id"], "label": opt["label"]}
                    for opt in act2["options"]
                ],
            },
        }
    )
    return view


def build_ending_view(
    question: Mapping[str, Any],
    vote: Mapping[str, Any],
    ready_payload: Mapping[str, Any],
    opt1_id: str,
    opt2_id: str,
    *,
    request_id: str,
    preview_mode: str = "ready",
    is_preview: bool = True,
) -> Optional[Dict[str, Any]]:
    """构造结局与复盘页视图：回放本路径两幕并将关键顾虑与知乎原文一一对应。"""
    game = ready_payload["game"]
    role = game["role"]
    act1 = game["act1"]
    chosen_opt1 = next(
        (opt for opt in act1["options"] if opt["id"] == opt1_id), None
    )
    if chosen_opt1 is None:
        return None
    act2 = chosen_opt1["act2"]
    chosen_opt2 = next(
        (opt for opt in act2["options"] if opt["id"] == opt2_id), None
    )
    if chosen_opt2 is None:
        return None

    change = chosen_opt1["change"]
    ending = chosen_opt2["ending"]
    claims_by_id = {c["id"]: c for c in game["claims"]}
    sources_by_id = {s["id"]: s for s in ready_payload["sources"]}
    stances = _stance_label_map(question)

    stage_sources = [
        ("角色核心顾虑", role["claim_ids"]),
        ("第一幕处境", act1["claim_ids"]),
        ("第一步行动后变化", change["claim_ids"]),
        ("第二幕新处境与约束", act2["claim_ids"]),
        ("本路径后续结果", ending["claim_ids"]),
    ]

    path_claims: List[Dict[str, Any]] = []
    seen_claim_ids = set()
    claim_stages: Dict[str, List[str]] = {}
    for stage_label, cids in stage_sources:
        for cid in cids:
            claim_stages.setdefault(cid, [])
            if stage_label not in claim_stages[cid]:
                claim_stages[cid].append(stage_label)
            if cid in seen_claim_ids:
                continue
            seen_claim_ids.add(cid)
            annotated = _annotate_claims(
                [cid], claims_by_id, sources_by_id, include_source_links=True
            )
            if annotated:
                item = annotated[0]
                item["stages"] = claim_stages[cid]
                path_claims.append(item)
            else:
                pass

    for item in path_claims:
        item["stages"] = claim_stages[item["id"]]

    used_for_map: Dict[str, List[Dict[str, str]]] = {}
    ordered_source_ids: List[str] = []
    for item in path_claims:
        stage_summary = " / ".join(item["stages"])
        for src in item["sources"]:
            sid = src["id"]
            if sid not in used_for_map:
                used_for_map[sid] = []
                ordered_source_ids.append(sid)
            used_for_map[sid].append(
                {
                    "claim_id": item["id"],
                    "claim_text": item["text"],
                    "kind_label": item["kind_label"],
                    "stage_label": stage_summary,
                }
            )

    path_sources: List[Dict[str, Any]] = []
    for sid in ordered_source_ids:
        src = sources_by_id.get(sid)
        if not src:
            continue
        path_sources.append(
            {
                "id": src["id"],
                "url": src["url"],
                "attribution": src["attribution"],
                "account_id": src["account_id"],
                "text": src["text"],
                "kind": src["kind"],
                "kind_label": EVIDENCE_KIND_LABELS.get(src["kind"], src["kind"]),
                "time_note": src.get("time_note"),
                "limits": src.get("limits"),
                "used_for": used_for_map[sid],
            }
        )

    featured_source = _select_featured_source(
        path_sources,
        role["claim_ids"],
        ending["claim_ids"],
        claims_by_id,
    )

    view = _base_view(
        title="结局与复盘 · 回到原问题",
        is_preview=is_preview,
        preview_mode=preview_mode,
        request_id=request_id,
        curtain_open=True,
        curtain_label="终幕 · 谢幕复盘",
        stage_tag="CURTAIN CALL",
    )
    view.update(
        {
            "question": {
                "title": question["title"],
                "url": question["url"],
                "ballot_prompt": question["ballot_prompt"],
            },
            "vote": _build_vote_info(question, vote),
            "role": {
                "label": role["label"],
                "target_stance_label": stances.get(
                    role["target_stance_id"], role["target_stance_id"]
                ),
                "perspective": role["perspective"],
                "is_composite": bool(role["is_composite"]),
                "composite_note": role.get("composite_note"),
            },
            "chosen_opt1": {"id": chosen_opt1["id"], "label": chosen_opt1["label"]},
            "chosen_opt2": {"id": chosen_opt2["id"], "label": chosen_opt2["label"]},
            "replay": {
                "act1_situation_points": _act1_situation_points(act1["situation"]),
                "opt1_label": chosen_opt1["label"],
                "change_description": change["description"],
                "act2_situation": act2["situation"],
                "act2_constraint": act2["constraint"],
                "opt2_label": chosen_opt2["label"],
            },
            "ending": {
                "id": ending["id"],
                "result": ending["result"],
                "still_unknown": list(ending.get("still_unknown", ())),
            },
            "featured_source": featured_source,
            "path_claims": path_claims,
            "path_sources": path_sources,
        }
    )
    return view


def build_gap_view(
    question: Mapping[str, Any],
    vote: Mapping[str, Any],
    gap_payload: Mapping[str, Any],
    sources_by_id: Optional[Mapping[str, Mapping[str, Any]]] = None,
    *,
    request_id: str,
    preview_mode: str = "gap",
    is_preview: bool = True,
) -> Dict[str, Any]:
    """构造材料不足（insufficient_material）展示视图。"""
    src_map = dict(sources_by_id or {})
    supported_views: List[Dict[str, Any]] = []
    for item in gap_payload.get("supported", ()):
        refs = []
        for eid in item.get("evidence_ids", ()):
            src = src_map.get(eid)
            refs.append(
                {
                    "id": eid,
                    "attribution": src["attribution"] if src else eid,
                    "url": src["url"] if src else None,
                    "kind_label": (
                        EVIDENCE_KIND_LABELS.get(src["kind"], src["kind"])
                        if src
                        else ""
                    ),
                }
            )
        supported_views.append({"text": item["text"], "sources": refs})

    gaps_views = [
        {
            "type": gap["type"],
            "type_label": GAP_TYPE_LABELS.get(gap["type"], gap["type"]),
            "detail": gap["detail"],
            "impact": gap["impact"],
        }
        for gap in gap_payload.get("gaps", ())
    ]

    recoverable_sources: List[Dict[str, Any]] = []
    for sid in gap_payload.get("source_ids", ()):
        src = src_map.get(sid)
        if src:
            recoverable_sources.append(
                {
                    "id": sid,
                    "url": src["url"],
                    "attribution": src["attribution"],
                    "kind_label": EVIDENCE_KIND_LABELS.get(src["kind"], src["kind"]),
                    "text": src["text"],
                }
            )
        else:
            recoverable_sources.append(
                {
                    "id": sid,
                    "url": question["url"],
                    "attribution": f"片段 {sid}",
                    "kind_label": "原问题入口",
                    "text": "请点击原问题链接查看对应片段。",
                }
            )

    view = _base_view(
        title="材料还缺关键一环",
        is_preview=is_preview,
        preview_mode=preview_mode,
        request_id=request_id,
    )
    view.update(
        {
            "question": {
                "title": question["title"],
                "url": question["url"],
            },
            "vote": _build_vote_info(question, vote),
            "supported": supported_views,
            "gaps": gaps_views,
            "recoverable_sources": recoverable_sources,
        }
    )
    return view


def build_error_view(
    question: Mapping[str, Any],
    vote: Optional[Mapping[str, Any]],
    error_payload: Mapping[str, Any],
    *,
    request_id: str,
    preview_mode: str = "configuration_error",
    is_preview: bool = True,
) -> Dict[str, Any]:
    """构造技术错误（error）展示视图，区分配置错误与可重试故障。"""
    err = error_payload["error"]
    code = err["code"]
    retryable = bool(err["retryable"])
    is_config_error = code == "configuration_error"

    view = _base_view(
        title=ERROR_TITLE_MAP.get(code, "本次生成遇到技术问题"),
        is_preview=is_preview,
        preview_mode=preview_mode,
        request_id=request_id,
    )
    view.update(
        {
            "question": {
                "title": question["title"],
                "url": question["url"],
            },
            "vote": _build_vote_info(question, vote),
            "error": {
                "code": code,
                "headline": ERROR_TITLE_MAP.get(code, "本次生成遇到技术问题"),
                "retryable": retryable,
                "is_config_error": is_config_error,
                "is_invalid_input": code == "invalid_input",
                "message": err["message"],
            },
        }
    )
    return view
