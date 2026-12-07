"""打包成单文件 exe：python tools/build_exe.py

产物：dist/原神助手.exe（首次运行会在 exe 旁边创建 data/ 并复制内置资料）。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
WEB = ROOT / "web"
BUILD = ROOT / "build"
SEED = BUILD / "seed"
DIST = ROOT / "dist"
NAME = "原神助手"

SEED_FILES = [
    "app.db",
    "lore.db",
    "knowledge.json",
    "character_overrides.json",
    "aliases.json",
    "npcs.json",
    "catalog.json",
    "cocogoat-localstorage.json",
]
SEED_DIRS = ["avatars"]

SETTINGS_TEMPLATE = {
    "api_key": "",
    "base_url": "https://api.deepseek.com",
    "model": "deepseek-flash",
    "thinking": "0",
    "reasoning_effort": "none",
    "max_tokens": "2000",
    "thinking_max_tokens": "16000",
    "lore_model": "",
    "lore_thinking": "0",
    "lore_verify": "1",
}


def prepare_seed() -> None:
    if SEED.exists():
        shutil.rmtree(SEED)
    SEED.mkdir(parents=True)
    for name in SEED_FILES:
        source = DATA / name
        if source.is_file():
            shutil.copy2(source, SEED / name)
        else:
            print(f"  跳过不存在的 {name}")
    for name in SEED_DIRS:
        source = DATA / name
        if source.is_dir():
            shutil.copytree(source, SEED / name)
    (SEED / "settings.json").write_text(
        json.dumps(SETTINGS_TEMPLATE, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    total = sum(f.stat().st_size for f in SEED.rglob("*") if f.is_file())
    print(f"  种子数据：{total / 1024 / 1024:.1f} MB -> {SEED}")


def main() -> None:
    prepare_seed()
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--console",
        "--name",
        NAME,
        "--add-data",
        f"{WEB};web",
        "--add-data",
        f"{SEED};data_seed",
        "--collect-submodules",
        "app",
        "--hidden-import",
        "websocket",
        "--distpath",
        str(DIST),
        "--workpath",
        str(BUILD / "work"),
        "--specpath",
        str(BUILD),
        str(ROOT / "run_app.py"),
    ]
    print("  执行：", " ".join(cmd))
    subprocess.run(cmd, check=True, cwd=ROOT)
    exe = DIST / f"{NAME}.exe"
    if exe.is_file():
        print(f"\n完成：{exe}（{exe.stat().st_size / 1024 / 1024:.1f} MB）")


if __name__ == "__main__":
    main()
