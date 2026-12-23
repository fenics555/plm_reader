# -*- coding: utf-8 -*-
r"""V265 (Wave 3, нога P12): единый RAM-сканер с послойным дозаполнением БД.

Тест 1 — первичный скан: `engine.do_scan` (делегат ЕДИНЫЙ — писатели слоёв
`plm_scanner`) создаёт записи во всех таблицах реестра `SCAN_LAYERS`, включая
ранее пустые `features` / `dimensions` / `equations` / `mass_props`.
Тест 2 — инкрементальный добор: скан при `graph_media=False`, затем включение
`graph_media=True` — для НЕизменённых файлов дописывается только `media`,
без дублей `changes`/`snapshots`.

Закон §4.2: только песочница (`PLM_SANDBOX=1`, `PLM_TMP`); фикстуры — синтетические
байты Creo; боевая база и публикация `_publish` не тронуты. Настройки сканера
переопределяются В ПРОЦЕССЕ (файл `settings\settings.json` не пишем).
Выход: 0 — всё зелёное, 1 — есть провалы.
"""
import os
import sqlite3
import sys

os.environ["PLM_SANDBOX"] = "1"
os.environ["PLM_TMP"] = r"D:\AI\tmp\plm_reader_sandbox\v265_ram_scan"
os.environ["PLM_LOG"] = os.environ["PLM_TMP"]
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
import plm_home                  # noqa: E402
import plm_scanner as S           # noqa: E402
import engine as E                # noqa: E402

fails = []


def check(name, got, want):
    ok = (got == want)
    print("%-58s %-6s got=%r" % (name, "OK" if ok else "FAIL", got))
    if not ok:
        fails.append("%s: got=%r want=%r" % (name, got, want))


def fx(with_media, tag="A"):
    # синтетический «Creo»: якоря из ANCHORS сканера, значения по формулам §173/§175
    b = bytearray()
    b += b"#UGC:2 PART\n#UGC_TOC\n"
    b += b"feat_defs_45\x00id\x00\x14\x00"
    b += b"dim_type\x00feat_id\x00\x22tol_class\x00\x04tol_type\x00\x02bound\x00\x01\x00"
    b += b"\x2f\x41\x14\x00"                       # номинал по §173 (2F B1 B2)
    b += b"chg_param_arr\x00PRO_MP_MASS\x00param_restr_entry\x00"
    b += b"mass_prop_data\x00\xe0\x02volume\x00\x00\x93\x41\x80\x00\x00\x00\x00"   # 1234.5
    b += b"\xe0\x02density\x00\x00\x19\xFD\x74\x10\x04\x18\x92"                    # 7.85e-6
    b += b"user_name\x00WAVE3\x00modif_time\x0003.08.2018 10:30:06\x00"
    b += b"reg_status\x00\x00TESTNAME\x00\xe2\x33val1\x00"        # параметр со значением
    b += b"ZZEMPTYNAME\x00\xe2\x33\x00"                          # пустой → строка `__EMPTY__`
    if with_media:
        # разное содержимое (разный sha256) — иначе `INSERT OR IGNORE` дедуплизирует media
        b += b"\x89PNG\r\n\x1a\n" + tag.encode() + b"IEND"
    return bytes(b)


d = plm_home.tmp_dir()
fxdir = os.path.join(d, "ram_fx")
os.makedirs(fxdir, exist_ok=True)
db = os.path.join(d, "ram_scan.db")
for suf in ("", "-wal", "-shm", "-journal"):
    try:
        os.remove(db + suf)
    except OSError:
        pass

fxp = {}
for nm, raw in (("r1.prt.1", fx(True)),
                ("r2.asm.1", b"#UGC:2 ASSEMBLY\nASSEMBLY COMP_AAA.PRT\n" + fx(False)),
                ("r3.drw.1", b"#UGC:2 DRAWING\nmodel_names\x00\x01\x02MODELL.PRT\x00" + fx(False)),
                ("r4.prt.1", fx(False)),
                ("r5.prt.1", fx(True, "B"))):
    p = os.path.join(fxdir, nm)
    with open(p, "wb") as f:
        f.write(raw)
    fxp[nm] = p

con = sqlite3.connect(db)
con.executescript(E.SCHEMA)
con.commit()
con.close()


def con_open():
    return sqlite3.connect(db)


def cnt(c, table, path=None):
    if path:
        return c.execute("SELECT COUNT(*) FROM [%s] WHERE path=?" % table, (path,)).fetchone()[0]
    return c.execute("SELECT COUNT(*) FROM [%s]" % table).fetchone()[0]


# ═════ ТЕСТ 1: первичный скан через ЕДИНЫЙ конвейер (engine → plm_scanner) ═════
# `media` выключена, чтобы тест 1 не заполнял слой заранее.
S._SETTINGS_CACHE = {"graph_media": False, "scan_mesh": False}
res1 = E.do_scan([fxdir], 24, 60, db=db, full=False, remember=False)
con = con_open()
check("t1: новых файлов (делегат engine -> plm_scanner)", res1["new"], 5)
check("t1: ошибок чтения", res1["errors"], 0)
p1 = fxp["r1.prt.1"]
check("t1: features (r1)", cnt(con, "features", p1) >= 1, True)
check("t1: dimensions (r1)", cnt(con, "dimensions", p1) >= 1, True)
check("t1: equations (r1)", cnt(con, "equations", p1) >= 2, True)
check("t1: mass_props (r1)", cnt(con, "mass_props", p1) >= 3, True)
check("t1: snapshots", cnt(con, "snapshots"), 5)
check("t1: links drw->model (канал mentions)",
      con.execute("SELECT COUNT(*) FROM links WHERE parent='R3' AND child='MODELL'").fetchone()[0], 1)
check("t1: links asm->состав",
      con.execute("SELECT COUNT(*) FROM links WHERE parent='R2' AND child='COMP_AAA'").fetchone()[0], 1)
check("t1: changes (журнал единого писателя `_w_structure`)", cnt(con, "changes"), 5)
# писатель `params` ОДИН: 1 строка со значением + 1 строка-список `__EMPTY__` на файл
check("t1: params (1 значение + `__EMPTY__` на файл)", cnt(con, "params"), 10)
check("t1: `__EMPTY__` — одна строка-список",
      con.execute("SELECT COUNT(*) FROM params WHERE name='__EMPTY__' AND type='list'").fetchone()[0], 5)
check("t1: media при graph_media=False", cnt(con, "media"), 0)
con.close()

# ═════ ТЕСТ 2: инкрементальный добор — файлы НЕ меняются, пустой слой дописывается ═════
S._SETTINGS_CACHE = {"graph_media": True, "scan_mesh": False}
st2 = S.smart_scan(fxdir, db=db, batch=2, keep=True)[1]
con = con_open()
check("t2: изменённых файлов 0", st2["changed"], 0)
check("t2: topup=5 (добор только пустого слоя media)", st2["topup"], 5)
check("t2: media дописана (r1)", cnt(con, "media", fxp["r1.prt.1"]) == 1, True)
check("t2: media дописана (r5)", cnt(con, "media", fxp["r5.prt.1"]) == 1, True)
check("t2: media без дублей", cnt(con, "media"), 2)
check("t2: changes без дублей", cnt(con, "changes"), 5)
check("t2: snapshots без дублей", cnt(con, "snapshots"), 5)
check("t2: params без дублей", cnt(con, "params"), 10)
mark = {r[0] for r in con.execute("SELECT k FROM meta WHERE k LIKE 'no%'")}
check("t2: маркер nomedia (r4)", ("nomedia:" + os.path.normcase(fxp["r4.prt.1"])) in mark, True)
con.close()

# самоочистка фикстур — только внутри песочницы plm_home
for p in fxp.values():
    plm_home.remove_tmp(p)
plm_home.remove_tmp(db)

print("")
print("ИТОГ: " + ("ВСЁ ОК" if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))
sys.exit(1 if fails else 0)
