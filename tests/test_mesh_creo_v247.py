# -*- coding: utf-8 -*-
r"""Тест V247 (E4): точный путь построителя — скрытый CREO через creo_export.bat.

Проверяет: bat-эталон §0д на месте, рабочая папка — `%TEMP%` на `D:` (на `Z:` не пишем),
при незапущенном CREO `build_via_creo` честно возвращает None без падения,
`build()` на `.prt` без sidecar не роняет процесс (набросок или None).
Z: не трогает. Инлайн `python -c` не использует. Выход: 0 — ок, 1 — провал.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import mesh_builder as MB   # noqa: E402

FAILS = []
SANDBOX = os.path.join(tempfile.gettempdir(), "kilo", "mesh_creo_v247")
os.makedirs(SANDBOX, exist_ok=True)


def check(name, cond, note=""):
    if cond:
        print("OK   %s%s" % (name, (" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL %s%s" % (name, (" (%s)" % note) if note else ""))


check("1. эталонный bat §0д на месте", os.path.isfile(MB.CREO_EXPORT_BAT), MB.CREO_EXPORT_BAT)
check("2. папка сборки — %TEMP% на D: (не Z:)", os.path.splitdrive(MB.temp_base())[0].upper() == "D:",
      MB.temp_base())

xtui = subprocess.run(["tasklist", "/FI", "IMAGENAME eq xtui.exe"], capture_output=True,
                      text=True, encoding="utf-8", errors="replace", timeout=30).stdout
creo_alive = "xtui" in xtui.lower()

src = r"D:\AI\PROBA\jlink\g4751.prt"
cp = os.path.join(SANDBOX, "g4751.prt")
try:
    import shutil
    shutil.copy2(src, cp)
except OSError:
    check("3. копия модели в песочницу", False, src)
    print("")
    print("ИТОГ: ПРОВАЛЫ: " + ", ".join(FAILS))
    sys.exit(1)
check("3. копия модели в песочницу на D:", os.path.isfile(cp), cp)

if creo_alive:
    mesh = MB.build_via_creo(cp)
    check("4. CREO запущен: экспорт VRML → mesh (эталон g4751: 589 вершин)",
          bool(mesh) and mesh["source"] == "creo_vrml" and len(mesh["verts"]) == 589,
          str(len(mesh["verts"])) if mesh else "нет mesh")
else:
    mesh = MB.build_via_creo(cp)
    check("4. CREO не запущен: build_via_creo не падает (честный None или mesh)",
          mesh is None or (mesh["source"] == "creo_vrml" and len(mesh["verts"]) > 0),
          "xtui.exe нет; mesh=%s" % (len(mesh["verts"]) if mesh else None))

sk = MB.build(cp)
check("5. build() без CREO не роняет процесс", sk is None or sk.get("source") in ("sketch", "sidecar"),
      str(sk.get("source")) if sk else "None")

print("")
print("ИТОГ: " + ("ВСЁ ОК" if not FAILS else "ПРОВАЛЫ: " + ", ".join(FAILS)))
sys.exit(0 if not FAILS else 1)
