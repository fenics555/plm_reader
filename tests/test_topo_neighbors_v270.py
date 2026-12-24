# -*- coding: utf-8 -*-
"""test_topo_neighbors_v270.py — P6: ЕДИНЫЙ источник соседей (plm_graph.topo_neighbors).

Проверяет два пути по каноническому коду:
  1) `graph_edges` непусто — соседи берутся из рёбер в ОБЕ стороны (from/to);
  2) `graph_edges` пусто — fallback на `links` (parent/child).
Пишет ТОЛЬКО в память (sqlite3 :memory:), файлов не создаёт. Выход: 0 — ОК, 1 — провал.
"""
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


def _db(with_edges, with_links):
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE graph_edges (\"from\" TEXT, \"to\" TEXT, kind TEXT)")
    con.execute("CREATE TABLE links (parent TEXT, child TEXT)")
    for a, b in with_edges:
        con.execute("INSERT INTO graph_edges VALUES (?,?,?)", (a, b, "asm_comp"))
    for a, b in with_links:
        con.execute("INSERT INTO links VALUES (?,?)", (a, b))
    return con


def test_graph_edges():
    from plm_graph import topo_neighbors
    con = _db([("A", "B"), ("C", "A")], [("X", "A")])
    got = topo_neighbors(con, "A")
    want = {"B", "C"}
    assert got == want, "graph_edges: got=%r want=%r" % (got, want)


def test_fallback_links():
    from plm_graph import topo_neighbors
    con = _db([], [("A", "B"), ("C", "A")])
    got = topo_neighbors(con, "A")
    want = {"B", "C"}
    assert got == want, "links fallback: got=%r want=%r" % (got, want)


def main():
    fails = []
    for name, fn in (("graph_edges", test_graph_edges), ("fallback links", test_fallback_links)):
        try:
            fn()
            print("%-24s OK" % name)
        except AssertionError as e:
            print("%-24s FAIL %s" % (name, e))
            fails.append(name)
    print("")
    if fails:
        print("ИТОГ: ПРОВАЛЫ: %s" % ", ".join(fails))
        return 1
    print("ИТОГ: ОК — оба пути соседей (graph_edges + links)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
