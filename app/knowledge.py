"""本地资料库：角色天赋、武器被动、圣遗物套装效果（来自 genshin-db）。

数据通过 npm registry 分发（MIT 协议），支持在应用内检查更新 / 重新导入。
"""
from __future__ import annotations

import io
import json
import re
import tarfile
import time
import urllib.request

from . import config

KB_PATH = config.DATA_DIR / "knowledge.json"
REGISTRY_URL = "https://registry.npmjs.org/genshin-db/latest"
TARBALL_MEMBER = "src/min/data.min.json"

_CACHE: dict | None = None
_VERSION: str | None = None
_BUILT_AT: int | None = None

EMPTY = {"characters": {}, "weapons": {}, "sets": {}}

TALENT_SLOTS = [
    ("combat1", "普通攻击"),
    ("combat2", "元素战技"),
    ("combat3", "元素爆发"),
    ("passive1", "固有天赋1"),
    ("passive2", "固有天赋2"),
    ("passive3", "固有天赋3"),
    ("passive4", "固有天赋4"),
]
COLOR_RE = re.compile(r"<[^>]+>")


def _clean(text: str | None) -> str:
    if not text:
        return ""
    return COLOR_RE.sub("", text).replace("**", "").strip()


def build_from_source(data: dict, version: str | None = None) -> dict:
    """把 genshin-db 的 data.min.json 转换为精简知识库。"""
    cs = data["data"]["ChineseSimplified"]
    characters: dict[str, dict] = {}
    talents = cs.get("talents") or {}
    for key, c in (cs.get("characters") or {}).items():
        t = talents.get(key) or {}
        talent_list = []
        for slot, label in TALENT_SLOTS:
            item = t.get(slot)
            if not isinstance(item, dict) or not item.get("name"):
                continue
            talent_list.append(
                {
                    "slot": label,
                    "name": item["name"],
                    "description": _clean(item.get("description") or item.get("descriptionRaw")),
                }
            )
        characters[c["name"]] = {
            "name": c["name"],
            "rarity": c.get("rarity"),
            "element": c.get("elementText"),
            "weapon": c.get("weaponText"),
            "title": c.get("title"),
            "description": _clean(c.get("description")),
            "constellation": c.get("constellation"),
            "talents": talent_list,
        }

    weapons: dict[str, dict] = {}
    for w in (cs.get("weapons") or {}).values():
        r1 = w.get("r1")
        passive = r1.get("description") if isinstance(r1, dict) else (r1 or "")
        weapons[w["name"]] = {
            "name": w["name"],
            "type": w.get("weaponText"),
            "rarity": w.get("rarity"),
            "baseAtk": w.get("baseAtkValue"),
            "mainStat": w.get("mainStatText"),
            "effect": w.get("effectName"),
            "passive": _clean(passive),
        }

    sets: dict[str, dict] = {}
    for a in (cs.get("artifacts") or {}).values():
        sets[a["name"]] = {
            "name": a["name"],
            "rarity": a.get("rarityList") or [],
            "effect2": _clean(a.get("effect2Pc")),
            "effect4": _clean(a.get("effect4Pc")),
        }

    return {
        "source": "genshin-db",
        "version": version or "",
        "built_at": int(time.time()),
        "characters": characters,
        "weapons": weapons,
        "sets": sets,
    }


def load() -> dict:
    global _CACHE, _VERSION, _BUILT_AT
    if _CACHE is None:
        if KB_PATH.is_file():
            try:
                data = json.loads(KB_PATH.read_text(encoding="utf-8"))
                _VERSION = data.get("version") or None
                _BUILT_AT = data.get("built_at")
                _CACHE = {
                    "characters": data.get("characters") or {},
                    "weapons": data.get("weapons") or {},
                    "sets": data.get("sets") or {},
                }
            except (OSError, ValueError):
                _CACHE = dict(EMPTY)
        else:
            _CACHE = dict(EMPTY)
    return _CACHE


def reload() -> None:
    global _CACHE, _VERSION, _BUILT_AT
    _CACHE = None
    _VERSION = None
    _BUILT_AT = None
    load()


def available() -> bool:
    return bool(load()["characters"])


def status() -> dict:
    data = load()
    return {
        "available": bool(data["characters"]),
        "version": _VERSION or "",
        "built_at": _BUILT_AT,
        "characters": len(data["characters"]),
        "weapons": len(data["weapons"]),
        "sets": len(data["sets"]),
    }


def latest_release() -> dict:
    req = urllib.request.Request(REGISTRY_URL, headers={"User-Agent": "genshin-helper/0.1"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return {"version": payload.get("version"), "tarball": (payload.get("dist") or {}).get("tarball")}


def update_from_npm() -> dict:
    """从 npm registry 下载最新包并重建 knowledge.json。"""
    release = latest_release()
    tarball = release.get("tarball")
    if not tarball:
        raise RuntimeError("npm 返回的数据里没有 tarball 地址")
    req = urllib.request.Request(tarball, headers={"User-Agent": "genshin-helper/0.1"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        blob = resp.read()
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        member = next((m for m in tar.getmembers() if m.name.endswith(TARBALL_MEMBER)), None)
        if member is None:
            raise RuntimeError("压缩包里没有找到 data.min.json")
        handle = tar.extractfile(member)
        if handle is None:
            raise RuntimeError("无法读取 data.min.json")
        raw = handle.read()
    source = json.loads(raw.decode("utf-8"))
    knowledge = build_from_source(source, release.get("version"))
    KB_PATH.parent.mkdir(parents=True, exist_ok=True)
    KB_PATH.write_text(json.dumps(knowledge, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    reload()
    return {"ok": True, "version": release.get("version"), **status()}


def character(name: str) -> dict | None:
    return load()["characters"].get(name)


def weapons_for(name: str) -> list[dict]:
    char = character(name)
    if not char:
        return []
    weapon_type = char.get("weapon")
    rows = [
        w
        for w in load()["weapons"].values()
        if w.get("type") == weapon_type and int(w.get("rarity") or 0) >= 4
    ]
    rows.sort(key=lambda w: (-int(w.get("rarity") or 0), w["name"]))
    return rows


def artifact_sets() -> list[dict]:
    rows = [s for s in load()["sets"].values() if 5 in (s.get("rarity") or [])]
    rows.sort(key=lambda s: s["name"])
    return rows


def character_context(name: str, max_talent_chars: int = 500) -> str:
    char = character(name)
    if not char:
        return ""
    lines = [f"角色：{char['name']}（{char.get('rarity')}星 · {char.get('element')} · {char.get('weapon')}）"]
    if char.get("title"):
        lines.append(f"称号：{char['title']}")
    if char.get("description"):
        lines.append(f"简介：{char['description'][:200]}")
    lines.append("天赋：")
    for talent in char.get("talents") or []:
        desc = (talent.get("description") or "").replace("\n", " ")
        if len(desc) > max_talent_chars:
            desc = desc[:max_talent_chars] + "…"
        lines.append(f"- {talent['slot']}「{talent['name']}」：{desc}")
    return "\n".join(lines)


def weapon_catalog_text(name: str) -> str:
    rows = weapons_for(name)
    if not rows:
        return ""
    lines = [f"可用的{rows[0].get('type') or ''}武器（4★及以上，共 {len(rows)} 把，被动为精炼1）："]
    for w in rows:
        passive = (w.get("passive") or "").replace("\n", " ")
        if len(passive) > 160:
            passive = passive[:160] + "…"
        lines.append(
            f"- {w['name']}（{w.get('rarity')}★，主属性 {w.get('mainStat') or '—'}，{w.get('effect') or ''}：{passive}）"
        )
    return "\n".join(lines)


def set_catalog_text() -> str:
    rows = artifact_sets()
    if not rows:
        return ""
    lines = [f"五星圣遗物套装（共 {len(rows)} 套）："]
    for s in rows:
        effect2 = (s.get("effect2") or "").replace("\n", " ")
        effect4 = (s.get("effect4") or "").replace("\n", " ")
        if len(effect4) > 180:
            effect4 = effect4[:180] + "…"
        lines.append(f"- {s['name']}：2件套 {effect2}｜4件套 {effect4}")
    return "\n".join(lines)
