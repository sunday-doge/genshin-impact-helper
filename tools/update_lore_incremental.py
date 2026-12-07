"""单角色 / 单任务增量更新：抓取一页 -> 合并 JSON -> 重建 lore.db（目标 <2 分钟）。"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


def run(script: str, *args: str) -> None:
    cmd = [PY, str(ROOT / "tools" / script), *args]
    print("$", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="增量更新一个角色或一个任务的剧情文本")
    parser.add_argument("--character", help="角色名，例如 钟离")
    parser.add_argument("--quest", help="任务页面标题，例如 月亮回家的夜晚")
    parser.add_argument("--skip-build", action="store_true", help="只抓取，不重建 lore.db")
    args = parser.parse_args()
    if not args.character and not args.quest:
        parser.error("至少提供 --character 或 --quest")
    started = time.time()
    if args.character:
        run("import_bwiki.py", f"--only={args.character}")
    if args.quest:
        run("import_bwiki_quests.py", f"--titles={args.quest}")
    if not args.skip_build:
        run("build_lore.py")
    elapsed = time.time() - started
    print(f"\n完成，用时 {elapsed:.1f} 秒")
    if elapsed > 120:
        print("⚠ 超过 2 分钟目标")


if __name__ == "__main__":
    main()
