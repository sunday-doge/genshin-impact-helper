"""统计原学家问答日志：回退率、耗时、读文档数。"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "data" / "lore-stats.jsonl"


def main() -> None:
    if not PATH.is_file():
        print("还没有日志：先提几个问题，日志会写到", PATH)
        return
    records = []
    for line in PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except ValueError:
            continue
    if not records:
        print("日志为空")
        return
    recent = records[-100:]
    modes = Counter(item.get("mode") or "?" for item in recent)
    warnings = Counter((item.get("warning") or "").split("（")[0] or "-" for item in recent)
    fallback = sum(1 for item in recent if item.get("mode") == "fallback")
    avg_ms = sum(int(item.get("ms") or 0) for item in recent) / len(recent)
    avg_reads = sum(int(item.get("reads") or 0) for item in recent) / len(recent)
    print(f"样本：{len(recent)} 条（累计 {len(records)}）")
    print(f"回退：{fallback}/{len(recent)} = {fallback / len(recent) * 100:.1f}%")
    print(f"平均耗时：{avg_ms / 1000:.1f}s | 平均读文档：{avg_reads:.1f}")
    print("模式分布：", dict(modes))
    print("回退/警告原因：")
    for name, count in warnings.most_common(8):
        print(f"  {count:>3}  {name}")


if __name__ == "__main__":
    sys.exit(main())
