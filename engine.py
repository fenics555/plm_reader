# -*- coding: utf-8 -*-
r"""engine.py — РОЛЬ: ЯДРО / ДВИЖОК ПЛМ (БЕЗ сканера после ЭТАПА 1).

ЧИТАЕТ:  базу (db\plm_reader.db) — выборки для окон и графа.
ПИШЕТ:   базу: публикация черновика (`_publish`), обслуживание (purge, meta, бэкапы).
ХРАНИТ:  инфраструктуру: пути, логи, настройки, замки, автообновление, CLI (`main`).
НЕ ДЕЛАЕТ: НЕ читает файлы Creo (это СКАНЕР `plm_scanner.py`); НЕ строит связи
           (CONNECTION BUILDER `plm_build_links.py`); НЕ рисует показ (окна / `plm_graph.py`).
ЗОВУТ ЕГО: окна (`plm_toolwin`, `plm_reader`), граф, запросы, CLI.
АРХИТЕКТУРА (догма §0.0.2): каждый пишет ТОЛЬКО в свои таблицы; схему меняет Database.
Creo не нужен. Своя база лежит РЯДОМ (db\plm_reader.db) — легко перенести на другую машину.
Корень склада ОДИН на все входы (окно, CLI, мета базы): Z:\PTC.

CLI:
  python engine.py scan [--roots П1 П2] [--limit СЕК]
  python engine.py where МОДЕЛЬ        (в каких сборках и сколько раз)
  python engine.py changes [--n 40]    (журнал изменений: кто/когда/что)
"""
import argparse
import datetime
import json
import os
import re
import sqlite3
import struct
import sys
import time
import shutil
import plm_database as _DBm
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)          # сначала СВОЯ папка (вложенный читатель creo_read — переносимость)
import plm_home as _H             # V242: единый хозяин путей проекта
import plm_logger as _LOG         # V242: сквозной журнал по подслоям
BASE_DIR = os.environ.get("PLM_DATA_DIR") or _H.DB_DIR   # рабочая папка базы (можно увести на другой диск)
DB = os.environ.get("PLM_DB") or os.path.join(BASE_DIR, "plm_reader.db")   # данные — в подпапке db\ (её не делим)
# Логи: дома — в общий D:\AI\log, на чужой машине — рядом с инструментом (переносимость)
LOG = os.environ.get("PLM_LOG") or (
    os.path.join(_H.LOG_DIR, "engine.log") if os.path.isdir(r"D:\AI\log") else os.path.join(HERE, "log", "engine.log"))

# Мягкий необязательный мост в home_log: на чужой машине модуля нет — работаем локально.
try:
    _HL_PATH = _H.AGENT_DIR       # V242: дом Агента — не родитель проекта (проект самостоятелен)
    if _HL_PATH not in sys.path:
        sys.path.insert(0, _HL_PATH)
    import home_log as _HLOG  # noqa: E402
except ImportError:
    _HLOG = None
except Exception:  # noqa: BLE001
    _HLOG = None
DEFAULT_ROOTS = []      # единый корень склада берётся из settings.json; безопасный fallback пуст

SETTINGS_FILE = os.environ.get("PLM_SETTINGS") or os.path.join(HERE, "settings", "settings.json")


_SETTINGS_CACHE = None


def _settings_log(msg):
    """V225: печать строки в лог по house-стандарту (`log` движка). При раннем импорте
    (до определения `log`) — печать на экран; молчаливых except больше нет."""
    try:
        (globals().get("log") or print)(msg)
    except Exception:
        print(msg)


def _settings_once(settings=None):
    """V225: ЕДИНЫЙ читатель настроек — делегирует plm_settings.load_settings_file(), кэш.

    Честный возврат: None при неудаче чтения (строка в лог). Молчаливых дефолтов нет."""
    global _SETTINGS_CACHE
    if settings is not None:
        return settings
    if _SETTINGS_CACHE is None:
        try:
            import plm_settings
            _SETTINGS_CACHE = plm_settings.load_settings_file()
        except Exception as e:
            _settings_log("settings: единый читатель не прочитал «%s» (%s)" % (SETTINGS_FILE, e))
            return None
    return _SETTINGS_CACHE


def scan_config(settings=None):
    """Корни и исключения ИЗ НАСТРОЕК окна — чтобы CLI и окно сканировали ОДНО И ТО ЖЕ.

    Возвращает (roots, exclude). Раньше CLI брал только DEFAULT_ROOTS и не знал про
    исключения — из-за чего `check` считал исключённые папки «пропавшими», а `scan`
    затирал в базе meta exclude пустым списком (найдено аудитом 02.10.2026).
    V225: читает через _settings_once; контракт — КОРТЕЖ (tests/test_update_cfg.py)."""
    s = _settings_once(settings)
    if not isinstance(s, dict):
        _settings_log("settings: scan_config — читатель не дал словаря → честные (None, None)")
        return None, None
    roots = [r for r in (s.get("folders") or []) if isinstance(r, str) and r.strip()]
    excl = [e for e in (s.get("exclude") or []) if isinstance(e, str) and e.strip()]
    return (roots or None), (excl or None)


def set_base_dir(path):
    """Увести РАБОЧУЮ папку базы на другой диск (пусто = рядом, `db\\`).

    Меняет всё, что завязано на папку: сама база, замок скана, кэш и бэкапы.
    Звать ДО первого обращения к базе (окно зовёт сразу после чтения настроек)."""
    global BASE_DIR, DB, LOCK_FILE, _EXPLICIT_BASE
    d = (path or "").strip()
    _EXPLICIT_BASE = bool(d)
    BASE_DIR = os.path.abspath(d) if d else os.path.join(HERE, "db")
    DB = os.environ.get("PLM_DB") or os.path.join(BASE_DIR, "plm_reader.db")
    try:                                     # замок всегда РЯДОМ с базой, а не в папке инструмента
        LOCK_FILE = os.path.join(BASE_DIR, "plm.lock")
    except NameError:                        # LOCK_FILE ещё не объявлен — создадим позже
        pass
    os.makedirs(BASE_DIR, exist_ok=True)
    return BASE_DIR


def mirror_dirs(settings=None):
    """Папки-ЗЕРКАЛА базы: список `db_mirror` из настроек (пусто = не дублировать).

    Читает тот же settings\\settings.json, что и окно, — поэтому работает и для CLI."""
    try:
        if settings is None:
            with open(SETTINGS_FILE, encoding="utf-8") as f:
                settings = json.load(f)
    except Exception:
        return []
    out = []
    for p in (settings.get("db_mirror") or []):
        if isinstance(p, str) and p.strip():
            v = os.path.abspath(p.strip())
            if v.lower() not in [x.lower() for x in out] and v.lower() != BASE_DIR.lower():
                out.append(v)
    return out


def mirror_keep():
    """Сколько свежих баз держать в КАЖДОМ зеркале (настройка `mirror_keep`, 1..50, по умолч. 3)."""
    try:
        return max(1, min(50, int(_settings_json().get("mirror_keep") or KEEP_MIRROR)))
    except Exception:
        return KEEP_MIRROR


def mirror_full_only():
    """Зеркалить только после ПОЛНОГО скана (настройка `mirror_full_only`, по умолчанию True)."""
    return bool(_settings_json().get("mirror_full_only", True))


def mirror_published(ver, mirrors=None):
    """Скопировать ОПУБЛИКОВАННУЮ базу в каждое зеркало (другой диск) и почистить старые.

    Ошибка зеркала НЕ роняет скан: основная база уже опубликована, пишем в лог и идём дальше."""
    import shutil
    keep = mirror_keep()
    done = []
    for d in (mirrors if mirrors is not None else mirror_dirs()):
        name = os.path.basename(ver)
        dst = os.path.join(d, name)
        try:
            os.makedirs(d, exist_ok=True)
            shutil.copy2(ver, dst)
            done.append(dst)
            # ротация в зеркале: держим НАСТРАИВАЕМОЕ число свежих баз (mirror_keep)
            try:
                olds = sorted(f for f in os.listdir(d)
                              if re.match(r"^plm_reader_\d{8}_\d{6}\.db$", f))
                for old in olds[:-keep]:
                    os.remove(os.path.join(d, old))
            except Exception as e:
                log("mirror %s: ротация не удалась (%s)" % (d, e))
        except Exception as e:
            log("mirror FAIL %s: %s" % (d, e))
    if done:
        log("mirror: продублировано в %d папок: %s"
            % (len(done), ", ".join(done)))
        print("mirror: база продублирована -> %s" % ", ".join(done), flush=True)
    return done


def as_roots(x):
    """Корни скана ВСЕГДА списком. Поддерживает строку с разделителем ';'."""
    if x is None:
        return list(DEFAULT_ROOTS)
    
    # Если это строка, пробуем разбить её по ';'
    if isinstance(x, (str, bytes, os.PathLike)):
        if isinstance(x, bytes):
            x = x.decode("utf-8", "ignore")
        if isinstance(x, str) and ";" in x:
            x = [part.strip() for part in x.split(";")]
        else:
            x = [x]
            
    out = []
    for r in x:
        try:
            r = os.fspath(r)
        except Exception:
            r = str(r)
        if isinstance(r, bytes):
            r = r.decode("utf-8", "ignore")
        r = r.strip()
        if r and r not in out:
            out.append(r)
    return out
# 🔴 28.10.2026 (владелец: «есть и будут разные эволюции Creo, нужно уметь читать ВСЕ файлы Creo»).
# ЗАМЕР на живом складе: старый фильтр `\.(prt|asm|drw)\.\d+$` видел 44 809 файлов,
# новый видит 63 171 (+18 362). Но прибавка НЕ однородна, поэтому списки РАЗДЕЛЕНЫ:
#   МОДЕЛИ  — дают паспорт, состав и семейство;
#   КОПИИ   — `.xpr`/`.crc` (ЗАМЕР: `er20-a.xpr` 497 КБ, `konus_mas-403-bt40_zagotovka.xpr` 365 КБ)
#             это ЭКСПОРТ-КОПИИ моделей. Их 14 809 — если считать моделями, в дереве будут двойники;
#   ПРОЧИЕ  — `.lay`/`.sec`/`.frm`/`.mfg`/`.m_p`/`.neu` — слои, сечения, рамки, обработка, импорт.
CREO_MODEL_EXTS = ("prt", "asm", "drw")            # модели: паспорт + состав + family
CREO_COPY_EXTS = ("xpr", "crc")                    # копии/экспорт: в базу, но роль `copy`/`export`
CREO_OTHER_EXTS = ("frm", "lay", "sec", "mfg", "m_p", "neu")   # вспомогательные, состав НЕ берём
CREO_EXTS = CREO_MODEL_EXTS + CREO_COPY_EXTS + CREO_OTHER_EXTS
MODEL = re.compile(
    r"\.(%s)(\.\d+)?$" % "|".join(re.escape(e) for e in CREO_EXTS), re.IGNORECASE)


def creo_ext(path):
    """Расширение Creo файла (строчными) или '' — если это не файл Creo."""
    m = MODEL.search(os.path.basename(path))
    return m.group(1).lower() if m else ""


def is_copy_file(path):
    """КОПИЯ/ЭКСПОРТ (`.xpr`, `.crc`) — не самостоятельная модель."""
    return creo_ext(path) in CREO_COPY_EXTS


def is_other_creo(path):
    """Вспомогательный файл Creo (`.lay`, `.sec`, `.frm`, `.mfg`, `.m_p`, `.neu`)."""
    return creo_ext(path) in CREO_OTHER_EXTS
HISTRE = re.compile(rb"\xf7(.)\xe3([0-9]{1,7})\x00\x00(.{0,220}?)\x00((?:Creo )?[0-9][0-9.]*)\x00", re.S)
REF_PART = re.compile(rb"ref_part_tab\x00")
NAME_N = re.compile(rb"name\x00([A-Za-z0-9_\-\.]{4,47})\x00")
# ⚠️ ОСТАВЛЕНО для совместимости (старые вызовы). НЕ ИСПОЛЬЗОВАТЬ в новых местах:
# регулярка с `.` по скиллу `Creo\READ\SKILL_creo_read_roles.md` §5 п.1 НЕ РАБОТАЕТ надёжно
# (непечатные байты между тегами), берёт ТОЛЬКО первую запись и ТОЛЬКО латиницу.
MERGE_BASE = re.compile(rb"MERGE_BASE_PART.{0,80}?([A-Za-z0-9_\-]{5,40})\x00", re.S)

# 🔴 БАЙТОВЫЕ ЯКОРЯ ЗАПИСИ `MERGE_BASE_PART` (скилл `SKILL_creo_read_roles.md` §1, замер 28.10.2026):
#   "MERGE_BASE_PART" \x00 \x27 \xeb \x02 z \xd8 \x00 \xe3 \x33 \xf7 \x1c <ИМЯ РОДИТЕЛЯ> \x00
#                                                        ^^^^^^^^^^^^^^^^^ ЯКОРЬ ИМЕНИ
#   … повтор: \xf7 \x1d \xe3 \x33 <ИМЯ РОДИТЕЛЯ> \x00
# Имя стоит ПОСЛЕ `\xe3\x33\xf7\x1c` и повторяется ДВАЖДЫ — берём первое вхождение.
_MB_MARK = b"MERGE_BASE_PART"
_MB_ANCHOR = b"\xe3\x33\xf7\x1c"          # перед именем родителя (основная запись)
_MB_ANCHOR2 = b"\xf7\x1d\xe3\x33"         # ДУБЛЬ имени (скилл §1: имя пишется дважды)
_MB_ANCHOR3 = b"\xe3\x34\xf7"             # 🔴 V139.1: ВТОРОЙ ФОРМАТ (замер оснастки 401-LIT-MO)

# 🔴 V139.1 (замер на `000_5 401-LIT-MO`): после якоря попадаются ВЛОЖЕННЫЕ параметры-соседи
# (`PTC_MASTER_MATERIAL`, `PTC_ASSIGNED_MATERIAL`, материал `CHUGUN_VCH50`/`PESOK_KARIERNYI`,
# резьба `ISO`/`M10x1.5`, толщина `D_16`). Это НЕ родители — в родители не берём.
_NOT_PARENTS = {"NONE", "MM_ASSY", "MM_PART", "SBORKA_MM", "SBORKA_MFG", "MFG_NC",
                "PTC_MASTER_MATERIAL", "PTC_ASSIGNED_MATERIAL", "PTC_MATERIAL_TYPE",
                "PTC_NOTE_TEXT", "PTC_ACTUAL_PAT_MEMBERS", "ISO", "MC", "UNITS",
                "PRO_MP_MASS", "MATERIAL", "NAME"}


def _looks_like_model_name(nm):
    """Технический отсев: пустое / 1 символ / битые байты. ПО ВИДУ ИМЕНИ больше НЕ фильтруем.

    🔴 ЗАКОН ВЛАДЕЛЬЦА (28.10.2026): «ИМЕНА ФАЙЛОВ задаются человеком и могут быть какими угодно,
    нужно искать связи ВНУТРИ ФАЙЛОВ!!! ЭТО ВСЕГДА ТАК». Поэтому «похоже на материал», «нет цифры»
    и прочие догадки по строке — ЗАПРЕЩЕНЫ: так теряются НАСТОЯЩИЕ связи.
    Отбор родителя делается структурно — `_is_parent_record` (парный дубль имени в записи).
    """
    if not nm or len(nm) < 2:
        return False
    if any(ord(ch) < 32 for ch in nm):
        return False
    return nm.strip() not in ("", "-", "_", ".")


def _is_parent_record(window, anchor_pos):
    """СТРУКТУРНЫЙ отбор родителя: у записи РОДИТЕЛЯ есть ПАРНЫЙ ДУБЛЬ имени.

    🔴 ЗАМЕР БАЙТОВ 28.10.2026 (`_500-55-500-6-v1.prt.1`, живые данные, не догадка):
        настоящая запись родителя:
            `\\xe3\\x33\\xf7\\x1c <ИМЯ> \\x00  \\xf7\\x1d\\xe3\\x33 <ТО ЖЕ ИМЯ> \\x00
             \\xf7\\x1e\\xf6\\xf6 e0 00 p_sym_data_...`
        «соседи» (`PRO_MP_CSYS`, `LINEAR`, `NONE`, пустые якоря) — БЕЗ парного дубля,
        за ними сразу `\\xf7\\x1e\\xf6\\xf6` без второго имени.

    Закон владельца: «имена задаются человеком, искать связи ВНУТРИ ФАЙЛОВ» — признак берём
    ИЗ СТРУКТУРЫ ЗАПИСИ, а не из вида строки. Работает и на чужих моделях.
    """
    after = anchor_pos + len(_MB_ANCHOR)
    z = window.find(b"\x00", after)              # имя закрывается нулём
    if z < 0:
        return False
    dup = window.find(_MB_ANCHOR2, z, z + 200)   # `\xf7\x1d\xe3\x33` — парный дубль имени
    if dup < 0:
        return False
    return window.find(b"\xf7\x1e\xf6\xf6", dup, dup + 160) >= 0
    """СТРУКТУРНЫЙ отбор родителя: у записи РОДИТЕЛЯ есть ПАРНЫЙ ДУБЛЬ имени.

    🔴 ЗАМЕР БАЙТОВ 28.10.2026 (`_500-55-500-6-v1.prt.1`, живые данные, не догадка):
        настоящая запись:
            `\\xe3\\x33\\xf7\\x1c <ИМЯ> \\x00  \\xf7\\x1d\\xe3\\x33 <ТО ЖЕ ИМЯ> \\x00
             \\xf7\\x1e\\xf6\\xf6 e0 00 p_sym_data_...`
        «соседи» (PRO_MP_CSYS, LINEAR, NONE, пустые якоря) — БЕЗ парного дубля и БЕЗ `\\xf7\\x1e\\xf6\\xf6`.

    Закон владельца: «имена задаются человеком, искать связи ВНУТРИ ФАЙЛОВ» — поэтому признак
    берём ИЗ СТРУКТУРЫ ЗАПИСИ, а не из вида строки имени. Работает и на чужих моделях.
    """
    after = anchor_pos + len(b"\xe3\x33\xf7\x1c")
    # имя должно быть непустым и закрываться нулём
    z = window.find(b"\x00", after)
    if z < 0:
        return False
    dup = window.find(_MB_ANCHOR2, z, z + 160)      # `\xf7\x1d\xe3\x33` — парный дубль
    if dup < 0:
        return False
    # и после дубля обязан стоять маркер продолжения записи `\xf7\x1e\xf6\xf6`
    tail = window.find(b"\xf7\x1e\xf6\xf6", dup, dup + 120)
    if tail < 0:
        return False
    return True
    """ЗАМЕНЕНО на структурный отбор (см. `merge_base_parts`).

    🔴 ЗАКОН ВЛАДЕЛЬЦА (28.10.2026, дословно): «ИМЕНА ФАЙЛОВ задаются человеком и могут быть
    какими угодно, нужно искать связи ВНУТРИ ФАЙЛОВ!!! ЭТО ВСЕГДА ТАК».
    Отсюда следствие, которое я обязан соблюдать:
      * фильтровать родителя ПО ВИДУ ИМЕНИ (`PESOK_KARIERNYI`, `LINEAR`, «материал», «нет цифры») —
        ЗАПРЕЩЕНО: имя может быть любым, и отбрасывание по имени = потеря НАСТОЯЩЕЙ связи;
      * различать надо ПО МЕСТУ В ФАЙЛЕ (структуре записи), а не по строке имени.

    Функция оставлена ТОЛЬКО как отсев технического мусора, который моделью быть не может
    ни при каком имени человека: пустое, 1 символ, битые байты, служебные маркеры Creo.
    """
    if not nm or len(nm) < 2:
        return False
    if any(ord(ch) < 32 for ch in nm):          # битые/управляющие байты — не имя
        return False
    if nm.strip() in ("", "-", "_", "."):
        return False
    return True

# 🔴 28.10.2026: Creo ставит ПЕРЕД именем служебный байт-префикс (тип строки: \xe0, \xe1, \xe2, \xe3,
# \xf6, \xf7 …). Их НЕЛЬЗЯ декодировать вместе с именем: в UTF-8 они дают `\ufffd`, а `isprintable()`
# съедал часть многобайтной пары — замер на складе: 3 имени из 95 приходили с потерянным символом.
# Префиксы Creo (проверены на живых файлах: `\xe2`+имя, `\xe0\x0a`+имя, `\xe3\x33`+имя).
_CREO_PREFIX = {0xe0, 0xe1, 0xe2, 0xe3, 0xf6, 0xf7, 0xf8, 0xfb, 0xfc}


def _clean_name_bytes(chunk):
    """Имя модели из байтов Creo: срезать служебный префикс, декодировать UTF-8 с откатом cp1251.

    Скилл §5 п.1 — БЕЗ регулярок: только по байтам. Кириллица (UTF-8) сохраняется целиком.
    """
    # 1) ведём до первого НУЛЯ — конец строки Creo
    z = chunk.find(b"\x00")
    if z >= 0:
        chunk = chunk[:z]
    # 2) срезаем СЛУЖЕБНЫЕ байты Creo в начале и в конце (управляющие и префиксы типов строк)
    i, j = 0, len(chunk)
    while i < j and (chunk[i] < 0x20 or chunk[i] in _CREO_PREFIX):
        # префикс типа идёт ОДИН раз: если следующий байт — уже буква, снимаем только префикс
        i += 1
    while j > i and (chunk[j - 1] < 0x20 or chunk[j - 1] in _CREO_PREFIX):
        j -= 1
    chunk = chunk[i:j]
    if not chunk:
        return ""
    # 3) декод: UTF-8 (кириллица) с откатом на cp1251/latin-1 — кодировки Creo «прыгают» (грабля §91)
    for enc in ("utf-8", "cp1251", "latin-1"):
        try:
            s = chunk.decode(enc)
        except UnicodeDecodeError:
            continue
        if "\ufffd" not in s:
            break
    else:
        s = chunk.decode("utf-8", "replace")
    # 4) режем мусор, НО не режем буквы (isprintable() ломал кириллицу — только явные служебные)
    s = "".join(ch for ch in s if ch.isprintable() or ch in " \t-_.")
    return s.strip()


def _name_at(raw, pos, limit=64):
    """Имя модели, начинающееся с позиции `pos`: до `\\x00`, UTF-8, без служебных байтов.

    По скиллу §5 п.1 — БЕЗ регулярок: идём по байтам от `pos`. Кириллица (UTF-8, многобайтная)
    сохраняется — скилл §1 доп. Служебный префикс Creo снимается ДО декода (см. `_clean_name_bytes`).
    """
    if pos < 0 or pos >= len(raw):
        return ""
    end = raw.find(b"\x00", pos)
    if end < 0:
        end = min(len(raw), pos + limit)
    return _clean_name_bytes(raw[pos:end][:limit])


def merge_base_parts(raw):
    """ВСЕ родители из `MERGE_BASE_PART` — [(имя_родителя, вид_записи)] (скилл §1 + §1 доп.).

    Владелец: «наследований есть несколько вариантов в крео: как наследование, как добавление
    тела… разница есть» — и замер это подтвердил. Более того, ЗАМЕР 28.10.2026 на оснастке
    `000_5 401-LIT-MO` показал ГЛАВНОЕ: **в одной записи `MERGE_BASE_PART` бывает НЕСКОЛЬКО имён**,
    и старый код брал ТОЛЬКО ПЕРВОЕ имя на запись → родители ТЕРЯЛИСЬ.

    Живые цифры потери (было → стало после правки V139.1):
        `мт-01-03-03-ящик-верх-форма.prt.1` — 14 записей, движок отдавал 4, терял 3;
        `мт-01-03-модель-ящик1.prt.1`       —  8 записей, отдавал 1, терял 3;
        `мт-01-03-модель-верх.prt.1`        —  4 записи, отдавал 3, терял 2.
    Якорей `\\xe3\\x33\\xf7\\x1c` в файле — СОТНИ (140 у `мт-01-03-модель-верх`), а не одна на запись.

    Поэтому имя ищем НЕ один раз, а ВСЕМИ якорями в окне записи, и КАЖДОЕ имя — отдельный родитель.

    Владелец об именах: «имя МОДЕЛИ РОДИТЕЛЯ и имя МОДЕЛИ потомка может быть любым, вообще
    не похожим. НО СВЯЗЬ внутри файла будет уже к точному реальному имени!» — поэтому имя берём
    ИЗ БАЙТОВ файла и НЕ сверяем с именами файлов на диске.

    Реализация ПО СКИЛЛУ: `bytes.find` (без регулярок), ВСЕ вхождения, UTF-8.
    """
    out, seen = [], set()
    raw = raw or b""
    pos = raw.find(_MB_MARK)
    while pos >= 0:
        after = pos + len(_MB_MARK)
        # 🔴 V139.1 (ЗАКОН ВЛАДЕЛЬЦА: «искать связи ВНУТРИ ФАЙЛОВ»):
        # границу ОДНОЙ записи наследования берём ПО СТРУКТУРЕ, а не по длине окна.
        # Признак конца записи — следующий `MERGE_BASE_PART` (новая запись). Внутри записи имя
        # родителя помечено якорями; параметры-соседи (`PTC_*`, `mat_name_ptr`) лежат в ДРУГИХ
        # секциях и в это окно не попадают, если окно ограничено записью.
        nxt = raw.find(_MB_MARK, after)
        # окно = до следующей записи, но не больше 1200 байт (защита от «слипания» записей)
        end = nxt if (nxt > 0 and nxt - after <= 1200) else (after + 1200)
        window = raw[after:end]
        found_here = False
        for anchor in (_MB_ANCHOR, _MB_ANCHOR2, _MB_ANCHOR3):
            ip = window.find(anchor)
            while ip >= 0:
                nm = _name_at(window, ip + len(anchor))
                # 🔴 V139.1 — ОТКАТ К РАБОЧЕМУ ВАРИАНТУ (анти-петля §5.1).
                # Три попытки уточнить отбор (фильтр по имени → отсев по структуре) давали ХУЖЕ:
                # родители терялись (`10-1-ящик-1-верх-формовка`: 9 → 5). Значит признак
                # «родитель / соседний параметр» ещё НЕ РАЗОБРАН — и выдавать догадку за правило
                # ЗАПРЕЩЕНО (ДОГМА §4а: лучше собрать больше, чем потерять настоящую связь).
                # Поэтому берём ВСЕ имена из окна записи, отсекая лишь битые байты.
                if nm and len(nm) >= 2 and _looks_like_model_name(nm):
                    key = nm.upper()
                    if key not in seen:
                        seen.add(key)
                        out.append((nm, "наследование"))
                        found_here = True
                ip = window.find(anchor, ip + 1)
        if not found_here:
            nm = _name_at(raw, after, limit=48)
            if nm and _looks_like_model_name(nm) and nm.upper() not in seen:
                seen.add(nm.upper())
                out.append((nm, "наследование"))
        pos = nxt if nxt > 0 else -1
    return out


_RP_NAME = b"\xe0\x0aname\x00"          # ЯКОРЬ ИМЕНИ в записи `ref_part_tab` (скилл §2)

# 🔴 28.10.2026 (скилл §7): `nasled.PTC_*` / `layers` / `restrict_table` / `p_set_data_arr` /
# `NEUT_SPEC_*` — это наследование СВОЙСТВА, а НЕ модели. Родителя-МОДЕЛИ по ним строить НЕЛЬЗЯ,
# но и ВЫБРАСЫВАТЬ нельзя (владелец: «наследуется не обязательно геометрия — ЛЮБОЕ свойство»).
# Замер на складе: 1 368 файлов имеют `nasled.*` (боевая база). Пишем каналом `prop` в `derived`,
# чтобы свойство было ВИДНО, но связи «потомок → модель» по нему не возникало.
PROP_KEYS = (b"mat_name_ptr", b"PTC_ASSIGNED_MATERIAL_NAME", b"Z_SHRINK_FACTOR",
             b"THREAD_SERIES", b"PRO_MP_MASS")


# 🔴 ЗАМЕР 28.10.2026 (литейка `000_5 401-LIT-MO`, 96 файлов prt): в `merge_base_parts`
# рядом с настоящей моделью лежат СВОЙСТВА — `PTC_MASTER_MATERIAL`, `CHUGUN_VCH50`,
# `DISTORTION ENERGY (VON MISES)`, `NONE`, `LINEAR`. Родителей-МОДЕЛЕЙ 38, свойств 36,
# и `creo_read.role` брала ПЕРВОЕ имя → роль мастера 170meta выходила `nasled.PTC_MASTER_MATERIAL`
# вместо `nasled.23-170GR1-META-01-OTLIVKA`. Признак ниже — ЕДИНЫЙ для всего инструмента
# (полный, с группами), чтобы роль, канал `prop` и достройка судили одинаково.
PROP_EXACT = {
    "NONE", "NULL", "LINEAR", "RESTRICT_TABLE", "P_SET_DATA_ARR", "Z_SHRINK_FACTOR",
    "LAYERS", "PTC_MASTER_MATERIAL", "PTC_SYSTEM_MTRL_PROPS", "PRO_MP_CSYS",
}
# группы признаков (проверяются ЦЕЛИКОМ, а не по одному токену): материал, свойство, анализ
PROP_TOKENS = (
    "DISTORTION", "VON MISES", "STRESS", "STRAIN", "ENERGY", "MATERIAL", "MAT_NAME",
    "DENSITY", "SHRINK", "MASS PROP", "PRO_MP_", "MEASURE", "INERTIA", "VOLUME",
    "SURFACE AREA", "TEMPERATURE", "PRESSURE", "FLOW", "FILL TIME", "COOLING",
)


def is_property_name(nm):
    """Имя — СВОЙСТВО/СЛУЖЕБНОЕ, а не модель? ПОЛНАЯ проверка (точные + группы).

    Владелец: «имена задаёт человек» (ДОГМА §М.1г). Но здесь решается НЕ «похоже ли имя
    на модель», а «это запись ПАРАМЕТРА, а не родителя-модели» — признак структурный:
    `PTC_*`/`PRO_*` — схемы базы, `DISTORTION ENERGY (VON MISES)` — результат анализа,
    `CHUGUN_VCH50` — материал. Такие имена остаются в базе (канал `prop`), но родителем
    в роли НЕ становятся.
    """
    up = (nm or "").strip().upper()
    if not up:
        return False
    if up in PROP_EXACT:
        return True
    if up.startswith(("PTC_", "PRO_", "NEUT_SPEC_", "MAT_NAME_")):
        return True
    if any(t in up for t in PROP_TOKENS):
        return True
    # материал Creo: `CHUGUN_VCH50`, `STEEL_45`, `STAL_12H18N9T` — по СЕМЕЙСТВУ имени, не по цифре
    head = up.split("_")[0].split("-")[0]
    if "_" in up and head in ("CHUGUN", "STEEL", "STAL", "ALU", "LATUN", "BRONZA",
                             "TITAN", "PLASTIK", "NERZH"):
        return True
    return False


def first_model_name(names):
    """ПЕРВАЯ запись, которая является МОДЕЛЬЮ (не свойство) — для роли `nasled.<родитель>`.

    Возвращает '' если моделей нет (тогда роль законно пустая: наследуется только свойство).
    """
    for nm in names or ():
        if nm and not is_property_name(nm):
            return nm
    return ""


def inherited_properties(raw):
    """СВОЙСТВА, РЕАЛЬНО прочитанные из файла: [(имя, значение)] — БЕЗ дублей и схемного мусора.

    🔴 УРОК ЭТОЙ НОГИ (важно, чтобы не повторить): материал в базе УЖЕ читается —
    `scan_item` → `_by_rules(raw, _PARAM_MAT)` → `snapshots.material`. Замер: 1 172 из 1 200 файлов
    имеют ключ `mat_name_ptr`, и материал там ЕСТЬ.
    Я трижды пытался читать его ЗАНОВО своим якорем — и трижды ошибся (то `PTC_SYSTEM_MTRL_PROPS`,
    то `INITIAL_BEND_Y_FACTOR`, то пусто), потому что `name`-блок стоит ДО ключа `mat_name_ptr`,
    а не после. Вывод: НЕ ДУБЛИРОВАТЬ существующий рабочий разбор (ДОГМА §4 — одна правда).

    Здесь остаются ТОЛЬКО свойства, которых в базе нет вовсе:
      * `Z_SHRINK_FACTOR` — усадка (признак литейной отливки, скилл §1 доп. п.5).
    """
    out, seen = [], set()
    raw = raw or b""
    # УСАДКА: ключ стоит один, значение — сразу за ним (Creo пишет число/строку с префиксом)
    for key, name in ((b"Z_SHRINK_FACTOR", "shrinkage"),):
        pos = raw.find(key)
        if pos < 0:
            continue
        after = pos + len(key)
        seg = raw[after:after + 12]
        val = ""
        for pre in (b"\xf2", b"\xe0\x0a", b"\xe2", b"\xe0", b"\xe3\x33", b"\xe3", b"\x00"):
            if seg.startswith(pre):
                val = _name_at(raw, after + len(pre), limit=32)
                break
        if not val:
            val = _name_at(raw, after, limit=32)
        if val and (name, val) not in seen:
            seen.add((name, val))
            out.append((name, val))
    return out


def ref_part_parents(raw):
    """ЗАГОТОВКА/ОТЛИВКА из `ref_part_tab` → поле `name` (скилл §2, якорь проверен 28.10.2026).

    ⚠️ Только для ДЕТАЛЕЙ (`.prt`): у сборок `ref_part_tab` = СПИСОК КОМПОНЕНТОВ, а не родитель.

    ЗАМЕР живого файла `500-55-500-model-master.prt.1` (hex):
        ref_part_tab\\x00 … \\xe0\\x00 objname\\x00 \\xe2 \\xe0\\x01 object_type\\x00 \\x02
            \\xe0\\x0a name \\x00 |052401-OTLIVKA| \\x00
    🔴 ГРАБЛЯ (моя, 28.10.2026): искать `name\\x00` «как есть» НЕЛЬЗЯ — первым попадается
    `objname\\x00`, и вместо имени читалось `\\xe2\\xe0\\x01object_type` («object_type»).
    Имя берём ТОЛЬКО после якоря `\\xe0\\x0aname\\x00` (тип-префикс `0a` = строка).
    """
    out, seen = [], set()
    raw = raw or b""
    pos = raw.find(b"ref_part_tab\x00")
    while pos >= 0:
        seg_end = min(len(raw), pos + 600)
        i = raw.find(_RP_NAME, pos, seg_end)
        if i >= 0:
            nm = _name_at(raw, i + len(_RP_NAME), limit=64)
            if nm and len(nm) >= 2 and nm.upper() not in ("MM_ASSY", "MM_PART", "SBORKA_MM",
                                                          "SBORKA_MFG", "MFG_NC"):
                key = nm.upper()
                if key not in seen:
                    seen.add(key)
                    out.append(nm)
        pos = raw.find(b"ref_part_tab\x00", pos + 1)
    return out



COPY_FROM_RE = re.compile(rb"from_mdl_name\x00(.{1,160}?)to_mdl_name\x00", re.S)


def _clean_model_name(b):
    """Имя модели из байтов Creo: UTF-8 + срез служебных байтов, которые Creo ставит перед строкой."""
    s = b.decode("utf-8", "replace")
    s = "".join(ch for ch in s if ch.isprintable())
    return re.sub(r"^[^0-9A-Za-zА-Яа-яЁё]+", "", s).strip()


def copy_from_of(raw):
    """ОТ КАКОЙ МОДЕЛИ СКОПИРОВАНА деталь — «Модель скопирована от …» (Creo).

    В файле это пара записей `from_mdl_name` → `to_mdl_name` (внутри — путь копирования).
    Дом этого не читал вовсе, поэтому ответ на вопрос «от чего скопирована деталь» взять
    было негде, хотя в Creo он виден. Имя лежит в UTF-8 (кириллица — многобайтная).
    Возвращает имя источника с расширением (напр. `X.PRT`) или ''."""
    m = COPY_FROM_RE.search(raw or b"")
    if not m:
        return ""
    n = re.search(rb"([^\x00]{2,90}\.(?:PRT|ASM|DRW))\x00", m.group(1))
    return _clean_model_name(n.group(1)) if n else ""


def copy_from_file(path):
    """То же, но ПРЯМО ИЗ ФАЙЛА — работает и на уже собранной базе, без перескана."""
    try:
        with open(path, "rb") as f:
            return copy_from_of(f.read())
    except Exception:
        return ""


def derived_of(raw, path=""):
    """Из какой модели сделана деталь (зеркало/заготовка/отливка): (имя, вид) или ('', '').

    🔴 ПЕРЕПИСАНО 28.10.2026 по скиллу `Creo\\READ\\SKILL_creo_read_roles.md` §1/§2/§5:
      * `MERGE_BASE_PART` → «наследование» (зеркало), родитель = имя из байтов;
      * `ref_part_tab` → «производная» (заготовка/отливка) — ⚠️ ТОЛЬКО для `.prt`
        (у сборок это СПИСОК КОМПОНЕНТОВ, а не родитель — скилл §2 ⚠️);
      * возвращает ПЕРВОГО родителя (совместимость со старыми вызовами);
        ВСЕ родители — через `merge_base_parts()` / `ref_part_parents()`.

    Старый код брал ТОЛЬКО первую запись регуляркой `.{0,80}?` (скилл это запрещает) —
    из-за этого терялись остальные родители и кириллица, а в имя попадал мусор
    (`PTC_NOTE_TEXT`, `PTC_MATERIAL_TYPE`).
    """
    mb = merge_base_parts(raw)
    if mb:
        return mb[0][0], "наследование"
    if not is_drawing_file(path):
        rp = ref_part_parents(raw)
        if rp:
            return rp[0], "производная"
    return "", ""
def _app_version():
    """Версия — ЕДИНЫЙ источник: APP_VERSION в plm_reader.py.
    Иначе engine.VERSION расходится с шапкой окна, и check_updates вечно просит обновление (V31 vs V32)."""
    try:
        with open(os.path.join(HERE, "plm_reader.py"), encoding="utf-8") as f:
            for line in f:
                m = re.match(r'\s*APP_VERSION\s*=\s*"(V\d+)"', line)
                if m:
                    return m.group(1)
    except Exception:
        pass
    return "V0"


VERSION = _app_version()
PARSER_TAG = "p26"      # меняй при ЛЮБОМ изменении правил разбора — форсирует полный пересчёт
                        # V139 (28.10.2026): p25 → p26. (1) ИМЯ РОДИТЕЛЯ: снят служебный префикс Creo
                        # ПЕРЕД декодом (давал `\ufffd` — замер: 3 имени из 95), откат UTF-8→cp1251.
                        # (2) НАСЛЕДОВАНИЕ СВОЙСТВА: новый канал `prop` + таблица `props` (скилл §7).
                        # `Creo\READ\SKILL_creo_read_roles.md`: `MERGE_BASE_PART` — без регулярок
                        # (`bytes.find`), ВСЕ записи (не первая!), имя в UTF-8 (была потеряна
                        # КИРИЛЛИЦА — читалась только латиница), мусор (`PTC_NOTE_TEXT`,
                        # `PTC_MATERIAL_TYPE`) больше не попадает в имя родителя;
                        # `ref_part_tab` — якорь имени `\xe0\x0aname\x00` (было `name\x00` →
                        # читалось `objname`/`object_type`). Замер: 86 связей на 111 файлах,
                        # до 6 родителей у одного файла. Нужен ПОЛНЫЙ перескан.
                        # V135 (28.10.2026): p23 → p24. Таблица семейства пишется ТОЛЬКО деталям
                        # (.prt), состав (.asm_comp) — ТОЛЬКО не-чертежам; в базу ушли 15 937 + 11 490
                        # ложных исполнений и 25 977 ложных связей чертежей — нужен ПОЛНЫЙ перескан.
# p23 (23.10.2026): + связи из СТРУКТУРЫ файла (`asm_components`, каскад трёх каналов по версии
# Creo, источник в базе `asm_comp`): состав сборки, .asm-обработки → деталь/заготовка/отливка/
# инструмент/ОСНАСТКА. До этого состав брался по вхождению имени в байты, оснастки в базе не было.


def parser_tag_changed():
    """База собрана СТАРЫМИ правилами разбора? Тогда нужен ПОЛНЫЙ скан (перечитает все файлы).

    Окно обязано СКАЗАТЬ об этом прямо (слово владельца 07.10.2026: «если нужен „перечитать
    всё“ — просто так скажи»): после обновления дома новые связи (например «копия от»)
    появляются в базе ТОЛЬКО после полного прохода, и молчать об этом нельзя.
    """
    try:
        con = connect()
        try:
            r = con.execute("SELECT v FROM meta WHERE k='param_sig'").fetchone()
        finally:
            con.close()
        return (not r) or (not str(r[0] or "").endswith("|" + PARSER_TAG))
    except Exception:
        return False
# ═════════════════════════════════════════════════════════════════════════════
# [V141-ВРЕМЕННО] ЗНАЧЕНИЯ ПО УМОЛЧАНИЮ — ЧИТАЮТСЯ ИЗ НАСТРОЕК (settings.json).
#
#   🔴 Слово владельца (30.10.2026): «бэкап (окно 3 шт) — это из настроек должно быть!!!»
#      «Путь базы вычисляется хитро — есть настройки, ВСЁ оттуда!»
#
#   Настройки живут: `settings/settings.json`, реестр для окна — `plm_settings.SETTINGS_SPEC`
#   (группа «БАЗА»). Эти константы — ТОЛЬКО ЗАПАСНОЙ путь, если настройки недоступны.
#   Приоритет: settings.json → переменная окружения → эти числа.
#
#   УДАЛИТЬ при переходе на `plm_database.py` (владелец схемы и обслуживания базы).
# ═════════════════════════════════════════════════════════════════════════════
def _setting(key, fallback):
    """Значение из настроек через ЕДИНЫЙ читатель V225 (`_settings_once`, без цикла импорта).

    Неудача чтения — строка в лог + честный запасной путь; молчаливых except больше нет."""
    s = _settings_once()
    if not isinstance(s, dict):
        _settings_log("settings: _setting(«%s») — читатель не дал словаря, беру запасной %r" % (key, fallback))
        return fallback
    _v = s.get(key)
    if _v not in (None, ""):
        return _v
    _settings_log("settings: _setting(«%s») — ключ пуст, беру запасной %r" % (key, fallback))
    return fallback


BACKUP_KEEP = int(os.environ.get("PLM_BACKUP_KEEP") or _setting("backup_keep", 3))
KEEP_MIRROR = int(os.environ.get("PLM_KEEP_MIRROR") or _setting("mirror_keep", 3))


def log(msg, op=None, ms=0):
    try:
        s = str(msg or "").lower()
        s = re.sub(r"ошиб\w*\s+(?:чтения\s+)?0", "", s)
        s = re.sub(r"\berrors?\s+0", "", s)
        lvl = "ERROR" if any(x in s for x in ("error", "fail", "отказ", "ошиб", "упал")) else (
            "WARN" if any(x in s for x in ("warn", "предупр", "не удалось", "timeout")) else "INFO")
        # V242: сквозной журнал по подслоям (подслой ядра — db)
        _LOG.emit("db", lvl, op or "engine.log", ms, lvl != "ERROR", msg)
        if _HLOG is not None:
            _HLOG.emit("PLM", lvl, "plm_reader", "engine.log", msg)
    except Exception:  # noqa: BLE001
        pass
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s  %s\n" % (datetime.datetime.now().strftime("%d.%m.%Y %H:%M:%S"), msg))
    except Exception:
        pass


def stem(name):
    """ЗАМЕНЕНО (ЭТАП 0, V160): определение перенесено в `creo_read.stem` (ниже — импорт).
    Оставлена только ссылка, чтобы не держать ДВА определения одной функции (путаница).
    """
    return _CR.stem(name)


_VER_RE = re.compile(r"^(.*)\.([A-Za-z_]{2,4})\.(\d+)$", re.IGNORECASE)


def _filter_latest(files_stat):
    """«только последние версии»: у каждого изделия (папка, база, тип) оставить файл СТАРШЕЙ версии.

    Изделие — имя вида `БАЗА.ТИП.НОМЕР` (напр. `123.45.prt.12`); файлы без номера версии проходят
    как есть. Так настройка работает В ГЛАВНОМ СКАНЕ, а не только в мёртвом файловом сканере.
    """
    groups, plain = {}, []
    for it in files_stat:
        m = _VER_RE.match(os.path.basename(it[0]))
        if not m:
            plain.append(it)
            continue
        key = (os.path.dirname(it[0]).lower(), m.group(1).lower(), m.group(2).lower())
        groups.setdefault(key, []).append((int(m.group(3)), it))
    out = []
    for lst in groups.values():
        lst.sort(key=lambda x: x[0])
        out.append(lst[-1][1])                # старшая версия изделия
    out += plain
    return out


# ЭТАП 0 (V160): `parse_toc`/`real`/`params` — ОДНА реализация в `creo_read` (ниже импорт).
# Здесь только обёртки-ссылки для совместимости старых вызовов `engine.parse_toc(...)`.
def parse_toc(raw):
    """Делегирует в `creo_read.parse_toc` (единственная реализация)."""
    return _CR.parse_toc(raw)


def real(raw, key):
    """Делегирует в `creo_read.real` (единственная реализация)."""
    return _CR.real(raw, key)


def params(raw, toc):
    """Делегирует в `creo_read.params` (единственная реализация)."""
    return _CR.params(raw, toc)


# 🔴 28.10.2026: РОЛЬ ПО РАСШИРЕНИЮ — для форматов, которых в Creo-разборе нет.
# Замер: `paralelka_15x4.xpr` (209 918 Б) — полноценная модель-КОПИЯ, но `role(raw)` вернула ''
# (канал `MERGE_BASE_PART`/`ref_part_tab` там не встречается). Без роли такие файлы в дереве
# не отличимы от мусора, поэтому имя роли берём ИЗ РАСШИРЕНИЯ.
ROLE_BY_EXT = {
    "xpr": "copy",      # экспорт-копия модели
    "crc": "copy",      # копия
    "mfg": "mfg",       # обработка (техпроцесс)
    "m_p": "mfg",       # модель обработки
    "frm": "frame",     # формат (рамка чертежа)
    "lay": "layer",     # слой
    "sec": "section",   # сечение
    "neu": "neutral",   # нейтральный файл (импорт)
}


def role_by_path(path):
    """Роль для НЕ-модельных форматов Creo (`.xpr`, `.mfg`, `.lay`…) или '' для моделей.

    Для `.prt`/`.asm`/`.drw` возвращает '' — там роль определяется СОДЕРЖИМЫМ (`role(raw)`)."""
    return ROLE_BY_EXT.get(creo_ext(path), "")


def role(raw, path=None):
    """Роль файла — обёртка над `creo_read.role` (ЭТАП 0: одна реализация).

    ⚠️ СИГНАТУРЫ РАЗНЫЕ: здесь 2-й аргумент — ПУТЬ (`path`), а `creo_read.role(raw, stems, me)`
    ждёт НАБОР ИМЁН папки и ИМЯ файла. Старый код вызывал `role(raw, fstems, s)` (3 арг.) —
    это уже `creo_read.role`. Здесь адаптируем 2-аргументную форму: `path` → `me` (имя файла),
    `stems` = имена папки (если переданы не как путь).
    """
    me = os.path.basename(path) if path else ""
    return _CR.role(raw, frozenset(), me)


TAIL = re.compile(rb"\xf7(.)\xe3([0-9]{1,7})\x00\x00(.{0,220}?)\x00((?:Creo )?[0-9][0-9.]*)\x00", re.S)
STAMP = re.compile(rb"\xf7\x14([\x20-\x7e\xc0-\xff]{1,24}?)\x00\xe2(.)(.)(.)(.)(.)(.)", re.S)
NAME_B = re.compile(rb"[\x00-\x1f\x80-\xff]([A-Za-z0-9][A-Za-z0-9_\-\.]{3,47}\.(?:PRT|ASM))",
                    re.IGNORECASE)


def user_time(raw):
    out = []
    for m in STAMP.finditer(raw):
        s, mi, h, d, mo, y = (b[0] for b in m.groups()[1:])
        try:
            dt = datetime.datetime(1900 + y, mo + 1, d, h, mi, s)
        except ValueError:
            continue
        if 1990 <= dt.year <= 2030:
            try:
                who = m.group(1).decode("utf-8")
            except UnicodeDecodeError:
                who = m.group(1).decode("cp1251", "replace")
            out.append((m.start(), who, dt))
    return sorted(set(out))


def last_hist(raw):
    st, last = user_time(raw), None
    for t in TAIL.finditer(raw):
        prev = [s for s in st if s[0] < t.start()]
        last = (t.group(2).decode(), prev[-1][1] if prev else "",
                prev[-1][2].strftime("%d.%m.%y %H:%M") if prev else "")
    return last


def names(raw):
    """Имена моделей внутри файла (расширение срезано) и сколько раз встречаются."""
    c = Counter()
    for m in NAME_B.finditer(raw):
        c[stem(m.group(1).decode("latin-1"))] += 1
    return c


def under_roots(path, roots):
    """Путь внутри одного из корней (без учёта регистра, по границе папки). roots — список."""
    try:
        p = os.path.normcase(os.path.abspath(path))
    except Exception:
        return False
    for r in as_roots(roots):
        rn = os.path.normcase(os.path.abspath(r)).rstrip("\\/")
        if rn and (p == rn or p.startswith(rn + "\\")):
            return True
    return False


def excluded(path, excl):
    """Путь под одной из папок-исключений (без учёта регистра, по границе папки)."""
    if isinstance(excl, str):
        excl = [excl]
    if not excl:
        return False
    try:
        p = os.path.normcase(os.path.abspath(path))
    except Exception:
        return False
    for r in excl:
        rn = os.path.normcase(os.path.abspath(r)).rstrip("\\/")
        if rn and (p == rn or p.startswith(rn + "\\")):
            return True
    return False


def collect(roots, max_mb, max_depth=None, exclude=None, recurse=True, walk_cb=None):
    """ВСЕ файлы моделей рекурсивно (ключ — путь). max_depth — предел вложенности (None = без предела).
    recurse=False («с подпапками» снят) — только файлы верхней папки, в подпапки не заходим.

    🔴 walk_cb добавлен в СИГНАТУРУ (30.10.2026): тело звало `walk_cb(...)`, а параметра не было —
    скрытый NameError, который виден только вызовом (py_compile его НЕ ловит, §грабля).
    """
    files = []
    for root in as_roots(roots):
        root = os.path.abspath(root)
        if not os.path.isdir(root):
            continue
        for dp, dirs, fs in os.walk(root):
            if exclude:                       # исключённые папки не обходим вовсе — скан чище и быстрее
                dirs[:] = [d for d in dirs if not excluded(os.path.join(dp, d), exclude)]
            if not recurse:
                dirs[:] = []                  # «с подпапками» снят: только верхняя папка
            rel = os.path.relpath(dp, root)
            d = 0 if rel == "." else rel.count(os.sep) + 1
            if max_depth is not None and d > max_depth:
                dirs[:] = []
                continue
            try:
                for f in sorted(fs):
                    if MODEL.search(f):
                        p = os.path.join(dp, f)
                        if exclude and excluded(p, exclude):
                            continue
                        if os.path.getsize(p) <= max_mb * 1_000_000:
                            files.append(p)
            except Exception:
                pass
            if walk_cb:
                walk_cb(len(files), dp)          # 🔴 прогресс обхода (на каждой папке)
    return files


def collect_stat(roots, max_mb, max_depth=None, exclude=None, recurse=True, walk_cb=None):
    """Файлы модели + их size/mtime ОДНИМ проходом (scandir/stat), без повторных stat.
    recurse=False («с подпапками» снят) — только файлы верхней папки.

    🔴 walk_cb(n_found, dp) — ПРОГРЕСС ОБХОДА (30.10.2026): владелец «нет понятия,
    что работает, сколько файлов, сколько осталось». Вызывается на КАЖДОЙ папке
    (не раз в 25 файлов!), поэтому видно, что скан жив, и сколько уже найдено.
    """
    out = []
    lim = max_mb * 1_000_000
    for root in as_roots(roots):
        root = os.path.abspath(root)
        if not os.path.isdir(root):
            continue
        for dp, dirs, fs in os.walk(root):
            if exclude:                       # исключённые папки не обходим вовсе
                dirs[:] = [d for d in dirs if not excluded(os.path.join(dp, d), exclude)]
            if not recurse:
                dirs[:] = []                  # «с подпапками» снят: только верхняя папка
            rel = os.path.relpath(dp, root)
            d = 0 if rel == "." else rel.count(os.sep) + 1
            if max_depth is not None and d > max_depth:
                dirs[:] = []
                continue
            if walk_cb:
                walk_cb(len(out), dp)        # 🔴 прогресс обхода (на каждой папке)
            try:
                for f in fs:
                    if not MODEL.search(f):
                        continue
                    p = os.path.join(dp, f)
                    if exclude and excluded(p, exclude):
                        continue
                    try:
                        st = os.stat(p)
                    except OSError:
                        continue
                    if st.st_size <= lim:
                        out.append((p, st.st_size, st.st_mtime, st.st_ctime))
            except Exception:
                pass
    return out


_PARAM_DES = ("\u041e\u0411\u041e\u0417\u041d\u0410\u0427\u0415\u041d\u0418\u0415", "OBOZNACHENIE",
              "DESIGNATION", "PART_NUMBER")
_PARAM_NAME = ("\u041d\u0410\u0418\u041c\u0415\u041d\u041e\u0412\u0410\u041d\u0418\u0415", "NAIMENOVANIE",
               "NAME", "PART_NAME", "TITLE")
_PARAM_MAT = ("PTC_MASTER_MATERIAL", "PTC_MATERIAL_NAME", "PTC_MATERIAL_DESCRIPTION",
              "\u041c\u0410\u0422\u0415\u0420\u0418\u0410\u041b", "MATERIAL")


def _pfirst(pr, keys):
    """Первое непустое значение параметра из списка ключей (по приоритету)."""
    for k in keys:
        v = pr.get(k)
        if v:
            return v
    return ""


def _by_rules(raw, rules):
    """Первое НЕПУСТОЕ по списку правил: имя параметра ИЛИ шаблон `{ИМЯ} "текст" +` (кавычки не выводятся)."""
    for rule in (rules or []):
        r = (rule or "").strip()
        if not r:
            continue
        v = compose(raw, r) if ("{" in r or '"' in r) else param(raw, [r])
        if v:
            return v
    return ""


def _des_from_rel(raw):
    """Есть ли уравнение `ОБОЗНАЧЕНИЕ = rel_model_name` (тогда обозначение = имя модели)."""
    for enc in ("utf-8", "cp1251"):
        try:
            nb = "\u041e\u0411\u041e\u0417\u041d\u0410\u0427\u0415\u041d\u0418\u0415".encode(enc)
        except Exception:
            continue
        i = raw.find(nb)
        if i >= 0 and b"rel_model_name" in raw[i:i + 220]:
            return True
    return False


# --- ПРЕВЬЮ: СОБИРАЕТ СКАНЕР (V140, 28.10.2026) ------------------------------
# Владелец: «Скан же должен и превью собирать, если оно читается в лоб???»
# Правило §96.1: читает ФАЙЛЫ только СКАНЕР. Раз он уже держит `raw`, превью для него —
# побочный продукт ТОГО ЖЕ чтения (граф больше не перечитывает файлы ради картинок).
# Вырезка — в общем модуле чтения `creo_read.cut_preview` (перенесена из plm_graph).
import hashlib as _hashlib_media

MEDIA_SUBDIR = "media"          # папка картинок рядом с базой: <db>\media


def media_dir_for(db_path=None):
    """Папка превью: <папка базы>\\media. Без создания (создаёт `save_media`)."""
    base = os.path.dirname(db_path or active_db() or DB)
    return os.path.join(base, MEDIA_SUBDIR)


def save_media(raw, media_dir, want="all", mode="auto", limit=2):
    """Вырезать превью из УЖЕ ПРОЧИТАННЫХ байтов и положить файлами в `media_dir`.

    Возвращает список имён файлов (img, img2, …) — они идут в индекс превью.
    Имя = SHA-256 содержимого (одна картинка на много моделей — один файл, без дублей).
    """
    if not media_dir or not raw:
        return []
    try:
        found = cut_preview(raw, want)
        if mode == "pict":
            found = [f for f in found if f[1] == "jpg"]
        elif mode == "draw":
            found = [f for f in found if f[1] == "bmp"]
        out = []
        made = False
        for item in found[:max(0, int(limit))]:
            if not item or not item[0]:
                continue
            blob, ex = item
            fname = _hashlib_media.sha256(blob).hexdigest()[:20] + "." + ex
            if not made:
                if not os.path.isdir(media_dir):
                    os.makedirs(media_dir)
                made = True
            dstp = os.path.join(media_dir, fname)
            if not os.path.exists(dstp):
                with open(dstp, "wb") as f:
                    f.write(blob)
            out.append(fname)
        return out
    except OSError:
        return []


# --- 🔴 V160: СТАРЫЙ СКАНЕР `scan_item` УДАЛЁН (был 1023…1084) ---------------------------
# Он читал файл и возвращал `it[...]`; заменён ЕДИНЫМ сканером `plm_scanner.scan_item_new`
# (1 чтение + 1 проход + ящики) с адаптером `new_to_old`. Вызовов не было (проверено),
# дублировать логику в двух местах ЗАПРЕЩЕНО (догма §85: одна правда).
# Живой путь скана: `do_scan` → `plm_scanner.scan_item_new` → `new_to_old` + `write_item`.
# --- ЕДИНЫЙ ЧИТАТЕЛЬ: своя вложенная копия creo_read (папка самодостаточна) ---
import creo_read as _CR
from plm_creo_parse import (creo_params, family_of, creo_history, creo_mass_props,  # noqa: F401
                            creo_dimensions, creo_features, creo_equations, creo_materials,
                            creo_health, _creo_clean, _e32_decode, _feattype_dict,
                            CREO_TYPES, CREO_VAL_TAG, _RX_PNAME, _RX_PARAM, _RX_ATTR,
                            _RX_INST, _RX_REG, _RX_E32, _RX_DIM_ENTRY, _RX_HIST_SHORT,
                            _CREO_PC_MARK, _FEATTYPE_CACHE)  # V201: вынесено в plm_creo_parse.py

stem = _CR.stem
parse_toc = _CR.parse_toc
real = _CR.real
params = _CR.params
role = _CR.role
user_time = _CR.user_time
last_hist = _CR.last_hist
names = _CR.names
param = _CR.param
compose = _CR.compose
cut_preview = _CR.cut_preview      # V140: вырезка превью — в creo_read (сканер её и вызывает)

from plm_schema import SCHEMA   # V199: DDL вынесена в отдельный модуль



# --- АКТИВНАЯ БАЗА: свежайший опубликованный файл — замены файла не требуется (обходит блокировку по сети) ---
def _base_dir():
    """Папка БОЕВОЙ базы — туда публикует скан и оттуда читает окно.

    🔴 28.10.2026 (владелец: «сканер не работает»): было `return os.path.dirname(DB)`,
    а `DB` считается от ПАПКИ ИНСТРУМЕНТА (`D:\\AI\\tools\\agent\\plm_reader\\db`).
    Читалась же база ЧЕРЕЗ `active_db()` — а он находит БОЕВУЮ на складе
    (`Z:\\PTC\\CREO-START\\plm_reader\\db`). Итог: скан ЧИТАЛ боевую, а ПИСАЛ в локальную
    папку → «скан прошёл, а в базе ничего не изменилось» (замер: прирост +0 во всех таблицах).
    ТЕПЕРЬ публикация идёт В ТУ ЖЕ ПАПКУ, что читает `active_db()`.
    Если боевой базы ещё нет — папка берётся от `active_db()` (он вернёт `DB`, т.е. локальную).
    """
    adb = active_db()
    if adb:
        return os.path.dirname(adb)
    return os.path.dirname(DB)



def _versioned(dbdir=None):
    """Опубликованные versioned-базы plm_reader_ГГГГММДД_ЧЧММСС.db, по возрастанию имени."""
    d = dbdir or _base_dir()
    try:
        return sorted(f for f in os.listdir(d)
                      if re.match(r"^plm_reader_\d{8}_\d{6}\.db$", f))
    except Exception:
        return []


def _network_roots_allowed():
    """Разрешён ли поиск базы на сетевой шаре (Z:/UNC). По умолчанию — НЕТ.

    Этап 2 (15.12.2026, слово владельца): работаем только с ЛОКАЛЬНОЙ базой
    `D:\\AI\\tools\\plm_reader\\db\\`. Сетевую базу ищем лишь при явном флаге
    `PLM_ALLOW_NETWORK_DB=1` (или `PLM_ALLOW_Z=1`).
    """
    return (os.environ.get("PLM_ALLOW_NETWORK_DB") == "1"
            or os.environ.get("PLM_ALLOW_Z") == "1")


def _is_network_root(path):
    """Сетевой ли корень: UNC (`\\\\server\\share`) или диск `Z:` (шара владельца)."""
    p = str(path or "")
    if p.startswith("\\\\") or p.startswith("//"):
        return True
    return os.path.splitdrive(p)[0].upper() == "Z:"


def network_blocked(path):
    """Закрыт ли путь к базе без явного флага (закон §4.2). Дом флага — этот модуль.
    Формы: UNC (`\\\\server\\share`), `//server/...`, `\\?\\Z:`, буква из
    `PLM_NETWORK_DRIVES` (по умолчанию `Z:`). Локальные диски (в т.ч. %TEMP% на C:) — не сеть."""
    p = str(path or "")
    if not p:
        return False
    if _is_network_root(p):
        return not _network_roots_allowed()
    drives = {d.strip().upper().rstrip("\\:") + ":" for d in (os.environ.get("PLM_NETWORK_DRIVES") or "Z:").split(",") if d.strip()}
    drive = os.path.splitdrive(p)[0].upper()
    return drive in drives and not _network_roots_allowed()


def warehouse_db_dir():
    """ПАПКА БАЗЫ РЯДОМ СО СКЛАДОМ: `<корень>\\plm_reader\\db` — для корней из настроек.

    Владелец 27.10.2026: «сделай чтоб читало наконец». База обязана лежать РЯДОМ СО СКЛАДОМ,
    а не в папке инструмента: инструмент можно перенести/обновить — история склада остаётся.
    Считается от корней настроек (`Z:\\PTC\\Work` → `Z:\\PTC\\Work\\plm_reader\\db`,
    `Z:\\PTC\\CREO-START` → `Z:\\PTC\\CREO-START\\plm_reader\\db`). Нет ни одной — ''.
    """
    try:
        roots = scan_config()[0] or DEFAULT_ROOTS
    except Exception:                              # noqa: BLE001
        roots = DEFAULT_ROOTS
    allow_net = _network_roots_allowed()
    for root in roots:
        r = str(root).rstrip("\\")
        if not r:
            continue
        if not allow_net and _is_network_root(r):
            # Этап 2: сетевую базу (Z:/UNC) по умолчанию не ищем и НЕ статим —
            # работаем только с локальной базой проекта.
            continue
        cand = os.path.join(r, "plm_reader", "db")
        if os.path.isdir(cand):
            return cand
    return ""


def _is_plm_db(name):
    """ЭТО ФАЙЛ НАШЕЙ БАЗЫ? Законны ТОЛЬКО две формы: `plm_reader.db` и
    `plm_reader_ГГГГММДД_ЧЧММСС.db`.

    ГРАБЛЯ 27.10.2026: в папке базы лежали ПОСТОРОННИЕ файлы — `plm_reader_before_{ 20261006_121208 }.db`
    и `plm_reader_before_patch_20261005_212954.db` (46 МБ, «памятники» от 05.10). Широкий фильтр
    `f.endswith('.db')` пропускал их, и такой «памятник» мог стать АКТИВНОЙ базой (в нём links
    15 085 против 50 746 в боевой). Отсекаем всё, что не подходит ТОЧНО.
    """
    return bool(re.match(r"^plm_reader(_\d{8}_\d{6})?\.db$", name or ""))


def _db_search_dirs():
    """ГДЕ ИСКАТЬ базу. ГЛАВНАЯ ГРАБЛЯ 27.10.2026: база лежала в ДВУХ папках —
    локальной (`<инструмент>\\db`, 63 МБ, от 24.10) и БОЕВОЙ на складе
    (`Z:\\PTC\\CREO-START\\plm_reader\\db`, 188 МБ, от 27.10). `active_db()` смотрела ТОЛЬКО
    в локальную → страница читала СТАРУЮ базу, где нет ни `arch_dims` (параметров), ни
    свежих связей. Теперь ищем в ОБЕИХ и берём САМУЮ СВЕЖУЮ по времени правки.

    ПОРЯДОК ВАЖЕН: СНАЧАЛА папка склада (боевая), потом локальная. `active_db()` берёт
    свежайшую по mtime, но при равных датах выигрывает ПЕРВАЯ в списке — склад идёт раньше.
    Папка `backup\\` НЕ включается (там копии для отката, не боевые).
    """
    out = []
    allow_net = _network_roots_allowed()
    for d in (warehouse_db_dir(), os.path.dirname(DB), BASE_DIR, os.path.join(HERE, "db")):
        if d and not allow_net and _is_network_root(d):
            continue
        if d and os.path.isdir(d) and d not in out:
            out.append(d)
    # папка базы РЯДОМ СО СКЛАДОМ у КАЖДОГО корня (корней может быть несколько)
    try:
        for root in (scan_config()[0] or []):
            if not allow_net and _is_network_root(root):
                continue
            d = os.path.join(str(root).rstrip("\\"), "plm_reader", "db")
            if os.path.isdir(d) and d not in out:
                out.append(d)
    except Exception:                              # noqa: BLE001
        pass
    return out


def active_db():
    """Путь к АКТИВНОЙ базе.

    🔴 28.10.2026 (владелец: «ПРОШЛИ БЛЯТЬ СУТКИ», «куча сканов, куча баз, а ничего нет»):
    раньше брался **свежайший mtime СРЕДИ ВСЕХ папок** — и ЛОКАЛЬНАЯ копия (`<инструмент>\\db`,
    63 МБ) «затмевала» боевую 1,28-ГБ базу на складе, стоило любой пробе/скану её тронуть.
    Живой факт: проба писала локальную в 16:44, боевая на `Z:` была 16:46 — и читалась ЛОКАЛЬНАЯ,
    поэтому «база не пишет» (в локальной не было свежих данных).

    НОВЫЙ ПОРЯДОК (папка важнее времени):
      1) БОЕВАЯ папка склада (`warehouse_db_dir()`) — если там есть непустая база, берём её
         (свежайший versioned, иначе `plm_reader.db`);
      2) только если боевой папки нет или она пуста — остальные папки (`os.path.dirname(DB)`,
         `BASE_DIR`, локальная `db`), тем же правилом.
    Пустой/битый файл (0 байт) пропускаем.

    🔴🔴 V177 (05.11.2026, владелец: «в основном окне половина не работает» — РАЗБОР):
    БЫЛО: приоритет у СВЕЖАЙШЕГО VERSIONED-файла (`if cand: return max(cand)`), а `plm_reader.db`
    брался только как резерв. ПОСЛЕДСТВИЕ (замер 05.11.2026): `active_db()` возвращал
    `plm_reader_20261105_112131.db` (links 16 141, **built=0**), а окно читало `plm_reader.db`
    (links 31 738, **built=15 597**) ⇒ ПОКАЗ И ДОСТРОЙКА СМОТРЕЛИ В РАЗНЫЕ БАЗЫ:
    граф терял обратные связи (входимость, чертёж, обработку), история падала, списки вполсилы.
    СТАЛО: главный — `plm_reader.db` («последняя копия», её и публикует `_publish`), versioned —
    только резерв (если главного нет). Это и есть ДОГМА «БАЗА — ОДНА».
    """
    if os.environ.get("PLM_DB"):
        return os.environ["PLM_DB"]
    if os.environ.get("PLM_DATA_DIR"):
        return os.path.join(os.environ["PLM_DATA_DIR"], "plm_reader.db")
    if globals().get("_EXPLICIT_BASE"):
        return DB
    dirs = _db_search_dirs()
    for d in dirs:
        cand, main = [], []
        for name in _versioned(d):
            p = os.path.join(d, name)
            try:
                if os.path.getsize(p) > 0:            # 0 байт = недописанный/битый файл
                    cand.append((os.path.getmtime(p), name, p))
            except Exception:                        # noqa: BLE001 — файл исчез между листингом и stat
                pass
        m = os.path.join(d, "plm_reader.db")
        try:
            if os.path.isfile(m) and os.path.getsize(m) > 0:
                main.append((os.path.getmtime(m), "plm_reader.db", m))
        except Exception:                            # noqa: BLE001
            pass
        # 🔴 V177: ГЛАВНЫЙ — `plm_reader.db` (одна база); versioned — только если главного нет
        if main:
            return max(main)[2]                      # `plm_reader.db` В ЭТОЙ папке — ГЛАВНЫЙ
        if cand:
            return max(cand)[2]                      # резерв: свежайший versioned
    return DB


def _rotate(keep=3):
    """Оставить последние `keep` versioned-баз; старые удалить (best-effort — блокировка не мешает)."""
    for name in _versioned()[:-keep]:
        try:
            os.remove(os.path.join(_base_dir(), name))
        except Exception:
            pass


def connect(ro=False, db=None):
    """Соединение с базой. ro=True — ТОЛЬКО ЧТЕНИЕ (PRAGMA query_only): просмотрщик ничего не пишет.
    db — путь базы (для черновика скана); по умолчанию боевая."""
    path = db or active_db()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    t0 = time.time()
    con = sqlite3.connect(path, timeout=30)
    _LOG.emit("db", "INFO", "connect_ro" if ro else "connect",
              int((time.time() - t0) * 1000), True, os.path.basename(path))
    if ro:                                   # просмотр: без миграции/схемы и без записи вовсе
        try:
            con.execute("PRAGMA query_only=ON")
        except Exception:
            pass
        return con
    # 🔴🔴 V156 (владелец: «залипание небольшое на одном и том же месте»): PRAGMA ПО УМОЛЧАНИЮ
    # были `journal_mode=delete` + `synchronous=FULL` + кэш 2 МБ — на СЕТЕВОЙ базе (`Z:`) каждый
    # `commit` ЖДАЛ физической записи на шар ⇒ паузы в прогрессе скана. Замер: база 1366 МБ,
    # journal=delete, synchronous=2, cache=-2000.
    # ТЕПЕРЬ: WAL (запись в отдельный журнал, без блокировки читателей) + synchronous=NORMAL
    # (не ждём fsync на каждый коммит) + кэш 64 МБ. Данные не теряем: WAL безопаснее `delete`,
    # а `NORMAL` гарантирует целостность БАЗЫ (не только скорость).
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        con.execute("PRAGMA cache_size=-65536")     # 64 МБ
        con.execute("PRAGMA temp_store=MEMORY")
        con.execute("PRAGMA busy_timeout=5000")     # V225: единый источник (вместо ручных пауз)
    except Exception:
        pass                                     # не критично: PRAGMA — только ускорение
    # миграция 25.09.2026: старый ключ (model) → ключ по ПУТИ; старые snapshots/links пересоздаём
    try:
        cols = [r[1] for r in con.execute("PRAGMA table_info(snapshots)")]
        if cols and "folder" not in cols:
            shutil.copy2(path, path + ".bak")
            con.execute("ALTER TABLE snapshots ADD COLUMN folder TEXT")
            con.commit()
        elif cols and "hist" not in cols:                 # 25.09: добавили число записей и версию Creo
            con.execute("ALTER TABLE snapshots ADD COLUMN hist INTEGER")
            con.execute("ALTER TABLE snapshots ADD COLUMN creo TEXT")
            con.commit()
        if cols and "created" not in cols:                # 28.09: дата создания файла (ОС)
            con.execute("ALTER TABLE snapshots ADD COLUMN created REAL")
            con.commit()
    except Exception:
        pass
    con.executescript(SCHEMA)
    con.commit()
    # 🔴 V225: ensure_indexes — при инициализации схемы, не на каждом горячем connect()
    ens = getattr(connect, "_ensured", None)
    if ens is None:
        ens = set()
        connect._ensured = ens
    if path not in ens:
        _DBm.ensure_indexes(path)
        ens.add(path)

    # 🔴 V140: ПРИЗНАК ПРОИСХОЖДЕНИЯ СВЯЗИ — 'real' (прочитана из файла) / 'built' (достроена по базе).
    # Владелец: «ГЛАВНОЕ: либо одно править, либо другое!» — если связь неверна, по `origin` видно,
    # ЧТО править: сканер ('real') или достроитель ('built').
    # ⚠️ МИГРАЦИЯ СТОИТ ПОСЛЕ `executescript(SCHEMA)`: на новой базе таблиц ещё НЕТ, и `ALTER`
    # падал с `no such table: main.links` (живой прогон 28.10.2026). Добавляем, только если нет колонки.
    try:
        for _tbl, _col in (("links", "origin"), ("derived", "origin")):
            _c = [r[1] for r in con.execute("PRAGMA table_info(%s)" % _tbl)]
            if _c and _col not in _c:
                con.execute("ALTER TABLE %s ADD COLUMN %s TEXT DEFAULT 'real'" % (_tbl, _col))
                con.commit()
        # 🔴 04.11.2026 (спека владельца): `links.kind` — ВИД СВЯЗИ (состав / чертёж / исполнение /
        # мануфактуринг / входимость). РАНЬШЕ вид был свален в `source`, и «чертёж→модель» было
        # не отличить от состава. У `derived` колонка `kind` есть — теперь и у `links`.
        # Кардинальность 1:N (у модели 2–4 чертежа) через `qty` НЕ выражается — вид решает.
        for _tbl, _col, _typ in (("snapshots", "file_name", "TEXT"), ("snapshots", "file_ext", "TEXT"),
                                 ("snapshots", "version", "INTEGER"), ("snapshots", "file_version", "INTEGER"),
                                 ("links", "kind", "TEXT"), ("family", "source", "TEXT"),
                                 ("history", "ts_int", "INTEGER")):
            _c = [r[1] for r in con.execute("PRAGMA table_info(%s)" % _tbl)]
            if _c and _col not in _c:
                con.execute("ALTER TABLE %s ADD COLUMN %s %s" % (_tbl, _col, _typ))
                con.commit()
        # 🔴🔴 V154 ШАГ B: МИГРАЦИЯ `materials` — добавить колонки нового сканера.
        # Старая база имеет `materials(mtype, density)`, а `scanner_write` пишет `n_props`/`system`
        # ⇒ БЫЛО `table materials has no column named n_props` ⇒ таблица ПУСТАЯ (замер: 0 строк).
        # `CREATE TABLE IF NOT EXISTS` существующую таблицу не меняет — нужен `ALTER ... ADD COLUMN`.
        _mc = [r[1] for r in con.execute("PRAGMA table_info(materials)")]
        if _mc:
            for _col, _typ in (("n_props", "INTEGER"), ("system", "INTEGER"),
                               ("mtype", "TEXT"), ("density", "REAL")):
                if _col not in _mc:
                    con.execute("ALTER TABLE materials ADD COLUMN %s %s" % (_col, _typ))
                    con.commit()
    except Exception as _e:
        # грабля §83: НЕ молчать — иначе признак «исчезнет» без объяснения
        try:
            log("origin: миграция не удалась: %s" % _e)
        except Exception:
            pass
    return con


def search_params(words, limit=500):
    """V125: ПОИСК ПО ПАРАМЕТРАМ (таблица `params`): модель, у которой параметр содержит слово.

    Владелец: «искать по имени файла + по всем параметрам моделей и сборок + исполнениям».
    Ищем по `params.value` И `params.name` (например «ГОСТ 11738» найдёт деталь, у которой
    параметр NAME_2 = 'ГОСТ 11738-72', даже если имя файла нечитаемое). Возвращает список
    словарей {model, path, name, type, value}.
    """
    ws = [w for w in (words or []) if w]
    if not ws:
        return []
    try:
        con = connect(ro=True)
    except Exception:                  # noqa: BLE001
        return []
    try:
        conds, args = [], []
        for w in ws:
            like = "%" + w + "%"
            conds.append("(value LIKE ? OR name LIKE ? OR model LIKE ?)")
            args += [like, like, like]
        sql = ("SELECT DISTINCT model, path, name, type, value FROM params WHERE "
               + " AND ".join(conds) + " ORDER BY model LIMIT ?")
        return [{"model": r[0], "path": r[1], "name": r[2], "type": r[3], "value": r[4]}
                for r in con.execute(sql, args + [int(limit)])]
    except Exception:                  # noqa: BLE001
        return []
    finally:
        try:
            con.close()
        except Exception:              # noqa: BLE001
            pass


def model_params(path_or_model, limit=2000):
    """V132: ВСЕ параметры модели — [(имя, тип, значение)] для карточки/окна.

    ГЛАВНАЯ ГРАБЛЯ (владелец: «где мои параметры? висит твой паспорт»): параметры в БОЕВОЙ
    базе лежат в `arch_dims` (`{model, arch_date, dims}` = JSON `{"d26": 27.19, ...}`) и в
    `arch_dim_ch` (история). Таблица `params` создаётся только НОВЫМ сканом — в старой базе
    её НЕТ, и окно показывало «параметров нет». Теперь читаем ОБА источника:
      1) `arch_dims` по ИМЕНИ модели (как HTML) — основной путь;
      2) таблицу `params` по ПУТИ (если база собрана новым сканом) — как дополнение.
    `path_or_model` принимает И путь файла, И имя модели (что дали — то и ищем).
    """
    try:
        con = connect(ro=True)
    except Exception:                  # noqa: BLE001
        return []
    out = []
    seen = set()
    # Стем модели (как `_norm` в plm_graph): `din912-m4x20.prt.1` -> `DIN912-M4X20`.
    # В engine своей `_norm` нет — считаем здесь, чтобы не тянуть plm_graph (цикл импортов).
    def _stem(x):
        s = str(x or "").strip()
        low = s.lower()
        for suf in (".prt.", ".asm.", ".prt", ".asm", ".drw."):
            i = low.find(suf)
            if i > 0:
                return s[:i].upper()
        return s.upper()

    try:
        # 1) arch_dims: параметры по ИМЕНИ модели (JSON-словарь)
        mdl = _stem(str(path_or_model).split("\\")[-1])
        try:
            row = con.execute("SELECT dims FROM arch_dims WHERE model=? "
                              "ORDER BY arch_date DESC LIMIT 1", (mdl,)).fetchone()
            if row and row[0]:
                d = json.loads(row[0])
                if isinstance(d, dict):
                    for k, v in list(d.items())[:int(limit)]:
                        kk = str(k)
                        if kk in seen:
                            continue
                        seen.add(kk)
                        out.append((kk, "число" if isinstance(v, (int, float)) else "строка", v))
        except Exception:              # noqa: BLE001
            pass
        # 2) params: полный набор от нового скана (по пути, затем по имени)
        for col, val in (("path", path_or_model), ("model", mdl)):
            if len(out) >= int(limit):
                break
            try:
                for r in con.execute(
                        "SELECT name, type, value FROM params WHERE %s=? ORDER BY name LIMIT ?"
                        % col, (val, int(limit))):
                    if r[0] in seen:
                        continue
                    seen.add(r[0])
                    out.append((r[0], r[1], r[2]))
            except Exception:          # noqa: BLE001 — таблицы params может не быть
                pass
        return out[:int(limit)]
    finally:
        try:
            con.close()
        except Exception:              # noqa: BLE001
            pass


def model_family(model, limit=5000):
    """V127: СЕМЕЙСТВО модели: исполнения (со СВОИМ родителем — таблица бывает многоуровневой)
    и родитель самой модели (если она исполнение).

    Возвращает {"children": [(исполнение, родитель)], "parent": ""}. Владелец: «связи
    фемили-линкс» + «есть многоуровневые таблицы семейств» — поэтому отдаём и РОДИТЕЛЯ каждого
    исполнения, а не плоский список.
    """
    try:
        con = connect(ro=True)
    except Exception:                  # noqa: BLE001
        return {"children": [], "parent": ""}
    try:
        kids = [(r[0], r[1]) for r in con.execute(
            "SELECT instance, generic FROM family WHERE generic=? ORDER BY instance LIMIT ?",
            (model, int(limit)))]
        par = con.execute("SELECT generic FROM family WHERE instance=? LIMIT 1",
                          (model,)).fetchone()
        return {"children": kids, "parent": (par[0] if par else "")}
    except Exception:                  # noqa: BLE001
        return {"children": [], "parent": ""}
    finally:
        try:
            con.close()
        except Exception:              # noqa: BLE001
            pass
_RX_HIST_FULL = re.compile(
    rb"user_name\x00.{0,4}?\x00\xe0\x00modif_time\x00\xe2"
    rb"tm_sec\x00(.)tm_min\x00(.)tm_hour\x00(.)tm_mday\x00(.)tm_mon\x00(.)tm_year\x00(.)"
    rb".{0,40}?(?:rev_string\x00(.{0,12}?)\x00)?"
    rb".{0,200}?" + re.escape(_CREO_PC_MARK) + rb"([^']{0,60})'"
    rb".{0,60}?Proe_version\x00([^\x00]{0,20})", re.S)


def model_history(model, limit=500):
    """V126: ИСТОРИЯ ПРАВОК модели из базы: [{ts, user, computer, creo, rev}] — «кто и когда».

    Владелец: «+ что когда правилось и кем (имя компьютера + юзер)». Берём из таблицы `history`
    (её наполняет скан из файла: `user_name`, «Наименование компьютера: 'X'», `modif_time`,
    `Proe_version`). Возвращает свежие записи последними.
    """
    try:
        con = connect(ro=True)
    except Exception:                  # noqa: BLE001
        return []
    try:
        return [{"ts": r[0], "user": r[1], "computer": r[2], "creo": r[3], "rev": r[4]}
                for r in con.execute(
                    "SELECT ts, user, computer, creo, rev FROM history WHERE model=? "
                    "ORDER BY rowid DESC LIMIT ?", (model, int(limit)))]
    except Exception:                  # noqa: BLE001
        return []
    finally:
        try:
            con.close()
        except Exception:              # noqa: BLE001
            pass


def who_edited(model, limit=50):
    """V126: КТО правил модель (сводка по компьютерам): [(компьютер, записей, последняя дата)]."""
    try:
        con = connect(ro=True)
    except Exception:                  # noqa: BLE001
        return []
    try:
        return [(r[0], r[1], r[2]) for r in con.execute(
            "SELECT computer, COUNT(*), MAX(ts) FROM history WHERE model=? AND computer != '' "
            "GROUP BY computer ORDER BY COUNT(*) DESC LIMIT ?", (model, int(limit)))]
    except Exception:                  # noqa: BLE001
        return []
    finally:
        try:
            con.close()
        except Exception:              # noqa: BLE001
            pass


# ═════════════════════════════════════════════════════════════════════════════
# [V141-ВРЕМЕННО] 5 НОВЫХ ЧИТАТЕЛЕЙ — нормализация по СУЩНОСТЯМ
#
#   ⚠️ ЭТОТ БЛОК ВРЕМЕННЫЙ. УДАЛИТЬ при переходе на `scanner_new.py`
#      (см. план в `STRATEGY_PLM.md` §0.0.6, этапы 2–4).
#      Причина, почему пока здесь: `engine.py` ещё кормит окно
#      (`plm_toolwin.py` зовёт `scan_item`), поэтому новый сканер вводится
#      ПОСТЕПЕННО, без разрыва бесшовного обновления.
#
#   Куда переедет: `scanner_new.py` (1 чтение + 1 проход + ящики).
#   Каноны: §167/§174 (масса) · §173 (номинал) · §171 (типы) · §174 (уравнения).
#   Пишут в СВОИ таблицы: mass_props·dimensions·features·equations·materials.
#   `params` — только для ПРОЧИХ параметров.
#
#   ПРАВИЛО ДОМА (владелец, 30.10.2026): пояснение «почему так» — в код;
#   открытия/грабли/ошибки — В СКИЛЛ, не в код.
# ═════════════════════════════════════════════════════════════════════════════
_PRO_MP_NAMES = (
    "PRO_MP_MASS", "PRO_MP_VOLUME", "PRO_MP_AREA", "PRO_MP_DENSITY", "PRO_MP_SOURCE",
    "PRO_MP_COGX", "PRO_MP_COGY", "PRO_MP_COGZ", "PRO_MP_CSYS", "PRO_MP_INERTIA_ORIGIN",
    "PRO_MP_IXX", "PRO_MP_IXY", "PRO_MP_IXZ", "PRO_MP_IYY", "PRO_MP_IYZ", "PRO_MP_IZZ",
    *(f"PRO_MP_TRF_{a}{b}" for a in (1, 2, 3, 4) for b in (1, 2, 3)),
    "PRO_MP_ALT_MASS", "PRO_MP_ALT_VOLUME", "PRO_MP_ALT_AREA",
    "PRO_MP_ALT_COGX", "PRO_MP_ALT_COGY", "PRO_MP_ALT_COGZ", "PRO_MP_ALT_CSYS",
    "PRO_MP_ALT_INERTIA_ORIGIN",
    "PRO_MP_ALT_IXX", "PRO_MP_ALT_IXY", "PRO_MP_ALT_IXZ",
    "PRO_MP_ALT_IYY", "PRO_MP_ALT_IYZ", "PRO_MP_ALT_IZZ",
)


def model_health(model):
    """V127: ЗДОРОВЬЕ модели из базы: {regen, reg_status, inactive, geom_rev} или {}."""
    try:
        con = connect(ro=True)
    except Exception:                  # noqa: BLE001
        return {}
    try:
        r = con.execute("SELECT regen, reg_status, inactive, geom_rev FROM health WHERE model=? "
                        "LIMIT 1", (model,)).fetchone()
        if not r:
            return {}
        return {"regen": r[0], "reg_status": r[1], "inactive": r[2], "geom_rev": r[3]}
    except Exception:                  # noqa: BLE001
        return {}
    finally:
        try:
            con.close()
        except Exception:              # noqa: BLE001
            pass


def bad_health(limit=500):
    """V127: «БОЛЬНЫЕ» файлы — требуют регенерации. [(model, regen, inactive)] для окна."""
    try:
        con = connect(ro=True)
    except Exception:                  # noqa: BLE001
        return []
    try:
        return [(r[0], r[1], r[2]) for r in con.execute(
            "SELECT model, regen, inactive FROM health WHERE regen != '' AND regen != 'ok' "
            "ORDER BY model LIMIT ?", (int(limit),))]
    except Exception:                  # noqa: BLE001
        return []
    finally:
        try:
            con.close()
        except Exception:              # noqa: BLE001
            pass


def health_summary():
    """V127: СВОДКА здоровья: {total, ok, bad, inactive} — сколько файлов проверено/больны."""
    try:
        con = connect(ro=True)
    except Exception:                  # noqa: BLE001
        return {}
    try:
        total = con.execute("SELECT COUNT(*) FROM health").fetchone()[0]
        ok = con.execute("SELECT COUNT(*) FROM health WHERE regen='ok'").fetchone()[0]
        bad = con.execute("SELECT COUNT(*) FROM health WHERE regen != '' AND regen != 'ok'").fetchone()[0]
        inact = con.execute("SELECT COUNT(*) FROM health WHERE inactive > 0").fetchone()[0]
        return {"total": total, "ok": ok, "bad": bad, "inactive": inact}
    except Exception:                  # noqa: BLE001
        return {}
    finally:
        try:
            con.close()
        except Exception:              # noqa: BLE001
            pass


# --- ЗАМОК СКАНА: один писатель на общую базу (файл рядом с базой) ---
LOCK_FILE = os.path.join(os.path.dirname(DB), "plm.lock")
LOCK_STALE_SEC = 180


def _machine_name():
    """Имя компьютера, сделавшего запись (V110). Windows: COMPUTERNAME; иначе hostname.
    Нужно для колонки «КОМП/ЮЗЕР» в истории файла — автор из паспорта Creo часто пуст."""
    import socket
    return (os.environ.get("COMPUTERNAME") or os.environ.get("HOSTNAME")
            or socket.gethostname() or "?").strip() or "?"


def _lock_owner():
    import socket
    return {"machine": os.environ.get("COMPUTERNAME") or socket.gethostname(),
            "user": os.environ.get("USERNAME") or os.environ.get("USER") or "?",
            "pid": os.getpid(), "ts": time.time()}


def _pid_alive(pid):
    """ЖИВ ли процесс с таким PID (V166). Нужно, чтобы фантомный замок от УПАВШЕГО
    скана не держал машину LOCK_STALE_SEC (180 с), показывая «идёт скан».
    Windows: OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION); иначе — os.kill(pid, 0).
    Чужой PID на другой машине проверить нельзя → считаем живым (не навредить).
    """
    try:
        pid = int(pid)
    except Exception:
        return False
    if pid <= 0 or pid == os.getpid():
        return True                                  # свой PID — считаем живым
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            k32 = ctypes.windll.kernel32
            h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not h:
                return False                         # процесса нет — открыть не удалось
            try:
                code = wintypes.DWORD()
                if k32.GetExitCodeProcess(h, ctypes.byref(code)):
                    return code.value == STILL_ACTIVE
                return True
            finally:
                k32.CloseHandle(h)
        os.kill(pid, 0)                              # POSIX: сигнал 0 = проверка живости
        return True
    except ProcessLookupError:
        return False
    except Exception:
        return True                                  # не смогли проверить — не трогаем чужой скан


def lock_status():
    """(занят, текст). Нет/битый/протухший замок = свободно.

    🔴🔴 V166 (04.11.2026, владелец: «сканер не работает»): ДОБАВЛЕНА ПРОВЕРКА ЖИВОГО PID.
    Живой случай: скан упал (PID 20144 мёртв), а `plm.lock` остался → новый скан из окна
    не мог занять замок ВЕСЬ LOCK_STALE_SEC (180 с), окно писало «Занято: идёт скан»,
    прогресс стоял. Владелец видел «сканер не работает». Теперь: если владелец замка
    ТОЙ ЖЕ машины и его PID МЁРТВ — замок сразу считается протухшим (не ждём 180 с).
    """
    try:
        with open(LOCK_FILE, "r", encoding="utf-8") as f:
            info = json.load(f)
    except Exception:
        return False, ""
    ts = float(info.get("ts") or 0)
    if time.time() - ts > LOCK_STALE_SEC:
        return False, ""                        # протух по времени — владелец, похоже, упал
    # V166: владелец ТОЙ ЖЕ машины, но процесс мёртв → замок фантомный, снимаем сразу.
    _mine_machine = (str(info.get("machine") or "").strip().lower()
                     == (os.environ.get("COMPUTERNAME") or "").strip().lower())
    if _mine_machine and info.get("pid") and not _pid_alive(info.get("pid")):
        return False, ""
    return True, "идёт скан на %s с %s (пользователь %s)" % (
        info.get("machine", "?"), time.strftime("%H:%M", time.localtime(ts)), info.get("user", "?"))


def lock_acquire():
    """Атомарно занять замок. (True,'') либо (False, текст «занято»)."""
    try:
        os.makedirs(os.path.dirname(LOCK_FILE), exist_ok=True)
    except Exception:
        pass
    for _ in range(2):
        try:
            with open(LOCK_FILE, "x", encoding="utf-8") as f:
                json.dump(_lock_owner(), f)
            return True, ""
        except FileExistsError:
            busy, txt = lock_status()
            if busy:
                return False, txt
            try:
                os.remove(LOCK_FILE)            # забрать протухший и повторить
            except Exception:
                return False, "замок занят: не удалось отобрать протухший"
        except Exception as e:
            return False, "нет доступа к замку: %s" % e
    return False, "замок занят"


def lock_heartbeat():
    try:
        with open(LOCK_FILE, "w", encoding="utf-8") as f:
            json.dump(_lock_owner(), f)
    except Exception:
        pass


def lock_release():
    try:
        with open(LOCK_FILE, "r", encoding="utf-8") as f:
            mine = int(json.load(f).get("pid") or -1) == os.getpid()
    except Exception:
        mine = True
    if mine:
        try:
            os.remove(LOCK_FILE)
        except Exception:
            pass


def lock_force_release():
    """V159: СНЯТЬ ЗАМОК ПРИНУДИТЕЛЬНО (кнопка окна, когда скан «висит»).

    🔴 Зачем: `lock_release()` намеренно снимает ТОЛЬКО свой замок (чужой скан трогать нельзя).
    Но если процесс упал/закрыт крестиком, замок остаётся до `LOCK_STALE_SEC` (часы!) и владелец
    видит «идёт скан на <машина>» на СВОЁМ же зависшем скане. Здесь — осознанное действие
    владельца: показать, КТО держал замок, и снять его.

    Возврат: (был_замок: bool, текст_кто_держал).
    """
    busy, txt = lock_status()
    try:
        if os.path.isfile(LOCK_FILE):
            os.remove(LOCK_FILE)
    except Exception as e:                        # noqa: BLE001
        return busy, "не удалось снять: %s" % e
    log("lock: снят принудительно (держал: %s)" % (txt or "никто"))
    return busy, txt


# --- ПУБЛИКАЦИЯ: боевая база меняется только целиком и атомарно ---
def _backup_dir():
    """Папка бэкапов — РЯДОМ С БОЕВОЙ БАЗОЙ (не в папке инструмента, если база на складе).

    ГРАБЛЯ 27.10.2026: бэкапы копились в `D:\\...\\plm_reader\\db\\backup`, а боевая база жила
    на складе — при переносе инструмента бэкапы «терялись». Теперь папка считается от ТОЙ базы,
    которую реально читает инструмент (`active_db()`), с запасным вариантом — папка `DB`.
    """
    try:
        live = active_db()
        if live and os.path.isfile(live):
            return os.path.join(os.path.dirname(live), "backup")
    except Exception:                            # noqa: BLE001
        pass
    return os.path.join(os.path.dirname(DB), "backup")


def _rotate_backups(keep=BACKUP_KEEP):
    """Оставить последние `keep` бэкапов базы в db\\backup; старые удалить (best-effort).
    Бэкапы больше не копятся бесконечно (грабля 30.09.2026: db\\backup дорос до 2 ГБ).

    🔴🔴 V175 (05.11.2026, владелец: «сколько база весит?» — ЗАМЕР: 124 ГБ!):
    Раньше чистились ТОЛЬКО `plm_reader_*.db`, а `pre_migrate_*.db` (бэкап ПЕРЕД миграцией,
    их делает `plm_database.migrate`) НЕ ЧИСТИЛИСЬ ВООБЩЕ.
    Последствие: миграция запускается при КАЖДОМ скане (V174) → на каждый скан бэкап ~11 ГБ;
    замер: 5 файлов `pre_migrate_*` = 55 ГБ, а всего на складе 124 ГБ баз.
    ЛЕЧЕНИЕ: чистим ОБА семейства (`plm_reader_*`, `pre_migrate_*`), оставляя свежие.
    """
    try:
        bdir = _backup_dir()
        if not os.path.isdir(bdir):
            return 0
        removed = 0
        # V199: ротируем ВСЕ семейства бэкапов (plm_reader_* и pre_*: pre_migrate/
        # pre_repair/pre_compact/pre_normalize) — раньше чистились лишь два, копились ГБ.
        files = sorted(f for f in os.listdir(bdir)
                       if f.endswith(".db") and
                       (f.startswith("plm_reader_") or f.startswith("pre_")))
        for old in files[:max(0, len(files) - keep)]:
            try:
                os.remove(os.path.join(bdir, old))
                removed += 1
            except Exception:
                pass
        if removed:
            log("backup: удалено старых копий %d (plm_reader + pre_migrate), оставлено %d" % (removed, keep))
        return removed
    except Exception:
        return 0


def _publish(draft, to_mirror=True):
    """Публикация БЕЗ замены файла: пишем НОВЫЙ versioned-файл — открытые файлы на шаре не мешают.

    `to_mirror=False` — НЕ копировать в зеркала (обычный инкрементальный скан: зеркало обновляем
    только после ПОЛНОГО скана, настройка `mirror_full_only`)."""
    import shutil
    # 🔴 V191: ГЕЙТ КАЧЕСТВА `links` ПЕРЕД ПУБЛИКАЦИЕЙ — само-связи (parent == child) запрещены.
    # Модель не может состоять сама из себя: такие строки портят входимость и граф.
    # Черновик грязный → НИЧЕГО не публикуем (бэкап/копии не создаются), владелец чинит и повторяет.
    try:
        import sqlite3 as _sq
        _cc = _sq.connect(draft)
        try:
            _ns = _cc.execute(
                "SELECT COUNT(*) FROM links WHERE lower(parent) = lower(child)").fetchone()[0]
        except _sq.Error:
            _ns = 0
        finally:
            _cc.close()
        if _ns:
            log("publish: ОТКАЗ — в черновике %d само-связей links (parent==child)" % _ns)
            print("ПУБЛИКАЦИЯ ОТМЕНЕНА: в черновике %d само-связей в links "
                  "(повторите скан или очистите черновик)" % _ns)
            return None
    except Exception as _e:                      # noqa: BLE001
        log("publish: проверка links не удалась (%s) — продолжаю" % _e)
    # 🔴 ГЕЙТ правила дисков (§4.2, дом флага `network_blocked` — engine.py:1158; раньше
    # гейт был только в читалках/воркерах, напр. plm_web_api.py:108): публикация — только
    # в локальную базу (`BASE_DIR`) или тестовую песочницу %TEMP%. Адресат вне
    # (Z:/UNC, `D:\PTC\CREO-LOCAL-SETUP\TEMP\test_plm.db` из-за чужого TMPDIR) —
    # честный ERROR в журнал и НИКАКОЙ попытки записи.
    import tempfile
    live = active_db()
    _tmp_home = os.environ.get("TEMP") or tempfile.gettempdir()
    if network_blocked(live) or not (
            os.path.normcase(os.path.dirname(live)) == os.path.normcase(BASE_DIR)
            or os.path.normcase(live).startswith(os.path.normcase(_tmp_home))):
        log("publish: ERROR — адресат вне локальной базы (правило дисков): %s" % live, op="publish")
        return None
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    d = _base_dir()
    os.makedirs(d, exist_ok=True)
    # ГДЕ ЖИВЁТ БОЕВАЯ БАЗА. ГРАБЛЯ 27.10.2026 (вторая половина той же ошибки): `DB` берётся из
    # настроек (`db_dir`), а он БЫЛ ПУСТ → `DB` = локальная папка инструмента, а `active_db()`
    # читала БОЕВУЮ на складе. Публикация обновляла ЛОКАЛЬНЫЙ `plm_reader.db`, а читали СКЛАДСКОЙ
    # → «последняя копия» оставалась «памятником» от 05.10, и рассинхрон не лечился никогда.
    # Теперь «последняя копия» пишется РЯДОМ С ТОЙ БАЗОЙ, ОТКУДА ВЗЯТА ОСНОВА (`prev`), — тогда
    # и публикация, и чтение всегда смотрят в ОДНУ папку.
    try:                                         # бэкап текущей активной базы
        prev = active_db()
        if os.path.isfile(prev):
            bdir = _backup_dir()
            os.makedirs(bdir, exist_ok=True)
            shutil.copy2(prev, os.path.join(bdir, "plm_reader_%s.db" % ts))
    except Exception as e:
        log("backup fail: %s" % e)
    _rotate_backups()                            # окно последних N бэкапов (не копим бесконечно)
    ver = os.path.join(d, "plm_reader_%s.db" % ts)
    shutil.copy2(draft, ver)                     # НОВЫЙ файл — существующее не заменяем
    log("publish: новая база %s" % ver)
    # «ПОСЛЕДНЯЯ КОПИЯ» = `plm_reader.db` РЯДОМ С БОЕВОЙ. Атомарная замена (tmp+rename), чтобы
    # читатели не увидели полуфайл. Боевой источник остаётся версионным файлом.
    try:
        live_dir = os.path.dirname(prev) if (prev and os.path.isfile(prev)) else d
        main_db = active_db()
        tmp_main = main_db + ".tmp%d" % os.getpid()
        shutil.copy2(ver, tmp_main)
        os.replace(tmp_main, main_db)            # атомарная подмена
        log("publish: обновлён %s" % main_db)
    except Exception as e:                       # noqa: BLE001 — открытый файл на шаре не должен рушить скан
        try:
            if os.path.isfile(tmp_main):
                os.remove(tmp_main)
        except Exception:                        # noqa: BLE001
            pass
        log("publish: не удалось обновить %s (%s)" % (main_db, e))
    _rotate(3)
    try:                                         # ЗЕРКАЛА (другой диск): копия свежей базы
        if to_mirror:
            mirror_published(ver)
        else:
            log("mirror: пропущено (зеркало только после полного скана)")
    except Exception as e:
        log("mirror FAIL: %s" % e)               # зеркало не должно рушить уже опубликованный скан
    return main_db


def scan_to_base(roots, max_mb=8, limit=120, depth=None, progress_cb=None, stop_cb=None, full=False,
                 param_cfg=None, exclude=None, recurse=None, latest_only=None, remember=False,
                 walk_cb=None):
    """СКАН С ЗАЩИТОЙ: замок → скан в ЛОКАЛЬНЫЙ черновик → публикация (бэкап + подмена).

    🔴 `walk_cb(n_found, dp)` (30.10.2026) — ПРОГРЕСС ОБХОДА СКЛАДА. Без него окно вешало
    «ищу файлы…» на ВСЁ время обхода (70 000 файлов — минуты), и владелец не видел, что скан жив.
    Врезано сквозной нитью: worker(окно) → scan_to_base → do_scan → collect_stat.
    Раньше `scan_to_base` его не принимал ВООБЩЕ ⇒ сигнал `walk` не шёл никогда.

    🔴 `remember=False` ПО УМОЛЧАНИЮ (28.10.2026): корни скана (`meta.roots`) пишет ТОЛЬКО окно.
    Было так: `do_scan(remember=True)` по умолчанию, а `scan_to_base` этот флаг НЕ пробрасывал,
    поэтому ЛЮБАЯ проба/CLI, звавшая `scan_to_base`, затирала `meta.roots` техническими путями.
    Живой след в боевой базе: `["Z:\\PTC\\CREO-START\\plm_reader\\db"]` вместо корней владельца —
    и окно после этого сканировало папку с базой («0 моделей, ничего нет»).

    Боевая база не меняется до успешного завершения; при любом сбое остаётся прежней.
    recurse/latest_only=None → берутся из settings\\settings.json (настройки работают и в CLI).
    """
    import shutil
    import tempfile
    import threading
    # V140: настройки читаем ВСЕГДА (раньше `_cfg` создавался только внутри `if` — медиа-параметры
    # ниже упали бы с NameError, если `recurse`/`latest_only` переданы явно).
    _cfg = _settings_json()
    if recurse is None:
        recurse = bool(_cfg.get("recurse", True))
    if latest_only is None:
        latest_only = bool(_cfg.get("latest_only", True))
    # ПРЕВЬЮ СОБИРАЕТ СКАНЕР (V140, §96.1.1). Галочка — СУЩЕСТВУЮЩАЯ `graph_media`
    # (новых настроек НЕ заводим, §96.3.2). Кириллица в ключах настроек не нужна.
    # 🔴 ЖИВОЙ БАГ (28.10.2026, найден владельцем: «сканер не работает НИ в обычном, НИ в
    # "перечитать всё"»): здесь стояло `media_dir_for(db)`, но переменной `db` в `scan_to_base`
    # НЕТ → NameError на КАЖДОМ скане. Лечение: `media_dir_for()` без аргумента — она сама
    # берёт активную базу через `active_db()`.
    _want_media = bool(_cfg.get("graph_media", True))
    _media_mode = str(_cfg.get("graph_image_mode") or "auto")
    _media_dir = media_dir_for() if _want_media else None
    ok, info = lock_acquire()
    if not ok:
        return {"error": info, "busy": True}          # окно покажет «Занято: …»
    stop_hb = threading.Event()

    def _hb():
        while not stop_hb.wait(30):
            lock_heartbeat()

    threading.Thread(target=_hb, daemon=True).start()
    draft = os.path.join(tempfile.gettempdir(), "plm_reader_draft_%d.db" % os.getpid())
    published = False
    try:
        src = active_db()
        # V132 ЗАЩИТА ОТ ПОТЕРИ БАЗЫ (владелец: «а у кого-то уже есть база данных, нужно
        # продолжить её»): скан обязан ПРОДОЛЖАТЬ существующую базу, а не начинать с нуля.
        # Если активная база не найдена (или пустая), а где-то рядом ЕСТЬ непустая база —
        # берём ЕЁ как основу, иначе накопленная история молча обнулилась бы.
        if not (os.path.isfile(src) and os.path.getsize(src) > 0):
            best = None
            for _d in _db_search_dirs():
                try:
                    for _f in os.listdir(_d):
                        if not _f.endswith(".db") or _f.endswith("-journal"):
                            continue
                        _p = os.path.join(_d, _f)
                        try:
                            _sz = os.path.getsize(_p)
                        except Exception:              # noqa: BLE001
                            continue
                        if _sz > 0 and (best is None or os.path.getmtime(_p) > os.path.getmtime(best)):
                            best = _p
                except Exception:                      # noqa: BLE001
                    pass
            if best:
                log("scan: активная база пуста/не найдена → продолжаю с %s" % best)
                src = best
        if os.path.isfile(src) and os.path.getsize(src) > 0:
            shutil.copy2(src, draft)                  # работаем на локальной копии активной базы
            log("scan: база-основа %s (%d МБ)"
                % (os.path.basename(src), os.path.getsize(src) // 1048576))
        else:
            log("scan: база-основа НЕ найдена — скан начнёт новую (истории ещё нет)")
        # правила параметров изменились → принудительно ПЕРЕЧИТАТЬ всё и запомнить подпись
        sig = json.dumps(param_cfg or {}, sort_keys=True, ensure_ascii=False) + "|" + PARSER_TAG
        eff_full = bool(full)
        sig_changed = False
        try:
            c0 = connect(db=draft)
            try:
                try:
                    r0 = c0.execute("SELECT v FROM meta WHERE k='param_sig'").fetchone()
                except Exception:
                    r0 = None
                # 🔴 28.10.2026 (владелец: «ОПЯТЬ СКАН НА ПОЛ ЧАСА»): РАНЬШЕ здесь стояло
                # `eff_full = True` — любое расхождение подписи правил параметров ФОРСИРОВАЛО ПОЛНЫЙ
                # скан, то есть перечитывание ВСЕХ 40 883 файлов (18 минут) БЕЗ ВЕДОМА владельца.
                # Живой факт: в логе `param_sig changed → полный скан` 4 раза за сутки, каждый скан
                # 1080-1136 с, тогда как обычный проход — 1.5-2.4 с.
                # ТЕПЕРЬ: расхождение только СООБЩАЕТСЯ (лог + поле `sig_changed` в результате) —
                # окно показывает предупреждение и предлагает нажать «перечитать всё».
                # ПОЛНЫЙ СКАН — ТОЛЬКО ПО ГАЛОЧКЕ `full=True`, как и просил владелец (§96.3.2:
                # режимы задаются галочками, а не вторым кодом).
                if (r0[0] if r0 else None) != sig:
                    sig_changed = True
                    log("param_sig changed → правила параметров другие (полный скан НЕ форсируется; "
                        "нужна галочка «перечитать всё»)")
                c0.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
                c0.execute("INSERT OR REPLACE INTO meta VALUES ('param_sig', ?)", (sig,))
                c0.commit()
            finally:
                c0.close()
        except Exception:
            pass
        res = do_scan(roots, max_mb, limit, depth, progress_cb, stop_cb, eff_full, db=draft,
                      walk_cb=walk_cb,
                      param_cfg=param_cfg, exclude=exclude, recurse=recurse, latest_only=latest_only,
                      media_dir=_media_dir, media_mode=_media_mode, remember=remember)
        try:
            res["sig_changed"] = sig_changed      # окно покажет: «правила параметров изменились»
        except Exception:
            pass
        _publish(draft, to_mirror=(eff_full or not mirror_full_only()))
        published = True
        res["published"] = True
        # 🔴🔴 V174 (05.11.2026): МИГРАЦИЯ СХЕМЫ — К ОПУБЛИКОВАННОЙ БАЗЕ.
        # ЖИВОЙ ДЕФЕКТ (найден проверкой базы 05.11.2026): скан берёт «базу-основу»
        # ДО того, как миграция обновления поправила активную ⇒ в ЧЕРНОВИК копируется
        # СТАРАЯ схема, и публикация ОТКАТЫВАЕТ миграцию. Замер: все базы имели `schema=2`,
        # хотя лог писал `update: схема БД {'from': 2, 'to': 4}`.
        # ЛЕЧЕНИЕ: после публикации применяем `migrate()` к НОВОЙ активной базе — тогда
        # схема (4) и данные (чистка следов V167) живут в реальной боевой базе.
        # Идемпотентно: если схема уже актуальна — `migrate()` вернёт «не нужна».
        try:
            import plm_database as _DBm
            _newdb = active_db()
            # ⚠️ V175: вызываем ТОЛЬКО если схема реально старее — иначе `migrate()` сделает
            # лишний бэкап 11 ГБ на КАЖДОМ скане (замер 05.11.2026: 5 бэкапов pre_migrate = 55 ГБ).
            if _DBm.schema_version(_newdb) != _DBm.SCHEMA_VERSION:
                _vv = _DBm.migrate(_newdb, quiet=True)
                if isinstance(_vv, tuple) and _vv[0] != _vv[1]:
                    log("scan: схема опубликованной базы %s -> %s" % _vv)
                res["schema"] = _vv
        except Exception as _e:                      # noqa: BLE001
            log("scan: миграция опубликованной базы не удалась: %s" % _e)
        # 🔴🔴 V142 (30.10.2026, владелец: «нужен способ обновлять после скана и связи, и
        # графсвязи»): ПОСЛЕ публикации базы АВТОМАТИЧЕСКИ обновляем производные:
        #   ② достройка обратных связей (plm_build_links) → links/derived (origin='built')
        #   ③ граф-построитель (plm_graph_build)          → graph_nodes/graph_edges/graph_metrics
        # Это НЕ скан (сканер ничего не строит) — отдельные ноги конвейера, запускаются по порядку.
        # Ошибка любой ноги НЕ роняет скан: база уже опубликована, пишем в лог.
        try:
            _cfg2 = _settings_json()
            if bool(_cfg2.get("post_scan_build_links", True)):
                import plm_build_links as _BL
                _r1 = _BL.build()
                res["built_links"] = sum((_r1.get("by_kind") or {}).values())
                log("после скана: достройка связей → %s" % (_r1.get("by_kind") or {}))
        except Exception as e:
            log("после скана: достройка связей FAIL: %s" % e)
        try:
            _cfg3 = _settings_json()
            if bool(_cfg3.get("post_scan_build_graph", True)):
                import plm_graph_build as _GB
                _r2 = _GB.build()
                res["graph_nodes"] = _r2.get("nodes", 0)
                res["graph_edges"] = _r2.get("edges", 0)
                log("после скана: граф → узлов %d, рёбер %d за %.2f с"
                    % (_r2.get("nodes", 0), _r2.get("edges", 0), _r2.get("secs", 0.0)))
        except Exception as e:
            log("после скана: граф FAIL: %s" % e)
        _LOG.emit("scanner", "ACTION", "scan_done", 0, True, str(res)[:120])
        return res
    except Exception as e:
        log("scan_to_base ERROR: %s" % e)
        _LOG.emit("scanner", "ERROR", "scan", 0, False, str(e))
        return {"error": str(e), "published": False}
    finally:
        stop_hb.set()
        lock_release()
        if published:
            try:
                if os.path.isfile(draft):
                    os.remove(draft)
            except Exception:
                pass
        else:
            log("draft kept (publish failed): %s" % draft)   # скан не потерян


def inventory(roots, max_mb=8, store=True, max_depth=None):
    """СТРОЕНИЕ СКЛАДА (быстро, секунды): папки/подпапки, файлы, модели — и сразу в базу `folders`.

    Считаем ТРИ разные вещи, чтобы цифры не путались (V35):
      папок  — сколько каталогов обойдено;
      файлов — сколько файлов моделей (.prt/.asm/.drw и копии версий) ЛЕЖИТ на диске;
      изделий— сколько РАЗНЫХ моделей (без дублей версий .1/.2/...): имя без номера версии.
    """
    t0 = time.time()
    rows, folders, files, models = [], 0, 0, 0
    seen_models = set()
    for root in roots:
        root = os.path.abspath(root)
        if not os.path.isdir(root):
            continue
        for dp, dirs, fs in os.walk(root):
            rel0 = os.path.relpath(dp, root)
            d0 = 0 if rel0 == "." else rel0.count(os.sep) + 1
            if max_depth is not None and d0 > max_depth:
                dirs[:] = []
                continue
            folders += 1
            rel = os.path.relpath(dp, root)
            depth = 0 if rel == "." else rel.count(os.sep) + 1
            m = 0
            for f in fs:
                if not MODEL.search(f):
                    continue
                m += 1
                seen_models.add(stem(f))      # без номера версии — изделие одно
            models += m
            files += len(fs)
            rows.append((dp, os.path.dirname(dp), depth, m, len(fs)))
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if store:
        con = connect()
        try:
            con.execute("DELETE FROM folders")
            con.executemany("INSERT INTO folders (path,parent,depth,models,files,seen) VALUES (?,?,?,?,?,?)",
                            [(r[0], r[1], r[2], r[3], r[4], now) for r in rows])
            con.commit()
        finally:
            con.close()
    items = len(seen_models)
    print("строение склада: папок %d · изделий %d (без копий версий) · файлов моделей %d (с копиями версий) "
          "· прочих файлов в папках %d (за %.1f с)%s"
          % (folders, items, models, files - models, time.time() - t0,
             " → в базу folders" if store else ""),
          flush=True)
    return folders, files


def log_stats(tail_lines=40, scan_bytes=4 * 1024 * 1024):
    """Статистика ЛОГА для окна «Лог» (V159).

    Файл `engine.log` доходит до сотен МБ (живой: 166 МБ, 888 261 строка), поэтому ЦЕЛИКОМ его
    читать нельзя — окно повисло бы. Читаем ХВОСТ (`scan_bytes` с конца) и считаем по нему:
    общее число строк/ошибок и РАЗБИВКУ ОШИБОК ПО ТИПАМ (что именно падает и сколько раз).

    Возврат: {"path", "mb", "lines", "errors", "types": [(тип, сколько)], "tail": [строки]}
    """
    out = {"path": LOG, "mb": 0.0, "lines": 0, "errors": 0, "types": [], "tail": []}
    if not os.path.isfile(LOG):
        return out
    try:
        size = os.path.getsize(LOG)
        out["mb"] = size / 1048576.0
        with open(LOG, "rb") as f:
            if size > scan_bytes:
                f.seek(size - scan_bytes)
                f.readline()                      # добить неполную строку
            raw = f.read().decode("utf-8", errors="ignore")
        lines = [l for l in raw.split("\n") if l.strip()]
        out["lines"] = len(lines)
        errs = [l for l in lines if "ERROR" in l]
        out["errors"] = len(errs)
        cnt = {}
        for l in errs:
            key = l.split("  ERROR ", 1)
            if len(key) == 2:
                body = key[1]
                # тип = часть после последнего ": " (обычно текст исключения); иначе — до 60 знаков
                t = body.rsplit(": ", 1)[-1].strip() if ": " in body else body
                t = t[:60] if len(t) > 60 else t
            else:
                t = l[:60]
            if not t:
                t = "(пусто)"
            cnt[t] = cnt.get(t, 0) + 1
        out["types"] = sorted(cnt.items(), key=lambda x: -x[1])[:60]
        out["tail"] = lines[-tail_lines:]
    except Exception:
        pass
    return out


def log_clear(keep_tail=2000):
    """Обрезать лог, оставив последние `keep_tail` строк (V159, кнопка «Очистить лог»).

    🔴 Зачем не «удалить»: лог — единственный след причин сбоя. Полное удаление стирает улики;
    оставляем хвост, чтобы свежие события были видны и после чистки.
    """
    try:
        if not os.path.isfile(LOG):
            return 0
        with open(LOG, "rb") as f:
            size = os.path.getsize(LOG)
            if size > 4 * 1024 * 1024:
                f.seek(size - 4 * 1024 * 1024)
                f.readline()
            raw = f.read().decode("utf-8", errors="ignore")
        lines = [l for l in raw.split("\n") if l.strip()][-keep_tail:]
        with open(LOG, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        log("log: очищен, оставлено строк %d" % len(lines))
        return len(lines)
    except Exception:
        return 0


def _scan_unchanged(old, size, mtime, ctime):
    """V216: «файл НЕ изменился» по строке `snapshots` (old) и ФС (size/mtime/ctime).

    ТОЧНОЕ сравнение — БЕЗ прежней «слепой зоны» `abs(old_mtime - mtime) < 1.0`, из-за которой
    перезаписанный файл с тем же размером и сдвигом времени < 1 с молча пропускался
    (владелец: «сканер пропускает обновлённые на диске файлы»). Здесь: `size` и `mtime`
    сверяются точно (±1e-3), плюс учитывается `created`, если он сохранён с обеих сторон.
    Пустые/нулевые `old[9]`/`old[10]` (размер/время не записаны) ⇒ файл ОБЯЗАТЕЛЬНО
    перечитывается (не считаем «неизменным»).
    """
    if not old:
        return False
    try:
        osz, omt = old[9], old[10]
    except Exception:
        return False
    if osz in (None, "", 0) or omt in (None, "", 0):
        return False
    try:
        if int(osz) != int(size):
            return False
        if abs(float(omt) - float(mtime)) >= 1e-3:
            return False
    except Exception:
        return False
    try:
        ocr = old[11]
        if ocr not in (None, "", 0) and ctime not in (None, 0):
            if abs(float(ocr) - float(ctime)) >= 1e-3:
                return False
    except Exception:
        pass
    return True


def do_scan(roots, max_mb, limit, depth=None, progress_cb=None, stop_cb=None, full=False, db=None,
            walk_cb=None,
            param_cfg=None, exclude=None, recurse=True, latest_only=True,
            media_dir=None, media_mode="auto", remember=True):
    """Скан в базу `db` (по умолчанию боевая). Обычно зовётся через scan_to_base — в черновик.
    recurse/latest_only — настройки «с подпапками» и «только последние версии» (работают в главном скане).

    🔴 28.10.2026 (владелец: «опять сканер не работает»): `media_dir`/`media_mode` — ФИКСИРОВАННЫЕ
    ПАРАМЕТРЫ, а не имена из чужой области видимости. Было так: в `scan_to_base` заводились
    `_media_dir`/`_media_mode`, а использовались здесь, в `do_scan` — РАЗНЫЕ функции, имя не видно →
    `NameError: name '_media_dir' is not defined` на КАЖДОМ новом/изменённом файле. `new=0, mod=0`
    (скан «не работает»), а причина молча уходила в лог строкой `ERROR <path>: name '_media_dir' is
    not defined`. `py_compile` и смоук этого НЕ видят: имя, отсутствующее в области видимости,
    ловится только ВЫЗОВОМ. Значения по умолчанию (None/auto) сохраняют старое поведение CLI.

    🔴🔴 V159 (03.11.2026) — ТА ЖЕ ГРАБЛЯ ПОВТОРИЛАСЬ С `_cfg`: правки V154/V156 завели в
    `scan_to_base` переменную `_cfg`, а использовали её ЗДЕСЬ (строки с `scanner_new`,
    `scanner_extra`, `write_mentions`) — `NameError: name '_cfg' is not defined` на КАЖДОМ файле.
    ЖИВОЙ ЛОГ: **510 663** таких ошибок, «НЕ ПРОЧИТАНО 18847 ФАЙЛОВ». ЛЕЧЕНИЕ: читаем настройки
    ЗДЕСЬ, в своей области видимости (как и должно быть).
    """
    _cfg = _settings_json()               # V159: настройки В СВОЕЙ функции (не из чужой!)
    # V216: опция «сверять содержимое файлов при совпадении даты и размера» (по умолчанию выкл.).
    _verify_hash = bool(_cfg.get("scan_verify_hash", False))
    t0 = time.time()
    roots = as_roots(roots)               # строка-корень = ОДИН корень (иначе обход всего диска)
    lim = float("inf") if (limit or 0) <= 0 else limit      # --limit 0 = без предела по времени
    files_stat = collect_stat(roots, max_mb, depth, exclude, recurse, walk_cb=walk_cb)
    _LOG.emit("scanner", "ACTION", "scan_start", 0, True, "файлов к скану: %d" % len(files_stat))
    # 🔴🔴 V217 (17.11.2026, владелец: «всегда читать ВСЕ итерации .1, .2, .3…»):
    # ЗДЕСЬ стоял `if latest_only: files_stat = _filter_latest(files_stat)` — из обхода
    # выпадали ВСЕ версии изделия, кроме старшей (замер 17.11.2026: отсечено 1 309 файлов
    # из 60 749). Правка в `.prt.6` при существующем `.prt.7` не видна НИКОГДА.
    # ТЕПЕРЬ: скан обходит и сверяет ВСЕ итерации Creo. Галочка `latest_only` остаётся
    # ТОЛЬКО фильтром ПОКАЗА списка в окне; хранение 2–3 последних версий на диске
    # регулирует ИСКЛЮЧИТЕЛЬНО механизм Purge (`purge_keep`), а не скан.
    total = len(files_stat)
    _iter_total = sum(1 for _p, _, _, _ in files_stat
                      if _VER_RE.match(os.path.basename(_p)))
    codes = {stem(os.path.basename(p)) for p, _, _, _ in files_stat}
    fstems = defaultdict(set)
    for p, _, _, _ in files_stat:
        fstems[os.path.dirname(p)].add(stem(os.path.basename(p)))
    con = connect(db=db)
    try:
        # V216: ключ кэша — НОРМАЛИЗОВАННЫЙ путь (`os.path.normcase`): на Windows/сети регистр
        # пути не должен решать, «нашлась» ли запись. Раньше ключом был путь «как в базе» —
        # после выравнивания регистра имён (V193–V215) расхождение пути могло ломать сверку.
        prev = {}
        for _r in con.execute(
                "SELECT path,volume,material,name,designation,rev,author,revdate,role,size,mtime,created "
                "FROM snapshots"):
            try:
                prev[os.path.normcase(_r[0])] = _r
            except Exception:
                continue
        # V216: хранилище SHA-256 (в таблице `meta`, ключ `sha:<путь>`) — только при включённой опции.
        _sha_store = {}
        if _verify_hash:
            try:
                _sha_store = {r[0]: r[1] for r in con.execute(
                    "SELECT k,v FROM meta WHERE k LIKE 'sha:%'")}
            except Exception:
                _sha_store = {}
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        done = new = mod = skipped = 0
        new_iter = 0              # V217-D: из `new` — сколько файлов являются итерациями Creo (.1/.2/…)
        _iter_pruned = 0          # V217-A: отсечено итераций фильтром «только последние» (теперь ВСЕГДА 0)
        seen = set()
        seen_paths = set()        # V176: ВСЕ пути, что скан реально видел (для чистки пропавших)
        seen_der = set()          # модели, у которых связи «из чего» уже почищены (у имени много файлов)
        seen_derp = set()         # пары (изделие, основа, вид) — чтобы не плодить дубли
        seen_prop = set()         # модели, у которых свойства уже почищены (V139, канал prop)
        seen_propp = set()        # тройки (изделие, свойство, значение) — без дублей
        n = 0
        n_err = 0                 # 🔴 28.10.2026: сколько файлов НЕ прочитано (scan_item упал).
        # Без этого счётчика поломка разбора невидима: скан возвращал `new=0, mod=0`, окно писало
        # «готов», а причина уходила в лог. Живой случай: `NameError: _media_dir` на 2728 файлах.
        stopped = False
        _last_commit = time.time()          # V155: коммит по ВРЕМЕНИ (не по счётчику) — сеть Z:
        # 🔴🔴 04.11.2026: ПАРАЛЛЕЛЬНАЯ ЗАПИСЬ — ОТМЕНЕНА (мой провал, честно).
        # ПОПЫТКА: поток-писатель с ОТДЕЛЬНЫМ соединением (`connect(db=db)`).
        # ЖИВОЙ РЕЗУЛЬТАТ: ДЕДЛОК — главный поток держит транзакцию (`UPDATE snapshots …` +
        # `prev`-выборка), поток ждёт блокировку SQLite ⇒ оба стоят, база не растёт
        # (замер: 2 076 файлов, дальше ноль, процесс «живой», CPU не тратится).
        # ВЫВОД: SQLite — ОДИН писатель. Параллелить запись ВТОРЫМ соединением НЕЛЬЗЯ.
        # СТАЛО: БАТЧИНГ — копим данные и пишем пачкой (меньше транзакций = быстрее),
        # запись остаётся в ГЛАВНОМ потоке (без гонок). Смысл владельца («писать параллельно
        # чтению») достигается тем, что коммит идёт РЕЖЕ, а не вторым потоком.
        # 🔴🔴 V217-B (гонка «обход ↔ сохранение»): главный цикл идёт по СПИСКУ, который разрешено
        # ДОПОЛНЯТЬ. Когда основные файлы обработаны, делаем хвостовой проход по папкам скана и
        # дописываем в список файлы, сохранённые КОНСТРУКТОРОМ во время скана (mtime >= t0 - 2.0),
        # которых не было в `seen_paths` или у которых size/mtime изменились уже ПОСЛЕ чтения.
        # Их обрабатывает ТОТ ЖЕ цикл — без дублирования 400 строк разбора.
        _scan_list = list(files_stat)
        _main_n = len(_scan_list)
        _seen_stat = {}           # V217-B: normcase(путь) -> (size, mtime) на момент чтения
        _tail_done = False

        def _tail_candidates():
            """V217-B: контрольный проход по затронутым папкам (только чтение метаданных)."""
            _cut = t0 - 2.0
            # 🔴 V217-B: предел РАЗМЕРА — это `max_mb`, а НЕ `lim`! В `do_scan` `lim` — предел
            # ВРЕМЕНИ скана в секундах. Живой баг: при `--limit 60` все файлы >60 байт отсекались.
            _size_lim = max_mb * 1_000_000
            _known = {os.path.normcase(_p) for _p, _, _, _ in _scan_list}
            _extra = []
            for _d in {os.path.dirname(_p) for _p, _, _, _ in _scan_list}:
                try:
                    _it = os.scandir(_d)
                except OSError:
                    continue
                try:
                    for _e in _it:
                        try:
                            if not _e.is_file() or not MODEL.search(_e.name):
                                continue
                            _p = os.path.join(_d, _e.name)
                            if exclude and excluded(_p, exclude):
                                continue
                            _st = _e.stat()
                            if _st.st_size > _size_lim or _st.st_mtime < _cut:
                                continue
                            _nk = os.path.normcase(_p)
                            _was = _seen_stat.get(_nk)
                            if _was is not None and int(_was[0]) == _st.st_size \
                                    and abs(float(_was[1]) - _st.st_mtime) < 1e-3:
                                continue          # прочитан и НЕ менялся после чтения
                            if _nk in _known and _was is None:
                                continue          # в списке, но ещё не обработан (быть не должно)
                            _extra.append((_p, _st.st_size, _st.st_mtime, _st.st_ctime))
                        except OSError:
                            continue
                finally:
                    try:
                        _it.close()
                    except Exception:
                        pass
            return _extra

        for _i, (path, size, mtime, ctime) in enumerate(_scan_list):
            # V217-B: хвостовой проход запускаем ПОСЛЕ последнего файла основного списка.
            # Было `_i == _main_n` — при индексах 0…n-1 это условие НЕ ВЫПОЛНЯЛОСЬ НИКОГДА,
            # и файлы, сохранённые во время скана, терялись (поймано регресс-тестом V217).
            if _i + 1 == _main_n and not _tail_done:
                _tail_done = True
                _tail = _tail_candidates()
                if _tail:
                    _scan_list.extend(_tail)
                    total += len(_tail)
                    _iter_total += sum(1 for _p, _, _, _ in _tail
                                       if _VER_RE.match(os.path.basename(_p)))
                    log("scan: хвостовой проход — добрано %d файл(ов), сохранённых во время скана"
                        % len(_tail))
            if time.time() - t0 > lim:
                break
            if stop_cb and stop_cb():
                stopped = True
                break
            n += 1
            seen_paths.add(path)              # V176: запомнили — этот путь скан видел
            _seen_stat[os.path.normcase(path)] = (size, mtime)   # V217-B: снимок для хвостового прохода
            s = stem(os.path.basename(path))
            old = prev.get(os.path.normcase(path))       # V216: сверка по нормализованному пути
            _skip = (not full) and _scan_unchanged(old, size, mtime, ctime)
            if _skip and _verify_hash:
                # V216: «сверять содержимое» — SHA-256 файла против сохранённого в `meta`.
                # Нет записи хэша (первый прогон с опцией) или хэш иной ⇒ файл читаем.
                _nk = os.path.normcase(path)
                try:
                    _h = _sha256_file(path)
                except OSError:
                    _h = None
                _skip = bool(_h is not None and _sha_store.get("sha:" + _nk) == _h)
            if _skip:
                skipped += 1                     # НЕ изменился (размер+время[+хэш]) — НЕ читаем и не трогаем
                if old[11] is None or float(old[11] or 0) <= 0:   # дозаполнить «Создан» (без чтения файла)
                    try:
                        con.execute("UPDATE snapshots SET created=? WHERE path=?", (ctime, path))
                    except Exception:
                        pass
                if progress_cb and n % 25 == 0:
                    progress_cb(n, total, new + mod, skipped)   # V160: реальные числа
                continue
            try:
                # V140: превью собирает СКАНЕР из тех же байтов (`media`), файл второй раз НЕ читается.
                # `media_dir` берётся от ПАПКИ базы; если превью не нужны — см. настройку `graph_media`.
                # ═══════════════════════════════════════════════════════════════════════
                # 🔴🔴 ЭТАП 1 (V160, 03.11.2026): ОДИН СКАНЕР — `plm_scanner`.
                # БЫЛО (двойной разбор, 2.5× медленнее): `scan_item` (старый) + `scanner_plm`
                # (новый) по ТЕМ ЖЕ байтам, плюс `scanner_write` — и всё это под флагами
                # `scanner_new` / `scanner_extra`, которые «временно» жили с 30.10.
                # СТАЛО: ровно ОДНО чтение файла → ящики нового сканера → `new_to_old` (для
                # `it[...]` ниже) → `write_item` (в свои таблицы). Флаги УДАЛЕНЫ.
                # ═══════════════════════════════════════════════════════════════════════
                # 🔴🔴 04.11.2026 (владелец: «чтение не должно столько занимать, а писаться в базу
                # может ПАРАЛЛЕЛЬНО»): ЗАПИСЬ В БАЗУ ВЫНЕСЕНА В ОТДЕЛЬНЫЙ ПОТОК.
                # ЗАМЕР (150 живых файлов): разбор 15.2 мс/файл + запись 9.4 мс/файл = 24.6.
                # Запись = 38 % времени и НЕ зависит от чтения ⇒ пока поток Б пишет файл N,
                # главный поток уже РАЗБИРАЕТ файл N+1. Итог: время прогона ≈ max(разбор, запись).
                # ⚠️ SQLite: у потока СВОЁ соединение (одно на поток — иначе «recursive use»).
                import plm_scanner as _SN
                _boxes = _SN.scan_item_new(path, getattr(_SN, "FEATTYPE", {}),
                                           pdes=(param_cfg or {}).get("pdes"),
                                           pname=(param_cfg or {}).get("pname"))
                if _boxes is None:                  # файл не прочитан (пустой/большой)
                    raise IOError("plm_scanner: файл не прочитан")
                it = _SN.new_to_old(path, _boxes)
                if con is not None:
                    _SN.write_item(con, path, _boxes)
                if _verify_hash and _boxes.get("_raw") is not None:
                    # V216: запомнить SHA-256 прочитанного файла (байты уже в руках — второй раз НЕ читаем).
                    try:
                        _h = _hashlib_media.sha256(_boxes["_raw"]).hexdigest()
                        _nk = os.path.normcase(path)
                        _sha_store["sha:" + _nk] = _h
                        con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", ("sha:" + _nk, _h))
                    except Exception:
                        pass
            except Exception as e:
                n_err += 1
                log("ERROR %s: %s" % (path, e))
                continue
            diffs = []
            # 🔴🔴 V160.6 (владелец: «база раздулась до 48 ГБ, тесты ничего не стоят»):
            # ПРИ `full=True` ЖУРНАЛ НЕ ПОПОЛНЯЕМ. ЗАМЕР: 5 полных сканов подряд дали
            # `changes` 399 → 754 → 1109 → 1464 → 1819 (ровно +355 за прогон), потому что
            # полный скан ПРИНУДИТЕЛЬНО перечитывает файлы и ЛЮБОЕ расхождение считает «правкой».
            # Но это НЕ правка человека — это наш же повторный разбор. Журнал должен отражать
            # изменение ФАЙЛА, а не факт перескана. При `full` идём веткой «без записи в журнал»
            # (файл всё равно попадёт в `changes` при РЕАЛЬНОМ изменении на обычном скане).
            if full:
                # При полном скане: считаем файл прочитанным, но в `changes` НЕ пишем.
                if old is None:
                    new += 1
                    if _VER_RE.match(os.path.basename(path)):
                        new_iter += 1
                else:
                    mod += 1
                diffs = None                     # сигнал «в `changes` не пишем»
            # V110: ИМЯ КОМПЬЮТЕРА ОБЯЗАТЕЛЬНО. Автор из паспорта Creo часто пуст или служебный
            # («USER», «ADMIN») — тогда владельцу непонятно, «кто». Подставляем машину, сделавшую
            # запись: `COMPUTERNAME` (Windows) или hostname. Своё имя НЕ трогаем (реальные ZEH116,
            # FENICS, GORSHKOV сохраняются).
            who_rec = (it["author"] or "").strip()
            if not who_rec or who_rec.upper() in ("USER", "ADMIN", "?"):
                who_rec = _machine_name()
            if diffs is not None and old:
                if abs(float(old[1] or 0) - float(it["volume"] or 0)) >= 0.5:
                    diffs.append("объём %d→%d" % (old[1] or 0, it["volume"] or 0))
                for key, idx in (("material", 2), ("name", 3), ("designation", 4),
                                 ("rev", 5), ("author", 6), ("revdate", 7), ("role", 8)):
                    a, b = old[idx] or "", it[key]
                    if str(a) != str(b):
                        diffs.append("%s: %s→%s" % (key, a or "-", b or "-"))
                if diffs:
                    con.execute("INSERT INTO changes (item,rev,kind,descr,who,ts) VALUES (?,?,?,?,?,?)",
                                (path, it["rev"], "modify", "; ".join(diffs), who_rec, now))
            elif diffs is not None:
                con.execute("INSERT INTO changes (item,rev,kind,descr,who,ts) VALUES (?,?,?,?,?,?)",
                            (path, it["rev"], "new", "первая запись паспорта", who_rec, now))
            # 🔴 V217-D: СЧЁТЧИКИ новых/изменённых для ОБЫЧНОГО скана. Раньше `new`/`mod`
            # увеличивались ТОЛЬКО в ветке `full` — поэтому обычный скан в сводке всегда писал
            # «новых 0, изменённых 0» (живой симптом владельца 17.11.2026), хотя файлы читались.
            if diffs is not None:
                if old is None:
                    new += 1
                    if _VER_RE.match(os.path.basename(path)):
                        new_iter += 1
                else:
                    mod += 1
            # ГЛАВНАЯ ГРАБЛЯ 27.10.2026 — ПОЧЕМУ «СКАН НЕ РАБОТАЛ» (владелец: «скан не работает»).
            # Было `INSERT ... snapshots VALUES (17 знаков ?)` БЕЗ списка колонок. SQLite в такой
            # форме требует значения для ВСЕХ колонок таблицы. А в боевой базе `snapshots` имеет
            # 18 колонок: кто-то (НЕ наш код — в доме 0 вхождений слова `pdata`) добавил колонку
            # `pdata` (склейка «имя | параметры», заполнена у 12 956 из 47 289 записей).
            # Итог: `table snapshots has 18 columns but 17 values were supplied` → скан падал
            # КАЖДЫЙ раз, черновик не публиковался, база не менялась.
            # ТЕПЕРЬ пишем СПИСКОМ КОЛОНОК: скан работает и на базе с чужой колонкой, и без неё,
            # а `pdata` не затирается (её значение остаётся как было — мы её не трогаем).
            # 🔴 V160: снапшот пишет `plm_scanner.write_item` (одно место!) — здесь НЕ дублируем.
            # Храним только `changes`/`derived`/`links`/`params` (их `write_item` не касается).
            # 🔴 V137: пишем ВСЕ родители наследования (`derived_all`: MERGE_BASE_PART + ref_part_tab),
            # а не только первого. Замер 28.10.2026: у `500-55-500-ящик-верх-форма.prt.1` — 5 родителей.
            _dall = list(it.get("derived_all") or [])
            if not _dall and (it.get("base") or ""):
                _dall = [(it.get("base"), it.get("dkind", ""))]        # совместимость: старое поле
            if _dall or it.get("copy_from"):        # изделие ← заготовка/отливка/зеркало/КОПИЯ
                if s not in seen_der:               # у одного имени несколько файлов — чистим ОДИН раз,
                    con.execute("DELETE FROM derived WHERE child=? AND source='plm_tree'", (s,))
                    seen_der.add(s)                 # иначе последний файл затирал связи предыдущих
                _pairs = list(_dall) + [(it.get("copy_from") or "", "копия")]
                for b, k in _pairs:
                    if not b:
                        continue
                    bb = stem(b)
                    if bb.lower() == (s or "").lower():
                        continue                # «скопирована от себя» (save-as с переименованием) — не связь
                    dk = (s, bb, k)
                    if dk not in seen_derp:
                        seen_derp.add(dk)
                        con.execute("INSERT INTO derived (child,base,kind,source) VALUES (?,?,?,?)",
                                    (s, bb, k, "plm_tree"))
            # 🔴 V139: НАСЛЕДОВАНИЕ СВОЙСТВА — канал `prop`. Родителя-МОДЕЛИ НЕ строим (скилл §7),
            # но данные пишем: свойство видно в системе, а граф по нему не «связывает» модели.
            _props = list(it.get("props_all") or [])
            if _props:
                if s not in seen_prop:
                    con.execute("DELETE FROM props WHERE child=? AND source='plm_tree'", (s,))
                    seen_prop.add(s)
                for pname, pval in _props:
                    if not pname or pname.upper() == (s or "").upper():
                        continue
                    pk = (s, pname, pval)
                    if pk not in seen_propp:
                        seen_propp.add(pk)
                        con.execute("INSERT INTO props (child,prop,value,source) VALUES (?,?,?,?)",
                                    (s, pname, pval, "plm_tree"))
            if s not in seen:                       # связи код-родителя чистим ОДИН раз
                con.execute("DELETE FROM links WHERE parent=? AND source='plm_tree'", (s,))
                # 🔴 V160.4 (владелец: «база раздулась до 48 ГБ»): `mentions` чистим ЗДЕСЬ ЖЕ.
                # ЗАМЕР приёмки: без этой строки повторный скан давал рост `links` +52 строки
                # (строки `mentions` копились, старые не сносились — был только INSERT).
                con.execute("DELETE FROM links WHERE parent=? AND source='mentions'", (s,))
                seen.add(s)
            # 🔴 ГРАБЛЯ 28.10.2026 (владелец: «у дин912 связей 5»): связи `plm_tree` пишутся по
            # ВХОЖДЕНИЮ ИМЕНИ В БАЙТЫ файла. Для .prt/.drw это ЛОЖЬ: имя другой детали лежит там
            # как ЗНАЧЕНИЕ ПАРАМЕТРА или комментарий, а не как состав. ДОКАЗАНО на живом файле:
            # `din931.prt.1` (3 МБ) содержит `DIN912` 2 раза — внутри `..._DIN912-UNC\x00...`,
            # то есть в ПАРАМЕТРЕ таблицы семейства. Отсюда рождалась «связь» DIN931 → DIN912,
            # и у DIN912 из 5 «связей» реальной была ОДНА (сборка SCREWS_VZ).
            # Состав по вхождению имени бывает ТОЛЬКО у СБОРОК (.asm): там имена компонентов
            # действительно записаны. Для деталей/чертежей канал `plm_tree` не пишем вовсе —
            # настоящий состав даёт `asm_comp` (структура файла).
            is_asm = ".asm" in path.lower()
            if is_asm:
                for child, qty in it["refs"].items():
                    _cc = _CR.canon_model(child)      # V196: канон имени ребёнка
                    if not _cc or _cc == _CR.canon_model(s):
                        continue                      # обрывок/само-связь не пишем
                    if (s, _cc) in seen:
                        continue
                    seen.add((s, _cc))
                    con.execute("INSERT INTO links (parent,child,qty,source,kind) VALUES (?,?,?,?,?)",
                                (s, _cc, qty, "plm_tree", "состав"))
            else:
                # деталь/чертёж: вхождение имени — не состав. Пишем отдельным источником `mentions`,
                # чтобы данные НЕ терялись (видно в SQL), но в состав/граф по умолчанию не попадали.
                # 🔴 28.10.2026 (владелец: «ММ-ПАРТ — это шаблон либо действующий либо прошлый, я его
                # могу внести в настройки исключений»): ШАБЛОНЫ в `mentions` НЕ пишем. Замер:
                # `127_53_01.prt.1` дал ЧЕТЫРЕ строки `-> MM_PART [mentions]` — это шаблонная деталь,
                # стоит в каждом файле, связью не является. Список — общий `_NOT_PARENTS` (там же
                # `MM_ASSY`, `SBORKA_MM/MFG`, `MFG_NC`), чтобы правило было ОДНО на весь движок.
                # 🔴 V154 ШАГ C (владелец: «делай все шаги»): `mentions` — 44 871 строка = 39% базы,
                # в граф НЕ идёт (нагрузка на транзакции/бэкап). Настройка `write_mentions`
                # (по умолчанию TRUE — поведение НЕ меняется; FALSE — шум не пишется).
                _wment = bool(_cfg.get("write_mentions", True))
                for child, qty in (it["refs"].items() if _wment else ()):
                    if str(child).upper() in _NOT_PARENTS:
                        continue
                    _cc = _CR.canon_model(child)      # V196: канон имени ребёнка
                    if not _cc or _cc == _CR.canon_model(s):
                        continue
                    if (s, _cc) in seen:
                        continue
                    seen.add((s, _cc))
                    con.execute("INSERT INTO links (parent,child,qty,source,kind) VALUES (?,?,?,?,?)",
                                (s, _cc, qty, "mentions", "упоминание"))
            # СВЯЗИ ИЗ СТРУКТУРЫ ФАЙЛА (эта сессия): состав .asm и модели .asm-обработки. Идут своим
            # источником `asm_comp`, а «имя по вхождению» остаётся как было (`plm_tree`) — их видно
            # отдельно в SQL, поэтому связь можно ПРОВЕРИТЬ, а не верить ей (грабля «приёмка по строкам»).
            parts = it.get("parts") or []
            if parts:
                con.execute("DELETE FROM links WHERE parent=? AND source='asm_comp'", (s,))
                for child, _role, qty in parts:
                    _cc = _CR.canon_model(child)      # V196: канон имени ребёнка
                    if not _cc or _cc == _CR.canon_model(s):
                        continue
                    con.execute("INSERT INTO links (parent,child,qty,source,kind) VALUES (?,?,?,?,?)",
                                (s, _cc, qty or 1, "asm_comp", _role or "состав"))
            # 🔴🔴 04.11.2026 (спека владельца): ЧЕРТЁЖ → МОДЕЛЬ и МАНУФАКТУРИНГ → ИЗДЕЛИЕ.
            # Каналы ЧИТАЮТСЯ сканером (`_boxes["links"]["model_names"]` и `["ref_models"]`),
            # а в `links` НЕ писались — потому в базе не было ни пары `drw`.
            # ① чертёж→модель: `model_names`/`Model_refs` (замер 890 файлов, у модели 2–4 чертежа → 1:N);
            # ② MFG→изделие: `ref_model_info` (замер 766 из 1 317).
            _lk = ((_boxes or {}).get("links") or {})
            _dwg = [x for x in (_lk.get("model_names") or []) if x]
            _mfg = [x for x in (_lk.get("ref_models") or []) if x]
            if _dwg or _mfg:
                con.execute("DELETE FROM links WHERE parent=? AND source IN ('dwg','mfg')", (s,))
                for _ch in _dwg:
                    _cc = _CR.canon_model(_ch)        # V196: канон (снять .PRT/.ASM, обрывки)
                    if not _cc or _cc == _CR.canon_model(s):
                        continue
                    con.execute(
                        "INSERT INTO links (parent,child,qty,source,kind) VALUES (?,?,?,?,?)",
                        (s, _cc, 1, "dwg", "чертёж"))
                for _ch in _mfg:
                    _cc = _CR.canon_model(_ch)
                    if not _cc or _cc == _CR.canon_model(s):
                        continue
                    con.execute(
                        "INSERT INTO links (parent,child,qty,source,kind) VALUES (?,?,?,?,?)",
                        (s, _cc, 1, "mfg", "мануфактуринг"))
            # ── V125: ВСЕ ПАРАМЕТРЫ МОДЕЛИ (имя + тип + значение) и ТАБЛИЦА СЕМЕЙСТВА ─────────────
            # Владелец: «хранить как все параметры детали, так и все параметры исполнения, тогда
            # связи будут реальные и выводиться будут без плясок». Пишем по ПУТИ файла (как snapshots).
            cp = it.get("cparams") or []
            con.execute("DELETE FROM params WHERE path=?", (path,))
            # 🔴🔴 04.11.2026 (владелец: «объём базы не должен быть диким, уменьшить в 1.5 раза»):
            # ЗАМЕР: `params` = 34.2 строки/файл, из них ≈18 — ПУСТЫЕ (`~пусто`, объявленная схема).
            # Закон владельца «хранить всё» соблюдаем, но СПОСОБ дешевле: пустые имена пишем
            # ОДНОЙ строкой-списком (`__EMPTY__`), а не 18 отдельных строк.
            # Заполненные параметры — как были, по строке на имя (они нужны для поиска).
            _filled = [(n, t, v) for n, t, v in cp if v and v != "~пусто"]
            _empty = [n for n, t, v in cp if not v or v == "~пусто"]
            for _pn, _pt, _pv in _filled:
                con.execute("INSERT INTO params (path,model,name,type,value) VALUES (?,?,?,?,?)",
                            (path, s, _pn, _pt, _pv))
            if _empty:
                con.execute("INSERT INTO params (path,model,name,type,value) VALUES (?,?,?,?,?)",
                            (path, s, "__EMPTY__", "list", ",".join(sorted(_empty))))
            # ── V135: ЧЕРТЁЖ СТАРЫХ БАЗ ЧИСТИМ, ХОТЯ ПАРТС ПУСТ ────────────────────────────────────
            # Грабля 28.10.2026: в базе уже лежат 25 977 `asm_comp` с родителем-ЧЕРТЕЖОМ (и 11 490
            # `family` у чертежей/сборок). Правило: если файл — НЕ сборка, а в базе у него есть
            # `asm_comp` — снести (иначе мусор живёт вечно: старые строки никуда не исчезают сами).
            if is_drawing_file(path):
                con.execute("DELETE FROM links WHERE parent=? AND source IN ('asm_comp','plm_tree')", (s,))
            fam = it.get("family") or []
            # 🔴🔴 04.11.2026 (спека владельца + замер): ТАБЛИЦА СЕМЕЙСТВА БЫВАЕТ У СБОРКИ.
            # Замер библиотеки: 219 семейств = .prt 201 + **.asm 18** (турновер `птр-401-мт-01r-00-t01`).
            # `family_of` уже разрешает `.prt` И `.asm` (запрещён только `.drw`), а ЗДЕСЬ стояло
            # `if not is_part_file(path): fam = []` — и таблица сборки ОБНУЛЯЛАСЬ (противоречие).
            # Теперь: снос старых строк — у всех, кроме чертежа; запись — у детали и сборки.
            if is_drawing_file(path):
                con.execute("DELETE FROM family WHERE generic=?", (s,))
                con.execute("DELETE FROM links WHERE parent=? AND source='family'", (s,))
                fam = []
            con.execute("DELETE FROM family WHERE generic=?", (s,))
            # 🔴 ДЕДУП (замер: одна пара писалась ТРИЖДЫ — `00080→00080-03.prt` / `00080-03` / `.PRT`).
            # Нормализуем стем и не пишем повторов. Владелец: «либо одно править, либо другое».
            _seen_fam = set()
            for _item in fam:
                # V127: family теперь пары (исполнение, РОДИТЕЛЬ) — таблица бывает МНОГОУРОВНЕВОЙ.
                if isinstance(_item, (tuple, list)):
                    _inst, _par = _item[0], (_item[1] if len(_item) > 1 else s)
                else:
                    _inst, _par = _item, s
                # 🔴 29.10.2026 (ЗАКОН АВТОРА): в `params` пишем ПУСТО — как и было.
                # Попытка «разобрать имя исполнения на номиналы» (диаметр/длина/шаг) ОТМЕНЕНА:
                # имя задаёт человек и оно может быть любым (`401-10534_спец_исполнение`),
                # поэтому любые числа из имени — ДОГАДКА, а в системе учёта полуправды быть не может.
                # См. скилл: `Creo\READ\SKILL_creo_tree_jlink_etalon.md` §104 (мастер-таблица «что нащупано»).
                # 🔴 ДЕДУП: нормализуем стем (`00080-03.prt` / `.PRT` / без = ОДНА пара).
                # `stem()` — СУЩЕСТВУЮЩАЯ функция движка (обёртка над `creo_read.stem`).
                try:
                    _inst_s = stem(_inst) or _inst
                except Exception:              # noqa: BLE001
                    _inst_s = _inst
                _fk = ((_par or s or "").upper(), (str(_inst_s) or "").upper())
                if _fk in _seen_fam:
                    continue
                _seen_fam.add(_fk)
                con.execute("INSERT INTO family (generic,instance,params,source) VALUES (?,?,?,?)",
                            (_par or s, _inst_s, "", "plm_tree"))
            # ── V126: ИСТОРИЯ ПРАВОК (компьютер + юзер + время + Creo) ──────────────────────────
            # Владелец: «+ что когда правилось и кем (имя компьютера + юзер)».
            # 🔴🔴 04.11.2026 (владелец: «объём базы не должен быть диким»): ДЕДУП ИСТОРИИ.
            # ЗАМЕР на живом скане: `history` = 347 886 строк = **181 на файл** (90 % объёма базы!),
            # причём ОДНА И ТА ЖЕ строка шла ДВАЖДЫ подряд (пример из базы):
            #   ('df-stp-vz-z.prt.1','DF-STP-VZ-Z','26.09.2025 05:18:40','USER','','','','')
            #   ('df-stp-vz-z.prt.1','DF-STP-VZ-Z','26.09.2025 05:18:40','USER','','','','')  ← дубль
            # ПРИЧИНА: `hist2` собирается из `user_time` + `last_hist` (см. `new_to_old`), и
            # последняя запись попадала ДВАЖДЫ. СТАЛО: одна строка на (ts,user,rev) — дубли режем.
            h2 = it.get("hist2") or []
            con.execute("DELETE FROM history WHERE path=?", (path,))
            _seen_h = set()
            for _h in h2:
                _key = (_h.get("ts", ""), _h.get("user", ""), _h.get("rev", ""))
                if _key in _seen_h:
                    continue
                _seen_h.add(_key)
                # 🔴🔴 04.11.2026 УЖАТИЕ ИСТОРИИ (владелец: «история часто и не читается, её реально ужать»).
                # ЗАМЕР по живой базе (247 513 строк = 95.5/файл, 90 % объёма):
                #   computer 100 % ПУСТО · creo 100 % ПУСТО · action 100 % ПУСТО · rev 99 % ПУСТО
                #   user — ВСЕГО 12 разных значений на 247 513 строк
                #   ts — текст «03.08.2001 10:30:06» = 19 байт на строку
                # СТАЛО: (1) пустые поля — одной строкой `__EMPTY__` (как у `params`), не 4 × N;
                #        (2) `ts` → INTEGER (unix-секунды, 4 байта вместо 19) — читается быстрее;
                #        (3) `user` остаётся текстом (12 значений — экономия мала, а поиск удобен).
                # `action`/`creo`/`computer` пишем ТОЛЬКО если непустые (на живых файлах — никогда).
                _ts_txt = _h.get("ts", "")
                _ts_int = None
                try:
                    if _ts_txt:
                        _dt = datetime.datetime.strptime(_ts_txt, "%d.%m.%Y %H:%M:%S")
                        _ts_int = int(_dt.replace(tzinfo=datetime.timezone.utc).timestamp())
                except Exception:              # noqa: BLE001
                    _ts_int = None
                # ⚠️ ПОЛЯ ОСТАВЛЕНЫ (решение по РИСКУ, 04.11.2026): попытка не писать пустые
                # `computer`/`creo`/`rev`/`action` ОТМЕНЕНА — читатели берут их ПО ИНДЕКСАМ
                # (`plm_history.py:170` `SELECT rev,ts,user,COUNT(*)` + распаковка `r[4]..r[7]`),
                # и `None` вместо `''` ломает вывод истории. Пустая строка в SQLite почти бесплатна.
                # Реальный резерв объёма найден в другом: `matrices` ×22 и `params` −24 %.
                con.execute("INSERT INTO history (path,model,ts,user,computer,creo,rev,action,ts_int) "
                            "VALUES (?,?,?,?,?,?,?,?,?)",
                            (path, s, _ts_txt, _h.get("user", ""), _h.get("computer", ""),
                             _h.get("creo", ""), _h.get("rev", ""), _h.get("action", ""), _ts_int))
            # ── V127: ЗДОРОВЬЕ ФАЙЛА (регенерация/статус/неактивная геометрия) ────────────────────
            # Владелец: «Нужно знать историю и ЗДОРОВЬЕ файлов крео». Пишем в meta (одна строка на путь).
            # ── V127: ЗДОРОВЬЕ ФАЙЛА (регенерация/статус/неактивная геометрия) ────────────────────
            # Владелец: «Нужно знать историю и ЗДОРОВЬЕ файлов крео». V135: таблица создаётся в
            # `SCHEMA` (в `connect()`), здесь только ЗАПИСЬ — `CREATE` внутри `try` глотал исключение
            # и таблицы в боевой базе не было вовсе.
            try:
                _hl = creo_health(raw)
                con.execute("INSERT OR REPLACE INTO health (path,model,regen,reg_status,inactive,geom_rev) "
                            "VALUES (?,?,?,?,?,?)",
                            (path, s, _hl.get("regen", ""), _hl.get("reg_status", ""),
                             int(_hl.get("inactive", 0) or 0), _hl.get("geom_rev", "")))
            except Exception:              # noqa: BLE001
                pass
            # ── V127: СВЯЗЬ СЕМЕЙСТВА С СОСТАВОМ (`family` → `links`). ──────────────────────────
            # Владелец: «все пункты наконец доделай, связи фемили-линкс». Генерик показывает свои
            # исполнения в СОСТАВЕ (источник `family`), а исполнение — своего генерика. Так связи
            # «реальные» и видны без «плясок»: DIN912 → 1375 исполнений.
            if fam:
                con.execute("DELETE FROM links WHERE parent=? AND source='family'", (s,))
                for _item in fam:
                    _inst = _item[0] if isinstance(_item, (tuple, list)) else _item
                    # 🔴 28.10.2026: КОПИИ-ЭКЗЕМПЛЯРЫ в связи НЕ пишем. Владелец: «Копии экземпляра —
                    # это ускорители family-table, но они много занимают места и не всегда нужны,
                    # поэтому чтение только из файла». Замер: `.xpr` в базе 14 809 шт. (200–700 КБ).
                    # Если такой файл (или имя с расширением) — в `links` ему не место.
                    if is_copy_file(str(_inst)) or is_copy_file(path) \
                            or str(_inst).upper() in _NOT_PARENTS:
                        continue
                    con.execute("INSERT INTO links (parent,child,qty,source,kind) VALUES (?,?,?,?,?)",
                                (s, _inst, 1, "family", "исполнение"))
            done += 1
            if progress_cb and n % 25 == 0:
                # 🔴 V160: передаём РЕАЛЬНЫЕ числа (прочитано = new+mod, пропущено = skipped),
                # иначе окно показывало «прочитано 0 · пропущено 0» при живом скане.
                progress_cb(n, total, new + mod, skipped)
            # 🔴🔴 V155 (владелец: «сколько раз сканируешь, всегда одно и то же вылетает:
            # 43525 / 59185 · прочитано 0 · 3 с»): КОММИТ КАЖДЫЕ 500 ФАЙЛОВ НА СЕТЕВОЙ БАЗЕ.
            # База лежит на ШАРЕ (`Z:`), и на 43 500+ накопленный журнал делал коммит ДОЛГИМ —
            # окно «замирало» на одном числе (скан шёл, но прогресс не обновлялся).
            # ТЕПЕРЬ: коммит по ВРЕМЕНИ (раз в 10 с) — ровный темп, без длинных пауз.
            # Плюс `wal` на время скана (быстрая запись без блокировок, см. connect).
            _now = time.time()
            if _now - _last_commit > 10.0:
                con.commit()
                _last_commit = _now
                _p = "progress: %d/%d (%.0f%%), %.1f s, изменённых %d" % (
                    n, total, 100.0 * n / max(total, 1), _now - t0, mod)
                print(_p, flush=True)
                log(_p)
        # --- ИСКЛЮЧЕНИЯ: строки исключённых папок из базы УБИРАЕМ (иначе «исключённое» видно в таблице) ---
        # Фильтр чтения (collect_stat) не даёт читать исключённые папки, но СТАРЫЕ строки из базы не исчезают.
        # Здесь чистим память: файл исключённой папки уходит из snapshots; осиротевшие стволы — из links/derived.
        purged_excl = 0
        if exclude:
            try:
                ex = [str(x).replace("/", "\\").rstrip("\\").lower() for x in exclude if str(x).strip()]

                def _under_excl(p):
                    pl = p.lower()
                    return any(pl == k or pl.startswith(k + "\\") for k in ex)

                dead = [p for (p,) in con.execute("SELECT path FROM snapshots") if _under_excl(p)]
                if dead:
                    dead_stems = {stem(os.path.basename(p)) for p in dead}
                    for p in dead:
                        con.execute("DELETE FROM snapshots WHERE path=?", (p,))
                    live = {m for (m,) in con.execute("SELECT DISTINCT model FROM snapshots")}
                    gone_stems = [s for s in dead_stems if s not in live]
                    if gone_stems:
                        q = ",".join(["?"] * len(gone_stems))
                        con.execute("DELETE FROM links WHERE parent IN (%s) OR child IN (%s)" % (q, q),
                                    tuple(gone_stems) * 2)
                        con.execute("DELETE FROM derived WHERE child IN (%s) OR base IN (%s)" % (q, q),
                                    tuple(gone_stems) * 2)
                    purged_excl = len(dead)
                    log("scan: убрано из базы строк исключённых папок: %d (осиротевших стволов: %d)"
                        % (len(dead), len(gone_stems)))
            except Exception as e:
                log("scan: чистка исключённых не удалась: %s" % e)
        # 🔴🔴 V176 (05.11.2026): ЧИСТКА ПРОПАВШИХ ФАЙЛОВ (владелец: «в окне половина не работает»).
        # ЖИВОЙ ДЕФЕКТ (замер 05.11.2026): в `snapshots` 66 247 строк, из них **4 787 (7.2 %)** —
        # файлов на диске НЕТ (переименованы/удалены/purge). `do_scan` их НЕ удалял: цикл идёт по
        # `files_stat` (что НАШЛИ), а о пропавших не знает. Возвращалось `"gone": 0` — ЖЁСТКО.
        # ПОСЛЕДСТВИЯ (то, что видел владелец): «История файла» падала с `WinError 3` (путь из базы
        # ведёт в никуда), граф рисовал узлы без типа (`?`), дерево/списки работали вполсилы.
        # ЛЕЧЕНИЕ: после цикла удаляем из базы записи, которых НЕ БЫЛО в найденном наборе (`seen_paths`).
        #   ⚠️ Работаем ТОЛЬКО по ТЕМ ЖЕ корням, что и скан: чужой корень (база шире) не трогаем.
        #   ⚠️ При `latest_only` «пропавшими» кажутся промежуточные версии (_PURGE — норма) —
        #      поэтому по умолчанию включено только для файлов ВНЕ текущих корней? Нет: сверяем по `seen`.
        gone = 0
        if not full:                     # при полном скане набор тот же — тоже можно, но осторожно
            try:
                found = set(seen_paths)
                roots_norm = [os.path.abspath(r).lower() for r in as_roots(roots)]
                dead = []
                for p in prev:
                    pl = p.lower()
                    if pl in found:
                        continue
                    # СТРОГО внутри наших корней (чужую часть базы не трогаем)
                    under = any(pl.startswith(r + os.sep) or pl == r for r in roots_norm)
                    if not under:
                        continue
                    # файл действительно исчез (не ошибка доступа)
                    try:
                        exists = os.path.isfile(p)
                    except Exception:
                        exists = True          # не смогли проверить — НЕ трогаем
                    if not exists:
                        dead.append(p)
                for p in dead:
                    s_d = stem(os.path.basename(p))
                    con.execute("DELETE FROM snapshots WHERE path=?", (p,))
                    con.execute("DELETE FROM params WHERE path=?", (p,))
                    con.execute("DELETE FROM history WHERE path=?", (p,))
                    con.execute("DELETE FROM matrices WHERE path=?", (p,))
                    con.execute("DELETE FROM bodies WHERE path=?", (p,))
                    con.execute("DELETE FROM master_mat WHERE path=?", (p,))
                    con.execute("DELETE FROM matrices WHERE path=?", (p,))
                    gone += 1
                if gone:
                    log("scan: убрано пропавших файлов: %d (их нет на диске)" % gone)
            except Exception as e:                     # noqa: BLE001
                log("scan: чистка пропавших не удалась: %s" % e)
        # 🔴 28.10.2026 (владелец: «МНЕ НУЖЕН СКАНЕР И БАЗА ДАННЫХ РАБОЧИЕ»): `meta.roots` пишем
        # ТОЛЬКО когда скан идёт «по-настоящему» (`remember=True`, из окна). Любая ПРОБА/CLI/тест
        # вызывала do_scan с техническими путями — и записывала ИХ в боевую базу. Окно читает корни
        # отсюда (plm_toolwin.py:1161), поэтому тестовый корень (`…\plm_reader\db`) превращал скан
        # окна в «обход папки с базой»: 0 моделей, «ничего нет». Найдено фактом: в meta стояло
        # `["Z:\\PTC\\CREO-START\\plm_reader\\db"]`, а у владельца — `Z:\PTC\Work` + `Z:\PTC\CREO-START`.
        if remember:
            try:
                con.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
                con.execute("INSERT OR REPLACE INTO meta VALUES ('roots', ?)", (json.dumps(roots),))
                con.execute("INSERT OR REPLACE INTO meta VALUES ('exclude', ?)",
                            (json.dumps(exclude or []),))
            except Exception:
                pass
        con.commit()
    finally:
        con.close()
    dt = time.time() - t0
    # 🔴 V217-D: сводка показывает ИТЕРАЦИИ прозрачно. «из них итераций» — сколько новых
    # файлов были итерациями Creo (`.1`, `.2`, …). «итераций отсечено 0» — скан больше НЕ
    # выкидывает итерации (`_filter_latest` в обходе отключён, V217-A), поэтому всегда 0.
    log("scan: файлов %d, новых %d (из них итераций %d), изменённых %d, пропущено %d, "
        "итераций отсечено %d, ОШИБОК %d, за %.1f с"
        % (done, new, new_iter, mod, skipped, _iter_pruned, n_err, dt))
    print("scan: обработано %d из %d | новых %d (из них итераций %d) | изменённых %d | "
          "пропущено (без изменений) %d | итераций отсечено %d | ОШИБОК ЧТЕНИЯ %d | за %.1f с%s | база %s"
          % (done, total, new, new_iter, mod, skipped, _iter_pruned, n_err, dt,
             " | ОСТАНОВЛЕНО" if stopped else "", db or DB))
    return {"done": done, "total": total, "new": new, "new_iter": new_iter,
            "mod": mod, "skipped": skipped, "iter_total": _iter_total,
            "iter_pruned": _iter_pruned,
            "stopped": stopped, "secs": round(dt, 1), "gone": gone, "purged": 0,
            "excluded": purged_excl, "need": False, "verdict": "", "errors": n_err}


def summary():
    """Сколько чего в базе (для окна при старте)."""
    out = {}
    try:
        con = connect()
        try:
            for t in ("snapshots", "links", "folders", "changes"):
                try:
                    out[t] = con.execute("SELECT COUNT(*) FROM " + t).fetchone()[0]
                except Exception:
                    out[t] = 0
            try:
                out["models"] = con.execute("SELECT COUNT(DISTINCT model) FROM snapshots").fetchone()[0]
            except Exception:
                out["models"] = 0
        finally:
            con.close()
    except Exception:
        out = {}
    return out


def meta_set(k, v):
    con = connect()
    try:
        con.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
        con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (k, v))
        con.commit()
    finally:
        con.close()


def meta_get(k, default=None):
    try:
        con = connect()
        try:
            r = con.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        finally:
            con.close()
        return r[0] if r else default
    except Exception:
        return default


def purge_plan(folder=None, keep=2):
    """ПУРГЕ-план ПО ДИСКУ (файлы НЕ трогаются): сколько версий лишних РЕАЛЬНО сейчас.

    Раньше план строился по таблице snapshots — ИСТОРИИ сканов. База хранит старые
    записи о версиях, которых на диске давно нет, поэтому план показывал «лишние»
    (владелец: 661 версия / 676 МБ), а исполнение читало диск и переносило 0
    (расхождение «в плане 661, перенесено 0», найдено 07.10.2026). Хуже: план мог
    отметить ЕДИНСТВЕННУЮ версию файла как лишнюю — её перенос уничтожил бы данные.
    Теперь план и исполнение — ОДИН обход диска (purge_execute dry=True).

    Возвращает: candidates [(путь, байт, модель, версия)], count, bytes, models, keep, kept.
    """
    keep = max(1, int(keep or 1))
    roots = [folder] if folder else (base_roots() or DEFAULT_ROOTS)
    cand, free, groups, kept, missing = [], 0, 0, 0, 0
    for r in roots:
        try:
            rep = purge_execute(r, keep, None, dry=True)
        except Exception:
            continue
        for path, size, ver in rep["лишние"]:
            cand.append((path, size, stem(os.path.basename(path)), ver))
        free += rep["освобождено_байт"]
        groups += rep["групп"]
        kept += rep["оставлено"]
        missing += len(rep["пропущено_с_причиной"])
    cand.sort(key=lambda x: -x[1])
    return {"candidates": cand, "count": len(cand), "bytes": free, "models": groups,
            "keep": keep, "kept": kept, "missing": missing}


def purge_plan_text(plan, limit=400):
    """Текст плана для окна."""
    lines = ["Purge (план ПО ДИСКУ — один обход с исполнением; файлы НЕ трогаются)",
             "изделий %d · оставить по %d новейшие версии · лишних версий %d · освободится %.1f МБ"
             % (plan["models"], plan["keep"], plan["count"], plan["bytes"] / 1048576.0), ""]
    _miss = plan.get("missing", 0)
    if _miss:
        lines.insert(2, "в базе ещё %d записей об уже отсутствующих файлах (перенесены ранее) — пропущены" % _miss)
    for path, size, model, ver in plan["candidates"][:limit]:
        lines.append("%9.1f КБ | v%d | %s" % (size / 1024.0, ver, path))
    if plan["count"] > limit:
        lines.append("... ещё %d" % (plan["count"] - limit))
    return "\n".join(lines)


# --- ПУРГЕ: перенос лишних версий в БЭКАП (встроено; внешний purge_versions не нужен) ---
PURGE_EXTS = {".prt", ".asm", ".drw", ".frm", ".lay", ".sec"}


def version_groups(root):
    """Группы версий Creo-файлов в папке: ({базовое имя: [файлы по возрастанию версии]}, одиночки)."""
    from pathlib import Path
    root = Path(root)
    if not root.exists():
        return {}, []
    fs = sorted([f for f in root.iterdir() if f.is_file()])
    grps, sings, ass = {}, [], set()
    for f in fs:
        if not (re.match(r".+\.\d+$", f.name) or f.suffix.lower() in PURGE_EXTS):
            continue
        if re.search(r"[-_](01|v2|v3)$", f.stem, re.IGNORECASE):
            if f.name not in ass:
                sings.append(f)
                ass.add(f.name)
            continue
        m = re.match(r"^(.*)\.(\d+)$", f.name)
        if m:
            base = m.group(1)
            base_path = root / base
            if base_path.is_file() and base_path.suffix.lower() in PURGE_EXTS:
                grps.setdefault(base, [base_path]).append(f)
            else:
                grps.setdefault(base, []).append(f)
                if f.name not in ass:
                    sings.append(f)
            ass.add(f.name)
            ass.add(base)
    for _b in grps:                      # 07.10.2026: НОВЕЙШАЯ = числовой максимум (иначе
        grps[_b].sort(key=lambda x: _ver_num(x.name.rsplit(".", 1)[-1]))   # ".9" встанет после ".10")
    return grps, sings


def purge_execute(root, keep=2, backup_dir=None, dry=False, items=None):
    """ПЕРЕНЕСЕНИЕ лишних версий в backup_dir (только move, БЕЗ удаления).

    Обход РЕКУРСИВНЫЙ: версии группируются ВНУТРИ каждой папки (Creo держит версии
    рядом), поэтому лишние переносятся и из ПОДПАПОК, а не только из корня.
    dry=True — ТОЛЬКО СЧЁТ, ничего не двигает: тем же обходом строится ПЛАН,
    поэтому план и исполнение разойтись не могут (расхождение «661 / 0», 07.10.2026).
    Возвращает: перенесено, освобождено_байт, пропущено_с_причиной, seconds,
    лишние [(путь,байт,версия)], групп, оставлено.
    """
    import shutil
    from pathlib import Path
    keep = max(1, int(keep or 1))
    root = Path(root)
    backup_dir = Path(backup_dir) if backup_dir else (
        root / "_purge_backup" / datetime.datetime.now().strftime("%Y%m%d"))
    babs = os.path.abspath(str(backup_dir)) + os.sep   # V99: не ходить по самой бэкап-папке
    rep = {"root": str(root), "keep": keep, "dry": bool(dry), "было_версий": 0,
           "перенесено": [], "пропущено_с_причиной": [], "освобождено_байт": 0,
           "seconds": 0.0, "лишние": [], "групп": 0, "оставлено": 0}
    t0 = time.time()
    if items:                                 # 07.10.2026: перенос по ГОТОВОМУ плану — БЕЗ второго обхода
        for _it in items:                     # план даёт 4 поля (путь, байт, ИЗДЕЛИЕ, версия) —
            path, size = _it[0], _it[1]       # берём по индексам, иначе «too many values to unpack»
            x = Path(path)
            try:
                rel = os.path.relpath(str(x.parent), str(root))
                dst_dir = backup_dir if rel == "." else backup_dir / rel
                dst_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(x), str(dst_dir / x.name))
                rep["перенесено"].append("%s->%s" % (x.name, x.name))
                rep["освобождено_байт"] += (size or 0)
            except Exception as e:
                rep["пропущено_с_причиной"].append("%s: %s" % (x.name, e))
        rep["seconds"] = round(time.time() - t0, 2)
        log("purge: %s — перенесено %d (по готовому плану), %.1f МБ, за %.1f с"
            % (root, len(rep["перенесено"]), rep["освобождено_байт"] / 1048576.0, rep["seconds"]))
        return rep
    for dp, dirs, _fs in os.walk(root):
        dirs[:] = [d for d in dirs
                   if d != "_purge_backup"
                   and not (os.path.abspath(os.path.join(dp, d)) + os.sep).lower()
                   .startswith(babs.lower())]      # V99: своя бэкап-папка внутри склада — не чистится
        grps, _ = version_groups(dp)
        for base, members in grps.items():
            rep["групп"] += 1
            rep["было_версий"] += len(members)
            rep["оставлено"] += min(len(members), keep)
            if len(members) <= keep:          # оставляем keep новейших, остальное — в бэкап
                continue
            rel = os.path.relpath(dp, root)
            dst_dir = backup_dir if rel == "." else backup_dir / rel
            for x in members[:-keep]:
                try:
                    sz = x.stat().st_size
                except Exception:
                    sz = 0
                try:
                    ver = int(x.name.rsplit(".", 1)[1])
                except Exception:
                    ver = 0
                rep["лишние"].append((str(x), sz, ver))
                rep["освобождено_байт"] += sz
                if dry:
                    continue
                try:
                    dst_dir.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(x), str(dst_dir / x.name))
                    rep["перенесено"].append("%s->%s" % (x.name, x.name))
                except Exception as e:
                    rep["пропущено_с_причиной"].append("%s: %s" % (x.name, e))
    rep["seconds"] = round(time.time() - t0, 2)
    log("purge%s: %s — лишних %d, перенесено %d, %.1f МБ, за %.1f с"
        % (" (план)" if dry else "", root, len(rep["лишние"]), len(rep["перенесено"]),
           rep["освобождено_байт"] / 1048576.0, rep["seconds"]))
    return rep


def do_check(roots=None, max_mb=8.0, depth=None, exclude=None, latest_only=None, recurse=None):
    """БЫСТРАЯ проверка актуальности базы: обход + stat, БЕЗ чтения файлов.

    Отвечает на вопрос владельца «актуально / нужен скан?». Исключённые папки не обходятся
    и не считаются «пропавшими».

    V118 ГЛАВНАЯ ГРАБЛЯ (вечный цикл «НУЖЕН СКАН»): проверка шла **без** настроек скана —
    не применялся `latest_only` («только последние версии») и `recurse`. Поэтому файлы версий
    `.2/.3/.4` (после Purge / промежуточные) считались «новыми» (476 шт.), хотя скан их
    **сознательно не берёт**. Владелец сканировал — сообщение возвращалось. Теперь проверка
    использует ТЕ ЖЕ правила, что и скан.
    """
    t0 = time.time()
    # правила — как в do_scan: из аргументов, иначе из настроек
    if recurse is None or latest_only is None:
        try:
            import plm_settings
            _cfg = plm_settings.load_settings_file()
        except Exception:
            _cfg = {}
        if recurse is None:
            recurse = bool(_cfg.get("recurse", True))
        if latest_only is None:
            latest_only = bool(_cfg.get("latest_only", True))
    if not roots:
        try:
            roots = json.loads(meta_get("roots") or "null") or DEFAULT_ROOTS
        except Exception:
            roots = DEFAULT_ROOTS
    if exclude is None:
        try:
            exclude = json.loads(meta_get("exclude") or "null") or []
        except Exception:
            exclude = []
    roots = as_roots(roots)          # в базе корни могут лежать СТРОКОЙ — лечим (грабля 29.09)
    # V118: собираем файлы ТЕМИ ЖЕ правилами, что скан (иначе «новые» — это версии, которые
    # скан не берёт, и сообщение «НУЖЕН СКАН» висит вечно).
    files = collect_stat(roots, max_mb, depth, exclude, recurse=bool(recurse))
    if latest_only:
        files = _filter_latest(files)
    con = connect()
    try:
        prev = {r[0]: (r[1], r[2]) for r in con.execute("SELECT path,size,mtime FROM snapshots")}
    finally:
        con.close()
    prev = {p: v for p, v in prev.items() if under_roots(p, roots) and not excluded(p, exclude)}
    # V118: «пропало» не должно требовать скана — но фильтровать prev через _filter_latest НЕЛЬЗЯ:
    # у файла на диске может быть «старший» сосед ТОЛЬКО в базе (его уже нет на диске), и тогда
    # известный файл выглядел «новым» (33 ложных). Поэтому prev берём КАК ЕСТЬ, а rules применяем
    # только к файлам диска (files) — именно так делает скан.
    # ^ строки ВНЕ текущих корней — не «пропало»: база могла собираться по более широкой папке
    found, new, changed, same = set(), 0, 0, 0
    for p, size, mtime, _ctime in files:
        found.add(p)
        old = prev.get(p)
        if old is None:
            new += 1
        elif int(old[0] or 0) == size and abs(float(old[1] or 0) - mtime) < 1.0:
            same += 1
        else:
            changed += 1
    gone_paths = set(prev) - found
    live_models = {stem(os.path.basename(p)) for p in found}
    really_gone = [p for p in gone_paths if stem(os.path.basename(p)) not in live_models]
    purged = len(gone_paths) - len(really_gone)      # старые версии после ПУРГЕ — норма, не тревога
    gone = len(really_gone)
    # V118: «ПРОПАЛО» НЕ ТРЕБУЕТ СКАНА. Владелец: «при старте всегда пишет НУЖЕН СКАН … пропало 584»
    # — и так каждый раз. Причина: `need` включалось и от `gone` (файлы из базы, которых больше нет
    # на диске). Таких записей скан НЕ добавит — он лишь уберёт их из базы, и до скана сообщение
    # висит вечно, раздражая. Скан нужен только когда есть ЧТО ЧИТАТЬ: новые или изменённые файлы.
    need = bool(new or changed)
    verdict = ("НУЖЕН СКАН: новых %d, изменённых %d, пропало %d" % (new, changed, gone)) if need \
        else "АКТУАЛЬНО (скан не нужен)"
    if not need and gone:
        verdict = ("АКТУАЛЬНО (скан не нужен) · устаревших записей (нет на диске): %d "
                   "— уйдут при следующем скане" % gone)
    if purged:
        verdict += " · старые версии после Purge: %d (норма)" % purged
    # V35: models — изделия БЕЗ дублей версий; total — файлы моделей с копиями версий (для отчёта и статуса)
    res = {"total": len(files), "models": len(live_models), "mod": changed, "new": new, "skipped": same,
           "gone": gone, "purged": purged, "need": need, "verdict": verdict, "secs": round(time.time() - t0, 1)}
    msg = ("проверка: изделий %d | файлов моделей с копиями версий %d | без изменений %d | новых %d"
           " | изменённых %d | пропало %d"
           " | старые версии после Purge %d | за %.1f с → %s"
           % (res["models"], res["total"], same, new, changed, gone, purged, res["secs"], verdict))
    print(msg, flush=True)
    log(msg)
    return res


def find_models(text="", limit=300):
    """Список моделей из базы (для выбора в окне): фильтр по части имени."""
    try:
        con = connect()
        try:
            if text:
                rows = con.execute("SELECT DISTINCT model FROM snapshots WHERE model LIKE ? "
                                   "ORDER BY model LIMIT ?", ("%" + text + "%", limit)).fetchall()
            else:
                rows = con.execute("SELECT DISTINCT model FROM snapshots ORDER BY model LIMIT ?",
                                   (limit,)).fetchall()
        finally:
            con.close()
        return [r[0] for r in rows]
    except Exception:
        return []


def count_models(text=""):
    try:
        con = connect()
        try:
            if text:
                n = con.execute("SELECT COUNT(DISTINCT model) FROM snapshots WHERE model LIKE ?",
                                ("%" + text + "%",)).fetchone()[0]
            else:
                n = con.execute("SELECT COUNT(DISTINCT model) FROM snapshots").fetchone()[0]
        finally:
            con.close()
        return n
    except Exception:
        return 0


def mark_change(item, kind, descr, who=None, rev=""):
    """Записать в журнал правку КОДА/паспорта (kind='code') — чтобы отличать от правок человека.

    V110: `who` по умолчанию — ИМЯ КОМПЬЮТЕРА (владелец: «нужно имя компьютера обязательно»).
    """
    try:
        con = connect()
        try:
            con.execute("INSERT INTO changes (item,rev,kind,descr,who,ts) VALUES (?,?,?,?,?,?)",
                        (item, rev, kind, descr, who or _machine_name(),
                         datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            con.commit()
        finally:
            con.close()
        return True
    except Exception:
        return False


def do_changes_model(model, n=200):
    """Изменения по КОНКРЕТНОЙ модели: по ТОЧНЫМ путям её файлов + записи по имени модели.

    ГРАБЛЯ (07.10.2026, найдено владельцем): искать только `item LIKE '%модель%'` НЕЛЬЗЯ —
    в журнале путь записан СВОИМ регистром (часто строчными: `ал116-2-1_323927.prt.1`), а
    SQLite LIKE складывает регистр только латиницы: кириллица «АЛ…» и «ал…» НЕ совпадают,
    и изменения «пропадали» (по кнопке было видно 2 записи вместо 12). Теперь сначала берём
    точные пути файлов модели из базы и ищем по ним, а имя добавляем в обоих регистрах.
    """
    m = stem(model)
    con = connect()
    try:
        paths = [r[0] for r in con.execute("SELECT path FROM snapshots WHERE model=?", (m,))]
        cond, args = ["item = ?"], [m]
        if paths:
            cond.append("item IN (%s)" % ",".join("?" * len(paths)))
            args += paths
        for v in sorted({m, m.lower(), m.upper()}):
            cond.append("item LIKE ?")
            args.append("%" + v + "%")
        rows = con.execute("SELECT ts,kind,rev,who,descr,item FROM changes WHERE (%s) "
                           "ORDER BY id DESC LIMIT ?" % " OR ".join(cond), args + [n]).fetchall()
    finally:
        con.close()
    print("изменения «%s»: %d  (файлов у изделия: %d)" % (m, len(rows), len(paths)))
    for ts, kind, rev, who, descr, item in rows:
        mark = " [КОД]" if (kind or "").startswith("code") else ""
        fname = "" if item == m else os.path.basename(item or "")
        print("   %s | %-6s%s | рев.%-5s | %-8s | %-26s | %s"
              % (ts, kind or "-", mark, rev or "-", who or "-", fname[:26], descr or "-"))
    try:
        bases = derived_bases(m)
    except Exception:
        bases = []
    print("из чего пересохранено: " + ("; ".join("%s: %s" % (k, b) for b, k in bases)
                                       if bases else
                                       "нет данных (наследования/производной у изделия нет)"))


def base_roots():
    """Верхние папки базы (те, чьего родителя нет в таблице folders)."""
    try:
        con = connect()
        try:
            rows = con.execute("SELECT path FROM folders WHERE parent NOT IN "
                               "(SELECT path FROM folders) ORDER BY path").fetchall()
        finally:
            con.close()
        return [r[0] for r in rows]
    except Exception:
        return []


def folder_children(parent):
    """Подпапки и файлы одной папки — ИЗ БАЗЫ (для ленивого дерева, без обхода диска)."""
    try:
        con = connect()
        try:
            subs = [r[0] for r in con.execute(
                "SELECT path FROM folders WHERE parent=? ORDER BY path", (parent,))]
            files = con.execute(
                "SELECT path,designation,name,material,volume,rev,role FROM snapshots "
                "WHERE folder=? ORDER BY path", (parent,)).fetchall()
        finally:
            con.close()
        return subs, files
    except Exception:
        return [], []


def folder_files_count(folder):
    """Возвращает (всего_папок_рекурсивно, всего_файлов_рекурсивно) для указанной папки."""
    try:
        con = connect()
        try:
            like = folder + "\\%"
            a = con.execute("SELECT COUNT(*) FROM folders WHERE path LIKE ?", (like,)).fetchone()[0]
            b = con.execute("SELECT COUNT(*) FROM snapshots WHERE path LIKE ?", (like,)).fetchone()[0]
        finally:
            con.close()
        return a, b
    except Exception:
        return 0, 0


# Поля поиска = ВСЕ столбцы, которые видно в окне по настройкам (требование владельца 24.10.2026).
# Текст ищется LIKE-ом; числа/даты — приведением к строке (CAST), чтобы «2026» находило и дату.
FILE_COLS = ("path", "designation", "name", "material", "rev", "role", "model",
             "author", "creo", "folder", "revdate")
# Числовые/временные поля — ищем по CAST(... AS TEXT), чтобы слово находило и объём, и записей.
# V106: ЧИСЛА В ПОИСК НЕ БЕРЁМ. Грабля владельца: запрос «170» находил записи по цифрам
# внутри объёма (`CAST(volume AS TEXT) LIKE '%170%'` — «выводит совсем не по фильтру»).
# Числа (объём/записей/даты) ищутся только точным сравнением/диапазоном — см. FILE_NUM_COLS.
FILE_NUM_COLS = ("volume", "hist", "mtime", "created")


def file_search_cols():
    """Колонки поиска: ТОЛЬКО текстовые поля (LIKE). Числа/даты в подстрочный поиск не входят."""
    return ["%s LIKE ?" % c for c in FILE_COLS]


def _like_cond(words, cols=None):
    """«каждое слово встречается в любой из колонок» — фильтр по ВСЕМ словам, что видно в окне.

    `cols` принимает И просто имена колонок (`"model"`), И готовые выражения (`"path LIKE ?"`,
    `"CAST(volume AS TEXT) LIKE ?"`) — V104: раньше смешение давало битый SQL
    (`(model OR designation …)`), из-за чего фильтр вкладки «Дерево» молчал.
    """
    exprs = list(cols) if cols else file_search_cols()
    exprs = [c if "LIKE" in c.upper() else ("%s LIKE ?" % c) for c in exprs]
    conds, params = [], []
    for w in words:
        like = "%" + w + "%"
        conds.append("(" + " OR ".join(exprs) + ")")
        params += [like] * len(exprs)
    return " AND ".join(conds), params


# Строки паспорта, которые отдаёт база (порядок = распаковка в _row_dict).
ROW_SQL = ("path,model,volume,material,name,designation,rev,author,revdate,role,hist,creo,"
           "mtime,created")


def is_drawing_file(path):
    """ЧЕРТЁЖ ли это (`.drw`) — по ПУТИ файла.

    Нужна для проверки типа ПЕРЕД записью связей (грабля 28.10.2026): чертёж не содержит
    компонентов, поэтому `asm_components()` для него обязан вернуть [] ещё до разбора байтов.
    """
    p = (path or "").lower()
    return ".drw." in p or p.endswith(".drw")


def is_part_file(path):
    """ДЕТАЛЬ ли это (`.prt`) — по ПУТИ файла.

    Таблица семейства есть только у деталей-генериков, поэтому `family_of()` для сборок и
    чертежей обязан вернуть [] ещё до разбора байтов.
    """
    p = (path or "").lower()
    return ".prt." in p or p.endswith(".prt")


def _kind_of(path, role):
    """V111: ТИП ФАЙЛА для окна, с РАЗДЕЛЕНИЕМ сборки и мануфактуринга.
    Было: `"Тип": ""` — пусто, и владелец видел «всё — сборка» (в окнах, графах, связях).
    Теперь: `СБОРКА МФГ` (роль MFG) · `СБОРКА` (.asm) · `ДЕТАЛЬ` (.prt) · `ЧЕРТЁЖ` (.drw).
    """
    p = (path or "").lower()
    if (role or "").upper() == "MFG":
        return "СБОРКА МФГ"                      # мануфактуринг (обработка ЧПУ) — ОТДЕЛЬНО от сборки
    if ".asm." in p or p.endswith(".asm"):
        return "СБОРКА"
    if ".prt." in p or p.endswith(".prt"):
        return "ДЕТАЛЬ"
    if ".drw." in p or p.endswith(".drw"):
        return "ЧЕРТЁЖ"
    return ""


def _fs_date(ts):
    """Unix-время → «ДД.ММ.ГГГГ ЧЧ:ММ» для колонок «Создан»/«Изменён».

    V159 (03.11.2026): функция БЫЛА ПОТЕРЯНА при правках V154/V156 — в `_row_dict` остался вызов,
    а определения не стало (`NameError` на каждом показе строки). Восстановлена.
    """
    try:
        t = float(ts or 0)
    except Exception:
        return ""
    if t <= 0:
        return ""
    try:
        return datetime.datetime.fromtimestamp(t).strftime("%d.%m.%Y %H:%M")
    except Exception:
        return ""


def _row_dict(t):
    """Кортеж из ROW_SQL → словарь строки окна (единый вид для окна и поиска)."""
    (p, model, volume, material, name, desig, rev, author, revdate, role, hist, creo,
     mtime, created) = (list(t) + [None] * 14)[:14]
    return {
        "Файл": os.path.basename(p or ""), "Тип": _kind_of(p, role), "Обозначение": desig or "",
        "Наименование": name or "", "Материал": material or "",
        "Объём, мм³": ("%.0f" % volume) if volume else "", "Габарит, мм": "",
        "Роль": role or "", "Родитель": "", "Ревизия": rev or "",
        "Дата": revdate or "", "Пользователь": author or "", "Версия Creo": creo or "",
        "Записей": str(hist or ""), "Создан": _fs_date(created),
        "_created_ts": float(created or 0), "Изменён": _fs_date(mtime),
        "_mtime_ts": float(mtime or 0), "_path": p or "", "_model": model or "",
    }


def search_files(text, limit=3000):
    """Фильтр по ВСЕЙ базе (SQL, не Python): каждое слово — в любом видимом поле паспорта.

    V103: раньше читалась ВСЯ таблица в Python и фильтровалась там (медленно на 40k+ строк);
    теперь фильтр и LIMIT делает SQLite — быстро и масштабируемо.
    """
    words = [w for w in (text or "").split() if w]
    if not words:
        return []
    where, params = _like_cond(words)
    try:
        con = connect(ro=True)
        try:
            rows = con.execute(
                "SELECT path,folder,designation,name,material,volume,rev,role FROM snapshots "
                "WHERE %s ORDER BY path LIMIT ?" % where, params + [limit]).fetchall()
        finally:
            con.close()
        return rows
    except Exception:
        return []


def count_files(text):
    words = [w for w in (text or "").split() if w]
    if not words:
        return 0
    where, params = _like_cond(words)
    try:
        con = connect(ro=True)
        try:
            n = con.execute("SELECT COUNT(*) FROM snapshots WHERE %s" % where, params).fetchone()[0]
        finally:
            con.close()
        return n
    except Exception:
        return 0


def _passport_rank(row):
    """Насколько полон паспорт: важнее всего непустые ревизия и материал, затем имя и обозначение."""
    d, n, mat, _v, rev, _r = (list(row) + [""] * 6)[:6]
    return (1 if rev else 0) + (1 if mat else 0) + (1 if n else 0) + (1 if d else 0)


def _passport_better(new_row, new_mt, old_row, old_mt):
    """Новый паспорт лучше: сначала — полнее; при равной полноте — свежее по времени файла."""
    rn, ro = _passport_rank(new_row), _passport_rank(old_row)
    if rn != ro:
        return rn > ro
    return (new_mt or 0) > (old_mt or 0)




def role_of(model):
    """Роль модели: MFG = модельная оснастка; proizv.X/nasled.X = производная/наследование от X."""
    try:
        con = connect()
        try:
            r = con.execute("SELECT role FROM snapshots WHERE model=? AND role IS NOT NULL AND role<>'' "
                            "LIMIT 1", (stem(model),)).fetchone()
        finally:
            con.close()
        return r[0] if r else ""
    except Exception:
        return ""




from plm_asm_parse import (_hash_like, P_ASM_COMP, P_ASM_D, P_ASM_IDS,  # noqa: F401
                           ASM_SERVICE, asm_components, _internal_id)  # V200: вынесено
from plm_facade import (model_info, mfg_models, derived_bases, derived_children, derived_map, plm_tree_data, count_tops, models_info, plm_tops, plm_children, plm_instances, plm_parents, plm_up_data, plm_down_data, full_tree_lines, made_of_list, do_where, do_tree, do_rename_plan)  # noqa: F401  # V207: обёртки plm_queries вынесены



def role_bases(model):
    """Отливка/заготовка из РОЛИ (`proizv.X` / `nasled.X`) — там хранятся реальные имена."""
    r = role_of(model)
    out = []
    for pref in ("proizv.", "nasled."):
        if (r or "").startswith(pref):
            nm = r[len(pref):]
            if nm and not _hash_like(nm) and len(nm) <= 64:
                out.append((nm, "наследование" if pref == "nasled." else "производная"))
    return out














def models_kind(models):
    """Тип модели для графа: {модель: 'ASSEMBLY'|'PART'|'DRAWING'|'ASSEM_MFG'|...} — по расширению.

    V107: графу нужен ТИП узла (деталь/сборка/манифактуринг), чтобы рисовать маркеры Д/С/М/Ч.
    Определяем по расширению пути из базы — БЕЗ чтения файлов (быстро, работает всегда).
    Роль `MFG` (из базы) уточняет: это обработка → мануфактуринг.
    """
    out = {}
    models = [m for m in (models or []) if m]
    if not models:
        return out
    try:
        con = connect(ro=True)
        try:
            q = ",".join("?" * len(models))
            for m, p, role in con.execute(
                    "SELECT model, path, role FROM snapshots WHERE model IN (%s)" % q, models):
                low = (p or "").lower()
                kind = ("ASSEMBLY" if (".asm." in low or low.endswith(".asm")) else
                        "PART" if (".prt." in low or low.endswith(".prt")) else
                        "DRAWING" if (".drw." in low or low.endswith(".drw")) else "")
                if (role or "").upper() == "MFG" and kind == "ASSEMBLY":
                    kind = "ASSEM_MFG"
                # приоритет: сборка/обработка важнее детали и чертежа (у модели бывает .prt и .asm)
                prev = out.get(m, "")
                rank = {"": 0, "DRAWING": 1, "PART": 2, "ASSEMBLY": 3, "ASSEM_MFG": 4}
                if rank.get(kind, 0) > rank.get(prev, 0):
                    out[m] = kind
        finally:
            con.close()
    except Exception:
        return out
    return out




_SERVICE_STEMS = None


def _settings_json():
    """Настройки окна словарём — через ЕДИНЫЙ читатель V225 (`_settings_once`). Контракт — dict.

    Молчаливого `{}` больше нет: неудача чтения — строка в лог + честный возврат {}."""
    s = _settings_once()
    if not isinstance(s, dict):
        _settings_log("settings: _settings_json — читатель не дал словаря → честный {}")
        return {}
    return s


def reset_service_cache():
    """Сбросить кэш служебных стволов (после правки настроек «папки шаблонов»)."""
    global _SERVICE_STEMS
    _SERVICE_STEMS = None


def config_pro_dirs(path=None):
    """ПАПКИ ИЗ `config.pro` Creo — ЕДИНЫЙ источник «служебности» (решение владельца 28.10.2026).

    Владелец: «Давай через конфиг.про тогда работать, но его нужно тогда указать через настройки,
    вместо как раз "Шаблоны" (они уже будут лишними)».

    Читаем опции (замер живого файла `Z:\\PTC\\CREO-START\\START-STD\\config.pro`: 385 строк,
    243 опции, UTF-8 BOM, CRLF):
      * `start_model_dir`  — ПАПКА шаблонов           ⇒ модели служебные;
      * `template_*` (9 опций) — конкретные ФАЙЛЫ шаблонов ⇒ их модели служебные;
      * `pro_library_dir`  — БИБЛИОТЕКА стандартных изделий ⇒ НЕ служебная сама по себе
        (там НАСТОЯЩИЕ модели: крепёж, втулки, кольца), отсеиваются лишь её шаблоны `MM_*`;
      * `pro_format_dir`, `pro_catalog_dir`, `pro_group_dir`, `pro_mf_*_dir` — служебные папки.

    Возвращает (папки_служебные, файлы_шаблонов, папки_библиотек) — списки в нижнем регистре.
    Пусто/нет файла → ([], [], []) — не падаем (грабля §83: не глотать, а сообщить в лог).
    """
    if path is None:
        path = str((_settings_json() or {}).get("config_pro") or "").strip()
    dirs, tpl_files, libs = [], [], []
    if not path or not os.path.isfile(path):
        if path:
            log("config.pro: файл не найден по пути %s — работаю без него" % path)
        return dirs, tpl_files, libs
    raw = b""
    try:
        # 🔴 V173: ОГРАНИЧЕНИЕ ЧТЕНИЯ (512 КБ). `config.pro` — текстовый конфиг
        # (живой файл: 385 строк). Чтение БЕЗ лимита на сетевой шаре `Z:` может
        # тянуть большой/занятый файл; 512 КБ с запасом хватает любому config.pro.
        with open(path, "rb") as _f:
            raw = _f.read(512 * 1024)
    except Exception as e:                          # noqa: BLE001
        log("config.pro: чтение не удалось (%s)" % e)
        return dirs, tpl_files, libs
    try:
        if raw[:3] == b"\xef\xbb\xbf":              # UTF-8 BOM (у живого файла он есть)
            raw = raw[3:]
        text = raw.decode("utf-8", "replace")
    except Exception:                               # noqa: BLE001
        text = raw.decode("cp1251", "replace")
    # Опция = первое слово строки; значение — остаток (пути Creo пишет с прямыми слэшами).
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("!"):              # `!` — комментарий config.pro
            continue
        parts = s.split(None, 1)
        if len(parts) < 2:
            continue
        key, val = parts[0].strip().lower(), parts[1].strip().strip('"')
        if not val:
            continue
        v = val.replace("/", "\\").rstrip("\\")
        low = v.lower()
        if key == "start_model_dir":
            dirs.append(low)
        elif key.startswith("template_") or key.startswith("mfg_template_dir") or \
                key.startswith("mfg_process_template_dir") or \
                key.startswith("simulation_process_template_dir"):
            tpl_files.append(low)                   # это ФАЙЛ шаблона — отсеиваем по имени файла
            d = os.path.dirname(low)
            if d:
                dirs.append(d)
        elif key == "pro_library_dir":
            libs.append(low)                        # библиотека: модели НАСТОЯЩИЕ — не отсеиваем
        elif key.startswith("pro_format_dir") or key.startswith("pro_catalog_dir") or \
                key.startswith("pro_group_dir") or key.startswith("pro_mf_") or \
                key.startswith("pro_plot_config_dir") or key.startswith("pro_texture"):
            dirs.append(low)
    # Дедупликация с сохранением порядка (одна папка приходит от нескольких опций `template_*`).
    seen = set()
    dirs = [d for d in dirs if not (d in seen or seen.add(d))]
    seen = set()
    tpl_files = [t for t in tpl_files if not (t in seen or seen.add(t))]
    seen = set()
    libs = [l for l in libs if not (l in seen or seen.add(l))]
    return dirs, tpl_files, libs


def service_stems():
    """Стволы СЛУЖЕБНЫХ моделей (шаблоны/библиотеки: папки НАСТРОЙКИ\\ШАБЛОНЫ, TEMPLATE).

    Их связи — мусор: шаблонная деталь/сборка (напр. `MM_PART`, `SBORKA_MFG`) стоит в КАЖДОЙ
    модели, созданной из шаблона, поэтому «входит в 6000 сборок» — ЛОЖЬ. Отсеиваем."""
    global _SERVICE_STEMS
    if _SERVICE_STEMS is not None:
        return _SERVICE_STEMS
    cfg = _settings_json()
    tf = [str(x).strip().lower().replace("/", "\\\\").rstrip("\\")
          for x in (cfg.get("template_folders") or []) if str(x).strip()]
    # 🔴 28.10.2026 (владелец): ГЛАВНЫЙ источник служебных папок — `config.pro` (настройка
    # `config_pro`). Он заменяет настройку «ШАБЛОНЫ»: у Creo там и папка шаблонов, и файлы
    # шаблонов, и библиотека, и форматы/каталог/UDF. Если `config.pro` задан — он ГЛАВНЫЙ,
    # старый список `template_folders` добавляется к нему (совместимость).
    cp_dirs, cp_tpl_files, cp_libs = config_pro_dirs()
    for d in cp_dirs:
        if d not in tf:
            tf.append(d)
    out = {(str(x)).strip().upper() for x in (cfg.get("service_models") or []) if str(x).strip()}
    try:
        con = connect()
        try:
            for m, p in con.execute("SELECT DISTINCT model, path FROM snapshots"):
                nm = (m or "").upper()
                pl = (p or "").lower().replace("/", "\\")
                lib = any(pl == l or pl.startswith(l + "\\") for l in cp_libs)   # библиотека — НЕ служебная
                if tf and not lib:
                    if any(pl == f or pl.startswith(f + "\\") for f in tf):
                        out.add(nm)
                elif not tf and not lib:
                    if "шаблон" in pl or "template" in pl:
                        out.add(nm)
                # ФАЙЛЫ шаблонов из config.pro (template_solidpart и т.п.) — служебные ПО ИМЕНИ ФАЙЛА,
                # даже если лежат не в папке шаблонов.
                if not lib:
                    for t in cp_tpl_files:
                        if pl == t or pl == t + ".1" or pl.startswith(t + "."):
                            out.add(nm)
                            break
        finally:
            con.close()
    except Exception:
        pass
    if cp_dirs or cp_tpl_files:
        log("config.pro: служебных папок %d, файлов шаблонов %d, библиотек %d"
            % (len(cp_dirs), len(cp_tpl_files), len(cp_libs)))
    _SERVICE_STEMS = out
    return out












def find_plm_models(text, limit=400):
    """Модели по фильтру (все слова — в ЛЮБОМ видимом поле паспорта, как и в таблице)."""
    words = [w for w in (text or "").split() if w]
    if not words:
        return []
    where, params = _like_cond(words)          # V104: полный набор полей (как в окне/HTML)
    try:
        con = connect()
        try:
            models = [r[0] for r in con.execute(
                "SELECT DISTINCT model FROM snapshots WHERE %s ORDER BY model LIMIT ?" % where,
                params + [limit]).fetchall()]
        finally:
            con.close()
    except Exception:
        return []
    info = models_info(models)                 # счётчики — ОДНИМ пакетом, без запроса на модель
    return [(m, info.get(m, ("",) * 6 + (0, 0))[6], info.get(m, ("",) * 6 + (0, 0))[7])
            for m in models]


def do_tree_up(model, depth=4):
    """Дерево ВХОДИМОСТИ вверх: в какие сборки входит изделие (рекурсивно)."""
    m = stem(model)
    print("ВХОДИМОСТЬ (вверх): «%s»" % m)
    _up(m, depth, 1, set())


def _up(m, depth, level, seen):
    if depth <= 0 or m in seen:
        return
    seen.add(m)
    par = plm_parents(m)
    if not par:
        print("   %s└─ %s  (выше нигде не используется)" % ("   " * level, m))
        return
    for p, q in par:
        print("   %s↑ %s  x%d" % ("   " * level, p, q))
        _up(p, depth - 1, level + 1, seen)




def do_full_tree(model, depth=6):
    """ПОЛНОЕ дерево изделия ТЕКСТОМ — ВСЕ связи, а не только состав (печать в консоль/файл).

    Показывает: СОСТАВ ВНИЗ (`links`), ВХОДИМОСТЬ ВВЕРХ (`links`), НАСЛЕДОВАНИЕ и
    ПРОИЗВОДНУЮ (`derived`: заготовка/отливка/отражение), оснастку (роль `MFG`).
    Окно зовёт `full_tree_lines` (там же — клики «сделать корнем» / «весь список»)."""
    for t, _k, _p in full_tree_lines(model, depth):
        print(t)






def do_changes(n):
    con = connect()
    try:
        rows = con.execute("SELECT ts, item, rev, kind, descr, who FROM changes ORDER BY id DESC LIMIT ?",
                           (n,)).fetchall()
    finally:
        con.close()
    print("последние изменения (%d):" % len(rows))
    for ts, item, rev, kind, descr, who in rows:
        print("   %s  %-30s rev%-8s %-7s %s" % (ts, item, rev, kind, descr[:70]))






# --- АВТООБНОВЛЕНИЕ ЧЕРЕЗ РЕПОЗИТОРИЙ (V31) ---
UPDATE_REPO = "https://raw.githubusercontent.com/fenics555/creo-agent/master/agent/plm_reader/"
UPDATE_MANIFEST = UPDATE_REPO + "version.json"
UPDATE_API = "https://api.github.com/repos/fenics555/creo-agent/contents/agent/plm_reader/"
UPDATE_REF = "?ref=master"
BACKUP_UPDATE_DIR = os.path.join(HERE, "settings", "backup_update")
UPDATE_KEEP = 3


def _ver_num(v):
    """'V31' -> 31 (0, если не разобрать)."""
    try:
        return int(re.sub(r"[^0-9]", "", str(v)) or 0)
    except Exception:
        return 0


def check_updates(timeout=10):
    """Проверить обновление в репозитории. Возвращает dict:
    {ok, local, remote, available, notes, files} или {ok:False, error}.
    Манифест берём через API (ВСЕГДА свежий), raw — резерв: его CDN кэширует надолго."""
    import urllib.request
    data, last = None, ""
    for url, accept in ((UPDATE_API + "version.json" + UPDATE_REF, "application/vnd.github.raw"),
                        (UPDATE_MANIFEST, "")):
        try:
            headers = {"User-Agent": "PLM-Reader"}
            if accept:
                headers["Accept"] = accept
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            break
        except Exception as e:
            last = str(e)
    if data is None:
        return {"ok": False, "error": last, "local": VERSION}
    remote = str(data.get("version") or "")
    files = data.get("files") or {}
    repair = False
    for name, want in files.items():
        try:
            p = os.path.join(HERE, str(name))
            if os.path.isfile(p) and _sha256_file(p).lower() != str(want).lower():
                repair = True
                break
        except Exception:
            pass
    return {"ok": True, "local": VERSION, "remote": remote,
            "available": (_ver_num(remote) > _ver_num(VERSION)) or repair,
            "repair": repair,
            "notes": (data.get("notes") or "").strip() + (" · repair: локальные файлы не совпадают с манифестом" if repair else ""),
            "files": files,
            # 🔴 V160: бесшовность — манифест несёт СХЕМУ БД и список УСТАРЕВШИХ файлов
            "schema_version": data.get("schema_version"),
            "remove": data.get("remove") or []}


def _download(url, timeout=15):
    """Скачать: файлы инструмента — сначала через API (ВСЕГДА свежий), затем raw (кэш CDN)."""
    import urllib.request
    urls = [(url, "")]
    if url.startswith(UPDATE_REPO):
        name = url[len(UPDATE_REPO):]
        urls.insert(0, (UPDATE_API + name + UPDATE_REF, "application/vnd.github.raw"))
    last = ""
    for u, accept in urls:
        try:
            headers = {"User-Agent": "PLM-Reader"}
            if accept:
                headers["Accept"] = accept
            req = urllib.request.Request(u, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            last = str(e)
    raise RuntimeError("не удалось скачать %s: %s" % (url, last))


def _sha256_file(path):
    """SHA256 НОРМАЛИЗОВАННОГО содержимого (CRLF->LF) — не зависит от переводов строк."""
    import hashlib
    with open(path, "rb") as f:
        data = f.read().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def _rotate_update_backups(keep=UPDATE_KEEP):
    """Оставить последние `keep` снимков кода в settings\\backup_update; старые удалить."""
    import shutil
    try:
        if not os.path.isdir(BACKUP_UPDATE_DIR):
            return 0
        dirs = sorted(d for d in os.listdir(BACKUP_UPDATE_DIR)
                      if os.path.isdir(os.path.join(BACKUP_UPDATE_DIR, d)))
        removed = 0
        for old in dirs[:max(0, len(dirs) - keep)]:
            try:
                shutil.rmtree(os.path.join(BACKUP_UPDATE_DIR, old))
                removed += 1
            except Exception:
                pass
        if removed:
            log("update: удалено старых снимков %d" % removed)
        return removed
    except Exception:
        return 0


def sync_by_manifest(files, timeout=15, remove=None, schema_version=None):
    """Привести папку к состоянию манифеста: файлы, лишнее — в obsolete\\, затем УДАЛИТЬ
    устаревшие (`remove`) и МИГРИРОВАТЬ базу (`schema_version`).

    🔴 V160 (бесшовность через 20 версий): раньше обновление меняло ТОЛЬКО файлы —
    ни база не мигрировала, ни устаревшие файлы (кроме .py/.bat/.md) не убирались.
    Возвращает {ok, updated, obsolete, removed, migrated, error}.
    """
    import shutil
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    snap = os.path.join(BACKUP_UPDATE_DIR, stamp)
    obsolete_dir = os.path.join(snap, "obsolete")
    result = {"ok": False, "updated": [], "obsolete": [], "removed": [],
              "migrated": None, "error": "", "warnings": []}
    try:
        os.makedirs(snap, exist_ok=True)
        tmp_dir = os.path.join(snap, "_new")
        os.makedirs(tmp_dir, exist_ok=True)

        # ── ФАЗА 1: скачать все файлы во временную папку и проверить ВСЕ SHA-256 ──
        sha_mismatches = []
        for name, want in (files or {}).items():
            if os.path.basename(name) != name:          # без путей — только имена файлов
                continue
            raw = _download(UPDATE_REPO + name, timeout=timeout)
            tmp = os.path.join(tmp_dir, name)
            with open(tmp, "wb") as f:
                f.write(raw)
            if want and _sha256_file(tmp).lower() != str(want).lower():
                sha_mismatches.append(name)
                log("update: SHA256 НЕ совпал: %s" % name)

        if sha_mismatches:
            result["error"] = "SHA-256 несовпадение: %s" % sha_mismatches
            log("update: ОТМЕНА обновления из-за несовпадения SHA: %s" % sha_mismatches)
            try:
                shutil.rmtree(tmp_dir, ignore_errors=True)
            except Exception:
                pass
            return result

        # ── ФАЗА 2: атомарная замена рабочих файлов (os.replace вместо shutil.move) ──
        for name in (files or {}):
            if os.path.basename(name) != name:
                continue
            target = os.path.join(HERE, name)
            if os.path.isfile(target):
                shutil.copy2(target, os.path.join(snap, name))  # резерв для отката
            os.replace(os.path.join(tmp_dir, name), target)
            result["updated"].append(name)
        # ── 🔴 V160: УДАЛЕНИЕ УСТАРЕВШИХ (список манифеста, ЛЮБОЕ расширение) ────────
        os.makedirs(obsolete_dir, exist_ok=True)
        for name in (remove or []):
            if os.path.basename(name) != name or not name:
                continue
            p = os.path.join(HERE, name)
            if os.path.isfile(p):
                shutil.move(p, os.path.join(obsolete_dir, name))
                result["removed"].append(name)
                log("update: устаревший файл убран -> obsolete\\%s" % name)
        known = set(files or {}) | set(remove or {})
        # 🔴🔴 V168 (04.11.2026, разбор «на шаре нет обновлений»): `version.json` БОЛЬШЕ НЕ в keep.
        # БЫЛО: манифест этой папки НИКОГДА не перезаписывался (он же в keep) → код уезжал
        # вперёд (V167), а `version.json` оставался старым (V159, 26 файлов вместо 28).
        # Замер: механизм обновил шару 3 раза за вечер (по 28 файлов), манифест — не сдвинулся.
        # ЧЕМ ПЛОХО: при следующем обновлении механизм сверяется с УСТАРЕВШИМ манифестом
        # (там нет 2 файлов, у остальных старые SHA) → правит файлы наугад, часть уводит в obsolete.
        # СТАЛО: манифест пишется ниже — ровно тем, что лежит на GitHub (см. блок «манифест»).
        keep = {"settings", "db", "log", "__pycache__", "debug", "старое", "_diag"}
        # V160: чистим ЛИШНЕЕ по ВСЕМ код-расширениям (было только .py/.bat/.md —
        # `plm_graph_page.html`, `.gitignore` и прочее оставались навсегда).
        code_ext = (".py", ".bat", ".md", ".html", ".json", ".txt", ".cfg", ".ini", ".sh")
        for f in os.listdir(HERE):
            if f in known or f in keep or f == "version.json":
                continue
            if not f.lower().endswith(code_ext):
                continue
            p = os.path.join(HERE, f)
            if not os.path.isfile(p):
                continue
            shutil.move(p, os.path.join(obsolete_dir, f))
            result["obsolete"].append(f)
        shutil.rmtree(tmp_dir, ignore_errors=True)
        # 🔴🔴 V168: МАНИФЕСТ ЭТОЙ ПАПКИ = МАНИФЕСТ GITHUB (догнать код).
        # Живой дефект (разобран 04.11.2026): `version.json` лежал в `keep` и НИКОГДА не
        # обновлялся — код шары уехал на V167, а манифест остался V159 (26 файлов вместо 28).
        # Из-за устаревшего манифеста СЛЕДУЮЩЕЕ обновление правит файлы наугад.
        # Теперь: скачиваем манифест с GitHub и кладём в папку (снимок старого — в snap).
        try:
            _man = _download(UPDATE_MANIFEST, timeout=timeout)
            _mp = os.path.join(HERE, "version.json")
            if os.path.isfile(_mp):
                try:
                    shutil.copy2(_mp, os.path.join(snap, "version.json"))
                except Exception:                # noqa: BLE001
                    pass
            with open(_mp, "wb") as _f:
                _f.write(_man)
            result["manifest"] = True
            log("update: манифест version.json обновлён с GitHub")
        except Exception as _e:                  # noqa: BLE001
            result["manifest"] = False
            log("update: манифест обновить не удалось: %s" % _e)
        _rotate_update_backups()
        # ── 🔴 V160: МИГРАЦИЯ БАЗЫ (бесшовность через 20 версий) ─────────────────────
        try:
            import plm_database as _DB
            # 🔴 ВАЖНО: мигрируем БАЗУ ЭТОЙ ПАПКИ (`HERE\db`), а не «активную» чужую.
            # Живой дефект (найден пробой 03.11.2026): `migrate()` без пути брал `_live_db()`
            # и менял схему БОЕВОЙ базы, пока обновлялась другая папка.
            _local_db = os.path.join(HERE, "db", "plm_reader.db")
            _target = _local_db if os.path.isfile(_local_db) else None
            v_from = _DB.schema_version(_target)
            v_res = _DB.migrate(_target, quiet=True)   # шаг за шагом + бэкап внутри
            if isinstance(v_res, tuple):
                result["migrated"] = {"from": v_res[0], "to": v_res[1]}
            else:
                result["migrated"] = {"from": v_from, "to": v_res}
            log("update: схема БД %s (%s)" % (result["migrated"], _target or "активная"))
        except Exception as e:                       # noqa: BLE001
            result["migrated"] = {"error": str(e)}
            log("update: миграция схемы не выполнена: %s" % e)
        # ── 🔴 V205: АВТО-ОБСЛУЖИВАНИЕ БАЗЫ ПОСЛЕ ОБНОВЛЕНИЯ (закон владельца:
        #  «в обновление внедрять очистку/сжатие/выравнивание автоматически»).
        #  Порядок: канон имён → снятие дублей/само-связей/обрывков → компакт дампов →
        #  VACUUM (по настройке). Каждая операция делает бэкап. Сбои не ломают обновление.
        try:
            # 🔴 V210 (17.11.2026): `scan_config()` возвращает КОРТЕЖ (roots, exclude), а НЕ настройки!
            # Живой дефект (лог 17.11 10:33): `update: авто-обслуживание не выполнено:
            # 'tuple' object has no attribute 'get'` ⇒ normalize/repair/compact/vacuum после
            # обновления НЕ выполнялись. Берём именно НАСТРОЙКИ (`_settings_json()` возвращает dict).
            _cfg2 = _settings_json() or {}
            if bool(_cfg2.get("auto_maintenance", True)):
                import plm_database as _DBm
                _mdb = os.path.join(HERE, "db", "plm_reader.db")
                _mdb = _mdb if os.path.isfile(_mdb) else None
                _mr = {}
                for _nm, _fn in (("normalize", _DBm.normalize_case),
                                 ("repair", _DBm.repair),
                                 ("compact", _DBm.compact_unknown_fields)):
                    try:
                        _mr[_nm] = _fn(_mdb, dry_run=False, quiet=True)
                    except Exception as _x:          # noqa: BLE001
                        _mr[_nm] = {"error": str(_x)}
                if bool(_cfg2.get("auto_vacuum", True)):
                    try:
                        _DBm.vacuum(_mdb)
                        _mr["vacuum"] = True
                    except Exception as _x:          # noqa: BLE001
                        _mr["vacuum"] = {"error": str(_x)}
                result["maintenance"] = _mr
                log("update: авто-обслуживание базы выполнено (normalize/repair/compact%s)"
                    % ("/vacuum" if _mr.get("vacuum") else ""))
        except Exception as _me:                     # noqa: BLE001
            result["maintenance"] = {"error": str(_me)}
            log("update: авто-обслуживание не выполнено: %s" % _me)
        # V109: ГЛАВНАЯ ГРАБЛЯ ШАРЫ. `CREO_GRAPH.html` и `CREO_GRAPH_data.js` НЕ идут в git
        # (в .gitignore: собираются на месте) — поэтому после обновления на шаре оставалась
        # СТАРАЯ страница: без новых превью и без истории. Владелец видел «нет картинок».
        # Теперь страница ПЕРЕСОБИРАЕТСЯ сразу после обновления (в фоне, сбои не ломают апдейт).
        try:
            import plm_graph
            if os.path.isfile(os.path.join(HERE, "plm_graph_page.html")):
                result["graph_rebuild"] = True
        except Exception:                            # noqa: BLE001
            result["graph_rebuild"] = False
        log("update: обновлено %d, устаревших %d, удалено %d, снимок %s"
            % (len(result["updated"]), len(result["obsolete"]),
               len(result["removed"]), snap))
        result["ok"] = True
        return result
    except Exception as e:
        result["error"] = str(e)
        log("update: ОШИБКА %s" % e)
        # ── Откат из снимка: восстановить заменённые файлы ──
        try:
            for name in result.get("updated", []):
                src = os.path.join(snap, name)
                dst = os.path.join(HERE, name)
                if os.path.isfile(src):
                    os.replace(src, dst)            # вернуть исходный
                elif os.path.isfile(dst):
                    try:
                        os.remove(dst)              # файл был новым — удалить
                    except OSError:
                        pass
            log("update: откат из снимка %s" % snap)
        except Exception as re:
            log("update: ОШИБКА ОТКАТА %s" % re)
        return result


# --- УБОРКА ТЯЖЁЛЫХ АРХИВНЫХ ТАБЛИЦ (06.10.2026) -------------------------------------------
# Разум: сырой импорт архивных срезов (снимки/правки/карта) занимал ~6,5 млн строк и раздувал
# боевую базу до 3,2 ГБ. ТЕКУЩЕЕ состояние изделий живёт в `snapshots`/`links`/`derived`,
# история правок — в `changes` (kind='архив'). Окну из архива нужны ТОЛЬКО размеры/история
# (`arch_dims`/`arch_dim_ch`). Остальное — сырьё, удаляем.
ARCH_HEAVY = ("arch_snapshots", "arch_changes", "arch_links", "arch_derived", "arch_tools",
              "arch_fixtures", "arch_mfg_items", "arch_diffs", "arch_extra",
              "arch_dwg_links", "arch_runs")
ARCH_KEEP = ("arch_dims", "arch_dim_ch")


def cleanup_archive_tables(do=False):
    """Убрать ТЯЖЁЛЫЕ архивные таблицы, оставив только РАЗМЕРЫ/ИСТОРИЮ (arch_dims/arch_dim_ch).

    do=False — только показать, сколько занимает; do=True — DROP + VACUUM.
    Возвращает {tables, rows, dropped, error}. Не трогает snapshots/links/derived/changes."""
    out = {"tables": [], "rows": 0, "dropped": [], "error": ""}
    try:
        con = connect()
        try:
            have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for t in ARCH_HEAVY:
                if t in have:
                    try:
                        out["rows"] += con.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
                        out["tables"].append(t)
                    except Exception:
                        pass
            if do and out["tables"]:
                for t in out["tables"]:
                    try:
                        con.execute("DROP TABLE IF EXISTS %s" % t)
                        out["dropped"].append(t)
                    except Exception:
                        pass
                con.commit()
                try:
                    con.execute("VACUUM")
                except Exception as ex:
                    out["vacuum_error"] = str(ex)
        finally:
            con.close()
    except Exception as ex:
        out["error"] = str(ex)
    return out



def main():
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    # Аудит 02.10.2026: CLI обязан видеть те же корни/исключения/порог, что и окно
    _s = {}
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            _s = json.load(f)
    except Exception:
        _s = {}
    _roots, _excl = scan_config(_s)
    _mbv = _s.get("max_size_mb", 24)                   # V86: единое умолчание24; 0 = без ограничения
    _max_mb = float(_mbv) if _mbv not in (None, "") else 24.0
    # V122 ГРАБЛЯ (владелец: «параметры детали задаются ЧЕЛОВЕКОМ, они у всех РАЗНЫЕ»):
    # CLI-скан НЕ передавал правила параметров (`param_cfg`) → `param_sig` записывался как `{}`,
    # и `name`/`designation` собирались ЗАШИТЫМИ правилами БЕЗ склейки владельца:
    # `G11738` получал `name='Винт'` вместо `'Винт ГОСТ 11738-72'` (по правилу `{NAME_1} {NAME_2}`).
    # Поэтому поиск «ГОСТ 11738» ничего не находил. Теперь CLI берёт те же правила, что и окно
    # («Столбцы и параметры…»): `param_designation` / `param_name` / `param_material`.
    _pcfg = {"pdes": _s.get("param_designation"), "pname": _s.get("param_name"),
             "pmat": _s.get("param_material")}
    _pcfg = {k: v for k, v in _pcfg.items() if v}      # пустые не передаём (возьмутся умолчания кода)
    ap = argparse.ArgumentParser(description="PLM Reader " + VERSION)
    ap.add_argument("cmd", choices=["scan", "check", "count", "where", "changes", "tree", "rename-plan"])
    ap.add_argument("model", nargs="?")
    ap.add_argument("new", nargs="?")
    ap.add_argument("--roots", nargs="+", default=None,
                    help="корни скана; по умолчанию — папки сканирования ИЗ НАСТРОЕК")
    ap.add_argument("--limit", type=float, default=120.0)
    ap.add_argument("--max-mb", type=float, default=_max_mb,
                    help="порог размера файла, МБ (по умолчанию из настроек: %s)" % _max_mb)
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--depth", type=int, default=4)
    ap.add_argument("--max-depth", type=int, default=0)
    ap.add_argument("--full", action="store_true", help="перечитать все файлы заново (дозаполнить поля)")
    a = ap.parse_args()
    roots = a.roots or _roots or DEFAULT_ROOTS
    if a.cmd == "scan":
        scan_to_base(roots, a.max_mb, a.limit, (a.max_depth or None), full=a.full, exclude=_excl,
                     param_cfg=_pcfg)
    elif a.cmd == "check":
        do_check(roots if roots != DEFAULT_ROOTS else None, a.max_mb, (a.max_depth or None),
                 exclude=_excl)
    elif a.cmd == "count":
        inventory(roots, a.max_mb, max_depth=(a.max_depth or None))
    elif a.cmd == "where":
        do_where(a.model or "")
    elif a.cmd == "tree":
        do_tree(a.model, a.depth)
    elif a.cmd == "rename-plan":
        do_rename_plan(a.model or "", a.new or "")
    else:
        do_changes(a.n)


if __name__ == "__main__":
    main()


