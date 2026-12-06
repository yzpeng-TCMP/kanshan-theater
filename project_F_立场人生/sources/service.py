"""取材服务：统一调度首演已核快照、SQLite 缓存与知乎在线取材（含 search zhihu 补全文）。"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Dict, List, Mapping, Optional, Protocol, Sequence, Set, Tuple

from generation.contracts import EVIDENCE_KIND_EXCERPT
from sources.curated import get_curated_debut_snapshot, is_curated_debut_url
from sources.models import (
    MaterialSnapshot,
    SOURCE_ERROR_AUTH,
    SOURCE_MODE_ZHIHU_ONLINE,
    SourceError,
)
from sources.zhihu_cli import (
    ZhihuCLIAdapter,
    canonicalize_item_dedup_key,
    extract_answer_token_from_url,
    normalize_zhihu_question_url,
)

logger = logging.getLogger(__name__)

_MAX_EVIDENCE_ITEMS = 10
_MIN_SAME_QUESTION_EXCERPTS = 3
_MAX_FALLBACK_EXCERPTS = 5
_SUMMARY_QUERY_MAX_CHARS = 30
_SUMMARY_QUERY_MIN_CHARS = 8


class SnapshotStore(Protocol):
    """材料快照缓存接口（由 storage.SQLiteRepository 实现，测试可用内存替身）。"""

    def get_snapshot_by_url(self, canonical_url: str) -> Optional[MaterialSnapshot]:
        ...

    def get_snapshot_by_version(self, material_version: str) -> Optional[MaterialSnapshot]:
        ...

    def save_snapshot(self, snapshot: MaterialSnapshot) -> None:
        ...


def build_online_question(
    *,
    canonical_url: str,
    question_id: str,
    title: Optional[str],
    evidence_count: int,
    excerpt_count: Optional[int] = None,
) -> Dict[str, Any]:
    """为在线取材的陌生知乎问题组装首票题面与默认双方立场。"""
    clean_title = (title or "").strip() or f"知乎问题 #{question_id}"
    resolved_excerpts = evidence_count if excerpt_count is None else excerpt_count
    if resolved_excerpts > 0:
        background = (
            f"已通过知乎开放平台抓取到该议题下 {evidence_count} 条可回查片段"
            f"（含 {resolved_excerpts} 条回答正文节选）。请先凭你此刻的直觉投出首票，随后进入另一方的处境。"
        )
    elif evidence_count > 0:
        background = (
            f"已访问该知乎问题并取回 {evidence_count} 条回答摘要，但未获取到可用于编排的回答正文节选。"
            "投出首票后系统将如实指出材料缺口并保留原回答链接。"
        )
    else:
        background = (
            "已访问该知乎问题，但未取到可用于编排的回答正文片段。"
            "投出首票后系统将如实指出材料缺口并保留原问题入口。"
        )
    return {
        "url": canonical_url,
        "title": clean_title,
        "background": background,
        "ballot_prompt": "针对这个知乎问题，你此刻更倾向哪一边？",
        "stances": [
            {"id": "side_support", "label": "支持/倾向题面中的做法或观点"},
            {"id": "side_oppose", "label": "反对/倾向质疑或换一种做法"},
        ],
    }


def _compute_online_version(question_id: str, evidence: List[Dict[str, Any]]) -> str:
    digest = hashlib.sha256(
        json.dumps(evidence, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()[:10]
    return f"zhihu-q{question_id}-{digest}"


def _extract_summary_query(answers_evidence: Sequence[Mapping[str, Any]]) -> str:
    for item in answers_evidence:
        text = " ".join(str(item.get("text") or "").split()).strip(" \"'“”‘’")
        if len(text) >= _SUMMARY_QUERY_MIN_CHARS:
            return text[:_SUMMARY_QUERY_MAX_CHARS].strip()
    return ""


def _select_fallback_search_query(
    *,
    custom_title: Optional[str],
    detected_title: Optional[str],
    canonical_url: str,
    question_id: str,
    answers_evidence: Sequence[Mapping[str, Any]],
) -> str:
    """为单次 search zhihu 补全挑选最优查询词：优先标题，无标题时优先首条摘要前 30 字，空结果退回问题链接。"""
    for candidate in (custom_title, detected_title):
        cleaned = " ".join((candidate or "").split()).strip()
        if cleaned:
            return cleaned
    summary_query = _extract_summary_query(answers_evidence)
    if summary_query:
        return summary_query
    return canonical_url or question_id


def _evidence_dedup_key(item: Mapping[str, Any]) -> str:
    url = str(item.get("url") or "")
    account_id = str(item.get("account_id") or "")
    token = ""
    if account_id.startswith("zhihu-answer-"):
        token = account_id[len("zhihu-answer-") :]
    elif account_id.startswith("zhihu-search-"):
        token = account_id[len("zhihu-search-") :]
    return canonicalize_item_dedup_key(url, token)


def _merge_answers_and_search(
    *,
    canonical_url: str,
    question_id: str,
    answers_evidence: Sequence[Mapping[str, Any]],
    search_items: Sequence[Mapping[str, Any]],
    detected_title: Optional[str],
) -> Tuple[Optional[str], List[Dict[str, Any]]]:
    """合并 question answers 与 search zhihu 结果：同题正文优先、去重并升级摘要、自动补全标题。"""
    known_answer_tokens: Set[str] = set()
    for ans in answers_evidence:
        tok = extract_answer_token_from_url(str(ans.get("url") or ""))
        if tok:
            known_answer_tokens.add(tok)

    same_question: List[Mapping[str, Any]] = []
    related: List[Mapping[str, Any]] = []
    for item in search_items:
        item_qid = item.get("question_id")
        item_tok = item.get("answer_token") or item.get("content_id")
        if item_qid == question_id or (
            isinstance(item_tok, str) and item_tok in known_answer_tokens
        ):
            same_question.append(item)
        else:
            related.append(item)

    resolved_title = detected_title
    if not resolved_title:
        for item in same_question:
            if item.get("title"):
                resolved_title = str(item["title"])
                break
    if not resolved_title:
        for item in related:
            if item.get("title") and item.get("question_id") in (None, question_id):
                resolved_title = str(item["title"])
                break

    merged: List[Dict[str, Any]] = []
    seen_keys: Set[str] = set()

    def _append_search_excerpt(
        item: Mapping[str, Any], *, is_same_question: bool
    ) -> None:
        text = str(item.get("text") or "").strip()
        if not text:
            return
        url = str(item.get("url") or "").strip() or canonical_url
        token = str(
            item.get("answer_token") or item.get("content_id") or f"{question_id}-{len(merged) + 1}"
        )
        key = canonicalize_item_dedup_key(url, token)
        if key and key in seen_keys:
            return
        if key:
            seen_keys.add(key)

        author = str(item.get("author_name") or "").strip()
        attribution = author if author else f"知乎答主 #{len(merged) + 1}"
        if is_same_question:
            account_id = f"zhihu-answer-{token}"
            limits = "来自知乎站内搜索返回的同题回答正文节选，未包含完整上下文或后续更新。"
        else:
            account_id = f"zhihu-search-{token}"
            limits = "来自知乎站内搜索返回的高相关讨论节选（非原问题全文），复盘请结合原链接核查。"

        merged.append(
            {
                "id": "",
                "url": url,
                "attribution": attribution,
                "account_id": account_id,
                "kind": EVIDENCE_KIND_EXCERPT,
                "text": text,
                "limits": limits,
            }
        )

    # 1. 同题回答正文节选优先（按赞同数降序，保留同分原始相关序）
    same_q_excerpts = sorted(
        (item for item in same_question if item.get("text")),
        key=lambda x: int(x.get("vote_up_count") or 0),
        reverse=True,
    )
    for item in same_q_excerpts:
        if len(merged) >= _MAX_EVIDENCE_ITEMS:
            break
        _append_search_excerpt(item, is_same_question=True)

    # 2. 若同题正文不足 3 条，补充高相关回答/文章节选作为支撑（不覆盖同题顺序）
    if len(merged) < _MIN_SAME_QUESTION_EXCERPTS:
        related_excerpts = sorted(
            (item for item in related if item.get("text")),
            key=lambda x: (
                0 if x.get("content_type") in ("answer", "article", "") else 1,
                -int(x.get("vote_up_count") or 0),
            ),
        )
        for item in related_excerpts:
            if len(merged) >= _MAX_FALLBACK_EXCERPTS:
                break
            _append_search_excerpt(item, is_same_question=False)

    # 3. 合并 question answers 中未被升级替代的条目（保留原链接，不编造正文）
    for ans in answers_evidence:
        if len(merged) >= _MAX_EVIDENCE_ITEMS:
            break
        key = _evidence_dedup_key(ans)
        if key and key in seen_keys:
            continue
        if key:
            seen_keys.add(key)
        entry: Dict[str, Any] = {
            "id": "",
            "url": str(ans["url"]),
            "attribution": str(ans["attribution"]),
            "account_id": str(ans["account_id"]),
            "kind": str(ans["kind"]),
            "text": str(ans["text"]),
        }
        if ans.get("time_note") is not None:
            entry["time_note"] = ans["time_note"]
        if ans.get("limits") is not None:
            entry["limits"] = ans["limits"]
        merged.append(entry)

    # 4. 统一重排顺序编号 e1..eN
    for idx, entry in enumerate(merged, start=1):
        entry["id"] = f"e{idx}"

    return resolved_title, merged


class SourceService:
    """统一入口：首演题走 curated 零额度，陌生链接走 SQLite 缓存 + zhihu-cli（含 search 补全文）。"""

    def __init__(
        self,
        *,
        store: Optional[SnapshotStore] = None,
        zhihu_adapter: Optional[ZhihuCLIAdapter] = None,
    ) -> None:
        self.store = store
        self.zhihu_adapter = zhihu_adapter or ZhihuCLIAdapter()

    def get_debut_snapshot(self) -> MaterialSnapshot:
        snapshot = get_curated_debut_snapshot()
        if self.store is not None:
            self.store.save_snapshot(snapshot)
        return snapshot

    def get_by_version(self, material_version: str) -> Optional[MaterialSnapshot]:
        debut = get_curated_debut_snapshot()
        if material_version == debut.material_version:
            if self.store is not None:
                self.store.save_snapshot(debut)
            return debut
        if self.store is not None:
            return self.store.get_snapshot_by_version(material_version)
        return None

    def load_question_url(
        self,
        raw_url: str,
        *,
        custom_title: Optional[str] = None,
        force_refresh: bool = False,
        answer_limit: int = 10,
        search_count: int = 10,
    ) -> MaterialSnapshot:
        canonical_url, qid = normalize_zhihu_question_url(raw_url)
        if is_curated_debut_url(canonical_url):
            return self.get_debut_snapshot()

        if not force_refresh and self.store is not None:
            cached = self.store.get_snapshot_by_url(canonical_url)
            if cached is not None:
                return MaterialSnapshot(
                    material_version=cached.material_version,
                    canonical_url=cached.canonical_url,
                    source_mode=cached.source_mode,
                    question=cached.question,
                    evidence=cached.evidence,
                    cache_hit=True,
                )

        clean_custom_title = (custom_title or "").strip() or None
        detected_title, answers_evidence = self.zhihu_adapter.fetch_question_answers(
            canonical_url,
            question_id=qid,
            limit=answer_limit,
        )

        has_excerpt = any(
            item.get("kind") == EVIDENCE_KIND_EXCERPT for item in answers_evidence
        )
        has_title = bool(clean_custom_title or detected_title)

        evidence = list(answers_evidence)
        if not has_excerpt or not has_title:
            search_query = _select_fallback_search_query(
                custom_title=clean_custom_title,
                detected_title=detected_title,
                canonical_url=canonical_url,
                question_id=qid,
                answers_evidence=answers_evidence,
            )
            try:
                search_items = self.zhihu_adapter.search_zhihu(
                    search_query, count=search_count
                )
            except SourceError as exc:
                if exc.code == SOURCE_ERROR_AUTH or not answers_evidence:
                    raise
                logger.warning(
                    "zhihu_search_fallback_degraded qid=%s code=%s", qid, exc.code
                )
                search_items = []

            if search_items:
                detected_title, evidence = _merge_answers_and_search(
                    canonical_url=canonical_url,
                    question_id=qid,
                    answers_evidence=answers_evidence,
                    search_items=search_items,
                    detected_title=detected_title,
                )

        final_title = clean_custom_title or detected_title
        excerpt_count = sum(
            1 for item in evidence if item.get("kind") == EVIDENCE_KIND_EXCERPT
        )
        question = build_online_question(
            canonical_url=canonical_url,
            question_id=qid,
            title=final_title,
            evidence_count=len(evidence),
            excerpt_count=excerpt_count,
        )
        version = _compute_online_version(qid, evidence)
        snapshot = MaterialSnapshot(
            material_version=version,
            canonical_url=canonical_url,
            source_mode=SOURCE_MODE_ZHIHU_ONLINE,
            question=question,
            evidence=evidence,
            cache_hit=False,
        )
        if self.store is not None:
            self.store.save_snapshot(snapshot)
        return snapshot
