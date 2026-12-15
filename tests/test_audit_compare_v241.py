# -*- coding: utf-8 -*-
"""Регресс-тест V241 (Этап 2 плана PLAN_PLM_V241_AND_GUARDIAN.md): «Аудит КД и Сравнение».

1) `audit_duplicates` — класс 1 (одно обозначение, разная геометрия/масса) и класс 2
   (близнецы по отпечатку V|A|M, строгость без суффиксов, флаг «стандарт»);
2) дедуп состава при сравнении сборок: пара из двух источников даёт `MAX(qty)`, не `SUM(qty)`;
3) `compare` на дедуп-парах: MOD по количеству без удвоения;
4) UI-центр: `plm.js` рисует таблицы аудита с переходом в карточку, `index.html` — вкладка,
   `plm.css` — стили строк.
Работает в %TEMP%, шару Z: не трогает. Выход: 0 — ок, 1 — провал.
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
import engine as E             # noqa: E402
import plm_queries as Q        # noqa: E402
import plm_web_api as W        # noqa: E402

fails = []
tmp = tempfile.mkdtemp(prefix="v241_audit_")
db = os.path.join(tmp, "plm_reader.db")


def check(name, cond):
    if not cond:
        fails.append(name)
        print("FAIL:", name)


try:
    con = E.connect(db=db)
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    # класс 1: одно обозначение X в двух путях с разной геометрией
    for p, v, a, m in (("p1", 10.0, 5.0, 1.0), ("p2", 10.0, 5.0, 2.0)):
        cur.execute("INSERT INTO snapshots(path,model,designation) VALUES (?,?,?)",
                    (p, "MODEL" + p, "X"))
        cur.execute("INSERT INTO bodies(path,model,volume,surfarea,mass) VALUES (?,?,?,?,?)",
                    (p, "MODEL" + p, v, a, m))

    # класс 2: группы близнецов
    seed = [("A", "a1", 7.0, 3.0, 4.0), ("B", "b1", 7.0, 3.0, 4.0),
            ("C", "c1", 9.0, 2.0, 1.0), ("C-VAR1", "c2", 9.0, 2.0, 1.0),
            ("DIN933", "d1", 6.0, 1.0, 0.5), ("DIN934", "d2", 6.0, 1.0, 0.5)]
    for des, p, v, a, m in seed:
        cur.execute("INSERT INTO snapshots(path,model,designation) VALUES (?,?,?)",
                    ("/s/" + p, p, des))
        cur.execute("INSERT INTO bodies(path,model,volume,surfarea,mass) VALUES (?,?,?,?,?)",
                    ("/s/" + p, p, v, a, m))

    # состав: та же пара из двух источников (SUM завышает, MAX — истина)
    cur.execute("INSERT INTO links(parent,child,qty,kind,source) VALUES (?,?,?,?,?)",
                ("P1", "X", 2, "состав", "asm_comp"))
    cur.execute("INSERT INTO links(parent,child,qty,kind,source) VALUES (?,?,?,?,?)",
                ("P1", "X", 2, "состав", "plm_tree"))
    cur.execute("INSERT INTO links(parent,child,qty,kind,source) VALUES (?,?,?,?,?)",
                ("P2", "X", 1, "состав", "asm_comp"))
    cur.execute("INSERT INTO links(parent,child,qty,kind,source) VALUES (?,?,?,?,?)",
                ("P2", "X", 1, "состав", "plm_tree"))
    con.commit()

    d = con.execute("SELECT MAX(qty), SUM(qty) FROM links WHERE parent='P1' AND child='X'").fetchone()
    check("dedup_max2_sum4", d[0] == 2 and d[1] == 4)

    out = Q.audit_duplicates(limit=50, entries=6, db=db)
    check("audit_ok", out.get("ok"))
    c1 = out["class1"]
    check("class1_groups1", c1["groups"] == 1)
    check("class1_X", c1["rows"][0]["designation"] == "X" and c1["rows"][0]["geometries"] == 2
          and c1["rows"][0]["masses"] == 2)
    check("class1_entry_model", c1["rows"][0]["entries"][0][0] in ("MODELp1", "MODELp2"))
    c2 = out["class2"]
    check("class2_groups3", c2["groups"] == 3 and c2["designations"] == 6)
    sigs = {r["signature"]: r for r in c2["rows"]}
    check("twins_A_B_strict", sigs["7.0|3.0|4.0"]["strict"] is True)
    check("twins_C_var_not_strict", sigs["9.0|2.0|1.0"]["strict"] is False)
    check("twins_DIN_standard", sigs["6.0|1.0|0.5"]["standard"] is True)

    W.LOCAL_DB = Path(db)
    cmp = W.compare({"left": "P1", "right": "P2", "basis": "model", "format": "consolidated"})
    check("compare_ok", cmp.get("ok"))
    mod = [r for r in cmp["rows"] if r["op"] == "MOD"]
    check("compare_dedup_mod", len(mod) == 1 and mod[0]["left"]["qty"] == 2 and mod[0]["right"]["qty"] == 1)

    js = Path(HERE).joinpath("ui", "plm", "plm.js").read_text(encoding="utf-8")
    html = Path(HERE).joinpath("ui", "plm", "index.html").read_text(encoding="utf-8")
    css = Path(HERE).joinpath("ui", "plm", "plm.css").read_text(encoding="utf-8")
    check("ui_tab", "Аудит КД и Сравнение" in html)
    check("ui_audit_fetch", "/api/plm/audit/duplicates" in js)
    check("ui_card_click", "clickrow" in js and "clickrow" in css)

    print("ИТОГ:", "PROVAL" if fails else "TEST OK", "| class1=%s class2=%s" % (c1["groups"], c2["groups"]))
finally:
    try:
        con.close()
    except Exception:
        pass

sys.exit(1 if fails else 0)
