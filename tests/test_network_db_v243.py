# -*- coding: utf-8 -*-
r"""Тест V243 (обновлён V266, нога P16): искусственные блокировки дисков сняты.

Дом правила V266 — `engine.network_blocked()`: всегда False, env-гейтов
(`PLM_ALLOW_NETWORK_DB` / `PLM_ALLOW_Z`) больше нет; функция сохранена только как
публичный API для делегатов: `plm_web_api`, `analog_index_worker`,
`geo_similarity_worker`, `features_backfill_worker`. Сканируется ровно то, что
указано в `folders`. Z: НЕ открывается — проверяется только классификация.
Песочница — %TEMP%\kilo\netdb_v243. Выход: 0 — ок, 1 — провал.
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


# V266: ничего не блокируется — что указано в `folders`, то и сканируется.
for path in NETWORK:
    check("не блокируется (гейт снят): %s" % path, not e.network_blocked(path), "house rule engine V266")

check("локальный путь не блокируется", not e.network_blocked(LOCAL), LOCAL)
check("%TEMP% на локальном диске — не блокируется", not e.network_blocked(TEMP_LOCAL), TEMP_LOCAL)
check("чужая буква не блокируется", not e.network_blocked(NET_DRIVE), NET_DRIVE)

os.environ["PLM_NETWORK_DRIVES"] = "Z:,E:"
os.environ["PLM_ALLOW_NETWORK_DB"] = "1"
check("env-гейты ни на что не влияют (заглушка API)", not e.network_blocked(NET_DRIVE), "V266")
del os.environ["PLM_NETWORK_DRIVES"]
del os.environ["PLM_ALLOW_NETWORK_DB"]

for mod, name in ((wa._network_db, "plm_web_api"), (ai._network_db, "analog_index_worker"),
                  (gw._network_db, "geo_similarity_worker"), (fb._network, "features_backfill_worker")):
    check("делегат пропускает UNC (блокировка снята): %s" % name,
          not mod(r"\\server\share\plm_reader\db\plm_reader.db"), "делегат к engine")
    check("делегат пропускает Z:: %s" % name, not mod(r"Z:\PTC\plm_reader.db"), "делегат к engine")

check("делегаты ссылаются на дом правила (нет своих строк-форм)",
      all("network_blocked" in open(os.path.join(HERE, f), encoding="utf-8").read()
          for f in ("plm_web_api.py", "analog_index_worker.py",
                    "geo_similarity_worker.py", "features_backfill_worker.py")),
      "один факт — один дом")

print("ИТОГ: " + ("ВСЁ ОК" if not FAILS else "ПРОВАЛЫ: " + ", ".join(FAILS)))
sys.exit(0 if not FAILS else 1)
