"""从 BWIKI 抓取任务剧情文本（魔神/传说/世界/活动任务）。

复用 import_bwiki 的 Cookie 与 API 逻辑，输出 data/bwiki_quests.json。
"""
from __future__ import annotations

import json
import re
import socket
import sys
import time
import urllib.parse

socket.setdefaulttimeout(12)
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import import_bwiki as bw  # noqa: E402

OUT = ROOT / "data" / "bwiki_quests.json"
INFO_KEYS = ("任务名称", "所属版本", "任务类型", "任务地区", "任务描述", "出场人物")
OPTION_RE = re.compile(r"\{\{剧情选项\|([^{}]*)\}\}")
SECTION_RE = re.compile(r"==\s*任务剧情\s*==\n(.*?)(?=\n==[^=]|\Z)", re.S)


def parse_info(wt: str) -> dict:
    info = {}
    for key in INFO_KEYS:
        match = re.search(r"\|\s*" + key + r"\s*=(.*?)(?=\n\s*\||\n*\}\})", wt, re.S)
        if match:
            info[key] = bw.clean(match.group(1)).strip()
    return info


def parse_story(wt: str) -> str:
    match = SECTION_RE.search(wt)
    section = match.group(1) if match else ""
    if not section:
        return ""
    # 选项模板 → 文本
    def option_text(m: re.Match) -> str:
        parts = re.findall(r"选项\d+=(.*?)(?:\||$)", m.group(1), re.S)
        parts = [bw.clean(p).strip() for p in parts if p.strip()]
        return "（选项：" + " / ".join(parts) + "）" if parts else ""

    section = OPTION_RE.sub(option_text, section)
    # 对话/描述行：*开头
    lines = []
    for raw in section.split("\n"):
        line = raw.strip()
        if not line:
            continue
        line = line.lstrip("*").strip()
        line = re.sub(r"\{\{[^{}]*\}\}", "", line)
        line = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", line)
        line = re.sub(r"<br\s*/?>", "\n", line)
        line = line.replace("'''", "").replace("''", "").strip()
        if line:
            lines.append(line)
    return "\n".join(lines).strip()



LINK_RE = re.compile(r"详细任务内容，请查阅页面\s*(?:<[^>]+>\s*)*<a[^>]*href=\"/ys/([^\"#?]+)\"")
BAD_LINKS = {"世界任务", "任务", "首页", "旅行日志", "魔神任务", "传说任务", "活动任务", "委托任务"}


def world_detail_titles(stubs: list[str]) -> list[str]:
    """世界任务页只是系列壳，真正的剧情在「详细任务内容，请查阅页面 XXX」链接里。"""
    out: list[str] = []
    for index, stub in enumerate(stubs, 1):
        data = bw.api({"action": "parse", "page": stub, "prop": "text"})
        html = ((data.get("parse") or {}).get("text")) or ""
        links = [urllib.parse.unquote(x) for x in LINK_RE.findall(html)]
        if not links:
            for raw in re.findall(r'href="/ys/([^"#?]+)"', html):
                name = urllib.parse.unquote(raw)
                if name in BAD_LINKS or name.startswith("Category:"):
                    continue
                if any(key in name for key in ("故事", "任务", "记", "篇", "幕")):
                    links.append(name)
        for name in links:
            if name not in out:
                out.append(name)
        if index % 20 == 0:
            print(f"  世界任务壳 {index}/{len(stubs)}，解析出 {len(out)} 个详情页", flush=True)
        time.sleep(0.2)
    return out


def main() -> None:
    bw._cookies = bw.browser_cookies()
    print(f"cookie {len(bw._cookies)}", flush=True)
    categories = ["任务"]
    only_titles: list[str] = []
    for arg in sys.argv[1:]:
        if arg.startswith("--categories="):
            categories = [c for c in arg.split("=", 1)[1].split(",") if c]
        elif arg.startswith("--titles="):
            only_titles = [t for t in arg.split("=", 1)[1].split(",") if t]
    titles: list[str] = list(only_titles)
    for cat in ([] if only_titles else categories):
        cont: dict = {}
        while True:
            params = {"action": "query", "list": "categorymembers", "cmtitle": "Category:" + cat, "cmlimit": "500"}
            params.update(cont)
            data = bw.api(params)
            for member in ((data.get("query") or {}).get("categorymembers")) or []:
                if member.get("ns") == 0:
                    titles.append(member["title"])
            more = data.get("continue")
            if not more:
                break
            cont = more
            time.sleep(0.3)
    titles = list(dict.fromkeys(titles))
    if "世界任务" in categories:
        titles = world_detail_titles(titles)
        print(f"世界任务详情页 {len(titles)} 个", flush=True)
    print(f"任务页面 {len(titles)} 个", flush=True)

    quests: list[dict] = []
    for index, title in enumerate(titles, 1):
        try:
            wt = bw.wikitext(title)
        except Exception as exc:  # noqa: BLE001
            print(f"  [skip] {title}: {exc}", flush=True)
            continue
        info = parse_info(wt)
        story = parse_story(wt)
        if not story:
            continue
        head = "｜".join(
            part for part in (info.get("任务类型", ""), info.get("所属版本", ""), info.get("任务地区", "")) if part
        )
        text = (f"任务：{title}（{head}）\n\n{story}" if head else f"任务：{title}\n\n{story}")
        quests.append(
            {
                "title": title,
                "version": info.get("所属版本", ""),
                "type": info.get("任务类型", ""),
                "region": info.get("任务地区", ""),
                "text": text,
            }
        )
        if index % 10 == 0:
            print(f"  {index}/{len(titles)}，已收 {len(quests)} 个任务", flush=True)
        time.sleep(0.25)

    merged: dict[str, dict] = {}
    if OUT.is_file():
        try:
            for item in json.loads(OUT.read_text(encoding="utf-8")):
                merged[item["title"]] = item
        except ValueError:
            pass
    for item in quests:
        merged[item["title"]] = item
    OUT.write_text(json.dumps(list(merged.values()), ensure_ascii=False), encoding="utf-8")
    print(f"完成：{len(quests)} 个任务剧情 -> {OUT}", flush=True)


if __name__ == "__main__":
    main()
