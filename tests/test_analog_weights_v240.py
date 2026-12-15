# -*- coding: utf-8 -*-
"""Регресс-тест V240 (Этап 2 плана PLAN_ANALOGS_GEOMETRY_V2): веса и нормировка ранжирования.

1) сумма живых весов = 1.000, мёртвый `features` = 0.00 (4 модели из 9 571);
2) модель без `features` даёт непустой `reasons` и процент > 0 (потолок 70 % снят);
3) нормировка по доступным факторам: один доступный фактор = 50 % при полном сходстве
   (затухание `_MIN_FACTORS`), четыре доступных фактора при полном сходстве = 100 %;
4) шум `dim_all` (`NOISE_DIM`) не входит в фактор `dims`;
5) фактор с данными только у одной стороны не входит ни в числитель, ни в знаменатель;
6) Контур 1 по индексу = прямой SQL-фолбэк (тот же процент и тот же набор кандидатов).
Работает в %TEMP%, шару Z: не трогает. Выход: 0 — ок, 1 — провал.
"""
import os
import shutil
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
import engine as E             # noqa: E402
import plm_web_api as W        # noqa: E402
import analog_index_worker as AI  # noqa: E402

fails = []
tmp = tempfile.mkdtemp(prefix="v240_weights_")
db = os.path.join(tmp, "plm_reader.db")

try:
    live = sum(v for v in W._AW.values() if v > 0)
    if round(live, 3) != 1.000:
        fails.append("сумма живых весов=%s, ждали 1.000" % round(live, 3))
    if W._AW["features"] != 0.00:
        fails.append("вес features=%s, ждали 0.00" % W._AW["features"])
    if len(W._LIVE) != 6 or W._MIN_FACTORS != 2:
        fails.append("факторы: %s, _MIN_FACTORS=%s" % (W._LIVE, W._MIN_FACTORS))

    con = E.connect(db=db)
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    for m in ("AAA", "BBB", "CCC", "DDD"):
        cur.execute("INSERT INTO snapshots(path,model) VALUES (?,?)", ("/f/%s.prt" % m, m))
    for m, val in (("AAA", 10.0), ("AAA", 20.0), ("BBB", 10.0), ("BBB", 20.0), ("CCC", 0.0)):
        cur.execute("INSERT INTO dim_all(path,model,nominal) VALUES (?,?,?)", ("/f/%s.prt" % m, m, val))
    for m in ("AAA", "BBB", "CCC"):
        cur.execute("INSERT INTO materials(path,model,name) VALUES (?,?,?)", ("/f/%s.prt" % m, m, "STEEL"))
    for m in ("AAA", "BBB"):
        cur.execute("INSERT INTO bodies(path,model,mass) VALUES (?,?,?)", ("/f/%s.prt" % m, m, 1.0))
    cur.execute("INSERT INTO features(path,model,typename) VALUES (?,?,?)", ("/f/DDD.prt", "DDD", "EXTRUDE"))
    con.commit()

    r = AI.run(db, batch=5)
    if not r.get("ok"):
        fails.append("воркер: %s" % r.get("error"))

    orig_con = W._con
    c2 = sqlite3.connect(db)
    c2.row_factory = sqlite3.Row
    W._con = lambda: c2
    res, code = W.analog_structural("aaa", 10)
    W._con = orig_con
    c2.close()
    if code != 200 or res.get("source") != "index":
        fails.append("поиск по индексу не работает: %s" % res)
    got = {x["model"]: x for x in res.get("results") or []}
    if "BBB" not in got:
        fails.append("нет BBB в выдаче (модель без features)")
    else:
        if got["BBB"]["pct"] != 100.0:
            fails.append("BBB pct=%s, ждали 100.0" % got["BBB"]["pct"])
        if not got["BBB"]["reason"] or "4/6 факторам" not in got["BBB"]["reason"]:
            fails.append("reason BBB: %s" % got["BBB"]["reason"])
    if "CCC" not in got:
        fails.append("нет CCC в выдаче (нормировка по 1 фактору)")
    else:
        if got["CCC"]["pct"] != 50.0:
            fails.append("CCC pct=%s, ждали 50.0 (затухание при 1 факторе)" % got["CCC"]["pct"])
        if "1/6 факторам" not in got["CCC"]["reason"]:
            fails.append("reason CCC: %s" % got["CCC"]["reason"])
    if "DDD" in got:
        fails.append("DDD не должен попадать в выдачу (факторов нет): %s" % got["DDD"])
    if res.get("weights") != W._AW:
        fails.append("API не отдаёт веса: %s" % res.get("weights"))

    sig = con.execute("SELECT * FROM plm_analog_sig WHERE model='AAA'").fetchone()
    sets = {m: W._sig_sets(con.execute("SELECT * FROM plm_analog_sig WHERE model=?", (m,)).fetchone())
            for m in ("AAA", "BBB", "CCC")}
    if sets["AAA"]["dims"] != {10.0, 20.0}:
        fails.append("шум dim_all попал в фактор dims: %s" % sets["AAA"]["dims"])
    if sets["CCC"]["dims"]:
        fails.append("шум CCC остался в факторе dims: %s" % sets["CCC"]["dims"])
    for a, b, want in (("AAA", "BBB", 100.0), ("AAA", "CCC", 50.0)):
        pct, reason = W._score_parts(sets[a], sets[b])
        if pct != want:
            fails.append("_score_parts %s↔%s: %s, ждали %s" % (a, b, pct, want))
        if not reason:
            fails.append("_score_parts %s↔%s: пустой reason" % (a, b))
    by_index = W._analog_indexed(con, "AAA", sig, 10)
    by_sql = W._analog_sql(con, "AAA", 10)
    if [x["model"] for x in by_index["results"]] != [x["model"] for x in by_sql["results"]]:
        fails.append("разный набор кандидатов: index vs sql")
    for x, y in zip(by_index["results"], by_sql["results"]):
        if x["pct"] != y["pct"]:
            fails.append("разный процент для %s: %s vs %s" % (x["model"], x["pct"], y["pct"]))
    con.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("")
print("ИТОГ: " + ("ОК — веса и нормировка V240 (Этап 2) работают" if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))
sys.exit(1 if fails else 0)
