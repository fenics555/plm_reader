# -*- coding: utf-8 -*-
"""Регресс-тест V235: индекс структурных подписей аналогов (plm_analog_sig).

1) миграция/DDL создаёт `plm_analog_sig` + `plm_analog_sig_terms` на свежей базе;
2) воркер считает подписи, пишет перевёрнутый индекс, инкрементен (второй прогон — skip);
   масса — по цепочке V236: `mass_props` → `bodies.mass` → `params.PRO_UNIT_MASS`;
3) Контур 1 по индексу даёт тот же процент, что прямой SQL-фолбэк;
4) безопасная остановка (файл `.analog_worker.stop`) и защита от двойного старта;
5) `Z:` не обслуживается.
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
import plm_web_api as W        # noqa: E402
import analog_index_worker as AI  # noqa: E402

fails = []
tmp = tempfile.mkdtemp(prefix="v235_analog_")
db = os.path.join(tmp, "plm_reader.db")

try:
    con = E.connect(db=db)
    con.row_factory = sqlite3.Row
    tbl = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    ix = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL")]
    if "plm_analog_sig" not in tbl:
        fails.append("нет таблицы plm_analog_sig после connect()")
    if "plm_analog_sig_terms" not in tbl:
        fails.append("нет таблицы plm_analog_sig_terms после connect()")
    if not any(n.startswith("ix_analog_sig_terms") for n in ix):
        fails.append("нет индекса ix_analog_sig_terms_kind_term")
    if DB.SCHEMA_VERSION != 12:               # V248: +health.regen_state (V247: +mesh_blobs)
        fails.append("SCHEMA_VERSION=%s, ждали 12" % DB.SCHEMA_VERSION)

    cur = con.cursor()
    for m, feat, dim in (("AAA", "EXTRUDE", 10.0), ("BBB", "EXTRUDE", 10.0)):
        cur.execute("INSERT INTO snapshots(path,model) VALUES (?,?)", ("/f/%s.prt" % m, m))
        cur.execute("INSERT INTO features(path,model,typename) VALUES (?,?,?)",
                    ("/f/%s.prt" % m, m, feat))
        cur.execute("INSERT INTO dim_all(path,model,nominal) VALUES (?,?,?)",
                    ("/f/%s.prt" % m, m, dim))
        cur.execute("INSERT INTO materials(path,model,name) VALUES (?,?,?)",
                    ("/f/%s.prt" % m, m, "STEEL"))
    cur.execute("INSERT INTO links(parent,child,qty,source,kind,origin) VALUES (?,?,?,?,?,?)",
                ("AAA", "BBB", 1, "test", "structure", "real"))
    cur.execute("INSERT INTO bodies(path,model,mass) VALUES (?,?,?)", ("/f/AAA.prt", "AAA", 2.0))
    cur.execute("INSERT INTO params(path,model,name,value) VALUES (?,?,?,?)",
                ("/f/BBB.prt", "BBB", "PRO_UNIT_MASS", "3"))
    con.commit()

    r = AI.run(db, batch=5)
    print("прогон 1:", json.dumps(r, ensure_ascii=False))
    if not r.get("ok"):
        fails.append("воркер: %s" % r.get("error"))
    if r.get("written") != 2:
        fails.append("written=%s, ждали 2" % r.get("written"))
    if r.get("terms", 0) < 2:
        fails.append("terms=%s, ждали >0" % r.get("terms"))
    if r.get("mass_models") != 2 or r.get("mass_src") != {"bodies": 1, "params": 1}:
        fails.append("масса по V236: models=%s src=%s" % (r.get("mass_models"), r.get("mass_src")))
    if W._mass_sql(con, "AAA") != 2.0 or W._mass_sql(con, "BBB") != 3.0:
        fails.append("фолбэк массы (bodies/params): AAA=%s BBB=%s" %
                     (W._mass_sql(con, "AAA"), W._mass_sql(con, "BBB")))
    mass_rows = con.execute(
        "SELECT COUNT(*) FROM plm_analog_sig WHERE mass_avg IS NOT NULL").fetchone()[0]
    if mass_rows != 2:
        fails.append("покрытие массы в индексе: %s, ждали 2" % mass_rows)
    if "mass_rows" not in W._idx_counts():
        fails.append("API status не показывает покрытие массы")
    if not os.path.isfile(os.path.join(tmp, ".analog_worker.json")):
        fails.append("нет файла состояния .analog_worker.json")
    r2 = AI.run(db, batch=5)
    print("прогон 2:", json.dumps(r2, ensure_ascii=False))
    if r2.get("skipped") != 2 or r2.get("written") != 0:
        fails.append("инкрементность: written=%s skipped=%s" % (r2.get("written"), r2.get("skipped")))
    con.execute("INSERT INTO snapshots(path,model) VALUES ('/f/eee.prt','eee')")
    con.commit()
    if "EEE" not in AI._models(con):
        fails.append("_models() не приводит ключ к канону (EEE)")
    orig_con = W._con
    c2 = sqlite3.connect(db)
    c2.row_factory = sqlite3.Row
    W._con = lambda: c2
    res, code = W.analog_structural("aaa", 5)
    W._con = orig_con
    c2.close()
    if code != 200 or res.get("source") != "index":
        fails.append("канон-первый поиск по индексу не работает: %s" % res)

    sig = con.execute("SELECT * FROM plm_analog_sig WHERE model='AAA'").fetchone()
    if not sig:
        fails.append("нет подписи AAA в кэше")
    else:
        by_index = W._analog_indexed(con, "AAA", sig, 10)
        by_sql = W._analog_sql(con, "AAA", 10)
        print("по индексу:", json.dumps(by_index, ensure_ascii=False))
        print("по SQL     :", json.dumps(by_sql, ensure_ascii=False))
        if [x["model"] for x in by_index["results"]] != [x["model"] for x in by_sql["results"]]:
            fails.append("разный набор кандидатов: index vs sql")
        for a, b in zip(by_index["results"], by_sql["results"]):
            if a["pct"] != b["pct"]:
                fails.append("разный процент для %s: %s vs %s" % (a["model"], a["pct"], b["pct"]))
        if not by_index["results"]:
            fails.append("пустой результат Контур 1 на пробной паре")

    # ── остановка и двойной старт ─────────────────────────────────────────────
    st = AI._load_state(db)
    st["running"] = True
    AI._save_state(db, st)
    blocked = AI.run(db, batch=1)
    if blocked.get("ok") or "уже идёт" not in str(blocked.get("error")):
        fails.append("защита от двойного старта не сработала: %s" % blocked)
    st = AI._load_state(db)
    st["running"] = False
    AI._save_state(db, st)

    AI.request_stop(db)
    r3 = AI.run(db, batch=1)
    print("прогон 3 (стоп-файл):", json.dumps(r3, ensure_ascii=False))
    if not r3.get("ok") or not r3.get("stopped"):
        fails.append("остановка не сработала: %s" % r3)
    if os.path.isfile(AI._stop_path(db)):
        fails.append("стоп-файл не удалён после остановки")

    if AI._network_db(r"Z:\PTC\plm_reader.db"):
        fails.append("Z: V266 — блокировка снята, _network_db обязан возвращать False")

    print("итог состояния:", json.dumps(AI.status(db), ensure_ascii=False))
    con.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("")
print("ИТОГ: " + ("ОК — индекс V235 работает" if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))
sys.exit(1 if fails else 0)
