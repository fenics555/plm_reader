# -*- coding: utf-8 -*-
r"""Тест V247 (E3): API mesh_blobs + виджет WordPress.

Проверяет: маршруты `/api/plm/mesh/` (JSON), `/raw` (.s3d) и POST `/api/plm/mesh/build`
присутствуют; `mesh_json` читает BLOB из песочной базы; `widget_html` — самодостаточный
HTML (рендерер `widget3d.js` + данные) для карточки товара; absent model — честное
`ok: False`; хук сканера `store_scan_mesh` на месте.
Z: не трогает. Боевая база не открывается. Песочница — %TEMP%\kilo\mesh_api_v247.
Выход: 0 — ок, 1 — провал.
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
import engine as E                # noqa: E402
import mesh_builder as MB         # noqa: E402
import plm_web_api as API         # noqa: E402

FAILS = []
SANDBOX = os.path.join(tempfile.gettempdir(), "kilo", "mesh_api_v247")
os.makedirs(SANDBOX, exist_ok=True)


def check(name, cond, note=""):
    if cond:
        print("OK   %s%s" % (name, (" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL %s%s" % (name, (" (%s)" % note) if note else ""))


db = os.path.join(SANDBOX, "test.db")
con = E.connect(db=db)
con.row_factory = sqlite3.Row
mesh = {"verts": [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 10.0, 0.0), (0.0, 0.0, 10.0)],
        "faces": [(0, 1, 2), (0, 2, 3), (0, 3, 1), (1, 3, 2)], "lines": [[0, 1]], "source": "sidecar"}
MB.store(con, "C:\\sandbox\\pin001.prt.1", "PIN001", mesh)
API.LOCAL_DB = Path(db)

d = API.mesh_json("PIN001")
check("1. mesh_json читает BLOB", d.get("ok") and len(d["verts"]) == 4 and len(d["faces"]) == 4,
      str(d.get("source")))
check("2. bbox в JSON честный", d.get("bbox", {}).get("max") == [10.0, 10.0, 10.0], str(d.get("bbox")))

miss = API.mesh_json("NET-NOGO")
check("3. absent model — честное ok:False", not miss.get("ok") and miss.get("error"), str(miss.get("error")))

w = API.widget_html("PIN001")
check("4. виджет самодостаточный (рендерер + данные)", "MESH3D" in w and "plm3d-c" in w and "PIN001" in w,
      "%d байт" % len(w))
check("5. виджет — это HTML, не JSON-обёртка", w.startswith("<div") and "<script>" in w)

src = open(os.path.join(HERE, "plm_web_api.py"), encoding="utf-8").read()
check("6. маршрут GET `/api/plm/mesh/` на месте", 'p.startswith("/api/plm/mesh/")' in src)
check("7. маршрут POST `/api/plm/mesh/build` на месте", '"/api/plm/mesh/build"' in src)
scanner = open(os.path.join(HERE, "plm_scanner.py"), encoding="utf-8").read()
check("8. хук сканера вызывает store_scan_mesh", "store_scan_mesh" in scanner, "write_item")

con.close()
print("")
print("ИТОГ: " + ("ВСЁ ОК" if not FAILS else "ПРОВАЛЫ: " + ", ".join(FAILS)))
sys.exit(0 if not FAILS else 1)
