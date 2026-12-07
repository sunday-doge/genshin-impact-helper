"""从 data/lore-scan 的导出结果里识别 TextMap / 角色故事等配置，整理到 data/lore-config。

解包导出的文件名是哈希（如 da41d8e6.dat），所以按 JSON 结构识别。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCAN = ROOT / "data" / "lore-scan"
CONFIG_DIR = ROOT / "data" / "lore-config"
TEXTMAP = ROOT / "data" / "TextMapCHS.json"


def detect(obj) -> str | None:
    if isinstance(obj, dict):
        if len(obj) > 50000 and all(isinstance(v, str) for v in list(obj.values())[:20]):
            return "TextMap"
        return None
    if not isinstance(obj, list) or not obj or not isinstance(obj[0], dict):
        return None
    keys = set(obj[0].keys())
    if {"fetterId", "storyContextTextMapHash"} <= keys:
        return "FetterStory"
    if {"avatarId", "avatarDetailTextMapHash"} <= keys:
        return "FetterInfo"
    if {"avatarId", "nameTextMapHash", "weaponType"} <= keys:
        return "AvatarExcel"
    if {"bookId", "nameTextMapHash"} <= keys:
        return "Book"
    if {"materialId", "nameTextMapHash"} <= keys:
        return "Material"
    return None


def main() -> None:
    if not SCAN.is_dir():
        sys.exit(f"没有扫描结果：{SCAN}")
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    best: dict[str, tuple[int, Path]] = {}
    total = 0
    for path in SCAN.rglob("*.dat"):
        total += 1
        size = path.stat().st_size
        if size < 64:
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                head = fh.read(1)
            if head not in ("{", "["):
                continue
            obj = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            continue
        kind = detect(obj)
        if not kind:
            continue
        if kind not in best or size > best[kind][0]:
            best[kind] = (size, path)
    print(f"扫描 {total} 个文件，识别到：")
    for kind, (size, path) in sorted(best.items()):
        print(f"  {kind:<14} {size / 1024:.0f} KB  {path.parent.name}/{path.name}")
        if kind == "TextMap":
            TEXTMAP.write_bytes(path.read_bytes())
        else:
            (CONFIG_DIR / f"{kind}.json").write_bytes(path.read_bytes())


if __name__ == "__main__":
    main()
