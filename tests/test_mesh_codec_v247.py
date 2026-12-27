# -*- coding: utf-8 -*-
r"""Тест V247 (E1): mesh_codec — ультра-сжатая ячейка .s3d.

Проверяет: roundtrip сетки, точность int16-квантования < 0.01 мм при габарите
до 1310 мм, флаг F32 для крупного габарита, компактность structured-сетки
(589 вершин / 830 граней — как g4751) в пределах 12 КБ, полилинии, повреждённый вход.
Z: не трогает. Инлайн `python -c` не использует. Выход: 0 — ок, 1 — провал.
"""
import os
import random
import sys

try:  # Windows-консоль cp1251/cp1252: печатаем UTF-8, но без жёсткого краша
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
except Exception as e:  # noqa: BLE001 — консоль cp1251 не должна ронять вывод
    print("WARN: stdout reconfigure: %s" % e, file=sys.stderr)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import mesh_codec as C   # noqa: E402

FAILS = []


def check(name, cond, note=""):
    if cond:
        print("OK   %s%s" % (name, (" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL %s%s" % (name, (" (%s)" % note) if note else ""))


# ── 1) случайная сетка ~200 мм: roundtrip и точность ────────────────────────
rnd = random.Random(247)
verts = [(rnd.uniform(-100, 100), rnd.uniform(-60, 90), rnd.uniform(-40, 120))
         for _ in range(900)]
faces = [(i, (i + 1) % 900, (i + 123) % 900) for i in range(1200)]
lines = [[i, i + 1, i + 2] for i in range(0, 300, 3)]
blob = C.encode(verts, faces, lines)
d = C.decode(blob)
check("1. roundtrip: счётчики совпали",
      d["n_verts"] == 900 and d["n_faces"] == 1200 and d["n_lines"] == 100, str(d["size"]))
err = max(max(abs(d["verts"][i][a] - verts[i][a]) for a in range(3)) for i in range(900))
check("2. точность int16 < 0.01 мм", err < 0.01, "max error = %.6f мм" % err)
check("3. грани восстановлены точно", d["faces"] == faces)
check("4. полилинии восстановлены точно", [tuple(l) for l in lines] == d["lines"])

# ── 2) structured-сетка ~589 вершин / 830 граней (как g4751) ─────────────────
gx = gy = 25
gverts = []
for j in range(gy):
    for i in range(gx):
        ang = (i / (gx - 1)) * 3.14159
        r = 18.0
        gverts.append((r * (i / (gx - 1) - 0.5) * 2, r * j / (gy - 1) * 2 - 24.0,
                       10.0 * (1 - (2.0 * j / (gy - 1) - 1) ** 2)))
gfaces = []
for j in range(gy - 1):
    for i in range(gx - 1):
        a = j * gx + i
        b = a + 1
        c2 = a + gx
        d2 = c2 + 1
        gfaces += [(a, b, c2), (b, d2, c2)]
gfaces = gfaces[:830]
gblob = C.encode(gverts, gfaces)
check("5. structured-сетка уложилась в 12 КБ", len(gblob) <= 12288, "%d байт" % len(gblob))
gd = C.decode(gblob)
gerr = max(max(abs(gd["verts"][i][a] - gverts[i][a]) for a in range(3)) for i in range(len(gverts)))
check("6. structured roundtrip точен", gd["n_faces"] == 830 and gerr < 0.01, "%.6f мм" % gerr)

# ── 3) крупный габарит (>1310 мм) — флаг F32 ─────────────────────────────────
big = [(rnd.uniform(-1500, 1500), rnd.uniform(0, 1400), rnd.uniform(0, 2000))
       for _ in range(120)]
bblob = C.encode(big)
bd = C.decode(bblob)
berr = max(max(abs(bd["verts"][i][a] - big[i][a]) for a in range(3)) for i in range(120))
check("7. крупный габарит — флаг F32 и точность < 0.01", bd["flag"] == C.FLAG_F32 and berr < 0.01,
      "error=%.7f" % berr)
check("8. порог точности honesty (span в метрах, как в mesh)", C.accuracy_mm(1.310) < 0.01 and C.accuracy_mm(1.400) >= 0.01,
      "1.310 м→%.6f / 1.400 м→%.6f" % (C.accuracy_mm(1.310), C.accuracy_mm(1.400)))

# ── 4) повреждённый вход ─────────────────────────────────────────────────────
try:
    C.decode(b"XYZ9garbage")
    check("9. битый вход — ValueError", False, "не бросил")
except ValueError:
    check("9. битый вход — ValueError", True)
try:
    C.encode([])
    check("10. пустая сетка — ValueError", False, "не бросил")
except ValueError:
    check("10. пустая сетка — ValueError", True)

# ── 5) S3D4: инстансы и explode-состояния (сборка) ──────────────────────────
def tf_close(a, b):
    return all(abs(x - y) < 1e-6 for x, y in zip(a, b))

insts = [{"name": "top/feature_1/prt_10", "tf": [12.5, -3.0, 40.0, 0.0, 0.0, 1.0, 0.785398]},
         {"name": "top/sub_assy/shell_2", "tf": [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]}]
states = [{"name": "state_1", "entries": [{"inst": 0, "tf": [100.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0]}]},
          {"name": "state_2", "entries": [{"inst": 0, "tf": [300.0, 50.0, -20.0, 0.0, 0.0, 1.0, 1.570796]},
                                          {"inst": 1, "tf": [150.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]}]}]
b4 = C.encode(verts, faces, lines, instances=insts, states=states)
check("11. S3D4 magic", b4[:4] == b"S3D4")
d4 = C.decode(b4)
check("12. S3D4 roundtrip инстансы", len(d4["instances"]) == 2
      and d4["instances"][0]["name"] == insts[0]["name"]
      and d4["instances"][1]["name"] == insts[1]["name"]
      and tf_close(d4["instances"][0]["tf"], insts[0]["tf"])
      and tf_close(d4["instances"][1]["tf"], insts[1]["tf"]))
check("13. S3D4 roundtrip explode-состояния", len(d4["explode_states"]) == 2
      and [s["name"] for s in d4["explode_states"]] == ["state_1", "state_2"]
      and len(d4["explode_states"][0]["entries"]) == 1
      and len(d4["explode_states"][1]["entries"]) == 2
      and d4["explode_states"][1]["entries"][0]["inst"] == 0
      and d4["explode_states"][1]["entries"][1]["inst"] == 1
      and tf_close(d4["explode_states"][0]["entries"][0]["tf"], states[0]["entries"][0]["tf"])
      and tf_close(d4["explode_states"][1]["entries"][1]["tf"], states[1]["entries"][1]["tf"]))
check("14. S3D4 — базовая payload цела",
      d4["n_verts"] == 900 and d4["n_faces"] == 1200 and d4["n_lines"] == 100)

# ── 6) обратная совместимость S3D1/S3D3 ──────────────────────────────────────
g3 = C.encode(verts, faces, lines, groups=[0, 1] * 600)
d3 = C.decode(g3)
check("15. совместимость S3D3", g3[:4] == b"S3D3" and d3["groups"] == [0, 1] * 600
      and d3["instances"] == [] and d3["explode_states"] == [])
d1 = C.decode(blob)
check("16. совместимость S3D1", blob[:4] == b"S3D1" and d1["instances"] == []
      and d1["explode_states"] == [] and d1["n_groups"] == 0)
try:
    bbad = C.encode(verts, states=[{"name": "x", "entries": [{"inst": 9, "tf": [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]}]}])
    C.decode(bbad)
    check("17. индекс инстанса вне диапазона — ValueError", False, "не бросил")
except ValueError:
    check("17. индекс инстанса вне диапазона — ValueError", True)

fi = [0, -1, 2, -1, 1]
b5 = C.encode(verts, faces, lines, instances=insts, states=states, face_inst=fi)
d5 = C.decode(b5)
check("18. face_inst round-trip (включая -1)", d5["face_inst"] == fi)
d5b = C.decode(C.encode(verts, faces, lines, instances=insts, states=states))
check("19. S3D4 без face_inst — пустой список", d5b["face_inst"] == []
      and d5["n_faces"] == 1200 and d5["instances"][1]["name"] == insts[1]["name"])
check("20. правило zigzag", ((-1 << 1) ^ (-1 >> 63)) == 1 and ((2 << 1) ^ (2 >> 63)) == 4
      and (1 >> 1) ^ -(1 & 1) == -1 and (4 >> 1) ^ -(4 & 1) == 2)

print("")
print("ИТОГ: " + ("ВСЁ ОК" if not FAILS else "ПРОВАЛЫ: " + ", ".join(FAILS)))
sys.exit(0 if not FAILS else 1)
