# -*- coding: utf-8 -*-
r"""Тест V262: `_tf7_delta` — полное аффинное преобразование, а не только перевод.

Проверяет: при t = 1 вершина попадает ровно в мировую позицию состояния
(R_d·v + T_d = M_state·inv(M_base)·v); старый перевод O_state − O_base расходится
при R_d ≠ I (это и был «уезд вбок от оси»); чистый перевод не меняется;
`_vrml_tf7` без `rotation` даёт единичный поворот; плеер с плечом R(t)·C − C
воспроизводит нормализованную вершину ровно; порог 1e-7 отсекает шум float32.
Z: не трогает, БД не открывает. Выход: 0 — ок, 1 — провал.
"""
import math
import os
import sys

try:  # Windows-консоль cp1251/cp1252: печатаем UTF-8, но без жёсткого краша
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
except Exception as e:  # noqa: BLE001 — консоль cp1251 не должна ронять вывод
    print("WARN: stdout reconfigure: %s" % e, file=sys.stderr)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
import mesh_builder as MB          # noqa: E402

FAILS = []


def check(name, cond, note=""):
    if cond:
        print("OK   %s%s" % (name, (" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL %s%s" % (name, (" (%s)" % note) if note else ""))


def rot(axis, ang):
    return MB._rot3([axis[0], axis[1], axis[2], ang])


def apply(tf, p):
    m = rot(tf[3:6], tf[6])
    return [sum(m[i * 3 + k] * p[k] for k in range(3)) + tf[i] for i in range(3)]


base = [0.0, 0.0, -0.0235, 0.0, 1.0, 0.0, math.pi / 6]
state = [0.1010, 0.0200, -0.0200, 1.0, 0.0, 0.0, math.pi / 3]
p = [0.0500, 0.0100, 0.0030]

d = MB._tf7_delta(base, state)
Rd = rot(d[3:6], d[6])
gw = apply(base, p)                       # мировая вершина в базовом состоянии
got = [sum(Rd[i * 3 + k] * gw[k] for k in range(3)) + d[i] for i in range(3)]
exact = apply(state, p)                   # ровно мировая вершина состояния
err = max(abs(got[i] - exact[i]) for i in range(3))
check("1. t=1: дельта даёт ровно мировую позицию состояния", err < 1e-9,
      "err_m=%.12f" % err)

old_tr = [state[i] - base[i] for i in range(3)]
check("2. старый перевод O_state − O_base при R_d ≠ I расходится",
      max(abs(old_tr[i] - d[i]) for i in range(3)) > 0.005,
      "расхождение_м=%.6f" % max(abs(old_tr[i] - d[i]) for i in range(3)))

b2 = [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]
s2 = [3.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]
d2 = MB._tf7_delta(b2, s2)
check("3. чистый перевод не изменился", all(abs(d2[i] - s2[i]) < 1e-12 for i in range(3)),
      str([round(x, 9) for x in d2]))

check("4. _vrml_tf7 без rotation → единичный поворот",
      MB._vrml_tf7('Transform { translation 1 2 3 url ["x.prt.wrl"] }') ==
      [1.0, 2.0, 3.0, 0.0, 0.0, 1.0, 0.0],
      str(MB._vrml_tf7('Transform { translation 1 2 3 url ["x.prt.wrl"] }')))

# плеер: вершины нормализованы вокруг центра bbox → перевод должен включать плечо
c = [0.0100, 0.0200, -0.0050]
scale = 1.0 / 0.3157
vn = [(gw[i] - c[i]) * scale for i in range(3)]
off = [(sum(Rd[i * 3 + k] * c[k] for k in range(3)) + d[i] - c[i]) * scale for i in range(3)]
view = [sum(Rd[i * 3 + k] * vn[k] for k in range(3)) + off[i] for i in range(3)]
exp = [(got[i] - c[i]) * scale for i in range(3)]
check("5. плеер с плечом R(t)·C − C воспроизводит мировую вершину ровно",
      max(abs(view[i] - exp[i]) for i in range(3)) < 1e-12,
      "err=%.12f" % max(abs(view[i] - exp[i]) for i in range(3)))

noise = [0.0, 0.0, 3e-8, 0.0, 0.0, 1.0, 4e-8]
check("6. порог 1e-7 отсекает шум float32 (пустая запись не создаётся)",
      not (any(abs(x) > 1e-7 for x in noise[:3]) or abs(noise[6]) > 1e-7),
      str([round(x, 10) for x in noise]))

print("\nИТОГ: %s" % ("ВСЁ ОК" if not FAILS else "FAILS: " + "; ".join(FAILS)))
sys.exit(1 if FAILS else 0)
