"""无头 Edge 截图工具：用于本地 UI 视觉验收。

用法: python tools/screenshot.py <url> <out-dir>
"""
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
PORT = 9224
PROFILE = os.path.join(os.environ.get("TEMP", r"C:\Windows\Temp"), "dsh-edge-shot")


def cdp(ws, msg_id, method, params=None):
    ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == msg_id:
            return msg


def wait_target(timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=3))
            for t in targets:
                if t.get("type") == "page":
                    return t
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.4)
    raise RuntimeError("CDP 目标未就绪")


def main() -> None:
    url, out_dir = sys.argv[1], sys.argv[2]
    width = int(sys.argv[3]) if len(sys.argv) > 3 else 1440
    height = int(sys.argv[4]) if len(sys.argv) > 4 else 940
    os.makedirs(out_dir, exist_ok=True)
    proc = subprocess.Popen(
        [
            EDGE,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--force-device-scale-factor=1",
            f"--remote-debugging-port={PORT}",
            f"--user-data-dir={PROFILE}",
            f"--window-size={width},{height}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        target = wait_target()
        ws = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=20)
        cdp(ws, 1, "Page.enable")
        cdp(ws, 2, "Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})
        cdp(ws, 3, "Page.navigate", {"url": url})
        time.sleep(3.0)

        for view in ("overview", "achievements", "versions", "wishes", "data"):
            if view != "overview":
                cdp(
                    ws,
                    10,
                    "Runtime.evaluate",
                    {"expression": f"document.querySelector('[data-view=\"{view}\"]').click()"},
                )
                time.sleep(1.2)
            shot = cdp(ws, 20, "Page.captureScreenshot", {"format": "png"})
            data = base64.b64decode(shot["result"]["data"])
            path = os.path.join(out_dir, f"{view}.png")
            with open(path, "wb") as fh:
                fh.write(data)
            print("saved", path, len(data))

        # 成就页：展开一个多阶段成就
        cdp(ws, 30, "Runtime.evaluate", {"expression": "document.querySelector('[data-view=\"achievements\"]').click()"})
        time.sleep(2)
        cdp(ws, 31, "Runtime.evaluate", {"expression": "document.querySelector('tr.group-row.multi').click()"})
        time.sleep(1.2)
        shot = cdp(ws, 32, "Page.captureScreenshot", {"format": "png"})
        with open(os.path.join(out_dir, "achievements-expanded.png"), "wb") as fh:
            fh.write(base64.b64decode(shot["result"]["data"]))
        print("saved achievements-expanded.png")

        # 打开一条单阶段成就详情
        cdp(ws, 33, "Runtime.evaluate", {"expression": "document.querySelector('tr.group-row[data-multi=\"0\"] .gname').click()"})
        time.sleep(1.2)
        shot = cdp(ws, 34, "Page.captureScreenshot", {"format": "png"})
        with open(os.path.join(out_dir, "detail.png"), "wb") as fh:
            fh.write(base64.b64decode(shot["result"]["data"]))
        print("saved detail.png")
        ws.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main()
