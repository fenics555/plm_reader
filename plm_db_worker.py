# -*- coding: utf-8 -*-
r"""plm_db_worker.py — БД-работник: перенос старых превью в BLOB `media` и безопасная уборка.

Задача (V226): у ЛЮБОГО пользователя, на любой машине, без ручных костылей и без перескана:
  • Фаза A1 — импорт готовых картинок из старого файлового кэша (`media_cache.json`/папка `media`)
    в таблицу `media` (BLOB), с проверкой заголовка PNG/JPEG и `LENGTH(preview_blob) > 0`;
  • Фаза A2 — добор превью из CAD-файлов порциями (возобновляемо, по курсору, не блокирует);
  • Фаза B — перенос отработанных картинок с диска в урну ТОЛЬКО после верификации строки `media`
    (BLOB>0 + валидный заголовок); сироты (нет пути в `snapshots`) — в подпапку `orphans`;
    прямого удаления нет (перенос в урну).

Путь урны по умолчанию — РЯДОМ С АКТИВНОЙ БАЗОЙ: `<папка_базы>\urn_legacy_previews\<ts>\`
(переносимость по флоту; никаких жёстких `D:\AI\...`).

Состояние между запусками — `<папка_базы>\.db_worker.json` (курсор A2 + счётчики).
"""
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
import plm_logger as _LOG   # V242: сквозной журнал по подслоям (подслой worker)
AGENT = os.path.dirname(HERE)
for _p in (AGENT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                    # noqa: BLE001
    pass


# ── пути ──────────────────────────────────────────────────────────────────────
def _active_db(db_path=None):
    if db_path:
        return db_path
    try:
        import engine as _e
        return _e.active_db()
    except Exception:                                # noqa: BLE001
        return None


def _db_dir(db_path):
    return os.path.dirname(os.path.abspath(db_path))


def media_dir_for(db_path):
    """Папка файловых превью рядом с базой: <папка_базы>/media."""
    return os.path.join(_db_dir(db_path), "media")


def cache_path_for(db_path):
    return os.path.join(_db_dir(db_path), "media_cache.json")


def default_urn_root(db_path):
    """Урна по умолчанию — рядом с активной базой (переносимо между машинами)."""
    return os.path.join(_db_dir(db_path), "urn_legacy_previews")


def _state_path(db_path):
    return os.path.join(_db_dir(db_path), ".db_worker.json")


def _load_state(db_path):
    try:
        with open(_state_path(db_path), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:                                # noqa: BLE001
        return {}


def _save_state(db_path, data):
    try:
        with open(_state_path(db_path), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except OSError as exc:                           # noqa: BLE001
        _LOG.emit("worker", "ERROR", "state_save", 0, False, str(exc))
        pass


# ── утилиты ───────────────────────────────────────────────────────────────────
def _img_fmt(bts):
    if not bts:
        return None
    if bts[:4] == b"\x89PNG":
        return "png"
    if bts[:3] == b"\xff\xd8\xff":
        return "jpg"
    return None


def _load_cache(db_path):
    try:
        with open(cache_path_for(db_path), encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return {k: (list(v) if isinstance(v, (list, tuple)) else [v])
                    for k, v in data.items()}
    except Exception:                                # noqa: BLE001
        pass
    return {}


def _connect(db_path):
    import plm_database as _db
    con = _db.connect_safe(db_path)
    cur = con.cursor()
    cur.execute(
        "CREATE TABLE IF NOT EXISTS media ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT, model TEXT, "
        "preview_blob BLOB, preview_fmt TEXT, size INTEGER, sha TEXT UNIQUE, ts TEXT)")
    try:
        cur.execute("CREATE INDEX IF NOT EXISTS ix_media_path ON media(path)")
        cur.execute("CREATE INDEX IF NOT EXISTS ix_media_model ON media(model)")
    except sqlite3.Error as exc:                     # noqa: BLE001
        _LOG.emit("worker", "ERROR", "index_create", 0, False, str(exc))
        pass
    con.commit()
    return con


def _missing(con):
    try:
        return [r[0] for r in con.execute(
            "SELECT path FROM snapshots WHERE lower(file_ext) IN ('prt','asm','drw') "
            "AND path NOT IN (SELECT path FROM media)")]
    except sqlite3.Error:
        return []


# ── Фаза A1: импорт из старого кэша ──────────────────────────────────────────
def _phase_a1(con, db_path, apply, counters):
    cache = _load_cache(db_path)
    nmodel, first_err = 0, ""
    mdir = media_dir_for(db_path)
    sql = ("INSERT OR IGNORE INTO media(path,model,preview_fmt,preview_blob,size,sha,ts) "
           "VALUES (?,?,?,?,?,?,?)")
    cur = con.cursor()
    for path in _missing(con):
        names = cache.get(path) or []
        blob = fmt = None
        if names and os.path.isdir(mdir):
            for name in names:
                fp = os.path.join(mdir, str(name))
                if not os.path.isfile(fp):
                    continue
                try:
                    with open(fp, "rb") as f:
                        b = f.read()
                except OSError:
                    continue
                fm = _img_fmt(b)
                if fm:
                    blob, fmt = b, fm
                    break
        if not blob:
            continue
        counters["a1_candidates"] += 1
        if not apply:
            counters["a1_would"] += 1
            continue
        model = None
        try:
            row = cur.execute("SELECT model FROM snapshots WHERE path=?", (path,)).fetchone()
            model = row[0] if row else None
        except sqlite3.Error as exc:                 # noqa: BLE001
            nmodel += 1
            if not first_err:
                first_err = "%s: %s" % (path, exc)
        try:
            counters["a1_written"] += cur.execute(
                sql, (path, model, fmt, blob, len(blob),
                      hashlib.sha256(blob).hexdigest(),
                      time.strftime("%Y-%m-%dT%H:%M:%S"))).rowcount
        except sqlite3.Error as exc:                 # noqa: BLE001
            counters["errors"] += 1
            counters.setdefault("error_list", []).append("A1 %s: %s" % (path, exc))
    if nmodel:
        _LOG.emit("worker", "WARN", "a1_model_lookup", 0, False, "%d: %s" % (nmodel, first_err))
    if apply:
        con.commit()


# ── Фаза A2: добор из CAD порциями ───────────────────────────────────────────
def _phase_a2(con, db_path, apply, batch, state, counters):
    import plm_scanner as _sc
    rows = sorted(_missing(con))
    nmodel, first_err = 0, ""
    if not rows:
        state["a2_cursor"] = 0
        return
    cur_off = int(state.get("a2_cursor") or 0)
    if cur_off >= len(rows):
        cur_off = 0
    chunk = rows[cur_off:cur_off + max(1, int(batch))]
    sql = ("INSERT OR IGNORE INTO media(path,model,preview_fmt,preview_blob,size,sha,ts) "
           "VALUES (?,?,?,?,?,?,?)")
    cur = con.cursor()
    processed = 0
    for path in chunk:
        processed += 1
        if not os.path.isfile(path):
            counters["a2_no_file"] += 1
            continue
        try:
            raw = _sc.read_file(path)
        except Exception as exc:                     # noqa: BLE001
            counters["errors"] += 1
            counters.setdefault("error_list", []).append("A2 %s: %s" % (path, exc))
            continue
        if raw is None:
            counters["errors"] += 1
            continue
        blob = fmt = None
        for rec in _sc.extract_media(raw, None):
            b = rec.get("bytes") or b""
            fm = _img_fmt(b)
            if fm:
                blob, fmt = b, fm
                break
        counters["a2_candidates"] += 1
        if not blob:
            counters["a2_no_media"] += 1
            continue
        if not apply:
            counters["a2_would"] += 1
            continue
        model = None
        try:
            r = cur.execute("SELECT model FROM snapshots WHERE path=?", (path,)).fetchone()
            model = r[0] if r else None
        except sqlite3.Error as exc:                 # noqa: BLE001
            nmodel += 1
            if not first_err:
                first_err = "%s: %s" % (path, exc)
        try:
            counters["a2_written"] += cur.execute(
                sql, (path, model, fmt, blob, len(blob),
                      hashlib.sha256(blob).hexdigest(),
                      time.strftime("%Y-%m-%dT%H:%M:%S"))).rowcount
        except sqlite3.Error as exc:                 # noqa: BLE001
            counters["errors"] += 1
            counters.setdefault("error_list", []).append("A2 %s: %s" % (path, exc))
    if nmodel:
        _LOG.emit("worker", "WARN", "a2_model_lookup", 0, False, "%d: %s" % (nmodel, first_err))
    state["a2_cursor"] = cur_off + processed
    if state["a2_cursor"] >= len(rows):
        state["a2_cursor"] = 0
    if apply:
        con.commit()


# ── Фаза B: безопасная уборка в урну ─────────────────────────────────────────
def _phase_b(con, db_path, apply, urn_root, counters):
    mdir = media_dir_for(db_path)
    if not os.path.isdir(mdir):
        return
    cache = _load_cache(db_path)
    try:
        snap_paths = set(r[0] for r in con.execute("SELECT path FROM snapshots") if r[0])
        verified = set()
        for pa, bl in con.execute(
                "SELECT path, preview_blob FROM media WHERE preview_blob IS NOT NULL"):
            if bl and len(bl) > 0 and _img_fmt(bytes(bl)):
                verified.add(pa)
    except sqlite3.Error as exc:                     # noqa: BLE001
        counters["errors"] += 1
        counters.setdefault("error_list", []).append("B media: %s" % exc)
        return
    refs = {}
    for pa, names in cache.items():
        for nm in names:
            refs.setdefault(str(nm), set()).add(pa)
    sha_names = set()
    for pa in snap_paths:
        h = hashlib.sha256(pa.encode("utf-8")).hexdigest()[:20]
        for ex in ("jpg", "bmp", "png"):
            sha_names.add(h + "." + ex)
    try:
        disk = [n for n in os.listdir(mdir) if os.path.isfile(os.path.join(mdir, n))]
    except OSError:
        disk = []
    moves, orphans = [], []
    for nm in disk:
        r = refs.get(nm)
        if r:
            if r <= verified:
                moves.append(nm)
            else:
                counters["b_locked"] += 1
        elif nm not in sha_names:
            orphans.append(nm)
    counters["b_to_move"] = len(moves)
    counters["b_orphans"] = len(orphans)
    if not apply:
        counters["b_would"] = len(moves) + len(orphans)
        return
    try:
        tsd = os.path.join(urn_root, time.strftime("%Y%m%d_%H%M%S"))
        os.makedirs(os.path.join(tsd, "orphans"), exist_ok=True)
    except OSError as exc:                           # noqa: BLE001
        counters["errors"] += 1
        counters.setdefault("error_list", []).append("B urn: %s" % exc)
        return

    def _mv(nm, sub=""):
        src = os.path.join(mdir, nm)
        dst = os.path.join(tsd, sub, nm)
        stem, ext = os.path.splitext(dst)
        k = 1
        while os.path.exists(dst):
            dst = "%s_%d%s" % (stem, k, ext)
            k += 1
        try:
            shutil.move(src, dst)
            return True
        except OSError as exc:                       # noqa: BLE001
            counters["errors"] += 1
            counters.setdefault("error_list", []).append("B move %s: %s" % (nm, exc))
            return False

    gone = set()
    for nm in moves:
        if _mv(nm):
            gone.add(nm)
            counters["b_moved"] += 1
    for nm in orphans:
        if _mv(nm, "orphans"):
            gone.add(nm)
            counters["b_orphans_moved"] += 1
    if gone:
        new_cache = {}
        for pa, names in cache.items():
            keep = [n for n in names if str(n) not in gone]
            if keep and pa in snap_paths:
                new_cache[pa] = keep
        try:
            with open(cache_path_for(db_path), "w", encoding="utf-8") as f:
                json.dump(new_cache, f, ensure_ascii=False)
        except OSError as exc:                       # noqa: BLE001
            counters["errors"] += 1
            counters.setdefault("error_list", []).append("B cache: %s" % exc)
    try:
        if os.path.isdir(mdir) and not os.listdir(mdir):
            os.rmdir(mdir)
    except OSError:
        pass
    try:
        con.execute("PRAGMA optimize")
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except sqlite3.Error as exc:                     # noqa: BLE001
        _LOG.emit("worker", "WARN", "pragma_checkpoint", 0, False, str(exc))
        pass


# ── диагностика (только чтение) ──────────────────────────────────────────────
def diagnose(db_path=None):
    p = _active_db(db_path)
    out = {"db": p, "ok": False}
    if not p or not os.path.isfile(p):
        return out
    con = _connect(p)
    try:
        cur = con.cursor()
        out["snapshots"] = cur.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
        out["media_rows"] = cur.execute("SELECT COUNT(*) FROM media").fetchone()[0]
        out["media_verified"] = 0
        for (bl,) in cur.execute("SELECT preview_blob FROM media WHERE preview_blob IS NOT NULL"):
            if bl and len(bl) > 0 and _img_fmt(bytes(bl)):
                out["media_verified"] += 1
        miss = _missing(con)
        out["missing"] = len(miss)
        cache = _load_cache(p)
        mdir = media_dir_for(p)
        disk = set()
        if os.path.isdir(mdir):
            try:
                disk = set(n for n in os.listdir(mdir) if os.path.isfile(os.path.join(mdir, n)))
            except OSError:
                disk = set()
        out["cache_available"] = sum(
            1 for pa in miss if cache.get(pa) and any(str(n) in disk for n in cache[pa]))
        out["cad_pending"] = out["missing"] - out["cache_available"]
        out["disk_files"] = len(disk)
        try:
            snap_paths = set(r[0] for r in cur.execute("SELECT path FROM snapshots") if r[0])
        except sqlite3.Error:
            snap_paths = set()
        refs = set()
        for pa, names in cache.items():
            if pa in snap_paths:
                refs.update(str(n) for n in names)
        out["orphans"] = len([n for n in disk if n not in refs])
        out["ok"] = True
    finally:
        con.close()
    return out


# ── запуск ────────────────────────────────────────────────────────────────────
def run(db_path=None, phases=("A1", "A2", "B"), apply=True, batch=300,
        urn_root=None, media_dir=None):
    """Выполнить выбранные фазы. Возвращает dict со счётчиками.

    `apply=False` — только план (диск/БД не меняются). `urn_root=None` — урна рядом с базой.
    """
    t0 = time.time()
    p = _active_db(db_path)
    if not p or not os.path.isfile(p):
        return {"ok": False, "error": "база не найдена", "db": p}
    urn_root = urn_root or default_urn_root(p)
    # медиа-папка переопределяется только на время вызова (для изолированных тестов)
    global media_dir_for
    orig = media_dir_for
    if media_dir:
        media_dir_for = lambda _p: media_dir
    c = {"db": p, "apply": bool(apply), "urn_root": urn_root,
         "a1_candidates": 0, "a1_would": 0, "a1_written": 0,
         "a2_candidates": 0, "a2_would": 0, "a2_written": 0,
         "a2_no_file": 0, "a2_no_media": 0,
         "b_to_move": 0, "b_orphans": 0, "b_would": 0, "b_moved": 0,
         "b_orphans_moved": 0, "b_locked": 0, "errors": 0}
    state = _load_state(p)
    con = _connect(p)
    try:
        if apply:
            try:
                ts = time.strftime("%Y%m%d_%H%M%S")
                bdir = os.path.join(_db_dir(p), "backup")
                os.makedirs(bdir, exist_ok=True)
                shutil.copy2(p, os.path.join(bdir, "pre_db_worker_%s.db" % ts))
            except Exception as exc:                 # noqa: BLE001
                con.close()
                if media_dir:
                    media_dir_for = orig
                return {"ok": False, "error": "бэкап не сделан: %s" % exc, "db": p}
        if "A1" in phases:
            _phase_a1(con, p, apply, c)
        if "A2" in phases:
            _phase_a2(con, p, apply, batch, state, c)
        if "B" in phases:
            _phase_b(con, p, apply, urn_root, c)
        state["last_run"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        state["last_summary"] = {k: c[k] for k in
                                 ("a1_written", "a2_written", "b_moved", "b_orphans_moved")}
        _save_state(p, state)
    finally:
        con.close()
        if media_dir:
            media_dir_for = orig
    c["ok"] = True
    _LOG.emit("worker", "ACTION", "db_worker_run", int((time.time() - t0) * 1000), True,
              "a1=%s a2=%s b=%s" % (c.get("a1_written"), c.get("a2_written"), c.get("b_moved")))
    return c


def tick(db_path=None):
    """Автотик после скана/обновления: A1 целиком, A2 ограниченно, B — мягко, сбои не ломают.

    Настройки `db_worker_auto` / `db_worker_batch` / `db_worker_urn` (plm_settings, V226).
    `db_worker_auto=False` — автотик не работает; `db_worker_urn` пуст — урна рядом с базой.
    """
    auto, batch, urn = True, 300, None
    try:
        import plm_scanner as _sc
        auto = bool(_sc.cfg("db_worker_auto", True))
        batch = int(_sc.cfg("db_worker_batch", 300) or 300)
        urn = _sc.cfg("db_worker_urn", "") or None
    except Exception:                                # noqa: BLE001
        pass
    if not auto:
        return {"ok": True, "skipped": "db_worker_auto=False"}
    try:
        return run(db_path, phases=("A1", "A2", "B"), apply=True, batch=batch, urn_root=urn)
    except Exception:                                # noqa: BLE001
        return {"ok": False}


def _print_diag(o):
    print("=" * 68)
    print("ПРЕВЬЮ (diagnose, только чтение)")
    print("=" * 68)
    print("  база:", o.get("db"))
    print("  snapshots %s · media %s (проверено %s)" % (
        o.get("snapshots"), o.get("media_rows"), o.get("media_verified")))
    print("  без превью %s · из кэша %s · из CAD %s" % (
        o.get("missing"), o.get("cache_available"), o.get("cad_pending")))
    print("  файлов на диске %s · сирот %s" % (o.get("disk_files"), o.get("orphans")))
    print("=" * 68)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "diagnose"
    db = None
    if "--db" in sys.argv:
        i = sys.argv.index("--db")
        if i + 1 < len(sys.argv):
            db = sys.argv[i + 1]
    if cmd == "diagnose":
        _print_diag(diagnose(db))
    elif cmd == "run":
        batch = 300
        if "--batch" in sys.argv:
            j = sys.argv.index("--batch")
            if j + 1 < len(sys.argv):
                batch = int(sys.argv[j + 1])
        urn = None
        if "--urn" in sys.argv:
            k = sys.argv.index("--urn")
            if k + 1 < len(sys.argv):
                urn = sys.argv[k + 1]
        r = run(db, apply=("--apply" in sys.argv), batch=batch, urn_root=urn)
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print("команды: diagnose | run [--apply] [--db ПУТЬ] [--batch N] [--urn ПУТЬ]")
