# -*- coding: utf-8 -*-
"""plm_settings.py — вынесено из plm_reader.py распилом (см. СПЕКА_РАСПИЛА_PLM_READER.md)."""
import os
import sys
import json
import re
import datetime

_HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("PLM_DATA_DIR") or os.path.join(_HERE, "db")
SETTINGS_FILE = os.environ.get("PLM_SETTINGS") or os.path.join(_HERE, "settings", "settings.json")
SETTINGS_DIR = os.path.dirname(SETTINGS_FILE)

for _d in (DATA_DIR, SETTINGS_DIR):
    try:
        os.makedirs(_d, exist_ok=True)
    except OSError:
        pass

def log_line(msg, level="INFO"):
    """V242/Этап 5: уровень по факту вызова — ACTION (что реально сделали), INFO (нейтрально),
    ERROR (отказ). Читалку журнала не переписываем: уровень уходит в plm_dbview.log_line
    и оттуда — структурной строкой в подслой `db`."""
    try:
        from plm_dbview import log_line as _real_log_line
        _real_log_line(f"[plm_settings] {msg}", level)
    except (ImportError, ModuleNotFoundError):
        print(f"[plm_settings] {msg}")

CURRENT_SETTINGS_VERSION = 5   # увеличивать при КАЖДОМ структурном изменении настроек (см. _settings_migrations)
DEFAULT_SETTINGS = {
    # З1 (спека 2.0, ЧАСТЬ V, п.5): пороги сканера — ЕДИНЫЙ дом здесь, в коде не магические числа.
    "max_size_mb": 8,      # порог размера файла, МБ (было в коде 8, в этом доме 24 — свели к 8)
    "scan_limit": 120,     # предел времени скана, секунд (было default=120 в коде)
    # З1 (спека 2.0, ЧАСТЬ V, п.5): недостающие ключи — значения по V132-страховке (тип text → "").
    "update_target": "",   # боевой узел обновления (пусто = этот каталог; plm_updater.target_dir)
    "lock_stale_sec": 180, # протухание замка скана, секунд (было LOCK_STALE_SEC в коде)
    "recurse": True,
    "latest_only": True,
    "depth": 0,
    "purge_keep": 2,
    # З4 (спека 2.0, ЧАСТЬ VI): пороги ротации — маркер Z4-POROG
    "backup_keep": 3,   # бэкапы базы в db\backup (engine._rotate_backups)
    "keep": 5,          # настройки в settings\backup_settings (plm_settings)
    "update_keep": 3,   # бэкапы обновления (engine._rotate_update_backups)
    "purge_backup_dir": "",  # V99: куда класть старые версии Purge (пусто = <папка>\_purge_backup\ГГГГММДД)
    "auto_refresh": True,
    "full": False,
    # V216: СКАН — «сверять содержимое при совпадении даты и размера». По умолчанию выкл.
    # (быстро). При вкл. сканер считает SHA-256 файла и сверяет с сохранённым в `meta`
    # (`sha:<путь>`): ловит правки, не изменившие размер/время (копия с сохранением меток).
    "scan_verify_hash": False,
    # 🔴 Спека 2.0 (ЧАСТЬ V, п.1) / З2: гейт писателя `writer_gate`. `ro=False` в
    # `engine.connect()` разрешён только контуру публикации (`_publish`) или песочнице
    # (`PLM_SANDBOX=1`). Умолчание True = гейт включён; `false` — осознанное выключение владельцем.
    "writer_gate": True,
    # V239: РАСПИСАНИЕ скана (фоновый тикер plm_http, проверка раз в минуту; дом state —
    # plm_scheduler data\plm_schedule.json). Дни недели ISO: 1=пн … 7=вс.
    "schedule_enabled": False,
    "schedule_time": "02:00",
    "schedule_days": [1, 2, 3, 4, 5],
    "schedule_scan_mode": "normal",       # normal = инкрементальный скан; full = полный
    "schedule_recalc_indexes": True,      # после скана: analog_index + FTS
    "schedule_quiet_hours": False,        # защита часов: в рабочее время не запускать
    "schedule_work_hours": "09:00-18:00",
    "columns": ["Файл", "Обозначение", "Наименование", "Материал", "Объём, мм³",
                "Роль", "Родитель", "Ревизия", "Записей", "Версий", "Дата",
                "Создан", "Изменён", "Пользователь", "Версия Creo"],
    "param_designation": ["ОБОЗНАЧЕНИЕ", "OBOZNACHENIE", "DESIGNATION", "DESIGNATOR", "PART_NUMBER"],
    "param_name": ["НАИМЕНОВАНИЕ", "NAME", "PART_NAME", "DESCRIPTION", "TITLE"],
    "param_material": ["PTC_MASTER_MATERIAL", "MATERIAL", "МАТЕРИАЛ"],
    # V131: ВЫВОД ПАРАМЕТРОВ (владелец: «были настройки вывода параметров в строку + под каждый
    # столб, и склейка»). Живут в ОБЩЕМ реестре настроек — один источник для окна и HTML.
    "param_layout": "col",     # "row" = в одну строку через разделитель; "col" = таблицей (под столб)
    "param_glue": " · ",       # разделитель для варианта "row"
    "param_max": 0,            # 0 = показывать ВСЕ параметры
    "param_pick": [],          # пусто = все; иначе показываем только перечисленные имена
    "folders": [],          # полный список папок сканирования (первые две = поля «Папка1»/«Папка2»)
    "exclude": [],          # папки-исключения: НЕ читать вовсе
    # Слово владельца 17.12.2026: политика разрешённых корней скана — ЕДИНЫЙ дом. Чтение Z: — только с разрешения владельца · запись — только в локальную базу · UNC запрещён.
    "allowed_roots": ["D:", "Z:"],
    "db_dir": "",           # рабочая папка БАЗЫ (пусто = рядом, db\); можно увести на другой диск
    "db_mirror": [],        # папки-ЗЕРКАЛА базы: после каждого скана копия уезжает и туда
    "allow_network_db": False,  # V259: планировщику разрешены Z:-корни и запись в сетевую базу узла (гейт engine PLM_ALLOW_NETWORK_DB)
    # 07.10.2026: ПАПКИ шаблонов Creo — их модели служебные (не в связях).
    # 🔴 28.10.2026 (решение владельца): ЗАМЕНЕНО настройкой `config_pro`. Причина: `config.pro`
    # УЖЕ содержит и папку шаблонов (`start_model_dir`), и файлы шаблонов (`template_*`),
    # и библиотеку (`pro_library_dir`), и форматы/каталог/UDF. Держать «ШАБЛОНЫ» отдельно —
    # дублирование (владелец: «они уже будут лишними»). Ключ оставлен для совместимости:
    # если задан `config_pro` — он ГЛАВНЫЙ; `template_folders` читается, только если `config_pro` пуст.
    "template_folders": [],
    # 🔴 28.10.2026: ПУТЬ К `config.pro` Creo — ЕДИНЫЙ источник служебных папок.
    # Из него берём: `start_model_dir` + 9 опций `template_*` (шаблоны ⇒ родителями быть не могут),
    # `pro_library_dir` (библиотека стандартных изделий — это НАСТОЯЩИЕ модели!), `pro_format_dir`,
    # `pro_catalog_dir`, `pro_group_dir`, `pro_mf_*_dir`. Живой файл: `Z:\PTC\CREO-START\START-STD\config.pro`
    # (UTF-8 BOM, CRLF, 385 строк, 243 опции — замер 28.10.2026).
    "config_pro": "",
    "service_models": [],   # 07.10.2026: явный список служебных стволов (если папка не намекает)
    "mirror_keep": 3,       # 07.10.2026: сколько свежих баз держать в КАЖДОМ зеркале
    "mirror_full_only": True,  # 07.10.2026: зеркалить только после ПОЛНОГО скана (не на каждый)
    "show_limit": 50000,    # сколько строк показывать за раз (крутилка на главной панели)
    "history_columns": ["Файл", "Путь", "Тип", "Ревизия", "Дата",
                        "Пользователь", "Компьютер", "Версия Creo", "Что изменено"],
    # --- V100: PDM-Консоль (HTML-граф). ПРАВИЛО ДОМА: ничего не зашивать в код — всё здесь.
    "graph_depth": 3,          # на сколько уровней строить граф (вниз/вверх от выбранного)
    "graph_nodes_max": 120,    # предел узлов на графе (защита от «хаба» на 1000 детей)
    "graph_children_max": 25,  # сколько связей брать у одного узла
    "graph_list_max": 800,     # сколько строк списка показывать
    "graph_links_max": 120,    # сколько связей показывать в карточке
    "graph_card_h": 230,       # высота верхнего окна (КАРТОЧКА), px
    "graph_thumb": 40,         # размер миниатюры в списке, px
    "graph_media": True,       # собирать превью (SHA-256 дедупликация)
    # ЧТО ПОКАЗЫВАТЬ: "auto" — по типу файла (.prt/.asm картинка, .drw чертёж);
    #                 "pict" — всегда картинку модели (JPEG); "draw" — всегда чертёж (BMP);
    #                 "none" — без изображений
    "graph_image_mode": "auto",
    # V104: 12000 → 60000. На боевой базе 21 868 моделей СО СВЯЗЯМИ: при 12000 ~10 000 связанных
    # моделей вообще не попадали в страницу (владелец не находил их). Ленивые порции держат скорость.
    "graph_page_nodes": 60000,    # сколько узлов кладём в страницу (лениво, порциями)
    # V107: 25000 → 0 (без предела). Потолок оставлял 22 000 файлов БЕЗ картинок, хотя превью
    # в файлах есть (владелец: «вместо картинки 0»). Кэш инкрементальный — повторный прогон
    # дочитывает недостающее, уже собранное не перечитывает.
    "graph_media_limit": 0,       # предел числа собираемых превью за прогон (0 = без предела)
    "graph_scan_budget": 120,     # бюджет времени на чтение файлов, сек (сеть Z: — медленная)
    # V226: БД-РАБОТНИК ПРЕВЬЮ (plm_db_worker): после скана/обновления тихо догоняет старое.
    "db_worker_auto": True,       # авто-добор превью в BLOB `media` (A1+A2 порцией+B уборка)
    "db_worker_batch": 300,       # сколько CAD-файлов читать за ОДИН тик A2 (порция)
    "db_worker_urn": "",          # урна старых превью; пусто = <папка_базы>/urn_legacy_previews
    # 🔴🔴 V142 (30.10.2026, владелец: «нужен способ обновлять после скана и связи, и графсвязи»):
    # ПОСЛЕ ПУБЛИКАЦИИ СКАНА автоматически обновляем производные (отдельные ноги конвейера):
    #   post_scan_build_links — достройка обратных связей (`plm_build_links`) → links/derived
    #   post_scan_build_graph — граф-построитель (`plm_graph_build`) → graph_nodes/graph_edges/graph_metrics
    "post_scan_build_links": True,
    "post_scan_build_graph": True,
    # 🔴 V154 ШАГ C: `mentions` (имя упомянуто в байтах детали/чертежа) — 44 871 строка = 39%
    # базы, в граф НЕ идёт. TRUE — писать (как было), FALSE — не писать (база легче на 40%).
    "write_mentions": True,
    "graph_open_browser": True,  # открывать страницу в браузере после сборки
    # V103 (24.10.2026) ЛЕНИВАЯ ЗАГРУЗКА:
    "lazy_first_chunk": 1500,    # сколько строк списка показать СРАЗУ (остальное — в фоне)
    "graph_chunk_nodes": 1200,   # сколько узлов в одной порции данных для HTML-страницы
    # V111: КАК РАСКЛАДЫВАТЬ СВЯЗИ В КАРТОЧКЕ (запрос владельца: «сохрани горизонтальный строй,
    # хочется и вертикальный»):
    #   "row" — ВАРИАНТ 1: Состав / Куда входит / История — ТРИ КОЛОНКИ В РЯД (горизонтально);
    #   "col" — ВАРИАНТ 2: те же блоки ДРУГ ПОД ДРУГОМ (вертикально), удобно на узком экране.
    "graph_card_layout": "row",
    # V112: КАК РАСКЛАДЫВАТЬ САМ ГРАФ (запрос владельца: «не нашёл настройку, чтобы граф/связи
    # строились не в горизонталь, а в вертикаль»). Речь об ОТОБРАЖЕНИИ:
    #   "row" — уровни идут СЛЕВА НАПРАВО (горизонтальный строй, текущий вид);
    #   "col" — уровни идут СВЕРХУ ВНИЗ (вертикальный строй), узлы уровня — в ряд.
    "graph_graph_layout": "row",
    # V120 (26.10.2026) ГРАБЛЯ (владелец: «библиотечные файлы не выдаёт HTML страница»):
    # фильтр страницы требовал «есть связь ИЛИ превью», и модели-ЭТАЛОНЫ библиотеки (на них
    # никто не ссылается — `links` пусто) навсегда выпадали из страницы: 333 из 618.
    # True — показывать «одиночек» из папок библиотек (и модели с превью без связей).
    "graph_show_loose": True,
    # 🔴 V212 («Река»): СТАРТОВЫЕ значения панели «Река» — теперь их читает окно
    # (rv_step/rv_back/rv_top/rv_new). Раньше окно держало свои зашитые (неделя/0/10/выкл)
    # и на настройки не реагировало (находка плана S3).
    "river_step": "неделя",     # авто | день | неделя | месяц
    "river_periods": 0,         # 0 = весь журнал целиком
    "river_top": 10,            # сколько потоков (моделей) сверху
    "river_new": False,         # учитывать kind='new' (волна скана)
    # V242 (Этап 2): журнал по подслоям — глубина хранения и состав подслоев.
    # Пишет plm_logger; чтение — только settings.set_val / python-json (без BOM).
    "log_retention_days": 7,
    "log_layers": ["db", "scanner", "worker", "bridge_api", "bridge_cli",
                   "bridge_http", "ui", "scheduler"],
    # V251: эти ключи были в живом settings.json, но отсутствовали в умолчаниях и в реестре
    # («все параметры должны быть выведены без единого пропуска»).
    "dump_raw_dir": "",
    "dump_raw_limit": 10,
}

# ═══════════════ V107: ЕДИНЫЙ РЕЕСТР НАСТРОЕК (ОДНО место для ВСЕХ) ═══════════════
# Владелец: «все настройки должны быть вместе в одном месте и иметь возможность настраиваться;
# в коде настройки — ошибка». Здесь описан КАЖДЫЙ параметр: ключ, подпись, тип, границы, группа.
# Из этого реестра строятся ОБА интерфейса: окно «⚙ НАСТРОЙКИ…» и панель «НАСТРОЙКИ» в HTML.
# Добавил параметр здесь — он появится и в окне, и в HTML, и в settings.json (см. DEFAULT_SETTINGS).
# type: "int" | "bool" | "text" | "list" | "choice"
SETTINGS_SPEC = [
    # --- группа: СКАН ---
    ("СКАН", "max_size_mb", "макс. размер файла, МБ", "int", 0, 1000),
    ("СКАН", "recurse", "читать подпапки", "bool", None, None),
    ("СКАН", "latest_only", "только последние версии", "bool", None, None),
    ("СКАН", "depth", "глубина подпапок (0 = все)", "int", 0, 50),
    ("СКАН", "full", "перечитать всё (полный скан)", "bool", None, None),
    # V216: опция сверки содержимого (SHA-256) при совпадении даты и размера файла.
    ("СКАН", "scan_verify_hash", "сверять содержимое файлов при совпадении даты и размера", "bool", None, None),
    ("СКАН", "auto_refresh", "автообновление при новой базе", "bool", None, None),
    ("СКАН", "show_limit", "строк в списке за раз", "int", 100, 1000000),
    ("СКАН", "purge_keep", "сколько версий оставлять (Purge)", "int", 0, 100),
    # V265 (фикс P13): пороги сканера в реестре — были только в DEFAULT_SETTINGS, в окне не видно.
    ("СКАН", "scan_limit", "предел времени скана, секунд", "int", 1, 3600),
    ("СКАН", "lock_stale_sec", "протухание замка скана, секунд", "int", 30, 3600),
    # 🔴 V211: перенесено сюда из-за группы «СБОРКА» — иначе заголовок «СКАН» в окне ПОВТОРЯЛСЯ
    # (реестр рендерится по порядку, и возврат к группе «СКАН» печатал второй заголовок).
    ("СКАН", "write_mentions", "писать mentions (упоминания имён, 39% базы)", "bool", None, None),
    # 🔴 28.10.2026: `config.pro` — ЕДИНЫЙ источник служебных папок Creo (замена настройки «ШАБЛОНЫ»).
    # Из него берутся: шаблоны (`start_model_dir`, `template_*`), библиотека (`pro_library_dir`),
    # форматы, каталог, UDF. Пусто = настройка выключена (тогда работает старый список шаблонов).
    # 🔴 Тип `special` — НЕ рисуется общим циклом реестра: у окна есть СВОЁ поле `e_cfgpro`
    # (выбор ФАЙЛА + предупреждение «не найден»). Владелец 28.10.2026 на скрине: «ещё раз
    # спрашивают конфиг.про!!! НАСТРОЙКИ ВСЁ В ОДНОМ МЕСТЕ». Причина была в типе `text`:
    # цикл `gvars` рисовал ВТОРОЕ поле того же ключа, а оба поля писали в один ключ по очереди.
    ("СКАН", "config_pro", "config.pro Creo (папки шаблонов и библиотеки)", "special", None, None),
    # --- группа: ПУТИ (V251, слово владельца: «полный список путей/папок сканирования») ---
    # 🔴 V251: управление списком папок сканирования. Ключ реестра `scan_roots` — АЛИАС хранящегося
    # ключа `folders` (его читают `engine.py`, `plm_scanner.py`, `plm_scheduler.py`, `plm_toolwin.py`),
    # поэтому ПИШЕМ в `folders`, а НАЗЫВАЕМ/показываем `scan_roots` (один дом — один ключ).
    # `effective_value` — фактические корни скана (нормализованные), а не пустая строка.
    ("ПУТИ", "scan_roots", "папки сканирования (корни скана) — пишется в ключ `folders`", "list", None, None),
    ("ПУТИ", "exclude", "папки-исключения (не читать вовсе)", "list", None, None),
    ("ПУТИ", "allowed_roots", "разрешённые корни скана — политика дисков: чтение Z: только с разрешения владельца · запись только в локальную базу · UNC запрещён", "list", None, None),
    ("ПУТИ", "db_mirror", "папки-зеркала базы (копия после каждого скана)", "list", None, None),
    ("ПУТИ", "template_folders", "папки шаблонов Creo (работает, только если `config_pro` пуст)", "list", None, None),
    ("ПУТИ", "service_models", "служебные стволы (модели без связей)", "list", None, None),
    ("ПУТИ", "dump_raw_dir", "папка сырых дампов (пусто = дампы не пишутся)", "text", None, None),
    ("ПУТИ", "dump_raw_limit", "сколько первых файлов дампить (0 = все)", "int", 0, 100),
    # V252: боевой узел для штатного обновления (plm_updater). Пусто = этот каталог.
    ("ПУТИ", "update_target", "боевой узел PLM Reader для штатного обновления (пусто = этот каталог)", "text", None, None),
    ("ПУТИ", "allow_network_db", "планировщику разрешены сетевые корни Z: и запись в сетевую базу узла (гейт engine PLM_ALLOW_NETWORK_DB)", "bool", None, None),
    # --- группа: РАСПИСАНИЕ (V239, планировщик скана) ---
    ("РАСПИСАНИЕ", "schedule_enabled", "расписание скана: включено", "bool", None, None),
    ("РАСПИСАНИЕ", "schedule_time", "расписание скана: время (HH:MM)", "text", None, None),
    ("РАСПИСАНИЕ", "schedule_days", "расписание скана: дни недели (1=пн … 7=вс)", "list", None, None),
    ("РАСПИСАНИЕ", "schedule_scan_mode", "расписание скана: режим (normal = инкрементальный)",
     "choice", ["normal", "full"], None),
    ("РАСПИСАНИЕ", "schedule_recalc_indexes", "расписание: после скана пересчитать analog_index и FTS",
     "bool", None, None),
    ("РАСПИСАНИЕ", "schedule_quiet_hours", "расписание: не запускать в рабочие часы (защита часов)",
     "bool", None, None),
    ("РАСПИСАНИЕ", "schedule_work_hours", "расписание: рабочие часы (HH:MM-HH:MM)", "text", None, None),
    # --- группа: ПОКАЗ ---
    # V113: СТРОЙ — ПЕРВЫМ ДЕЛОМ (владелец не находил настройку: она была В КОНЦЕ списка,
    # а панель прокручивается — «не нашёл переключение горизонтальная связь или вертикальная»).
    # Подписи явные, по-русски: «горизонтально / вертикально».
    ("ПОКАЗ", "graph_graph_layout", "СТРОЙ ГРАФА: горизонтально (слева-направо) / вертикально (сверху-вниз)",
     "choice", ["row", "col"], None),
    ("ПОКАЗ", "graph_card_layout", "СТРОЙ СВЯЗЕЙ: горизонтально (в ряд) / вертикально (друг под другом)",
     "choice", ["row", "col"], None),
    ("ПОКАЗ", "graph_depth", "граф: уровней вглубь/вверх", "int", 1, 12),
    ("ПОКАЗ", "graph_nodes_max", "граф: узлов на экране", "int", 20, 20000),
    ("ПОКАЗ", "graph_children_max", "граф: связей у узла", "int", 1, 1000),
    ("ПОКАЗ", "graph_list_max", "граф: строк в списке", "int", 50, 100000),
    ("ПОКАЗ", "graph_links_max", "граф: связей в карточке", "int", 5, 10000),
    ("ПОКАЗ", "graph_card_h", "граф: высота карточки, px", "int", 80, 2000),
    ("ПОКАЗ", "graph_thumb", "граф: миниатюра, px", "int", 16, 200),
    ("ПОКАЗ", "graph_page_nodes", "HTML: узлов на странице", "int", 100, 200000),
    ("ПОКАЗ", "graph_chunk_nodes", "HTML: узлов в порции (лениво)", "int", 100, 50000),
    ("ПОКАЗ", "lazy_first_chunk", "HTML: строк сразу при старте", "int", 100, 100000),
    ("ПОКАЗ", "graph_open_browser", "HTML: открывать браузер", "bool", None, None),
    # V120: библиотечные модели-эталоны не входят ни в одну сборку — раньше выпадали из страницы.
    ("ПОКАЗ", "graph_show_loose", "HTML: показывать одиночек (библиотека без связей)", "bool",
     None, None),
    # V212 («Река»): стартовые значения панели «Река» — читаются окном при постройке вкладки.
    ("ПОКАЗ", "river_step", "река: шаг бинов (авто/день/неделя/месяц)", "choice",
     ["авто", "день", "неделя", "месяц"], None),
    ("ПОКАЗ", "river_periods", "река: сколько последних периодов (0 = вся история)", "int", 0, 400),
    ("ПОКАЗ", "river_top", "река: сколько потоков (моделей) сверху", "int", 5, 20),
    ("ПОКАЗ", "river_new", "река: учитывать новые (волна скана)", "bool", None, None),
    # --- группа: СБОРКА (V142): что обновлять ПОСЛЕ скана (отдельные ноги конвейера) ---
    ("СБОРКА", "post_scan_build_links", "после скана: достраивать связи (links built)", "bool",
     None, None),
    ("СБОРКА", "post_scan_build_graph", "после скана: строить граф (graph_nodes/edges)", "bool",
     None, None),
    # --- группа: ПРЕВЬЮ ---
    ("ПРЕВЬЮ", "graph_media", "собирать превью (картинка+чертёж)", "bool", None, None),
    ("ПРЕВЬЮ", "graph_image_mode", "что показывать", "choice",
     ["auto", "pict", "draw", "none"], None),
    ("ПРЕВЬЮ", "graph_media_limit", "предел превью за прогон (0 = без предела)", "int", 0, 500000),
    ("ПРЕВЬЮ", "graph_scan_budget", "бюджет чтения превью, сек", "int", 1, 3600),
    # V226: БД-работник превью (plm_db_worker)
    ("ПРЕВЬЮ", "db_worker_auto", "авто: добор превью в БД после скана", "bool", None, None),
    ("ПРЕВЬЮ", "db_worker_batch", "CAD-файлов за один проход добора", "int", 1, 5000),
    ("ПРЕВЬЮ", "db_worker_urn", "урна старых превью (пусто = рядом с базой)", "text", None, None),
    # --- группа: ПАРАМЕТРЫ (V131) ---
    # Владелец: «были же настройки для вывода параметров в строку + под каждый столб. НУ БЫЛО ЖЕ
    # СУКА, + можно было настроить склейку параметров». Эти три настройки ОПИСЫВАЮТ ВЫВОД ПАРАМЕТРОВ
    # на странице (и в окне). Живут в ОДНОМ реестре со остальными — правило дома «все настройки
    # в одном месте»: добавил здесь → появилось и в окне «⚙ НАСТРОЙКИ…», и в HTML-панели.
    #   param_layout — "row": ВСЕ параметры в ОДНУ СТРОКУ через разделитель (компактно);
    #                  "col": каждый параметр ПОД СВОИМ СТОЛБЦОМ (таблица «имя = значение»).
    ("ПАРАМЕТРЫ", "param_layout", "параметры: в строку (через разделитель) / под столб (таблицей)",
     "choice", ["row", "col"], None),
    #   param_glue — разделитель для варианта "в строку" (по умолчанию " · ").
    ("ПАРАМЕТРЫ", "param_glue", "параметры: разделитель в строке", "text", None, None),
    #   param_max — сколько параметров показывать (0 = все). У генериков бывает 1400+ значений.
    ("ПАРАМЕТРЫ", "param_max", "параметры: показывать не больше (0 = все)", "int", 0, 100000),
    #   param_pick — КАКИЕ параметры показывать (список имён через запятую; пусто = все).
    #   Владелец: «хранить все параметры, а в отчётах выдумывать меньше» — показываем все,
    #   а этот список только ОГРАНИЧИВАЕТ показ, когда нужно (напр. `d1, d2, NAME_1`).
    ("ПАРАМЕТРЫ", "param_pick", "параметры: показывать только эти (пусто = все)", "list", None, None),
    ("ПАРАМЕТРЫ", "param_designation", "параметры: имена обозначения по приоритету", "list", None, None),
    ("ПАРАМЕТРЫ", "param_name", "параметры: имена наименования по приоритету", "list", None, None),
    ("ПАРАМЕТРЫ", "param_material", "параметры: имена материала по приоритету", "list", None, None),
    # --- группа: СТОЛБЦЫ (V251) — были в `DEFAULT_SETTINGS`, но в реестр не попадали (пропуск) ---
    ("СТОЛБЦЫ", "columns", "колонки основного списка", "list", None, None),
    ("СТОЛБЦЫ", "history_columns", "колонки журнала истории", "list", None, None),
    # --- группа: БАЗА ---
    # db_dir ПУСТО → АВТОПОИСК (порядок из `engine._db_search_dirs`):
    #   1) <корень склада>\plm_reader\db  (боевая, если существует)
    #   2) <папка инструмента>\db         (D:\AI\tools\agent\plm_reader\db)
    # Задай путь ЯВНО — тогда автопоиска нет (предсказуемо и переносимо).
    # 🔴 V211: `db_dir`/`purge_backup_dir` уже рисуются СПЕЦ-секциями окна («ГДЕ ЖИВЁТ БАЗА», «PURGE») —
    # тип `special` убирает ДУБЛЬ в общем списке (как `config_pro`). Значения пишет окно явно.
    ("БАЗА", "db_dir", "папка базы (пусто = автопоиск: склад → папка инструмента)", "special", None, None),
    ("БАЗА", "purge_backup_dir", "куда класть бэкап Purge", "special", None, None),
    # 🔴 30.10.2026 (слово владельца): «бэкап (окно 3 шт) — это ИЗ НАСТРОЕК должно быть!!!»
    # Раньше было константой в коде (`BACKUP_KEEP = ... or 3`) — теперь настройка.
    ("БАЗА", "backup_keep", "бэкапов базы держать в db\\backup", "int", 1, 50),
    # 🔴 V211: дублируют спец-секцию «Зеркала базы» — убираем из общего списка через `special`.
    ("БАЗА", "mirror_keep", "свежих баз в зеркале", "special", None, None),
    ("БАЗА", "mirror_full_only", "зеркалить только после полного скана", "special", None, None),
    # V265 (фикс P13): пороги ротации и гейт писателя в реестре — были только в DEFAULT_SETTINGS.
    ("БАЗА", "keep", "настроек держать в settings\\backup_settings", "int", 1, 50),
    ("БАЗА", "update_keep", "снимков кода держать в settings\\backup_update", "int", 1, 50),
    ("БАЗА", "writer_gate", "гейт писателя: запись в базу — только контуру публикации или песочнице", "bool", None, None),
    # V242 (Этап 2, владелец 15.12.2026): группа ЛОГ — сквозной журнал по подслоям (plm_logger).
    ("ЛОГ", "log_retention_days", "журнал: сколько дней хранить (7 по умолчанию)", "int", 1, 365),
    ("ЛОГ", "log_layers", "журнал: подслои — db, scanner, worker, bridge_api, bridge_cli, bridge_http, ui, scheduler",
     "list", None, None),
]


def settings_spec_json():
    """Реестр настроек для HTML-панели «НАСТРОЙКИ» (одно место — два интерфейса)."""
    # 🔴 V211: `special`-настройки (config_pro/db_dir/purge/mirror) рисуются СПЕЦ-секциями окна —
    # в HTML-панель их НЕ отдаём (иначе там появятся дубли/нерелевантные поля).
    return [{"group": g, "key": k, "label": lab, "type": t, "lo": lo, "hi": hi}
            for (g, k, lab, t, lo, hi) in SETTINGS_SPEC if t != "special"]


def norm_path(s):
    """Привести вставленный путь к рабочему виду: убрать кавычки/пробелы по краям,
    заменить прямые слэши, отбросить хвостовой слэш; если вставлен файл — взять его папку."""
    s = (s or "").strip().strip('"').strip("'").strip("«»").strip()
    s = s.replace("/", "\\")
    while len(s) > 3 and s.endswith("\\"):
        s = s[:-1]
    if s and os.path.isfile(s):
        s = os.path.dirname(s)
    return s

KEY_ALIAS = {"scan_roots": "folders"}   # V251: реестр `scan_roots` пишет хранящий ключ `folders`
PATH_KEYS = {"scan_roots", "exclude", "allowed_roots", "db_mirror", "template_folders",
             "service_models", "dump_raw_dir", "db_worker_urn"}


def scan_roots_of(settings):
    """V251: фактические папки сканирования (`scan_roots` → `folders`), нормализованные, без дублей."""
    out = []
    for p in ((settings or {}).get("scan_roots") or (settings or {}).get("folders") or []):
        p = norm_path(str(p)) if str(p or "").strip() else ""
        if p and p not in out:
            out.append(p)
    return out


def scan_roots_actual(settings=None, limit=20):
    """V251: фактические корни сканирования — папки настроек + что реально лежит в путях базы
    (`snapshots.path` — файл-путь скана) и в таблице `folders` (дерево просмотренных папок).
    Только ЧТЕНИЕ через `plm_queries` (схему читает Database), с коротким кэшем — счётчик по диску,
    не «глазами». Z: не трогает: пути только показываются, шар не обходится."""
    roots = scan_roots_of(settings if isinstance(settings, dict) else load_settings_file())
    try:
        import plm_queries as q
        return q.scan_roots_stats(roots, limit)
    except Exception as e:
        return {"ok": False, "roots": roots, "error": str(e)}



def _effective_value(key, cur):
    """V250/V251: фактический вычисленный путь для special-полей, где в JSON хранится ""
    (автоопределение). Z: не трогаем: локальная ветка автопоиска — папка инструмента.
    Явный путь владельца всегда главнее. V251: для PATH-списков — нормализованный фактический
    список (то, что реально читает сканер), а не сырые строки из файла."""
    raw = cur.get(KEY_ALIAS.get(key, key), "")
    if not isinstance(raw, (str, list)):
        return raw                     # int/bool — фактическое значение как есть (V251)
    if key == "scan_roots":
        return ", ".join(scan_roots_of(cur))
    if key in PATH_KEYS and isinstance(raw, list):
        return ", ".join(norm_path(str(x)) for x in raw if str(x or "").strip())
    v = norm_path(str(raw or ""))
    if v:
        return v
    if key == "db_dir":
        return DATA_DIR
    if key == "purge_backup_dir":
        return os.path.join(DATA_DIR, "_purge_backup")
    if key == "config_pro":
        return "не задан — папки Creo из config.pro не берутся"
    return v

def apply_db_paths(settings, eng):
    """Применить настройки базы ДО первого обращения к ней: рабочая папка + пути зеркал.

    Возвращает (рабочая папка, список зеркал).

    ГЛАВНАЯ ГРАБЛЯ 27.10.2026 («ни так, ни с галочкой не читает»): `db_dir` БЫЛ ПУСТ → рабочая
    папка = папка ИНСТРУМЕНТА (`D:\\...\\plm_reader\\db`, 63 МБ от 24.10), а `active_db()` читала
    БОЕВУЮ базу РЯДОМ СО СКЛАДОМ (`Z:\\...\\plm_reader\\db`, 188 МБ от 27.10). Скан публиковался
    в ОДНУ папку, читали из ДРУГОЙ → «скан не читает». Теперь при пустом `db_dir` рабочая папка
    берётся РЯДОМ СО СКЛАДОМ (папка с самой свежей базой), и только если базы у склада нет —
    рядом с инструментом. Явный `db_dir` владельца всегда главнее."""
    db_dir = (settings.get("db_dir") or "").strip()
    if not db_dir:
        # пусто → ищем НАСТОЯЩУЮ папку базы рядом со складом (там, где лежат файлы баз)
        try:
            wh = eng.warehouse_db_dir()          # <корень>\plm_reader\db — папка рядом со складом
        except Exception:                        # noqa: BLE001
            wh = ""
        if wh and os.path.isdir(wh):
            db_dir = wh
            log_line("база: db_dir пуст → беру папку склада %s" % wh)
    mir = settings.get("db_mirror") or []
    if not isinstance(mir, list):
        mir = []
    mir = [norm_path(x) for x in mir if isinstance(x, str) and x.strip()]
    if db_dir:
        # рабочая папка уводится на другой диск: и база, и кэш, и бэкапы, и замок
        new_dir = os.path.abspath(db_dir)
        old_dir = globals().get("DATA_DIR")
        globals()["DATA_DIR"] = new_dir
        globals()["CACHE_FILE"] = os.path.join(new_dir, "scan_cache.json")
        globals()["DB_FILE"] = os.path.join(new_dir, "plm_reader.db")
        try:
            eng.set_base_dir(new_dir)
        except Exception as e:
            log_line("база: не удалось увести базу в %s (%s)" % (new_dir, e), "ERROR")
        # база на новом месте есть? если нет — переносим туда свежайшую (КОПИЯ, не перемещение)
        if old_dir and os.path.normcase(old_dir) != os.path.normcase(new_dir):
            try:
                have = [f for f in os.listdir(new_dir) if f.endswith(".db")] if os.path.isdir(new_dir) else []
                if not have:
                    import shutil as _sh
                    src = None
                    if os.path.isdir(old_dir):
                        ver = sorted(f for f in os.listdir(old_dir)
                                     if re.match(r"^plm_reader_\d{8}_\d{6}\.db$", f))
                        if ver:
                            src = os.path.join(old_dir, ver[-1])
                        elif os.path.isfile(os.path.join(old_dir, "plm_reader.db")):
                            src = os.path.join(old_dir, "plm_reader.db")
                    if src:
                        os.makedirs(new_dir, exist_ok=True)
                        _sh.copy2(src, os.path.join(new_dir, os.path.basename(src)))
                        log_line("база: перенесена копией на %s (%s)" % (new_dir, os.path.basename(src)), "ACTION")
                    else:
                        log_line("база: в %s пусто — наполнится после скана" % new_dir)
                else:
                    log_line("база: в %s уже есть файлы — оставляем как есть" % new_dir)
            except Exception as e:
                log_line("база: перенос на %s не удался (%s) — наполнится после скана" % (new_dir, e))
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
    except Exception:
        pass
    return DATA_DIR, mir
def _settings_migrations():
    """Цепочка миграций: {версия_назначения: функция(данные) -> данные}.
    Добавляй сюда шаг при КАЖДОМ структурном изменении (переименование/смена типа/смысла)."""
    def v1_to_v2(d):
        # v1: отдельные folder/folder2 -> v2: единый список folders
        if not d.get("folders"):
            legacy = []
            if d.get("folder"):
                legacy.append(d["folder"])
            if d.get("folder2") and d["folder2"] not in legacy:
                legacy.append(d["folder2"])
            if legacy:
                d["folders"] = legacy
        d.pop("folder", None)
        d.pop("folder2", None)
        return d
    def v2_to_v3(d):
        # v2 -> v3: путь рабочей папки базы (db_dir) и список зеркал (db_mirror).
        # Чужие/битые значения не роняют окно: приводим к строкам, мусор выбрасываем.
        d["db_dir"] = (d.get("db_dir") or "").strip() if isinstance(d.get("db_dir"), str) else ""
        raw = d.get("db_mirror")
        if isinstance(raw, str):
            raw = [x.strip() for x in raw.split(";")] if ";" in raw else [raw]
        if not isinstance(raw, list):
            raw = []
        out, seen = [], set()
        for p in raw:
            if isinstance(p, str) and p.strip():
                v = norm_path(p.strip())
                if v.lower() not in seen:
                    seen.add(v.lower())
                    out.append(v)
        d["db_mirror"] = out
        return d

    def v3_to_v4(d):
        # v3 -> v4 (V239): расписание скана. Мягкая нормализация: дни — целые 1..7,
        # время и часы — строки HH:MM, флаги — bool; чужой тип не роняет окно.
        for k in ("schedule_time", "schedule_work_hours"):
            v = d.get(k)
            d[k] = v.strip() if isinstance(v, str) and v.strip() else DEFAULT_SETTINGS[k]
        d["schedule_enabled"] = bool(d.get("schedule_enabled", DEFAULT_SETTINGS["schedule_enabled"]))
        d["schedule_recalc_indexes"] = bool(d.get("schedule_recalc_indexes",
                                                   DEFAULT_SETTINGS["schedule_recalc_indexes"]))
        d["schedule_quiet_hours"] = bool(d.get("schedule_quiet_hours", DEFAULT_SETTINGS["schedule_quiet_hours"]))
        raw = d.get("schedule_days")
        days = []
        if isinstance(raw, str):
            for tok in raw.split(","):
                tok = tok.strip()
                if "-" in tok:
                    a, _, b = tok.partition("-")
                    if a.isdigit() and b.isdigit():
                        days.extend(range(int(a), int(b) + 1))
                elif tok.isdigit():
                    days.append(int(tok))
        elif isinstance(raw, list):
            days = [int(float(x)) for x in raw if str(x).strip().isdigit()]
        days = sorted({x for x in days if 1 <= x <= 7})
        d["schedule_days"] = days or list(DEFAULT_SETTINGS["schedule_days"])
        if d.get("schedule_scan_mode") not in ("normal", "full"):
            d["schedule_scan_mode"] = DEFAULT_SETTINGS["schedule_scan_mode"]
        return d

    def v4_to_v5(d):
        # v4 -> v5 (V265, фикс ревью P13): ключи ротации и гейт писателя вынесены в реестр.
        # Мягкий шаг: ничего не переименовываем — только нормализуем типы к DEFAULT_SETTINGS.
        for k in ("keep", "update_keep", "scan_limit", "lock_stale_sec"):
            v = d.get(k, DEFAULT_SETTINGS[k])
            try:
                d[k] = int(float(v))
            except (TypeError, ValueError):
                d[k] = int(DEFAULT_SETTINGS[k])
        d["writer_gate"] = bool(d.get("writer_gate", DEFAULT_SETTINGS["writer_gate"]))
        return d

    return {2: v1_to_v2, 3: v2_to_v3, 4: v3_to_v4, 5: v4_to_v5}
def _validate_settings(out):
    """Мягкая проверка типов: что не число — умолчание + строка в лог (битый файл не роняет окно).

    V116 ГЛАВНАЯ ГРАБЛЯ: проверялись только 4 ключа, а настройки графа — НЕТ. На шаре в файле
    лежало `"graph_media_limit": "25000"` (СТРОКА, старый формат) → `int("25000")` = 25000 →
    включался ЖЁСТКИЙ ПОТОЛОК 25 000 превью (хотя в коде стоит 0 = без предела), и 8 494 файла
    оставались без картинок. Теперь нормализация идёт ПО ВСЕМУ РЕЕСТРУ `SETTINGS_SPEC`:
    строка «25000» → число 25000, «true» → True, и т.д.
    """
    def _num(key, caster):
        # V225: умолчание — из DEFAULT_SETTINGS, зашитых дублей в вызовах больше нет.
        fallback = DEFAULT_SETTINGS.get(key)
        if fallback is None:
            log_line("settings: «%s» нет в DEFAULT_SETTINGS — честный пропуск без умолчания" % key, "ERROR")
            return
        try:
            out[key] = caster(out.get(key, fallback))
        except Exception:
            out[key] = fallback
            log_line("settings: ключ «%s» не число — беру умолчание из DEFAULT_SETTINGS" % key, "ERROR")
    _num("max_size_mb", float)
    _num("show_limit", int)
    _num("depth", int)
    _num("purge_keep", int)

    # V141: `config_pro` — ЕДИНСТВЕННОЕ место хранения пути к config.pro.
    # Тип `special` = поле рисуется ОТДЕЛЬНО (кнопка «Обзор…»), в общий цикл рисования и записи
    # НЕ входит. Иначе в окне два поля одного ключа и путь затирается пустотой (баг A).
    # Нормализация ниже тип `special` не трогает — значение переживает перезагрузку строкой.
    try:
        _have_cp = any((len(it) > 1 and it[1] == "config_pro") for it in SETTINGS_SPEC)
    except Exception:
        _have_cp = True
    if not _have_cp:
        try:
            SETTINGS_SPEC.append(("Настройки Creo", "config_pro", "config.pro",
                                  "special", "", ""))
        except Exception:
            pass

    # V116: нормализуем ВСЕ параметры по единому реестру (тип из SETTINGS_SPEC).
    try:
        spec = SETTINGS_SPEC
    except NameError:
        spec = []
    for item in spec:
        try:
            key, typ = item[1], item[3]
        except Exception:
            continue
        if key in ("db_dir", "purge_backup_dir") or typ in ("text", "list"):
            continue
        val = out.get(key)
        if typ == "int":
            try:
                out[key] = int(float(str(val).replace(",", ".")))
            except Exception:
                out[key] = DEFAULT_SETTINGS.get(key, 0)
                log_line("settings: «%s» не число (%r) — умолчание" % (key, val), "ERROR")
        elif typ == "bool":
            if isinstance(val, str):
                out[key] = val.strip().lower() in ("1", "true", "да", "yes", "on")
            else:
                out[key] = bool(val)
        elif typ == "choice":
            allowed = item[4] if len(item) > 4 and isinstance(item[4], list) else None
            if allowed and str(val) not in allowed:
                out[key] = DEFAULT_SETTINGS.get(key, allowed[0])
                log_line("settings: «%s»=%r не из списка — умолчание" % (key, val), "ERROR")
            else:
                out[key] = str(val)

    # V116: ЛЕЧИМ УСТАРЕВШИЙ ПОТОЛОК ПРЕВЬЮ. В файлах осталось `graph_media_limit=25000`
    # (умолчание до V107) — оно МОЛЧА возвращает жёсткий потолок, и «хвост» базы остаётся без
    # картинок: на шаре так остались 8 494 модели БЕЗ превью, хотя превью в файлах ЕСТЬ.
    # Теперь это значение переводится в 0 = без предела (как и задумано в V107).
    try:
        if int(out.get("graph_media_limit") or 0) == 25000:
            out["graph_media_limit"] = 0
            log_line("settings: graph_media_limit 25000 (устаревший потолок) → 0 (без предела)")
    except Exception:
        pass
    return out
def _rotate_settings_backups(keep=None):
    """Оставить последние `keep` файлов в settings\\backup_settings; старые удалить.
    V265 (фикс P13): `keep` читается из настроек (не магическое 5); без рекурсии — прямое чтение файла."""
    if keep is None:
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                keep = int(json.load(f).get("keep", DEFAULT_SETTINGS["keep"]))
        except Exception as e:
            log_line("settings: keep не прочитан (%s) — беру умолчание %d"
                     % (e, DEFAULT_SETTINGS["keep"]), "ERROR")
            keep = int(DEFAULT_SETTINGS["keep"])
    try:
        bak_dir = os.path.join(SETTINGS_DIR, "backup_settings")
        if not os.path.isdir(bak_dir):
            return 0
        files = sorted(f for f in os.listdir(bak_dir) if f.endswith(".json"))
        removed = 0
        for old in files[:max(0, len(files) - keep)]:
            try:
                os.remove(os.path.join(bak_dir, old))
                removed += 1
            except Exception:
                pass
        return removed
    except Exception:
        return 0
def _archive_old_settings(src):
    """Старый файл настроек убираем в settings\\backup_settings\\ (не плодим файлы в корне)."""
    try:
        import shutil
        bak_dir = os.path.join(SETTINGS_DIR, "backup_settings")
        os.makedirs(bak_dir, exist_ok=True)
        where = "root" if os.path.dirname(os.path.abspath(src)) == os.path.dirname(os.path.abspath(__file__)) else "db"
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = os.path.join(bak_dir, "settings_from_%s_%s.json" % (where, stamp))
        shutil.move(src, dst)          # ПЕРЕНОС, а не копия
        _rotate_settings_backups()     # окно последних 5 (не копим бесконечно)
        log_line("settings: старый файл убран в %s" % dst, "ACTION")
        return dst
    except Exception as e:
        log_line("settings: не удалось убрать старый файл (%s): %s" % (src, e), "ERROR")
        return ""
def load_settings_file(path=None):
    r"""Настройки окна (файл в settings\). Битый файл не роняет окно — берём умолчания.
    Ищет по старшинству: settings\settings.json -> db\settings.json -> settings.json рядом;
    прогоняет цепочку миграций; старый файл убирает в settings\backup_settings\."""
    path = path or SETTINGS_FILE
    src, is_old = "", False
    candidates = [path]
    if path == SETTINGS_FILE:
        candidates.append(os.path.join(DATA_DIR, "settings.json"))
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json"))
    for c in candidates:
        if os.path.isfile(c):
            src = c
            is_old = (os.path.abspath(c) != os.path.abspath(SETTINGS_FILE))
            break
    out = dict(DEFAULT_SETTINGS)
    try:
        if src:
            with open(src, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                out.update(data)
    except Exception as e:
        log_line("settings: чтение не удалось (%s) — работаю на умолчаниях" % e, "ERROR")

    # V132: АВТОПОДХВАТ НОВЫХ НАСТРОЕК (владелец: «настройки должны подхватываться у каждого
    # свои автоматом, если вдруг что-то новое добавляется»). Механизм:
    #   1) база — `DEFAULT_SETTINGS` (умолчания); файл владельца их ПЕРЕКРЫВАЕТ — свои значения
    #      у каждого и сохраняются сами;
    #   2) СТРАХОВКА: если ключ ЕСТЬ в реестре (`SETTINGS_SPEC`), а в `DEFAULT_SETTINGS` его
    #      забыли — подставляем разумное значение по типу, чтобы настройка РАБОТАЛА, а не падала.
    #      Так «забыл добавить умолчание» больше не выключает функцию молча.
    try:
        _spec = SETTINGS_SPEC
    except NameError:
        _spec = []
    for _g, _k, _lab, _t, _lo, _hi in _spec:
        if _k in out:
            continue
        if _t == "bool":
            out[_k] = False
        elif _t == "int":
            out[_k] = int(_lo) if isinstance(_lo, (int, float)) else 0
        elif _t == "choice":
            out[_k] = (_lo[0] if isinstance(_lo, list) and _lo else "")
        elif _t == "list":
            out[_k] = []
        else:
            out[_k] = ""
            log_line("settings: ключ «%s» не имел умолчания — подставлено %r" % (_k, out[_k]), "ERROR")

    # Миграция структуры: от версии файла к текущей — СКВОЗНАЯ цепочка v1→v2→…→CURRENT.
    try:
        v = int(out.get("settings_version", 1))
    except Exception:
        v = 1
    if v < 1:
        v = 1
    migs = _settings_migrations()
    applied = []
    if v > CURRENT_SETTINGS_VERSION:
        # Файл новее кода (напр. v50/v100): НЕ откатываем значения и не притворяемся старыми.
        log_line("settings: файл новее кода (v%d > v%d) — миграции пропущены, значения сохранены"
                 % (v, CURRENT_SETTINGS_VERSION))
    else:
        while v < CURRENT_SETTINGS_VERSION:
            nv = v + 1
            step = migs.get(nv)
            if step is not None:
                try:
                    res = step(out)
                    if isinstance(res, dict):
                        out = res
                        applied.append(nv)
                    else:
                        log_line("settings: миграция v%d вернула не словарь — шаг пропущен" % nv, "ERROR")
                except Exception as e:
                    # Битый/чужой файл не роняет окно: шаг не удался — идём дальше на текущих значениях.
                    log_line("settings: миграция v%d не удалась (%s) — продолжаю" % (nv, e), "ERROR")
            v = nv
        out["settings_version"] = CURRENT_SETTINGS_VERSION
    if applied:
        log_line("settings: цепочка миграций применена: %s" % applied, "ACTION")
    out = _validate_settings(out)

    # Перенос/подчистка старого места — ТОЛЬКО для штатного пути. Явный `path`
    # (тест/перенос) не должен молча писать в боевой settings.json.
    if os.path.abspath(path) == os.path.abspath(SETTINGS_FILE):
        if is_old and src:
            save_settings_file(out)
        for c in candidates:
            if os.path.isfile(c) and os.path.abspath(c) != os.path.abspath(SETTINGS_FILE):
                _archive_old_settings(c)
    return out
def save_settings_file(settings, path=None):
    """Запись настроек: сначала во временный файл, потом замена (файл не бьётся при сбое).
    Ошибка пишется в лог, а не глотается молча."""
    path = path or SETTINGS_FILE
    tmp = path + ".tmp"
    try:
        out = dict(settings)
        out.pop("folder", None)      # единый источник — folders
        out.pop("folder2", None)
        out["settings_version"] = CURRENT_SETTINGS_VERSION
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        return True
    except Exception as e:
        log_line("settings: НЕ СОХРАНЕНО (%s): %s" % (path, e), "ERROR")
        try:
            if os.path.isfile(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return False


# ── V233: механизмы создание/перенос/дополнение настроек (значения — только локально) ──
_LIST_KEYS = ("folders", "exclude", "allowed_roots", "db_mirror", "service_models", "template_folders")


def ensure_settings_file(path=None):
    """Создать файл настроек из DEFAULT_SETTINGS, если его нет; вернуть настройки."""
    path = path or SETTINGS_FILE
    if not os.path.isfile(path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        save_settings_file(dict(DEFAULT_SETTINGS), path)
        log_line("settings: создан файл по умолчанию: %s" % path, "ACTION")
    return load_settings_file(path)


def spec_entry(key):
    """Строка реестра по ключу (или None)."""
    for (g, k, lab, t, lo, hi) in SETTINGS_SPEC:
        if k == key:
            return (g, k, lab, t, lo, hi)
    return None


def set_val(key, value, path=None):
    """V242: записать ОДНО значение настройки python-json (без BOM) — единственный
    легальный путь правки настроек скриптом или API. Тип и границы берутся из РЕЕСТРА
    (этого файла), а не из кода вызывающего."""
    key = str(key or "").strip()
    if not key:
        return {"ok": False, "error": "пустой ключ"}
    path = path or SETTINGS_FILE
    cur = ensure_settings_file(path)
    ent = spec_entry(key)
    typ = ent[3] if ent else None
    if typ == "int":
        try:
            value = int(value)
        except (TypeError, ValueError):
            return {"ok": False, "error": "не число для «%s»" % key}
        lo, hi = (ent[4], ent[5]) if ent else (None, None)
        if lo is not None:
            value = max(int(lo), value)
        if hi is not None:
            value = min(int(hi), value)
    elif typ == "bool":
        value = value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes", "on", "да")
    elif typ == "list":
        value = [str(x).strip() for x in (value if isinstance(value, (list, tuple))
                                          else str(value or "").split(",")) if str(x).strip()]
    else:
        value = str(value)
    # З4 (спека 2.0, ЧАСТЬ V, п.3): маркер Z4-SETVAL — бэкап ПЕРЕД записью
    backup = _backup_settings_file(path)
    cur[key] = value
    save_settings_file(cur, path)
    return {"ok": True, "key": key, "value": value, "backup": backup,
            "version": cur.get("settings_version")}


def merge_settings(partial, path=None, augment=True):
    """Перенос/дополнение настроек БЕЗ потери текущих значений.

    dict-ключи перекрываются (кроме settings_version); list-ключи при augment=True
    объединяются без дублей; вложенные dict дополняются. Возвращает только счётчики/имена,
    не сами значения (без утечки путей в отчёт)."""
    path = path or SETTINGS_FILE
    if not isinstance(partial, dict):
        return {"ok": False, "error": "ожидался dict"}
    cur = load_settings_file(path)
    changed = []
    for k, v in partial.items():
        if k == "settings_version":
            continue
        if k in _LIST_KEYS and isinstance(v, list):
            norm = (lambda x: x if k == "template_folders" else norm_path(x))
            if augment:
                base = list(cur.get(k) or [])
                seen = {str(x).strip().lower() for x in base if str(x).strip()}
                for item in v:
                    s = str(item or "").strip()
                    if not s or s.lower() in seen:
                        continue
                    base.append(norm(s))
                    seen.add(s.lower())
                cur[k] = base
            else:
                cur[k] = [norm(s) for s in (str(x or "").strip() for x in v) if s]
            changed.append(k)
        elif augment and isinstance(cur.get(k), dict) and isinstance(v, dict):
            d = dict(cur[k])
            d.update(v)
            cur[k] = d
            changed.append(k)
        else:
            cur[k] = v
            changed.append(k)
    ok = save_settings_file(cur, path)
    return {"ok": bool(ok), "changed": changed, "path": path}


def settings_registry_json(settings=None):
    """V249: ПОЛНЫЙ реестр для вкладки «Настройки» /plm/ — все ключи `SETTINGS_SPEC`
    (включая `special`: пути и спец-поля) с группами, типами, границами, дефолтами
    и текущими значениями из settings.json. `settings_spec_json()` (V211) остаётся
    без special для старого цикла рисования — здесь наоборот, special НУЖНЫ."""
    cur = settings if isinstance(settings, dict) else load_settings_file()
    out = []
    for (g, k, lab, t, lo, hi) in SETTINGS_SPEC:
        default = DEFAULT_SETTINGS.get(k)
        if default is None:
            if t == "bool":
                default = False
            elif t == "int":
                default = int(lo) if isinstance(lo, (int, float)) else 0
            elif t == "choice":
                default = (lo[0] if isinstance(lo, list) and lo else "")
            elif t == "list":
                default = []
            else:
                default = ""
        entry = {"group": g, "key": k, "label": lab, "type": t,
                 "lo": lo, "hi": hi, "default": default,
                 "value": cur.get(KEY_ALIAS.get(k, k), default),
                 "storage_key": KEY_ALIAS.get(k, k)}
        # V250/V251: special-поля и ключи группы ПУТИ отдают фактическое значение
        # (для путей — то, что реально читает сканер; для чисел — само значение).
        if t == "special" or k in PATH_KEYS or g == "ПУТИ":
            entry["effective_value"] = _effective_value(k, cur)
        out.append(entry)
    return {"ok": True, "settings_file": SETTINGS_FILE,
            "settings_version": cur.get("settings_version"), "entries": out}


def _coerce_setting(ent, value):
    """V249: валидация ПО РЕЕСТРУ, вернуть (значение, ошибка). Ошибку НЕ глотаем:
    API обязан отдать 400, а не молча записать умолчание (в отличие от мягкой
    нормализации `_validate_settings` для битых файлов)."""
    g, key, lab, typ, lo, hi = ent
    if typ == "int":
        try:
            v = int(float(str(value).replace(",", "."))) if isinstance(value, str) else int(value)
        except (TypeError, ValueError):
            return None, "не число для «%s»" % key
        if lo is not None:
            v = max(int(lo), v)
        if hi is not None:
            v = min(int(hi), v)
        return v, ""
    if typ == "bool":
        if isinstance(value, bool):
            return value, ""
        return str(value).strip().lower() in ("1", "true", "yes", "on", "да"), ""
    if typ == "choice":
        allowed = lo if isinstance(lo, list) else None
        s = str(value)
        if not allowed or s not in allowed:
            return None, "значение «%s» не из списка для «%s»" % (s, key)
        return s, ""
    if typ == "list":
        items = value if isinstance(value, (list, tuple)) else str(value or "").split(",")
        out = [str(x).strip() for x in items if str(x).strip()]
        # V251: пути нормализуем (`Z:/PTC/Work/` -> `Z:\PTC\Work`), имена параметров — как есть
        if key in PATH_KEYS:
            out = [norm_path(x) for x in out]
        return out, ""
    return str(value if value is not None else ""), ""


def _default_for_key(key):
    ent = spec_entry(key)
    if key in DEFAULT_SETTINGS:
        return DEFAULT_SETTINGS.get(key)
    if not ent:
        return None
    t, lo = ent[3], ent[4]
    if t == "bool":
        return False
    if t == "int":
        return int(lo) if isinstance(lo, (int, float)) else 0
    if t == "choice":
        return (lo[0] if isinstance(lo, list) and lo else "")
    if t == "list":
        return []
    return ""


def _backup_settings_file(path=None, keep=5):
    """V249 + З4 (спека 2.0, ЧАСТЬ V, п.3): бэкап ПЕРЕД записью через API — в профильную
    папку settings\\backup_settings\\ (раньше писал `settings.json.pre_<штамп>` в корень settings).
    Держим последние `keep` (не копим); порядок — по mtime.
    ДОЛГ (не переносим без слова владельца): старые `settings.json.pre_*` в корне settings.
    Маркер Z4-BAKDIR."""
    path = path or SETTINGS_FILE
    if not os.path.isfile(path):
        return ""
    try:
        import shutil
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        base = os.path.dirname(os.path.abspath(path))
        bak_dir = os.path.join(base, "backup_settings")
        os.makedirs(bak_dir, exist_ok=True)
        dst = os.path.join(bak_dir, "settings.json.pre_" + stamp)
        shutil.copy2(path, dst)
        # З4: ротация считает только файлы профильной папки, порядок — по mtime
        files = sorted((f for f in os.listdir(bak_dir)
                        if f.endswith(".json") or f.startswith("settings.json.pre_")),
                       key=lambda f: os.path.getmtime(os.path.join(bak_dir, f)))
        for old in files[:max(0, len(files) - keep)]:
            try:
                os.remove(os.path.join(bak_dir, old))
            except Exception:
                pass
        log_line("settings: бэкап перед записью: %s" % dst, "ACTION")
        return dst
    except Exception as e:
        log_line("settings: бэкап не удался (%s): %s" % (path, e), "ERROR")
        return ""


def update_settings(values=None, reset=None, path=None):
    """V249: пакетная запись для POST /api/plm/settings: валидация по реестру,
    бэкап settings.json.pre_*, `reset` — сброс ключей к дефолту. При ЛЮБОЙ ошибке
    ничего не пишем (400 вызывающему). Только локальный файл; Z: не касаемся."""
    path = path or SETTINGS_FILE
    values = values if isinstance(values, dict) else {}
    reset = [str(x) for x in (reset if isinstance(reset, (list, tuple)) else [])]
    cur = ensure_settings_file(path)
    errors, plan = [], {}
    for key, raw in values.items():
        ent = spec_entry(key)
        if not ent:
            errors.append("ключ «%s» не в реестре" % key)
            continue
        v, err = _coerce_setting(ent, raw)
        if err:
            errors.append(err)
            continue
        plan[key] = v
    for key in reset:
        if not spec_entry(key):
            errors.append("ключ «%s» не в реестре" % key)
            continue
        if key not in plan:
            plan[key] = _default_for_key(key)
    if errors:
        return {"ok": False, "error": "; ".join(errors), "errors": errors}
    if not plan:
        return {"ok": True, "changed": [], "backup": "", "settings": cur,
                "settings_version": cur.get("settings_version")}
    backup = _backup_settings_file(path)
    changes = []
    for key, v in plan.items():
        target = KEY_ALIAS.get(key, key)      # V251: `scan_roots` — алиас хранящего ключа `folders`
        old = cur.get(target)
        if old != v:
            changes.append({"key": key, "storage_key": target, "from": old, "to": v})
        cur[target] = v
    if not save_settings_file(cur, path):
        return {"ok": False, "error": "файл настроек не сохранён", "backup": backup}
    log_line("settings: API: изменено %d, reset %d" % (len(values), len(reset)), "ACTION")
    return {"ok": True, "changed": changes, "backup": backup, "settings": cur,
            "settings_version": cur.get("settings_version")}


def settings_export(path, settings=None):
    """Копия настроек для переноса на другую машину (только значения, без кода)."""
    data = settings if isinstance(settings, dict) else load_settings_file()
    tmp = path + ".tmp"
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        return {"ok": True, "path": path, "keys": len(data)}
    except Exception as e:
        try:
            if os.path.isfile(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return {"ok": False, "error": str(e)}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="PLM settings: ensure/merge/export/import (values only)")
    ap.add_argument("--settings", default=None, help="путь settings.json (по умолчанию штатный)")
    ap.add_argument("--ensure", action="store_true", help="создать файл из умолчаний, если нет")
    ap.add_argument("--show", action="store_true", help="показать версию/ключи (без значений)")
    ap.add_argument("--export", metavar="FILE", help="выгрузить копию настроек")
    ap.add_argument("--merge", metavar="FILE", help="дополнить из FILE без потери текущих")
    ap.add_argument("--import", dest="import_file", metavar="FILE", help="заменить значения из FILE")
    a = ap.parse_args()
    p = a.settings or SETTINGS_FILE
    if a.import_file:
        try:
            with open(a.import_file, encoding="utf-8") as f:
                data = json.load(f)
            r = merge_settings(data, p, augment=False)
        except Exception as e:
            r = {"ok": False, "error": str(e)}
        print(json.dumps(r, ensure_ascii=False))
    elif a.merge:
        try:
            with open(a.merge, encoding="utf-8") as f:
                data = json.load(f)
            r = merge_settings(data, p, augment=True)
        except Exception as e:
            r = {"ok": False, "error": str(e)}
        print(json.dumps(r, ensure_ascii=False))
    elif a.export:
        print(json.dumps(settings_export(a.export), ensure_ascii=False))
    elif a.ensure:
        s = ensure_settings_file(p)
        print(json.dumps({"ok": True, "path": p, "version": s.get("settings_version")},
                         ensure_ascii=False))
    else:
        s = load_settings_file(p)
        print(json.dumps({"ok": True, "path": p, "version": s.get("settings_version"),
                          "keys": len(s), "folders": len(s.get("folders") or [])},
                         ensure_ascii=False))
