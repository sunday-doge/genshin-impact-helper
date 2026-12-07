"""导入成就进度：cocogoat 缓存（localStorage / 存档对象）与 UIAF 标准。"""
from __future__ import annotations

import json
import time
from typing import Any

from . import db


def parse_import(obj: Any) -> tuple[str, list[dict]]:
    """识别数据格式，返回 (来源名, 进度记录列表)。"""
    if isinstance(obj, (str, bytes)):
        obj = json.loads(obj)
    if not isinstance(obj, dict):
        raise ValueError("数据必须是一个 JSON 对象")

    if isinstance(obj.get("achievement2"), dict):
        return "cocogoat", _from_cocogoat(obj)

    items = obj.get("list")
    if isinstance(items, list) and (not items or (isinstance(items[0], dict) and "id" in items[0])):
        return "uiaf", _from_uiaf(obj)

    # 浏览器 localStorage 全量 dump：值是 JSON 字符串
    for key, value in obj.items():
        if not isinstance(key, str) or not key.startswith("cocogoat.v1"):
            continue
        if not isinstance(value, str):
            continue
        try:
            inner = json.loads(value)
        except ValueError:
            continue
        if isinstance(inner, dict) and isinstance(inner.get("achievement2"), dict):
            return "cocogoat", _from_cocogoat(inner)

    raise ValueError("无法识别的格式：既不是 cocogoat 存档，也不是 UIAF")


def _from_cocogoat(store: dict) -> list[dict]:
    records = []
    for raw_id, item in (store.get("achievement2") or {}).items():
        if not isinstance(item, dict):
            continue
        try:
            ach_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        status = item.get("status")
        done = status == 3 if status is not None else bool(item.get("timestamp"))
        records.append(
            {
                "id": ach_id,
                "done": bool(done),
                "current": item.get("current"),
                "done_at": item.get("timestamp"),
            }
        )
    return records


def _from_uiaf(payload: dict) -> list[dict]:
    records = []
    for item in payload.get("list") or []:
        if not isinstance(item, dict):
            continue
        try:
            ach_id = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        done_at = item.get("time")
        if done_at is None and item.get("timestamp"):
            done_at = int(item["timestamp"]) // 1000
        records.append(
            {
                "id": ach_id,
                "done": True,
                "current": item.get("current"),
                "done_at": done_at,
            }
        )
    return records


def apply(conn, records: list[dict], source: str, replace: bool = True) -> dict:
    """把进度写入数据库。replace=True 表示这次导入是完整快照。"""
    ts = db.now()
    if replace:
        conn.execute("DELETE FROM progress")
    kept = 0
    for record in records:
        conn.execute(
            """
            INSERT INTO progress(id, done, current, done_at, source, updated_at)
            VALUES(?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
                done = excluded.done,
                current = excluded.current,
                done_at = COALESCE(excluded.done_at, progress.done_at),
                source = excluded.source,
                updated_at = excluded.updated_at
            """,
            (record["id"], 1 if record["done"] else 0, record.get("current"), record.get("done_at"), source, ts),
        )
        kept += 1

    ds = db.meta_json(conn, "data_source", {}) or {}
    ds.update({"last_import_at": ts, "last_import_source": source, "last_import_count": kept})
    db.meta_set_json(conn, "data_source", ds)
    conn.commit()
    return {"source": source, "count": kept, "at": ts}


def load_default_file(conn) -> dict | None:
    from . import config

    if not config.DEFAULT_COCOGOAT.is_file():
        return None
    try:
        with open(config.DEFAULT_COCOGOAT, encoding="utf-8") as fh:
            obj = json.load(fh)
        source, records = parse_import(obj)
    except (OSError, ValueError):
        return None
    return apply(conn, records, source)


def stats(conn) -> dict:
    rows = conn.execute(
        """
        SELECT p.source AS source, COUNT(*) AS n, MAX(p.done_at) AS last
        FROM progress p JOIN achievements a ON a.id = p.id
        WHERE p.done = 1
        GROUP BY p.source
        """
    ).fetchall()
    return {row["source"] or "unknown": {"count": row["n"], "last": row["last"]} for row in rows}
