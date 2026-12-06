"""高额彩礼首演已核材料快照（curated 模式，不消耗知乎搜索额度）。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict

from generation.presets import HIGH_BRIDE_PRICE_EVIDENCE, HIGH_BRIDE_PRICE_QUESTION
from sources.models import MaterialSnapshot, SOURCE_MODE_CURATED

CURATED_DEBUT_QUESTION_ID = "1905619148186317842"
CURATED_DEBUT_URL = f"https://www.zhihu.com/question/{CURATED_DEBUT_QUESTION_ID}"
CURATED_DEBUT_VERSION = "bride-price-checked-v1"

CURATED_DEBUT_BACKGROUND = (
    "婚前谈彩礼，两边常卡在同一件事上：一边觉得“说好之后会回礼或退还，婚前就该按约定先凑齐”；"
    "另一边觉得“眼下要挪装修款或四处借钱，凑不齐就该先重谈”。"
)


def build_curated_debut_question() -> Dict[str, Any]:
    question = deepcopy(HIGH_BRIDE_PRICE_QUESTION)
    question["background"] = CURATED_DEBUT_BACKGROUND
    return question


def is_curated_debut_url(canonical_url: str) -> bool:
    return canonical_url.rstrip("/") == CURATED_DEBUT_URL


def get_curated_debut_snapshot() -> MaterialSnapshot:
    """返回首演高额彩礼已核材料 e1-e5 的不可变快照副本。"""
    return MaterialSnapshot(
        material_version=CURATED_DEBUT_VERSION,
        canonical_url=CURATED_DEBUT_URL,
        source_mode=SOURCE_MODE_CURATED,
        question=build_curated_debut_question(),
        evidence=deepcopy(HIGH_BRIDE_PRICE_EVIDENCE),
        cache_hit=True,
    )
