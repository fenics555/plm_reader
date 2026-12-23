# -*- coding: utf-8 -*-
r"""Песочный тест З5 (спека 2.0, ЧАСТЬ V): rollback_purge — восстановление СТРОГО по плану.

Поток: purge_plan -> purge_execute(dry=False) -> rollback_purge(dry=True) ->
rollback_purge(dry=False) -> сверка снимка диска (имена + SHA256) ДО и ПОСЛЕ — совпадают.
Только песочница `%TEMP%\plm_audit_pesok4`, PLM_SANDBOX=1; боевая база и Z: не трогаются.
Выход: 0 — ок, 1 — провал.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile

os.environ["PLM_SANDBOX"] = "1"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
import engine as E  # noqa: E402

fails = []
base = os.path.join(tempfile.gettempdir(), "plm_audit_pesok4", "z5_rollback_%d" % os.getpid())
os.makedirs(os.path.join(base, "sub"), exist_ok=True)

def mk(rel, data):
    p = os.path.join(base, rel)
    with open(p, "wb") as f:
        f.write(data)

def snap(root):
    out = {}
    for dp, dirs, fs in os.walk(root):
        dirs[:] = [d for d in dirs if d != "_purge_backup"]
        for f in fs:
            p = os.path.join(dp, f)
            with open(p, "rb") as h:
                out[os.path.relpath(p, root)] = hashlib.sha256(h.read()).hexdigest()
    return out

for rel, data in (("AA.prt", b"v0"), ("AA.prt.2", b"v2v2v2"), ("AA.prt.3", b"v3v3"),
                  ("sub\\BB.prt", b"b0b0"), ("sub\\BB.prt.2", b"b2")):
    mk(rel, data)

snap_before = snap(base)
print("снимок ДО purge:", len(snap_before), "файлов")

plan = E.purge_plan(folder=base, keep=1)
print("purge_plan: лишних %d" % plan["count"])
if plan["count"] != 3:
    fails.append("purge_plan: ждали 3 лишних (AA.prt, AA.prt.2, sub\\BB.prt), получили %d" % plan["count"])

exec_rep = E.purge_execute(base, keep=1, items=plan["candidates"])
print("purge_execute: перенесено %d, план: %s" % (len(exec_rep["перенесено"]), exec_rep.get("plan_file")))
if len(exec_rep["перенесено"]) != 3:
    fails.append("purge_execute: перенесено %d (ждали 3)" % len(exec_rep["перенесено"]))
plan_file = exec_rep.get("plan_file") or ""
plan_id = exec_rep.get("plan_id") or ""
if not plan_file or not os.path.isfile(plan_file):
    fails.append("план JSON не записан в _purge_backup")
    print("ИТОГ: FAIL"); sys.exit(1)
if os.path.basename(plan_file) != "plan_%s.json" % plan_id:
    fails.append("имя плана не plan_<id>.json: %s" % plan_file)
saved = json.load(open(plan_file, encoding="utf-8"))
if len(saved.get("entries") or []) != len(exec_rep["перенесено"]):
    fails.append("план JSON: записей %d != перенесено %d" % (len(saved.get("entries") or []), len(exec_rep["перенесено"])))

snap_mid = snap(base)
dry1 = E.rollback_purge(plan_id, dry=True, root=base)
print("rollback dry=True: план %d записей, восстановлено %d" % (dry1["записей"], len(dry1["восстановлено"])))
if dry1["записей"] != 3 or dry1["восстановлено"]:
    fails.append("dry=True: не только план (записей %d, восстановлено %d)" % (dry1["записей"], len(dry1["восстановлено"])))
if snap(base) != snap_mid:
    fails.append("dry=True изменил снимок диска (записал)")

run1 = E.rollback_purge(plan_id, dry=False, root=base)
print("rollback dry=False: восстановлено %d, пропущено %d" % (len(run1["восстановлено"]), len(run1["пропущено_с_причиной"])))
if len(run1["восстановлено"]) != 3 or run1["пропущено_с_причиной"]:
    fails.append("rollback: восстановлено %d (ждали 3)" % len(run1["восстановлено"]))

snap_after = snap(base)
ok = snap_after == snap_before
print("сверка снимка ДО/ПОСЛЕ:", "СОВПАЛ" if ok else "РАСХОЖДЕНИЕ")
if not ok:
    fails.append("снимок диска после rollback != снимок до purge")

bad = 0
for probe in ("bad:id", "a/b", "..\\x", ""):
    try:
        E.rollback_purge(probe, dry=True, root=base)
    except ValueError:
        bad += 1
    except Exception:
        pass
if bad != 4:
    fails.append("plan_id без ':'/'/' не отклонён (4 probes), отклонено: %d" % bad)
print("plan_id устойчивость: отклонено %d/4 неустойчивых имён" % bad)

shutil.rmtree(base, ignore_errors=True)
print("ИТОГ: " + ("ОК — rollback_purge.restore по плану, снимок совпал" if not fails else "FAIL"))
for f in fails:
    print("  FAIL:", f)
sys.exit(0 if not fails else 1)
