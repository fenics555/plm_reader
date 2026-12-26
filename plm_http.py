# -*- coding: utf-8 -*-
"""plm_http.py — V225: быстрый HTTP-отдатчик превью из БД (`/preview/<id>`) для веб-витрины.

Работает только внутри папки plm_reader. Порт 8765 и саму витрину (ui\\*, web\\*) НЕ меняет:
порт по умолчанию 8767, переопределяется аргументом или PLM_PREVIEW_PORT.
Мягкий fallback для старых записей без BLOB: media_cache.json + папка media у базы.
"""
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)  # корень tools\ (дом моста Агента)
# Z-6 (27.12.2026): СВОЯ папка — ПЕРВОЙ в sys.path, иначе `import engine` по имени
# резолвится в пакет Агента `tools\agent\engine` (plm_scanner.py:36-38).
sys.path.insert(0, HERE)

import plm_home as _H
import plm_logger as _LOG


def _log_http(op, ok=True, detail="", ms=0, level=None):
    """Одна строка журнала моста HTTP (подслой bridge_http)."""
    return _LOG.emit("bridge_http", level or ("ERROR" if not ok else "ACTION"),
                     op, ms, ok, detail)


def _scheduler():
    """plm_scheduler — мягкий импорт: plm_http работает и без планировщика.
    V242: планировщик живёт в проекте, поэтому импорт — от папки проекта."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import plm_scheduler
    return plm_scheduler
# 14.12.2026 (владелец): витрина PLM имеет ОДИН дом — ui\plm (свежая V236, вкладки
# «Правила»/«Аналоги»). V242 (Этап 2): дом переехал в проект — ui\plm рядом с кодом,
# единый хозяин пути — plm_home.UI_HOME (переопределение: PLM_UI_HOME). web_ui остаётся
# только fallback, если дом недоступен. Порт 8767 и 8765 отдают теперь один и тот же свежий UI.
UI_HOME = _H.UI_HOME


def ui_dir():
    return _H.ui_dir()


WEB_UI = ui_dir()
DEFAULT_PORT = 8767
FTYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
         "webp": "image/webp", "gif": "image/gif", "bmp": "image/bmp",
         "html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8",
         "css": "text/css; charset=utf-8"}


def _settings():
    try:
        import plm_settings
        return plm_settings.load_settings_file() or {}
    except Exception as e:
        import plm_settings as _ps_log
        _ps_log.log_line("http: настройки не прочитаны (%s) — дефолты" % e, "ERROR")
        return {}


def _db_dir():
    s = _settings()
    d = (s.get("db_dir") or "").strip()
    if not d:
        return os.path.join(HERE, "db")
    #rule(4.2): дом пути базы — `engine.active_db()`; политика V266 — ровно то, что в `folders`
    #(`plm_settings.scan_roots_of`). P22 (P1, 2026-12-23): гейт `_network_roots_allowed()` удалён
    #в abdf304 — не зовём; тихий сброс на локальную базу убран, деградация пишется ЯВНО.
    #Шару не пишем: здесь только чтение базы (`mode=ro`).
    try:
        import plm_settings as _S
        import plm_queries as _Q
        act = os.path.dirname(str(_Q._engine().active_db() or "").strip())
        roots = _S.scan_roots_of(s) or []
    except Exception as e:                    # noqa: BLE001
        _log_http("db_dir", ok=False, detail="ЯВНАЯ деградация на локальную базу: дом пути недоступен (%s)" % e)
        return os.path.join(HERE, "db")
    if d in roots or os.path.normcase(act) == os.path.normcase(d):
        return d
    _log_http("db_dir", ok=False, detail="ЯВНАЯ деградация на локальную базу: db_dir=%s вне folders/active_db (act=%s)" % (d, act))
    return os.path.join(HERE, "db")


def _blob_row(db_id):
    con = sqlite3.connect("file:%s?mode=ro" % os.path.join(_db_dir(), "plm_reader.db"), uri=True, timeout=10)
    try:
        return con.execute(
            "SELECT preview_blob, preview_fmt, path FROM media WHERE id=?", (db_id,)).fetchone()
    finally:
        con.close()


def _disk_fallback(path):
    d = _db_dir()
    try:
        with open(os.path.join(d, "media_cache.json"), "r", encoding="utf-8") as f:
            cache = json.load(f)
        names = cache.get(path) or []
        for name in names:
            fp = os.path.join(d, "media", name)
            if os.path.isfile(fp):
                ext = name.rsplit(".", 1)[-1].lower()
                return fp, ext
    except Exception as e:
        _log_http("disk_fallback", ok=False, detail="path=%s: %s" % (path, e))
    return None, None


class Handler(BaseHTTPRequestHandler):
    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _dbw_path(self):
        return os.path.join(_db_dir(), "plm_reader.db")

    def _static(self, rel):
        rel = (rel or "index.html").replace("\\", "/").lstrip("/")
        ext = rel.rsplit(".", 1)[-1].lower() if "." in rel else ""
        if ".." in rel or ext not in ("html", "js", "css"):
            self.send_error(404, "bad static")
            return
        path = os.path.join(ui_dir(), rel.replace("/", os.sep))
        if not os.path.isfile(path):
            self.send_error(404, "no static: %s" % rel)
            return
        with open(path, "rb") as f:
            b = f.read()
        self.send_response(200)
        self.send_header("Content-Type", FTYPES.get(ext, "application/octet-stream"))
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        t0 = time.time()
        try:
            self._handle_get()
        finally:
            _log_http("GET " + urlparse(self.path).path, True, "",
                      int((time.time() - t0) * 1000))

    def _handle_get(self):
        parsed = urlparse(self.path)
        p = parsed.path
        qs = parse_qs(parsed.query)
        if p in ("/plm", "/plm/"):
            return self._static("index.html")
        if p == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if p.startswith("/plm/"):
            return self._static(p[len("/plm/"):])
        if p.startswith("/api/plm/"):
            try:
                import plm_web_api as _api
                if _api.handle_get(self, p, qs):
                    return
            except Exception as e:               # noqa: BLE001
                _log_http("GET " + p, False, str(e))
                self._json(500, {"ok": False, "error": str(e)})
                return
            self._json(404, {"ok": False, "error": "no plm api"})   # контракт моста: ошибка = JSON
            return
        if self.path == "/api/db_worker/diagnose":
            try:
                import plm_db_worker as _W
                self._json(200, {"ok": True, "diagnose": _W.diagnose(self._dbw_path())})
            except Exception as e:               # noqa: BLE001
                self._json(500, {"ok": False, "error": str(e)})
            return
        if not self.path.startswith("/preview/"):
            self.send_error(404, "only /preview/<id> and /api/db_worker/diagnose")
            return
        sid = self.path[len("/preview/"):].strip("/")
        blob, fmt, path = None, "", None
        try:
            row = _blob_row(int(sid))
            if row:
                blob, fmt, path = row
        except Exception as e:
            _log_http("preview", ok=False, detail="id=%s: %s" % (sid, e))
        if not blob:
            fp, ext = _disk_fallback(path or "")
            if fp:
                with open(fp, "rb") as f:
                    blob, fmt = f.read(), ext
        if not blob:
            self.send_error(404, "no preview")
            return
        ctype = FTYPES.get((fmt or "").lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(blob)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "public, max-age=86400")
        self.end_headers()
        self.wfile.write(blob)

    def do_POST(self):
        t0 = time.time()
        try:
            self._handle_post()
        finally:
            _log_http("POST " + self.path, True, "", int((time.time() - t0) * 1000))

    def _handle_post(self):
        try:
            ln = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(ln) if ln else b"{}"
            req = json.loads(raw.decode("utf-8") or "{}")
        except Exception as e:                    # noqa: BLE001
            self._json(400, {"ok": False, "error": "bad json: %s" % e})
            return
        if self.path == "/api/plm/tk":
            try:
                subprocess.Popen([sys.executable, os.path.join(HERE, "plm_reader.py"), "--tk"],
                                 cwd=HERE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                self._json(200, {"ok": True, "msg": "Tk-окно запущено"})
            except Exception as e:  # noqa: BLE001
                self._json(500, {"ok": False, "error": str(e)})
            return
        if self.path.startswith("/api/plm/"):
            try:
                import plm_web_api as _api
                if _api.handle_post(self, self.path, req):
                    return
            except Exception as e:               # noqa: BLE001
                _log_http("POST " + self.path, False, str(e))
                self._json(500, {"ok": False, "error": str(e)})
                return
            self._json(404, {"ok": False, "error": "no plm api"})   # контракт моста: ошибка = JSON
            return
        if self.path != "/api/db_worker/run":
            self._json(404, {"ok": False, "error": "only POST /api/db_worker/run"})
            return
        if str(_db_dir()).upper().startswith("Z:") or str(_db_dir()).startswith("\\\\"):
            self._json(403, {"ok": False, "error": "База на сетевом диске Z: (только просмотр)"})
            return
        apply = bool(req.get("apply"))
        phases = req.get("phases") or ["A1", "A2", "B"]
        if phases == "all":
            phases = ["A1", "A2", "B"]
        elif isinstance(phases, str):
            phases = [p.strip() for p in phases.split(",") if p.strip()]
        phases = tuple(p for p in [str(x).strip().upper() for x in phases]
                       if p in ("A1", "A2", "B")) or ("A1", "A2", "B")
        try:
            batch = max(1, min(int(req.get("batch") or 300), 5000))
        except Exception:                         # noqa: BLE001
            batch = 300
        try:
            import plm_db_worker as _W
            res = _W.run(self._dbw_path(), phases=phases, apply=apply,
                         batch=batch, urn_root=(req.get("urn") or None))
            self._json(200, {"ok": True, "apply": apply,
                             "phases": list(phases), "result": res})
        except Exception as e:                    # noqa: BLE001
            self._json(500, {"ok": False, "error": str(e)})

    def do_DELETE(self):
        try:
            ln = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(ln) if ln else b"{}"
            req = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            req = {}
        if self.path.startswith("/api/plm/"):
            try:
                import plm_web_api as _api
                if _api.handle_delete(self, self.path, req):
                    return
            except Exception as e:               # noqa: BLE001
                self._json(500, {"ok": False, "error": str(e)})
                return
        self._json(404, {"ok": False, "error": "no plm api"})   # контракт моста: ошибка = JSON

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def log_message(self, fmt, *args):
        pass


class ExclusiveHTTPServer(ThreadingHTTPServer):
    """V259: порт держит ОДИН процесс. На Windows `SO_REUSEADDR` допускал ВТОРОЙ
    `Listen` на 8767 (локальная нога и узел `Z:` слушали один порт — крах-скилл
    crash/SKILL_crash_plm_network_db_schema_v7.md); `SO_EXCLUSIVEADDRUSE` запрещает
    повторный бинд, второй старт уходит с записью в журнал.
    V259 фикс (Py3.14): после exclusive `setsockopt(SO_REUSEADDR)` даёт WSAEINVAL
    (10022) — поэтому `allow_reuse_address = False`: гейт держит только exclusive."""
    allow_reuse_address = False

    def server_bind(self):
        try:
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        except OSError:
            pass
        super().server_bind()


def _live_instance(port):
    """V260: жив ли на порту экземпляр PLM Reader (штатный `/status` отвечает 200)."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/plm/process/status" % port,
                                    timeout=2) as r:
            return r.status == 200
    except Exception:                    # noqa: BLE001
        return False


def serve(port=None, open_browser=True):
    port = int(port or os.environ.get("PLM_PREVIEW_PORT", DEFAULT_PORT))
    url = "http://127.0.0.1:%d/plm/" % port
    try:
        srv = ExclusiveHTTPServer(("127.0.0.1", port), Handler)
    except OSError as e:
        busy = getattr(e, "winerror", 0) in (10048, 10013)   # V260: эксклюзив даёт и 10013
        why = "порт занят живым экземпляром" if busy else "бинад порта не удался"
        alive = busy or _live_instance(port)
        _log_http("serve", ok=False, detail="%s: %s" % (why, e))
        if open_browser and alive:
            try:
                webbrowser.open(url)
            except Exception:
                pass
            print("plm_http: %s (%s) — открыта вкладка живого экземпляра" % (why, port))
        else:
            print("plm_http: %s (%s) — второй сервер не поднимаем" % (why, port))
        return
    print("plm_http: /plm/ на %s (база: %s)" % (url, _db_dir()))
    try:
        _scheduler().start_ticker()
        print("plm_http: тикер расписания скана (проверка раз в минуту)")
    except Exception as e:
        print("plm_http: тикер расписания не запущен: %s" % e)
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()                       # штатный shutdown сокета сервера


def main():
    port = int(os.environ.get("PLM_PREVIEW_PORT", DEFAULT_PORT))
    nobrowser = False
    for a in os.sys.argv[1:]:
        if a.isdigit():
            port = int(a)
        elif a == "--nobrowser":
            nobrowser = True
    serve(port, open_browser=not nobrowser)


if __name__ == "__main__":
    main()
