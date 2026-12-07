"""从 BWIKI（wiki.biligame.com/ys）抓取角色故事与书籍文本。

BWIKI 有 JS 反爬，所以先用无头 Edge 打开页面拿 Cookie，再带着 Cookie 请求 API。
输出 data/bwiki.json。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

OUT = ROOT / "data" / "bwiki.json"
KNOWLEDGE = ROOT / "data" / "knowledge.json"
API = "https://wiki.biligame.com/ys/api.php"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
PARAM_RE = re.compile(r"\n\|\s*(角色详细|角色故事[1-5])\s*=(.*?)(?=\n\|\s*[^\s=|]+=|$)", re.S)

_cookies = ""


def clean(text: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    prev = None
    while prev != text:
        prev = text
        text = re.sub(r"\{\{[^{}]*\}\}", "", text)
    text = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", text)
    text = text.replace("'''", "").replace("''", "")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def browser_cookies() -> str:
    cookie_file = ROOT / "data" / "bwiki_cookie.txt"
    if cookie_file.is_file() and time.time() - cookie_file.stat().st_mtime < 1800:
        value = cookie_file.read_text(encoding="utf-8").strip()
        if value:
            return value
    try:
        import refresh_bwiki_cookie

        refresh_bwiki_cookie.main()
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] 刷新 Cookie 失败：{exc}", flush=True)
    if cookie_file.is_file():
        return cookie_file.read_text(encoding="utf-8").strip()
    return ""


def api(params: dict) -> dict:
    global _cookies
    url = API + "?" + urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})
    for attempt in range(2):
        headers = {"User-Agent": UA, "Cookie": _cookies, "Referer": "https://wiki.biligame.com/ys/"}
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as resp:
                body = resp.read().decode("utf-8", "ignore")
            return json.loads(body)
        except Exception:  # noqa: BLE001
            if attempt == 0:
                time.sleep(1)
                _cookies = browser_cookies()
    return {}


def wikitext(title: str) -> str:
    data = api({"action": "parse", "page": title, "prop": "wikitext"})
    return ((data.get("parse") or {}).get("wikitext")) or ""



BOOK_KEYS = (
    "书籍名", "卷数", "体裁", "国家", "稀有度", "图鉴", "实装版本",
    "卷1名", "卷2名", "卷3名", "卷4名", "卷5名", "卷6名", "卷7名", "卷8名", "卷9名", "卷10名",
    "卷1内容", "卷2内容", "卷3内容", "卷4内容", "卷5内容", "卷6内容", "卷7内容", "卷8内容", "卷9内容", "卷10内容",
    "卷1描述", "卷2描述", "卷3描述", "卷4描述", "卷5描述",
)


def parse_book(text: str) -> list[dict]:
    """解析 {{书籍 ...}} 模板，按卷拆成文档。"""
    start = text.find("{{书籍")
    if start < 0:
        return []
    block = text[start:]
    block = re.sub(r"<!--.*?-->", "", block, flags=re.S)
    params: dict[str, str] = {}
    current = None
    key_re = re.compile(r"^\s*\|?\s*\|?\s*([\u4e00-\u9fa5A-Za-z0-9]+)\s*=(.*)$")
    for line in block.split("\n"):
        match = key_re.match(line)
        if match and (match.group(1) in BOOK_KEYS or re.fullmatch(r"卷\d+.*", match.group(1))):
            current = match.group(1)
            params[current] = match.group(2)
        elif current:
            params[current] += "\n" + line
    name = clean(params.get("书籍名", "")).strip()
    result = []
    for index in range(1, 11):
        content = clean(params.get(f"卷{index}内容", "")).strip()
        if len(content) <= 40:
            continue
        volume = clean(params.get(f"卷{index}名", "")).strip()
        if name and volume.startswith(name):
            volume = volume[len(name):].strip("·•-—:： ")
        title = f"{name}·{volume}" if volume and volume != name else name
        result.append({"title": title or f"书籍{index}", "text": content})
    if not result:
        body = clean(text)
        if len(body) > 80:
            result.append({"title": name or "书籍", "text": body})
    return result


def main() -> None:
    global _cookies
    _cookies = browser_cookies()
    print(f"cookie 长度 {len(_cookies)}", flush=True)

    books_only = "--books-only" in sys.argv
    only = ""
    for index, arg in enumerate(sys.argv[1:]):
        if arg.startswith("--only="):
            only = arg.split("=", 1)[1].strip()
        elif arg == "--only" and index + 1 < len(sys.argv):
            only = sys.argv[index + 1].strip()
    stories: list[dict] = []
    missing: list[str] = []
    names = [c["name"] for c in json.loads(KNOWLEDGE.read_text(encoding="utf-8")).get("characters", {}).values()]
    if only:
        names = [name for name in names if name == only]
        if not names:
            raise SystemExit(f"知识库里没有角色：{only}")
    if not books_only:
        print(f"角色 {len(names)} 个", flush=True)
    for index, name in enumerate(names if not books_only else [], 1):
        text = wikitext(name)
        found = False
        for match in PARAM_RE.finditer(text):
            body = clean(match.group(2))
            if body:
                stories.append({"character": name, "title": f"{name}·{match.group(1)}", "text": body})
                found = True
        if not found:
            missing.append(name)
        if index % 20 == 0:
            print(f"  角色 {index}/{len(names)}，故事 {len(stories)} 段，缺失 {len(missing)}", flush=True)
        time.sleep(0.25)

    if only:
        old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.is_file() else {}
        old_stories = [item for item in (old.get("stories") or []) if item.get("character") != only]
        old_books = old.get("books") or []
        OUT.write_text(
            json.dumps({"stories": old_stories + stories, "books": old_books}, ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"增量更新 {only}：{len(stories)} 段故事，共 {len(old_stories) + len(stories)} 段", flush=True)
        return

    data = api({"action": "query", "list": "categorymembers", "cmtitle": "Category:书籍", "cmlimit": "500"})
    titles = [m["title"] for m in ((data.get("query") or {}).get("categorymembers")) or [] if m.get("ns") == 0]
    print(f"书籍 {len(titles)} 本", flush=True)
    books: list[dict] = []
    for index, title in enumerate(titles, 1):
        for item in parse_book(wikitext(title)):
            books.append(item)
        if index % 10 == 0:
            print(f"  书籍 {index}/{len(titles)}，收集 {len(books)} 卷", flush=True)
        time.sleep(0.25)

    if books_only and OUT.is_file():
        old = json.loads(OUT.read_text(encoding="utf-8"))
        stories = old.get("stories") or []
    OUT.write_text(json.dumps({"stories": stories, "books": books}, ensure_ascii=False), encoding="utf-8")
    print(f"完成：角色故事 {len(stories)} 段，书籍 {len(books)} 本，缺失角色 {len(missing)}", flush=True)


if __name__ == "__main__":
    main()
