"""下载角色头像到 data/avatars（来源：Yatta 名称映射 + Enka 图标 CDN）。"""
from __future__ import annotations

import json
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, ties  # noqa: E402

OUT = config.DATA_DIR / "avatars"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
EXTRA = {"派蒙": "UI_AvatarIcon_Paimon"}


def yatta_icons() -> dict[str, str]:
    req = urllib.request.Request("https://gi.yatta.moe/api/v2/chs/avatar", headers=UA)
    data = json.loads(urllib.request.urlopen(req, timeout=40).read().decode())
    items = data["data"]["items"]
    mapping = {}
    for item in items.values() if isinstance(items, dict) else items:
        name = str(item.get("name") or "").strip()
        icon = str(item.get("icon") or "").strip()
        if name and icon:
            mapping[name] = icon
    mapping.update(EXTRA)
    return mapping


def fetch(name: str, icon: str, target: Path) -> tuple[str, str]:
    if target.is_file() and target.stat().st_size > 1000:
        return name, "skip"
    url = f"https://enka.network/ui/{icon}.png"
    for attempt in range(2):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=12) as resp:
                data = resp.read()
            if len(data) < 1000:
                raise ValueError("too small")
            target.write_bytes(data)
            return name, "ok"
        except Exception as exc:  # noqa: BLE001
            if attempt == 2:
                return name, f"fail:{exc}"
    return name, "fail"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    mapping = yatta_icons()
    names = [node["name"] for node in ties.data()["nodes"]]
    jobs = [(name, mapping[name], OUT / f"{name}.png") for name in names if name in mapping]
    missing = [name for name in names if name not in mapping]
    ok = 0
    failures = []
    with ThreadPoolExecutor(max_workers=24) as pool:
        for name, status in pool.map(lambda job: fetch(*job), jobs):
            if status == "ok":
                ok += 1
            elif status != "skip":
                failures.append(f"{name}({status})")
    print(f"完成：新下载 {ok} 张，已存在跳过，缺失映射 {len(missing)} 个，失败 {len(failures)} 个")
    if missing:
        print("无映射：", "、".join(missing))
    if failures:
        print("失败：", "、".join(failures[:20]))


if __name__ == "__main__":
    main()
