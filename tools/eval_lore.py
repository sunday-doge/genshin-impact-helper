"""原学家检索回归测试：给定问题，检查期望文档是否进入 top-N 且窗口包含关键句。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import lore  # noqa: E402

CASES = [
    ("深渊的本质是什么", "巨龙与自由的变奏", "深渊的本质"),
    ("艾莉丝怎么解释深渊", "巨龙与自由的变奏", "不会发生的命运"),
    ("小杜林想让阿贝多帮他做什么", "园丁", "炼金术"),
    ("玛丽安的故事讲了什么", "玛丽安的故事", "玛丽安"),
    ("水仙的安 纯水精灵", "玛丽安的故事", "纯水精灵"),
    ("钟离为什么讲究", "钟离·角色故事1", "讲究"),
]


def main() -> None:
    passed = 0
    for question, expect_title, expect_text in CASES:
        docs = lore._retrieve(question, 8)
        titles = [doc["title"] for doc in docs]
        rank = titles.index(expect_title) + 1 if expect_title in titles else 0
        hit = bool(rank) and any(
            expect_text in lore._passage(doc, i + 1) for i, doc in enumerate(docs) if doc["title"] == expect_title
        )
        passed += 1 if hit else 0
        print(f"[{'PASS' if hit else 'FAIL'}] {question}")
        print(f"   期望《{expect_title}》 rank={rank or '-'}  关键句{'命中' if hit else '未命中'}")
        print(f"   top: {titles[:4]}")
    print(f"\n{passed}/{len(CASES)} passed")


if __name__ == "__main__":
    main()
