"""用无头 Edge 打开页面，抓取网络请求 URL（用于寻找数据接口）。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request

import websocket

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9226
PROFILE = os.path.join(os.environ.get("TEMP", r"C:\Windows\Temp"), "dsh-edge-capture")


def cdp(ws, msg_id, method, params=None):
    ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == msg_id:
            return msg


def main() -> None:
    url = sys.argv[1]
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 12
    keyword = sys.argv[3] if len(sys.argv) > 3 else "cocogoat"
    proc = subprocess.Popen(
        [EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
         f"--remote-debugging-port={PORT}", f"--user-data-dir={PROFILE}", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.time() + 20
        target = None
        while time.time() < deadline and target is None:
            try:
                for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=3)):
                    if t.get("type") == "page":
                        target = t
                        break
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.4)
        ws = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=30)
        cdp(ws, 1, "Network.enable")
        cdp(ws, 2, "Page.enable")
        cdp(ws, 3, "Page.navigate", {"url": url})
        ws.settimeout(1.0)
        seen = []
        end = time.time() + seconds
        while time.time() < end:
            try:
                msg = json.loads(ws.recv())
            except Exception:  # noqa: BLE001
                continue
            if msg.get("method") == "Network.responseReceived":
                p = msg["params"]
                url_ = p["response"]["url"]
                if keyword.lower() in url_.lower():
                    seen.append((p.get("type"), p["response"]["status"], url_))
        for typ, status, u in seen:
            print(f"{typ:10} {status:4} {u}")
        print("total matched:", len(seen))
        ws.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main()
