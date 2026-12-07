"""用模型为关系网的高权重边标注语义关系（同僚/挚友/敌对…），结果存 data/relation_labels.json。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import llm, lore, relations  # noqa: E402

OUT = ROOT / "data" / "relation_labels.json"
BATCH = 6
TOP = 60

PROMPT = """你是《原神》剧情考据助手。下面给出若干对角色，以及他们在资料中同场出现的片段。
请判断每对的关系，用 2~6 个字概括（如：同僚、挚友、师徒、敌对、亲属、主从、合作、旧识、竞争）。
只依据片段，不确定就写「关系不明」。只输出 JSON 数组，不要包对象：
[{"a":"角色A","b":"角色B","label":"同僚","evidence":"一句话依据"}]
label 用 2~6 个汉字，不要带斜杠或解释。"""


def parse_json(reply: str):
    try:
        return llm.parse_json_reply(reply)
    except Exception:  # noqa: BLE001
        text = (reply or "").strip()
        for index, char in enumerate(text):
            if char not in "[{":
                continue
            try:
                value, _ = json.JSONDecoder().raw_decode(text[index:])
                return value
            except ValueError:
                continue
        raise


def excerpts(a: str, b: str) -> list[str]:
    """挑两人在同一段里靠得最近的片段，避免摘到无关段落。"""
    conn = lore.connect()
    try:
        rows = conn.execute(
            "SELECT text FROM docs WHERE text LIKE ? AND text LIKE ? LIMIT 15",
            (f"%{a}%", f"%{b}%"),
        ).fetchall()
    finally:
        conn.close()
    best_text = ""
    best_gap = 10**9
    for row in rows:
        text = row["text"] or ""
        pos = 0
        while True:
            pos = text.find(a, pos)
            if pos < 0:
                break
            other = text.find(b, max(0, pos - 260), pos + 260)
            if other >= 0:
                gap = abs(other - pos)
                if gap < best_gap:
                    best_gap = gap
                    best_text = text
                    break
            pos += len(a)
    if not best_text:
        return []
    start = best_text.find(a)
    if start < 0:
        return []
    return [best_text[max(0, start - 140) : start + 360].replace("\n", " ")]


def main() -> None:
    graph = relations.graph("all")
    edges = graph["edges"][:TOP]
    labels = {}
    if OUT.is_file():
        try:
            labels = json.loads(OUT.read_text(encoding="utf-8"))
        except ValueError:
            labels = {}
    pending = [edge for edge in edges if f"{edge['source']}|{edge['target']}" not in labels]
    print(f"待标注 {len(pending)} 条边", flush=True)
    for start in range(0, len(pending), BATCH):
        batch = pending[start : start + BATCH]
        payload = []
        for edge in batch:
            a, b = edge["source"], edge["target"]
            payload.append({"a": a, "b": b, "excerpts": excerpts(a, b)})
        try:
            reply = llm.chat(
                [{"role": "system", "content": PROMPT}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
                json_mode=True,
                temperature=0.2,
                max_tokens=1500,
            )
            data = parse_json(reply)
            if isinstance(data, dict):
                for value in data.values():
                    if isinstance(value, list):
                        data = value
                        break
            if not isinstance(data, list):
                raise ValueError("返回不是数组")
            for item in data:
                a = str(item.get("a") or "").strip()
                b = str(item.get("b") or "").strip()
                label = str(item.get("label") or "").strip().split("/")[0].strip()[:6]
                if a and b and label and not any(word in label for word in ("不明", "无直接", "误差", "误标")):
                    labels[f"{a}|{b}"] = {"label": label, "evidence": str(item.get("evidence") or "")[:120]}
        except Exception as exc:  # noqa: BLE001
            print(f"  batch {start} 失败：{exc}", flush=True)
        OUT.write_text(json.dumps(labels, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  已标注 {len(labels)} 条", flush=True)
        time.sleep(0.3)
    print(f"完成：{len(labels)} 条关系标注 -> {OUT}", flush=True)


if __name__ == "__main__":
    main()
