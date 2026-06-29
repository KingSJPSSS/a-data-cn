"""一次性维护：将 data/meta 下平铺的 cn_equity_1d_*.json 按板块分子目录。

用法（在项目根目录）：
  python scripts/migrate_meta_by_board.py
  python scripts/migrate_meta_by_board.py --dry-run
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.user_prefs import get_meta_dir, init_from_disk
from storage.board import BOARDS, board_for_code, csv_path, parquet_path, refresh_board_cache


def migrate(*, dry_run: bool = False) -> tuple[int, int]:
    meta_dir = get_meta_dir()
    moved = 0
    skipped = 0
    refresh_board_cache()

    for fp in sorted(meta_dir.glob("cn_equity_1d_*.json")):
        code = fp.stem.replace("cn_equity_1d_", "")
        board = board_for_code(code)
        pq = parquet_path(code)
        cp = csv_path(code)

        try:
            meta = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            skipped += 1
            continue

        meta["code"] = code
        meta["board"] = board
        if pq.exists():
            meta["file_path"] = str(pq.resolve())
        if cp.exists():
            meta["csv_path"] = str(cp.resolve())

        dest_dir = meta_dir / board
        dest = dest_dir / fp.name
        if dry_run:
            print(f"{fp.name} -> {board}/")
            moved += 1
            continue

        dest_dir.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        if dest.resolve() != fp.resolve():
            fp.unlink()
        moved += 1

    return moved, skipped


if __name__ == "__main__":
    init_from_disk()
    dry = "--dry-run" in sys.argv
    meta_dir = get_meta_dir()
    n, skip = migrate(dry_run=dry)
    print(f"{'[dry-run] ' if dry else ''}处理 {n} 个 meta，跳过 {skip} 个")
    for b in BOARDS:
        d = meta_dir / b
        if d.is_dir():
            print(f"  {b}: {len(list(d.glob('*.json')))} 个")
