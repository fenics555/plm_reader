# -*- coding: utf-8 -*-
r"""analog_index_worker.py — фоновый индексатор структурных подписей аналогов (V235).

Считает ПО БАЗЕ (файлы Creo НЕ читает) каноническую подпись каждой модели для Контур 1:
  features(typename) · dim_all(nominal, округление 3) · mass_props(AVG) · materials(name) · links(соседи)
и кладёт её в `plm_analog_sig` (по строке на модель) + перевёрнутый индекс `plm_analog_sig_terms`.

V240 (Этап 1, план `D:\AI\ЭСТАФЕТЫ\PLAN_ANALOGS_GEOMETRY_V2.md`): там же пишутся `geo_sig`
(профиль габаритов: реальные номиналы `dim_all` без шума 0.0/360.0, ratio max/min, кластер
размера, гистограмма бакетов 1 мм) и `topo_sig` (входимость, исходная степень, виды рёбер,
соседи `graph_edges` без мусорных имён) + `gt_hash` для инкрементности. Эти три колонки
пишутся ТОЛЬКО `UPDATE`, чтобы `INSERT OR REPLACE` не затирал `sim_geo`/`sim_hash` (V237).

Канон воркера — как `plm_db_worker.py`: состояние `<папка_базы>\.analog_worker.json`, порции
(`batch`), commit на порцию, прогресс, безопасная остановка (`stop_cb` или файл
`.analog_worker.stop`), инкрементность по `sig_hash` (`--rebuild` — пересчитать всё).
Миграция схемы V8 — по канону `plm_database.migrate()` (бэкап в `db\backup\`).
Пишет ТОЛЬКО таблицы V235/V240 (свои колонки); база на `Z:`/UNC не обслуживается.
"""
import hashlib
import json
import math
import os
import re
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

KINDS = ("feat", "dim", "mat", "link")
# 🔴 V240 (Этап 1): шум `dim_all` по замеру 15.12.2026 (mode=ro, счётчик): 26 593 строк —
# nominal = 0.0 → 11 455 строк, nominal = 360.0 → 10 607 строк. В профиль формы они НЕ входят.
NOISE_DIM = {0.0, 360.0}
BUCKET_MM = 1.0
ALNUM = re.compile(r"[A-Za-z0-9\u0400-\u04FF]")   # имя узла без букв/цифр = мусор (замер: 4 891 рёбер)
STATE_FILE = ".analog_worker.json"
STOP_FILE = ".analog_worker.stop"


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
        h.emit(layer, level, "analog_index", event, msg, **fields)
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


# ── схема V235 (для изолированных проб: тот же DDL, что в plm_schema) ──────────
DDL = (
    "CREATE TABLE IF NOT EXISTS plm_analog_sig ("
    "model TEXT PRIMARY KEY, n_feat INTEGER, n_dim INTEGER, n_mat INTEGER, n_link INTEGER, "
    "mass_avg REAL, feat_json TEXT, dim_json TEXT, mat_json TEXT, link_json TEXT, "
    "sig_hash TEXT, built_ts TEXT, sim_geo TEXT, sim_hash TEXT, "
    "geo_sig TEXT, topo_sig TEXT, gt_hash TEXT)",
    "CREATE INDEX IF NOT EXISTS ix_analog_sig_hash ON plm_analog_sig(sig_hash)",
    "CREATE INDEX IF NOT EXISTS ix_analog_sig_gt ON plm_analog_sig(gt_hash)",
    "CREATE TABLE IF NOT EXISTS plm_analog_sig_terms (kind TEXT, term TEXT, model TEXT)",
    "CREATE INDEX IF NOT EXISTS ix_analog_sig_terms_kind_term ON plm_analog_sig_terms(kind, term)",
)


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


# ── подпись модели (совпадает по смыслу с Контур 1) ────────────────────────────
def _mass_of(con, model):
    """Масса модели: `mass_props` (по канону V141) → `bodies.mass` (V236) → `params.PRO_UNIT_MASS`."""
    cur = con.cursor()
    v = cur.execute("SELECT AVG(value) FROM mass_props WHERE model=?", (model,)).fetchone()[0]
    if v is not None:
        return v, "mass_props"
    v = cur.execute("SELECT AVG(mass) FROM bodies WHERE model=?", (model,)).fetchone()[0]
    if v is not None:
        return v, "bodies"
    for r in cur.execute("SELECT value FROM params WHERE model=? AND name='PRO_UNIT_MASS'", (model,)):
        try:
            return float(r[0]), "params"
        except (TypeError, ValueError):
            pass
    return None, ""


def _signature(con, model):
    cur = con.cursor()
    feats = sorted({r[0] for r in cur.execute(
        "SELECT DISTINCT typename FROM features WHERE model=? AND typename IS NOT NULL",
        (model,)) if r[0]})
    dims = sorted({round(r[0], 3) for r in cur.execute(
        "SELECT DISTINCT nominal FROM dim_all WHERE model=? AND nominal IS NOT NULL",
        (model,)) if r[0]})
    mass, mass_src = _mass_of(con, model)
    mats = sorted({r[0] for r in cur.execute(
        "SELECT DISTINCT name FROM materials WHERE model=? AND name IS NOT NULL", (model,)) if r[0]})
    links = {r[0] for r in cur.execute(
        "SELECT DISTINCT child FROM links WHERE parent=?", (model,)) if r[0]}
    links |= {r[0] for r in cur.execute(
        "SELECT DISTINCT parent FROM links WHERE child=?", (model,)) if r[0]}
    links = sorted(links)
    payload = json.dumps([feats, dims, mass, mats, links], sort_keys=True,
                         ensure_ascii=False, default=str)
    return {
        "feat": feats, "dim": dims, "mass": mass, "mat": mats, "link": links,
        "mass_src": mass_src,
        "hash": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
    }


# ── V240 (Этап 1): геометрический и топологический профили ──────────────────────
def _garbage(name):
    return not ALNUM.search(str(name or ""))


def _deg_cluster(d):
    if d >= 21:
        return "21+"
    if d >= 6:
        return "6-20"
    if d >= 2:
        return "2-5"
    return "1" if d == 1 else "0"


def _geo_sig(con, model):
    """Профиль габаритов модели: только РЕАЛЬНЫЕ номиналы `dim_all` (шум NOISE_DIM отсекается).

    ratio = max/min по различным значениям, cluster — порядок величины max-габарита,
    hist — гистограмма по бакетам BUCKET_MM (тот же бакет, что в V237).
    """
    vals, hist, rows = [], {}, 0
    for r in con.execute("SELECT nominal FROM dim_all WHERE model=?", (model,)):
        rows += 1
        try:
            v = round(float(r[0]), 3)
        except (TypeError, ValueError):
            continue
        if v <= 0 or v in NOISE_DIM:
            continue
        vals.append(v)
        b = int(round(v / BUCKET_MM))
        hist[b] = hist.get(b, 0) + 1
    distinct = sorted(set(vals))
    return {
        "rows": rows, "real": len(vals), "distinct": len(distinct),
        "min": distinct[0] if distinct else None,
        "max": distinct[-1] if distinct else None,
        "ratio": round(distinct[-1] / distinct[0], 3) if len(distinct) >= 2 else None,
        "cluster": int(round(math.log10(distinct[-1]))) if distinct else None,
        "hist": hist,
    }


def _topo_sig(con, model):
    """Топология модели по `graph_edges`: входимость (рёбра НА модель) и исходная степень,
    виды рёбер и соседи; мусорные имена-узлы (без букв/цифр) не считаются соседями."""
    deg_in, deg_out, kinds, nbrs = 0, 0, {}, set()
    for a, b, kind in con.execute(
            'SELECT "from", "to", kind FROM graph_edges WHERE "from"=? OR "to"=?', (model, model)):
        k = kind or "?"
        kinds[k] = kinds.get(k, 0) + 1
        if a == model and b == model:
            continue
        other = b if a == model else a
        if a == model:
            deg_out += 1
        else:
            deg_in += 1
        if other and not _garbage(other):
            nbrs.add(other)
    if not nbrs:
        for r in con.execute("SELECT DISTINCT child FROM links WHERE parent=?", (model,)):
            if r[0] and not _garbage(r[0]):
                nbrs.add(r[0])
        for r in con.execute("SELECT DISTINCT parent FROM links WHERE child=?", (model,)):
            if r[0] and not _garbage(r[0]):
                nbrs.add(r[0])
    return {
        "in": deg_in, "out": deg_out, "degree": deg_in + deg_out,
        "cluster": _deg_cluster(deg_in + deg_out), "kinds": kinds,
        "nbrs": sorted(nbrs)[:50],
    }


def _models(con):
    """Модели базы в КАНОНЕ (`creo_read.canon_model`) — иначе ключи таблиц признаков (UPPER)
    не сходятся с `snapshots.model` в нижнем регистре (замер 13.12.2026: 128 из 9568 в UPPER)."""
    try:
        import creo_read as CR
        canon = CR.canon_model
    except Exception:                                # noqa: BLE001
        canon = lambda s: str(s or "").strip().upper()
    out, seen = [], set()
    for r in con.execute(
            "SELECT DISTINCT model FROM snapshots WHERE model IS NOT NULL AND model<>'' ORDER BY model"):
        c = canon(r[0])
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


# ── запуск ─────────────────────────────────────────────────────────────────────
def run(db_path=None, batch=400, rebuild=False, progress_cb=None, stop_cb=None):
    """Построить/обновить индекс подписей. Возвращает dict со счётчиками."""
    p = _active_db(db_path)
    if not p or not os.path.isfile(p):
        return {"ok": False, "error": "база не найдена", "db": p}
    if _network_db(p):
        return {"ok": False, "error": "индексатор работает только с локальной базой (Z: не трогаем)",
                "db": p}
    state = _load_state(p)
    if state.get("running"):
        return {"ok": False, "error": "индексатор уже идёт", "db": p, "state": state}
    try:
        import plm_database as _db
        v0, v1 = _db.migrate(p, quiet=True)
        if v0 is None:
            return {"ok": False, "error": "миграция схемы не выполнена", "db": p}
        if v1 < 8:
            return {"ok": False, "error": "схема не доведена до V8 (%s -> %s)" % (v0, v1), "db": p}
    except Exception as exc:                         # noqa: BLE001
        return {"ok": False, "error": "миграция: %s" % exc, "db": p}

    con = _connect(p)
    c = {"db": p, "batch": int(batch), "rebuild": bool(rebuild),
         "models": 0, "written": 0, "updated": 0, "skipped": 0,
         "terms": 0, "errors": 0, "mass_models": 0, "mass_src": {},
         "geo_written": 0, "geo_skipped": 0, "geo_models": 0, "topo_models": 0,
         "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    if rebuild:
        cur0 = con.cursor()
        cur0.execute("DELETE FROM plm_analog_sig_terms")
        cur0.execute("DELETE FROM plm_analog_sig")
        con.commit()
    state.update({"running": True, "cursor": 0, "total": 0})
    _save_state(p, state)
    stopped = False
    try:
        models = _models(con)
        total = len(models)
        state["total"] = total
        cur = con.cursor()
        # 🔴 V240: структурная часть — INSERT только для новой строки, UPDATE для существующей:
        # `INSERT OR REPLACE` затирал бы колонки V237 (`sim_geo`/`sim_hash`) на живой базе.
        ins = ("INSERT INTO plm_analog_sig(model,n_feat,n_dim,n_mat,n_link,mass_avg,"
               "feat_json,dim_json,mat_json,link_json,sig_hash,built_ts) "
               "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)")
        upd = ("UPDATE plm_analog_sig SET n_feat=?,n_dim=?,n_mat=?,n_link=?,mass_avg=?"
               ",feat_json=?,dim_json=?,mat_json=?,link_json=?,sig_hash=?,built_ts=? WHERE model=?")
        for i, m in enumerate(models):
            if stop_cb and stop_cb():
                stopped = True
                break
            if os.path.isfile(_stop_path(p)):
                stopped = True
                break
            try:
                sig = _signature(con, m)
                geo = _geo_sig(con, m)
                topo = _topo_sig(con, m)
            except sqlite3.Error:
                c["errors"] += 1
                continue
            if geo["real"]:
                c["geo_models"] += 1
            if topo["degree"]:
                c["topo_models"] += 1
            gt = hashlib.sha256(json.dumps([geo, topo], sort_keys=True,
                                           ensure_ascii=False, default=str).encode("utf-8")).hexdigest()
            if sig["mass"] is not None:
                c["mass_models"] += 1
                c["mass_src"][sig["mass_src"]] = c["mass_src"].get(sig["mass_src"], 0) + 1
            old = cur.execute("SELECT sig_hash, gt_hash FROM plm_analog_sig WHERE model=?",
                              (m,)).fetchone()
            vals = (len(sig["feat"]), len(sig["dim"]), len(sig["mat"]), len(sig["link"]),
                    sig["mass"],
                    json.dumps(sig["feat"], ensure_ascii=False, sort_keys=True),
                    json.dumps(sig["dim"], ensure_ascii=False, sort_keys=True),
                    json.dumps(sig["mat"], ensure_ascii=False, sort_keys=True),
                    json.dumps(sig["link"], ensure_ascii=False, sort_keys=True),
                    sig["hash"], time.strftime("%Y-%m-%dT%H:%M:%S"))
            if old and old[0] == sig["hash"]:
                c["skipped"] += 1
            else:
                if old:
                    cur.execute(upd, vals + (m,))
                    c["updated"] += 1
                else:
                    cur.execute(ins, (m,) + vals)
                    c["written"] += 1
                cur.execute("DELETE FROM plm_analog_sig_terms WHERE model=?", (m,))
                for kind in KINDS:
                    for term in sig[kind]:
                        cur.execute("INSERT INTO plm_analog_sig_terms(kind,term,model) VALUES (?,?,?)",
                                    (kind, term, m))
                        c["terms"] += 1
            # 🔴 V240: только UPDATE по своим колонкам — иначе затирается V237 (`sim_geo`).
            if old and old[1] == gt:
                c["geo_skipped"] += 1
            else:
                cur.execute("UPDATE plm_analog_sig SET geo_sig=?, topo_sig=?, gt_hash=? WHERE model=?",
                            (json.dumps(geo, ensure_ascii=False, sort_keys=True),
                             json.dumps(topo, ensure_ascii=False, sort_keys=True), gt, m))
                c["geo_written"] += 1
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
                                 ("models", "written", "updated", "skipped", "terms", "errors",
                                  "mass_models", "geo_written", "geo_skipped")}
        _save_state(p, state)
    c["stopped"] = bool(stopped)
    c["elapsed_s"] = round(time.time() - time.mktime(time.strptime(c["started"], "%Y-%m-%dT%H:%M:%S")), 1)
    c["ok"] = True
    _home("PLM", "ACTION", "analog_index_done",
          "models=%d written=%d updated=%d skipped=%d stopped=%s"
          % (c["models"], c["written"], c["updated"], c["skipped"], stopped), db=p)
    return c


def status(db_path=None):
    p = _active_db(db_path)
    if not p or not os.path.isfile(p):
        return {"ok": False, "error": "база не найдена", "db": p}
    out = {"ok": True, "db": p, "state": _load_state(p), "counts": {}}
    try:
        con = sqlite3.connect("file:" + p + "?mode=ro", uri=True, timeout=8)
        cur = con.cursor()
        out["counts"]["models_total"] = cur.execute(
            "SELECT COUNT(DISTINCT model) FROM snapshots WHERE model IS NOT NULL AND model<>''").fetchone()[0]
        out["counts"]["sig_rows"] = cur.execute("SELECT COUNT(*) FROM plm_analog_sig").fetchone()[0]
        out["counts"]["terms_rows"] = cur.execute("SELECT COUNT(*) FROM plm_analog_sig_terms").fetchone()[0]
        out["counts"]["mass_rows"] = cur.execute(
            "SELECT COUNT(*) FROM plm_analog_sig WHERE mass_avg IS NOT NULL").fetchone()[0]
        try:
            out["counts"]["geo_rows"] = cur.execute(
                "SELECT COUNT(*) FROM plm_analog_sig WHERE geo_sig IS NOT NULL").fetchone()[0]
            out["counts"]["topo_rows"] = cur.execute(
                "SELECT COUNT(*) FROM plm_analog_sig WHERE topo_sig IS NOT NULL").fetchone()[0]
        except sqlite3.Error:
            out["counts"]["geo_rows"] = out["counts"]["topo_rows"] = None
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
    return {"ok": True, "msg": "остановка запрошена (сработает на границе порции)", "db": p}


def _print_status(o):
    print("=" * 68)
    print("ИНДЕКС АНАЛОГОВ (V235, только чтение)")
    print("=" * 68)
    print("  база:", o.get("db"))
    st = o.get("state") or {}
    print("  running:", st.get("running"), "|cursor %s/%s" % (st.get("cursor"), st.get("total")),
          "|stopped:", st.get("stopped"), "|last_run:", st.get("last_run") or "—")
    cnt = o.get("counts") or {}
    print("  моделей %s · подписей %s · терминов %s · масса %s" % (
        cnt.get("models_total"), cnt.get("sig_rows"), cnt.get("terms_rows"), cnt.get("mass_rows")))
    print("  geo_sig %s · topo_sig %s" % (cnt.get("geo_rows"), cnt.get("topo_rows")))
    if o.get("counts_error"):
        print("  ошибка чтения:", o["counts_error"])
    print("=" * 68)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    db = None
    if "--db" in sys.argv:
        i = sys.argv.index("--db")
        if i + 1 < len(sys.argv):
            db = sys.argv[i + 1]
    batch = 400
    if "--batch" in sys.argv:
        j = sys.argv.index("--batch")
        if j + 1 < len(sys.argv):
            batch = int(sys.argv[j + 1])
    if cmd == "status":
        _print_status(status(db))
    elif cmd == "stop":
        print(json.dumps(request_stop(db), ensure_ascii=False))
    elif cmd == "run":
        def _prog(done, total, changed, skipped):
            pct = int(done * 100 / total) if total else 0
            print("готово %d/%d (%d%%) · подписей %d · пропущено %d" %
                  (done, total, pct, changed, skipped))
        r = run(db, batch=batch, rebuild=("--rebuild" in sys.argv), progress_cb=_prog)
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print("команды: status | run [--rebuild] [--db ПУТЬ] [--batch N] | stop [--db ПУТЬ]")
