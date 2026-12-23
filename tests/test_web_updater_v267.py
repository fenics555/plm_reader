# -*- coding: utf-8 -*-
r"""V267 (нога P25): песочница plm_updater — check/apply по SHA-256, бэкап, obsolete,
сохранённый settings.json узла, версии после apply + гейты маршрутов /api/plm/update/*.

Z: не трогает. Песочница — D:\AI\tmp. Журнал — PLM_LOG (песочница), боевые settings.json не пишутся.
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

SANDBOX = r"D:\AI\tmp\plm_v267_sandbox"
os.environ["PLM_LOG"] = SANDBOX
if os.path.isdir(SANDBOX):
    shutil.rmtree(SANDBOX)
os.makedirs(SANDBOX, exist_ok=True)

import plm_updater as U
import make_version_json as MV

GOOD = b"print(2)\n"
OLD = b"old\n"
STALE = b"stale\n"


def build_pair():
    src = os.path.join(SANDBOX, "src")
    tgt = os.path.join(SANDBOX, "tgt")
    os.makedirs(src, exist_ok=True)
    os.makedirs(os.path.join(tgt, "settings"), exist_ok=True)
    os.makedirs(os.path.join(tgt, "db"), exist_ok=True)
    return src, tgt


def test_check_and_apply():
    src, tgt = build_pair()
    with open(os.path.join(src, "a.py"), "wb") as f:
        f.write(GOOD)
    manifest = {"version": "V999",
                "files": {"a.py": MV.sha256(os.path.join(src, "a.py")),
                          "settings/settings.json": "zzz"},
                "remove": ["old.py"]}
    with open(os.path.join(src, "version.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f)
    with open(os.path.join(tgt, "a.py"), "wb") as f:
        f.write(OLD)
    with open(os.path.join(tgt, "settings", "settings.json"), "w", encoding="utf-8") as f:
        f.write("{}")
    with open(os.path.join(tgt, "old.py"), "wb") as f:
        f.write(STALE)
    with open(os.path.join(tgt, "version.json"), "w", encoding="utf-8") as f:
        json.dump({"version": "V900"}, f)

    c = U.check(target=tgt, source=src)
    assert c["ok"] and c["mode"] == "local", c
    assert c["status"] == "доступно обновление", c
    assert c["target_version"] == "V900", c
    ch = {(e["rel"]): e for e in c["changed"]}
    assert ch.get("a.py") and ch["a.py"]["action"] == "update", ch
    assert ch["a.py"]["sha_local"] == manifest["files"]["a.py"], "SHA-256 источника"
    assert ch["a.py"]["sha_target"] is not None and ch["a.py"]["sha_target"] != manifest["files"]["a.py"]
    assert "settings/settings.json" in c["protected_skipped"], c
    assert "old.py" in c["remove"], c

    r = U.apply(target=tgt, apply_flag=True, source=src, note="TEST-P25")
    assert r["ok"], r
    assert r["applied"] == 1 and r["removed"] == 1, r
    assert r["obsolete"] == ["old.py"], r
    assert r["backup"] and os.path.isdir(r["backup"]), "бэкап создан"
    obp = os.path.join(r["backup"], "obsolete", "old.py")
    assert os.path.isfile(obp) and not os.path.isfile(os.path.join(tgt, "old.py")), "перенос в obsolete\\"
    assert open(os.path.join(tgt, "settings", "settings.json"), encoding="utf-8").read() == "{}", "settings.json узла"
    with open(os.path.join(tgt, "version.json"), encoding="utf-8") as f:
        assert json.load(f).get("version") == "V999", "версия узла после apply"
    assert json.load(open(os.path.join(r["backup"], "version.json"), encoding="utf-8")).get("version") == "V900", "бэкап манифеста узла"
    assert MV.sha256(os.path.join(tgt, "a.py")) == manifest["files"]["a.py"], "SHA узла после замены"
    assert r["migrated"] is None, "база узла отсутствует — миграция не вызвана"
    print("sandbox check/apply OK (backup:", r["backup"], ")")

    r2 = U.apply(target=tgt, apply_flag=False, source=src)
    assert not r2["ok"] and "apply" in r2.get("error", "") and r2.get("code") == 403, r2
    print("apply-gate OK:", r2["error"])


def test_gates():
    agent = os.path.join(os.path.dirname(HERE), "agent")
    sys.path.insert(0, agent)
    try:
        from web import registry
    except ImportError as e:
        print("registry gates SKIP (import):", e)
        return
    assert registry.resolve_get("/api/plm/update/status") == ("token", "plm")
    assert registry.resolve_get("/api/plm/update/apply") == ("token", "plm")
    assert registry.ROUTES_POST.get("/api/plm/*") == ("token", "plm")
    assert "update" not in registry.PLM_PUBLIC_GET, "гейт GET не public"
    print("gates OK")


if __name__ == "__main__":
    test_check_and_apply()
    test_gates()
    print("SMOKE OK")
