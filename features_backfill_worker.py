# -*- coding: utf-8 -*-
r"""features_backfill_worker.py — заполнение таблицы `features` по ЛОКАЛЬНЫМ файлам (V237).

Канон воркера — как `analog_index_worker.py`: состояние `<папка_базы>\.features_backfill.json`,
порции (`batch`), commit на порцию, прогресс, безопасная остановка (файл `.features_backfill.stop`),
инкрементность (файл не обрабатывается повторно, если строки уже есть; `--rebuild` — заново).

Источники: manifest `settings\backfill_sources.json` + строки `snapshots.path`, которые локальные.
Сетевые пути (`Z:`, UNC) — отказ, по закону дома и по правилу шары plm_reader. Файлы только ЧИТАЮТСЯ.
"""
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

import plm_creo_parse
import plm_scanner

STATE_FILE = ".features_backfill.json"
STOP_FILE = ".features_backfill.stop"
MANIFEST = os.path.join(HERE, "settings", "backfill_sources.json")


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


def _network(p):
    import engine as _e                      # дом правила флага (engine.network_blocked)
    return _e.network_blocked(p)


def _state_path(db_path):
    return os.path.join(_db_dir(db_path), STATE_FILE)


def _stop_path(db_path):
    return os.path.join(_db_dir(db_path), STOP_FILE)


def _load_state(db_path):
    try:
        return json.load(open(_state_path(db_path), encoding="utf-8"))
    except Exception:                                # noqa: BLE001
        return {"processed": [], "rows": 0}


def _save_state(db_path, st):
    try:
        json.dump(st, open(_state_path(db_path), "w", encoding="utf-8"), ensure_ascii=False)
    except Exception as ex:                            # noqa: BLE001
        print("features_backfill: сохранение состояния не удалось: %s" % ex, file=sys.stderr)


def status(db_path=None):
    """D1: сводка состояния fill-in (state-файл) — только чтение."""
    st = _load_state(db_path) or {}
    return {"ok": True, "state": st, "state_file": _state_path(db_path),
            "stop_requested": os.path.isfile(_stop_path(db_path))}


def sources(db_path):
    out = []
    if os.path.exists(MANIFEST):
        try:
            for item in json.load(open(MANIFEST, encoding="utf-8")):
                p = item.get("path")
                if p and not _network(p):
                    out.append((p, item.get("model") or ""))
        except Exception:                            # noqa: BLE001
            pass
    con = sqlite3.connect("file:" + db_path + "?mode=ro", uri=True)
    try:
        for p, model in con.execute("SELECT path, model FROM snapshots"):
            if p and not _network(p):
                out.append((p, model or ""))
    finally:
        con.close()
    return out


def run(db_path=None, batch=200, rebuild=False, limit=None):
    dbp = _active_db(db_path) or os.path.join(HERE, "db", "plm_reader.db")
    if _network(dbp):
        return {"ok": False, "error": "база на сети (Z:/UNC) — воркер не работает"}
    st = _load_state(dbp)
    seen = set(st.get("processed", []))
    con = sqlite3.connect(dbp, timeout=30)
    con.execute("PRAGMA journal_mode=WAL")
    feat_dict = plm_creo_parse._feattype_dict()
    files = [p for p, _ in sources(dbp)]
    if not files:
        con.close()
        return {"ok": True, "files": 0, "rows": 0, "note": "локальных файлов нет"}
    done = 0
    processed = st.get("processed", [])
    rows_total = int(st.get("rows", 0))
    t0 = time.time()
    for path, model in [(p, m) for p, m in sources(dbp)]:
        if os.path.exists(_stop_path(dbp)):
            break
        if path in seen and not rebuild:
            continue
        if limit and done >= limit:
            break
        if not os.path.exists(path):
            continue
        try:
            raw = open(path, "rb").read()
        except OSError as exc:
            processed.append(path)
            seen.add(path)
            st["errors"] = st.get("errors", []) + [str(exc)]
            continue
        anchors = plm_scanner.map_anchors(raw)
        feats = plm_scanner.extract_features(raw, anchors, feat_dict)
        m = model or ""
        con.execute("BEGIN IMMEDIATE")
        for f in feats:
            con.execute(
                "INSERT OR REPLACE INTO features(path,model,feat_id,defs,typenum,typename,"
                "symbol_key,parent_id,seq) VALUES (?,?,?,?,?,?,?,?,?)",
                (path, m, f.get("feat_id"), f.get("defs"), f.get("typenum"),
                 f.get("typename"), None, None, f.get("seq")))
            rows_total += 1
        con.commit()
        seen.add(path)
        processed.append(path)
        done += 1
        st["processed"] = processed
        st["rows"] = rows_total
        st["files_ok"] = done
        if done % batch == 0:
            st["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            _save_state(dbp, st)
    st["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    st["elapsed_s"] = round(time.time() - t0, 1)
    _save_state(dbp, st)
    con.close()
    return {"ok": True, "files": done, "rows": rows_total, "state": _state_path(dbp)}


if __name__ == "__main__":
    argv = sys.argv[1:]
    rebuild = "--rebuild" in argv
    lim = None
    for i, a in enumerate(argv):
        if a == "--limit" and i + 1 < len(argv):
            lim = int(argv[i + 1])
    print(json.dumps(run(rebuild=rebuild, limit=lim), ensure_ascii=False))
