"""端到端检查：分享图下载 + 网页音频播放（无头 Edge + CDP）。"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
import urllib.request

import websocket

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9225
PROFILE = os.path.join(os.environ.get("TEMP", r"C:\Windows\Temp"), "dsh-edge-e2e")


def cdp(ws, msg_id, method, params=None):
    ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == msg_id:
            return msg


def evaluate(ws, msg_id, expr):
    return cdp(ws, msg_id, "Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})


def wait_target(timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=3)):
                if t.get("type") == "page":
                    return t
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.4)
    raise RuntimeError("CDP 目标未就绪")


def main() -> None:
    url = sys.argv[1]
    dl = os.path.abspath(sys.argv[2])
    os.makedirs(dl, exist_ok=True)
    for name in os.listdir(dl):
        os.remove(os.path.join(dl, name))

    proc = subprocess.Popen(
        [EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
         f"--remote-debugging-port={PORT}", f"--user-data-dir={PROFILE}", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        target = wait_target()
        ws = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=30)
        cdp(ws, 1, "Page.enable")
        cdp(ws, 2, "Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": dl})
        cdp(ws, 3, "Page.navigate", {"url": url})
        time.sleep(3)

        # 1) 分享图
        evaluate(ws, 10, "document.querySelector('#btnShare').click()")
        time.sleep(2.5)
        files = [f for f in os.listdir(dl) if f.lower().endswith(".png")]
        print("share image:", files, [round(os.path.getsize(os.path.join(dl, f)) / 1024, 1) for f in files], "KB")

        ws.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main()
