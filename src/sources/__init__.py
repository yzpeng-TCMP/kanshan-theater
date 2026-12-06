"""《立场人生》知乎取材模块对外接口。"""

from sources.curated import (
    CURATED_DEBUT_QUESTION_ID,
    CURATED_DEBUT_URL,
    CURATED_DEBUT_VERSION,
    get_curated_debut_snapshot,
    is_curated_debut_url,
)
from sources.models import (
    SOURCE_ERROR_AUTH,
    SOURCE_ERROR_INVALID_URL,
    SOURCE_ERROR_RATE_LIMITED,
    SOURCE_ERROR_TIMEOUT,
    SOURCE_ERROR_UNAVAILABLE,
    SOURCE_ERROR_UPSTREAM,
    SOURCE_MODE_CURATED,
    SOURCE_MODE_ZHIHU_ONLINE,
    MaterialSnapshot,
    SourceError,
)
from sources.service import SnapshotStore, SourceService, build_online_question
from sources.zhihu_cli import (
    ZhihuCLIAdapter,
    normalize_zhihu_question_url,
    parse_answers_payload,
    parse_search_payload,
    resolve_zhihu_cli_command,
)

__all__ = [
    "CURATED_DEBUT_QUESTION_ID",
    "CURATED_DEBUT_URL",
    "CURATED_DEBUT_VERSION",
    "MaterialSnapshot",
    "SOURCE_ERROR_AUTH",
    "SOURCE_ERROR_INVALID_URL",
    "SOURCE_ERROR_RATE_LIMITED",
    "SOURCE_ERROR_TIMEOUT",
    "SOURCE_ERROR_UNAVAILABLE",
    "SOURCE_ERROR_UPSTREAM",
    "SOURCE_MODE_CURATED",
    "SOURCE_MODE_ZHIHU_ONLINE",
    "SnapshotStore",
    "SourceError",
    "SourceService",
    "ZhihuCLIAdapter",
    "build_online_question",
    "get_curated_debut_snapshot",
    "is_curated_debut_url",
    "normalize_zhihu_question_url",
    "parse_answers_payload",
    "parse_search_payload",
    "resolve_zhihu_cli_command",
]
