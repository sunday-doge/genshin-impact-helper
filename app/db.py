"""SQLite 存取层。"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from . import config

SCHEMA_VERSION = 2

BASE_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS goals (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    ord           INTEGER,
    icon          TEXT,
    finish_reward TEXT
);

CREATE TABLE IF NOT EXISTS progress (
    id         INTEGER PRIMARY KEY,
    done       INTEGER NOT NULL DEFAULT 0,
    current    INTEGER,
    done_at    INTEGER,
    source     TEXT,
    updated_at INTEGER
);

"""

# 成就按「阶段」拆平：同一个成就的多阶段在游戏里是各自独立的成就（各自 id / 描述 / 奖励）
ACH_SCHEMA = """
CREATE TABLE IF NOT EXISTS achievements (
    id          INTEGER PRIMARY KEY,
    parent_id   INTEGER,
    goal_id     INTEGER,
    name        TEXT NOT NULL,
    description TEXT,
    version     TEXT,
    progress    INTEGER,
    ord         INTEGER,
    stage_index INTEGER DEFAULT 1,
    stage_total INTEGER DEFAULT 1,
    rewards     TEXT,
    tasks       TEXT
);
CREATE INDEX IF NOT EXISTS idx_ach_goal ON achievements(goal_id);
CREATE INDEX IF NOT EXISTS idx_ach_version ON achievements(version);
CREATE INDEX IF NOT EXISTS idx_ach_parent ON achievements(parent_id);
"""


def connect(path: Path | None = None) -> sqlite3.Connection:
    target = Path(path or config.DB_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init(conn: sqlite3.Connection) -> None:
    conn.executescript(BASE_SCHEMA)
    version = meta_get(conn, "schema_version")
    if version is None or int(version) < SCHEMA_VERSION:
        # 旧结构（成就未拆平）直接重建，进度表不受影响，目录会从缓存重新同步
        conn.execute("DROP TABLE IF EXISTS achievements")
        conn.executescript(ACH_SCHEMA)
        meta_set(conn, "schema_version", SCHEMA_VERSION)
    else:
        conn.executescript(ACH_SCHEMA)
    conn.commit()


def meta_get(conn: sqlite3.Connection, key: str, default=None):
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def meta_set(conn: sqlite3.Connection, key: str, value) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )


def meta_json(conn: sqlite3.Connection, key: str, default=None):
    raw = meta_get(conn, key)
    if raw is None:
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def meta_set_json(conn: sqlite3.Connection, key: str, value) -> None:
    meta_set(conn, key, json.dumps(value, ensure_ascii=False))


def has_catalog(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT COUNT(*) AS n FROM achievements").fetchone()
    return bool(row and row["n"])


def progress_count(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COUNT(*) AS n FROM progress WHERE done = 1").fetchone()
    return int(row["n"]) if row else 0


def now() -> int:
    return int(time.time())
