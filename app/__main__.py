"""启动入口：python -m app [--port 8787] [--refresh]"""
from __future__ import annotations

import argparse
import sys
import traceback

from . import catalog, config, db, importers, server

# pythonw 没有 stdout/stderr，http.server 写日志时会抛异常并断开连接；重定向到文件。
if sys.stdout is None or sys.stderr is None:
    try:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        _log = open(config.DATA_DIR / "server.log", "a", encoding="utf-8", buffering=1)
    except OSError:
        _log = None
    if _log is not None:
        if sys.stdout is None:
            sys.stdout = _log
        if sys.stderr is None:
            sys.stderr = _log


def ensure_catalog(conn, refresh: bool) -> None:
    if not refresh and db.has_catalog(conn):
        return

    cached = catalog.load_cache()
    if cached and not refresh:
        summary = catalog.sync(conn, cached)
        print(f"  已从本地缓存载入目录：{summary['count']} 条成就")
        return

    print("正在同步成就目录（Yatta）…")
    try:
        data = catalog.fetch_raw()
        catalog.save_cache(data)
        summary = catalog.sync(conn, data)
        print(f"  目录已更新：{summary['count']} 条成就，新增 {len(summary['new_ids'])} 条")
        return
    except Exception as exc:  # noqa: BLE001
        print(f"  联网同步失败：{exc}")

    if cached:
        summary = catalog.sync(conn, cached)
        print(f"  已使用本地缓存：{summary['count']} 条成就")
    else:
        print("  没有可用的目录缓存，界面会显示为空。请联网后重试或使用 --refresh。")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=f"{config.APP_NAME} 本地服务")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--refresh", action="store_true", help="强制重新拉取成就目录")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args(argv)

    conn = db.connect()
    db.init(conn)
    ensure_catalog(conn, args.refresh)

    if db.progress_count(conn) == 0:
        summary = importers.load_default_file(conn)
        if summary:
            print(f"  已自动导入进度：{summary['count']} 条（来源 {summary['source']}）")
    conn.close()

    httpd = server.serve(args.host, args.port, open_browser=not args.no_browser)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        sys.exit(1)
