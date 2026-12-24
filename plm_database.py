# -*- coding: utf-8 -*-
r"""
plm_database.py — DATABASE: обслуживание базы ПЛМ (владелец схемы).

РОЛЬ (архитектура §0.0):
    Сканер   → ЧИТАЕТ файлы → ЧЕРНОВИК (структура)
    Database → ПРОВЕРЯЕТ черновик → ПУБЛИКУЕТ в боевую базу (атомарно)

ЗАКОНЫ:
    • Прямая запись в боевую ЗАПРЕЩЕНА (только через публикацию!)
    • Схему меняет ТОЛЬКО Database
    • Публикация — через `engine._publish()` (бэкап + versioned + подмена)

КОМАНДЫ:
    python plm_database.py stats                 — статистика боевой базы
    python plm_database.py check                 — проверка целостности
    python plm_database.py schema                — ВЕРСИЯ СХЕМЫ (база / код) + список миграций
    python plm_database.py migrate [--db ПУТЬ]   — ПРИВЕСТИ БАЗУ К СХЕМЕ (шаг за шагом)
    python plm_database.py validate <draft.db>   — проверка черновика
    python plm_database.py publish <draft.db>    — публикация в боевую
    python plm_database.py check [--full] [--no-cache] — целостность + индексы + diff схемы + аудит данных
    python plm_database.py schema-snapshot          — снимок DDL схемы в JSON (перед миграцией)
    python plm_database.py ensure-indexes           — создать индексы на связующих колонках
    python plm_database.py indexes                  — создать индексы (ensure_indexes)
    python plm_database.py reindex                  — REINDEX + ANALYZE (функция reindex)
    python plm_database.py vacuum                   — сжать базу
    python plm_database.py backup                   — бэкап боевой базы
    python plm_database.py export-docs              — паспорт схемы + 4 Mermaid ER-диаграммы
    python plm_database.py doctor  [--db ПУТЬ]      — ПОДРОБНЫЙ диагноз базы (СТРОГО READ-ONLY)
    python plm_database.py selftest                 — встроенный регресс-тест (временная БД)
    python plm_database.py repair [--apply] [--db ПУТЬ] — ОЧИСТКА связей (dry-run по умолчанию)
    python plm_database.py compact [--apply] [--db ПУТЬ] — ОБРЕЗКА длинных дампов unknown_fields
    python plm_database.py normalize [--apply] [--db ПУТЬ] — ВЫРАВНИВАНИЕ регистра имён моделей
    python plm_database.py backfill-media [--db ПУТЬ] — ДОБОР ПРЕВЬЮ В media (только media)

КОДЫ ВОЗВРАТА `check`: 0 — чисто, 1 — предупреждения, 2 — ошибки.
Флаг `--json` — структурированный вывод с кодами проблем (ORPHAN / DUPLICATE /
SELF_LINK / EMPTY_KEY / MISSING_INDEX / EXTRA_COLUMN).

МИГРАЦИИ (ЗАКОН, живое состояние схемы):
    Схема ВЕРСИОНИРУЕТСЯ: `meta.schema_version` (в базе) ↔ `SCHEMA_VERSION` (в коде).
      N == M  → всё в порядке;
      N <  M  → Database мигрирует ШАГ ЗА ШАГОМ (N→N+1→…→M), каждый шаг в транзакции;
      N >  M  → СТОП «база новее программы» — НИЧЕГО не ломать (правило README §1).

    🔴 ЗАПРЕЩЕНО: `DROP`/переименование колонок и таблиц без прямого слова владельца.
       Разрешено: `ALTER TABLE ... ADD COLUMN` (данные НЕ теряются).
    🔴 БЭКАП ПЕРЕД МИГРАЦИЕЙ — обязателен.
    🔴 Данные (заполнение новых колонок) — ОТДЕЛЬНЫМ проходом (сканер), не в миграции.
"""
import datetime
import json
import os
import re
import shutil
import sqlite3
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import plm_logger as _LOG   # V242: сквозной журнал по подслоям (подслой БД)


# ═══════════════════════════════════════════════════════════════════════════════
# РЕЕСТР МИГРАЦИЙ — ОДНО МЕСТО (добавлять ТОЛЬКО сюда)
#   Каждая запись: (версия_ОТ, функция). Функция переводит схему РОВНО на +1.
#   Функция получает коннект и ОБЯЗАНА быть безопасной:
#   только ADD COLUMN / CREATE TABLE / CREATE INDEX. Данные не трогаем.
# ═══════════════════════════════════════════════════════════════════════════════
SCHEMA_VERSION = 12         # ← версия схемы, которую ждёт ЭТОТ код (V248: health.regen_state)
                            # V248 (16.12.2026): 11 → 12 — `_mig_11_to_12`: `health.regen_state`
                            # — канон бейджа регенерации (clean / dirty / archive_797). Только
                            # ADD COLUMN; данные заполняет сканер (свои таблицы), при открытии
                            # карточки статус дочитывается (`plm_scanner.ensure_regen_status`).
                            # V235 (13.12.2026): 7 → 8 — `_mig_7_to_8`: кэш структурных подписей
                            # аналогов `plm_analog_sig` + перевёрнутый индекс `plm_analog_sig_terms`.
                            # Миграция создаёт ТОЛЬКО таблицы/индексы; заполнение — воркер
                            # `analog_index_worker.py` (закон: данные — отдельным проходом).
                            # V226 (09.12.2026): 4 → 5 — `_mig_4_to_5`: таблица `media` (BLOB)
                            # становится ШТАТНОЙ миграцией (раньше жила только в SCHEMA/engine.connect,
                            # поэтому `migrate()` её не создавал и schema_version её не отражал).
                            # V171 (05.11.2026): 3 → 4 — миграция `_mig_3_to_4`: ИНДЕКСЫ по колонкам
                            # очистки (`write_item` делал 17 DELETE без индекса ⇒ полный скан таблиц).
                            # ЗАМЕР: запись 168 мс/файл → 1 мс/файл (ускорение скана в 168 раз).
                            # V170: 2 → 3 — `_mig_2_to_3` чистит следы V167 (дубли связей).
                            # V176 (05.11.2026): 2 → 3 — миграция `_mig_2_to_3` ЧИСТИТ СЛЕДЫ V167
                            # (дубли связей: `child` с расширением 10 107 · само-связи 471 ·
                            # раздутая достройка `built` 28 314 · граф). У ВСЕХ, АВТОМАТИЧЕСКИ
                            # при обновлении. Слово владельца: «программу обновляют ДРУГИЕ ЛЮДИ,
                            # как они что-то почистят?» — вот так: миграцией, а не руками.

# ════════════════════════════════════════════════════════════════════════════════
# ЭТАЛОН СХЕМЫ — ожидаемые таблицы и колонки (для diff-аудита в `check`)
# ═══════════════════════════════════════════════════════════════════════════════
SCHEMA = {
    # 🔴 V192: +4 колонки, которые пишет СКАНЕР и добавляет миграция (`file_name/file_ext/
    # file_version/version`) — раньше давали ложный шум «лишние колонки» в `check`.
    "snapshots":   ["path", "model", "folder", "size", "mtime", "volume", "material", "name", "designation", "rev", "author", "revdate", "role", "seen", "hist", "creo", "created", "pdata", "file_name", "file_ext", "file_version", "version"],
    "params":      ["path", "model", "name", "type", "value"],
    "bodies":      ["path", "model", "folder", "version", "body_id", "seq", "volume", "density", "surfarea", "mass"],
    "materials":   ["path", "model", "name", "description", "mtype", "density", "n_props", "system"],
    "master_mat":  ["path", "model", "current_material", "master_name", "reported_name", "has_master"],
    "matrices":    ["path", "model", "field", "dims", "vals"],
    "components":  ["path", "model", "comp", "count", "kind"],
    "drawing":     ["path", "model", "source_models", "states", "uniq_name", "sheet_size"],
    "features":    ["path", "model", "feat_id", "defs", "typenum", "typename", "symbol_key", "parent_id", "seq"],
    "dimensions":  ["path", "model", "feat_id", "dim_type", "nominal", "tol_class", "tol_type", "bound", "dim_name"],
    "dim_all":     ["path", "model", "feat_id", "nominal", "idx"],
    "equations":   ["path", "model", "kind", "name", "expression", "old_val", "new_val", "feat_id"],
    "health":      ["path", "model", "regen", "reg_status", "inactive", "geom_rev", "regen_state"],
    "history":     ["path", "model", "ts", "user", "computer", "creo", "rev", "action", "ts_int"],
    "changes":     ["id", "item", "rev", "kind", "descr", "who", "ts"],
    "family":      ["generic", "instance", "params", "source"],
    "graph_nodes": ["model", "kind", "folder", "path", "size", "volume", "material", "creo", "rev", "n_down", "n_up", "has_media", "system", "confidence", "status"],
    "graph_edges": ["from", "to", "kind", "dir", "origin", "qty", "channel", "status", "system", "confidence"],
    "links":       ["parent", "child", "qty", "source", "origin", "kind"],
    "derived":     ["child", "base", "kind", "source", "origin"],
    "arch_dims":   ["arch_date", "model", "dims"],
    # ══ 🔴🔴 V192 «ЭТАЛОН = РЕАЛЬНОСТЬ»: эти 10 таблиц ПИШУТ сканер/построители, но их НЕ БЫЛО
    # в эталоне ⇒ `check`/`ensure_indexes`/`doctor` их не видели («слепая зона»: 21 из 31).
    # Колонки — замер по живой базе (`PRAGMA table_info`), сверено с DDL в `engine.SCHEMA`.
    "items":          ["item_key", "model", "folder", "n_files", "n_versions", "exts", "last_mtime"],
    "item_ver":       ["item_key", "version", "ext"],
    "props":          ["child", "prop", "value", "source"],
    "folders":        ["path", "parent", "depth", "models", "files", "seen"],
    "tools":          ["path", "model", "tool_id", "n_params", "assem"],
    "mass_props":     ["path", "model", "name", "value"],
    "unknown_fields": ["path", "model", "name", "count"],
    "graph_metrics":  ["k", "v"],
    "meta":           ["k", "v"],
    # `arch_dim_ch`: РЕАЛЬНО 6 колонок (замер + читатели plm_graph/plm_history). DDL в `engine.py`
    # был устаревшим (3 колонки с `ch`) — исправлен синхронно в V192.
    "arch_dim_ch":    ["arch_date", "model", "dim", "old_val", "new_val", "kind"],
    # 🔴 V225: `media` — превью CAD в БД; ключ `path` общий с `snapshots`, каскад при удалении.
    "media":          ["id", "path", "model", "preview_blob", "preview_fmt", "size", "sha", "ts"],
    "mesh_blobs":     ["id", "path", "model", "blob", "source", "n_verts", "n_faces", "n_lines",
                       "size", "src_sha", "src_mtime", "ts"],
    "occurrences":    ["parent", "child", "instance_path", "refset", "load_state", "qty", "transform", "source"],
    # 🔴 V235: кэш структурных подписей аналогов (Контур 1) — пишет analog_index_worker.
    # 🔴 V237 (A2): sim_geo/sim_hash — гео-топо отпечаток (blended), пишет geo_similarity_worker.
    # 🔴 V240 (Этап 1, 15.12.2026): geo_sig/topo_sig/gt_hash — профиль габаритов и топологии,
    # пишет analog_index_worker (отдельный проход).
    "plm_analog_sig":       ["model", "n_feat", "n_dim", "n_mat", "n_link", "mass_avg",
                             "feat_json", "dim_json", "mat_json", "link_json", "sig_hash",
                             "built_ts", "sim_geo", "sim_hash", "geo_sig", "topo_sig", "gt_hash"],
    "plm_analog_sig_terms": ["kind", "term", "model"],
}

# Колонки, по которым должны быть индексы (связующие ключи между таблицами)
LINK_COLS = {"model", "path", "item", "instance", "parent", "child", "base", "from", "to",
             # 🔴 V192: связующий ключ изделий (`items`/`item_ver`) — раньше индекса не получал.
             "item_key"}

# ════════════════════════════════════════════════════════════════════════════════
# V187: ЕДИНЫЙ ИСТОЧНИК для аудита висячих ссылок (используют `check` и `doctor`)
# ════════════════════════════════════════════════════════════════════════════════
ORPHAN_PAIRS = [
    ("params", "model", "snapshots", "model"),
    ("params", "path", "snapshots", "path"),
    ("bodies", "model", "snapshots", "model"),
    ("bodies", "path", "snapshots", "path"),
    ("materials", "model", "snapshots", "model"),
    ("materials", "path", "snapshots", "path"),
    ("master_mat", "model", "snapshots", "model"),
    ("master_mat", "path", "snapshots", "path"),
    ("matrices", "model", "snapshots", "model"),
    ("matrices", "path", "snapshots", "path"),
    ("components", "model", "snapshots", "model"),
    ("components", "path", "snapshots", "path"),
    ("drawing", "model", "snapshots", "model"),
    ("drawing", "path", "snapshots", "path"),
    ("features", "model", "snapshots", "model"),
    ("features", "path", "snapshots", "path"),
    ("dimensions", "model", "snapshots", "model"),
    ("dimensions", "path", "snapshots", "path"),
    ("dim_all", "model", "snapshots", "model"),
    ("dim_all", "path", "snapshots", "path"),
    ("equations", "model", "snapshots", "model"),
    ("equations", "path", "snapshots", "path"),
    ("health", "model", "snapshots", "model"),
    ("health", "path", "snapshots", "path"),
    ("history", "model", "snapshots", "model"),
    ("history", "path", "snapshots", "path"),
    ("arch_dims", "model", "snapshots", "model"),
    ("arch_dim_ch", "model", "snapshots", "model"),
    ("graph_nodes", "model", "snapshots", "model"),
    ("graph_nodes", "path", "snapshots", "path"),
    ("changes", "item", "snapshots", "model"),
    ("family", "instance", "snapshots", "model"),
    ("links", "parent", "snapshots", "model"),
    ("links", "child", "snapshots", "model"),
    ("derived", "base", "snapshots", "model"),
    ("derived", "child", "snapshots", "model"),
    ("graph_edges", "from", "graph_nodes", "model"),
    ("graph_edges", "to", "graph_nodes", "model"),
]

# V187: АРХИВНЫЕ ИСТОРИЧЕСКИЕ таблицы — Purge-safe: удалять НЕЛЬЗЯ (это история).
ARCHIVE_TABLES = ("changes", "history", "arch_dims", "arch_dim_ch")

# V187: машинные коды проблем (для `check --json`)
CHECK_CODES = ("ORPHAN", "ORPHAN_EXT", "DUPLICATE", "SELF_LINK", "EMPTY_KEY", "MISSING_INDEX", "EXTRA_COLUMN")

# V191: потолок значения в `unknown_fields` (как UF_FIELD_MAX в сканере).
# Причина: дамп ~1300 имён полей на файл ≈ 20 КБ/строку → таблица раздулась до 1185 МБ.
UF_VALUE_MAX = 512

# V214: порог доли пустых страниц для авто-VACUUM после скана (не чаще 1 раза в сутки).
AUTO_VACUUM_PCT = 35.0

# Путь к конфигурации tbls для генерации документации
TBL_CONFIG_PATH = os.path.join(os.path.dirname(HERE), "..", "..", "repo", "Creo", "PLM", "db_schema", ".tbls.yml")
TBL_CONFIG_PATH = os.path.abspath(TBL_CONFIG_PATH)

# ════════════════════════════════════════════════════════════════════════════════
# Г. Защита от сетевых блокировок (connect_safe): timeout + retry, journal_mode=DELETE
# ════════════════════════════════════════════════════════════════════════════════
def connect_safe(p, timeout=30, retries=5):
    """Подключение к SQLite с таймаутом и повторами при 'database is locked'.

    Единый журнал — WAL (решение владельца 09.12.2026), плюс busy_timeout для сетевой шары.
    """
    t0 = time.time()
    last_err = None
    for i in range(retries):
        try:
            con = sqlite3.connect(p, timeout=timeout)
            # Единый источник истины по журналу — WAL (владелец, 09.12.2026)
            try:
                con.execute("PRAGMA journal_mode=WAL").fetchone()
                con.execute("PRAGMA busy_timeout=5000")
                # 🔴 V243 (Этап 2, 15.12.2026): ПРАГМА, ВЛИЯЮЩИЕ НА ПЛАН. `engine.connect()`
                # ставит кэш 64 МБ и temp_store=MEMORY, а здесь оставались значения по умолчанию
                # (кэш 2 МБ, temp_store=FILE) — один и тот же запрос в двух подключениях
                # планировался и исполнялся по-разному. Приводим к одному источнику.
                con.execute("PRAGMA cache_size=-65536")
                con.execute("PRAGMA temp_store=MEMORY")
            except sqlite3.Error as e:
                pass
                _LOG.emit("db", "INFO", "connect.pragma", 0, False, str(e))
            _LOG.emit("db", "INFO", "connect", int((time.time() - t0) * 1000), True,
                      os.path.basename(p))
            return con
        except sqlite3.OperationalError as e:
            last_err = e
            msg = str(e).lower()
            if "database is locked" in msg or "locked" in msg:
                time.sleep(0.5 * (i + 1))
                continue
            raise
    raise last_err


# ════════════════════════════════════════════════════════════════════════════════
# Д. Снимок схемы перед миграцией (schema_snapshot): DDL -> JSON рядом с БД
# ════════════════════════════════════════════════════════════════════════════════
def schema_snapshot(db_path=None):
    """Сохранить DDL всех объектов из sqlite_master в JSON рядом с базой."""
    p = _arg_db(db_path)
    if not p or not os.path.isfile(p):
        print("база не найдена:", p)
        return None
    con = connect_safe(p)
    try:
        cur = con.cursor()
        cur.execute("SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL")
        snapshot = {}
        for typ, name, sql in cur.fetchall():
            snapshot.setdefault(typ, []).append({"name": name, "sql": sql})
    finally:
        con.close()
    snap_path = p + ".schema_snapshot.json"
    with open(snap_path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, ensure_ascii=False, indent=2)
    print("снимок схемы:", snap_path)
    return snap_path


def _has_col(cur, table, col):
    """Есть ли колонка `col` в таблице `table` (без падения на отсутствии)."""
    try:
        return col in [r[1] for r in cur.execute("PRAGMA table_info(%s)" % table)]
    except sqlite3.Error:
        return False


def _has_table(cur, table):
    return bool(cur.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())


def _mig_0_to_1(con):
    """V0 → V1: завести `meta.schema_version` + индексы паспорта.

    Ничего не удаляем: только `CREATE TABLE IF NOT EXISTS` и `CREATE INDEX IF NOT EXISTS`.
    """
    cur = con.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
    for s in (
        "CREATE INDEX IF NOT EXISTS ix_snap_model ON snapshots(model)",
        "CREATE INDEX IF NOT EXISTS ix_snap_folder ON snapshots(folder)",
        "CREATE INDEX IF NOT EXISTS ix_snap_des ON snapshots(designation)",
    ):
        try:
            cur.execute(s)
        except sqlite3.Error as e:
            pass          # нет таблицы `snapshots` — пропускаем (база ещё пустая)
            _LOG.emit("db", "WARN", "mig_0_to_1.index", 0, False, "%s | %s" % (s, e))
    con.commit()


def _mig_1_to_2(con):
    """V1 → V2: колонки ФАЙЛА в `snapshots` + `file_*` в `items`.

    ЗАЧЕМ: «прям ИМЯ ФАЙЛА писать первым! тогда будет понятно что есть что,
    а где реально дубли» (слово владельца 03.11.2026). Имя файла С РАСШИРЕНИЕМ,
    БЕЗ номера версии (`.prt.1` → `.prt`).

    🔴 Только ADD COLUMN — данные целы (старые строки: новые поля = NULL,
    заполняются следующим сканом).
    """
    cur = con.cursor()
    # snapshots: файл как первичное
    for col, typ in (("file_name", "TEXT"), ("file_ext", "TEXT"), ("file_version", "INTEGER")):
        if not _has_col(cur, "snapshots", col):
            cur.execute("ALTER TABLE snapshots ADD COLUMN %s %s" % (col, typ))
    # items: расширение — часть КЛЮЧА изделия (file ≠ деталь/сборка/чертёж)
    # ⚠️ ЖИВОЙ ФАКТ: в СТАРОЙ базе (V0, 14 таблиц) `items` ЕЩЁ НЕТ — она появилась в V141.
    #    Поэтому колонки добавляем ТОЛЬКО если таблица есть (иначе пропускаем — сканер создаст).
    if _has_table(cur, "items"):
        for col, typ in (("file_exts", "TEXT"), ("n_files", "INTEGER")):
            if not _has_col(cur, "items", col):
                cur.execute("ALTER TABLE items ADD COLUMN %s %s" % (col, typ))
    for s in ("CREATE INDEX IF NOT EXISTS ix_snap_fname ON snapshots(file_name)",
              "CREATE INDEX IF NOT EXISTS ix_snap_fext ON snapshots(file_ext)"):
        try:
            cur.execute(s)
        except sqlite3.Error as e:
            pass
            _LOG.emit("db", "WARN", "mig_1_to_2.index", 0, False, "%s | %s" % (s, e))
    con.commit()


def _mig_2_to_3(con):
    """V2 → V3: ЧИСТКА СЛЕДОВ V167 (дубли связей) — АВТОМАТИЧЕСКИ, у ВСЕХ.

    🔴 ЗАЧЕМ (живой разбор 05.11.2026, слово владельца): «программу обновляют ДРУГИЕ ЛЮДИ,
    как они что-то почистят?» — верно: чистка руками невозможна, она ОБЯЗАНА быть в коде.

    ЧТО ЧИСТИТСЯ и почему:
      1) `links` со `child` С РАСШИРЕНИЕМ (`.ASM`/`.PRT`/`.DRW`) — 10 107 строк.
         Причина: правка V167 писала `parent` стемом, а `child` — сырым именем с расширением
         ⇒ одна деталь жила ДВУМЯ узлами графа. Замер: 10 107 таких строк.
      2) `links` где `parent == child` (регистр не важен) — 471 строка.
         Это «сборка входит сама в себя» — мусор, в графе даёт петлю.
      3) `links` с `origin='built'` — 28 314 строк. Достройка РАЗДУЛАСЬ в 8.5 раз
         (норма 3 340) из-за тех же двойников. Достройка ИДЕМПОТЕНТНА — её перестроит
         `plm_build_links` после скана уже по ЧИСТЫМ данным.
      4) `graph_edges`/`graph_nodes` — очищаются (перестроит `plm_graph_build`).
         Замер: рёбра выросли 66 365 → 100 938 из-за дублей.

    ⚠️ ДАННЫЕ СКАНОВ (`snapshots`/`params`/`history`/`derived`/…) НЕ ТРОГАЕМ.
    ⚠️ Связи `real` (прочитанные из файлов, без расширения, без петли) НЕ ТРОГАЕМ.
    Итог: `links` 88 170 → ~49 300 (убираем 10 578 дублей + 28 314 раздутой достройки).
    """
    cur = con.cursor()
    if not _has_table(cur, "links"):
        return
    # 1) двойники: child с расширением Creo
    # 🔴🔴 V179 (05.11.2026, владелец: «где же чертежи? связей чертёж→модель нет»):
    # ЖИВОЙ ДЕФЕКТ: этот DELETE снёс СВЯЗИ `dwg` И `mfg`! Сканер пишет их ИМЕНЕМ С РАСШИРЕНИЕМ
    # (`extract_links` даёт `model_names = ['23-1013GRI-M2.ASM']`), т.е. ВСЕ `dwg`-связи попадали
    # под маску `.ASM`/`.PRT` и удалялись. Замер: было 822 `dwg` на 2 687 файлах → в базе осталось 3.
    # ЛЕЧЕНИЕ: НЕ трогаем каналы `dwg`/`mfg` — у них имя с расширением ЗАКОННО (это имя файла модели,
    # как его записал Creo). Чистим двойников ТОЛЬКО среди составных каналов (`plm_tree`, `asm_comp`,
    # `family`, `mentions`) — там расширение действительно лишнее.
    _del_err = 0                              # V270: глухой DELETE в миграции — считаем
    _failed = []
    for pat in ("%.ASM", "%.PRT", "%.DRW", "%.asm", "%.prt", "%.drw", "%.m_p", "%.M_P"):
        try:
            cur.execute("DELETE FROM links WHERE child LIKE ? "
                        "AND COALESCE(source,'') NOT IN ('dwg','mfg')", (pat,))
        except sqlite3.Error:
            _del_err += 1
            _failed.append("links_like" + pat)
    # 2) само-связи: сборка «входит сама в себя»
    try:
        cur.execute("DELETE FROM links WHERE LOWER(parent)=LOWER(child)")
    except sqlite3.Error:
        _del_err += 1
        _failed.append("links_self")
    # 3) раздутая достройка: перестроится из чистых данных
    try:
        cur.execute("DELETE FROM links WHERE COALESCE(origin,'')='built'")
    except sqlite3.Error:
        _del_err += 1
        _failed.append("links_built")
    # 3б) 🔴 V172: МУСОР НАСЛОЕНИЯ («обратное обратное …») в derived — от зацикливания достройки.
    #     Замер боевой базы: 408 строк с двойным «обратное», 3 049 с любым «обратное».
    #     Все `built` сносим, «обратные» виды — тоже (перестроятся чисто, см. `_pairs_kind` V172).
    try:
        cur.execute("DELETE FROM derived WHERE COALESCE(origin,'')='built'")
    except sqlite3.Error:
        _del_err += 1
        _failed.append("derived_built")
    try:
        cur.execute("DELETE FROM derived WHERE kind LIKE '%обратно%' AND kind LIKE '%обратно%обратно%'")
    except sqlite3.Error:
        _del_err += 1
        _failed.append("derived_double")
    # 4) граф: перестроится построителем
    for t in ("graph_edges", "graph_nodes", "graph_metrics"):
        if _has_table(cur, t):
            try:
                cur.execute("DELETE FROM [%s]" % t)
            except sqlite3.Error:
                _del_err += 1
                _failed.append(t)
    con.commit()
    if _del_err:
        print("  ОШИБКА DELETE (%d): %s | _mig_2_to_3" % (_del_err, ",".join(_failed)))


def _mig_3_to_4(con):
    """V3 → V4: ИНДЕКСЫ ПО КОЛОНКАМ ОЧИСТКИ (ускорение скана в 168 раз).

    🔴 ЗАЧЕМ (замер 05.11.2026, владелец: «2 недели назад всё читалось быстро»):
    `plm_scanner.write_item` перед записью делает 17× `DELETE FROM <таблица> WHERE <колонка>=?`.
    У этих таблиц НЕ БЫЛО ИНДЕКСА по колонке удаления ⇒ SQLite сканировал ВСЮ таблицу на КАЖДЫЙ
    файл (matrices 1 068 156 строк · arch_dims 248 572 · snapshots 59 299 · dim_all 45 895 …).
    ЗАМЕР: запись 168.0 мс/файл → 1.0 мс/файл С ИНДЕКСАМИ. 9 719 файлов: 30 минут → 10 секунд.

    ⚠️ Сам `connect()` уже создаёт эти индексы (`SCHEMA` → `CREATE INDEX IF NOT EXISTS`),
    миграция нужна для баз, которые НЕ проходят `connect()` (обслуживание, пробы, аудит),
    и чтобы поднять `schema_version` (видно, что база «догнала»).
    Идемпотентно: `IF NOT EXISTS` — повторный прогон безвреден.
    """
    cur = con.cursor()
    if not _has_table(cur, "snapshots"):
        return
    for sql in (
        "CREATE INDEX IF NOT EXISTS ix_snap_path ON snapshots(path)",
        "CREATE INDEX IF NOT EXISTS ix_matrices_path ON matrices(path)",
        "CREATE INDEX IF NOT EXISTS ix_dimall_path ON dim_all(path)",
        "CREATE INDEX IF NOT EXISTS ix_components_path ON components(path)",
        "CREATE INDEX IF NOT EXISTS ix_bodies_path ON bodies(path)",
        "CREATE INDEX IF NOT EXISTS ix_mastermat_path ON master_mat(path)",
        "CREATE INDEX IF NOT EXISTS ix_drawing_path ON drawing(path)",
        "CREATE INDEX IF NOT EXISTS ix_tools_path ON tools(path)",
        "CREATE INDEX IF NOT EXISTS ix_derived_child ON derived(child)",
        "CREATE INDEX IF NOT EXISTS ix_derived_base ON derived(base)",
        "CREATE INDEX IF NOT EXISTS ix_props_child ON props(child)",
        "CREATE INDEX IF NOT EXISTS ix_archdims_date ON arch_dims(arch_date)",
        "CREATE INDEX IF NOT EXISTS ix_archdimch_date ON arch_dim_ch(arch_date)",
    ):
        try:
            cur.execute(sql)
        except sqlite3.Error as e:
            pass          # нет таблицы/колонки в этой базе — пропускаем
            _LOG.emit("db", "WARN", "mig_3_to_4.index", 0, False, "%s | %s" % (sql, e))
    con.commit()


def _mig_4_to_5(con):
    """V4 → V5: СДЕЛАТЬ `media` (превью CAD в BLOB) ШТАТНОЙ ЧАСТЬЮ СХЕМЫ.

    🔴 ЗАЧЕМ (09.12.2026, V226): таблица `media` появилась в V225 только в `plm_schema.SCHEMA`
    и создавалась лишь через `engine.connect()->executescript(SCHEMA)`. `plm_database.migrate()`
    (а значит и `sync_by_manifest`, и `auto_maintain`) её НЕ создавал, а `SCHEMA_VERSION=4` её
    не отражал. Теперь `media` — полноценный шаг миграции: её получит ЛЮБАЯ база на любой машине.

    Только `CREATE ... IF NOT EXISTS` — данные и прочие таблицы не трогаются. Идемпотентно.
    """
    cur = con.cursor()
    cur.execute(
        "CREATE TABLE IF NOT EXISTS media ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT, model TEXT, "
        "preview_blob BLOB, preview_fmt TEXT, size INTEGER, sha TEXT UNIQUE, ts TEXT)")
    for sql in (
        "CREATE INDEX IF NOT EXISTS ix_media_path ON media(path)",
        "CREATE INDEX IF NOT EXISTS ix_media_model ON media(model)",
    ):
        try:
            cur.execute(sql)
        except sqlite3.Error as e:
            pass
            _LOG.emit("db", "WARN", "mig_4_to_5.index", 0, False, "%s | %s" % (sql, e))
    con.commit()


def _mig_5_to_6(con):
    """V5 → V6 (P1, 09.12.2026): статусы/система/уверенность рёбер и узлов + FTS5.

    Смысл: новое окно `/plm/` должно показывать Compass-статусы честно (без выдумки),
    различать Creo/CATIA/NX и искать по паспортам. Колонки добавляются с NULL/дефолтами;
    существующие строки получают `status`: built → built, остальные → unverified.
    FTS5 — виртуальная таблица `plm_search`; если сборка SQLite не знает FTS5, шаг мягко
    пропускается (поиск API уйдёт в LIKE).
    """
    cur = con.cursor()
    adds = [
        ("graph_nodes", "system", "system TEXT"),
        ("graph_nodes", "confidence", "confidence TEXT"),
        ("graph_nodes", "status", "status TEXT"),
        ("graph_edges", "status", "status TEXT"),
        ("graph_edges", "system", "system TEXT"),
        ("graph_edges", "confidence", "confidence TEXT"),
    ]
    for table, col, decl in adds:
        try:
            if not _has_col(cur, table, col):
                cur.execute("ALTER TABLE %s ADD COLUMN %s" % (table, decl))
        except sqlite3.Error as e:
            _LOG.emit("db", "ERROR", "mig_5_to_6.addcol", 0, False, "%s.%s | %s" % (table, col, e))
    for sql in (
        "UPDATE graph_edges SET status=CASE WHEN origin='built' THEN 'built' ELSE 'unverified' END WHERE status IS NULL",
        "UPDATE graph_nodes SET status='unverified' WHERE status IS NULL",
        "UPDATE graph_edges SET system='creo' WHERE system IS NULL",
        "UPDATE graph_nodes SET system='creo' WHERE system IS NULL",
        "UPDATE graph_edges SET confidence=CASE WHEN origin='built' THEN 'built' ELSE 'real' END WHERE confidence IS NULL",
        "UPDATE graph_nodes SET confidence='real' WHERE confidence IS NULL",
        "CREATE INDEX IF NOT EXISTS ix_graph_edges_status ON graph_edges(status)",
        "CREATE INDEX IF NOT EXISTS ix_graph_nodes_status ON graph_nodes(status)",
    ):
        try:
            cur.execute(sql)
        except sqlite3.Error as e:
            pass
            _LOG.emit("db", "WARN", "mig_5_to_6.stmt", 0, False, "%s | %s" % (sql, e))
    try:
        cur.execute("CREATE VIRTUAL TABLE IF NOT EXISTS plm_search USING fts5("
                    "model, designation, name, material, path, params, tokenize='unicode61')")
        cur.execute("DELETE FROM plm_search")
        cur.execute(
            "INSERT INTO plm_search(model,designation,name,material,path,params) "
            "SELECT s.model, COALESCE(s.designation,''), COALESCE(s.name,''), "
            "COALESCE(s.material,''), COALESCE(s.path,''), '' FROM snapshots s "
            "WHERE s.rowid IN (SELECT MAX(rowid) FROM snapshots GROUP BY model)")
    except sqlite3.Error as e:
        _soft_log("FTS5 plm_search: %s — поиск будет LIKE" % e)
    con.commit()


def _mig_6_to_7(con):
    """V6 → V7 (P2, 09.12.2026): таблица `occurrences` + базовое заполнение из `links`.

    Occurrence — вхождение компонента в сборку (путь/refset/load_state), отдельно от
    файла-модели. Для Creo-данных instance_path строится как parent>child, refset/load_state
    честно пустые («—»), transform пустой. Идемпотентно: повторный запуск не плодит строки.
    """
    cur = con.cursor()
    cur.execute(
        "CREATE TABLE IF NOT EXISTS occurrences ("
        "parent TEXT, child TEXT, instance_path TEXT, refset TEXT, load_state TEXT, "
        "qty INTEGER, transform TEXT, source TEXT)")
    for sql in ("CREATE INDEX IF NOT EXISTS ix_occurrences_parent ON occurrences(parent)",
                "CREATE INDEX IF NOT EXISTS ix_occurrences_child ON occurrences(child)"):
        try:
            cur.execute(sql)
        except sqlite3.Error as e:
            pass
            _LOG.emit("db", "WARN", "mig_6_to_7.index", 0, False, "%s | %s" % (sql, e))
    try:
        have = cur.execute("SELECT COUNT(*) FROM occurrences").fetchone()[0]
    except sqlite3.Error:
        have = 0
    if not have:
        cur.execute(
            "INSERT INTO occurrences(parent,child,instance_path,refset,load_state,qty,transform,source) "
            "SELECT parent, child, parent||'>'||child, '', '', SUM(COALESCE(qty,1)), '', 'links' "
            "FROM links WHERE (origin IS NULL OR origin<>'built') "
            "AND (source IS NULL OR source NOT IN ('mentions')) GROUP BY parent, child")
    con.commit()


def _mig_7_to_8(con):
    """V7 → V8 (V235, 13.12.2026): кэш структурных подписей конструктивных аналогов.

    Создаёт `plm_analog_sig` (по одной строке на модель) и перевёрнутый индекс
    `plm_analog_sig_terms` (термин → модель). Таблицы пустые: заполнение — ОТДЕЛЬНЫЙ проход
    `analog_index_worker.py` (закон миграций: здесь только CREATE TABLE/INDEX). Идемпотентно.
    """
    cur = con.cursor()
    cur.execute(
        "CREATE TABLE IF NOT EXISTS plm_analog_sig ("
        "model TEXT PRIMARY KEY, n_feat INTEGER, n_dim INTEGER, n_mat INTEGER, n_link INTEGER, "
        "mass_avg REAL, feat_json TEXT, dim_json TEXT, mat_json TEXT, link_json TEXT, "
        "sig_hash TEXT, built_ts TEXT)")
    cur.execute(
        "CREATE TABLE IF NOT EXISTS plm_analog_sig_terms (kind TEXT, term TEXT, model TEXT)")
    for sql in ("CREATE INDEX IF NOT EXISTS ix_analog_sig_hash ON plm_analog_sig(sig_hash)",
                "CREATE INDEX IF NOT EXISTS ix_analog_sig_terms_kind_term "
                "ON plm_analog_sig_terms(kind, term)",
                "CREATE INDEX IF NOT EXISTS ix_feat_model ON features(model)",
                "CREATE INDEX IF NOT EXISTS ix_dima_model ON dim_all(model)",
                "CREATE INDEX IF NOT EXISTS ix_mass_model ON mass_props(model)"):
        try:
            cur.execute(sql)
        except sqlite3.Error as e:
            pass
            _LOG.emit("db", "WARN", "mig_7_to_8.index", 0, False, "%s | %s" % (sql, e))
    con.commit()


def _mig_8_to_9(con):
    """V8 → V9 (Этап A2, V237, 14.12.2026): `sim_geo` + `sim_hash` — геометрический и
    топологический отпечаток модели (blended 0.5 текст / 0.3 гео / 0.2 топология).

    Здесь только ALTER/INDEX (закон миграций); заполнение — отдельный проход
    `geo_similarity_worker.py`. Идемпотентно.
    """
    cur = con.cursor()
    for col in ("sim_geo", "sim_hash"):
        try:
            if not _has_col(cur, "plm_analog_sig", col):
                cur.execute("ALTER TABLE plm_analog_sig ADD COLUMN %s TEXT" % col)
        except sqlite3.Error as e:
            _LOG.emit("db", "ERROR", "mig_8_to_9.addcol", 0, False, "%s | %s" % (col, e))
    try:
        cur.execute("CREATE INDEX IF NOT EXISTS ix_analog_sig_sim ON plm_analog_sig(sim_hash)")
    except sqlite3.Error as e:
        pass
        _LOG.emit("db", "WARN", "mig_8_to_9.index", 0, False, str(e))
    con.commit()


def _mig_9_to_10(con):
    """V9 → V10 (V240, Этап 1, 15.12.2026): `geo_sig` + `topo_sig` + `gt_hash` — профиль
    габаритов (реальные номиналы `dim_all`, ratio max/min, кластер размера) и топологии
    (входимость/исходящая степень, соседи `graph_edges`).

    Здесь только ALTER/INDEX (закон миграций); заполнение — отдельный проход
    `analog_index_worker.py`. Идемпотентно.
    """
    cur = con.cursor()
    for col in ("geo_sig", "topo_sig", "gt_hash"):
        try:
            if not _has_col(cur, "plm_analog_sig", col):
                cur.execute("ALTER TABLE plm_analog_sig ADD COLUMN %s TEXT" % col)
        except sqlite3.Error as e:
            _LOG.emit("db", "ERROR", "mig_9_to_10.addcol", 0, False, "%s | %s" % (col, e))
    try:
        cur.execute("CREATE INDEX IF NOT EXISTS ix_analog_sig_gt ON plm_analog_sig(gt_hash)")
    except sqlite3.Error as e:
        pass
        _LOG.emit("db", "WARN", "mig_9_to_10.index", 0, False, str(e))
    con.commit()


def _mig_10_to_11(con):
    """V10 → V11 (V247, 16.12.2026): `mesh_blobs` — ультра-сжатые 3D-ячейки рядом с `media`
    (int16 bbox-квантование + zlib-9, `mesh_codec.py`). Только CREATE, идемпотентно.
    """
    cur = con.cursor()
    cur.execute(
        "CREATE TABLE IF NOT EXISTS mesh_blobs ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT, model TEXT, blob BLOB, "
        "source TEXT, n_verts INTEGER, n_faces INTEGER, n_lines INTEGER, size INTEGER, "
        "src_sha TEXT, src_mtime REAL, ts TEXT)")
    for sql in (
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_mesh_path ON mesh_blobs(path)",
        "CREATE INDEX IF NOT EXISTS ix_mesh_model_ts ON mesh_blobs(model, ts DESC)",
    ):
        try:
            cur.execute(sql)
        except sqlite3.Error as e:
            pass
            _LOG.emit("db", "WARN", "mig_10_to_11.index", 0, False, "%s | %s" % (sql, e))
    con.commit()


def _mig_11_to_12(con):
    """V11 → V12 (V248, 16.12.2026, слово владельца): `health.regen_state` — канон бейджа
    статуса регенерации (`clean` / `dirty` / `archive_797`, §0з SKILL_creo_raw_reader.md).

    Только ALTER + INDEX (закон миграций — данные не трогаем): значения пишет сканер в свою
    таблицу, а для уже открытых карточек статус дочитывается через
    `plm_scanner.ensure_regen_status`. Идемпотентно.
    """
    cur = con.cursor()
    try:
        if not _has_col(cur, "health", "regen_state"):
            cur.execute("ALTER TABLE health ADD COLUMN regen_state TEXT")
    except sqlite3.Error as e:
        _LOG.emit("db", "ERROR", "mig_11_to_12.addcol", 0, False, str(e))
    try:
        cur.execute("CREATE INDEX IF NOT EXISTS ix_health_state ON health(regen_state)")
    except sqlite3.Error as e:
        pass
        _LOG.emit("db", "WARN", "mig_11_to_12.index", 0, False, str(e))
    con.commit()


MIGRATIONS = [
    (0, _mig_0_to_1),           # 0 → 1
    (1, _mig_1_to_2),           # 1 → 2
    (2, _mig_2_to_3),           # 2 → 3   чистка следов V167 (дубли связей)
    (3, _mig_3_to_4),           # 3 → 4   ИНДЕКСЫ по колонкам очистки (скан ×168 быстрее)
    (4, _mig_4_to_5),           # 4 → 5   `media` (BLOB) — штатная миграция схемы
    (5, _mig_5_to_6),           # 5 → 6   P1: status/system/confidence + FTS5 plm_search
    (6, _mig_6_to_7),           # 6 → 7   P2: occurrences (instance_path/refset/load_state)
    (7, _mig_7_to_8),           # 7 → 8   V235: plm_analog_sig + plm_analog_sig_terms
    (8, _mig_8_to_9),           # 8 → 9   V237 (A2): sim_geo + sim_hash (blended-формула)
    (9, _mig_9_to_10),          # 9 → 10  V240 (Этап 1): geo_sig + topo_sig + gt_hash
    (10, _mig_10_to_11),        # 10 → 11 V247: `mesh_blobs` — ультра-сжатые 3D-ячейки (.s3d)
    (11, _mig_11_to_12),        # 11 → 12 V248: `health.regen_state` + индекс бейджа
]


# ═══════════════════════════════════════════════════════════════════════════════
# ВЕРСИЯ СХЕМЫ + МИГРАЦИЯ
# ═══════════════════════════════════════════════════════════════════════════════
def _arg_db(db=None):
    """Какая база: явный `db` → `--db ПУТЬ` из argv → активная (боевая).

    🔴 ВАЖНО (V160): раньше функции звали `_live_db()` напрямую, и `--db` ИГНОРИРОВАЛСЯ —
    проба на КОПИИ молча шла в БОЕВУЮ базу (на шаре!). Теперь путь берётся явно.
    """
    if db:
        return db
    if "--db" in sys.argv:
        i = sys.argv.index("--db")
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return _live_db()


def schema_version(db=None):
    """Версия схемы В БАЗЕ. Нет `meta`/записи → 0 (старая схема)."""
    p = _arg_db(db)
    if not p or not os.path.isfile(p):
        return None
    con = connect_safe(p)
    try:
        if not _has_table(con.cursor(), "meta"):
            return 0
        r = con.execute("SELECT v FROM meta WHERE k='schema_version'").fetchone()
        return int(r[0]) if r and str(r[0]).isdigit() else 0
    except sqlite3.Error:
        return 0
    finally:
        con.close()


def set_schema_version(v, db=None):
    p = _arg_db(db)
    con = connect_safe(p)
    con.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
    con.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", (str(int(v)),))
    con.commit()
    con.close()


def schema(db=None):
    """Показать версию схемы (база / код) и реестр миграций."""
    p = _arg_db(db)
    v_db = schema_version(p)
    print("БАЗА          :", p)
    print("ВЕРСИЯ В БАЗЕ :", v_db)
    print("ВЕРСИЯ В КОДЕ :", SCHEMA_VERSION)
    if v_db is None:
        print("СТАТУС        : база не найдена")
    elif v_db == SCHEMA_VERSION:
        print("СТАТУС        : OK — схема актуальна")
    elif v_db < SCHEMA_VERSION:
        print("СТАТУС        : ВНИМАНИЕ — база СТАРЕЕ кода, нужна миграция (migrate)")
    else:
        print("СТАТУС        : СТОП — БАЗА НОВЕЕ ПРОГРАММЫ, ничего не менять (откат кода?)")
    print("РЕЕСТР МИГРАЦИЙ:")
    for frm, fn in MIGRATIONS:
        print("   %d -> %d  %s" % (frm, frm + 1, fn.__name__))
    return v_db


def migrate(db=None, quiet=False):
    """Привести базу к `SCHEMA_VERSION`, ШАГ ЗА ШАГОМ. Возвращает (было, стало).

    Правила: бэкап ПЕРЕД первым шагом; `N > M` → СТОП; каждая миграция в транзакции.
    """
    p = _arg_db(db)
    if not p or not os.path.isfile(p):
        print("база не найдена")
        return None, None
    v = schema_version(p)
    if v is None:
        return None, None
    if v > SCHEMA_VERSION:
        print("СТОП: база новее программы (база %d > код %d) — НИЧЕГО НЕ МЕНЯЮ"
              % (v, SCHEMA_VERSION))
        return v, v
    if v == SCHEMA_VERSION:
        if not quiet:
            print("схема актуальна (версия %d) — миграция не нужна" % v)
        return v, v
    # Д. Снимок схемы (DDL -> JSON) ДО миграции — для отката при ошибке
    try:
        schema_snapshot(p)
    except Exception as e:                       # noqa: BLE001
        if not quiet:
            print("снимок схемы не сделан (%s) — продолжаю" % e)
    # БЭКАП (обязательно!)
    try:
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        bdir = os.path.join(os.path.dirname(p), "backup")
        os.makedirs(bdir, exist_ok=True)
        bpath = os.path.join(bdir, "pre_migrate_%s_v%d.db" % (ts, v))
        shutil.copy2(p, bpath)
        if not quiet:
            print("бэкап перед миграцией:", bpath)
    except Exception as e:                       # noqa: BLE001
        print("БЭКАП НЕ СДЕЛАН (%s) — миграция ОТМЕНЕНА" % e)
        return v, v
    v0 = v
    con = connect_safe(p)
    for frm, fn in sorted(MIGRATIONS):
        if v <= frm < SCHEMA_VERSION:
            try:
                fn(con)
                v = frm + 1
                set_schema_version(v, p)
                if not quiet:
                    print("  миграция %d -> %d : %s OK" % (frm, v, fn.__name__))
            except Exception as e:               # noqa: BLE001
                print("  миграция %d -> %d : ОШИБКА %s" % (frm, frm + 1, e))
                break
    con.close()
    if not quiet:
        print("ИТОГ: схема %s -> %s" % (v0, v))
    return v0, v


def validate(draft):
    """
    Проверить черновик сканера ПЕРЕД публикацией.

    Возвращает dict: {ok, errors[], warnings[], stats{}}
    """
    res = {"ok": True, "errors": [], "warnings": [], "stats": {}}
    if not os.path.isfile(draft):
        res["ok"] = False
        res["errors"].append("черновик не найден: %s" % draft)
        return res
    con = sqlite3.connect(draft)
    try:
        cur = con.cursor()
        tabs = [r[0] for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        for t in tabs:
            res["stats"][t] = cur.execute("SELECT COUNT(*) FROM [%s]" % t).fetchone()[0]
        # ПРОВЕРКИ (ошибки = блокируют публикацию)
        if res["stats"].get("items", 0) == 0:
            res["errors"].append("items = 0 (ни одного изделия!)")
        if res["stats"].get("bodies", 0) == 0:
            res["warnings"].append("bodies = 0 (нет тел — возможно, все заготовки)")
        try:
            empty = cur.execute("SELECT COUNT(*) FROM items WHERE model IS NULL OR model=''").fetchone()[0]
            if empty:
                res["errors"].append("items с пустым model: %d" % empty)
        except sqlite3.Error as e:
            pass
            _LOG.emit("db", "WARN", "validate.items", 0, False, str(e))
        # 🔴 V191: ГЕЙТ КАЧЕСТВА `links` — само-связи в черновике БЛОКИРУЮТ публикацию
        # (модель не может состоять сама из себя; такие строки портят входимость и граф).
        try:
            if "links" in tabs:
                self_links = cur.execute(
                    "SELECT COUNT(*) FROM links WHERE lower(parent) = lower(child)").fetchone()[0]
                if self_links:
                    res["errors"].append(
                        "links: %d само-связей (parent == child) — публикация запрещена" % self_links)
        except sqlite3.Error as e:
            pass
            _LOG.emit("db", "ERROR", "validate.links", 0, False, str(e))
    finally:
        con.close()
    res["ok"] = not res["errors"]
    return res


def publish(draft, force=False):
    """Опубликовать черновик в боевую базу (с валидацией)."""
    v = validate(draft)
    print("=== ВАЛИДАЦИЯ ЧЕРНОВИКА ===")
    for t, n in sorted(v["stats"].items()):
        print(f"  {t:<16} {n}")
    for e in v["errors"]:
        print("  ОШИБКА:", e)
    for w in v["warnings"]:
        print("  предупреждение:", w)
    if not v["ok"] and not force:
        print("\nПУБЛИКАЦИЯ ОТМЕНЕНА (есть ошибки). Для принудительной — force=True")
        return None
    import engine
    print("\n=== ПУБЛИКАЦИЯ ===")
    ver = engine._publish(draft, to_mirror=False)
    print("  опубликовано:", ver)
    return ver


def _live_db():
    import engine
    return engine.active_db()


def stats(db=None):
    """Статистика боевой базы."""
    p = _arg_db(db)
    if not p or not os.path.isfile(p):
        print("боевая база не найдена")
        return
    con = connect_safe(p)
    cur = con.cursor()
    print("БАЗА:", p, "|", round(os.path.getsize(p) / 1024 / 1024, 1), "МБ")
    for n in [r[0] for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]:
        cnt = cur.execute("SELECT COUNT(*) FROM [%s]" % n).fetchone()[0]
        print(f"  {n:<16} {cnt}")
    con.close()


def _indexes_on(cur, table):
    """Возвращает множество имён колонок, по которым есть индексы (включая составные).

    🔴 V186-фикс: список индексов МАТЕРИАЛИЗУЕТСЯ через fetchall() ДО вложенного
    PRAGMA index_info на ТОМ ЖЕ курсоре. Иначе повторный execute сбрасывает внешний
    курсор, и читается только ПЕРВЫЙ индекс таблицы (грабля: пропуск индексов).
    """
    idx_cols = set()
    try:
        idx_rows = cur.execute("PRAGMA index_list(%s)" % table).fetchall()
        for row in idx_rows:
            idx_name = row[1]
            for colrow in cur.execute("PRAGMA index_info(%s)" % idx_name).fetchall():
                idx_cols.add(colrow[2])
    except sqlite3.Error as e:
        pass
        _LOG.emit("db", "ERROR", "indexes_on", 0, False, "%s | %s" % (table, e))
    return idx_cols


def _qcol(name):
    """Экранировать имя колонки в двойные кавычки (для reserved words: from, to)."""
    return '"%s"' % name


def _check_orphan_references(cur, issues):
    """Подсчёт висячих ссылок: ключи в дочерних таблицах, которых нет в родительской.

    V187: пишет СТРУКТУРИРОВАННЫЕ проблемы (код ORPHAN) в `issues` для `check --json`.
    Список пар — единый источник `ORPHAN_PAIRS` (его же использует `doctor`).
    """
    pairs = ORPHAN_PAIRS
    for child_t, child_c, parent_t, parent_c in pairs:
        if not _has_table(cur, child_t) or not _has_table(cur, parent_t):
            continue
        try:
            n = cur.execute(
                'SELECT COUNT(*) FROM [%s] WHERE %s IS NOT NULL AND %s != "" '
                'AND %s NOT IN (SELECT %s FROM [%s])'
                % (child_t, _qcol(child_c), _qcol(child_c), _qcol(child_c), _qcol(parent_c), parent_t)
            ).fetchone()[0]
        except sqlite3.Error:
            continue
        if n:
            # 🔴 V193: разделяем «регистр» и «реально нет». Замер по базе шары: 910 127 строк
            # `params` и 142 774 строк `links` совпадают со `snapshots` БЕЗ учёта регистра ⇒
            # «висячие» — в основном НЕ потерянные данные, а разный регистр имени модели.
            try:
                n_case = cur.execute(
                    'SELECT COUNT(*) FROM [%s] WHERE %s IS NOT NULL AND %s != "" '
                    'AND upper(%s) IN (SELECT upper(%s) FROM [%s]) '
                    'AND %s NOT IN (SELECT %s FROM [%s])'
                    % (child_t, _qcol(child_c), _qcol(child_c), _qcol(child_c),
                       _qcol(parent_c), parent_t, _qcol(child_c), _qcol(parent_c), parent_t)
                ).fetchone()[0]
            except sqlite3.Error:
                n_case = 0
            n_real = max(0, n - n_case)
            if n_case:
                issues.append({"code": "ORPHAN_CASE", "severity": "warning", "table": child_t,
                               "message": "регистр имён: %s.%s -> %s.%s (%d строк совпадают без учёта регистра)"
                               % (child_t, child_c, parent_t, parent_c, n_case)})
            if n_real:
                issues.append({"code": "ORPHAN", "severity": "warning", "table": child_t,
                               "message": "орфанные ссылки: %s.%s -> %s.%s (%d строк без родителя)"
                               % (child_t, child_c, parent_t, parent_c, n_real)})
                _nout = _orphan_outside(cur, child_t, child_c, parent_t, parent_c)
                if _nout:
                    issues.append({"code": "ORPHAN_EXT", "severity": "info", "table": child_t,
                                   "message": "вне области скана: %s.%s -> %s.%s (%d строк — нет и в items)"
                                   % (child_t, child_c, parent_t, parent_c, _nout)})


def _check_duplicate_links(cur, issues):
    """Поиск дублей связей и само-связей в links / graph_edges (коды DUPLICATE / SELF_LINK)."""
    if _has_table(cur, "links"):
        try:
            # 🔴 V192: ключ дубля = КАК В `repair` (parent,child,source,kind). Раньше считалось
            # по (parent,child) ⇒ ЛОЖНЫЕ «дубли»: одна пара законно живёт в разных КАНАЛАХ
            # (`dwg` + `mentions` + `asm_comp`). Такие пары — не мусор (см. doctor «мультиканальные»).
            _key = []
            try:
                _cols = [c[1] for c in cur.execute("PRAGMA table_info(links)")]
                _key = [c for c in ("parent", "child", "source", "kind") if c in _cols]
                _ke = ", ".join('"%s"' % c for c in _key)
                dups = cur.execute(
                    "SELECT COUNT(*) FROM (SELECT %s FROM links GROUP BY %s HAVING COUNT(*) > 1)"
                    % (_ke, _ke)).fetchone()[0]
            except sqlite3.Error:
                dups = 0
            if dups:
                issues.append({"code": "DUPLICATE", "severity": "warning", "table": "links",
                               "message": "дубли в links: %d групп по (%s) — тем же ключом чистит `repair`"
                               % (dups, ", ".join(_key))})
        except sqlite3.Error as e:
            pass
            _LOG.emit("db", "ERROR", "check_dup_links", 0, False, str(e))
        try:
            self_links = cur.execute(
                "SELECT COUNT(*) FROM links WHERE lower(parent) = lower(child)"
            ).fetchone()[0]
            if self_links:
                issues.append({"code": "SELF_LINK", "severity": "warning", "table": "links",
                               "message": "само-связи в links: %d строк (parent == child)" % self_links})
        except sqlite3.Error as e:
            pass
            _LOG.emit("db", "ERROR", "check_dup_links", 0, False, str(e))
    if _has_table(cur, "graph_edges"):
        try:
            # 🔴 V192: ключ дубля = КАК В `repair`: ("from","to",kind) — иначе ложные срабатывания
            # на парах с разными видами связи (structure + copy + mfg …).
            _key = []
            try:
                _cols = [c[1] for c in cur.execute("PRAGMA table_info(graph_edges)")]
                _key = [c for c in ("from", "to", "kind") if c in _cols]
                _ke = ", ".join('"%s"' % c for c in _key)
                dups = cur.execute(
                    "SELECT COUNT(*) FROM (SELECT %s FROM graph_edges GROUP BY %s HAVING COUNT(*) > 1)"
                    % (_ke, _ke)).fetchone()[0]
            except sqlite3.Error:
                dups = 0
            if dups:
                issues.append({"code": "DUPLICATE", "severity": "warning", "table": "graph_edges",
                                "message": "дубли в graph_edges: %d групп по (%s) — тем же ключом чистит `repair`"
                                % (dups, ", ".join(_key))})
        except sqlite3.Error as e:
            pass
            _LOG.emit("db", "ERROR", "check_dup_links", 0, False, str(e))
        try:
            self_links = cur.execute(
                'SELECT COUNT(*) FROM graph_edges WHERE "from" = "to"'
            ).fetchone()[0]
            if self_links:
                issues.append({"code": "SELF_LINK", "severity": "warning", "table": "graph_edges",
                                "message": "само-связи в graph_edges: %d строк (from == to)" % self_links})
        except sqlite3.Error as e:
            pass
            _LOG.emit("db", "ERROR", "check_dup_links", 0, False, str(e))


def _check_empty_keys(cur, issues):
    """Поиск пустых ключевых колонок (model, path) в таблицах-ссылках (код EMPTY_KEY)."""
    for t in ("snapshots", "params", "bodies", "materials", "master_mat", "matrices",
              "components", "drawing", "features", "dimensions", "dim_all", "equations",
              "health", "history", "graph_nodes"):
        if not _has_table(cur, t):
            continue
        for col in ("model", "path"):
            try:
                n = cur.execute(
                    'SELECT COUNT(*) FROM [%s] WHERE %s IS NULL OR %s = ""'
                    % (t, _qcol(col), _qcol(col))
                ).fetchone()[0]
            except sqlite3.Error:
                continue
            if n:
                issues.append({"code": "EMPTY_KEY", "severity": "warning", "table": t,
                               "message": "пустые ключи: %s.%s = NULL/'' (%d строк)" % (t, col, n)})


# ════════════════════════════════════════════════════════════════════════════════
# В. Оценка фрагментации (recommend_vacuum): freelist_count / page_count > 30%
# ════════════════════════════════════════════════════════════════════════════════
def _fragmentation(p):
    """Оценка фрагментации: (доля_пустых_%, пусто_МБ, всего_МБ) либо None.

    V187: вычисление вынесено из `recommend_vacuum`, чтобы `check --json` мог вернуть
    эти данные машинно (без печати).
    """
    if not p or not os.path.isfile(p):
        return None
    con = connect_safe(p)
    cur = con.cursor()
    try:
        free = cur.execute("PRAGMA freelist_count").fetchone()[0]
        page_size = cur.execute("PRAGMA page_size").fetchone()[0]
        page_count = cur.execute("PRAGMA page_count").fetchone()[0]
    except sqlite3.Error:
        con.close()
        return None
    con.close()
    if not page_count:
        return None
    pct = free * 100.0 / page_count
    return (pct, free * page_size / 1024 / 1024, page_count * page_size / 1024 / 1024)


def recommend_vacuum(db=None):
    """Предупреждение, если доля пустых страниц > 30%."""
    f = _fragmentation(_arg_db(db))
    if f and f[0] > 30:
        print("[*] РЕКОМЕНДАЦИЯ VACUUM: пустых страниц %.1f%% (%.1f МБ из %.1f МБ)" % f)


# ════════════════════════════════════════════════════════════════════════════════
# Б. Автоиндексация (ensure_indexes): CREATE INDEX IF NOT EXISTS на LINK_COLS
# ════════════════════════════════════════════════════════════════════════════════
def ensure_indexes(db=None):
    """Создать индексы на всех связующих колонках (LINK_COLS), где их нет."""
    p = _arg_db(db)
    if not p or not os.path.isfile(p):
        print("база не найдена:", p)
        return
    con = connect_safe(p)
    cur = con.cursor()
    created = 0
    _err_n = 0
    _err_first = ""
    for t in SCHEMA:
        if not _has_table(cur, t):
            continue
        live_cols = [c[1] for c in cur.execute("PRAGMA table_info(%s)" % t)]
        idx_cols = _indexes_on(cur, t)
        try:
            if t == "links":
                cur.execute('CREATE INDEX IF NOT EXISTS "ix_links_parent_child" ON "links"("parent", "child")')
                created += 1
                # V243 (Этап 2): план `EXPLAIN QUERY PLAN` — достройка `DELETE ... WHERE origin=?`
                # и группировка `kind='состав'` шли полным сканом.
                cur.execute('CREATE INDEX IF NOT EXISTS "ix_links_origin" ON "links"("origin")')
                created += 1
                cur.execute('CREATE INDEX IF NOT EXISTS "ix_links_kind_pc" ON "links"("kind", "parent", "child", "qty")')
                created += 1
            elif t == "family":
                cur.execute('CREATE INDEX IF NOT EXISTS "ix_family_instance" ON "family"("instance")')
                created += 1
            elif t == "graph_edges":
                cur.execute('CREATE INDEX IF NOT EXISTS "ix_graph_edges_from_to" ON "graph_edges"("from", "to")')
                created += 1
            elif t == "graph_nodes":
                # V243 (Этап 2): резерв `model=? COLLATE NOCASE` и список по n_down.
                cur.execute('CREATE INDEX IF NOT EXISTS "ix_gn_model_nc" ON "graph_nodes"("model" COLLATE NOCASE)')
                created += 1
                cur.execute('CREATE INDEX IF NOT EXISTS "ix_gn_ndown" ON "graph_nodes"("n_down" DESC, "model")')
                created += 1
            elif t == "media":
                # V243 (Этап 2): карточка превью `ORDER BY ts DESC LIMIT 1` и счётчик без BLOB.
                cur.execute('CREATE INDEX IF NOT EXISTS "ix_media_model_ts" ON "media"("model", "ts" DESC)')
                created += 1
                cur.execute('CREATE INDEX IF NOT EXISTS "ix_media_hasblob" ON "media"("id") '
                            'WHERE "preview_blob" IS NOT NULL')
                created += 1
        except sqlite3.Error as e:
            pass
            _err_n += 1
            _err_first = _err_first or str(e)
        for col in live_cols:
            if col in LINK_COLS and col not in idx_cols:
                idx_name = "idx_%s_%s" % (t, col)
                try:
                    cur.execute(
                        'CREATE INDEX IF NOT EXISTS "%s" ON "%s"("%s")' % (idx_name, t, col)
                    )
                    created += 1
                except sqlite3.Error as e:
                    pass
                    _err_n += 1
                    _err_first = _err_first or str(e)
    con.commit()
    if _err_n:
        _LOG.emit("db", "ERROR", "ensure_indexes", 0, False, "%d | first: %s" % (_err_n, _err_first))
    # 🔴 V243 (Этап 2, EXPLAIN QUERY PLAN): планировщик выбирает индекс по статистике;
    # свежий индекс без `sqlite_stat1` мог остаться невостребованным. Обновляем статистику
    # только когда что-то создали (тот же путь, что `reindex()`, — без отдельного прогона).
    if created:
        try:
            con.execute("ANALYZE")
            con.commit()
        except sqlite3.Error as e:
            pass
            _LOG.emit("db", "ERROR", "ensure_indexes", 0, False, str(e))
    con.close()
    print("создано индексов: %d" % created)
    # 🔴 V187: СБРОС КЭША ПРОВЕРКИ. Без этого повторный `check --full` в течение TTL (5 мин)
    # отдавал бы из кэша старый вердикт «нет индексов» (флап MISSING_INDEX), хотя индексы
    # уже созданы. Кэш — не данные: удаляем файл проверки, он пересоздастся при нужде.
    cache = _check_cache_path(p)
    if os.path.isfile(cache):
        try:
            os.remove(cache)
            print("кэш проверки сброшен:", os.path.basename(cache))
        except OSError as e:
            print("кэш проверки сбросить не удалось (%s)" % e)


# ════════════════════════════════════════════════════════════════════════════════
# Ж. Кэш проверки схемы (TTL 5 мин): .plm_check_cache.json рядом с БД
# ════════════════════════════════════════════════════════════════════════════════
CHECK_CACHE_TTL = 300  # 5 минут


def _check_cache_path(db_path):
    return db_path + ".plm_check_cache.json"


def _load_check_cache(db_path):
    cp = _check_cache_path(db_path)
    if not os.path.isfile(cp):
        return None
    try:
        with open(cp, "r", encoding="utf-8") as f:
            data = json.load(f)
        db_mtime = os.path.getmtime(db_path)
        v_db = schema_version(db_path)
        if (data.get("db_mtime") == db_mtime
                and data.get("schema_version") == v_db):
            age = time.time() - data.get("ts", 0)
            if age < CHECK_CACHE_TTL:
                return data
    except Exception:
        pass
    return None


def _save_check_cache(db_path, data):
    cp = _check_cache_path(db_path)
    data["ts"] = time.time()
    try:
        data["db_mtime"] = os.path.getmtime(db_path)
    except OSError:
        data["db_mtime"] = None
    data["schema_version"] = schema_version(db_path)
    data["ttl"] = CHECK_CACHE_TTL
    with open(cp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _run_check(db=None, full=False, use_cache=True):
    """Ядро проверки целостности → dict результата (БЕЗ печати; машинные КОДЫ проблем).

    V187. Коды проблем: ORPHAN, DUPLICATE, SELF_LINK, EMPTY_KEY, MISSING_INDEX,
    EXTRA_COLUMN (+ служебные MISSING_COLUMN, MISSING_TABLE, SCHEMA_VERSION,
    INTEGRITY, NO_DB). Каждая проблема — dict: {code, severity, table, message}.
    """
    p = _arg_db(db)
    if not p or not os.path.isfile(p):
        msg = "база не найдена: %s" % p
        return {"db": p, "present": False, "ok": False, "cached": False,
                "integrity": None, "schema_db": None, "schema_code": SCHEMA_VERSION,
                "issues": [{"code": "NO_DB", "severity": "error", "table": None, "message": msg}],
                "errors": [msg], "warnings": [], "fragmentation": None}
    if use_cache:
        cached = _load_check_cache(p)
        if cached is not None and "issues" in cached:
            cached = dict(cached)
            cached["cached"] = True
            return cached

    con = connect_safe(p)
    cur = con.cursor()
    integrity = cur.execute("PRAGMA integrity_check").fetchone()[0]
    issues = []
    if integrity != "ok":
        issues.append({"code": "INTEGRITY", "severity": "error", "table": None,
                       "message": "integrity_check: %s" % integrity})

    if full:
        # ── 1. Индексы на связующих колонках ──
        for t in SCHEMA:
            if not _has_table(cur, t):
                continue
            idx_cols = _indexes_on(cur, t)
            live_cols = [c[1] for c in cur.execute("PRAGMA table_info(%s)" % t)]
            missing_idx = [c for c in live_cols if c in LINK_COLS and c not in idx_cols]
            if missing_idx:
                issues.append({"code": "MISSING_INDEX", "severity": "warning", "table": t,
                               "message": "таблица %s: нет индексов на связующих колонках %s"
                               % (t, missing_idx)})

        # ── 2. Diff живой схемы с эталоном SCHEMA ──
        for t, expected_cols in SCHEMA.items():
            if not _has_table(cur, t):
                issues.append({"code": "MISSING_TABLE", "severity": "error", "table": t,
                               "message": "таблица %s отсутствует в базе" % t})
                continue
            live_cols = [c[1] for c in cur.execute("PRAGMA table_info(%s)" % t)]
            missing = [c for c in expected_cols if c not in live_cols]
            extra = [c for c in live_cols if c not in expected_cols]
            if missing:
                issues.append({"code": "MISSING_COLUMN", "severity": "error", "table": t,
                               "message": "таблица %s: отсутствуют колонки %s" % (t, missing)})
            if extra:
                issues.append({"code": "EXTRA_COLUMN", "severity": "warning", "table": t,
                               "message": "таблица %s: лишние колонки %s" % (t, extra)})

        # ── 3. Версия схемы ──
        v_db = schema_version(p)
        if v_db != SCHEMA_VERSION:
            issues.append({"code": "SCHEMA_VERSION", "severity": "warning", "table": None,
                           "message": "версия схемы БД (%s) != версии кода (%d)" % (v_db, SCHEMA_VERSION)})

        # ── А. Аудит целостности данных ──
        _check_orphan_references(cur, issues)
        _check_duplicate_links(cur, issues)
        _check_empty_keys(cur, issues)

    con.close()

    # ── В. Оценка фрагментации (машинно, без печати) ──
    frag = _fragmentation(p) if full else None

    errors = [i["message"] for i in issues if i["severity"] == "error"]
    warnings = [i["message"] for i in issues if i["severity"] == "warning"]
    result = {"db": p, "present": True, "ok": not errors, "cached": False,
              "integrity": integrity, "schema_db": schema_version(p),
              "schema_code": SCHEMA_VERSION, "issues": issues,
              "errors": errors, "warnings": warnings, "fragmentation": frag}
    if use_cache:
        _save_check_cache(p, result)
    return result


def _print_check(res):
    """Человекочитаемый вывод результата проверки."""
    if not res.get("present"):
        print(res["errors"][0] if res.get("errors") else "база не найдена")
        return
    if res.get("cached"):
        print("[cache] результат проверки из кэша (TTL %d с):" % CHECK_CACHE_TTL)
    else:
        print("integrity_check:", res["integrity"])
    errors = res.get("errors") or []
    warnings = res.get("warnings") or []
    if errors:
        print("[!] ОШИБКИ СХЕМЫ:")
        for e in errors:
            print("  -", e)
    if warnings:
        print("[*] ПРЕДУПРЕЖДЕНИЯ:")
        for w in warnings:
            print("  -", w)
    if not errors and not warnings:
        print("проверка пройдена — замечаний нет")
    frag = res.get("fragmentation")
    if frag and frag[0] > 30:
        print("[*] РЕКОМЕНДАЦИЯ VACUUM: пустых страниц %.1f%% (%.1f МБ из %.1f МБ)" % frag)


def check(db=None, full=False, use_cache=True):
    """Проверка целостности (совместимость: печатает отчёт и возвращает ok).

    Для машинного вида (коды проблем + exit code) CLI использует `_run_check` и
    `check_exit_code`.
    """
    res = _run_check(db=db, full=full, use_cache=use_cache)
    _print_check(res)
    return res["ok"]


def check_exit_code(res):
    """Код возврата CLI: 0 — чисто, 1 — предупреждения, 2 — ошибки."""
    if res.get("errors"):
        return 2
    if res.get("warnings"):
        return 1
    return 0


def _ro_connect(p):
    """READ-ONLY подключение (URI `mode=ro`) — гарантия, что `doctor` НИЧЕГО не меняет.

    Обычный `connect_safe` может переключить `journal_mode` (запись в заголовок БД).
    Для строго read-only диагностики открываем базу в режиме только чтения.
    """
    from pathlib import Path
    uri = Path(p).resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=30)


def _live_tables(cur):
    """Имена пользовательских таблиц базы."""
    return [r[0] for r in cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def _table_row_count(cur, table):
    """Число строк таблицы (или None, если таблицы нет)."""
    try:
        return cur.execute('SELECT COUNT(*) FROM "%s"' % table).fetchone()[0]
    except sqlite3.Error as e:
        _LOG.emit("db", "WARN", "table_row_count", 0, False, "%s | %s" % (table, e))
        return None


def _table_distinct(cur, table, col):
    """Число РАЗНЫХ значений колонки (None, если таблицы/колонки нет). V198."""
    try:
        return cur.execute('SELECT COUNT(DISTINCT "%s") FROM "%s"'
                           % (col, table)).fetchone()[0]
    except sqlite3.Error as e:
        _LOG.emit("db", "WARN", "table_distinct", 0, False, "%s.%s | %s" % (table, col, e))
        return None


def _estimate_table_mb(cur, table, cols, sample=300):
    """ОЦЕНКА объёма таблицы в МБ → (мб, строк).

    В этой сборке SQLite виртуальная таблица `dbstat` НЕДОСТУПНА (`no such table: dbstat`),
    поэтому объём оценивается как `строк × средняя длина строки по выборке sample`.
    Значение приблизительное (без служебных накладных расходов) — в отчёте помечено «≈».
    """
    cnt = _table_row_count(cur, table)
    if not cnt:
        return 0.0, (cnt or 0)
    try:
        sel = ", ".join('COALESCE(LENGTH("%s"),0)' % c for c in cols)
        rows = cur.execute('SELECT %s FROM "%s" LIMIT %d' % (sel, table, sample)).fetchall()
    except sqlite3.Error:
        return 0.0, cnt
    if not rows:
        return 0.0, cnt
    avg = sum(sum(r) for r in rows) / float(len(rows))
    return (cnt * avg) / 1024.0 / 1024.0, cnt


def _orphan_outside(cur, child_t, child_c, parent_t, parent_c):
    """V206: сколько висячих — ВНЕ ОБЛАСТИ СКАНА (нет ни в snapshots, ни в items)."""
    if not _has_table(cur, "items"):
        return 0
    try:
        return cur.execute(
            'SELECT COUNT(*) FROM [%s] WHERE %s IS NOT NULL AND %s != "" '
            'AND %s NOT IN (SELECT %s FROM [%s]) AND %s NOT IN (SELECT model FROM items)'
            % (child_t, _qcol(child_c), _qcol(child_c), _qcol(child_c),
               _qcol(parent_c), parent_t, _qcol(child_c))
        ).fetchone()[0]
    except sqlite3.Error:
        return 0


def _orphan_counts(cur):
    """Висячие записи по парам ORPHAN_PAIRS → [{table,column,parent,parent_column,count}]."""
    out = []
    for child_t, child_c, parent_t, parent_c in ORPHAN_PAIRS:
        if not _has_table(cur, child_t) or not _has_table(cur, parent_t):
            continue
        try:
            n = cur.execute(
                'SELECT COUNT(*) FROM [%s] WHERE %s IS NOT NULL AND %s != "" '
                'AND %s NOT IN (SELECT %s FROM [%s])'
                % (child_t, _qcol(child_c), _qcol(child_c), _qcol(child_c), _qcol(parent_c), parent_t)
            ).fetchone()[0]
        except sqlite3.Error:
            continue
        if n:
            try:                                  # V193: сколько из них — чисто регистр
                n_case = cur.execute(
                    'SELECT COUNT(*) FROM [%s] WHERE %s IS NOT NULL AND %s != "" '
                    'AND upper(%s) IN (SELECT upper(%s) FROM [%s]) '
                    'AND %s NOT IN (SELECT %s FROM [%s])'
                    % (child_t, _qcol(child_c), _qcol(child_c), _qcol(child_c),
                       _qcol(parent_c), parent_t, _qcol(child_c), _qcol(parent_c), parent_t)
                ).fetchone()[0]
            except sqlite3.Error:
                n_case = 0
            out.append({"table": child_t, "column": child_c, "parent": parent_t,
                        "parent_column": parent_c, "count": n, "case": n_case,
                        "real": max(0, n - n_case),
                        "outside": _orphan_outside(cur, child_t, child_c, parent_t, parent_c)})
    return out


def _links_diag(cur, table):
    """Диагностика связей: НАСТОЯЩИЕ дубли (ключ как в `repair`) + мультиканальные пары.

    🔴 V192: ключ дубля = `links(parent,child,source,kind)` / `graph_edges("from","to",kind)` —
    ТЕМ ЖЕ ключом чистит `repair`. Раньше считалось по 2 колонкам ⇒ ложные «дубли»:
    одна пара законно приходит разными КАНАЛАМИ (`dwg` + `mentions` + `asm_comp`).
    """
    if not _has_table(cur, table):
        return {"present": False}
    a, b = ("parent", "child") if table == "links" else ("from", "to")
    chan = "source" if table == "links" else "kind"
    d = {"present": True}
    try:
        cols = [c[1] for c in cur.execute("PRAGMA table_info(%s)" % table)]
        d["rows"] = _table_row_count(cur, table) or 0
        key = [c for c in (("parent", "child", "source", "kind") if table == "links"
                           else ("from", "to", "kind")) if c in cols]
        d["key"] = key
        if len(key) >= 2:
            kexpr = ", ".join('"%s"' % c for c in key)
            d["dup_pairs"] = cur.execute(
                'SELECT COUNT(*) FROM (SELECT %s FROM "%s" GROUP BY %s HAVING COUNT(*) > 1)'
                % (kexpr, table, kexpr)).fetchone()[0]
            d["distinct_keys"] = cur.execute(
                'SELECT COUNT(*) FROM (SELECT DISTINCT %s FROM "%s")' % (kexpr, table)).fetchone()[0]
            d["dup_extra_rows"] = max(0, d["rows"] - d["distinct_keys"])
        if chan in cols:
            # «мультиканальные»: одна пара в РАЗНЫХ каналах — это НОРМА, а не дубль
            d["multi_channel"] = cur.execute(
                'SELECT COUNT(*) FROM (SELECT "%s", "%s" FROM "%s" GROUP BY "%s", "%s" '
                'HAVING COUNT(DISTINCT "%s") > 1)' % (a, b, table, a, b, chan)).fetchone()[0]
            d["pair_repeats"] = cur.execute(
                'SELECT COUNT(*) FROM (SELECT "%s", "%s" FROM "%s" GROUP BY "%s", "%s" '
                'HAVING COUNT(*) > 1)' % (a, b, table, a, b)).fetchone()[0]
        d["self_links"] = cur.execute(
            'SELECT COUNT(*) FROM "%s" WHERE lower("%s") = lower("%s")' % (table, a, b)
        ).fetchone()[0]
    except sqlite3.Error as e:
        d["error"] = str(e)
    return d



def _doctor_data(db_path=None):
    """Собирает диагноз базы (СТРОГО READ-ONLY, без печати) → dict."""
    p = _arg_db(db_path)
    res = {"db": p, "present": True, "read_only": True,
           "archive_tables": list(ARCHIVE_TABLES),
           "tables": [], "orphans": [], "safe_dedup": [], "archive": [],
           "links": {}, "graph_edges": {}, "meta": {}}
    if not p or not os.path.isfile(p):
        res["present"] = False
        res["error"] = "база не найдена: %s" % p
        return res
    res["file_mb"] = round(os.path.getsize(p) / 1024.0 / 1024.0, 1)
    try:
        con = _ro_connect(p)
    except sqlite3.Error as e:                       # noqa: BLE001
        res["present"] = False
        res["error"] = "база не открылась только для чтения: %s" % e
        return res
    cur = con.cursor()
    try:
        # ── meta / schema_version ──
        has_meta = _has_table(cur, "meta")
        v_db = 0
        if has_meta:
            row = cur.execute("SELECT v FROM meta WHERE k='schema_version'").fetchone()
            v_db = int(row[0]) if row and str(row[0]).isdigit() else 0
        if not has_meta:
            status = "СТОП: таблицы meta нет (старая схема — нужна миграция)"
        elif v_db == SCHEMA_VERSION:
            status = "OK: schema_version=%d совпадает с кодом" % v_db
        elif v_db < SCHEMA_VERSION:
            status = "ВНИМАНИЕ: база старее кода (%d < %d) — нужна миграция" % (v_db, SCHEMA_VERSION)
        else:
            status = "СТОП: база новее программы (%d > %d) — ничего не менять" % (v_db, SCHEMA_VERSION)
        res["meta"] = {"has_table": has_meta, "schema_version": v_db,
                       "schema_version_code": SCHEMA_VERSION, "status": status}

        # ── объём крупных таблиц (ОЦЕНКА) ──
        sizes = []
        for t in _live_tables(cur):
            if t == "meta":
                continue
            cols = [c[1] for c in cur.execute("PRAGMA table_info(%s)" % t)]
            mb, cnt = _estimate_table_mb(cur, t, cols)
            sizes.append({"table": t, "rows": cnt or 0, "est_mb": round(mb, 1)})
        sizes.sort(key=lambda d: d["est_mb"], reverse=True)
        res["tables"] = sizes

        # ── висячие записи (V197: отдельно «живые» и «архивные» Purge-safe) ──
        res["orphans"] = _orphan_counts(cur)
        _arch = set(ARCHIVE_TABLES)
        res["orphans_live"] = [o for o in res["orphans"]
                               if o["table"] not in _arch and o["parent"] not in _arch]
        res["orphans_archive"] = [o for o in res["orphans"]
                                  if o["table"] in _arch or o["parent"] in _arch]
        res["orphans_outside"] = [o for o in res["orphans"] if o.get("outside")]
        res["orphans_live"] = [o for o in res["orphans_live"]
                               if (o.get("real", o["count"]) - o.get("outside", 0)) > 0]
        # V198: расхождение НАБОРОВ моделей (снимки/связи/граф) — признак «разных генераций».
        try:
            res["model_sets"] = {
                "snapshots": None if not _has_table(cur, "snapshots") else _table_distinct(cur, "snapshots", "model"),
                "links_parent": None if not _has_table(cur, "links") else _table_distinct(cur, "links", "parent"),
                "links_child": None if not _has_table(cur, "links") else _table_distinct(cur, "links", "child"),
                "graph_nodes": None if not _has_table(cur, "graph_nodes") else _table_distinct(cur, "graph_nodes", "model"),
            }
        except sqlite3.OperationalError as e:
            res["model_sets"] = {"snapshots": None, "links_parent": None,
                                  "links_child": None, "graph_nodes": None}
            _LOG.emit("db", "WARN", "doctor.model_sets", 0, False, str(e))

        # ── дубли / само-связи ──
        res["links"] = _links_diag(cur, "links")
        res["graph_edges"] = _links_diag(cur, "graph_edges")

        # ── архивные (Purge-safe) — только счёт строк, НЕ удаляем ──
        for t in ARCHIVE_TABLES:
            if _has_table(cur, t):
                res["archive"].append({"table": t, "rows": _table_row_count(cur, t) or 0})
    finally:
        con.close()

    # ── классификация: что можно чистить безопасно ──
    lk = res["links"]
    if lk.get("present"):
        if lk.get("dup_pairs"):
            res["safe_dedup"].append(
                "links: убрать %d дублей пар (parent,child) — сверх %d лишних строк"
                % (lk["dup_pairs"], lk.get("dup_extra_rows", 0)))
        if lk.get("self_links"):
            res["safe_dedup"].append("links: убрать %d само-связей (parent == child)" % lk["self_links"])
    ge = res["graph_edges"]
    if ge.get("present"):
        if ge.get("dup_pairs"):
            res["safe_dedup"].append("graph_edges: убрать %d дублей пар (from,to)" % ge["dup_pairs"])
        if ge.get("self_links"):
            res["safe_dedup"].append("graph_edges: убрать %d само-связей (from == to)" % ge["self_links"])
    return res



def _print_doctor(res):
    """Человекочитаемый отчёт `doctor`."""
    print("=" * 72)
    print("DOCTOR — диагностика базы PLM (СТРОГО READ-ONLY, ничего не меняется)")
    print("=" * 72)
    if not res.get("present"):
        print(res.get("error"))
        return
    print("БАЗА   :", res["db"])
    print("РАЗМЕР : %.1f МБ" % res.get("file_mb", 0.0))
    m = res.get("meta", {})
    print("SCHEMA : база=%s код=%s" % (m.get("schema_version"), m.get("schema_version_code")))
    print("СТАТУС :", m.get("status"))
    print("")
    print("-- КРУПНЫЕ ТАБЛИЦЫ (объём ≈, оценка по выборке) --")
    for d in res.get("tables", [])[:15]:
        print("   %-16s строк %-10d ≈ %.1f МБ" % (d["table"], d["rows"], d["est_mb"]))
    print("")
    print("-- ВИСЯЧИЕ — ВНЕ ОБЛАСТИ СКАНА (нет ни в snapshots, ни в items: НЕ дефект) --")
    _ou = res.get("orphans_outside", [])
    if not _ou:
        print("   нет")
    for o in _ou:
        print("   %s.%s -> %s.%s : %d строк"
              % (o["table"], o["column"], o["parent"], o["parent_column"], o.get("outside", 0)))
    print("-- ВИСЯЧИЕ ЗАПИСИ — ЖИВЫЕ (ключ отсутствует в snapshots) --")
    _lv = res.get("orphans_live", res.get("orphans", []))
    if not _lv:
        print("   нет")
    for o in _lv:
        print("   %s.%s -> %s.%s : %d строк (регистр %s / реально нет %s)"
              % (o["table"], o["column"], o["parent"], o["parent_column"], o["count"],
                 o.get("case", 0),
                 max(0, o.get("real", o["count"]) - o.get("outside", 0))))
    print("-- ВИСЯЧИЕ ЗАПИСИ — АРХИВНЫЕ (Purge-safe: НЕ трогаем) --")
    _ar = res.get("orphans_archive", [])
    if not _ar:
        print("   нет")
    for o in _ar:
        print("   %s.%s -> %s.%s : %d строк"
              % (o["table"], o["column"], o["parent"], o["parent_column"], o["count"]))
    print("")
    print("-- НАБОРЫ МОДЕЛЕЙ (разные генерации данных, если числа расходятся) --")
    _ms = res.get("model_sets") or {}
    for _k, _v in _ms.items():
        print("   %-14s разных моделей: %s" % (_k, _v))
    print("")
    print("-- СВЯЗИ links / graph_edges (ключ дубля = как в `repair`) --")
    for key in ("links", "graph_edges"):
        d = res.get(key, {})
        if not d.get("present"):
            print("   %s: таблицы нет" % key)
            continue
        print("   %-12s строк %-9s | НАСТОЯЩИХ дублей %-6s | само-связей %-5s | мультиканальных пар %s"
              % (key, d.get("rows"), d.get("dup_pairs"), d.get("self_links"),
                 d.get("multi_channel")))
        if d.get("multi_channel"):
            print("        └ мультиканальные = НОРМА (одна пара связей приходит разными каналами);")
            print("          ключ (%s) ⇒ удалять нечего." % ", ".join(d.get("key") or []))
    print("")
    print("-- КАНДИДАТЫ НА БЕЗОПАСНУЮ ДЕДУПЛИКАЦИЮ (историю НЕ трогают) --")
    if not res.get("safe_dedup"):
        print("   чисто — дублей пар и само-связей нет")
    for s in res.get("safe_dedup", []):
        print("   *", s)
    print("")
    print("-- АРХИВНЫЕ ИСТОРИЧЕСКИЕ ТАБЛИЦЫ (Purge-safe: УДАЛЯТЬ НЕЛЬЗЯ) --")
    if not res.get("archive"):
        print("   (таких таблиц в базе нет)")
    for a in res.get("archive", []):
        print("   %-16s строк %s" % (a["table"], a["rows"]))
    print("=" * 72)


def doctor(db_path=None, as_json=False):
    """ПОДРОБНЫЙ ДИАГНОЗ базы (СТРОГО READ-ONLY) → dict результата.

    Показывает: состояние `meta.schema_version`; объём крупных таблиц (оценка, МБ);
    висячие записи; дубли связей и само-связи; и ЧЁТКО РАЗДЕЛЯЕТ:
      • кандидаты на безопасную дедупликацию (дубли `links`, само-связи),
      • архивные исторические таблицы `Purge-safe`
        (changes/history/arch_dims/arch_dim_ch), которые удалять НЕЛЬЗЯ.
    """
    res = _doctor_data(db_path)
    if as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        _print_doctor(res)
    return res


def cmd_doctor():
    """CLI-обёртка `doctor` (путь читается из `--db`, флаг `--json` поддержан)."""
    return doctor(as_json="--json" in sys.argv)



def cmd_selftest():
    """Встроенный регресс-тест на ВРЕМЕННОЙ БД (без следов на диске).

    Проверяет: `SCHEMA`, `ensure_indexes` (со сбросом кэша проверки), `check --full`
    (наличие машинных кодов проблем), `doctor` (read-only) и `export_schema_docs`.
    Печатает итог `SELFTEST OK` / `SELFTEST FAIL`. Возвращает bool.
    """
    import shutil
    import tempfile
    problems = []
    tmp = tempfile.mkdtemp(prefix="plm_selftest_")
    try:
        dbf = os.path.join(tmp, "t.db")
        con = connect_safe(dbf)
        cur = con.cursor()
        # SCHEMA: создаём все таблицы эталона
        for t, cols in SCHEMA.items():
            cur.execute('CREATE TABLE IF NOT EXISTS "%s" (%s)'
                        % (t, ", ".join('"%s" TEXT' % c for c in cols)))
        cur.executemany('INSERT INTO snapshots(model,path) VALUES(?,?)',
                        [("A", "/a"), ("B", "/b")])
        # дубль пары + само-связь + орфан (C нет в snapshots)
        cur.executemany('INSERT INTO links(parent,child,qty) VALUES(?,?,?)',
                        [("A", "B", 1), ("A", "B", 2), ("A", "A", 5), ("B", "C", 1)])
        # пустой ключ + орфан
        cur.executemany('INSERT INTO params(model,path,name) VALUES(?,?,?)',
                        [("", "/x", "p1"), ("ZZ", "/z", "p2")])
        # V188: засев graph_edges (само-связь + дубль) — для проверки repair
        cur.executemany('INSERT INTO graph_edges("from","to",kind,qty) VALUES(?,?,?,?)',
                        [("X", "X", "k", 1), ("Y", "Z", "k", 1), ("Y", "Z", "k", 2)])
        # V191: засев unknown_fields (длинный дамп) — для проверки compact
        cur.execute('CREATE TABLE IF NOT EXISTS unknown_fields '
                    '(path TEXT, model TEXT, name TEXT, count INTEGER)')
        cur.execute("INSERT INTO unknown_fields(path,model,name,count) VALUES(?,?,?,?)",
                    ("/big", "x" * 2000, "__ALL__", 1300))
        con.commit()
        con.close()
        set_schema_version(SCHEMA_VERSION, dbf)
        if schema_version(dbf) != SCHEMA_VERSION:
            problems.append("SCHEMA: schema_version базы != коду")

        # ensure_indexes + сброс кэша проверки
        cache = _check_cache_path(dbf)
        with open(cache, "w", encoding="utf-8") as f:
            f.write("{}")
        ensure_indexes(dbf)
        if os.path.isfile(cache):
            problems.append("ensure_indexes: кэш проверки НЕ сброшен")

        # check --full: коды данных видны; индексы уже есть (нет флапа MISSING_INDEX)
        res = _run_check(dbf, full=True, use_cache=False)
        codes = set(i["code"] for i in res["issues"])
        if "MISSING_INDEX" in codes:
            problems.append("check --full: индексы не видны после ensure_indexes (флап кэша)")
        for need in ("DUPLICATE", "SELF_LINK", "EMPTY_KEY", "ORPHAN"):
            if need not in codes:
                problems.append("check --full: не найден код %s" % need)

        # doctor: read-only (размер файла не меняется) + видит орфаны
        before = os.path.getsize(dbf)
        doc = _doctor_data(dbf)
        after = os.path.getsize(dbf)
        if before != after:
            problems.append("doctor: база ИЗМЕНИЛАСЬ (не read-only)")
        if not doc.get("orphans"):
            problems.append("doctor: висячие записи не найдены")
        if not doc.get("safe_dedup"):
            problems.append("doctor: кандидаты на дедупликацию не найдены")

        # export_schema_docs в temp
        docs = os.path.join(tmp, "docs")
        if not export_schema_docs(dbf, out_dir=docs):
            problems.append("export_schema_docs: вернул False")
        elif not os.path.isfile(os.path.join(docs, "schema_passport.md")):
            problems.append("export_schema_docs: нет schema_passport.md")

        # V188: repair --dry-run (база НЕ меняется) и --apply (чистит связи)
        def _cnt(sql):
            _c = connect_safe(dbf)
            try:
                return _c.execute(sql).fetchone()[0]
            finally:
                _c.close()

        links0 = _cnt("SELECT COUNT(*) FROM links")
        edges0 = _cnt("SELECT COUNT(*) FROM graph_edges")
        plan = repair(dbf, dry_run=True, quiet=True)
        if (links0, edges0) != (_cnt("SELECT COUNT(*) FROM links"),
                                _cnt("SELECT COUNT(*) FROM graph_edges")):
            problems.append("repair --dry-run: база ИЗМЕНИЛАСЬ (должна быть read-only)")
        lk_plan = (plan or {}).get("plan", {}).get("links") or {}
        if not (lk_plan.get("self_links") or lk_plan.get("dup_groups")):
            problems.append("repair dry-run: не нашёл дублей/само-связей в links")

        rep = repair(dbf, dry_run=False, quiet=True)
        if not rep or rep.get("deleted") is None:
            problems.append("repair --apply: не выполнено")
        else:
            self_l = _cnt("SELECT COUNT(*) FROM links WHERE lower(parent) = lower(child)")
            dup_l = _cnt("SELECT COUNT(*) FROM (SELECT parent,child,source,kind FROM links "
                         "GROUP BY parent,child,source,kind HAVING COUNT(*) > 1)")
            self_g = _cnt('SELECT COUNT(*) FROM graph_edges WHERE "from" = "to"')
            dup_g = _cnt('SELECT COUNT(*) FROM (SELECT "from","to",kind FROM graph_edges '
                         'GROUP BY "from","to",kind HAVING COUNT(*) > 1)')
            if self_l or dup_l or self_g or dup_g:
                problems.append("repair --apply: остались связи (links %s/%s, graph %s/%s)"
                                % (self_l, dup_l, self_g, dup_g))
            if not rep.get("backup"):
                problems.append("repair --apply: не сделан бэкап")

        # V191: compact unknown_fields — dry-run (не меняет) и --apply (обрезает)
        cp_plan = compact_unknown_fields(dbf, dry_run=True, quiet=True)
        if not cp_plan or not cp_plan.get("plan") or cp_plan["plan"]["long_rows"] < 1:
            problems.append("compact: dry-run не нашёл длинных строк unknown_fields")
        before_len = _cnt("SELECT MAX(LENGTH(model)) FROM unknown_fields")
        cp_res = compact_unknown_fields(dbf, dry_run=False, quiet=True)
        if not cp_res or not cp_res.get("truncated"):
            problems.append("compact --apply: строки не обрезаны")
        else:
            after_len = _cnt("SELECT MAX(LENGTH(model)) FROM unknown_fields")
            if after_len > 512 + 40:
                problems.append("compact: значение осталось длинным (%s)" % after_len)
            if before_len <= after_len:
                problems.append("compact: длина не уменьшилась (%s -> %s)" % (before_len, after_len))
            if _cnt("SELECT COUNT(*) FROM unknown_fields WHERE name='__ALL__'") < 1:
                problems.append("compact: потеряны записи unknown_fields")
            if not cp_res.get("backup"):
                problems.append("compact --apply: не сделан бэкап")

        # ── V192 «ЭТАЛОН = РЕАЛЬНОСТЬ» ────────────────────────────────────────
        def _rows(sql):
            _c = connect_safe(dbf)
            try:
                return _c.execute(sql).fetchall()
            finally:
                _c.close()

        names = set(r[0] for r in _rows(
            "SELECT name FROM sqlite_master WHERE type='table'"))
        counter = len([n for n in names if not n.startswith("sqlite_")])  # 🔴 V265: системные (`sqlite_sequence`) — не таблицы эталона
        missing = sorted(set(SCHEMA) - names)
        if missing:
            problems.append("SCHEMA: таблицы эталона не созданы (%d): %s"
                            % (len(missing), ", ".join(missing)))
        if len(SCHEMA) != counter:
            # 🔴 V265: вместо хардкода `!= 33` (устарел: фактически 36) — сверка со счётчиком таблиц.
            problems.append("SCHEMA: эталон %d таблиц, по счётчику %d" % (len(SCHEMA), counter))
        if "file_name" not in SCHEMA.get("snapshots", []):
            problems.append("SCHEMA.snapshots: нет колонки file_name (шум EXTRA_COLUMN вернётся)")

        # мультиканальные пары (одна пара, разные source) — НЕ дубли
        _c = connect_safe(dbf)
        _c.executemany('INSERT INTO links(parent,child,qty,source,kind) VALUES(?,?,?,?,?)',
                       [("M", "N", 1, "dwg", "чертёж"), ("M", "N", 1, "mentions", "упоминание")])
        _c.commit()
        _c.close()
        doc2 = _doctor_data(dbf)
        lk2 = doc2.get("links", {})
        if not lk2.get("multi_channel"):
            problems.append("doctor: мультиканальные пары не найдены")
        if lk2.get("dup_pairs"):
            problems.append("doctor: ложные дубли по (parent,child) остались (%s)" % lk2.get("dup_pairs"))

        # индексы в НОВЫХ таблицах эталона (после ensure_indexes)
        have_uf = set()
        for row in _rows("PRAGMA index_list(unknown_fields)"):
            for ic in _rows('PRAGMA index_info("%s")' % row[1]):
                have_uf.add(ic[2])
        if "model" not in have_uf:
            problems.append("ensure_indexes: нет индекса по unknown_fields(model)")

        # MISSING_TABLE: урезанная база (одна таблица) обязана дать код
        dbf2 = os.path.join(tmp, "t2.db")
        _c2 = connect_safe(dbf2)
        _c2.execute("CREATE TABLE snapshots (path TEXT, model TEXT)")
        _c2.commit()
        _c2.close()
        # ── V193: канон имён, ORPHAN_CASE и normalize_case ────────────────────
        import creo_read as _CRt
        if _CRt.canon_model("abc.prt.1") != "ABC" or _CRt.canon_model("-001-002.PRT") != "":
            problems.append("canon_model: неверный канон (ждали 'ABC' для 'abc.prt.1')")
        _c3 = connect_safe(dbf)
        _c3.execute("INSERT INTO params(model,path,name) VALUES(?,?,?)", ("a", "/x2", "p"))
        _c3.commit()
        _c3.close()
        r193 = _run_check(dbf, full=True, use_cache=False)
        if "ORPHAN_CASE" not in set(i["code"] for i in r193["issues"]):
            problems.append("check: ORPHAN_CASE не найден (params.model='a' против snapshots 'A')")
        np_plan = normalize_case(dbf, dry_run=True, quiet=True)
        if not np_plan or not np_plan.get("total_rows"):
            problems.append("normalize_case: dry-run не нашёл строк для выравнивания")
        np_res = normalize_case(dbf, dry_run=False, quiet=True)
        if not np_res or not np_res.get("changed"):
            problems.append("normalize_case --apply: строки не выровнены")
        else:
            if _cnt("SELECT COUNT(*) FROM params WHERE model = 'a'"):
                problems.append("normalize_case: остались строчные имена")
            if not np_res.get("backup"):
                problems.append("normalize_case: не сделан бэкап")
        res3 = _run_check(dbf2, full=True, use_cache=False)
        if "MISSING_TABLE" not in set(i["code"] for i in res3["issues"]):
            problems.append("check: MISSING_TABLE не сработал на урезанной базе")

        # ── V214: auto_maintain — один тихий проход, строковый итог, база вычищена ──
        _c4 = connect_safe(dbf)
        _c4.execute("INSERT INTO links(parent,child,qty,source) VALUES('Q','Q',1,'dwg')")
        _c4.execute("INSERT INTO links(parent,child,qty,source) VALUES('R','S',1,'dwg')")
        _c4.execute("INSERT INTO links(parent,child,qty,source) VALUES('R','S',2,'dwg')")
        _c4.execute("INSERT INTO unknown_fields(path,model,name,count) VALUES('/b',?,'__ALL__',2)",
                    ("y" * 3000,))
        _c4.commit()
        _c4.close()
        am = auto_maintain(dbf)
        print("auto_maintain ->", repr(am))
        if not isinstance(am, str) or not am:
            problems.append("auto_maintain: не вернул строку-итог")
        else:
            _c5 = connect_safe(dbf)
            _slf = _c5.execute("SELECT COUNT(*) FROM links "
                               "WHERE lower(parent) = lower(child)").fetchone()[0]
            _dup = _c5.execute("SELECT COUNT(*) FROM (SELECT parent,child,source,kind FROM links "
                               "GROUP BY parent,child,source,kind HAVING COUNT(*) > 1)").fetchone()[0]
            _mx = _c5.execute("SELECT MAX(LENGTH(model)) FROM unknown_fields").fetchone()[0] or 0
            _c5.close()
            if _slf or _dup:
                problems.append("auto_maintain: остались само-связи/дубли (links %s/%s)"
                                % (_slf, _dup))
            if _mx > UF_VALUE_MAX + 40:
                problems.append("auto_maintain: длинный дамп не обрезан (%s)" % _mx)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if os.path.isdir(tmp):
        problems.append("не удалось убрать временную папку: %s" % tmp)
    print("=" * 60)
    print("SELFTEST: проблем %d" % len(problems))
    for pb in problems:
        print("  [!]", pb)
    if problems:
        print("SELFTEST FAIL")
        return False
    print("SELFTEST OK")
    return True



def _repair_plan(cur):
    """План очистки: само-связи и дубли в `links` / `graph_edges` (СТРОГО read-only).

    Архивные таблицы (`changes`, `history`, `arch_dims`, `arch_dim_ch`) НЕ рассматриваются —
    они Purge-safe и очистке НЕ подлежат.
    """
    plan = {}
    _err_n = 0
    _err_first = ""
    specs = (("links", ("parent", "child"), "source", ("parent", "child", "source", "kind")),
             ("graph_edges", ('"from"', '"to"'), "kind", ('"from"', '"to"', "kind")))
    for table, self_cols, _extra, key_cols in specs:
        if not _has_table(cur, table):
            plan[table] = None
            continue
        cols = [c[1] for c in cur.execute("PRAGMA table_info(%s)" % table)]
        info = {"rows_before": _table_row_count(cur, table) or 0,
                "self_links": 0, "dup_groups": 0, "dup_extra": 0}
        a = self_cols[0].strip('"')
        b = self_cols[1].strip('"')
        try:
            info["self_links"] = cur.execute(
                'SELECT COUNT(*) FROM "%s" WHERE lower("%s") = lower("%s")' % (table, a, b)
            ).fetchone()[0]
        except sqlite3.Error as e:
            pass
            _err_n += 1
            _err_first = _err_first or str(e)
        # ключ дедупликации — только из реально существующих колонок
        use_cols = [c for c in key_cols if c.strip('"') in cols]
        if len(use_cols) >= 2:
            kexpr = ", ".join('"%s"' % c.strip('"') for c in use_cols)
            try:
                row = cur.execute(
                    "SELECT COUNT(*), COALESCE(SUM(cnt - 1), 0) FROM ("
                    "SELECT COUNT(*) AS cnt FROM \"%s\" GROUP BY %s HAVING COUNT(*) > 1)"
                    % (table, kexpr)
                ).fetchone()
                info["dup_groups"] = row[0] or 0
                info["dup_extra"] = int(row[1] or 0)
            except sqlite3.Error as e:
                pass
                _err_n += 1
                _err_first = _err_first or str(e)
        plan[table] = info
    if _err_n:
        _LOG.emit("db", "ERROR", "repair_plan", 0, False, "%d | first: %s" % (_err_n, _err_first))
    return plan


def _dedupe_table(cur, table, key_cols, qty_col=None):
    """Удалить дубли по `key_cols`, оставив ОДНУ строку с МАКСИМАЛЬНЫМ `qty`.

    Возвращает число удалённых строк. Через оконную функцию ROW_NUMBER (SQLite ≥ 3.25).
    """
    cols = [c[1] for c in cur.execute("PRAGMA table_info(%s)" % table)]
    key = [c for c in key_cols if c in cols]
    if len(key) < 2:
        return 0
    kexpr = ", ".join('"%s"' % c for c in key)
    if qty_col and qty_col in cols:
        order = 'CAST(COALESCE("%s", 0) AS INTEGER) DESC, rowid' % qty_col
    else:
        order = "rowid"
    before = _table_row_count(cur, table) or 0
    try:
        cur.execute(
            'DELETE FROM "%s" WHERE rowid NOT IN ('
            '  SELECT rowid FROM ('
            '    SELECT rowid, ROW_NUMBER() OVER (PARTITION BY %s ORDER BY %s) AS rn FROM "%s"'
            '  ) WHERE rn = 1)' % (table, kexpr, order, table))
    except sqlite3.Error as e:
        print("  дубли %s не удалены (%s)" % (table, e))
        return 0
    after = _table_row_count(cur, table) or 0
    return max(0, before - after)



def _print_repair_plan(plan, dry_run=True, title="REPAIR — очистка связей"):
    """Печать плана/итога очистки."""
    print("=" * 68)
    print("%s (%s)" % (title, "DRY-RUN: план, ничего не меняется" if dry_run else "ИТОГ"))
    print("=" * 68)
    for t in ("links", "graph_edges"):
        d = plan.get(t)
        if not d:
            print("  %-12s: таблицы нет" % t)
            continue
        print("  %-12s строк %-9s | само-связей %-7s | дублей групп %-7s (лишних строк %s)"
              % (t, d.get("rows_before"), d.get("self_links"),
                 d.get("dup_groups"), d.get("dup_extra")))
    print("  Архивные таблицы (changes · history · arch_dims · arch_dim_ch) НЕ трогаются (Purge-safe).")
    print("=" * 68)


def repair(db_path=None, dry_run=True, quiet=False):
    """ОЧИСТКА СВЯЗЕЙ: само-связи и дубли в `links` / `graph_edges`.

    🔴 ПО УМОЛЧАНИЮ `dry_run=True` — только показывает план, базу НЕ меняет.
    При `dry_run=False` (`--apply`): обязательный БЭКАП + `schema_snapshot`, затем:
      • удаляются само-связи (`parent == child`) в `links`;
      • удаляются дубли `(parent, child, source, kind)` в `links`, остаётся 1 строка
        с максимальным `qty`;
      • удаляются само-связи (`from == to`) и дубли `(from, to, kind)` в `graph_edges`;
      • АРХИВНЫЕ таблицы (`changes`, `history`, `arch_dims`, `arch_dim_ch`) и орфаны
        в них — НЕ трогаются (Purge-safe).
    Возвращает dict с планом, итогом и числом удалённых строк.
    """
    p = _arg_db(db_path)
    if not p or not os.path.isfile(p):
        print("база не найдена:", p)
        return None
    con = connect_safe(p)
    cur = con.cursor()
    plan = _repair_plan(cur)
    if not quiet:
        _print_repair_plan(plan, dry_run=dry_run)
    if dry_run:
        con.close()
        return {"dry_run": True, "db": p, "plan": plan, "deleted": None}

    # ── APPLY: бэкап обязателен ──
    try:
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        bdir = os.path.join(os.path.dirname(p), "backup")
        os.makedirs(bdir, exist_ok=True)
        bpath = os.path.join(bdir, "pre_repair_%s.db" % ts)
        shutil.copy2(p, bpath)
        if not quiet:
            print("бэкап перед repair:", bpath)
    except Exception as e:                       # noqa: BLE001
        print("БЭКАП НЕ СДЕЛАН (%s) — repair ОТМЕНЁН" % e)
        con.close()
        return {"dry_run": False, "db": p, "plan": plan, "deleted": None, "error": str(e)}
    try:
        schema_snapshot(p)
    except Exception as e:                       # noqa: BLE001
        if not quiet:
            print("снимок схемы не сделан (%s) — продолжаю" % e)

    deleted = {}
    if _has_table(cur, "links"):
        cur.execute('DELETE FROM links WHERE lower(parent) = lower(child)')
        deleted["links_self"] = cur.rowcount
        deleted["links_dup"] = _dedupe_table(cur, "links",
                                             ["parent", "child", "source", "kind"], "qty")
    if _has_table(cur, "graph_edges"):
        cur.execute('DELETE FROM graph_edges WHERE "from" = "to"')
        deleted["graph_self"] = cur.rowcount
        deleted["graph_dup"] = _dedupe_table(cur, "graph_edges",
                                             ["from", "to", "kind"], "qty")
    # V202: СНЯТЬ СТРОКИ-ОБРЫВКИ (имя, канон которого пуст: «-00», «-001-001.PRT»)
    # и ПУСТЫЕ ключи — иначе они вечно висят («нормализация» их не трогает).
    import creo_read as _CRr
    for _t, _a, _b in (("links", "parent", "child"), ("derived", "child", "base"),
                       ("graph_edges", "from", "to")):
        if not _has_table(cur, _t):
            continue
        cur.execute('DELETE FROM "%s" WHERE "%s" IS NULL OR "%s"=\'\' OR "%s" IS NULL OR "%s"=\'\''
                    % (_t, _a, _a, _b, _b))
        deleted["%s_empty" % _t] = cur.rowcount
        _fr = 0
        for _rid, _x, _y in cur.execute('SELECT rowid, "%s", "%s" FROM "%s"'
                                       % (_a, _b, _t)).fetchall():
            if not _CRr.canon_model(_x) or not _CRr.canon_model(_y):
                cur.execute('DELETE FROM "%s" WHERE rowid=?' % _t, (_rid,))
                _fr += 1
        deleted["%s_frag" % _t] = _fr
    con.commit()
    after = _repair_plan(cur)
    con.close()
    if not quiet:
        _print_repair_plan(after, dry_run=False)
        print("УДАЛЕНО:", deleted)
    return {"dry_run": False, "db": p, "plan": plan, "after": after,
            "deleted": deleted, "backup": bpath}



def _uf_plan(cur):
    """План сжатия `unknown_fields`: сколько строк длиннее потолка и сколько байт освободится."""
    if not _has_table(cur, "unknown_fields"):
        return None
    cols = [c[1] for c in cur.execute("PRAGMA table_info(unknown_fields)")]
    if "model" not in cols:
        return None
    try:
        row = cur.execute(
            "SELECT COUNT(*), COALESCE(SUM(LENGTH(model)), 0) FROM unknown_fields "
            "WHERE model IS NOT NULL AND LENGTH(model) > ? AND model NOT LIKE ?",
            (UF_VALUE_MAX, "%(обрезано%)")).fetchone()
    except sqlite3.Error as e:
        _LOG.emit("db", "ERROR", "uf_plan", 0, False, str(e))
        return None
    n = row[0] or 0
    total = int(row[1] or 0)
    freed = max(0, total - n * UF_VALUE_MAX)
    return {"rows_total": _table_row_count(cur, "unknown_fields") or 0,
            "long_rows": n, "bytes_long": total, "freed_bytes": freed,
            "freed_mb": round(freed / 1024.0 / 1024.0, 1)}


def compact_unknown_fields(db_path=None, dry_run=True, quiet=False):
    """ОБРЕЗАТЬ старые длинные хвосты `unknown_fields` (столбец `model`) до `UF_VALUE_MAX`.

    🔴 ЗАЧЕМ: дамп всех имён полей ≈ 20 КБ/строку → таблица раздулась до 1185 МБ
    (59 447 строк). Ключи (`path`, `name`) и счётчики (`count`) СОХРАНЯЮТСЯ — теряется
    лишь обрезанный хвост JSON, полное ЧИСЛО полей остаётся в `count`.

    По умолчанию `dry_run=True` — только показывает план. При `dry_run=False`:
    обязательный БЭКАП + `schema_snapshot`, затем обрезка. Освобождённое место в файле
    вернёт `vacuum` (SQLite не уменьшает файл сам).
    Архивные таблицы (`changes/history/arch_dims/arch_dim_ch`) НЕ затрагиваются.
    """
    p = _arg_db(db_path)
    if not p or not os.path.isfile(p):
        print("база не найдена:", p)
        return None
    con = connect_safe(p)
    cur = con.cursor()
    plan = _uf_plan(cur)
    if plan is None:
        if not quiet:
            print("таблица unknown_fields не найдена — нечего сжимать")
        con.close()
        return {"dry_run": dry_run, "db": p, "plan": None}
    if not quiet:
        print("=" * 68)
        print("COMPACT unknown_fields (%s)" % ("DRY-RUN: план, ничего не меняется"
                                               if dry_run else "ИТОГ"))
        print("=" * 68)
        print("  строк всего %-9s | длиннее %d символов: %-7s | освободится ≈ %.1f МБ"
              % (plan["rows_total"], UF_VALUE_MAX, plan["long_rows"], plan["freed_mb"]))
    if dry_run:
        if not quiet:
            print("  Место в файле вернёт команда VACUUM (запустить после сжатия).")
        con.close()
        return {"dry_run": True, "db": p, "plan": plan}
    if not plan["long_rows"]:
        if not quiet:
            print("  нечего обрезать")
        con.close()
        return {"dry_run": False, "db": p, "plan": plan, "truncated": 0}

    # ── APPLY: бэкап обязателен ──
    try:
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        bdir = os.path.join(os.path.dirname(p), "backup")
        os.makedirs(bdir, exist_ok=True)
        bpath = os.path.join(bdir, "pre_compact_%s.db" % ts)
        shutil.copy2(p, bpath)
        if not quiet:
            print("бэкап перед compact:", bpath)
    except Exception as e:                       # noqa: BLE001
        print("БЭКАП НЕ СДЕЛАН (%s) — compact ОТМЕНЁН" % e)
        con.close()
        return None
    try:
        schema_snapshot(p)
    except Exception as e:                       # noqa: BLE001
        if not quiet:
            print("снимок схемы не сделан (%s) — продолжаю" % e)

    # V208: обрезка ДО бюджета с учётом маркера → итог ≤ UF_VALUE_MAX. Иначе маркер (+16)
    # делал строку «длиннее 512» и следующий прогон «обрезал» её заново (ложный повтор).
    _mark = "…(обрезано V191)"
    _budget = max(0, UF_VALUE_MAX - len(_mark))
    cur.execute("UPDATE unknown_fields SET model = substr(model, 1, ?) || ? "
                "WHERE model IS NOT NULL AND LENGTH(model) > ? AND model NOT LIKE ?",
                (_budget, _mark, UF_VALUE_MAX, "%(обрезано%"))
    truncated = cur.rowcount
    con.commit()
    after = _uf_plan(cur)
    con.close()
    if not quiet:
        print("обрезано строк: %d" % truncated)
        if after:
            print("  после сжатия: строк всего %s | длиннее потолка %s"
                  % (after["rows_total"], after["long_rows"]))
        print("  Теперь нажмите «Сжать файл базы (Vacuum)», чтобы вернуть ≈ %.1f МБ на диске."
              % (plan["freed_bytes"] / 1024.0 / 1024.0))
        print("=" * 68)
    return {"dry_run": False, "db": p, "plan": plan, "after": after,
            "truncated": truncated, "backup": bpath}



# 🔴 V193: таблицы и колонки-КЛЮЧИ, которые приводятся к каноническому имени модели.
# Архивные (changes/history/arch_dims/arch_dim_ch) НЕ включены — Purge-safe.
NORM_TARGETS = (
    ("snapshots", "model"), ("params", "model"), ("links", "parent"), ("links", "child"),
    ("derived", "child"), ("derived", "base"), ("family", "generic"), ("family", "instance"),
    ("components", "model"), ("props", "child"), ("tools", "model"), ("items", "model"),
    ("mass_props", "model"), ("materials", "model"), ("matrices", "model"), ("dim_all", "model"),
    ("dimensions", "model"), ("features", "model"), ("equations", "model"), ("health", "model"),
    ("master_mat", "model"), ("bodies", "model"), ("drawing", "model"),   # V204: были пропущены
    ("graph_nodes", "model"), ("graph_edges", "from"), ("graph_edges", "to"),
)


def normalize_case(db_path=None, dry_run=True, quiet=False):
    """Привести имена моделей к ЕДИНОМУ канону (`creo_read.canon_model` → UPPER).

    🔴 ЗАЧЕМ (замер по базе шары 16.11.2026): `snapshots.model` — строчные, `links.child`/
    `params.model` — ПРОПИСНЫЕ ⇒ 910 127 строк `params` и 142 774 `links` числились «висячими».
    ⚠️ Нормализация идёт в PYTHON, а не SQL `upper()`: в этой сборке SQLite `upper()` — ASCII-only
    (ICU нет), кириллица через SQL не поднимется.
    Конфликты уникальных индексов разбираются дедупликацией «лишних» строк. Архив не трогаем.
    """
    p = _arg_db(db_path)
    if not p or not os.path.isfile(p):
        print("база не найдена:", p)
        return None
    import creo_read as _CR
    con = connect_safe(p)
    cur = con.cursor()
    plan = []
    for t, c in NORM_TARGETS:
        if not _has_table(cur, t) or c not in [x[1] for x in cur.execute("PRAGMA table_info(%s)" % t)]:
            continue
        mapping = {}
        for (v,) in cur.execute('SELECT DISTINCT "%s" FROM "%s" WHERE "%s" IS NOT NULL AND "%s" != ""'
                                % (c, t, c, c)):
            nv = _CR.canon_model(v)
            if nv and nv != v:
                mapping[v] = nv
        if not mapping:
            continue
        rows = sum(cur.execute('SELECT COUNT(*) FROM "%s" WHERE "%s" = ?' % (t, c), (o,)).fetchone()[0]
                   for o in mapping)
        plan.append({"table": t, "column": c, "values": len(mapping), "rows": rows})
    tot = sum(x["rows"] for x in plan)
    if not quiet:
        print("=" * 68)
        print("NORMALIZE CASE (%s)" % ("DRY-RUN: план, ничего не меняется" if dry_run else "ИТОГ"))
        print("=" * 68)
        for x in plan:
            print("   %-14s %-9s значений %-6s строк %s"
                  % (x["table"], x["column"], x["values"], x["rows"]))
        print("   ИТОГО строк к переводу в UPPER: %d (таблиц: %d)" % (tot, len(plan)))
    if dry_run:
        con.close()
        return {"dry_run": True, "db": p, "total_rows": tot, "plan": plan}
    if not tot:
        if not quiet:
            print("  выравнивать нечего")
        con.close()
        return {"dry_run": False, "db": p, "total_rows": 0, "plan": plan, "changed": 0}
    try:                                          # бэкап обязателен
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        bdir = os.path.join(os.path.dirname(p), "backup")
        os.makedirs(bdir, exist_ok=True)
        bpath = os.path.join(bdir, "pre_normalize_%s.db" % ts)
        shutil.copy2(p, bpath)
        if not quiet:
            print("бэкап перед normalize:", bpath)
    except Exception as e:                        # noqa: BLE001
        print("БЭКАП НЕ СДЕЛАН (%s) — normalize ОТМЕНЁН" % e)
        con.close()
        return None
    try:
        schema_snapshot(p)
    except Exception as e:                        # noqa: BLE001
        if not quiet:
            print("снимок схемы не сделан (%s) — продолжаю" % e)
    changed = 0
    for x in plan:
        t, c = x["table"], x["column"]
        # 🔴 FIX: список значений ОБЯЗАН быть материализован ДО UPDATE — иначе `UPDATE` на том же
        # курсоре сбрасывает итератор DISTINCT, и цикл обрывается (баг: «к переводу 865 039 /
        # переведено 36»).
        vals = [r[0] for r in cur.execute(
            'SELECT DISTINCT "%s" FROM "%s" WHERE "%s" IS NOT NULL AND "%s" != ""'
            % (c, t, c, c)).fetchall()]
        for v in vals:
            nv = _CR.canon_model(v)
            if not nv or nv == v:
                continue
            try:
                cur.execute('UPDATE "%s" SET "%s"=? WHERE "%s"=?' % (t, c, c), (nv, v))
                changed += cur.rowcount
            except sqlite3.Error:                 # конфликт уникального индекса → дедуп и повтор
                try:
                    cur.execute('DELETE FROM "%s" WHERE rowid NOT IN '
                                '(SELECT MIN(rowid) FROM "%s" GROUP BY "%s")' % (t, t, c))
                    cur.execute('UPDATE "%s" SET "%s"=? WHERE "%s"=?' % (t, c, c), (nv, v))
                    changed += cur.rowcount
                except sqlite3.Error as e2:
                    if not quiet:
                        print("  %s.%s: не удалось (%s)" % (t, c, e2))
    con.commit()
    con.close()
    if not quiet:
        print("переведено строк: %d" % changed)
        print("Дальше: `check --full` покажет, сколько осталось реальных ORPHAN.")
        print("=" * 68)
    return {"dry_run": False, "db": p, "total_rows": tot, "changed": changed,
            "plan": plan, "backup": bpath}



def reindex(db=None):
    """Перестроить индексы + ANALYZE (ускорение запросов)."""
    p = _arg_db(db)
    con = connect_safe(p)
    t0 = time.perf_counter()
    con.execute("REINDEX")
    con.execute("ANALYZE")
    con.commit()
    print(f"REINDEX + ANALYZE: {time.perf_counter() - t0:.1f} с")
    con.close()


def vacuum(db=None):
    """Сжать базу (дефрагментация)."""
    p = _arg_db(db)
    before = os.path.getsize(p)
    con = connect_safe(p)
    t0 = time.perf_counter()
    con.execute("VACUUM")
    con.close()
    after = os.path.getsize(p)
    print(f"VACUUM: {before/1024/1024:.1f} -> {after/1024/1024:.1f} МБ "
          f"({time.perf_counter() - t0:.1f} с)")


# ════════════════════════════════════════════════════════════════════════════════
# Е. БЕСШОВНОЕ АВТООБСЛУЖИВАНИЕ (V214): тихий проход после скана / при отстающей схеме
#    Владелец: «автоматическое обслуживание БЕЗ участия инженера» — кнопок не надо.
#    Один вход `auto_maintain()` возвращает КОРОТКУЮ строку-итог для строки состояния окна.
# ════════════════════════════════════════════════════════════════════════════════
def _soft_log(msg):
    """V214: тихий лог обслуживания — в engine.log, если движок доступен (иначе молча)."""
    try:
        import engine
        engine.log("auto_maintain: %s" % msg)
    except Exception:                            # noqa: BLE001
        pass


def _automaint_cache_path(db_path):
    """Файл-маркер суточного лимита VACUUM (рядом с базой, как `.plm_check_cache.json`)."""
    return db_path + ".automaint.json"


def _automaint_load(db_path):
    """Содержимое маркера `<база>.automaint.json` (dict). Нет/битый — пустой dict."""
    p = _automaint_cache_path(db_path)
    try:
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        pass
    return {}


def _automaint_save(db_path, data):
    """Записать маркер, СОХРАНИВ прочие ключи (last_vacuum / rescue_done)."""
    d = _automaint_load(db_path)
    d.update(data or {})
    try:
        with open(_automaint_cache_path(db_path), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except OSError as e:
        pass
        _LOG.emit("db", "ERROR", "automaint_save", 0, False, str(e))


def _automaint_may_vacuum(db_path):
    """VACUUM не чаще 1 раза в сутки: сверить отметку в маркере. Нет/битый — можно."""
    return _automaint_load(db_path).get("last_vacuum") != datetime.date.today().isoformat()


def _automaint_mark_vacuum(db_path):
    """Отметить, что VACUUM сделан сегодня (чтобы не тормозить частые короткие сканы)."""
    _automaint_save(db_path, {"last_vacuum": datetime.date.today().isoformat()})


def _plan_has_link_work(plan):
    """Есть ли в плане repair что удалять: само-связи или дубли (лишние строки)."""
    for t in ("links", "graph_edges"):
        d = (plan or {}).get(t) or {}
        if d.get("self_links") or d.get("dup_extra"):
            return True
    return False


def auto_maintain(db_path=None):
    """V214: БЕСШОВНОЕ автообслуживание базы — один тихий проход, без участия инженера.

    Выполняется в фоне после публикации скана (или при старте, если база отстаёт от схемы).
    По надобности, НЕ ЛОМАЯ работу при сбоях:
      1) миграция схемы (`migrate`) + индексы (`ensure_indexes`);
      2) `repair(apply)` — если появились само-связи/дубли;
      3) `compact_unknown_fields(apply)` — если есть дампы длиннее `UF_VALUE_MAX`;
      4) `VACUUM` — если доля пустых страниц > `AUTO_VACUUM_PCT` (не чаще 1 раза в сутки).

    Возвращает КОРОТКИЙ человекочитаемый ИТОГ одной строкой для строки состояния окна
    («БД в норме» / «БД оптимизирована (-120 МБ)»). Исключения НЕ выбрасываются наружу:
    сбой обслуживания не должен ломать скан.
    """
    try:
        p = _arg_db(db_path)
    except Exception:                            # noqa: BLE001
        return "БД: не удалось определить путь"
    if not p or not os.path.isfile(p):
        return "БД не найдена"
    try:
        return _auto_maintain_inner(p)
    except Exception as e:                       # noqa: BLE001
        _soft_log("пропущено: %s" % e)
        return "БД: обслуживание пропущено"


def _auto_maintain_inner(p):
    """Рабочая часть `auto_maintain` (вызывается внутри try). Возвращает строку-итог."""
    did = []                                     # что реально сделали (для итога)
    # ── 1. Схема + индексы ───────────────────────────────────────────────
    try:
        v0, v1 = migrate(p, quiet=True)
        if isinstance(v0, int) and isinstance(v1, int) and v1 != v0:
            did.append("схема %d->%d" % (v0, v1))
    except Exception as e:                        # noqa: BLE001
        _soft_log("migrate: %s" % e)
    try:
        ensure_indexes(p)
    except Exception as e:                        # noqa: BLE001
        _soft_log("ensure_indexes: %s" % e)
    # ── 2. Дедупликация связей (только если есть что чистить) ────────────
    try:
        plan = repair(p, dry_run=True, quiet=True)
        if _plan_has_link_work((plan or {}).get("plan")):
            res = repair(p, dry_run=False, quiet=True)
            dd = (res or {}).get("deleted") or {}
            n = sum(int(x) for x in dd.values() if isinstance(x, int))
            did.append("связи -%d" % n)
    except Exception as e:                        # noqa: BLE001
        _soft_log("repair: %s" % e)
    # ── 3. Обрезка длинных дампов unknown_fields ─────────────────────────
    try:
        cp = compact_unknown_fields(p, dry_run=True, quiet=True)
        if cp and (cp.get("plan") or {}).get("long_rows"):
            compact_unknown_fields(p, dry_run=False, quiet=True)
            did.append("дампы обрезаны")
    except Exception as e:                        # noqa: BLE001
        _soft_log("compact: %s" % e)
    # ── 3б. Исторический декодер V215 (ОДНОКРАТНО, по маркеру в `.automaint.json`) ──
    try:
        if not _automaint_load(p).get("rescue_done"):
            rr = rescue_legacy_data(p, dry_run=False, quiet=True)
            if rr and rr.get("ok"):
                _automaint_save(p, {"rescue_done": True})
                did.append("легаси разобран")
    except Exception as e:                        # noqa: BLE001
        _soft_log("rescue: %s" % e)
    # ── 4. VACUUM по фрагментации (> AUTO_VACUUM_PCT, не чаще 1 раза/сутки) ──
    try:
        f = _fragmentation(p)
        if f and f[0] > AUTO_VACUUM_PCT and _automaint_may_vacuum(p):
            before = os.path.getsize(p)
            con = connect_safe(p)
            try:
                con.execute("VACUUM")
            finally:
                con.close()
            after = os.path.getsize(p)
            _automaint_mark_vacuum(p)
            freed = max(0.0, (before - after) / 1024.0 / 1024.0)
            return "БД оптимизирована (-%.0f МБ)" % freed
    except Exception as e:                        # noqa: BLE001
        _soft_log("vacuum: %s" % e)
    # ── 5. БД-работник превью: A1 (кэш→BLOB), A2 (порция из CAD), B (уборка в урну) ──
    #   Мягко: сбой превью не должен ломать обслуживание/скан. Порции ограничены внутри.
    try:
        import plm_db_worker as _W
        _w = _W.tick(p)
        if isinstance(_w, dict) and (_w.get("a1_written") or _w.get("a2_written")
                                     or _w.get("b_moved")):
            did.append("превью A1=%s A2=%s урна=%s" % (
                _w.get("a1_written"), _w.get("a2_written"), _w.get("b_moved")))
    except Exception as e:                        # noqa: BLE001
        _soft_log("db_worker: %s" % e)
    if did:
        return "БД обслужена (%s)" % ", ".join(did)
    return "БД в норме"


# ════════════════════════════════════════════════════════════════════════════════
# Ж. ИСТОРИЧЕСКИЙ ДЕКОДЕР (V215): разобрать НАКОПЛЕННОЕ, ничего не удаляя (Purge-safe)
#    • классификация легаси-журнала `changes` по содержимому `descr` (только ЧТЕНИЕ);
#    • извлечение знаний из `unknown_fields` (JSON-дамп {имя: счётчик}) → `params`
#      через INSERT OR IGNORE + защиту от повторов (в `params` НЕТ уникального ключа);
#    • сводка ТОП-30 оставшихся неразобранных имён полей (счётчик по моделям).
# ════════════════════════════════════════════════════════════════════════════════
# Современные виды события, к которым приводится содержимое `descr`.
CHANGE_KINDS = ("параметр", "материал", "состав", "размер", "файл", "автор", "среда", "прочее")

# Легаси-метки журнала: в живых базах встречается и 'изменён', и 'архив' (замер 17.11.2026).
LEGACY_CHANGE_KINDS = ("изменён", "изменен", "архив")

# Имя поля Creo: латиница/кириллица/подчёркивание + цифры/точка, 2..31 знак (как `plm_creo_parse`).
_RX_FIELD_NAME = re.compile(r"^[A-Za-z\u0400-\u04ff_][A-Za-z0-9\u0400-\u04ff_.]{1,30}$")

# Схемные/служебные префиксы — НЕ конструкторские значения (их в `params` не тянем).
_SERVICE_PREFIXES = ("PTC_", "pt_", "PT_", "pro_", "PRO_", "rel_", "REL_", "sys_", "SYS_")


def classify_change_descr(descr, kind=""):
    """Уточнить СОВРЕМЕННЫЙ вид события журнала по содержимому `descr` (только ЧТЕНИЕ).

    Возвращает один из `CHANGE_KINDS`. Правила — по ЖИВЫМ образцам (замер 17.11.2026):
      `архив: файл: a.prt.1 -> b.prt.2` → `файл`;  `архив: кто правил: X -> Y` → `автор`;
      `архив: версия Creo: A -> B` → `среда`;  `material: ...` → `материал`;
      `role: ...` → `состав`;  `name: ...`/`param...` → `параметр`;  `dim/mass...` → `размер`.
    """
    d = (descr or "").lower()
    if not d:
        return "прочее"
    if "файл" in d or "file:" in d or "file " in d:
        return "файл"
    if "кто правил" in d or "автор" in d or "author" in d:
        return "автор"
    if "версия creo" in d or "creo " in d or "proe" in d:
        return "среда"
    if "материал" in d or "material" in d or "mat_name" in d:
        return "материал"
    if "role" in d or "состав" in d or "assembl" in d or "компонент" in d:
        return "состав"
    if ("dim" in d or "размер" in d or "масса" in d or "mass" in d or "габарит" in d):
        return "размер"
    if ("name:" in d or "param" in d or "параметр" in d or "уравнен" in d or "relat" in d):
        return "параметр"
    return "прочее"


def _looks_like_field_name(nm):
    """Поле похоже на ИМЯ конструкторского параметра/атрибута (а не схемный токен)."""
    if not nm or not _RX_FIELD_NAME.match(nm):
        return False
    return not nm.startswith(_SERVICE_PREFIXES)


def _uf_parse_names(payload):
    """Имена полей из дампа `unknown_fields.model`.

    Формат (замер по `plm_scanner.extract_unknown_fields`, V160/V188): JSON `{"имя": счётчик, ...}`,
    усечённый `…(обрезано V188)` — хвост отбрасываем. Не-JSON → грубый разбор по разделителям.
    """
    if not payload:
        return []
    txt = str(payload).split("…(обрезано")[0]
    try:
        d = json.loads(txt)
        if isinstance(d, dict):
            return [str(k) for k in d.keys()]
    except ValueError:
        pass
    return [t for t in re.split(r"[,\s\"'{}:]+", txt) if t]


def _print_rescue_report(out):
    """Печать сводки Исторического декодера (V215)."""
    ch = out.get("changes") or {}
    uf = out.get("unknown_fields") or {}
    print("=" * 68)
    print("ИСТОРИЧЕСКИЙ ДЕКОДЕР (V215) — %s%s"
          % (os.path.basename(out.get("db") or "—"),
             "  [DRY-RUN: только отчёт, база не меняется]" if out.get("dry_run") else ""))
    print("=" * 68)
    print("  ЖУРНАЛ changes: строк %s | легаси %s (архив НЕ удаляется)"
          % (ch.get("total"), ch.get("legacy")))
    for cat, n in sorted((ch.get("legacy_by_category") or {}).items(), key=lambda kv: -kv[1]):
        print("     %-12s %d" % (cat, n))
    print("  unknown_fields: строк %s | имён полей %s | распознано %s | перенесено в params %s | осталось %s"
          % (uf.get("rows"), uf.get("fields"), uf.get("recognized"),
             uf.get("inserted"), uf.get("remaining")))
    print("  ТОП-30 НЕРАЗОБРАННЫХ ИМЁН ПОЛЕЙ (число моделей):")
    top = uf.get("top30") or []
    if not top:
        print("     (пусто — неразобранного нет)")
    for i, pair in enumerate(top, 1):
        print("     %2d. %-30s %d модел." % (i, pair[0], pair[1]))
    print("=" * 68)


def rescue_legacy_data(db_path=None, dry_run=False, quiet=False):
    """V215: ИСТОРИЧЕСКИЙ ДЕКОДЕР — разобрать накопленное БЕЗ ПОТЕРИ АРХИВА (Purge-safe).

    Строки НЕ удаляются (никаких DELETE из `changes/history/arch_dims/arch_dim_ch`).

      1) КЛАССИФИКАЦИЯ легаси-журнала `changes`: по `descr` каждой строки определяется
         современный вид события (`CHANGE_KINDS`). Журнал только ЧИТАЕТСЯ.
      2) ИЗВЛЕЧЕНИЕ из `unknown_fields`: имена полей из JSON-дампа прогоняются текущими
         правилами распознавания; распознанные конструкторские имена переносятся в `params`
         через `INSERT OR IGNORE` + защиту `WHERE NOT EXISTS` (в `params` НЕТ уникального
         ключа), поэтому повтор НЕ затирает свежие данные и НЕ дублирует строки (идемпотентно).
         ⚠ ЗНАЧЕНИЕ из дампа восстановить НЕЛЬЗЯ (там имена полей со счётчиками) — переносится
         ИМЯ как распознанный параметр (`value=''`); само значение прочитает следующий скан.
      3) `top30` — ТОП-30 оставшихся неразобранных имён полей со счётчиком ПО МОДЕЛЯМ.

    `dry_run=True` — только отчёт, в базу НИЧЕГО не пишется. Возвращает dict со сводкой.
    """
    p = _arg_db(db_path)
    out = {"ok": False, "db": p, "dry_run": bool(dry_run),
           "changes": {"total": 0, "legacy": 0, "by_category": {}, "legacy_by_category": {}},
           "unknown_fields": {"rows": 0, "fields": 0, "recognized": 0, "inserted": 0,
                              "remaining": 0, "top30": []}}
    if not p or not os.path.isfile(p):
        print("база не найдена:", p)
        return out
    con = connect_safe(p)
    cur = con.cursor()
    # ── 1. КЛАССИФИКАЦИЯ ЖУРНАЛА (только ЧТЕНИЕ; ни одной строки не меняем) ──
    if _has_table(cur, "changes"):
        ccols = [c[1] for c in cur.execute("PRAGMA table_info(changes)")]
        sel = "kind, descr" if "descr" in ccols else "kind, NULL"
        for kind, descr in cur.execute("SELECT %s FROM changes" % sel):
            cat = classify_change_descr(descr, kind)
            out["changes"]["total"] += 1
            bc = out["changes"]["by_category"]
            bc[cat] = bc.get(cat, 0) + 1
            if (str(kind or "").strip().lower() in LEGACY_CHANGE_KINDS):
                out["changes"]["legacy"] += 1
                lc = out["changes"]["legacy_by_category"]
                lc[cat] = lc.get(cat, 0) + 1
    # ── 2. ИЗВЛЕЧЕНИЕ из unknown_fields + 3. рейтинг неразобранного ──
    try:
        import creo_read as _CR
    except Exception as e:                        # noqa: BLE001
        _CR = None
        _soft_log("rescue: creo_read недоступен: %s" % e)
    if _has_table(cur, "unknown_fields"):
        ucols = [c[1] for c in cur.execute("PRAGMA table_info(unknown_fields)")]
        q = "SELECT %s FROM unknown_fields" % ", ".join(
            (c if c in ucols else "NULL") for c in ("path", "model", "name"))
        remain = {}                               # имя_поля -> set(модель)
        fld = rec = ins = 0
        # ⚠ ОТДЕЛЬНЫЙ курсор для записи + чтение через `fetchmany`: `INSERT` тем же курсором
        # внутри `for ... in cur.execute(q)` ОБРЫВАЛ перебор на первой строке (живая грабля).
        wcur = con.cursor()
        cur.execute(q)
        while True:
            batch = cur.fetchmany(1000)
            if not batch:
                break
            for path, payload, nm_col in batch:
                out["unknown_fields"]["rows"] += 1
                base = os.path.basename(str(path or ""))
                cm = (_CR.canon_model(base) if _CR else "") or (base or str(path or ""))
                names = _uf_parse_names(payload)
                if nm_col and nm_col != "__ALL__" and nm_col not in names:
                    names = list(names) + [nm_col]  # старый формат: имя поля в колонке `name`
                for nm in names:
                    fld += 1
                    if _looks_like_field_name(nm):
                        rec += 1
                        if not dry_run:
                            wcur.execute(
                                "INSERT OR IGNORE INTO params(path, model, name, type, value) "
                                "SELECT ?, ?, ?, 'str', '' "
                                "WHERE NOT EXISTS (SELECT 1 FROM params "
                                "                  WHERE path=? AND model=? AND name=?)",
                                (path, cm, nm, path, cm, nm))
                            ins += wcur.rowcount if wcur.rowcount > 0 else 0
                    else:
                        remain.setdefault(nm, set()).add(cm)
        if not dry_run:
            con.commit()
        top = sorted(remain.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:30]
        out["unknown_fields"].update({
            "fields": fld, "recognized": rec, "inserted": ins,
            "remaining": len(remain), "top30": [[n, len(s)] for n, s in top]})
    con.close()
    out["ok"] = True
    if not quiet:
        _print_rescue_report(out)
    return out


def backup(db=None):
    """Бэкап боевой базы (в db\\backup)."""
    import engine
    import shutil
    import datetime
    p = _arg_db(db)
    bdir = engine._backup_dir()
    os.makedirs(bdir, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = os.path.join(bdir, "plm_reader_%s.db" % ts)
    shutil.copy2(p, dst)
    print("бэкап:", dst)
    engine._rotate_backups()
    return dst


def export_schema_docs(db_path=None, out_dir=None):
    """Генерация schema_passport.md + 4 Mermaid ER-диаграммы по viewpoint.

    Читает конфигурацию .tbls.yml (если есть) и генерирует документацию
    на чистом Python (без внешней программы tbls.exe).
    """
    p = _arg_db(db_path)
    if not p or not os.path.isfile(p):
        print("база не найдена:", p)
        return False

    if out_dir is None:
        out_dir = os.path.join(os.path.dirname(HERE), "docs_schema")
    os.makedirs(out_dir, exist_ok=True)

    con = connect_safe(p)
    cur = con.cursor()
    cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )
    all_tables = [r[0] for r in cur.fetchall()]

    table_cols = {}
    for t in all_tables:
        cur.execute("PRAGMA table_info(%s)" % t)
        table_cols[t] = [r[1] for r in cur.fetchall()]

    relations = []
    viewpoints = []
    comments = {}
    if os.path.isfile(TBL_CONFIG_PATH):
        try:
            import yaml  # type: ignore
            with open(TBL_CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
            relations = cfg.get("relations", []) or []
            viewpoints = cfg.get("viewpoints", []) or []
            for c in cfg.get("comments", []) or []:
                comments[c["table"]] = c
        except Exception as _e:
            print("не удалось прочитать .tbls.yml:", _e)

    rel_map = {}
    for rel in relations:
        t = rel["table"]
        cols = rel["columns"]
        pt = rel["parentTable"]
        pcols = rel["parentColumns"]
        for c, pc in zip(cols, pcols):
            rel_map.setdefault(t, []).append((pt, c, pc))

    lines = []
    lines.append("# Паспорт схемы базы PLM Reader")
    lines.append("")
    lines.append("Источник: `%s`" % p)
    lines.append("Всего таблиц: %d" % len(all_tables))
    lines.append("")
    lines.append("## Таблицы")
    lines.append("")
    for t in all_tables:
        cols = table_cols.get(t, [])
        comment = comments.get(t, {})
        tc = comment.get("tableComment", "")
        lines.append("### `%s`" % t)
        if tc:
            lines.append("")
            lines.append(tc)
            lines.append("")
        lines.append("| Колонка |")
        lines.append("|---------|")
        for c in cols:
            lines.append("| `%s` |" % c)
        child_rels = rel_map.get(t, [])
        if child_rels:
            lines.append("")
            lines.append("Связи (из этой таблицы):")
            for pt, cc, pc in child_rels:
                lines.append("- `%s.%s` → `%s.%s`" % (t, cc, pt, pc))
        lines.append("")

    passport_path = os.path.join(out_dir, "schema_passport.md")
    with open(passport_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("паспорт схемы:", passport_path)

    def _mermaid(vp_name, tables):
        out = ["erDiagram", ""]
        for t in tables:
            if t not in table_cols:
                continue
            out.append("    %s {" % t)
            for c in table_cols[t]:
                out.append("        string %s" % c)
            out.append("    }")
            out.append("")
        for t in tables:
            for pt, cc, pc in rel_map.get(t, []):
                if pt in tables:
                    out.append("    %s ||--o{{ %s : \"%s → %s\"" % (t, pt, cc, pc))
        if not any(rel_map.get(t, []) for t in tables):
            out.append("    %% нет связей в этом ракурсе")
        return "\n".join(out)

    for vp in viewpoints:
        name = vp.get("name", "view")
        tables = vp.get("tables", [])
        safe = name.replace(" ", "_").replace("&", "and").replace("/", "_")
        mmd_path = os.path.join(out_dir, "er_%s.mmd" % safe)
        with open(mmd_path, "w", encoding="utf-8") as f:
            f.write(_mermaid(name, tables))
        print("mermaid ER:", mmd_path)

    con.close()
    return True


# ═══════════════════════════════════════════════════════════════════════════════
# 🔴 V225 E3: ЦЕЛЕВОЙ ДОБОР ПРЕВЬЮ В `media` — ПиШЕМ ТОЛЬКО media, другие таблицы
# НЕ трогаем. Читалка — plm_scanner.read_file, извлечение — plm_scanner.extract_media
# (логика НЕ дублируется). Фактический `file_ext` (plm_scanner.path_parts:1469):
# БЕЗ точки — 'prt'/'asm'/'drw' ⇒ запрос по фактическим значениям.
# ═══════════════════════════════════════════════════════════════════════════════
def backfill_media(db_path=None, batch=200):
    """Добрать отсутствующие превью в таблицу `media` (snapshots .prt/.asm/.drw).
    Возвращает счётчики: found/extracted/written/no_file/errors (+ error_list)."""
    import hashlib
    import plm_scanner

    p = _arg_db(db_path)
    counters = {"found": 0, "extracted": 0, "written": 0, "no_file": 0, "errors": 0}
    error_list = []
    if not p or not os.path.isfile(p):
        counters["errors"] = 1
        error_list.append("боевая база не найдена")
        counters["error_list"] = error_list
        return counters
    con = connect_safe(p)
    sql = ("INSERT OR IGNORE INTO media(path,model,preview_fmt,preview_blob,size,sha,ts) "
           "VALUES (?,?,?,?,?,?,?)")
    try:
        rows = con.execute(
            "SELECT path, model FROM snapshots "
            "WHERE file_ext IN ('prt', 'asm', 'drw') "
            "AND path NOT IN (SELECT path FROM media)"
        ).fetchall()
        counters["found"] = len(rows)
        pend = []
        for path, model in rows:
            if not path or not os.path.isfile(path):
                counters["no_file"] += 1
                continue
            try:
                raw = plm_scanner.read_file(path)
                if raw is None:
                    counters["errors"] += 1
                    error_list.append("read_file: %s" % path)
                    continue
                for rec in plm_scanner.extract_media(raw, None):
                    bts = rec.get("bytes") or b""
                    if not bts:
                        continue
                    counters["extracted"] += 1
                    pend.append((path, model, rec.get("fmt"), bts, len(bts),
                                 hashlib.sha256(bts).hexdigest(),
                                 time.strftime("%Y-%m-%dT%H:%M:%S")))
            except Exception as exc:                      # noqa: BLE001 — НЕ молча
                counters["errors"] += 1
                error_list.append("%s: %s" % (path, exc))
            if len(pend) >= batch:
                try:
                    counters["written"] += con.executemany(sql, pend).rowcount
                    con.commit()
                except sqlite3.Error as exc:              # noqa: BLE001 — НЕ молча
                    counters["errors"] += 1
                    error_list.append("sqlite flush: %s" % exc)
                pend = []
        if pend:
            try:
                counters["written"] += con.executemany(sql, pend).rowcount
                con.commit()
            except sqlite3.Error as exc:              # noqa: BLE001 — НЕ молча
                counters["errors"] += 1
                error_list.append("sqlite flush: %s" % exc)
    finally:
        con.close()
    counters["error_list"] = error_list
    return counters


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "stats"
    arg = sys.argv[2] if len(sys.argv) > 2 else None
    if cmd == "stats":
        stats()
    elif cmd in ("check", "check-full"):
        full = (cmd == "check-full") or ("--full" in sys.argv)
        use_cache = "--no-cache" not in sys.argv
        res = _run_check(full=full, use_cache=use_cache)
        if "--json" in sys.argv:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            _print_check(res)
        sys.exit(check_exit_code(res))
    elif cmd == "schema":
        schema()
    elif cmd == "migrate":
        # migrate [--db ПУТЬ]
        _db = None
        if "--db" in sys.argv:
            i = sys.argv.index("--db")
            if i + 1 < len(sys.argv):
                _db = sys.argv[i + 1]
        migrate(_db)
    elif cmd == "validate":
        v = validate(arg)
        print("OK" if v["ok"] else "ОШИБКИ", v["stats"])
        for e in v["errors"]:
            print("  ОШИБКА:", e)
        for w in v["warnings"]:
            print("  предупреждение:", w)
    elif cmd == "publish":
        publish(arg)
    elif cmd == "indexes":
        ensure_indexes(arg if (arg and not arg.startswith("--")) else None)
    elif cmd == "ensure-indexes":
        ensure_indexes(arg if (arg and not arg.startswith("--")) else None)
    elif cmd == "reindex":
        reindex(arg if (arg and not arg.startswith("--")) else None)
    elif cmd == "vacuum":
        vacuum()
    elif cmd == "backup":
        backup()
    elif cmd == "schema-snapshot":
        schema_snapshot(arg if (arg and not arg.startswith("--")) else None)
    elif cmd == "export-docs":
        export_schema_docs()
    elif cmd == "doctor":
        cmd_doctor()
    elif cmd == "selftest":
        sys.exit(0 if cmd_selftest() else 1)
    elif cmd == "repair":
        repair(dry_run=("--apply" not in sys.argv))
    elif cmd == "compact":
        compact_unknown_fields(dry_run=("--apply" not in sys.argv))
    elif cmd == "normalize":
        normalize_case(dry_run=("--apply" not in sys.argv))
    elif cmd == "backfill-media":
        r = backfill_media(arg if (arg and not arg.startswith("--")) else None)
        print("найдено: %d · извлечено: %d · записано: %d · файлов нет: %d · ошибки: %d"
              % (r["found"], r["extracted"], r["written"], r["no_file"], r["errors"]))
        for e in r["error_list"][:20]:
            print("  ОШИБКА:", e)
    else:
        print(__doc__)
