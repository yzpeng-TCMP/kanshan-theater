"""模拟小剧场美工素材槽位解析器：自动探测 static/generated/theater 下的静态图与 GIF。"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

_DEFAULT_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
_THEATER_SUBDIR = Path("generated") / "theater"

_STAGE_EXTS: Tuple[str, ...] = (".png", ".webp", ".svg", ".jpg", ".jpeg")
_TRANSITION_EXTS: Tuple[str, ...] = (".gif", ".webp", ".apng", ".png")

DEFAULT_MANIFEST: Dict[str, Any] = {
    "version": 1,
    "stage": {
        "proscenium_top": {
            "file": "stage/proscenium_top.png",
            "alt": "小剧场顶部舞台拱顶与帷幔装饰",
            "recommended_size": "760x120 px (透明底 PNG/SVG/WebP)",
            "usage": "非对话框顶部舞台横幅",
        },
        "stage_bg": {
            "file": "stage/stage_bg.png",
            "alt": "小剧场外围背景纹理",
            "recommended_size": "400x400 px 可平铺或 1080x1920 px 低对比度纹理",
            "usage": "正文卡片之外的暗场舞台背景",
        },
        "wing_left": {
            "file": "stage/wing_left.png",
            "alt": "舞台左侧翼装饰",
            "recommended_size": "160x720 px (透明底 PNG/SVG/WebP)",
            "usage": "舞台左侧装饰边栏",
        },
        "wing_right": {
            "file": "stage/wing_right.png",
            "alt": "舞台右侧翼装饰",
            "recommended_size": "160x720 px (透明底 PNG/SVG/WebP)",
            "usage": "舞台右侧装饰边栏",
        },
        "curtain_left": {
            "file": "stage/curtain_left.png",
            "alt": "左侧开演幕布",
            "recommended_size": "540x1200 px (PNG/WebP)",
            "usage": "进入某一幕时向左拉开的左侧幕布",
        },
        "curtain_right": {
            "file": "stage/curtain_right.png",
            "alt": "右侧开演幕布",
            "recommended_size": "540x1200 px (PNG/WebP)",
            "usage": "进入某一幕时向右拉开的右侧幕布",
        },
        "ticket_emblem": {
            "file": "stage/ticket_emblem.png",
            "alt": "小剧场戏票徽记",
            "recommended_size": "128x128 px (透明底 PNG/SVG/WebP)",
            "usage": "带题投首票与等待页的戏票角标",
        },
        "stage_divider": {
            "file": "stage/stage_divider.png",
            "alt": "幕间几何分隔纹样",
            "recommended_size": "640x40 px (透明底 PNG/SVG/WebP)",
            "usage": "非对话框模块之间的剧场分隔饰条",
        },
    },
    "transitions": {
        "enter_act1": {
            "file": "transitions/enter_act1.gif",
            "alt": "第一幕开演转场动画",
            "caption": "幕光亮起，正在走入第一幕……",
            "duration_ms": 1350,
            "recommended_size": "480x360 px 或 480x480 px (GIF/WebP, 1.0-1.8s)",
        },
        "enter_act2": {
            "file": "transitions/enter_act2.gif",
            "alt": "第二幕换幕转场动画",
            "caption": "场景切换中，正在进入第二幕……",
            "duration_ms": 1350,
            "recommended_size": "480x360 px 或 480x480 px (GIF/WebP, 1.0-1.8s)",
        },
        "enter_ending": {
            "file": "transitions/enter_ending.gif",
            "alt": "终幕谢幕与复盘转场动画",
            "caption": "灯光回亮，正在进入终幕复盘……",
            "duration_ms": 1350,
            "recommended_size": "480x360 px 或 480x480 px (GIF/WebP, 1.0-1.8s)",
        },
    },
}


def _load_manifest_data(theater_root: Path) -> Dict[str, Any]:
    manifest = deepcopy(DEFAULT_MANIFEST)
    manifest_file = theater_root / "manifest.json"
    if not manifest_file.is_file():
        return manifest
    try:
        loaded = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return manifest
    if not isinstance(loaded, Mapping):
        return manifest

    for group_name in ("stage", "transitions"):
        group_override = loaded.get(group_name)
        if not isinstance(group_override, Mapping):
            continue
        target_group = manifest[group_name]
        for slot_id, spec in group_override.items():
            if isinstance(slot_id, str) and isinstance(spec, Mapping):
                merged = dict(target_group.get(slot_id, {}))
                merged.update(spec)
                target_group[slot_id] = merged
    return manifest


def _resolve_relative_asset(
    theater_root: Path,
    configured_rel: str,
    folder: str,
    slot_id: str,
    fallback_exts: Tuple[str, ...],
) -> Optional[str]:
    """优先检查 manifest 指定路径，否则按槽位同名多扩展名自动探测。"""
    resolved_root = theater_root.resolve()
    candidates = []
    if configured_rel:
        candidates.append(configured_rel.lstrip("/"))
    for ext in fallback_exts:
        rel = f"{folder}/{slot_id}{ext}"
        if rel not in candidates:
            candidates.append(rel)

    for rel in candidates:
        candidate_path = (theater_root / rel).resolve()
        try:
            candidate_path.relative_to(resolved_root)
        except ValueError:
            continue
        if candidate_path.is_file():
            return rel
    return None


def resolve_theater_assets(
    static_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """解析全部舞台静态图与转场 GIF 槽位，返回可直接供模板和 API 使用的字典。"""
    base_static = static_dir or _DEFAULT_STATIC_DIR
    theater_root = base_static / _THEATER_SUBDIR
    manifest = _load_manifest_data(theater_root)

    stage_slots: Dict[str, Dict[str, Any]] = {}
    for slot_id, spec in manifest["stage"].items():
        configured_file = str(spec.get("file") or f"stage/{slot_id}.png")
        found_rel = _resolve_relative_asset(
            theater_root, configured_file, "stage", slot_id, _STAGE_EXTS
        )
        static_filename = (
            f"generated/theater/{found_rel}" if found_rel is not None else None
        )
        stage_slots[slot_id] = {
            "id": slot_id,
            "exists": found_rel is not None,
            "expected_file": f"static/generated/theater/{configured_file}",
            "actual_file": (
                f"static/generated/theater/{found_rel}" if found_rel else None
            ),
            "static_filename": static_filename,
            "alt": str(spec.get("alt") or slot_id),
            "recommended_size": str(spec.get("recommended_size") or ""),
            "usage": str(spec.get("usage") or ""),
        }

    transitions: Dict[str, Dict[str, Any]] = {}
    for slot_id, spec in manifest["transitions"].items():
        configured_file = str(spec.get("file") or f"transitions/{slot_id}.gif")
        found_rel = _resolve_relative_asset(
            theater_root, configured_file, "transitions", slot_id, _TRANSITION_EXTS
        )
        static_filename = (
            f"generated/theater/{found_rel}" if found_rel is not None else None
        )
        raw_duration = spec.get("duration_ms", 1350)
        try:
            duration_ms = max(400, min(5000, int(raw_duration)))
        except (TypeError, ValueError):
            duration_ms = 1350
        transitions[slot_id] = {
            "id": slot_id,
            "exists": found_rel is not None,
            "expected_file": f"static/generated/theater/{configured_file}",
            "actual_file": (
                f"static/generated/theater/{found_rel}" if found_rel else None
            ),
            "static_filename": static_filename,
            "alt": str(spec.get("alt") or slot_id),
            "caption": str(spec.get("caption") or "正在切换至下一幕……"),
            "duration_ms": duration_ms,
            "recommended_size": str(spec.get("recommended_size") or ""),
        }

    stage_active = sum(1 for item in stage_slots.values() if item["exists"])
    trans_active = sum(1 for item in transitions.values() if item["exists"])

    return {
        "stage": stage_slots,
        "transitions": transitions,
        "summary": {
            "stage_active": stage_active,
            "stage_total": len(stage_slots),
            "transitions_active": trans_active,
            "transitions_total": len(transitions),
        },
    }
