# -*- coding: utf-8 -*-
r"""make_version_json.py — собрать version.json (манифест обновления) рядом с инструментом.

Считает SHA256 всех файлов кода и пишет version.json: версия, номер, дата, заметки, файлы.
Запуск:  python make_version_json.py "кратко: что нового"
Файл version.json кладётся в репозиторий рядом с кодом; программа тянет его по raw-URL.
"""
import datetime
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# Что входит в поставку (файлы кода). Всё, чего нет в манифесте, при обновлении уедет в obsolete\.
CODE_FILES = [
    "plm_facade.py",                             # V207: обёртки plm_queries (вынесены из engine.py)
    "PLM_OPERATIONS.md",                         # V203: ОПЕРАЦИОННАЯ ИНСТРУКЦИЯ (как работает, когда перескан нужен)
    "plm_creo_parse.py",                          # V201: парсеры Creo (вынесены из engine.py)
    "plm_schema.py",                             # V199: DDL-схема (вынесена из engine.py)
    "plm_asm_parse.py",                          # V200: парсер состава сборки (вынесен из engine.py)
    "engine.py", "plm_reader.py", "plm_toolwin.py", "plm_history.py", "plm_parse.py", "plm_dbview.py",
    "plm_settings.py", "plm_scan.py", "plm_paths_window.py", "creo_read.py", "README.md", "SHARE_copy.bat",
    "plm_reader.bat", "plm_reader_gui.bat", "make_version_json.py", ".gitignore", "AGENTS.md",
    "plm_graph.py", "plm_graph_page.html",      # V100: PDM-Консоль (HTML-граф)
    # V230: web-first 4-зонный пульт (локальный HTTP 8767) + обязательные корневые файлы
    "plm_http.py", "plm_web_api.py", "tool.json", "smoke_plm_reader.py",
    # V243: кнопка-лаунчер в 1 клик (START_PLM.bat + plm_launcher.py) — часть поставки
    "plm_launcher.py", "START_PLM.bat",
    "__init__.py", "STRATEGY_PLM.md",
    "web_ui/index.html", "web_ui/plm.js", "web_ui/plm.css",
    # V243: фактическая витрина (plm_home.UI_HOME = ui\plm) — без неё манифест не проверяет живой UI
    "ui/plm/index.html", "ui/plm/plm.js", "ui/plm/plm.css",
    # V247: ультра-сжатая 3D-ячейка (int16+zlib-9) + построитель + WebGL-виджет
    "mesh_codec.py", "mesh_builder.py", "ui/plm/widget3d.js",
    # V252: runtime-модулы дома путей и журнала — без них узел не стартует (V242/V243).
    "plm_home.py",
    "plm_logger.py",
    "plm_scheduler.py",
    # V252: ШТАТНОЕ ОБНОВЛЕНИЕ УЗЛА — манифест+sha256, автобэкап, пост-проверка, автооткат.
    "plm_updater.py",
    # V140: модули, вынесенные из сканера и достройка связей (БЕЗ них приезд engine.py
    # ломает инструмент: engine вызывает plm_queries -> ImportError).
    "plm_queries.py",                            # 19 построителей запросов (вынесены из engine)
    "plm_links.py",                              # единый источник связей (внедрён, V144+)
    "plm_build_links.py",                        # ДОСТРОИТЕЛЬ: links(built) по базе
    # V209 (P4): `scanner_plm.py`/`scanner_write.py` УБРАНЫ из поставки — они слиты в
    # `plm_scanner.py` (V160) и в корне отсутствуют. Остаются в REMOVED_FILES: клиенты со старых
    # версий (V180–V208) удалят их при автообновлении (обратная совместимость сохранена).
    "plm_database.py",                           # Database: stats/check/validate/publish/indexes/vacuum/backup
    # V143: ГРАФ-ПОСТРОИТЕЛЬ — полный граф связей всей базы в свои таблицы
    # (`graph_nodes`/`graph_edges`/`graph_metrics`). Показ (HTML/окно) только ЧИТАЕТ их.
    "plm_graph_build.py",
    # V160: ЕДИНЫЙ СКАНЕР (слияние scanner_plm + scanner_write) — см. remove[] ниже.
    "plm_scanner.py",
    # V189: ГРАФИЧЕСКОЕ ОКНО обслуживания/аудита БД (кнопки вместо CLI-команд).
    "plm_db_admin_win.py",
    # V226: БД-РАБОТНИК ПРЕВЬЮ — кэш→BLOB, добор из CAD порциями, безопасная уборка в урну.
    "plm_db_worker.py",
    # V235: ИНДЕКСАТОР СТРУКТУРНЫХ ПОДПИСЕЙ АНАЛОГОВ (Контур 1 читает готовый индекс).
    "analog_index_worker.py",
    # инвариант полноты: все неархивные .py корня обязаны быть в CODE_FILES
    "geo_similarity_worker.py", "features_backfill_worker.py",
    "explode_collect.py",
    # V221: API-СЛОЙ — управление PLM без вспомогательных скриптов (каркас + адаптер).
    # ИИ кладёт JSON в api\in, PLM исполняет своим методом, ответ — в api\out.
    "plm_api.py",
    "plm_api_adapter.py",
    "plm_bridges.py",
    "self_diag.py",
    "README_API_SECTION.md",
    # V160: ДОКУМЕНТЫ ТЕМЫ — ОБЯЗАТЕЛЬНЫ в манифесте! Иначе при обновлении уйдут
    # в obsolete\ (что и случилось в пробе 03.11.2026: STATE/CONCEPT/PLAN уехали).
    "STATE.md",                # живое состояние (читать вторым после закона)
    "CONCEPT_PLM.md",          # свод концепции: что и зачем хранить
    # V196: "PLAN_ONE_SCANNER.md" убран из поставки (файла в дереве нет)
]

# ═══════════════════════════════════════════════════════════════════════════════
# 🔴 УСТАРЕВШИЕ ФАЙЛЫ (следствие обновления): УДАЛЯЮТСЯ при обновлении.
#    Ведётся НАКОПИТЕЛЬНО: файл, ставший ненужным в ЛЮБОЙ версии, живёт здесь
#    навсегда — тогда прыжок «через 20 версий» удалит ВСЁ лишнее сразу.
#    ⚠️ Без путей, только имена. НЕ включать сюда рабочие файлы!
# ═══════════════════════════════════════════════════════════════════════════════
REMOVED_FILES = [
    # V160 (03.11.2026): скан сведён в ОДИН файл `plm_scanner.py` (правило 7 README);
    # `plm_scan.py`/`plm_parse.py` — старый распил окна (оставлены, окно их импортирует).
    "scanner_plm.py",
    "scanner_write.py",
    # V159 и ранее: отладочные пробы в корне (переехали в debug/ или удалены).
    "_probe_scan137.py",
    "_smoke_v87.py",
]


def sha256(path):
    """SHA256 НОРМАЛИЗОВАННОГО содержимого (CRLF->LF) — хеш не зависит от переводов строк."""
    with open(path, "rb") as f:
        data = f.read().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def current_version():
    """Версия и номер из plm_reader.py (APP_VERSION = \"V31\")."""
    try:
        with open(os.path.join(HERE, "plm_reader.py"), encoding="utf-8") as f:
            for line in f:
                m = re.match(r'\s*APP_VERSION\s*=\s*"V(\d+)"', line)
                if m:
                    return "V" + m.group(1), int(m.group(1))
    except Exception:
        pass
    return "V0", 0


def current_schema_version():
    """Версия СХЕМЫ БД из `plm_database.SCHEMA_VERSION` (для миграции при обновлении).

    🔴 V160: раньше манифест НЕ нёс схему — обновление меняло файлы, но НЕ базу.
    Кто обновился через 20 версий, получал новый код на старой схеме → падение.
    """
    try:
        sys.path.insert(0, HERE)
        import plm_database as _DB
        return int(_DB.SCHEMA_VERSION)
    except Exception:
        return 0


def settings_paths_in(names):
    """V233: пользовательские настройки НЕ уходят в GitHub/манифест (settings/, *settings.json)."""
    bad = []
    for n in names:
        s = str(n or "").replace("\\", "/").strip().lower()
        if s == "settings.json" or s.startswith("settings/") or s.endswith("/settings.json"):
            bad.append(n)
    return bad


def sync_tool_json(ver, tool_path=None):
    """Единый источник версии: plm_reader.py APP_VERSION -> tool.json (без ручного рассинхрона).
    tool.json генерируется gen_contracts.py, но поле `version` обязано идти из APP_VERSION."""
    tp = tool_path or os.path.join(HERE, "tool.json")
    if not os.path.isfile(tp):
        return "нет tool.json"
    try:
        with open(tp, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:                                  # noqa: BLE001
        return "tool.json не читается: %s" % e
    if data.get("version") != ver:
        data["version"] = ver
        with open(tp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print("tool.json: версия синхронизирована с APP_VERSION -> %s" % ver)
    return None


def main():
    # 🔴 Закон №7 (Четыре Моста): release-гейт — неполные мосты отменяют сборку манифеста.
    try:
        import importlib.util as _ilu
        _cands = [os.path.join(os.path.dirname(HERE), "AUDIT_PROGRAMM", "check", "bridge_check.py"),
                  os.path.join(os.path.dirname(HERE), "agent", "dev", "bridge_check.py")]
        _bc = next((c for c in _cands if os.path.isfile(c)), None)
        if _bc:
            _bcdir = os.path.dirname(_bc)
            if _bcdir not in sys.path:
                sys.path.insert(0, _bcdir)          # bridge_check импортирует _paths из своей папки
            _spec = _ilu.spec_from_file_location("_bridge_check", _bc)
            _m = _ilu.module_from_spec(_spec)
            _spec.loader.exec_module(_m)
            _m.AGENT = os.path.dirname(HERE)
            _iss = _m.check_program(HERE)
            if _iss:
                print("bridge_check: НЕПОЛНЫЕ МОСТЫ — сборка version.json ОТМЕНЕНА:")
                for _x in _iss:
                    print("  -", _x)
                return 1
            print("bridge_check: все мосты plm_reader на месте")
    except Exception as _e:                       # noqa: BLE001
        print("bridge_check: не выполнен (%s) — продолжаю" % _e)
    ver, num = current_version()
    _tj = sync_tool_json(ver)
    if _tj:
        print("make_version_json: tool.json — %s" % _tj)
    files = {}
    for name in CODE_FILES:
        p = os.path.join(HERE, name)
        if os.path.isfile(p):
            files[name] = sha256(p)
    _bad_settings = settings_paths_in(list(files) + list(REMOVED_FILES))
    if _bad_settings:
        print("make_version_json: ПОЛЬЗОВАТЕЛЬСКИЕ НАСТРОЙКИ В ПОСТАВКЕ ЗАПРЕЩЕНЫ: %s"
              % ", ".join(_bad_settings))
        return 1
    manifest = {
        "version": ver,
        "version_num": num,
        "date": datetime.date.today().strftime("%d.%m.%Y"),
        "notes": (sys.argv[1] if len(sys.argv) > 1 else "").strip(),
        # 🔴 V160: КАКАЯ СХЕМА БД НУЖНА этой версии (обновление вызовет migrate()).
        "schema_version": current_schema_version(),
        # 🔴 V225 (владелец, 09.12.2026): целевой репозиторий релиза — fenics555/plm_reader
        # (вынос из creo-agent 17.12.2026; совпадает с UPDATE_REPO/UPDATE_API в engine.py; пуш релиза — только туда).
        "repo": "fenics555/plm_reader",
        # 🔴 V160: НАКОПИТЕЛЬНЫЙ список устаревших файлов — удаляются при обновлении
        # (любое расширение, а не только .py/.bat/.md).
        "remove": sorted(set(REMOVED_FILES)),
        "files": files,
    }
    out = os.path.join(HERE, "version.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print("version.json: %s (num=%d), schema=%d, remove=%d, files=%d -> %s"
          % (ver, num, manifest["schema_version"], len(manifest["remove"]), len(files), out))


def code_completeness_issues(here=None):
    """Инвариант: каждый неархивный .py в корне HERE учтён в CODE_FILES (иначе уедет в obsolete)."""
    root = here or HERE
    code = set(CODE_FILES)
    bad = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return []
    for fn in names:
        p = os.path.join(root, fn)
        if not (os.path.isfile(p) and fn.lower().endswith(".py")):
            continue
        if fn == "run_all_tests.py" or fn.startswith("test_"):
            continue                                    # тест-раннеры не входят в поставку
        if fn not in code:
            bad.append(fn)
    return bad


def verify(manifest_path=None):
    """V190: САМОПРОВЕРКА манифеста — сверить version.json с файлами на диске.

    Зачем: релиз V189 сломался ровно на этом — манифест пересобрали ДО правки файла,
    и у клиента «SHA-256 несовпадение: ['STATE.md']». Проверка ловит такое сразу.
    Возвращает список расхождений (пусто = всё сходится).
    """
    path = manifest_path or os.path.join(HERE, "version.json")
    if not os.path.isfile(path):
        print("verify: манифеста нет:", path)
        return ["<нет version.json>"]
    with open(path, encoding="utf-8") as f:
        man = json.load(f)
    leak = settings_paths_in(list(man.get("files") or {}))
    if leak:
        print("verify: в манифесте ПОЛЬЗОВАТЕЛЬСКИЕ НАСТРОЙКИ (запрещено): %s" % ", ".join(leak))
        return leak
    bad = []
    for name, h in (man.get("files") or {}).items():
        p = os.path.join(HERE, name)
        if not os.path.isfile(p):
            bad.append(name + " (нет файла)")
        elif sha256(p) != h:
            bad.append(name)
    tj = os.path.join(HERE, "tool.json")
    if os.path.isfile(tj):
        try:
            with open(tj, encoding="utf-8") as f:
                tdata = json.load(f)
            if tdata.get("version") != man.get("version"):
                bad.append("tool.json (версия %s != манифест %s)"
                           % (tdata.get("version"), man.get("version")))
        except Exception as e:                              # noqa: BLE001
            bad.append("tool.json (не читается: %s)" % e)
    for name in code_completeness_issues(HERE):
        bad.append(name + " (не в CODE_FILES)")
    if bad:
        print("verify: РАСХОЖДЕНИЯ (%d): %s" % (len(bad), ", ".join(bad)))
    else:
        print("verify: манифест совпадает с диском (%d файлов)" % len(man.get("files") or {}))
    return bad


if __name__ == "__main__":
    if "--verify" in sys.argv:
        sys.exit(1 if verify() else 0)
    main()
