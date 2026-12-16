# -*- coding: utf-8 -*-
r"""Тест V247 (E2): mesh_builder — парсеры, набросок, свежесть mtime/sha256.

Проверяет: parse_wrl/parse_obj/parse_stl (синтетика), автономный набросок из
байтовых экстракторов на `z1.prt` (приёмка скилла §0ж: 2 полилинии 28/26,
первая точка (3051.126, 423.432, 528.280)), таблица `mesh_blobs` в свежей базе,
store_scan_mesh:sidecar → запись; повтор без изменений → свежесть (пересборки нет);
изменение sidecar → пересборка; приоритет creo_vrml > sketch.
Z: не трогает. Боевая база не открывается. Песочница — %TEMP%\kilo\mesh_v247.
Выход: 0 — ок, 1 — провал.
"""
import os
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
import engine as E                # noqa: E402
import mesh_builder as MB         # noqa: E402
import mesh_codec as MC           # noqa: E402
import plm_parse                  # noqa: E402

FAILS = []
SANDBOX = os.path.join(tempfile.gettempdir(), "kilo", "mesh_v247")
os.makedirs(SANDBOX, exist_ok=True)


def check(name, cond, note=""):
    if cond:
        print("OK   %s%s" % (name, (" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL %s%s" % (name, (" (%s)" % note) if note else ""))


check("1. %TEMP% на D: (или тестовая папка дома)",
      os.path.splitdrive(MB.temp_base())[0].upper() == "D:", MB.temp_base())

# ── парсеры (синтетика) ───────────────────────────────────────────────────────
wrl = '#VRML V2.0 utf3\nShape{Appearance{N{p[0 0 0  1 0 0  1 1 0]}}} ' \
      'IndexedFaceSet{coordIndex[0 1 2 -1 1 3 2 -1] point[0 0 0  1 0 0  1 1 0  0 1 0]}'
d = MB.parse_wrl(wrl)
check("2. parse_wrl: 4 вершины / 2 грани", d and len(d["verts"]) == 4 and len(d["faces"]) == 2, str(d))
d2 = MB.parse_obj("v 0 0 0\nv 1 0 0\nv 1 1 0\nf 1 2 3")
check("3. parse_obj: 3 вершины / 1 грань", d2 and len(d2["verts"]) == 3 and len(d2["faces"]) == 1, str(d2))
import struct as _s
stl = b"\x00" * 80 + (1).to_bytes(4, "little") + (b"\x00" * 12 +
        _s.pack("<3f", 0, 0, 0) + _s.pack("<3f", 1, 0, 0) + _s.pack("<3f", 0, 1, 0)) + b"\x00\x00"
d3 = MB.parse_stl(stl)
check("4. parse_stl (бинарный): 3 вершины / 1 грань", d3 and len(d3["verts"]) == 3 and len(d3["faces"]) == 1, str(d3))

# ── набросок без Creo на z1.prt (приёмка §0ж) ────────────────────────────────
z1 = r"D:\AI\PROBA\jlink\z1.prt"
if os.path.isfile(z1):
    raw = plm_parse.read_bytes(z1, 60)
    sk = MB.sketch(z1, raw)
    ok_pts = bool(sk) and sorted(len(l) for l in sk["lines"]) == [26, 28]
    first = sk["verts"][sk["lines"][0][0]] if sk else None
    ok_first = first and abs(first[0] - 3051.126) < 0.01 and abs(first[1] - 423.432) < 0.01 \
        and abs(first[2] - 528.280) < 0.01
    check("5. набросок z1.prt: 2 полилинии (28/26)", ok_pts, str(sorted(len(l) for l in sk["lines"])) if sk else "нет raw")
    check("6. набросок z1.prt: первая точка по приёмке §0ж", bool(ok_first), str(first))
else:
    check("5. z1.prt для наброска существует", False, z1)
    check("6. набросок z1.prt", False, "файл пропущен")

# ──mesh_blobs + свежесть на песочной базе ────────────────────────────────────
db = os.path.join(SANDBOX, "test.db")
con = E.connect(db=db)
con.row_factory = sqlite3.Row
tbl = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
check("7. `mesh_blobs` в свежей базе", "mesh_blobs" in tbl, "%d таблиц" % len(tbl))

model_dir = os.path.join(SANDBOX, "models")
os.makedirs(model_dir, exist_ok=True)
p1 = os.path.join(model_dir, "pin001.prt.1")
open(p1, "wb").write(b"fake prt bytes")
p1w = os.path.splitext(p1)[0] + ".wrl"
open(p1w, "w", encoding="utf-8").write(wrl)
row, fresh = MB.store_scan_mesh(con, p1)
check("8. store_scan_mesh записал ячейку (sidecar)", row and row["source"] == "sidecar" and row["size"] > 0,
      str(dict(row))[:120] if row else "нет строки")
row2, fresh2 = MB.store_scan_mesh(con, p1)
check("9. повтор без изменений — свежесть, пересборки нет", fresh2 and row2 and row2["id"] == row["id"])

# ── изменение sidecar — пересборка ───────────────────────────────────────────
open(p1w, "w", encoding="utf-8").write(wrl.replace("0 1 0]", "0 1 0 1 1 1]"))
row3, fresh3 = MB.store_scan_mesh(con, p1)
check("10. изменённый sidecar — пересборка (не свежесть)", not fresh3 and row3 and row3["n_verts"] == 5,
      "fresh=%s n_verts=%s→%s" % (fresh3, row["n_verts"], row3["n_verts"] if row3 else None))

# ── приоритет: creo_vrml не перетирается наброском ───────────────────────────
p2 = os.path.join(model_dir, "pin002.prt.1")
open(p2, "wb").write(b"fake prt bytes")
mesh_sk = {"verts": [(0, 0, 0), (1, 0, 0)], "faces": [], "lines": [[0, 1]], "source": "sketch"}
mesh_cr = {"verts": [(0, 0, 0), (1, 0, 0), (0, 1, 0)], "faces": [(0, 1, 2)], "lines": [], "source": "creo_vrml"}
r_cr = MB.store(con, p2, "PIN002", mesh_cr)
r_sk = MB.store(con, p2, "PIN002", mesh_sk)
check("11. приоритет creo_vrml сохранён (набросок не перезаписал)", r_sk["source"] == "creo_vrml",
      r_sk["source"])
back = MC.decode(r_cr["blob"])
check("12. BLOB читается кодеком", back["n_verts"] == 3 and back["n_faces"] == 1)

con.close()
print("")
print("ИТОГ: " + ("ВСЁ ОК" if not FAILS else "ПРОВАЛЫ: " + ", ".join(FAILS)))
sys.exit(0 if not FAILS else 1)
