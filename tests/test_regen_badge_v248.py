# -*- coding: utf-8 -*-
r"""Тест V248: бейдж статуса регенерации (`reg_status\0` + 1 байт).

Канон (SKILL_creo_raw_reader.md §0з, эталон владельца): `0x00` = clean,
ненулевой (`0x66`) = dirty, ключа нет = архивный формат `PART 797`.

Проверяет: 1) канон байта; 2) `extract_health` на синтетике; 3) колонка
`health.regen_state` в свежей базе; 4) миграция 11 → 12; 5) lazy-дочитывание
пишет в СВОЮ таблицу сканера; 6) JSON карточки (`/api/plm/query`);
7) фильтр «Требует регенерации» в аудите; 8) UI-бейдж и фильтр.
Z: не трогает. Боевая база не открывается. Песочница — %TEMP%\kilo\regen_badge_v248.
Выход: 0 — ок, 1 — провал.
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

try:  # Windows-консоль cp1251/cp1252: печатаем UTF-8, но без жёсткого краша
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
except Exception as e:  # noqa: BLE001 — консоль cp1251 не должна ронять вывод
    print("WARN: stdout reconfigure: %s" % e, file=sys.stderr)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
import engine as E                 # noqa: E402
import plm_scanner as S            # noqa: E402
import plm_database as DB          # noqa: E402
import plm_queries as Q            # noqa: E402
import plm_web_api as API          # noqa: E402

FAILS = []
SANDBOX = os.path.join(tempfile.gettempdir(), "kilo", "regen_badge_v248")
os.makedirs(SANDBOX, exist_ok=True)


def check(name, cond, note=""):
    if cond:
        print("OK   %s%s" % (name, (" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL %s%s" % (name, (" (%s)" % note) if note else ""))


def raw_with(byte):
    return b"PART 2784 2280 804\x00reg_status\x00" + bytes([byte]) + b"\x00inactive_geom\x00"


def raw_nokey():
    return b"PART 797 2280 804\x00mdl_geom_rev\x00"


# ── 1. канон байта ────────────────────────────────────────────────────────────
check("1. канон байта: 0x00=clean / 0x66=dirty / нет ключа=archive_797",
      S.regen_state(0) == "clean" and S.regen_state(0x66) == "dirty"
      and S.regen_state(None) == "archive_797",
      "labels: " + "/".join(S.REGEN_LABELS.values()))

# ── 2. extract_health (один проход) ───────────────────────────────────────────
h0 = S.extract_health(raw_with(0), S.map_anchors(raw_with(0)))
h66 = S.extract_health(raw_with(0x66), S.map_anchors(raw_with(0x66)))
h797 = S.extract_health(raw_nokey(), S.map_anchors(raw_nokey()))
check("2. extract_health: state clean/dirty/archive_797",
      h0["state"] == "clean" and h66["state"] == "dirty" and h797["state"] == "archive_797",
      "%s|%s|%s" % (h0["state"], h66["state"], h797["state"]))

# ── 3. свежая база через connect() — колонка + индекс бейджа ──────────────────
db = os.path.join(SANDBOX, "test.db")
con = E.connect(db=db)
con.row_factory = sqlite3.Row
cols = [r[1] for r in con.execute("PRAGMA table_info(health)").fetchall()]
ix = [r[0] for r in con.execute(
    "SELECT name FROM sqlite_master WHERE type='index' AND name='ix_health_state'").fetchall()]
check("3. свежая база: health.regen_state + ix_health_state",
      "regen_state" in cols and ix, "cols=%d" % len(cols))

# ── 4. миграция 11 → 12 (только ALTER, данные не трогает) ─────────────────────
con.execute("DROP TABLE IF EXISTS health")
con.execute("CREATE TABLE health (path TEXT PRIMARY KEY, model TEXT, regen TEXT, "
            "reg_status TEXT, inactive INTEGER, geom_rev TEXT)")
con.execute("INSERT INTO health(path,model,regen,reg_status,inactive,geom_rev) "
            "VALUES ('/old/x.prt.1','X','ok','0','0','')")
con.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', '11')")
con.commit()
was, now = DB.migrate(db, quiet=True)
row = con.execute("SELECT regen_state FROM health WHERE path='/old/x.prt.1'").fetchone()
cols2 = [r[1] for r in con.execute("PRAGMA table_info(health)").fetchall()]
check("4. миграция v11→v12 добавляет колонку и поднимает версию",
      was == 11 and now == DB.SCHEMA_VERSION == 12 and "regen_state" in cols2,
      "%s→%s" % (was, now))
check("5. миграция не трогает данные (строка цела, канон пуст до скана)",
      row is not None and (row[0] or "") == "")

# ── 6. lazy-дочитывание: файл без строки в health → пишет свою таблицу ────────
pdirty = os.path.join(SANDBOX, "A1.PRT.1")
pclean = os.path.join(SANDBOX, "A2.PRT.1")
parch = os.path.join(SANDBOX, "A3.PRT.1")
parch2 = os.path.join(SANDBOX, "A4.PRT.1")
for p, raw in ((pdirty, raw_with(0x66)), (pclean, raw_with(0)),
               (parch, raw_nokey()), (parch2, raw_nokey())):
    with open(p, "wb") as f:
        f.write(raw)
MODELS = {pdirty: "A1", pclean: "A2", parch: "A3", parch2: "A4"}
for p, mo in MODELS.items():
    con.execute("INSERT OR REPLACE INTO snapshots(path,model,designation) VALUES (?,?,?)",
                (p, mo, "AUDIT-A"))
    con.execute("INSERT OR REPLACE INTO graph_nodes(model,path,kind) VALUES (?,?,?)", (mo, p, "part"))
# разные отпечатки (V|A|M) — иначе класс 1 не сработает
for i, p in enumerate((pdirty, pclean, parch, parch2)):
    con.execute("INSERT OR REPLACE INTO bodies(path,model,volume,surfarea,mass) VALUES (?,?,?,?,?)",
                (p, MODELS[p], 17.0 + i, 28.0 + i, 37.0 + i))
con.commit()
d_all = Q.audit_duplicates(limit=20, entries=6, db=db)
rows1 = d_all["class1"]["rows"]
check("6. lazy-дочитывание через аудит: health наполняется сканером",
      d_all.get("lazy_filled", 0) >= 3 and any(r["designation"] == "AUDIT-A" and r["dirty"] >= 1
                                               for r in rows1),
      "lazy=%s dirty=%s" % (d_all.get("lazy_filled"), [r.get("dirty") for r in rows1]))
check("7. состояния в строках аудита: dirty / clean / archive_797",
      {e[5] for r in rows1 for e in r["entries"]} == {"dirty", "clean", "archive_797"},
      str(sorted({e[5] for r in rows1 for e in r["entries"]})))
d_dirty = Q.audit_duplicates(limit=20, entries=6, db=db, regen_only=True)
check("8. фильтр аудита `regen_only` оставляет только группу с «Требует регенерации»",
      d_dirty.get("regen_only") and len(d_dirty["class1"]["rows"]) == 1
      and d_dirty["class1"]["rows"][0]["designation"] == "AUDIT-A",
      str([r["designation"] for r in d_dirty["class1"]["rows"]]))
st = S.ensure_regen_status(pdirty, "A1", con, db)
r6 = con.execute("SELECT regen_state, reg_status FROM health WHERE path=?", (pdirty,)).fetchone()
check("9. ensure_regen_status сохраняет канон и байт в своей таблице",
      st == "dirty" and r6 and r6[0] == "dirty" and r6[1] == "102", str(tuple(r6)))
os.remove(pdirty)
check("10. повторный запрос берёт канон из БД (без чтения файла)",
      S.ensure_regen_status(pdirty, "A1", con, db) == "dirty")

# ── 11. JSON карточки /api/plm/query ──────────────────────────────────────────
API.LOCAL_DB = Path(db)
card = API._node_card(API._con(), "A2")
check("11. карточка отдаёт regen_state + regen_label",
      card.get("regen_state") == "clean" and card.get("regen_label") == "Регенерирована",
      str(card.get("regen_label")))
q = API.query({"regen": "dirty", "limit": 50})
check("12. фильтр query по бейджу (`regen=dirty`) оставляет только dirty",
      q.get("ok") and len(q["items"]) >= 1
      and all((n.get("regen_state") == "dirty") for n in q["items"]),
      "%d шт" % len(q["items"]))
con.close()

# ── 13. UI: бейдж у имени файла + фильтр в Аудите КД ──────────────────────────
ui = os.path.join(HERE, "ui", "plm")
js = open(os.path.join(ui, "plm.js"), encoding="utf-8").read()
html = open(os.path.join(ui, "index.html"), encoding="utf-8").read()
css = open(os.path.join(ui, "plm.css"), encoding="utf-8").read()
check("13. UI-бейдж: три статуса и классы цвета",
      all(x in js for x in ("REGEN_LABELS", "'Регенерирована'", "Требует регенерации", "Архив 797"))
      and all(x in css for x in (".badge.clean", ".badge.dirty", ".badge.archive")),
      "regenBadge в js")
check("14. фильтр «Требует регенерации» в Аудите КД (html + js + API-параметр)",
      'id="f-regen"' in html and "audit-regen" in js
      and 'p == "/api/plm/audit/duplicates"' in open(os.path.join(HERE, "plm_web_api.py"), encoding="utf-8").read()
      and "regen == \"dirty\"" in open(os.path.join(HERE, "plm_web_api.py"), encoding="utf-8").read())

print("")
print("ИТОГ: " + ("ВСЁ ОК" if not FAILS else "ПРОВАЛЫ: " + ", ".join(FAILS)))
sys.exit(0 if not FAILS else 1)
