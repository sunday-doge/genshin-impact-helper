"""后台更新「原学家」文本资料库：抓 BWIKI 角色故事/书籍/任务，再重建 lore.db。"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import config

ROOT = Path(__file__).resolve().parent.parent
STATE_PATH = config.DATA_DIR / "lore-update.json"
VENV_PY = ROOT / ".venv" / "Scripts" / "python.exe"

STEPS = [
    {"name": "刷新 BWiki Cookie", "script": "tools/refresh_bwiki_cookie.py", "args": []},
    {"name": "角色故事 / 书籍", "script": "tools/import_bwiki.py", "args": []},
    {
        "name": "任务剧情",
        "script": "tools/import_bwiki_quests.py",
        "args": ["--categories=魔神任务,传说任务,活动任务,世界任务"],
    },
    {"name": "重建资料库", "script": "tools/build_lore.py", "args": []},
]

PROGRESS_RE = re.compile(r"(\d+)\s*/\s*(\d+)")

_lock = threading.Lock()
_thread: threading.Thread | None = None


def _default() -> dict:
    return {
        "state": "idle",
        "step": 0,
        "step_name": "",
        "progress": 0,
        "message": "",
        "log": [],
        "started": None,
        "finished": None,
    }


def _load() -> dict:
    if not STATE_PATH.is_file():
        return _default()
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        base = _default()
        base.update({k: data.get(k, base[k]) for k in base})
        return base
    except (OSError, ValueError):
        return _default()


def _save(state: dict) -> None:
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    tmp.replace(STATE_PATH)


def status() -> dict:
    state = _load()
    state["python_ready"] = VENV_PY.is_file()
    state["total_steps"] = len(STEPS)
    return state


def start() -> dict:
    global _thread
    state = _load()
    if state.get("state") == "running":
        return {"ok": False, "message": "已有更新任务在运行"}
    state = {
        "state": "running",
        "step": 0,
        "step_name": STEPS[0]["name"],
        "progress": 0,
        "message": "准备中…",
        "log": [],
        "started": int(time.time()),
        "finished": None,
    }
    _save(state)

    def runner() -> None:
        python = str(VENV_PY) if VENV_PY.is_file() else sys.executable
        try:
            for index, step in enumerate(STEPS):
                with _lock:
                    state["step"] = index
                    state["step_name"] = step["name"]
                    state["message"] = f"开始：{step['name']}"
                    state["progress"] = round(index * 100 / len(STEPS))
                    _save(state)
                cmd = [python, "-u", str(ROOT / step["script"]), *step["args"]]
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(ROOT),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                )
                fraction = 0.0
                assert proc.stdout is not None
                for line in proc.stdout:
                    line = line.rstrip()
                    if not line:
                        continue
                    match = PROGRESS_RE.search(line)
                    if match:
                        done, total = int(match.group(1)), int(match.group(2))
                        if total:
                            fraction = min(1.0, done / total)
                    with _lock:
                        state["message"] = line[-160:]
                        state["progress"] = round((index + fraction) * 100 / len(STEPS))
                        state["log"] = (state["log"] + [line])[-40:]
                        _save(state)
                code = proc.wait()
                if code != 0:
                    raise RuntimeError(f"{step['name']} 失败（退出码 {code}）：{state['log'][-1] if state['log'] else ''}")
            with _lock:
                state["state"] = "done"
                state["progress"] = 100
                state["message"] = "更新完成"
                state["finished"] = int(time.time())
                _save(state)
        except Exception as exc:  # noqa: BLE001
            with _lock:
                state["state"] = "error"
                state["message"] = str(exc)[:300]
                state["finished"] = int(time.time())
                _save(state)

    _thread = threading.Thread(target=runner, daemon=True)
    _thread.start()
    return {"ok": True, "steps": len(STEPS)}
