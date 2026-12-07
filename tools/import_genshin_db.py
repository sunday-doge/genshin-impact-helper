"""把 genshin-db 的 data.min.json 转换成本工具使用的精简知识库。

数据来源：npm 包 genshin-db（MIT）：https://www.npmjs.com/package/genshin-db
用法：
    python tools/import_genshin_db.py [data.min.json 路径] [输出路径]
默认读取 data/genshin-db.min.json，输出 data/knowledge.json。
应用内也可以直接「数据 → 资料库 → 检查更新」从 npm 下载，无需本脚本。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import knowledge  # noqa: E402

DEFAULT_SRC = ROOT / "data" / "genshin-db.min.json"


def main() -> None:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SRC
    if not src.is_absolute():
        src = ROOT / src
    if not src.is_file():
        sys.exit(f"找不到 data.min.json：{src}")
    data = json.loads(src.read_text(encoding="utf-8"))
    result = knowledge.build_from_source(data)
    knowledge.KB_PATH.parent.mkdir(parents=True, exist_ok=True)
    knowledge.KB_PATH.write_text(
        json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    print(
        f"角色 {len(result['characters'])} · 武器 {len(result['weapons'])} · 套装 {len(result['sets'])}"
    )
    print(f"输出：{knowledge.KB_PATH}（{knowledge.KB_PATH.stat().st_size / 1024:.0f} KB）")


if __name__ == "__main__":
    main()
