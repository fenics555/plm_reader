# -*- coding: utf-8 -*-
r"""Тест V243 (долг 1): межпроцессный file-lock логгера plm_logger.

Проверяет:
  • `_claim()` создаёт lock (O_EXCL) и пишет свой PID;
  • пока lock держит процесс, второй процесс (субагент-проба) claim не получает;
  • осиротевший lock старше LOCK_STALE снимается и пере-claim-ится;
  • конкурентные записи из двух процессов не теряют строки и не рвут JSONL;
  • `cleanup()` при занятом lock не спорит и возвращает (0, 0).
Z: не трогает. Всё пишется в песочницу %TEMP%\kilo\logger_lock_v243. Выход: 0 — ок, 1 — провал.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

SANDBOX = os.path.join(tempfile.gettempdir(), "kilo", "logger_lock_v243")
os.makedirs(SANDBOX, exist_ok=True)
os.environ["PLM_LOG"] = SANDBOX
os.environ["PLM_SETTINGS"] = os.path.join(SANDBOX, "settings.json")
os.environ["LOCKTEST_SANDBOX"] = SANDBOX

import plm_logger as L   # noqa: E402

FAILS = []


def check(name, cond, note=""):
    if cond:
        print("OK   %s%s" % (name, (" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL %s%s" % (name, (" (%s)" % note) if note else ""))


def probe(mode):
    """Второй процесс: claim при занятом lock должен дать None, cleanup — (0, 0)."""
    out = subprocess.run([sys.executable, os.path.abspath(__file__), "--probe", mode],
                         capture_output=True, text=True, timeout=60)
    line = (out.stdout or "").strip().splitlines()
    return line[-1] if line else ""


if "--probe" in sys.argv:
    mode = sys.argv[-1]
    if mode == "claim":
        got = L._claim()
        print("PROBE_CLAIM=" + ("None" if not got else "GOT"))
    elif mode == "cleanup":
        print("PROBE_CLEANUP=" + str(L.cleanup()))
    elif mode in ("A", "B"):
        for _ in range(20):
            L.emit("worker", "ACTION", "locktest-" + mode, 1, True, "locktest")
    sys.exit(0)

lock = L._claim()
check("1. lock создан O_EXCL и содержит PID",
      lock and os.path.isfile(L.LOCK_FILE) and
      open(L.LOCK_FILE, encoding="utf-8").read().strip() == str(os.getpid()),
      "lock=%s" % L.LOCK_FILE)

res = probe("claim")
check("2. второй процесс claim не получает (гонка снята)", res == "PROBE_CLAIM=None", res)

if lock:
    os.remove(L.LOCK_FILE)
    stale = L._claim()
    if stale:
        os.utime(L.LOCK_FILE, (time.time() - 120, time.time() - 120))
        reclaimed = L._claim()
        check("3. осиротевший lock старше порога пере-claim-ится", bool(reclaimed),
              "stale=%s" % int(L.LOCK_STALE))
        if reclaimed:
            L._release(reclaimed)
    else:
        check("3. осиротевший lock старше порога пере-claim-ится", False, "первичный claim не создан")

layer = os.path.join(SANDBOX, "layers", "worker.jsonl")
before = 0
if os.path.isfile(layer):
    before = len([x for x in open(layer, encoding="utf-8") if x.strip()])
p1 = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--probe", "emit", "A"],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
p2 = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--probe", "emit", "B"],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
p1.wait(timeout=60)
p2.wait(timeout=60)
rows = [json.loads(x) for x in open(layer, encoding="utf-8") if x.strip()] if os.path.isfile(layer) else []
new = rows[before:]
check("4. конкурентные записи не потеряны и не порваны",
      len(new) == 40 and all(r.get("op", "").startswith("locktest-") for r in new),
      "rows=%d" % len(new))

check("5. cleanup() при занятом lock не спорит", probe("cleanup") == "PROBE_CLEANUP=(0, 0)",
      "lock держит главный процесс")

if lock:
    L._release(lock)
check("6. lock снят по завершении", not os.path.isfile(L.LOCK_FILE))

print("ИТОГ: " + ("ВСЁ ОК" if not FAILS else "ПРОВАЛЫ: " + ", ".join(FAILS)))
sys.exit(0 if not FAILS else 1)
