"""首演已验证 ready 成品预热种子导入工具（通过契约校验后才写入 SQLite）。"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import List, Optional, Sequence, Union

from sources.curated import get_curated_debut_snapshot
from storage.repository import SQLiteRepository

logger = logging.getLogger(__name__)


def _infer_stance_from_ready(ready_payload: dict, stances: Sequence[dict]) -> Optional[str]:
    target = ((ready_payload.get("game") or {}).get("role") or {}).get("target_stance_id")
    stance_ids = [s["id"] for s in stances]
    if target in stance_ids and len(stance_ids) == 2:
        return next(sid for sid in stance_ids if sid != target)
    return None


def import_seed_file(
    repo: SQLiteRepository,
    file_path: Union[str, Path],
    *,
    stance_id: Optional[str] = None,
) -> str:
    """从单个 JSON 文件导入已验证的首演 ready 成品，返回写入的 game_id。"""
    path = Path(file_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    snapshot = get_curated_debut_snapshot()
    resolved_stance = stance_id or _infer_stance_from_ready(
        payload, snapshot.question["stances"]
    )
    if not resolved_stance:
        raise ValueError(f"无法从 {path.name} 推断首票立场，请显式传入 --stance")
    return repo.import_validated_seed(
        snapshot=snapshot,
        stance_id=resolved_stance,
        ready_payload=payload,
    )


def load_seeds_from_dir(
    repo: SQLiteRepository,
    seeds_dir: Union[str, Path],
) -> List[str]:
    """扫描目录内 *.json 文件，将通过 schema + 领域校验的 ready 成品批量导入 SQLite。"""
    directory = Path(seeds_dir)
    if not directory.is_dir() and not directory.is_absolute():
        alt = Path(__file__).resolve().parent.parent / directory
        if alt.is_dir():
            directory = alt
    if not directory.is_dir():
        return []
    imported: List[str] = []
    for candidate in sorted(directory.glob("*.json")):
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("status") != "ready":
                continue
            game_id = import_seed_file(repo, candidate)
            imported.append(game_id)
        except Exception as exc:
            logger.warning("skip_invalid_seed file=%s reason=%s", candidate.name, exc)
    return imported


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m storage.seed",
        description="将已通过 DeepSeek 真模型校验的首演 ready JSON 导入 SQLite 预热池",
    )
    parser.add_argument("--db", default=None, help="SQLite 数据库路径（默认读 DB_PATH）")
    parser.add_argument("--file", required=True, help="ready 响应 JSON 文件路径")
    parser.add_argument(
        "--stance",
        default=None,
        help="对应的玩家首票 stance_id（省略时按 target_stance_id 自动反推）",
    )
    args = parser.parse_args(argv)
    repo = SQLiteRepository(args.db)
    game_id = import_seed_file(repo, args.file, stance_id=args.stance)
    print(f"已导入校验通过的首演预热成品：{game_id} -> {repo.db_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
