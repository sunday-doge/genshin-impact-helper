"""成就目录：从 Yatta 拉取、缓存、写入 SQLite。"""
from __future__ import annotations

import json
import time
import urllib.request

from . import config, db

API_URL = "https://gi.yatta.moe/api/v2/CHS/achievement"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) genshin-helper/0.1"


def fetch_raw(timeout: int = 60, attempts: int = 3) -> dict:
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(API_URL, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            if payload.get("response") != 200 or not isinstance(payload.get("data"), dict):
                raise RuntimeError(f"Yatta 返回异常: response={payload.get('response')}")
            return payload["data"]
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if attempt < attempts:
                time.sleep(2 * attempt)
    raise RuntimeError(f"拉取成就目录失败（重试 {attempts} 次）：{last_error}")


def save_cache(data: dict) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(config.CATALOG_CACHE, "w", encoding="utf-8") as fh:
        json.dump({"fetched_at": int(time.time()), "data": data}, fh, ensure_ascii=False)


def load_cache() -> dict | None:
    if not config.CATALOG_CACHE.is_file():
        return None
    try:
        with open(config.CATALOG_CACHE, encoding="utf-8") as fh:
            cached = json.load(fh)
        return cached.get("data")
    except (OSError, ValueError):
        return None


def version_key(version: str):
    parts = []
    for chunk in str(version).split("."):
        try:
            parts.append(int(chunk))
        except ValueError:
            parts.append(0)
    return tuple(parts)


def sync(conn, data: dict) -> dict:
    """把目录整体写入数据库（按阶段拆平），返回同步摘要。"""
    old_ids = {row["id"] for row in conn.execute("SELECT id FROM achievements")}
    goals = sorted(data.values(), key=lambda g: (g.get("order") or 0, g.get("id") or 0))

    conn.execute("DELETE FROM goals")
    conn.execute("DELETE FROM achievements")
    count = 0
    for goal in goals:
        conn.execute(
            "INSERT INTO goals(id, name, ord, icon, finish_reward) VALUES(?,?,?,?,?)",
            (
                goal.get("id"),
                goal.get("name") or "",
                goal.get("order"),
                goal.get("icon"),
                json.dumps(goal.get("finishReward"), ensure_ascii=False),
            ),
        )
        for ach in (goal.get("achievementList") or {}).values():
            details = ach.get("details") or []
            total = len(details) or 1
            for index, detail in enumerate(details or [{}]):
                if detail.get("id") in config.EXCLUDED_ACHIEVEMENT_IDS:
                    continue
                conn.execute(
                    "INSERT INTO achievements(id, parent_id, goal_id, name, description, version, progress, ord,"
                    " stage_index, stage_total, rewards, tasks) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        detail.get("id"),
                        ach.get("id"),
                        goal.get("id"),
                        detail.get("title") or f"成就 {detail.get('id')}",
                        detail.get("description") or "",
                        str(ach.get("version") or f"goal-{goal.get('id')}"),
                        detail.get("progress"),
                        ach.get("order"),
                        index + 1,
                        total,
                        json.dumps(detail.get("rewards") or {}, ensure_ascii=False),
                        json.dumps(ach.get("tasks"), ensure_ascii=False),
                    ),
                )
                count += 1

    new_ids = sorted(
        row["id"] for row in conn.execute("SELECT id FROM achievements") if old_ids and row["id"] not in old_ids
    )
    if not old_ids:
        new_ids = []

    ds = db.meta_json(conn, "data_source", {}) or {}
    ds.update({"catalog_synced_at": int(time.time()), "catalog_count": count})
    db.meta_set_json(conn, "data_source", ds)
    if new_ids:
        db.meta_set_json(conn, "new_ids", {"at": int(time.time()), "ids": new_ids})
    conn.commit()
    return {"count": count, "new_ids": new_ids}


def versions(conn) -> list[dict]:
    rows = conn.execute(
        """
        SELECT a.version AS version,
               COUNT(*) AS total,
               SUM(CASE WHEN p.done = 1 THEN 1 ELSE 0 END) AS done
        FROM achievements a
        LEFT JOIN progress p ON p.id = a.id
        GROUP BY a.version
        """
    ).fetchall()
    items = [dict(row) for row in rows]
    items.sort(key=lambda item: version_key(item["version"]))
    return items


def goals(conn) -> list[dict]:
    rows = conn.execute(
        """
        SELECT g.id AS id, g.name AS name, g.ord AS ord,
               COUNT(a.id) AS total,
               SUM(CASE WHEN p.done = 1 THEN 1 ELSE 0 END) AS done
        FROM goals g
        LEFT JOIN achievements a ON a.goal_id = g.id
        LEFT JOIN progress p ON p.id = a.id
        GROUP BY g.id
        ORDER BY g.ord
        """
    ).fetchall()
    return [dict(row) for row in rows]
