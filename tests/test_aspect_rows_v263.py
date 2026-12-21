# -*- coding: utf-8 -*-
r"""Тест V263: aspect делит экранную строку матрицы, а не столбец модельной оси X.

Проверяет: `uniformMatrix4fv(..., false, arr)` / `uniformMatrix3fv(..., false, arr)` читают
`arr` как column-major, поэтому строка `gl_Position.x` — это позиции arr[0], arr[4], arr[8]
(для mat3 — arr[0], arr[3], arr[6]). Значит `sxM = zoom*extF/aspect` обязан стоять на этих
позициях одним множителем для всей строки. Прежняя группировка по столбцам (sxM на записях
элемента 0,3,6 в первых позициях) делит aspect по модельной оси X => при повороте деталь
растягивается. Тест считает габарит диаметра цилиндра при 0° и 60°, сверяет постоянство для
правильной группировки и расхождение для прежней, затем читает живые файлы вьюверов и
проверяет порядок записей. Z: не меняет. Выход: 0 — ок, 1 — провал.
"""
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)

W, H = 940, 760
RAD = 0.10
NPTS = 181
ET_F = [-0.5773503, -0.5773503, -0.5773503]
ET_UP = [0, 0, 1]
ASPECT = W / H

FILES = [
    ("html", r"Z:\PTC\Каталоги (сборки, деталировка...)\000_АВТОМАТИЗАЦИЯ\Просмотр_3D.html", 4),
    ("php", r"Z:\PTC\Каталоги (сборки, деталировка...)\000_АВТОМАТИЗАЦИЯ\WP_СНИППЕТ_3D_ПЛЕЕР.php", 4),
    ("js", r"D:\AI\tools\plm_reader\ui\plm\widget3d.js", 3),
]

FAILS = []


def check(name, cond, note=""):
    if cond:
        print("OK   %s%s" % (name, (" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL %s%s" % (name, (" (%s)" % note) if note else ""))


def qmat(q):
    x, y, z, w = q
    return [1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w),
            2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w),
            2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)]


def cross3(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def qfromm3(m):
    t = m[0] + m[4] + m[8]
    if t > 0:
        s = math.sqrt(1 + t) * 2
        return [(m[7] - m[5]) / s, (m[2] - m[6]) / s, (m[3] - m[1]) / s, s / 4]
    if m[0] > m[4] and m[0] > m[8]:
        s1 = math.sqrt(1 + m[0] - m[4] - m[8]) * 2
        return [s1 / 4, (m[1] + m[3]) / s1, (m[2] + m[6]) / s1, (m[5] - m[7]) / s1]
    if m[4] > m[8]:
        s2 = math.sqrt(1 + m[4] - m[0] - m[8]) * 2
        return [(m[1] + m[3]) / s2, s2 / 4, (m[5] + m[7]) / s2, (m[2] - m[6]) / s2]
    s3 = math.sqrt(1 + m[8] - m[0] - m[4]) * 2
    return [(m[2] + m[6]) / s3, (m[5] + m[7]) / s3, s3 / 4, (m[3] - m[1]) / s3]


def qlookat(f, up):
    L = math.sqrt(f[0] ** 2 + f[1] ** 2 + f[2] ** 2)
    f = [f[0] / L, f[1] / L, f[2] / L]
    r = cross3(f, up)
    rl = math.sqrt(r[0] ** 2 + r[1] ** 2 + r[2] ** 2)
    r = [r[0] / rl, r[1] / rl, r[2] / rl]
    u = cross3(r, f)
    n = cross3(r, u)
    return qfromm3([r[0], r[1], r[2], u[0], u[1], u[2], n[0], n[1], n[2]])


def qconj(q):
    return [-q[0], -q[1], -q[2], q[3]]


def roty(v, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return [v[0] * c + v[2] * s, v[1], -v[0] * s + v[2] * c]


def order(n, mode):
    """порядок записей literal: rows = элемент по индексу, cols = группировка по столбцам"""
    if mode == "rows":
        seq = list(range(9))
    else:
        seq = [0, 3, 6, 1, 4, 7, 2, 5, 8]
    if n == 3:
        return seq
    out = []
    for c in range(3):
        for r in range(3):
            out.append(seq[c * 3 + r] if mode == "rows" else seq[c * 3 + r])
        out.append(None)
    out += [None, None, None]
    return out


def factor(elem, mode):
    return [1.0 / ASPECT, 1.0, 1.0][elem % 3]


def chord(n, mode, deg, scale):
    q = qconj(qlookat(roty(ET_F, deg), ET_UP))
    a = qmat(q)
    arr = []
    for elem in order(n, mode):
        arr.append(0.0 if elem is None else a[elem] * factor(elem, mode))
    r0 = [arr[c * n + 0] for c in range(n)]
    r1 = [arr[c * n + 1] for c in range(n)]
    pts = []
    for i in range(NPTS):
        t = 2 * math.pi * i / NPTS
        p = [RAD * math.cos(t), RAD * math.sin(t), 0]
        pts.append([sum(r0[k] * p[k] for k in range(3)) * scale * W / 2,
                    sum(r1[k] * p[k] for k in range(3)) * scale * H / 2])
    best = 0.0
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            best = max(best, math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1]))
    return best


def main():
    ideal = 2 * RAD * (H / 2)
    g0, g60 = chord(4, "rows", 0, 1.0), chord(4, "rows", 60, 1.0)
    b0, b60 = chord(4, "cols", 0, 1.0), chord(4, "cols", 60, 1.0)
    check("1. строки: габарит диаметра постоянен при 0° и 60°", abs(g0 - g60) < 0.01,
          "%.3f / %.3f px" % (g0, g60))
    check("2. строки: габарит равен идеалу изотропной проекции", abs(g0 - ideal) < 0.01,
          "ideal=%.3f, fact=%.3f" % (ideal, g0))
    check("3. прежняя группировка по столбцам тянет модель при повороте", abs(b60 - b0) > 1.0,
          "%.3f -> %.3f px (+%.2f%%)" % (b0, b60, 100 * (b60 / b0 - 1)))
    j0, j60 = chord(3, "rows", 0, 0.42), chord(3, "rows", 60, 0.42)
    jc0, jc60 = chord(3, "cols", 0, 0.42), chord(3, "cols", 60, 0.42)
    check("4. mat3 по строкам: габарит постоянен", abs(j0 - j60) < 0.01,
          "%.3f / %.3f px" % (j0, j60))
    check("5. mat3 по столбцам (как было) — габарит не постоянен", abs(jc60 - jc0) > 0.5,
          "%.3f -> %.3f px" % (jc0, jc60))

    for name, path, n in FILES:
        if not os.path.exists(path):
            print("SKIP файл недоступен: %s" % path)
            continue
        text = open(path, "r", encoding="utf-8").read()
        m = None
        for mm in re.finditer(r"new Float32Array\(\[([\s\S]*?)\]\)", text):
            if "sxM" in mm.group(1):
                m = mm
                break
        if not m:
            FAILS.append("6.%s: нет матрицы со sxM" % name)
            print("FAIL 6.%s: нет матрицы со sxM" % name)
            continue
        entries = [x.strip() for x in m.group(1).split(",")]
        step = 4 if n == 4 else 3
        pos = [i for i, e in enumerate(entries) if "sxM" in e]
        want = [i * step for i in range(3)]
        check("6.%s: sxM стоит на позициях экранной строки %s" % (name, want), pos == want,
              "факт %s" % pos)

    if FAILS:
        print("ПРОВАЛЕНО: %d" % len(FAILS))
        sys.exit(1)
    print("ВСЁ ОК")
    sys.exit(0)


if __name__ == "__main__":
    main()
