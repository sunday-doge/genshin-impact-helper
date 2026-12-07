"""找出/删除 lore.db 中完全重复的文档（正文归一化后相同）。"""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402

DB = config.DATA_DIR / "lore.db"


def normalize(text: str) -> str:
    text = re.sub(r"\s+", "", text or "")
    return text


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="实际删除重复文档")
    args = parser.parse_args()
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("SELECT id, kind, title, text FROM docs").fetchall()
    finally:
        conn.close()
    groups: dict[str, list] = defaultdict(list)
    for row in rows:
        normalized = normalize(row["text"])
        if len(normalized) < 20:
            continue
        key = hashlib.md5(normalized.encode("utf-8")).hexdigest()
        groups[key].append(row)
    duplicates = [items for items in groups.values() if len(items) > 1]
    extra = sum(len(items) - 1 for items in duplicates)
    print(f"文档总数 {len(rows)}，重复组 {len(duplicates)}，可删除 {extra} 篇")
    for items in duplicates[:8]:
        print(f"  [{len(items)}] {items[0]['title']}（{items[0]['kind']}）")
    if not args.apply or not duplicates:
        return
    backup = config.DATA_DIR / "backup"
    backup.mkdir(exist_ok=True)
    target = backup / f"lore-{time.strftime('%Y%m%d-%H%M%S')}.db"
    shutil.copy2(DB, target)
    print("备份：", target)
    conn = sqlite3.connect(DB)
    try:
        removed = 0
        for items in duplicates:
            keep = items[0]["id"]
            for row in items[1:]:
                conn.execute("DELETE FROM docs WHERE id = ?", (row["id"],))
                removed += 1
        conn.commit()
    finally:
        conn.close()
    print(f"已删除 {removed} 篇重复文档")


if __name__ == "__main__":
    main()
