# -*- coding: utf-8 -*-
r"""geo_similarity_worker.py — V237 (Этап A2): геометрия + топология + наполнение FTS.

Считает ПО БАЗЕ (файлы Creo НЕ читает) отпечаток каждой модели:
  текст     = множество `typename` из `features` (ядро Jaccard);
  гео       = гистограмма `dim_all` по бакетам 1 мм (косинус);
  топология = соседи модели по `graph_edges` (фолбэк — `links`).
Пишет в `plm_analog_sig`: `sim_geo` (JSON отпечатка) и `sim_hash`, и наполняет FTS
`plm_search` (= `plm_search_content`) — по строке на модель, текст из `params`.

Blended-формула этапа A2 (консилиум 14.12.2026): 0.5·текст + 0.3·гео + 0.2·топология.

Канон воркера — как `analog_index_worker.py`: состояние `<папка_базы>\.geo_worker.json`,
порции (`batch`), commit на порцию, безопасная остановка (`.geo_worker.stop`),
инкрементность по `sim_hash`, база на `Z:`/UNC не обслуживается. Пишет ТОЛЬКО V237-колонки
и FTS; файлы Creo и шару не трогает.
"""
import hashlib
import json
import os
import sqlite3
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.dirname(HERE)
for _p in (AGENT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                    # noqa: BLE001
    pass

WEIGHTS = {"text": 0.50, "geo": 0.30, "topo": 0.20}
BUCKET_MM = 1.0
STATE_FILE = ".geo_worker.json"
STOP_FILE = ".geo_worker.stop"
FTS = "plm_search"

DDL = (
    "CREATE TABLE IF NOT EXISTS plm_analog_sig ("
    "model TEXT PRIMARY KEY, n_feat INTEGER, n_dim INTEGER, n_mat INTEGER, n_link INTEGER, "
    "mass_avg REAL, feat_json TEXT, dim_json TEXT, mat_json TEXT, link_json TEXT, "
    "sig_hash TEXT, built_ts TEXT, sim_geo TEXT, sim_hash TEXT)",
    "CREATE INDEX IF NOT EXISTS ix_analog_sig_sim ON plm_analog_sig(sim_hash)",
    "CREATE VIRTUAL TABLE IF NOT EXISTS plm_search USING fts5("
    "model, designation, name, material, path, params, tokenize='unicode61')",
)


def _active_db(db_path=None):
    if db_path:
        return db_path
    try:
        import engine as _e
        return _e.active_db()
    except Exception:                                # noqa: BLE001
        return None


def _db_dir(db_path):
    return os.path.dirname(os.path.abspath(db_path))


def _state_path(db_path):
    return os.path.join(_db_dir(db_path), STATE_FILE)


def _stop_path(db_path):
    return os.path.join(_db_dir(db_path), STOP_FILE)


def _network_db(db_path):
    import engine as _e                      # дом правила флага (engine.network_blocked)
    return _e.network_blocked(db_path)


def _load_state(db_path):
    try:
        with open(_state_path(db_path), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:                                # noqa: BLE001
        return {}


def _save_state(db_path, data):
    try:
        with open(_state_path(db_path), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except OSError:
        pass


def _home(layer, level, event, msg="", **fields):
    try:
        import home_log as h
        h.emit(layer, level, "geo_similarity", event, msg, **fields)
    except ImportError:
        pass
    except Exception:                                # noqa: BLE001
        pass
    try:
        # V242: сквозной журнал по подслоям (подслой worker)
        import plm_logger as _LOG
        _LOG.emit("worker", level, event, int(fields.get("ms") or 0), level != "ERROR", msg)
    except Exception:                                # noqa: BLE001
        pass


def _connect(db_path):
    con = sqlite3.connect(db_path, timeout=30)
    cur = con.cursor()
    for sql in DDL:
        try:
            cur.execute(sql)
        except sqlite3.Error:
            pass
    con.commit()
    return con


def _canon(s):
    try:
        import creo_read as CR
        return CR.canon_model(s)
    except Exception:                                # noqa: BLE001
        return str(s or "").strip().upper()


def _models(con):
    out, seen = [], set()
    for r in con.execute(
            "SELECT DISTINCT model FROM snapshots WHERE model IS NOT NULL AND model<>'' ORDER BY model"):
        c = _canon(r[0])
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _text_set(con, model):
    return sorted({r[0] for r in con.execute(
        "SELECT DISTINCT typename FROM features WHERE model=? AND typename IS NOT NULL",
        (model,)) if r[0]})


def _geo_hist(con, model):
    """Гистограмма номиналов `dim_all` по бакетам BUCKET_MM (не множество — именно форма)."""
    hist = {}
    for r in con.execute("SELECT nominal FROM dim_all WHERE model=? AND nominal IS NOT NULL", (model,)):
        try:
            v = float(r[0])
        except (TypeError, ValueError):
            continue
        b = int(round(v / BUCKET_MM))
        hist[b] = hist.get(b, 0) + 1
    return hist


def _topo_set(con, model):
    nb = set()
    try:
        for r in con.execute(
                "SELECT DISTINCT other FROM ("
                "SELECT \"to\" AS other FROM graph_edges WHERE \"from\"=? "
                "UNION SELECT \"from\" AS other FROM graph_edges WHERE \"to\"=?)", (model, model)):
            if r[0]:
                nb.add(r[0])
    except sqlite3.Error:
        pass
    if not nb:
        for r in con.execute("SELECT DISTINCT child FROM links WHERE parent=?", (model,)):
            if r[0]:
                nb.add(r[0])
        for r in con.execute("SELECT DISTINCT parent FROM links WHERE child=?", (model,)):
            if r[0]:
                nb.add(r[0])
    return sorted(nb)


def _fingerprint(con, model):
    fp = {"text": _text_set(con, model), "geo": _geo_hist(con, model),
          "topo": _topo_set(con, model)}
    payload = json.dumps(fp, sort_keys=True, ensure_ascii=False)
    return fp, hashlib.sha256(payload.encode("utf-8")).hexdigest()


def jaccard(a, b):
    A, B = set(a), set(b)
    if not A or not B:
        return 0.0
    return len(A & B) / float(len(A | B))


def cosine_hist(a, b):
    if not a or not b:
        return 0.0
    keys = set(a) | set(b)
    num = sum(a.get(k, 0) * b.get(k, 0) for k in keys)
    na = sum(v * v for v in a.values())
    nb = sum(v * v for v in b.values())
    if na <= 0 or nb <= 0:
        return 0.0
    return num / float((na ** 0.5) * (nb ** 0.5))


def blend(fp_a, fp_b):
    """blended-формула A2: 0.5·текст + 0.3·гео + 0.2·топология. Возвращает (pct, parts)."""
    p = {"text": jaccard(fp_a.get("text") or [], fp_b.get("text") or []),
         "geo": cosine_hist(fp_a.get("geo") or {}, fp_b.get("geo") or {}),
         "topo": jaccard(fp_a.get("topo") or [], fp_b.get("topo") or [])}
    score = sum(WEIGHTS[k] * p[k] for k in WEIGHTS)
    return round(score * 100, 1), p


def _fts_row(con, model):
    snap = con.execute(
        "SELECT designation, name, material, path FROM snapshots WHERE model=? ORDER BY rowid DESC",
        (model,)).fetchone()
    ptxt = " ".join("%s=%s" % (r[0], r[1]) for r in con.execute(
        "SELECT name, value FROM params WHERE model=? ORDER BY name LIMIT 300", (model,)))
    d, n, m, path = (snap[0], snap[1], snap[2], snap[3]) if snap else ("", "", "", "")
    return model, d or "", n or "", m or "", path or "", ptxt


def _fts_has(con, model):
    """Есть ли строка этой модели в FTS. Основной путь — точное равенство по shadow-таблице
    `plm_search_content(id, c0..c5)`, где `c0` = колонка `model` (замер 14.12.2026).
    MATCH — только если shadow-таблица недоступна (иначе он даёт ложные попадания по токенам)."""
    try:
        return con.execute("SELECT id FROM plm_search_content WHERE c0=?", (model,)).fetchone()
    except sqlite3.Error:
        try:
            q = 'model:"%s"' % str(model).replace('"', "")
            return con.execute("SELECT rowid FROM plm_search WHERE plm_search MATCH ?", (q,)).fetchone()
        except sqlite3.Error:
            return None


def run(db_path=None, batch=400, rebuild=False, fill_fts=True, progress_cb=None, stop_cb=None):
    """Заполнить `sim_geo`/`sim_hash` и FTS. Возвращает dict со счётчиками."""
    p = _active_db(db_path)
    if not p or not os.path.isfile(p):
        return {"ok": False, "error": "база не найдена", "db": p}
    if _network_db(p):
        return {"ok": False, "error": "гео-индексатор работает только с локальной базой (Z: не трогаем)",
                "db": p}
    state = _load_state(p)
    if state.get("running"):
        return {"ok": False, "error": "гео-индексатор уже идёт", "db": p, "state": state}
    try:
        import plm_database as _db
        v0, v1 = _db.migrate(p, quiet=True)
        if v0 is None:
            return {"ok": False, "error": "миграция схемы не выполнена", "db": p}
        if v1 < 9:
            return {"ok": False, "error": "схема не доведена до V9 (%s -> %s)" % (v0, v1), "db": p}
    except Exception as exc:                         # noqa: BLE001
        return {"ok": False, "error": "миграция: %s" % exc, "db": p}

    con = _connect(p)
    c = {"db": p, "batch": int(batch), "rebuild": bool(rebuild),
         "models": 0, "written": 0, "updated": 0, "skipped": 0,
         "geo_models": 0, "topo_models": 0, "text_models": 0,
         "fts_added": 0, "fts_skipped": 0, "errors": 0,
         "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    if rebuild:
        cur0 = con.cursor()
        try:
            cur0.execute("UPDATE plm_analog_sig SET sim_geo=NULL, sim_hash=NULL")
            cur0.execute("DELETE FROM plm_search")
            con.commit()
        except sqlite3.Error:
            c["errors"] += 1
    state.update({"running": True, "cursor": 0, "total": 0})
    _save_state(p, state)
    stopped = False
    try:
        models = _models(con)
        total = len(models)
        state["total"] = total
        cur = con.cursor()
        for i, m in enumerate(models):
            if stop_cb and stop_cb():
                stopped = True
                break
            if os.path.isfile(_stop_path(p)):
                stopped = True
                break
            try:
                fp, h = _fingerprint(con, m)
            except sqlite3.Error:
                c["errors"] += 1
                continue
            if fp["geo"]:
                c["geo_models"] += 1
            if fp["topo"]:
                c["topo_models"] += 1
            if fp["text"]:
                c["text_models"] += 1
            row = cur.execute("SELECT sim_hash FROM plm_analog_sig WHERE model=?", (m,)).fetchone()
            if row and row[0] == h:
                c["skipped"] += 1
            else:
                if row is None:
                    cur.execute("INSERT INTO plm_analog_sig(model,sim_geo,sim_hash) VALUES (?,?,?)",
                                (m, json.dumps(fp, sort_keys=True, ensure_ascii=False), h))
                    c["written"] += 1
                else:
                    cur.execute("UPDATE plm_analog_sig SET sim_geo=?, sim_hash=? WHERE model=?",
                                (json.dumps(fp, sort_keys=True, ensure_ascii=False), h, m))
                    c["updated"] += 1
            if fill_fts:
                try:
                    got = _fts_has(con, m)
                    if got:
                        c["fts_skipped"] += 1
                    else:
                        cur.execute("INSERT INTO %s(model,designation,name,material,path,params) "
                                    "VALUES (?,?,?,?,?,?)" % FTS, _fts_row(con, m))
                        c["fts_added"] += 1
                except sqlite3.Error:
                    c["errors"] += 1
            c["models"] += 1
            state["cursor"] = c["models"]
            if c["models"] % int(batch) == 0:
                con.commit()
                _save_state(p, state)
                if progress_cb:
                    progress_cb(c["models"], total, c["written"] + c["updated"], c["skipped"])
        con.commit()
    finally:
        con.close()
        try:
            os.remove(_stop_path(p))
        except OSError:
            pass
        state = _load_state(p)
        state["running"] = False
        state["cursor"] = c["models"]
        state["stopped"] = bool(stopped)
        state["last_run"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        state["last_summary"] = {k: c[k] for k in
                                 ("models", "written", "updated", "skipped", "geo_models",
                                  "topo_models", "text_models", "fts_added", "fts_skipped", "errors")}
        _save_state(p, state)
    c["stopped"] = bool(stopped)
    c["elapsed_s"] = round(time.time() - time.mktime(time.strptime(c["started"], "%Y-%m-%dT%H:%M:%S")), 1)
    c["ok"] = True
    _home("PLM", "ACTION", "geo_similarity_done",
          "models=%d written=%d updated=%d skipped=%d fts_added=%d stopped=%s"
          % (c["models"], c["written"], c["updated"], c["skipped"], c["fts_added"], stopped), db=p)
    return c


def _fp_of(con, model):
    row = con.execute("SELECT sim_geo FROM plm_analog_sig WHERE model=?", (model,)).fetchone()
    if not row or not row[0]:
        return None
    try:
        return json.loads(row[0])
    except (TypeError, ValueError):
        return None


def top_similar(model, top=10, db_path=None):
    """blended-топ по готовым отпечаткам `sim_geo` (текст 0.5 / гео 0.3 / топология 0.2)."""
    p = _active_db(db_path)
    if not p or not os.path.isfile(p):
        return {"ok": False, "error": "база не найдена", "db": p}
    canon = _canon(model)
    con = sqlite3.connect("file:" + p.replace("\\", "/") + "?mode=ro", uri=True, timeout=8)
    try:
        base = _fp_of(con, canon)
        if base is None:
            return {"ok": False, "error": "отпечатка sim_geo нет: %s" % canon, "db": p}
        out = []
        for r in con.execute("SELECT model, sim_geo FROM plm_analog_sig WHERE model<>? AND sim_geo IS NOT NULL",
                             (canon,)):
            fp = json.loads(r[1])
            pct, parts = blend(base, fp)
            if pct > 0:
                out.append({"model": r[0], "pct": pct,
                            "text": round(parts["text"] * 100, 1),
                            "geo": round(parts["geo"] * 100, 1),
                            "topo": round(parts["topo"] * 100, 1)})
        out.sort(key=lambda x: -x["pct"])
        return {"ok": True, "model": canon, "top": int(top), "source": "sim_geo",
                "weights": WEIGHTS, "results": out[:int(top)]}
    finally:
        con.close()


def status(db_path=None):
    p = _active_db(db_path)
    if not p or not os.path.isfile(p):
        return {"ok": False, "error": "база не найдена", "db": p}
    out = {"ok": True, "db": p, "state": _load_state(p), "counts": {}}
    try:
        con = sqlite3.connect("file:" + p.replace("\\", "/") + "?mode=ro", uri=True, timeout=8)
        cur = con.cursor()
        out["counts"]["models_total"] = cur.execute(
            "SELECT COUNT(DISTINCT model) FROM snapshots WHERE model IS NOT NULL AND model<>''").fetchone()[0]
        out["counts"]["geo_rows"] = cur.execute(
            "SELECT COUNT(*) FROM plm_analog_sig WHERE sim_geo IS NOT NULL").fetchone()[0]
        out["counts"]["geo_models"] = cur.execute(
            "SELECT COUNT(*) FROM plm_analog_sig WHERE json_extract(sim_geo,'$.geo') IS NOT NULL AND "
            "LENGTH(json_extract(sim_geo,'$.geo')) > 2").fetchone()[0]
        out["counts"]["topo_models"] = cur.execute(
            "SELECT COUNT(*) FROM plm_analog_sig WHERE json_extract(sim_geo,'$.topo') IS NOT NULL AND "
            "LENGTH(json_extract(sim_geo,'$.topo')) > 2").fetchone()[0]
        out["counts"]["fts_rows"] = cur.execute("SELECT COUNT(*) FROM plm_search_content").fetchone()[0]
        con.close()
    except Exception as exc:                         # noqa: BLE001
        out["counts_error"] = str(exc)
    return out


def request_stop(db_path=None):
    p = _active_db(db_path)
    if not p or not os.path.isfile(p):
        return {"ok": False, "error": "база не найдена", "db": p}
    try:
        with open(_stop_path(p), "w", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%dT%H:%M:%S"))
    except OSError as exc:
        return {"ok": False, "error": str(exc), "db": p}
    return {"ok": True, "msg": "остановка запрошена (сработает на границе модели)", "db": p}


def _print_status(o):
    print("=" * 68)
    print("ГЕО/ТОПО-ИНДЕКС (V237, blended 0.5/0.3/0.2)")
    print("=" * 68)
    print("  база:", o.get("db"))
    print("  counts:", json.dumps(o.get("counts"), ensure_ascii=False))
    print("  state:", json.dumps(o.get("state"), ensure_ascii=False))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--help" in argv or not argv:
        print("geo_similarity_worker.py (V237, Этап A2)")
        print("  --status [--db ПУТЬ]        состояние и счётчики (read)")
        print("  --run [--db ПУТЬ] [--batch N] [--rebuild] [--no-fts]   заполнить sim_geo и FTS")
        print("  --top МОДЕЛЬ [--topn N]     blended-топ по готовым отпечаткам")
        print("  --stop                      запросить остановку (на границе модели)")
        return 0
    db = None
    if "--db" in argv:
        db = argv[argv.index("--db") + 1]
    if "--status" in argv:
        _print_status(status(db))
        return 0
    if "--stop" in argv:
        print(json.dumps(request_stop(db), ensure_ascii=False))
        return 0
    if "--top" in argv:
        i = argv.index("--top")
        n = int(argv[argv.index("--topn") + 1]) if "--topn" in argv else 10
        print(json.dumps(top_similar(argv[i + 1], n, db), ensure_ascii=False))
        return 0
    if "--run" in argv:
        r = run(db, batch=max(1, min(int(argv[argv.index("--batch") + 1]) if "--batch" in argv else 400, 5000)),
                rebuild="--rebuild" in argv, fill_fts="--no-fts" not in argv)
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r.get("ok") else 1
    print("непонятная команда — см. --help")
    return 1


if __name__ == "__main__":
    sys.exit(main())
