"""抽卡记录：UIGF 导入、卡池统计、保底计算。"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from . import db

TZ = timezone(timedelta(hours=8))

POOL_NAMES = {
    "100": "新手祈愿",
    "200": "常驻祈愿",
    "301": "角色活动",
    "302": "武器活动",
    "400": "集录祈愿",
}
POOL_ORDER = ["301", "302", "200", "400", "100"]

# 常驻五星角色 / 武器（用于「歪」的启发式判断）
STANDARD_5_CHARS = {"迪卢克", "琴", "莫娜", "七七", "刻晴", "提纳里", "迪希雅", "梦见月瑞希"}
STANDARD_5_WEAPONS = {
    "风鹰剑", "天空之刃", "天空之傲", "天空之卷", "天空之翼",
    "天空之脊", "阿莫斯之弓", "和璞鸢", "狼的末路", "四风原典",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS wishes (
    uid       TEXT NOT NULL DEFAULT '',
    rid       TEXT NOT NULL,
    pool      TEXT NOT NULL,
    item_id   TEXT,
    name      TEXT NOT NULL,
    item_type TEXT,
    rank      INTEGER,
    time      TEXT,
    ts        INTEGER,
    PRIMARY KEY (uid, rid)
);
CREATE INDEX IF NOT EXISTS idx_wishes_pool ON wishes(pool);
CREATE INDEX IF NOT EXISTS idx_wishes_ts ON wishes(ts);
"""


def init(conn) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def _parse_time(text: str | None) -> int | None:
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return int(datetime.strptime(text, fmt).replace(tzinfo=TZ).timestamp())
        except ValueError:
            continue
    return None


def parse_payload(obj) -> list[dict]:
    """支持 UIGF v2 / v3 / v4：{info, hk4e:[{uid,list}]} 或 {info, list}。"""
    if isinstance(obj, str):
        obj = json.loads(obj)
    if not isinstance(obj, dict):
        raise ValueError("不是合法的 JSON 对象")

    uid = ""
    lists: list[list] = []
    if isinstance(obj.get("hk4e"), list):
        for account in obj["hk4e"]:
            if not isinstance(account, dict):
                continue
            uid = uid or str(account.get("uid") or "")
            if isinstance(account.get("list"), list):
                lists.append(account["list"])
    if isinstance(obj.get("list"), list):
        lists.append(obj["list"])
    if not lists:
        raise ValueError("没有找到抽卡记录（缺少 hk4e[].list 或 list）")

    info = obj.get("info") or {}
    uid = uid or str(info.get("uid") or "")

    records: list[dict] = []
    for items in lists:
        for item in items:
            if not isinstance(item, dict):
                continue
            pool = str(item.get("uigf_gacha_type") or item.get("gacha_type") or "200")
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            ts = _parse_time(item.get("time"))
            rid = str(item.get("id") or "")
            if not rid:
                raw = f"{pool}|{item.get('time')}|{name}|{item.get('item_id')}"
                rid = hashlib.md5(raw.encode("utf-8")).hexdigest()
            records.append(
                {
                    "uid": uid,
                    "rid": rid,
                    "pool": pool if pool in POOL_NAMES else "200",
                    "item_id": str(item.get("item_id") or ""),
                    "name": name,
                    "item_type": str(item.get("item_type") or ""),
                    "rank": int(item.get("rank_type") or 3),
                    "time": str(item.get("time") or ""),
                    "ts": ts or 0,
                }
            )
    if not records:
        raise ValueError("记录为空")
    return records


def import_payload(conn, obj) -> dict:
    init(conn)
    records = parse_payload(obj)
    added = 0
    for record in records:
        cur = conn.execute(
            "INSERT OR IGNORE INTO wishes(uid, rid, pool, item_id, name, item_type, rank, time, ts)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (
                record["uid"],
                record["rid"],
                record["pool"],
                record["item_id"],
                record["name"],
                record["item_type"],
                record["rank"],
                record["time"],
                record["ts"],
            ),
        )
        added += cur.rowcount
    conn.commit()
    return {"ok": True, "parsed": len(records), "added": added, "skipped": len(records) - added}


def _is_standard(name: str, pool: str) -> bool:
    if pool == "301":
        return name in STANDARD_5_CHARS
    if pool == "302":
        return name in STANDARD_5_WEAPONS
    return pool in ("200", "100", "400")


PITY = {
    "100": (74, 90),
    "200": (74, 90),
    "301": (74, 90),
    "302": (63, 80),
    "400": (74, 90),
}
BUCKETS = [(1, 30, "1-30"), (31, 50, "31-50"), (51, 70, "51-70"), (71, 80, "71-80"), (81, 999, "81+")]


def _pull_rate(pool: str, pull_number: int) -> float:
    """单抽五星概率：基础概率 + 软保底爬升，硬保底 100%。"""
    soft, hard = PITY.get(pool, (74, 90))
    base, step = (0.007, 0.07) if pool == "302" else (0.006, 0.06)
    if pull_number >= hard:
        return 1.0
    if pull_number < soft:
        return base
    return min(1.0, base + step * (pull_number - soft + 1))


def _prob_within(current: int, count: int, pool: str) -> float:
    survival = 1.0
    for pull in range(current + 1, current + count + 1):
        survival *= 1.0 - _pull_rate(pool, pull)
    return 1.0 - survival


def _expected_remaining(current: int, pool: str) -> float:
    _, hard = PITY.get(pool, (74, 90))
    survival = 1.0
    expected = 0.0
    for pull in range(current + 1, hard + 1):
        expected += survival
        survival *= 1.0 - _pull_rate(pool, pull)
    return expected


def _median(values: list[int]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[middle])
    return round((ordered[middle - 1] + ordered[middle]) / 2, 1)


def _luck_label(avg: float | None, count: int, pool: str) -> str:
    if avg is None or count < 3:
        return "样本太少"
    if pool == "302":
        limits = (40, 52, 60, 68)
    else:
        limits = (50, 62, 70, 78)
    if avg <= limits[0]:
        return "很欧"
    if avg <= limits[1]:
        return "偏欧"
    if avg <= limits[2]:
        return "正常"
    if avg <= limits[3]:
        return "偏非"
    return "很非"


def analyze(rows: list[dict], pool: str = "200") -> dict:
    counter5 = 0
    counter4 = 0
    five: list[dict] = []
    four_pities: list[int] = []
    for row in rows:
        counter5 += 1
        counter4 += 1
        rank = int(row["rank"] or 3)
        if rank == 5:
            five.append(
                {
                    "name": row["name"],
                    "time": row["time"],
                    "ts": row["ts"],
                    "pity": counter5,
                    "pool": row["pool"],
                    "standard": _is_standard(row["name"], row["pool"]),
                }
            )
            counter5 = 0
            counter4 = 0
        elif rank == 4:
            four_pities.append(counter4)
            counter4 = 0
    pities = [item["pity"] for item in five]
    soft, hard = PITY.get(pool, (74, 90))
    guaranteed = bool(five and five[-1]["standard"] and pool in ("301", "302"))
    up_count = sum(1 for item in five if not item["standard"]) if pool in ("301", "302") else 0
    lost_count = sum(1 for item in five if item["standard"]) if pool in ("301", "302") else 0
    current_pity = counter5
    probabilities = {str(n): round(_prob_within(current_pity, n, pool) * 100, 1) for n in (10, 20, 30, 50)}
    up_factor = 1.0 if guaranteed else (0.75 if pool == "302" else 0.5)
    up_probabilities = (
        {str(n): round(probabilities[str(n)] * up_factor, 1) for n in (10, 20, 30, 50)}
        if pool in ("301", "302")
        else {}
    )
    if pool == "301":
        guarantee_text = "大保底：下个五星必为 UP" if guaranteed else "小保底：下个五星 50% 为 UP"
    elif pool == "302":
        guarantee_text = "下个五星必为 UP 武器" if guaranteed else "下个五星 75% 为 UP 武器"
    else:
        guarantee_text = "无 UP 机制"
    distribution = []
    for low, high, label in BUCKETS:
        distribution.append({"label": label, "count": sum(1 for pity in pities if low <= pity <= high)})
    return {
        "total": len(rows),
        "five_count": len(five),
        "five": five,
        "five_rate": round(len(five) / len(rows) * 100, 2) if rows else 0,
        "avg_pity": round(sum(pities) / len(pities), 1) if pities else None,
        "median_pity": _median(pities),
        "min_pity": min(pities) if pities else None,
        "max_pity": max(pities) if pities else None,
        "current_pity": current_pity,
        "four_count": len(four_pities),
        "avg_four_pity": round(sum(four_pities) / len(four_pities), 1) if four_pities else None,
        "current_four_pity": counter4,
        "soft_pity": soft,
        "hard_pity": hard,
        "pity_to_soft": max(0, soft - current_pity),
        "pity_to_hard": max(0, hard - current_pity),
        "probability": probabilities,
        "up_probability": up_probabilities,
        "expected_remaining": round(_expected_remaining(current_pity, pool), 1),
        "guaranteed": guaranteed,
        "guarantee_text": guarantee_text,
        "up_count": up_count,
        "lost_count": lost_count,
        "up_rate": round(up_count / (up_count + lost_count) * 100, 1) if (up_count + lost_count) else None,
        "distribution": distribution,
        "last_five": five[-1] if five else None,
        "luck": _luck_label(sum(pities) / len(pities) if pities else None, len(pities), pool),
    }


def summary(conn) -> dict:
    init(conn)
    rows = [dict(r) for r in conn.execute("SELECT * FROM wishes ORDER BY ts, rid")]
    if not rows:
        return {"total": 0, "pools": [], "five_stars": [], "monthly": [], "uid": "", "range": None, "analysis": {}}

    pools: dict[str, list[dict]] = {}
    for row in rows:
        pools.setdefault(row["pool"], []).append(row)

    pool_stats = []
    five_all = []
    all_pities: list[int] = []
    for key in sorted(pools, key=lambda k: POOL_ORDER.index(k) if k in POOL_ORDER else 99):
        stats = analyze(pools[key], key)
        stats["key"] = key
        stats["name"] = POOL_NAMES.get(key, key)
        all_pities.extend(item["pity"] for item in stats["five"])
        five_all.extend({**item, "pool_name": stats["name"]} for item in stats.pop("five"))
        pool_stats.append(stats)

    monthly: dict[str, int] = {}
    for row in rows:
        month = (row["time"] or "")[:7]
        if month:
            monthly[month] = monthly.get(month, 0) + 1

    five_all.sort(key=lambda item: item["ts"], reverse=True)
    first_ts = rows[0]["ts"] or 0
    last_ts = rows[-1]["ts"] or 0
    days = max(1, int((last_ts - first_ts) / 86400) + 1) if first_ts and last_ts else 0
    analysis = {
        "five_count": len(five_all),
        "avg_pity": round(sum(all_pities) / len(all_pities), 1) if all_pities else None,
        "median_pity": _median(all_pities),
        "overall_rate": round(len(five_all) / len(rows) * 100, 2) if rows else 0,
        "primogems": len(rows) * 160,
        "days": days,
        "per_day": round(len(rows) / days, 2) if days else 0,
        "last_five": five_all[0] if five_all else None,
        "current_pity": {
            item["key"]: item["current_pity"] for item in pool_stats
        },
    }
    return {
        "uid": rows[0]["uid"],
        "total": len(rows),
        "range": [rows[0]["time"][:10], rows[-1]["time"][:10]],
        "pools": pool_stats,
        "five_stars": five_all,
        "monthly": [{"month": k, "count": v} for k, v in sorted(monthly.items())],
        "analysis": analysis,
    }


def status(conn) -> dict:
    init(conn)
    row = conn.execute("SELECT COUNT(*) AS n, MIN(time) AS first, MAX(time) AS last FROM wishes").fetchone()
    return {"count": row["n"] or 0, "first": row["first"], "last": row["last"]}


def clear(conn) -> dict:
    init(conn)
    cur = conn.execute("DELETE FROM wishes")
    conn.commit()
    return {"ok": True, "removed": cur.rowcount}
