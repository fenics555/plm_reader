# -*- coding: utf-8 -*-
r"""Тест V243 (долг 2): `_network_db()` закрывает все сетевые/UNC-формы без флага.

Дом правила — `engine.network_blocked()` (флаг `PLM_ALLOW_NETWORK_DB=1` / `PLM_ALLOW_Z=1`);
модули-делегаты: `plm_web_api`, `analog_index_worker`, `geo_similarity_worker`,
`features_backfill_worker`. Проверяются формы: UNC `\\server\share\...`, `//server/...`,
`\\?\Z:\...`, буква `Z:`, чужая буква диска, и снятие блокировки только по флагу.
Z: НЕ открывается — проверяется только классификация пути. Песочница — %TEMP%\kilo\netdb_v243.
Выход: 0 — ок, 1 — провал.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

SANDBOX = os.path.join(tempfile.gettempdir(), "kilo", "netdb_v243")
os.makedirs(SANDBOX, exist_ok=True)

import engine as e                # noqa: E402
import plm_web_api as wa          # noqa: E402
import analog_index_worker as ai  # noqa: E402
import geo_similarity_worker as gw  # noqa: E402
import features_backfill_worker as fb  # noqa: E402

FAILS = []
NETWORK = [
    r"Z:\PTC\plm_reader\db\plm_reader.db",
    r"\\server\share\plm_reader\db\plm_reader.db",
    "//server/share/plm_reader/db/plm_reader.db",
    r"\\?\Z:\PTC\plm_reader\db\plm_reader.db",
]
LOCAL = os.path.join(HERE, "db", "plm_reader.db")
TEMP_LOCAL = os.path.join(SANDBOX, "plm_reader.db")
NET_DRIVE = r"E:\plm_reader\db\plm_reader.db"


def check(name, cond, note=""):
    if cond:
        print("OK   %s%s" % (name, (" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL %s%s" % (name, (" (%s)" % note) if note else ""))


for path in NETWORK:
    check("блок без флага: %s" % path, e.network_blocked(path), "house rule engine")

check("локальный путь не блокируется", not e.network_blocked(LOCAL), LOCAL)
check("%TEMP% на локальном диске — не сеть", not e.network_blocked(TEMP_LOCAL), TEMP_LOCAL)

os.environ["PLM_NETWORK_DRIVES"] = "Z:,E:"
check("сетевая буква из PLM_NETWORK_DRIVES блокируется", e.network_blocked(NET_DRIVE), NET_DRIVE)
os.environ["PLM_ALLOW_NETWORK_DB"] = "1"
for path in NETWORK + [NET_DRIVE]:
    check("по флагу разрешён: %s" % path, not e.network_blocked(path), "flag=1")
del os.environ["PLM_ALLOW_NETWORK_DB"]
del os.environ["PLM_NETWORK_DRIVES"]
check("без PLM_NETWORK_DRIVES чужая буква не считается сетью", not e.network_blocked(NET_DRIVE),
      "по умолчанию только Z:")

for mod, name in ((wa._network_db, "plm_web_api"), (ai._network_db, "analog_index_worker"),
                  (gw._network_db, "geo_similarity_worker"), (fb._network, "features_backfill_worker")):
    check("делегат блокирует UNC: %s" % name,
          mod(r"\\server\share\plm_reader\db\plm_reader.db"), "делегат к engine")
    check("делегат блокирует Z:: %s" % name, mod(r"Z:\PTC\plm_reader.db"), "делегат к engine")

os.environ["PLM_ALLOW_NETWORK_DB"] = "1"
check("делегат пропускает по флагу (analog)", not ai._network_db(r"Z:\PTC\plm_reader.db"), "flag=1")
check("делегат пропускает по флагу (geo)", not gw._network_db(r"\\server\share\db\plm_reader.db"), "flag=1")
del os.environ["PLM_ALLOW_NETWORK_DB"]

check("делегаты ссылаются на дом правила (нет своих строк-форм)",
      all("network_blocked" in open(os.path.join(HERE, f), encoding="utf-8").read()
          for f in ("plm_web_api.py", "analog_index_worker.py",
                    "geo_similarity_worker.py", "features_backfill_worker.py")),
      "один факт — один дом")

print("ИТОГ: " + ("ВСЁ ОК" if not FAILS else "ПРОВАЛЫ: " + ", ".join(FAILS)))
sys.exit(0 if not FAILS else 1)
