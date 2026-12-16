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
check("8. порог точности honesty", C.accuracy_mm(1310) < 0.01 and C.accuracy_mm(1400) >= 0.01,
      "1310→%.6f / 1400→%.6f" % (C.accuracy_mm(1310), C.accuracy_mm(1400)))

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

print("")
print("ИТОГ: " + ("ВСЁ ОК" if not FAILS else "ПРОВАЛЫ: " + ", ".join(FAILS)))
sys.exit(0 if not FAILS else 1)
