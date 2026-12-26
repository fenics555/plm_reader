# -*- coding: utf-8 -*-
"""plm_web_api.py — READ-ONLY API 4-зонного пульта внутри PLM Reader V230.

Читает активную базу (`engine.active_db()`) строго `uri=True, mode=ro`.
Запись в сетевую базу Z:/UNC запрещена; локальные scan/worker — с apply.
"""
import csv
import html
import importlib.util
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import plm_home as _PH

try:
    from web import auth as _auth
except ImportError:
    class _auth:
        @staticmethod
        def json_response(handler, obj, code=200):
            b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            handler.send_response(code)
            handler.send_header("Content-Type", "application/json; charset=utf-8")
            handler.send_header("Content-Length", str(len(b)))
            handler.end_headers()
            handler.wfile.write(b)
            return True
auth = _auth

PLM_DIR = Path(__file__).resolve().parent
ENGINE_FILE = str(PLM_DIR / "engine.py")
try:
    sys.path.insert(0, str(PLM_DIR))
    # Канон plm_queries.py:25-41: по имени `engine` может разрешиться пакет Агента
    mod = sys.modules.get("engine")
    if mod is not None and os.path.normcase(getattr(mod, "__file__", "") or "") == os.path.normcase(ENGINE_FILE):
        _engine = mod
    else:
        _engine = sys.modules.get("plm_reader_engine")
        if _engine is None:
            spec = importlib.util.spec_from_file_location("plm_reader_engine", ENGINE_FILE)
            _engine = importlib.util.module_from_spec(spec)
            sys.modules["plm_reader_engine"] = _engine
            spec.loader.exec_module(_engine)
    LOCAL_DB = Path(_engine.active_db())
except Exception:
    LOCAL_DB = PLM_DIR / "db" / "plm_reader.db"
AGENT_DIR = PLM_DIR
MEDIA_DIR = LOCAL_DB.parent / "media"
PREVIEW_HTTP = "http://127.0.0.1:8767"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_FASTENER = re.compile(r"(DIN|ISO|ГОСТ|BOLT|SCREW|NUT|WASHER|БОЛТ|ГАЙК|ШАЙБ|ШПИЛЬК|ШАЙБА)", re.I)
_SERVICE = re.compile(r"(SBORKA_MM|SBORKA_MFG|MFG_NC|MM_PART|TEMPLATE|REGEN_BACKUP|^NONE$)", re.I)
_RUN = {"scan": None, "worker": None, "proc": None, "stop": threading.Event()}
_FACET_CACHE = {}
_VIEWS_LOCK = threading.Lock()
VIEWS_FILE = PLM_DIR / "data" / "plm_views.json"
_PROC = {"status": "idle", "stage": "", "stage_key": "", "stage_index": 0,
         "stage_total": 4, "progress": "", "started": "", "finished": "",
         "error": "", "roots": [], "worker": True}
_PROC_LOCK = threading.Lock()
_CACHE = {}


def _home(layer, level, event, msg="", **fields):
    try:
        import home_log as h
        h.emit(layer, level, "plm_nav", event, msg, **fields)
    except ImportError:
        pass
    except Exception:
        pass
    try:
        # V242: сквозной журнал по подслоям — UI-события витрины
        import plm_logger as _LOG
        _LOG.emit("ui", level, event, int(fields.get("ms") or 0), level != "ERROR", msg)
    except Exception:
        pass


def _home_run_id():
    try:
        import home_log as h
        return h.get_run_id() or h.new_run_id()
    except ImportError:
        return ""
    except Exception:
        return ""


def _set_run_id(rid):
    try:
        import home_log as h
        h.set_run_id(rid)
    except ImportError:
        pass
    except Exception:
        pass


def _db():
    return str(LOCAL_DB)


def _network_db(path=None):
    """Делегат к дому правила (engine.network_blocked): UNC, `//server`, `\\?\\Z:`, чужая буква диска
    — закрыто без `PLM_ALLOW_NETWORK_DB=1`."""
    return _engine.network_blocked(path if path is not None else LOCAL_DB)


def _con():
    if not LOCAL_DB.is_file():
        raise FileNotFoundError("локальная база PLM не найдена: %s" % LOCAL_DB)
    uri = "file:%s?mode=ro" % urllib.parse.quote(str(LOCAL_DB).replace("\\", "/"))
    con = sqlite3.connect(uri, uri=True, timeout=8)
    con.row_factory = sqlite3.Row
    return con


def _rows(sql, args=(), limit=None):
    con = _con()
    try:
        rows = [dict(r) for r in con.execute(sql, args).fetchall()]
    finally:
        con.close()
    return rows[:limit] if limit else rows


def _one(sql, args=()):
    rows = _rows(sql, args, 1)
    return rows[0] if rows else None


def _safe_model(model):
    m = urllib.parse.unquote(str(model or "")).strip()
    if not m or len(m) > 260 or ".." in m or "/" in m or "\\" in m:
        raise ValueError("недопустимая модель")
    return m


def _is_service(text):
    return bool(_SERVICE.search(str(text or "")))


def _is_fastener(text):
    return bool(_FASTENER.search(str(text or "")))


def _node_exists(con, model):
    # V242 (Этап 2): точное сравнение — быстрый путь по индексу; NOCASE-скан — только резерв.
    r = con.execute("SELECT * FROM graph_nodes WHERE model=?", (model,)).fetchone()
    if r is None:
        r = con.execute("SELECT * FROM graph_nodes WHERE model=? COLLATE NOCASE", (model,)).fetchone()
    return dict(r) if r else None


def _snapshot(con, model):
    rows = con.execute(
        "SELECT * FROM snapshots WHERE model=? "
        "ORDER BY (COALESCE(designation,'')<>'') DESC, (COALESCE(name,'')<>'') DESC, mtime DESC LIMIT 1",
        (model,)).fetchall()
    return dict(rows[0]) if rows else {}


def _node_card(con, model):
    g = _node_exists(con, model) or {}
    # V242 (Этап 2, живой висяк): `COLLATE NOCASE` отменяет индексы, и на базе 6,7 ГБ каждый
    # скан media/links/snapshots читает таблицу целиком (> 25 с на одну карточку). Точное имя
    # берём у graph_nodes (канон базы) и дальше ищем ТОЛЬКО точным сравнением по индексам.
    canon = g.get("model") or _canon_model(model)
    s = _snapshot(con, canon)
    media = con.execute("SELECT id, preview_fmt FROM media WHERE model=? "
                        "AND preview_blob IS NOT NULL ORDER BY ts DESC LIMIT 1", (canon,)).fetchone()
    drawing = con.execute("SELECT sheet_size FROM drawing WHERE model=? LIMIT 1",
                          (canon,)).fetchone()
    down = con.execute(
        "SELECT COUNT(DISTINCT child) FROM links WHERE parent=? "
        "AND (origin IS NULL OR origin<>'built') "
        "AND (source IS NULL OR source NOT IN ('mentions','family'))", (canon,)).fetchone()[0]
    up = con.execute(
        "SELECT COUNT(DISTINCT parent) FROM links WHERE child=? "
        "AND (origin IS NULL OR origin<>'built') "
        "AND (source IS NULL OR source NOT IN ('mentions','family'))", (canon,)).fetchone()[0]
    # 🔴 V248 (слово владельца): бейдж статуса регенерации. Канон — из `health` (таблица сканера);
    # если для открытой карточки он пуст — дочитываем файл сканером (`ensure_regen_status`).
    import plm_scanner as _sc
    pth = g.get("path") or s.get("path") or ""
    regen = _sc.ensure_regen_status(pth, canon, con, str(LOCAL_DB)) if pth else ""
    return {
        "model": model,
        "kind": g.get("kind") or "",
        "folder": g.get("folder") or s.get("folder") or "",
        "path": g.get("path") or s.get("path") or "",
        "designation": s.get("designation") or "",
        "name": s.get("name") or "",
        "material": g.get("material") or s.get("material") or "",
        "rev": g.get("rev") or s.get("rev") or "",
        "volume": g.get("volume") or s.get("volume") or 0,
        "n_down": down or 0,
        "n_up": up or 0,
        "has_media": bool(media),
        "media_id": media["id"] if media else None,
        "preview_fmt": media["preview_fmt"] if media else "",
        "has_drawing": bool(drawing),
        "sheet_size": drawing["sheet_size"] if drawing else "",
        "mtime": s.get("mtime") or 0,
        "role": s.get("role") or "",
        "regen_state": regen,
        "regen_label": _sc.REGEN_LABELS.get(regen, "—"),
    }


def _edge_rows(con, model, direction, depth, f):
    """BFS по graph_edges с фильтрами; возвращает (nodes, edges)."""
    model = _canon_model(model)
    seen = {model.upper()}
    frontier = [model]
    nodes = {}
    edges = []
    channels = set(f.get("channels") or [])
    kinds = set(f.get("kinds") or [])
    statuses = set(f.get("statuses") or [])
    qmin = int(f.get("qty_min") or 1)
    hide_mentions = bool(f.get("hide_mentions", True))
    hide_built = bool(f.get("hide_built", True))
    hide_service = bool(f.get("hide_service", True))
    hide_fasteners = bool(f.get("hide_fasteners", False))
    for _level in range(max(1, min(int(depth or 1), 8))):
        if not frontier:
            break
        next_frontier = []
        for cur in frontier:
            if direction == "up":
                rows = con.execute(
                    'SELECT "from" AS peer, * FROM graph_edges WHERE "to"=? '
                    'UNION ALL SELECT "to" AS peer, * FROM graph_edges WHERE "from"=? AND dir=\'up\'',
                    (cur, cur)).fetchall()
            else:
                rows = con.execute(
                    'SELECT "to" AS peer, * FROM graph_edges WHERE "from"=? AND dir<>\'up\' '
                    'UNION ALL SELECT "from" AS peer, * FROM graph_edges WHERE "to"=? AND dir=\'up\'',
                    (cur, cur)).fetchall()
            for r in rows:
                d = dict(r)
                ch = d.get("channel") or ""
                k = d.get("kind") or ""
                if channels and ch not in channels:
                    continue
                if kinds and k not in kinds:
                    continue
                if statuses and (d.get("status") or "") not in statuses:
                    continue
                if hide_mentions and ch == "mentions":
                    continue
                if hide_built and d.get("origin") == "built":
                    continue
                if int(d.get("qty") or 1) < qmin:
                    continue
                peer = d.get("peer") or ""
                if not peer or _is_service(peer) and hide_service:
                    continue
                card = _node_card(con, peer)
                if hide_fasteners and _is_fastener(card.get("designation") or peer or card.get("name")):
                    continue
                nodes[peer] = card
                edges.append({"from": d.get("from"), "to": d.get("to"), "kind": k,
                              "dir": d.get("dir"), "origin": d.get("origin"),
                              "qty": d.get("qty") or 1, "channel": ch,
                              "status": d.get("status") or "unverified",
                              "system": d.get("system") or "creo",
                              "confidence": d.get("confidence") or "real"})
                if peer.upper() not in seen:
                    seen.add(peer.upper())
                    next_frontier.append(peer)
        frontier = next_frontier
    return list(nodes.values()), edges


def _filter_nodes(nodes, f):
    q = str(f.get("q") or "").lower().strip()
    kind = str(f.get("kind") or "").upper()
    material = str(f.get("material") or "").lower().strip()
    regen = str(f.get("regen") or "").strip().lower()      # V248: фильтр по бейджу регенерации
    hide_service = bool(f.get("hide_service", True))
    hide_fasteners = bool(f.get("hide_fasteners", False))
    out = []
    for n in nodes:
        if kind and kind not in (n.get("kind") or "").upper():
            continue
        if material and material not in (n.get("material") or "").lower():
            continue
        if regen and (n.get("regen_state") or "") != regen:
            continue
        if hide_service and _is_service(n.get("model")) or hide_service and _is_service(n.get("designation")):
            continue
        if hide_fasteners and _is_fastener((n.get("designation") or "") + " " + (n.get("name") or "")):
            continue
        if q and q not in ((n.get("model") or "") + " " + (n.get("designation") or "") + " " +
                           (n.get("name") or "") + " " + (n.get("material") or "") + " " +
                           (n.get("path") or "")).lower():
            continue
        out.append(n)
    return out


def _dedupe(nodes):
    seen, out = set(), []
    for n in nodes:
        key = ((n.get("designation") or "").upper().strip(),
               (n.get("rev") or "").upper().strip())
        if key != ("", "") and key in seen:
            continue
        if key != ("", ""):
            seen.add(key)
        out.append(n)
    return out


def tops(params=None):
    f = params or {}
    lim = max(1, min(int(f.get("limit") or 60), 500))
    off = max(0, int(f.get("offset") or 0))
    key = "tops:" + json.dumps(f, sort_keys=True, ensure_ascii=False)
    hit = _CACHE.get(key)
    now = time.time()
    if hit and now - hit[0] < 30:
        return dict(hit[1], cached=True)
    con = _con()
    try:
        rows = con.execute(
            "SELECT DISTINCT parent AS model FROM links "
            "WHERE (origin IS NULL OR origin<>'built') "
            "AND (source IS NULL OR source NOT IN ('mentions','family')) "
            "AND parent NOT IN (SELECT child FROM links WHERE (origin IS NULL OR origin<>'built') "
            "AND (source IS NULL OR source NOT IN ('mentions','family'))) "
            "ORDER BY parent").fetchall()
        if not rows:
            rows = con.execute(
                "SELECT model FROM graph_nodes WHERE n_down>0 ORDER BY model").fetchall()
        models = [dict(r).get("model") for r in rows]
        models = [m for m in models if m and not (f.get("hide_service", True) and _is_service(m))]
        q = str(f.get("q") or "").lower().strip()
        if q:
            models = [m for m in models if q in m.lower()]
        models.sort(key=lambda x: (x or "").lower())
        total = len(models)
        page = models[off:off + lim]
        cards = [_node_card(con, m) for m in page]
    finally:
        con.close()
    if f.get("hide_duplicates"):
        cards = _dedupe(cards)
    out = {"ok": True, "items": cards, "total": total,
           "shown": len(cards), "db": _db(), "cached": False}
    _CACHE[key] = (now, out)
    return out


def node(model):
    model = _safe_model(model)
    con = _con()
    try:
        card = _node_card(con, model)
        if not card.get("kind") and not card.get("path"):
            return {"ok": False, "error": "узел не найден", "model": model}
        return {"ok": True, "item": card}
    finally:
        con.close()


def children(params=None):
    f = params or {}
    model = _safe_model(f.get("model"))
    con = _con()
    try:
        nodes, edges = _edge_rows(con, model, "down", f.get("depth") or 1, f)
        return {"ok": True, "model": model, "items": nodes, "edges": edges,
                "total": len(nodes)}
    finally:
        con.close()


def parents(params=None):
    f = params or {}
    model = _safe_model(f.get("model"))
    con = _con()
    try:
        nodes, edges = _edge_rows(con, model, "up", f.get("depth") or 2, f)
        return {"ok": True, "model": model, "items": nodes, "edges": edges,
                "total": len(nodes)}
    finally:
        con.close()


def _search_fallback(con, q, limit):
    like = "%" + q.replace("%", "\\%") + "%"
    rows = con.execute(
        "SELECT model, MAX(designation) AS designation, MAX(name) AS name, "
        "MAX(material) AS material, MAX(path) AS path, MAX(mtime) AS mtime "
        "FROM snapshots WHERE model LIKE ? OR designation LIKE ? OR name LIKE ? "
        "OR material LIKE ? OR path LIKE ? GROUP BY model "
        "ORDER BY (UPPER(designation)=UPPER(?)) DESC, designation, model LIMIT ?",
        (like, like, like, like, like, q, int(limit))).fetchall()
    return [dict(r) for r in rows]


def search(q, limit=40):
    q = str(q or "").strip()
    if not q:
        return {"ok": True, "items": [], "total": 0, "engine": "none"}
    con = _con()
    try:
        rows = []
        try:
            terms = re.findall(r"[\wА-Яа-яЁё-]+", q)
            match = " AND ".join('"%s"' % t.replace('"', '""') for t in terms if t)
            if match:
                rows = [dict(r) for r in con.execute(
                    "SELECT model FROM plm_search WHERE plm_search MATCH ? "
                    "ORDER BY bm25(plm_search) LIMIT ?", (match, int(limit))).fetchall()]
        except Exception:
            rows = []
        engine = "fts5"
        if not rows:
            rows = _search_fallback(con, q, limit)
            engine = "like"
        items = []
        seen = set()
        for d in rows[:int(limit)]:
            m = d.get("model")
            if not m or m in seen:
                continue
            seen.add(m)
            card = _node_card(con, m)
            if not card.get("designation"):
                card["designation"] = d.get("designation") or ""
                card["name"] = d.get("name") or ""
                card["material"] = d.get("material") or ""
            items.append(card)
        return {"ok": True, "items": items, "total": len(items), "q": q, "engine": engine}
    finally:
        con.close()


def facets(f=None):
    """Живые счётчики фильтров (кэш 30 с)."""
    f = f or {}
    key = json.dumps({k: f.get(k) for k in ("hide_service", "hide_mentions", "hide_built",
                                             "hide_fasteners", "hide_singles", "channels", "kinds",
                                             "statuses", "q", "model", "depth")},
                     sort_keys=True, ensure_ascii=False)
    now = time.time()
    hit = _FACET_CACHE.get(key)
    if hit and now - hit[0] < 30:
        out = dict(hit[1])
        out["cached"] = True
        return out
    out = {"ok": True, "channels": {}, "kinds": {}, "statuses": {}, "systems": {},
           "node_kinds": {}, "materials": [], "cached": False, "source": "graph"}
    con = _con()
    try:
        where = ["1=1"]
        if f.get("hide_mentions", True):
            where.append("COALESCE(channel,'')<>'mentions'")
        if f.get("hide_built", True):
            where.append("COALESCE(origin,'')<>'built'")
        w = " AND ".join(where)
        try:
            for col, dest in (("channel", "channels"), ("kind", "kinds"),
                              ("status", "statuses"), ("system", "systems")):
                for row in con.execute("SELECT COALESCE(%s,'—'), COUNT(*) FROM graph_edges WHERE %s GROUP BY 1" % (col, w)):
                    out[dest][row[0] or "—"] = row[1]
        except sqlite3.Error:
            for row in con.execute("SELECT COALESCE(channel,'—'), COUNT(*) FROM graph_edges GROUP BY 1"):
                out["channels"][row[0] or "—"] = row[1]
            for row in con.execute("SELECT COALESCE(kind,'—'), COUNT(*) FROM graph_edges GROUP BY 1"):
                out["kinds"][row[0] or "—"] = row[1]
        for row in con.execute("SELECT COALESCE(kind,'—'), COUNT(*) FROM graph_nodes GROUP BY 1 ORDER BY 2 DESC LIMIT 12"):
            out["node_kinds"][row[0] or "—"] = row[1]
        for row in con.execute("SELECT COALESCE(material,''), COUNT(*) FROM graph_nodes "
                               "WHERE COALESCE(material,'')<>'' GROUP BY 1 ORDER BY 2 DESC LIMIT 10"):
            out["materials"].append({"value": row[0], "count": row[1]})
    finally:
        con.close()
    _FACET_CACHE[key] = (now, out)
    return out


def _structure(model, basis, fmt, depth):
    """Словарь структуры модели для сравнения. qty суммируется по ключу."""
    model = _canon_model(model)
    con = _con()
    out = {}
    guard = {"n": 0}

    def key_of(card):
        des = (card.get("designation") or card.get("model") or "").upper().strip()
        rev = (card.get("rev") or "").upper().strip()
        if basis == "model":
            return card.get("model") or ""
        if basis in ("designation_rev", "designation+rev", "rev"):
            return des + "::" + rev
        return des

    def walk(parent, level, path, mult):
        if level > depth or guard["n"] > 20000:
            return
        rows = con.execute(
            # V241: `MAX(qty)` по паре (дедуп двух источников `asm_comp`/`plm_tree`), не `SUM`.
            "SELECT child, MAX(qty) FROM links WHERE parent=? "
            "AND (origin IS NULL OR origin<>'built') "
            "AND (source IS NULL OR source NOT IN ('mentions','family')) "
            "GROUP BY child ORDER BY child", (parent,)).fetchall()
        for child, q in rows:
            card = _node_card(con, child)
            if _is_service(card.get("model")):
                continue
            k = key_of(card)
            mk = k if fmt == "consolidated" else (path + ">" + k)
            attrs = {"qty": int(q or 1), "name": card.get("name") or "",
                     "material": card.get("material") or "", "rev": card.get("rev") or "",
                     "kind": card.get("kind") or "", "model": child, "level": level}
            if mk in out:
                out[mk]["qty"] += attrs["qty"]
            else:
                out[mk] = attrs
            guard["n"] += 1
            walk(child, level + 1, mk, 1)
    walk(model, 0, key_of(_node_card(con, model)), 1)
    con.close()
    return out


def compare(data=None):
    data = data or {}
    try:
        left = _safe_model(data.get("left"))
        right = _safe_model(data.get("right"))
    except Exception as e:
        return {"ok": False, "error": str(e)}
    basis = str(data.get("basis") or "designation")
    fmt = str(data.get("format") or "structured")
    depth = max(1, min(int(data.get("depth") or 6), 10))
    L = _structure(left, basis, fmt, depth)
    R = _structure(right, basis, fmt, depth)
    rows = []
    for k in sorted(set(L) | set(R)):
        a, b = L.get(k), R.get(k)
        if a and not b:
            rows.append({"op": "ADD", "key": k, "left": a, "right": None})
        elif b and not a:
            rows.append({"op": "DEL", "key": k, "left": None, "right": b})
        else:
            changed = [f for f in ("qty", "name", "material", "rev", "kind") if a.get(f) != b.get(f)]
            if changed:
                rows.append({"op": "MOD", "key": k, "left": a, "right": b, "fields": changed})
            else:
                rows.append({"op": "SAME", "key": k, "left": a, "right": b})
    sections = {
        "complete": rows,
        "differences": [r for r in rows if r["op"] != "SAME"],
        "common": [r for r in rows if r["op"] == "SAME"],
        "unique_left": [r for r in rows if r["op"] == "ADD"],
        "unique_right": [r for r in rows if r["op"] == "DEL"],
    }
    counts = {op: sum(1 for r in rows if r["op"] == op) for op in ("ADD", "DEL", "MOD", "SAME")}
    return {"ok": True, "left": left, "right": right, "basis": basis, "format": fmt,
            "depth": depth, "rows": rows, "sections": sections, "counts": counts}


def _load_views():
    try:
        d = json.loads(VIEWS_FILE.read_text(encoding="utf-8"))
        return d.get("views") if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_views(views):
    VIEWS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = VIEWS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"views": views}, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(VIEWS_FILE))


def views(action="list", name="", filters=None):
    if action == "list":
        return {"ok": True, "views": [{"name": k, **v} for k, v in _load_views().items()]}
    name = str(name or "").strip()[:60]
    if not name or "/" in name or "\\" in name:
        return {"ok": False, "error": "нужно имя среза (без / и \\)"}
    with _VIEWS_LOCK:
        allv = _load_views()
        if action == "save":
            allv[name] = {"filters": filters or {}, "saved": time.strftime("%Y-%m-%d %H:%M:%S")}
            _save_views(allv)
            return {"ok": True, "name": name, "views": list(allv)}
        if action == "delete" or action == "del":
            allv.pop(name, None)
            _save_views(allv)
            return {"ok": True, "deleted": name, "views": list(allv)}
    return {"ok": False, "error": "действие views: list|save|delete"}


def _rebuild_fts():
    try:
        con = sqlite3.connect(str(LOCAL_DB), timeout=5)
        try:
            con.execute("DELETE FROM plm_search")
            con.execute(
                "INSERT INTO plm_search(model,designation,name,material,path,params) "
                "SELECT s.model, COALESCE(s.designation,''), COALESCE(s.name,''), "
                "COALESCE(s.material,''), COALESCE(s.path,''), '' FROM snapshots s "
                "WHERE s.rowid IN (SELECT MAX(rowid) FROM snapshots GROUP BY model)")
            con.commit()
        finally:
            con.close()
    except Exception as exc:
        _home("PLM", "ERROR", "fts_rebuild", msg=str(exc))


def occurrences(model):
    model = _safe_model(model)
    ck = _canon_model(model)
    con = _con()
    try:
        rows = [dict(r) for r in con.execute(
            "SELECT parent, child, instance_path, refset, load_state, SUM(qty) AS qty, "
            "MAX(transform) AS transform, MAX(source) AS source FROM occurrences "
            "WHERE parent=? OR child=? "
            "GROUP BY parent, child, instance_path, refset, load_state "
            "ORDER BY parent, child LIMIT 1000", (ck, ck)).fetchall()]
        if not rows:
            rows = [{"parent": r[0], "child": r[1], "instance_path": r[0] + ">" + r[1],
                     "refset": "", "load_state": "", "qty": r[2] or 1,
                     "transform": "", "source": "links"}
                    for r in con.execute(
                        "SELECT parent, child, SUM(COALESCE(qty,1)) FROM links WHERE parent=? "
                        "AND (origin IS NULL OR origin<>'built') GROUP BY parent, child "
                        "ORDER BY child LIMIT 1000", (ck,)).fetchall()]
        for r in rows:
            r["refset"] = r.get("refset") or "—"
            r["load_state"] = r.get("load_state") or "—"
            r["instance_path"] = r.get("instance_path") or "—"
        return {"ok": True, "model": model, "items": rows, "total": len(rows)}
    finally:
        con.close()


def variants(model):
    model = _safe_model(model)
    ck = _canon_model(model)
    con = _con()
    try:
        rows = []
        try:
            rows += [dict(r) for r in con.execute(
                "SELECT generic, instance, params, source, 'family' AS via FROM family "
                "WHERE generic=? OR instance=? LIMIT 500",
                (ck, ck)).fetchall()]
        except sqlite3.Error as exc:
            _home("PLM", "WARN", "variants_family", msg=str(exc))
        try:
            rows += [dict(r) for r in con.execute(
                "SELECT parent AS generic, child AS instance, '' AS params, source, 'links' AS via "
                "FROM links WHERE source='family' AND (parent=? OR child=?) "
                "LIMIT 500", (ck, ck)).fetchall()]
        except sqlite3.Error as exc:
            _home("PLM", "WARN", "variants_links", msg=str(exc))
        for r in rows:
            r["params"] = r.get("params") or "—"
        return {"ok": True, "model": model, "items": rows, "total": len(rows)}
    finally:
        con.close()


def revisions(model):
    model = _safe_model(model)
    ck = _canon_model(model)
    con = _con()
    try:
        rows = []
        try:
            rows += [{"kind": "changes", "date": r[4] or "", "who": r[3] or "",
                      "rev": r[1] or "", "detail": (r[2] or "") + ": " + (r[0] or "")}
                     for r in con.execute(
                         "SELECT item, rev, kind, who, ts FROM changes WHERE item=? "
                         "ORDER BY ts DESC LIMIT 300", (ck,)).fetchall()]
        except sqlite3.Error as exc:
            _home("PLM", "WARN", "revisions_changes", msg=str(exc))
        try:
            rows += [{"kind": "history", "date": r[1] or "", "who": (r[2] or "") + " / " + (r[3] or ""),
                      "rev": r[4] or "", "detail": r[5] or ""}
                     for r in con.execute(
                         "SELECT model, ts, user, computer, rev, action FROM history "
                         "WHERE model=? ORDER BY ts DESC LIMIT 300", (ck,)).fetchall()]
        except sqlite3.Error as exc:
            _home("PLM", "WARN", "revisions_history", msg=str(exc))
        try:
            rows += [{"kind": "arch", "date": r[1] or "", "who": "архив", "rev": "",
                      "detail": (r[2] or "") + ": " + (r[3] or "") + " → " + (r[4] or "")}
                     for r in con.execute(
                         "SELECT model, arch_date, dim, old_val, new_val FROM arch_dim_ch "
                         "WHERE model=? ORDER BY arch_date DESC LIMIT 300", (ck,)).fetchall()]
        except sqlite3.Error as exc:
            _home("PLM", "WARN", "revisions_arch", msg=str(exc))
        rows.sort(key=lambda x: x.get("date") or "", reverse=True)
        return {"ok": True, "model": model, "items": rows[:500], "total": len(rows)}
    finally:
        con.close()


def _docx_xml(s):
    return html.escape(str(s if s is not None else ""), quote=False)


def docx_bytes(model):
    model = _canon_model(_safe_model(model))
    con = _con()
    try:
        card = _node_card(con, model)
        children = con.execute(
            # V241: `MAX(qty)` по паре (дедуп двух источников), не `SUM`.
            "SELECT child, MAX(qty), kind FROM links WHERE parent=? "
            "AND (origin IS NULL OR origin<>'built') GROUP BY child ORDER BY child",
            (model,)).fetchall()
    finally:
        con.close()
    rows = "".join(
        "<w:tr><w:tc><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:tc></w:tr>" % (
            _docx_xml(i + 1), _docx_xml(r[0]), _docx_xml(r[1])) for i, r in enumerate(children))
    body = (
        '<w:p><w:r><w:rPr><w:b/><w:sz w:val="32"/></w:rPr><w:t>%s</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>Модель: %s</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>Наименование: %s · ревизия: %s · материал: %s · тип: %s</w:t></w:r></w:p>'
        '<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>Состав</w:t></w:r></w:p>'
        '<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/></w:tblPr>'
        '<w:tr><w:tc><w:p><w:r><w:rPr><w:b/></w:rPr><w:t>№</w:t></w:r></w:p></w:tc>'
        '<w:tc><w:p><w:r><w:rPr><w:b/></w:rPr><w:t>Ребёнок</w:t></w:r></w:p></w:tc>'
        '<w:tc><w:p><w:r><w:rPr><w:b/></w:rPr><w:t>Кол-во</w:t></w:r></w:p></w:tc></w:tr>'
        "%s</w:tbl>"
    ) % (_docx_xml(card.get("designation") or model), _docx_xml(model),
         _docx_xml(card.get("name")), _docx_xml(card.get("rev")),
         _docx_xml(card.get("material")), _docx_xml(card.get("kind")), rows)
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           '<w:body>%s<w:sectPr/></w:body></w:document>' % body)
    content_types = ('<?xml version="1.0" encoding="UTF-8"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                     '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)
    return buf.getvalue(), card


def html_card(model):
    model = _canon_model(_safe_model(model))
    con = _con()
    try:
        card = _node_card(con, model)
        children = con.execute(
            # V241: `MAX(qty)` по паре (дедуп двух источников), не `SUM`.
            "SELECT child, MAX(qty) FROM links WHERE parent=? "
            "AND (origin IS NULL OR origin<>'built') GROUP BY child ORDER BY child", (model,)).fetchall()
    finally:
        con.close()
    tr = "".join("<tr><td>%s</td><td>%s</td></tr>" % (html.escape(str(r[0])), r[1]) for r in children)
    import plm_scanner as _sc
    st = card.get("regen_state") or ""
    cls = {"clean": "clean", "dirty": "dirty", "archive_797": "archive"}.get(st, "")
    badge = html.escape(_sc.REGEN_LABELS.get(st, "—"))
    body = ("<!doctype html><meta charset='utf-8'><title>PLM %s</title>"
            "<style>body{font:14px Segoe UI,Arial;margin:24px}table{border-collapse:collapse}"
            "td,th{border:1px solid #ccc;padding:5px 8px}"
            ".badge{display:inline-block;border:1px solid #bbb;border-radius:999px;"
            "padding:2px 8px;font-size:12px}"
            ".badge.clean{border-color:#1f5b31;color:#1f7a3d}"
            ".badge.dirty{border-color:#8a2a2a;color:#b23434}"
            ".badge.archive{border-color:#6b5b1f;color:#8a7a2a}</style>"
            "<h1>%s — %s <span class=\"badge %s\">%s</span></h1>"
            "<p>Модель: <b>%s</b> · ревизия %s · материал %s · тип %s</p>"
            "<h2>Состав</h2><table><tr><th>Ребёнок</th><th>Кол-во</th></tr>%s</table>") % (
        html.escape(model), html.escape(card.get("designation") or model), html.escape(card.get("name") or ""),
        cls, badge,
        html.escape(model), html.escape(card.get("rev") or "—"), html.escape(card.get("material") or "—"),
        html.escape(card.get("kind") or "—"), tr)
    return body.encode("utf-8")


def query(f):
    f = f or {}
    model = f.get("model")
    if model:
        model = _safe_model(model)
        con = _con()
        try:
            direction = "up" if f.get("direction") == "up" else "down"
            nodes, edges = _edge_rows(con, model, direction, f.get("depth") or 2, f)
            if f.get("hide_singles"):
                nodes = [n for n in nodes if not (n.get("n_up") == 0 or n.get("n_down") == 0)]
            nodes = _filter_nodes(nodes, f)
            return {"ok": True, "model": model, "items": nodes, "edges": edges,
                    "total": len(nodes), "shown": len(nodes)}
        finally:
            con.close()
    lim = max(1, min(int(f.get("limit") or 200), 2000))
    con = _con()
    try:
        rows = con.execute("SELECT * FROM graph_nodes ORDER BY n_down DESC, model LIMIT ?",
                           (lim * 3,)).fetchall()
        nodes = [_node_card(con, dict(r)["model"]) for r in rows]
    finally:
        con.close()
    nodes = _filter_nodes(nodes, f)
    if f.get("hide_duplicates"):
        nodes = _dedupe(nodes)
    if f.get("hide_singles"):
        nodes = [n for n in nodes if not (n.get("n_up") == 0 or n.get("n_down") == 0)]
    total = len(nodes)
    nodes = nodes[:lim]
    return {"ok": True, "items": nodes, "edges": [], "total": total, "shown": len(nodes)}


def consolidated(model, depth=8, f=None):
    model = _safe_model(model)
    ck = _canon_model(model)
    f = f or {}
    depth = max(1, min(int(depth or 8), 12))
    hide_fast = bool(f.get("hide_fasteners", False))
    con = _con()
    try:
        import plm_queries as _q
        sql = ("WITH RECURSIVE bom(root, child, lvl, qty, path) AS ("
               " SELECT parent, child, 1, COALESCE(qty,1), parent||'>'||child FROM links"
               "  WHERE parent=? AND (source IS NULL OR source NOT IN ('mentions','family'))"
               "   AND (origin IS NULL OR origin<>'built')"
               " UNION ALL"
               " SELECT b.root, l.child, b.lvl+1, b.qty*COALESCE(l.qty,1), b.path||'>'||l.child"
               "  FROM bom b JOIN (" + _q.dedup_pairs_sql(exclude_built=True) + ") l ON l.parent=b.child"
               "  WHERE instr(b.path, '>'||l.child)=0 AND b.lvl < ?"
               ") SELECT child, SUM(qty) AS total, MAX(lvl) AS max_lvl FROM bom "
               "GROUP BY child ORDER BY total DESC, child")
        rows = con.execute(sql, (ck, depth)).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            card = _node_card(con, d["child"])
            if _is_service(card.get("model")):
                continue
            if hide_fast and _is_fastener((card.get("designation") or "") + " " + (card.get("name") or "")):
                continue
            card.update(qty=d.get("total") or 0, lvl=d.get("max_lvl") or 0)
            items.append(card)
        return {"ok": True, "model": model, "items": items, "total": len(items),
                "qty_sum": sum(int(i.get("qty") or 0) for i in items)}
    finally:
        con.close()


def preview_bytes(model):
    model = _canon_model(_safe_model(model))
    con = _con()
    try:
        row = con.execute("SELECT id, preview_blob, preview_fmt FROM media WHERE model=? "
                          "ORDER BY ts DESC LIMIT 1", (model,)).fetchone()
    finally:
        con.close()
    if row and row["preview_blob"]:
        return bytes(row["preview_blob"]), (row["preview_fmt"] or "png")
    mid = row["id"] if row else None
    if mid:
        try:
            with urllib.request.urlopen("%s/preview/%s" % (PREVIEW_HTTP, mid), timeout=3) as r:
                b = r.read()
                ct = r.headers.get("Content-Type") or "image/png"
                fmt = "jpg" if "jpeg" in ct or "jpg" in ct else "png"
                return b, fmt
        except Exception:
            pass
    return None, None


def scan_status():
    lock = LOCAL_DB.parent / "plm.lock"
    worker_state = LOCAL_DB.parent / ".db_worker.json"
    out = {"ok": True, "db": _db(), "db_exists": LOCAL_DB.is_file(),
           "db_mtime": LOCAL_DB.stat().st_mtime if LOCAL_DB.is_file() else 0,
           "db_size": LOCAL_DB.stat().st_size if LOCAL_DB.is_file() else 0,
           "scan": {}, "worker": {}}
    try:
        import plm_settings as _S
        _cfg = _S.load_settings_file()
        out["root_folders"] = _cfg.get("folders") or []
        out["excluded"] = _cfg.get("exclude") or []
        out["settings_version"] = _cfg.get("settings_version")
        out["settings_file"] = _S.SETTINGS_FILE
    except Exception as e:
        out["root_folders"] = []
        out["settings_error"] = str(e)
    try:
        if lock.is_file():
            out["scan"] = json.loads(lock.read_text(encoding="utf-8"))
            out["scan"]["locked"] = True
        else:
            out["scan"] = {"locked": False}
    except Exception as e:
        out["scan"] = {"locked": False, "error": str(e)}
    try:
        if worker_state.is_file():
            out["worker"] = json.loads(worker_state.read_text(encoding="utf-8"))
    except Exception:
        pass
    try:
        con = _con()
        counts = {}
        for name in ("snapshots", "graph_nodes", "graph_edges"):
            try:
                counts[name] = con.execute("SELECT COUNT(*) FROM " + name).fetchone()[0]
            except Exception:
                counts[name] = -1
        try:
            counts["media_blob"] = con.execute(
                "SELECT COUNT(*) FROM media WHERE preview_blob IS NOT NULL").fetchone()[0]
        except Exception:
            counts["media_blob"] = -1
        con.close()
        out["counts"] = counts
    except Exception as e:
        out["counts"] = {}
        out["counts_error"] = str(e)
    out["scan_running"] = bool(out["scan"].get("locked"))
    out["worker_running"] = bool(_RUN["worker"] and _RUN["worker"].is_alive())
    return out


def _safe_roots(roots):
    """V266 (нога P17): политики дисков нет — сканируется ровно то, что в `folders`.
    Пропускается только `exclude`; UNC по-прежнему отбраковывается (контур V236).
    Ключ `allowed_roots` удалён бэкендом (нога P16) — здесь его больше нет."""
    good, bad = [], []
    try:
        import plm_settings as _S
        st = _S.load_settings_file() or {}
    except Exception:
        st = {}
    excl = {str(d).strip().rstrip("\\").upper() for d in (st.get("exclude") or [])}
    for r in roots or []:
        s = str(r or "").strip()
        if not s:
            continue
        if s.upper().startswith("\\\\"):
            bad.append(s)
            continue
        if s.rstrip("\\").upper() in excl:
            continue          # пропускается только exclude
        good.append(s)
    return good, bad


def scan_start(roots=None, full=False, max_mb=8):
    if _network_db():
        return {"ok": False, "error": "База на сетевом диске Z: (только просмотр)"}
    roots = roots or []
    if not roots:
        try:
            import plm_settings as _S
            roots = _S.scan_roots_of(_S.load_settings_file())
        except Exception:
            roots = []
    good, bad = _safe_roots(roots)
    if bad:
        return {"ok": False, "error": "скан запрещён: UNC отбраковывается (сканируется ровно то, что в `folders`)",
                "bad": bad}
    if not good:
        return {"ok": False, "error": "пусто: `folders` не заполнены (или всё попало в `exclude`)",
                "bad": bad}
    if _RUN["scan"] and _RUN["scan"].is_alive():
        return {"ok": False, "error": "скан уже идёт"}

    def _run():
        try:
            os.environ["PLM_DATA_DIR"] = str(LOCAL_DB.parent)
            os.environ["PLM_DB"] = str(LOCAL_DB)
            sys.path.insert(0, str(PLM_DIR))
            spec = importlib.util.spec_from_file_location("plm_nav_engine", str(PLM_DIR / "engine.py"))
            eng = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(eng)
            eng.set_base_dir(str(LOCAL_DB.parent))
            _excl = (eng.scan_config()[1] or [])
            eng.scan_to_base(good, max_mb=float(max_mb), limit=0, full=bool(full),
                             exclude=_excl, recurse=True, latest_only=True)
            _rebuild_fts()
        except BaseException as e:
            import traceback
            (LOCAL_DB.parent / "nav_scan_error.log").write_text(
                traceback.format_exc(), encoding="utf-8")

    t = threading.Thread(target=_run, daemon=True, name="plm-nav-scan")
    _RUN["scan"] = t
    t.start()
    _home("PLM", "ACTION", "scan", "roots=%s" % ",".join(good))
    return {"ok": True, "msg": "скан запущен (локальная база)", "roots": good}


_PROC_STAGES = ("scan", "links", "graph", "worker")
_PROC_LABELS = {"scan": "скан", "links": "связи", "graph": "граф", "worker": "db_worker"}


def _proc_update(**kw):
    with _PROC_LOCK:
        _PROC.update(kw)


def _proc_stage(name, progress=""):
    label = _PROC_LABELS.get(name, name)
    idx = _PROC_STAGES.index(name) + 1 if name in _PROC_STAGES else 0
    _proc_update(status="running", stage=label, stage_key=name, stage_index=idx,
                 progress=progress, error="")
    _home("PLM", "ACTION", "process", "%s: %s" % (label, progress))


def _proc_finish(status, error="", progress=""):
    _proc_update(status=status, error=error, progress=progress,
                 finished=time.strftime("%Y-%m-%dT%H:%M:%S"))


def process_status():
    out = dict(_PROC)
    out["running"] = bool(_RUN["proc"] and _RUN["proc"].is_alive())
    out["scan_running"] = bool(_RUN["scan"] and _RUN["scan"].is_alive())
    out["worker_running"] = bool(_RUN["worker"] and _RUN["worker"].is_alive())
    return out


def _db_roots():
    try:
        row = _one("SELECT v FROM meta WHERE k='roots'")
        return json.loads(row["v"]) if row and row.get("v") else []
    except Exception:
        return []


def process_start(roots=None, full=False, max_mb=8, worker=True, phases=None, batch=200):
    if _network_db():
        return {"ok": False, "error": "База на сетевом диске Z: (только просмотр)"}
    if _RUN["proc"] and _RUN["proc"].is_alive():
        return {"ok": False, "error": "конвейер уже идёт"}
    sys.path.insert(0, str(PLM_DIR))
    try:
        import engine as eng
        want = list(roots or [])
        src = "explicit"
        if not want:
            want = list(eng.scan_config()[0] or [])
            src = "settings"
            if not _safe_roots(want)[0]:
                want = _db_roots()
                src = "db"
        exclude = list(eng.scan_config()[1] or [])
    except Exception as e:
        return {"ok": False, "error": "корни скана: %s" % e}
    good, bad = _safe_roots(want)
    if bad:
        return {"ok": False, "error": "старт запрещён: UNC отбраковывается (сканируется ровно то, что в `folders`)",
                "bad": bad}
    if not good:
        return {"ok": False, "error": "пусто: `folders` не заполнены (или всё попало в `exclude`)",
                "bad": bad}
    stop = threading.Event()
    _RUN["stop"] = stop
    n_stages = 4 if worker else 3

    def _run():
        rid = _home_run_id()
        _set_run_id(rid)
        try:
            os.environ["PLM_DATA_DIR"] = str(LOCAL_DB.parent)
            os.environ["PLM_DB"] = str(LOCAL_DB)
            spec = importlib.util.spec_from_file_location("plm_nav_engine", str(PLM_DIR / "engine.py"))
            eng = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(eng)
            eng.set_base_dir(str(LOCAL_DB.parent))
            _proc_stage("scan", "обход склада…")
            orig_cfg = eng._settings_json

            def _cfg_local():
                d = dict(orig_cfg() or {})
                d["post_scan_build_links"] = False
                d["post_scan_build_graph"] = False
                return d

            def _walk(n, dp):
                _proc_update(progress="найдено файлов: %d" % n)

            def _prog(n, total, added, skipped):
                pct = int(n * 100 / total) if total else 0
                _proc_update(progress="моделей %d/%d (%d%%)" % (n, total, pct))

            eng._settings_json = _cfg_local
            try:
                res = eng.scan_to_base(good, max_mb=float(max_mb), limit=0, full=bool(full),
                                       exclude=exclude, recurse=True, latest_only=True,
                                       progress_cb=_prog, stop_cb=stop.is_set, walk_cb=_walk)
            finally:
                eng._settings_json = orig_cfg
            if res.get("error"):
                raise RuntimeError("scan: %s" % res["error"])
            if stop.is_set():
                return _proc_finish("stopped", progress="остановлено на этапе скана")
            _proc_stage("links", "достройка связей…")
            import plm_build_links as BL
            BL.build()
            if stop.is_set():
                return _proc_finish("stopped", progress="остановлено на этапе связей")
            _proc_stage("graph", "построение графа…")
            import plm_graph_build as GB
            GB.build()
            if stop.is_set():
                return _proc_finish("stopped", progress="остановлено на этапе графа")
            if worker:
                _proc_stage("worker", "резервная копия + A1/A2/B…")
                import plm_db_worker as W
                W.run(str(LOCAL_DB), phases=tuple(phases or ("A1", "A2", "B")),
                      apply=True, batch=int(batch))
            _proc_finish("done", progress="готово")
            _home("PLM", "ACTION", "process_done",
                  "roots=%s worker=%s" % (",".join(good), worker), run_id=rid)
        except BaseException as e:
            import traceback
            try:
                (LOCAL_DB.parent / "nav_process_error.log").write_text(
                    traceback.format_exc(), encoding="utf-8")
            except Exception:
                pass
            _proc_update(status="error", error=str(e), progress="")
            _home("PLM", "ERROR", "process_error", str(e), run_id=rid)

    _proc_update(status="running", stage="скан", stage_key="scan", stage_index=1,
                 stage_total=n_stages, progress="подготовка…",
                 started=time.strftime("%Y-%m-%dT%H:%M:%S"), finished="", error="",
                 roots=good, roots_src=src, worker=bool(worker))
    _home("PLM", "ACTION", "process_start",
          "roots=%s full=%s worker=%s" % (",".join(good), full, worker))
    t = threading.Thread(target=_run, daemon=True, name="plm-nav-process")
    _RUN["proc"] = t
    t.start()
    return {"ok": True, "msg": "конвейер запущен (локальная база)", "roots": good,
            "roots_src": src, "stages": list(_PROC_STAGES[:n_stages])}


def process_stop():
    stop = _RUN.get("stop")
    alive = bool(_RUN["proc"] and _RUN["proc"].is_alive())
    if stop is not None:
        stop.set()
    if alive:
        _proc_update(status="stopping", progress="останавливаю…")
        _home("PLM", "ACTION", "process_stop", "запрошен стоп")
        return {"ok": True, "status": "stopping"}
    _proc_update(status="idle", stage="", stage_key="", progress="")
    return {"ok": True, "status": "idle"}


def worker_run(apply=False, phases=None, batch=200):
    if _network_db():
        return {"ok": False, "error": "База на сетевом диске Z: (только просмотр)"}
    if _RUN["worker"] and _RUN["worker"].is_alive():
        return {"ok": False, "error": "db_worker уже идёт"}
    sys.path.insert(0, str(PLM_DIR))
    import plm_db_worker as W  # noqa: E402

    def _run():
        try:
            W.run(str(LOCAL_DB), phases=tuple(phases or ("A1", "A2", "B")),
                  apply=bool(apply), batch=int(batch))
        except Exception as e:
            (LOCAL_DB.parent / "nav_worker_error.log").write_text(str(e), encoding="utf-8")

    t = threading.Thread(target=_run, daemon=True, name="plm-nav-worker")
    _RUN["worker"] = t
    t.start()
    _home("PLM", "ACTION", "db_worker", "apply=%s phases=%s" % (apply, phases), run_id=_home_run_id())
    return {"ok": True, "msg": "db_worker запущен", "apply": bool(apply)}


def worker_diagnose():
    sys.path.insert(0, str(PLM_DIR))
    import plm_db_worker as W  # noqa: E402
    try:
        return {"ok": True, "data": W.diagnose(str(LOCAL_DB))}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _resolve_series(values):
    if isinstance(values, list):
        return [str(v) for v in values if v]
    if isinstance(values, str) and values.strip():
        return [v for v in values.split(",") if v.strip()]
    return []


def _filters_from_qs(qs):
    f = {}
    for k in ("q", "kind", "material", "sort", "model", "direction"):
        f[k] = (qs.get(k) or [""])[0]
    for k in ("limit", "offset", "depth", "qty_min"):
        try:
            f[k] = int((qs.get(k) or ["0"])[0] or 0)
        except Exception:
            f[k] = 0
    for k in ("channels", "kinds", "dirs", "statuses"):
        f[k] = _resolve_series(qs.get(k) or [])
    for k in ("hide_fasteners", "hide_singles", "hide_service", "hide_mentions", "hide_built", "hide_duplicates"):
        v = (qs.get(k) or ["1" if k in ("hide_service", "hide_mentions", "hide_built") else "0"])[0]
        f[k] = v not in ("0", "false", "False")
    return f


def _send_bytes(handler, data, ctype, filename=None):
    handler.send_response(200)
    handler.send_header("Content-Type", ctype)
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "no-store")
    if filename:
        handler.send_header("Content-Disposition", 'attachment; filename="%s"' % filename)
    handler.end_headers()
    handler.wfile.write(data)
    return True


def _bom_csv(model, items):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["model", "designation", "name", "rev", "material", "qty", "lvl", "kind", "has_drawing"])
    for i in items:
        w.writerow([i.get("model"), i.get("designation"), i.get("name"), i.get("rev"),
                    i.get("material"), i.get("qty"), i.get("lvl"), i.get("kind"),
                    "да" if i.get("has_drawing") else "нет"])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def _bom_html(model, items):
    esc = html.escape
    rows = "".join(
        "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            esc(str(i.get("model") or "")), esc(i.get("designation") or ""), esc(i.get("name") or ""),
            esc(i.get("rev") or ""), esc(i.get("material") or ""), i.get("qty") or 0, i.get("lvl") or 0)
        for i in items)
    body = ("<!doctype html><meta charset='utf-8'><title>Consolidated BOM %s</title>"
            "<style>body{font:14px Segoe UI,Arial;margin:24px}table{border-collapse:collapse;width:100%%}"
            "th,td{border:1px solid #ccc;padding:6px 8px;text-align:left}th{background:#eef}"
            "h1{font-size:18px}</style><h1>Сводный BOM: %s</h1>"
            "<table><tr><th>Модель</th><th>Обозначение</th><th>Наименование</th><th>Ревизия</th>"
            "<th>Материал</th><th>Кол-во</th><th>Ур.</th></tr>%s</table>"
            "<p>Всего позиций: %d</p>") % (esc(model), esc(model), rows, len(items))
    return body.encode("utf-8")


AGENT_ROOT = Path(_PH.AGENT_DIR)          # V242: корень Агента даёт plm_home, не «родитель проекта»


def _agent_mod(name):
    if str(AGENT_ROOT) not in sys.path:
        sys.path.insert(0, str(AGENT_ROOT))
    return importlib.import_module(name)


def _canon_model(name):
    try:
        import creo_read as CR
        return CR.canon_model(name)
    except Exception:
        return str(name or "").strip().upper()


def rules_get():
    RE = _agent_mod("rules_engine")
    doc, err = RE.load()
    out = {"ok": True, "rules": (doc or {}).get("rules") or [], "stats": RE.stats(doc),
           "file": str(RE.rules_file()), "ops": list(RE.OPS),
           "criteria_types": list(RE.CRITERIA_TYPES)}
    if err:
        out["warning"] = err
    return out


def rules_text(rule):
    RE = _agent_mod("rules_engine")
    errs = RE.validate({"schema": RE.SCHEMA_VERSION, "rules": [rule]})
    return {"ok": True, "text": RE.to_text(rule), "errors": errs}


def rules_save_rule(rule, apply):
    if not apply:
        return {"ok": False, "error": "запись запрещена без apply=true"}, 403
    RE = _agent_mod("rules_engine")
    doc, err = RE.load()
    if not doc:
        return {"ok": False, "error": err or "правил нет"}, 400
    rid = str(rule.get("id") or "").strip()
    rules = doc.setdefault("rules", [])
    i = next((k for k, r in enumerate(rules) if r.get("id") == rid), None)
    if i is not None:
        rules[i] = rule
    else:
        rules.append(rule)
    try:
        path = RE.save(doc)
    except RE.RuleError as e:
        return {"ok": False, "error": str(e)}, 400
    _home("BRIDGE", "ACTION", "rules_save", "rule=%s apply=true file=%s" % (rid, path))
    return {"ok": True, "saved": rid, "file": path}, 200


def rules_move_rule(rid, delta, apply):
    if not apply:
        return {"ok": False, "error": "запись запрещена без apply=true"}, 403
    RE = _agent_mod("rules_engine")
    doc, err = RE.load()
    if not doc:
        return {"ok": False, "error": err or "правил нет"}, 400
    try:
        idx = RE.move(doc, rid, int(delta or 0))
        path = RE.save(doc)
    except RE.RuleError as e:
        return {"ok": False, "error": str(e)}, 400
    _home("BRIDGE", "ACTION", "rules_move", "rule=%s delta=%s index=%d" % (rid, delta, idx))
    return {"ok": True, "index": idx, "file": path}, 200


def rules_run_rule(rule, model, root=None, limit=400):
    RE = _agent_mod("rules_engine")
    F = _agent_mod("facts")
    facts, info = F.collect(model, root, limit)
    if info.get("error"):
        return {"ok": False, "error": info["error"]}, 400
    hits = []
    for o in facts:
        good, detail = RE.check_rule(rule, o)
        if good:
            hits.append({"object": o.get("item_name") or o.get("component") or "—",
                         "detail": detail})
    return {"ok": True, "facts": info, "matched": len(hits), "hits": hits[:100]}, 200


# ── V240 (Этап 2, план `D:\AI\ЭСТАФЕТЫ\PLAN_ANALOGS_GEOMETRY_V2.md`): веса только ЖИВЫХ источников ──
# Замер 15.12.2026 (счётчик с диска, mode=ro): `features` — 4 модели из 9 571 ⇒ мёртвый вес 0.30
# снят (0.00: признак остаётся только информацией в reasons). 100 % разложено на живые:
# dims + geo + topo + materials + mass + links = 1.000.
# Процент = Σ(вес·сходство) / Σ(вес) по факторам, у которых есть данные у обеих сторон:
# отсутствующий признак у конкретной детали не даёт нуль, а исключается из знаменателя.
_AW = {"features": 0.00, "dims": 0.14, "geo": 0.22, "topo": 0.20,
       "materials": 0.16, "mass": 0.14, "links": 0.14}
# доли внутри геометрического и топологического факторов (шум `dim_all` не участвует)
_GW = {"hist": 0.60, "ratio": 0.25, "cluster": 0.15}
_TW = {"nbrs": 0.70, "degree": 0.30}
_LIVE = tuple(k for k, v in _AW.items() if v > 0)
# нормировка по доступным факторам не должна превращать одно совпадение в 100 %:
# при одном доступном факторе процент умножается на 0.5, при ≥2 — без затухания
# (проверка качества 15.12.2026: без затухания топ-6 контрольных деталей = только материал).
_MIN_FACTORS = 2


def _close(a, b):
    """близость двух положительных величин: 1 − |Δ|/max (тот же смысл, что масса в V235)."""
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return 0.0
    if a <= 0 or b <= 0:
        return 0.0
    return max(0.0, 1.0 - abs(a - b) / max(a, b))


def _mean_weighted(subs):
    """среднее взвешенное по доступным подфакторам; если сравнивать нечего — None."""
    subs = [(w, s) for w, s in subs if w > 0]
    if not subs:
        return None
    return sum(w * s for w, s in subs) / float(sum(w for w, _ in subs))


def _noise_dim():
    """шум `dim_all` — один дом: `analog_index_worker.NOISE_DIM` (замер 15.12.2026)."""
    try:
        return set(getattr(_agent_mod("analog_index_worker"), "NOISE_DIM", set()))
    except Exception:                                # noqa: BLE001
        return {0.0, 360.0}


def _geo_score(GW, ga, gb):
    """Профиль габаритов V240: гистограмма бакетов 1 мм + ratio + кластер размера."""
    subs = []
    if ga.get("hist") and gb.get("hist"):
        subs.append((_GW["hist"], GW.cosine_hist(ga["hist"], gb["hist"])))
    if ga.get("ratio") and gb.get("ratio"):
        subs.append((_GW["ratio"], _close(ga["ratio"], gb["ratio"])))
    if ga.get("cluster") is not None and gb.get("cluster") is not None:
        d = abs(int(ga["cluster"]) - int(gb["cluster"]))
        subs.append((_GW["cluster"], 1.0 if d == 0 else (0.5 if d == 1 else 0.0)))
    return _mean_weighted(subs)


def _topo_score(GW, ta, tb):
    """Топология V240: общие не-мусорные соседи + близость степени (входимость/исход)."""
    subs = []
    if ta.get("nbrs") and tb.get("nbrs"):
        subs.append((_TW["nbrs"], GW.jaccard(ta["nbrs"], tb["nbrs"])))
    if ta.get("degree") and tb.get("degree"):
        subs.append((_TW["degree"], _close(ta["degree"], tb["degree"])))
    return _mean_weighted(subs)

# ── V237 (Этап A2): blended-формула — 0.5·текст + 0.3·гео + 0.2·топология ──
BW = {"text": 0.50, "geo": 0.30, "topo": 0.20}


def geo_analog(model, top=10):
    """blended-топ по отпечаткам `sim_geo` (текст/гистограмма гео/топология)."""
    GW = _agent_mod("geo_similarity_worker")
    return GW.top_similar(model, int(top or 10), _db())

# ── V235: фоновый индексатор структурных подписей (Контур 1 читает готовый индекс) ──
_IDX = {"status": "idle", "progress": "", "started": "", "finished": "", "error": "",
        "cursor": 0, "total": 0, "changed": 0, "skipped": 0, "batch": 400, "rebuild": False}
_IDX_LOCK = threading.Lock()
_IDX_STOP = threading.Event()


def _idx_update(**kw):
    with _IDX_LOCK:
        _IDX.update(kw)


def _idx_counts():
    try:
        con = _con()
        try:
            out = {
                "models_total": con.execute(
                    "SELECT COUNT(DISTINCT model) FROM snapshots "
                    "WHERE model IS NOT NULL AND model<>''").fetchone()[0],
                "sig_rows": con.execute("SELECT COUNT(*) FROM plm_analog_sig").fetchone()[0],
                "terms_rows": con.execute("SELECT COUNT(*) FROM plm_analog_sig_terms").fetchone()[0],
                "mass_rows": con.execute(
                    "SELECT COUNT(*) FROM plm_analog_sig WHERE mass_avg IS NOT NULL").fetchone()[0],
            }
            # V237 (A2): покрытие blended-отпечатков и FTS — мягко, если колонки ещё не миграцированы
            try:
                out["geo_rows"] = con.execute(
                    "SELECT COUNT(*) FROM plm_analog_sig WHERE sim_geo IS NOT NULL").fetchone()[0]
                out["fts_rows"] = con.execute("SELECT COUNT(*) FROM plm_search_content").fetchone()[0]
            except sqlite3.Error:
                out["geo_rows"], out["fts_rows"] = None, None
            return out
        finally:
            con.close()
    except Exception as e:
        return {"error": str(e)}


def index_status():
    out = dict(_IDX)
    out["ok"] = True
    out["running"] = bool(_RUN.get("analog") and _RUN["analog"].is_alive())
    out["counts"] = _idx_counts()
    try:
        AI = _agent_mod("analog_index_worker")
        st = AI.status(_db())
        out["state_file"] = st.get("state") or {}
    except Exception as e:
        out["state_error"] = str(e)
    return out


def index_start(batch=400, rebuild=False):
    if _network_db():
        return {"ok": False, "error": "индексатор работает только с локальной базой (Z: не трогаем)"}
    if _RUN.get("analog") and _RUN["analog"].is_alive():
        return {"ok": False, "error": "индекс уже строится"}

    def _run():
        AI = _agent_mod("analog_index_worker")
        _IDX_STOP.clear()
        # Старт сбрасывает флаг остановки прошлого прогона: без этого свежий прогон
        # умирал на первой модели из-за живого файла `.analog_worker.stop` (13.12.2026).
        try:
            os.remove(AI._stop_path(_db()))
        except OSError:
            pass
        _idx_update(status="running", started=time.strftime("%Y-%m-%dT%H:%M:%S"), finished="",
                    error="", cursor=0, total=0, changed=0, skipped=0,
                    batch=int(batch), rebuild=bool(rebuild), progress="миграция схемы…")

        def _prog(done, total, changed, skipped):
            pct = int(done * 100 / total) if total else 0
            _idx_update(cursor=done, total=total, changed=changed, skipped=skipped,
                        progress="подписей %d/%d (%d%%)" % (done, total, pct))

        try:
            res = AI.run(str(LOCAL_DB), batch=int(batch), rebuild=bool(rebuild),
                         progress_cb=_prog, stop_cb=_IDX_STOP.is_set)
            if not res.get("ok"):
                _idx_update(status="error", error=str(res.get("error") or ""),
                            finished=time.strftime("%Y-%m-%dT%H:%M:%S"))
                return
            st = "stopped" if res.get("stopped") else "done"
            _idx_update(status=st, finished=time.strftime("%Y-%m-%dT%H:%M:%S"),
                        progress="готово" if st == "done" else "остановлено")
            _home("PLM", "ACTION", "analog_index_done",
                  "models=%s written=%s updated=%s skipped=%s" % (
                      res.get("models"), res.get("written"), res.get("updated"), res.get("skipped")))
        except BaseException as e:
            import traceback
            try:
                (LOCAL_DB.parent / "analog_index_error.log").write_text(
                    traceback.format_exc(), encoding="utf-8")
            except OSError:
                pass
            _idx_update(status="error", error=str(e),
                        finished=time.strftime("%Y-%m-%dT%H:%M:%S"))

    t = threading.Thread(target=_run, daemon=True, name="plm-analog-index")
    _RUN["analog"] = t
    t.start()
    _home("PLM", "ACTION", "analog_index_start",
          "batch=%s rebuild=%s" % (int(batch), bool(rebuild)), path="/api/plm/analog/index/start")
    return {"ok": True, "msg": "индекс запущен (локальная база)",
            "batch": int(batch), "rebuild": bool(rebuild)}


def index_stop():
    AI = _agent_mod("analog_index_worker")
    if not (_RUN.get("analog") and _RUN["analog"].is_alive()):
        return AI.request_stop(_db())
    _IDX_STOP.set()
    _idx_update(status="stopping")
    _home("PLM", "ACTION", "analog_index_stop", "stop requested", path="/api/plm/analog/index/stop")
    return {"ok": True, "msg": "остановка запрошена (сработает на границе порции)"}


def _sig_sets(row):
    """Наборы подписи из кэша `plm_analog_sig` (JSON) + профили V240 (`geo_sig`/`topo_sig`).
    Шум `dim_all` (`NOISE_DIM`) из геометрического набора исключается — тот же смысл, что у V240."""
    try:
        out = {
            "features": set(json.loads(row["feat_json"] or "[]")),
            "dims": {round(float(x), 3) for x in json.loads(row["dim_json"] or "[]")},
            "mass": row["mass_avg"],
            "materials": set(json.loads(row["mat_json"] or "[]")),
            "links": set(json.loads(row["link_json"] or "[]")),
            "geo": json.loads(row["geo_sig"] or "{}"),
            "topo": json.loads(row["topo_sig"] or "{}"),
        }
    except (ValueError, TypeError, IndexError):
        return None
    out["dims"] -= _noise_dim()
    return out


def _mass_sql(con, model):
    """Масса для фолбэка Контур 1 — та же цепочка, что у воркера V236:
    `mass_props` → `bodies.mass` → `params.PRO_UNIT_MASS`."""
    v = con.execute("SELECT AVG(value) FROM mass_props WHERE model=?", (model,)).fetchone()[0]
    if v is not None:
        return v
    v = con.execute("SELECT AVG(mass) FROM bodies WHERE model=?", (model,)).fetchone()[0]
    if v is not None:
        return v
    for r in con.execute("SELECT value FROM params WHERE model=? AND name='PRO_UNIT_MASS'", (model,)):
        try:
            return float(r[0])
        except (TypeError, ValueError):
            pass
    return None


def _fmt_mass(v):
    return "%.3f" % v if abs(v) >= 0.001 else "%.4g" % v


def _score_breakdown(b, o):
    """V240 (Этап 2): процент = Σ(вес·сходство) / Σ(вес) по факторам, доступным у обеих сторон.
    Мёртвый `features` (вес 0.00) в знаменатель не входит, но остаётся информацией в reasons.
    Этап 3 плана `PLAN_ANALOGS_GEOMETRY_V2`: тот же расчёт отдаёт разложение по факторам
    (`parts`: вес, сходство, доля вклада `share`), покрытие `used/live` и признак затухания."""
    GW = _agent_mod("geo_similarity_worker")
    num = den = 0.0
    parts = []

    def put(name, score, reason):
        nonlocal num, den
        w = _AW[name]
        used = w > 0 and score is not None
        if used:
            num += w * score
            den += w
        parts.append({"factor": name, "weight": round(w, 3),
                      "score": None if score is None else round(score, 3),
                      "used": used, "share": 0.0, "reason": reason})

    if b["features"] and o["features"]:
        sh = b["features"] & o["features"]
        put("features", GW.jaccard(b["features"], o["features"]),
            "features: %s" % ", ".join(sorted(sh)[:6]) if sh else "")
    if b["dims"] and o["dims"]:
        sh = b["dims"] & o["dims"]
        put("dims", GW.jaccard(b["dims"], o["dims"]),
            "dim_all: %d общих размеров" % len(sh) if sh else "")
    g = _geo_score(GW, b["geo"], o["geo"])
    if g is not None:
        put("geo", g, "форма: кластер %s↔%s, ratio %s↔%s" % (
            b["geo"].get("cluster"), o["geo"].get("cluster"),
            b["geo"].get("ratio"), o["geo"].get("ratio")))
    t = _topo_score(GW, b["topo"], o["topo"])
    if t is not None:
        put("topo", t, "топология: входимость %s↔%s, соседи %.2f" % (
            b["topo"].get("in"), o["topo"].get("in"),
            GW.jaccard(b["topo"].get("nbrs") or [], o["topo"].get("nbrs") or [])))
    if b["mass"] is not None and o["mass"] is not None:
        c = _close(b["mass"], o["mass"])
        put("mass", c, "масса %s vs %s" % (_fmt_mass(float(b["mass"])),
                                           _fmt_mass(float(o["mass"]))) if c >= 0.9 else "")
    if b["materials"] and o["materials"]:
        sh = b["materials"] & o["materials"]
        put("materials", GW.jaccard(b["materials"], o["materials"]),
            "материал: %s" % ", ".join(sorted(sh)[:3]) if sh else "")
    if b["links"] and o["links"]:
        sh = b["links"] & o["links"]
        put("links", GW.jaccard(b["links"], o["links"]),
            "links-окружение: %d общих" % len(sh) if sh else "")
    used_n = sum(1 for p in parts if p["used"])
    if den <= 0:
        return {"pct": 0.0, "reason": "—", "parts": [], "used": 0,
                "live": len(_LIVE), "conf": None}
    conf = 1.0 if used_n >= _MIN_FACTORS else 0.5
    for p in parts:
        if p["used"]:
            p["share"] = round(p["weight"] * p["score"] / den * 100, 1)
    reasons = [p["reason"] for p in parts if p["reason"]]
    reasons.append("по %d/%d факторам" % (used_n, len(_LIVE)))
    return {"pct": round(num / den * conf * 100, 1), "reason": "; ".join(reasons),
            "parts": parts, "used": used_n, "live": len(_LIVE), "conf": conf}


def _score_parts(b, o):
    """Совместимость с Контуром 1 и тестами V240: только процент и причина."""
    d = _score_breakdown(b, o)
    return d["pct"], d["reason"]


def _nbr_models(con, model, agg=None):
    """Модели, соединённые с моделью рёбрами `graph_edges` (или `links`), без мусорных имён-узлов."""
    AI = _agent_mod("analog_index_worker")
    out = set()
    for sql, args in (
            ('SELECT "from", "to" FROM graph_edges WHERE "from"=? OR "to"=?', (model, model)),
            ("SELECT parent, child FROM links WHERE parent=? OR child=?", (model, model))):
        try:
            for r in con.execute(sql, args):
                for x in (r[0], r[1]):
                    if x and x != model and not AI._garbage(x):
                        out.add(x)
        except sqlite3.Error as exc:
            if agg is not None:   # plm-5r2: latch — счётчик + первая ошибка, запись после цикла
                agg[0] += 1
                if not agg[1]:
                    agg[1] = str(exc)
            else:
                _home("PLM", "WARN", "nbr_models", msg=str(exc), sql=sql)
    return out


def _shared_nbrs(con, canon, cap=60):
    """Кандидаты V240 (Этап 2): модели, разделяющие не-мусорного соседа с canon (родственные узлы)."""
    out = set()
    agg = [0, ""]   # plm-5r2: агрегат вместо ~61–122 одинаковых WARN на запрос
    for n in sorted(_nbr_models(con, canon, agg))[:cap]:
        for x in _nbr_models(con, n, agg):
            if x != canon:
                out.add(x)
    if agg[0]:
        _home("PLM", "WARN", "nbr_models", msg="%d | first: %s" % (agg[0], agg[1]))
    return out


def _analog_indexed(con, canon, sig, top):
    """Контур 1 по предрасчитанному индексу V235 (кандидаты — по перевёрнутому индексу терминов
    V235 без шума `dim_all` + общим не-мусорным соседям V240)."""
    b = _sig_sets(sig)
    if not b:
        return {"ok": False, "error": "подпись не читается: %s" % canon}
    cand, seen = [], set()
    for kind, terms in (("feat", sorted(b["features"])), ("dim", sorted(str(x) for x in b["dims"])),
                        ("mat", sorted(b["materials"])), ("link", sorted(b["links"]))):
        if not terms:
            continue
        q = ("SELECT DISTINCT model FROM plm_analog_sig_terms WHERE kind=? AND term IN (%s) AND model<>?"
             % ",".join("?" * len(terms)))
        for r in con.execute(q, (kind,) + tuple(terms) + (canon,)):
            if r[0] and r[0] not in seen:
                seen.add(r[0])
                cand.append(r[0])
    for m in sorted(_shared_nbrs(con, canon)):
        if m not in seen:
            seen.add(m)
            cand.append(m)
    out = []
    for m in sorted(cand)[:400]:
        row = con.execute("SELECT * FROM plm_analog_sig WHERE model=?", (m,)).fetchone()
        s = _sig_sets(row)
        if not s:
            continue
        d = _score_breakdown(b, s)
        if d["pct"] > 0:
            out.append({"model": m, "pct": d["pct"], "reason": d["reason"],
                        "factors": d["parts"], "used": d["used"],
                        "live": d["live"], "conf": d["conf"]})
    out.sort(key=lambda x: -x["pct"])
    return {"ok": True, "model": canon, "top": top, "source": "index",
            "weights": _AW, "live": list(_LIVE), "results": out[:top]}


def _analog_sql(con, canon, top):
    """Фолбэк Контур 1: прямой SQL по базовым таблицам, если индекс ещё не построен.
    Тот же состав факторов и те же кандидаты, что по индексу (шум `dim_all` исключён)."""
    AI = _agent_mod("analog_index_worker")
    noise = _noise_dim()

    def sets(m):
        feats = {r[0] for r in con.execute("SELECT DISTINCT typename FROM features WHERE model=?", (m,)) if r[0]}
        dims = {round(r[0], 3) for r in con.execute("SELECT DISTINCT nominal FROM dim_all WHERE model=? AND nominal IS NOT NULL", (m,)) if r[0]} - noise
        mass = _mass_sql(con, m)
        mats = {r[0] for r in con.execute("SELECT DISTINCT name FROM materials WHERE model=? AND name IS NOT NULL", (m,)) if r[0]}
        links = {r[0] for r in con.execute("SELECT DISTINCT child FROM links WHERE parent=?", (m,)) if r[0]}
        links |= {r[0] for r in con.execute("SELECT DISTINCT parent FROM links WHERE child=?", (m,)) if r[0]}
        try:
            geo, topo = AI._geo_sig(con, m), AI._topo_sig(con, m)
        except sqlite3.Error:
            geo, topo = {}, {}
        return {"features": feats, "dims": dims, "mass": mass, "materials": mats,
                "links": links, "geo": geo, "topo": topo}

    b = sets(canon)
    cand = set()
    for r in con.execute("SELECT DISTINCT model FROM features WHERE model<>? AND typename IN (SELECT DISTINCT typename FROM features WHERE model=?)", (canon, canon)).fetchall():
        cand.add(r[0])
    for r in con.execute("SELECT DISTINCT model FROM materials WHERE model<>? AND name IN (SELECT DISTINCT name FROM materials WHERE model=?)", (canon, canon)).fetchall():
        cand.add(r[0])
    for r in con.execute("SELECT DISTINCT child FROM links WHERE parent=? UNION SELECT DISTINCT parent FROM links WHERE child=?", (canon, canon)).fetchall():
        cand.add(r[0])
    for r in con.execute("SELECT DISTINCT model, nominal FROM dim_all WHERE model<>? AND nominal IN (SELECT DISTINCT nominal FROM dim_all WHERE model=?)", (canon, canon)).fetchall():
        if r[1] is not None and round(float(r[1]), 3) not in noise:
            cand.add(r[0])
    cand |= _shared_nbrs(con, canon)

    out = []
    for m in sorted(cand)[:400]:
        d = _score_breakdown(b, sets(m))
        if d["pct"] > 0:
            out.append({"model": m, "pct": d["pct"], "reason": d["reason"],
                        "factors": d["parts"], "used": d["used"],
                        "live": d["live"], "conf": d["conf"]})
    out.sort(key=lambda x: -x["pct"])
    return {"ok": True, "model": canon, "top": top, "source": "sql",
            "weights": _AW, "live": list(_LIVE), "results": out[:top]}


def analog_structural(model, top=10):
    raw = str(model or "").strip()
    if not raw:
        return {"ok": False, "error": "укажите модель"}, 400
    con = _con()
    try:
        ck = _canon_model(raw)
        sig = con.execute("SELECT * FROM plm_analog_sig WHERE model=?", (ck,)).fetchone()
        if sig is not None:
            return _analog_indexed(con, ck, sig, int(top)), 200
        base = con.execute("SELECT model FROM snapshots WHERE model=? LIMIT 1", (raw,)).fetchone()
        if not base:
            base = con.execute("SELECT model FROM snapshots WHERE model=? LIMIT 1", (ck,)).fetchone()
        if not base:
            return {"ok": False, "error": "модель не найдена в базе: %s" % raw}, 404
        return _analog_sql(con, _canon_model(base["model"]), int(top)), 200
    finally:
        con.close()


def _analog_csv(res):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["base_model", "model", "pct", "reason"])
    for r in res.get("results") or []:
        w.writerow([res.get("model"), r.get("model"), r.get("pct"), r.get("reason")])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def analog_semantic(model, q="", top=10):
    params = {"name": model or "", "q": q or "", "top": int(top or 10)}
    try:
        AT = _agent_mod("api_tools")
        res = AT.api_call("agent", "find_similar", params, timeout=10)
        if isinstance(res, dict):
            rows = res.get("result") if "result" in res else res
            if not isinstance(rows, list):
                rows = [rows]
            return {"ok": True, "rows": rows, "via": "api_call"}
        _home("BRIDGE", "WARN", "analog_semantic", "api_call: %s" % str(res)[:120])
    except Exception as e:
        _home("BRIDGE", "WARN", "analog_semantic", "api_call err: %s" % str(e)[:120])
    ST = _agent_mod("similar_tools")
    return {"ok": True, "rows": ST.find_similar(**params), "via": "direct"}


def _zone_of(bands, limit, pct):
    """D1: зона по bands(limit) — дом шкалы key_rule.json, здесь только применение."""
    b = bands.get("ge_262144") if (limit or 0) >= 262144 else bands.get("le_131072")
    if not b:
        return "UNKNOWN"
    p = float(pct or 0)
    if p > float(b.get("stop") or 0):
        return "КРАСНАЯ"
    if p >= float(b.get("downshift") or 0):
        return "ОРАНЖЕВАЯ"
    if p > float(b.get("green_max") or 0):
        return "ЖЁЛТАЯ"
    return "ЗЕЛЁНАЯ"


def workers_status():
    """D1 (15.12.2026): фоновые воркеры plm_reader + зоны окна по key_rule.json.
    Только чтение (индексы, state-файлы, реестр сторожа); ничего не запускает и не пишет."""
    out = {"ok": True, "workers": [], "bands": {}, "sessions": []}
    try:
        kr = json.loads((AGENT_ROOT / "loop_watch" / "key_rule.json").read_text(encoding="utf-8"))
        if kr.get("pointer") and kr.get("canonical_home"):
            # V266 (нога P18, фикс BASELINE_DEBT): key_rule.json — указатель, bands — в canonical_home
            kr = json.loads(Path(kr["canonical_home"]).read_text(encoding="utf-8"))
        out["bands"] = kr.get("bands") or {}
    except Exception as e:
        out["bands_error"] = str(e)
    try:
        ai = dict(index_status())
        ai["name"] = "analog_index"
        out["workers"].append(ai)
    except Exception as e:
        out["workers"].append({"name": "analog_index", "error": str(e)})
    try:
        pr = dict(process_status())
        pr["name"] = "scan_process"
        out["workers"].append(pr)
    except Exception as e:
        out["workers"].append({"name": "scan_process", "error": str(e)})
    for name, mod, fn in (("geo", "geo_similarity_worker", "status"),
                          ("db_worker", "plm_db_worker", "diagnose"),
                          ("features", "features_backfill_worker", "status")):
        try:
            m = _agent_mod(mod)
            d = dict(getattr(m, fn)(_db())) if callable(getattr(m, fn, None)) else {}
            d["name"] = name
            if name == "geo":
                d["stop_requested"] = bool(_agent_mod("geo_similarity_worker")._stop_path(_db())
                                           and os.path.isfile(_agent_mod("geo_similarity_worker")._stop_path(_db())))
            out["workers"].append(d)
        except Exception as e:
            out["workers"].append({"name": name, "error": str(e)})
    try:
        reg = json.loads(Path(r"D:\AI\tmp\log\urn\cline\sessions_registry.json").read_text(encoding="utf-8-sig"))
        ent = reg.get("entries") if isinstance(reg, dict) else reg
        for s in ent or []:
            out["sessions"].append({"sid": s.get("sid"), "kind": s.get("kind"),
                                    "status": s.get("status"), "pct": s.get("pct"),
                                    "limit": s.get("limit"),
                                    "zone": _zone_of(out["bands"], s.get("limit"), s.get("pct")),
                                    "measured_at": s.get("measured_at")})
    except Exception as e:
        out["sessions_error"] = str(e)
    try:
        import plm_scheduler as PS
        out["schedule"] = PS.state()
    except Exception as e:
        out["schedule_error"] = str(e)
    return out


def mesh_row(model):
    """Строка `mesh_blobs` по изделию (последняя по ts)."""
    model = _canon_model(_safe_model(model))
    con = _con()
    try:
        return con.execute("SELECT * FROM mesh_blobs WHERE model=? ORDER BY ts DESC LIMIT 1",
                           (model,)).fetchone()
    finally:
        con.close()


def mesh_json(model):
    import mesh_codec
    row = mesh_row(model)
    if not row:
        return {"ok": False, "error": "3D-ячейки нет: нет sidecar или наброска — нужен построитель"}
    d = mesh_codec.decode(bytes(row["blob"]))
    return {"ok": True, "model": row["model"], "path": row["path"], "source": row["source"],
            "bbox": {"min": list(d["bbox"][0]), "max": list(d["bbox"][1])},
            "verts": [list(v) for v in d["verts"]],
            "faces": [list(f) for f in d["faces"]],
            "lines": [list(l) for l in d["lines"]],
            "size": row["size"]}


def mesh_build(model):
    import mesh_codec
    import mesh_builder as MB
    model = _canon_model(_safe_model(model))
    con = _con()
    try:
        row = con.execute("SELECT path FROM snapshots WHERE model=? LIMIT 1", (model,)).fetchone()
    finally:
        con.close()
    if not row:
        return {"ok": False, "error": "изделие не найдено в базе"}
    mesh = MB.build(row["path"], precise=True)
    if not mesh:
        return {"ok": False, "error": "CREO не отвечает или экспорт vrml не дал mesh (Creo должен быть запущен)",
                "path": row["path"]}
    con2 = sqlite3.connect(str(LOCAL_DB))
    con2.row_factory = sqlite3.Row
    try:
        r = MB.store(con2, row["path"], model, mesh)
    finally:
        con2.close()
    return {"ok": True, "model": model, "source": mesh["source"],
            "verts": len(mesh["verts"]), "faces": len(mesh.get("faces") or []),
            "size": len(mesh_codec.encode(mesh["verts"], mesh.get("faces"), mesh.get("lines")))}


def widget_html(model):
    """Самодостаточный HTML-виджет для карточки товара WordPress (данные + мини-рендерер)."""
    data = mesh_json(model)
    if not data.get("ok"):
        return "<!-- " + str(data.get("error")) + " -->"
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "plm", "widget3d.js")
    js = open(p, encoding="utf-8").read() if os.path.isfile(p) else ""
    payload = json.dumps({"model": data["model"], "bbox": data["bbox"], "verts": data["verts"],
                          "faces": data["faces"], "lines": data["lines"]}, separators=(",", ":"))
    return ('<div class="plm3d-widget">\n'
            '<canvas id="plm3d-c" width="320" height="240" '
            'style="background:#0a0e13;border:1px solid #263041;border-radius:10px;max-width:100%"></canvas>\n'
            '<div style="font:11px sans-serif;color:#8b98a9">3D-виджет · PLM Reader V247 · '
            '<span id="plm3d-info"></span></div>\n</div>\n<script>\n' + js + '\nvar DATA = ' + payload + ';\n'
            'var c = document.getElementById("plm3d-c");\nwindow.MESH3D.render(c, DATA);\n'
            'document.getElementById("plm3d-info").textContent = DATA.verts.length + " вершин, " + '
            'DATA.faces.length + " граней, " + DATA.model;\n</script>')


_BP_TTL = 60
_BP_CACHE = {"t": 0.0, "data": None}

def blueprint_status(force=False):
    """V268 (нога B1): сводка 4 узлов конвейера для GET /api/plm/blueprint.
    Строго `mode=ro` через `_con()`, только COUNT, без обхода дерева; к шаре (Z:) не
    обращается: узел 3 даёт честный статус без check() (§4.2, правило шары). Сам файл
    активной БД может лежать рядом со складом — это штатный путь V266.
    P3 ревью: TTL-кэш 60 с — горячая ручка не гоняет COUNT/updater на каждый loads."""
    now = time.time()
    if not force and _BP_CACHE["data"] is not None and now - _BP_CACHE["t"] < _BP_TTL:
        return _BP_CACHE["data"]
    nodes = []

    def _cnt(sql):
        try:
            r = _one(sql)
            return int(r["c"]) if r and r.get("c") is not None else 0
        except Exception as e:                      # noqa: BLE001
            _home("api", "WARN", "blueprint_cnt", msg=str(e), sql=sql)
            return None

    try:
        import plm_settings as _S
        st = _S.load_settings_file()
        st_err = ""
    except Exception as e:                          # noqa: BLE001
        st = {}
        st_err = str(e)

    # — Узел 1. Склад Creo (настройки + время последнего скана из `changes`) —
    n1 = {"node": "Склад Creo", "ok": None, "status": "", "action_needed": "", "metrics": {}}
    n1["metrics"]["folders"] = len(st.get("folders") or [])
    n1["metrics"]["exclude"] = len(st.get("exclude") or [])
    try:
        r = _one("SELECT MAX(ts) AS ts FROM changes")
        n1["metrics"]["last_scan"] = r["ts"] if r and r.get("ts") else None
    except Exception as e:                          # noqa: BLE001
        n1["metrics"]["last_scan_error"] = str(e)
    n1["ok"] = bool(n1["metrics"]["folders"])
    n1["status"] = "настроено" if n1["ok"] else "не настроено"
    n1["action_needed"] = "" if n1["ok"] else "задать 'folders' в настройках"
    if st_err:
        n1["metrics"]["settings_error"] = st_err
    nodes.append(n1)

    # — Узел 2. Единая БД и связи (счётчики по реальным таблицам plm_schema.py) —
    n2 = {"node": "Единая БД и связи", "ok": None, "status": "", "action_needed": "", "metrics": {}}
    for key in ("snapshots", "links", "media", "mesh_blobs"):
        n2["metrics"][key] = _cnt("SELECT COUNT(*) AS c FROM " + key)
    try:
        import plm_database as _DB
        code_v = int(_DB.SCHEMA_VERSION)
        db_v = int(_DB.schema_version(str(LOCAL_DB)))
        n2["metrics"]["schema"] = {"code": code_v, "db": db_v, "match": code_v == db_v}
        n2["ok"] = code_v == db_v and all(n2["metrics"][k] is not None
                                          for k in ("snapshots", "links", "media", "mesh_blobs"))
    except Exception as e:                          # noqa: BLE001
        n2["metrics"]["schema_error"] = str(e)
    cnt_failed = any(n2["metrics"][k] is None for k in ("snapshots", "links", "media", "mesh_blobs"))
    n2["status"] = "сходится" if n2["ok"] else ("сбой COUNT" if cnt_failed else "нечего проверять")
    n2["action_needed"] = "" if n2["ok"] else ("проверить доступность БД" if cnt_failed
                                                else "мигрировать базу (plm_database.migrate)")
    nodes.append(n2)

    # — Узел 3. Обновление на шару —
    n3 = {"node": "Обновление на шару", "ok": None, "status": "", "action_needed": "", "metrics": {}}
    n3["metrics"]["app_version"] = getattr(_engine, "VERSION", None)
    target = str((st or {}).get("update_target") or "").strip()
    n3["metrics"]["update_target"] = target or None
    if not target:
        n3["status"] = "путь не задан"
        n3["action_needed"] = "задать update_target в настройках"
    elif target.upper().startswith("Z:") or target.startswith("\\\\"):
        # V268 (P1/P9 ревью): к Z:/UNC не обращаемся (§4.2, правило шары) — честный статус без check()
        n3["status"] = "настроен (шара Z:); агент не проверяет"
        n3["action_needed"] = "шару обновляет только владелец лично (правило шары)"
    elif not os.path.isdir(target):
        n3["ok"] = False
        n3["status"] = "путь недоступен"
        n3["action_needed"] = "проверить доступность update_target"
    else:
        try:
            import plm_updater as _U
            res = _U.check(target)
            n3["metrics"]["check"] = {k: res.get(k) for k in
                                      ("mode", "status", "source_version", "target_version")}
            n3["metrics"]["changed_count"] = len(res.get("changed") or [])
            n3["ok"] = bool(res.get("ok"))
            n3["status"] = str(res.get("status") or "")
            n3["action_needed"] = res.get("error") or ("есть обновление — по процедуре релиза"
                                                       if n3["status"] == "доступно обновление" else "")
        except Exception as e:                      # noqa: BLE001
            n3["ok"] = False
            n3["status"] = "сбой check: %s" % e
            n3["action_needed"] = "проверить plm_updater"
    nodes.append(n3)

    # — Узел 4. Выгрузка на сайт / Пакеты —
    n4 = {"node": "Выгрузка на сайт / Пакеты", "ok": None, "status": "", "action_needed": "", "metrics": {}}
    env_db = os.environ.get("PLM_EXCHANGE_DB")
    ex_db = Path(env_db) if env_db else PLM_DIR.parent / "agent" / "data" / "exchange.db"
    n4["metrics"]["exchange_db"] = str(ex_db)
    if ex_db.is_file():
        try:
            uri = "file:%s?mode=ro" % urllib.parse.quote(str(ex_db).replace("\\", "/"))
            con = sqlite3.connect(uri, uri=True, timeout=8)
            try:
                r = con.execute("SELECT COUNT(*) AS c, MAX(created) AS last FROM packages").fetchone()
                n4["metrics"]["packages"] = {"count": int(r[0]), "last": r[1]}
            finally:
                con.close()
            n4["ok"] = True
            n4["status"] = "пакеты есть"
            n4["action_needed"] = ""
        except Exception as e:                      # noqa: BLE001
            n4["status"] = "сбой чтения exchange.db: %s" % e
            n4["action_needed"] = "проверить exchange.db"
    else:
        n4["status"] = "НЕТ ДАННЫХ: exchange.db не найден"
        n4["action_needed"] = "пакеты не создавались (plm_exchange_export)"
    n4["metrics"]["product_map"] = None            # НЕТ ДАННЫХ: файл на диске не найден поиском
    n4["status"] += " · product_map.json: НЕТ ДАННЫХ (файл не найден поиском по диску)"
    nodes.append(n4)

    result = {"ok": True, "endpoint": "/api/plm/blueprint", "db": _db(), "nodes": nodes}
    if not any(str(n.get("status") or "").startswith("сбой") for n in nodes):   # P10 ревью: сбой не кэшируем
        _BP_CACHE["t"] = time.time()
        _BP_CACHE["data"] = result
    return result


def handle_get(handler, p, qs):
    _home("BRIDGE", "INFO", "api", p, path=p)
    try:
        if p == "/api/plm/settings":
            # V249/V251: полный реестр настроек для вкладки «Настройки» (special включён)
            # + фактические корни сканирования, которые реально присутствуют в путях базы.
            import plm_settings as _S
            reg = _S.settings_registry_json()
            try:
                import plm_queries as _Q
                reg["scan_roots_actual"] = _Q.scan_roots_stats(_S.scan_roots_of(_S.load_settings_file()))
            except Exception as e:
                reg["scan_roots_actual"] = {"ok": False, "error": str(e)}
            return auth.json_response(handler, reg)
        if p == "/api/plm/health":
            import plm_bridges as _bridges
            return auth.json_response(handler, _bridges.health())
        if p == "/api/plm/logs":
            # V242: журнал по подслоям — только чтение (mode=ro по закону ручки)
            import plm_logger as _LOG
            sub = (qs.get("layer") or qs.get("sublayer") or [""])[0]
            lvl = (qs.get("level") or [""])[0]
            errors_only = str((qs.get("errors_only") or ["0"])[0]).lower() in ("1", "true", "yes", "да")
            try:
                limit = max(1, min(int((qs.get("limit") or ["200"])[0] or 200), 2000))
            except (TypeError, ValueError):
                limit = 200
            rows = _LOG.read(sub or None, lvl or None, errors_only, limit)
            return auth.json_response(handler, {"ok": True,
                                                "layer": sub or "all",
                                                "level": lvl or "all",
                                                "errors_only": errors_only,
                                                "retention_days": _LOG.retention_days(),
                                                "count": len(rows), "rows": rows})
        if p == "/api/plm/system/update/status":
            # V252: сверка версии и sha256 по манифесту version.json (админ — по авторизации)
            import plm_updater as _U
            return auth.json_response(handler, _U.status())
        if p == "/api/plm/update/status":
            # P24: расширенный dry-run check; target/source — из query (для Z:/шары —
            # только проверка доступности пути, содержимое не читается)
            import plm_updater as _U
            t = str((qs.get("target") or [""])[0]).strip()
            if t and not os.path.isdir(t):
                return auth.json_response(handler, {"ok": False,
                                                     "error": "target недоступен: %s" % t}, 400)
            r = _U.check(target=(t or None),
                         source=str((qs.get("source") or [""])[0]).strip() or None)
            return auth.json_response(handler, r, 200 if r.get("ok") else 400)
        if p == "/api/plm/tops":
            return auth.json_response(handler, tops(_filters_from_qs(qs)))
        if p == "/api/plm/search":
            q = (qs.get("q") or [""])[0]
            lim = int((qs.get("limit") or ["40"])[0] or 40)
            return auth.json_response(handler, search(q, lim))
        if p == "/api/plm/geo":
            # V237 (A2): blended-близость по готовым отпечаткам sim_geo
            return auth.json_response(handler, geo_analog((qs.get("model") or [""])[0],
                                                           int((qs.get("top") or ["10"])[0] or 10)))
        if p == "/api/plm/facets":
            return auth.json_response(handler, facets(_filters_from_qs(qs)))
        if p == "/api/plm/views":
            return auth.json_response(handler, views("list"))
        if p == "/api/plm/children":
            return auth.json_response(handler, children(_filters_from_qs(qs)))
        if p == "/api/plm/parents":
            return auth.json_response(handler, parents(_filters_from_qs(qs)))
        if p.startswith("/api/plm/node/"):
            return auth.json_response(handler, node(p[len("/api/plm/node/"):]))
        if p.startswith("/api/plm/preview/"):
            b, fmt = preview_bytes(p[len("/api/plm/preview/"):])
            if not b:
                return auth.json_response(handler, {"ok": False, "error": "превью нет"}, 404)
            ctype = "image/jpeg" if fmt == "jpg" else "image/png"
            return _send_bytes(handler, b, ctype)
        if p.startswith("/api/plm/mesh/"):
            # V247: 3D-ячейка mesh_blobs — JSON для вьювера, /raw — .s3d, /widget — виджет WP
            sub = p[len("/api/plm/mesh/"):]
            model = sub.split("/")[0]
            if sub.endswith("/raw"):
                row = mesh_row(model)
                if not row:
                    return auth.json_response(handler, {"ok": False, "error": "3D-ячейки нет"}, 404)
                return _send_bytes(handler, bytes(row["blob"]), "application/octet-stream",
                                   (row["model"] or "model") + ".s3d")
            if sub.endswith("/widget"):
                return _send_bytes(handler, widget_html(model).encode("utf-8"), "text/html; charset=utf-8")
            return auth.json_response(handler, mesh_json(model))
        if p == "/api/plm/bom/consolidated":
            model = (qs.get("model") or [""])[0]
            depth = int((qs.get("depth") or ["8"])[0] or 8)
            fmt = (qs.get("format") or [""])[0]
            res = consolidated(model, depth, _filters_from_qs(qs))
            if not res.get("ok"):
                return auth.json_response(handler, res, 400)
            if fmt == "csv":
                return _send_bytes(handler, _bom_csv(model, res["items"]),
                                   "text/csv; charset=utf-8", "bom_%s.csv" % model)
            if fmt == "html":
                return _send_bytes(handler, _bom_html(model, res["items"]),
                                   "text/html; charset=utf-8")
            return auth.json_response(handler, res)
        if p == "/api/plm/occurrences":
            return auth.json_response(handler, occurrences((qs.get("model") or [""])[0]))
        if p == "/api/plm/where_used":
            import plm_queries as Q
            model = _safe_model((qs.get("model") or [""])[0])
            depth = max(1, min(int((qs.get("depth") or ["40"])[0] or 40), 40))
            items = [{"model": n, "depth": d, "qty_total": q, "paths": c}
                     for n, d, q, c in Q.where_used(model, depth)]
            return auth.json_response(handler, {"ok": True, "model": model, "depth": depth,
                                                "items": items, "total": len(items)})
        if p == "/api/plm/summary":
            import plm_queries as Q
            model = _safe_model((qs.get("model") or [""])[0])
            depth = max(1, min(int((qs.get("depth") or ["40"])[0] or 40), 40))
            items = [{"model": n, "designation": d, "name": nm, "material": mat,
                      "qty_total": q, "paths": c}
                     for n, d, nm, mat, q, c in Q.material_summary(model, depth)]
            return auth.json_response(handler, {"ok": True, "model": model, "depth": depth,
                                                "items": items, "total": len(items)})
        if p == "/api/plm/audit/duplicates":
            import plm_queries as Q
            lim = max(1, min(int((qs.get("limit") or ["100"])[0] or 100), 500))
            # V248: `?regen=dirty` — фильтр «Требует регенерации» в Аудите КД
            regen = str((qs.get("regen") or [""])[0] or "").strip().lower()
            t0 = time.time()
            res = Q.audit_duplicates(lim, regen_only=(regen == "dirty"))
            _home("PLM", "INFO", "audit", "audit_duplicates", limit=lim,
                  class1_groups=res["class1"]["groups"],
                  class2_groups=res["class2"]["groups"],
                  class2_designations=res["class2"]["designations"],
                  strict=res["class2"]["strict_groups"],
                  standard=res["class2"]["standard_groups"],
                  ms=int((time.time() - t0) * 1000))
            return auth.json_response(handler, res)
        if p == "/api/plm/compare":
            try:
                a = _safe_model((qs.get("a") or [""])[0])
                b = _safe_model((qs.get("b") or [""])[0])
                t0 = time.time()
                res = compare({"left": a, "right": b,
                               "basis": (qs.get("basis") or ["designation"])[0],
                               "depth": max(1, min(int((qs.get("depth") or ["6"])[0] or 6), 10))})
                _home("PLM", "INFO", "compare", "compare GET", left=a, right=b,
                      basis=res["basis"], depth=res["depth"], counts=res["counts"],
                      ms=int((time.time() - t0) * 1000))
                return auth.json_response(handler, res)
            except ValueError as e:
                _home("PLM", "WARN", "compare", "compare GET rejected", error=str(e))
                return auth.json_response(handler, {"ok": False, "error": str(e)})
        if p == "/api/plm/variants":
            return auth.json_response(handler, variants((qs.get("model") or [""])[0]))
        if p == "/api/plm/revisions":
            return auth.json_response(handler, revisions((qs.get("model") or [""])[0]))
        if p == "/api/plm/export":
            model = (qs.get("model") or [""])[0]
            fmt = (qs.get("format") or ["docx"])[0]
            if fmt == "html":
                b = html_card(model)
                return _send_bytes(handler, b, "text/html; charset=utf-8")
            b, card = docx_bytes(model)
            fname = "PLM_%s.docx" % "".join(c for c in model if c.isalnum() or c in "-_")[:60]
            return _send_bytes(handler, b,
                               "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                               fname)
        if p == "/api/plm/exchange/export":
            model = (qs.get("model") or [""])[0]
            fmt = (qs.get("format") or ["canonical_json"])[0]
            try:
                import plm_exchange_export as X
                b, fname, sha = X.build_package(model, fmt)
            except Exception as e:
                return auth.json_response(handler, {"ok": False, "error": str(e)}, 400)
            ctype = {"canonical_json": "application/json; charset=utf-8",
                     "canonical_xml": "application/xml; charset=utf-8",
                     "canonical_csv": "text/csv; charset=utf-8",
                     "3dxml": "application/xml; charset=utf-8"}.get(fmt, "application/octet-stream")
            return _send_bytes(handler, b, ctype, fname)
        if p == "/api/plm/exchange/packages":
            import plm_exchange_import as XI
            return auth.json_response(handler, XI.list_packages())
        if p.startswith("/api/plm/exchange/package/"):
            import plm_exchange_import as XI
            return auth.json_response(handler, XI.show_package(p.rsplit("/", 1)[-1]))
        if p == "/api/plm/rules":
            return auth.json_response(handler, rules_get())
        if p == "/api/plm/workers":
            return auth.json_response(handler, workers_status())
        if p == "/api/plm/analog":
            model = (qs.get("model") or [""])[0]
            top = int((qs.get("top") or ["10"])[0] or 10)
            res, code = analog_structural(model, top)
            if not res.get("ok"):
                return auth.json_response(handler, res, code)
            if (qs.get("format") or [""])[0] == "csv":
                fname = "analogs_%s.csv" % "".join(c for c in res["model"] if c.isalnum() or c in "-_")[:60]
                return _send_bytes(handler, _analog_csv(res), "text/csv; charset=utf-8", fname)
            return auth.json_response(handler, res)
        if p == "/api/plm/analog/semantic":
            model = (qs.get("model") or [""])[0]
            q = (qs.get("q") or [""])[0]
            top = int((qs.get("top") or ["10"])[0] or 10)
            return auth.json_response(handler, analog_semantic(model, q, top))
        if p == "/api/plm/analog/index/status":
            return auth.json_response(handler, index_status())
        if p == "/api/plm/process/status":
            return auth.json_response(handler, process_status())
        if p == "/api/plm/schedule":
            import plm_scheduler as PS
            return auth.json_response(handler, PS.list_schedule())
        if p == "/api/plm/scan/status":
            return auth.json_response(handler, scan_status())
        if p == "/api/plm/worker/diagnose":
            return auth.json_response(handler, worker_diagnose())
        if p == "/api/plm/blueprint":
            # V268 (нога B1): GET /api/plm/blueprint — сводка 4 узлов конвейера
            return auth.json_response(handler, blueprint_status())
        return auth.json_response(handler, {"error": "нет такого PLM-пути"}, 404)
    except FileNotFoundError as e:
        return auth.json_response(handler, {"ok": False, "error": str(e)}, 404)
    except Exception as e:
        return auth.json_response(handler, {"ok": False, "error": str(e)}, 500)


def handle_post(handler, p, body):
    _home("BRIDGE", "INFO", "api", p, path=p)
    try:
        if isinstance(body, dict):
            data = body
        else:
            data = json.loads(body.decode("utf-8") or "{}") if body else {}
    except Exception as e:
        return auth.json_response(handler, {"ok": False, "error": "JSON: %s" % e}, 400)
    if p == "/api/plm/system/update":
        # V252: штатное обновление узла — только по авторизации и apply=true
        if not data.get("apply"):
            return auth.json_response(handler, {"ok": False,
                                                 "error": "обновление без apply=true"}, 403)
        import plm_updater as _U
        r = _U.apply(apply_flag=True, note=str(data.get("note") or "API"))
        return auth.json_response(handler, r, 200 if r.get("ok") else 400)
    if p == "/api/plm/update/apply":
        # P24: обновление только по явному apply=true; target — из body (песочница)
        # или settings; путь проверяется на доступность, Z: содержимое не читается
        import plm_updater as _U
        if not data.get("apply"):
            return auth.json_response(handler, {"ok": False,
                                                 "error": "обновление без apply=true"}, 403)
        t = str(data.get("target") or "").strip()
        if t and not os.path.isdir(t):
            return auth.json_response(handler, {"ok": False,
                                                 "error": "target недоступен: %s" % t}, 400)
        r = _U.apply(target=(t or None), apply_flag=True, note=str(data.get("note") or "API"))
        return auth.json_response(handler, r, 200 if r.get("ok") else 400)
    if p == "/api/plm/process/start":
        if not data.get("apply"):
            return auth.json_response(handler, {"ok": False,
                                                 "error": "запуск процесса без apply=true"}, 403)
        return auth.json_response(handler, process_start(
            roots=data.get("roots"), full=bool(data.get("full")),
            max_mb=data.get("max_mb") or 8, worker=bool(data.get("worker", True)),
            phases=data.get("phases"), batch=data.get("batch") or 200))
    if p == "/api/plm/process/status":
        return auth.json_response(handler, process_status())
    if p == "/api/plm/process/stop":
        return auth.json_response(handler, process_stop())
    if p == "/api/plm/mesh/build":
        return auth.json_response(handler, mesh_build(data.get("model")))
    if p == "/api/plm/analog/index/start":
        return auth.json_response(handler, index_start(data.get("batch") or 400, bool(data.get("rebuild"))))
    if p == "/api/plm/analog/index/stop":
        return auth.json_response(handler, index_stop())
    if p == "/api/plm/query":
        return auth.json_response(handler, query(data.get("filters") or data))
    if p == "/api/plm/compare":
        return auth.json_response(handler, compare(data))
    if p == "/api/plm/views":
        return auth.json_response(handler, views("save", data.get("name"), data.get("filters")))
    if p == "/api/plm/scan/start":
        if not data.get("apply"):
            return auth.json_response(handler, {"ok": False,
                                                "error": "запись запрещена без apply=true"}, 403)
        return auth.json_response(handler, scan_start(data.get("roots"), data.get("full"),
                                                      data.get("max_mb") or 8))
    if p == "/api/plm/exchange/import":
        import plm_exchange_import as XI
        try:
            r = XI.import_file(data.get("file") or "", data.get("format") or "auto",
                               bool(data.get("apply")))
        except Exception as e:
            _home("PLM", "ERROR", "exchange_import", str(e))
            return auth.json_response(handler, {"ok": False, "error": str(e)}, 400)
        _home("PLM", "ACTION", "exchange_import",
              "package=%s apply=%s matched=%s" % (r.get("package_id"), r.get("apply"), r.get("matched")))
        return auth.json_response(handler, r)
    if p == "/api/plm/workers/schedule":
        if not data.get("apply"):
            return auth.json_response(handler, {"ok": False,
                                                 "error": "запись расписания без apply=true"}, 403)
        import plm_scheduler as PS
        return auth.json_response(handler, PS.set_schedule(data))
    if p == "/api/plm/workers/schedule/run":
        if not data.get("apply"):
            return auth.json_response(handler, {"ok": False,
                                                 "error": "запуск расписания без apply=true"}, 403)
        import plm_scheduler as PS
        try:
            return auth.json_response(handler, PS.run_schedule())
        except Exception as e:
            return auth.json_response(handler, {"ok": False, "error": str(e)}, 400)
    if p == "/api/plm/schedule":
        import plm_scheduler as PS
        return auth.json_response(handler, PS.add_schedule(data.get("time") or "",
                                                           data.get("tasks") or []))
    if p.startswith("/api/plm/schedule/") and p.endswith("/run"):
        if not data.get("apply"):
            return auth.json_response(handler, {"ok": False,
                                                "error": "запись/запуск без apply=true"}, 403)
        sid = p.split("/")[-2]
        try:
            import plm_scheduler as PS
            return auth.json_response(handler, PS.run_now(sid))
        except Exception as e:
            return auth.json_response(handler, {"ok": False, "error": str(e)}, 400)
    if p == "/api/plm/worker/run":
        if not data.get("apply"):
            return auth.json_response(handler, {"ok": False,
                                                "error": "запись запрещена без apply=true"}, 403)
        return auth.json_response(handler, worker_run(True, data.get("phases"), data.get("batch") or 200))
    if p == "/api/plm/settings":
        # V249: запись настроек — валидация по реестру, бэкап settings.json.pre_*, reset.
        if not data.get("apply"):
            return auth.json_response(handler, {"ok": False,
                                                 "error": "запись настроек без apply=true"}, 403)
        import plm_settings as _S
        r = _S.update_settings(data.get("values"), data.get("reset"))
        _home("PLM", "ACTION" if r.get("ok") else "ERROR", "settings_update",
              "changed=%d reset=%d" % (len(data.get("values") or {}), len(data.get("reset") or [])))
        return auth.json_response(handler, r, 200 if r.get("ok") else 400)
    if p == "/api/plm/rules":
        res, code = rules_save_rule(data.get("rule") or {}, bool(data.get("apply")))
        return auth.json_response(handler, res, code)
    if p == "/api/plm/rules/move":
        res, code = rules_move_rule(str(data.get("id") or ""), int(data.get("delta") or 0),
                                   bool(data.get("apply")))
        return auth.json_response(handler, res, code)
    if p == "/api/plm/rules/preview":
        return auth.json_response(handler, rules_text(data.get("rule") or {}))
    if p == "/api/plm/rules/run":
        res, code = rules_run_rule(data.get("rule") or {}, str(data.get("model") or ""),
                                   data.get("root") or None, int(data.get("limit") or 400))
        return auth.json_response(handler, res, code)
    return auth.json_response(handler, {"error": "нет такого PLM-пути"}, 404)


def handle_delete(handler, p, body):
    try:
        data = body if isinstance(body, dict) else (json.loads(body.decode("utf-8") or "{}") if body else {})
    except Exception:
        data = {}
    if p == "/api/plm/views":
        return auth.json_response(handler, views("delete", data.get("name")))
    if p.startswith("/api/plm/schedule/"):
        import plm_scheduler as PS
        return auth.json_response(handler, PS.remove_schedule(p.rsplit("/", 1)[-1]))
    return auth.json_response(handler, {"error": "нет такого PLM-пути"}, 404)


def _cli():
    import argparse
    ap = argparse.ArgumentParser(description="PLM Navigator CLI (read-only)")
    ap.add_argument("--tops", action="store_true")
    ap.add_argument("--facets", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--search", metavar="Q")
    ap.add_argument("--bom", metavar="MODEL")
    ap.add_argument("--compare", nargs=2, metavar=("LEFT", "RIGHT"))
    ap.add_argument("--occurrences")
    ap.add_argument("--variants")
    ap.add_argument("--revisions")
    ap.add_argument("--export", metavar="MODEL")
    ap.add_argument("--basis", default="designation")
    ap.add_argument("--format", default="structured")
    a = ap.parse_args()
    if a.tops:
        return tops({"limit": 60})
    if a.facets:
        return facets({})
    if a.status:
        return scan_status()
    if a.search:
        return search(a.search)
    if a.bom:
        return consolidated(a.bom)
    if a.compare:
        return compare({"left": a.compare[0], "right": a.compare[1],
                        "basis": a.basis, "format": a.format})
    if a.occurrences:
        return occurrences(a.occurrences)
    if a.variants:
        return variants(a.variants)
    if a.revisions:
        return revisions(a.revisions)
    if a.export:
        b, card = docx_bytes(a.export)
        return {"ok": True, "model": a.export, "docx_bytes": len(b), "card": card}
    return {"ok": False, "error": "укажите --tops/--facets/--status/--search/--bom/--compare"}


if __name__ == "__main__":
    print(json.dumps(_cli(), ensure_ascii=False, indent=2))
