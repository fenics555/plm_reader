# -*- coding: utf-8 -*-
"""Регресс-тест V237 (Этап A2): blended-близость `sim_geo` + наполнение FTS.

1) миграция V8→V9 добавляет `sim_geo`/`sim_hash` на базу, поднятую без этих колонок;
2) воркер считает текст/гео/топологию, пишет отпечаток, наполняет FTS, инкрементен;
3) blended-формула 0.5·текст + 0.3·гео + 0.2·топология — точные значения на контрольных парах;
4) `top_similar` ранжирует по blended (не по одному признаку);
5) стоп-файл, защита от двойного старта, `Z:` не обслуживается.
Работает в %TEMP%, шару Z: не трогает. Выход: 0 — ок, 1 — провал.
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
import engine as E             # noqa: E402
import plm_database as DB      # noqa: E402
import geo_similarity_worker as GW  # noqa: E402

fails = []
tmp = tempfile.mkdtemp(prefix="v237_geo_")
db = os.path.join(tmp, "plm_reader.db")

try:
    con = E.connect(db=db)
    con.row_factory = sqlite3.Row
    con.close()
    DB.set_schema_version(8, db)
    v0, v1 = DB.migrate(db, quiet=True)
    cols = [r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(plm_analog_sig)")]
    print("миграция:", v0, "->", v1, "| колонки:", ",".join(cols))
    if v1 != 12:      # V248: миграция доведена до V12 (+health.regen_state; V247: +mesh_blobs)
        fails.append("миграция не доведена до V12: %s -> %s" % (v0, v1))
    if "sim_geo" not in cols or "sim_hash" not in cols:
        fails.append("миграция не добавила sim_geo/sim_hash: %s" % ",".join(cols))

    con = sqlite3.connect(db)
    cur = con.cursor()
    for m in ("AAA", "BBB", "CCC"):
        cur.execute("INSERT INTO snapshots(path,model,designation) VALUES (?,?,?)",
                    ("/g/%s.prt" % m, m, "ДЕТ-%s" % m))
        cur.execute("INSERT INTO params(path,model,name,value) VALUES (?,?,?,?)",
                    ("/g/%s.prt" % m, m, "COLOR", "RED"))
    cur.execute("INSERT INTO features(path,model,typename) VALUES (?,?,?)", ("/g/a.prt", "AAA", "EXTRUDE"))
    cur.execute("INSERT INTO features(path,model,typename) VALUES (?,?,?)", ("/g/b.prt", "BBB", "EXTRUDE"))
    for m, d in (("AAA", 10.0), ("BBB", 10.0), ("CCC", 30.0)):
        cur.execute("INSERT INTO dim_all(path,model,nominal) VALUES (?,?,?)", ("/g/%s.prt" % m, m, d))
    cur.execute('INSERT INTO graph_edges("from","to",dir,origin) VALUES (?,?,?,?)',
                ("AAA", "BBB", "up", "built"))
    cur.execute('INSERT INTO graph_edges("from","to",dir,origin) VALUES (?,?,?,?)',
                ("AAA", "CCC", "up", "built"))
    con.commit()

    # ранжирование: BBB (текст+гео = 80%) выше DDD (гео+топология = 36.7%)
    cur.execute("INSERT INTO snapshots(path,model,designation) VALUES (?,?,?)",
                ("/g/d.prt", "DDD", "ДЕТ-DDD"))
    cur.execute("INSERT INTO dim_all(path,model,nominal) VALUES (?,?,?)", ("/g/d.prt", "DDD", 10.0))
    cur.execute('INSERT INTO graph_edges("from","to",dir,origin) VALUES (?,?,?,?)',
                ("DDD", "CCC", "up", "built"))
    con.commit()
    r = GW.run(db, batch=2)
    print("прогон 1:", json.dumps(r, ensure_ascii=False))
    if not r.get("ok"):
        fails.append("воркер: %s" % r.get("error"))
    if r.get("written") != 4:
        fails.append("written=%s, ждали 4" % r.get("written"))
    if r.get("geo_models") != 4 or r.get("topo_models") != 4:
        fails.append("покрытие: geo=%s topo=%s, ждали 4/4" % (r.get("geo_models"), r.get("topo_models")))
    if r.get("fts_added") != 4:
        fails.append("FTS заполнена на %s, ждали 4" % r.get("fts_added"))
    st = GW.status(db)
    print("счётчики:", json.dumps(st.get("counts"), ensure_ascii=False))
    if st["counts"]["fts_rows"] != 4:
        fails.append("plm_search_content=%s, ждали 4" % st["counts"]["fts_rows"])
    if st["counts"]["geo_rows"] != 4:
        fails.append("sim_geo строк=%s, ждали 4" % st["counts"]["geo_rows"])

    # контрольные значения blended-формулы
    base = {"text": ["EXTRUDE"], "geo": {10: 1}, "topo": ["BBB", "CCC"]}
    cases = {
        "полный": (base, 100.0),
        "текст-только": ({"text": ["EXTRUDE"], "geo": {}, "topo": []}, 50.0),
        "гео-только": ({"text": [], "geo": {10: 1}, "topo": []}, 30.0),
        "топология-только": ({"text": [], "geo": {}, "topo": ["BBB", "CCC"]}, 20.0),
    }
    for name, (fp, want) in cases.items():
        got, parts = GW.blend(base, fp)
        print("blend %s: %s %s" % (name, got, parts))
        if abs(got - want) > 0.05:
            fails.append("blend %s = %s, ждали %s" % (name, got, want))

    # ранжирование: BBB (текст+гео) выше CCC (гео-нет, только топология)
    top = GW.top_similar("aaa", 5, db)
    print("top_similar:", json.dumps(top, ensure_ascii=False))
    if not top.get("ok") or top.get("weights") != GW.WEIGHTS or not top.get("results"):
        fails.append("top_similar не работает: %s" % top)
    else:
        order = [x["model"] for x in top["results"]]
        if order != ["BBB", "DDD"]:
            fails.append("ранжирование blended: %s, ждали BBB,DDD" % order)
        bb = top["results"][0]
        if abs(bb["pct"] - 80.0) > 0.05:
            fails.append("BBB pct=%s, ждали 80.0 (0.5 текст + 0.3 гео)" % bb["pct"])
        dd = top["results"][1]
        if abs(dd["pct"] - 40.0) > 0.05:
            fails.append("DDD pct=%s, ждали 40.0 (0.3 гео + 0.1 топология)" % dd["pct"])

    r2 = GW.run(db, batch=2)
    if r2.get("skipped") != 4 or r2.get("written") != 0 or r2.get("fts_added") != 0:
        fails.append("инкрементность: written=%s skipped=%s fts_added=%s"
                     % (r2.get("written"), r2.get("skipped"), r2.get("fts_added")))

    st = GW._load_state(db)
    st["running"] = True
    GW._save_state(db, st)
    blocked = GW.run(db, batch=1)
    if blocked.get("ok") or "уже идёт" not in str(blocked.get("error")):
        fails.append("защита от двойного старта: %s" % blocked)
    st = GW._load_state(db)
    st["running"] = False
    GW._save_state(db, st)

    GW.request_stop(db)
    r3 = GW.run(db, batch=1)
    if not r3.get("ok") or not r3.get("stopped"):
        fails.append("остановка не сработала: %s" % r3)
    if os.path.isfile(GW._stop_path(db)):
        fails.append("стоп-файл не удалён после остановки")
    if GW._network_db(r"Z:\PTC\plm_reader.db"):
        fails.append("Z: V266 — блокировка снята, _network_db обязан возвращать False")
    con.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("")
print("ИТОГ: " + ("ОК — blended-индекс A2 работает" if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))
sys.exit(1 if fails else 0)
