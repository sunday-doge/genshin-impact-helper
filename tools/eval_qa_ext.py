"""扩展语料测评：任务/文本/逻辑关联题（进程内，直接调用 lore.agent_ask）。"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import lore  # noqa: E402

CASES = [
    # 任务文本
    {"q": "「水仙十字大冒险」里的水仙十字王国被谁占领了？", "must": ["纳西索斯"], "doc": ["「水仙十字大冒险」"]},
    {"q": "西摩尔是谁创造的？它的首要指令是什么？", "must": ["阿兰", "玛丽安"], "doc": ["溪舟的尾波", "藻海的寻踪"]},
    {"q": "纳齐森科鲁兹是谁？卡特皮拉和他是什么关系？", "must": ["卡特皮拉", "结社"], "doc": ["溪舟的尾波", "藻海的寻踪"]},
    {"q": "厄里那斯和美露莘是什么关系？", "must": ["血肉"], "doc": ["画、梦境和机器狗", "希格雯·想要了解希格雯·其四", "厄里那斯深处的风景"]},
    # 逻辑关联 / 跨任务
    {"q": "桑多涅为什么会被阿兰叫做「小玛丽安」？", "must": ["阿兰", "玛丽安"], "doc": ["桑多涅·角色详细"]},
    {"q": "水仙十字结社的线索在挪德卡莱的哪个任务里被继续追查？", "must": ["木偶", "过往的足迹"], "doc": ["最初的那抹月光", "循着过往的足迹"]},
    {"q": "猎月人的真实身份是谁？", "must": ["雷利尔"], "doc": ["命运的回声"]},
    {"q": "纳齐森科鲁兹和雷内是同一个人吗？", "must": ["雷内"], "doc": ["溪舟的尾波"]},
    {"q": "阿兰·吉约丹、雷内和雅各布三人是什么关系？", "must": ["阿兰", "雷内", "雅各布"], "doc": ["命运的回声", "藻海的寻踪"]},
    {"q": "水仙十字结社为了掩盖真名，对外用了什么名字？", "must": ["铃兰"], "doc": ["循着过往的足迹"]},
    # 书籍文本
    {"q": "《白夜国馆藏·日月前事》里，原初的那一位是谁？它和七位大王是什么关系？", "must": ["法涅斯", "龙"], "doc": ["日月前事"]},
    {"q": "渊下宫的地底太阳是谁造出来的？", "must": ["阿倍良久"], "doc": ["常世国龙蛇传", "龙蛇洞宫试炼记", "许伯利翁哀歌"]},
    # 主线逻辑
    {"q": "芙卡洛斯为了对抗预言做了什么安排？", "must": ["天理", "神格"], "doc": ["黑潮与白露的歌剧"]},
    # 补充：任务/书籍/角色故事
    {"q": "若陀龙王为什么攻击层岩巨渊？", "must": ["磨损"], "doc": ["变乱似流，磐石不转"]},
    {"q": "雷电真死后谁继任了雷神？", "must": ["影"], "doc": ["雷电将军·角色故事3", "雷电将军·角色故事4", "熠熠生辉之樱"]},
    {"q": "钟离在往生堂的职位是什么？", "must": ["客卿"], "doc": ["神秘的「往生堂」", "在人间", "世多古怪", "钟离·角色故事3", "闲云·角色故事2"]},
    {"q": "阿兰·吉约丹创办了什么机构？", "must": ["科学院"], "doc": ["逐影猎人·杰作的序曲"]},
    {"q": "阿倍良久为什么被囚禁？", "must": ["嫉妒"], "doc": ["常世国龙蛇传"]},
    {"q": "那维莱特在枫丹担任什么职位？", "must": ["最高审判官"], "doc": ["关于那维莱特", "那维莱特·角色故事", "那维莱特·角色详细"]},
    {"q": "水仙十字结社的「大师」是谁？", "must": ["纳齐森科鲁兹"], "doc": ["溪舟的尾波", "藻海的寻踪"]},
]



def main() -> None:
    print("model:", lore._lore_model(), "| effort:", lore._lore_effort(), flush=True)
    passed = 0
    fallbacks = 0
    durations = []
    reads_total = 0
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
        doc_ok = any(any(want in title for want in case["doc"]) for title in sources) if case.get("doc") else True
        ok = fact_ok and doc_ok and citation_ok
        passed += ok
        if ans.get("mode") == "fallback":
            fallbacks += 1
        durations.append(time.time() - t0)
        reads_total += sum(1 for item in ans.get("trace") or [] if item.get("tool") == "read_doc")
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
            print(f"   answer={answer[:200].replace(chr(10), ' ')}", flush=True)
    avg_time = sum(durations) / max(1, len(durations))
    print(
        f"\n{passed}/{len(CASES)} passed (extended) | fallback {fallbacks} ({fallbacks / max(1, len(CASES)) * 100:.1f}%) "
        f"| avg {avg_time:.1f}s | avg reads {reads_total / max(1, len(durations)):.1f}",
        flush=True,
    )


if __name__ == "__main__":
    main()
