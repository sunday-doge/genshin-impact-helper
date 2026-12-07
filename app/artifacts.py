"""圣遗物分析：本地评分 + DeepSeek 攻略库维护与建议。"""
from __future__ import annotations

import json
import time
import urllib.request

from . import config, db, knowledge, llm

SLOTS = ["生之花", "死之羽", "时之沙", "空之杯", "理之冠"]
MAIN_STATS = {
    "生之花": ["生命值"],
    "死之羽": ["攻击力"],
    "时之沙": ["攻击力%", "生命值%", "防御力%", "元素精通", "元素充能效率"],
    "空之杯": [
        "攻击力%", "生命值%", "防御力%", "元素精通",
        "火元素伤害加成", "水元素伤害加成", "冰元素伤害加成", "雷元素伤害加成",
        "风元素伤害加成", "岩元素伤害加成", "草元素伤害加成", "物理伤害加成",
    ],
    "理之冠": ["暴击率", "暴击伤害", "攻击力%", "生命值%", "防御力%", "元素精通", "治疗加成"],
}
SUB_STATS = [
    "暴击率", "暴击伤害", "攻击力%", "生命值%", "防御力%",
    "元素精通", "元素充能效率", "攻击力", "生命值", "防御力",
]
# 5★ 单词条的最大档位（用于把数值折算成「词条数」）
BENCH = {
    "暴击率": 3.89, "暴击伤害": 7.77, "攻击力%": 5.83, "生命值%": 5.83,
    "防御力%": 7.29, "元素精通": 23.31, "元素充能效率": 6.48,
    "攻击力": 19.45, "生命值": 298.75, "防御力": 23.15,
}
GENERIC_WEIGHTS = {
    "暴击率": 1.0, "暴击伤害": 1.0, "攻击力%": 0.85, "元素精通": 0.2,
    "元素充能效率": 0.25, "生命值%": 0.0, "防御力%": 0.0,
    "攻击力": 0.1, "生命值": 0.0, "防御力": 0.0,
}
MAX_ROLLS_PER_PIECE = 9

SCHEMA = """
CREATE TABLE IF NOT EXISTS artifact_guides (
    character  TEXT PRIMARY KEY,
    body       TEXT NOT NULL,
    source     TEXT,
    updated_at INTEGER
);
CREATE TABLE IF NOT EXISTS artifact_analyses (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    character  TEXT NOT NULL,
    pieces     TEXT,
    score      REAL,
    result     TEXT,
    created_at INTEGER
);
"""


def init(conn) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


# ---------------- 角色 / 套装列表 ----------------
_CHARS: dict[str, dict] | None = None
_SETS: list[str] | None = None
CHARS_CACHE = config.DATA_DIR / "characters.json"
SETS_CACHE = config.DATA_DIR / "sets.json"
OVERRIDES_PATH = config.DATA_DIR / "character_overrides.json"

ELEMENT_NAMES = {
    "Fire": "火", "Water": "水", "Ice": "冰", "Elec": "雷", "Wind": "风",
    "Rock": "岩", "Grass": "草", "Dendro": "草", "Physical": "物理",
}
WEAPON_NAMES = {
    "WEAPON_SWORD_ONE_HAND": "单手剑",
    "WEAPON_CLAYMORE": "双手剑",
    "WEAPON_POLE": "长柄武器",
    "WEAPON_BOW": "弓",
    "WEAPON_CATALYST": "法器",
}


def _overrides() -> dict:
    if not OVERRIDES_PATH.is_file():
        return {}
    try:
        data = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
        return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _apply_overrides(chars: dict[str, dict]) -> dict[str, dict]:
    for name, info in _overrides().items():
        chars[name] = {
            "name": name,
            "rank": info.get("rank"),
            "element": info.get("element"),
            "weapon": info.get("weapon"),
            "note": info.get("note"),
        }
    return chars


def char_info(name: str) -> dict | None:
    for item in characters():
        if item["name"] == name:
            return item
    return None


def characters() -> list[dict]:
    global _CHARS
    if _CHARS is not None:
        return sorted(_CHARS.values(), key=lambda c: (c.get("rank") or 0, c["name"]))
    chars: dict[str, dict] = {}
    for name, c in knowledge.load()["characters"].items():
        chars[name] = {
            "name": name,
            "rank": c.get("rarity"),
            "element": c.get("element"),
            "weapon": c.get("weapon"),
        }
    if CHARS_CACHE.is_file():
        try:
            data = json.loads(CHARS_CACHE.read_text(encoding="utf-8"))
            for item in data if isinstance(data, list) else []:
                chars.setdefault(item["name"], item)
        except (OSError, ValueError):
            pass
    if not chars:
        try:
            req = urllib.request.Request(
                "https://gi.yatta.moe/api/v2/CHS/avatar", headers={"User-Agent": "Mozilla/5.0"}
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            for item in payload["data"]["items"].values():
                name = item.get("name")
                if name and name not in chars:
                    chars[name] = {
                        "name": name,
                        "rank": item.get("rank"),
                        "element": ELEMENT_NAMES.get(str(item.get("element")), item.get("element")),
                        "weapon": WEAPON_NAMES.get(str(item.get("weaponType")), item.get("weaponType")),
                    }
        except Exception:  # noqa: BLE001
            pass
    _CHARS = _apply_overrides(chars)
    return sorted(_CHARS.values(), key=lambda c: (c.get("rank") or 0, c["name"]))


def sets() -> list[str]:
    global _SETS
    if _SETS is not None:
        return _SETS
    if SETS_CACHE.is_file():
        try:
            data = json.loads(SETS_CACHE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                _SETS = data
                return _SETS
        except (OSError, ValueError):
            pass
    try:
        req = urllib.request.Request(
            "https://gi.yatta.moe/api/v2/CHS/reliquary", headers={"User-Agent": "Mozilla/5.0"}
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        items = payload["data"]["items"]
        names = sorted({v.get("name") for v in items.values() if v.get("name")})
        SETS_CACHE.write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")
        _SETS = names
    except Exception:  # noqa: BLE001
        _SETS = []
    return _SETS


# ---------------- 攻略库 ----------------
def _guide_row(conn, character: str):
    return conn.execute("SELECT * FROM artifact_guides WHERE character = ?", (character,)).fetchone()


def get_guide(conn, character: str) -> dict | None:
    row = _guide_row(conn, character)
    if not row:
        return None
    try:
        body = json.loads(row["body"])
    except ValueError:
        return None
    body["_source"] = row["source"]
    body["_updated_at"] = row["updated_at"]
    return body


def _save_guide(conn, character: str, body: dict, source: str) -> None:
    conn.execute(
        "INSERT INTO artifact_guides(character, body, source, updated_at) VALUES(?,?,?,?)"
        " ON CONFLICT(character) DO UPDATE SET body = excluded.body, source = excluded.source, updated_at = excluded.updated_at",
        (character, json.dumps(body, ensure_ascii=False), source, db.now()),
    )
    conn.commit()


GUIDE_PROMPT = """你是《原神》配装顾问。用户会给出一名角色的真实天赋、同类型可用武器（4★及以上，含精炼1被动）和五星圣遗物套装效果。
请严格基于提供的真实数据生成攻略条目：武器和套装只能从给定列表里选，不要编造名称。只输出 JSON：
{
  "role": "主C/副C/辅助/治疗 等定位，一句话说明机制",
  "main_stats": {"时之沙": ["推荐主词条"], "空之杯": ["推荐主词条"], "理之冠": ["推荐主词条"]},
  "sets": ["套装名 4件套（或 2+2），并说明为什么契合"],
  "weapons": [{"name": "武器名（必须来自给定列表）", "reason": "一句话理由", "tier": "S/A/B"}],
  "weights": {"暴击率": 0~1, "暴击伤害": 0~1, "攻击力%": 0~1, "元素精通": 0~1,
              "元素充能效率": 0~1, "生命值%": 0~1, "防御力%": 0~1, "攻击力": 0~1, "生命值": 0~1, "防御力": 0~1},
  "target": {"暴击率": 数字, "暴击伤害": 数字, "元素充能效率": 数字},
  "notes": ["2~4 条要点/误区，必须引用天赋或套装的具体机制"]
}
weights 表示该词条对该角色的价值，1.0 最高。主词条和权重必须能从天赋描述中找到依据。"""


def _character_lines(character: str) -> str:
    info = char_info(character) or {}
    lines = [f"角色：{character}"]
    if info.get("element"):
        lines.append(f"元素：{info['element']}")
    if info.get("weapon"):
        lines.append(f"武器：{info['weapon']}")
    if info.get("rank"):
        lines.append(f"稀有度：{info['rank']}星")
    if info.get("note"):
        lines.append(f"定位提示：{info['note']}")
    lines.append("以上角色信息来自本地数据，可能比你记忆中的版本更新，请以它为准；即使你不认识该角色，也要基于这些信息给出可执行的配装建议。")
    return "\n".join(lines)


def ensure_guide(conn, character: str, force: bool = False) -> dict | None:
    """没有攻略则让模型初始化一份，之后分析时由模型增量维护。"""
    if not force:
        existing = get_guide(conn, character)
        if existing:
            return existing
    error = None
    kit = knowledge.character_context(character)
    if kit:
        parts = [kit]
        weapons = knowledge.weapon_catalog_text(character)
        if weapons:
            parts.append(weapons)
        sets_text = knowledge.set_catalog_text()
        if sets_text:
            parts.append(sets_text)
        parts.append("请基于以上真实数据生成攻略条目。")
        user_content = "\n\n".join(parts)
    else:
        user_content = _character_lines(character) + "\n请生成攻略条目。"
    try:
        body = None
        for attempt in range(2):
            try:
                reply = llm.chat(
                    [
                        {"role": "system", "content": GUIDE_PROMPT},
                        {"role": "user", "content": user_content},
                    ],
                    json_mode=True,
                    temperature=0.2,
                    thinking=None if attempt == 0 else False,
                )
                body = llm.parse_json_reply(reply)
                if not isinstance(body, dict) or "weights" not in body:
                    raise ValueError("模型返回缺少 weights")
                break
            except Exception as exc:  # noqa: BLE001
                error = str(exc)
                body = None
                if attempt == 1:
                    raise
        if body is None:
            raise ValueError("模型未返回有效攻略")
        info = char_info(character) or {}
        if info.get("element"):
            body["element"] = info["element"]
        if info.get("weapon"):
            body["weapon"] = info["weapon"]
        _save_guide(conn, character, body, "ai-init")
        result = get_guide(conn, character)
        if result is not None:
            result["_error"] = None
        return result
    except Exception as exc:  # noqa: BLE001
        error = str(exc)
    fallback = {
        "role": "通用",
        "main_stats": {},
        "sets": [],
        "weights": GENERIC_WEIGHTS,
        "target": {},
        "notes": ["模型攻略初始化失败，使用通用权重评分"],
        "_source": "fallback",
        "_error": error,
    }
    return fallback


# ---------------- 本地评分 ----------------
def _clean_pieces(raw: list) -> list[dict]:
    pieces = []
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        slot = item.get("slot")
        if slot not in SLOTS:
            continue
        subs = []
        for sub in item.get("subs") or []:
            stat = sub.get("stat") if isinstance(sub, dict) else None
            try:
                value = float(sub.get("value") or 0)
            except (TypeError, ValueError):
                value = 0.0
            if stat in SUB_STATS and value > 0:
                subs.append({"stat": stat, "value": value})
        pieces.append(
            {
                "slot": slot,
                "set": str(item.get("set") or "").strip(),
                "main": item.get("main") if item.get("main") in MAIN_STATS.get(slot, []) else (MAIN_STATS[slot][0] if slot in ("生之花", "死之羽") else None),
                "star": int(item.get("star") or 5),
                "level": int(item.get("level") or 0),
                "subs": subs[:4],
            }
        )
    return pieces


def score(pieces: list[dict], weights: dict | None = None) -> dict:
    weights = weights or {}
    if sum(float(v or 0) for v in weights.values()) <= 0:
        weights = dict(GENERIC_WEIGHTS)
    else:
        weights = {**GENERIC_WEIGHTS, **weights}
    total_rolls = 0.0
    per_piece = []
    for piece in pieces:
        rolls = 0.0
        for sub in piece["subs"]:
            bench = BENCH.get(sub["stat"])
            if not bench:
                continue
            rolls += (sub["value"] / bench) * float(weights.get(sub["stat"], 0.0))
        cap = MAX_ROLLS_PER_PIECE
        total_rolls += min(rolls, cap)
        per_piece.append(
            {
                "slot": piece["slot"],
                "set": piece["set"],
                "main": piece["main"],
                "rolls": round(rolls, 2),
                "score": round(min(rolls / cap, 1.0) * 100, 1),
            }
        )
    max_rolls = MAX_ROLLS_PER_PIECE * max(len(pieces), 1)
    crit = 0.0
    for piece in pieces:
        if piece["main"] == "暴击率":
            crit += 31.1 * 2  # 5★ 满级主词条
        elif piece["main"] == "暴击伤害":
            crit += 62.2
        for sub in piece["subs"]:
            if sub["stat"] == "暴击率":
                crit += sub["value"] * 2
            elif sub["stat"] == "暴击伤害":
                crit += sub["value"]
    return {
        "pieces": per_piece,
        "rolls": round(total_rolls, 1),
        "max_rolls": max_rolls,
        "score": round(min(total_rolls / max_rolls, 1.0) * 100, 1) if max_rolls else 0,
        "cv": round(crit, 1),
    }


# ---------------- 模型分析 ----------------
ANALYZE_PROMPT = """你是《原神》圣遗物与配装顾问。用户会给出一套圣遗物（可能只填了部分部位）和一份攻略库条目。
请基于「本地评分事实」和「攻略库」给出可执行的提升建议，不要编造不存在的数值。
只输出 JSON：
{
  "score": 0-100 的综合评分（可与本地评分略有出入，但需合理）,
  "verdict": "一句话结论",
  "strengths": ["2-4 条优点"],
  "weaknesses": ["1-4 条短板"],
  "upgrade_priority": ["按优先级排序的洗练/替换建议"],
  "target_gap": "与参考面板的差距，尽量给数字",
  "guide_patch": {"notes": ["可选：补充攻略要点"], "weights": {"可选：修正词条权重"}} 
}
guide_patch 没有新信息时返回 null。
如果该角色较新、你对其具体机制不完全确定，请基于已有信息给出保守但可执行的建议，并在 weaknesses 或 target_gap 中注明不确定性，不要直接拒绝分析。"""


def analyze(conn, character: str, raw_pieces: list, use_ai: bool = True) -> dict:
    if not character or not str(character).strip():
        raise ValueError("角色不能为空")
    init(conn)
    character = str(character).strip()
    pieces = _clean_pieces(raw_pieces)
    if not pieces:
        raise ValueError("至少录入一个部位")

    guide = ensure_guide(conn, character) if use_ai else (get_guide(conn, character) or {"weights": GENERIC_WEIGHTS, "_source": "generic"})
    guide = guide or {}
    local = score(pieces, guide.get("weights"))

    result: dict = {
        "character": character,
        "pieces": pieces,
        "local": local,
        "guide": guide,
        "ai": None,
        "error": None,
    }
    if not use_ai:
        return result

    guide_for_prompt = {k: v for k, v in guide.items() if not k.startswith("_")}
    user_payload = {
        "角色": character,
        "角色信息": char_info(character) or {},
        "角色天赋": (knowledge.character_context(character) or "")[:3000],
        "攻略库": guide_for_prompt,
        "圣遗物": pieces,
        "本地评分": local,
    }
    try:
        reply = llm.chat(
            [
                {"role": "system", "content": ANALYZE_PROMPT},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            json_mode=True,
            temperature=0.3,
        )
        ai = llm.parse_json_reply(reply)
        result["ai"] = ai
        # 模型维护攻略库：把增量补丁合并进去
        patch = ai.get("guide_patch")
        if isinstance(patch, dict) and patch:
            merged = {k: v for k, v in guide.items() if not k.startswith("_")}
            notes = list(merged.get("notes") or [])
            for note in patch.get("notes") or []:
                if isinstance(note, str) and note.strip() and note not in notes:
                    notes.append(note.strip())
            if notes:
                merged["notes"] = notes[:8]
            if isinstance(patch.get("weights"), dict):
                merged["weights"] = {**merged.get("weights", {}), **patch["weights"]}
            _save_guide(conn, character, merged, "ai-updated")
            result["guide"] = get_guide(conn, character) or merged
    except Exception as exc:  # noqa: BLE001
        result["error"] = str(exc)

    conn.execute(
        "INSERT INTO artifact_analyses(character, pieces, score, result, created_at) VALUES(?,?,?,?,?)",
        (
            character,
            json.dumps(pieces, ensure_ascii=False),
            (result.get("ai") or {}).get("score") or local["score"],
            json.dumps(result, ensure_ascii=False),
            db.now(),
        ),
    )
    conn.commit()
    return result


def history(conn, limit: int = 20) -> list[dict]:
    init(conn)
    rows = conn.execute(
        "SELECT id, character, score, created_at FROM artifact_analyses ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]
