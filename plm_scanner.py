# -*- coding: utf-8 -*-
r"""plm_scanner.py — РОЛЬ: СКАНЕР (ЕДИНСТВЕННЫЙ, кто читает файлы Creo).

ЧИТАЕТ:  файлы Creo (Z:) — ОДИН раз в RAM (дисковый кеш ЗАПРЕЩЁН).
         Данные берутся по КАРТЕ `#UGC_TOC` (сначала карта, потом вглубь).
ПИШЕТ:   СВОИ таблицы единой базы (черновик → публикация): snapshots · params · features ·
         dimensions · mass_props · materials · master_mat · bodies · tools · unknown_fields ·
         matrices · drawing · components · health · items · item_ver · dim_all · equations.
НЕ ДЕЛАЕТ: НЕ строит связи (CONNECTION BUILDER `plm_build_links.py`) · НЕ показывает
           (окна / `plm_graph.py`) · НЕ обслуживает базу (Database `plm_database.py`).
ЗОВЁТ ЕГО: `engine.do_scan` (скан запускается из окна/CLI) — ОДИН вход.
БИБЛИОТЕКА БАЙТОВ: `creo_read` (разбор примитивов; сканер её вызывает).
СХЕМА (догма §184): ① read в RAM → ② разбор (ящики) → ③ запись (транзакция) → RAM свободна.
Источник: слияние `scanner_plm.py` + `scanner_write.py` (ЭТАП 1, V160).
"""

# ═══════════════════════════════════════════════════════════════════════════
# ЧАСТЬ A. ЧТЕНИЕ И РАЗБОР ФАЙЛА CREO (было `scanner_plm.py`)
# ═══════════════════════════════════════════════════════════════════════════
import importlib.util
import os
import re
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
import plm_logger as _LOG   # V242: сквозной журнал по подслоям (подслой сканера)
# 🔴 ЖИВОЙ ПРОВАЛ 03.11.2026: было `sys.path.insert(0, os.path.dirname(HERE))` — родительская
# папка `agent\` вставала ПЕРВОЙ, и `import creo_read` подхватывал СТАРУЮ общую библиотеку
# (`agent\creo_read.py`, 7 КБ, БЕЗ `param`/`compose`) вместо своей копии рядом (18 КБ).
# Итог: `AttributeError: module 'creo_read' has no attribute 'param'`. Лечение: СВОЯ папка — первой.
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# Z-3B (26.12.2026): по образцу plm_queries.py:25-41 — движок грузится ПО ПУТИ ФАЙЛА
# (`plm_reader\engine.py`), а не по имени: по имени `engine` в живом процессе разрешается
# пакет дома Агента (`tools\agent\engine\__init__.py`), где нет `connect()`.
ENGINE_FILE = os.path.join(HERE, "engine.py")
_ENGINE_NAME = "plm_reader_engine"


def _engine():
    """Движок по пути файла; если под именем `engine` уже наш же движок — берём его."""
    mod = sys.modules.get("engine")
    if mod is not None and os.path.normcase(getattr(mod, "__file__", "") or "") == os.path.normcase(ENGINE_FILE):
        return mod
    mod = sys.modules.get(_ENGINE_NAME)
    if mod is None:
        spec = importlib.util.spec_from_file_location(_ENGINE_NAME, ENGINE_FILE)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[_ENGINE_NAME] = mod
        spec.loader.exec_module(mod)
    return mod

# ═════════════════════════════════════════════════════════════════════════════
# СЛОВАРЬ ТИПОВ ЭЛЕМЕНТОВ Creo (pfcFeatureType) — 314 значений. §171
# ИСТОЧНИК: pfcFeature.h (Creo 13.4.1.0, otk_cpp\include) — снято 30.10.2026.
# Словарь ВПИСАН В КОД: в рантайме файлы Creo НЕ читаются (ПЕРЕНОСИМОСТЬ!).
# ФОРМУЛА: feat_defs_<N> − 910 = индекс в этом словаре.
FEATTYPE = {
    0: "FIRST", 1: "HOLE", 2: "SHAFT", 3: "ROUND", 4: "CHAMFER", 5: "SLOT", 6: "CUT",
    7: "PROTRUSION", 8: "NECK", 9: "FLANGE", 10: "RIB", 11: "EAR", 12: "DOME", 13: "DATUM_PLANE",
    14: "LOC_PUSH", 15: "UDF", 16: "DATUM_AXIS", 17: "DRAFT", 18: "SHELL", 19: "DOME2",
    20: "CORNER_CHAMFER", 21: "DATUM_POINT", 22: "IMPORT", 23: "COSMETIC", 24: "ETCH", 25: "MERGE",
    26: "MOLD", 27: "SAW", 28: "TURN", 29: "MILL", 30: "DRILL", 31: "OFFSET", 32: "DATUM_SURFACE",
    33: "REPLACE_SURFACE", 34: "GROOVE", 35: "PIPE", 36: "DATUM_QUILT", 37: "ASSEMBLY_CUT",
    38: "UDFTHREAD", 39: "CURVE", 40: "SURFACE_MODEL", 41: "WALL", 42: "BEND", 43: "UNBEND",
    44: "SHEETMETAL_CUT", 45: "FORM", 46: "THICKEN", 47: "BEND_BACK", 48: "UDFNOTCH",
    49: "UDFPUNCH", 50: "INTERNAL_UDF", 51: "SPLIT_SURFACE", 52: "GRAPH", 53: "SMMFGPUNCH",
    54: "SMMFGCUT", 55: "FLATTEN", 56: "SET", 57: "VDA", 58: "SMMFGFORM",
    59: "SHEETMETAL_PUNCH_POINT", 60: "LIP", 61: "MANUAL_MILL", 62: "MFGGATHER", 63: "MFGTRIM",
    64: "MFGUSE_VOLUME", 65: "CABLE_LOCATION", 66: "CABLE_SEGMENT", 67: "CABLE", 68: "COORD_SYS",
    69: "CHANNEL", 70: "AREA_NIBBLE", 71: "PATCH", 72: "PLY", 73: "CORE", 74: "EXTRACT",
    75: "MFGREFINE", 76: "SILHOUETTE_TRIM", 77: "SPLIT", 78: "EXTEND", 79: "SOLIDIFY",
    80: "INTERSECT", 81: "ATTACH", 82: "CROSS_SECTION", 83: "UDFZONE", 84: "UDFCLAMP",
    85: "DRILL_GROUP", 86: "ISEGMENT", 87: "CABLE_COSMETIC", 88: "SPOOL", 89: "COMPONENT",
    90: "MFGMERGE", 91: "FIXTURE_SETUP", 92: "FLAT_PAT", 93: "CONT_MAP", 94: "EXP_RATIO",
    95: "RIP", 96: "OPERATION", 97: "WORKCELL", 98: "CUT_MOTION", 99: "CUSTOMIZE",
    100: "DRV_TOOL_SKETCH", 101: "DRV_TOOL_EDGE", 102: "DRV_TOOL_CURVE", 103: "DRV_TOOL_SURF",
    104: "MATERIAL_REMOVAL", 105: "TORUS", 106: "PIPE_SET_START", 107: "PIPE_POINT_TO_POINT",
    108: "PIPE_EXTEND", 109: "PIPE_TRIM", 110: "PIPE_FOLLOW", 111: "PIPE_JOIN", 112: "AUXILIARY",
    113: "PIPE_LINE", 114: "LINE_STOCK", 115: "SOLID_PIPE", 116: "BULK_OBJECT", 117: "SHRINKAGE",
    118: "PIPE_JOINT", 119: "PIPE_BRANCH", 120: "DRV_TOOL_TWO_CNTR", 121: "SUB_HARNESS",
    122: "SHEETMETAL_OPTIMIZE", 123: "DECLARE", 124: "SHEETMETAL_POPULATE",
    125: "OPERATION_COMPONENT", 126: "MEASURE", 127: "DRAFT_LINE", 128: "REMOVE_SURFACES",
    129: "RIBBON_CABLE", 130: "ATTACH_VOLUME", 131: "BLD_OPERATION", 132: "UDFWORK_REGION",
    133: "SPINAL_BEND", 134: "TWIST", 135: "FREE_FORM", 136: "ZONE", 137: "WELDING_ROD",
    138: "WELD_FILLET", 139: "WELD_GROOVE", 140: "WELD_PLUG_SLOT", 141: "WELD_SPOT",
    142: "SHEETMETAL_SHEAR", 143: "RIBBON_PATH", 144: "RIBBON_EXTEND", 145: "ASSEMBLY_CUT_COPY",
    146: "DEFORM_AREA", 147: "RIBBON_SOLID", 148: "FLAT_RIBBON_SEGMENT", 149: "POSITION_FOLD",
    150: "SPRING_BACK", 151: "BEAM_SECTION", 152: "SHRINK_DIM", 153: "THREAD",
    154: "SHEETMETAL_CONVERSION", 155: "CMMMEASURE_STEP", 156: "CMMCONSTR", 157: "CMMVERIFY",
    158: "CAV_SCAN_SET", 159: "CAV_FIT", 160: "CAV_DEVIATION", 161: "SHEETMETAL_ZONE",
    162: "SHEETMETAL_CLAMP", 163: "PROCESS_STEP", 164: "EDGE_BEND", 165: "DRV_TOOL_PROFILE",
    166: "EXPLODE_LINE", 167: "GEOM_COPY", 168: "ANALYSIS", 169: "WATER_LINE", 170: "UDFRMDT",
    171: "VOL_SPLIT", 172: "WELD_EDGE_PREP", 173: "SMMFGOFFSET", 174: "SMMFGMATERIAL_REMOVE",
    175: "SMMFGCOSMETIC", 176: "SMMFGAPPROACH", 177: "SMMFGSLOT", 178: "SMMFGSHAPE",
    179: "IPMQUILT", 180: "USER", 181: "GROUP_HEAD", 182: "DRVD", 183: "SMT_CRN_REL",
    184: "SLDBEND", 185: "FLATQLT", 186: "DRV_TOOL_TURN", 187: "HULL_PLATE", 188: "HULL_HOLE",
    189: "HULL_CUTOUT", 190: "HULL_STIFFENER", 191: "HULL_BEAM", 192: "HULL_ENDCUT",
    193: "HULL_WLD_FLANGE", 194: "HULL_COLLAR", 195: "HULL_DRAW", 196: "HULL_BRACKET",
    197: "HULL_FOLDED_FLG", 198: "FR_SYS", 199: "HULL_COMPT", 200: "REFERENCE", 201: "SHELL_EXP",
    202: "FREEFORM", 203: "KERNEL", 204: "WELD_PROCESS", 205: "HULL_REP_TMP", 206: "INSULATION",
    207: "SLD_PIP_INSUL", 208: "SMT_EXTRACT", 209: "ASSY_MERGE", 210: "DS_OPTIMIZE",
    211: "COMP_INTERFACE", 212: "OLE", 213: "TERMINATOR", 214: "WELD_NOTCH",
    215: "ASSY_WELD_NOTCH", 216: "ROUTE_MANAGER", 217: "HULL_WELD_NOTCH", 218: "SMM_SLIT",
    219: "SMM_HOLE", 220: "SMM_NEST", 221: "SMM_GROOVE", 222: "SMM_ETCH", 223: "ROUTE_PATH",
    224: "HULL_SPLIT_BOUND", 225: "SUPERQUILT", 226: "MOLD_SLIDER", 227: "HULL_PAD",
    228: "ROUTE_SPOOL", 229: "GLOBAL_MODEL", 230: "HULL_MITRE", 231: "HULL_SLOTCUT",
    232: "PATTERN", 233: "PATTERN_HEAD", 234: "FLEX_MUTATOR", 235: "ANNOTATION",
    236: "GRANITE_REMOVE_SRFS", 237: "GRANITE_TAPER_EXTR", 238: "GRANITE_TOOL_COMP", 239: "STYLE",
    240: "GENERAL_MERGE", 241: "DAMPER", 242: "SPRING", 243: "AUTO_ROUND", 244: "DESIGNATED_AREA",
    245: "REMOVE_SURFACE", 246: "ARTWORK", 247: "WELD_COMBINE", 248: "CONTACT3D",
    249: "RS_GENERATOR", 250: "RS_TRJ_MOVE", 251: "PLASTIC_RIB", 252: "PM_BELT_CURVE", 253: "VPDD",
    254: "SUBDIVISION", 255: "FLEXMOVE", 256: "PM_BUSHING_LD", 257: "FLXATTACH", 258: "FLEXSUBST",
    259: "MOD_ROUND", 260: "CE_GEOM", 261: "ANALYT_GEOM", 262: "STAMPED_AREA", 263: "FLX_OGF",
    264: "CE_COMP", 265: "MFGPTM_MATREM", 266: "SPLIT_SRF_RGN", 267: "DERIVED_MEMBER",
    268: "ACCEPT_CRITERIA", 269: "MOLD_SHUTOFF_SRF", 270: "SMT_SKETCH_FORM", 271: "JOIN_WALLS",
    272: "FLX_SOLVER", 273: "CE_SKET", 274: "MOLD_SKIRT_EXT_FEAT", 275: "MOLD_SKIRT_FILL_FEAT",
    276: "MOD_CHAMFER", 277: "RCG_ROUND", 278: "RCG_CHAMFER", 279: "UNRCG_ROUND",
    280: "pfcFEAT_UNRCG_CHAMFER", 281: "pfcFEAT_ECAD_CU_AREAS", 282: "pfcFEAT_CUSTOM",
    283: "pfcFEAT_CUSTOM_GRANITE", 284: "pfcFEAT_PUNCH_QUILT", 285: "pfcFEAT_REFPART_CUTOUT",
    286: "pfcFEAT_PM_MOTOR", 287: "pfcFEAT_PRTSPLIT", 288: "pfcFEAT_ECAD_CUTS",
    289: "pfcFEAT_SMT_RECOGNITION", 290: "pfcFEAT_LATTICE", 291: "pfcFEAT_EDIT_BEND",
    292: "pfcFEAT_EDIT_BEND_RELIEF", 293: "pfcFEAT_EDIT_CORNER_RELIEF", 294: "pfcFEAT_MOLD_INSERT",
    295: "pfcFEAT_EDIT_CORNER_SEAM", 296: "pfcFEAT_SENSOR", 297: "pfcFEAT_PART_COMP",
    298: "pfcFEAT_PULL_WALL", 299: "pfcFEAT_HULL_BLOCK", 300: "pfcFEAT_HULL_BLOCK_DEF",
    301: "pfcFEAT_PM_BELT", 302: "pfcFEAT_MOVE_COMP", 303: "pfcFEAT_SPLIT_BODY",
    304: "pfcFEAT_NEWBODY", 305: "pfcFEAT_MERGEBODIES", 306: "pfcFEAT_INTERSECTBODIES",
    307: "pfcFEAT_SUBTRACTBODIES", 308: "pfcFEAT_SPLIT_OUT", 309: "pfcFEAT_REMOVEBODY",
    310: "pfcFEAT_BOOLEANBODIES", 311: "pfcFEAT_BODY_COPY", 312: "pfcFEAT_COMPOSITE", 313: "NIL"
}



# ═════════════════════════════════════════════════════════════════════════════
# БАЙТОВЫЕ маркеры (не текст!) — отдельно: `\xe3\x32` = 2 байта 0xE3 0x32.
# ГРАБЛЯ: `b"e3\x32"` — это ТЕКСТ «e32» (3 символа), а НЕ байты! Нужны явные \x.
E32 = b"\xe3\x32"
# ЯКОРЯ — всё, что ищем ОДНИМ проходом (общий шаблон)
# ═════════════════════════════════════════════════════════════════════════════
ANCHORS = (
    b"user_name", b"modif_time", b"rev_string", b"Proe_version", b"comment",
    b"feat_defs_", b"dim_type", b"chg_param_arr", b"param_restr_entry",
    b"PTC_MASTER_MATERIAL", b"PTC_MATERIAL_DESCRIPTION", b"PTC_MATERIAL_TYPE",
    b"symbol_key", b"reg_status", b"mdl_geom_rev", b"inactive_geom",
    b"MERGE_BASE_PART", b"from_mdl_name", b"to_mdl_name", b"model_names",
    b"PTC_UNITS_MASS", b"tool_params", b"OPERATION_NAME", b"MACHINING_TIME",
    b"e3\x32", b"num_parents", b"is_item_alive", b"rel_model_name",
)
# ОДИН общий шаблон: альтернатива всех якорей (одна машина regex)
_ANCHOR_RX = re.compile(b"|".join(re.escape(a) for a in ANCHORS))


# ═════════════════════════════════════════════════════════════════════════════
# 1. READ — файл читается ОДИН раз
# ═════════════════════════════════════════════════════════════════════════════
# ═════════════════════════════════════════════════════════════════════════════
# 0. НАСТРОЙКИ СКАНЕРА (из settings/settings.json — НЕ хардкод!)
# ═════════════════════════════════════════════════════════════════════════════
_SETTINGS_CACHE = None
_QUIET_AGG = {}          # plm-5: анти-спам — счётчик + первая ошибка в тихих except (без блокировок)


def settings():
    r"""Настройки из `settings/settings.json` РЯДОМ со сканером (кэш в памяти).

    🔴 ГРАБЛЯ (исправлена V160): было `os.path.dirname(HERE)` — а `HERE` УЖЕ папка инструмента,
    значит путь вёл в `agent\settings\settings.json` (такого НЕТ) ⇒ настройки НЕ читались
    ⇒ рычаг `dump_raw_dir` («сохранить байты для разбора») НЕ РАБОТАЛ ВООБЩЕ.
    """
    global _SETTINGS_CACHE
    if _SETTINGS_CACHE is None:
        _SETTINGS_CACHE = {}
        try:
            import json
            p = os.path.join(HERE, "settings", "settings.json")
            with open(p, encoding="utf-8") as f:
                _SETTINGS_CACHE = json.load(f)
        except Exception:                       # noqa: BLE001 — настройки не критичны
            _SETTINGS_CACHE = {}
    return _SETTINGS_CACHE


def cfg(key, default=None):
    """Значение настройки (или default)."""
    v = settings().get(key)
    return default if v in (None, "") else v


def read_file(path, max_mb=64, dump_dir=None, dump_limit=None):
    """
    ЧИТАТЬ ФАЙЛ В RAM (ход ① схемы §184).

    🎚️ РЫЧАГ ОТЛАДКИ (ВНУТРИ сканера!): `dump_raw_dir` из настроек —
       сохраняет СЫРЫЕ БАЙТЫ в файл (для тестов: «вдруг читает неправильно»).
       Если dump_dir не задан — берётся из настроек (`dump_raw_dir`).
    """
    if dump_dir is None:
        dump_dir = cfg("dump_raw_dir") or None
    if dump_limit is None:
        dump_limit = cfg("dump_raw_limit")
    try:
        if os.path.getsize(path) > max_mb * 1024 * 1024:
            return None
    except OSError:
        return None
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return None
    # 🎚️ РЫЧАГ ОТЛАДКИ: дамп байтов (только для тестов!)
    # ⚠️ V160: `dump_raw_limit` = СКОЛЬКО ПЕРВЫХ файлов сохранить (0 или пусто = ВСЕ).
    if dump_dir:
        try:
            os.makedirs(dump_dir, exist_ok=True)
            n = len([x for x in os.listdir(dump_dir) if x.endswith(".bin")])
            _lim = 0 if dump_limit in (None, "", 0) else int(dump_limit)
            if _lim <= 0 or n < _lim:
                # 🔴 V160: имя дампа = МОДЕЛЬ + расширение + версия (видно, ЧТО прочитано),
                # хеш пути — только в конце (иначе файлы не сопоставить со диском).
                import hashlib
                _h = hashlib.md5(path.encode("utf-8")).hexdigest()[:6]
                _base = os.path.basename(path).replace("\\", "_")
                safe = _base + "__" + _h
                with open(os.path.join(dump_dir, safe + ".bin"), "wb") as f:
                    f.write(raw)
        except (OSError, ValueError, TypeError) as exc:              # plm-5: тихий пропуск → журнал
            agg = _QUIET_AGG.setdefault("dump_write", [0, ""])
            agg[0] += 1
            if agg[0] == 1:
                agg[1] = "%s: %s" % (path, exc)
                _LOG.emit("scanner", "WARN", "dump_write", 0, False, agg[1])
            elif agg[0] % 50 == 0:
                _LOG.emit("scanner", "WARN", "dump_write", 0, False, "%d: %s" % (agg[0], agg[1]))
    return raw


# ═════════════════════════════════════════════════════════════════════════════
# 0б. ПРОПУСК НЕИЗМЕНИВШИХСЯ (по умолчанию!) — §184
# ═════════════════════════════════════════════════════════════════════════════
def is_changed(path, known):
    """
    Изменился ли файл? `known` = {path: (size, mtime)} из базы.

    ПО УМОЛЧАНИЮ: неизменившиеся НЕ читаем (быстро!).
    ОБРАТНАЯ НАСТРОЙКА: `full = true` («перечитать всё») — игнорировать кэш.
    """
    if cfg("full", False):
        return True                              # «перечитать всё»
    if not known:
        return True
    rec = known.get(path)
    if not rec:
        return True
    try:
        st = os.stat(path)
    except OSError:
        return True
    # 🔴 V217-E: допуск выровнен с `engine._scan_unchanged` (1e-3 вместо 1.0 с).
    # Прежняя «слепая зона» ±1 с считала изменённый файл неизменным, если правка
    # уложилась в ту же секунду (быстрое сохранение Creo).
    return not (int(rec[0]) == st.st_size and abs(float(rec[1]) - st.st_mtime) < 1e-3)


# ═════════════════════════════════════════════════════════════════════════════
# 2. MAP — ОДИН проход: {якорь: [позиции]}
# ═════════════════════════════════════════════════════════════════════════════
# ═════════════════════════════════════════════════════════════════════════════
# 2б. КАРТА ФАЙЛА `#UGC_TOC` — ЗАКОН: СНАЧАЛА КАРТА, ПОТОМ ВГЛУБЬ (§178)
# ═════════════════════════════════════════════════════════════════════════════
_RE_TOC_LINE = re.compile(
    rb"^([A-Za-z_][A-Za-z_0-9:]*?)\s+([0-9a-f]{2,8})\s+([0-9a-f]{2,8})\s+([0-9a-f]{2,8})\s",
    re.M)



def _clean_creo_font(s: str) -> str:
    if not s:
        return s
    return s.replace("\x01n\x02", "Ø").replace("\x01$", "°").replace("\x01", "").replace("\x02", "")

def read_toc(raw):
    """
    КАРТА файла: {СЕКЦИЯ: (смещение, длина)} — из `#UGC_TOC`.

    Формат строки: `ИМЯ_СЕКЦИИ  СМЕЩЕНИЕ  ДЛИНА  ...`
    Смещение — ОТ НАЧАЛА ФАЙЛА (проверено: `Model_L05_PX @0xAB6`, `NeuPrtSld @0xA87BE`).
    В файле 2–3 карты; читаем ВСЕ и объединяем (ключи уникальны по имени).
    """
    out = {}
    for tm in re.finditer(rb"#UGC_TOC", raw):
        end = raw.find(b"#" + b"#" * 5, tm.end())
        seg = raw[tm.end():tm.end() + 6000]
        for m in _RE_TOC_LINE.finditer(seg):
            name = m.group(1).decode("utf-8", "replace")
            try:
                off = int(m.group(2), 16)
                ln = int(m.group(3), 16)
            except ValueError:
                continue
            if off > len(raw):
                continue
            out.setdefault(name, (off, ln))
    return out


def toc_section(raw, toc, name, pad=0):
    """Байты секции `name` по КАРТЕ (если есть), иначе — пусто. §178."""
    if name in toc:
        off, ln = toc[name]
        return raw[off:off + ln + pad]
    return b""


def map_anchors(raw):
    """ОДИН проход по байтам → {якорь: [позиции]}. Включает байтовый маркер E32."""
    found = {}
    for m in _ANCHOR_RX.finditer(raw):
        found.setdefault(m.group(0), []).append(m.start())
    # байтовый маркер `e3 32` — ищем в ТОМ ЖЕ проходе (отдельный скан, но один цикл)
    e32 = []
    pos = raw.find(E32)
    while pos >= 0:
        e32.append(pos)
        pos = raw.find(E32, pos + 2)
    if e32:
        found[E32] = e32
    return found


# ═════════════════════════════════════════════════════════════════════════════
# 3. EXTRACT — из якорей достаются данные (каноны §167/§171/§173/§174)
# ═════════════════════════════════════════════════════════════════════════════
_STR = re.compile(rb"[\x20-\x7e\xc0-\xff]{1,90}")


def _str_at(raw, pos, after=b"\x00"):
    """
    Строка сразу ПОСЛЕ якоря.
    ЗАМЕР 30.10.2026: разделитель бывает `\x00`, но у некоторых полей — `\xf1`
    (напр. `from_mdl_name\\x00 \\xf1 <ЗНАЧЕНИЕ>\\x00`). Ищем БЛИЖАЙШИЙ разделитель.
    """
    s = raw.find(after, pos)
    if s < 0:
        return ""
    s += len(after)
    # если сразу после `\x00` стоит `\xf1` (или иной маркер) — пропускаем его
    while s < len(raw) and raw[s] in (0xF1, 0xE1, 0xE2, 0xE0, 0x00):
        s += 1
    m = _STR.match(raw, s)
    return m.group(0).decode("utf-8", "replace") if m else ""


def _dbl_from_2f(b1, b2):
    """`2F B1 B2` → double `40 B1 B2 00 00 00 00 00`. §173."""
    lead = 0x40 if b1 >= 0x40 else 0x3F
    try:
        return struct.unpack(">d", bytes([lead, b1, b2, 0, 0, 0, 0, 0]))[0]
    except struct.error:
        return None


def _dbl_from_e32(body7):
    """`e3 32 [тип]` + 7 байт → double (перебор lead). §167."""
    for lead in (0x40, 0x41, 0x3F, 0x42):
        try:
            v = struct.unpack(">d", bytes([lead]) + body7)[0]
        except struct.error:
            continue
        if 1e-9 < abs(v) < 1e12:
            return v
    return None


# ── 3.1. ПАСПОРТ + ИСТОРИЯ (§169: typed_data(MdlStored)) ─────────────────────
# 🔴 ПРАВИЛА ИЗВЛЕЧЕНИЯ ОБОЗНАЧЕНИЯ/НАИМЕНОВАНИЯ (V160): это НЕ хардкод, а НАСТРОЙКИ
# владельца (`param_designation` / `param_name` в settings/settings.json) — «параметры
# детали задаются ЧЕЛОВЕКОМ, они у всех РАЗНЫЕ». Берём из `creo_read` (тот же разбор,
# что и старый сканер `engine.scan_item`) — ОДНА логика на весь инструмент (§85).
try:                                    # своя копия рядом (переносимость) — ПРИОРИТЕТ!
    import creo_read as _CR
    if not hasattr(_CR, "param"):       # 🔴 попалась СТАРАЯ общая библиотека дома
        raise ImportError("creo_read: нет param/compose")
except ImportError:                     # запасной путь: общая библиотека дома
    sys.path.insert(0, HERE)            # своя папка — ПЕРВОЙ (не родительская!)
    import creo_read as _CR  # noqa: E402

# ⚠️ УМОЛЧАНИЯ (зеркало `engine._PARAM_DES` / `_PARAM_NAME`): применяются ТОЛЬКО если
# окно/CLI не передали правила из настроек. Держим СИНХРОННО с engine — это одна логика (§85).
DEFAULT_PDES = ("ОБОЗНАЧЕНИЕ", "OBOZNACHENIE", "DESIGNATION", "PART_NUMBER")
DEFAULT_PNAME = ("НАИМЕНОВАНИЕ", "NAIMENOVANIE", "NAME", "PART_NAME", "TITLE")




def _by_rules(raw, rules):
    """Первое НЕПУСТОЕ по списку правил (имя параметра ИЛИ шаблон `{ИМЯ} "текст" +`)."""
    for rule in (rules or []):
        r = (rule or "").strip()
        if not r:
            continue
        v = _CR.compose(raw, r) if ("{" in r or '"' in r) else _CR.param(raw, [r])
        if v:
            return v
    return ""


def _des_from_rel(raw):
    """Есть ли уравнение `ОБОЗНАЧЕНИЕ = rel_model_name` (тогда обозначение = имя модели)."""
    for enc in ("utf-8", "cp1251"):
        try:
            nb = "ОБОЗНАЧЕНИЕ".encode(enc)
        except Exception:
            continue
        i = raw.find(nb)
        if i >= 0 and b"rel_model_name" in raw[i:i + 220]:
            return True
    return False


def extract_passport(raw, anchors, pdes=None, pname=None, model=""):
    out = {"user": "", "computer": "", "rev": "", "creo": "", "ts": "",
           "designation": "", "material": "", "kind": "", "name": ""}
    m = re.match(rb"#UGC:2\s+(\w+)", raw)
    if m:
        out["kind"] = m.group(1).decode()
    for pos in anchors.get(b"user_name", [])[:3]:
        v = _str_at(raw, pos)
        if v and not out["user"]:
            out["user"] = v
    for pos in anchors.get(b"rev_string", []):
        v = _str_at(raw, pos)
        if v:
            out["rev"] = v
            break
    for pos in anchors.get(b"Proe_version", []):
        v = _str_at(raw, pos)
        if v:
            out["creo"] = v
            break
    for pos in anchors.get(b"comment", []):
        v = _str_at(raw, pos)
        if "компьютер" in v.lower() or "computer" in v.lower():
            out["computer"] = v.split("'")[1] if "'" in v else v
            break
    # ⚠️ §176: `PTC_MASTER_MATERIAL` — это ЕДИНИЦЫ (`65G_MMKGS`), НЕ материал!
    # Материал Creo 7.0+: фактический (имя — в библиотеке Creo, в файле только ссылка)
    # + внутренний `PTC_SYSTEM_MTRL_PROPS` (плотность-пустышка) — ФИЛЬТРОВАТЬ.
    out["system_mtrl"] = raw.count(b"PTC_SYSTEM_MTRL_PROPS") > 0
    m = re.search(rb"PTC_MATERIAL_TYPE\x00\xe2[34][^\x00]*\x00([\x20-\x7e]{1,40})\x00", raw)
    if m:
        out["mtype"] = m.group(1).decode("utf-8", "replace")
    for pos in anchors.get(b"modif_time", []):
        seg = raw[pos:pos + 200]
        mm = re.search(rb"tm_sec\x00(.)\xe0\x01tm_min\x00(.)\xe0\x01tm_hour\x00(.)"
                       rb"\xe0\x01tm_mday\x00(.)\xe0\x01tm_mon\x00(.)\xe0\x01tm_year\x00(.)",
                       seg, re.S)
        if mm:
            s, mi, h, d, mo, y = (x[0] for x in mm.groups())
            out["ts"] = "%04d-%02d-%02dT%02d:%02d:%02d" % (y + 1900, mo + 1, d, h, mi, s)
            break
    # 🔴 V160: ОБОЗНАЧЕНИЕ и НАИМЕНОВАНИЕ — по ПРАВИЛАМ владельца (как в старом сканере).
    # Без этого переключение на новый сканер теряло паспорт (замер: designation/name = 0/20).
    if pdes is None:
        pdes = DEFAULT_PDES
    if pname is None:
        pname = DEFAULT_PNAME
    out["designation"] = _by_rules(raw, pdes)
    if not out["designation"] and model and _des_from_rel(raw):
        out["designation"] = model            # ОБОЗНАЧЕНИЕ = rel_model_name → имя модели
    out["name"] = _by_rules(raw, pname)
    return out


# ── 3.2. МАССА / ОБЪЁМ / ПЛОТНОСТЬ (§167) ────────────────────────────────────
def _mp_field(seg, name, lo, hi):
    """
    Значение поля из секции `mass_prop` — ФОРМУЛА §175 (доказана на живых файлах):
        <имя>\\x00 [байт-тип] <7 байт>   →   double = lead + 7 байт
        lead ∈ {0x40, 0x3E, 0x3F, 0x41, 0x3D} — берём попадающее в [lo, hi].
    Проверено: volume 0x40 → 71302.3 мм³ · surfarea 0x40 → 13515.8 мм² · density 0x3E → 7.85e-06 кг/мм³.
    """
    m = re.search(rb"\xe0\x02" + name + rb"\x00", seg)
    if not m:
        return None
    s = m.end()
    body = seg[s + 1:s + 8]
    if len(body) < 7:
        return None
    # 🔴 ЗАКОН «в файлах мусора НЕТ»: собираем ВСЕ варианты `lead`,
    #    а не «первый разумный». «Разумные» (по диапазону) — ВПЕРЁД, но не отбрасываем.
    cands = []
    for lead in (0x40, 0x3E, 0x3F, 0x41, 0x3D, 0x42, 0x3C):
        try:
            cands.append(struct.unpack(">d", bytes([lead]) + body)[0])
        except struct.error:
            pass
    good = [v for v in cands if lo <= abs(v) <= hi]
    return (good or cands or [None])[0]


def extract_mass(raw, anchors):
    """
    МАССА/ОБЪЁМ/ПЛОЩАДЬ/ПЛОТНОСТЬ — из секции `mass_prop` (НЕ из PRO_MP_MASS!).

    ФАКТ (замер 30.10.2026): `PRO_MP_MASS` — «схемное» значение, НЕ совпадает с реальным.
    Реальные свойства — в `mass_prop_data → p_mp_report_data → mass_prop`:
        volume · surfarea · density · cg · inertia
    МАССА НЕ ХРАНИТСЯ — она ВЫЧИСЛЯЕТСЯ: mass = volume × density.
    Файлы без `mass_prop` (заготовки `-z`) — ЗАКОННО без свойств.
    """
    mp = raw.find(b"mass_prop_data")
    if mp < 0:
        return {}
    seg = raw[mp:mp + 1500]
    vol = _mp_field(seg, b"volume", 1.0, 1e8)
    area = _mp_field(seg, b"surfarea", 1.0, 1e8)
    rho = _mp_field(seg, b"density", 1e-9, 0.1)          # кг/мм³
    out = {}
    if vol is not None:
        out["VOLUME"] = vol
    if area is not None:
        out["AREA"] = area
    if rho is not None:
        out["DENSITY"] = rho * 1e3                       # г/см³ (для карточки)
    if vol is not None and rho is not None:
        out["MASS"] = vol * rho                          # кг
    return out


# ── 3.3. ТИПЫ ЭЛЕМЕНТОВ (§171) ───────────────────────────────────────────────
_RX_DEFS_NUM = re.compile(rb"(\d+)")


def extract_features(raw, anchors, feat_dict):
    out = []
    for seq, pos in enumerate(anchors.get(b"feat_defs_", [])):
        m = _RX_DEFS_NUM.match(raw, pos + 10)
        if not m:
            continue
        n = int(m.group(1))
        seg = raw[m.end():m.end() + 140]
        mi = re.search(rb"id\x00(.)", seg)
        out.append({"defs": n, "typenum": n - 910,
                    "typename": feat_dict.get(n - 910, "?"),
                    "feat_id": mi.group(1)[0] if mi else None, "seq": seq})
    return out


# ── 3.4. РАЗМЕРЫ (§173) ──────────────────────────────────────────────────────
def extract_dimensions(raw, anchors):
    """
    Размеры — СОБИРАЕМ ВСЁ (закон владельца: «в файлах мусора НЕТ»).

    Не отбрасываем: если `feat_id` нет — запись ВСЁ РАВНО пишем (`feat_id=None`).
    Номинал: ВСЕ значения `2F B1 B2` в записи (а не первое «разумное») → список `nominals`.
    """
    out = []
    for pos in anchors.get(b"dim_type", []):
        seg = raw[pos:pos + 400]
        mf = re.search(rb"feat_id\x00(.)", seg)
        # ВСЕ номиналы (без фильтра «разумности»)
        noms = []
        for mm in re.finditer(rb"\x2f(.)(.)", seg):
            v = _dbl_from_2f(mm.group(1)[0], mm.group(2)[0])
            if v is not None:
                noms.append(round(v, 9))
        mc = re.search(rb"tol_class\x00(.)", seg)
        mt = re.search(rb"tol_type\x00(.)", seg)
        mb = re.search(rb"bound\x00(.)", seg)
        out.append({
            "feat_id": mf.group(1)[0] if mf else None,
            "nominal": noms[0] if noms else None,     # первый — как «основной»
            "nominals_all": noms,                     # ★ ВСЕ (ничего не потеряно)
            "tol_class": mc.group(1)[0] if mc else None,
            "tol_type": mt.group(1)[0] if mt else None,
            "bound": mb.group(1)[0] if mb else None,
        })
    return out


# ── 3.5. УРАВНЕНИЯ: ДВА МЕСТА (§174) ─────────────────────────────────────────
def extract_equations(raw, anchors):
    out = []
    for pos in anchors.get(b"chg_param_arr", []):
        seg = raw[pos:pos + 3000]
        for nm in re.finditer(rb"(PRO_MP_[A-Z_0-9]+)\x00", seg):
            out.append({"kind": "postregen", "name": nm.group(1).decode()})
            break
    for _ in anchors.get(b"param_restr_entry", []):
        out.append({"kind": "relation", "name": "param_restr_entry"})
    return out


_RX_REGSTAT = re.compile(rb"reg_status\x00(.)")

# 🔴 V248 (слово владельца 16.12.2026): КАНОН состояния регенерации — `reg_status\0` + 1 байт
# (эталон `SKILL_creo_raw_reader.md` §0з): `0x00` = clean, ненулевой (`0x66`) = dirty,
# ключа нет = архивный формат `PART 797` (замер 120 файлов: none — 48, все — 797).
REGEN_CLEAN = "clean"
REGEN_DIRTY = "dirty"
REGEN_ARCHIVE = "archive_797"
REGEN_LABELS = {REGEN_CLEAN: "Регенерирована", REGEN_DIRTY: "Требует регенерации",
                REGEN_ARCHIVE: "Архив 797"}


def regen_state(byte):
    """Байт после `reg_status\0` → канон. `None` = ключа нет → архив 797."""
    if byte is None:
        return REGEN_ARCHIVE
    return REGEN_CLEAN if byte == 0 else REGEN_DIRTY


def _regstate_key(raw):
    """Первое вхождение `reg_status\0` в файле (для lazy-дочитывания без полного разбора)."""
    m = _RX_REGSTAT.search(raw)
    return None if not m else m.group(1)[0]


# ── 3.6. ЗДОРОВЬЕ (без Creo) ─────────────────────────────────────────────────
def extract_health(raw, anchors):
    out = {"regen": "", "reg_status": "", "state": "", "inactive": 0}
    for pos in anchors.get(b"reg_status", []):
        m = _RX_REGSTAT.match(raw, pos)
        if m:
            b = m.group(1)[0]
            out["reg_status"] = str(b)
            out["regen"] = "ok" if b == 0 else "требует регенерации"
            out["state"] = regen_state(b)
            break
    if not out["state"]:
        out["state"] = REGEN_ARCHIVE
    out["inactive"] = len(anchors.get(b"inactive_geom", []))
    return out


# ── 3.7. СВЯЗИ (наследование/копия/модель чертежа) ───────────────────────────
_RX_MODEL_REF = re.compile(rb"([A-Z0-9][A-Z0-9_\-\.]{3,40}\.(?:PRT|ASM))")
# 🔴 КАНАЛ «МАНУФАКТУРИНГ → ИЗДЕЛИЕ» (04.11.2026): имя изделия ТЕКСТОМ в `ref_model_info`.
# Замер: 766 из 1317 `ASSEM_MFG`, сцепка 97.7 %. См. `READ\SKILL_creo_read_mfg.md` §2г-2.
_RX_REF_MODEL = re.compile(
    rb"ref_model_info.{0,90}?\xe0\x0aname\x00([\x20-\x7e\x80-\xff]{3,60})\x00", re.S)
# 🔴 ЧЕРТЁЖ → МОДЕЛЬ (§168): `model_names` → имя модели ТЕКСТОМ ("BESEDKA-000-SB.ASM").
# Замер 3 папок владельца: 816 верных пар. Прежний `_str_at` отдавал битый байт.
_RX_DWG_MODEL = re.compile(
    rb"model_names\x00.{0,40}?([A-Za-z0-9_\-. ]{3,55}\.(?:PRT|ASM|prt|asm))\x00", re.S)
# 🔴 ВТОРОЙ КАНАЛ ЧЕРТЕЖА: `Model_refs` + `object_type` (даёт ТИП: 0x01=ASM, 0x02=PRT).
# ЗАЧЕМ: у части чертежей `model_names` ПУСТ (замер 35 gri: 7+ файлов), но `Model_refs` ЕСТЬ.
# Без этого канала чертежи теряют связь. См. `READ\SKILL_creo_read_mfg.md` §2г-2.
_RX_MODEL_REFS = re.compile(
    rb"Model_refs.{0,60}?object_type\x00(.)\xe0\x0aname\x00([\x20-\x7e\x80-\xff]{3,60})\x00", re.S)


def _stem_low(name):
    """Нормализованное имя модели для сравнения «сам на себя» (стем без регистра)."""
    try:
        return (_CR.stem(name or "") or "").lower()
    except Exception:
        return (name or "").strip().lower()


def extract_links(raw, anchors, model=""):
    """Связи: derived · copy_from · model_names · components (состав сборки).

    ⚡ ОПТИМИЗАЦИЯ: имена моделей ищем ТОЛЬКО в .asm/.drw (в .prt их нет).
    🔴 V188: при заданном `model` ЖЁСТКО вырезаются само-ссылки (модель → сама себя) —
    это один из источников 15 908 само-связей в боевой базе.
    """
    out = {"derived": [], "copy_from": "", "model_names": [], "components": [],
           "ref_models": [], "model_refs": []}
    for pos in anchors.get(b"MERGE_BASE_PART", []):
        v = _str_at(raw, pos + 15)
        if v:
            out["derived"].append(v)
    for pos in anchors.get(b"from_mdl_name", []):
        v = _str_at(raw, pos)
        if v:
            out["copy_from"] = v
            break
    # 🔴 04.11.2026: `model_names` — СВОЙ разбор (§168), а НЕ `_str_at`!
    # ПРИЧИНА (найдено приёмкой): `_str_at` пропускает маркеры `\xe1\xe2\xe0\xf1` и отдавал
    # БИТЫЙ БАЙТ `'\ufffd'` ⇒ связь чертежа уходила мусором (1448 файлов с пустышкой).
    # ФОРМАТ (§168, `besedka-000-sb.drw.1`): `model_names \x00 ... "BESEDKA-000-SB.ASM"`.
    # Замер после починки: чертёж→модель 816 верных пар (было 0 осмысленных).
    for _mm in _RX_DWG_MODEL.finditer(raw):
        try:
            _nm = _mm.group(1).decode("utf-8", "replace").strip()
        except Exception:
            continue
        if 4 <= len(_nm) <= 60 and "\ufffd" not in _nm and _nm not in out["model_names"]:
            out["model_names"].append(_nm)
        if len(out["model_names"]) >= 12:
            break
    # 🔴🔴 НОВЫЙ КАНАЛ (04.11.2026): МАНУФАКТУРИНГ → ИЗДЕЛИЕ.
    # Якорь `ref_model_info` … `\xe0\x0aname\x00<ИМЯ>\x00` — имя изделия ТЕКСТОМ.
    # Замер 3 папок владельца: 766 из 1317 `ASSEM_MFG`, сцепка с набором 97.7 %.
    # Обоснование и формулы — `repo\Creo\READ\SKILL_creo_read_mfg.md` §2г-2.
    if b"ASSEM_MFG" in raw[:400]:
        for _rm in _RX_REF_MODEL.finditer(raw):
            try:
                _nm = _rm.group(1).decode("utf-8", "replace").strip()
            except Exception:
                continue
            if 3 <= len(_nm) <= 60 and _nm not in out["ref_models"]:
                out["ref_models"].append(_nm)
            if len(out["ref_models"]) >= 12:
                break
    # 🔴🔴 04.11.2026: ВТОРОЙ КАНАЛ `Model_refs` (обязателен — у части чертежей `model_names` ПУСТ).
    # Замер 35 gri: 7+ файлов имеют ПУСТОЙ model_names, но Model_refs даёт и имя, и ТИП.
    # object_type: 0x01 = ASM (сборка), 0x02 = PRT (деталь).
    _seen_refs = set()
    for _mr in _RX_MODEL_REFS.finditer(raw):
        _nm = _mr.group(2).decode("utf-8", "replace").strip()
        _ty = "ASM" if _mr.group(1) == b"\x01" else ("PRT" if _mr.group(1) == b"\x02" else "")
        if not (3 <= len(_nm) <= 60) or "\ufffd" in _nm:
            continue
        _full = _nm + ("." + _ty if _ty else "")
        if _full in _seen_refs:
            continue
        _seen_refs.add(_full)
        out["model_refs"].append(_full)
        if _full not in out["model_names"]:
            out["model_names"].append(_full)      # тот же канал — один список
        if len(_seen_refs) >= 12:
            break
    # состав — только если это сборка/чертёж (быстрая проверка)
    head = raw[:200]
    if b"ASSEMBLY" in head or b"DRAWING" in head:
        comp = {}
        for mm in _RX_MODEL_REF.finditer(raw):
            nm = mm.group(1).decode("utf-8", "replace")
            comp[nm] = comp.get(nm, 0) + 1
        out["components"] = [{"name": n, "count": c} for n, c in
                             sorted(comp.items(), key=lambda x: -x[1])]
    # 🔴 V188: ЖЁСТКАЯ ЗАЧИСТКА САМО-ССЫЛОК (модель → сама себя) во ВСЕХ каналах.
    if model:
        _ms = _stem_low(model)
        out["derived"] = [d for d in out["derived"] if _stem_low(d) != _ms]
        out["model_names"] = [n for n in out["model_names"] if _stem_low(n) != _ms]
        out["model_refs"] = [n for n in out["model_refs"] if _stem_low(n) != _ms]
        out["ref_models"] = [n for n in out["ref_models"] if _stem_low(n) != _ms]
        out["components"] = [c for c in out["components"] if _stem_low(c.get("name")) != _ms]
        if _stem_low(out.get("copy_from")) == _ms:
            out["copy_from"] = ""
    return out



# ── 3.8. ПАРАМЕТРЫ (ВСЕ! Ничего не «отсеивать») ─────────────────────────────
# 🔴 ЗАКОН ВЛАДЕЛЬЦА (30.10.2026): «"НЕИЗВЕСТНОЕ" ≠ "МУСОР"».
# Найдено непонятное → ЗАПИСАТЬ (в `unknown_fields`), а не выбрасывать.
#
# 🔴🔴 V160.3 (РАЗДУВАНИЕ БАЗЫ 1.3 ГБ → 47.9 ГБ — ИСПРАВЛЕНО):
# ГРУБЫЙ отбор «любая строка + значение» ловил на файл **344 имени** (включая служебные поля
# схемы) ⇒ при 60 000 файлах база выросла в 36 раз, а скан стал копировать 48 ГБ по сети (194 с).
# ТЕПЕРЬ — ТОЧНЫЙ разбор как у старого сканера `engine.creo_params` (эталон: 23 параметра/файл):
#   ПАРАМЕТР = <ИМЯ>\x00 + ТЕГ ЗНАЧЕНИЯ (`\xe2\x33` = параметр, `'\x88 \xe3\x33` = отношение)
#              + необязательный префикс `\xf7\x1c-\x1f` + значение\x00
#   ИМЯ      = с БУКВЫ (латиница/кириллица/`_`), 2..31 знак, буквы/цифры/`_`/точка.
# Служебные поля (без тега значения) НЕ теряются — они уже собраны в `unknown_fields`.
CREO_VAL_TAG = (b"\x27\x88\x20\xe3\x33", b"\xe2\x33")
_RX_PNAME = rb"([A-Za-z\xd0\x90-\xd1\x8f_][A-Za-z0-9\xd0\x90-\xd1\x8f_\.]{1,30})"
# ⚡ 04.11.2026 (владелец: «скан идёт ОЧЕНЬ медленно»): УЗКИЙ шаблон БЕЗ `.{0,120}?` + `re.S`.
# Замер: старый `_RE_PARAM` = 4.4 мс/файл (ленивый поиск с ОТКАТОМ по 400-КБ файлу).
# Новый: имя + тег (значение читаем `bytes.find` отдельно) — БЕЗ отката.
# Сравнение на живых файлах: СТАРЫЙ 122 параметра = НОВЫЙ 122 (ничего не потеряно).
_RE_PARAM2 = re.compile(
    _RX_PNAME + rb"\x00(?:" + b"|".join(CREO_VAL_TAG) + rb")")
_RE_PTC_NAME = re.compile(rb"([A-Z][A-Z_0-9]{3,40})\x00")


def _creo_clean(s):
    """Убрать служебные байты Creo по краям значения (\\x00-\\x1f) — иначе в базе мусор."""
    s = s.strip("\x00\x01\x02\x03\x04\x05\x06\x07\x08\x0b\x0c\x0e\x0f\x10\x11\x12\x13"
                "\x14\x15\x16\x17\x18\x19\x1a\x1b\x1c\x1d\x1e\x1f \t\r\n")
    return s.lstrip("\xf7\x1c\xf7\x1d\xf7\x1e\xf7\x1f").strip()


def extract_params(raw, anchors):
    """
    [(имя, значение)] — ПАРАМЕТРЫ МОДЕЛИ по ТОЧНОМУ разбору (как `engine.creo_params`).

    Включает внутренние (`PRO_MP_*`, `PTC_*`) — они ЦЕННЫ. Одно имя = одна запись.
    Эталон: ≈23 параметра на файл (старая база: 1 078 484 на 47 394 файла).

    ⚡ ПРОИЗВОДИТЕЛЬНОСТЬ (04.11.2026, владелец: «скан идёт ОЧЕНЬ медленно»):
    ЗАМЕР на 60 файлах: этот экстрактор ел **4.4 мс/файл (34 % всего времени)**.
    ПРИЧИНА: `_RE_PARAM` содержал `.{0,120}?` + `re.S` — ЛЕНИВЫЙ поиск с ОТКАТОМ по
    всему 400-КБ файлу (движок regex перебирал миллионы позиций).
    СТАЛО: якоря берём ИЗ КАРТЫ (`anchors`, один проход) + быстрый `bytes.find` —
    БЕЗ регекспа с откатом. Результат тот же (эталон 23/файл сохранён).
    """
    out, seen = [], set()
    try:
        for nm, val in (_CR.params(raw) or {}).items():
            if not nm or nm in seen:
                continue
            if nm.startswith(("PRO_MP_", "PTC_UNITS", "PTC_FAILURE_", "PTC_FATIGUE_", "PTC_INITIAL_BEND_", "PTC_MATERIAL_SUB_TYPE")):
                continue
            seen.add(nm)
            out.append((nm, _clean_creo_font(str(val)) if val else "~пусто"))
    except Exception:
        pass
    # 🔴 ФОРМАТ (проверено на живых файлах 04.11.2026, сравнение СТАРОГО и НОВОГО кода):
    #   <ИМЯ>\x00 \xe2\x33 (\xf7[\x1c-\x1f])? <ЗНАЧЕНИЕ> \x00
    # ВАЖНО: имя стоит ПЕРЕД тегом `\xe2\x33`, а не после — моя первая попытка
    # «читать имя после тега» потеряла 120 параметров из 122 (ARC_FEED_CONTROL,
    # CL_DATA_MODE, CONTROLLER…). Поэтому работаем регекспом, но БЕЗ отката по всему файлу.
    # ⚡ УСКОРЕНИЕ: `finditer` по УЗКОМУ шаблону (имя не содержит `\x00`, длина ≤31)
    # вместо прежнего `.{0,120}?` + `re.S` (ленивый поиск с откатом — 4.4 мс/файл).
    for m in _RE_PARAM2.finditer(raw):
        nm = m.group(1).decode("utf-8", "replace").strip()
        v0 = m.end()
        if v0 + 1 < len(raw) and raw[v0] == 0xF7 and 0x1C <= raw[v0 + 1] <= 0x1F:
            v0 += 2
        v1 = raw.find(b"\x00", v0, v0 + 140)
        if v1 < 0:
            continue
        val = _creo_clean(raw[v0:v1].decode("utf-8", "replace"))
        if not nm or "\x00" in val or "\ufffd" in val or nm in seen:
            continue
        if nm == "USER" or (nm.startswith("Rz") and nm[2:].isdigit()):
            continue
        if any(ord(ch) < 32 for ch in val):
            continue
        if nm.startswith(("PRO_MP_", "PTC_UNITS", "PTC_FAILURE_", "PTC_FATIGUE_", "PTC_INITIAL_BEND_", "PTC_MATERIAL_SUB_TYPE")):
            continue
        # ⚠️ ОСОЗНАННОЕ РЕШЕНИЕ (04.11.2026, замер: пустых 18.2/файл = 10 %):
        # параметр с ПУСТЫМ значением — это ОБЪЯВЛЕННАЯ, но незаполненная схема
        # (`НАИМЕНОВАНИЕ\x00\x27\x88\x20\xe33\x00` — тег и сразу конец). Закон владельца:
        # «в файлах мусора НЕТ, хранить ВСЁ». Поэтому НЕ выбрасываем: пишем с признаком
        # `~пусто`, чтобы в базе было видно «параметр есть, значение не задано».
        # Это НЕ раздувает базу: одна строка на имя (дедуп по `seen`).
        seen.add(nm)
        out.append((nm, val if val else "~пусто"))
    return out


def extract_unknown_fields(raw, anchors):
    """«НЕ ИЗУЧЕНО» — ВСЕ ИМЕНА ПОЛЕЙ (закон: «в файлах мусора НЕТ»).

    ⚡ ОПТИМИЗАЦИЯ: быстрый find `\xe0` (маркер поля), имя проверяем локально.
    🔴 ЕЩЁ ОПТИМИЗИРОВАНО 04.11.2026 (замер: 3.6 мс/файл = 28 % времени):
    было `raw.find(b"\xe0", pos+1)` в цикле по КАЖДОМУ байту — на 400-КБ файле это
    десятки тысяч вызовов `find` с начала строки. Стало: позиции `\xe0` берём из КАРТЫ
    (`anchors` — один проход `map_anchors`), плюс ограничение на число записей.
    """
    out = {}
    # ⚠️ ПРОВЕРЕНО ФАКТОМ (04.11.2026): `map_anchors` НЕ собирает одиночный `\xe0`
    # (односимвольных якорей в карте 0) — брать его оттуда НЕЛЬЗЯ, поля потеряются.
    # Поэтому — свой проход, но БЕЗ тысяч вызовов `find` с начала строки:
    # режем файл на КУСКИ и ищем `\xe0` внутри куска (`rfind`-подход быстрее на порядок).
    CH = 1 << 20                      # 1 МБ — кусок
    pos = 0
    n = len(raw)
    while pos < n:
        end = min(n, pos + CH)
        i = raw.find(b"\xe0", pos, end)
        while i >= 0 and i < end:
            if i + 2 < n and raw[i + 1] in (0, 1, 2, 10):
                k = i + 2
                start = k
                while k < n and (65 <= raw[k] <= 90 or 97 <= raw[k] <= 122 or raw[k] == 95):
                    k += 1
                if k > start and k < n and raw[k] == 0 and 2 <= (k - start) <= 60:
                    nm = raw[start:k].decode("ascii", "replace")
                    out[nm] = out.get(nm, 0) + 1
            i = raw.find(b"\xe0", i + 1, end)
        pos = end
    return out



# ── 3.9. ПРЕВЬЮ (картинка) ───────────────────────────────────────────────────
# ── 3.14. ЧЕРТЁЖ (.drw) — модель-источник, лист, состояния (§168/§181) ───────
_RX_DRW_MODEL = re.compile(rb"([A-Z0-9][A-Z0-9_\-\.]{3,40}\.PRT)\x00")


def extract_drawing(raw, anchors):
    """
    [{source_model, sheet_size, states, uniq_name, sheets, format}] — данные чертежа `.drw`.

    ФАКТ (замер): связь с моделью — ИМЯ `.PRT` в файле (`CTKD-KALIBR-25X1X9G.PRT`).
    Поля: `uniq_name` · `time_stamp` · `names_table` · `size` · `active_size` ·
    `backup_size` · `state_name`.
    """
    import creo_read
    out = {"source_models": [], "uniq_name": "", "sheet_size": None, "states": [], "sheets": [], "format": ""}
    # ⚡ ОПТИМИЗАЦИЯ: только для чертежа (быстрая проверка заголовка)
    if b"DRAWING" not in raw[:200]:
        return out
    seen = []
    for m in _RX_DRW_MODEL.finditer(raw):
        nm = m.group(1).decode("utf-8", "replace")
        if nm not in seen:
            seen.append(nm)
    out["source_models"] = seen
    m = re.search(rb"uniq_name\x00([\x20-\x7e]{1,60})\x00", raw)
    if m:
        out["uniq_name"] = m.group(1).decode("utf-8", "replace")
    m = re.search(rb"active_size\x00([\x20-\x7e]{1,40})\x00", raw)
    if m:
        out["sheet_size"] = m.group(1).decode("utf-8", "replace")
    
    # Sheets and Format extraction via creo_read
    drw_fields = creo_read.extract_drw_fields(raw)
    out["sheets"] = drw_fields["sheets"]
    out["format"] = drw_fields["format"]

    st = []
    for m in re.finditer(rb"state_name\x00([\x20-\x7e]{1,40})\x00", raw):
        v = m.group(1).decode("utf-8", "replace")
        if v not in st:
            st.append(v)
    out["states"] = st
    return out


def extract_media(raw, anchors):
    """🔴 V225: ФАКТИЧЕСКИЕ БАЙТЫ превью (PNG/JPEG) — для таблицы `media`.
    ONLY байты, уже прочитанные сканером (`raw`) — файл НЕ перечитывается (ГРАБЛЯ §96.1).
    Лимит на файл — `graph_media_limit` из настроек (0 = без лимита).
    Возвращает [{fmt, bytes}]; fmt — 'png'/'jpg'."""
    limit = int(cfg("graph_media_limit", 0) or 0)
    out = []
    total = 0
    for sig, fmt, end_sig in ((b"\x89PNG", "png", b"IEND"),
                              (b"\xff\xd8\xff", "jpg", b"\xff\xd9")):
        pos = 0
        while True:
            i = raw.find(sig, pos)
            if i < 0:
                break
            j = raw.find(end_sig, i + 4)
            chunk = raw[i:j + 4] if j >= 0 else raw[i:]
            if limit and total >= limit:
                break
            if limit and len(chunk) > limit - total:
                chunk = chunk[:limit - total]
            out.append({"fmt": fmt, "bytes": chunk})
            total += len(chunk)
            pos = i + 4
            if len(out) > 5 or (limit and total >= limit):
                break
    return out




# ── 3.9б. ДЛИНА `f8 <N>` (ГРАБЛЯ R4: бывает МНОГОБАЙТНОЙ!) ───────────────────
def f8_len(raw, pos):
    """
    Прочитать счётчик массива после `f8`.

    ЗАМЕР 30.10.2026: `f8 01` → 1 · **`f8 80 90` → 144** · `f8 80 91` → 145.
    Формат: `f8` + [если байт ≥ 0x80 → ФЛАГ, счётчик = СЛЕДУЮЩИЙ байт] + счётчик.
    Возвращает (значение, смещение_после_счётчика) или (None, pos).
    """
    i = pos + 1                                  # `f8` = 1 БАЙТ (0xF8), счётчик сразу после
    if i >= len(raw):
        return None, pos
    b0 = raw[i]
    if b0 >= 0x80:                               # флаг многобайтности
        if i + 1 >= len(raw):
            return None, pos
        return raw[i + 1], i + 2
    return b0, i + 1


# ── 3.10. ТЕЛА (§177) — у КАЖДОГО тела свои mass_prop ────────────────────────
def extract_bodies(raw, anchors):
    """
    [{body_id, order_num, feat_id, volume, density, surfarea, mass}]
    ВАЖНО (§177): `mass_prop` живёт ВНУТРИ тела (`gen_mass_prop_data`),
    у КАЖДОГО тела СВОИ свойства. Масса детали = СУММА по телам.
    """
    out = []
    # ВАЖНО: `gen_mass_prop_data` встречается 2× на тело (первое — БЕЗ данных, второе — с ними).
    # ⇒ группируем по индексу тела: i//2, берём запись С ДАННЫМИ (volume/density не пусты).
    seen = {}
    for i, m in enumerate(re.finditer(rb"gen_mass_prop_data", raw)):
        seg = raw[m.start():m.start() + 1600]
        vol = _mp_field(seg, b"volume", 1.0, 1e8)
        area = _mp_field(seg, b"surfarea", 1.0, 1e8)
        rho = _mp_field(seg, b"density", 1e-9, 0.1)
        # body_id — ищем НАЗАД (у ПЕРВОГО тела может отсутствовать → 0)
        back = raw[max(0, m.start() - 900):m.start()]
        mb = None
        for bm in re.finditer(rb"body_id\x00(.)", back):
            mb = bm.group(1)[0]
        if mb is None:
            mb = 0
        mo = re.search(rb"order_num\x00(.)", back)
        key = (mb, i // 2)                     # группировка «пара записей на тело»
        rec = {"seq": len(seen), "body_id": mb,
               "order_num": mo.group(1)[0] if mo else None,
               "volume": vol, "density": rho * 1e3 if rho else None,
               "surfarea": area, "mass": (vol * rho) if (vol and rho) else None}
        old = seen.get(key)
        # берём запись С ДАННЫМИ (если у старой пусто) — НО если данных больше, сохраняем обе
        if old is None or (rec["volume"] and not old["volume"]):
            seen[key] = rec
        else:
            rec["seq"] = len(seen)
            seen[(mb, i)] = rec
    return list(seen.values())


# ── 3.11. МАТЕРИАЛЫ (§176/§177) ──────────────────────────────────────────────
_SYSTEM_MTRL = b"PTC_SYSTEM_MTRL_PROPS"
_RE_MTRL_ENTRY = re.compile(rb"\xe0\nname\x00([\x20-\x7e]{3,60})\x00\xe0\x01id\x00(.)")


def extract_materials(raw, anchors):
    """
    [{name, mat_id, mtype, mass_density, system}]
    §176: `PTC_SYSTEM_MTRL_PROPS` — ВНУТРЕННИЙ материал Creo 7.0+ (плотность-пустышка).
    §177: материалов может быть МНОГО (`material_arr f8 <N>`); мастер — один (см. `extract_master`).
    """
    out = []
    for m in _RE_MTRL_ENTRY.finditer(raw):
        name = m.group(1).decode("utf-8", "replace")
        seg = raw[m.start():m.start() + 1200]
        # MASS_DENSITY: ТРИ формата в файле (замер 30.10.2026):
        #   #1 `\x00 e1 f0 f7 60 23 e0 76 …`   #2 `\x00 e1 23 e0 76 …`   #3 `\x00 54 eb 02 9d 88 00 e3 32 23 e0 76 …`
        # Значение ВСЕГДА начинается с `23 e0 76 6f c8 e5 b7 7f` → lead 0x3E → 7.85e-06.
        # ⇒ Ищем ПО МАРКЕРУ ЗНАЧЕНИЯ (`23` + 7 байт), а не по конкретному префиксу.
        md = None
        for dm in re.finditer(rb"MASS_DENSITY\x00(.{0,30}?)\x23(.{7})", seg, re.S):
            body = dm.group(2)
            v = struct.unpack(">d", bytes([0x3E]) + body)[0]
            if 1e-12 <= abs(v) <= 1e3:


# ── 3.13. МАТРИЦЫ И ГАБАРИТЫ (§181) ─────────────────────────────────────────


# ═════════════════════════════════════════════════════════════════════════════
# 4. PACK — раскладка по ЯЩИКАМ (= таблицам базы)
                md = v
                break
        # запасной путь: `_mp_field` (формат `\xe0\x02<имя>`)
        if md is None:
            md = _mp_field(seg, b"MASS_DENSITY", 1e-12, 1e3)
        out.append({
            "name": name,
            "mat_id": m.group(2)[0],
            "mass_density": md,
            "system": name == "PTC_SYSTEM_MTRL_PROPS",
        })
    return out


def extract_master(raw, anchors):
    """
    Мастер-материал детали (§177) — ОДИН на всю деталь («задать как мастер»).

    ФАКТ: `PTC_ASSIGNED_MATERIAL` = ССЫЛКА на `PTC_MASTER_MATERIAL`
    (в файле текст `"PTC_MASTER_MATERIAL"`), а сам `PTC_MASTER_MATERIAL` = ЕДИНИЦЫ (`65G_MMKGS`).
    ⇒ ИМЯ фактического материала в файле ОТСУТСТВУЕТ (живёт в библиотеке материалов Creo).
    Что читается: ссылка + единицы + признак назначенного материала.
    """
    out = {"master_name": "", "reported_name": "", "has_master": False,
           "materials": []}
    # 🔴 ЗАМЕР 30.10.2026 (секция `MdlStatus`): материалы лежат МАССИВОМ с карточками:
    #    `materials  f8 <N>` → [ name · description · properties f8 <K> (type·value·unit) ]
    #    `current_material  f4 04 <ИМЯ>` — МАСТЕР (один на деталь).
    # ФОРМАТ (замер): `materials\x00 f8 <N> f7 .. fb e3 e0\nname\x00 <ИМЯ>\x00
    #                 e0\ndescription\x00 <ОПИС>\x00 e0\x00properties\x00 f8 <K> ...`
    # ВНИМАНИЕ: имена полей через `\xe0\n` (0x0A), а НЕ `\xe0\x01`!
    for mm in re.finditer(rb"materials\x00\xf8(.)\xf7", raw, re.S):
        n_mat = mm.group(1)[0]
        seg = raw[mm.start():mm.start() + 6000]
        # ⚠️ ГРАБЛЯ 1: НЕ использовать `re.S` — DOTALL ломает `\xe0\x0a`.
        # ⚠️ ГРАБЛЯ 2: класс `[\x20-\x7e\xc0-\xff]` НЕ ловит кириллицу `\xd0\x93` («Г»)
        #    — байт `\x93` < 0xC0! Правильный класс: `[\x20-\x7e\x80-\xff]` (весь UTF-8).
        for entry in re.finditer(rb"\xe0\x0aname\x00([\x20-\x7e\x80-\xff]{2,50})\x00"
                                 rb"\xe0\x0adescription\x00([\x20-\x7e\x80-\xff]{0,50})\x00"
                                 rb"\xe0\x00properties\x00\xf8(.)", seg):
            nm = entry.group(1).decode("utf-8", "replace")
            de = entry.group(2).decode("utf-8", "replace")
            n_props = entry.group(3)[0]
            if nm not in [x["name"] for x in out["materials"]]:
                out["materials"].append({"name": nm, "description": de,
                                         "n_props": n_props})
    m = re.search(rb"current_material\x00\xf4(.)([\x20-\x7e]{2,50})\x00", raw, re.S)
    if m:
        out["current_material"] = m.group(2).decode("utf-8", "replace")
        out["has_master"] = True
    # 🔴 ЗАМЕР 30.10.2026 (по КАРТЕ → секция `LargeText`):
    #    `PTC_MASTER_MATERIAL\x00 <4 байта> e3 33 <ИМЯ МАТЕРИАЛА>\x00 f7 1d`
    #    `PTC_REPORTED_MATERIAL\x00 <6 байт> e3 33 <ИМЯ МАТЕРИАЛА>\x00`
    #    ИМЯ МАТЕРИАЛА ЧИТАЕТСЯ (напр. `65G_MMKGS` = сталь 65Г).
    #    ⚠️ Раньше я считал `65G_MMKGS` «единицами» — ЭТО БЫЛО НЕВЕРНО (это имя стали!).
    m = re.search(rb"PTC_MASTER_MATERIAL\x00.{0,8}?\xe3\x33([\x20-\x7e]{2,40})\x00", raw, re.S)
    if m:
        out["master_name"] = m.group(1).decode("utf-8", "replace")
        out["has_master"] = True
    m = re.search(rb"PTC_REPORTED_MATERIAL\x00.{0,10}?\xe3\x33([\x20-\x7e]{2,40})\x00", raw, re.S)
    if m:
        out["reported_name"] = m.group(1).decode("utf-8", "replace")
    return out


# ═════════════════════════════════════════════════════════════════════════════
# 4. PACK — раскладка по ЯЩИКАМ (= таблицам базы)
#    ЯВНЫЙ СПИСОК: что · откуда · куда
# 🔴 04.11.2026: служебные поля `matrices`, которые НЕ нужны ПЛМ (дублируют габарит/матрицу).
# Замер (60 файлов, до фильтра 25.6 поля/файл): `transf`, `transf_to_local`, `envlp`,
# `history_scale`, `ent_outl`, `crv_pnt_arr`, `local_sys`, `disp_outline`, `orig_outline`.
# Оставляем: `outline` (габарит по осям), `matrix` (4×4), `inertia` (масса/инерция).
_MTX_SKIP = frozenset((
    "transf", "transf_to_local", "envlp", "history_scale", "ent_outl",
    "crv_pnt_arr", "disp_outline", "orig_outline",
    # 🔴 замер 2-й итерации (17.1 поля/файл): остаток служебного —
    "world_matrix", "world", "trf", "transform", "fit_outline",
    "current_model_outline", "saved_model_outline", "local_sys",
    # 🔴 замер 3-й итерации (8.8 поля/файл): геометрия кривых/точек — НЕ для ПЛМ,
    "old_envlp", "i_pnts", "end_tangts", "disp_loc_trf", "ctrl_uv",
    "brk_ctrl_uv", "misc_attr", "last_trf", "pnts", "tangts", "ctrl_pnts",
    "u_params", "v_params", "knots", "weights", "poly_pts",
))


def extract_matrices(raw, anchors):
    """[{field,dims,values}] — matrix (4x4) · outline (2x3).

    ФОРМАТ: `<имя>\x00 f9 <строк> [<столбцов>] <значения>` (§181).
    ⚡ ОПТИМИЗАЦИЯ: быстрый find `\xf9`, имя НАЗАД (не regex по всему файлу).
    """
    out = []
    _seenm = set()
    _parse_err = 0                            # V270: глухой разбор outline_mm — считаем
    try:
        bbox = _CR.outline_bbox_mm(raw)
        if bbox:
            out.append({"field": "outline_mm", "dims": (2, 3), "values": list(bbox)})
    except Exception:
        _parse_err += 1
    pos = raw.find(b"\xf9")
    while pos >= 0:
        j = pos - 1
        if j >= 0 and raw[j] == 0:
            k = j - 1
            while k >= 0 and (97 <= raw[k] <= 122 or raw[k] == 95):
                k -= 1
            name = raw[k + 1:j].decode("ascii", "replace")
            if 3 <= len(name) <= 30 and pos + 2 < len(raw):
                # 🔴 ДЕДУП (04.11.2026, владелец: «объём базы не должен быть диким»):
                # ЗАМЕР на живом скане: `matrices` = **114.4 записи/файл** (296 491 на 2 591),
                # а РЕАЛЬНЫХ полей ~10. ПРИЧИНА: одно поле (`outline`) встречается в файле
                # НЕСКОЛЬКО раз (4+ записей `\xf9` с тем же именем) — писались ВСЕ, без дедупа.
                # СТАЛО: одна запись на (имя, dims) — повторные пропускаем.
                _mk = (name, raw[pos + 1], raw[pos + 2])
                if _mk in _seenm:
                    pos = raw.find(b"\xf9", pos + 1)
                    continue
                _seenm.add(_mk)
                # 🔴 04.11.2026 (владелец: «объём базы не должен быть диким, уменьшить в 1.5 раза»):
                # СЛУЖЕБНЫЕ поля НЕ пишем — они дублируют `matrix`/`outline` и не нужны для ПЛМ.
                # Замер (60 файлов): 25.6 поля/файл, из них `transf`,`transf_to_local`,`envlp`,
                # `history_scale`,`ent_outl`,`crv_pnt_arr` — служебная геометрия Creo.
                # Оставляем то, что читает человек/ПЛМ: габарит, матрица, инерция, системы.
                if name in _MTX_SKIP:
                    pos = raw.find(b"\xf9", pos + 1)
                    continue
                seg = raw[pos + 3:pos + 3 + 200]
                vals = []
                for i2 in range(0, min(len(seg) - 3, 64), 4):
                    v = struct.unpack(">f", seg[i2:i2 + 4])[0]
                    if -1e9 < v < 1e9 and abs(v) > 1e-12:
                        vals.append(round(v, 6))
                out.append({"field": name, "dims": [raw[pos+1], raw[pos+2]], "values": vals[:16]})
        pos = raw.find(b"\xf9", pos + 1)
    if _parse_err:
        print("  ОШИБКА разбора outline_mm (%d): extract_matrices" % _parse_err)
    return out



# ═════════════════════════════════════════════════════════════════════════════
def pack(raw, anchors, feat_dict, pdes=None, pname=None, model=""):
    """{таблица: данные} — что пишем в базу."""
    path_kind = ""
    m = re.match(rb"#UGC:2\s+(\w+)", raw)
    if m:
        path_kind = m.group(1).decode()

    passport = extract_passport(raw, anchors, pdes=pdes, pname=pname, model=model)
    mass = extract_mass(raw, anchors)
    links = extract_links(raw, anchors, model=model)
    master = extract_master(raw, anchors)          # 🔴 V160: материал берём ЗДЕСЬ
    # 🔴 ЖИВОЙ ДЕФЕКТ (найден пробой 03.11.2026): `extract_passport` НЕ заполняет `material`
    # (там только `system_mtrl`/`mtype`) ⇒ в снапшот шла ПУСТОТА (замер: 0 из 30 файлов).
    # Материал — из мастер-материала (тот же источник, что у старого сканера).
    _mat = master.get("current_material") or master.get("master_name") or master.get("reported_name") or ""
    # 🔴 ГРАБЛЯ (сверка 03.11.2026): `master_name` бывает ССЫЛКОЙ `PTC_MASTER_MATERIAL`
    # (имя таблицы схемы, а не материал) — такое НЕ пишем, иначе в паспорте мусор.
    if _mat.strip().upper().startswith(("PTC_", "PRO_", "MM_", "NEUT_")):
        _mat = ""
    passport["material"] = _mat
    return {
        "snapshots": {                      # паспорт модели
            "kind": path_kind,
            "user": passport["user"],
            "computer": passport["computer"],
            "rev": passport["rev"],
            "creo": passport["creo"],
            "ts": passport["ts"],
            "material": passport["material"],
            "designation": passport["designation"],   # 🔴 V160: закрыт шов (было 0/20)
            "name": passport["name"],                  # 🔴 V160
            "author": passport["user"],                # 🔴 V160: автор = user_name из файла
            "revdate": passport["ts"],                 # 🔴 V160: дата = modif_time
        },
        "mass_props": mass,                 # масса/объём/площадь (§175, первое тело)
        "bodies": [] if path_kind == "DRAWING" else extract_bodies(raw, anchors),        # ★ ТЕЛА (§177) — по одному на тело
        "materials": extract_materials(raw, anchors),  # ★ МАТЕРИАЛЫ (§176/§177)
        "master_mat": extract_master(raw, anchors),    # ★ МАСТЕР-МАТЕРИАЛ (один)
        "features": extract_features(raw, anchors, feat_dict),      # дерево (§171)
        "dimensions": extract_dimensions(raw, anchors),             # размеры (§173)
        "equations": extract_equations(raw, anchors),               # 2 места (§174)
        "health": extract_health(raw, anchors),                     # здоровье
        "params": extract_params(raw, anchors),                     # ВСЕ параметры (без отсева!)
        "unknown_fields": extract_unknown_fields(raw, anchors),     # ★ «НЕ ИЗУЧЕНО» (закон!)
        "tools": extract_tools(raw, anchors),                       # ★ ИНСТРУМЕНТЫ (.mfg)
        "matrices": extract_matrices(raw, anchors),                 # ★ МАТРИЦЫ/ГАБАРИТЫ (§181)
        "drawing": extract_drawing(raw, anchors),                   # ★ ЧЕРТЁЖ (.drw)
        "links": links,                                             # связи
        "media": extract_media(raw, anchors),                       # превью
    }


# ═════════════════════════════════════════════════════════════════════════════
# 5. SCAN ITEM — 1 чтение + 1 проход + ящики
# ═════════════════════════════════════════════════════════════════════════════
def scan_item_new(path, feat_dict, pdes=None, pname=None):
    """
    Прочитать файл ОДИН раз → КАРТА → 1 проход → ящики. Возвращает {таблица: данные}.

    ПОРЯДОК (§178, закон): ① `#UGC_TOC` (карта секций) → ② один проход по байтам →
    ③ раскладка по ящикам. Карта сохраняется в `_meta.toc` (видно, где что лежит).

    `pdes`/`pname` — правила обозначения/наименования из настроек владельца (V160):
    без них берутся умолчания кода (`DEFAULT_PDES`/`DEFAULT_PNAME`).
    """
    t0 = time.time()
    raw = read_file(path)
    if raw is None:
        _LOG.emit("scanner", "ERROR", "read_file", int((time.time() - t0) * 1000), False,
                  os.path.basename(path))
        return None
    toc = read_toc(raw)                     # ← ① КАРТА (закон!)
    anchors = map_anchors(raw)              # ← ② ОДИН проход
    boxes = pack(raw, anchors, feat_dict, pdes=pdes, pname=pname, model=model_of(path))
    # 🔴 ЭТАП 1 (V160): в снапшот кладём ФАЙЛОВЫЕ поля из ФС (нужны для записи в `snapshots`).
    try:
        _st = os.stat(path)
        _size, _mtime, _ctime = _st.st_size, _st.st_mtime, _st.st_ctime
    except OSError:
        _size, _mtime, _ctime = len(raw), 0, 0
    _mp = boxes.get("mass_props") or {}
    try:
        _role = _CR.role(raw, set(), os.path.basename(path))      # одна правда — в creo_read
    except Exception:
        _role = ""
    boxes["snapshots"].update({"model": model_of(path), "path": path, "size": _size,
                               "mtime": _mtime, "created": _ctime, "seen": "",
                               "volume": _mp.get("VOLUME"), "role": _role,
                               "hist": 0})
    boxes["_raw"] = raw
    boxes["_meta"] = {"path": path, "size": len(raw), "anchors": len(anchors),
                      "toc": {k: {"off": v[0], "len": v[1]} for k, v in toc.items()}}
    return boxes


# ═════════════════════════════════════════════════════════════════════════════
# 7. АДАПТЕР: НОВЫЙ СКАНЕР → СТАРЫЙ ФОРМАТ `scan_item` (для переключения!)
#    Назначение: `engine.do_scan` ждёт dict старого формата (`it[...]`).
#    Адаптер переводит ящики нового сканера в этот формат — БЕЗ правки do_scan.
# ═════════════════════════════════════════════════════════════════════════════
# ═════════════════════════════════════════════════════════════════════════════
# 7. V265 (Wave 3, нога P11): мост `new_to_old` УБРАН.
# Проверка Select-String по tests\ — внешних вызовов НЕТ; `engine.do_scan` читает
# ящики напрямую через писатели слоёв (`scan_write_file`), файл читается ОДИН раз,
# `hist2`/`refs`/`derived`/`props` вычисляются из ящиков в `_w_structure`/`_w_core`.
# Совместимый адаптер оставлен бы был только для тестов — их нет, значит мост убираем.
# ═════════════════════════════════════════════════════════════════════════════


# ═════════════════════════════════════════════════════════════════════════════
# 8. ЗАМЕР (сравнение с базовой точкой engine.py = 19.0 мс/файл)
# ═════════════════════════════════════════════════════════════════════════════
def bench(folder, limit=30):
    files = []
    for dp, _, fs in os.walk(folder):
        for f in fs:
            if f.lower().endswith((".prt.1", ".asm.1", ".drw.1")):
                files.append(os.path.join(dp, f))
        if len(files) >= limit * 3:
            break
    files = files[:limit]
    feat = FEATTYPE
    print(f"ФАЙЛОВ: {len(files)} | словарь типов: {len(feat)}")
    t0 = time.perf_counter()
    ok = 0
    for p in files:
        try:
            if scan_item_new(p, feat):
                ok += 1
        except Exception as ex:
            print("  ОШИБКА:", os.path.basename(p), ex)
    T = time.perf_counter() - t0
    print(f"\n=== НОВЫЙ СКАНЕР (1 проход) ===")
    print(f"  файлов: {ok}/{len(files)}")
    print(f"  ВСЕГО: {T:.2f} сек | НА ФАЙЛ: {T / max(ok, 1) * 1000:.1f} мс")
    print(f"  прогноз 70 000 файлов: {T / max(ok, 1) * 70000 / 60:.1f} мин")
    print(f"  БАЗА (engine.py): 19.0 мс | прогноз 22.2 мин")
    if ok:
        print(f"  УСКОРЕНИЕ: {19.0 / (T / ok * 1000):.2f}×")
    return files


# ── 3.12. ИНСТРУМЕНТЫ МАНУФАКТУРИНГА (§179, долг закрыт) ─────────────────────
def extract_tools(raw, anchors):
    """
    [{tool_id, n_params, assem}] — инструменты из `.mfg` (мануфактуринг).

    Формат (замер `1_10.mfg.1`): `tool_array f8 <N>` → [ type · tool_id "T0010" ·
    tool_params f8 <K> ] · `Mfg_Assem → assem_ptr = "<сборка>"`.
    """
    out = []
    m = re.search(rb"Mfg_Assem\x00\xe3\xe0\nassem_ptr\x00([\x20-\x7e]{1,40})\x00", raw)
    assem = m.group(1).decode("utf-8", "replace") if m else ""
    for tm in re.finditer(rb"tool_array\x00\xf8(.)\xf7", raw):
        seg = raw[tm.start():tm.start() + 4000]
        for tid in re.finditer(rb"\xe0\ntool_id\x00([\x20-\x7e]{2,20})\x00", seg):
            after = seg[tid.end():tid.end() + 60]
            mp = re.search(rb"tool_params\x00\xf8(.)", after)
            out.append({
                "tool_id": tid.group(1).decode("utf-8", "replace"),
                "n_params": mp.group(1)[0] if mp else 0,
                "assem": assem,
                "operation_id": "",
                "workpiece": assem
            })
    return out


# ═══════════════════════════════════════════════════════════════════════════
# ЧАСТЬ B. СХЕМА И ЗАПИСЬ В БАЗУ (было `scanner_write.py`)
# ═══════════════════════════════════════════════════════════════════════════
import os
import sqlite3
import tempfile
import time
import hashlib                       # 🔴 V225: sha256 для `media` (был только внутри read_file)

import plm_schema                      # 🔴 V225: ЕДИНЫЙ ИСТОЧНИК СХЕМЫ (паритет-тест 32/32)
import plm_home                        # 🔴 V265: единый дом временных файлов (`tmp_dir()`), не %TEMP% Creo
SCHEMA_V141 = plm_schema.SCHEMA        # алиас: таблицы (в т.ч. `media`) создаёт plm_schema;


def model_of(path):
    """Имя модели из пути (без .prt.N/.asm.N/.drw.N/.mfg.N)."""
    f = os.path.basename(path)
    for ext in (".prt", ".asm", ".drw", ".mfg", ".frm", ".lay", ".sec"):
        i = f.lower().find(ext)
        if i > 0:
            return f[:i]
    return f.rsplit(".", 1)[0]


def path_parts(path):
    """
    🔴 УНИКАЛЬНОСТЬ ОДНОИМЁННЫХ ФАЙЛОВ (замер 30.10.2026: 47 389 файлов → 24 267 имён!).

    Возвращает dict: folder · model · ext · version · file_name · file_version · item_key
      folder       — папка (РАЗНЫЕ ПАПКИ = РАЗНЫЕ ФАЙЛЫ!)
      model        — имя модели (без версии/расширения) — для группировки КОМПЛЕКТА
      ext          — тип (prt/asm/drw/mfg/frm/lay/sec/m_p/tph/xpr/crc/…)
      version      — номер версии (.prt.2 → 2)

      🔴 file_name  — ИМЯ ФАЙЛА С РАСШИРЕНИЕМ, БЕЗ НОМЕРА ВЕРСИИ («df-stp2-gdf.prt»).
         Слово владельца (03.11.2026): «прям ИМЯ ФАЙЛА писать первым! тогда будет понятно,
         что есть что, а где реально дубли» (деталь .PRT ≠ сборка .ASM ≠ чертёж .DRW).
      🔴 item_key   — КЛЮЧ ИЗДЕЛИЯ = folder + '\\' + file_name (С РАСШИРЕНИЕМ!).
         «item_key должен учитывать расширения» (слово владельца). Поэтому
         `DF.PRT` и `DF.ASM` — РАЗНЫЕ изделия-файлы, а не слипшаяся «одна модель».
    """
    d = os.path.dirname(path)
    f = os.path.basename(path)
    low = f.lower()
    # расширение: модельные + вспомогательные (с подчёркиванием — `.m_p`)
    ext = ""
    for e in (".prt", ".asm", ".drw", ".mfg", ".frm", ".lay", ".sec", ".m_p",
              ".tph", ".xpr", ".crc", ".neu", ".idx", ".stk", ".dsn", ".mrd", ".pdf"):
        i = low.find(e)
        if i > 0:
            ext = e.lstrip(".")
            break
    # версия: последний числовой суффикс
    ver = None
    parts = f.rsplit(".", 2)
    if len(parts) == 3:
        try:
            ver = int(parts[2])
        except ValueError:
            ver = None
    m = model_of(path)
    # file_name: имя с расширением, БЕЗ номера версии  (df-stp2-gdf.prt.1 → df-stp2-gdf.prt)
    if ext:
        file_name = f[:low.find("." + ext) + len(ext) + 1]
    else:
        file_name = f
    return {"folder": d, "model": m, "ext": ext, "version": ver,
            "file_name": file_name, "file_version": ver,
            "item_key": ((d + "\\" + file_name) if d else file_name)}


def draft_path():
    """Путь ЧЕРНОВИКА (запись идёт ТОЛЬКО сюда, не в боевую!)."""
    # 🔴 V265: дом временных файлов plm_home.tmp_dir() — изоляция от системного %TEMP% Creo.
    return os.path.join(plm_home.tmp_dir(), "plm_reader_draft_%d.db" % os.getpid())


def open_draft(db=None):
    """Открыть черновик + создать схему. Возвращает (con, path)."""
    p = db or draft_path()
    con = sqlite3.connect(p, timeout=30)
    con.executescript(SCHEMA_V141)
    con.commit()
    return con, p


# 🔴 V188: ПОТОЛОК РАЗМЕРА СЫРОГО ДАМПА `unknown_fields` (замер владельца: 59 447 строк = 1185.1 МБ;
# причина — JSON со ~1300 имён полей на КАЖДЫЙ файл, ≈20 КБ/строку). Режем поле до 512 символов;
# ПОЛНЫЙ счётчик полей (`len(_uf)`) сохраняем — видно, СКОЛЬКО полей было.
UF_FIELD_MAX = 512

# ═════════════════════════════════════════════════════════════════════
# ЧАСТЬ B2. V265 (Wave 3, нога P11): РЕЕСТР СЛОЁВ + УМНЫЙ СКАН.
# Слой = группа таблиц. Активные: `core/params/structure/cad_deep`; `media` — при
# `graph_media=True`; `mesh` — при `scan_mesh=True` (настройка; по умолчанию TRUE —
# живое поведение V247 сохраняется). Точки входа: `write_item` (тесты, `write_folder`),
# `scan_write_file` (`engine.do_scan`), `smart_scan` (умный скан в рабочую копию).
# ═════════════════════════════════════════════════════════════════════
SCAN_LAYERS = {
    "core":      ("snapshots", "items", "item_ver", "health", "history"),
    "params":    ("params",),
    "structure": ("links", "derived", "props", "family", "components", "drawing",
                  "changes"),                 # `changes` — журнал, добавлен в реестр
    "cad_deep":  ("features", "dimensions", "dim_all", "equations", "mass_props",
                  "bodies", "materials", "master_mat", "matrices", "tools",
                  "unknown_fields"),
    "media":     ("media",),
    "mesh":      ("mesh_blobs",),
}

import datetime


def active_layers():
    lay = {"core", "params", "structure", "cad_deep"}
    if bool(cfg("graph_media", True)):
        lay.add("media")
    if bool(cfg("scan_mesh", True)):
        lay.add("mesh")
    return lay


def build_scan_ctx(con, full=False, layers=None, prev=None, now=None):
    """Контекст скан-конвейера: карта БД в RAM (`prev`, по norm_path) + дедуп-множества слоёв.

    🔴 V265 (нога P12): `changed_now=True` по умолчанию — `engine.do_scan` дописывает журнал
    (`_w_structure`), потому что в писатели доходят ТОЛЬКО реально изменённые файлы
    (неизменённые отсекаются раньше, в ветке `skipped`). `smart_scan` переставляет флаг
    на файл сам (неизменённый файл с пустым слоем — это добор, не изменение)."""
    return {"con": con, "full": bool(full), "layers": set(layers or active_layers()),
            "now": now or time.strftime("%Y-%m-%d %H:%M:%S"),
            "prev": prev if prev is not None else load_prev(con),
            "seen_der": set(), "seen_derp": set(), "seen_prop": set(),
            "seen_propp": set(), "seen_models": set(), "seen_links": set(),
            "seen_h": set(), "last_kind": None, "changed_now": True}


def load_prev(con):
    prev = {}
    try:
        for r in con.execute("SELECT path,volume,material,name,designation,rev,author,"
                             "revdate,role,size,mtime,created FROM snapshots"):
            prev[os.path.normcase(r[0])] = r
    except sqlite3.Error as e:
        _LOG.emit("scanner", "ERROR", "load_prev", 0, False, str(e))
    return prev


def _stem3(name):
    try:
        return _CR.stem(name)
    except Exception:                        # noqa: BLE001
        return str(name or "")


def _is_drawing_file(path):
    p = (path or "").lower()
    return ".drw." in p or p.endswith(".drw")


def _is_copy_file(path):
    low = (path or "").lower()
    return ".xpr." in low or low.endswith(".xpr") or ".crc." in low or low.endswith(".crc")


# Тот же список «шаблонных имён», что `engine._NOT_PARENTS` (дом правила — engine).
_NOT_PARENTS = {"NONE", "MM_ASSY", "MM_PART", "SBORKA_MM", "SBORKA_MFG", "MFG_NC",
                "PTC_MASTER_MATERIAL", "PTC_ASSIGNED_MATERIAL", "PTC_MATERIAL_TYPE",
                "PTC_NOTE_TEXT", "PTC_ACTUAL_PAT_MEMBERS", "ISO", "MC", "UNITS",
                "PRO_MP_MASS", "MATERIAL", "NAME"}


def _machine_name():
    import socket
    return (os.environ.get("COMPUTERNAME") or os.environ.get("HOSTNAME")
            or socket.gethostname() or "?").strip() or "?"


_JUNK_MATERIAL = ("PTC_MASTER_MATERIAL", "PTC_ASSIGNED_MATERIAL", "PTC_SYSTEM_MTRL_PROPS",
                  "PTC_MATERIAL_NAME", "PTC_MATERIAL_DESCRIPTION", "PTC_MATERIAL_TYPE",
                  "PTC_MASTER_MATERIAL_NAME", "MM_ASSY", "MM_PART", "NONE")


def _is_junk_material(s):
    u = (s or "").strip().upper()
    return (not u) or u in _JUNK_MATERIAL or u.startswith(("PTC_", "PRO_", "MM_", "NEUT_"))


def write_item(con, path, boxes, ctx=None, layers=None):
    """
    Записать ОДИН разобранный файл в черновик (одна транзакция).

    V265 (Wave 3): запись идёт по РЕЕСТРУ СЛОЁВ `SCAN_LAYERS` (диспетчер
    `write_layers`). `write_item` — точка входа тестов и `write_folder`; полный
    скан (`engine.do_scan`) зовёт `scan_write_file` с контекстом (`build_scan_ctx`).
    Закон прежний: ПИШЕМ ВСЁ, что вернул сканер; перескан ЗАМЕНЯЕТ (чистка перед
    записью — V160.4), ничего не отбрасывать.
    """
    if not boxes:
        return 0
    ctx = ctx or build_scan_ctx(con, full=bool(cfg("full", False)))
    n = 0
    for name in ("core", "params", "structure", "cad_deep", "media", "mesh"):
        if name in (layers or ctx["layers"]):
            n += _LAYER_WRITE[name](con, path, boxes, ctx)
    return n


def _w_core(con, path, boxes, ctx):
    """core-слой (V265): items · item_ver · snapshots · health · history."""
    if not boxes:
        return 0
    pp = path_parts(path)
    # 🔴 V193: ЕДИНЫЙ КАНОН имени модели (UPPER) — иначе `snapshots.model` (строчные) не сходится
    # с `params.model`/`links.child` (прописные) и связи/спецификация «висят».
    m = _CR.canon_model(pp["model"]) or str(pp["model"] or "").strip()
    n = 0
    # 🔴 V225: ПАКЕТНАЯ ВСТАВКА — буфер строк на таблицу, затем executemany (P1)
    buf = {}
    def put(table, sql, row):
        nonlocal n
        buf.setdefault(table, [sql, []])[1].append(row)
        n += 1
    _del_err = 0                              # V225: молчаливый `except: pass` — больше нет
    _failed = []

    # 🔴🔴 V160.4 (ВЛАДЕЛЕЦ: «база раздулась до 48 ГБ, жесткий умрёт»): ОЧИСТКА ПЕРЕД ЗАПИСЬЮ.
    # ЗАМЕР: в раздутой базе `unknown_fields` = 21.5 млн строк (норма 2 419 — ×8917),
    # `matrices` = 1 365 280 (норма 149), `snapshots` = 1 050 015 (норма 47 394 — ×22).
    # ПРИЧИНА: эти таблицы писались ТОЛЬКО `INSERT` — при каждом перескане строки добавлялись
    # ЗАНОВО, старые не удалялись (в `plm_scanner.py` не было НИ ОДНОГО `DELETE FROM`).
    # В `engine.do_scan` очистка есть (`params`, `history`), а здесь — НЕ БЫЛО.
    # ТЕПЕРЬ: перед записью файла чистим ВСЕ его строки во всех таблицах «по пути» — тогда
    # перескан ЗАМЕНЯЕТ данные, а не НАКАПЛИВАЕТ. База не растёт (проверено замером).
    for _tb in ("snapshots", "health", "history"):   # V265: чистка только core-таблиц
        try:
            con.execute("DELETE FROM [%s] WHERE path=?" % _tb, (path,))
        except Exception:
            _del_err += 1                   # таблицы может не быть в старой схеме — считаем
            _failed.append(_tb)
    if _del_err:
        print("  ОШИБКА DELETE (%d): %s | %s" % (_del_err, ",".join(_failed),
                                                  os.path.basename(path)))

    # V265: тела/материалы/мастер/инструменты/размеры-номиналы/матрицы/«не изучено»
    # пишутся в cad_deep (`_w_cad_deep`); params — в `_w_params`; links/drawing/components
    # — в structure (`_w_structure`); media — в `_w_media`; mesh — в `_w_mesh`.

    # --- ИЗДЕЛИЕ (уникальность: «модель в папке») ---
    con.execute("INSERT OR IGNORE INTO items(item_key,model,folder,n_files,n_versions,exts,last_mtime) "
                "VALUES (?,?,?,0,0,'',0)", (pp["item_key"], m, pp["folder"]))
    # СЧИТАЕМ: файлов · УНИКАЛЬНЫХ расширений · УНИКАЛЬНЫХ версий
    con.execute("UPDATE items SET n_files = (SELECT COUNT(*) FROM snapshots WHERE item_key=?) WHERE item_key=?", (pp["item_key"], pp["item_key"]))
    # exts: без дублей (проверяем, есть ли уже)
    row = con.execute("SELECT exts FROM items WHERE item_key=?", (pp["item_key"],)).fetchone()
    cur_exts = (row[0] or "") if row else ""
    if ("," + pp["ext"] + ",") not in ("," + cur_exts):
        con.execute("UPDATE items SET exts=exts||?||',' WHERE item_key=?",
                    (pp["ext"], pp["item_key"]))
    # версии: считаем уникальные (таблица item_ver)
    if pp["version"] is not None:
        con.execute("INSERT OR IGNORE INTO item_ver(item_key,version,ext) VALUES (?,?,?)",
                    (pp["item_key"], pp["version"], pp["ext"]))
        nv = con.execute("SELECT COUNT(DISTINCT version) FROM item_ver WHERE item_key=?",
                         (pp["item_key"],)).fetchone()[0]
        con.execute("UPDATE items SET n_versions=? WHERE item_key=?", (nv, pp["item_key"]))
        con.execute("UPDATE items SET n_files = (SELECT COUNT(*) FROM item_ver WHERE item_key=?) WHERE item_key=?",
                    (pp["item_key"], pp["item_key"]))
    n += 1

    # --- ПАСПОРТ (snapshots) ---
    # 🔴 V160: `write_item` пишет снапшот САМ, потому что вызывается АВТОНОМНО
    # (аудит/пробы/`write_folder`) БЕЗ `do_scan`. Раньше писали оба → двойная работа;
    # теперь `do_scan` НЕ пишет снапшот (делает это `write_item`) — одно место.
    snap = boxes.get("snapshots") or {}
    if snap:
        _st = None
        try:
            _st = os.stat(path)
        except OSError:
            pass
        put("snapshots",
            "INSERT OR REPLACE INTO snapshots "
            "(path,model,folder,size,mtime,volume,material,name,designation,rev,"
            "author,revdate,role,seen,hist,creo,created,file_name,file_ext,file_version) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (path, snap.get("model") or m, pp["folder"],
             snap.get("size") or (_st.st_size if _st else 0),
             snap.get("mtime") or (_st.st_mtime if _st else 0),
             snap.get("volume"), snap.get("material"), snap.get("name"),
             snap.get("designation"), snap.get("rev"), snap.get("author"),
             snap.get("revdate"), snap.get("role"), snap.get("seen"),
             snap.get("hist") or 0, snap.get("creo") or "",
             snap.get("created") or (_st.st_ctime if _st else 0),
             pp["file_name"], pp["ext"], pp["version"]))

    # V265: тела/материалы/мастер-материал/инструменты/номиналы/«не изучено» —
    # пишет слой `cad_deep` (writer `_w_cad_deep`); `params` — writer `_w_params`.

    # V265: links (plm_tree/mentions/asm_comp/dwg/mfg/family) · components · drawing —
    # пишет слой `structure` (writer `_w_structure`).

    # --- ЗДОРОВЬЕ ---
    h = boxes.get("health") or {}
    if h:
        con.execute("INSERT OR REPLACE INTO health(path,model,regen,reg_status,inactive,regen_state) "
                    "VALUES (?,?,?,?,?,?)",
                    (path, m, h.get("regen"), h.get("reg_status"),
                     int(h.get("inactive") or 0), h.get("state") or ""))
        n += 1

    # V265: media — слой `media` (`_w_media`); mesh — слой `mesh` (`_w_mesh`).

    # 🔴 V126/V265: ИСТОРИЯ — core-слой, перенесена из `engine.do_scan`.
    # Дедуп (ts,user,rev) —law V154 (04.11.2026): одна строка на (ts,user,rev), дубли режем.
    raw = boxes.get("_raw")
    if raw:
        seen_h = ctx["seen_h"]
        hist = []
        try:
            for _pos, _who, _dt in (_CR.user_time(raw) or []):
                hist.append((_dt.strftime("%d.%m.%Y %H:%M:%S") if _dt else "",
                             _who or "USER", "", "", "", ""))
            _lh = _CR.last_hist(raw) or ("", "", "")
            if _lh[0] or _lh[1] or _lh[2]:
                hist.append((_lh[2] or "", _lh[1] or "USER", "", "", _lh[0] or "", ""))
        except Exception:                    # noqa: BLE001
            hist = []
        rows = []
        _nkey = os.path.normcase(path)
        for _ts, _usr, _comp, _creo, _rev, _act in hist:
            _key = (_nkey, _ts, _usr, _rev)
            if _key in seen_h:
                continue
            seen_h.add(_key)
            try:
                _ts_int = int(datetime.datetime.strptime(
                    _ts, "%d.%m.%Y %H:%M:%S")
                    .replace(tzinfo=datetime.timezone.utc).timestamp()) if _ts else None
            except Exception:                # noqa: BLE001
                _ts_int = None
            rows.append((path, m, _ts, _usr, _comp, _creo, _rev, _act, _ts_int))
        if rows:
            con.executemany("INSERT INTO history (path,model,ts,user,computer,creo,rev,"
                            "action,ts_int) VALUES (?,?,?,?,?,?,?,?,?)", rows)
            n += len(rows)


    # 🔴 V225: пакетная запись — одна executemany на таблицу (commit не чаще, чем был)
    for _tb, (_sql, _rows) in buf.items():
        if _rows:
            con.executemany(_sql, _rows)

    return n


def _clean_w(con, tables, val, fname, key="path"):
    """V265: очистка таблиц слоя перед записью (закон V160.4 — перескан ЗАМЕНЯЕТ,
    а не НАКАПЛИВАЕТ; молчаливый `except: pass` — больше нет)."""
    err = 0
    failed = []
    for _tb in tables:
        try:
            con.execute("DELETE FROM [%s] WHERE %s=?" % (_tb, key), (val,))
        except Exception:                    # noqa: BLE001
            err += 1
            failed.append(_tb)
    if err:
        print("  ОШИБКА DELETE (%d): %s | %s" % (err, ",".join(failed), fname))
    return err


def _w_params(con, path, boxes, ctx):
    """params-слой (V265): ВСЕ параметры без отсева (закон V160.3).

    🔴 Нога P12 (V265): это ЕДИНЫЙ писатель `params` — дублирующий блок был вычищен
    из `engine.do_scan`. Закон 04.11.2026 (объём базы в 1.5 раза) живёт здесь:
    пустые имена — ОДНОЙ строкой-списком `__EMPTY__`, а не 18 отдельными строками."""
    pp = path_parts(path)
    m = _CR.canon_model(pp["model"]) or str(pp["model"] or "").strip()
    _clean_w(con, ("params",), path, os.path.basename(path))
    rows = []
    empty = []
    for _pn, _pv in boxes.get("params") or []:
        if _pv and _pv != "~пусто" and not any(ord(ch) < 32 for ch in str(_pv)):
            rows.append((path, m, _pn, "str", str(_pv)))
        else:
            empty.append(_pn)
    if rows:
        con.executemany("INSERT INTO params(path,model,name,type,value) VALUES (?,?,?,?,?)",
                        rows)
    if empty:
        con.execute("INSERT INTO params(path,model,name,type,value) VALUES (?,?,?,?,?)",
                    (path, m, "__EMPTY__", "list", ",".join(sorted(empty))))
    return len(rows) + (1 if empty else 0)


def _w_cad_deep(con, path, boxes, ctx):
    """cad_deep (V265): bodies · materials · master_mat · tools · dim_all · matrices ·
    unknown_fields + ЧЕТЫРЕ таблицы из ящиков: features · dimensions · equations ·
    mass_props (§171–§175; раньше писались только пустые чистки — TЗ Wave 3, п.1)."""
    import json as _json
    pp = path_parts(path)
    m = _CR.canon_model(pp["model"]) or str(pp["model"] or "").strip()
    fname = os.path.basename(path)
    _clean_w(con, ("bodies", "materials", "master_mat", "tools", "dim_all", "matrices",
                    "unknown_fields", "features", "dimensions", "equations", "mass_props"),
             path, fname)
    buf = {}
    def put(t, sql, row):
        buf.setdefault(t, [sql, []])[1].append(row)
    # ⚠️ ЗАМЕР V160.3: `gen_mass_prop_data` бывает БЕЗ данных — пишем только С ДАННЫМИ.
    for t in boxes.get("bodies") or []:
        if t.get("volume") is None and t.get("mass") is None:
            continue
        put("bodies", "INSERT INTO bodies(path,model,folder,version,body_id,seq,volume,"
                      "density,surfarea,mass) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (path, m, pp["folder"], pp["version"], t.get("body_id"), t.get("seq"),
             t.get("volume"), t.get("density"), t.get("surfarea"), t.get("mass")))
    mm = boxes.get("master_mat") or {}
    for mat in mm.get("materials") or []:
        put("materials", "INSERT INTO materials(path,model,name,description,n_props,system) "
                         "VALUES (?,?,?,?,?,?)",
            (path, m, mat.get("name"), mat.get("description"), mat.get("n_props"), 0))
    for mat in boxes.get("materials") or []:
        put("materials", "INSERT INTO materials(path,model,name,description,n_props,system) "
                         "VALUES (?,?,?,?,?,?)",
            (path, m, mat.get("name"), mat.get("description"),
             mat.get("n_props"), 1 if mat.get("system") else 0))
    con.execute("INSERT OR REPLACE INTO master_mat"
                "(path,model,current_material,master_name,reported_name,has_master) "
                "VALUES (?,?,?,?,?,?)",
                (path, m, mm.get("current_material"), mm.get("master_name"),
                 mm.get("reported_name"), 1 if mm.get("has_master") else 0))
    n = 1
    for t in boxes.get("tools") or []:
        put("tools", "INSERT INTO tools(path,model,tool_id,n_params,assem) VALUES (?,?,?,?,?)",
            (path, m, t.get("tool_id"), t.get("n_params"), t.get("assem")))
    for d in boxes.get("dimensions") or []:
        for i, nom in enumerate(d.get("nominals_all") or []):
            put("dim_all", "INSERT INTO dim_all(path,model,feat_id,nominal,idx) VALUES (?,?,?,?,?)",
                (path, m, d.get("feat_id"), nom, i))
    # ★ Wave 3, п.1 ТЗ: запись в 4 таблицы из ящиков (парами path,model,k,v).
    for f in boxes.get("features") or []:
        put("features", "INSERT INTO features(path,model,feat_id,defs,typenum,typename,"
                        "symbol_key,parent_id,seq) VALUES (?,?,?,?,?,?,?,?,?)",
            (path, m, f.get("feat_id"), f.get("defs"), f.get("typenum"), f.get("typename"),
             f.get("symbol_key"), f.get("parent_id"), f.get("seq")))
    for d in boxes.get("dimensions") or []:
        put("dimensions", "INSERT INTO dimensions(path,model,feat_id,dim_type,nominal,"
                          "tol_class,tol_type,bound,dim_name) VALUES (?,?,?,?,?,?,?,?,?)",
            (path, m, d.get("feat_id"), d.get("dim_type"), d.get("nominal"), d.get("tol_class"),
             d.get("tol_type"), d.get("bound"), d.get("dim_name")))
    for e in boxes.get("equations") or []:
        put("equations", "INSERT INTO equations(path,model,kind,name,expression,old_val,"
                         "new_val,feat_id) VALUES (?,?,?,?,?,?,?,?)",
            (path, m, e.get("kind"), e.get("name"), e.get("expression"), e.get("old_val"),
             e.get("new_val"), e.get("feat_id")))
    mp = boxes.get("mass_props") or {}
    for k, v in mp.items():
        try:
            put("mass_props", "INSERT INTO mass_props(path,model,name,value) VALUES (?,?,?,?)",
                (path, m, str(k), float(v)))
        except (TypeError, ValueError):        # noqa: BLE001 — REAL только для чисел
            continue
    # «НЕ ИЗУЧЕНО» — одна строка на файл (V160/V188: закон «в файлах мусора НЕТ»)
    _uf = boxes.get("unknown_fields") or {}
    if _uf:
        try:
            _payload = _json.dumps(_uf, ensure_ascii=False, sort_keys=True)
        except Exception:
            _payload = ""
        if len(_payload) > UF_FIELD_MAX:
            _payload = _payload[:UF_FIELD_MAX] + "…(обрезано V188)"
        con.execute("INSERT INTO unknown_fields(path,model,name,count) VALUES (?,?,?,?)",
                    (path, _payload, "__ALL__", len(_uf)))
        n += 1
    for mx in boxes.get("matrices") or []:
        put("matrices", "INSERT INTO matrices(path,model,field,dims,vals) VALUES (?,?,?,?,?)",
            (path, m, mx.get("field"), _json.dumps(mx.get("dims")),
             _json.dumps(mx.get("values"))))
    for _tb, (_sql, _rws) in buf.items():
        if _rws:
            con.executemany(_sql, _rws)
        n += len(_rws)
    return n


def ensure_regen_status(path, model, con=None, db=None):
    """V248 (слово владельца): ДОЧИТЫВАНИЕ статуса регенерации для открытой карточки/аудита.

    Если в `health` уже есть канон — вернуть его. Если строки нет (или `regen_state` пуст) —
    прочитать файл ОДНИМ проходом, вычислить канон и пополнить СВОЮ таблицу `health`
    (пишет только сканер, §2 PLM-закона). Возвращает clean / dirty / archive_797;
    '' — если файл недоступен (шара offline) и в базе ничего нет.
    """
    state = ""
    raw_status = ""
    if con is not None:
        try:
            r = con.execute("SELECT regen_state, reg_status FROM health WHERE path = ?",
                            (path,)).fetchone()
            if r:
                state = str(r[0] or "")
                raw_status = str(r[1] or "")
        except sqlite3.Error as exc:                  # plm-5: тихий пропуск → журнал
            _LOG.emit("scanner", "WARN", "ensure_regen_health_read", 0, False, str(exc))
    if state:
        return state
    if raw_status.isdigit():                      # строка есть, канона нет → выводим из байта
        state = regen_state(int(raw_status))
    else:
        try:
            raw = read_file(path)
        except Exception:
            return state
        if raw is None:                          # файл недоступен (шара offline) — не дочитываем
            return state
        byte = _regstate_key(raw)
        state = regen_state(byte)
        if byte is not None:
            raw_status = str(byte)
    if con is not None:
        try:
            m = model or model_of(path)
            row = (path, m,
                   "ok" if state == REGEN_CLEAN else
                   ("требует регенерации" if state == REGEN_DIRTY else ""),
                   raw_status, 0, state)
            try:
                con.execute(
                    "INSERT OR REPLACE INTO health(path,model,regen,reg_status,inactive,regen_state) "
                    "VALUES (?,?,?,?,?,?)", row)
                con.commit()
            except sqlite3.OperationalError:          # соединение `ro` → пишем через нормальный connect
                _e = _engine()                     # Z-3B: движок по пути файла, не по имени
                wc = _e.connect(db=db)
                try:
                    wc.execute(
                        "INSERT OR REPLACE INTO health(path,model,regen,reg_status,inactive,regen_state) "
                        "VALUES (?,?,?,?,?,?)", row)
                    wc.commit()
                finally:
                    wc.close()
        except sqlite3.Error as exc:                  # plm-5: тихий пропуск → журнал
            _LOG.emit("scanner", "ERROR", "ensure_regen_health_write", 0, False, str(exc))
    return state


def _w_structure(con, path, boxes, ctx):
    """structure-слой (V265, TЗ Wave 3, п.2): changes · derived · props · family ·
    components · drawing · links (plm_tree/mentions/asm_comp/dwg/mfg/family-связи).
    Перенесено из `engine.do_scan` (законы V137/V139/V154/V160.4/V160.6/V188/V193/V196 —
    там же); сравнение с картой БД в RAM (`ctx.prev`, norm_path); при `full=True`
    в `changes` НЕ пишем."""
    import json as _json
    pp = path_parts(path)
    s = _CR.canon_model(pp["model"]) or str(pp["model"] or "").strip()
    fname = os.path.basename(path)
    raw = boxes.get("_raw")
    lk = boxes.get("links") or {}
    mm = boxes.get("master_mat") or {}
    snap = boxes.get("snapshots") or {}
    # объём — сумма по телам; материал — мусор-имена схемы ОТБРАСЫВАЕМ (сверка 03.11.2026)
    vol = 0.0
    for b in boxes.get("bodies") or []:
        v = b.get("volume")
        if v:
            vol += float(v)
    material = ""
    for cand in (mm.get("current_material"), mm.get("master_name"), mm.get("reported_name")):
        if not _is_junk_material(cand):
            material = cand.strip()
            break
    if not material:
        for cm in (mm.get("materials") or []):
            nm = (cm.get("name") or "").strip()
            if not cm.get("system") and not _is_junk_material(nm):
                material = nm
                break
    try:
        role = _CR.role(raw, frozenset(), fname) if raw else ""
    except Exception:                        # noqa: BLE001
        role = ""
    try:
        h = _CR.last_hist(raw) or ("", "", "")
    except Exception:                        # noqa: BLE001
        h = ("", "", "")
    n = 0
    # ── CHANGES (журнал): сравнение с prev из БД; при full=True НЕ пишем (V160.6) ──
    old = ctx["prev"].get(os.path.normcase(path))
    kind = "new" if old is None else "mod"
    ctx["last_kind"] = kind
    if not ctx["full"] and ctx.get("changed_now"):
        who_rec = (h[1] or "").strip()
        if not who_rec or who_rec.upper() in ("USER", "ADMIN", "?"):
            who_rec = _machine_name()        # V110: имя машины, сделавшей запись
        rev = h[0] or snap.get("rev") or ""
        if old:
            diffs = []
            if abs(float(old[1] or 0) - vol) >= 0.5:
                diffs.append("объём %d→%d" % (old[1] or 0, vol))
            for _kn, _nv, _ix in (("material", material, 2), ("name", snap.get("name") or "", 3),
                                  ("designation", snap.get("designation") or "", 4),
                                  ("rev", rev, 5), ("author", h[1] or snap.get("user") or "", 6),
                                  ("revdate", h[2] or snap.get("ts") or "", 7), ("role", role, 8)):
                a, b2 = old[_ix] or "", _nv
                if str(a) != str(b2):
                    diffs.append("%s: %s→%s" % (_kn, a or "-", b2 or "-"))
            if diffs:
                con.execute("INSERT INTO changes (item,rev,kind,descr,who,ts) VALUES (?,?,?,?,?,?)",
                            (path, rev, "modify", "; ".join(diffs), who_rec, ctx["now"]))
                n += 1
        else:
            con.execute("INSERT INTO changes (item,rev,kind,descr,who,ts) VALUES (?,?,?,?,?,?)",
                        (path, rev, "new", "первая запись паспорта", who_rec, ctx["now"]))
            n += 1
    # ── DERIVED: ВСЕ родители наследования (MERGE_BASE_PART + ref_part_tab) + копия ──
    dall = [(d, "наследование") for d in (lk.get("derived") or [])]
    if dall or lk.get("copy_from"):
        if s not in ctx["seen_der"]:
            con.execute("DELETE FROM derived WHERE child=? AND source='plm_tree'", (s,))
            ctx["seen_der"].add(s)
        rr = []
        for b2, k2 in list(dall) + [(lk.get("copy_from") or "", "копия")]:
            if not b2:
                continue
            bb = _stem3(b2)
            if bb.lower() == s.lower():
                continue                     # «скопирована от себя» — не связь (V188)
            dk = (s, bb, k2)
            if dk not in ctx["seen_derp"]:
                ctx["seen_derp"].add(dk)
                rr.append((s, bb, k2, "plm_tree"))
        if rr:
            con.executemany("INSERT INTO derived (child,base,kind,source) VALUES (?,?,?,?)", rr)
            n += len(rr)
    # ── PROPS: наследование свойства (V139: граф по каналу prop НЕ строим) ──
    props_all = boxes.get("props") or boxes.get("props_all") or []
    if props_all:
        if s not in ctx["seen_prop"]:
            con.execute("DELETE FROM props WHERE child=? AND source='plm_tree'", (s,))
            ctx["seen_prop"].add(s)
        rr = []
        for pname2, pval in props_all:
            if not pname2 or pname2.upper() == s.upper():
                continue
            pk = (s, pname2, pval)
            if pk not in ctx["seen_propp"]:
                ctx["seen_propp"].add(pk)
                rr.append((s, pname2, pval, "plm_tree"))
        if rr:
            con.executemany("INSERT INTO props (child,prop,value,source) VALUES (?,?,?,?)", rr)
            n += len(rr)
    # ── LINKS (V160.4/V188/V193/V196) ──
    if s not in ctx["seen_models"]:
        con.execute("DELETE FROM links WHERE parent=? AND source='plm_tree'", (s,))
        con.execute("DELETE FROM links WHERE parent=? AND source='mentions'", (s,))
        ctx["seen_models"].add(s)
    refs = {}
    for c in (lk.get("components") or []):
        refs[c.get("name")] = c.get("count", 1)
    for nm in (lk.get("model_names") or []) + (lk.get("ref_models") or []):
        nm = (nm or "").strip()
        if nm and nm not in refs:
            refs[nm] = 1
    is_asm = ".asm" in path.lower()
    rows = []
    if is_asm:
        for child, qty in refs.items():
            cc = _CR.canon_model(child)
            if not cc or cc == s or (s, cc) in ctx["seen_links"]:
                continue
            ctx["seen_links"].add((s, cc))
            rows.append((s, cc, qty, "plm_tree", "состав"))
    elif bool(cfg("write_mentions", True)):
        for child, qty in refs.items():
            if str(child).upper() in _NOT_PARENTS:
                continue                     # шаблоны в mentions НЕ пишем (28.10.2026)
            cc = _CR.canon_model(child)
            if not cc or cc == s or (s, cc) in ctx["seen_links"]:
                continue
            ctx["seen_links"].add((s, cc))
            rows.append((s, cc, qty, "mentions", "упоминание"))
    for c in (lk.get("components") or []):
        cc = _CR.canon_model(c.get("name") or "")
        if not cc or cc == s or (s, cc) in ctx["seen_links"]:
            continue
        ctx["seen_links"].add((s, cc))
        rows.append((s, cc, int(c.get("count") or 1), "asm_comp", "состав"))
    _dwg = [x for x in (lk.get("model_names") or []) if x]
    _mfg = [x for x in (lk.get("ref_models") or []) if x]
    if _dwg or _mfg:
        con.execute("DELETE FROM links WHERE parent=? AND source IN ('dwg','mfg')", (s,))
        for _ch in _dwg:
            cc = _CR.canon_model(_ch)
            if cc and cc != s and (s, cc) not in ctx["seen_links"]:
                ctx["seen_links"].add((s, cc))
                rows.append((s, cc, 1, "dwg", "чертёж"))
        for _ch in _mfg:
            cc = _CR.canon_model(_ch)
            if cc and cc != s and (s, cc) not in ctx["seen_links"]:
                ctx["seen_links"].add((s, cc))
                rows.append((s, cc, 1, "mfg", "мануфактуринг"))
    # V135: чертёж старых баз — asm_comp у чертежа быть не должно
    if _is_drawing_file(path):
        con.execute("DELETE FROM links WHERE parent=? AND source IN ('asm_comp','plm_tree')", (s,))
    if rows:
        con.executemany("INSERT INTO links (parent,child,qty,source,kind) VALUES (?,?,?,?,?)",
                        rows)
        n += len(rows)
    # ── COMPONENTS · DRAWING (по path) ──
    _clean_w(con, ("components", "drawing"), path, fname)
    for c in (lk.get("components") or []):
        con.execute("INSERT INTO components(path,model,comp,count,kind) VALUES (?,?,?,?,?)",
                    (path, s, c.get("name"), c.get("count"), "model_ref"))
        n += 1
    dr = boxes.get("drawing") or {}
    if dr and pp["ext"] == "drw":            # ТОЛЬКО для чертежей!
        con.execute("INSERT OR REPLACE INTO drawing"
                    "(path,model,source_models,states,uniq_name,sheet_size) "
                    "VALUES (?,?,?,?,?,?)",
                    (path, s, _json.dumps(dr.get("source_models")),
                     _json.dumps(dr.get("states")), dr.get("uniq_name"),
                     dr.get("sheet_size")))
        n += 1
    # ── FAMILY (V125/V127/V135) + связи family→links ──
    fam = boxes.get("family") or []
    con.execute("DELETE FROM family WHERE generic=?", (s,))
    if _is_drawing_file(path):
        con.execute("DELETE FROM links WHERE parent=? AND source='family'", (s,))
        fam = []
    _seen_fam = set()
    fam_rows = []
    for _item in fam:
        if isinstance(_item, (tuple, list)):
            _inst, _par = _item[0], (_item[1] if len(_item) > 1 else s)
        else:
            _inst, _par = _item, s
        _inst_s = _stem3(_inst) or _inst
        _fk = ((_par or s or "").upper(), (str(_inst_s) or "").upper())
        if _fk in _seen_fam:
            continue
        _seen_fam.add(_fk)
        fam_rows.append((_par or s, _inst_s, "", "plm_tree"))
    if fam_rows:
        con.executemany("INSERT INTO family (generic,instance,params,source) VALUES (?,?,?,?)",
                        fam_rows)
        n += len(fam_rows)
        con.execute("DELETE FROM links WHERE parent=? AND source='family'", (s,))
        for _fk in _seen_fam:
            _inst = _fk[1]
            if _is_copy_file(str(_inst)) or _is_copy_file(path) or str(_inst).upper() in _NOT_PARENTS:
                continue
            con.execute("INSERT INTO links (parent,child,qty,source,kind) VALUES (?,?,?,?,?)",
                        (s, _inst, 1, "family", "исполнение"))
            n += 1
    return n


def write_folder(folder, limit=100):
    """Прочитать папку сканером → записать в ЧЕРНОВИК."""
    S = sys.modules[__name__]           # ЭТАП 1: раньше был `import scanner_plm` (сам себя)
    con, draft = open_draft()
    try:
        files = []
        for dp, _, fs in os.walk(folder):
            for f in fs:
                if f.lower().endswith((".prt.1", ".asm.1", ".drw.1", ".mfg.1")):
                    files.append(os.path.join(dp, f))
            if len(files) >= limit * 3:
                break
        files = files[:limit]
        t0 = time.perf_counter()
        ok = rows = 0
        for p in files:
            try:
                b = S.scan_item_new(p, S.FEATTYPE)
                rows += write_item(con, p, b)
                ok += 1
            except Exception as ex:
                print("  ОШИБКА:", os.path.basename(p), str(ex)[:80])
        con.commit()                    # П1: одна транзакция на папку
        dt = time.perf_counter() - t0
    finally:
        con.close()
        # 🔴 V265: самоочистка — создал черновик (open_draft), тут и удаляем (+ sidecar -wal/-shm).
        # PLM_KEEP_DRAFT=1 — остаётся; удаление только внутри tmp_dir()/песочницы.
        plm_home.remove_tmp(draft)
    return draft, {"files": ok, "rows": rows, "sec": round(dt, 2)}


# ═══════════════════════════════════════════════════════════════════════════
# ЧАСТЬ C. ДЕМО-ЗАМЕР (только ручной запуск: python plm_scanner.py)
# ═══════════════════════════════════════════════════════════════════════════
def _w_media(con, path, boxes, ctx):
    """media-слой (V225): только байты, уже прочитанные сканером (§96.1)."""
    pp = path_parts(path)
    m = _CR.canon_model(pp["model"]) or str(pp["model"] or "").strip()
    _clean_w(con, ("media",), path, os.path.basename(path))
    rows = []
    for rec in boxes.get("media") or []:
        bts = rec.get("bytes") or b""
        if not bts:
            continue
        rows.append((path, m, rec.get("fmt"), bts, len(bts),
                     hashlib.sha256(bts).hexdigest(),
                     time.strftime("%Y-%m-%dT%H:%M:%S")))
    if rows:
        con.executemany("INSERT OR IGNORE INTO media(path,model,preview_fmt,preview_blob,"
                        "size,sha,ts) VALUES (?,?,?,?,?,?,?)", rows)
    return len(rows)


def _w_mesh(con, path, boxes, ctx):
    """mesh-слой (V247): автономная 3D-ячейка (sidecar .wrl/.obj/.stl или байтовый
    набросок), свежесть по sha256/mtime источника. Возвращает число записей."""
    pp = path_parts(path)
    m = _CR.canon_model(pp["model"]) or str(pp["model"] or "").strip()
    try:
        import mesh_builder as _MB
        row, _fresh = _MB.store_scan_mesh(con, path, m, commit=False)
        return 1 if row else 0
    except Exception as e:                        # noqa: BLE001
        print("  ОШИБКА mesh_blobs: %s | %s" % (e, os.path.basename(path)))
        return 0


_LAYER_WRITE = {"core": _w_core, "params": _w_params, "structure": _w_structure,
                "cad_deep": _w_cad_deep, "media": _w_media, "mesh": _w_mesh}


def scan_write_file(con, path, boxes, ctx):
    """Полный скан-файл через диспетчер слоёв; возвращает kind ('new'/'mod') для
    счётчиков `engine.do_scan` (`ctx.last_kind`)."""
    write_item(con, path, boxes, ctx)
    return ctx["last_kind"]


# Те же модельные расширения, что у `path_parts` (один факт — один дом, ссылка там).
# 🔴 V265 (песочный тест V265 поймал): `path_parts` возвращает `ext` БЕЗ точки
# (`ext = e.lstrip(".")`) — поэтому список тоже БЕЗ точек, иначе фильтр пуст.
_MODEL_EXTS = ("prt", "asm", "drw", "mfg", "frm", "lay", "sec", "m_p",
               "tph", "xpr", "crc", "neu", "idx", "stk", "dsn", "mrd", "pdf")


def _under_excl(p, ex):
    pl = (p or "").lower()
    return any(pl == k or pl.startswith(k + "\\") for k in ex)


def smart_scan(folder, db=None, batch=500, full=None, exclude=None, layers=None,
               max_mb=64, keep=False):
    """V265 (Wave 3, п.3 ТЗ): УМНЫЙ СКАН в рабочую копию БД (черновик `open_draft`;
    публикация `_publish` НЕ трогается). Обход — только `os.scandir`/stat, сверка с
    картой БД в RAM (`db_state[norm_path]`): изменённый файл или полный скан — все
    активные слои; неизменённый, но слой пуст в БД — файл читается в RAM и дописывается
    только недостающий слой; для файлов без картинок/мешей — маркер отсутствия в `meta`
    (`nomedia:`/`nomesh:`), чтобы не перечитывать вхолостую. Батч ~`batch` файлов —
    одна транзакция (executemany писателей). `keep=True` — черновик не удалять
    (песочный тест читает результаты); иначе самоочистка `plm_home.remove_tmp`."""
    con, draft = open_draft(db)
    ctx = build_scan_ctx(con, full=bool(cfg("full", False)) if full is None else full,
                         layers=layers)
    db_state = {}
    agg = [0, ""]   # plm-5r2: агрегат локален вызову (был модульный _QUIET_AGG)
    orig = {}                      # 🔴 V265 (тест p5): DELETE по path — нужна ОРИГИНАЛЬНАЯ
    for r in con.execute("SELECT path,size,mtime FROM snapshots"):
        db_state[os.path.normcase(r[0])] = [r[1], r[2]]   # регистр, а normcase-ключ
        orig[os.path.normcase(r[0])] = r[0]
    has_path = {}
    for name, tables in SCAN_LAYERS.items():
        for t in tables:
            try:
                for (p,) in con.execute("SELECT DISTINCT path FROM [%s]" % t):
                    has_path.setdefault(os.path.normcase(p), set()).add(name)
            except sqlite3.Error as exc:              # plm-5: тихий пропуск → журнал
                _LOG.emit("scanner", "WARN", "has_path_table", 0, False, "%s: %s" % (t, exc))
    has_model = {}
    for tbl, col in (("links", "parent"), ("derived", "child"), ("props", "child"),
                     ("family", "generic")):
        try:
            for (v,) in con.execute("SELECT DISTINCT %s FROM %s" % (col, tbl)):
                has_model.setdefault(str(v or "").upper(), set()).add("structure")
        except sqlite3.Error as e:
            _LOG.emit("scanner", "ERROR", "has_model", 0, False, str(e))
    markers = {}
    try:
        markers = {r[0]: r[1] for r in con.execute("SELECT k,v FROM meta WHERE k LIKE 'no%'")}
    except sqlite3.Error as exc:                      # plm-5: тихий пропуск → журнал
        _LOG.emit("scanner", "WARN", "markers_meta", 0, False, str(exc))
    ex = [str(x).replace("/", "\\").rstrip("\\").lower() for x in (exclude or []) if str(x).strip()]
    files = []
    stack = [folder]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if e.is_file():
                            if path_parts(e.name)["ext"] in _MODEL_EXTS:
                                files.append(e.path)
                        elif e.is_dir():
                            stack.append(e.path)
                    except OSError:
                        continue
        except OSError:
            continue
    stats = {"files": len(files), "seen": 0, "changed": 0, "topup": 0,
             "skipped": 0, "gone": 0, "batches": 0, "rows": 0}
    seen = set()
    batch_n = 0
    for p in files:
        if ex and _under_excl(p, ex):
            continue
        lp = os.path.normcase(p)
        seen.add(lp)
        try:
            st = os.stat(p)
        except OSError:
            continue
        rec = db_state.get(lp)
        changed = (rec is None or ctx["full"]
                   or int(rec[0] or 0) != st.st_size
                   or abs(float(rec[1] or 0) - st.st_mtime) >= 1e-3)   # допуск V217-E
        miss = set()
        if not changed:
            h = has_path.get(lp, set())
            ms = str(model_of(p) or "").upper()
            for lay in ctx["layers"]:
                if lay == "structure":
                    if "structure" not in h and "structure" not in has_model.get(ms, set()):
                        miss.add(lay)
                elif lay not in h:
                    miss.add(lay)
            if "media" in miss and markers.get("nomedia:" + lp):
                miss.discard("media")          # маркер: картинок нет — не перечитывать
            if "mesh" in miss and markers.get("nomesh:" + lp):
                miss.discard("mesh")
            if not miss:
                stats["skipped"] += 1
                continue
        try:
            boxes = scan_item_new(p, FEATTYPE)
        except Exception:                      # noqa: BLE001
            continue
        if not boxes:
            continue
        lay_set = ctx["layers"] if changed else miss
        ctx["changed_now"] = bool(changed)      # V265: changes пишет только реально изменённый файл
        if changed:
            stats["changed"] += 1
        else:
            stats["topup"] += 1
        for lay in lay_set:
            r = _LAYER_WRITE[lay](con, p, boxes, ctx)
            stats["rows"] += r
            if lay == "media" and not r:
                markers["nomedia:" + lp] = "1"
                con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", ("nomedia:" + lp, "1"))
            if lay == "mesh" and not r:
                markers["nomesh:" + lp] = "1"
                con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", ("nomesh:" + lp, "1"))
            if lay == "structure":
                has_model.setdefault(str(model_of(p) or "").upper(), set()).add("structure")
            has_path.setdefault(lp, set()).add(lay)
        if changed:
            db_state[lp] = [st.st_size, st.st_mtime]
        stats["seen"] += 1
        batch_n += 1
        if batch_n >= batch:                   # батч — одна транзакция
            con.commit()
            stats["batches"] += 1
            batch_n = 0
    if batch_n:
        con.commit()
        stats["batches"] += 1
    # чистка пропавших — только по корню скана (чужую часть базы не трогаем, V176)
    _root = os.path.abspath(folder).lower()
    for lp in list(db_state):
        if lp in seen or not lp.startswith(_root):
            continue
        try:
            if os.path.isfile(lp):
                continue
        except Exception:                      # noqa: BLE001
            continue
        op = orig.get(lp, lp)                  # DELETE — по ОРИГИНАЛЬНОму path (регистр!)
        for name, tables in SCAN_LAYERS.items():
            for t in tables:
                try:
                    con.execute("DELETE FROM [%s] WHERE path=?" % t, (op,))
                except sqlite3.Error as exc:              # plm-5: тихий пропуск → журнал (агрегат)
                    agg[0] += 1
                    if not agg[1]:
                        agg[1] = "%s: %s" % (op, exc)
        con.execute("DELETE FROM meta WHERE k=?", ("nomedia:" + lp,))
        con.execute("DELETE FROM meta WHERE k=?", ("nomesh:" + lp,))
        stats["gone"] += 1
    con.commit()
    if not keep:
        con.close()
        plm_home.remove_tmp(draft)             # автозачистка черновика (V265) сохранена
    if agg[0]:   # plm-5r2: сводка один раз на return, счётчик локален вызову
        _LOG.emit("scanner", "ERROR", "gone_del_tables_op", 0, False, "%d: %s" % (agg[0], agg[1]))
    return draft, stats


def cleanup_gone(con, ctx, roots=None, exclude=None, seen=None):
    """V265 (перенесено из `engine.do_scan`, V176): чистка исключённых папок и
    пропавших файлов. Только по корням скана. Возвращает (purged_excl, gone)."""
    purged_excl = 0
    agg = [0, ""]   # plm-5r2: агрегат локален вызову (был модульный _QUIET_AGG)
    ex = [str(x).replace("/", "\\").rstrip("\\").lower() for x in (exclude or []) if str(x).strip()]
    if ex:
        try:
            dead = [p for (p,) in con.execute("SELECT path FROM snapshots")
                    if _under_excl(p, ex)]
            if dead:
                dead_stems = {_stem3(os.path.basename(p)) for p in dead}
                for p in dead:
                    con.execute("DELETE FROM snapshots WHERE path=?", (p,))
                live = {mm2 for (mm2,) in con.execute("SELECT DISTINCT model FROM snapshots")}
                gone_stems = [ss for ss in dead_stems if ss not in live]
                if gone_stems:
                    q = ",".join(["?"] * len(gone_stems))
                    con.execute("DELETE FROM links WHERE parent IN (%s) OR child IN (%s)"
                                % (q, q), tuple(gone_stems) * 2)
                    con.execute("DELETE FROM derived WHERE child IN (%s) OR base IN (%s)"
                                % (q, q), tuple(gone_stems) * 2)
                purged_excl = len(dead)
        except Exception as e:                 # noqa: BLE001
            _LOG.emit("scanner", "ERROR", "cleanup_gone_excl", 0, False, str(e))
    gone = 0
    if seen is not None and not ctx["full"]:
        try:
            roots_norm = [os.path.normcase(os.path.abspath(r)) for r in (roots or [])]
            found = {os.path.normcase(x) for x in seen}
            dead = []
            for row in ctx["prev"].values():
                p = row[0]                     # 🔴 V265: ОРИГИНАЛЬНЫЙ path из строки
                pl = os.path.normcase(p)
                if pl in found:
                    continue
                if not any(pl.startswith(r + os.sep) or pl == r for r in roots_norm):
                    continue
                try:
                    exists = os.path.isfile(p)
                except Exception:              # noqa: BLE001
                    exists = True              # не смогли проверить — НЕ трогаем
                if not exists:
                    dead.append(p)
            for p in dead:
                for name, tables in SCAN_LAYERS.items():
                    for t in tables:
                        try:
                            con.execute("DELETE FROM [%s] WHERE path=?" % t, (p,))
                        except sqlite3.Error as exc:              # plm-5: тихий пропуск → журнал (агрегат)
                            agg[0] += 1
                            if not agg[1]:
                                agg[1] = "%s: %s" % (p, exc)
                gone += 1
        except Exception as e:                 # noqa: BLE001
            _LOG.emit("scanner", "ERROR", "cleanup_gone_dead", 0, False, str(e))
    if agg[0]:   # plm-5r2: сводка один раз на return, счётчик локален вызову
        _LOG.emit("scanner", "ERROR", "gone_del_tables_dead", 0, False, "%d: %s" % (agg[0], agg[1]))
    return purged_excl, gone


if __name__ == "__main__":
    import plm_settings as _ps
    root = sys.argv[1] if len(sys.argv) > 1 else (_ps.scan_roots_of(_ps.load_settings_file()) or [""])[0]
    files = bench(root, 30)
    # показать пример разбора
    if files:
        feat = FEATTYPE
        b = scan_item_new(files[0], feat)
        print(f"\n=== ПРИМЕР: {os.path.basename(files[0])} ===")
        print(f"  snapshots : {b['snapshots']}")
        print(f"  mass_props: {b['mass_props']}")
        print(f"  features  : {len(b['features'])} · dimensions: {len(b['dimensions'])}"
              f" · equations: {len(b['equations'])} · params: {len(b['params'])}")
        print(f"  health    : {b['health']}")
        print(f"  links     : derived={b['links']['derived']} copy={b['links']['copy_from']!r}")

