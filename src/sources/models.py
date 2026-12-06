"""知乎取材模块的数据模型与上游错误定义。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

SOURCE_MODE_CURATED = "curated"
SOURCE_MODE_ZHIHU_ONLINE = "zhihu_online"

SOURCE_ERROR_INVALID_URL = "invalid_url"
SOURCE_ERROR_UNAVAILABLE = "zhihu_unavailable"
SOURCE_ERROR_AUTH = "zhihu_auth_error"
SOURCE_ERROR_RATE_LIMITED = "zhihu_rate_limited"
SOURCE_ERROR_TIMEOUT = "zhihu_timeout"
SOURCE_ERROR_UPSTREAM = "zhihu_upstream_error"


class SourceError(Exception):
    """取材阶段发生的可区分上游或输入错误（与“材料不足”严格区分）。"""

    def __init__(
        self,
        *,
        code: str,
        retryable: bool,
        message: str,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.message = message


@dataclass(frozen=True)
class MaterialSnapshot:
    """规范化的题目与带出处片段快照，直接供生成模块与持久层使用。"""

    material_version: str
    canonical_url: str
    source_mode: str
    question: Dict[str, Any]
    evidence: List[Dict[str, Any]]
    cache_hit: bool = False

    def to_generation_input(
        self,
        *,
        request_id: str,
        stance_id: str,
        reason: Optional[str],
    ) -> Dict[str, Any]:
        return {
            "request_id": request_id,
            "material_version": self.material_version,
            "question": dict(self.question),
            "vote": {"stance_id": stance_id, "reason": reason},
            "evidence": [dict(item) for item in self.evidence],
        }
