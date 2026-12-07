"""本地 HTTP 服务：托管前端页面 + JSON API。"""
from __future__ import annotations

import json
import mimetypes
import posixpath
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import api, artifacts, bili, config, db, gacha_import, knowledge, llm, lore, lore_update, ties, wishes

MAX_BODY = 64 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    server_version = "GenshinHelper/0.1"
    protocol_version = "HTTP/1.1"

    # ---------- helpers ----------
    def log_message(self, fmt, *args):  # 安静一点
        if "/api/" in self.path:
            return
        super().log_message(fmt, *args)

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _error(self, message: str, status: int = 400) -> None:
        self._json({"ok": False, "error": message}, status)

    def _conn(self):
        conn = db.connect()
        db.init(conn)
        wishes.init(conn)
        artifacts.init(conn)
        return conn

    # ---------- routing ----------
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path.startswith("/avatars/"):
            self._serve_avatar(path)
            return
        if not path.startswith("/api/"):
            self._serve_static(path)
            return

        query = urllib.parse.parse_qs(parsed.query)
        conn = self._conn()
        try:
            if path == "/api/overview":
                self._json(api.overview(conn))
            elif path == "/api/filters":
                self._json(api.filters(conn))
            elif path == "/api/achievements":
                if _str(query.get("group")) in ("1", "true"):
                    self._json(
                        api.list_groups(
                            conn,
                            goal_id=_int(query.get("goal")),
                            version=_str(query.get("version")),
                            status=_str(query.get("status")) or "all",
                            q=_str(query.get("q")),
                            page=_int(query.get("page")) or 1,
                            size=_int(query.get("size")) or 30,
                            sort=_str(query.get("sort")) or "order",
                        )
                    )
                else:
                    self._json(
                        api.list_achievements(
                            conn,
                            goal_id=_int(query.get("goal")),
                            version=_str(query.get("version")),
                            status=_str(query.get("status")) or "all",
                            q=_str(query.get("q")),
                            page=_int(query.get("page")) or 1,
                            size=_int(query.get("size")) or 50,
                            sort=_str(query.get("sort")) or "order",
                        )
                    )
            elif path.startswith("/api/achievements/"):
                detail = api.achievement_detail(conn, int(path.rsplit("/", 1)[-1]))
                if detail is None:
                    self._error("成就不存在", 404)
                else:
                    self._json(detail)
            elif path == "/api/legacies":
                self._json(api.legacies(conn))
            elif path == "/api/status":
                self._json(
                    {
                        "ok": True,
                        "game_dir": str(config.find_game_dir() or ""),
                        "game_version": config.game_version(),
                        "catalog_synced_at": (db.meta_json(conn, "data_source", {}) or {}).get("catalog_synced_at"),
                    }
                )
            elif path == "/api/wishes/summary":
                self._json(wishes.summary(conn))
            elif path == "/api/wishes/status":
                self._json(wishes.status(conn))
            elif path == "/api/artifacts/meta":
                self._json(
                    {
                        "slots": artifacts.SLOTS,
                        "main_stats": artifacts.MAIN_STATS,
                        "sub_stats": artifacts.SUB_STATS,
                        "characters": artifacts.characters(),
                        "sets": artifacts.sets(),
                        "settings": llm.public_settings(),
                    }
                )
            elif path == "/api/artifacts/history":
                self._json({"items": artifacts.history(conn)})
            elif path == "/api/artifacts/guide":
                character = _str(query.get("character"))
                if not character:
                    self._error("缺少 character")
                else:
                    self._json({"character": character, "guide": artifacts.get_guide(conn, character)})
            elif path == "/api/settings":
                self._json(llm.public_settings())
            elif path == "/api/knowledge/status":
                self._json(knowledge.status())
            elif path == "/api/knowledge/latest":
                self._json(knowledge.latest_release())
            elif path == "/api/lore/logs":
                self._json(lore.read_logs(_int(query.get("limit")) or 50))
            elif path == "/api/lore/ties":
                self._json(ties.data())
            elif path == "/api/lore/ties/pair":
                self._json(ties.pair(_str(query.get("a")) or "", _str(query.get("b")) or ""))
            elif path == "/api/lore/retrieve":
                self._json(
                    {
                        "items": [
                            {"id": d["id"], "kind": d["kind"], "title": d["title"], "score": d["_score"]}
                            for d in lore._retrieve(_str(query.get("q")) or "", 8)
                        ]
                    }
                )
            elif path == "/api/lore/update/status":
                self._json(lore_update.status())
            elif path == "/api/lore/bili":
                self._json(
                    {
                        "items": bili.search(
                            _str(query.get("q")) or "",
                            _int(query.get("limit")) or 8,
                        )
                    }
                )
            elif path == "/api/lore/stats":
                self._json(lore.stats())
            elif path == "/api/lore/search":
                self._json(
                    lore.search(
                        _str(query.get("q")) or "",
                        _str(query.get("kind")) or "",
                        _str(query.get("character")) or "",
                        _int(query.get("limit")) or 30,
                    )
                )
            elif path.startswith("/api/lore/doc/"):
                doc_id = int(path[len("/api/lore/doc/") :] or 0)
                self._json({"doc": lore.get_doc(doc_id)})
            else:
                self._error("未知接口", 404)
        except Exception as exc:  # noqa: BLE001
            self._error(f"{type(exc).__name__}: {exc}", 500)
        finally:
            conn.close()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            self._error("请求体过大", 413)
            return
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            self._error("请求体不是合法 JSON")
            return

        conn = self._conn()
        try:
            if parsed.path == "/api/refresh":
                self._json(api.do_refresh(conn))
            elif parsed.path == "/api/import":
                payload = body.get("payload", body)
                if isinstance(payload, str):
                    payload = json.loads(payload)
                self._json(api.do_import(conn, payload))
            elif parsed.path == "/api/lore/update/start":
                self._json(lore_update.start())
            elif parsed.path == "/api/lore/ask/stream":
                question = str(body.get("question") or "")
                include_bili = bool(body.get("include_bili"))
                mode = str(body.get("mode") or "agent")
                started = time.time()
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Accel-Buffering", "no")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True

                def emit(event: dict) -> None:
                    data = json.dumps(event, ensure_ascii=False)
                    self.wfile.write(("data: " + data + "\n\n").encode("utf-8"))
                    self.wfile.flush()

                last: dict = {}
                try:
                    history = body.get("history") if isinstance(body.get("history"), list) else None
                    if mode == "agent":
                        generator = lore.agent_ask_stream(question, include_bili=include_bili, history=history)
                    elif mode == "quick":
                        generator = lore.ask_quick_stream(question, include_bili=include_bili, history=history)
                    else:
                        generator = lore.ask_stream(question, include_bili=include_bili, history=history)
                    for event in generator:
                        if event.get("type") == "done":
                            last = event
                        emit(event)
                    trace = last.get("trace") or []
                    usage = last.get("usage") or {}
                    lore.log_ask(
                        {
                            "mode": last.get("mode") or mode,
                            "question": question,
                            "ms": int((time.time() - started) * 1000),
                            "sources": len(last.get("sources") or []),
                            "warning": (last.get("warning") or "")[:120],
                            "trace": len(trace),
                            "reads": sum(1 for item in trace if item.get("tool") == "read_doc"),
                            "searches": sum(1 for item in trace if item.get("tool") == "search_lore"),
                            "model": lore._lore_model() or "",
                            "stream": True,
                            "cached": bool(last.get("cached")),
                            "prompt_tokens": usage.get("prompt") or 0,
                            "completion_tokens": usage.get("completion") or 0,
                            "cache_hit_tokens": usage.get("cache_hit") or 0,
                            "cache_miss_tokens": usage.get("cache_miss") or 0,
                            "cost_cny": usage.get("cost_cny") or 0,
                            "llm_calls": usage.get("calls") or 0,
                            "by_model": usage.get("by_model") or {},
                        }
                    )
                except (BrokenPipeError, ConnectionResetError):
                    return
                except Exception as exc:  # noqa: BLE001
                    try:
                        emit({"type": "error", "text": f"生成失败：{exc}"})
                    except (BrokenPipeError, ConnectionResetError):
                        pass
            elif parsed.path == "/api/lore/feedback":
                vote = str(body.get("vote") or "")
                if vote not in ("up", "down"):
                    self._error("vote 只能是 up/down")
                    return
                lore.log_feedback(
                    {
                        "vote": vote,
                        "question": str(body.get("question") or "")[:300],
                        "answer": str(body.get("answer") or "")[:1500],
                        "mode": str(body.get("mode") or ""),
                        "sources": int(body.get("sources") or 0),
                    }
                )
                self._json({"ok": True})
            elif parsed.path == "/api/lore/ask":
                question = str(body.get("question") or "")
                include_bili = bool(body.get("include_bili"))
                mode = str(body.get("mode") or "agent")
                started = time.time()
                history = body.get("history") if isinstance(body.get("history"), list) else None
                if mode == "agent":
                    result = lore.agent_ask(question, include_bili=include_bili, history=history)
                elif mode == "quick":
                    result = lore.ask_quick(question, include_bili=include_bili, history=history)
                else:
                    result = lore.ask(
                        question,
                        include_bili=include_bili,
                        smart=bool(body.get("smart", True)),
                        history=history,
                    )
                trace = result.get("trace") or []
                usage = result.get("usage") or {}
                lore.log_ask(
                    {
                        "mode": result.get("mode") or mode,
                        "question": question,
                        "ms": int((time.time() - started) * 1000),
                        "sources": len(result.get("sources") or []),
                        "warning": (result.get("warning") or "")[:120],
                        "trace": len(trace),
                        "reads": sum(1 for item in trace if item.get("tool") == "read_doc"),
                        "searches": sum(1 for item in trace if item.get("tool") == "search_lore"),
                        "model": lore._lore_model() or "",
                        "cached": bool(result.get("cached")),
                        "prompt_tokens": usage.get("prompt") or 0,
                        "completion_tokens": usage.get("completion") or 0,
                        "cache_hit_tokens": usage.get("cache_hit") or 0,
                        "cache_miss_tokens": usage.get("cache_miss") or 0,
                        "cost_cny": usage.get("cost_cny") or 0,
                        "llm_calls": usage.get("calls") or 0,
                        "by_model": usage.get("by_model") or {},
                    }
                )
                self._json(result)
            elif parsed.path == "/api/wishes/import-local":
                url = (body.get("url") or "").strip()
                if url:
                    pools = {pool: gacha_import.fetch_pool(url, pool) for pool in gacha_import.POOLS}
                    uigf = gacha_import.build_uigf(pools)
                    log_path = ""
                else:
                    fetched = gacha_import.fetch_from_local()
                    uigf = fetched["uigf"]
                    log_path = fetched["log"]
                result = wishes.import_payload(conn, uigf)
                result["log"] = log_path
                result["fetched"] = sum(len(b.get("list") or []) for b in uigf.get("hk4e", []))
                self._json(result)
            elif parsed.path == "/api/wishes/import":
                payload = body.get("payload", body)
                if isinstance(payload, str):
                    payload = json.loads(payload)
                self._json(wishes.import_payload(conn, payload))
            elif parsed.path == "/api/wishes/clear":
                self._json(wishes.clear(conn))
            elif parsed.path == "/api/artifacts/analyze":
                self._json(
                    artifacts.analyze(
                        conn,
                        str(body.get("character") or ""),
                        body.get("pieces") or [],
                        bool(body.get("use_ai", True)),
                    )
                )
            elif parsed.path == "/api/artifacts/guide/refresh":
                character = str(body.get("character") or "").strip()
                if not character:
                    self._error("缺少 character")
                else:
                    guide = artifacts.ensure_guide(conn, character, force=True)
                    self._json({"character": character, "guide": guide})
            elif parsed.path == "/api/settings":
                self._json(llm.save_settings(body))
            elif parsed.path == "/api/knowledge/update":
                self._json(knowledge.update_from_npm())
            elif parsed.path.startswith("/api/achievements/") and parsed.path.endswith("/toggle"):
                ach_id = int(parsed.path.split("/")[-2])
                self._json(api.toggle(conn, ach_id, bool(body.get("done"))))
            elif parsed.path.startswith("/api/achievements/") and parsed.path.endswith("/toggle-group"):
                gid = int(parsed.path.split("/")[-2])
                self._json(api.toggle_group(conn, gid, bool(body.get("done"))))
            else:
                self._error("未知接口", 404)
        except Exception as exc:  # noqa: BLE001
            self._error(f"{type(exc).__name__}: {exc}", 400)
        finally:
            conn.close()

    # ---------- static ----------
    def _serve_avatar(self, path: str) -> None:
        rel = posixpath.normpath(urllib.parse.unquote(path)).lstrip("/")
        rel = rel[len("avatars/") :] if rel.startswith("avatars/") else rel
        root = (config.DATA_DIR / "avatars").resolve()
        target = (root / rel).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            self._error("非法路径", 403)
            return
        if not target.is_file():
            self._error("头像不存在", 404)
            return
        self._send(200, target.read_bytes(), "image/png")

    def _serve_static(self, path: str) -> None:
        rel = posixpath.normpath(urllib.parse.unquote(path)).lstrip("/")
        if rel in ("", "."):
            rel = "index.html"
        target = (config.WEB_DIR / rel).resolve()
        try:
            target.relative_to(config.WEB_DIR.resolve())
        except ValueError:
            self._error("非法路径", 403)
            return
        if not target.is_file():
            self._error("页面不存在", 404)
            return
        ctype, _ = mimetypes.guess_type(str(target))
        ctype = ctype or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json", "image/svg+xml"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)


def _str(values) -> str | None:
    if not values:
        return None
    value = values[0].strip()
    return value or None


def _int(values) -> int | None:
    try:
        return int(values[0]) if values else None
    except (TypeError, ValueError):
        return None


def serve(host: str = "127.0.0.1", port: int = 8787, open_browser: bool = True) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}/"
    print(f"  {config.APP_NAME} 已启动: {url}")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    return server
