# -*- coding: utf-8 -*-
"""Регресс-тест V240 (Этап 1 плана PLAN_ANALOGS_GEOMETRY_V2): geo_sig и topo_sig.

1) миграция V9 → V10 добавляет `geo_sig` / `topo_sig` / `gt_hash` + индекс `ix_analog_sig_gt`;
2) профиль габаритов — только по РЕАЛЬНЫМ номиналам `dim_all`: шум 0.0 и 360.0 отсекается
   (замер 15.12.2026 счётчиком: 11 455 и 10 607 строк из 26 593); ratio = max/min,
   cluster = log10(max);
3) топология по `graph_edges`: входимость/исходная степень, виды рёбер; мусорные имена
   (без букв и цифр) не становятся соседями (замер: мусорный узел принимает 4 891 рёбер);
4) V237 (`sim_geo`/`sim_hash`) НЕ затирается — воркер пишет свои колонки только UPDATE;
5) инкрементность по `gt_hash`: второй прогон — skip.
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
import engine as E                    # noqa: E402
import plm_database as DB             # noqa: E402
import analog_index_worker as AI      # noqa: E402

fails = []
tmp = tempfile.mkdtemp(prefix="v240_geo_")
db = os.path.join(tmp, "plm_reader.db")

try:
    con = E.connect(db=db)
    con.row_factory = sqlite3.Row
    v0, v1 = DB.migrate(db, quiet=True)          # свежая база: колонки V9/V10 даёт миграция
    print("миграция:", v0, "->", v1)
    if v1 != 12:                                                     # V248: +health.regen_state
        fails.append("миграция доведена до %s, ждали 12" % v1)
    cols = [r[1] for r in con.execute("PRAGMA table_info(plm_analog_sig)")]
    for c in ("geo_sig", "topo_sig", "gt_hash"):
        if c not in cols:
            fails.append("нет колонки %s после миграции V10" % c)
    if DB.SCHEMA_VERSION != 12:                 # V248: +health.regen_state
        fails.append("SCHEMA_VERSION=%s, ждали 12" % DB.SCHEMA_VERSION)
    ix = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL")]
    if "ix_analog_sig_gt" not in ix:
        fails.append("нет индекса ix_analog_sig_gt")

    cur = con.cursor()
    for m in ("AAA", "BBB", "CCC"):
        cur.execute("INSERT INTO snapshots(path,model) VALUES (?,?)", ("/f/%s.prt" % m, m))
    # AAA: шум (0.0, 360.0) + реальные габариты 10.0 и 50.0 → ratio 5.0, cluster 2
    for m, v in (("AAA", 0.0), ("AAA", 360.0), ("AAA", 10.0), ("AAA", 50.0),
                 ("BBB", 360.0), ("BBB", 0.0)):
        cur.execute("INSERT INTO dim_all(path,model,nominal) VALUES (?,?,?)", ("/f/%s.prt" % m, m, v))
    # топология: CCC → AAA (structure), AAA → мусорный узел (copy)
    cur.execute("INSERT INTO graph_edges(\"from\",\"to\",kind) VALUES (?,?,?)",
                ("CCC", "AAA", "structure"))
    cur.execute("INSERT INTO graph_edges(\"from\",\"to\",kind) VALUES (?,?,?)",
                ("AAA", "\u00bf", "copy"))
    # строка с V237-данными — их воркер V240 не имеет права затирать
    cur.execute("INSERT INTO plm_analog_sig(model,sim_geo,sim_hash) VALUES (?,?,?)",
                ("AAA", '{"text":["EXTRUDE"]}', "KEEP_ME"))
    con.commit()

    r = AI.run(db, batch=5)
    print("прогон 1:", json.dumps(r, ensure_ascii=False))
    if not r.get("ok"):
        fails.append("воркер: %s" % r.get("error"))
    # AAA уже имел строку (V237) → UPDATE, остальные две — INSERT
    if r.get("written") != 2 or r.get("updated") != 1:
        fails.append("written=%s updated=%s, ждали 2/1" % (r.get("written"), r.get("updated")))
    if r.get("geo_written") != 3:
        fails.append("geo_written=%s, ждали 3" % r.get("geo_written"))

    g = json.loads(con.execute("SELECT geo_sig FROM plm_analog_sig WHERE model='AAA'").fetchone()[0])
    t = json.loads(con.execute("SELECT topo_sig FROM plm_analog_sig WHERE model='AAA'").fetchone()[0])
    print("geo AAA:", json.dumps(g, ensure_ascii=False))
    print("topo AAA:", json.dumps(t, ensure_ascii=False))
    if g.get("real") != 2 or g.get("rows") != 4:
        fails.append("шум dim_all не отсеян: real=%s rows=%s (ждали 2/4)" % (g.get("real"), g.get("rows")))
    if g.get("ratio") != 5.0 or g.get("cluster") != 2:
        fails.append("профиль габаритов AAA: ratio=%s cluster=%s (ждали 5.0/2)" % (g.get("ratio"), g.get("cluster")))
    gb = json.loads(con.execute("SELECT geo_sig FROM plm_analog_sig WHERE model='BBB'").fetchone()[0])
    if gb.get("real") != 0 or gb.get("ratio") is not None:
        fails.append("BBB (только шум) даёт профиль: real=%s ratio=%s" % (gb.get("real"), gb.get("ratio")))
    if t.get("out") != 1 or t.get("in") != 1 or t.get("cluster") != "2-5":
        fails.append("топология AAA: in=%s out=%s cluster=%s" % (t.get("in"), t.get("out"), t.get("cluster")))
    if "\u00bf" in t.get("nbrs", []) or t.get("nbrs") != ["CCC"]:
        fails.append("мусорный узел попал в соседей: %s" % t.get("nbrs"))
    if t.get("kinds", {}).get("copy") != 1 or t.get("kinds", {}).get("structure") != 1:
        fails.append("виды рёбер AAA: %s" % t.get("kinds"))

    row = con.execute("SELECT sim_hash, n_dim FROM plm_analog_sig WHERE model='AAA'").fetchone()
    if row[0] != "KEEP_ME":
        fails.append("V237 sim_hash затёрт воркером V240: %s" % row[0])
    if row[1] != 3:
        fails.append("n_dim (Контур 1) изменился: %s, ждали 3 (0.0 не входит: `if r[0]`)" % row[1])

    st = AI.status(db)
    if st.get("counts", {}).get("geo_rows") != 3 or st.get("counts", {}).get("topo_rows") != 3:
        fails.append("status не показывает покрытие geo/topo: %s" % st.get("counts"))

    r2 = AI.run(db, batch=5)
    print("прогон 2:", json.dumps(r2, ensure_ascii=False))
    if r2.get("skipped") != 3 or r2.get("written") != 0 or r2.get("geo_skipped") != 3:
        fails.append("инкрементность: written=%s skipped=%s geo_skipped=%s"
                     % (r2.get("written"), r2.get("skipped"), r2.get("geo_skipped")))

    if AI._network_db(r"Z:\PTC\plm_reader.db"):
        fails.append("Z: V266 — блокировка снята, _network_db обязан возвращать False")
    con.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("")
print("ИТОГ: " + ("ОК — geo_sig/topo_sig V240 работают" if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))
sys.exit(1 if fails else 0)
