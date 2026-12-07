"""进程内版原学家回归（直接调用 lore.agent_ask，不经过 HTTP）。"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import eval_qa  # noqa: E402
from app import lore  # noqa: E402

CASES = eval_qa.CASES


def main() -> None:
    print("lore model:", lore._lore_model(), "| effort:", lore._lore_effort(), flush=True)
    passed = 0
    for case in CASES:
        t0 = time.time()
        try:
            ans = lore.agent_ask(case["q"])
        except Exception as exc:  # noqa: BLE001
            print(f"[ERR] {case['q']}: {type(exc).__name__}: {exc}", flush=True)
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
        print(f"[{'PASS' if ok else 'FAIL'}] {case['q']} ({ans.get('mode')}, {round(time.time()-t0,1)}s)", flush=True)
        if flags:
            print(f"   缺: {'/'.join(flags)} | sources={sources[:4]}", flush=True)
            print(f"   answer={answer[:140].replace(chr(10), ' ')}", flush=True)
    print(f"\n{passed}/{len(CASES)} passed (direct)", flush=True)


if __name__ == "__main__":
    main()
