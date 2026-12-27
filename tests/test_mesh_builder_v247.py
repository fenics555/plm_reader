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

try:  # Windows-консоль cp1251/cp1252: печатаем UTF-8, но без жёсткого краша
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
except Exception as e:  # noqa: BLE001 — консоль cp1251 не должна ронять вывод
    print("WARN: stdout reconfigure: %s" % e, file=sys.stderr)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
import engine as E                # noqa: E402
import mesh_builder as MB         # noqa: E402
import mesh_codec as MC           # noqa: E402
import plm_parse                  # noqa: E402
import explode_collect as EC      # noqa: E402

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

# ── V255: S3D4-разнесёнки (mock, без CREOSON) ──────────────────────────────
def close7(a, b):
    return len(a) == len(b) and all(abs(x - y) < 1e-6 for x, y in zip(a, b))

inst = [{"name": "pin001.prt", "tf": [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]},
        {"name": "pin002.prt", "tf": [5.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]}]
st = [{"name": "BASE", "entries": [{"inst": 0, "tf": [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]},
                                   {"inst": 1, "tf": [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]}]},
      {"name": "JPEG", "entries": [{"inst": 0, "tf": [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]},
                                   {"inst": 1, "tf": [30.0, 0.0, 0.0, 0.0, 1.0, 0.0, 1.5707963267948966]}]}]
blob4 = MC.encode([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)], [(0, 1, 2)],
                  instances=inst, states=st)
b4 = MC.decode(blob4)
check("13. S3D4 round-trip: магия + instances", blob4[:4] == b"S3D4" and b4["instances"] == inst,
      str(b4.get("instances")))
check("14. S3D4 round-trip: states (угол в допуске float32)",
      len(b4["explode_states"]) == 2 and b4["explode_states"][0]["name"] == "BASE" and
      close7(b4["explode_states"][1]["entries"][1]["tf"], st[1]["entries"][1]["tf"]),
      str(b4.get("explode_states")))
wrl_t = ('#VRML V2.0 utf3\nTransform{translation 10 0 0 rotation 0 0 1 1.5707963267948966} '
         'Inline{url ["pin002.prt.wrl"]}')
pairs = EC.vrml_instances(wrl_t)
check("15. vrml_instances: Transform перед Inline",
      len(pairs) == 1 and pairs[0][0] == "pin002.prt.wrl" and
      close7(pairs[0][1], [10.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.5707963267948966]), str(pairs))
check("16. tf7_delta: чистый перевод",
      close7(EC.tf7_delta([1, 2, 3, 0, 0, 1, 0], [4, 2, 3, 0, 0, 1, 0]), [3, 0, 0, 0, 0, 1, 0]),
      str(EC.tf7_delta([1, 2, 3, 0, 0, 1, 0], [4, 2, 3, 0, 0, 1, 0])))
check("17. tf7_delta: единичная матрица → [0,0,0, 0,0,1, 0]",
      EC.tf7_delta([0, 0, 0, 0, 0, 1, 0], [0, 0, 0, 0, 0, 1, 0]) == [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0])
n_before = con.execute("SELECT COUNT(*) FROM mesh_blobs").fetchone()[0]
row0 = MB.store(None, p1, "PIN001", {"verts": [(0.0, 0.0, 0.0)], "faces": [], "lines": [],
                                     "source": "sketch"}, write_db=False)
check("18. store(write_db=False): blob без обращения к `mesh_blobs`",
      row0 and row0["size"] > 0 and row0["blob"][:4] in (b"S3D1", b"S3D2", b"S3D3") and
      con.execute("SELECT COUNT(*) FROM mesh_blobs").fetchone()[0] == n_before,
      "size=%s" % (row0["size"] if row0 else None))
binf = os.path.join(model_dir, "fake.asm.1")
open(binf, "wb").write(b"HDR" + b"\xe3\x8a\x3a\x81\xf4JPEG\x00\x00" +
                        b"\xe3\x8a\x3b\x81\xf4KATALOG\x00\x00" + b"\x81\xf4\x01\x8f\x00")
names = EC.asm_state_names(binf)
check("19. asm_state_names (mock binary): имена из `81 f4 имя 00`, tf=None с НЕТ ДАННЫХ",
      names and [n["name"] for n in names] == ["JPEG", "KATALOG"] and
      all(n["tf"] is None and "НЕТ ДАННЫХ" in n["note"] for n in names), str(names))
wrl_main2 = ('#VRML V2.0 utf3\nTransform{translation 0 0 0 rotation 0 0 1 0} '
             'Inline{url ["c1.wrl"]}\nTransform{translation 5 0 0 rotation 0 0 1 0} '
             'Inline{url ["c2.wrl"]}')
sd = os.path.join(SANDBOX, "mockwrl")
os.makedirs(sd, exist_ok=True)
open(os.path.join(sd, "c1.wrl"), "w", encoding="utf-8").write(wrl)
open(os.path.join(sd, "c2.wrl"), "w", encoding="utf-8").write(wrl)
pairs2 = EC.vrml_instances(wrl_main2)
blocks = EC.face_inst_map(wrl_main2,
                          {os.path.join(sd, "c1.wrl"): wrl, os.path.join(sd, "c2.wrl"): wrl},
                          pairs2)
mm = MB.parse_wrl(wrl_main2, base_dir=sd)
check("20. face_inst: root=-1, блок на каждое Inline-вхождение",
      blocks == [0, 0, 1, 1] and len(blocks) == len(mm["faces"]), str(blocks))
blob5 = MC.encode(mm["verts"], mm["faces"], instances=[{"name": u, "tf": tf} for u, tf in pairs2],
                  states=[{"name": "JPEG", "entries": []}], face_inst=blocks)
d5 = MC.decode(blob5)
check("21. face_inst round-trip: блоки + state без фейков (entries=0)",
      d5["face_inst"] == blocks and len(d5["instances"]) == 2 and
      len(d5["explode_states"]) == 1 and d5["explode_states"][0]["entries"] == [],
      str(d5.get("face_inst")))
r5 = MB.store(None, p2, "PIN002", {"verts": mm["verts"], "faces": mm["faces"], "lines": [],
                                   "source": "creo_vrml"},
              instances=[{"name": u, "tf": tf} for u, tf in pairs2],
              states=[{"name": "JPEG", "entries": []}], face_inst=blocks, write_db=False)
check("22. store с face_inst — S3D4 без обращения к `mesh_blobs`",
      r5 and r5["blob"][:4] == b"S3D4" and MC.decode(r5["blob"])["face_inst"] == blocks and
      con.execute("SELECT COUNT(*) FROM mesh_blobs").fetchone()[0] == n_before,
      str(r5 and r5["blob"][:4]))

con.close()
print("")
print("ИТОГ: " + ("ВСЁ ОК" if not FAILS else "ПРОВАЛЫ: " + ", ".join(FAILS)))
sys.exit(0 if not FAILS else 1)
