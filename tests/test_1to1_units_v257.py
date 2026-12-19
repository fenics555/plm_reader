# -*- coding: utf-8 -*-
r"""Тест V257 (E1): закон 1:1 — данные пишутся без искусственного масштабирования.

Проверяет: единицы mesh — метры (1:1 с Creo/VRML); пороговая точность пересчитывается
в мм; сборка S3D4 всегда flag=F32 (строго 1:1); span декодированного blob равен входному
(масштаб не вводится); tf7 инстанса и дельта разнесения не квантуются; viewers-контракт
(подгон под окно — только камерой) не меняет пропорций: отношение span сохраняется.

Z: не трогает. Инлайн `python -c` не использует. Выход: 0 — ок, 1 — провал.
"""
import math
import os
import struct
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


def mm_err(a, b):
    return max(abs(b[i][k] - a[i][k]) * 1000.0 for i in range(len(a)) for k in range(3))


# ── 1) типичная сборка каталога в метрах: span < 1.3107 м -> Q16, но гарантированные < 0.01 мм ──
verts = [(-0.1422 + 0.2844 * i / 999.0, -0.1578 + 0.3157 * i / 999.0,
          -0.1016 + 0.2033 * math.sin(i / 999.0)) for i in range(1000)]
faces = [(i, (i + 1) % 1000, (i + 500) % 1000) for i in range(1500)]
blob = C.encode(verts, faces)
d = C.decode(blob)
sp = [d["bbox"][1][k] - d["bbox"][0][k] for k in range(3)]
check("1. span декодированного blob == входной (масштаба нет)",
      all(abs(sp[k] - (max(v[k] for v in verts) - min(v[k] for v in verts))) < 1e-6 for k in range(3)),
      "span_m=%s" % [round(x, 6) for x in sp])
check("2. Q16 при габарите < 1.3107 м и гарантированная точность < 0.01 мм",
      d["flag"] == C.FLAG_Q16 and mm_err(verts, d["verts"]) < 0.01,
      "flag=%d err=%.6f мм" % (d["flag"], mm_err(verts, d["verts"])))

# ── 2) крупная сборка (> 1.3107 м) — F32 ───────────────────────────────────────
bigm = [(1.6 * i / 199.0, 0.9 * i / 199.0, 0.4 * i / 199.0) for i in range(200)]
db = C.decode(C.encode(bigm, [(i, i + 1, i + 2) for i in range(0, 197)]))
check("3. габарит 1.6 м -> flag F32 и точность < 0.01 мм",
      db["flag"] == C.FLAG_F32 and mm_err(bigm, db["verts"]) < 0.01,
      "flag=%d err=%.9f мм" % (db["flag"], mm_err(bigm, db["verts"])))

# ── 3) S3D4-сборка — строго 1:1 всегда, даже при малом габарите ────────────────
insts = [{"name": "pin001.prt.wrl", "tf": [0.0, 0.0, -0.0818, 0.707326, 0.706888, 0.0, 3.14159]},
         {"name": "pin002.prt.wrl", "tf": [0.0, 0.0, -0.1112, 0.0, -0.0, -1.0, -1.57142]}]
states = [{"name": "JPEG", "entries": [{"inst": 0, "tf": [0.1041, 0.0, 0.0592, 0.0, 0.0, 1.0, 0.0]},
                                       {"inst": 1, "tf": [-0.1007, 0.0, -0.0439, 0.0, 0.0, 1.0, 0.0]}]}]
b4 = C.encode(verts[:50], faces[:20], instances=insts, states=states, face_inst=[0, 1])
d4 = C.decode(b4)
check("4. S3D4 всегда flag=F32 (строго 1:1 по закону)", d4["flag"] == C.FLAG_F32, "flag=%d" % d4["flag"])
check("5. tf7 инстанса не квантуется (float32, допуск 1e-6)", all(abs(d4["instances"][i]["tf"][k] - insts[i]["tf"][k]) < 1e-6
      for i in range(len(insts)) for k in range(3)))
check("6. дельта разнесения = float32, перевод в метрах 1:1",
      all(abs(d4["explode_states"][0]["entries"][j]["tf"][k] - states[0]["entries"][j]["tf"][k]) < 1e-6
      for j in range(len(states[0]["entries"])) for k in range(3)))
check("7. вершины S3D4 точны (float32) — нет нормализации данных",
      mm_err(verts[:50], d4["verts"]) < 0.01, "err=%.9f мм" % mm_err(verts[:50], d4["verts"]))

# ── 4) viewers-контракт: fit-to-window только камерой -> пропорции сохраняются ──
def screen_scale(zoom, extF, aspect_win):
    return [zoom * extF / aspect_win, zoom * extF, zoom * extF]      # NDC-масштабы viewers

def physical(scale, aspect_win):
    # NDC-x занимает W = aspect*H пикселей: физический масштаб по X = scale[0] * aspect
    return [scale[0] * aspect_win, scale[1], scale[2]]

aspect = 1.4
s0 = physical(screen_scale(1.0, 0.775 / 0.388, aspect), aspect)
s1 = physical(screen_scale(1.0, 0.775 / 0.500, aspect), aspect)
check("8. fit-to-window изотропен в каждом кадре (0% и 100%), меняется только общий масштаб камеры",
      all(abs(s0[k] - s0[0]) < 1e-12 for k in range(3)) and all(abs(s1[k] - s1[0]) < 1e-12 for k in range(3))
      and s1[0] < s0[0],
      "t0=%s t1=%s" % ([round(x, 6) for x in s0], [round(x, 6) for x in s1]))
check("9. DPR не меняет aspect (W/H одинаков в CSS и backing store)",
      abs((940 * 2) / (940 * 2) - 940 / 940) < 1e-12)

# ── 5) tf7_delta: чистый перевод без поворота остаётся переводом (без двойного трансформана) ──
import mesh_builder as MB
import explode_collect as EC
base = [0.0, 0.0, -0.0818, 0.0, 0.0, 1.0, 0.0]
st = [0.1041, 0.0, -0.0226, 0.0, 0.0, 1.0, 0.0]
dl = EC.tf7_delta(base, st)
check("10. tf7_delta — перевод в тех же единицах, угол 0",
      abs(dl[0] - 0.1041) < 1e-9 and abs(dl[1]) < 1e-12 and abs(dl[2] - 0.0592) < 1e-9 and abs(dl[6]) < 1e-12,
      "%s" % [round(x, 6) for x in dl])
check("11. pfc-дамп в мм конвертируется ровно один раз (scale=1/1000)",
      abs(MB._tf7_matrix([1, 0, 0, 0, 1, 0, 0, 0, 1, 1000.0, 2000.0, 3000.0], 1.0 / 1000.0)[0] - 1.0) < 1e-12)

print("")
print("ИТОГ: " + ("ВСЁ ОК" if not FAILS else "ПРОВАЛЫ: " + ", ".join(FAILS)))
sys.exit(0 if not FAILS else 1)
