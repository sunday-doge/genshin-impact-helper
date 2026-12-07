"""项目路径与常量。"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))


def _writable_data_dir(exe_dir: Path) -> Path:
    candidates = [exe_dir / "data"]
    appdata = os.environ.get("LOCALAPPDATA")
    if appdata:
        candidates.append(Path(appdata) / "GenshinHelper" / "data")
    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return candidate
        except OSError:
            continue
    fallback = Path.cwd() / "data"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


if FROZEN:
    BUNDLE = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    ROOT = BUNDLE
    WEB_DIR = BUNDLE / "web"
    DATA_DIR = _writable_data_dir(Path(sys.executable).resolve().parent)
    _seed = BUNDLE / "data_seed"
    if _seed.is_dir() and not (DATA_DIR / "lore.db").is_file():
        shutil.copytree(_seed, DATA_DIR, dirs_exist_ok=True)
else:
    ROOT = Path(__file__).resolve().parent.parent
    DATA_DIR = ROOT / "data"
    WEB_DIR = ROOT / "web"
DB_PATH = DATA_DIR / "app.db"
CATALOG_CACHE = DATA_DIR / "catalog.json"
DEFAULT_COCOGOAT = DATA_DIR / "cocogoat-localstorage.json"

APP_NAME = "原神助手"
APP_VERSION = "0.1.0"

GAME_CANDIDATES = [
    Path(r"C:\Program Files\Genshin Impact\Genshin Impact Game"),
    Path(r"D:\Program Files\Genshin Impact\Genshin Impact Game"),
    Path(r"D:\Genshin Impact\Genshin Impact Game"),
    Path(r"E:\Genshin Impact\Genshin Impact Game"),
]

# 目录数据里存在、但 7.2 客户端中已不存在的成就 id（用户确认），统计时排除
EXCLUDED_ACHIEVEMENT_IDS = {
    84517,  # 善事有善报（1.0）：游戏内已不存在，Yatta 数据滞后
}


def find_game_dir() -> Path | None:
    env = os.environ.get("GENSHIN_GAME_DIR")
    if env and Path(env).is_dir():
        return Path(env)
    for path in GAME_CANDIDATES:
        if path.is_dir():
            return path
    return None


def game_version() -> str | None:
    game = find_game_dir()
    if not game:
        return None
    cfg = game / "config.ini"
    if not cfg.is_file():
        return None
    for line in cfg.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith("game_version="):
            return line.split("=", 1)[1].strip() or None
    return None
