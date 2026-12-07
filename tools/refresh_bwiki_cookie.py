"""刷新 BWIKI 的 Cookie（无头 Edge 过 JS 反爬），写入 data/bwiki_cookie.txt。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import websocket

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bwiki_cookie.txt"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9226
PROFILE = os.path.join(os.environ.get("TEMP", r"C:\Windows\Temp"), "dsh-edge-bwiki")


def _cdp(ws, msg_id: int, method: str, params: dict | None = None) -> dict:
    ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
    while True:
        message = json.loads(ws.recv())
        if message.get("id") == msg_id:
            return message


def main() -> None:
    proc = subprocess.Popen(
        [EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
         f"--remote-debugging-port={PORT}", f"--user-data-dir={PROFILE}", "about:blank"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        target = None
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=2) as resp:
                    pages = json.loads(resp.read().decode())
                target = next((page for page in pages if page.get("type") == "page"), None)
                if target:
                    break
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
        if not target:
            raise RuntimeError("无法启动无头浏览器")
        ws = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=20)
        try:
            _cdp(ws, 1, "Page.enable")
            _cdp(ws, 2, "Page.navigate", {"url": "https://wiki.biligame.com/ys/%E9%92%9F%E7%A6%BB"})
            time.sleep(6)
            result = _cdp(ws, 3, "Runtime.evaluate", {"expression": "document.cookie", "returnByValue": True})
            cookie = ((result.get("result") or {}).get("result") or {}).get("value") or ""
        finally:
            ws.close()
        if not cookie:
            raise RuntimeError("没有拿到 Cookie")
        OUT.write_text(cookie, encoding="utf-8")
        print(f"cookie 已刷新（{len(cookie)} 字节）", flush=True)
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
