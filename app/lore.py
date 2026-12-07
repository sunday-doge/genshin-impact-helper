"""原学家：本地剧情/文本资料库的检索与问答。"""
from __future__ import annotations

import json
import re
import sqlite3

from . import bili, config, knowledge, llm

DB_PATH = config.DATA_DIR / "lore.db"
MAX_DOC_CHARS = 1000

ASK_PROMPT = """你是《原神》剧情考据助手。下面是从本地资料库检索到的片段，请只依据这些资料回答。
规则：
1. 官方/文本资料里的内容可以作为「设定」陈述；B 站观点属于玩家推论，必须明确标注「玩家推测」并说明依据不足。
2. 不要编造；资料不足时直接说「资料里没有提到」。
3. 回答用中文，分点或分段，简洁准确。
4. 引用文本资料用 [1]、[2]；引用视频观点用 [V1]、[V2]。
5. 如果问题涉及多个角色或事件，先给结论再给依据。"""


def connect() -> sqlite3.Connection:
    if not DB_PATH.is_file():
        raise RuntimeError("资料库尚未构建，请先运行 python tools/build_lore.py")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE IF NOT EXISTS lore_notes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            tags TEXT DEFAULT '',
            created_at INTEGER,
            updated_at INTEGER
        )"""
    )
    conn.commit()
    return conn


def stats() -> dict:
    if not DB_PATH.is_file():
        return {"ready": False, "total": 0, "kinds": {}}
    conn = connect()
    try:
        rows = conn.execute("SELECT kind, COUNT(*) n FROM docs GROUP BY kind ORDER BY n DESC").fetchall()
        total = conn.execute("SELECT COUNT(*) n FROM docs").fetchone()["n"]
        return {"ready": True, "total": total, "kinds": {r["kind"]: r["n"] for r in rows}}
    finally:
        conn.close()


STOP_CHARS = set("的什么为怎如何哪吗呢了是我你他她它会能要想就都也还很太更最把被让给对从向在与和及或这那")

STOP_TERMS = {
    "什么", "是什", "么是", "的是", "是的", "这个", "那个", "如何", "怎么", "为什", "什么",
    "一个", "可以", "有没", "没有", "他/她", "以及", "关于", "是否", "哪些", "怎样",
}
MAX_WINDOW = 1200


_ALIAS_CACHE: tuple[float, dict[str, str]] | None = None


def _aliases() -> dict[str, str]:
    """角色别名表（data/aliases.json），用于检索时的同义词扩展。"""
    import time

    global _ALIAS_CACHE
    if _ALIAS_CACHE is not None and time.time() - _ALIAS_CACHE[0] < 300:
        return _ALIAS_CACHE[1]
    mapping: dict[str, str] = {}
    try:
        raw = json.loads((config.DATA_DIR / "aliases.json").read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            mapping = {str(k): str(v) for k, v in raw.items() if k and v and not str(k).startswith("_")}
    except (OSError, ValueError):
        mapping = {}
    _ALIAS_CACHE = (time.time(), mapping)
    return mapping


def _terms(query: str) -> dict[str, float]:
    """检索词及其权重：整句 / 4-gram / 3-gram / 2-gram + 角色名。"""
    text = re.sub(r"[\s，。！？、；：,.!?;:「」『』（）()\[\]\-—…]+", "", query or "")
    terms: dict[str, float] = {}
    if 2 <= len(text) <= 40:
        terms[text] = 6.0
    for size, weight in ((6, 6.0), (5, 5.5), (4, 4.5), (3, 3.0), (2, 1.2)):
        for index in range(max(0, len(text) - size + 1)):
            term = text[index : index + size]
            if term in STOP_TERMS:
                continue
            if size <= 2 and all(ch in STOP_CHARS for ch in term):
                continue
            if size >= 3 and sum(1 for ch in term if ch in STOP_CHARS) / size >= 0.5:
                continue
            terms[term] = max(terms.get(term, 0.0), weight)
    try:
        for name in knowledge.load()["characters"]:
            if name and name in (query or ""):
                terms[name] = 7.0
    except Exception:  # noqa: BLE001
        pass
    try:
        for alias, canonical in _aliases().items():
            if alias in (query or ""):
                terms[canonical] = max(terms.get(canonical, 0.0), 6.0)
            if canonical in (query or ""):
                terms[alias] = max(terms.get(alias, 0.0), 5.0)
    except Exception:  # noqa: BLE001
        pass
    return terms


def _window(text: str, hit: tuple[int, str] | None, size: int = MAX_WINDOW) -> str:
    """取命中位置附近的一段，避免长文档只截开头导致相关段落丢失。"""
    text = text or ""
    if not hit:
        return text[:size]
    pos, term = hit
    left = max(0, pos - size // 3)
    right = min(len(text), left + size)
    return text[left:right]


def _cluster_window(
    text: str,
    positions: list[tuple[int, int]],
    weights: list[float],
    size: int = MAX_WINDOW,
) -> str:
    """选一个包含最多不同检索词的窗口，避免只截到某一个高频词附近。"""
    if not text:
        return ""
    if not positions:
        return text[:size]
    half = size // 2
    best_pos = positions[0][0]
    best_value = -1.0
    for pos, _idx in positions:
        seen: dict[int, float] = {}
        for other, index in positions:
            if abs(other - pos) <= half:
                seen[index] = max(seen.get(index, 0.0), weights[index])
        value = sum(seen.values())
        if value > best_value:
            best_value = value
            best_pos = pos
    left = max(0, min(best_pos - half, max(0, len(text) - size)))
    return text[left : left + size]


def search(query: str, kind: str = "", character: str = "", limit: int = 30) -> dict:
    """检索页用的列表搜索：标题/正文 LIKE，标题命中优先。"""
    query = (query or "").strip()
    if not query:
        return {"items": [], "total": 0}
    conn = connect()
    try:
        where = ["(text LIKE ? OR title LIKE ?)"]
        params = [f"%{query}%", f"%{query}%"]
        if kind:
            where.append("kind = ?")
            params.append(kind)
        if character:
            where.append("character LIKE ?")
            params.append(f"%{character}%")
        clause = " WHERE " + " AND ".join(where)
        total = conn.execute(f"SELECT COUNT(*) n FROM docs{clause}", params).fetchone()["n"]
        rows = conn.execute(
            f"SELECT id, kind, title, character, text FROM docs{clause}"
            f" ORDER BY (title LIKE ?) DESC, length(text) ASC LIMIT ?",
            [*params, f"%{query}%", max(1, min(limit, 100))],
        ).fetchall()
        items = []
        for row in rows:
            text = row["text"] or ""
            pos = text.find(query)
            start = max(0, pos - 40) if pos >= 0 else 0
            snippet = text[start : start + 160].replace("\n", " ")
            items.append(
                {
                    "id": row["id"],
                    "kind": row["kind"],
                    "title": row["title"],
                    "character": row["character"],
                    "snippet": snippet,
                }
            )
        return {"items": items, "total": total}
    finally:
        conn.close()


def _retrieve(query: str, limit: int = 8) -> list[dict]:
    """IDF 加权的 n-gram 检索：长且稀有的短语权重更高。"""
    
    import math

    terms = _terms(query)
    if not terms:
        return []
    items = list(terms.items())
    try:
        character_names = set(knowledge.load()["characters"])
    except Exception:  # noqa: BLE001
        character_names = set()
    conn = connect()
    try:
        rows = conn.execute("SELECT id, kind, title, character, text FROM docs").fetchall()
        matched: list[list[int]] = []
        df = [0] * len(items)
        positions_all: list[list[tuple[int, int]]] = []
        for row in rows:
            text = row["text"] or ""
            title = row["title"] or ""
            hits = []
            positions: list[tuple[int, int]] = []
            for index, (term, _weight) in enumerate(items):
                if term in text or term in title:
                    hits.append(index)
                    df[index] += 1
                    pos = text.find(term)
                    if pos >= 0:
                        positions.append((pos, index))
            matched.append(hits)
            positions_all.append(positions)
        total = max(1, len(rows))
        idf = [math.log((total + 1) / (count + 1)) + 0.5 for count in df]
        scored = []
        for row, hits, positions in zip(rows, matched, positions_all):
            if not hits:
                continue
            score = 0.0
            for i in hits:
                term = items[i][0]
                tf = row["text"].count(term) if row["text"] else 0
                tf = min(tf, 6)
                score += items[i][1] * idf[i] * (1.0 + math.log(1 + tf))
            title = row["title"] or ""
            score += sum(2.0 * idf[i] for i in hits if items[i][0] in title)
            for i in hits:
                term = items[i][0]
                if len(term) >= 2 and term in character_names and title.startswith(term):
                    score += 25.0
                    break
            if len(positions) >= 2:
                ordered = sorted(pos for pos, _idx in positions)
                gap = min(b - a for a, b in zip(ordered, ordered[1:]))
                if gap <= 30:
                    score += 12  # 多个检索词在正文中靠得很近，说明是同一段论述
            best = None
            best_value = 0.0
            text = row["text"] or ""
            for i in hits:
                value = items[i][1] * idf[i]
                if value > best_value:
                    pos = text.find(items[i][0])
                    if pos >= 0:
                        best_value = value
                        best = (pos, items[i][0])
            scored.append((score, len(hits), row, best))
        scored.sort(key=lambda item: (-item[0], -item[1]))
        result = []
        for score, hits, row, best in scored[:limit]:
            doc = dict(row)
            center_weights = [
                0.0 if items[i][0] in character_names else items[i][1] * idf[i]
                for i in range(len(items))
            ]
            text_all = doc.get("text") or ""
            doc_positions: list[tuple[int, int]] = []
            for index, (term, _weight) in enumerate(items):
                start = 0
                found = 0
                while found < 6:
                    pos = text_all.find(term, start)
                    if pos < 0:
                        break
                    doc_positions.append((pos, index))
                    start = pos + max(1, len(term))
                    found += 1
            doc["_window"] = _cluster_window(text_all, doc_positions, center_weights)
            doc["_score"] = round(score, 1)
            result.append(doc)
        return result
    finally:
        conn.close()



PLAN_PROMPT = """你是《原神》剧情资料的检索规划助手。用户会问一个剧情问题，请为全文检索做准备：
1. entities：问题涉及的角色、地点、物品或任务名（用游戏文本里的正式叫法）
2. keywords：原文里可能出现的词或同义说法，3~8 个
3. queries：3 条适合全文检索的短查询（每条 3~12 字，尽量贴近游戏文本里的说法）
注意：
- 如果问题是「是什么 / 本质 / 由来 / 原理」这类，keywords 必须包含「本质」「定义」「来历」等词，queries 至少一条写成「X的本质」「X是什么」的形式。
- 如果问题里有角色名，queries 里带上该角色名。
只输出 JSON：{"entities": ["..."], "keywords": ["..."], "queries": ["...", "...", "..."]}"""


def _lore_model() -> str | None:
    value = (llm.load_settings().get("lore_model") or "").strip()
    return value or None


def _lore_effort() -> str:
    value = str(llm.load_settings().get("lore_thinking") or "").strip().lower()
    return "low" if value in ("1", "true", "on", "yes") else "none"


def _plan(question: str) -> dict:
    """让模型先把问题拆成实体/关键词/检索短句；失败则退回原问题。"""
    try:
        reply = llm.chat(
            [{"role": "system", "content": PLAN_PROMPT}, {"role": "user", "content": question}],
            json_mode=True,
            temperature=0.2,
            max_tokens=400,
        )
        data = llm.parse_json_reply(reply)
        if not isinstance(data, dict):
            return {}
        result = {}
        for key in ("entities", "keywords", "queries"):
            values = data.get(key)
            if isinstance(values, list):
                result[key] = [str(v).strip() for v in values if str(v).strip()][:8]
        return result
    except Exception:  # noqa: BLE001
        return {}


IDENTITY_HINTS = ("身份", "是谁", "来历", "出身", "来自", "本质", "真身")


def _entity_names(question: str) -> list[str]:
    """从问题里找出角色/NPC 名（用于身份类问题的检索扩展）。"""
    names = []
    try:
        for name in knowledge.load()["characters"]:
            if name and len(name) >= 2 and name in question:
                names.append(name)
    except Exception:  # noqa: BLE001
        pass
    try:
        raw = json.loads((config.DATA_DIR / "npcs.json").read_text(encoding="utf-8"))
        for item in raw if isinstance(raw, list) else []:
            name = str(item.get("name") or "") if isinstance(item, dict) else ""
            if name and len(name) >= 2 and name in question and name not in names:
                names.append(name)
    except (OSError, ValueError):
        pass
    return names[:3]


def _expansion_queries(question: str) -> list[str]:
    """身份类问题补充「来自/身份」等检索式，帮助找到散落的定义。"""
    if not any(hint in question for hint in IDENTITY_HINTS):
        return []
    queries = []
    for name in _entity_names(question):
        queries.append(f"{name} 来自")
        queries.append(f"{name} 造物")
    return queries[:4]


def _retrieve_multi(question: str, plan: dict, limit: int = 8) -> list[dict]:
    """原问题 + 规划出的短查询一起检索，按排名融合（RRF）。"""
    weighted: list[tuple[str, float]] = [(question, 1.0)]
    for query in (plan.get("queries") or [])[:3]:
        if query and all(existing != query for existing, _ in weighted):
            weighted.append((query, 0.9))
    for query in _expansion_queries(question):
        if query and all(existing != query for existing, _ in weighted):
            weighted.append((query, 1.4))
    keywords = plan.get("keywords") or []
    if keywords:
        weighted.append((" ".join(keywords[:6]), 0.8))
    fused: dict[int, dict] = {}
    for query_index, (query, weight) in enumerate(weighted[:5]):
        for rank, doc in enumerate(_retrieve(query, 5), 1):
            entry = fused.setdefault(doc["id"], {"doc": doc, "score": 0.0})
            entry["score"] += weight / (40 + rank) + (0.03 if query_index == 0 else 0.0)
            if (doc.get("_score") or 0) > (entry["doc"].get("_score") or 0):
                entry["doc"] = doc
    merged = sorted(fused.values(), key=lambda entry: -entry["score"])[:limit]
    return [entry["doc"] for entry in merged]


RERANK_PROMPT = """下面是一个《原神》剧情问题和若干候选资料。请选出最能回答该问题的资料（最多 {top} 篇），按相关度从高到低排序。
只输出 JSON：{{"ids": [编号, ...]}}，编号必须是候选里的编号。"""


def _rerank(question: str, docs: list[dict], top: int = 6) -> list[dict]:
    """用轻量模型对候选资料做一次相关性重排；失败时保持原顺序。"""
    if len(docs) <= top:
        return docs
    listing = []
    for index, doc in enumerate(docs):
        snippet = (doc.get("_window") or doc.get("text") or "")[:180].replace("\n", " ")
        listing.append(f"[{index}] 《{doc.get('title', '')}》({doc.get('kind', '')}) {snippet}")
    try:
        reply = llm.chat(
            [
                {"role": "system", "content": RERANK_PROMPT.format(top=top)},
                {"role": "user", "content": question + "\n\n" + "\n".join(listing)},
            ],
            json_mode=True,
            temperature=0.1,
            max_tokens=300,
        )
        data = llm.parse_json_reply(reply)
        ids = data.get("ids") if isinstance(data, dict) else None
        if not isinstance(ids, list):
            return docs
        ordered = []
        for value in ids:
            try:
                index = int(value)
            except (TypeError, ValueError):
                continue
            if 0 <= index < len(docs) and docs[index] not in ordered:
                ordered.append(docs[index])
        for doc in docs:
            if doc not in ordered:
                ordered.append(doc)
        return ordered
    except Exception:  # noqa: BLE001
        return docs


def _window_centers(text: str, question: str, size: int) -> list[int]:
    """按检索词分布找出 1~2 个高分窗口中心。"""
    terms = _terms(question)
    items = list(terms.items())
    positions: list[tuple[int, int]] = []
    for index, (term, _weight) in enumerate(items):
        start = 0
        found = 0
        while found < 10:
            pos = text.find(term, start)
            if pos < 0:
                break
            positions.append((pos, index))
            start = pos + max(1, len(term))
            found += 1
    if not positions:
        return [len(text) // 2]
    weights = [weight for _term, weight in items]

    def best(min_gap: tuple[int, int] | None = None) -> int | None:
        best_pos = None
        best_score = -1.0
        for pos, _index in positions:
            if min_gap and abs(pos - min_gap[0]) < min_gap[1]:
                continue
            seen: dict[int, float] = {}
            for other, index in positions:
                if abs(other - pos) <= size // 2:
                    seen[index] = max(seen.get(index, 0.0), weights[index])
            score = sum(seen.values())
            if score > best_score:
                best_score = score
                best_pos = pos
        return best_pos

    first = best()
    if first is None:
        return [len(text) // 2]
    second = best((first, size))
    if second is None or abs(second - first) < size // 2:
        return [first]
    return [first, second]


def _passage(doc: dict, rank: int, question: str | None = None) -> str:
    """前两名给全文（≤8000 字）；长文档给 1~2 个命中窗口，覆盖分散的答案。"""
    text = doc.get("text") or ""
    if rank <= 2 and len(text) <= 8000:
        return text
    size = 1400 if rank <= 2 else 1000
    if question and len(text) > size * 2:
        centers = _window_centers(text, question, size)
        parts = []
        for center in centers[:2]:
            left = max(0, min(center - size // 2, max(0, len(text) - size)))
            parts.append(text[left : left + size])
        snippet = "\n…\n".join(parts)
        if rank <= 2:
            return text[:1200] + "\n…\n" + snippet
        return snippet
    if rank <= 2:
        window = doc.get("_window") or ""
        return text[:1500] + "\n…\n" + window
    if rank <= 4:
        return (doc.get("_window") or text)[:2500]
    return doc.get("_window") or text[:MAX_WINDOW]


def _history_text(history) -> str:
    """把最近几轮问答压成一段提示，用于多轮追问。"""
    if not history:
        return ""
    lines = []
    for item in list(history)[-3:]:
        if not isinstance(item, dict):
            continue
        question = str(item.get("question") or "").strip()
        answer = str(item.get("answer") or "").strip().replace("\n", " ")
        if not question:
            continue
        lines.append(f"用户：{question}\n助手：{answer[:300]}")
    return "\n".join(lines)


def _context_parts(question: str, docs: list[dict], videos: list[dict]) -> list[str]:
    parts = []
    if docs:
        passage_query = question
        expansions = _expansion_queries(question)
        if expansions:
            passage_query = question + " " + " ".join(expansions)
        blocks = []
        for index, doc in enumerate(docs, 1):
            body = _passage(doc, index, passage_query)
            blocks.append(f"[{index}] 《{doc['title']}》（{doc['kind']}）\n{body}")
        parts.append("【官方/文本资料】\n\n" + "\n\n".join(blocks))
    if videos:
        blocks = []
        for index, video in enumerate(videos, 1):
            blocks.append(
                f"[V{index}] {video['title']}（UP主：{video['author']}，播放 {video['play']}）\n{video['description']}"
            )
        parts.append("【玩家观点（B 站视频，非官方，可能包含推论/猜测）】\n\n" + "\n\n".join(blocks))
    parts.append(f"问题：{question}")
    return parts


def _sources_of(docs: list[dict]) -> list[dict]:
    return [
        {
            "id": doc["id"],
            "kind": doc["kind"],
            "title": doc["title"],
            "character": doc["character"],
            "snippet": (doc["text"] or "")[:120].replace("\n", " "),
        }
        for doc in docs
    ]


BILI_FILTER_PROMPT = """下面是《原神》剧情问题和 B 站候选视频。请判断哪些视频与问题相关（原神剧情、设定、考据、解析），广告、其他游戏、纯音乐/混剪/手书/攻略实况都不算。
只输出 JSON：{"keep": [编号, ...]}，编号是候选里的编号；都不相关就返回空数组。"""


def _filter_bili(question: str, videos: list[dict]) -> list[dict]:
    """对规则过滤后的 B 站结果再做一次模型相关性判断。"""
    if len(videos) <= 1:
        return videos
    listing = []
    for index, video in enumerate(videos):
        listing.append(f"[{index}] {video.get('title', '')}｜{video.get('description', '')[:80]}")
    try:
        reply = llm.chat(
            [
                {"role": "system", "content": BILI_FILTER_PROMPT},
                {"role": "user", "content": question + "\n\n" + "\n".join(listing)},
            ],
            json_mode=True,
            temperature=0.1,
            max_tokens=200,
        )
        data = llm.parse_json_reply(reply)
        keep = data.get("keep") if isinstance(data, dict) else None
        if not isinstance(keep, list):
            return videos
        selected = []
        for value in keep:
            try:
                index = int(value)
            except (TypeError, ValueError):
                continue
            if 0 <= index < len(videos) and videos[index] not in selected:
                selected.append(videos[index])
        return selected
    except Exception:  # noqa: BLE001
        return videos


VERIFY_PROMPT = """你是严格的事实核对员。下面给出一个问题、一份回答和若干资料片段。
规则：
1. 逐句检查回答中的事实性断言（人物关系、师徒、时间、地点、数量、因果、引文）。
2. 资料中没有明确写出的具体事实，一律视为「无依据」，不要因为听起来合理就放过。
3. 资料只提到相关人物但没有支持该说法的，也算无依据。
只输出 JSON：{"unsupported": ["断言原文或简述", ...]}；全部有依据就返回空数组。"""


def _verify_answer(question: str, answer: str, docs: list[dict]) -> str:
    """对回答做一次逐句核对：把没有资料依据的断言列在末尾（不删除原文）。"""
    if len(answer or "") < 60 or not docs:
        return answer
    if str(llm.load_settings().get("lore_verify", "1")).strip().lower() in ("0", "false", "off", "no"):
        return answer
    blocks = []
    for index, doc in enumerate(docs[:6], 1):
        body = (doc.get("_window") or _passage(doc, index))[:1200]
        blocks.append(f"[{index}] 《{doc['title']}》\n{body}")
    try:
        reply = llm.chat(
            [
                {"role": "system", "content": VERIFY_PROMPT},
                {
                    "role": "user",
                    "content": f"问题：{question}\n\n回答：{answer[:2000]}\n\n资料：\n" + "\n\n".join(blocks),
                },
            ],
            json_mode=True,
            temperature=0.0,
            max_tokens=500,
            model=_lore_model(),
        )
        data = llm.parse_json_reply(reply)
        unsupported = data.get("unsupported") if isinstance(data, dict) else None
        if not isinstance(unsupported, list):
            return answer
        items = [str(item).strip()[:160] for item in unsupported if str(item).strip()]
        if not items:
            return answer
        lines = "\n".join(f"> - {item}" for item in items[:6])
        return answer.rstrip() + f"\n\n> ⚠ 以下内容在资料中未找到直接依据，请谨慎看待：\n{lines}"
    except Exception:  # noqa: BLE001
        return answer


CACHE_PATH = config.DATA_DIR / "lore-cache.json"
CACHE_VERSION = "v3"
CACHE_TTL = 24 * 3600
CACHE_MAX = 200


def _cache_key(question: str, mode: str, include_bili: bool) -> str:
    import hashlib

    db_mtime = 0
    try:
        db_mtime = int(DB_PATH.stat().st_mtime)
    except OSError:
        pass
    raw = f"{CACHE_VERSION}|{question}|{mode}|{include_bili}|{db_mtime}|{_lore_model() or ''}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def _cache_read() -> dict:
    try:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _cache_get(key: str) -> dict | None:
    import time

    data = _cache_read()
    item = data.get(key)
    if not isinstance(item, dict):
        return None
    if time.time() - float(item.get("ts") or 0) > CACHE_TTL:
        return None
    payload = item.get("payload")
    return payload if isinstance(payload, dict) else None


def _cache_put(key: str, payload: dict) -> None:
    import time

    if not payload or payload.get("mode") == "fallback" or not payload.get("answer"):
        return
    data = _cache_read()
    data[key] = {"ts": int(time.time()), "payload": payload}
    if len(data) > CACHE_MAX:
        ordered = sorted(data.items(), key=lambda pair: pair[1].get("ts") or 0)
        data = dict(ordered[-CACHE_MAX:])
    try:
        CACHE_PATH.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _ask_impl(question: str, limit: int = 8, include_bili: bool = False, smart: bool = True, history=None) -> dict:
    question = (question or "").strip()
    if not question:
        raise ValueError("问题不能为空")
    cache_key = _cache_key(question, "classic", include_bili)
    cached = _cache_get(cache_key)
    if cached:
        result = dict(cached)
        result["cached"] = True
        result["usage"] = llm.usage_summary(None)
        result["warning"] = "来自缓存（24 小时内相同问题）"
        return result
    plan = _plan(question) if smart else {}
    docs = _retrieve_multi(question, plan, limit) if plan else _retrieve(question, limit)
    docs = _rerank(question, docs, limit)
    warning = ""
    videos: list[dict] = []
    if include_bili:
        try:
            videos = _filter_bili(question, bili.search(f"{question} 考据 推论", 5))
        except Exception as exc:  # noqa: BLE001
            warning = f"B 站观点获取失败：{exc}"

    if not docs and not videos:
        return {
            "answer": "资料库里没有检索到相关内容。可以换个关键词，或者先补充资料库。",
            "sources": [],
            "bili": [],
            "warning": "",
            "plan": plan,
        }

    parts = _context_parts(question, docs, videos)
    history_text = _history_text(history)
    if history_text:
        parts.insert(
            0,
            "【对话历史（仅用于理解追问指代，不要重复引用）】\n"
            + history_text
            + "\n（注意：本轮问题可能是对上一轮的追问，请结合历史理解「他/她/那」等指代。）",
        )

    answer = llm.chat(
        [{"role": "system", "content": ASK_PROMPT}, {"role": "user", "content": "\n\n".join(parts)}],
        temperature=0.3,
        model=_lore_model(),
        effort=_lore_effort(),
    )
    answer = _verify_answer(question, answer, docs)
    sources = _sources_of(docs)
    result = {
        "answer": answer.strip(),
        "sources": sources,
        "bili": videos,
        "warning": warning,
        "plan": {k: v for k, v in plan.items() if v} if smart else {},
    }
    _cache_put(cache_key, result)
    return result


def list_notes(limit: int = 100) -> list[dict]:
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT id, title, content, tags, created_at, updated_at FROM lore_notes ORDER BY updated_at DESC LIMIT ?",
            (max(1, min(limit, 300)),),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def search_notes(query: str, limit: int = 5) -> list[dict]:
    query = (query or "").strip()
    conn = connect()
    try:
        if not query:
            rows = conn.execute(
                "SELECT id, title, content, tags FROM lore_notes ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
        else:
            like = f"%{query}%"
            rows = conn.execute(
                "SELECT id, title, content, tags FROM lore_notes"
                " WHERE title LIKE ? OR content LIKE ? OR tags LIKE ?"
                " ORDER BY updated_at DESC LIMIT ?",
                (like, like, like, limit),
            ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def save_note(title: str, content: str, tags: str = "") -> int:
    import time

    title = (title or "").strip()[:120]
    content = (content or "").strip()[:2000]
    if not title or not content:
        raise ValueError("标题和内容不能为空")
    now = int(time.time())
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO lore_notes(title, content, tags, created_at, updated_at) VALUES(?,?,?,?,?)",
            (title, content, (tags or "").strip()[:200], now, now),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def delete_note(note_id: int) -> bool:
    conn = connect()
    try:
        cur = conn.execute("DELETE FROM lore_notes WHERE id = ?", (note_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def get_doc(doc_id: int) -> dict | None:
    conn = connect()
    try:
        row = conn.execute("SELECT id, kind, title, character, text FROM docs WHERE id = ?", (doc_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


# ---------------- 模型自主检索（工具调用） ----------------
AGENT_PROMPT = """你是《原神》剧情考据助手，可以调用本地资料库工具。工作方式：
1. 先调用 search_notes 看有没有相关索引，没有再用 search_lore 搜索。
2. search_lore 可以多轮调用，换关键词、同义词、角色名/任务名再搜；返回的摘要只是片段，判断相关后必须 read_doc 读正文。长任务可以给 read_doc 传 query 参数，直接取相关片段。
3. **在得出「资料里没有」这个结论之前**，至少要读 2 篇候选正文，并用 2 组以上不同关键词重新检索过。
4. 只依据 read_doc 读到的正文回答，不要编造；资料出现「X 的本质，是……」这类直接定义句时优先原文引用。
5. 引用用 [1][2] 标注，编号不能超过你实际读过的资料数量。
6. search_notes 返回的是内部索引，可以直接当资料用，但回答里不要提到「笔记」或索引编号。
7. 问题里有角色名/任务名时优先搜索这些词。"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_lore",
            "description": "在本地原神资料库（角色故事、任务剧情、书籍、语音、地理志等）中搜索，返回匹配文档的编号、标题、类型和摘要",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "搜索关键词，尽量用游戏文本里的说法"},
                    "kind": {"type": "string", "description": "可选类别过滤：角色故事/任务剧情/书籍/角色语音/武器故事/圣遗物故事/地理志/角色介绍"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_notes",
            "description": "搜索内部索引（常见定义、关系、结论），先查索引可以避免重复检索；内容可直接当作资料使用",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "笔记关键词"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_doc",
            "description": "读取某篇资料的完整正文（先用 search_lore 拿到编号）",
            "parameters": {
                "type": "object",
                "properties": {
                "id": {"type": "integer", "description": "文档编号"},
                "query": {"type": "string", "description": "可选：想在这篇里查的关键词，会返回相关片段而不是开头"},
            },
                "required": ["id"],
            },
        },
    },
]

BILI_TOOL = {
    "type": "function",
    "function": {
        "name": "search_bili",
        "description": "搜索 B 站玩家考据/推论视频，作为非官方观点参考",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "搜索关键词"}},
            "required": ["query"],
        },
    },
}


def _exec_tool(
    name: str,
    args: dict,
    searched: dict[int, dict],
    read: dict[int, dict],
    videos: list[dict],
    trace: list[dict],
    reads: list[int],
    recommended: set[int],
) -> str:
    if name == "search_lore":
        query = str(args.get("query") or "").strip()
        kind = str(args.get("kind") or "").strip()
        if not query:
            return "错误：query 不能为空"
        docs = _retrieve(query, 10)
        if kind:
            docs = [doc for doc in docs if doc["kind"] == kind]
        strong_terms = [term for term, weight in _terms(query).items() if len(term) >= 5 and weight >= 5.0]
        result = []
        for index, doc in enumerate(docs[:6], 1):
            entry = dict(doc)
            entry["_last_query"] = query
            searched.setdefault(doc["id"], entry)
            body = doc["text"] or ""
            exact = bool(query) and query in body
            if not exact and strong_terms:
                exact = any(term in body for term in strong_terms)
            snippet = (doc.get("_window") or body).replace("\n", " ")[:400 if exact else 300]
            entry = {"id": doc["id"], "title": doc["title"], "kind": doc["kind"], "snippet": snippet}
            if exact:
                entry["recommended"] = True
                recommended.add(doc["id"])
            result.append(entry)
        trace.append({"tool": "search_lore", "query": query, "kind": kind, "count": len(result)})
        return json.dumps(result, ensure_ascii=False)
    if name == "search_notes":
        query = str(args.get("query") or "").strip()
        rows = search_notes(query, 5)
        trace.append({"tool": "search_notes", "query": query, "count": len(rows)})
        return json.dumps(rows, ensure_ascii=False)
    if name == "read_doc":
        try:
            doc_id = int(args.get("id"))
        except (TypeError, ValueError):
            return "错误：id 必须是整数"
        if doc_id in reads or len(reads) >= 5:
            if doc_id in reads:
                return "（这篇已经读过了）"
            return "错误：本轮读取次数已达上限"
        doc = get_doc(doc_id)
        if not doc:
            return "错误：没有这篇资料"
        reads.append(doc_id)
        read.setdefault(doc_id, doc)
        searched.setdefault(doc_id, doc)
        text = doc["text"] or ""
        query_text = str(args.get("query") or "").strip()
        if not query_text:
            query_text = str((searched.get(doc_id) or {}).get("_last_query") or "").strip()
        if query_text:
            terms = _terms(query_text)
            if terms:
                items_local = list(terms.items())
                from . import knowledge as _knowledge

                try:
                    character_names = set(_knowledge.load()["characters"])
                except Exception:  # noqa: BLE001
                    character_names = set()
                weights = [0.0 if name in character_names else weight for name, weight in items_local]
                positions = []
                for index, (term, _weight) in enumerate(items_local):
                    start = 0
                    while len([p for p in positions if p[1] == index]) < 6:
                        pos = text.find(term, start)
                        if pos < 0:
                            break
                        positions.append((pos, index))
                        start = pos + max(1, len(term))
                snippet = _cluster_window(text, positions, weights, 6000)
                if snippet.strip():
                    text = snippet
        if query_text:
            text = text[:6000]
        elif len(text) > 8000:
            text = text[:2500] + "\n…\n" + text[-5500:]
        else:
            text = text[:8000]
        trace.append({"tool": "read_doc", "id": doc_id, "title": doc["title"]})
        return json.dumps({"id": doc_id, "title": doc["title"], "kind": doc["kind"], "text": text}, ensure_ascii=False)
    if name == "search_bili":
        query = str(args.get("query") or "").strip()
        if not query:
            return "错误：query 不能为空"
        try:
            items = bili.search(query, 5)
        except Exception as exc:  # noqa: BLE001
            return f"B 站搜索失败：{exc}"
        filtered = _filter_bili(query, items)
        videos.extend(filtered)
        trace.append({"tool": "search_bili", "query": query, "count": len(filtered)})
        return json.dumps(
            [{"title": v["title"], "author": v["author"], "play": v["play"], "url": v["url"]} for v in filtered],
            ensure_ascii=False,
        )
    return f"错误：未知工具 {name}"



AUTO_NOTE_PROMPT = """把下面这次《原神》剧情问答整理成一条**内部索引**（不是给用户看的），用于以后快速检索。只输出 JSON：
{"title": "名词性短语，12 字以内，例如「深渊的本质」「若陀龙王与钟离」",
 "content": "定义/结论/关系，120 字以内，保留关键人名与专有名词",
 "tags": "逗号分隔，包含别名、同义词、相关角色，方便以后搜到"}
如果内容没有复用价值（寒暄、没查到资料），返回 {"skip": true}。"""


def _auto_note(question: str, answer: str, read: dict[int, dict]) -> int | None:
    """回答结束后，让模型把结论提炼成一条短笔记；已有同名笔记则跳过。"""
    try:
        payload = f"问题：{question}\n\n回答：{answer[:1500]}"
        reply = llm.chat(
            [{"role": "system", "content": AUTO_NOTE_PROMPT}, {"role": "user", "content": payload}],
            json_mode=True,
            temperature=0.2,
            max_tokens=400,
        )
        data = llm.parse_json_reply(reply)
        if not isinstance(data, dict) or data.get("skip"):
            return None
        title = str(data.get("title") or "").strip()
        content = str(data.get("content") or "").strip()
        if not title or not content:
            return None
        existing = search_notes(title, 5)
        if any(note["title"].strip() == title for note in existing):
            return None
        return save_note(title, content, str(data.get("tags") or ""))
    except Exception:  # noqa: BLE001
        return None

NO_INFO_MARKERS = ("资料里没有", "资料中没有", "没有提到", "未提到", "未能找到", "无法确定", "不能给出结论")


def log_ask(record: dict) -> None:
    """把一次问答的结果写入 data/lore-stats.jsonl，用于统计回退原因与消耗。"""
    import time

    path = config.DATA_DIR / "lore-stats.jsonl"
    record = {"ts": int(time.time()), **record}
    try:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        if path.stat().st_size > 2 * 1024 * 1024:
            lines = path.read_text(encoding="utf-8").splitlines()[-1000:]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass


FEEDBACK_PATH = config.DATA_DIR / "lore-feedback.jsonl"


def log_feedback(record: dict) -> None:
    import time

    record = {"ts": int(time.time()), **record}
    try:
        with FEEDBACK_PATH.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _feedback_summary() -> dict:
    up = down = 0
    try:
        lines = FEEDBACK_PATH.read_text(encoding="utf-8").splitlines()[-1000:]
    except OSError:
        lines = []
    for line in lines:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if item.get("vote") == "up":
            up += 1
        elif item.get("vote") == "down":
            down += 1
    return {"up": up, "down": down}


def read_logs(limit: int = 50) -> dict:
    """读取最近的问答日志与汇总，供前端日志弹窗使用。"""
    import time

    path = config.DATA_DIR / "lore-stats.jsonl"
    items: list[dict] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines()[-max(1, min(limit, 500)) :]:
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        items = []
    today = time.strftime("%Y-%m-%d")
    total_cost = sum(float(item.get("cost_cny") or 0) for item in items)
    today_items = [item for item in items if time.strftime("%Y-%m-%d", time.localtime(item.get("ts") or 0)) == today]
    summary = {
        "count": len(items),
        "fallback": sum(1 for item in items if item.get("mode") == "fallback"),
        "total_cost_cny": round(total_cost, 4),
        "avg_ms": round(sum(int(item.get("ms") or 0) for item in items) / max(1, len(items))),
        "today_count": len(today_items),
        "today_cost_cny": round(sum(float(item.get("cost_cny") or 0) for item in today_items), 4),
        "total_prompt": sum(int(item.get("prompt_tokens") or 0) for item in items),
        "total_completion": sum(int(item.get("completion_tokens") or 0) for item in items),
        "feedback": _feedback_summary(),
    }
    return {"items": list(reversed(items)), "summary": summary}


def _looks_like_no_info(text: str) -> bool:
    return any(marker in (text or "") for marker in NO_INFO_MARKERS)


def _final_answer(question: str, docs: list[dict], on_delta=None) -> str:
    """基于读到的文档重新组织最终回答（干净上下文，避免 tool 角色消息被拒）。"""
    if not docs:
        return ""
    blocks = []
    for index, doc in enumerate(docs[:6], 1):
        blocks.append(f"[{index}] 《{doc['title']}》（{doc['kind']}）\n{_passage(doc, index)}")
    message = "【官方/文本资料】\n\n" + "\n\n".join(blocks) + f"\n\n问题：{question}"
    messages = [
        {"role": "system", "content": ASK_PROMPT},
        {"role": "user", "content": message},
    ]
    try:
        if on_delta is not None:
            buffer = []
            for delta in llm.chat_stream(messages, model=_lore_model(), effort=_lore_effort()):
                buffer.append(delta)
                on_delta(delta)
            return "".join(buffer).strip()
        return llm.chat(messages, model=_lore_model(), effort=_lore_effort()).strip()
    except Exception:  # noqa: BLE001
        return ""


def _looks_degenerate(answer: str) -> bool:
    """回答只剩标题/引用/空行时视为无效。"""
    clean = re.sub(r"\[\d+\]|\[V\d+\]|《[^》]*》|[#*\-\s>`]", "", answer or "")
    return len(clean) < 30


def _agent_ask_impl(
    question: str,
    include_bili: bool = False,
    max_steps: int = 8,
    on_delta=None,
    on_tool=None,
    history=None,
) -> dict:
    """模型自主决定检索什么、读什么，再基于读到的资料回答。"""
    question = (question or "").strip()
    if not question:
        raise ValueError("问题不能为空")
    cache_key = _cache_key(question, "agent", include_bili)
    cached = _cache_get(cache_key)
    if cached:
        result = dict(cached)
        result["cached"] = True
        result["usage"] = llm.usage_summary(None)
        result["warning"] = "来自缓存（24 小时内相同问题）"
        return result
    tools = list(TOOLS) + ([BILI_TOOL] if include_bili else [])
    plan = _plan(question)
    seed_docs: dict[int, dict] = {}
    seed_scores: dict[int, float] = {}
    for query in [question, *[q for q in (plan.get("queries") or [])[:3] if q], *_expansion_queries(question)]:
        for doc in _retrieve(query, 3):
            score = float(doc.get("_score") or 0)
            if doc["id"] not in seed_docs or score > seed_scores[doc["id"]]:
                seed_docs[doc["id"]] = doc
                seed_scores[doc["id"]] = score
    seed_list = _rerank(question, list(seed_docs.values()), 6)
    seed_docs = {doc["id"]: doc for doc in seed_list}
    seed_ids = set(seed_docs)
    must_read_id = seed_list[0]["id"] if seed_list else None

    hints = []
    if plan.get("queries") or plan.get("keywords"):
        hints.append("检索建议：" + "；".join(plan.get("queries") or []) + "。关键词：" + "、".join(plan.get("keywords") or []))
    extra_queries = _expansion_queries(question)
    if extra_queries:
        hints.append("补充检索：" + "；".join(extra_queries))
    if seed_docs:
        hints.append(
            "候选资料（可直接 read_doc）："
            + "；".join(f"[{doc_id}] {doc['title']}" for doc_id, doc in list(seed_docs.items())[:6])
        )
    messages = [{"role": "system", "content": AGENT_PROMPT}]
    if hints:
        messages.append({"role": "system", "content": "\n".join(hints)})
    history_text = _history_text(history)
    if history_text:
        messages.append(
            {
                "role": "system",
                "content": "【对话历史（仅用于理解追问指代）】\n"
                + history_text
                + "\n（注意：本轮问题可能是追问，请结合历史理解代词。）",
            }
        )
    messages.append({"role": "user", "content": question})

    searched: dict[int, dict] = dict(seed_docs)
    videos: list[dict] = []
    trace: list[dict] = []
    reads: list[int] = []
    read: dict[int, dict] = {}
    recommended: set[int] = set(seed_ids)
    answer = ""
    search_calls = 0
    try:
        for step in range(max_steps):
            last_step = step == max_steps - 1
            message = llm.chat_tools(
                messages,
                tools,
                tool_choice="none" if last_step else "auto",
                model=_lore_model(),
            )
            calls = message.get("tool_calls") or []
            if not calls:
                candidate = (message.get("content") or "").strip()
                enough_reads = len(read) >= 2
                enough_searches = search_calls >= 2
                if not last_step and (not enough_reads or not enough_searches):
                    messages.append({"role": "assistant", "content": candidate})
                    messages.append(
                        {
                            "role": "system",
                            "content": (
                                f"还不能回答：你目前读了 {len(read)} 篇、搜索了 {search_calls} 次。"
                                "请先用不同关键词 search_lore 至少 2 次，并 read_doc 至少 2 篇"
                                "（长文档可以带 query 参数），再给出结论。"
                            ),
                        }
                    )
                    continue
                synthesized = _final_answer(question, list((read or searched).values()), on_delta)
                answer = synthesized or candidate
                break
            messages.append(
                {
                    "role": "assistant",
                    "content": message.get("content") or "",
                    "tool_calls": calls,
                }
            )
            for call in calls:
                function = call.get("function") or {}
                name = function.get("name") or ""
                try:
                    args = json.loads(function.get("arguments") or "{}")
                except ValueError:
                    args = {}
                if name == "search_lore":
                    search_calls += 1
                result = _exec_tool(name, args, searched, read, videos, trace, reads, recommended)
                if on_tool is not None:
                    try:
                        on_tool(name, args, trace[-1] if trace else {})
                    except Exception:  # noqa: BLE001
                        pass
                messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": result})
            if must_read_id and must_read_id not in read:
                target = seed_docs.get(must_read_id) or {}
                messages.append(
                    {
                        "role": "system",
                        "content": f"提示：候选资料 [{must_read_id}]《{target.get('title', '')}》还没有读，请先 read_doc 它再决定下一步。",
                    }
                )
        if answer and ("<｜｜DSML｜｜" in answer or "DSML" in answer):
            answer = ""
        if not answer or _looks_degenerate(answer):
            raise RuntimeError("模型没有给出有效回答")
        must_read_missed = bool(must_read_id and must_read_id not in read)
    except Exception as exc:  # noqa: BLE001
        fallback = _ask_impl(question, include_bili=include_bili, smart=True)
        fallback["warning"] = f"已切换为普通检索（{exc}）"
        fallback["mode"] = "fallback"
        return fallback
    note_id = _auto_note(question, answer, read)
    if note_id:
        trace.append({"tool": "auto_note", "id": note_id})

    pool = read if read else searched
    sources = [
        {"id": doc_id, "kind": doc["kind"], "title": doc["title"], "character": doc.get("character") or "", "snippet": (doc["text"] or "")[:120]}
        for doc_id, doc in list(pool.items())[:12]
    ]

    answer = _verify_answer(question, answer, list((read or searched).values()))
    warning = ""
    try:
        if not answer:
            raise RuntimeError("模型没有给出回答")
        cited = [int(value) for value in re.findall(r"\[(\d+)\]", answer)]
        if cited and max(cited) > len(sources):
            limit = len(sources)
            answer = re.sub(
                r"\[(\d+)\]",
                lambda match: match.group(0) if int(match.group(1)) <= limit else "",
                answer,
            )
            answer = re.sub(r" {2,}", " ", answer).strip()
            warning = "部分引用编号超出资料范围，已移除。"
        if must_read_missed:
            warning = (warning + " 未读取最高分候选文档，结论可能不完整。").strip()
        if _looks_like_no_info(answer):
            verified = _ask_impl(question, include_bili=include_bili, smart=True)
            if verified.get("answer") and not _looks_like_no_info(verified["answer"]):
                verified["mode"] = "classic-check"
                verified["warning"] = verified.get("warning") or "模型未找到，已用普通检索复核"
                return verified
    except Exception as exc:  # noqa: BLE001
        fallback = _ask_impl(question, include_bili=include_bili, smart=True)
        fallback["warning"] = f"已切换为普通检索（{exc}）"
        fallback["mode"] = "fallback"
        return fallback

    result = {
        "answer": answer,
        "sources": sources,
        "bili": videos[:8],
        "warning": warning,
        "mode": "agent",
        "trace": trace,
    }
    _cache_put(cache_key, result)
    return result


def _ask_stream_impl(question: str, include_bili: bool = False, limit: int = 8, smart: bool = True, history=None):
    """经典模式的流式问答：yield 事件 dict。"""
    question = (question or "").strip()
    if not question:
        raise ValueError("问题不能为空")
    cache_key = _cache_key(question, "classic", include_bili)
    cached = _cache_get(cache_key)
    if cached:
        yield {"type": "status", "text": "缓存命中"}
        yield {"type": "delta", "text": cached.get("answer") or ""}
        payload = dict(cached)
        payload["cached"] = True
        payload["usage"] = llm.usage_summary(None)
        payload["warning"] = "来自缓存（24 小时内相同问题）"
        yield {"type": "done", **payload}
        return
    yield {"type": "status", "text": "检索资料…"}
    plan = _plan(question) if smart else {}
    docs = _retrieve_multi(question, plan, limit) if plan else _retrieve(question, limit)
    docs = _rerank(question, docs, limit)
    videos: list[dict] = []
    warning = ""
    if include_bili:
        try:
            videos = _filter_bili(question, bili.search(f"{question} 考据 推论", 5))
        except Exception as exc:  # noqa: BLE001
            warning = f"B 站观点获取失败：{exc}"
    if not docs and not videos:
        yield {
            "type": "done",
            "answer": "资料库里没有检索到相关内容。可以换个关键词，或者先补充资料库。",
            "sources": [],
            "bili": [],
            "warning": "",
            "mode": "classic",
        }
        return
    sources = _sources_of(docs)
    yield {"type": "status", "text": "生成回答…"}
    yield {"type": "sources", "items": sources, "bili": videos}
    parts = _context_parts(question, docs, videos)
    history_text = _history_text(history)
    if history_text:
        parts.insert(
            0,
            "【对话历史（仅用于理解追问指代，不要重复引用）】\n"
            + history_text
            + "\n（注意：本轮问题可能是对上一轮的追问，请结合历史理解「他/她/那」等指代。）",
        )
    buffer = []
    try:
        for delta in llm.chat_stream(
            [{"role": "system", "content": ASK_PROMPT}, {"role": "user", "content": "\n\n".join(parts)}],
            model=_lore_model(),
            effort=_lore_effort(),
        ):
            buffer.append(delta)
            yield {"type": "delta", "text": delta}
    except Exception as exc:  # noqa: BLE001
        warning = warning or f"生成回答失败：{exc}"
    result = {
        "answer": "".join(buffer).strip(),
        "sources": sources,
        "bili": videos,
        "warning": warning,
        "mode": "classic",
    }
    _cache_put(cache_key, result)
    yield {"type": "done", **result}


def _agent_ask_stream_impl(question: str, include_bili: bool = False, history=None):
    """Agent 模式流式问答：最终回答逐段输出，其余流程同步执行。"""
    import queue
    import threading

    events: queue.Queue = queue.Queue()
    box: dict = {}

    def worker() -> None:
        try:
            box["result"] = agent_ask(
                question,
                include_bili=include_bili,
                history=history,
                on_delta=lambda text: events.put(("delta", text)),
                on_tool=lambda name, args, last: events.put(
                    (
                        "status",
                        (
                            f"搜索「{args.get('query', '')}」"
                            if name in ("search_lore", "search_notes", "search_bili")
                            else f"读取《{last.get('title', '')}》"
                            if name == "read_doc"
                            else "整理资料…"
                        ),
                    )
                ),
            )
        except Exception as exc:  # noqa: BLE001
            box["error"] = str(exc)
        finally:
            events.put(("done", None))

    cache_key = _cache_key(question, "agent", include_bili)
    cached = _cache_get(cache_key)
    if cached:
        yield {"type": "status", "text": "缓存命中"}
        yield {"type": "delta", "text": cached.get("answer") or ""}
        payload = dict(cached)
        payload["cached"] = True
        payload["usage"] = llm.usage_summary(None)
        payload["warning"] = "来自缓存（24 小时内相同问题）"
        yield {"type": "done", **payload}
        return
    yield {"type": "status", "text": "检索资料…"}
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    while True:
        kind, value = events.get()
        if kind == "done":
            break
        if kind == "delta" and value:
            yield {"type": "delta", "text": value}
        elif kind == "status" and value:
            yield {"type": "status", "text": value}
    result = box.get("result")
    if not result:
        result = {
            "answer": "",
            "sources": [],
            "bili": [],
            "warning": f"检索失败：{box.get('error', '未知错误')}",
            "mode": "fallback",
        }
    yield {
        "type": "done",
        "answer": result.get("answer") or "",
        "sources": result.get("sources") or [],
        "bili": result.get("bili") or [],
        "warning": result.get("warning") or "",
        "mode": result.get("mode") or "agent",
        "trace": result.get("trace") or [],
        "usage": result.get("usage") or llm.usage_summary(None),
    }




def _quick_blocks(question: str, docs: list[dict], limit: int = 5) -> str:
    blocks = []
    for index, doc in enumerate(docs[:limit], 1):
        body = (doc.get("_window") or doc.get("text") or "")[:2000]
        blocks.append(f"[{index}] 《{doc['title']}》（{doc['kind']}）\n{body}")
    return "\n\n".join(blocks)


def _ask_quick_impl(question: str, include_bili: bool = False, history=None) -> dict:
    """快速模式：不规划、不重排、不核对，一次检索 + 一次生成。"""
    question = (question or "").strip()
    if not question:
        raise ValueError("问题不能为空")
    cache_key = _cache_key(question, "quick", include_bili)
    cached = _cache_get(cache_key)
    if cached:
        result = dict(cached)
        result["cached"] = True
        result["usage"] = llm.usage_summary(None)
        result["warning"] = "来自缓存（24 小时内相同问题）"
        return result
    docs = _retrieve(question, 6)
    videos: list[dict] = []
    warning = ""
    if include_bili:
        try:
            videos = bili.search(f"{question} 原神", 3)
        except Exception as exc:  # noqa: BLE001
            warning = f"B 站观点获取失败：{exc}"
    if not docs and not videos:
        return {
            "answer": "资料库里没有检索到相关内容。可以换个关键词，或者先补充资料库。",
            "sources": [],
            "bili": [],
            "warning": warning,
            "mode": "quick",
        }
    blocks = _quick_blocks(question, docs)
    history_text = _history_text(history)
    user = ""
    if history_text:
        user += "【对话历史（仅用于理解追问指代）】\n" + history_text + "\n\n"
    user += "【资料】\n" + blocks + f"\n\n问题：{question}\n请直接回答，引用用 [1][2] 标注。"
    answer = llm.chat(
        [
            {"role": "system", "content": ASK_PROMPT},
            {"role": "user", "content": user},
        ],
        max_tokens=1200,
    ).strip()
    if not answer:
        raise RuntimeError("模型没有给出有效回答")
    result = {
        "answer": answer,
        "sources": _sources_of(docs),
        "bili": videos,
        "warning": warning,
        "mode": "quick",
    }
    _cache_put(cache_key, result)
    return result


def _ask_quick_stream_impl(question: str, include_bili: bool = False, history=None):
    question = (question or "").strip()
    if not question:
        raise ValueError("问题不能为空")
    cache_key = _cache_key(question, "quick", include_bili)
    cached = _cache_get(cache_key)
    if cached:
        yield {"type": "status", "text": "缓存命中"}
        yield {"type": "delta", "text": cached.get("answer") or ""}
        payload = dict(cached)
        payload["cached"] = True
        payload["usage"] = llm.usage_summary(None)
        yield {"type": "done", **payload}
        return
    yield {"type": "status", "text": "快速检索…"}
    docs = _retrieve(question, 6)
    videos: list[dict] = []
    warning = ""
    if include_bili:
        try:
            videos = bili.search(f"{question} 原神", 3)
        except Exception as exc:  # noqa: BLE001
            warning = f"B 站观点获取失败：{exc}"
    if not docs and not videos:
        yield {
            "type": "done",
            "answer": "资料库里没有检索到相关内容。可以换个关键词，或者先补充资料库。",
            "sources": [],
            "bili": [],
            "warning": warning,
            "mode": "quick",
        }
        return
    yield {"type": "sources", "items": _sources_of(docs), "bili": videos}
    yield {"type": "status", "text": "生成回答…"}
    blocks = _quick_blocks(question, docs)
    history_text = _history_text(history)
    user = ""
    if history_text:
        user += "【对话历史（仅用于理解追问指代）】\n" + history_text + "\n\n"
    user += "【资料】\n" + blocks + f"\n\n问题：{question}\n请直接回答，引用用 [1][2] 标注。"
    buffer = []
    for delta in llm.chat_stream(
        [
            {"role": "system", "content": ASK_PROMPT},
            {"role": "user", "content": user},
        ],
        max_tokens=1200,
    ):
        buffer.append(delta)
        yield {"type": "delta", "text": delta}
    result = {
        "answer": "".join(buffer).strip(),
        "sources": _sources_of(docs),
        "bili": videos,
        "warning": warning,
        "mode": "quick",
    }
    _cache_put(cache_key, result)
    yield {"type": "done", **result}


def _with_usage(handler):
    token = llm.start_usage()
    try:
        result = handler()
        usage = llm.usage_summary()
    finally:
        llm.stop_usage(token)
    if isinstance(result, dict):
        result["usage"] = usage
    return result


def ask(question: str, limit: int = 8, include_bili: bool = False, smart: bool = True, history=None) -> dict:
    return _with_usage(lambda: _ask_impl(question, limit=limit, include_bili=include_bili, smart=smart, history=history))


def agent_ask(question: str, include_bili: bool = False, max_steps: int = 8, on_delta=None, on_tool=None, history=None) -> dict:
    return _with_usage(
        lambda: _agent_ask_impl(
            question,
            include_bili=include_bili,
            max_steps=max_steps,
            on_delta=on_delta,
            on_tool=on_tool,
            history=history,
        )
    )


def ask_stream(question: str, include_bili: bool = False, limit: int = 8, smart: bool = True, history=None):
    token = llm.start_usage()
    try:
        for event in _ask_stream_impl(question, include_bili=include_bili, limit=limit, smart=smart, history=history):
            if event.get("type") == "done":
                event["usage"] = llm.usage_summary()
            yield event
    finally:
        llm.stop_usage(token)


def agent_ask_stream(question: str, include_bili: bool = False, history=None):
    yield from _agent_ask_stream_impl(question, include_bili=include_bili, history=history)


def ask_quick(question: str, include_bili: bool = False, history=None) -> dict:
    return _with_usage(lambda: _ask_quick_impl(question, include_bili=include_bili, history=history))


def ask_quick_stream(question: str, include_bili: bool = False, history=None):
    token = llm.start_usage()
    try:
        for event in _ask_quick_stream_impl(question, include_bili=include_bili, history=history):
            if event.get("type") == "done":
                event["usage"] = llm.usage_summary()
            yield event
    finally:
        llm.stop_usage(token)
