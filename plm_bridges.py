import argparse
import csv
import io
import json
import os
import re
import sys
import time
import urllib.request

import plm_home as _H
import plm_logger as _LOG

HERE = os.path.dirname(os.path.abspath(__file__))

def default_paths():
    return {
        "vitrine_base": os.environ.get("PLM_VITRINE_URL") or "http://127.0.0.1:8765",
        "plm_base": os.environ.get("PLM_HTTP_URL") or "http://127.0.0.1:8767",
        "probe_path": "/api/plm/process/status",
        "db": os.environ.get("PLM_DB") or _H.DB_FILE,
        # ЕДИНЫЙ файл правил дома — data\rules.json Агента; у проекта своего нет.
        "rules": os.environ.get("PLM_RULES") or os.path.join(_H.AGENT_DIR, "data", "rules.json"),
        "settings": os.environ.get("PLM_SETTINGS") or _H.SETTINGS_FILE,
    }


def _log(op, ok=True, detail="", ms=0, level=None):
    return _LOG.emit("bridge_api", level or ("ERROR" if not ok else "ACTION"),
                     op, ms, ok, detail)

def _load(name, parent=False):
    import importlib.util
    roots = [HERE]
    if parent:
        roots.append(_H.AGENT_DIR)   # V242: дом Агента больше не родитель проекта
    for root in roots:
        path = os.path.join(root, name + ".py")
        if os.path.isfile(path):
            spec = importlib.util.spec_from_file_location(name + "_bridge", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    for sp in sys.path:
        path = os.path.join(sp, name + ".py")
        if os.path.isfile(path):
            spec = importlib.util.spec_from_file_location(name + "_bridge", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise ImportError("module not found: %s" % name)

def _doc_rules(doc):
    return doc if isinstance(doc, dict) else {}

def _static_attr(name, attr, parent=True):
    """Статическое чтение константы модуля без exec (side-effect-free инспекция маршрутов)."""
    roots = [_H.AGENT_DIR] if parent else [HERE]
    for root in roots:
        path = os.path.join(root, name + ".py")
        if os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as f:
                m = re.search(r"^%s\s*=\s*[\"']([^\"']*)" % attr, f.read(), re.M)
            return m.group(1) if m else ""
    return ""

def rules_list(paths=None, doc=None, stats=None, engine=None, errors=None):
    t0 = time.time()
    paths = paths or default_paths()
    engine_obj = engine or _load("rules_engine", parent=True)
    if doc is None:
        doc, err = engine_obj.load()
        if err:
            _log("rules_list", False, err, int((time.time() - t0) * 1000))
            return {"ok": False, "error": err, "file": paths.get("rules")}
    out = {
        "ok": True,
        "rules": _doc_rules(doc).get("rules") or [],
        "stats": stats or (engine_obj.stats(doc) if engine_obj else {}),
        "file": paths.get("rules"),
        "ops": list(getattr(engine_obj, "OPS", []) if engine_obj else []),
        "criteria_types": list(getattr(engine_obj, "CRITERIA_TYPES", []) if engine_obj else []),
    }
    if errors:
        out["warning"] = errors
    _log("rules_list", True, "правил=%d" % len(out["rules"]), int((time.time() - t0) * 1000))
    return out

def rules_preview(rule, engine=None, errors=None):
    engine_obj = engine or _load("rules_engine", parent=True)
    errs = errors if errors is not None else engine_obj.validate({"schema": engine_obj.SCHEMA_VERSION, "rules": [rule]})
    return {"ok": True, "text": engine_obj.to_text(rule), "errors": errs or []}

def rules_check(paths=None, doc=None, engine=None, validate_func=None):
    paths = paths or default_paths()
    engine_obj = engine or _load("rules_engine", parent=True)
    if doc is None:
        doc, err = engine_obj.load()
        if err:
            return {"ok": False, "error": err, "file": paths.get("rules")}
    errs = validate_func(doc) if validate_func else engine_obj.validate(doc)
    rules = _doc_rules(doc).get("rules") or []
    return {
        "ok": not errs,
        "errors": errs or [],
        "rules_count": len(rules),
        "schema": _doc_rules(doc).get("schema") or getattr(engine_obj, "SCHEMA_VERSION", None),
        "file": paths.get("rules"),
    }

def analog_search(model, top=10, fmt="", paths=None, search_func=None, csv_func=None):
    paths = paths or default_paths()
    raw = str(model or "").strip()
    if not raw:
        return {"ok": False, "error": "укажите модель"}
    fn = search_func or _load("plm_web_api").analog_structural
    res = fn(raw, int(top or 10))
    if isinstance(res, tuple):
        res = res[0]
    res = dict(res or {})
    res.setdefault("format", fmt or "json")
    if fmt == "csv":
        cf = csv_func
        if cf:
            res["csv"] = cf(res)
        else:
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["model", "pct"])
            for r in res.get("results") or []:
                w.writerow([r.get("model"), r.get("pct")])
            res["csv"] = buf.getvalue()
    return res

def analog_index(action, paths=None, batch=400, rebuild=False, apply=False, status_func=None, run_func=None, stop_func=None):
    paths = paths or default_paths()
    action = str(action or "status").lower()
    db = paths.get("db")
    if action == "status":
        fn = status_func or _load("analog_index_worker").status
        res = fn(db)
        res.setdefault("action", action)
        return res
    if action not in ("start", "stop", "rebuild"):
        return {"ok": False, "error": "analog-index action: start/status/stop/rebuild"}
    if action == "stop":
        fn = stop_func or _load("analog_index_worker").request_stop
        res = fn(db)
        res.setdefault("action", action)
        return res
    if not apply:
        return {"ok": False, "error": "analog-index %s: нужен apply=true" % action, "dry_run": True}
    fn = run_func or _load("analog_index_worker").run
    res = fn(db, batch=int(batch or 400), rebuild=bool(action == "rebuild" or rebuild))
    res = dict(res or {})
    res.setdefault("action", action)
    return res

def geo_index(action, paths=None, batch=400, rebuild=False, apply=False, model="", top=10,
             status_func=None, run_func=None, stop_func=None, top_func=None):
    """V237 (Этап A2): blended-отпечатки sim_geo + FTS. action: status/start/stop/rebuild/top."""
    paths = paths or default_paths()
    action = str(action or "status").lower()
    db = paths.get("db")
    if action == "top":
        fn = top_func or _load("geo_similarity_worker").top_similar
        res = fn(model, int(top or 10), db)
        res.setdefault("action", action)
        return res
    if action == "status":
        fn = status_func or _load("geo_similarity_worker").status
        res = fn(db)
        res.setdefault("action", action)
        return res
    if action not in ("start", "stop", "rebuild"):
        return {"ok": False, "error": "geo-index action: status/start/stop/rebuild/top"}
    if action == "stop":
        fn = stop_func or _load("geo_similarity_worker").request_stop
        res = fn(db)
        res.setdefault("action", action)
        return res
    if not apply:
        return {"ok": False, "error": "geo-index %s: нужен apply=true" % action, "dry_run": True}
    fn = run_func or _load("geo_similarity_worker").run
    res = dict(fn(db, batch=int(batch or 400), rebuild=bool(action == "rebuild" or rebuild)) or {})
    res.setdefault("action", action)
    return res


def health(paths=None, http_probe=None, schema_version=None, coverage=None, geo_coverage=None,
          stop_files=None, rules_doc=None, processes=None, mapping_ok=None, token=None):
    paths = paths or default_paths()
    checks = {}
    issues = []

    def add(name, ok, value, warn=False):
        checks[name] = {"ok": bool(ok), "value": value}
        if not ok or warn:
            issues.append(name)

    if mapping_ok is None:
        try:
            mapping_ok = _static_attr("plm_nav_api", "PREVIEW_HTTP") == str(paths.get("plm_base", "")).rstrip("/")
        except Exception:
            mapping_ok = False
    probe = http_probe or (lambda url: _http_probe(url, token))
    for name, url in (("proxy_vitrine", paths.get("vitrine_base", "") + paths.get("probe_path", "/api/plm/process/status")),
                      ("proxy_plm", paths.get("plm_base", "") + paths.get("probe_path", "/api/plm/process/status"))):
        try:
            r = probe(url)
            add(name, bool(r.get("ok")), r)
        except Exception as exc:
            add(name, False, {"url": url, "error": str(exc)})
    add("proxy_mapping", mapping_ok, {"vitrine_base": paths.get("vitrine_base"), "plm_base": paths.get("plm_base")})

    if schema_version is None:
        try:
            schema_version = int(_load("plm_database").SCHEMA_VERSION)
        except Exception as exc:
            schema_version = None
            checks["schema"] = {"ok": False, "value": str(exc)}
            issues.append("schema")
        else:
            add("schema", schema_version == 9, {"schema_version": schema_version})
    else:
        add("schema", int(schema_version) == 9, {"schema_version": int(schema_version)})

    if coverage is None:
        try:
            coverage = _load("analog_index_worker").status(paths.get("db"))
        except Exception as exc:
            coverage = {"ok": False, "error": str(exc)}
    cov = coverage or {}
    counts = cov.get("counts") or cov
    add("coverage", bool(cov.get("ok", True)) and int(counts.get("models_total") or 0) > 0 and int(counts.get("sig_rows") or 0) > 0, {
        "models_total": counts.get("models_total"),
        "sig_rows": counts.get("sig_rows"),
        "mass_rows": counts.get("mass_rows"),
    })

    # V237 (Этап A2): blended-покрытие (sim_geo) и наполнение FTS
    if geo_coverage is None:
        try:
            geo_coverage = _load("geo_similarity_worker").status(paths.get("db"))
        except Exception as exc:
            geo_coverage = {"ok": False, "error": str(exc)}
    gcounts = (geo_coverage or {}).get("counts") or (geo_coverage or {})
    add("geo_coverage", bool((geo_coverage or {}).get("ok", True)) and int(gcounts.get("geo_rows") or 0) > 0
        and int(gcounts.get("fts_rows") or 0) > 0, {
        "geo_rows": gcounts.get("geo_rows"),
        "fts_rows": gcounts.get("fts_rows"),
    })

    if stop_files is None:
        db_dir = os.path.dirname(paths.get("db") or "")
        stop_files = {
            ".analog_worker.stop": os.path.exists(os.path.join(db_dir, ".analog_worker.stop")) if db_dir else False,
            ".geo_worker.stop": os.path.exists(os.path.join(db_dir, ".geo_worker.stop")) if db_dir else False,
            ".db_worker.stop": os.path.exists(os.path.join(db_dir, ".db_worker.stop")) if db_dir else False,
        }
    add("stop_files", not any((stop_files or {}).values()), stop_files)

    if rules_doc is None:
        try:
            rules_doc = rules_check(paths)
        except Exception as exc:
            rules_doc = {"ok": False, "error": str(exc)}
    elif "ok" not in rules_doc:
        rules_doc = {"ok": not (rules_doc or {}).get("errors"), "rules_doc": rules_doc}
    add("rules", bool((rules_doc or {}).get("ok")), rules_doc)

    return {"ok": not issues, "checks": checks, "issues": sorted(issues), "processes": processes or []}

def _http_probe(url, token=None):
    try:
        req = urllib.request.Request(url)
        if token:
            req.add_header("X-Token", token)
        with urllib.request.urlopen(req, timeout=3) as r:
            code = r.getcode()
            body = r.read().decode("utf-8", "replace")
            try:
                data = json.loads(body)
            except Exception:
                data = {"text": body}
            data_ok = bool(data.get("ok")) if isinstance(data, dict) and "ok" in data else code < 400
            return {"ok": data_ok and code < 400, "url": url, "code": code, "value": data}
    except Exception as exc:
        return {"ok": False, "url": url, "error": str(exc)}

def run_cli(argv=None, stdout=None, paths=None, funcs=None):
    try:
        if stdout is None:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    argv = list(sys.argv[1:] if argv is None else argv)
    out = stdout or sys.stdout
    funcs = funcs or {}
    flags = {}
    for i, a in enumerate(argv):
        if a.startswith("--"):
            key = a[2:]
            if i + 1 < len(argv) and not argv[i + 1].startswith("--"):
                flags[key] = argv[i + 1]
            else:
                flags[key] = True
        else:
            flags.setdefault("command", a)
    if "--health" in argv:
        flags["command"] = "health"
    cmd = flags.get("command")
    p = default_paths()
    if paths:
        p.update(paths)
    for key, name in (("db", "db"), ("rules", "rules")):
        if flags.get(key):
            p[name] = flags[key]
    top = int(flags.get("top") or 10)
    batch = int(flags.get("batch") or 400)
    apply = bool(flags.get("apply"))
    result = None
    if cmd == "rules-list":
        result = rules_list(p, funcs.get("rules_doc"), funcs.get("stats"), funcs.get("engine"), funcs.get("errors"))
    elif cmd == "rules-preview":
        rule = funcs.get("rule") or flags.get("rule") or {}
        result = rules_preview(rule, funcs.get("engine"), funcs.get("errors"))
    elif cmd == "rules-check":
        result = rules_check(p, funcs.get("rules_doc"), funcs.get("engine"), funcs.get("validate"))
    elif cmd == "analog-search":
        result = analog_search(flags.get("model"), top, flags.get("format") or "json", p, funcs.get("search"), funcs.get("csv"))
    elif cmd == "analog-index":
        result = analog_index(flags.get("action") or "status", p, batch, bool(flags.get("rebuild")), apply, funcs.get("status"), funcs.get("run"), funcs.get("stop"))
    elif cmd == "geo-index":
        result = geo_index(flags.get("action") or "status", p, batch, bool(flags.get("rebuild")), apply,
                           flags.get("model") or "", top, funcs.get("geo_status"), funcs.get("geo_run"),
                           funcs.get("geo_stop"), funcs.get("geo_top"))
    elif cmd == "health":
        result = health(p, funcs.get("probe"), funcs.get("schema_version"), funcs.get("coverage"), funcs.get("geo_coverage"), funcs.get("stop_files"), funcs.get("rules_doc"), funcs.get("processes"), funcs.get("mapping_ok"))
    else:
        result = {"ok": False, "error": "нет такой команды: %s" % cmd}

    if flags.get("json"):
        out.write(json.dumps(result, ensure_ascii=False) + "\n")
    elif cmd == "analog-search" and flags.get("format") == "csv" and result.get("csv"):
        out.write(str(result.get("csv")))
    else:
        out.write(_human(cmd, result) + "\n")
    if hasattr(out, "getvalue"):
        return out.getvalue()
    return result

def _human(cmd, result):
    if not result.get("ok"):
        return "%s FAIL: %s" % (cmd, result.get("error") or "ошибка")
    if cmd == "rules-list":
        return "%s: правил %s · файл %s" % (cmd, len(result.get("rules") or []), result.get("file"))
    if cmd == "rules-check":
        return "%s: ok=%s · ошибок %s" % (cmd, result.get("ok"), len(result.get("errors") or []))
    if cmd == "analog-search":
        return "%s: %s → %s результатов" % (cmd, result.get("model"), len(result.get("results") or []))
    if cmd == "analog-index":
        counts = (result.get("counts") or result)
        return "%s %s: sig_rows=%s mass_rows=%s" % (cmd, result.get("action"), counts.get("sig_rows"), counts.get("mass_rows"))
    if cmd == "health":
        return "%s ok=%s issues=%s" % (cmd, result.get("ok"), ",".join(result.get("issues") or []))
    return json.dumps(result, ensure_ascii=False)

if __name__ == "__main__":
    r = run_cli()
    # контракт моста CLI: выходной код = ok (не истинность словаря)
    sys.exit(0 if (isinstance(r, dict) and r.get("ok")) else 1)
