# -*- coding: utf-8 -*-
"""Регресс-тест V241 (Этап 1 плана `D:\\AI\\ЭСТАФЕТЫ\\PLAN_PLM_V241_AND_GUARDIAN.md`).

1) `plm_children`/`plm_parents` считают кол-во по паре как `MAX(qty)`, а не `SUM`
   (каждая пара пишется дважды: `asm_comp` + `plm_tree` — двойной счёт);
2) `where_used` — Recursive CTE вверх: дедуп пары, перемножение входимости (`qty_total`),
   `instr`-защита от цикла, потолок глубины;
3) `material_summary` — сводная ведомость компонентов/материалов сборки;
4) маршруты `/api/plm/where_used` и `/api/plm/summary` есть в `plm_web_api.py` и `plm_nav_api.py`,
   карточка `/plm/` (дом `agent/ui/plm`) рисует вкладку «Сводка»;
5) живой замер read-only по локальной копии базы: `000-CHERVYAK1-00` = 1 381 вместо 2 762.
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
import plm_queries as Q        # noqa: E402

fails = []
tmp = tempfile.mkdtemp(prefix="v241_whereused_")
db = os.path.join(tmp, "plm_reader.db")
LIVE = os.path.join(HERE, "db", "plm_reader.db")

# строим схему и данные, потом читаем через `plm_queries` на этой же базе
Q.connect = lambda ro=False, path=None: E.connect(ro=ro, db=path or db)

try:
    con = E.connect(db=db)
    cur = con.cursor()
    # A: пара с разными qty из двух источников -> берём максимум (5), не сумму (9)
    for src, qty in (("asm_comp", 4), ("plm_tree", 5)):
        cur.execute("INSERT INTO links(parent,child,qty,source,kind) VALUES (?,?,?,?,?)",
                    ("A", "B", qty, src, "состав"))
    # B: пара с одинаковым qty -> 2, а не 4
    for src in ("asm_comp", "plm_tree"):
        cur.execute("INSERT INTO links(parent,child,qty,source,kind) VALUES (?,?,?,?,?)",
                    ("A", "C", 2, src, "состав"))
    # C: перемножение входимости: A->B(5) * B->D(3) = 15
    for src in ("asm_comp", "plm_tree"):
        cur.execute("INSERT INTO links(parent,child,qty,source,kind) VALUES (?,?,?,?,?)",
                    ("B", "D", 3, src, "состав"))
    # D: цикл X <-> Y (защита `instr`)
    cur.execute("INSERT INTO links(parent,child,qty,source,kind) VALUES (?,?,?,?,?)",
                ("X", "Y", 2, "asm_comp", "состав"))
    cur.execute("INSERT INTO links(parent,child,qty,source,kind) VALUES (?,?,?,?,?)",
                ("Y", "X", 1, "plm_tree", "состав"))
    # E: длинная цепочка (45 звеньев) — потолок глубины 40
    for i in range(1, 46):
        cur.execute("INSERT INTO links(parent,child,qty,source,kind) VALUES (?,?,?,?,?)",
                    ("L%02d" % (i - 1), "L%02d" % i, 2, "asm_comp", "состав"))
    for m, mat, nm in (("B", "ALU", "Корпус"), ("D", "STEEL", "Штифт")):
        cur.execute("INSERT INTO snapshots(path,model,designation,name,material) VALUES (?,?,?,?,?)",
                    ("/f/%s.prt.1" % m, m, m, nm, mat))
    con.commit()
    con.close()

    kids = dict(Q.plm_children("A"))
    if kids.get("B") != 5 or kids.get("C") != 2 or sum(kids.values()) != 7:
        fails.append("дедуп `plm_children`: %s (ожидалось B=5, C=2, сумма 7)" % kids)
    par = dict(Q.plm_parents("B"))
    if par.get("A") != 5:
        fails.append("дедуп `plm_parents`: %s (ожидалось A=5)" % par)

    wu = {(n, d, q) for n, d, q, _ in Q.where_used("D", 40)}
    if wu != {("B", 1, 3), ("A", 2, 15)}:
        fails.append("where_used D: %s (ожидалось B=3 на глубине 1, A=15 на глубине 2)" % sorted(wu))

    cyc = Q.where_used("Y", 40)
    nodes = {n for n, _, _, _ in cyc}
    if nodes != {"X"} or any(q != 2 for _, _, q, _ in cyc):
        fails.append("instr-защита от цикла (X<->Y): %s (ожидался только X с qty_total 2)" % cyc)

    deep = Q.where_used("L45", 40)
    if not deep or max(d for _, d, _, _ in deep) != 40:
        fails.append("потолок глубины CTE: %s (ожидалась глубина 40)" % (deep[:2],))
    if any(n == "L00" for n, _, _, _ in deep):
        fails.append("потолок глубины CTE: узел L00 (50-е звено) попал в результат")

    sm = {(n): (q, mat) for n, _, _, mat, q, _ in Q.material_summary("A", 40)}
    if sm.get("D") != (15, "STEEL") or sm.get("B") != (5, "ALU") or sm.get("C") != (2, ""):
        fails.append("сводная ведомость (material_summary): %s" % sm)

    # маршруты и карточка
    agent_dir = os.path.join(os.path.dirname(HERE), "agent")   # корень Агента (тонкий мост)
    wa = open(os.path.join(HERE, "plm_web_api.py"), encoding="utf-8").read()
    na = open(os.path.join(agent_dir, "plm_nav_api.py"), encoding="utf-8").read()
    js = open(os.path.join(HERE, "ui", "plm", "plm.js"), encoding="utf-8").read()
    for marker in ("/api/plm/where_used", "/api/plm/summary", "dedup_pairs_sql"):
        if marker not in wa:
            fails.append("plm_web_api: нет маркера %s" % marker)
        if marker not in na:
            fails.append("plm_nav_api (прокси/маршрут): нет маркера %s" % marker)
    for marker in ('data-ct="summary"', "'/api/plm/summary?model='", "qty_total"):
        if marker not in js:
            fails.append("карточка /plm/: нет маркера %s" % marker)

    # живой замер read-only по локальной копии базы (шару Z: не трогаем)
    if os.path.isfile(LIVE):
        c = sqlite3.connect("file:%s?mode=ro" % LIVE.replace("\\", "/"), uri=True)
        try:
            old = c.execute("SELECT SUM(qty) FROM links WHERE parent=? AND kind='состав'",
                            ("000-CHERVYAK1-00",)).fetchone()[0]
            new = c.execute("SELECT SUM(q) FROM (SELECT MAX(qty) AS q FROM links WHERE parent=? "
                            "AND kind='состав' GROUP BY child)", ("000-CHERVYAK1-00",)).fetchone()[0]
            if new != 1381:
                fails.append("живой замер 000-CHERVYAK1-00: дедуп = %s (ожидалось 1381)" % new)
            if old != 2762:
                fails.append("живой замер 000-CHERVYAK1-00: старый счёт = %s (справка, ожидалось 2762)" % old)
            print("OK живой замер: SUM=%s -> дедуп=%s" % (old, new))
        finally:
            c.close()
    else:
        print("OK живой замер пропущен: нет локальной копии базы")

    for name, check in (("дедуп plm_children", kids.get("B") == 5 and kids.get("C") == 2),
                        ("дедуп plm_parents", par.get("A") == 5),
                        ("where_used (перемножение)", wu == {("B", 1, 3), ("A", 2, 15)}),
                        ("instr-защита цикла", nodes == {"X"}),
                        ("потолок глубины", deep and max(d for _, d, _, _ in deep) == 40),
                        ("сводная ведомость", sm.get("D") == (15, "STEEL"))):
        print("OK %s" % name if check else "FAIL %s" % name)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("")
print("ИТОГ: " + ("ОК — дедуп qty и многоуровневый Where-Used V241 (Этап 1) работают"
                  if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))
sys.exit(1 if fails else 0)
