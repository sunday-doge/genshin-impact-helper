"""原学家问答回归：事实命中 + 来源命中 + 引用编号合法。"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8787"

CASES = [
    {"q": "深渊的本质是什么", "must": ["不会发生的命运", "恨意"], "doc": "巨龙与自由的变奏"},
    {"q": "小杜林想变成什么", "must": ["人类", "取代"], "doc": "园丁"},
    {"q": "钟离和胡桃是什么关系", "must": ["客卿", "堂主"], "doc": "往生堂"},
    {"q": "芙宁娜和芙卡洛斯是什么关系", "must": ["神格", "人类"], "doc": "黑潮与白露的歌剧"},
    {"q": "若陀龙王和钟离之间发生过什么", "must": ["磨损"], "doc": "变乱似流，磐石不转"},
    {"q": "雷电将军和雷电真是什么关系", "must": ["影武者"]},
    {"q": "纳西妲和大慈树王是什么关系", "must": ["草神"]},
    {"q": "深渊究竟是什么", "must": ["不会发生的命运", "恨意"], "doc": "巨龙与自由的变奏"},
    {"q": "钟离的客卿身份属于哪个机构", "must": ["往生堂"]},
    {"q": "派蒙的真实身份是什么", "must": ["天空岛"]},
]


def post(path: str, obj: dict, timeout: int = 400) -> dict:
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(obj, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "agent"
    passed = 0
    for case in CASES:
        t0 = time.time()
        try:
            ans = post("/api/lore/ask", {"question": case["q"], "include_bili": False, "mode": mode})
        except Exception as exc:  # noqa: BLE001
            print(f"[ERR] {case['q']}: {exc}")
            continue
        answer = ans.get("answer") or ""
        sources = [s.get("title", "") for s in ans.get("sources") or []]
        cited = [int(x) for x in re.findall(r"\[(\d+)\]", answer)]
        citation_ok = all(1 <= n <= len(sources) for n in cited) if cited else True
        fact_ok = all(word in answer for word in case["must"])
        doc_ok = any(case["doc"] in title for title in sources) if case.get("doc") else True
        ok = fact_ok and doc_ok and citation_ok
        passed += ok
        flags = []
        if not fact_ok:
            flags.append("事实")
        if not doc_ok:
            flags.append("来源")
        if not citation_ok:
            flags.append("引用")
        if ans.get("mode") == "fallback":
            flags.append("fallback")
        print(f"[{'PASS' if ok else 'FAIL'}] {case['q']} ({ans.get('mode')}, {round(time.time()-t0,1)}s)")
        if flags:
            print(f"   缺: {'/'.join(flags)} | sources={sources[:4]}")
            print(f"   answer={answer[:140].replace(chr(10), ' ')}")
    print(f"\n{passed}/{len(CASES)} passed ({mode} mode)")


if __name__ == "__main__":
    main()
