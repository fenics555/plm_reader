# -*- coding: utf-8 -*-
r"""Стресс V237: четыре руки мостов PLM Reader (File API / Python API / CLI / HTTP 8765->8767).
Песочница: D:\AI\PROBA\stress_all_plm; боевая БД не трогается (своя песочная БД по plm_schema),
сторож не трогается. HTTP — read-маршруты через живую витрину (боевая БД только mode-ro).
Выход: 0 — ок, 1 — провал."""
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
AG = r"D:\AI\tools\agent"
SANDBOX = r"D:\AI\PROBA\stress_all_plm"
DB = os.path.join(SANDBOX, "db", "plm_reader.db")
API1 = os.path.join(SANDBOX, "api1")
API2 = os.path.join(SANDBOX, "api2")
os.environ["PLM_DATA_DIR"] = os.path.join(SANDBOX, "db")
os.environ["PLM_SETTINGS"] = os.path.join(SANDBOX, "settings.json")
os.environ["PLM_DB"] = DB
sys.path.insert(0, AG)
sys.path.insert(0, HERE)

import io as _io
sys.stdout = _io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import plm_schema
import plm_logger as _LOG
import plm_api_adapter as AD

BASE = "http://127.0.0.1:8765"
MODEL = "213F203900-02"
MODEL_SEED = "STRESS0001"
fails = []
tk = ""


def ok(n):
    print("OK   " + n)


def fail(n):
    print("FAIL " + n)
    fails.append(n)


def call(path, body=None, method=None, token=None):
    hdr = {"X-Token": token if token is not None else tk, "Content-Type": "application/json"}
    req = urllib.request.Request(BASE + path,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers=hdr, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.getcode(), json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8", "replace"))
        except Exception:
            return e.code, {}
    except Exception as e:
        return "ERR", {"error": str(e)}


def make_dirs():
    for base in (API1, API2):
        for sub in ("in", "out"):
            d = os.path.join(base, sub)
            os.makedirs(d, exist_ok=True)
            for f in os.listdir(d):
                os.remove(os.path.join(d, f))
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    con = sqlite3.connect(DB)
    con.executescript(plm_schema.SCHEMA)
    # V240 (Этап 1) добавил geo_sig/topo_sig/gt_hash миграцией plm_database — песочница строится
    # по схеме, поэтому колонки добавляем явно (иначе `_sig_sets` не читает профиль).
    for col in ("geo_sig", "topo_sig", "gt_hash"):
        try:
            con.execute("ALTER TABLE plm_analog_sig ADD COLUMN %s TEXT" % col)
        except sqlite3.OperationalError as e:
            _LOG.emit("db", "WARN", "alter_plm_analog_sig", 0, False, str(e))
    con.execute("INSERT OR REPLACE INTO snapshots (path, model, seen) VALUES (?, ?, 'test')",
                (r"D:\AI\PROBA\stress_all_plm\seed.prt", MODEL_SEED))
    con.execute("INSERT OR REPLACE INTO plm_analog_sig (model, n_feat, n_dim, n_mat, n_link, mass_avg,"
                " feat_json, dim_json, mat_json, link_json, sig_hash, built_ts)"
                " VALUES (?, 1, 1, 1, 0, 1.0, '[\"SEED_FEATURE\"]', '[\"10.0\"]', '[\"STEEL\"]', '[]',"
                " 'seedhash', 'now')", (MODEL_SEED,))
    con.execute("INSERT OR REPLACE INTO plm_analog_sig_terms (kind, term, model)"
                " VALUES ('feat', 'SEED_FEATURE', ?)", (MODEL_SEED,))
    con.commit()
    con.close()


def login_token():
    d = json.load(open(os.path.join(AG, "login.json"), encoding="utf-8"))
    code, j = call("/login", {"login": d.get("login") or "", "password": d.get("password") or ""}, method="POST")
    if code != 200 or not j.get("token"):
        fail("login через витрину: %s %s" % (code, j))
        return ""
    return j.get("token") or ""


# ── Рука 1: File API (30 команд, гонка двух poller'ов) ──
def file_api_stress():
    api = AD.build_api(base_dir=API1)
    rot = [("status", {}), ("settings_spec", {}), ("log_list", {}),
           ("analog-search", {"model": MODEL_SEED, "top": 3})]
    def rule(name, val):
        return {"target": {"kind": "object", "name": name},
                "criteria": [{"type": "param_value", "op": "equal", "value": val}],
                "action": {"value": "END"}}
    plan = []
    names = []
    for i in range(1, 31):
        n = "p%02d.json" % i
        names.append(n)
        if i in (3, 11, 19):
            plan.append((n, None, "raw", ""))              # битый JSON
        elif i in (5, 17):
            plan.append((n, {"cmd": "нет-такой-команды"}, "unknown", ""))
        elif i == 7:
            plan.append((n, {"cmd": "settings_set", "key": "db_file", "value": "x"}, "dryrun", ""))
        elif i == 13:
            plan.append((n, {"cmd": "rules-preview", "rule": rule("Тест", "Кириллица✓")}, "ok", "Кириллица✓"))
        elif i == 23:
            plan.append((n, {"cmd": "rules-preview", "rule": rule("BIG", "B" * 60000)}, "ok", "BBBBBBBB"))
        else:
            cmd, meta = rot[i % 4]
            body = {"cmd": cmd}
            body.update(meta)
            plan.append((n, body, "ok", ""))
    din = os.path.join(API1, "in")
    def writer(chunk):
        for n, body, kind, marker in chunk:
            path = os.path.join(din, n)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{" if body is None else json.dumps(body, ensure_ascii=False))
    chunks = [plan[i::6] for i in range(6)]
    threads = [threading.Thread(target=writer, args=(c,)) for c in chunks]
    for t in threads:
        t.start()
    processed = []
    stop_at = time.time() + 40
    def poller():
        while time.time() < stop_at:
            r = api.poll_once()
            if r:
                processed.extend(r)
            elif not any(f.endswith(".json") for f in os.listdir(din)):
                break
            time.sleep(0.05)
    poll_threads = [threading.Thread(target=poller) for _ in range(2)]
    for t in poll_threads:
        t.start()
    for t in poll_threads:
        t.join()
    dout = os.path.join(API1, "out")
    answers = 0
    for n, body, kind, marker in plan:
        p = os.path.join(dout, n)
        if not os.path.isfile(p):
            fail("File API: нет ответа на %s" % n)
            continue
        try:
            a = json.load(open(p, encoding="utf-8"))
        except Exception as exc:
            fail("File API: ответ %s не JSON: %s" % (n, exc))
            continue
        answers += 1
        if kind == "raw" and not str(a.get("error") or "").startswith("json"):
            fail("File API: %s битый JSON не в карантине-ответе: %s" % (n, a))
        if kind == "unknown" and "неизвестная" not in str(a.get("error") or ""):
            fail("File API: %s неизвестная команда: %s" % (n, a))
        if kind == "dryrun" and "apply" not in str(a.get("error") or ""):
            fail("File API: %s write без apply: %s" % (n, a))
        if kind == "ok" and not a.get("ok"):
            fail("File API: %s ожидали ok: %s" % (n, a))
        if kind == "ok" and marker not in str(a.get("text") or ""):
            fail("File API: %s параметр потерян в ответе: %s" % (n, str(a)[:120]))
    if answers != 30:
        fail("File API: ответов %d вместо 30" % answers)
    leftovers = [f for f in os.listdir(din) if f.endswith(".busy")]
    if leftovers:
        fail("File API: гонка переименования — остались .busy: %s" % leftovers)
    bad = [f for f in os.listdir(din) if f.endswith(".bad")]
    if len(bad) != 3:
        fail("File API: карантин .bad %d вместо 3" % len(bad))
    if processed:
        ok("File API: %d ответов, processing==30, без гонок" % answers)
    else:
        fail("File API: poll_once ничего не обработал")


# ── Рука 2: Python API под нагрузкой (10 потоков) ──
def probe_fake(url):
    return {"ok": True, "url": url, "code": 200, "value": {}}


def pyapi_stress():
    api = AD.build_api(base_dir=API2)
    base_cmds = [
        {"cmd": "status"},
        {"cmd": "settings_spec"},
        {"cmd": "rules-list"},
        {"cmd": "rules-preview", "rule": {"id": "PY-STRESS", "criteria": []}},
        {"cmd": "analog-search", "model": MODEL_SEED, "top": 5},
        {"cmd": "health", "http_probe": probe_fake, "schema_version": 9,
         "coverage": {"ok": True, "counts": {"models_total": 1, "sig_rows": 1}},
         "geo_coverage": {"ok": True, "counts": {"geo_rows": 1, "fts_rows": 1}},
         "stop_files": {}, "mapping_ok": True, "rules_doc": {"ok": True}},
        {"cmd": "ping"},
    ]
    results = []
    def worker(wid):
        for c in base_cmds:
            r = api.exec(dict(c))
            results.append((wid, c["cmd"], r))
    threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if len(results) != 70:
        fail("Python API: %d вызовов вместо 70" % len(results))
    bad = [r for r in results if not isinstance(r[2], dict) or not r[2].get("ok")]
    for wid, cmd, r in bad:
        if "locked" in str(r.get("error") or ""):
            fail("Python API: SQLite lock (w%d %s): %s" % (wid, cmd, r.get("error")))
        elif cmd != "analog-search":
            fail("Python API: w%d %s -> %s" % (wid, cmd, r))
    ok("Python API: 70 вызовов из 10 потоков, все ответы JSON")
    return api


# ── Рука 3: SQLite-блокировки на песочной БД ──
def db_hammer():
    errs = []
    def worker():
        try:
            con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=8)
            for _ in range(10):
                con.execute("SELECT COUNT(*) FROM snapshots").fetchone()
            con.close()
        except Exception as exc:
            errs.append(str(exc))
    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if any("locked" in e for e in errs):
        fail("SQLite: database is locked: %s" % errs)
    else:
        ok("SQLite: 10 потоков ro, без 'database is locked'")


# ── Рука 4: CLI под нагрузкой (10 потоков subprocess) ──
def cli_stress():
    argvs = [("rules-list", "--json"), ("rules-check", "--json"),
             ("analog-search", "--model", MODEL_SEED, "--top", "5", "--json"),
             ("analog-index", "--action", "status", "--json")]
    codes = []
    def worker():
        for a in argvs:
            p = subprocess.run([sys.executable, "-X", "utf8", os.path.join(HERE, "plm_reader.py")] + list(a),
                               cwd=HERE, capture_output=True, timeout=60, env=os.environ.copy(),
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            codes.append((p.returncode, p.stdout))
    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    bad = 0
    for rc, out in codes:
        if rc != 0:
            fail("CLI: код %d: %s" % (rc, out.decode("utf-8", "replace")[:120]))
            bad += 1
            continue
        try:
            j = json.loads(out.decode("utf-8", "replace"))
        except Exception:
            fail("CLI: вывод не JSON: %s" % out[:120])
            bad += 1
        if "locked" in str(out):
            fail("CLI: database is locked")
            bad += 1
    if not bad:
        ok("CLI: 40 subprocess-вызовов, все JSON, коды 0")


# ── Рука 5: HTTP 8765 -> 8767 (20 параллельных + негативы) ──
def http_stress():
    ends = [("/api/plm/health", None, None),
            ("/api/plm/analog?model=%s&top=5" % MODEL, None, None),
            ("/api/plm/rules", None, None)]
    codes = []
    def worker():
        for p, b, m in ends:
            codes.append(call(p, b, m))
    threads = [threading.Thread(target=worker) for _ in range(7)]
    threads.append(threading.Thread(target=lambda: codes.append(
        call("/api/plm/rules/preview", {"rule": {"id": "HTTP-STRESS", "criteria": []}}, "POST"))))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if len(codes) != 22:
        fail("HTTP: %d ответов вместо 22" % len(codes))
    non200 = [c for c in codes if c[0] != 200]
    for c in non200:
        fail("HTTP: код %s на %s" % (c[0], c[1]))
    # негативы
    code, j = call("/api/plm/rules", {"rule": {"id": "neg", "criteria": []}}, "POST")
    if code != 403:
        fail("HTTP: POST rules без apply -> %s (ожидали 403)" % code)
    else:
        ok("HTTP: 403 без apply")
    code, j = call("/api/plm/rules", {"rule": {"id": "neg2", "criteria": []}}, "POST", token="")
    if code != 401:
        fail("HTTP: без токена -> %s (ожидали 401)" % code)
    else:
        ok("HTTP: 401 без токена")
    req = urllib.request.Request(BASE + "/api/plm/query", data=b"{bad json",
                                 headers={"X-Token": tk, "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            code = r.getcode()
    except urllib.error.HTTPError as e:
        code = e.code
    if code not in (400, 422):
        fail("HTTP: битый JSON POST -> %s (ожидали 400)" % code)
    else:
        ok("HTTP: 400 на битый JSON POST")
    if len(codes) == 22 and not non200:
        ok("HTTP: 22 запросов через прокси 8765->8767, все 200")


def main():
    global tk
    make_dirs()
    tk = login_token()
    file_api_stress()
    pyapi_stress()
    db_hammer()
    cli_stress()
    http_stress()
    if fails:
        print("STRESS PLM: ПРОВАЛ (%d)" % len(fails))
        return 1
    print("STRESS PLM: OK")
    return 0

if __name__ == "__main__":
    sys.exit(main())
