"""从本机游戏日志里取祈愿链接，抓取抽卡记录（UIGF）。

原理与主流工具（胡桃工具箱 / 椰羊等）一致：
  游戏打开「祈愿历史」页面时会把带 authkey 的 getGachaLog 链接写进 Unity 日志，
  读取该链接后直接请求官方接口分页拉取，不需要账号密码。
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

GACHA_RE = re.compile(r"https://[^\s\"'<>]+getGachaLog[^\s\"'<>]*")
WEBVIEW_RE = re.compile(r"https://[^\s\"'<>]*e20190909gacha[^\s\"'<>]*")
POOLS = ["100", "200", "301", "302", "400"]
API_HOSTS_CN = [
    "https://public-operation-hk4e.mihoyo.com/gacha_info/api/getGachaLog",
]
API_HOSTS_OS = [
    "https://public-operation-hk4e-sg.hoyoverse.com/gacha_info/api/getGachaLog",
    "https://public-operation-hk4e-os.mihoyo.com/gacha_info/api/getGachaLog",
    "https://hk4e-api-os.mihoyo.com/gacha_info/api/getGachaLog",
]
AUTH_KEYS = ("authkey", "authkey_ver", "sign_type", "auth_appid", "init_type", "gacha_id", "timestamp", "lang", "device_type", "game_version", "region", "game_biz")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) genshin-helper/0.1"
MAX_PAGES = 300


def log_paths() -> list[Path]:
    home = Path(os.environ.get("USERPROFILE", ""))
    local_low = home / "AppData" / "LocalLow"
    bases = [
        local_low / "miHoYo" / "原神",
        local_low / "miHoYo" / "Genshin Impact",
        local_low / "Cognosphere" / "Genshin Impact",
        local_low / "miHoYo" / "原神测试服",
    ]
    paths: list[Path] = []
    seen: set[Path] = set()
    for base in bases:
        if not base.is_dir():
            continue
        preferred = [base / "output_log.txt", base / "output_log.txt.last", base / "Player.log", base / "LocalLog.log"]
        others = sorted(base.glob("*.log"))
        for path in preferred + others:
            if path not in seen:
                seen.add(path)
                paths.append(path)
    return paths


def _latest_gacha_url(text: str) -> str:
    found: list[tuple[int, str]] = []
    for match in GACHA_RE.finditer(text):
        found.append((match.start(), match.group(0)))
    for match in WEBVIEW_RE.finditer(text):
        found.append((match.start(), match.group(0)))
    if not found:
        return ""
    found.sort()
    return found[-1][1]


def _to_api_url(url: str) -> str:
    """新版客户端日志里是祈愿 webview 页面，需要把参数拼成 getGachaLog 接口。"""
    if "getGachaLog" in url:
        return url
    parts = urllib.parse.urlsplit(url)
    query = {k: v[0] for k, v in urllib.parse.parse_qs(parts.query, keep_blank_values=True).items()}
    if not query.get("authkey"):
        return ""
    params = {key: query[key] for key in AUTH_KEYS if query.get(key)}
    hosts = API_HOSTS_CN if (query.get("region") or "").startswith("cn") or query.get("game_biz") == "hk4e_cn" else API_HOSTS_OS
    return hosts[0] + "?" + urllib.parse.urlencode(params)


def find_url() -> tuple[str | None, str]:
    """返回 (祈愿接口链接, 命中的日志路径)。"""
    for path in log_paths():
        if not path.is_file():
            continue
        try:
            with open(path, "rb") as fh:
                fh.seek(0, os.SEEK_END)
                size = fh.tell()
                fh.seek(max(0, size - 4_000_000))
                text = fh.read().decode("utf-8", "ignore")
        except OSError:
            continue
        url = _latest_gacha_url(text)
        if url:
            api_url = _to_api_url(url)
            if api_url:
                return api_url, str(path)
    return None, ""


def parse_url(url: str) -> dict:
    parts = urllib.parse.urlsplit(url)
    query = {k: v[0] for k, v in urllib.parse.parse_qs(parts.query, keep_blank_values=True).items()}
    return {"scheme": parts.scheme, "netloc": parts.netloc, "path": parts.path, "query": query}


def fetch_pool(url: str, pool: str) -> list[dict]:
    parts = parse_url(url)
    base = f"{parts['scheme']}://{parts['netloc']}{parts['path']}"
    collected: list[dict] = []
    end_id = "0"
    for _ in range(MAX_PAGES):
        query = dict(parts["query"])
        query.update(
            {
                "gacha_type": pool,
                "size": "20",
                "end_id": end_id,
                "page": "1",
                "lang": query.get("lang") or "zh-cn",
            }
        )
        request = urllib.request.Request(base + "?" + urllib.parse.urlencode(query), headers={"User-Agent": UA})
        with urllib.request.urlopen(request, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        code = payload.get("retcode")
        if code != 0:
            message = payload.get("message") or ""
            if code in (-101, -100, -109, 10001):
                raise RuntimeError("祈愿链接已失效，请回到游戏里重新打开一次「祈愿历史」再试")
            raise RuntimeError(f"官方接口返回 {code}：{message}")
        items = (payload.get("data") or {}).get("list") or []
        collected.extend(items)
        if len(items) < 20:
            break
        end_id = str(items[-1].get("id") or "0")
        if end_id == "0":
            break
        time.sleep(0.15)
    return collected


def build_uigf(pools: dict[str, list[dict]], uid: str = "") -> dict:
    seen: set[str] = set()
    items: list[dict] = []
    for pool in POOLS:
        for item in pools.get(pool, []):
            rid = str(item.get("id") or "")
            if not rid or rid in seen:
                continue
            seen.add(rid)
            record = dict(item)
            record.setdefault("uigf_gacha_type", record.get("gacha_type") or pool)
            items.append(record)
            if not uid:
                uid = str(record.get("uid") or "")
    items.sort(key=lambda x: (str(x.get("time") or ""), str(x.get("id") or "")))
    return {
        "info": {
            "uid": uid,
            "lang": "zh-cn",
            "export_time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "export_app": "genshin-helper",
            "export_app_version": "0.1",
            "uigf_version": "v4.0",
        },
        "hk4e": [{"uid": uid, "timezone": 8, "list": items}],
    }


def fetch_from_local() -> dict:
    url, log_path = find_url()
    if not url:
        checked = "；".join(str(path) for path in log_paths()) or "（没有找到日志目录）"
        raise RuntimeError(
            "没有在游戏日志里找到祈愿链接（支持旧版 getGachaLog 和新版 webview 页面）。"
            "请先启动游戏，打开「祈愿」→「历史记录」页面停留几秒，再回来点一次。"
            f"已检查：{checked}"
        )
    pools = {pool: fetch_pool(url, pool) for pool in POOLS}
    total = sum(len(v) for v in pools.values())
    if total == 0:
        raise RuntimeError("接口没有返回记录，可能是链接已失效或该账号没有抽卡数据")
    return {"uigf": build_uigf(pools), "log": log_path, "total": total}
