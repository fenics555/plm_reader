# -*- coding: utf-8 -*-
r"""smoke_plm_reader.py — Э3 (V225): дымовая проверка plm_reader, точка входа для агента-ноги.

Headless: БЕЗ Tk-окон, БЕЗ Z:, БЕЗ боевой базы — всё пишется только в %TEMP%\kilo\smoke_e3.
Продукт не правится: проверяется фактический код V225. Выход 0 — только если всё зелёное,
последняя строка `SMOKE OK`; по каждому пункту — `OK <проверка>` / `FAIL <проверка>`.
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.dirname(HERE)
sys.path.insert(0, AGENT)
sys.path.insert(0, HERE)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BASE = os.path.join(os.environ.get("TEMP") or tempfile.gettempdir(), "kilo", "smoke_e3")
os.makedirs(BASE, exist_ok=True)
DB = os.path.join(BASE, "plm_reader.db")

FAILED = []
MEDIA_ID = None
FAKE_BLOB = b"\xff\xd8\xff" + b"SMOKE-E3-FAKE-JPEG" + b"\xff\xd9"


def report(name, ok, detail=""):
    if not ok:
        FAILED.append(name)
    print(("OK " if ok else "FAIL ") + name + (" | " + detail if detail else ""))


def check_db():
    import engine
    for junk in (DB, DB + "-wal", DB + "-shm"):
        if os.path.isfile(junk):
            os.remove(junk)
    con = engine.connect(db=DB)
    try:
        jm = con.execute("PRAGMA journal_mode").fetchone()[0]
        bt = con.execute("PRAGMA busy_timeout").fetchone()[0]
        tables_all = sorted(r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"))
        tables = [t for t in tables_all if not t.startswith("plm_search")]
        idx = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'ix_%'")]
        ok = (jm == "wal" and bt == 5000 and len(tables) == 36
              and "media" in tables and "plm_analog_sig" in tables and len(idx) > 20)
        report("1. БД: fresh temp-база (wal + busy_timeout + 36 таблицы + индексы ix_ + plm_analog_sig)", ok,
               "journal=%s busy=%d tables=%d ix=%d" % (jm, bt, len(tables), len(idx)))
    finally:
        try:
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except Exception as exc:                    # noqa: BLE001
            print("WARN %s | wal_checkpoint(TRUNCATE): %s: %s" % (check_db.label, type(exc).__name__, exc))
        con.close()


def check_backfill():
    global MEDIA_ID
    import plm_database

    fake_path = os.path.join(BASE, "smoke_fake_part.prt.1")
    with open(fake_path, "wb") as f:
        f.write(FAKE_BLOB)

    con = sqlite3.connect(DB)
    con.execute("PRAGMA busy_timeout=5000")
    con.execute("INSERT INTO snapshots(path, model, file_ext) VALUES (?,?,?)",
                (fake_path, "SMOKE_FAKE", "prt"))
    con.commit()
    cols = "path, model, file_ext, size, designation, rev"
    before = con.execute("SELECT %s FROM snapshots WHERE path=?" % cols, (fake_path,)).fetchone()
    con.close()

    c1 = plm_database.backfill_media(DB)
    con = sqlite3.connect(DB)
    con.execute("PRAGMA busy_timeout=5000")
    rows = con.execute("SELECT id, path, model, preview_fmt, preview_blob FROM media").fetchall()
    after = con.execute("SELECT %s FROM snapshots WHERE path=?" % cols, (fake_path,)).fetchone()

    one = len(rows) == 1 and rows[0][3] == "jpg" and bytes(rows[0][4]) == FAKE_BLOB
    if one:
        MEDIA_ID = rows[0][0]
    snap_ok = after == before
    c2 = plm_database.backfill_media(DB)
    idem = c2["written"] == 0 and len(con.execute("SELECT id FROM media").fetchall()) == 1
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    con.close()

    ok = one and snap_ok and idem
    report(check_backfill.label, ok, "written1=%d fmt=%s blob=%dбайт snap=%s written2=%d" % (
               c1["written"], rows[0][3] if rows else "-", len(FAKE_BLOB),
               "same" if snap_ok else "changed", c2["written"]))


def check_http():
    from http.server import ThreadingHTTPServer
    import plm_http

    plm_http._db_dir = lambda: BASE
    srv = ThreadingHTTPServer(("127.0.0.1", 0), plm_http.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        try:
            r = urllib.request.urlopen("http://127.0.0.1:%d/preview/%s" % (port, MEDIA_ID), timeout=10)
            code, ctype, body = r.status, r.headers.get("Content-Type", ""), r.read()
        except urllib.error.HTTPError as e:
            code, ctype, body = e.code, e.headers.get("Content-Type", ""), e.read()
        ok200 = code == 200 and ctype == "image/jpeg" and body == FAKE_BLOB
        try:
            r2 = urllib.request.urlopen("http://127.0.0.1:%d/bad" % port, timeout=10)
            code2 = r2.status
        except urllib.error.HTTPError as e:
            code2 = e.code
        ok404 = code2 == 404
        note = "port=%d code=%d ctype=%s len=%d bad=%d" % (port, code, ctype, len(body), code2)
        if not ok200:
            try:
                row = plm_http._blob_row(MEDIA_ID)
                note += " | _blob_row: %s" % ("строка есть" if row else "строки нет")
            except Exception as exc:
                note += " | _blob_row: %s: %s" % (type(exc).__name__, exc)
                if "open database file" in str(exc):
                    note += " (uri=True не передан)"
        report(check_http.label, ok200 and ok404, note)
    finally:
        srv.shutdown()
        srv.server_close()


def check_page():
    import engine
    import plm_settings
    import plm_graph

    engine.active_db = lambda: DB
    plm_graph._out_dir = lambda: BASE
    plm_settings.load_settings_file = lambda path=None: {}

    con = sqlite3.connect(DB)
    con.execute("PRAGMA busy_timeout=5000")
    con.execute("INSERT INTO snapshots(path, model, file_ext, designation) VALUES (?,?,?,?)",
                (os.path.join(BASE, "smoke_fake_esc.prt.1"), "SMOKE_ESC", "prt", "A</script>B"))
    con.execute("INSERT INTO links(parent, child, qty, source) VALUES (?,?,?,?)",
                ("SMOKE_ESC", "SMOKE_FAKE", 1, "smoke"))
    con.commit()
    con.close()

    nodes, edges = plm_graph.collect_from_db(media_dir=None)
    if not nodes:
        report("4. HTML-витрина: фильтры fm/fd/fr/fdate + «показано N из M» + экранирование </script",
               False, "узлов нет")
        return
    page = plm_graph.build_html(nodes, edges, None)
    template = plm_graph.load_page_template()

    filters = all(('id="%s"' % f) in page for f in ("fm", "fd", "fr", "fdate"))
    shown = "показано " in page and " из " in page
    escaped = "A<\\/script>B" in page
    no_raw = page.count("</script") == template.count("</script")

    ok = filters and shown and escaped and no_raw
    report("4. HTML-витрина: фильтры fm/fd/fr/fdate + «показано N из M» + экранирование </script",
           ok, "фильтры=%s показано=%s escaped=%s raw_in_data=%d" % (
               filters, shown, escaped, page.count("</script") - template.count("</script")))


def check_contract():
    import tool_contract

    res = tool_contract.problems(HERE)
    errs = res[0] if isinstance(res, tuple) else res
    ok_contract = (errs == [])

    tj = json.loads(open(os.path.join(HERE, "tool.json"), encoding="utf-8").read())
    code = open(os.path.join(HERE, "plm_reader.py"), encoding="utf-8").read()
    app = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', code, re.M)
    appv = app.group(1) if app else "?"
    cli_ok = "--backfill" in (tj.get("cli") or [])
    code_ok = "--backfill" in code
    ver_ok = tj.get("version") == appv

    ok = ok_contract and cli_ok and code_ok and ver_ok
    report("5. Контракт: problems(plm_reader) без ошибок + cli --backfill + version == APP_VERSION",
           ok, "errors=%s cli=%s code=%s tool.json=%s APP_VERSION=%s" % (
               errs, cli_ok, code_ok, tj.get("version"), appv))


def check_migrate_versions():
    import shutil
    import engine
    import plm_database

    mbase = os.path.join(BASE, "migv")
    if os.path.isdir(mbase):
        shutil.rmtree(mbase, ignore_errors=True)
    os.makedirs(os.path.join(mbase, "media"))
    db = os.path.join(mbase, "plm_reader.db")

    con = engine.connect(db=db)
    con.execute("DROP TABLE IF EXISTS media")
    try:
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception as exc:                        # noqa: BLE001
        print("WARN %s | wal_checkpoint(TRUNCATE): %s: %s" % (check_migrate_versions.label, type(exc).__name__, exc))
    con.close()
    plm_database.set_schema_version(3, db)

    jpg = b"\xff\xd8\xff" + b"MIGV-OK" + b"\xff\xd9"
    pA = os.path.join(mbase, "a.prt.1")
    pB = os.path.join(mbase, "b.prt.1")
    with open(pA, "wb") as f:
        f.write(jpg)
    with open(pB, "wb") as f:
        f.write(b"NO-IMAGE-DATA")
    with open(os.path.join(mbase, "media", "a.jpg"), "wb") as f:
        f.write(jpg)
    with open(os.path.join(mbase, "media", "b.jpg"), "wb") as f:
        f.write(b"NOT-AN-IMAGE")
    with open(os.path.join(mbase, "media_cache.json"), "w", encoding="utf-8") as f:
        json.dump({pA: ["a.jpg"], pB: ["b.jpg"]}, f)

    con = sqlite3.connect(db)
    con.execute("PRAGMA busy_timeout=5000")
    con.execute("INSERT INTO snapshots(path, model, file_ext) VALUES (?,?,?)", (pA, "A", "prt"))
    con.execute("INSERT INTO snapshots(path, model, file_ext) VALUES (?,?,?)", (pB, "B", "prt"))
    con.commit()
    con.close()

    plm_database.auto_maintain(db)

    con = sqlite3.connect(db)
    con.execute("PRAGMA busy_timeout=5000")
    r = con.execute("SELECT v FROM meta WHERE k='schema_version'").fetchone()
    sv = int(r[0]) if r and str(r[0]).isdigit() else None
    has_media = bool(con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='media'").fetchone())
    ra = con.execute("SELECT LENGTH(preview_blob) FROM media WHERE path=?", (pA,)).fetchone()
    rb = con.execute("SELECT COUNT(*) FROM media WHERE path=?", (pB,)).fetchone()[0]
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    con.close()

    a_moved = not os.path.isfile(os.path.join(mbase, "media", "a.jpg"))
    b_kept = os.path.isfile(os.path.join(mbase, "media", "b.jpg"))
    urn_ok = os.path.isdir(os.path.join(mbase, "urn_legacy_previews"))
    ok = (sv == plm_database.SCHEMA_VERSION and has_media and bool(ra) and ra[0] > 0
          and rb == 0 and a_moved and b_kept and urn_ok)
    report(check_migrate_versions.label, ok,
           "schema=%s media=%s A_blob=%s B_rows=%s A→урна=%s B_цел=%s v3→v%d=%s" % (
               sv, has_media, (ra[0] if ra else None), rb, a_moved, b_kept,
               plm_database.SCHEMA_VERSION,
               "ok" if (sv == plm_database.SCHEMA_VERSION and has_media) else "FAIL"))


def check_bridges():
    cur_dir = os.path.dirname(os.path.abspath(__file__))
    # 1) CLI: модуль запускается как самостоятельная команда
    try:
        cp = subprocess.run(
            [sys.executable, "-X", "utf8", os.path.join(cur_dir, "plm_db_worker.py"),
             "diagnose", "--db", DB],
            capture_output=True, timeout=90,
            creationflags=(0x08000000 if os.name == "nt" else 0))
        cli_ok = cp.returncode == 0 and (b"diagnose" in cp.stdout or b"media" in cp.stdout)
    except Exception:
        cli_ok = False
    # 2) Файловый API: обе ручки зарегистрированы
    try:
        import plm_api_adapter
        api = plm_api_adapter.build_api(base_dir=cur_dir)
        cmds = set(c["cmd"] for c in api.schema())
        api_ok = ("db_worker_diagnose" in cmds) and ("db_worker_run" in cmds)
    except Exception:
        api_ok = False
    # 3) UI: кнопки блока «Превью (BLOB)» есть в окне БД
    try:
        import plm_db_admin_win
        cls = plm_db_admin_win._DBAdminWindow
        ui_ok = all(hasattr(cls, m) for m in
                    ("act_pv_diag", "act_pv_cache", "act_pv_cad", "act_pv_gc"))
    except Exception:
        ui_ok = False
    # 4) HTTP: GET diagnose + POST run (без записи, apply=false)
    from http.server import ThreadingHTTPServer
    import plm_http
    plm_http._db_dir = lambda: BASE
    srv = ThreadingHTTPServer(("127.0.0.1", 0), plm_http.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    http_ok = False
    note = ""
    try:
        r = urllib.request.urlopen(
            "http://127.0.0.1:%d/api/db_worker/diagnose" % port, timeout=15)
        d = json.loads(r.read().decode("utf-8"))
        get_ok = (r.status == 200 and bool(d.get("ok")))
        body = json.dumps({"apply": False, "phases": "A1", "batch": 3}).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:%d/api/db_worker/run" % port, data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        r2 = urllib.request.urlopen(req, timeout=90)
        d2 = json.loads(r2.read().decode("utf-8"))
        post_ok = (r2.status == 200 and bool(d2.get("ok")) and d2.get("apply") is False)
        http_ok = bool(get_ok and post_ok)
        note = "get=%s post=%s" % (get_ok, post_ok)
    except Exception as exc:                      # noqa: BLE001
        note = type(exc).__name__
    finally:
        srv.shutdown()
        srv.server_close()
    ok = cli_ok and api_ok and ui_ok and http_ok
    report(check_bridges.label, ok,
           "CLI=%s API=%s UI=%s HTTP=%s %s" % (cli_ok, api_ok, ui_ok, http_ok, note))


check_db.label = "1. БД: fresh temp-база (wal + busy_timeout + 36 таблицы + индексы ix_ + plm_analog_sig)"
check_backfill.label = "2. backfill_media: 1 строка media (jpg-BLOB) · snapshots не тронута · идемпотентность"
check_http.label = "3. HTTP: /preview/<id> 200 image/jpeg байты · /bad 404"
check_page.label = "4. HTML-витрина: фильтры fm/fd/fr/fdate + «показано N из M» + экранирование </script"
check_contract.label = "5. Контракт: problems(plm_reader) без ошибок + cli --backfill + version == APP_VERSION"
check_migrate_versions.label = ("6. Многоверсионная миграция: база v3 + кэш → auto_maintain → v9, "
                                "media создана, BLOB записан, отработанное в урну, неверифицированное цело")
check_bridges.label = ("7. Мосты plm_db_worker: CLI + файловый API + UI + HTTP "
                       "(/api/db_worker/diagnose|run)")


def check_geo():
    """8. A2 (V237): sim_geo/sim_hash + blended-формула + наполнение FTS (только %TEMP%)."""
    import engine
    import geo_similarity_worker as GW
    gbase = os.path.join(BASE, "geo_a2")
    os.makedirs(gbase, exist_ok=True)
    gdb = os.path.join(gbase, "plm_reader.db")
    for junk in (gdb, gdb + "-wal", gdb + "-shm"):
        if os.path.isfile(junk):
            os.remove(junk)
    con = engine.connect(db=gdb)
    import plm_database as DBm
    DBm.set_schema_version(8, gdb)          # как живая база ДО A2: воркер сам поднимает V8→V9
    cur = con.cursor()
    for m in ("AAA", "BBB"):
        cur.execute("INSERT INTO snapshots(path,model,designation) VALUES (?,?,?)",
                    ("/g/%s.prt" % m, m, "ДЕТ-%s" % m))
        cur.execute("INSERT INTO features(path,model,typename) VALUES (?,?,?)",
                    ("/g/%s.prt" % m, m, "EXTRUDE"))
    cur.execute("INSERT INTO dim_all(path,model,nominal) VALUES (?,?,?)", ("/g/a.prt", "AAA", 10.0))
    cur.execute("INSERT INTO dim_all(path,model,nominal) VALUES (?,?,?)", ("/g/b.prt", "BBB", 30.0))
    cur.execute('INSERT INTO graph_edges("from","to",dir,origin) VALUES (?,?,?,?)',
                ("AAA", "BBB", "up", "built"))
    cur.execute("INSERT INTO params(path,model,name,value) VALUES (?,?,?,?)",
                ("/g/a.prt", "AAA", "COLOR", "RED"))
    con.commit()
    r = GW.run(gdb, batch=2)
    cols = [c[1] for c in con.execute("PRAGMA table_info(plm_analog_sig)")]
    top = GW.top_similar("aaa", 5, gdb)
    st = GW.status(gdb)
    fp = {"text": ["A"], "geo": {5: 1}, "topo": ["B"]}
    self_pct, _ = GW.blend(fp, fp)
    same_text = GW.blend(fp, {"text": ["A"], "geo": {}, "topo": ["C"]})[0]
    ok = (r.get("ok") and "sim_geo" in cols and "sim_hash" in cols
          and r.get("written") == 2 and r.get("geo_models") == 2 and r.get("topo_models") == 2
          and r.get("fts_added") == 2 and st["counts"]["fts_rows"] == 2
          and top.get("ok") and top.get("results") and top["results"][0]["model"] == "BBB"
          and abs(top["results"][0]["pct"] - 50.0) < 0.05
          and abs(top["results"][0]["text"] - 100.0) < 0.05
          and abs(self_pct - 100.0) < 0.05
          and abs(same_text - 50.0) < 0.05)
    report(check_geo.label, ok,
           "cols=%s written=%s geo=%s topo=%s fts=%s top1=%s pct=%s weights=%s" % (
               ",".join(cols), r.get("written"), r.get("geo_models"), r.get("topo_models"),
               st["counts"]["fts_rows"], (top.get("results") or [{}])[0].get("model"),
               (top.get("results") or [{}])[0].get("pct"), GW.WEIGHTS))
    con.close()


check_geo.label = ("8. A2 (V237): sim_geo/sim_hash + blended (0.5/0.3/0.2) + FTS наполнена, "
                   "только %TEMP%, без Z:")


def check_imports():
    """9. V271: импорт КАЖДОГО .py из манифеста (ловит мёртвые статические алиасы, как V269)."""
    import importlib
    import shutil
    vj = os.path.join(HERE, "version.json")
    with open(vj, "r", encoding="utf-8-sig") as fh:
        man = json.load(fh)
    pys = [x for x in (man.get("files") or {})
           if x.endswith(".py") and "/" not in x and x != "__init__.py"]
    old = {k: os.environ.get(k) for k in ("PLM_SANDBOX", "PLM_SETTINGS")}
    os.environ["PLM_SANDBOX"] = "1"
    src = os.path.join(HERE, "settings", "settings.json")
    if os.path.isfile(src):
        setting_copy = os.path.join(BASE, "import_settings.json")
        shutil.copy2(src, setting_copy)
        os.environ["PLM_SETTINGS"] = setting_copy
    bad = []
    try:
        for name in pys:
            mod = name[:-3]
            if mod == "smoke_plm_reader":
                continue
            try:
                importlib.import_module(mod)
            except Exception as exc:   # noqa: BLE001 — цель: собрать ВСЕ сбои импорта
                bad.append("%s: %s" % (mod, exc))
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    report(check_imports.label, not bad,
           "модулей=%d, ошибок=%d%s" % (len(pys), len(bad),
                                        ("; " + " | ".join(bad[:5])) if bad else ""))


check_imports.label = ("9. Импорт всех .py из манифеста (importlib в песочнице, без GUI)")


def main():
    for fn in (check_db, check_backfill, check_http, check_page, check_contract,
               check_migrate_versions, check_bridges, check_geo, check_imports):
        try:
            fn()
        except Exception as exc:
            report(getattr(fn, "label", fn.__name__), False, "исключение: %s" % exc)
    if FAILED:
        print("SMOKE FAIL (%d): %s" % (len(FAILED), "; ".join(FAILED)))
        return 1
    print("SMOKE OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
