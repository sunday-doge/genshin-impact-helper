"""构建「原学家」资料库：把角色故事、语音、武器/圣遗物故事等整理进 data/lore.db。

数据来源：
  - TextMapCHS.json + FetterStoryExcelConfigData.json + FetterInfoExcelConfigData.json（DimbreathBot/AnimeGameData，MIT）
  - genshin-db（角色语音、武器故事、圣遗物故事、地理志）

用法：python tools/build_lore.py
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
LORE_DB = DATA / "lore.db"
TEXTMAP = DATA / "TextMapCHS.json"
FETTER_STORY = DATA / "FetterStoryExcelConfigData.json"
FETTER_INFO = DATA / "FetterInfoExcelConfigData.json"
GENSHIN_DB = ROOT / "tmp" / "db2" / "pkg" / "package" / "src" / "min" / "data.min.json"

COLOR_RE = re.compile(r"<[^>]+>|\{[^}]*\}")


def clean(text: str | None) -> str:
    if not text:
        return ""
    text = COLOR_RE.sub("", text)
    return text.replace("\\n", "\n").strip()


def load_json(path: Path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def build() -> dict:
    if not TEXTMAP.is_file():
        sys.exit(f"缺少 {TEXTMAP}")
    textmap = load_json(TEXTMAP)
    db = sqlite3.connect(LORE_DB)
    db.executescript(
        """
        DROP TABLE IF EXISTS docs;
        DROP TABLE IF EXISTS docs_fts;
        CREATE TABLE docs(
            id INTEGER PRIMARY KEY,
            kind TEXT,
            title TEXT,
            character TEXT,
            source TEXT,
            text TEXT
        );
        CREATE VIRTUAL TABLE docs_fts USING fts5(title, text, content='docs', content_rowid='id', tokenize='trigram');
        """
    )
    # trigram 分词对中文更友好；若不支持则退回 unicode61
    rows: list[tuple] = []
    seen_texts: set[str] = set()

    def add(kind: str, title: str, character: str, source: str, text: str) -> None:
        text = clean(text)
        if not text or len(text) < 10:
            return
        normalized = re.sub(r"\s+", "", text)
        if len(normalized) >= 20:
            digest = hashlib.md5(normalized.encode("utf-8")).hexdigest()
            if digest in seen_texts:
                return
            seen_texts.add(digest)
        rows.append((kind, title, character, source, text))

    # 1) 角色故事
    fetters = load_json(FETTER_STORY)
    finfo = load_json(FETTER_INFO)
    avatar_names: dict[int, str] = {}
    for item in finfo:
        avatar_id = item.get("avatarId")
        name_hash = item.get("avatarNameTextMapHash") or item.get("nameTextMapHash")
        if avatar_id and name_hash:
            avatar_names[avatar_id] = textmap.get(str(name_hash), "")
    for item in fetters:
        avatar_id = item.get("avatarId")
        name = avatar_names.get(avatar_id, "")
        title_hash = item.get("storyTitleTextMapHash")
        title = textmap.get(str(title_hash), "") if title_hash else ""
        for idx, key in enumerate(("storyContextTextMapHash", "storyContext2TextMapHash"), start=1):
            text_hash = item.get(key)
            if not text_hash:
                continue
            body = textmap.get(str(text_hash), "")
            if body:
                add("角色故事", f"{name}·{title or f'故事{idx}'}", name, "fetter", body)

    # 2) 语音（genshin-db）
    if GENSHIN_DB.is_file():
        cs = load_json(GENSHIN_DB)["data"]["ChineseSimplified"]
        for key, vo in (cs.get("voiceovers") or {}).items():
            char = (cs.get("characters") or {}).get(key) or {}
            name = char.get("name") or vo.get("name") or key
            for line in vo.get("friendLines") or []:
                title = line.get("title") or ""
                text = line.get("description") or ""
                add("角色语音", f"{name}·{title}", name, "voice", text)
            for line in vo.get("actionLines") or []:
                title = line.get("title") or ""
                text = line.get("description") or ""
                add("角色语音", f"{name}·{title}", name, "voice", text)

        # 3) 武器故事
        for weapon in (cs.get("weapons") or {}).values():
            name = weapon.get("name") or ""
            story = weapon.get("story") or ""
            add("武器故事", name, "", "weapon", story)

        # 4) 圣遗物故事
        for artifact in (cs.get("artifacts") or {}).values():
            set_name = artifact.get("name") or ""
            for slot in ("flower", "plume", "sands", "goblet", "circlet"):
                piece = artifact.get(slot) or {}
                piece_name = piece.get("name") or ""
                story = piece.get("story") or ""
                add("圣遗物故事", f"{set_name}·{piece_name}", "", "artifact", story)

        # 5) 角色介绍 / 天赋
        for char in (cs.get("characters") or {}).values():
            name = char.get("name") or ""
            add("角色介绍", name, name, "char", char.get("description") or "")
            for talent in char.get("talents") or []:
                add("天赋", f"{name}·{talent.get('name')}", name, "talent", talent.get("description") or "")

        # 6) 地理志
        for geo in (cs.get("geographies") or {}).values():
            name = geo.get("name") or ""
            desc = geo.get("description") or ""
            add("地理志", name, "", "geo", desc)

    # 7) 角色故事（客户端解包：FetterStory + TextMap）
    fetter_path = DATA / "lore-config" / "FetterStory.json"
    avatar_path = DATA / "lore-config" / "AvatarExcel.json"
    if fetter_path.is_file():
        fetters = load_json(fetter_path)
        names: dict[int, str] = {}
        if avatar_path.is_file():
            for row in load_json(avatar_path):
                aid = row.get("avatarId")
                name_hash = row.get("nameTextMapHash")
                if aid and name_hash:
                    names[aid] = textmap.get(str(name_hash), "")
        for item in fetters:
            aid = item.get("avatarId")
            name = names.get(aid, "")
            title_hash = item.get("storyTitleTextMapHash")
            title = textmap.get(str(title_hash), "") if title_hash else ""
            for key in ("storyContextTextMapHash", "storyContext2TextMapHash"):
                body_hash = item.get(key)
                if not body_hash:
                    continue
                body = textmap.get(str(body_hash), "")
                if body:
                    add("角色故事", f"{name}·{title or '故事'}", name, "fetter", body)

    # 8) BWIKI：角色故事 / 书籍
    bwiki_path = DATA / "bwiki.json"
    if bwiki_path.is_file():
        bwiki = load_json(bwiki_path)
        for item in bwiki.get("stories") or []:
            add("角色故事", item.get("title") or "", item.get("character") or "", "bwiki", item.get("text") or "")
        for item in bwiki.get("books") or []:
            add("书籍", item.get("title") or "", "", "bwiki", item.get("text") or "")

    # 9) BWIKI：任务剧情
    quest_path = DATA / "bwiki_quests.json"
    if quest_path.is_file():
        for item in load_json(quest_path):
            add("任务剧情", item.get("title") or "", "", "bwiki", item.get("text") or "")

    cur = db.cursor()
    cur.executemany(
        "INSERT INTO docs(kind, title, character, source, text) VALUES(?,?,?,?,?)", rows
    )
    db.commit()
    try:
        cur.execute("INSERT INTO docs_fts(docs_fts) VALUES('rebuild')")
    except sqlite3.OperationalError:
        pass
    db.commit()
    counts = dict(cur.execute("SELECT kind, COUNT(*) FROM docs GROUP BY kind").fetchall())
    total = cur.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
    db.close()
    return {"total": total, "kinds": counts}


if __name__ == "__main__":
    print(build())
