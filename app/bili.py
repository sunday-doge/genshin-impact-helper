"""B 站视频检索：给原学家补充玩家考据/推论类内容。"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SEARCH = "https://api.bilibili.com/x/web-interface/search/type"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
TAG_RE = re.compile(r"<[^>]+>")
STOP_CHARS = set("的什么为怎如何哪吗呢了是我你他她它会能要想就都也还很太更最把被让给对从向在与和及或这那")
SPLIT_RE = re.compile(r"[\s，。！？、；：,.!?;:「」『』（）()\[\]\-—…]+")
NEGATIVE_WORDS = (
    "广告", "推广", "商务", "代练", "代肝", "充值", "首充", "折扣", "优惠券", "抽奖",
    "福利", "直播回放", "录播", "纯音乐", "白噪音", "自习室", "助眠", "哄睡",
    "mmd", "翻唱", "混剪", "踩点", "手书", "同人", "cp向", "嗑", "梗图", "沙雕",
    "下饭", "神剧", "搞笑", "整活", "满星", "螺旋", "深渊日记", "配队", "抽卡",
    "速通", "攻略", "实况", "翻跳", "起舞", "舞蹈", "金曲", "音乐", "bgm",
    "弹奏", "原琴", "钢琴", "剪辑", "混剪", "手书",
)
POSITIVE_WORDS = (
    "考据", "解析", "剧情", "设定", "背景", "世界观", "伏笔", "主线", "任务",
    "文献", "文本", "故事", "推理", "研究", "梳理", "讲解",
)
HARD_AD_WORDS = ("广告", "推广", "商务合作", "代练", "代肝", "充值", "首充", "折扣", "优惠券")
GAMEPLAY_WORDS = ("攻略", "实况", "速通", "满星", "配队", "深渊日记")
HARD_NEGATIVE_WORDS = ("起舞", "翻跳", "舞蹈", "金曲", "音乐", "bgm", "弹奏", "原琴", "钢琴", "混剪", "手书", "同人", "mmd", "翻唱", "踩点")


def _aliases() -> dict[str, str]:
    try:
        raw = json.loads((ROOT / "data" / "aliases.json").read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in raw.items() if isinstance(raw, dict) and k and v}
    except (OSError, ValueError):
        return {}


def _terms(query: str) -> list[list[str]]:
    """返回检索词组：同一角色的别名放在一组，命中任意一个就算命中。"""
    text = SPLIT_RE.sub("", query or "")
    tokens = [token for token in SPLIT_RE.split(query or "") if len(token) >= 2]
    if len(tokens) <= 1:
        tokens = [text[i : i + 2] for i in range(max(0, len(text) - 1))]
        tokens = [t for t in tokens if not all(ch in STOP_CHARS for ch in t)]
    alias = _aliases()
    groups = []
    for token in tokens[:8]:
        group = [token]
        if token in alias and alias[token]:
            group.append(alias[token])
        for key, value in alias.items():
            if value == token and key not in group:
                group.append(key)
        groups.append(group)
    return groups


def _token_matched(token: str, blob: str) -> bool:
    if token in blob:
        return True
    if len(token) >= 3:
        return any(token[i : i + 2] in blob for i in range(len(token) - 1))
    return False


def _score(item: dict, groups: list[list[str]], blob: str) -> float:
    matched = sum(1 for group in groups if any(_token_matched(token, blob) for token in group))
    coverage = matched / max(1, len(groups))
    play = float(item.get("play") or 0)
    score = coverage * 10
    score += min(5.0, __import__("math").log10(play + 1))
    low = blob.lower()
    score += 2.0 * sum(1 for word in POSITIVE_WORDS if word in low)
    score -= 2.5 * sum(1 for word in NEGATIVE_WORDS if word in low)
    return score


_CACHE: dict[str, tuple[float, list[dict]]] = {}
_COOKIES = ""
_COOKIE_TS = 0.0
_TTL = 600


EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
CDP_PORT = 9231
PROFILE = os.path.join(os.environ.get("TEMP", r"C:\Windows\Temp"), "dsh-edge-bili")


def _cdp(ws, msg_id: int, method: str, params: dict | None = None) -> dict:
    ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
    while True:
        message = json.loads(ws.recv())
        if message.get("id") == msg_id:
            return message


def _browser_cookies() -> str:
    import websocket

    proc = subprocess.Popen(
        [EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
         f"--remote-debugging-port={CDP_PORT}", f"--user-data-dir={PROFILE}", "about:blank"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        target = None
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/list", timeout=2) as resp:
                    pages = json.loads(resp.read().decode())
                target = next((page for page in pages if page.get("type") == "page"), None)
                if target:
                    break
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
        if not target:
            return ""
        ws = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=20)
        try:
            _cdp(ws, 1, "Page.enable")
            _cdp(ws, 2, "Page.navigate", {"url": "https://www.bilibili.com/"})
            time.sleep(6)
            result = _cdp(ws, 3, "Runtime.evaluate", {"expression": "document.cookie", "returnByValue": True})
            return ((result.get("result") or {}).get("result") or {}).get("value") or ""
        finally:
            ws.close()
    finally:
        proc.terminate()


def _headers() -> dict:
    return {
        "User-Agent": UA,
        "Referer": "https://search.bilibili.com/",
        "Origin": "https://search.bilibili.com",
        "Accept": "application/json, text/plain, */*",
        "Cookie": _COOKIES,
    }


def _fetch(params: dict) -> dict:
    url = SEARCH + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers=_headers())
    with urllib.request.urlopen(request, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def search(query: str, limit: int = 8, order: str = "totalrank") -> list[dict]:
    global _COOKIES, _COOKIE_TS
    query = (query or "").strip()
    if not query:
        return []
    key = f"{query}|{limit}|{order}"
    cached = _CACHE.get(key)
    if cached and time.time() - cached[0] < _TTL:
        return cached[1]
    if not _COOKIES or time.time() - _COOKIE_TS > 1800:
        _COOKIES = _browser_cookies()
        _COOKIE_TS = time.time()
    params = {"search_type": "video", "keyword": query, "page": 1, "order": order, "tids": 4}
    try:
        payload = _fetch(params)
        if payload.get("code") in (-412, -352):
            _COOKIES = _browser_cookies()
            _COOKIE_TS = time.time()
            payload = _fetch(params)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"B 站搜索失败：{exc}") from exc
    if payload.get("code") != 0:
        raise RuntimeError(f"B 站搜索返回 {payload.get('code')}：{payload.get('message')}")
    items = (payload.get("data") or {}).get("result") or []
    tokens = _terms(query)
    ranked = []
    for item in items[:20]:
        bvid = item.get("bvid") or ""
        if not bvid:
            continue
        title = TAG_RE.sub("", item.get("title") or "").strip()
        description = TAG_RE.sub("", item.get("description") or "").strip()[:200]
        tag = str(item.get("tag") or "")
        blob = f"{title} {tag} {description}"
        if any(word in blob for word in HARD_AD_WORDS):
            continue
        if "原神" not in blob and "提瓦特" not in blob and "米哈游" not in blob:
            continue
        low_blob = blob.lower()
        positive_hits = sum(1 for word in POSITIVE_WORDS if word in low_blob)
        if any(word in blob for word in GAMEPLAY_WORDS) and positive_hits == 0:
            continue
        if any(word in title for word in HARD_NEGATIVE_WORDS):
            continue
        if positive_hits == 0 and any(word in title for word in NEGATIVE_WORDS):
            continue
        if tokens:
            score = _score(item, tokens, blob)
            matched = sum(1 for group in tokens if any(_token_matched(token, blob) for token in group))
            coverage = matched / max(1, len(tokens))
            positive = sum(1 for word in POSITIVE_WORDS if word in blob.lower())
            if coverage < 0.6 and not (coverage >= 0.45 and positive >= 1):
                continue
            if score < 6.0:
                continue
        else:
            score = 0.0
        ranked.append(
            (
                score,
                {
                    "bvid": bvid,
                    "title": title,
                    "author": item.get("author") or "",
                    "play": item.get("play") or 0,
                    "duration": item.get("duration") or "",
                    "pubdate": item.get("pubdate") or 0,
                    "description": description,
                    "url": f"https://www.bilibili.com/video/{bvid}",
                },
            )
        )
    ranked.sort(key=lambda pair: (-pair[0], -pair[1]["play"]))
    out = [pair[1] for pair in ranked][: max(1, min(limit, 20))]
    _CACHE[key] = (time.time(), out)
    return out
