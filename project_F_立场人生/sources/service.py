"""取材服务：统一调度首演已核快照、SQLite 缓存与知乎在线取材。"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional, Protocol

from sources.curated import get_curated_debut_snapshot, is_curated_debut_url
from sources.models import (
    MaterialSnapshot,
    SOURCE_MODE_ZHIHU_ONLINE,
)
from sources.zhihu_cli import ZhihuCLIAdapter, normalize_zhihu_question_url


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
) -> Dict[str, Any]:
    """为在线取材的陌生知乎问题组装首票题面与默认双方立场。"""
    clean_title = (title or "").strip() or f"知乎问题 #{question_id}"
    if evidence_count > 0:
        background = (
            f"已通过知乎开放平台抓取到该问题下 {evidence_count} 条可回查回答片段。"
            "请先凭你此刻的直觉投出首票，随后进入另一方的处境。"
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


class SourceService:
    """统一入口：首演题走 curated 零额度，陌生链接走 SQLite 缓存 + zhihu-cli。"""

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

        detected_title, evidence = self.zhihu_adapter.fetch_question_answers(
            canonical_url,
            question_id=qid,
            limit=answer_limit,
        )
        final_title = (custom_title or "").strip() or detected_title
        question = build_online_question(
            canonical_url=canonical_url,
            question_id=qid,
            title=final_title,
            evidence_count=len(evidence),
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
