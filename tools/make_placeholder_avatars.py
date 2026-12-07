"""给没有官方头像的角色生成占位头像（首字 + 元素色圆）。"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import ties  # noqa: E402

COLORS = {
    "火": (224, 108, 79),
    "水": (79, 155, 224),
    "冰": (127, 211, 230),
    "雷": (176, 127, 224),
    "风": (95, 211, 166),
    "岩": (217, 180, 95),
    "草": (143, 208, 95),
    "物理": (185, 194, 207),
}


def font(size: int):
    for name in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "arialuni.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def main() -> None:
    avatar_dir = ROOT / "data" / "avatars"
    avatar_dir.mkdir(parents=True, exist_ok=True)
    made = []
    for node in ties.data()["nodes"]:
        target = avatar_dir / f"{node['name']}.png"
        if target.is_file():
            continue
        color = COLORS.get(node.get("element") or "", (138, 148, 166))
        image = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse((8, 8, 192, 192), fill=color + (255,))
        draw.ellipse((8, 8, 192, 192), outline=(255, 255, 255, 200), width=4)
        text = (node["name"] or "?")[0]
        face = font(96)
        box = draw.textbbox((0, 0), text, font=face)
        draw.text(
            ((200 - (box[2] - box[0])) / 2 - box[0], (200 - (box[3] - box[1])) / 2 - box[1] - 4),
            text,
            font=face,
            fill=(255, 255, 255, 235),
        )
        image.save(target, "PNG")
        made.append(node["name"])
    print(f"生成占位头像 {len(made)} 个：", "、".join(made) if made else "无")


if __name__ == "__main__":
    main()
