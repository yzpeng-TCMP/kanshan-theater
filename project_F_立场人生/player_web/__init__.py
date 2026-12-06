"""《立场人生》玩家网页模块（节点视图组装、脱敏预览样例与 Flask 蓝图）。"""

from player_web.blueprint import (
    PlayerBackend,
    PreviewSubmission,
    StaticPreviewBackend,
    build_theater_context,
    create_generated_blueprint,
)
from player_web.preview_samples import (
    ERROR_PREVIEW_CATALOG,
    HIGH_BRIDE_PRICE_BALLOT_QUESTION,
    PREVIEW_MODES,
    build_preview_error_payload,
    build_preview_gap_payload,
    build_preview_gap_sources,
    build_preview_ready_payload,
    get_preview_input_for_stance,
)
from player_web.theater_assets import DEFAULT_MANIFEST, resolve_theater_assets
from player_web.view_models import (
    build_act1_view,
    build_act2_view,
    build_ballot_view,
    build_ending_view,
    build_error_view,
    build_gap_view,
    build_waiting_view,
)

__all__ = [
    "DEFAULT_MANIFEST",
    "ERROR_PREVIEW_CATALOG",
    "HIGH_BRIDE_PRICE_BALLOT_QUESTION",
    "PREVIEW_MODES",
    "PlayerBackend",
    "PreviewSubmission",
    "StaticPreviewBackend",
    "build_act1_view",
    "build_act2_view",
    "build_ballot_view",
    "build_ending_view",
    "build_error_view",
    "build_gap_view",
    "build_preview_error_payload",
    "build_preview_gap_payload",
    "build_preview_gap_sources",
    "build_preview_ready_payload",
    "build_theater_context",
    "build_waiting_view",
    "create_generated_blueprint",
    "get_preview_input_for_stance",
    "resolve_theater_assets",
]
