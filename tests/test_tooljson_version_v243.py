# -*- coding: utf-8 -*-
r"""Тест V243 (долг 3): единый источник версии — APP_VERSION -> tool.json -> version.json.

Проверяет:
  • `make_version_json.py` читает версию из `APP_VERSION` (plm_reader.py) и синхронизирует
    поле `version` в `tool.json` (`sync_tool_json`), без ручного рассинхрона;
  • `--verify` ловит расхождение версии tool.json с манифестом;
  • фактический `tool.json` на диске уже сходится с APP_VERSION.
Ничего в рабочем дереве не меняет: работает на копии tool.json в %TEMP%\kilo\tooljson_v243.
Z: не трогает. Выход: 0 — ок, 1 — провал.
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

SANDBOX = os.path.join(tempfile.gettempdir(), "kilo", "tooljson_v243")
os.makedirs(SANDBOX, exist_ok=True)

import make_version_json as mvj  # noqa: E402

FAILS = []


def check(name, cond, note=""):
    if cond:
        print("OK   %s%s" % (name, (" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL %s%s" % (name, (" (%s)" % note) if note else ""))


ver, num = mvj.current_version()
real_tool = json.load(open(os.path.join(HERE, "tool.json"), encoding="utf-8"))
check("1. tool.json на диске сходится с APP_VERSION", real_tool.get("version") == ver,
      "tool.json=%s APP_VERSION=%s" % (real_tool.get("version"), ver))

copy = os.path.join(SANDBOX, "tool.json")
shutil.copyfile(os.path.join(HERE, "tool.json"), copy)
data = json.load(open(copy, encoding="utf-8"))
data["version"] = "V999"
with open(copy, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)

msg = mvj.sync_tool_json(ver, copy)
after = json.load(open(copy, encoding="utf-8"))
check("2. sync_tool_json чинит рассинхрон", after.get("version") == ver,
      "было V999 -> %s" % after.get("version"))
check("3. повторная синхронизация ничего не пишет", mvj.sync_tool_json(ver, copy) is None,
      "уже сходится")

man = os.path.join(SANDBOX, "version.json")
with open(man, "w", encoding="utf-8") as f:
    json.dump({"version": ver, "files": {}}, f, ensure_ascii=False)

real_here = mvj.HERE
mvj.HERE = SANDBOX
data["version"] = "V999"
with open(copy, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
bad = mvj.verify(man)
check("4. --verify ловит расхождение tool.json", any("tool.json" in x for x in bad), str(bad))
mvj.sync_tool_json(ver, copy)
bad2 = mvj.verify(man)
check("5. после синхронизации --verify чист", not bad2, str(bad2))
mvj.HERE = real_here

src = open(os.path.join(HERE, "make_version_json.py"), encoding="utf-8").read()
check("6. main() вызывает sync_tool_json (один источник)", "sync_tool_json(ver)" in src,
      "APP_VERSION -> tool.json")

print("ИТОГ: " + ("ВСЁ ОК" if not FAILS else "ПРОВАЛЫ: " + ", ".join(FAILS)))
sys.exit(0 if not FAILS else 1)
