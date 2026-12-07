"""查看 / 导出圣遗物攻略库（数据存在 data/app.db 的 artifact_guides 表）。

用法:
    python tools/guides.py list
    python tools/guides.py export data/guides-export.json
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "app.db"


def connect() -> sqlite3.Connection:
    if not DB_PATH.is_file():
        sys.exit(f"找不到数据库：{DB_PATH}")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def cmd_list() -> None:
    conn = connect()
    rows = conn.execute("SELECT character, body, source, updated_at FROM artifact_guides ORDER BY character").fetchall()
    print(f"数据库：{DB_PATH}")
    print(f"攻略条目：{len(rows)} 条\n")
    for row in rows:
        try:
            body = json.loads(row["body"])
        except ValueError:
            body = {}
        when = datetime.fromtimestamp(row["updated_at"]).strftime("%Y-%m-%d %H:%M") if row["updated_at"] else "—"
        weights = body.get("weights") or {}
        top = sorted(weights.items(), key=lambda kv: -float(kv[1] or 0))[:4]
        print(f"· {row['character']}  [{row['source']}]  {when}")
        print(f"    定位：{body.get('role') or '—'}    套装：{' / '.join(body.get('sets') or []) or '—'}")
        print(f"    权重前四：{', '.join(f'{k} {v}' for k, v in top) or '—'}")
        notes = body.get("notes") or []
        if notes:
            print(f"    要点：{notes[0][:80]}")
        print()
    analyses = conn.execute("SELECT COUNT(*) n FROM artifact_analyses").fetchone()["n"]
    print(f"历史分析：{analyses} 条（artifact_analyses 表）")


def cmd_export(out: str) -> None:
    conn = connect()
    data = {}
    for row in conn.execute("SELECT character, body, source, updated_at FROM artifact_guides"):
        try:
            body = json.loads(row["body"])
        except ValueError:
            continue
        body["_source"] = row["source"]
        body["_updated_at"] = row["updated_at"]
        data[row["character"]] = body
    target = Path(out)
    if not target.is_absolute():
        target = ROOT / target
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已导出 {len(data)} 条攻略 -> {target}")


def main() -> None:
    parser = argparse.ArgumentParser(description="圣遗物攻略库工具")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="列出攻略条目")
    export = sub.add_parser("export", help="导出为 JSON")
    export.add_argument("out", help="输出文件路径")
    args = parser.parse_args()
    if args.cmd == "list":
        cmd_list()
    else:
        cmd_export(args.out)


if __name__ == "__main__":
    main()
