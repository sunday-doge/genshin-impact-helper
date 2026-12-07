"""Dump localStorage for an origin via headless Edge + CDP (DOMStorage domain).

Usage: python dump_localstorage_cdp.py <origin> <out.json> [port]
"""
import json
import sys
import urllib.request

import websocket


def cdp(ws, msg_id, method, params=None):
    ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
    while True:
        raw = ws.recv()
        msg = json.loads(raw)
        if msg.get("id") == msg_id:
            return msg


def main() -> None:
    origin = sys.argv[1]
    out = sys.argv[2]
    port = int(sys.argv[3]) if len(sys.argv) > 3 else 9223

    targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10))
    page = next(t for t in targets if t["type"] == "page" and t["url"] == "about:blank")
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=15)

    cdp(ws, 10, "Page.enable")
    print(cdp(ws, 11, "Page.navigate", {"url": origin + "/"}).get("result"))
    import time

    time.sleep(7)
    print(cdp(ws, 12, "DOMStorage.enable").get("result", "enabled"))
    resp = cdp(
        ws,
        2,
        "DOMStorage.getDOMStorageItems",
        {"storageId": {"securityOrigin": origin, "isLocalStorage": True}},
    )
    if "error" in resp:
        print("error:", resp["error"])
        return
    entries = resp.get("result", {}).get("entries", [])
    data = {k: v for k, v in entries}
    print(f"{origin}: {len(entries)} keys")
    for k, v in entries:
        print(f"  {k!r:50} len={len(v):>8}  {v[:90]!r}")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    print("written:", out)
    ws.close()


if __name__ == "__main__":
    main()
