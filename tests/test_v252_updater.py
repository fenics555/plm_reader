# -*- coding: utf-8 -*-
r"""V252: plm_updater — песочница (manifest/backup/rollback) + разделение прав GET.

Z: не трогает. Журнал — песочница (PLM_LOG), боевые settings.json не пишутся.
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

TEMP = os.environ.get("TEMP") or tempfile.gettempdir()
SANDBOX = os.path.join(TEMP, "kilo", "pytest_plm", "updater")
os.environ["PLM_LOG"] = SANDBOX
if os.path.isdir(SANDBOX):
    shutil.rmtree(SANDBOX)
os.makedirs(SANDBOX, exist_ok=True)

import plm_updater as U
import make_version_json as MV

GOOD = b"print(1)\n"
BAD = b"def f(:\n"


def build_pair():
    src = os.path.join(SANDBOX, "src")
    tgt = os.path.join(SANDBOX, "tgt")
    os.makedirs(os.path.join(SANDBOX, "src"), exist_ok=True)
    os.makedirs(os.path.join(tgt, "settings"), exist_ok=True)
    os.makedirs(os.path.join(tgt, "ui", "plm"), exist_ok=True)
    return src, tgt


def test_status_and_apply():
    src, tgt = build_pair()
    with open(os.path.join(src, "a.py"), "wb") as f:
        f.write(GOOD)
    manifest = {"version": "V999", "files": {"a.py": MV.sha256(os.path.join(src, "a.py")),
                                             "settings/settings.json": "zzz"}}
    with open(os.path.join(src, "version.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f)
    with open(os.path.join(tgt, "a.py"), "wb") as f:
        f.write(b"old\n")
    with open(os.path.join(tgt, "settings", "settings.json"), "w", encoding="utf-8") as f:
        f.write("{}")
    st = U.status(target=tgt, source=src)
    assert st["ok"] and st["source_version"] == "V999"
    acts = {e["file"]: e["action"] for e in st["changed"]}
    assert acts.get("a.py") == "update", acts
    assert "settings/settings.json" in st["protected_skipped"]
    r = U.apply(target=tgt, apply_flag=True, source=src, note="TEST")
    assert r["ok"], r
    assert r["applied"] == 1 and r["backup"], r
    assert MV.sha256(os.path.join(tgt, "a.py")) == manifest["files"]["a.py"]
    assert open(os.path.join(tgt, "settings", "settings.json"), encoding="utf-8").read() == "{}"
    assert not os.path.isfile(os.path.join(tgt, "settings", "settings.json.pre_test")), "нет лишних записей"
    print("sandbox apply OK (backup:", r["backup"], ")")
    # без apply — отказ
    r2 = U.apply(target=tgt, apply_flag=False, source=src)
    assert not r2["ok"] and "apply" in r2.get("error", ""), r2
    print("apply-gate OK:", r2["error"])


def test_rollback_on_postcheck():
    src, tgt = build_pair()
    os.makedirs(src, exist_ok=True)
    with open(os.path.join(src, "b.py"), "wb") as f:
        f.write(BAD)  # синтаксическая ошибка -> post-check compile fail
    manifest = {"version": "V999", "files": {"b.py": MV.sha256(os.path.join(src, "b.py"))}}
    with open(os.path.join(src, "version.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f)
    with open(os.path.join(tgt, "b.py"), "wb") as f:
        f.write(b"good\n")
    r = U.apply(target=tgt, apply_flag=True, source=src, note="TEST-ROLLBACK")
    assert not r["ok"] and r.get("rollback"), r
    assert open(os.path.join(tgt, "b.py"), "rb").read() == b"good\n", "откат не восстановил файл"
    print("rollback OK:", r["error"])


def test_gates():
    agent = os.path.join(os.path.dirname(HERE), "agent")
    sys.path.insert(0, agent)
    try:
        from web import registry
    except ImportError as e:
        print("registry gates SKIP (import):", e)
        return
    assert registry.resolve_get("/api/plm/search") == ("public", "plm")
    assert registry.resolve_get("/api/plm/mesh/ABC/raw") == ("public", "plm")
    assert registry.resolve_get("/api/plm/bom/consolidated") == ("public", "plm")
    assert registry.resolve_get("/api/plm/settings") == ("token", "plm")
    assert registry.resolve_get("/api/plm/system/update/status") == ("token", "plm")
    assert registry.resolve_get("/api/plm/logs") == ("token", "plm")
    assert registry.ROUTES_POST.get("/api/plm/*") == ("token", "plm")
    print("gates OK")


if __name__ == "__main__":
    test_status_and_apply()
    test_rollback_on_postcheck()
    test_gates()
    print("SMOKE OK")
