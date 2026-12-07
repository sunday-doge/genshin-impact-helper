"""HTTP API 的查询与动作。"""
from __future__ import annotations

import json

from . import catalog, config, db, importers

SORT_SQL = {
    "order": "g.ord, a.ord",
    "version": "a.version, a.ord",
    "goal": "g.ord, a.ord",
    "recent": "(p.done_at IS NULL), p.done_at DESC",
    "name": "a.name",
}


def _row_to_item(row) -> dict:
    return {
        "id": row["id"],
        "parent_id": row["parent_id"],
        "name": row["name"],
        "goal_id": row["goal_id"],
        "goal": row["goal"],
        "version": row["version"],
        "description": row["description"],
        "progress": row["progress"],
        "stage_index": row["stage_index"],
        "stage_total": row["stage_total"],
        "done": bool(row["done"]),
        "done_at": row["done_at"],
        "current": row["current"],
    }


def overview(conn) -> dict:
    total = conn.execute("SELECT COUNT(*) AS n FROM achievements").fetchone()["n"]
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM achievements a JOIN progress p ON p.id = a.id AND p.done = 1"
    ).fetchone()
    done = row["n"]
    legacy = conn.execute(
        "SELECT COUNT(*) AS n FROM progress p LEFT JOIN achievements a ON a.id = p.id WHERE a.id IS NULL AND p.done = 1"
    ).fetchone()["n"]

    versions = catalog.versions(conn)
    goals = catalog.goals(conn)
    latest = versions[-1]["version"] if versions else ""
    recent = [
        dict(r)
        for r in conn.execute(
            """
            SELECT a.id, a.name, a.version, g.name AS goal, p.done_at
            FROM progress p
            JOIN achievements a ON a.id = p.id
            LEFT JOIN goals g ON g.id = a.goal_id
            WHERE p.done = 1 AND p.done_at IS NOT NULL
            ORDER BY p.done_at DESC
            LIMIT 12
            """
        )
    ]
    data_source = db.meta_json(conn, "data_source", {}) or {}
    new_info = db.meta_json(conn, "new_ids", {}) or {}

    latest_rows = conn.execute(
        """
        SELECT a.id, a.name, a.version, g.name AS goal,
               COALESCE(p.done, 0) AS done
        FROM achievements a
        LEFT JOIN goals g ON g.id = a.goal_id
        LEFT JOIN progress p ON p.id = a.id
        WHERE a.version = ?
        ORDER BY a.ord
        """,
        (latest,),
    ).fetchall()

    return {
        "app": {"name": config.APP_NAME, "version": config.APP_VERSION},
        "totals": {
            "total": total,
            "done": done,
            "undone": total - done,
            "percent": round(done * 100.0 / total, 2) if total else 0,
            "legacy_done": legacy,
        },
        "versions": versions,
        "goals": goals,
        "latest_version": latest,
        "latest_achievements": [dict(r) for r in latest_rows],
        "recent": recent,
        "new_ids": new_info.get("ids", []),
        "data_source": data_source,
        "game_version": config.game_version(),
        "game_dir": str(config.find_game_dir() or ""),
        "import_stats": importers.stats(conn),
    }


def filters(conn) -> dict:
    return {"goals": catalog.goals(conn), "versions": catalog.versions(conn)}


def list_achievements(
    conn,
    goal_id: int | None = None,
    version: str | None = None,
    status: str = "all",
    q: str | None = None,
    page: int = 1,
    size: int = 50,
    sort: str = "order",
) -> dict:
    where = []
    params: list = []
    if goal_id is not None:
        where.append("a.goal_id = ?")
        params.append(goal_id)
    if version:
        where.append("a.version = ?")
        params.append(version)
    if status == "done":
        where.append("p.done = 1")
    elif status == "undone":
        where.append("COALESCE(p.done, 0) = 0")
    elif status == "partial":
        where.append("COALESCE(p.done, 0) = 0 AND p.current IS NOT NULL AND p.current > 0")
    if q:
        where.append("(a.name LIKE ? OR a.description LIKE ?)")
        params.extend([f"%{q}%", f"%{q}%"])
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    order = SORT_SQL.get(sort, SORT_SQL["order"])

    total = conn.execute(
        f"SELECT COUNT(*) AS n FROM achievements a LEFT JOIN progress p ON p.id = a.id{clause}", params
    ).fetchone()["n"]
    page = max(1, int(page or 1))
    size = min(200, max(10, int(size or 50)))
    offset = (page - 1) * size

    rows = conn.execute(
        f"""
        SELECT a.id, a.parent_id, a.name, a.goal_id, g.name AS goal, a.version, a.description,
               a.progress, a.stage_index, a.stage_total,
               COALESCE(p.done, 0) AS done, p.done_at, p.current
        FROM achievements a
        LEFT JOIN goals g ON g.id = a.goal_id
        LEFT JOIN progress p ON p.id = a.id
        {clause}
        ORDER BY {order}
        LIMIT ? OFFSET ?
        """,
        [*params, size, offset],
    ).fetchall()
    return {
        "total": total,
        "page": page,
        "size": size,
        "pages": (total + size - 1) // size if size else 0,
        "items": [_row_to_item(r) for r in rows],
    }


def list_groups(
    conn,
    goal_id: int | None = None,
    version: str | None = None,
    status: str = "all",
    q: str | None = None,
    page: int = 1,
    size: int = 30,
    sort: str = "order",
) -> dict:
    """按「成就组」返回列表：多阶段成就折叠成一行，展开后是各阶段。"""
    where = []
    params: list = []
    if goal_id is not None:
        where.append("a.goal_id = ?")
        params.append(goal_id)
    if version:
        where.append("a.version = ?")
        params.append(version)
    if q:
        where.append("(a.name LIKE ? OR a.description LIKE ?)")
        params.extend([f"%{q}%", f"%{q}%"])
    clause = (" WHERE " + " AND ".join(where)) if where else ""

    done_expr = "SUM(CASE WHEN COALESCE(p.done, 0) = 1 THEN 1 ELSE 0 END)"
    having = {
        "done": f"{done_expr} = COUNT(*)",
        "undone": f"{done_expr} < COUNT(*)",
        "partial": f"{done_expr} < COUNT(*) AND SUM(COALESCE(p.current, 0)) > 0",
    }.get(status)
    having_sql = f" HAVING {having}" if having else ""
    order_sql = {
        "order": "MIN(g.ord), MIN(a.ord), MIN(a.id)",
        "version": "MIN(a.version), MIN(a.ord)",
        "name": "MIN(a.name)",
        "recent": "MAX(COALESCE(p.done_at, 0)) DESC, MIN(a.id)",
    }.get(sort, "MIN(g.ord), MIN(a.ord), MIN(a.id)")

    base = f"""
        FROM achievements a
        LEFT JOIN goals g ON g.id = a.goal_id
        LEFT JOIN progress p ON p.id = a.id
        {clause}
        GROUP BY COALESCE(a.parent_id, a.id)
        {having_sql}
    """
    summary = conn.execute(
        f"SELECT COUNT(*) AS groups, COALESCE(SUM(cnt), 0) AS achs FROM (SELECT COUNT(*) AS cnt {base})", params
    ).fetchone()
    total_groups = summary["groups"]

    stage_cond = {
        "done": "COALESCE(p.done, 0) = 1",
        "undone": "COALESCE(p.done, 0) = 0",
        "partial": "COALESCE(p.done, 0) = 0 AND COALESCE(p.current, 0) > 0",
    }.get(status)
    ach_where = clause
    if stage_cond:
        ach_where = (ach_where + " AND " + stage_cond) if ach_where else " WHERE " + stage_cond
    ach_total = conn.execute(
        f"""
        SELECT COUNT(*) AS n
        FROM achievements a
        LEFT JOIN goals g ON g.id = a.goal_id
        LEFT JOIN progress p ON p.id = a.id
        {ach_where}
        """,
        params,
    ).fetchone()["n"]

    page = max(1, int(page or 1))
    size = min(100, max(10, int(size or 30)))
    rows = conn.execute(
        f"""
        SELECT COALESCE(a.parent_id, a.id) AS gid, COUNT(*) AS cnt, {done_expr} AS done_cnt,
               MIN(a.ord) AS ord
        {base}
        ORDER BY {order_sql}
        LIMIT ? OFFSET ?
        """,
        [*params, size, (page - 1) * size],
    ).fetchall()
    gids = [row["gid"] for row in rows]

    items = []
    if gids:
        placeholders = ",".join("?" for _ in gids)
        stages = conn.execute(
            f"""
            SELECT a.id, a.parent_id, a.name, a.version, a.description, a.progress,
                   a.stage_index, a.stage_total, COALESCE(p.done, 0) AS done, p.done_at, p.current,
                   g.name AS goal
            FROM achievements a
            LEFT JOIN goals g ON g.id = a.goal_id
            LEFT JOIN progress p ON p.id = a.id
            WHERE COALESCE(a.parent_id, a.id) IN ({placeholders})
            ORDER BY a.stage_index, a.id
            """,
            gids,
        ).fetchall()
        grouped: dict[int, list] = {}
        for stage in stages:
            grouped.setdefault(stage["parent_id"] or stage["id"], []).append(dict(stage))
        for row in rows:
            group_stages = grouped.get(row["gid"], [])
            first = group_stages[0] if group_stages else {}
            items.append(
                {
                    "id": row["gid"],
                    "name": first.get("name", ""),
                    "goal": first.get("goal", ""),
                    "version": first.get("version", ""),
                    "stage_total": len(group_stages),
                    "done_count": sum(1 for s in group_stages if s["done"]),
                    "done": bool(group_stages) and all(s["done"] for s in group_stages),
                    "stages": group_stages,
                }
            )

    return {
        "groups_total": total_groups,
        "ach_total": ach_total,
        "page": page,
        "size": size,
        "pages": (total_groups + size - 1) // size if size else 0,
        "items": items,
    }


def achievement_detail(conn, ach_id: int) -> dict | None:
    row = conn.execute(
        """
        SELECT a.*, g.name AS goal, COALESCE(p.done, 0) AS done, p.done_at, p.current
        FROM achievements a
        LEFT JOIN goals g ON g.id = a.goal_id
        LEFT JOIN progress p ON p.id = a.id
        WHERE a.id = ?
        """,
        (ach_id,),
    ).fetchone()
    if not row:
        return None
    item = _row_to_item(row)
    item["rewards"] = json.loads(row["rewards"] or "{}")
    item["tasks"] = json.loads(row["tasks"] or "null")
    stages = []
    if row["parent_id"] and (row["stage_total"] or 1) > 1:
        for stage in conn.execute(
            """
            SELECT a.id, a.description, a.progress, a.stage_index, COALESCE(p.done, 0) AS done
            FROM achievements a
            LEFT JOIN progress p ON p.id = a.id
            WHERE a.parent_id = ?
            ORDER BY a.stage_index
            """,
            (row["parent_id"],),
        ):
            stages.append(dict(stage))
    item["stages"] = stages
    item["search_url"] = (
        "https://search.bilibili.com/all?keyword=" + "%E5%8E%9F%E7%A5%9E%20"
        + str(item["name"]) + "%20%E6%88%90%E5%B0%B1"
    )
    return item


def _set_progress(conn, ach_id: int, done: bool, ts: int) -> None:
    if done:
        conn.execute(
            """
            INSERT INTO progress(id, done, current, done_at, source, updated_at)
            VALUES(?, 1, NULL, ?, 'manual', ?)
            ON CONFLICT(id) DO UPDATE SET
                done = 1, done_at = excluded.done_at, source = 'manual', updated_at = excluded.updated_at
            """,
            (ach_id, ts, ts),
        )
    else:
        conn.execute(
            """
            INSERT INTO progress(id, done, current, done_at, source, updated_at)
            VALUES(?, 0, NULL, NULL, 'manual', ?)
            ON CONFLICT(id) DO UPDATE SET
                done = 0, done_at = NULL, source = 'manual', updated_at = excluded.updated_at
            """,
            (ach_id, ts),
        )


def toggle(conn, ach_id: int, done: bool) -> dict:
    """手动标记某个成就的完成状态。"""
    row = conn.execute("SELECT id, name FROM achievements WHERE id = ?", (ach_id,)).fetchone()
    if not row:
        raise ValueError("成就不存在")
    ts = db.now()
    _set_progress(conn, ach_id, done, ts)
    conn.commit()
    return {"ok": True, "id": ach_id, "done": done, "done_at": ts if done else None}


def toggle_group(conn, gid: int, done: bool) -> dict:
    """标记/取消一个成就组（含全部阶段）。"""
    rows = conn.execute("SELECT id FROM achievements WHERE COALESCE(parent_id, id) = ?", (gid,)).fetchall()
    if not rows:
        raise ValueError("成就不存在")
    ts = db.now()
    for row in rows:
        _set_progress(conn, row["id"], done, ts)
    conn.commit()
    return {"ok": True, "group": gid, "done": done, "count": len(rows)}


def legacies(conn) -> dict:
    rows = conn.execute(
        """
        SELECT p.id, p.done_at, p.current
        FROM progress p LEFT JOIN achievements a ON a.id = p.id
        WHERE a.id IS NULL
        ORDER BY p.id
        """
    ).fetchall()
    return {"total": len(rows), "items": [dict(r) for r in rows]}


def do_refresh(conn) -> dict:
    data = catalog.fetch_raw()
    catalog.save_cache(data)
    summary = catalog.sync(conn, data)
    return {"ok": True, **summary}


def do_import(conn, payload) -> dict:
    source, records = importers.parse_import(payload)
    return {"ok": True, **importers.apply(conn, records, source)}
