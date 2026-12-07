"""关系网（复刻 ties）：角色语音里「关于某人」的原话，圆形名册 + 两两对读。"""
from __future__ import annotations

import re

from pathlib import Path

from . import config, knowledge, lore

TITLE_RE = re.compile(r"^(.+?)·关于(.+?)…$")
_CACHE: dict | None = None


def _speaker_ok(name: str) -> bool:
    return len(name) >= 2


def data() -> dict:
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    chars = {}
    for char in knowledge.load()["characters"].values():
        name = (char.get("name") or "").strip()
        if not _speaker_ok(name):
            continue
        chars[name] = {"name": name, "element": char.get("element") or ""}
    chars.setdefault("派蒙", {"name": "派蒙", "element": ""})

    conn = lore.connect()
    try:
        rows = conn.execute("SELECT id, title, text FROM docs WHERE kind = '角色语音'").fetchall()
    finally:
        conn.close()

    links = []
    for row in rows:
        match = TITLE_RE.match(row["title"] or "")
        if not match:
            continue
        speaker, target = match.group(1).strip(), match.group(2).strip()
        if speaker not in chars or target not in chars or speaker == target:
            continue
        quote = (row["text"] or "").strip()
        quote = re.sub(r"^[^\n：]{0,12}：", "", quote, count=1).strip()
        links.append({"source": speaker, "target": target, "quote": quote, "doc_id": row["id"]})

    avatar_dir = config.DATA_DIR / "avatars"
    nodes = []
    for char in chars.values():
        has_avatar = (avatar_dir / f"{char['name']}.png").is_file()
        nodes.append({**char, "avatar": f"/avatars/{char['name']}.png" if has_avatar else ""})
    result = {"nodes": nodes, "links": links}
    _CACHE = result
    return result


def pair(a: str, b: str) -> dict:
    links = data()["links"]
    ab = next((link["quote"] for link in links if link["source"] == a and link["target"] == b), "")
    ba = next((link["quote"] for link in links if link["source"] == b and link["target"] == a), "")
    return {"a": a, "b": b, "ab": ab, "ba": ba}
