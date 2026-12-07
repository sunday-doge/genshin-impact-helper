"""接口冒烟测试：对运行中的服务做一轮只读检查。

用法: python tools/smoke_test.py [base_url]
"""
from __future__ import annotations

import json
import sys
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8787"
UA = {"User-Agent": "genshin-helper-smoke"}

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))


def get_json(path: str):
    req = urllib.request.Request(BASE + path, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    try:
        overview = get_json("/api/overview")
        totals = overview["totals"]
        check("overview 总数 > 0", totals["total"] > 0, f"total={totals['total']}")
        check("overview 完成度合理", 0 <= totals["percent"] <= 100, f"percent={totals['percent']}")
        check("overview 版本非空", len(overview["versions"]) > 0, f"versions={len(overview['versions'])}")
        check("overview 分类非空", len(overview["goals"]) > 0, f"goals={len(overview['goals'])}")
        check("overview 最新版本", bool(overview["latest_version"]), overview["latest_version"])

        filters = get_json("/api/filters")
        check("filters 结构", "goals" in filters and "versions" in filters)

        undone = get_json("/api/achievements?status=undone&size=5")
        check("未完成筛选", all(not item["done"] for item in undone["items"]), f"total={undone['total']}")

        first = undone["items"][0] if undone["items"] else None
        if first:
            detail = get_json(f"/api/achievements/{first['id']}")
            check(
                "成就详情",
                detail["id"] == first["id"] and "rewards" in detail and "stages" in detail,
                detail["name"],
            )

        done = get_json("/api/achievements?status=done&size=5")
        check("已完成筛选", all(item["done"] for item in done["items"]), f"total={done['total']}")

        legacies = get_json("/api/legacies")
        check("历史成就接口", "items" in legacies, f"total={legacies['total']}")

        wish_status = get_json("/api/wishes/status")
        check("抽卡状态接口", "count" in wish_status, f"count={wish_status['count']}")

        wish_summary = get_json("/api/wishes/summary")
        check("抽卡统计接口", "total" in wish_summary and "pools" in wish_summary, f"total={wish_summary['total']}")

        art_meta = get_json("/api/artifacts/meta")
        check("圣遗物元数据", len(art_meta.get("slots") or []) == 5, f"chars={len(art_meta.get('characters') or [])}")

        ai_settings = get_json("/api/settings")
        check("AI 设置接口", "configured" in ai_settings, f"configured={ai_settings.get('configured')}")

        lore_stats = get_json("/api/lore/stats")
        check("原学家资料库", lore_stats.get("total", 0) > 0, f"total={lore_stats.get('total')}")

        kb = get_json("/api/knowledge/status")
        check("资料库状态", kb.get("characters", 0) > 0, f"v={kb.get('version') or '—'} chars={kb.get('characters')}")

        for path in ("/", "/app.js", "/style.css"):
            req = urllib.request.Request(BASE + path, headers=UA)
            with urllib.request.urlopen(req, timeout=15) as resp:
                check(f"静态 {path}", resp.status == 200, f"len={len(resp.read())}")
    except Exception as exc:  # noqa: BLE001
        check("运行测试", False, f"{type(exc).__name__}: {exc}")

    failed = 0
    for name, ok, detail in results:
        mark = "PASS" if ok else "FAIL"
        if not ok:
            failed += 1
        print(f"[{mark}] {name}" + (f"  ({detail})" if detail else ""))
    print(f"\n{len(results) - failed}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    import urllib.parse

    sys.exit(main())
