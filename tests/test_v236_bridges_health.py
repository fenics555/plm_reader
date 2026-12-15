import io
import json
import os
import sys

HERE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
AGENT = r"D:\AI\tools\agent"
TEST = os.environ.get("TEMP") or r"D:\AI\PROBA"
TEST = os.path.join(TEST, "sm_plm_bridges")
os.makedirs(os.path.join(TEST, "api", "in"), exist_ok=True)
os.makedirs(os.path.join(TEST, "api", "out"), exist_ok=True)

sys.path.insert(0, AGENT)
sys.path.insert(0, HERE)

import web.auth
import plm_bridges
import plm_api_adapter
import importlib.util
spec = importlib.util.spec_from_file_location("plm_reader_cli", os.path.join(HERE, "plm_reader.py"))
plm_reader_cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plm_reader_cli)
import plm_web_api
from plm_web_api import handle_get

fails = []

def ok(name):
    print("OK   " + name)

def fail(name):
    print("FAIL " + name)
    fails.append(name)

def parse(text, label="json"):
    try:
        return json.loads(text)
    except Exception as exc:
        fail("json parse %s: %s" % (label, exc))
        return {}

def fake_auth(handler, body, code=200):
    handler.code = code
    handler.body = body
    return True

web.auth.json_response = fake_auth

class FakeHandler:
    code = None
    body = None

class EngineStub:
    SCHEMA_VERSION = 1
    OPS = ["contains"]
    CRITERIA_TYPES = ["model"]
    def stats(self, doc):
        return {"rules": len((doc or {}).get("rules") or [])}
    def validate(self, doc):
        return []
    def to_text(self, rule):
        return "RULE %s" % (rule or {}).get("id")

paths = {
    "vitrine_base": "http://probe.local",
    "plm_base": "http://probe.local",
    "probe_path": "/probe",
    "db": os.path.join(TEST, "test.db"),
    "rules": os.path.join(TEST, "rules.json"),
}
doc = {"schema": 1, "rules": [{"id": "R1", "name": "test"}]}
engine = EngineStub()
rule = {"id": "R1", "name": "test"}
funcs = {
    "engine": engine,
    "rules_doc": doc,
    "stats": {"rules": 1},
    "rule": rule,
    "validate": lambda d: [],
    "errors": [],
    "search": lambda model, top: {"ok": True, "model": model, "top": top, "results": [{"model": "A", "pct": 50}]},
    "csv": lambda res: "model,pct\nA,50\n",
    "status": lambda db: {"ok": True, "counts": {"models_total": 2, "sig_rows": 2, "mass_rows": 1}},
    "run": lambda db, batch, rebuild: {"ok": True, "models": 1, "rebuild": rebuild},
    "stop": lambda db: {"ok": True, "action": "stop", "msg": "ok"},
    "probe": lambda url: {"ok": True, "url": url},
    "schema_version": 9,
    "coverage": {"ok": True, "counts": {"models_total": 10, "sig_rows": 5, "mass_rows": 3}},
    "geo_coverage": {"ok": True, "counts": {"geo_rows": 5, "fts_rows": 5}},
    "stop_files": {".analog_worker.stop": False, ".db_worker.stop": False},
    "processes": [],
    "mapping_ok": True,
}

out = io.StringIO(); result = plm_bridges.run_cli(["rules-list", "--json"], out, paths, funcs)
r = parse(result)
if not r.get("ok") or len(r.get("rules") or []) != 1:
    fail("cli rules-list")
else:
    ok("cli rules-list")

out = io.StringIO(); result = plm_bridges.run_cli(["rules-preview", "--json"], out, paths, funcs)
r = parse(result)
if not r.get("ok") or "RULE R1" not in r.get("text"):
    fail("cli rules-preview")
else:
    ok("cli rules-preview")

out = io.StringIO(); result = plm_bridges.run_cli(["rules-check", "--json"], out, paths, funcs)
r = parse(result)
if not r.get("ok") or r.get("rules_count") != 1:
    fail("cli rules-check")
else:
    ok("cli rules-check")

out = io.StringIO(); result = plm_bridges.run_cli(["analog-search", "--model", "A", "--top", "3", "--json"], out, paths, funcs)
r = parse(result)
if not r.get("ok") or not r.get("results"):
    fail("cli analog-search json")
else:
    ok("cli analog-search json")

out = io.StringIO(); result = plm_bridges.run_cli(["analog-search", "--model", "A", "--format", "csv"], out, paths, funcs)
if "model,pct" not in result:
    fail("cli analog-search csv")
else:
    ok("cli analog-search csv")

for action, name in (("status", "status"), ("start", "start"), ("stop", "stop"), ("rebuild", "rebuild")):
    out = io.StringIO()
    argv = ["analog-index", "--json", "--action", action]
    if action in ("start", "rebuild"):
        argv += ["--apply", "--batch", "10"]
    result = plm_bridges.run_cli(argv, out, paths, funcs)
    r = parse(result)
    if not r.get("ok") or r.get("action") != action:
        fail("cli analog-index %s" % action)
    else:
        ok("cli analog-index %s" % action)

out = io.StringIO(); result = plm_bridges.run_cli(["health", "--json"], out, paths, funcs)
r = parse(result)
if not r.get("ok") or not r.get("checks", {}).get("schema", {}).get("ok"):
    fail("cli health")
    print(json.dumps(r, ensure_ascii=False))
else:
    ok("cli health")

api = plm_api_adapter.build_api(base_dir=os.path.join(TEST, "api"))
api.add("probe_health", lambda cmd, a: plm_bridges.health(cmd.get("paths"), cmd.get("http_probe"), cmd.get("schema_version"), cmd.get("coverage"), cmd.get("geo_coverage"), cmd.get("stop_files"), cmd.get("rules_doc"), cmd.get("processes"), cmd.get("mapping_ok")))
checks = {
    "rules-list": plm_api_adapter.h_rules_list({"paths": paths, "rules_doc": doc, "stats": {"rules": 1}, "engine": engine}, api),
    "rules-preview": plm_api_adapter.h_rules_preview({"rule": rule, "engine": engine, "errors": []}, api),
    "rules-check": plm_api_adapter.h_rules_check({"paths": paths, "rules_doc": doc, "engine": engine, "validate": lambda d: []}, api),
    "analog-search": plm_api_adapter.h_analog_search({"model": "A", "top": 1, "format": "json", "paths": paths, "search": funcs["search"], "csv": funcs["csv"]}, api),
    "analog-index": plm_api_adapter.h_analog_index({"action": "status", "paths": paths, "status_func": funcs["status"]}, api),
    "health": plm_api_adapter.h_health({"paths": paths, "http_probe": funcs["probe"], "schema_version": 9, "coverage": funcs["coverage"], "geo_coverage": funcs["geo_coverage"], "stop_files": funcs["stop_files"], "rules_doc": {"ok": True}, "mapping_ok": True}, api),
}
missing = [cmd for cmd in ("rules-list", "rules-preview", "rules-check", "analog-search", "analog-index", "health") if cmd not in checks]
if missing:
    fail("api handlers missing %s" % ",".join(missing))
else:
    for cmd, res in checks.items():
        if not res.get("ok"):
            fail("api %s" % cmd)
            break
    else:
        ok("api handlers")

cmd = {"cmd": "health", "paths": paths, "http_probe": funcs["probe"], "schema_version": 9,
       "coverage": funcs["coverage"], "geo_coverage": funcs["geo_coverage"],
       "stop_files": funcs["stop_files"], "rules_doc": {"ok": True}, "mapping_ok": True}
api_exec = api.exec(cmd)
if not api_exec.get("ok"):
    fail("api exec health")
else:
    ok("api exec health")

cmd_file = os.path.join(TEST, "api", "in", "cmd.json")
json.dump({"cmd": "rules-check", "paths": paths}, open(cmd_file, "w", encoding="utf-8"), ensure_ascii=False)
plm_bridges.rules_check = lambda p=None, doc=None, engine=None, validate_func=None: {"ok": True, "errors": [], "rules_count": 1, "file": p.get("rules")}
api.poll_once()
out_file = os.path.join(TEST, "api", "out", "cmd.json")
if not os.path.exists(out_file) or not json.load(open(out_file, encoding="utf-8")).get("ok"):
    fail("file api out")
else:
    ok("file api out")

plm_bridges.health = lambda p=None, **kw: {"ok": True, "issues": [], "checks": {}}
plm_web_api._home = lambda *a, **k: None
h = FakeHandler()
if not handle_get(h, "/api/plm/health", {}):
    fail("route plm health")
elif not (h.body or {}).get("ok"):
    fail("route plm body")
else:
    ok("route plm health")

old_stdout = sys.stdout
plm_bridges.health = lambda *args, **kw: {"ok": True, "issues": []}
out = io.StringIO()
sys.stdout = out
plm_reader_cli.main(["--health", "--json"])
sys.stdout = old_stdout
if not parse(out.getvalue()).get("ok"):
    fail("main --health")
else:
    ok("main --health")

import self_diag

out = io.StringIO()
sys.stdout = out
self_diag.main([])
sys.stdout = old_stdout
if "ok" not in out.getvalue():
    fail("self_diag text")
else:
    ok("self_diag text")

out = io.StringIO()
sys.stdout = out
self_diag.main(["--json"])
sys.stdout = old_stdout
if not parse(out.getvalue()).get("ok"):
    fail("self_diag json")
else:
    ok("self_diag json")

print("провалов:", len(fails))
sys.exit(1 if fails else 0)
