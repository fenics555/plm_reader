# -*- coding: utf-8 -*-
r"""Тест V265 (шаг 3, нога P10): изоляция ЕДИНОГО дома временных файлов plm_home.tmp_dir().

Проверяет:
  • при `PLM_TMP` дом — свой, НЕ системный %TEMP% Creo;
  • при `PLM_SANDBOX=1` — песочный каталог;
  • `PLM_KEEP_DRAFT=1` — черновик остаётся, без флага удалён вместе с sidecar `-wal`/`-shm`;
  • граница `in_tmp()`: файл вне tmp_dir() не удаляется;
  • самоочистка срабатывает и при исключении в теле `write_folder` (через `finally`);
  • `engine` пользуется тем же домом (`engine._H is plm_home`).
Писатели — только песочница `%TEMP%\kilo\pytest_plm`. Z: и боевая БД не трогаются.
Выход: 0 — ок, 1 — провал.
"""
import os
import shutil
import sys
import tempfile

try:  # Windows-консоль cp1251/cp1252: печатаем UTF-8, но без жёсткого краша
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
except Exception as e:  # noqa: BLE001 — консоль cp1251 не должна ронять вывод
    print("WARN: stdout reconfigure: %s" % e, file=sys.stderr)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)

TEMP_ROOT = os.environ.get("TEMP") or tempfile.gettempdir()
PESOK = os.path.join(TEMP_ROOT, "kilo", "pytest_plm", "tmp_v265_%d" % os.getpid())
TMP_HOME = os.path.join(PESOK, "tmp_home")              # дом tmp_dir() (писатели — только сюда)
SANDBOX_DIR = os.path.join(PESOK, "sandbox")
os.makedirs(TMP_HOME, exist_ok=True)

os.environ.pop("PLM_TMP", None)
os.environ["PLM_SANDBOX"] = "1"
os.environ["PLM_LOG"] = PESOK

import plm_home as PH       # noqa: E402
import plm_scanner as SC    # noqa: E402
import engine as E          # noqa: E402

fails = []


def check(name, ok, val=""):
    print("%-4s %s — %s" % ("OK" if ok else "FAIL", name, val))
    if not ok:
        fails.append(name)


# 1) дефолтный дом и песочница — не системный %TEMP% Creo
check("дом по умолчанию", PH.TMP_HOME == r"D:\AI\tmp\plm_reader", PH.TMP_HOME)
check("песочница по умолчанию", PH.SANDBOX_HOME == r"D:\AI\tmp\plm_reader_sandbox", PH.SANDBOX_HOME)
check("дом != системный %TEMP%", PH.TMP_HOME != TEMP_ROOT and PH.SANDBOX_HOME != TEMP_ROOT,
      "%s | %s | %s" % (PH.TMP_HOME, PH.SANDBOX_HOME, TEMP_ROOT))
check("дом != песочница", PH.TMP_HOME != PH.SANDBOX_HOME, "%s != %s" % (PH.TMP_HOME, PH.SANDBOX_HOME))

# 2) tmp_dir() при PLM_TMP: PLM_SANDBOX=1 — песочный каталог, без флага — дом PLM_TMP
PH.TMP_HOME, PH.SANDBOX_HOME = TMP_HOME, SANDBOX_DIR
check("PLM_SANDBOX=1 → песочный каталог", PH.tmp_dir() == SANDBOX_DIR, PH.tmp_dir())
os.environ["PLM_SANDBOX"] = ""
check("без PLM_SANDBOX → дом PLM_TMP", PH.tmp_dir() == TMP_HOME, PH.tmp_dir())
check("tmp_dir() != системный %TEMP%", PH.tmp_dir() != TEMP_ROOT, PH.tmp_dir())

# 3) черновик сканера — в доме; самоочистка с sidecar`ами
draft = SC.draft_path()
check("draft_path() внутри tmp_dir()", PH.in_tmp(draft), draft)
for f in (draft, draft + "-wal", draft + "-shm"):
    with open(f, "wb") as h:
        h.write(b"x")
os.environ["PLM_KEEP_DRAFT"] = "1"
check("PLM_KEEP_DRAFT=1 — черновик остаётся", PH.remove_tmp(draft) is False and os.path.isfile(draft), draft)
os.environ.pop("PLM_KEEP_DRAFT", None)
check("без флага — черновик удалён", PH.remove_tmp(draft) is True and not os.path.isfile(draft), draft)
check("sidecar -wal удалён", not os.path.isfile(draft + "-wal"), draft + "-wal")
check("sidecar -shm удалён", not os.path.isfile(draft + "-shm"), draft + "-shm")

# 4) граница in_tmp(): вне tmp_dir() не удаляется (файл — в песочнице, но не в доме)
outside = os.path.join(PESOK, "outside.db")
with open(outside, "wb") as h:
    h.write(b"x")
check("вне tmp_dir() — отказ удаления", PH.remove_tmp(outside) is False and os.path.isfile(outside), outside)

# 5) write_folder: обычно удаляет, при PLM_KEEP_DRAFT=1 — оставляет
folder = os.path.join(PESOK, "folder")
os.makedirs(folder, exist_ok=True)
os.environ["PLM_KEEP_DRAFT"] = "1"
d1, _ = SC.write_folder(folder, limit=1)
check("PLM_KEEP_DRAFT=1 → черновик сохранён", d1 and os.path.isfile(d1), d1)
os.environ.pop("PLM_KEEP_DRAFT", None)
d2, _ = SC.write_folder(folder, limit=1)
check("без флага → черновик удалён", d2 and not os.path.isfile(d2), d2)

# 6) самоочистка и при исключении в теле (проверяется `finally`)
real_walk = os.walk
d3 = SC.draft_path()
try:
    def boom(*a, **k):
        raise RuntimeError("тестовое исключение в теле write_folder")
    os.walk = boom
    try:
        SC.write_folder(folder, limit=1)
    except RuntimeError as ex:
        check("исключение из тела дошло до теста", str(ex).startswith("тестовое"), str(ex))
    check("самоочистка в finally при исключении", not os.path.isfile(d3), d3)
finally:
    os.walk = real_walk

check("engine — тот же дом (engine._H is plm_home)", getattr(E, "_H", None) is PH, repr(getattr(E, "_H", None)))
os.environ["PLM_SANDBOX"] = "1"
check("engine tmp_dir() — песочница", E._H.tmp_dir() == SANDBOX_DIR, E._H.tmp_dir())

shutil.rmtree(PESOK, ignore_errors=True)
print("")
print("ИТОГ: " + ("OK" if not fails else "ПРОВАЛ: " + "; ".join(fails)))
sys.exit(1 if fails else 0)
