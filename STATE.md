# STATE — ЖИВОЕ СОСТОЯНИЕ PLM READER (обновлять при КАЖДОМ шаге)

> **Обновлено:** 25.12.2026 10:05 · **V280** — Волна 2 (гигиена): `.pytest_cache/` в `.gitignore` (устранён шум `Permission denied` в `git status`); `USE`-логика не тронута. Манифест пересобран (`.gitignore` входит в хэши).
> · Тесты: `run_all_gates --fast --program plm_reader` EXIT 0; манифест V280 `--verify` — 61 файл.

> **Обновлено:** 25.12.2026 05:00 · **V279** — plm-6 (последний plm-батч Волны 1): `smoke_plm_reader.py:64,216` — бывшие тихие `except Exception` (housekeeping-checkpoint'ы вне вердиктов смоука) → WARN в отчёт смоука, поведение/exit code не изменены.
> · Тесты: `run_all_gates --fast --program plm_reader` EXIT 0 (9/9); ruff дельта −4 плановые (S110/BLE001), F821=0; py_compile 0; EOL 4/4, BOM сохранён; манифест V279. Волна 1 plm закрыта (plm-1…plm-6).

> **Обновлено:** 25.12.2026 04:20 · **V278** — plm-5 prod-CRITICAL: логирование вместо тихих `except` (`plm_scanner.py:208,1830,1869,2200,2213,2317,2377` — агрегаты `gone_del_tables_*` локальны вызову, сводка один раз на `return`; `plm_scheduler.py:89,92` — lock; `plm_toolwin.py:1593,2103,2708,5415`; `plm_web_api.py:618,661,668,689,697,705,1676` — `_nbr_models(..., agg)` + агрегат в `_shared_nbrs`, одна запись на вызов).
> · Причина: сбои дампа сканера, реген-здоровья, таблиц `has_path`/маркеров, удаления «ушедших», локов планировщика, отчётов/томов toolwin, FTS-перестройки и выборок витрины терялись без следа.
> · Тесты: `regen_badge_v248`/`ram_scanner_layers_v265`/`mesh_api_v247`/`scheduler_v259`/`sched_syspath_v264`/`audit_fixes_v220` RC0 (`PLM_SANDBOX=1`, `PLM_SETTINGS` в `D:\AI\tmp`, без `Z:`/GUI); `run_all_gates --fast --program plm_reader` EXIT 0 (9/9); F821=0; манифест V278. Остаток: тест-гэп на агрегат (MINOR, принят).

> **Обновлено:** 25.12.2026 03:30 · **V277** — plm-4 prod-CRITICAL: логирование вместо тихих `except` (`plm_links.py:293,297`; `plm_queries.py:220,421,429,688,724`; `plm_reader.py:507` — журнал файла). `plm_logger.py:69,72,203` — сам журнал: `emit` внутри нельзя (рекурсия) → однократный фолбэк stderr + дом (`_home`, `home_log.emit`), анти-спам счётчиком; docstring приведён к факту. Новый тест `tests/test_logger_fallback_v276.py` (11 проверок, идемпотентен, latch, восстановление `sys.modules`).
> · Причина: сбои локов/записи журнала, чтения связей/запросов и пути последнего файла терялись без следа; под `pythonw` stderr безмолвен — добавлен дом-канал.
> · Тесты: новый тест ×2 подряд RC0; `audit_fixes_v220`/`facade_split`/`where_used_v241`/`audit_compare_v241`/`plm_logger_v242`/`logger_lock_v243`/`import_standalone` RC0; `run_all_gates --fast --program plm_reader` EXIT 0 (9/9); F821=0; манифест V277, `--verify` — после пересборки; все прогоны с `PLM_SANDBOX=1` и `PLM_SETTINGS` в `D:\AI\tmp`; `Z:` не тронута.

> **Обновлено:** 25.12.2026 01:15 · **V276** — plm-3 prod-CRITICAL: логирование вместо тихих `except` (`plm_db_worker.py:84,122,171,232,347`; `plm_dbview.py:54,93,170,337,498` — `log_line` :595 не тронут; `plm_graph.py` 13 мест через ленивый `plm_logger.emit(...,"db",...)`, `_WARNED`-latch; `plm_history.py:91,172,264,339,387`). Агрегаты в циклах (`a1/a2_model_lookup`).
> · Причина: сбои сохранения состояния воркера, сводок/фактов/поиска БД, чтения графа и истории терялись без следа; `print` в `plm_graph` под `pythonw` был безмолвен — заменён на журнал.
> · Тесты: `test_topo_neighbors_v270`/`test_graph_symmetry`/`test_plm_logger_v242`/`test_ui_tabs_v218`/`test_import_standalone` зелёные (`PLM_SANDBOX=1`); `run_all_gates --fast --program plm_reader` EXIT 0 (9/9); F821=0; манифест V276, `--verify` — 61 файл.
> · 🔴 Инцидент (ревьювер): проба перезаписала шару `Z:\...\plm_reader\db\media_cache.json` → `{}` — нарушение READ-ONLY по `Z:`; данные пересобираемые, решение за владельцем.

> **Обновлено:** 25.12.2026 00:40 · **V275** — plm-2b prod-CRITICAL: логирование вместо тихих `except` (`geo_similarity_worker.py:94,120,223`; `plm_api.py:81`; `plm_api_adapter.py:395` — SystemExit только логируется перед повторным `raise`). Анти-спам: `_JOURNAL_ERR_LOGGED` в `plm_api._log`, `_FTS_LAST` (первая ошибка/смена текста, сброс в `run()`) в воркере.
> · Причина: сбой сохранения состояния гео-воркера, инициализации схемы и FTS-поиска, записи журнала API и перехват `SystemExit` терялись без следа.
> · Тесты: `test_geo_similarity_v237`/`test_plm_logger_v242`/`test_workers_d1` зелёные (`PLM_SANDBOX=1`); `run_all_gates --fast --program plm_reader` EXIT 0 (9/9); F821=0; манифест V275, `--verify` — 61 файл; `Z:` не тронута. Долг: `geo_similarity_worker.py` вне `CODE_FILES` манифеста.

> **Обновлено:** 25.12.2026 00:10 · **V274** — plm-2a prod-CRITICAL: логирование вместо тихих `except sqlite3.Error/OSError` в `plm_database.py` (32 места: миграции, `validate`, `_indexes_on`, `_check_duplicate_links`, `ensure_indexes`, `_table_row_count`/`_table_distinct`, `repair`, `compact_unknown_fields`, `_automaint_save`); агрегаты в циклах (`ensure_indexes`, `repair`), `doctor.model_sets` под `try`, `connect.pragma` → INFO.
> · Причина: `except: pass` терял без следа сбои чтения/записи данных, проверок целостности и индексов; guarded-addcol логируется как ERROR (колонки нет — сбой неожиданный).
> · Тесты: `python plm_database.py selftest` → `SELFTEST OK`; `run_all_gates --fast --program plm_reader` EXIT 0 (9/9); ruff F821/F401=0 (фон 37 = baseline); манифест V274, `--verify` — 61 файл; `Z:` не тронута.

> **Обновлено:** 24.12.2026 23:16 · **V273** — plm-1 prod-CRITICAL: логирование вместо тихих `except` (`analog_index_worker.py:92,132`; `engine.py` ×13; `features_backfill_worker.py:72`; сканер `debug/scanner_plm.py:221` — в рабочем файле, вне git/поставки).
> · Причина: `except: pass` терял без следа ошибки сохранения состояния, инициализации схемы, PRAGMA, журнала, записей `meta`/`created`.
> · Тесты: `test_analog_geo_topo_v240`/`test_workers_d1`/`test_v195_names` зелёные (`PLM_SANDBOX=1`); `run_all_gates --fast --program plm_reader` EXIT 0; F821=0; `Z:` не тронута.

> **Обновлено:** 24.12.2026 22:40 · **V272** — `test_settings_ui_v249` больше не хардкодит версию: читает `version.json`; `ui\plm\index.html` согласован с версией (титул/бренд/кэш `?v=V272`). Устаревший тест снят с `gates_baseline.json` (долг закрыт).

> **Обновлено:** 24.12.2026 21:30 · **V271** — гейт импорта: `smoke_plm_reader.py` пункт 9 «Импорт всех .py из манифеста» (`importlib` в песочнице `PLM_SANDBOX=1` + временный `PLM_SETTINGS`, без GUI) — ловит мёртвые статические алиасы класса V269; pre-push (`plm_reader/.git/hooks/pre-push`) выставляет `PLM_SANDBOX=1` перед smoke с явной строкой лога.
> · Причина: F401/F821 не видят присваивание `x = _ENGINE_MOD.missing_attr` — это не импорт и не имя; поймал только импорт модуля.

> **Обновлено:** 24.12.2026 21:20 · **V270** — целостность «ничего не отбрасывать»: счётчики `_del_err` (DELETE в `_mig_2_to_3`, `plm_database.py:375`) и `_parse_err` (`outline_mm` в `plm_scanner.extract_matrices`, `:1108`); `log_line` в `plm_settings.py:626,785` и `plm_http.py:65`; `self._log` на `OSError` в `plm_api.py:219/235/250/256`; единый `plm_graph.topo_neighbors` (`:223`) подключён в `analog_index_worker.py:242` и `geo_similarity_worker.py:165` (дубль `graph_edges→links` снят) + `tests/test_topo_neighbors_v270.py`.
> · Чинён блокер V269: 3 мёртвых статических алиаса в `plm_queries.py` (`service_models`/`published`/`norm_path`) — импорт `plm_queries` восстановлен (`IMPORT OK`).
> · Тесты: 18/18 профильных зелёные + `test_no_grow_normal/full`; `ruff_check` F821=0; шара `Z:` не тронута; `debug\_smoke_v87.py` не запускался.

> **Обновлено:** 23.12.2026 23:15Z · **V267 (нога P25, ноги P24/P25)** — блок «🔄 Обновление программы (раскатка на шару)» во вкладке «Настройки» веб-витрины: `ui/plm/plm.js:1116` (upBlock/upWire) + `ui/plm/plm.css:187`; поле «Папка PLM на шаре (update_target)» сохраняется через `POST /api/plm/settings`, кнопки — `GET /api/plm/update/status` и `POST /api/plm/update/apply` (dialog подтверждения, apply=true), отчёт: статус/версии/файлы/бэкап/схема БД.
> · Тест `tests/test_web_updater_v267.py` — зелёный (песочница `D:\AI\tmp\plm_v267_sandbox`, гейты реестра token/plm); `tool.json` — V267; манифест пересобран после правки STATE.md, `--verify` — exit 0.
> · В git — адресный коммит pathspec (plm_updater.py, plm_web_api.py, plm_nav_api.py, plm.js, plm.css, тест, plm_reader.py, tool.json, version.json, STATE.md), без push; серверы 8765/8767 — адресный рестарт по PID, `/api/plm/update/status` отвечает JSON на бэкенде и через прокси витрины.
> **Обновлено:** 22.12.2026 22:45Z · dir=DEPLOY_246_S3D_AND_RENDER_1X1_RECON (слово владельца). **S3D4 чистым J-Link (без CREOSON):** полная пересборка каталога — лог `D:\AI\tmp\jl_s3d4\log.jsonl` **246 записей: 245 ok / 1 skip** (skip — деталь без `.asm`); состояния по сборкам: `JPEG`/`KATALOG`/`RAZN` с ненулевыми дельтами (пример DF-401-056: 24 инстанса, JPEG 13/13, KATALOG 8/8, RAZN 17/17, 157 122 Б); старые файлы сохранены `*.pre_jlink`. Конвейер: `creo_export.bat inst` (`#STATE/#INST/TF1`) + `vrml` по состояниям + `build_from_live` + `mesh_codec.encode`; версия модели — **максимальная существующая `.asm.N`**.
> · **Деплой:** `POST /api/send_job` → **244 ok / 2 fail** (ChM-401-001/002 — нет карточки `products`), `/api/clear_cache` → `{autoptimize:true, wpsc:true}`, `probe_site`: 646 → `sel=KATALOG, btn_delta=0`; 677/731 → `btn_delta=0, in_product_info=true` (у этих сборок нет состояния `KATALOG` в файле). Отчёт: `D:\AI\tmp\deploy_all\deploy_s3d4_report.json`.
> · **Расхождение 3D↔фото карточки (DF-401-056):** причина — заводской PNG старой ревизии; замер `catalog_params/revision_gap.py`: **150 из 253** моделей новее своих `*-jpeg*.png`, 95 совпадают, 1 без PNG, 3 без `.asm`. Лечение — перерендер PNG из текущей ревизии, 3D не откатывать.
> · **Каталожные параметры:** обязательны `CATALOG_NUMBER`, `КАТАЛОЖНОЕ_НАИМЕНОВАНИЕ*` (RU), `CATALOG_NAME*` (EN); аудит `catalog_params/audit2.py`: 246/253 имеют все три, нет номера у 7 (`DF-401-044`, `P-P-DF-401-001…004`, `MPL-401-003`, `PPL-401-050`).
> · **Правила дома записаны:** `Prog\SKILL_prog_steklosfera33_site.md` §18 (регламент моста/сайта), `Creo\API\SKILL_creo_jlink_raster_render.md` §12 (регламент рендеров), `SKILL_creo_jlink_direct.md` §«Конвейер S3D4 без CREOSON» + RAM/зависания/`zero_deltas`, `SKILL_creo_plmreader.md` §«Правило дома: CREOSON нежелателен».
> · **Ночной аудит моста и помощников (Qwen3.8):** `D:\AI\tmp\night_audit\AUDIT.md` + `findings.json` (24 находки: P1=6, P2=13, P3=5; компиляция Python 15/15, Java 3/3, JS 5/5; BOM нарушен в `plm_web_api.py`; пульт 0.0.0.0:8770 без авторизации).
> · **Рендеры для владельца:** `D:\AI\tmp\review_20261223\<Раздел>\sheet.png` (8 направлений, старые заводские PNG против нового S3D4-рендера), `README.md` + `index.json`.
> · **Токен моста ротирован 23.12.2026:** механизм `D:\AI\tools\agent\site_token_rotate.py` (бэкапы `.bak_*`, push сниппета id 9 старым токеном, конфиг, проверка; журнал без секрета `D:\AI\tmp\log\security\token_rotate.log`). Живая проверка: старый токен → 403 `token`, новый → принят (405 `method` на GET). Регламент — раз в месяц и после любой внешней передачи файлов (скилл сайта §19). **Хранение токена вынесено с диска D:** `000_АВТОМАТИЗАЦИЯ\secrets\bridge_token.txt` (ACL владелец/Администраторы/SYSTEM), в конфиге `token_file`; пульт читает файл на каждый запрос, скрипт ротации пишет туда же (бэкапы `.bak_*`). Pythonw-журнал пульта — `logs\pult_console.log`.
> · **Краевое:** `SetCurrentViewTransform`/`RetrieveView` в J-Link не работают (камера только чертёж/`CurrentViewRotate`); окно Creo принудительно скрыто `hide_guard.py`; пульт V5.4 (`/api/download`, `/api/send_job`), `player_snippet_id=10`.

> **Обновлено:** 22.12.2026 19:55Z · dir=DEPLOY_ALL_S3D_AND_CREO_RENDER (слово владельца). **Массовая сборка `.s3d`:** пакетный прогон по плюс-сериям — 245 позиций в очереди, собрано **246/253** (S3D2 с цветами, 184–104 333 граней, 6–16 с на модель; источник — `CATALOG_NUMBER` → `.asm/.prt` на `Z:\PTC\Work`, Creo скрыто `-g:no_graphics -i:rpc_input` со start-in `Z:\PTC\CREO-START\START-STD`). Не собраны 7: `DF-401-044`, `MPL-401-003`, `PPL-401-003` (нет записи в базе), 4 служебных `p-p-df-401-*` (нет папки раздела). Лог: `D:\AI\tmp\test_s3d\batch\log.jsonl` (377 строк), чистка временных VRML — `D:\AI\tmp\test_s3d\cleanup_report.json`.
> · **Деплой:** `POST /api/push_player` → id=10 `WP_СНИППЕТ_3D_ПЛЕЕР` (34079 B, sha `d137e165…0883`, KATALOG|КАТАЛОГ); `clear_cache` → `{autoptimize:true,wpsc:true}`; `probe_site` 646 → `button_delta_px=0`, `selector_selected=KATALOG`, `viewer_in_product_info=true`. **Масс-отправка 246 `.s3d` не прошла:** мост ищет CPT `products` по шифру, для всех кроме `DF-401-002` — `404 {"error":"product"}` (0 успешных из 246 за 219 с). Нужны карточки товаров — отдельная задача. **Конфиг-баг исправлен:** `player_snippet_id=9`/`player_snippet_file=WP_СНИППЕТ_API_МОСТ.php` → **id=10 + `WP_СНИППЕТ_3D_ПЛЕЕР.php`** (раньше «обновление плеера» перезаливало API-мост).
> · **Пульт V5.4** (`Z:\...\000_АВТОМАТИЗАЦИЯ\catalog_3d_sync.py`): `GET /api/download?code=` (проверено 125143 B + attachment), `POST/GET /api/send_job` (фоновая отправка с прогрессом), UI: карточки статистики, фильтр «Без .s3d», скачивание `.s3d`, авто-обновление 10 с, полоса прогресса; `py_compile` OK, `node --check` извлечённого JS OK.
> · **Модуль рендера** `D:\AI\tools\agent\creo_render` (`CreoRender.java` + `creo_render.bat` + `render_post.py`): GUI-Creo скрыто `-i:rpc_input`; TIFF @600 DPI (1.5667″ = 940 px; Create(W,H) — дюймы); фон окна — градиент `(0,92,154)→(0,17,49)`, ключинг по цвету кромки строки; пилот `DF-401-002`: RGBA 940×940, поля 50/50/50/50, объект 840×494 (собранный), 840×735 при `Z 90°` (разнесённый, золото 8.62 % vs эталон 7.99 %). Канон камеры (эталон 808×840 вертикальный) — открыт. Артефакты: `D:\AI\tmp\render_pilot\`.
> · Скиллы обновлены: `Creo\API\SKILL_creo_jlink_raster_render.md` §9, `Creo\INFRA\SKILL_creo_creostart_fleet.md` (графический скрытый сеанс), `Prog\SKILL_prog_steklosfera33_site.md` §16. Манифест `make_version_json` пересобран, `--verify` — см. ниже.
> · ЗАМЕР окна исправлен ранее: `key_rule.model_limits` + `noga.py`/`loop_watch` (`limit=1048576`, `limit_src=model:deepseek-v4.1`). ПАУЗА — жду слова владельца.

> **Обновлено:** 22.12.2026 12:35Z · закрытие (слово владельца): штатный перезапуск Агента — адресно снят PID 30076, поднят `ctl.py up --hidden` (PID 32760, `pythonw` без окон, `agent.pid` совпадает). Живое: `GET http://127.0.0.1:8765/api/plm/tops?limit=1&offset=1` → 200 (total=4599, shown=1); `POST /login` (Администратор) → `GET /api/plm/schedule` → 200, `ok=True` (6 задач), файл `Z:\...\data\plm_schedule.json` — без `No module named 'plm_scheduler'`. Регресс: `tests/test_sched_syspath_v264.py` — 7/7 зелёный; правило «дом в sys.path перед импортом проекта-хозяина» — `Creo\PLM\SKILL_creo_plmreader.md` §6.11. Гейт `home_log --gate --since 12:26Z --program plm_reader` — errors=0, exit 0. Узел `Z:` обновлён штатно: прямой POST на узел дал 500 (грабля само-POST `WinError 32`, STATE V260) → прогон CLI `plm_updater.py --apply --target Z:\PTC\CREO-START\plm_reader`: applied 5, post-check OK, бэкап `settings\backup_update\20261222_153017`, `GET /api/plm/system/update/status` — target=V264; на узле `ui/plm/plm.js:313` — «Показать ещё». В git: pathspec (`tests/test_sched_syspath_v264.py`, `STATE.md`, `version.json`) → `0c92d9c` + push; `repo` — `768303f` (§6.11) + push. ПАУЗА — жду слова владельца.

> **Обновлено:** 22.12.2026 12:15Z · **UI-only (без подъёма APP_VERSION)** — «Топ-сборки» `ui/plm/plm.js`: кнопка «Показать ещё» у счётчика (`S.topsOff`, пагинация `offset` + 60; `plm_web_api.tops` уже читает `offset`, `plm_web_api.py:322`/`_filters_from_qs` строка 1209). Живой прогон через прокси 8765: `GET /api/plm/tops?limit=60&offset=60` → total=4599, shown=60; `node --check` чист. Планировщик: `agent/plm_nav_api.py` — хелпер `_sched()` (добавляет `PLM_DIR` в `sys.path` перед `import plm_scheduler`), 4 ручки `/api/plm/schedule*` идут через него; было `No module named 'plm_scheduler'`. Рево/подтверждение: без `PLM_DIR` в пути — `ImportError`, через `_sched()` — импорт OK, `list_schedule()` — dict, 4 записи. В память живого Агента входит только после перезапуска (ждёт слова владельца). В git: pathspec (`ui/plm/plm.js`, `STATE.md`) + push.

> **Обновлено:** 22.12.2026 10:20Z · **V264** — состояние `KATALOG` по умолчанию при разнесении (без учёта регистра, иначе первое в списке) — `ui/plm/widget3d.js:224`; то же в `Просмотр_3D.html:354` и `WP_СНИППЕТ_3D_ПЛЕЕР.php:318` (Z:, вне git). Кнопка `3D-модель` остаётся в flex-строке `.product-action-btns`, окно плеера вынесено отдельным полноширинным блоком в `.product-info` под `.product-actions` (рамка + «✕ Закрыть», `data-act="close"`), кнопки `PDF`/`Запросить стоимость`/`3D-модель` не сдвигаются.
> · штатная разведка закреплена законом №1 в `Prog\SKILL_prog_steklosfera33_site.md`: `catalog_3d_sync.py --probe-site [--post-id 646]` (headless Chrome CDP 1440×900) + `?steklo3d_api=inspect_wp` (мост id=9), отчёты `Z:\...\000_АВТОМАТИЗАЦИЯ\logs\probe_*.json`; пульт `POST /api/probe_site`. Приёмка post=646: `button_delta_px=0` (до/после клика), `selector_selected=KATALOG`, `viewer_in_product_info=true`, `menu_gapY=0`/`gapX=0`, `reviews_slick=false` (на живой выдаче Slick отсутствует — статичный flex `justify-content:center`, 134px тема). Замер до/после — строго после `scrollIntoView` (иначе дельта от прокрутки — 656 px).
> · push: id=11 `170dcebd…` (CSS-фикс очищен от `#header`/`.menu`/ширины `.reviews-item`, оставлен мягкий `overflow-wrap:break-word` на `.text`), id=9 `b4b54ec3…` (маршрут `inspect_wp`), id=10 `9888b4ed…` (вынос плеера); `POST /api/clear_cache` ok; пульт перезапущен и проверен через `POST /api/probe_site`.
> · чеклист §7: `node --check` widget3d.js чист; `py_compile` plm_reader.py OK; тесты `test_v195_names`, `test_links_channels` — зелёные; `make_version_json` + `--verify`. В git: pathspec (`plm_reader.py`, `tool.json`, `version.json`, `STATE.md`, `ui/plm/widget3d.js`) + push; скиллы `repo` — отдельным коммитом.

> **Обновлено:** 21.12.2026 10:30Z · **V263** — убрано резиновое вытягивание модели при вращении (слово владельца, dir=FIX_3D_ROTATION_STRETCH_AND_SYNC): `aspect` делит экранную СТРОКУ матрицы — позиции 0,4,8 (mat4) / 0,3,6 (mat3), а не столбец модельной оси X; было `sxM` на `R[0],R[3],R[6]` в первых позициях literal ⇒ при повороте модель растягивалась вдоль своих осей. Исправлено во всех 3 вьюверах: `Z:\...\000_АВТОМАТИЗАЦИЯ\Просмотр_3D.html:424–426`, `WP_СНИППЕТ_3D_ПЛЕЕР.php:392–394`, `ui/plm/widget3d.js:311–313` (бэкап `D:\AI\tmp\backup\z_viewers_21.12.2026\`).
> · замер headless Chrome (CDP :9334, canvas 940×760, aspect 1.23684, цилиндр r=0.10, камера 0° и 60°): габарит диаметра постоянен и равен идеалу изотропной проекции — html/php 75.995 / 75.994 px (идеал 76.000), widget3d 31.918 / 31.918 px (его `sc`=0.42); прежняя группировка по столбцам: 85.985 → 88.178 px и 36.114 → 37.035 px (+2.55%). Фактический WebGL-рендер (`readPixels`) подтверждает: 76.888 / 76.756 и 32.351 / 31.832 px. Скриншотов не создавалось. Скрипт `PROBA\probe_aspect_rot.js`, выход `log\urn\kilo\fix3d_rotation_stretch\aspect_rot_check.txt`.
> · чеклист §7: `node --check` — widget3d.js чист, извлечённый JS из html/php чист (`PROBA\check_html_php_v263.py`); `py_compile` plm_reader.py OK; тесты: новый `tests/test_aspect_rows_v263.py` — 8/8 зелёный, `test_tf7_affine_v262`, `test_mesh_api_v247`, `test_mesh_builder_v247`, `test_mesh_codec_v247`, `test_mesh_creo_v247`, `test_v195_names`, `test_links_channels` — зелёные. Скиллы по правилу №9: `Prog\SKILL_prog_3d_viewer_edges.md` §15 + `CORE\SKILL_core_edit_gotchas.md` §0.
> · на диске: V263 (plm_reader.py, ui/plm/widget3d.js, tests/test_aspect_rows_v263.py, STATE.md); viewer-файлы на `Z:` изменены напрямую (вне git, шара не отслеживается). В git: pathspec (`plm_reader.py`, `tool.json`, `version.json`, `STATE.md`, `ui/plm/widget3d.js`, `tests/test_aspect_rows_v263.py`) — `c2ff86c`, push; скиллы `repo` — отдельным коммитом.
> · узел `Z:` — V263 (слово владельца): слушатель 8767 остановлен адресно (PID 26100); штатный `POST /api/plm/system/update` `apply=true` с `D:` → `Z:` → applied 4, post-check OK, бэкап `settings\backup_update\20261221_133714`; D-нога (`plm_http.py --nobrowser`, PID 19532) остановлена, узел перезапущен (`Z:\...\plm_reader.py`, PID 23408) — `GET /api/plm/system/update/status`: source=`Z:`, target_version=V263, changed=0; `GET /plm/` — 200; на узле `ui/plm/widget3d.js:312` — группировка по строкам. Правки `Просмотр_3D.html` / `WP_СНИППЕТ_3D_ПЛЕЕР.php` на `Z:` — вне git.

> **Обновлено:** 21.12.2026 09:35Z · **V262** — точные мировые трансформы S3D4 и старт-камера (слово владельца, dir=PLM_S3D_EXACT_TRANSFORMS): `mesh_builder._tf7_delta` = полное аффинное (`T_d = O_state − R_d·O_base`; раньше `O_state − O_base`, верно только при `R_d = I` → при повороте деталь уезжала вбок от своей оси), `_vrml_tf7` без `rotation` → единичный поворот, `instances` — только VRML-базис (без подмешивания J-Link); в `ui/plm/widget3d.js`, `Просмотр_3D.html`, `WP_СНИППЕТ_3D_ПЛЕЕР.php` перевод содержит плечо `R(t)·C − C` (вершины нормализованы вокруг центра bbox), старт-камера = `conj(qLookAt(ET_F, ET_UP))` — `qFromM3` читает базис камеры как row-major, а `qMat`/GL применяет его транспонированным, без сопряжения ось Z уходит в 45° вместо вертикали.
> · приёмка данных: VRML по 3 состояниям с живой сессии Creo (`23-1017GRI`, J-Link, без CREOSON) — `base`/`JPEG`/`KATALOG`; переводы VRML-state ↔ `ComponentPath.GetTransform(true)` совпали по всем 20 членам в обоих состояниях (`log\urn\kilo\fix3d_exact\cross.py`, bad=0); дельта на реальной вершине child-VRML — worst 7.5e-6 мм (`verify.py`). Пересобран `DF-401-002.s3d` (бэкап `DF-401-002.s3d.pre_rebuild`): inst=20, states JPEG=12/KATALOG=7, face_inst=13162.
> · скриншоты игрока (headless Chrome + CDP, `log\urn\kilo\fix3d_exact\shots\`): `shot_start0.png` — изо, ось Z вертикально; `shot_jpeg100.png`, `shot_katalog100.png` — красное кольцо `df-stp2-sh-02` идёт строго по оси цилиндра, без уезда вбок.
> · чеклист §7: `py_compile` OK, тесты `test_tf7_affine_v262.py` (новый, 6/6), `test_mesh_api_v247`, `test_mesh_builder_v247`, `test_mesh_codec_v247`, `test_mesh_creo_v247`, `test_v195_names`, `test_links_channels` — зелёные; `node --check` — чист; `make_version_json --verify` — 61 файлов совпадает, `tool.json` синхронизирован. В git: pathspec (`mesh_builder.py`, `plm_reader.py`, `tool.json`, `version.json`, `STATE.md`, `tests/test_tf7_affine_v262.py`, `ui/plm/widget3d.js`) + push — `b33d070`, `c294d59`. Правки viewer-файлов и `.s3d` на `Z:` — вне git (шара не отслеживается).
> · узел `Z:` — V262 (слово владельца): слушатель 8767 остановлен адресно (PID 24368 = `Z:\...\plm_reader.py`; D-нога `plm_http.py --nobrowser` PID 25568/26656 — мешала бинду, остановлена адресно, `ctl.py --watch` при следующем запуске увидит живой экземпляр и спокойно завершится по V260); штатный `POST /api/plm/system/update` `apply=true` с `D:` → `Z:` → applied 5, post-check OK, бэкап `settings\backup_update\20261221_131024`; узел перезапущен (`Z:\...\plm_reader.py`, PID 26100) — `GET /api/plm/system/update/status`: source=`Z:`, target_version=V262, changed=0; `GET /plm/` — 200. Скиллы по правилу №9: `Prog\SKILL_prog_3d_viewer_edges.md` §14 + `CORE\SKILL_core_edit_gotchas.md` §0 → `c19c840` (repo, push). ПАУЗА — жду слова владельца.


> **Обновлено:** 21.12.2026 08:05Z · **V261** — фикс экрана «Нужен вход в Агент» на `:8767` (слово владельца, dir=PLM_STANDALONE_GATE_FIX): `ui/plm/plm.js` — зеркало `web_ui`: вход без токена разрешён на STANDALONE (`!TK && !STANDALONE`), ссылка «Перейти ко входу» через `pultLink()` ведёт на пульт правильного порта `:8765` (было `href="/"` → корень-404); `web_ui/plm.js` — то же. `node --check` чист, смоук OK (после пересборки манифеста), тест V260 зелёный.
> · доставка на узел `Z:` (слово владельца, минуя self-POST): адресно остановлен слушатель PID 12684 (`Z:...\plm_reader.py`), сервер поднят с `D:` с `PLM_UPDATE_TARGET=Z:\PTC\CREO-START\plm_reader`, `POST /api/plm/system/update` `apply=true` → applied 6, post-check OK, бэкап `settings\backup_update\20261221_105811`; `D:`-сервер остановлен, узел штатно перезапущен его `plm_reader.bat`.
> · приёмка живого узла: `GET /plm/` — 200; отдаваемый `plm.js` содержит `STANDALONE`/`pultLink` (заглушка не срабатывает на `:8767`, ссылка → `:8765`); `update/status` — V261; `GET /api/plm/tops` без токена — 200 ⇒ окна «Нужен вход» на STANDALONE нет. В git: pathspec (`plm_reader.py`, `tool.json`, `version.json`, `ui/plm/plm.js`, `web_ui/plm.js`, `STATE.md`) + push. ПАУЗА — жду слова владельца.

> **Обновлено:** 21.12.2026 07:30Z · **V260** — регрессия повторного старта по ярлыку при занятом порту 8767: `serve()` молча завершался (10048), браузер не открывался. Фикс (слово владельца, dir=PLM_BUSY_PORT_BROWSER_FIX): `busy` = `10048/10013` (эксклюзив даёт и WSAEACCES 10013), плюс пробит `GET /api/plm/process/status` — если порт держит живой экземпляр, `serve()` открывает вкладку `http://127.0.0.1:8767/plm/` и спокойно завершается. Тест `tests/test_port_busy_browser_v260.py` — зелёный; чеклист §7: `test_v195_names.py` — ВСЁ ОК, `test_links_channels.py` — ОК; `py_compile` — OK. Находка WSAEINVAL (10022) после `SO_EXCLUSIVEADDRUSE` записана в `crash/SKILL_crash_plm_network_db_schema_v7.md` п.5 (правило №9). Манифест: V260, `--verify` — 61 файлов совпадает, `tool.json` синхронизирован.
> · в git: pathspec + push — `f72dff8` (plm_reader), `a3758fc` (repo, crash-скилл п.5).
> · повторный запуск (проверка поведения): живой слушатель 8767 — узел PID 12684 (`Z:\...\plm_reader.py`, `/status` — 200); повторный старт исправленного кода на `D:` → строка «порт занят живым экземпляром (8767) — открыта вкладка живого экземпляра» и exit 0 (урна `log\urn\cline\v260_rerun_probe.txt`) — ярлык не умирает молча.
> · узел: остался на V259. Self-POST `/api/plm/system/update`: `changed=[]`, `source=target=Z:`; `copy2 version.json` (сам на себя) — WinError 32 «файл занят другим процессом» (повтор POST — 500). Через self-POST V260 физически не доставляется (манифест узла — V259); доставка — кнопкой владельца по GitHub (`f72dff8`) или POST при слушателе, запущенном с `D:`. ПАУЗА — жду слова владельца.

> **Обновлено:** 21.12.2026 09:50Z · **V259** — Вариант A: ночное автосканирование узла `Z:` + порт 8767.
> · на диске: `plm_scheduler.py` (scan-задача): Z:-корни только по гейту — ключ `allow_network_db` (новый, реестр ПУТИ) или `PLM_ALLOW_NETWORK_DB=1` (дом флага `engine.py:1146`); флаг выставляется ДО записи; фолбэк на `plm_web_api` без дома Агента; сняты `import sys` из веток (UnboundLocalError молча убивал scan-задачу — пойман тестом). `plm_http.py`: `ExclusiveHTTPServer` (`SO_EXCLUSIVEADDRUSE`) + проверка занятости порта при старте — дубль гасится с записью в журнал.
> · порт 8767: дубль погашен адресно — PID 12096 (`D:` нога, старт 18.12) снят; штатный слушатель — узел PID 6216 (`Z:\...\plm_reader.py`, web-first) ⇒ браузер deterministic попадает в боевую `Z:`-базу. Причина дубля: два пути старта + `SO_REUSEADDR` (двойной Listen).
> · тесты: новый `tests/test_scheduler_v259.py` — 11/11 (без выхода на `Z:` — классификация путей и песочная БД); регрессия зелёная: `test_scheduler_v239`, `test_network_db_v243`, `test_settings_spec`, `test_settings_flow_v233`, `test_tooljson_version_v243`, smoke — `SMOKE OK`. `make_version_json --verify` — 61 файлов, совпадает.
> · узел: `POST /api/plm/system/update` (apply=true) — V259, applied 5, post-check OK, бэкап `settings\backup_update\20261221_094336`; для скана в 02:00 нужен перезапуск процесса узла (в памяти старый код: нет гейта, нет нового ключа) — ждёт слова владельца; нюанс зеркала: `mirror_full_only=True` ⇒ на `normal` зеркало `Y:` не обновляется, нужен `false` или `full`.
> · в git: pathspec (`plm_reader.py`, `tool.json`, `version.json`, `plm_settings.py`, `plm_http.py`, `plm_scheduler.py`, `tests/test_scheduler_v259.py`, `STATE.md`) + `git push origin master`.
> · 10:35Z фикс Py3.14 (слово владельца, финализация узла): на Python 3.14 после `SO_EXCLUSIVEADDRUSE` последующий `setsockopt(SO_REUSEADDR)` даёт WSAEINVAL (10022) — сервер не биндился вообще; фикс — `allow_reuse_address = False`, сообщение различает 10048 (занято) и прочие OSError. Настройки узла финализированы по слову владельца (бэкап `settings\backup_settings\settings_from_znode_20261221_095859.json` + копия в urn): `allow_network_db=true`, `mirror_full_only=false`. Фикс донесён на узел штатным POST (applied 2, post-check OK, бэкап `settings\backup_update\20261221_100902`), узел перезапущен — штатный слушатель 8767 pid 12684 (`Z:\...\plm_reader.py`), `plm_http.pid` сверен (ASCII без BOM), `GET .../update/status` — V259, `source=Z:\PTC\CREO-START\plm_reader`; живые значения `GET /api/plm/settings`: `allow_network_db=True`, `mirror_full_only=False`, расписание `02:00 normal` — в памяти узла действуют.
>
> **Обновлено:** 21.12.2026 05:56Z · **V258** — автосканирование включено на узле `Z:`, база `Z:` актуализирована (10.12 → 21.12), приёмка `DF-401-002.s3d`: `0%` — строго собранная, `100%` — плавный разнос.
> · на диске: `settings\settings.json` узла `Z:` — `schedule_enabled=true`, `schedule_time="02:00"`, `schedule_days=[1..7]`, `schedule_scan_mode="normal"` (канонический ключ — `schedule_scan_mode`, `plm_settings.py:49`; `schedule_mode` кодом не читается); бэкап `settings\backup_settings\settings_from_znode_20261221_084027.json`; `data\plm_schedule.json` не плодил — `_write()` создаёт его при первом тике (`plm_scheduler.py:51`). Инкрементальный скан на узле `Z:` (`apply=true, full=false`, флаг `PLM_ALLOW_NETWORK_DB=1` по слову владельца): файлов 62606, обработано 1113 (новых 1033, изменённых 80), publish → `Z:\PTC\CREO-START\plm_reader\db\plm_reader.db` (7 134 478 336 байт, 21.12 08:46:52), граф 54676 узлов / 119511 рёбер. До скана — миграция схемы базы `7 → 12` (`plm_database.py migrate`, бэкап `pre_migrate_20261221_084523_v7.db` ротирован правилом `backup_keep: 1`); без неё скан падал: `no such column: regen_state` (`plm_database.py:70`).
> · скрин-приёмка живого `Просмотр_3D.html` (`Z:\...\000_АВТОМАТИЗАЦИЯ\`): `0%` — база собрана (ползунок 0, `buildNv(0)==nv0`, `expPct.disabled=False`), при `100%` — гладкий разнос по состояниям (JPEG maxdisp `0 → 1.066`, KATALOG `0 → 1.053`, instances 20, entries JPEG 15 / KATALOG 12); скриншоты удалены по слову владельца.
> · работает: тикер в HTTP-режиме подтверждён — `plm_http.serve()` вызывает `start_ticker()` (`plm_http.py:301`); НЮАНС: скан-задача планировщика пишет в ЛОКАЛЬную базу и берёт корни из `scan_roots` Агента с фильтром `D:` (`plm_scheduler.py:151–155`), а `plm_web_api.scan_start` отказывает сетевой базе (`plm_web_api.py:975–976`) ⇒ расписание на `Z:` базу `Z:` само не обновит; фиксация — `Creo\PLM\SKILL_creo_plmreader.md` §6.10, ПАУЗА по слову владельца.
> · в git: pathspec (`STATE.md`) + `git push origin master`; узел `Z:` — `POST /api/plm/system/update` (apply=true).
>
> **Обновлено:** 21.12.2026 05:25Z · **V258** — точечное исправление 3 дефектов по скриншотам владельца. ФАКТ: `gl_PointSize=3.5` добавлен в вершинные шейдеры всех 3 вьюеров (`ui/plm/widget3d.js:186`, `Просмотр_3D.html:253`, `WP_СНИППЕТ_3D_ПЛЕЕР.php:266`); цвет pts уже был контрастным `[0.11,0.37,0.65]` (`widget3d.js:357`). Ползунок стал живым: `input` → `exploded = pct > 0` + синхрон `.on` (`widget3d.js:464/470`, `html:325/554`, `php:492/510`), старт с 0% (`html:354`, `php:348`), кнопка «Разнести» = быстрый `0%↔100%` (`widget3d.js:450`, `html:558`, `php:506`); проверка headless Chrome: точки видны, `--dump-dom` даёт `AUTO_ON` при `pct=40` без нажатия кнопки; скриншоты удалены по слову владельца.
> · на диске: `DF-401-002.s3d` пересобран напрямую через J-Link (`creo_export.bat vrml 23-1017gri.asm`, состояния `base;JPEG;KATALOG`, CREOSON не поднимался): база — VRML после `UnExplode()`, span Z `0.4112 → 0.2033` (счётчик `mesh_codec.decode`: до — `0.2845/0.3157/0.4112`, после — `0.2845/0.3157/0.2033`); states entries JPEG=15, KATALOG=12, inst=20, face_inst=13162; БД `mesh_blobs` не тронута; бэкап `D:\AI\tmp\log\urn\kilo\fix3d_2026-12-21\DF-401-002.s3d.pre_rebuild`; приёмка глазами: `0%` — собранная база, `KATALOG 100%` — плавное разнесение.
> · в git: pathspec (`ui/plm/widget3d.js`, `version.json`) → `21d82ef` + `git push origin master`; `CreoExport.java` (`agent/creo_export`) — `UnExplode()` + `Display()` перед экспортом базы, `Regenerate()` не добавлял (нет подтверждённой семантики `RegenInstructions_Create(Boolean, Boolean, Feature)`) → `7942b47` + push; тесты `test_v195_names.py`, `test_links_channels.py` — 0 расхождений; `node --check` чистый во всех 3 вьюерах; узел Z: — `POST /api/plm/system/update` (apply=true), backup `20261221_081703`.
>
> **Обновлено:** 20.12.2026 16:48 · **V258** — закрытие хвостов Этапа 4 (эстафета `3D_1TO1_MULTI_ASM_VERIFICATION`) + фикс кнопки «Точки». Факты: `accuracy_mm` (`mesh_codec.py:33`) — метрический контракт, фикс `span*1000/131070`; S3D4-сборки — всегда `FLAG_F32` (1:1); тесты `test_mesh_codec_v247` 20/20, `test_mesh_builder_v247` 22/22, `test_mesh_api_v247` 8/8, `test_1to1_units_v257` 11/11 — зелёные; 4 проверенные сборки: DF-401-002 (inst 20, KATALOG 8 + JPEG 16), DF-401-011 (inst 14), DF-401-015 (inst 12), DF-401-019 (inst 13, RAZN 4, перевод 69.15 мм).
> · фикс `mode === 'pts'`: только вершины `gl.POINTS`, без заливки/линий — `Просмотр_3D.html` (условие `mode === 'points'` не совпадало с `data-mode="pts"`), `WP_СНИППЕТ_3D_ПЛЕЕР.php` (кнопка + ветка + `ptsBuf`), `widget3d.js` (pts-ветка + кнопки Заливка/Сетка/Точки + `setMode`); `node --check` OK во всех 3 (html/php — извлечённый JS); бэкап Z:-вьюверов `D:\AI\tmp\backup\z_viewers_20.12.2026\`. Скриншоты `D:\AI\tmp\shots_1to1*` удалены по слову владельца.
> · в git: pathspec (`STATE.md`, `ui/plm/widget3d.js`, `version.json`) + `git push origin master`; `D:\AI\repo` — `Prog/SKILL_prog_3d_viewer_edges.md` (§13: единицы кодека, F32 для сборок, pts-режим); `CreoExport.java` — изменений нет (изменения субагента уже в `bd061e7`); узел Z: — `POST /api/plm/system/update` (apply=true) по слову владельца.
>
> **Обновлено:** 19.12.2026 10:46 · **V257** — aspect-приёмка по живому рендеру (эстафета `3D_VISUAL_BATTLE_WITH_ORIGINALS`, раунды 5–14); визуальный ответ `r14_answer.txt` сохранён, отчёт `REPORT_3D_visual_battle_DeepSeek_2026-12-18.md` обновлён.
> · на диске: стартовый ракурс `ET_AZ=90, ET_EL=30`, экранная вертикаль = мировая `Z` (`up=[0,0,-1]`), горизонталь `X` (разъём вилки) в `ui/plm/widget3d.js`, `Просмотр_3D.html`, `WP_СНИППЕТ_3D_ПЛЕЕР.php` (Z: — правлены напрямую по плану эстафеты); `szM` приведён к равном масштабу (`szM = zoom * extF` вместо `0.25`) — анизотропный масштаб точек + row-major `qFromM3` с column-major `uniformMatrix4fv` давал transpose-базис и сплющенный кадр; `qLookAt` в `Просмотр_3D.html` — `const r` → `let r`; 2D-фолбэк `widget3d.js` — `rx = -Math.PI / 2`.
> · замер живого рендера (CDP 9333, DPR=1, canvas 940x952, Paeth-декодер, trim=5): t0 `658x692` ratio `0.951` (эталон `808x840` / `0.962`), t1 `730x571` ratio `1.278` (эталон `876x670` / `1.307`), прирост `+72/-122` против эталонных `+68/-170`, KATALOG100 `624x698` ratio `0.894`.
> · DeepSeek-вердикты: раунд 10 (`r10_answer.txt`) — «aspect совпадает» — отменён; раунды 11–12 (`r11_answer.txt`, `r12_answer.txt`) — кадр сплющен, вертикаль должна быть `Z` (ось втулки/вала), разнесение по `X`/`Z`, `Y` в дельтах = 0; проверка состава инстансов (15 entries из 20 — не все члены в dельтах, но рисуются в базовом положении).
> · `r13_answer.txt` — текстовый вердикт: `szM` обязан равняться `zoom * extF`, `up=[0,0,-1]`, `az=90 el=30` соответствуют сборке; `r14_answer.txt` — визуальное подтверждение: сплющивания нет, композиция совпадает, остаточные отличия — азимут/наклон, кадрирование и отсутствующие в state JPEG штифты.
> · работает: `node --check widget3d.js` OK, `py_compile` OK, `test_v195_names.py`, `test_links_channels.py` — зелёные; `_smoke_v87.py` не прогонялся (AGENTS §4 — Tk, нога без человека). Скиллы: `Prog\SKILL_prog_3d_viewer_edges.md` §12 (вертикаль `Z`, равный масштаб `szM`, эмпирическая подгонка camera), `SKILL_index.md` строка 95.
> · в git: pathspec commit (`plm_reader.py`, `ui/plm/widget3d.js`, `version.json`, `STATE.md`) + `git push origin master`; `D:\AI\repo` — `Prog/SKILL_prog_3d_viewer_edges.md`, `SKILL_index.md`. Деплой `POST /api/plm/system/update` — ждёт слова владельца (шара Z: по AGENTS §1–2).

> **Обновлено:** 18.12.2026 21:27 · **V255** — фикс сплющивания: расчёт canvas по `getBoundingClientRect` + `ResizeObserver` вместо фолбэка `clientWidth||640` — три вьювера: `ui/plm/widget3d.js` (`fit()` на каждый кадр), `Просмотр_3D.html`, `WP_СНИППЕТ_3D_ПЛЕЕР.php` (Z: правлены напрямую, бэкап `D:\AI\backup\Z_3D_2026-12-18\`).
> · на диске: `D:\AI\tools\.gitignore`: `*.class`, `trail.txt*`; `CreoExport/MassProbe/TreeProbe.class` (`git rm`) и `trail.txt.1–4` удалены из `agent\creo_export`; `node --check` чистый (widget3d.js + JS из HTML/PHP, извлечён в `D:\AI\tmp\fix3d`). Остались untracked вне полномочий: `agent\creo_export\std.out`, `jdk17-temurin/`.
> · в git: pathspec commit + `git push origin master` (plm_reader: `ui/plm/widget3d.js`, `version.json`, `STATE.md`; creo-agent: `.gitignore` + удаления `.class`); узел Z: — `POST /api/plm/system/update` (apply=true). Тесты `test_v195_names.py`, `test_links_channels.py` — ОК.

> **Обновлено:** 18.12.2026 20:40 · **V255** — `mesh_builder.py`: `member_blocks()` фильтрует только `Member_*` DEF-блоки, `build_from_live()` берёт tf7 из VRML `Transform` (base exact по позиции), states для `JPEG`/`KATALOG` из VRML state main, `РАЗНЕСЕНИЕ ПО УМОЛЧАНИЮ` из J-Link; rebuild даёт nV=6722 nF=13162 nL=7115 colors=13162 groups=310 inst=20 face_inst=13162, states entries JPEG=15/KATALOG=12/default=20. `D:\AI\tmp\df401_new.s3d` записан в Z-target (`105574`). Tests: mesh_builder 22/22, mesh_codec 20/20, v195_names, links_channels, `smoke_plm_reader.py` SMOKE OK, `node --check` чистый. `make_version_json --verify` после manifest OK; `node --check` чистый. Browser/headless CDP 9223 недоступен (`main_running_no_cdp`), DeepSeek tool недоступен: скриншоты не сделаны/не отправлены. `/api/plm/system/update` прошёл: V255, applied 2, backup `Z:\PTC\CREO-START\plm_reader\settings\backup_update\20261218_203524`. Git push pending.

> **Обновлено:** 18.12.2026 11:00 · **V255** — S3D4: instances + explode_states + face_inst (zigzag), обратная совместимость S3D1..S3D3; explode_collect.py (CREOSON view:list_exploded — имена; дельты только из реальных данных — НЕТ ДАННЫХ не выдумывается); UI «Разнести» + ползунок 0–100% + селектор состояний, Trackball-кватернион, зум к курсору, виды Изом/Спереди/Сверху/Справа — в widget3d.js, Просмотр_3D.html, WP_СНИППЕТ_3D_ПЛЕЕР.php; decode S3D1..S3D4; bbox пересчитывается при разнесении.
> · на диске: `DF-401-002.s3d` на Z: пересобран в S3D4 (6722/13162/7115, colors 13162 = оригинал, groups 310, inst=20 реальные VRML tf, states=3 имени JPEG/KATALOG/РАЗНЕСЕНИЕ ПО УМОЛЧАНИЮ, entries пустые — НЕТ ДАННЫХ, face_inst=13162); бэкап оригинала `D:\AI\backup\Z_3D_2026-12-18\DF-401-002.s3d`; скриншоты живого браузера (headless CDP 9223) проверены, DeepSeek-вердикт UNTRUSTED получен, png удалены; CDP 9222 на основном профиле — недоступен (политика). Пороги `SKILL_ide_noga_health.md` §2.1 выровнены под `key_rule.json` (262k: 45/85/92).
> · в git: коммит по pathspec (mesh_codec.py, mesh_builder.py, explode_collect.py, plm_reader.py, tests, ui/plm/widget3d.js, version.json, tool.json, STATE.md) + `git push origin master`; указатель подмодуля в `D:\AI` обновлён; `SKILL_ide_noga_health.md` — коммит в `D:\AI\repo`.
> · работает: тесты codec 20/20, builder 22/22, v195_names, links_channels, `smoke_plm_reader.py` SMOKE OK, `node --check` чистый (три вьювера), `make_version_json --verify` — манифест совпадает (61 файлов); узел Z: обновлён по штатному механизму (`/api/plm/system/update`, apply=true).

> **Обновлено:** 18.12.2026 05:50 · **V254** — батл 3D (раунды 12–15): S3D3 + smooth-группы + per-frame edge-фильтр
> · на диске: `mesh_codec.py` — магия `S3D3`, varint `n_groups` после n_colors, `groupIndex[nF]`, roundtrip OK;
>   `mesh_builder.py` — `Normal`+`normalIndex` парсятся, `_smooth_groups` (union-find по ni; fallback dihedral ≤25°),
>   `lines` = границы групп + single-face, `store()` пишет groups; `ui\plm\widget3d.js` — пер-frame edge→(fA,fB)
>   (single / groupBoundary / silhouette s1*s2<0), LEQUAL + bias 5e-4 только на lines, CULL_FACE OFF, фон #eef2f6;
>   Z: `Просмотр_3D.html` и `WP_СНИППЕТ_3D_ПЛЕЕР.php` синхронизированы (тот же алгоритм, decode S3D3),
>   `DF-401-002.s3d` пересобран (6722/13162/7115, n_groups=310, size 104244, roundtrip OK; бэкап
>   `D:\AI\tmp\backup_df401_20261218\`); `AGENTS.md` — путь `D:\AI\tools\plm_reader` (слово владельца 18.12);
>   `n_groups=0` — валидное состояние с fallback; bias окно ≈0.13% габарита (50 мм ≈0.1 мм).
> · в git: коммит по pathspec на этом шаге + `git push origin master`; указатель подмодуля в `D:\AI` обновлён.
> · работает: тесты codec 10/10, builder 12/12, `smoke_plm_reader.py` SMOKE OK (8/8), `node --check` чистый
>   (widget3d.js + JS из HTML/PHP); эмпирика visual — offline depth-buffer (изо 5083/3704 px vs baseline
>   20392/17681): шум tessellation убран, границы групп+силуэты, цвета корректны; CDP 9222 для живого
>   браузера недоступен; PNG через мост до DeepSeek не доходят (2 попытки). Узел Z обновлён по API
>   (`/api/plm/system/update`, apply=true).

> **Обновлено:** 17.12.2026 19:45 · **V253** — чистый витринный конвейер S3D2 (слово владельца 17.12)
> · 17.12.2026 (Kilo VIEWER_3D_LOCAL): `mesh_blobs id=7` удалён (прямое слово); `Просмотр_3D.html` — штатный
>   `DecompressionStream('deflate')` вместо самодельного inflate + фикс F32 (DataView на payload);
>   `build_3d_ram.py` V1 (000_АВТОМАТИЗАЦИЯ): i_points доказан на z1.prt (JS==Python, diff 0), на DF-401-002
>   i_points в байтах нет — `DF-401-002.s3d` НЕ перезаписан (файл на диске прежний, контрольный рендер
>   `D:\AI\tmp\check_viewer.png` — по нему).
> · на диске: `mesh_builder.py` — `temp_base()` строго `D:\AI\tmp` (времянка без подпапок, .wrl гасится
>   сразу после чтения в память), исправлен `_mul3` (`b[k*3+c]` — «плоские блины»), DEF/USE лексер +
>   `Appearance→Material→diffuseColor` (дефолт сталь `(0.48,0.54,0.60)`), цвет несётся на sibling-узлы;
>   `mesh_codec.py` — магия `S3D2` (3 байта RGB на грань внутри zlib), чтение `S3D1` совместимо;
>   `ui\plm\widget3d.js` — рисует `S3D1` и цветной `S3D2`, светлый фон `#eef2f6`, 2D-фолбэк.
> · пересобран `DF-401-002.s3d` на Z: (3 части 23-1017GRI из .rar → VRML → S3D2: 3154 верш./6366 граней,
>   цвета teal/ochre/red, бэкап `D:\AI\backup\DF-401-002.s3d.bak`); в БД НЕ писали;
>   кандидат левой записи `mesh_blobs` (только SELECT): `id=7`, `path=…DF-401-002.s3d`, `source=creo_vrml`
>   (6722/13162) — DELETE жду слова владельца; скриншот-самоконтроль `D:\AI\tmp\check_3d.png` оставлен.
> · в git: ещё не коммитил (ПАУЗА). Headless-Chrome 159 `drawArrays` не работает (1282, SwiftShader null) —
>   скриншот снят через 2D-фолбэк widget3d; на живом браузере (GPU) работает WebGL-путь.

> **Обновлено:** 17.12.2026 17:10 · **V252** — свободный заводской доступ просмотра + штатное обновление узла
> · на диске: `web/registry.py` — `PLM_PUBLIC_GET` (GET витрины без токена: search/tops/facets/views/
>   children/parents/node/preview/mesh/bom/occurrences/where_used/summary/geo/variants/revisions),
>   админ остаётся на авторизации; `plm_updater.py` — манифест+sha256, автобэкап `settings\backup_update`,
>   пост-проверка (sha + compile, utf-8-sig), автооткат (в т.ч. снятие `add`-файлов), подслой журнала
>   `updater`; маршруты GET `/api/plm/system/update/status` и POST `/api/plm/system/update` (apply=true),
>   UI «Админ БД» — блок «Обновление системы»; `mesh_builder` — имя модели без суффикса версии
>   + склейка мульти-VRML (фикс `XUnknownModelExtension`); манифест + `plm_home/plm_logger/plm_scheduler`.
> · в git: `D:\AI\tools` master — коммиты `fdc892c`, `a90aef2`, `e6a604f`, `75fd711` (push OK).
> · работает: узел `Z:\PTC\CREO-START\plm_reader` обновлён V233→V252 по API (apply=true), пост-проверка
>   OK, `settings.json`/`db\`/`log\` не тронуты; пилот `DF-401-002.s3d` (23-1017GRI, 6722 верш./13162 граней —
>   склейка мульти-VRML: Transform+Inline по url, vert_offset = len(all_verts), индексы строго < len(verts))
>   + `WP_СНИППЕТ_3D_ПЛЕЕР.php` и `README_3D_САЙТ.txt` в `000_АВТОМАТИЗАЦИЯ`; тесты 55/55.

> Правило: «Сессия смертна. Всё, что не в файле — потеряно».

> **Обновлено:** 17.12.2026 11:50 · **V251** — Река/Цветок в пульте 8765 + реестр настроек с фактическими путями
> · на диске: `plm_settings.py` — группа «ПУТИ» (`scan_roots`→`folders`, `exclude`, `db_mirror`,
>   `template_folders`, `service_models`, `dump_raw_*`, `columns`, `param_*`), единый ключ `folders`
>   (`KEY_ALIAS` снят в V266, `settings_version = 6`),
>   `PATH_KEYS`, `scan_roots_of()`, `effective_value` для PATH-ключей;
>   `plm_queries.scan_roots_stats()` — read-only счётчики по `snapshots.path`/`folders` с кэшем;
>   `plm_web_api` GET `/api/plm/settings` отдаёт `scan_roots_actual`; UI `plm.js`/`plm.css` —
>   блок фактических путей, многострочные path-поля, перенос описаний; `loadAudit` — защита от гонки;
>   `agent/ui` — River/Flower переработаны (графика, категории, live, карточки, `?v=V251`+token),
>   `agent/web/routes_river.py` — `JUNK_RE` (`[VIEW]`/`[ACK]`/эстафеты/ext_poll) и фильтр потока;
>   `tests/e2e_browser_v251.js` — headless-браузер CDP; APP_VERSION/tool.json/version.json = V251.
> · в git: коммит по pathspec (19 файлов) + `git push origin master`.
> · работает: витрина 8765 и plm_http перезапущены (`ctl down/up`); приёмка: `test_settings_spec` OK,
>   `test_settings_ui_v249` OK (rows=64855), `test_river_flower_ui` OK, headless-E2E — 0 JS-ошибок
>   и 0 упавших HTTP (110 ответов, 14 вкладок пульта + 13 режимов PLM + 3D), smoke 8/8,
>   `bridge_check` EXIT 0, `checks` 21/21, `make_version_json --verify` — 57 файлов (schema 12).

> **Обновлено:** 16.12.2026 15:20 · **V250** — полировка UI по скриншотам (слово владельца)
> · Река/Цветок — встроены в пульт 8765: вкладки `data-tab="river"/"flower"` с iframe
>   (`#screen-river/#screen-flower`, ленивый `ensureEmbed` в `app.js`); вне пульта страницы
>   прячут ссылки «на витрину» (`body.embedded`); в Реке — плавные SVG-русла
>   (`bedPath`, Catmull-Rom → кубические Безье) вместо разрозненных точек;
> · `routes_river.py`: поток без технического спама поллинга Chrome-моста
>   (`ext_poll`/`/api/ext/poll` 204) — значимые события остаются;
> · вкладка «Настройки»: нижний отступ списка `.st-panel` 120px (легенда не перекрывает),
>   `settings_registry_json()` отдаёт `effective_value` для special-полей (db_dir,
>   purge_backup_dir, config_pro; пусто = фактический путь, напр. `D:\AI\tools\plm_reader\db`),
>   UI показывает «факт.:» (`st-eff`); полнота реестра проверена;
> · приёмка: `test_settings_ui_v249` — OK (вкл. живые ручки), `test_river_flower_ui` — OK,
>   smoke 8/8, `bridge_check` EXIT 0, `checks` 21/21, `make_version_json --verify` — 57 файлов
>   (schema 12), стек перезапущен (ctl down/up), коммит 396b837 + push origin master.

> **Обновлено:** 16.12.2026 14:53 · **V249** — вкладка «Настройки» в /plm/ (рядом с «Админ БД» и «Логи»)
> · GET `/api/plm/settings` — ПОЛНЫЙ реестр `SETTINGS_SPEC` (special включён): группы,
>   типы int/bool/choice/list/text/special, описания, дефолты, текущие значения;
>   `plm_settings.settings_registry_json()` — полный реестр; `settings_spec_json()` (V211, без special) не тронута;
> · POST `/api/plm/settings` — валидация по реестру (`_coerce_setting`), запись через
>   `update_settings`, бэкап `settings.json.pre_<штамп>` (окно 5), reset к умолчанию, apply-гейт (403);
>   мост `plm_nav_api.py`: GET — общий префикс-прокси, POST — явная ручка с apply-гейтом,
>   файл пишет только бэкенд 8767;
> · UI: секции по группам (+«Превью / 3D», «Пути / Специальные»), поиск по ключу/описанию,
>   кнопки «Сохранить» и «Сбросить к умолчанию»; изменённые строки подсвечиваются;
> · приёмка: `tests\test_settings_ui_v249.py` — 27/27 (включая живые ручки 8765), smoke 8/8,
>   `bridge_check` EXIT 0, `checks` 21/21, `make_version_json --verify` — 57 файлов (schema 12),
>   стек перезапущен (ctl down/up), сервисы живы.

> **V248** — бейдж статуса регенерации (`reg_status\0` + 1 байт)
> · канон `clean` / `dirty` / `archive_797` (ключа нет = архив `PART 797`, §0з `SKILL_creo_raw_reader.md`);
>   колонка `health.regen_state` (схема 12, миграция — только ALTER + индекс `ix_health_state`);
> · сканер пишет только свою таблицу `health`; пустой статус дочитывается при запросе карточки/аудита
>   (`plm_scanner.ensure_regen_status`; на ro-соединении запись идёт через нормальный connect);
> · JSON: `regen_state` + `regen_label` в карточке `/api/plm/query`, фильтр `?regen=dirty` в
>   `/api/plm/audit/duplicates` (Аудит КД); UI `/plm/` — цветной бейдж у имени файла
>   (Регенерирована / Требует регенерации / Архив 797) и чекбокс фильтра;
> · аудит/карточка: пустой `regen_state` выводится из сохранённого байта `reg_status` (`STATE_SQL`);
>   строки в `health` нет → остаётся lazy-дочитывание сканером. На живой базе: 64 569 строк health,
>   45 640 уже дают бейдж без чтения файлов (миграция 11→12 прогнана `plm_database.py migrate`);
> · приёмка: `tests\test_regen_badge_v248.py` — 14/14, сводный прогон 53/53, smoke 8/8,
>   `bridge_check` EXIT 0, `checks` 21/21, `make_version_json --verify` — 57 файлов (schema 12);
> · `Z:` (право владельца — только `000 ПРОИЗВОДСТВЕННЫЕ_НАСТРОЙКИ_V2`): ФАКТ — ни одного `<Relation>`,
>   формулы живут в `Value` выражений; добавлено 7 новых пресетов HSS/Р6М5 (сверла P/M/N/K:
>   Vc 28/14/60/22, M — `PECK_DEPTH=2`; фрезы P/M/N: Vc 32/18/75, `STEP_OVER = CUTTER_DIAM*0.65`,
>   `RAMP_FEED = FLOOR(CUT_FEED*0.6)`); парсер `xml.etree` — 188 файлов, 0 ошибок.

> **V247** — 3D-пласт: `mesh_blobs` + `mesh_codec.py` + `mesh_builder.py` + WebGL-вьювер
> · `build_url()` (`plm_launcher.py`) открывает витрину `http://127.0.0.1:8765/plm/` (корень даёт 404);
>   контрольные точки теста `test_start_launcher_v243.py` пересчитаны (13/13 OK);
> · кодек `.s3d`: int16 bbox-квантование + zlib-9, точность <0.01 мм при габарите <1310 мм,
>   structured-сетка 4–12 КБ на деталь; флаг F32 для крупного габарита;
> · двухуровневый построитель: автономно (sidecar `.wrl`/`.obj`/`.stl`, набросок из
>   `i_point_lines`/`srf_prims`/`outline6`) и точно через скрытый CREO (`creo_export.bat vrml`,
>   ASCII-копия в `%TEMP%` на `D:`, `Z:` не трогает);
> · таблица `mesh_blobs` — миграция V10→V11, свежесть при скане по `src_sha`/`mtime`, хук в `write_item`;
>   маршруты `/api/plm/mesh/` (JSON), `/raw` (.s3d), `/widget` (WordPress), POST `/api/plm/mesh/build`;
>   карточка `/plm/` — кнопки «Покрутить в 3D», заливка/сетка, выгрузка .s3d и виджета;
> · тесты V247: codec 10/10, builder 12/12, API 8/8, creo-путь 5/5; сводный прогон 52/52;
>   smoke 8/8, bridge_check EXIT 0, checks 21/21, `make_version_json --verify` — 57 файлов.

> **Обновлено:** 15.12.2026 17:16 · **V241 (Этап 1, план `D:\AI\ЭСТАФЕТЫ\PLAN_PLM_V241_AND_GUARDIAN.md`)**
> · на диске: `plm_queries.py` — `SUM(qty)` → `MAX(qty)` по паре `(parent, child)` во всех
>   построителях (двойной счёт из-за двух источников `asm_comp` + `plm_tree`) + новые
>   `dedup_pairs_sql()`, `where_used()` (Recursive CTE вверх: перемножение входимости,
>   `instr`-защита от цикла, потолок глубины 40) и `material_summary()` (сводная ведомость);
>   маршруты `/api/plm/where_used` и `/api/plm/summary` в `plm_web_api.py` и `plm_nav_api.py`
>   (прокси 8767); карточка `/plm/` — вкладка «Сводка» (дом `agent/ui/plm/plm.js`,
>   fallback `web_ui/plm.js`).
> · замер read-only: `000-CHERVYAK1-00` было `SUM = 2 762` → дедуп = `1 381`; по пути
>   `000-SK1-00` = 1 150, `SBORCA_ESKD` = 96, `A625-E1-23_02` = 16 на глубине 3.
> · тесты: `tests/test_where_used_v241.py` — зелёный; `smoke_plm_reader.py` — `SMOKE OK` (8/8);
>   `test_v195_names.py`, `test_links_channels.py`, `test_ui_tabs_v218.py`, `test_ui_home_v236.py`,
>   `test_graph_geometry.py`, `test_graph_symmetry.py`, `test_analog_index_v235.py`,
>   `test_schema_parity.py` (35/35) — зелёные; `py_compile` чистый.
> · `version.json` пересобран по факту диска (V240, 49 файлов), `--verify` — совпадает.
>   `APP_VERSION` НЕ поднималась (релиз V241 — Этап 3).
> · в git: коммит по pathspec (`agent/plm_reader/plm_queries.py`, `agent/plm_reader/plm_web_api.py`,
>   `agent/plm_nav_api.py`, `agent/ui/plm/plm.js`, `agent/plm_reader/web_ui/plm.js`,
>   `agent/plm_reader/tests/test_where_used_v241.py`, `agent/plm_reader/version.json`, `STATE.md`),
>   `git push origin master`.
> · живое: сервисы НЕ перезапускались (перезапуск — Этап 3), новый маршрут отдаст данные после
>   `ctl.py down`/`up` с новым кодом.

> **Обновлено:** 15.12.2026 13:25 · **V240 (Этап 4, финальный релиз, план `PLAN_ANALOGS_GEOMETRY_V2` —
> перенесён в `D:\AI\Старые правила\`)**
> · на диске: `APP_VERSION = "V240"` (`plm_reader.py` L37), `tool.json` → V240,
> `ui/plm/index.html` (title и `.ver`) → V240, шапка `README.md` → V240;
> `version.json` пересобран: V240 (num=240), schema=10, файлов 49, `--verify` — совпадает с диском.
> · живой контур после `ctl.py down` → `up`: `plm_http` PID 15052 (старт 13:21:28), витрина 8765 PID 17692;
> GET `http://127.0.0.1:8765/api/plm/analog?model=DF-MV-171-01&top=2` → 200, `live` =
> `dims,geo,topo,materials,mass,links`, поля строки: `model,pct,reason,factors,used,live,conf`
> (доли по факторам); пример: mass 42.6 % + materials 26.7 % при 2/6 факторов (затухание ×0.5).
> GET `/plm/` → заголовок `V240`.
> · тесты: `checks.py` — ВЕРДИКТ: все проверки пройдены (отчёт
> `D:\AI\tmp\log\reports\REPORT_checks_run_2026-12-15_132056.md`); `smoke_plm_reader.py` SMOKE OK (8/8);
> `test_analog_breakdown_v240.py` / `test_analog_weights_v240.py` / `test_analog_geo_topo_v240.py` /
> `test_analog_index_v235.py` / `test_geo_similarity_v237.py` / `test_schema_parity.py` (35/35) /
> `test_ui_home_v236.py` / `test_ui_tabs_v218.py` / `test_v236_bridges_health.py` — зелёные.
> · в git: коммит по pathspec на этом шаге (`plm_reader.py`, `tool.json`, `README.md`,
> `version.json`, `ui/plm/index.html`, `STATE.md`), `git push origin master`.
> План закрыт: Этапы 1–4 — [x].

> **Обновлено:** 15.12.2026 12:15 · **V240 (Этап 2, план `D:\AI\ЭСТАФЕТЫ\PLAN_ANALOGS_GEOMETRY_V2.md`)**
> · на диске: `_AW` в `plm_web_api.py` — мёртвый вес `features` снят (0.30 → 0.00, признак остался
> только в reasons), 100 % на живые: dims 0.14 + geo 0.22 + topo 0.20 + materials 0.16 + mass 0.14 +
> links 0.14 = 1.000; процент = Σ(вес·сходство)/Σ(вес) по факторам, у которых есть данные у обеих
> сторон; затухание ×0.5 при одном факторе (`_MIN_FACTORS = 2`); шум `dim_all` (`NOISE_DIM`)
> исключён из фактора `dims`; кандидаты — термины V235 без шума + общие не-мусорные соседи
> (`graph_edges`/`links`).
> · в git: коммит по pathspec на этом шаге; работает: `tests\test_analog_weights_v240.py` ОК,
> `test_analog_geo_topo_v240.py` ОК, `test_analog_index_v235.py` ОК (parity index=sql: 61.3 % = 61.3 %),
> `test_geo_similarity_v237.py` ОК, `test_schema_parity.py` ОК (35/35), `smoke_plm_reader.py` SMOKE OK (8/8).
> Контроль 8 деталей до/после: `D:\AI\tmp\log\urn\cline\quality_v240_before.txt` / `quality_v240_after.txt`
> — без затухания топ-6 давал шум «только материал» (100 %), после — родственные пары по 5–6 факторам.
> APP_VERSION не поднимана (V239): манифест `version.json` пересобран по факту диска (49 файлов, verify OK);
> подъём до V240 — по плану на Этапе 4. Индекс не перестраивался: `geo_sig`/`topo_sig` уже заполнены
> (Этап 1), процент считается при запросе.

> **Обновлено:** 15.12.2026 13:10 · **V240 (Этап 3, план `D:\AI\ЭСТАФЕТЫ\PLAN_ANALOGS_GEOMETRY_V2.md`)**
> · на диске: `plm_web_api.py` — расчёт вынесен в `_score_breakdown()` (тот же процент Этапа 2), плюс
> пофакторное разложение: `parts` (`factor`/`weight`/`score`/`share`/`used`/`reason`), покрытие
> `used/live` и `conf` (затухание ×0.5 при 1 факторе); `_score_parts()` — совместимая обёртка.
> API `/api/plm/analog` отдаёт `factors` по строке и `live` (6 факторов) по ответу. Карточка
> `ui\plm\plm.js` + `plm.css`: доли по 6 факторам полосами, «факторов N/6», `badge warn`
> «затухание ×0.5»; фильтрация (`f-depth`, `channels()`, `.ch/.kd/.st`) не тронута.
> · в git: коммит по pathspec на этом шаге; работает: `node --check plm.js` OK, `py_compile` OK,
> `tests\test_analog_breakdown_v240.py` ОК, `test_analog_weights_v240.py` ОК, `test_analog_geo_topo_v240.py` ОК,
> `test_analog_index_v235.py` ОК, `test_geo_similarity_v237.py` ОК, `test_schema_parity.py` ОК (35/35),
> `test_ui_tabs_v218.py` / `test_ui_home_v236.py` ОК, `smoke_plm_reader.py` SMOKE OK (8/8).
> APP_VERSION не поднимана (V239): подъём до V240 — Этап 4. Живой маршрут 8765 пока отвечает старым
> кодом (по строке: `model,pct,reason`) — `factors` появятся после перезапуска `plm_http` на Этапе 4.

> **Обновлено:** 15.12.2026 11:40 · **V240 (Этап 1 плана `D:\AI\ЭСТАФЕТЫ\PLAN_ANALOGS_GEOMETRY_V2.md`)**
> · на диске: `geo_sig`/`topo_sig`/`gt_hash` в `plm_analog_sig` (схема **V10**, `_mig_9_to_10`), пишет
> `analog_index_worker.py` — эти три колонки только `UPDATE`, потому что `INSERT OR REPLACE`
> затирает `sim_geo`/`sim_hash` (V237). Шум `dim_all` в профиль не входит: `nominal=0.0` — 11 455 строк,
> `360.0` — 10 607 из 26 593; мусорные имена-узлы (без букв/цифр, 4 891 рёбер) не считаются соседями.
> · прогон по живой БД (9 571 моделей, 16.8 с): `geo_sig`/`topo_sig` = 9 571/9 571; профиль без шума —
> 1 289 моделей; `ratio` посчитан — 283; входимость ≥2 — 803; мусор в соседях — 0; `sim_geo` цел — 9 571.
> · работает: `tests\test_analog_geo_topo_v240.py` ОК, `tests\test_analog_index_v235.py` ОК
> (`SCHEMA_VERSION` 10), `tests\test_geo_similarity_v237.py` ОК (ожидание 9 → 10),
> `tests\test_schema_parity.py` ОК (35/35); `smoke_plm_reader.py` — по Этапу 4.

> **Обновлено:** 15.12.2026 · **V239** (планировщик) · ТЕМА: автоматическое обновление базы по
> расписанию — профиль из настроек (settings v4), неблокирующий тикер в `plm_http` (проверка
> раз в минуту), guards: повтор в те же сутки / рабочие часы (защита часов) / занятый воркер /
> недоступная `Z:`; пайплайн scan→links→graph→analog_index→FTS; state (`last_run_at`,
> `last_result`, `next_run_at`, `enabled`, `schedule_time`) — `data\plm_schedule.json`;
> `GET /api/plm/workers` отдаёт `schedule`, `POST /api/plm/workers/schedule` (+run) по apply,
> кнопка «Запустить по расписанию сейчас» во вкладке «Воркеры».
> в git: коммит по pathspec на этом шаге; работает: `tests\test_scheduler_v239.py` — 17/17 OK
> (без реального обхода `Z:`), `smoke_plm_reader.py` SMOKE OK (8/8), `test_settings_flow_v233`
> OK (цепочка до v4), `test_settings_spec` OK, bridge_check OK, `make_version_json --verify` —
> манифест совпадает (49 файлов, V239); plm_http перезапущен `ctl.py down/up` (8767 PID 1180),
> живая проверка через 8765: `schedule` в ответе, POST без apply → 403, сторож PID 20360 жив.
> **Обновлено:** 14.12.2026 · **V237** (Этап A2) · ТЕМА: blended-близость — `geo_similarity_worker.py`
> на диске: `sim_geo`/`sim_hash` (схема V9), формула 0.5·текст + 0.3·гео + 0.2·топология, FTS
> `plm_search_content` заполнена (9571/9571 канон-моделей), CLI `geo-index`, API `geo_index_run`/
> `geo_index_status`/`geo_similar`, HTTP `/api/plm/geo`; покрытие по факту: geo 8034, topo 8970,
> text 4 (features есть только для 4 локальных моделей).
> в git: коммит по pathspec на этом шаге; работает: `tests\test_geo_similarity_v237.py` ОК,
> `smoke_plm_reader.py` SMOKE OK (8/8), `test_analog_index_v235.py` ОК, health-тесты ОК;
> бэкап перед прогоном: `db\backup\pre_A2_20261214_plm_reader.db`.

## ✅ V236 (14.12.2026): один дом витрины — `ui/plm`, шапка без «Агент v16»
- `plm_http.py`: `UI_HOME = D:\AI\tools\agent\ui\plm`, `ui_dir()` — статика берётся из дома; `web_ui` остался только fallback, когда дома нет. Порты 8765 и 8767 отдают один и тот же свежий UI.
- `ui/plm/index.html`: `<title>PLM Navigator — PLM Reader V236</title>`, бейдж `V236` (старая шапка «Агент v16» убрана).
- Тест `tests/test_ui_home_v236.py` — 7/7 OK (дом, fallback, шапка, вкладки rules/analogs, plm.js из дома).
- Приёмка: py_compile чист; тест зелёный; `ctl.py status` — 8765 жив, 8767 жив, приёмка plm_http OK (порт держит PID 10628); `GET /plm/` на обоих портах → V236, Правила/Аналоги, «Агент v16» — нет; статика `/plm/plm.css`, `/plm/plm.js` — 200 из дома.

## ✅ V236 (13.12.2026): масса подписей из фактических источников базы
- Замер `mode=ro` боевой базы: масса/объём/площадь живут в `bodies` (18198 строк, 9120 моделей —
  `mass`/`volume`/`surfarea` заполнены), в `params` — `PRO_UNIT_MASS` (5761 строк / 5459 моделей),
  `PTC_MATERIAL_VOLUME` (4446), `PTC_MASS_DENSITY` (4290), `DENSITY` (3536). Таблицы
  `mass_props`, `features`, `dimensions`, `equations`, `props` — ПУСТЫ (0 строк): сканер дерево
  элементов построения в эту базу не писал.
- `analog_index_worker.py` + `_analog_sql`: цепочка массы `mass_props` → `bodies.mass` →
  `params.PRO_UNIT_MASS`; `status()` показывает покрытие масс.
- Пересборка индекса (`--rebuild`): 9568 подписей, 21677 терминов, масса — 9120 моделей (95.3%),
  источник `bodies`; только через `params` — 41. Структурные сигналы: dim_all 8033, materials 8768,
  links 692, components 802, matrices (габариты) 9547.
- Тест `tests/test_analog_index_v235.py` расширен проверкой цепочки массы (bodies и params-фолбэк)
  и поля `mass_rows` в API-статусе.
- Живая проверка: витрина 8765 проксирует `/api/plm/*` на `plm_http` (8767) — без поднятого 8767
  маршруты отвечают 404. После пуска 8767: `GET /api/plm/analog/index/status` показывает
  `mass_rows=9120`, `GET /api/plm/analog?model=213F203900-02` даёт процент по индексу с массой
  в причине (213F203900-02: 0.0002552 vs 213F203900-01: 0.0002550). В панели (ui/plm/plm.js)
  статус индекса показывает покрытие массы; мелкие массы печатаются 4 значащими цифрами
  (`_fmt_mass`), иначе мелкая масса выглядела бы как «0.000».
- Боевой контур 13.12.2026 (сквозной тест через витрину): `ctl.py` — штатный слот `plm_http`
  (127.0.0.1:8767, `plm_http.pid`, `up/down/status`, приёмка по порту, `watch`); без слота витрина
  отвечала 404 на `/api/plm/*`. `plm_nav_api.py` — сквозной POST-прокси на 8767 и прозрачный
  `text/csv` passthrough с `Content-Disposition` (раньше прокси отдавал только JSON).
  `plm_http.py` — `--nobrowser` для детач-пуска. Тест `tests/test_v236_e2e_http.py` зелёный:
  правила 10, `preview` = `IF…THEN…END_IF`, `run` на 213F203900-02, 403 без `apply`,
  аналог 48.3%, CSV 11 строк, инкрементный прогон индексатора `changed=0 · skipped=9200`.
- Стресс/граничный пакет 13.12.2026 (`tests/test_v236_stress_edge.py`, всё через 8765):
  401 без токена; правила — 403 без `apply` и 400 на битом правиле (хеш файла правил до и после
  одинаковый); аналоги — 404 на несуществующей модели, 400 на пустом `model=`, `pct` строго по
  убыванию; CSV читается `csv.DictReader`, строк столько же, сколько в JSON, кириллица в причинах,
  `Content-Disposition` проходит через прокси; индексатор — старт/статус/стоп + отказ двойного старта.
  Баг и точечный фикс: HTTP-старт индексатора убивался живым `.analog_worker.stop` от прошлого
  стопа (прогон умирал на первой модели: `status=stopped · 0 обработано`) — старт в
  `index_start._run()` теперь снимает файл флага; контракт воркера (стоп-файл = граница порции)
  сохранён, `test_analog_index_v235.py` зелёный.
  Граница Test 2: `rules/run` берёт факты через `facts.collect` (файл модели), поэтому HTTP
  `matched>=1` возможен только с разрешения владельца на чтение папки `Z:`; подтверждение
  срабатывания сделано офлайн по БД mode-ro (`diameter_gt_max`, модель `Обозначение`), при явном
  локальном `root` витрина на `Z:` не ходит.


- Миграция `7 → 8` (`_mig_7_to_8`, `plm_database.py`): `plm_analog_sig` (подпись по модели) +
  `plm_analog_sig_terms` (перевёрнутый индекс термин→модель). Бэкап перед миграцией — в `db\backup\`
  (файл `pre_migrate_<ts>_v7.db`), по канону `migrate()`. Данные заполняет только воркер.
- `analog_index_worker.py`: CLI-воркер по канону `plm_db_worker` (состояние `.analog_worker.json`,
  порции `--batch`, commit на порцию, инкрементность по `sig_hash`, `--rebuild`), безопасная
  остановка (`stop_cb` / файл `.analog_worker.stop`), защита от двойного старта, `Z:` не обслуживает.
  Команды: `status | run [--rebuild] [--db] [--batch N] | stop`.
- `plm_web_api.py`: маршруты `/api/plm/analog/index/start` (POST), `/api/plm/analog/index/status` (GET),
  `/api/plm/analog/index/stop` (POST); поток `plm-analog-index`; Контур 1 читает готовый индекс
  (`source=index`), без индекса — фолбэк на прямой SQL (`source=sql`); веса/проценты не менялись.
- `ui/plm/plm.js`: вкладка «Поисковик аналогов» — панель индекса (Пересчитать / Стоп + прогресс).
- 🔴 ЗАМЕР 13.12.2026 (живая база): `snapshots.model` в 9440 из 9568 случаев — В НИЖНЕМ регистре,
  а таблицы признаков пишут канон (UPPER), поэтому первый прогон собрал лишь 67 подписей с размерами.
  Исправлено: воркер считает модели через `creo_read.canon_model` (ключ индекса — канон), API сначала
  смотрит подпись по `canon_model(model)`, только потом существование в `snapshots` (там регистр
  нижний); `--rebuild` очищает индекс перед пересчётом.
  Покрытие по канону: dim_all 7546 моделей, materials 8208, links-родители 661, features 0, mass_props 0.
- Приёмка: py_compile чист; `smoke_plm_reader.py` → SMOKE OK (гейты пересчитаны на 35 таблиц и v8);
  тесты `test_v195_names` / `test_links_channels` / `test_schema_parity` (35/35) /
  `test_analog_index_v235` — зелёные; APP_VERSION=V235, tool.json=V235, манифест пересобран.
- База (13.12.2026, read-only): items 10801 строк / 9568 моделей; заполнено: dim_all 8033 моделей,
  materials 8768, snapshots 9568, links 2366 родителей; `features` и `mass_props` — ПУСТЫ
  (заполняет сканер; индекс это честно отражает).


## ✅ V234 (12.12.2026): две вкладки /plm/ — Конструктор правил + Поисковик аналогов
- `ui/plm/index.html`: убран лишний `\n` в строке кнопок; добавлены кнопки `data-mode="rules"` и `data-mode="analogs"`.
- Вкладка «Конструктор правил IF…THEN»: UI (`plm.js` `loadRules`) + маршруты `plm_web_api.py` работают НАПРЯМУЮ с `rules_engine.py` (CRITERIA_TYPES, 9 OPS, and|or, action, сортировка `move()`, live-предпросмотр `to_text()`, прогон на модели через `facts.collect`); запись — только `apply=true` (порог 403), `save()` через `_LOCK`+`os.replace`, событие в `home_log` (BRIDGE/ACTION). `rules_tools.py` (deprecated-обёртка) не задействован.
- Вкладка «Поисковик конструктивных аналогов»: Контур 1 — структурный поиск по `features`/`dim_all`/`mass_props`/`materials`/`snapshots`/`links` (веса 30/20/15/15/20, % + причина совпадения, экспорт CSV); Контур 2 — семантика через существующий `similar_tools.find_similar` (таблица `plm_analog_emb` НЕ создаётся).
- Приёмка: py_compile чист (`plm_web_api.py`), `node --check plm.js` OK, selftest OK, `smoke_plm_reader.py` → SMOKE OK, тесты test_v195_names + test_links_channels — зелёные. Проба маршрутов: rules_get=10 правил, preview `IF feature == "*" … END_IF`, аналог без модели — 400, модель без признаков — пустой список.


## ✅ V233 (10.12.2026): настройки — локально, создание/перенос/дополнение, версии сквозные
- `plm_settings.py`: сквозная цепочка миграций `v1→…→CURRENT` с try/except на шаг (битый шаг не роняет окно), будущая версия (v50/v100) НЕ откатывается. Добавлены `ensure_settings_file`, `merge_settings` (union списков без дублей), `settings_export`, CLI `--ensure/--merge/--export/--import/--show`.
- Явный путь `path=` больше не пишет в штатный `settings.json` (тест/перенос безопасны).
- `make_version_json.py`: guard `settings_paths_in` — `settings/`, `settings.json`, `*/settings.json` ЗАПРЕЩЕНЫ в манифесте и REMOVED_FILES (сборка/`--verify` падают).
- `scan/status` отдаёт `root_folders/excluded/settings_version/settings_file`; web-кнопка «Папки скана» показывает текущие корни.
- Тест `tests/test_settings_flow_v233.py` — 16/16 OK (ensure, v1→v3, future v100, битый JSON, merge, no-write, guard).
- Тест-скан локальной D-базы по 6 корням (Держатели форм + 5 библиотек): `snapshots=11031`, `graph_nodes=11288`, `graph_edges=22621`, `media_blob=6112`; `Z:` только чтение.

## ✅ V232 (10.12.2026): локальный web-конвейер START + прогресс + Стоп
- `plm_web_api.py`: `process_start/process_status/process_stop` (поток `plm-nav-process`); `_PROC` со стадиями/индексом/прогрессом; скан через `scan_to_base(progress_cb, stop_cb, walk_cb)` с отключёнными авто-links/graph (явные этапы), затем `plm_build_links.build()`, `plm_graph_build.build()`, `plm_db_worker.run(apply=True)`.
- Корни: явные → `settings.folders` (только `D:\`) → `meta.roots`; `Z:`/UNC отклоняются. Активная база на `Z:` — старт запрещён (только просмотр).
- `web_ui\plm.js`: СТАРТ опрашивает `/api/plm/process/status`, строка состояния показывает стадию/прогресс; Стоп шлёт `/process/stop`; при локальном запрете корней — запрос `D:\`-корней (localStorage `plm_scan_roots`).
- `engine.log`: ложный ERROR «ОШИБОК 0» больше не поднимает уровень (гейт `home_log` был красным на нормальном скане).
- Приёмка на temp-БД: pipeline 4 стадии `done`, Стоп → `stopped` (база цела 4/9/16), smoke_plm_reader `SMOKE OK`, smoke_plm_nav `SMOKE OK`, bridge_check OK, home_log --gate OK, Playwright `/plm/` СТАРТ→«готово», console.error=0.

## ✅ V225-Э2 (09.12.2026): костыли, вывод, preview-БД — без коммита (git чист до Этапа 3)
- Журнал единый: WAL + busy_timeout=5000 (plm_database.py:205-206; engine.py:1258-1262); `ensure_indexes` — однократно при инициализации схемы (engine.py:1284).
- Сканер: `executemany`-батчи; BLOB-превью пишется в `media` (plm_scanner.py:1725-1735); каскад `DELETE FROM media WHERE path=?` (:1544); схема — алиас plm_schema (32/32); молчаливые except → лог.
- settings: единый читатель engine.py:45-73; `plm_settings._num` без зашитых дублей дефолтов.
- Вывод: единая схема узла d/c/r/t/p/vol/mid/ts/dt; `v` = Creo-версия (объём → `vol`); esc() везде + `</`-эскейп JSON + selfcheck `</script>`; rel-путь от `_out_dir`; фильтры fm/fd/fr/fdate; «показано N из M»; каналы dwg/mfg; `plm_http.py` — HTTP `/preview/<id>` (127.0.0.1:8767, fallback disk).
- Приёмка: py_compile чист по всем .py; тесты tests\ 27/27 OK; `_smoke_v87.py` не прогонялся (AGENTS §4 — Tk); бэкапы `data\backup\pre_plm_e2_*` (11 файлов).
- Этап 3 (09.12.2026, по слову владельца): README переписан по коду V225; tool.json = V225 + 7 CLI-флагов + typed inputs; version.json пересобран (V225, schema=4, repo=fenics555/creo-agent, 36 файлов, verify—сходимость); APP_VERSION=V225 (plm_reader.py:37); `backfill_media()` (plm_database.py:2530, CLI `backfill-media`, API-handler, флаг `--backfill`); headless-гейт `smoke_plm_reader.py` — 5/5 OK; hook `D:\AI\tools\.git\hooks\pre-push` переведён на smoke (в `D:\AI\repo` был ложный — удалён). Файлы V225 зафиксированы autosave-коммитом `7a647f6` (15:00, 7 файлов, 311+/87-; пустой коммит с Message владельца запрещён — правок после уже не было). Push прошёл гейт (SMOKE OK), но отклонён GitHub: чужий large-file `jdk17/lib/modules` (123 МБ, `a20d329` 03.12.2026, вне plm_reader) — ждёт решения владельца (LFS/история). Бэкапы `data\backup\pre_plm_e3_*` (9 файлов).

## ✅ V220-fix (23.11.2026): пересобран манифест — автообновление с GitHub снова работает

```
СИМПТОМ (шара, окно V219, «Проверить обновление»):
  «SHA-256 несовпадение: ['plm_creo_parse.py', 'plm_scanner.py']» → sync_by_manifest
  (engine.py:3858) ОТМЕНЯЛ обновление ЦЕЛИКОМ (защита от порчи — так и задумано).
ПРИЧИНА: автосохранение tools закоммитило правки этих 2 файлов БЕЗ пересборки
  version.json — ровно грабля AGENTS.md стр.19-20 («git status чист» != «поставка цела»).
ЗАМЕР: манифест 00e99c5a…/dcbacbdf…  vs  диск 2b5003b2…/e622d872…  → verify: РАСХОЖДЕНИЯ (2).
ФИКС: python make_version_json.py "rebuild manifest: sync SHA …" → verify: совпадает (33 файла)
  → адресный git add/commit/push (09ffeac). Шара Z: НЕ трогалась (AGENTS.md §1-2).
ОСТАЛОСЬ: владелец на шаре жмёт «Проверить обновление» → V219 подтянет V220.
```

## ✅ V215 (17.11.2026): Исторический декодер — разобрать накопленное БЕЗ потери архива (Purge-safe)

```
СДЕЛАНО (V215) — «расшифровать накопленные старые записи, только классификация и перенос»:
  • `plm_database.rescue_legacy_data(db_path, dry_run=False, quiet=False)`:
      1) КЛАССИФИКАЦИЯ легаси-журнала `changes` по содержимому `descr` → современный вид
         события (`CHANGE_KINDS`: параметр/материал/состав/размер/файл/автор/среда/прочее).
         Журнал только ЧИТАЕТСЯ — ни одной строки не удаляем, даты не трогаем.
      2) ИЗВЛЕЧЕНИЕ из `unknown_fields`: имена полей из JSON-дампа `{имя: счётчик}` прогоняются
         текущими правилами распознавания; распознанные конструкторские имена → в `params`
         через INSERT OR IGNORE + `WHERE NOT EXISTS` (в `params` НЕТ уникального ключа) ⇒
         повтор НЕ дублирует и НЕ затирает свежее (идемпотентно). Значение из дампа не
         восстановимо — переносится ИМЯ (value=''); прочитает следующий скан.
      3) `top30` — ТОП-30 оставшихся неразобранных имён полей со счётчиком ПО МОДЕЛЯМ.
  • Встроен в автопилот `auto_maintain` (шаг 3б) — ОДНОКРАТНО по маркеру `rescue_done`
    в `<база>.automaint.json` (чтобы не гонять разбор легаси при каждом коротком скане).
    Маркер сливается через `_automaint_load/_automaint_save` (ключ `last_vacuum` не теряется).
  • Окно «Аудит / БД»: кнопка «Топ-30 неразобранных полей» (READ-ONLY превью декодера).
ФАКТЫ ЖИВОЙ БАЗЫ (замер 17.11.2026, локальная, read-only `mode=ro`): `changes` = 589 225 строк,
  легаси-метка здесь `kind='архив'` (418 446), современные — `modify` (76 935) / `new` (73 844);
  `descr` легаси: «архив: файл:», «архив: кто правил:», «архив: версия Creo:». `unknown_fields`
  в локальной базе ПУСТ (0 строк) ⇒ правило извлечения проверено регресс-тестом на синтетике.
ТЕСТЫ: + tests/test_rescue_legacy_v215.py. Внесён в pre-push.
APP_VERSION = V215.
```

## ✅ V214 (17.11.2026): бесшовный автопилот БД — обслуживание без участия инженера

## ✅ V214 (17.11.2026): бесшовный автопилот БД — обслуживание без участия инженера

```
СДЕЛАНО (V214) — владелец: «автоматическое обслуживание без участия инженера»:
  • `plm_database.auto_maintain(db_path)` — ОДИН тихий проход после публикации скана (или при
    старте, если база отстаёт от схемы). По надобности, НЕ ломая работу при сбоях:
      migrate + ensure_indexes  →  repair(apply)   (только если есть само-связи/дубли)  →
      compact_unknown_fields(apply) (если есть дампы > UF_VALUE_MAX=512)  →
      VACUUM (если доля пустых страниц > AUTO_VACUUM_PCT=35.0, НЕ чаще 1 раза в сутки —
      маркер `<база>.automaint.json`).
    Возвращает короткий итог ОДНОЙ строкой для строки состояния: «БД в норме» /
    «БД оптимизирована (-N МБ)» / «БД обслужена (…)». Исключения наружу НЕ бросает.
  • ОКНО: после скана вызывает `_run_auto_maintain()` в ФОНЕ и дописывает итог в строку
    состояния (инженер видит спокойное «… · БД в норме») — техн. меню заходить не нужно.
  • UI упрощён: кнопка «Аудит / БД…» УБРАНА из блока «ИНСТРУМЕНТЫ» (10 = 5+5 вместо 11);
    перенесена в МЕНЮ «Дополнительно» как «Сервис базы данных (для администратора)…».
    `_vgrid` теперь рисует и кнопку-МЕНЮ (ttk.Menubutton), если передать список пар (подпись, cmd).
ТЕСТЫ: + tests/test_auto_maintain_v214.py (грязь→чистка, суточный маркер VACUUM, строка-итог);
  встроенный тест в plm_database selftest. Внесён в pre-push.
APP_VERSION = V214.
```

## ✅ V213 (17.11.2026): нижний «Граф» слушает строй/размеры; справка «ⓘ»; даты журнала ISO+легаси

## ✅ V213 (17.11.2026): нижний «Граф» слушает строй/размеры; справка «ⓘ»; даты журнала ISO+легаси

```
ИСПРАВЛЕНО (V213) — доделка S2 из PLAN_PLM_UI_V211.md:
  • НИЖНИЙ «ГРАФ» ИГНОРИРОВАЛ СТРОЙ. Владелец: «не нашёл настройку, чтобы граф/связи строились
    не в горизонталь, а в вертикаль». Настройки `graph_graph_layout`/`graph_card_layout`/`graph_card_h`/
    `graph_thumb` реализованы ТОЛЬКО в HTML-консоли (`plm_graph_page.html`), а окно зашивало
    геометрию `unit, row, nw, nh = 170, 64, 158, 40`. ТЕПЕРЬ окно читает:
      `graph_graph_layout` — «row» = уровни СЛЕВА-НАПРАВО, «col» = СВЕРХУ-ВНИЗ (как было);
      `graph_card_h` — высота узла (было 40, кламп 24..120);
      `graph_thumb`  — шаг между узлами одного уровня.
    Логика вынесена в модульные `graph_point()`/`graph_out()` (тестируются без GUI); рёбра и узлы
    рисуются с учётом оси; в шапке графа показывается текущий строй.
  • ДАТЫ ЖУРНАЛА: парсер `ts` понимал ТОЛЬКО ISO `%Y-%m-%d`. Легаси-вид журнала (`kind='изменён'`,
    418 446 строк) хранит `ts` как «дд.мм.гггг» → такие записи молча выпадали. Вынесено в
    `parse_change_date()` — принимает ISO И «дд.мм.гггг».
  • СПРАВКА: кнопки «ⓘ что это» у «Карты» и «Реки» (`_map_help`/`_river_help`) — расшифровка
    размера/цвета блоков, лент, бинов и метрики «топ-T = M правок (X.X%)».
ФАКТ (проверено): `graph_list_max`/`graph_links_max`/`graph_card_h`/`graph_thumb` читает HTML-консоль
  (`plm_graph.py` подставляет `__LISTMAX__/__LINKSMAX__/__CARDH__/__THUMB__`); строй графики HTML
  реализует сам (`graphLayout()`/`cardLayout()`). Не реализованным в окне был ТОЛЬКО строй — доработано.
ТЕСТЫ: + tests/test_graph_geometry.py (строй/геометрия/даты). Внесён в pre-push.
APP_VERSION = V213.
```

## ✅ V212 (17.11.2026): «Река» — честная метрика и настройки; «Карта» — подсказка при наведении

```
ИСПРАВЛЕНО (V212) — факты по боевой базе (замер 17.11.2026, read-only):
  • «РЕКА»: заголовок показывал «топ-10 = 0% правок» — это НЕ деление, а БЕССМЫСЛЕННЫЙ показ:
    правки журнала размазаны по 21 710 моделям (максимум 40 событий на модель), поэтому
    доля топ-10 = 215 из 72 241 = 0.2976%, и целочисленное `int(...)` усекало её в «0».
    ТЕПЕРЬ: доля считается `river_share_pct()` (float) и печатается ДРОБНО (%.1f → 0.3%),
    плюс абсолют: «правок N · моделей с правками K · топ-T = M правок (X.X% всех)».
  • «РЕКА» НЕ читала настройки: окно держало зашитые «неделя/0/10/выкл». Теперь стартовые
    значения берутся из реестра (`river_step`/`river_periods`/`river_top`/`river_new`);
    ключи добавлены в SETTINGS_SPEC (группа ПОКАЗ) и в DEFAULT_SETTINGS.
  • «КАРТА» (S4): ДОБАВЛЕНА подсказка при наведении (`maps_tip`): над папкой — «моделей N ·
    свежесть ДД.ММ.ГГГГ», над моделью — «последняя правка ДД.ММ.ГГГГ»; индексы `mp_by_folder`/
    `mp_meta` строятся один раз при сборке данных (поиск O(1)). Подписи папок — В ДВЕ СТРОКИ:
    ИМЯ папки (жирно) + хвост пути (мелко) вместо одной обрезанной строки «…последние 38 знаков».
    ЛЕГЕНДА цветов уже была (`mp_leg`) — подтверждено.
ФАКТЫ ЖУРНАЛА (для следующей ноги): таблица `changes` = 589 676 строк; реальный журнал —
  `kind IN ('new','modify')` (171 230 строк, ISO-таймстемпы 25.09.2026–17.11.2026); есть ЛЕГАСИ-вид
  (418 446 строк, `ts` = «дд.мм.гггг» из 2023) — в «Реку» не попадает; `pdate` для живых строк корректен.
ТЕСТЫ: + tests/test_river_metric.py (доля = 0.3%, границы, river-ключи/дефолты). Внесён в pre-push.
APP_VERSION = V212.
```

## ✅ V211 (17.11.2026): дубли настроек убраны; граф слушает настройки

```
ИСПРАВЛЕНО (V211) — по жалобам владельца на V210:
  • ДУБЛИ В НАСТРОЙКАХ (два механизма):
    (1) заголовок группы «СКАН» выводился ДВАЖДЫ — запись `write_mentions` стояла после «СБОРКА»
        ⇒ реестр печатал второй заголовок. Перенесена в блок «СКАН» (plm_settings.SETTINGS_SPEC).
    (2) поля `db_dir`/`purge_backup_dir`/`mirror_keep`/`mirror_full_only` рисовались И спец-секциями
        окна («ГДЕ ЖИВЁТ БАЗА»/«PURGE»/«Зеркала»), И общим списком («БАЗА») ⇒ помечены типом `special`
        (как `config_pro`) — общий список их БОЛЬШЕ НЕ рисует; значения пишет `plm_paths_window.save()`.
        `backup_keep` оставлен в списке (дубля нет). `special` также исключён из HTML-реестра.
  • НИЖНИЙ ГРАФ НЕ РЕАГИРОВАЛ НА НАСТРОЙКИ: `_graph_data` держал зашитые 1500 узлов и НЕ читал реестр.
    Теперь `settings.get("graph_nodes_max")` — предел узлов, `graph_children_max` — связей у узла,
    а спинбоксы «вниз/вверх» стартуют из `graph_depth`. Меняешь настройку → меняется граф.
ТЕСТЫ: + tests/test_settings_spec.py (ключи уникальны, группы непрерывны, special скрыт из HTML).
ОСТАЛОСЬ (следующая нога): «Река» — метрика «% правок» = 0 и свежесть из базы; «Карта» — легенда/
тултип и понятные подписи (план: D:\AI\ЭСТАФЕТЫ\PLAN_PLM_UI_V211.md, шаги S3–S4).
APP_VERSION = V211.
```

## ✅ V210 (17.11.2026): авто-обслуживание при обновлении починено

```
НАХОДКА (разбор шары, лог 17.11.2026 10:33): `update: авто-обслуживание не выполнено:
  'tuple' object has no attribute 'get'`. ПРИЧИНА: `engine.apply_update` звал `_cfg2 = scan_config() or {}`,
  а `scan_config()` возвращает КОРТЕЖ `(roots, exclude)`, затем `_cfg2.get(...)` ⇒ падение.
  ⇒ normalize → repair → compact → vacuum после обновления НЕ выполнялись.
ИСПРАВЛЕНО (V210): источник настроек — `_settings_json()` (возвращает dict). engine.py (~3772).
ТЕСТ: + tests/test_update_cfg.py (фиксирует контракт: настройки = dict, scan_config = tuple). Внесён в pre-push.
ПРИМЕЧАНИЕ ПРИЁМКИ (шара, read-only): сверка диска с базой по корням скана (Work+CREO-START)
  — «пропущенных» файлов НЕТ (0); 2 новых файла появились на минуту ПОЗЖЕ последнего скана (не баг).
  ⚠️ ДЛЯ ВЛАДЕЛЬЦА: область `Z:\PTC\Каталоги (сборки, деталировка...)` в «Папках скана» ОТСУТСТВУЕТ
  (там 1028 старых записей и ~54 НОВЫХ файла на диске, которых нет в базе) — добавить её в
  НАСТРОЙКИ → «Папки сканирования» и запустить скан. Корни сейчас: Z:\PTC\Work + Z:\PTC\CREO-START.
APP_VERSION = V210.
```

## ✅ V209 (17.11.2026): разрыв циклов импортов, схема 31/31, чистка манифеста

```
ИСПРАВЛЕНО (V209) — по итогам сквозного аудита V208:
  • P1 РАЗРЫВ ЦИКЛОВ ИМПОРТОВ: `plm_scan.py`/`plm_parse.py`/`plm_history.py`/`plm_paths_window.py`
    больше НЕ импортируют `plm_reader` — берут имена из РОДНЫХ модулей (`plm_parse`/`plm_dbview`/
    `plm_settings`/`plm_scan`/`engine`). Константы перенесены в модули-потребители, `plm_reader`
    их РЕЭКСПОРТИРУЕТ (публичный API сохранён). Раньше `python -c "import plm_scan"` падал
    `ImportError: cannot import name '_compose_par'` — теперь ВСЕ 23 модуля автономны.
  • P2/P3 СХЕМА 31/31: в `plm_schema.SCHEMA` добавлена таблица `meta` (31-я; раньше создавалась
    только миграцией/движком) и полный блок `CREATE INDEX IF NOT EXISTS ix_*` (в DDL индексов не
    было, хотя комментарий обещал). Свежая база из `engine.connect()` сразу имеет 31 таблицу и
    31 индекс. Накат на старые базы безопасен (все `IF NOT EXISTS`, архивы changes/history/arch_*).
  • P4 МАНИФЕСТ: из `make_version_json.CODE_FILES` убраны несуществующие `scanner_plm.py`/
    `scanner_write.py` (остаются в `REMOVED_FILES` — старые клиенты удалят их при обновлении)
    и дубль `plm_schema.py`; обновлён комментарий про `plm_links`.
  • P5 ПУСТОТЫ: в `plm_reader.py` схлопнуты пустые «прострелы» от распила (859 → 651 строк),
    порядок инициализации НЕ менялся.
  • P7 ТЕСТЫ: + tests/test_import_standalone.py (23 модуля автономны), + tests/test_schema_parity.py
    (таблицы 31/31 + индексы после connect()); в test_links_channels.py добавлен offline-skip при
    недоступном `Z:`. Оба новых теста внесены в гейт `.git/hooks/pre-push`.
  • APP_VERSION = V209.
ТЕСТЫ (все зелёные, изолированно): 13/13 (в т.ч. новые). selftest OK, make_version_json --verify OK
  (schema_version=4, remove=4, files=33).
ОСТАЛОСЬ (владелец, GUI на Z:): перескан НЕ требуется — правки кодовые, схема накатывается
  `CREATE ... IF NOT EXISTS` автоматически при обновлении.
```

## ✅ V208 (16.11.2026): compact идемпотентен (устранён ложный повтор)

```
НАХОДКА: `compact` дописывал маркер «…(обрезано V191)» (+16 символов) — итог 528 > 512,
  поэтому КАЖДЫЙ прогон снова считал те же строки «длиннее 512» и «обрезал» их заново (шум в отчёте).
ИСПРАВЛЕНО (V208): обрезка идёт ДО бюджета (UF_VALUE_MAX − маркер) ⇒ итог ≤ 512; строки с маркером
  исключены из подсчёта. Повторный прогон пишет «нечего обрезать». Тест tests/test_compact_idempotent.py.
ОСТАЛОСЬ (владелец): просто жать «Проверить обновления» — V205 прогонит обслуживание сам.
```


## ✅ V203–V207 (16.11.2026): инструкция, покрытие имён, авто-обслуживание, области висячих, распил

```
V203: в поставку добавлен `PLM_OPERATIONS.md` (как работает PLM; КОГДА перескан, а когда normalize+repair).
V204: `NORM_TARGETS` +`bodies.model`/`drawing.model` (были пропущены — оставался «регистр»).
V205: АВТО-ОБСЛУЖИВАНИЕ при обновлении: после установки версии база САМА проходит
      normalize → repair → compact → vacuum (каждая с бэкапом). Флаги auto_maintenance/auto_vacuum.
V206: doctor делит висячие на ЖИВЫЕ / ВНЕ ОБЛАСТИ СКАНА (нет ни в snapshots, ни в items — НЕ дефект) /
      АРХИВНЫЕ; check даёт код ORPHAN_EXT (info). canon_model снимает хвостовую точку («0-2500.» → «0-2500»).
V207: РАСПИЛ — 19 тонких обёрток plm_queries вынесены в plm_facade.py; engine 4002 → 3939 строк.
      do_scan/_publish НЕ выносятся (замыкание 66 имён = ядро движка).
ТЕСТЫ (гейт pre-push): + test_norm_targets, test_repair_fragments, test_auto_maintenance,
      test_orphan_scope, test_facade_split.
```


## ✅ V202 (16.11.2026): ПЕРЕСКАН НЕ НУЖЕН — normalize + repair достаточно

```
ВАЖНЫЙ ВЫВОД (вместо перескана 61 485 файлов):
  Все правки V195-V201 — про ИМЕНА-КЛЮЧИ в базе. Их правит `normalize_case()` прямо в БД
  (без чтения файлов): NORM_TARGETS покрывает 25 колонок (snapshots.model, params.model,
  links.parent/child, derived.child/base, graph_nodes.model, graph_edges.from/to, items/model,
  bodies/materials/tools/dim_all/... ) и зовёт `creo_read.canon_model`, который с V195 срезает `.XPR`.
ИСПРАВЛЕНО (V202):
  • repair() теперь снимает СТРОКИ-ОБРЫВКИ (имя, канон которого пуст: «-00», «-001-001.PRT»)
    и ПУСТЫЕ ключи в links/derived/graph_edges (раньше normalize их не трогал).
  • Грабля: `WHERE from IS NULL` — синтаксическая ошибка (from — служебное слово); колонки в кавычках.
  • APP_VERSION = V202.
ПОРЯДОК ДЛЯ ВЛАДЕЛЬЦА (БЕЗ ПЕРЕСКАНА, за минуты):
  1) кнопка «Выровнять регистр имён» (normalize_case --apply);
  2) кнопка «Очистить дубли и само-связи» (repair --apply);
  3) перестроить граф (код V197 добавит узлы-цели рёбер).
ТЕСТЫ: + tests/test_repair_fragments.py.
```


## ✅ V201 (16.11.2026): распил, этап 1-бис — парсеры Creo вынесены

```
ИСПРАВЛЕНО (V201):
  • РАСПИЛ, этап 1-бис: парсеры Creo вынесены из engine.py в новый `plm_creo_parse.py`
    (`creo_params`, `family_of`, `creo_history`, `creo_mass_props`, `creo_dimensions`,
     `creo_features`, `creo_equations`, `creo_materials`, `creo_health`, `_creo_clean`,
     `_e32_decode`, `_feattype_dict`, константы `CREO_TYPES`/`CREO_VAL_TAG`/`_RX_*`).
     Логика НЕ менялась; в engine — обратный импорт. Замер: engine.py 4402 -> 4002 строк.
  • ГРАБЛЯ, найденная тестом: `_RX_HIST_FULL` (остался в engine) использует `_CREO_PC_MARK`
     ВЫШЕ строки импорта -> NameError. Импорт перенесён в НАЧАЛО файла (после `import creo_read`).
  • APP_VERSION = V201; новый модуль в CODE_FILES.
ТЕСТЫ: + tests/test_creo_parse_split.py (реэкспорт имён + вызовы).
ОСТАЛОСЬ (владелец, GUI на Z:): перескан -> repair --apply -> перестроить граф -> journal_mode=DELETE -> чистка db\backup.
```


## ✅ V200 (16.11.2026): распил, этап 1 — парсеры сборки вынесены

```
ИСПРАВЛЕНО (V200):
  • РАСПИЛ, этап 1: парсеры СБОРКИ вынесены из engine.py в новый модуль `plm_asm_parse.py`
    (`asm_components`, `_internal_id`, `_hash_like`, `P_ASM_COMP/D/IDS`, `ASM_SERVICE`).
    В engine.py — обратный импорт (имена сохранены). Внутри `asm_components` — ЛЕНИВЫЙ
    `import engine` (использование `is_drawing_file`/`_clean_model_name`), чтобы не было цикла.
    Замер: engine.py 4493 -> 4402 строк.
  • Новый модуль добавлен в CODE_FILES (иначе не приехал бы на шару).
  • APP_VERSION = V200.
ТЕСТЫ (гейт .git/hooks/pre-push): + tests/test_asm_parse_split.py (имена реэкспортированы,
  _hash_like/_internal_id/asm_components работают).
ОСТАЛОСЬ (владелец, GUI на Z:): перескан -> repair --apply -> перестроить граф -> journal_mode=DELETE -> чистка db\backup.
```


## ✅ V198–V199 (16.11.2026): единая генерация, распил (этап 0), ротация бэкапов

```
V198: `doctor` печатает расхождение НАБОРОВ моделей (snapshots/links_parent/links_child/graph_nodes) —
  диагностика «разных генераций» данных.
V199: (a) РАСПИЛ, этап 0 — DDL-схема вынесена из engine.py в новый модуль `plm_schema.py`
  (~121 строка); в engine.py — `from plm_schema import SCHEMA` (совместимость сохранена).
  Новый модуль добавлен в CODE_FILES (иначе не приехал бы на шару).
  (b) РОТАЦИЯ БЭКАПОВ: `_rotate_backups` чистил только `plm_reader_*` и `pre_migrate_*`; теперь
  ротируются ВСЕ семейства (`plm_reader_*` и `pre_*`: pre_migrate/pre_repair/pre_compact/pre_normalize).
  (c) APP_VERSION = V199.
ТЕСТЫ (гейт .git/hooks/pre-push): test_v195_names, test_links_channels, test_graph_symmetry,
  test_backup_rotate (ротация всех семейств бэкапов).
ОСТАЛОСЬ (владелец, GUI на Z:): перескан -> repair --apply -> перестроить граф -> journal_mode=DELETE -> чистка db\backup.
```


## ✅ V197 (16.11.2026): симметрия графа, отчёт doctor, гейт расширен

```
ИСПРАВЛЕНО (V197):
  • plm_graph_build: цель КАЖДОГО ребра (from/to) становится узлом графа при отсутствии в snapshots
    (фильтр как у `variant`-целей: не service, не чисто числовое, не пусто) -> нет «висячих» рёбер;
  • plm_database.doctor: висячие разделены на «ЖИВЫЕ» (links/params/derived — можно чинить)
    и «АРХИВНЫЕ» (changes/history/arch_* — Purge-safe, НЕ трогаем);
  • APP_VERSION = V197.
ТЕСТЫ (гейт .git/hooks/pre-push): + tests/test_graph_symmetry.py (рёбра без сирот и без дублей).
CI: .github/workflows/plm_reader.yml подготовлен, но GitHub отклонил push (токен без scope workflow) — включить после выдачи scope.
ОСТАЛОСЬ (владелец, GUI): перескан -> repair --apply -> перестроить граф -> journal_mode=DELETE -> чистка backup.
```


## ✅ V196 (16.11.2026): канон имён в КАНАЛАХ engine + гейт тестов

```
НАХОДКА (аудит боевой базы, read-only): корень обрывков/расширений в `links` — писатели
  `engine.do_scan` (каналы `plm_tree`/`mentions`/`asm_comp`/`dwg`/`mfg`) клали имена БЕЗ канона
  («-23.PRT», «PART.ASM»); затем достроитель схлопывал их через `canon_model` в САМО-СВЯЗИ.
ИСПРАВЛЕНО (V196):
  • engine.do_scan: во всех каналах связей ребёнок проходит `_CR.canon_model`; пустые/обрывки/само-связи отсеиваются;
  • make_version_json.CODE_FILES: убран несуществующий `PLAN_ONE_SCANNER.md`;
  • plm_reader.APP_VERSION = V196.
ТЕСТЫ (обязательный гейт, добавлены в .git/hooks/pre-push):
  • tests/test_v195_names.py — сквозная запись во временную БД (ключ .XPR == snapshots, отсев обрывков/само-связей);
  • tests/test_links_channels.py — скан реальной папки (399 файлов) во временную БД: 0 детей с расширением, 0 обрывков, 0 само-связей.
ПРАВИЛО (AGENTS.md §7): без зелёных тестов версию не выкатывать.
ОСТАЛОСЬ (владелец, GUI): перескан -> repair --apply -> перестроить граф -> journal_mode=DELETE -> чистка backup.
```


## ✅ V195 (16.11.2026): ОДНО ИМЯ — ключ `.XPR`, само-связи, дубли графа

```
АУДИТ (read-only) боевой базы Z:\PTC\CREO-START\plm_reader\db\plm_reader.db:
  «ФАНТОМЫ» params = 388 089 строк, из них 387 835 — `.XPR`: `params.model`='ER20-A.XPR',
  а `snapshots.model`='ER20-A' (проверено: snapshots.model||'.XPR' == params.model для ВСЕХ 387 835 пар).
  КОРЕНЬ В КОДЕ: `engine.do_scan` берёт имя как `s = stem(basename(path))`, а `creo_read.stem()`
  НЕ срезал `.XPR` и вспомогательные расширения (`plm_scanner.model_of` их уже срезал).
ИСПРАВЛЕНО (V195):
  • creo_read.stem(): набор расширений = как в `plm_scanner.path_parts`
    (+ .XPR .TPH .CRC .IDX .STK .DSN .MRD .PDF .FRM .LAY) ⇒ ключ xpr сходится со snapshots.
  • plm_build_links.build(): анти-само-связь `_ca == _cb` в обоих циклах (входимость/наследование).
  • plm_graph_build: дедупликация рёбер (from,to,kind,...) перед записью.
СБОРКА: APP_VERSION="V195"; selftest OK; make_version_json + verify (28 файлов) OK.
ОСТАЛОСЬ (операции ВЛАДЕЛЬЦА в GUI, на Z: агент писать не вправе):
  перескан (обновит ключи .XPR в params/links/bodies) → `repair --apply` (снимет 34 096 само-связей,
  5 936 дублей links) → перестроить граф (снимет 14 404 дубля edges) → проверить journal_mode=DELETE
  → почистить db\backup (30.8 ГБ) и версионные (2×12 ГБ).
```


## ✅ V193 (16.11.2026): «ОДНО ИМЯ» — канон, регистро-аудит, выравнивание базы

```
НАХОДКА (замер read-only по базе шары): корень «фантомов» — РАЗНЫЙ РЕГИСТР имён моделей:
  `snapshots.model` строчные, `links.child`/`params.model` ПРОПИСНЫЕ ⇒ 910 127 строк `params`
  и 142 774 `links` числились «висячими», хотя это одни и те же изделия.
ЧТО СДЕЛАНО:
  • `creo_read.canon_model(s)` — ЕДИНЫЙ канон: stem → strip → отбросить обрывки («-00», «-001-002.PRT»)
    → UPPER. ⚠️ Регистр поднимает PYTHON: в этой сборке SQLite `upper()` ASCII-only (ICU нет).
  • Применён в писателях: `plm_scanner.write_item` (модель + дети `asm_comp`/`dwg` + components),
    `plm_build_links` (links/derived), `plm_graph_build` (graph_nodes/graph_edges; петли и пустые
    имена отсекаются). Обрывки имён больше НЕ пишутся.
  • АУДИТ разделён (check + doctor): `ORPHAN_CASE` (совпадает со `snapshots` без учёта регистра)
    и `ORPHAN` (реально нет модели). В doctor строки: «(регистр N / реально нет M)».
  • `normalize_case(db_path, dry_run=True)` + CLI `normalize [--apply] [--db]`: БЭКАП + schema_snapshot,
    перевод ключей в UPPER В PYTHON, конфликты уникальных индексов — дедупликацией; архив НЕ трогается.
  • GUI: кнопка «Выровнять регистр имён (V193)» в окне «Аудит / БД» (подтверждение + бэкап).
  • selftest: +canon_model, ORPHAN_CASE, normalize_case (dry-run не меняет, apply выравнивает, бэкап есть).
ПРОГОНЫ: py_compile OK (6 файлов); selftest -> SELFTEST OK (0 проблем).
СБОРКА: APP_VERSION = "V193"; version.json пересобран; push (pre-push hook: selftest + verify).
```


## ✅ V192 (16.11.2026): эталон схемы догнал реальность; дубли считаются одним ключом

```
СИМПТОМ (живой вывод владельца): `doctor`/`check` кричат «10 359 дублей пар (parent,child)» и
  «3 130 дублей (from,to)», а `repair --dry-run` — «0»; `ensure-indexes: создано 0`, хотя индексов нет.
ПРИЧИНА (замер): 1) РАЗНЫЕ КЛЮЧИ — doctor/check считали дубли по 2 колонкам, `repair` по 4
  (parent,child,source,kind). Замер: все 10 359 пар имеют РАЗНЫЕ `source` (dwg 9905 · mentions 9529 ·
  mfg/plm_tree/asm_comp …) ⇒ это НЕ дубли, а МУЛЬТИКАНАЛЬНЫЕ пары (норма).
  2) ЭТАЛОН ОТСТАВАЛ: `SCHEMA` знал 21 таблицу, в базе 31 ⇒ «слепая зона». `ensure_indexes`
  ходит ТОЛЬКО по `SCHEMA` ⇒ `folders.parent`, `tools.model`, `unknown_fields.model` не индексировались.
ЛЕЧЕНИЕ:
  • SCHEMA: +10 таблиц (items, item_ver, props, folders, tools, mass_props, unknown_fields,
    graph_metrics, meta, arch_dim_ch) и +4 колонки `snapshots` (file_name/file_ext/file_version/version)
    ⇒ ушёл ложный шум EXTRA_COLUMN; LINK_COLS + item_key.
  • ДУБЛИ: `check`/`doctor` считают тем же ключом, что `repair`; мультиканальные пары — отдельная
    НЕЙТРАЛЬНАЯ статистика в `doctor` (не предупреждение).
  • `_run_check`: подтверждена проверка MISSING_TABLE (в эталоне 31 таблица).
  • `engine.py`: DDL `arch_dim_ch` исправлен (реальные 6 колонок: arch_date,model,dim,old_val,new_val,kind
    вместо устаревших model,arch_date,ch — читатели plm_graph/plm_history ждали именно 6).
  • selftest: +31/31 таблиц, отсутствие ложного дубля на мультиканальных, индексы в новых таблицах, MISSING_TABLE.
ПРОГОНЫ: py_compile OK; selftest -> SELFTEST OK; version.json пересобран + --verify чист.
СБОРКА: APP_VERSION = "V192"; push (pre-push hook прогонит selftest + verify).
```


## ✅ V191 (16.11.2026): сжатие дампов, гейт качества и локальный гейт перед push

```
ЦЕЛЬ: вернуть диск (~1.1 ГБ) и не пускать грязь/битый манифест в поставку.
ЧТО СДЕЛАНО:
  • plm_database.py — `compact_unknown_fields(db_path, dry_run=True)` + CLI `compact [--apply] [--db]`:
      – dry-run: сколько строк длиннее 512 символов и сколько МБ освободится;
      – --apply: БЭКАП + schema_snapshot, обрезка `model` до 512 символов (ключи path/name
        и счётчики count СОХРАНЯЮТСЯ), статистика; место возвращает `vacuum`;
      – архивные таблицы (changes/history/arch_dims/arch_dim_ch) НЕ трогаются.
  • ГЕЙТ КАЧЕСТВА links: `validate()` (plm_database) и `engine._publish()` ОТКАЗЫВАЮТ в публикации,
    если в черновике есть само-связи (`lower(parent)=lower(child)`) — ничего не пишется.
  • GUI (`plm_db_admin_win.py`): кнопка «Сжать дампы unknown_fields» с подсказкой (~-1.1 ГБ,
    затем Vacuum), подтверждением askyesno и фоновым запуском.
  • Локальный `.git/hooks/pre-push`: перед push гоняет `selftest` и `make_version_json.py --verify`
    (при провале push блокируется; если python не найден — проверки пропускаются).
  • selftest: + проверки `compact` (dry-run не меняет; apply обрезает, счётчики целы, бэкап есть).
ПРОГОНЫ: py_compile OK; selftest -> SELFTEST OK; version.json пересобран + --verify чист.
СБОРКА: APP_VERSION = "V191"; push (pre-push hook прогоняет гейты автоматически).
```


## ✅ V190 (16.11.2026): манифест ↔ диск (лечение сбоя обновления)

```
СИМПТОМ (живой скриншот владельца, копия V188): «обновление не удалось:
  SHA-256 несовпадение: ['STATE.md']» — автопродление не ставилось.
ПРИЧИНА (замер): в V189 `version.json` пересобрали ДО правки артефакта кодировки в
  `STATE.md`; манифест хранил СТАРЫЙ SHA-256 `STATE.md` (4f164ba3…) вместо файла в
  репозитории (2e8f71a9…) → у клиента проверка не прошла и обновление падало.
ЛЕЧЕНИЕ:
  • манифест пересобран ПОСЛЕ ВСЕХ правок (правило: собрал манифест — БОЛЬШЕ НЕ МЕНЯЙ файлы);
  • в `make_version_json.py` добавлена САМОПРОВЕРКА:
      `python make_version_json.py --verify` сверяет version.json с диском (exit 0/1);
  • релиз перевыпущен как V190 — чтобы копии, уже перескочившие на V189,
    получили консистентный манифест (иначе увидели бы «обновлений нет»).
ПРОГОНЫ: `--verify` -> «манифест совпадает с диском»; py_compile OK; selftest OK.
СБОРКА: APP_VERSION = "V190"; version.json пересобран; push в GitHub.
```


## ✅ V189 (16.11.2026): окно «Обслуживание и аудит базы данных PLM»

```
ЦЕЛЬ (слово владельца): обычный пользователь не должен помнить CLI-команды.
НОВЫЙ МОДУЛЬ `plm_db_admin_win.py` (самодостаточный, только stdlib + Tkinter):
  • `open_db_admin_window(parent, db_path=None, on_after_repair=None)` — дочернее окно
    «Обслуживание и аудит базы данных PLM»: сверху путь к активной базе (engine.active_db())
    и её размер в МБ.
  • Кнопки с подсказками рядом: «Диагноз базы (только чтение)» -> doctor;
    «Проверка схемы и индексов» -> check(full=True, use_cache=False);
    «Создать недостающие индексы» -> ensure_indexes;
    «План очистки дублей (Dry-Run)» -> repair(dry_run=True);
    «Очистить дубли и само-связи» -> askyesno (БЭКАП + архив цел) -> repair(dry_run=False)
    -> on_after_repair(); «Сжать файл базы (Vacuum)» -> askyesno -> vacuum + размер в шапке.
  • Тяжёлые операции — в threading.Thread; кнопки на время блокируются; отчёт — скроллируемый
    ScrolledText (Consolas) + кнопка «Копировать отчёт».
ПОДКЛЮЧЕНИЕ (`plm_toolwin.py`): кнопка «Аудит / БД…» в блоке ИНСТРУМЕНТЫ (per_col 5 -> 6,
  11 кнопок = 6+5 = ДВА столбца, без обрезки); `_open_db_admin()` + `_after_repair()`
  (фоново пересобирает связи plm_build_links и граф plm_graph_build, затем refresh_from_db).
МАНИФЕСТ: `plm_db_admin_win.py` добавлен в CODE_FILES (иначе при обновлении уйдёт в obsolete).
ПРОГОНЫ: py_compile OK (5 файлов); import OK; selftest -> SELFTEST OK (0 проблем).
СБОРКА: APP_VERSION = "V189"; version.json пересобран.
```


## ✅ V188 (16.11.2026): `repair` + запрет само-ссылок + потолок `unknown_fields`

```
ЦЕЛЬ (задача владельца): убрать грязь из связей и остановить рост базы.
ЖИВАЯ БАЗА (замер владельца на Z:, 12 023.4 МБ): links — 15 904 дубля пар + 15 908 само-связей;
  graph_edges — 3 130 дублей; unknown_fields — 59 447 строк = 1185.1 МБ.
ЧТО СДЕЛАНО:
  • plm_database.py — `repair(db_path, dry_run=True)` + CLI `repair [--apply] [--db ПУТЬ]`:
      – по умолчанию DRY-RUN: только план (само-связи, дубли групп, лишние строки);
      – при `--apply`: обязательный БЭКАП + `schema_snapshot`, затем удаление само-связей
        (`lower(parent)=lower(child)`) и дублей `(parent,child,source,kind)` в `links`
        (остаётся 1 строка с МАКСИМАЛЬНЫМ `qty`), само-связей/дублей в `graph_edges`;
      – АРХИВНЫЕ таблицы (changes/history/arch_dims/arch_dim_ch) НЕ трогаются (Purge-safe).
  • plm_scanner.py — источник грязи:
      – `_stem_low()` + жёсткий фильтр `child != parent` в `write_item` (asm_comp/dwg)
        и в `extract_links(..., model=)` — само-ссылки вырезаются во ВСЕХ каналах;
      – потолок дампа `unknown_fields`: `UF_FIELD_MAX = 512` (обрезается JSON-пейлоад,
        полный счётчик полей сохраняется) — вместо ≈20 КБ/строку.
  • selftest: добавлены проверки `repair --dry-run` (база не меняется) и `repair --apply`
    (связи очищены, бэкап сделан).
ПРОГОНЫ: py_compile OK; `selftest` → SELFTEST OK (0 проблем).
СБОРКА: APP_VERSION = "V188"; version.json пересобран.
⚠️ На реальных базах (Z:) `repair --apply` НЕ запускался — только реализация и регресс-тест.
```


## ✅ V187 (16.11.2026): ДИАГНОСТИКА БАЗЫ + МАШИННЫЙ `check --json` + `selftest`

```
ЦЕЛЬ (задача владельца): автономная сборка релиза V187 — диагностика и защита данных.
ЧТО СДЕЛАНО (plm_database.py, чистый Python, без внешних зависимостей):
  • `doctor` (cmd_doctor / doctor(db_path)) — ПОДРОБНЫЙ ДИАГНОЗ, СТРОГО READ-ONLY
    (подключение URI `mode=ro` — ничего не пишет и не удаляет):
      – состояние `meta.schema_version` (база ↔ код) с понятным статусом;
      – объём крупных таблиц в МБ — ОЦЕНКА (в сборке SQLite `dbstat` НЕДОСТУПЕН:
        `no such table: dbstat` → строк × средняя длина строки по выборке 300);
      – висячие записи (`model`/`item` нет в `snapshots`) по таблицам;
      – дубли пар `(parent,child)` и само-связи в `links` / `graph_edges`;
      – ЧЁТКОЕ РАЗДЕЛЕНИЕ: «кандидаты на безопасную дедупликацию» ↔
        «архивные исторические таблицы Purge-safe (changes/history/arch_dims/arch_dim_ch)».
  • `check --json` + КОДЫ ВОЗВРАТА (0 — чисто, 1 — предупреждения, 2 — ошибки):
    ядро `_run_check` пишет структурированные проблемы с кодами
    ORPHAN / DUPLICATE / SELF_LINK / EMPTY_KEY / MISSING_INDEX / EXTRA_COLUMN
    (+ служебные MISSING_COLUMN / MISSING_TABLE / SCHEMA_VERSION / INTEGRITY / NO_DB).
  • ФИКС КЭША: `ensure_indexes` сбрасывает `.plm_check_cache.json` — повторный
    `check --full` сразу видит созданные индексы (без «флапа» MISSING_INDEX).
  • `selftest` (cmd_selftest) — регресс-тест на ВРЕМЕННОЙ БД (SCHEMA, ensure_indexes
    + сброс кэша, check --full, doctor read-only, export_schema_docs), без следов на диске.
СБОРКА: APP_VERSION = "V187"; `python -m py_compile` по изменённым файлам — OK.
ПРОГОНЫ: `selftest` → SELFTEST OK (0 проблем); `check --json --db <нет>` → JSON + EXIT=2.
ЖИВОЙ DOCTOR (эталон db\\plm_reader.db, только чтение, 1652.6 МБ):
  SCHEMA база=0 код=4 → ВНИМАНИЕ: база старее кода, нужна миграция.
  Крупные: history 1 492 401 ≈302 МБ · params 1 135 928 ≈229 МБ · changes 569 225 ≈34 МБ.
  links: 82 290 строк · дублей пар 11 562 · само-связей 401 (кандидаты на дедуп).
  Архив (Purge-safe, НЕ удалять): changes · history · arch_dims · arch_dim_ch.
```


## ✅ V168 (04.11.2026): МАНИФЕСТ `version.json` ДОГОНЯЕТ КОД

```
ПРИЧИНА (разбор «на шаре нет обновлений», 12 повторов владельца):
  `version.json` ЭТОЙ папки НИКОГДА не обновлялся — он входил в `keep` механизма
  `sync_by_manifest` (engine.py:4333: keep = {..., "version.json", ...}).
ЗАМЕР (лог + файлы шары): механизм обновил шару 3 раза за вечер
  (22:20 · 23:07 · 23:21, по 28 файлов), а манифест шары остался V159 (26 файлов вместо 28).
ЧЕМ ПЛОХО: при следующем обновлении механизм сверяется с УСТАРЕВШИМ манифестом
  (в нём нет 2 файлов, у остальных старые SHA) → правит файлы наугад, часть уводит в obsolete.
ЛЕЧЕНИЕ (V168): `version.json` УБРАН из `keep`; после установки файлов манифест папки
  перезаписывается манифестом с GitHub (`update: манифест version.json обновлён с GitHub`),
  старый манифест — в снимок settings\backup_update\<дата>\.
  ⚠️ `version.json` оставлен в исключении чистки (f == "version.json") — иначе уедет в obsolete.

СОСТОЯНИЕ ШАРЫ (замер, только чтение): код V167 · 5 ключевых файлов СОВПАДАЮТ с GitHub ·
  механизм качает 28/28 файлов без ошибок (симуляция на копии за 16.4 с) ·
  манифест шары ОТСТАЛ (V159) — лечится V168 (обновление с GitHub перезапишет манифест).
```

## ✅ V167 (04.11.2026): ГРАФ БЕЗ ДВОЙНИКОВ И ПЕТЕЛЬ — НОРМАЛИЗАЦИЯ СВЯЗЕЙ

```
СЛОВО ВЛАДЕЛЬЦА: «10-12-575_F-VS — граф строит такую хрень».
ПРИЧИНА (замер): `parent` в links писался СТЕМОМ, а `child` — СЫРЫМ именем С РАСШИРЕНИЕМ
  (.ASM/.PRT) из components/model_names + сканер ещё дописывал «."+тип» (plm_scanner:667).
  ⇒ ОДНА деталь жила ДВУМЯ узлами графа; достройка слепляла их «входимостью».
БОЕВАЯ БАЗА (замер, только чтение): links 63207 · узлов с расширением 7326 ·
  пар-двойников 5965 · связей с расширением 10346 · САМО-СВЯЗЕЙ 469
  (пример: `00080-03 == 00080-03` qty=21; `10-12-575_F-VS -> 10-12-575_F-VS.ASM`).
ЛЕЧЕНИЕ: `engine._lnorm()` = `stem()` (ОДИН нормализатор с `parent`). Применена в 3 местах:
  plm_tree (2833) · asm_comp (2862) · dwg/mfg (2876) + отсечение `child == parent`.
ЗАМЕР НА КОПИИ БАЗЫ: 63207 -> 34172 связей (-46 %) · петель 469 -> 0 · ПОТЕРЬ 0 ·
  у `10-12-575_F-VS` двойник `.ASM` исчез, петля снята, 30 чистых детей.
⚠️ БОЕВАЯ БАЗА чистится ПЕРЕСКАНОМ (связи пишет сканер по файлам).

БЭКАП: D:\AI\Старые правила\engine_backup_04.11.2026_pre_linknorm.py
ЗАМЕРЫ: D:\AI\tmp\log\plm_chain\g_*.py (assembly · twins · norm · normtest)
```

## ✅ V166 (04.11.2026): ПОЧИНЕН «СКАНЕР НЕ РАБОТАЕТ» — ФАНТОМНЫЙ ЗАМОК

```
СИМПТОМ (владелец): «сканер не работает» — окно показывает «Занято: идёт скан», прогресс стоит.
ФАКТ ИЗ ЛОГА: 45 261 пропущено · 815 файлов · 191.3 с · процесс pythonw жив, CPU 1.4 с за 128 с.
ПРИЧИНА: скан упал (PID 20144), `plm.lock` остался. `lock_status` смотрел ТОЛЬКО на возраст:
  < 180 с → «занято». Новый скан ждал ВСЁ LOCK_STALE_SEC, окно стояло на «Занято».
ЛЕЧЕНИЕ (engine.py): + `_pid_alive(pid)` (Windows OpenProcess/GetExitCodeProcess; иначе os.kill(pid,0)).
  `lock_status`: владелец ТОЙ ЖЕ машины + PID МЁРТВ → замок протух СРАЗУ (не 180 с).
  Чужой PID другой машины не трогаем (нельзя проверить — не вредим).
ПРОВЕРЕНО на живом замке шары: _pid_alive(20144)=False · lock_status=(False,'') СВОБОДНО ·
  lock_acquire=(True,'') взял · lock_release удалил.

ТОРМОЗ РАЗБОРА (отдельный факт): скан платит ~14 мкс/КБ (12 мс медиана · 330 мс на 23 МБ ·
  корреляция размер<->время 0.99). 61 968 файлов = средний 600 КБ · сумма 35.5 ГБ ·
  крупных >2 МБ всего 1493 (2.4%). ПРОГНОЗ полного скана = 524 с (8.7 мин) — НОРМА.
ОТВЕРГНУТЫ (замером, данные НЕ теряем): слияние passport+params (расхожд. 17-26 %);
  bytes.find вместо finditer для якорей (145 vs 100 мс — медленнее); новый алгоритм params
  от тега (потеря lost=1815); предпроверка тега (x0.98); лишние чтения new_to_old (0.42 мс = 2 %).

ЗАМЕРЫ: D:\AI\tmp\log\plm_chain\opt_*.py (8 скриптов) + *_out.txt
```

## ✅ V165 (04.11.2026): ЗАКРЫТ РАЗРЫВ №2 — ГРАФ РИСУЕТ ЧЕРТЁЖ И МАНУФАКТУРИНГ

```
ПРИЧИНА: plm_graph_page.html:769 `edgeKind` НЕ пропускал коды `dwg`/`mfg`
  (фильтр перечислял structure/inherit/derive/copy/variant), CLR их знал (765–766)
  → ребро падало в `return "parent"` → СЕРЫЙ цвет, стрелка не находилась.
ПРАВКА V165: `edgeKind` += dwg/mfg + русские слова «чертёж»/«мануфактур» (совместимость).
ПРОВЕРЕНО: edgeKind знает dwg/mfg = True · CLR знает = True · скобки HTML сбалансированы (0/0).
КОММИТ: c8451aa (plm_graph_page.html · plm_reader.py APP_VERSION=V165 · version.json V165).
МАНИФЕСТ: V165, num=165, 28 файлов, schema=2; хеши сверены с реальными = OK.

ПРИЧИНА «нет обновления на шаре» (найдена): V164 была ВЕЗДЕ (D:, GitHub, шара)
  → available=164>164=False («обновляться нечем»). После V165 + git push шара увидит обновление.
  ФАКТ: origin/master=bf3d6f6 (V164), коммит c8451aa (V165) НЕ ОТПРАВЛЕН (нужен `git push`).

РАСХОЖДЕНИЕ D: ↔ ШАРА: 27 файлов (21 DIFF + 6 MISSING) — обновлять ЦЕЛИКОМ через sync_to_share.ps1
  (не только 3 файла V165, иначе на шаре останется несогласованный набор).
```

## 🔴 ТЕСТ «ЧТО ПИШЕТ СКАН» + СОСТОЯНИЕ БАЗЫ (нога 2, 04.11.2026)

```
ТЕСТ (черновик, 2 687 файлов, 77.6 с, 0 ошибок): snapshots 2687 · params 71770 ·
  history 256585 (102/файл) · matrices 14083 · components 8253 · dim_all 5099 ·
  links 2426 (plm_tree 1083 · dwg 819 · mentions 508 · mfg 16) ·
  derived 1508 (наслед. 1442 · производная 66) · drawing 839 ·
  НУЛИ: equations · features · mass_props · props · family · changes

БОЕВАЯ БАЗА (Z:, 8,1 ГБ, только чтение): snapshots 52294 · links 63207
  (real 59867 / built 3340) · derived 31858 · graph_nodes 41243 · graph_edges 48923 ·
  history 16 279 405 на 43 573 файла (373,6/файл) · matrices 1 036 541 · changes 574 161

🔴🔴 РАЗРЫВЫ (править):
 1. history.ts_int ПУСТ у 100 % (16,3 млн) — ужатие V164 не применено к архиву
 2. ✅ ЗАКРЫТ в V165: HTML `edgeKind` теперь знает `dwg`/`mfg` (см. блок V165 выше)
 3. links.kind пуст у family/asm_comp (часть plm_tree без kind)
 4. built всего 3 340 против real 59 867 — обратные связи почти не построены
 5. role пусто 65 % · volume 74 % (боевая) — скан не заполняет
 6. equations/features/mass_props/props/family = 0 в тестовом скане (экстракторы пусты)

ОТЧЁТ: D:\AI\tmp\log\reports\REPORT_plm_graph_history_state_cline_04.11.2026.md
ТЕСТЫ: D:\AI\tmp\log\plm_chain\t_read_write.py · t_live_state.py (+ _out/.log)
```

## 🔴🔴 ГЛАВНОЕ (04.11.2026): ЗАМЕРЫ СКОРОСТИ И ОБЪЁМА

```
СЛОВО ВЛАДЕЛЬЦА: «скан идёт ОООООЧЕННО медленно! чтение файла не должно столько занимать,
писаться в базу может параллельно! Объём базы не должен быть диким! Смотреть что пишется.»

=== ЗАМЕР СТАДИЙ (60 файлов, средний 402 КБ) ===
   read_file     0.3 мс   <- ЧТЕНИЕ БЫСТРОЕ (владелец прав — тормозит НЕ оно)
   read_toc      0.2
   map_anchors   2.7
   extract_links 1.7
   pack         12.6      <- 72 % (17 экстракторов)
   ИТОГО        17.4 мс/файл

=== ЭКСТРАКТОРЫ ===
   params 4.4 (34 %) · unknown 3.6 (28 %) · links 1.7 · passport 1.3 · прочие 12 — 1.8 ВМЕСТЕ

=== ПОЛНЫЙ do_scan (2 591 файл, 000_51 DF) ===
   94.6 с = 27.4 файл/с · ошибок 0 · БАЗА 249.8 МБ = 96 КБ/файл
   прогноз на 60 000 файлов ≈ 5.8 ГБ

=== ЧТО РАЗДУВАЛО (замер таблиц) ===
   history  247 513 = 95.5/файл  <- 1-е место
   matrices 296 491 = 114.4/файл <- 2-е (ДУБЛИ)
   params    88 659 =  34.2/файл
```

### ✅ ИСПРАВЛЕНО (с замерами)

| # | Баг | ДО -> ПОСЛЕ |
|---|---|---|
| 1 | `history` — ДУБЛИ одной строки | дедуп по (ts,user,rev) |
| 2 | `matrices` — ДУБЛИ поля (`outline` x4+) | **114.4 -> 25.6** на файл |
| 3 | `params` — терялись пустые | пишем `~пусто` |
| 4 | `extract_params` — regex с откатом | узкий `_RE_PARAM2` (данные 122=122) |
| 5 | `unknown_fields` — `find` по байту | куски по 1 МБ |
| 6 | `family`->`links` без `kind` | `kind` добавлен |

### 🔴🔴 ПРОВАЛ НОГИ: ПОТОК ЗАПИСИ = ДЕДЛОК (ОТМЕНЁН)

```
ПОПЫТКА («писаться параллельно»): поток + своё соединение + очередь 64.
РЕЗУЛЬТАТ: ДЕДЛОК (главный поток держит транзакцию, поток ждёт блокировку SQLite).
Замер: 2 076 файлов -> НОЛЬ, база замерла на 150 МБ, процесс живой.
ВЫВОД: SQLite — ОДИН писатель. Второе соединение = блокировка.
СТАЛО: запись в главном потоке; идея владельца верна по СМЫСЛУ,
решается БАТЧИНГОМ/реже коммитом, а не вторым соединением.
```

### ⚠️ ОСТАЛОСЬ (по замерам)

1. **`history` 95/файл** — вся история (законна), но ~5.7 млн строк на склад -> ВОПРОС ВЛАДЕЛЬЦУ.
2. **`params` 34/файл** — включает `~пусто` (≈18) — ок.
3. **`pack` ~12 мс** — остаток: `map_anchors` + `links` (поиск по 400 КБ).
4. **БАТЧИНГ коммита** — не сделан.
5. **Перескан боевой** — за владельцем.

**БЭКАПЫ:** `plm_scanner_backup_04.11.2026_pre_perf.py` · `engine_backup_04.11.2026_pre_kind.py`

## 🔴 ФАЗА «КАНАЛ МАНУФАКТУРИНГ -> ИЗДЕЛИЕ» (V162)

```
1. ЦЕПЬ РВАЛАСЬ: 1 317 файлов ASSEM_MFG, связей ОТ них — 0.
   НАЙДЕНО: ref_model_info … \xe0\x0aname\x00 <ИЗДЕЛИЕ> \x00  (имя ТЕКСТОМ)
   ЗАМЕР (3 папки владельца, 6 571 файл): 766 MFG, сцепка 97.7 %.
   ДОКУМЕНТ: repo\Creo\READ\SKILL_creo_read_mfg.md §2г-2 (вписан в СУЩЕСТВУЮЩИЙ скилл).

2. ИСПРАВЛЕНА ОШИБКА: `model_names` отдавал БИТЫЙ БАЙТ (_str_at пропускал маркеры).
   Заменено на свой разбор (§168): _RX_DWG_MODEL.

3. ПРИЁМКА ЧЕРЕЗ СКАНЕР (6 571 файл, 0 ошибок):
   ЧЕРТЁЖ -> МОДЕЛЬ : 890 файлов ['DF-STP2-SH-01.PRT']   (было мусор)
   MFG -> ИЗДЕЛИЕ   : 766 файлов ['DF-STP2-GDF']         <- НОВЫЙ КАНАЛ
   состав           : 2760 файлов

4. ПРАВКИ (только существующие файлы):
   plm_scanner.py: ANCHORS+=ref_model_info · +_RX_REF_MODEL · +_RX_DWG_MODEL ·
     extract_links: ref_models + новый разбор model_names ·
     new_to_old: model_names и ref_models -> refs (РАНЬШЕ НЕ ДОХОДИЛИ ДО БАЗЫ!)
   БЭКАП: D:\AI\Старые правила\plm_scanner_backup_04.11.2026_pre_refmodel.py

5. ЧЕСТНО: §174 из GRABLI (93 строки дубля) УДАЛЁН, файл вернулся к HEAD побайтово.
   УРОК: перед записью в скилл — Select-String по ВСЕМУ repo\Creo.

6. ОСТАЛОСЬ: links.kind · 56 мест построения связей (догма §85) · «само на себя» §97.3 ·
   ПЕРЕСКАН ВЛАДЕЛЬЦЕМ (шару Z: агент НЕ трогает) · отчёты в D:\AI\tmp\log\plm_chain\.
```

## 🔴🔴 ГЛАВНОЕ ЭТОЙ НОГИ (V141)

### 1. СХЕМА СКАНЕРА — ДВА ХОДА (закон владельца, §184)
```
① ЧИТАЕМ В RAM:   файл (Z:) → байты в ПАМЯТЬ
② ИЗ RAM → БАЗА:  разбор (ящики) → запись
③ RAM освобождается
⇒ ДИСКОВЫЙ КЕШ ЗАПРЕЩЁН (= копия файлов, 42 ГБ!)
```
**Рычаг отладки** (`dump_raw_dir`) — ВНУТРИ сканера (`read_file`).
**Пропуск неизменившихся** (`size`+`mtime`) — по умолчанию; `full=true` — «перечитать всё».

### 2. НОВЫЙ СКАНЕР (`debug\scanner_plm.py`, 56 КБ)
```
scan_item_new(path) → 16 ЯЩИКОВ:
   snapshots · mass_props · bodies · materials · master_mat · tools ·
   features · dimensions · equations · health · params · unknown_fields ·
   matrices · drawing · links · media
```
**ФОРМУЛЫ (доказаны):**
- **МАССА = `mass_prop.volume × density`** (сверено с J-Link **16/16**)
- **НОМИНАЛ = `2F B1 B2`** → double `40 B1 B2 00…`
- **ТИП = `feat_defs_<N> − 910`** (словарь 314)
- **ИМЯ МАТЕРИАЛА = `PTC_MASTER_MATERIAL` → `65G_MMKGS`** (сталь 65Г!)

### 3. DATABASE (`debug\plm_database.py`)
```
stats · check · validate <draft> · publish <draft> · indexes · vacuum · backup
```
**Публикация — через `engine._publish()`** (бэкап + versioned + атомарная подмена).

### 4. СХЕМА БОЕВОЙ БАЗЫ — 25 ТАБЛИЦ (в `engine.SCHEMA`)
```
НОВЫЕ: items · item_ver · bodies · materials · master_mat · tools ·
       unknown_fields · dim_all · matrices · drawing · components
СТАРЫЕ: snapshots · params · history · links · derived · family · folders ·
        changes · health · props · meta · mass_props · dimensions · features · equations
```

### 5. УНИКАЛЬНОСТЬ (замер: 47 389 файлов → 24 267 имён!)
```
ИЗДЕЛИЕ (item_key = folder + '\' + model)  ← УНИКАЛЬНЫЙ
   └─ ВЕРСИЯ (.prt.N)  └─ ФАЙЛ (path)
КОМПЛЕКТ: .prt + .asm + .drw = ОДНО ИЗДЕЛИЕ!
```

### 6. ПЕРЕКЛЮЧАТЕЛЬ В `engine.do_scan`
```
scanner_new   = False  → старый scan_item (по умолчанию, безопасно)
scanner_extra = True   → доп. таблицы нового сканера
```

## 📊 ПРОВЕРЕНО (боевой тест)
```
2 папки · 19 файлов · 26 840 строк · 0.38 с
items 9 · bodies 17 · materials 14 (STAL_45 · STEEL_40X · 65G) · matrices 1868
```

## 🔴 ГРАБЛИ НОГИ
| # | Грабля | Лечение |
|---|---|---|
| 1 | **V140 == V140** → «обновлений нет» | **поднимать APP_VERSION!** (§6.8) |
| 2 | `make_version_json.py` **стирает notes** | восстанавливать вручную |
| 3 | `re.S` ломает `\xe0\x0a` | не использовать `re.S` |
| 4 | класс `[\xc0-\xff]` не берёт кириллицу | `[\x80-\xff]` |
| 5 | `f8 <N>` бывает многобайтной (`80 90`=144) | читать число целиком |
| 6 | `values` — зарезервировано SQL | переименовать в `vals` |
| 7 | **«мусора» в файлах НЕТ** (закон!) | собирать ВСЁ |
| 8 | **имена произвольны** | смысл — из чисел |

## 🎯 ЧТО ОСТАЛОСЬ
| # | Что |
|---|---|
| 1 | **Полный скан склада** (70 000 файлов) — владелец |
| 2 | Реестр «не разобрано» — 18 пунктов |
| 3 | Оптимизация `unknown_fields` (3.4 мс) |
| 4 | Переключение `scanner_new = True` |

## 🔴 ФАЗА 39 (V142) — ЗАКРЫТИЕ ХВОСТА

### ГЛАВНАЯ ГРАБЛЯ
`scanner_plm.py`/`scanner_write.py`/`plm_database.py` лежали в `debug/`,
а `debug/` в `.gitignore` → НА ШАРУ НЕ ПОПАДАЛИ → `import` падал молча
⇒ доп.таблицы ПУСТЫ, а окно писало «готов».
**ЛЕЧЕНИЕ: файлы ПЕРЕНЕСЕНЫ В КОРЕНЬ.**

### СДЕЛАНО
- Файлы в КОРНЕ (3 шт) · Прогресс обхода (`walk_cb`) · Настройки · V142
- Чистка: db 5.1→1.26 ГБ · debug 69→13 · старое 26→0.2 МБ

### ПРЕВЬЮ (media)
`<папка базы>\media\` · 33 725 файлов · 883 МБ (боевая) + дубль локально
Имя = SHA-256 (дедупликация) · индекс `media_cache.json`
**Владелец: «пусть остаются пока так»** · сжатие НЕ поможет (JPEG/PNG уже сжаты)

### МУСОР НА ШАРЕ (удалить)
`plm_reader_before_patch_*.db` (46 МБ) · `before_{ 20261006 }.db` (46 МБ) ·
`plm_reader_20261028_172441.db` (1280 МБ) · `media_cache.json` (6.5 МБ)
+ НОВОЕ (найдено 30.10 при приёмке): `plm_reader_20261028_184536.db` (1330 МБ) ·
`plm_reader_20261030_143459.db` (1330 МБ) — бэкапы базы, итого мусора ≈ 4 ГБ.

## 🔴 ФАЗА 40 (V142, нога 30.10.2026 вечер) — ПРИЁМКА ЭСТАФЕТЫ + ХВОСТ

### ГЛАВНЫЙ ФАКТ: ШАРА ОТСТАЁТ (задача №1 висит)
```
Z:\PTC\CREO-START\plm_reader\  →  version.json = V134      (локально V142, +8 версий)
scanner_plm.py / scanner_write.py / plm_database.py  →  НЕТ на шаре (Test-Path = False)
Файлы на шаре имеют дату 30.10 14:41, НО нужных модулей в них нет (свежая дата обманчива!)
```
⇒ пока шара не обновлена, скан на Z: даст ПУСТЫЕ `bodies/materials/items` (та же грабля V142).
**Обновлять шару — ТОЛЬКО ВЛАДЕЛЕЦ РУКАМИ** (`SKILL_plm_reader_sync.md`: агентам запускать
`sync_to_share.ps1` ЗАПРЕЩЕНО; живой инцидент 14.10.2026).

### СДЕЛАНО ЭТОЙ НОГОЙ
| # | Что | Файл | Статус |
|---|---|---|---|
| 1 | Боевые модули в МАНИФЕСТ версии (иначе обновление их не привезёт) | `make_version_json.py` | ✅ 25 файлов |
| 2 | Счётчики скана НЕ перетираются на «готов» (`_busy["last"]`) | `plm_toolwin.py` | ✅ синтаксис ОК |
| 3 | Убраны дубли боевых модулей из `debug/` (13 → 10 файлов, бэкап в `Старые правила`) | `debug/` | ✅ |
| 4 | git: commit `20e4514` + push в origin (tools) | — | ✅ `master...origin/master` |

### ПРОВЕРЕНО С ДИСКА
`version.json` V142 · 25 файлов (в т.ч. 3 модуля) · `debug/` 10 файлов ·
`db/plm_reader.db` 1249.6 МБ · `git ls-files` = модули В КОРНЕ ✅

### ГРАБЛИ ПРИЁМКИ
- Пути в `SKILL_index.md` битые: `repo\tools\agent\plm_reader` НЕ существует → реально `D:\AI\tools\agent\plm_reader`.
- Сводка ноги (`repo` = `431a47c`) разошлась с фактом (сейчас `211bc6a`) — **проверять git с диска**.

## 🔴🔴 ФАЗА 41 (V143, 30.10.2026 вечер) — РАЗБОРЧИВЫЕ СВЯЗИ + ГРАФ-ПОСТРОИТЕЛЬ

### ЗАКОН ВЛАДЕЛЬЦА ЭТОЙ НОГИ (дословно)
```
«связи должны быть разборчивыми: зеркальное отражение / булевые операции / наследование…
 ну может только более понятно» + «предложи ХОРОШИЕ варианты, чтобы было понятно, эстетично, красиво»
«ГРАФ-построитель по единой базе по системе ЧИТАЕТ ВСЁ, ПИШЕТ ТОЛЬКО В СВОЁ.
 Делает полный граф связей всей базы. Далее ХТМЛ окно подключить к этой базе и окно ПЛМ ридера»
«связи и графсвязи уже есть, единая база данных, иных связей нет и быть не может.
 И ХТМЛ окно должно не заново всё строить, а с нужными настройками просто выводить»
«нужен способ обновлять после скана и связи, и графсвязи» + «настройки все в одном месте settings»
```

### СДЕЛАНО (7 пунктов, всё проверено живым прогоном)
| # | Что | Файл |
|---|---|---|
| 1 | **СЛОВАРЬ ВИДОВ** `KINDS`(structure/inherit/derive/copy/variant) + `DIRS`(down/up/base) — единый источник подписей/знаков/цветов | `plm_links.py` |
| 2 | **ДОСТРОИТЕЛЬ**: достраивает ВСЕ виды своим обратным видом (6 видов вместо 2) | `plm_build_links.py` |
| 3 | **ГРАФ-ПОСТРОИТЕЛЬ** `plm_graph_build.py` — читает базу, пишет ТОЛЬКО в свои таблицы | новый файл |
| 4 | **Таблицы графа** `graph_nodes`/`graph_edges`/`graph_metrics` в SCHEMA | `engine.py` |
| 5 | **HTML читает готовый граф** (`collect_from_graph_db`) — 0.4 с вместо минут | `plm_graph.py` |
| 6 | **Стили линий по видам** + легенда (штрих/пунктир/точка — вид виден и без цвета) | `plm_graph_page.html` |
| 7 | **АВТООБНОВЛЕНИЕ ПОСЛЕ СКАНА** + **прогресс обхода** (`walk_cb` сквозь всю цепочку) | `engine.py`, `plm_toolwin.py` |

### ЗАМЕРЫ (живые, 30.10.2026)
```
ДОСТРОЙКА (было 2 вида → стало 6):
  входимость 4626 · обратное исполнение 15379 · обратное дерево PLM 2099
  обратная копия 11 · обратная производная 2        (повторный запуск → {} — идемпотентно!)
ГРАФ:  узлов 24266 · рёбер 86450 → 107546 за 0.4 с
ВИДЫ:  structure 50110 · inherit 24054 · variant 15497 · copy 14263 · derive 3622
УЗЛЫ:  деталь 19028 · чертёж 3719 · сборка 1361 · мануфактуринг 158
ПРЕВЬЮ: 18365 узлов (индекс по СТВОЛУ имени — любая версия файла)
HTML читает граф: 0.30–0.42 с (папка Z: — сеть, без чтения файлов Creo)
```

### НАСТРОЙКИ (добавлены в ОБЩИЙ реестр `plm_settings.SETTINGS_SPEC`, группа СБОРКА)
```
post_scan_build_links = true   → после скана достраивать связи
post_scan_build_graph = true   → после скана строить граф
settings\settings.json (единственное место настроек)
```

### ГРАБЛИ ЭТОЙ НОГИ
1. **`media_cache.json` живёт РЯДОМ С АКТИВНОЙ БАЗОЙ**, не в папке инструмента → иначе превью 0 (`_media_cache_path` теперь считает от `active_db()`).
2. **Превью привязано к ВЕРСИИ файла** (`.1`/`.4`): узел брал «самый свежий по размеру» путь без превью → нужен индекс по СТВОЛУ имени.
3. **Циклический импорт** `plm_settings ↔ plm_reader` (предсуществующий, не от этой ноги): `import plm_settings` напрямую падает; `engine`/`plm_graph_build` работают.
4. **`walk_cb` не доходил из окна**: `scan_to_base` его не принимал вовсе → окно висело «ищу файлы…» молча (проверено 70 000 файлов).

### ЧТО ОСТАЛОСЬ
| # | Что | Приоритет |
|---|---|---|
| 1 | **Владелец: обновить шару V144** → скан → проверить bodies/materials/items | 🔴 ВЫСОКИЙ |
| 2 | Окно ПЛМ: блоки «⬇ Состав / ⬆ Входит в / ↺ Основа» (показ по видам) | средний |
| 3 | Реестр «не разобрано» — 18 пунктов | средний |
| 4 | Циклический импорт `plm_settings ↔ plm_reader` — разорвать | средний |
| 5 | Мусор на шаре ≈ 4 ГБ | низкий |

## 🔴 ФАЗА 42 (V144, 30.10.2026) — HTML ЗАРАБОТАЛ (3 живых бага найдены и вылечены)

### 🔴 ГЛАВНОЕ: HTML НЕ ВЫПУСКАЛСЯ ВООБЩЕ — нашлись 3 бага подряд
```
баг 1: `TypeError: cannot use 'list' as a dict key` — я (агент) заполнял `nodes[m]["o"]/["n"]`
        кортежами, а `build_html` сам раскладывает связи из `edges` (out_/in_ по from/to).
        ЛЕЧЕНИЕ: не заполнять `o`/`n` вообще.
баг 2: `ValueError: path is on mount 'Z:', start on mount 'D:'` — `os.path.relpath(media, HERE)`
        падает, когда превью на ШАРЕ, а инструмент на D:. ЛЕЧЕНИЕ: try/except → абсолютный путь.
баг 3: `selfcheck` отбивал страницу: «неподставленный литерал __OPTION__». Причина НЕ в коде:
        это ЧАСТЬ ИМЕНИ МОДЕЛИ из базы (`CHIP_CONVEYOR__OPTION__ST30--13` — 64 модели, 448 связей).
        ЛЕЧЕНИЕ: литералы проверяем ТОЛЬКО в КОДЕ JS (строки данных вырезаем).
```
**БЫЛО:** ПДМ-Консоль «собираю базу…» → страница НЕ выпускалась (владелец: «хтмл так и не открывается»).
**СТАЛО:** `plm_graph.main()` → **rc=0 за 1.5 с**, `CREO_GRAPH.html` 1203 КБ, `selfcheck: ОШИБОК НЕТ`.

### ЕЩЁ ПОЧИНЕНО
- `media` теперь берётся РЯДОМ С АКТИВНОЙ БАЗОЙ (шара), не из папки инструмента.
- Статус «база обновлена на **другой машине**» → «база обновилась **на складе** (имя)»: прежняя
  формулировка была ДОГАДКОЙ (владелец: «её нет, фрезер4 — мой комп»).
- Версия: `V143.1` НЕ распознаётся `make_version_json` (регекс ждёт целое) → **V144**.

### ЖИВЫЕ ЦИФРЫ АКТИВНОЙ БАЗЫ (Z:, 30.10 15:26)
```
snapshots 47394 · links 115067 (выросло — достройка сработала!) · derived 50506
graph_nodes 24266 · graph_edges 107546   ← ГРАФ ПОСТРОЕН В БАЗЕ
```

### ЧТО ЧИТАЕТ КАЖДАЯ ВКЛАДКА ОКНА (ответ владельцу, доказано чтением кода)
```
ВЕРХ (Проводник/Дерево/Таблица/Обзор/Карта/Река)  → единая база (snapshots/links/derived)
НИЗ:
  Родословная      → база (родословная по связям)
  Дерево связей    → база: FROM links / FROM derived (стр. 1864, 2727–2742)
  Свойства детали  → база (params/dimensions/materials/mass_props)
  Дерево текстом   → engine.plm_down_data/plm_up_data → plm_queries (ЧИТАЕТ базу)
  История файла    → база (changes/history)
  Граф             → _graph_data() → eng.plm_down_data/plm_up_data (ЧИТАЕТ базу, стр. 3367)
  Роза             → база
ИТОГ: ВСЁ окно читает ЕДИНУЮ базу. НО вкладка «Граф» НЕ берёт готовые graph_* — читает
      links/derived «на лету» (можно перевести на graph_edges — задача след. ноги).
```

## 🔴🔴 ФАЗА 43 (V145, 30.10.2026) — ИМЯ ФАЙЛА БЫЛО КОДАМИ (главная загадка ноги)

### 🔴 НАХОДКА: «вместо имени файла выводит не понять что» — ЭТО ИМЯ, ЗАПИСАННОЕ КОДАМИ
```
ФАЙЛ на диске:   _x2_041c043e04340435043b044c_x0.asm.1     ← так назвали ЛИТЕЙЩИКИ
В БАЗЕ (model):  _X2_041C043E04340435043B044C_X0            ← то же, просто заглавными (БАЗА ВЕРНА)
Расшифровка:       041C=М 043E=о 0434=д 0435=е 043B=л 044C=ь  → «Модель»
Другие примеры:  0433=г 0430=а 0439=й 043A=к → «гайка» · 0422=Т 0435=е 043B=л 043E=о → «Тело»
```
⇒ ЭТО НЕ БАГ СКАНЕРА: имя реально такое на диске (UTF-16-коды вместо кириллицы).
⇒ БАГ БЫЛ В ПОКАЗЕ: человек видел коды, а не «Модель/гайка/Тело».

### ЛЕЧЕНИЕ: ДЕКОДЕР В ЕДИНОМ СЛОВАРЕ
```
plm_links.decode_name_codes(имя) → (расшифровка, менялось_ли)   # UTF-16-коды → кириллица
plm_links.pretty_name(имя)      → «Код → Расшифровка»           # для ПОКАЗА
ПРАВИЛО: меняем ТОЛЬКО если получилась кириллица; обычные имена НЕ трогаем.
ПРОВЕРЕНО: `_X2_043304300439043A0430_X0__X` → `_X2_гайка_X0__X` · `din931` → `din931`
```
Подключено: окно (`_show_val` — колонки «Файл»/«Модель») + HTML (`nm` в `collect_from_graph_db`).

### ЕЩЁ В ЭТОЙ НОГЕ
| # | Что | Проверка |
|---|---|---|
| 1 | **`has_media` из `media_cache.json`** (было 0 у ВСЕХ!) | ✅ **18047** узлов с превью |
| 2 | **Вид связи в графе ОКНА** (`graph_edges.kind`) — было только down/up/der | ✅ структура/наследование/… |
| 3 | Градация скана ЕСТЬ: без галочки неизменённые ПРОПУСКАЮТСЯ (`size`+`mtime`, стр. 2572) | ✅ доказано чтением |

### ПОЧЕМУ БЫЛО «0 связей» У МОДЕЛИ С КАРТИНКОЙ
Модель в базе = `_X2_..._X0__3-1483` (3 ребра ✅), а в показе имя теряло вид → искался другой
ключ. После декодера показ и данные согласованы (в окне «Файл» = «Код → Расшифровка»).

## 🔴🔴 ФАЗА 44 (V145, 30.10.2026) — ОКНА HTML БЫЛИ ПУСТЫ (корневой баг найден)

### 🔴 ПРИЧИНА: КЛЮЧ `"n"` ЗАНЯТ ДВАЖДЫ (имя vs список соседей)
```
В `collect_from_graph_db` узел нёс  "o": [], "n": []           ← соседи (мой формат)
А `build_html` и `_merge` читают    nodes[x]["n"] КАК ИМЯ      ← ожидание формата
⇒ `_src = nodes[m].get("n")` = ПУСТО → `_is_physical("", …)` = False
⇒ ВСЕ связи «Состава»/«Куда входит» отбрасывались → окна ПУСТЫ, хотя в базе связи ЕСТЬ
   (владелец: «внизу должен строиться графсвязей, окна пустые, подписей нет»)
```

### ЛЕЧЕНИЕ (3 правки, все в `plm_graph.py`)
| # | Что | Было → стало |
|---|---|---|
| 1 | узел НЕ создаёт `o`/`n` | `"o": [], "n": []` → ключи убраны вовсе |
| 2 | имя берётся из `"nm"` | `nodes[m].get("n")` → `nodes[m].get("nm")` |
| 3 | `derived` = законная связь | в `_phys_pairs` добавлены пары из `derived` (обе стороны) |
| 4 | все виды идут в Состав | `_phys` = ВСЕ рёбра (было только `channel != "inherit"`) |
| 5 | направление по `dir` | `dir="up"` → «Куда входит», прочее → «Состав» |

### ЗАМЕР (живая страница, 30.10.2026)
```
БЫЛО:  узлов с непустым o: 0        ← окна пустые
СТАЛО: узлов с непустым o: 15935 · n: 15910
0_005 o = [[1203,"inherit",1] …]    ← связи видны
HTML: rc=0, страница 2933 КБ (порции 6253 КБ), выпуск ~1.5 с
```

### ЕЩЁ В НОГЕ
- **ДЕКОДЕР ИМЁН-КОДОВ** (`plm_links.pretty_name`): `_x2_0433..._x0` → `_X2_гайка_X0`. В окне и HTML.
- `has_media` из `media_cache.json` (было 0 у всех) → **18 047** превью.
- Вид связи в графе ОКНА (`graph_edges.kind`) — structure/inherit/derive/copy/variant.

## 🔴 ФАЗА 45 (V146, 30.10.2026) — HTML-ГРАФ: ЗУМ, ПАНОРАМИРОВАНИЕ, ПУТЬ СТРАНИЦЫ

### 🔴 ГЛАВНОЕ: страница писалась в `D:`, а открывалась с `Z:` → «графа нет»
```
DST = <папка МОДУЛЯ>\CREO_GRAPH.html     ← БЫЛО: при запуске из D:\AI\tools\... писалось на D:
Ярлык владельца открывает:  Z:\PTC\CREO-START\plm_reader\CREO_GRAPH.html
⇒ свежая страница ложилась на D:, а открывалась СТАРАЯ с шары
   (владелец: «в следующий раз окно ХТМЛ открыл — графа нет», «связи пустые»)
ЛЕЧЕНИЕ: `dst_path()`/`data_js_path()` — считаются В МОМЕНТ ВЫПУСКА:
   корень инструмента от активной базы (`<папка базы>\..`).
ПРОВЕРЕНО: страница (2998 КБ) и порции (6540 КБ) легли в Z:\PTC\CREO-START\plm_reader\
```
⚠️ `DST`/`DATA_JS` НЕ пересчитывать на импорте модуля — только функциями при вызове.

### ЗУМ + ПАНОРАМИРОВАНИЕ (владелец: «скрол не уменьшает граф» + «если линии вылезают — двигать»)
```
ЗУМ:      Ctrl + колесо (обычное колесо = СКРОЛЛ, привычно) · кнопки [+][−][сброс]
          масштаб 0.2…4.0, `transform: scale()` на обёртке #gwrap
ПАНОР:    тянуть мышью по пустому месту (левая) — не мешает КЛИКУ по узлу
          (если курсор на .nd — это переход, а не сдвиг)
СБРОС:    возвращает и масштаб, и сдвиг
ПРОВЕРЕНО: bindZoom/панорамирование/gwrap в странице, selfcheck: ОШИБОК НЕТ
```

### РАСКРАСКА СТРЕЛОК ПО ВИДАМ — ПОДТВЕРЖДЕНА РАБОЧЕЙ
```
CLR: 8 ключей (main-down/up, deep-down/up, inherit, derive, copy, variant)
в данных порций: structure · copy · inherit · derive   ← виды доходят до страницы
стиль: сплошная · пунктир · штрих-точка · двойная · точка (видно и БЕЗ цвета)
```

### ГРАБЛИ ФАЗЫ 45
1. **Путь вывода страницы — от АКТИВНОЙ базы**, не от папки модуля (иначе «немые» старые файлы).
2. **Не кэшировать путь на импорте** — `DST` вычислять функцией в момент выпуска.
3. **Обычное колесо оставить СКРОЛЛОМ**, зум — на Ctrl (иначе ломается привычное поведение).

## 🔴🔴 ФАЗА 46 (V147, 30.10.2026) — ПОЛНАЯ ПРИЁМКА: НАЙДЕНЫ И ИСПРАВЛЕНЫ ОШИБКИ ВСЕХ УЗЛОВ

### 🔴 ГЛАВНАЯ: HTML ПУСТ — `SyntaxError: Identifier 'cols' has already been declared`
```
В `draw()` объявлялся `const cols` ДВАЖДЫ (моя правка добавила новый, не убрав старый)
⇒ ВЕСЬ скрипт не выполнялся ⇒ страница ПУСТАЯ («теперь пусто всё»)
ЛЕЧЕНИЕ: старую строку убрать; в шаблоне ровно ОДНО объявление `cols`.
ПРОВЕРЕНО: выпуск rc=0 за 2.0 с, selfcheck: ОШИБОК НЕТ, узлы и зум в странице.
```

### 🔴 СВЯЗИ: УБРАН МУСОР (материалы/свойства лезли как модели)
```
ДОКАЗАНО ЗАМЕРОМ:  STEEL / MMKGS_PART_SOLID / LINEAR  → 0 файлов на складе  ⇒ это НЕ модели
                  450_0145_00_001                      → 3 файла            ⇒ ИЗДЕЛИЕ (оставляем!)
ПРАВИЛО ФИЛЬТРА: режем ТОЛЬКО «чистые» имена материалов/свойств;
   `450_0145_00_001_steel` — ИЗДЕЛИЕ (номер-префикс), НЕ режем.
ЗАМЕР:  мусорных рёбер 46 → 7 (7 — это реальные варианты `…_steel`, `…_WRK_01`)
        рёбра PSB: 46 → 16 · граф: 107546 → 102729
```

### ⚠️ ОТКАЗ ОТ ПРОВЕРКИ ДУБЛЕЙ `const/let` в selfcheck (ЛОЖНЫЕ СРАБАТЫВАНИЯ)
```
Три подхода (по числу вхождений · по отступу · по уровню `{}`) — ВСЕ ложно ругались на
`c`,`k`,`v`,`el` (одноимённые `const` в РАЗНЫХ функциях и блоках — это ЗАКОННО) и БЛОКИРОВАЛИ
выпуск рабочей страницы. Проверка убрана: вред > польза. Парсера JS в доме НЕТ (node не установлен).
```

### ПРИЁМКА ВСЕЙ СИСТЕМЫ (скрипт отчёта, 30.10.2026)
```
1. БАЗА:       snapshots 47394 · links 115067 · derived 50506 · graph_* 102729  ✅
2. СВЯЗИ:      102729 рёбер · виды structure/inherit/variant/copy/derive       ✅
3. ГРАФ:       узлов 24266 · рёбер 102729 за 1.0 с                             ✅
4. HTML:       выпуск rc=0 за 2.0 с · selfcheck чист · зум · сжатие уровней     ✅
```

### ГРАБЛИ ФАЗЫ 46
1. **Правку добавлять, УБИРАЯ старую строку** — иначе дубль `const` и МЁРТВЫЙ скрипт.
2. **`selfcheck` не может точно ловить дубли JS** без парсера — не делать «умную» проверку вслепую.
3. **Материал ≠ модель:** критерий — ЕСТЬ ли имя на складе (`snapshots`), а не вид имени.
4. **Проверять, что видит владелец:** пустая страница была из-за SyntaxError, а не данных.

## 🔴 ФАЗА 47 (V148, 30.10.2026) — ГРАФ ВОЗВРАЩЁН К РЕШЕНИЮ 28.10 (понравившемуся)

### ИСТОЧНИК СРАВНЕНИЯ: `Z:\PTC\CREO-START\plm_reader.rar` (1280 МБ, снимок 28.10.2026)
```
Извлечено (7-Zip):  plm_graph.py (74 КБ) · plm_graph_page.html (64 КБ) · CREO_GRAPH.html (5.1 МБ)
Понравившееся решение (28.10): 6 ЦВЕТОВ связей + СТРЕЛКИ (marker-end), ОБЫЧНЫЙ СКРОЛЛ
```

### ВЛАДЕЛЕЦ: «и это, и всё же граф строился красивее и продуманнее вроде. и да стрелки были!»
```
ВОЗВРАЩЕНО:
   CLR = 6 ключей: main-down(#4ec97a) · main-up(#4ea8e0) · deep-down(#2f7a4a) ·
                   deep-up(#2f5a8a) · inherit(#d8b74a) · copy(#a97cd8)
   СТРЕЛКИ: marker-end + marker с наконечником `M0 0 L10 5 L0 10 z` (как было)
   СКРОЛЛ: обычный (штатный `overflow:auto` у #graph), БЕЗ зума колесом и БЕЗ панорамирования
   ОСТАВЛЕНЫ только кнопки масштаба [+][−][сброс] (не мешают привычному скроллу)
УБРАНО (мои «улучшения», которые владелец не просил):
   штрихи stroke-dasharray (сплошные линии, как было) · Ctrl+колесо · тянуть мышью
```

### ПРОВЕРЕНО (живой выпуск)
```
HTML rc=0 за 1.98 с · selfcheck: ОШИБОК НЕТ · стрелки: есть · 6 цветов: все
панорамирование: НЕТ · колесо: НЕТ · страница: Z:\PTC\CREO-START\plm_reader\CREO_GRAPH.html
```

### ГРАБЛИ ФАЗЫ 47
1. **Снимок в `.rar` = эталон владельца** — сравнивать с ним, а не «улучшать по-своему».
2. **Инструмент распаковки в доме:** `C:\Program Files\7-Zip\7z.exe` (в PATH нет — вызывать полным путём).
3. **Не добавлять механизмы, о которых не просили** (зум/панор) — они ЛОМАЛИ привычное поведение.

## 🔴🔴 ФАЗА 48 (V149, 01.11.2026) — ЦВЕТА И СТРЕЛКИ В ГРАФЕ: НАЙДЕНА ПРИЧИНА

### ВЛАДЕЛЕЦ: «нет разного цвета линии, стрелок нет… вообще ничего не приведено!!!»
```
🔴 КОРЕНЬ: НЕСОВПАДЕНИЕ ИМЁН ВИДОВ.
   В ДАННЫХ (`ND[x].o`, порции) виды приходят КОДАМИ:
      structure 9623 · inherit 45187 · derive 12072 · copy 28798 · variant 38
   А `edgeKind()` искала РУССКИЕ слова («копия», «заготовка») и возвращала `child`/`parent`.
   `CLR` знал только `main-down`/`deep-up`/`inherit`/`copy` ⇒
      ⇒ для рёбер `structure`/`derive`/`variant` КЛЮЧА НЕ БЫЛО
      ⇒ цвет серый (по умолчанию) · маркер-стрелка не находился (`url(#ar-structure)` без маркера)
```

### ЛЕЧЕНИЕ (2 правки в `plm_graph_page.html`)
```
1. `CLR` ДОПОЛНЕН видами из данных: structure · derive · variant (итого 9 ключей)
     structure #4ec97a · main-down #4ec97a · main-up #4ea8e0 · deep-down #2f7a4a ·
     deep-up #2f5a8a · inherit #d8b74a · copy #a97cd8 · derive #e0a030 · variant #d97a9b
2. `edgeKind()` возвращает КОД ВИДА КАК ЕСТЬ (он же ключ CLR); русские слова — только
   для совместимости со старыми базами.
```

### ПРОВЕРЕНО (живой выпуск)
```
выпуск rc=0 за 2.00 с · страница 2955 КБ
ЦВЕТА: 9 ключей · видов БЕЗ цвета: НЕТ (все покрыты)
СТРЕЛКИ: `for (const k of Object.keys(CLR))` создаёт маркер для КАЖДОГО вида,
         `marker-end="url(#ar-<вид>)"` привязан к каждому ребру
```

### ГРАБЛИ ФАЗЫ 48
1. **Ключ данных ≠ ключ показа:** вид связи в базе — КОД (`structure`/`derive`), а показ
   ожидал другое имя. Любое расхождение = «серые линии без стрелок» (тихая поломка).
2. **Проверять СТЫК данных и отрисовки:** искать `виды в данных` vs `ключи CLR` — не глазами.
3. **Стрелки создаются в JS при выполнении** — в статике HTML их не «увидеть» регексом;
   проверять наличие ГЕНЕРАТОРА маркеров и `marker-end`.

## 🔴🔴 ФАЗА 49 (V150, 01.11.2026) — ЛИНИИ ОДНОГО ЦВЕТА: НАЙДЕНО И ИСПРАВЛЕНО

### ВЛАДЕЛЕЦ: «линии одного цвета»
```
🔴 КОРЕНЬ: жёсткий список в отборе:
   const SPECIAL = (role === "inherit" || role === "derive" || role === "copy" || role === "variant");
                                ↑ `structure` ЗДЕСЬ НЕ БЫЛО
   `structure` — САМЫЙ ЧАСТЫЙ вид (9623 ребра из ~95 000) ⇒ все они уходили в
   `main-down`/`main-up`/`deep-down`/`deep-up` = 4 ключа на 2 направления
   ⇒ ЛИНИИ ВЫГЛЯДЕЛИ ОДНОЦВЕТНЫМИ (главный вид + направления сливались).
```

### ЛЕЧЕНИЕ (1 строка, но системная)
```
const k = CLR[role] ? role : (main ? "main-" + dir : "deep-" + dir);
```
⇒ ЛЮБОЙ вид, известный `CLR`, идёт СВОИМ ключом. Список больше НЕ дублируется жёстко —
источник один (`CLR`). Теперь добавление вида в `CLR` автоматически даёт ему цвет и стрелку.

### РЕЗУЛЬТАТ (проверено эмуляцией на данных)
```
structure  9 623  → #4ec97a (зелёный)
inherit   45 187  → #d8b74a (жёлтый)
derive    12 072  → #e0a030 (оранжевый)
copy      28 798  → #a97cd8 (фиолетовый)
variant       38  → #d97a9b (розовый)
разных цветов у рёбер: 5   (было: один)
```

### ГРАБЛИ ФАЗЫ 49
1. **Жёсткий список видов = мина:** при добавлении нового вида (structure/derive) он молча
   выпадает из раскраски. Источник должен быть ОДИН (`CLR`), а не список-дубль.
2. **Проверять «один цвет» эмуляцией:** сопоставить виды данных с ключами цветов и посчитать
   СКОЛЬКО разных цветов получится — а не смотреть глазами на картинку.

## 🔴 ФАЗА 50 (V151, 01.11.2026) — «ЛИНИИ ОДНОГО ЦВЕТА»: РАЗОБРАНО ДО КОНЦА

### ВЛАДЕЛЕЦ: «в одной сборке разноцветные, в другой одни зелёные — почему?»
```
ОТВЕТ ФАКТОМ (замер по graph_edges):
  ST-30-35Y_XT_2009-2019_1  → 362 ребра, ВСЕ вид `structure`   ⇒ один цвет — ВЕРНО
  DGK-STANDART-02-04        → 155 рёбер вида `copy`            ⇒ один цвет — ВЕРНО
  INSERT-STP-S1             → mix structure+inherit+copy+derive ⇒ 4 цвета
⇒ ЭТО НЕ БАГ: цвет = ВИД СВЯЗИ. У сборки из одних деталей вид один (состав).
  Разные цвета появляются там, где у модели есть и наследования, и копии, и производные.
```

### УЛУЧШЕНИЕ (чтобы «зелёная сборка» не была однотонной)
```
`structure` получает ОТТЕНКИ по направлению и глубине:
   main-down #4ec97a (прямые дети, зелёный)
   deep-down #2f7a4a (глубже, тёмно-зелёный)
   main-up   #38b6c8 (прямые родители, бирюзовый)
   deep-up   #2f5a8a (глубже, тёмно-синий)
Содержательные виды (inherit/copy/derive/variant) — по-прежнему СВОЙ цвет.
КОД: `COLORED = (inherit|copy|derive|variant)`; остальное → main/deep по глубине.
ПРОВЕРЕНО: выпуск rc=0 за 1.99 с · 8 разных цветов в CLR · selfcheck чист.
```

### ГРАБЛИ ФАЗЫ 50
1. **Один вид связи = один цвет — это правильно**, не «поломка». Не «разноцветить» в ущерб смыслу.
2. **Сначала ЗАМЕР по данным** (какие виды у модели), потом выводы — иначе гоняешься за призраком.

## 🔴🔴 ФАЗА 51 (V152, 02.11.2026) — СВЯЗИ ИСПОЛНЕНИЙ НЕ ПОКАЗЫВАЛИСЬ: ДВЕ ПРИЧИНЫ

### ВЛАДЕЛЕЦ: «так и не показывает связи исполнений!» (у `DIN912`: карточка знает про исполнения, а граф — нет)
```
ПРИЧИНА 1 — ФИЛЬТР V134 ОТБИВАЛ `family` (это И ЕСТЬ исполнения!)
  в `build_html`: `WHERE source ... NOT IN ('mentions','family')` → связи исполнений
  считались «нефизическими». ЗАМЕР: у `DIN912` 1375 variant-рёбер, «физических» из них 0.
ПРИЧИНА 2 — УЗЛОВ-ЦЕЛЕЙ НЕ БЫЛО В ГРАФЕ
  граф строил узлы ТОЛЬКО из `snapshots` (файлы). Исполнения (`DIN912-M4X20`) — ВИРТУАЛЬНЫЕ,
  файлов нет ⇒ узла нет ⇒ ребро некуда вести (замер: `DIN912-M` в nodes = False).
```

### ЛЕЧЕНИЕ
```
1. `plm_graph.py`: в «физические» пары больше НЕ исключаем `family` (только `mentions` — шум).
2. `plm_graph_build.py`: узлы-ЦЕЛИ РЁБЕР добавляются из `graph_edges` (виртуальные, без файла).
3. `settings.json`: лимиты графа подняты — page_nodes 60 000→120 000, children_max 60→200,
   nodes_max 400→1000, depth 4→5 (иначе хвост не влезал).
```

### РЕЗУЛЬТАТ (живой выпуск)
```
variant в данных страницы:  39 → 13 195   ✅ СВЯЗИ ИСПОЛНЕНИЙ ПОКАЗЫВАЮТСЯ
узлов в графе:              24 266 → 76 811  (virtual-исполнения)
variant-рёбер с узлом-целью: 0 → 15 422 / 15 422 (100%)
выпуск rc=0 за 3.0 с · selfcheck: ОШИБОК НЕТ
```

### ГРАБЛИ ФАЗЫ 51
1. **«Не физическая связь» ≠ «не связь»:** `family` (исполнения) — законная связь; фильтр V134
   был поставлен против шума, но заодно убил исполнения. Проверять, ЧТО именно отсеиваешь.
2. **Узлы графа не только из `snapshots`:** виртуальные объекты (исполнения семейств) файлов не
   имеют — их надо добавлять ИЗ РЁБЕР, иначе «связь есть, а показать нечего».
3. **Лимиты — тихий убийца:** подняв число узлов (24k→77k), сразу упёрлись в `graph_page_nodes`.

## 🔴🔴 ФАЗА 52 (V153, 02.11.2026) — ЧЕТЫРЕ ДЕФЕКТА HTML РАЗОМ

### ВЛАДЕЛЕЦ: «состав/куда входит — разная фигня (числа), параметры пусто, изменения пусто, история пусто, картинки пропали»

| # | Дефект | Причина (факт) | Лечение |
|---|---|---|---|
| 1 | **Состав/входимость — числа** | мой V152-код добавил ВСЕ цели рёбер как узлы, включая мусорные имена-числа (`232306110`, `0` — 12 734) | виртуальные узлы ТОЛЬКО для `variant` (исполнений) + отсев чисто числовых |
| 2 | **ПАРАМЕТРЫ МОДЕЛИ — пусто** | `collect_from_graph_db` НЕ читал `arch_dims` | читаем `arch_dims` → `dm` |
| 3 | **ИЗМЕНЕНИЯ ПАРАМЕТРОВ — пусто** | НЕ читал `arch_dim_ch` | читаем `arch_dim_ch` → `dch` |
| 4 | **ИСТОРИЯ ИЗМЕНЕНИЙ — пусто** | НЕ читал журнал `changes` | читаем `changes` → `h` |
| 5 | **Картинки пропали** | следствие #1: узлы-мусор вытеснили нормальные из страницы | после отсева мусора превью вернулись |

### РЕЗУЛЬТАТ (живой замер)
```
узлов в графе: 76 811 → 39 467 (мусор убран), виртуальных 15 201 (только исполнения)
с ПАРАМЕТРАМИ (dm):            10 321 моделей   ✅
с ИЗМЕНЕНИЯМИ параметров (dch):  8 850 моделей   ✅
с ИСТОРИЕЙ файла (h):           21 665 моделей   ✅
в порциях страницы с параметрами: 9 296          ✅
превью: 18 047 (на месте)                        ✅
выпуск rc=0 · selfcheck: ОШИБОК НЕТ
```

### ГРАБЛИ ФАЗЫ 52
1. **Быстрый путь пока (`collect_from_graph_db`) обязан читать ВСЁ, что читал старый** —
   иначе «переключились на быстрое» = «потеряли параметры/историю» (тихая регрессия).
2. **Не добавлять узлы из рёбер «всё подряд»:** в связях есть мусорные имена (числа) —
   фильтровать по смыслу (буквы в имени, не служебное).
3. **Одна правка может сломать три других:** виртуальные узлы вытеснили превью из страницы.

## 🔴🔴 ФАЗА 53 (V154, 02.11.2026) — ВЫПОЛНЕНЫ ШАГИ A, B, C, D

### ПРЕДЫСТОРИЯ: сообщение «помощника» проверено фактами — 5 из 12 пунктов НЕ подтвердились
```
ПОДТВЕРДИЛОСЬ:  1 206 слипаний имён (4 575 связей) · mass_props/bodies пусты · mentions 39%
ОПРОВЕРГНУТО:   mojibake (0 следов) · фантомные drawing (0) · BOM ×2 (5749=5749) ·
                ON CONFLICT/MEMORY (нет в коде) · «граф 2 разрушен» (33 386 наследований есть)
ОШИБКА ПОМОЩНИКА: «20 787 дублей — мусор, схлопнуть» — это ВСТРЕЧНЫЕ рёбра (down+up);
                схлопывание в SQL УНИЧТОЖИЛО БЫ направление.
```

### ШАГ A — склейка встречных рёбер (идея из шаблона помощника, реализация ИСПРАВЛЕНА)
```
ФАКТ: 20 787 пар рисовались ДВАЖДЫ (down + up) → «двойные линии» на экране.
ШАБЛОН ПОМОЩНИКА: ключ = (from,to) БЕЗ kind ⇒ склеил бы РАЗНЫЕ виды (structure+inherit) — ПОТЕРЯ ВИДА.
НАШЕ: ключ = (min, max, KIND) + двусторонняя стрелка (marker-start + marker-end, маркер `arb-`).
ВАЖНО: в БАЗЕ ничего не меняли — 20 787 строк ОСТАЛИСЬ (они несут направление!).
```

### ШАГ B — масса/тела/материалы: ДВЕ живые ошибки
```
ОШИБКА 1 (главная): `engine.py` звал `scanner_plm.scan_item_new(path)` — БЕЗ обязательного
   `feat_dict` ⇒ ВСЕГДА `TypeError: missing 1 required positional argument` ⇒ исключение
   МОЛЧА глоталось в `except` ⇒ `_boxes=None` ⇒ `write_item` НЕ вызывался ⇒ таблицы
   `bodies`/`materials`/`items`/`features`/`dimensions` ПУСТЫ (замер: 0 строк в каждой).
   ЛЕЧЕНИЕ: `scan_item_new(path, FEATTYPE)`. ПРОВЕРЕНО: ящиков 17, bodies=1, params=1148.
ОШИБКА 2: ДВЕ таблицы `materials` в ОДНОЙ SCHEMA (с `mtype`/`density` И с `n_props`/`system`) —
   SQLite создавал ПЕРВУЮ ⇒ `scanner_write` падал `no column named n_props`.
   ЛЕЧЕНИЕ: колонки ОБЪЕДИНЕНЫ + МИГРАЦИЯ `ALTER TABLE materials ADD COLUMN` в `connect()`.
ПРОВЕРЕНО ЖИВЬЁМ: bodies=1 · materials=1 · items=1 · колонки содержат n_props ✅
```

### ШАГ C — `mentions` (39% базы)
```
НАСТРОЙКА `write_mentions` (реестр SETTINGS_SPEC, группа СКАН):
   TRUE (по умолчанию) — писать как было; FALSE — не писать (база легче на 40%).
⚠️ Поведение по умолчанию НЕ изменено — нужно решение владельца.
```

### ШАГ D — слипание имён (1 206)
```
ЗАМЕР: `PSB` — 17 файлов в 14 РАЗНЫХ папках, но ОДИН узел графа; 16 рёбер от всех вместе.
ЭТАП 1 (сделан): папка ПОКАЗЫВАЕТСЯ в карточке (`"dir": folder`) — одноимённые различимы.
ЭТАП 2 (НЕ делался): ключ (папка+имя) в `links` — ломает окно/достройку/граф/HTML (55 мест),
   требует отдельной ноги. Пока не трогаем.
```

### ПРИЁМКА (живой прогон)
```
[ШАГ A] Lmerged ✅ · маркер arb- ✅ · marker-start ✅
[ШАГ B] bodies=1 · materials=1 · items=1 · n_props в колонках ✅
[ШАГ C] write_mentions в настройках и в engine ✅
[ШАГ D] папка в карточке ✅
[HTML]  rc=0 за 5.2 с · selfcheck: ОШИБОК НЕТ
```

### ГРАБЛИ ФАЗЫ 53
1. **`except` без лога глотает КРИТИЧНУЮ ошибку:** `TypeError` жил незамеченным → таблицы
   пусты молча. Ошибку видели только когда вызвали функцию НАПРЯМУЮ.
2. **Две `CREATE TABLE` с одним именем в одной SCHEMA** — SQLite берёт ПЕРВУЮ, вторая мертва.
3. **`CREATE TABLE IF NOT EXISTS` НЕ меняет существующую таблицу** — нужна миграция `ALTER`.
4. **Склейку делать в ПОКАЗЕ, не в базе** — встречные рёбра несут направление (мусор ≠ дубли).

## 🔴 ФАЗА 54 (V155, 02.11.2026) — СКАН «ЗАСТРЕВАЛ» + ОДНОИМЁННЫЕ НЕ РЯДОМ

### ВЛАДЕЛЕЦ: «сколько раз сканируешь, всегда одно и то же: 43525 / 59185 · прочитано 0 · 3 с»

**ПРИЧИНА (найдена замером):**
```
`do_scan` коммитил базу КАЖДЫЕ 500 ФАЙЛОВ (`if n % 500 == 0: con.commit()`).
База лежит на ШАРЕ (`Z:`), и с накоплением журнала коммит становился ДОЛГИМ.
Окно показывало одно и то же число (скан шёл, но прогресс не двигался).
ПРОВЕРЕНО: сам файл 43525 (`cilindr-naruja-00.asm.1`) сканируется за 0.04 с —
   зависания НЕТ; участок 43520-43580 прошёл без тормозов.
⇒ «застревание» = ПАУЗА НА КОММИТЕ сетевой базы, а не зависание.
```
**ЛЕЧЕНИЕ:** коммит **по ВРЕМЕНИ** (раз в 10 с) вместо каждого 500-го файла.

### ВЛАДЕЛЕЦ: «одноимённая деталь + обработка + чертёж должны выводиться ВМЕСТЕ»
```
ЗАМЕР: в базе 5 745 моделей имеют И .prt И .asm (напр. `insert-stp-s1.prt/.asm/.drw`).
Список сортировался по `model, path`, но показывается «Файл» (с расширением) ⇒
   визуально одноимённые оказывались в разных местах.
ЛЕЧЕНИЕ: сортировка по ИМЕНИ БЕЗ расширения и версии (`REPLACE(LOWER(model),'.prt','')` …).
ПРОВЕРЕНО: `00-00001792` → [.asm.1, .drw.1, .prt.1] ПОДРЯД ✅ (81 группа в первых 300 строках).
```

### ГРАБЛИ ФАЗЫ 54
1. **Коммит на СЕТЕВОЙ базе по счётчику — тормоз:** почти каждый файл = «пауза» при большом
   журнале. Коммит привязывать к ВРЕМЕНИ.
2. **«Завис» ≠ «виснет»:** сначала надо замерить файл напрямую (0.04 с), потом искать причину.
3. **Сортировка по ключу ≠ сортировка по показываемому:** показ «Файл» с расширением требует
   ключа БЕЗ расширения.

## 🔴🔴 ФАЗА 55 (V156, 02.11.2026) — СВЯЗИ ПО СМЫСЛУ + PRAGMA СЕТЕВОЙ БАЗЫ

### ВЛАДЕЛЕЦ: «в „состав“ выводит список исполнений, а должно быть: у детали — УНАСЛЕДОВАННЫЕ
### (заготовка/отливка), у сборки — подсборки и детали; в „куда входит“ — СБОРКИ + исполнения»
```
ЗАМЕР `DIN94` (деталь): 197 рёбер — ВСЕ вид `variant` (ИСПОЛНЕНИЯ семейства, source='family'),
   + 394 `structure`.
ПРИЧИНА: моя правка V145 `_phys = ВСЕ рёбра` ⇒ `variant` попал в «СОСТАВ» — неверно:
   исполнение — вариант семейства, а НЕ компонент.
ЛЕЧЕНИЕ (V156):
   «СОСТАВ»/«КУДА ВХОДИТ» ← structure (компоненты) + inherit/derive/copy (наследование);
   «ИСПОЛНЕНИЯ СЕМЕЙСТВА» ← variant — ОТДЕЛЬНЫЙ БЛОК (`ov` — исполнения модели, `iv` — она сама).
ПРОВЕРЕНО: блок «Исполнения семейства» в HTML ✅ · в данных `ov`/`iv` ✅ · selfcheck чист.
```

### ВЛАДЕЛЕЦ: «всё равно странное поведение, залипание небольшое на одном и том же месте»
```
ЗАМЕР PRAGMA боевой базы (1366 МБ, шара Z:):
   journal_mode = delete      ← по умолчанию: при commit блокировка + запись на СЕТЬ
   synchronous  = 2 (FULL)    ← commit ЖДЁТ физической записи на шар
   cache_size   = -2000 (2 МБ) ← для 1.3 ГБ базы мало
⇒ каждый commit = ожидание fsync на сетевом диске = «залипание».
ЛЕЧЕНИЕ: WAL + synchronous=NORMAL + cache 64 МБ + temp_store=MEMORY.
ПРОВЕРЕНО: journal_mode=wal · synchronous=1 · cache=-65536 · COMMIT 0.005 с → 0.000 с.
БЕЗОПАСНОСТЬ: WAL надёжнее `delete`, `NORMAL` гарантирует целостность БАЗЫ.
```

### ГРАБЛИ ФАЗЫ 55
1. **SQLite по умолчанию плохо подходит для СЕТИ:** `journal=delete` + `synchronous=FULL`
   заставляют ждать физическую запись. Для шары — `WAL` + `NORMAL`.
2. **«Состав» ≠ «все связи»:** вид связи определяет КОЛОНКУ (`variant` — исполнения,
   `structure` — компоненты, `inherit/derive/copy` — наследование).
3. **Проверять PRAGMA замером** (`journal_mode`/`synchronous`/`cache_size`), а не догадкой.

## 🔴🔴 ФАЗА 56 (V157, 02.11.2026) — КОЛОНКИ ДУБЛИРОВАЛИСЬ + ПРИЁМКА НОВОГО СКАНЕРА

### ВЛАДЕЛЕЦ: «Состав (2090) и Куда входит (2090) — видно же, что совсем не то!»
```
ЗАМЕР `O-RING` (6270 рёбер):
   structure/down 2095 · structure/up 2090 · variant/down 2085
   СОВПАДАЮЩИХ ПАР (down == up): 2090 (99.8%!)  ← буквально ОДНА пара дважды
   пример: `O-RING → G18829-2017-VZ` есть И в down, И в up
⇒ «СОСТАВ» и «КУДА ВХОДИТ» показывали ОДНИХ И ТЕХ ЖЕ соседей (пересечение 100%).
⚠️ ПЕРВАЯ ГИПОТЕЗА (встречные рёбра, `reversed`) — НЕВЕРНА: таких всего 5.
   Правильный критерий — ТА ЖЕ пара уже есть как `down`.
ЛЕЧЕНИЕ: `_phys` отбрасывает `up`, если `(from,to,kind)` уже есть среди `down`.
РЕЗУЛЬТАТ: `_phys` 6270 → 2095 · СОСТАВ 5 · ВХОДИТ 2090 · ПЕРЕСЕЧЕНИЕ 5 (0.2%)
   (O-RING — стандартное изделие: сам ни из чего не состоит, входит в 2090 сборок — ЛОГИЧНО).
```

### ПРИЁМКА НОВОГО СКАНЕРА (20 файлов всех типов: prt/asm/drw/mfg)
```
успешно 20 · ошибок 0 · 0.014 с/файл
ЗАПИСАЛОСЬ: bodies 20 · materials 22 · items 20 · dim_all 52 · tools 2 · matrices 1552 ·
            drawing 1 · components 9 · master_mat 20 · unknown_fields 17365
⚠️ `features`/`dimensions` = 0 — ЦЕЛЕСООБРАЗНО: `scanner_write` пишет размеры в `dim_all`
   (по схеме нового сканера), а не в `dimensions`. Это НЕ ошибка.
```

### СТАРОЕ (инвентаризация)
```
МУСОР НА ШАРЕ (~4.2 ГБ, удаляет ТОЛЬКО владелец):
   plm_reader_20261102_140947.db · _141038.db · _141110.db — по 1365.6 МБ каждый
   plm_reader_before_patch_20261005_212954.db · before_{ 20261006_121208 }.db — по 46 МБ
МОДУЛИ — НЕ мёртвые (проверено): plm_parse · plm_scan · plm_history · plm_dbview
ЛОКАЛЬНЫЕ КОПИИ страницы (D:) — мусор: CREO_GRAPH.html · CREO_GRAPH_data.js (пишутся на шару)
```

### ГРАБЛИ ФАЗЫ 56
1. **«Похоже на дубликат» ≠ «дубликат»:** проверять ТОЧНЫМ критерием (`down == up` дало 2090,
   а `reversed(down) == up` — всего 5). Ошибка в критерии = неверное лечение.
2. **Стандартное изделие (O-RING) НЕ имеет состава** — 5 связей это наследники/исполнения,
   а 2090 — входимость. Это НОРМА, а не «пустой состав».

## 🔴🔴 ФАЗА 57 (V158, 02.11.2026) — ИСПОЛНЕНИЯ ЛЕЗЛИ В «КУДА ВХОДИТ»

### ВЛАДЕЛЕЦ: «„Куда входит“ должно выводить СБОРКИ + исполнения детали;
### „Исполнения семейства (1375)“ — только исполнения»
```
ЗАМЕР `DIN912` (4132 рёбра):
   structure/down 1378 · structure/up 1377 · variant/down 1375
   В «ВХОДИТ» были: SCREWS_VZ, DIN912-M, DIN912-M10, DIN912-M10X1… ← ИСПОЛНЕНИЯ!
ПРИЧИНА: исполнение лежит в базе ДВАЖДЫ — как `family` (variant) И как `structure`
   ⇒ «Куда входит» показывал исполнения вместо сборок.
ЛЕЧЕНИЕ: пары, которые есть в `variant`, исключаем из `_phys` (обе стороны).
РЕЗУЛЬТАТ: `_phys` 1381 → 6 · СОСТАВ 2 · ВХОДИТ 4 (только SCREWS_VZ + служебная)
   · ИСПОЛНЕНИЯ 1375 (свой блок) · ПЕРЕСЕЧЕНИЕ ВХОДИТ/ИСПОЛНЕНИЯ = 0 ✅
ПРОВЕРКА ПОТЕРЬ: links DIN912 = asm_comp 1 + plm_tree 2 + family 1375 + mentions 6 —
   ничего не потеряно: 3 реальные + 1375 исполнений + 6 шум.
```

### МУСОР НА ШАРЕ (СПИСОК для ВЛАДЕЛЬЦА — агенты шару не трогают!)
```
ЗАКОН: «шара Z:\PTC\CREO-START\plm_reader агентами НЕ трогается ни в каком виде»
   (`Powershell\SKILL_plm_reader_sync.md`) ⇒ удаляет ТОЛЬКО ВЛАДЕЛЕЦ ВРУЧНУЮ.
СПИСОК (итого ≈ 4.10 ГБ):
   plm_reader.db                              1365.6 МБ  ← legacy-копия
   plm_reader_20261102_140947.db              1365.6 МБ  ← старый бэкап
   plm_reader_20261102_141038.db              1365.6 МБ  ← старый бэкап
   plm_reader_before_patch_20261005_212954.db    46.0 МБ
   plm_reader_before_{ 20261006_121208 }.db      46.0 МБ  ← имя с пробелами
   (в db\ ещё лежат CREO_GRAPH.html/.js от 30.10 — 2.9+6.4 МБ, старая страница)
ОСТАВИТЬ: plm_reader_20261102_141110.db (АКТИВНАЯ) · media_cache.json · scan_cache.json
```

### ГРАБЛИ ФАЗЫ 57
1. **Одна связь в ДВУХ каналах** (`family` + `structure`) — источник дублей в показе.
   Проверять пересечение наборов, а не только «есть/нет».
2. **`_phys` должен исключать ВСЁ, что попало в `variant`** — иначе исполнения
   показываются и как состав, и как входимость.
3. **Шару агент НЕ чистит** — только список владельцу (закон 14.10.2026).


## 🔴🔴 ФАЗА 58 (V159, 03.11.2026) — ЛОГ ОТКРЫТ: ЗАГАДКА «18847 НЕПРОЧИТАННЫХ» РАЗГАДАНА

### ВЛАДЕЛЕЦ: «а лога то и нет. Как лог то открыть?»
### + «ИНСТРУМЕНТЫ — должно по 2 кнопки, видно какую-то третью-кусок»
### + «ДОПОЛНИТЕЛЬНО очень очень долго строится»
### + «гитхаб нужно тоже почистить»

```
ГЛАВНОЕ: скан писал «НЕ ПРОЧИТАНО 18847 ФАЙЛОВ — см. лог», а лог (166 МБ, 888 261 строка)
   лежал в D:\AI\tmp\log\plm_reader\engine.log и открывать его было НЕЧЕМ.
   ПРИЧИНА 18847: `NameError: name '_cfg' is not defined` — 510 663 раза!
   Правки V154/V156 завели `_cfg` в `scan_to_base`, а использовали в `do_scan` —
   РАЗНЫЕ функции. ЭТО 2-е ПОВТОРЕНИЕ ГРАБЛИ `_media_dir` (фаза 28.10.2026, тот же скан!).
```

### ЧТО СДЕЛАНО
```
1. engine.do_scan: `_cfg = _settings_json()` В СВОЕЙ функции (было — из чужой) → 0 ОШИБОК в логе
2. engine._fs_date: ВОССТАНОВЛЕНА (была ПОТЕРЯНА правками — в `_row_dict` остался вызов, а функции не стало)
3. engine.log_stats() / log_clear(): чтение ХВОСТА лога (166 МБ нельзя целиком) — 0.01 с
4. plm_toolwin.show_log(): ОКНО ЛОГА — ошибки по типам + хвост + «Открыть в блокноте»
   + кнопка «Лог» в ИНСТРУМЕНТАХ
5. ИНСТРУМЕНТЫ: per_col=4 → 5 (9 кнопок давали 3 столбца, 3-й ОБРЕЗАЛСЯ). Теперь 5+5=2 столбца ✅
6. engine.lock_force_release() + кнопка «Снять замок» (замок от упавшего скана держал до LOCK_STALE_SEC)
7. plm_dbview: разорван ЦИКЛ `plm_dbview ↔ plm_reader` (прямой импорт падал с ImportError)
8. «Дополнительно»: 110 с → 0.7 с. Замер: «одиночки» (2 × NOT EXISTS) = 106.07 с из 110!
   → переписан на `UNION` + `LEFT JOIN`: 0.10 с, ОТВЕТ ТОТ ЖЕ (18209) ✅
9. plm_dbview: факт «Авторы» падал `no such column: n` (ORDER BY по алиасу агрегата) → исправлен
10. GitHub: удалено 230 МБ `garbage` (tmp_obj_* от прерванной операции git)
```

### ГРАБЛИ ФАЗЫ 58
1. 🔴🔴 **ИМЯ ИЗ ЧУЖОЙ ФУНКЦИИ — ДВАЖДЫ ОДНА ГРАБЛЯ.** `_media_dir` (28.10) → `_cfg` (03.11).
   `py_compile` и смоук ЭТО НЕ ВИДЯТ: имя, отсутствующее в области видимости, ловится
   ТОЛЬКО ВЫЗОВОМ. **ЛЕКАРСТВО:** статический аудит области видимости (AST) — искать в каждой
   функции имена, которых нет ни локально, ни в модуле (`D:\AI\tmp\_scope2.py`).
2. **Функцию можно ПОТЕРЯТЬ правкой** (`_fs_date`): вызов остался, определения нет — ошибка
   на КАЖДОМ показе строки. Проверять не только новое, но и что СТАРОЕ на месте.
3. **`NOT EXISTS` × N по большой таблице = минуты.** 2 × NOT EXISTS на 47 394 строки = 106 с.
   `UNION` + `LEFT JOIN` = 0.10 с (в 1060 раз). Прежде чем жаловаться на «тормозит» — ЗАМЕРИТЬ.
4. **Мелкий баг живёт молча:** `ORDER BY n` вместо `ORDER BY COUNT(*)` — факт просто пропадал.
5. **Лог — единственный след.** 166 МБ лога никто не читал, а там ВСЯ причина. Окно лога
   обязательно; читать ХВОСТ, не файл целиком.

## 🔴 ФАЗА 59 (V160, 03.11.2026) — КОНЦЕПЦИЯ «ОДИН СКАНЕР»: ЭТАПЫ + ШОВ ЗАКРЫТ

### СЛОВО ВЛАДЕЛЬЦА (закон этой ноги)
```
«сканер читает 1 раз файл, потом вторым шагом пишет в базу нужное. Иные функции ему не нужны,
это должен быть быстрый и безотказный инструмент И ТОЛЬКО ОН ЧИТАЕТ ФАЙЛЫ КРЕО. Все остальные
функции делает НЕ СКАНЕР И НЕ ПО ФАЙЛАМ КРЕО А ИЗ ЕДИНОЙ БАЗЫ ДАННЫХ».
+ «прочитай README плм (архитектура+структура), прочитай направления и скиллы, дай этапы приведения».
```

### СДЕЛАНО (факт, проверено прогоном)
```
1. ЗАКРЫТ ШОВ `designation`/`name` (было 0/20). ФАКТ сверки на 5 живых файлах:
   CTKD-KALIBR-25X1X9G: des OLD==NEW, nam='Калибр' OLD==NEW
   CTKD-PSB-01-01:      des OLD==NEW, nam='Позиционер' OLD==NEW
   volume: OLD=0.0 (НЕ читал!) | NEW=71302.3/90903.8 ← новый ТОЧНЕЕ
2. 🔴 НАЙДЕНА ЖИВАЯ ОШИБКА: ДВА `creo_read.py` в доме!
   `agent\creo_read.py` (7 КБ, СТАРАЯ, без param/compose)
   `agent\plm_reader\creo_read.py` (18 КБ, своя, С param/compose)
   `scanner_plm.py:32` делал `sys.path.insert(0, dirname(HERE))` → родительская папка ПЕРВОЙ
   → подхватывалась СТАРАЯ → `AttributeError: creo_read has no attribute 'param'`.
   ЛЕЧЕНИЕ: своя папка (HERE) — первой; + проверка `hasattr(_CR,'param')`.
3. ДОКУМЕНТ ЭТАПОВ: `PLAN_ONE_SCANNER.md` (158 строк) — 7 этапов приведения.
```

### ЭТАПЫ ПРИВЕДЕНИЯ (полностью в `PLAN_ONE_SCANNER.md`)
```
1. ЗАКРЫТЬ РАЗРЫВ ЗАПИСИ: write_item пишет 12 таблиц из 24 (НЕ пишет snapshots/params/links/
   derived/changes/history/family/props/folders/features/equations/mass_props/dimensions)
2. ДОВЕСТИ АДАПТЕР new_to_old: cparams/parts/refs/family/role/media/props_all — пусты
3. СВЕСТИ ОДИН ПРОХОД в engine.do_scan (сейчас: scan_item + scan_item_new по ТЕМ ЖЕ байтам)
4. СНЕСТИ ФЛАГИ scanner_new/scanner_extra
5. ПЕРЕНЕСТИ ФАЙЛЫ: scanner_plm/write → engine.py (правило 7); plm_scan/plm_parse → старое/
6. ПРИЁМКА НА СЕТЕ (§2.5 STRATEGY): таблицы не пусты, designation/name заполнены
7. ХВОСТ: STATE/README/APP_VERSION → V160; version.json; ШАРУ Z: НЕ ТРОГАТЬ
```

### ФАКТ: КТО ЧИТАЕТ ФАЙЛЫ CREO (нарушители концепции)
```
engine.py 7 мест (СКАНЕР, законно) · creo_read.py 1 (библиотека)
🚫 scanner_plm.py 1 (второй сканер, нарушает ПРАВИЛО 7)
🚫 plm_graph.py 3 (стр. 363/534/661 — ПОКАЗ читает файлы!)
🚫 plm_parse.py 1 (мёртвый распил) · 🚫 plm_history.py 1 (стр. 285)
make_version_json.py 1 (манифест, не Creo)
```

### ГРАБЛИ ФАЗЫ 59
1. 🔴🔴 **ДВА ОДНОИМЁННЫХ МОДУЛЯ В ДОМЕ — ТИХАЯ ПОДМЕНА.** `agent\creo_read.py` и
   `agent\plm_reader\creo_read.py`. `sys.path.insert(0, dirname(HERE))` вставлял родителя
   ПЕРВЫМ ⇒ импорт брал СТАРУЮ библиотеку. `py_compile` этого НЕ видит — только ВЫЗОВ.
   **ЛЕКАРСТВО:** своя папка — ПЕРВОЙ в sys.path; при импорте библиотеки проверять наличие
   нужной функции (`hasattr`); искать ДУБЛИ имён модулей по дому (`Get-ChildItem -Recurse`).
   Это ТРЕТЬЕ повторение грабли «имя из чужой области/модуля» (_media_dir → _cfg → creo_read).
2. **Правило 7 README было нарушено ДО меня:** новый сканер лежал ОТДЕЛЬНЫМ СКРИПТОМ
   (`scanner_plm.py`), а правилом предписано «новая функция В СКАНЕРЕ (engine.py)».

### 📏 ЗАМЕР РАЗМЕРА СКАНА (03.11.2026, факт с диска) — РАЗДУВАНИЕ НАЙДЕНО
```
ЧЕРНОВИК с 20 файлов (prt/asm/drw/mfg): 9 195 520 Б (8.8 МБ) · 28 263 строки · 1413 строк/файл
  unknown_fields  26 070 (1303/файл = 92% строк!)  matrices 1972 (98.6/файл)
  bodies 19 · materials 16 · master_mat 20 · items 10 · dim_all 55 · components 51 ·
  health 20 · item_ver 20 · tools 4 · drawing 6
ПРОГНОЗ на 64 818 файлов: ≈91.6 млн строк ≈ 28–31 ГБ 🔴
СТАРАЯ база: 3 880 564 строк = 1249.6 МБ (337.7 байт/строку, 14 таблиц)
СКЛАД: средний файл 644 КБ (30 008 файлов = 18.4 ГБ; крупнее 8 МБ — 96)
ПРИЧИНА РАЗДУВАНИЯ: unknown_fields пишет строку на КАЖДОЕ (файл × имя поля); уникальных
  имён 2 282 (type/id/name/attr/matrix/feat_id/revnum/orient…) — почти все служебные Creo, count=1.
ЛЕЧЕНИЕ (в PLAN ЭТАП 1Б): агрегат на файл ЛИБО фильтр `count > N`; matrices — только заполненные.
```

### 📖 ПРАВКА README (V160)
```
1. §АРХИТЕКТУРА: вписан ГЛАВНЫЙ ЗАКОН — «ФАЙЛЫ CREO ЧИТАЕТ РОВНО ОДИН ФАЙЛ-СКАНЕР engine.py;
   вся остальная работа — ТОЛЬКО по единой базе (читают ВСЮ базу, пишут лишь в свои таблицы)».
   Новая схема потока + явный ЗАПРЕТ читать Creo вне сканера (кроме creo_read — библиотеки).
2. §ОЦЕНКА РАЗМЕРА СКАНА: таблица замера, прогноз, ПРОБЛЕМА РАЗДУВАНИЯ и способ её снять.
README.md: 1295 → 1361 строк, BOM=True, CRLF=1361, bareLF=0.
```

### 📚 СВОД КОНЦЕПЦИИ (V160) — новый файл
```
`CONCEPT_PLM.md` (249 строк): ЧТО И ЗАЧЕМ ХРАНИТЬ, свод из первоисточников (не дубль — указатели).
  §0 главная мысль (4 вопроса ПЛМ) · §1 паспорт · §2 связи и дерево · §3 история и изменения ·
  §4 технология (.mfg) · §5 «не разобрано» (реестр §182) · §6 превью · §7 размеры/хранение ·
  §8 приёмка · §9 первоисточники (22 указателя, все проверены Test-Path).
ПРИВЯЗКА §N ПРОВЕРЕНА ФАКТОМ: §167–184 живут в `repo\Creo\READ\SKILL_creo_*.md`
  (§175 mass_prop · §176 materials · §177 bodies_materials · §179 asm_mfg · §181 fields_ru ·
   §178 toc_map · §182 not_parsed · §183 uniqueness · §184 scan_scheme · §172 scanner_engine)
  и в таблице `Creo\SKILL_creo_plmreader.md`. В `SKILL_GRABLI.md` как `## NNN.` — НЕ оформлены.
```

### 🚩 ИНЦИДЕНТ НОГИ: ПОТЕРЯН `STRATEGY_PLM.md` — ВОССТАНОВЛЕН ИЗ GIT
```
ФАКТ: `git status` показал `D agent/plm_reader/STRATEGY_PLM.md` (1281 строка, 121.8 КБ)
      ХОТЯ агент этого файла НЕ удалял (правил README/STATE/scanner_plm, создавал CONCEPT/PLAN).
ПРИЧИНА: НЕ установлена (возможно — автосейв/сторонний процесс в репо `D:\AI\tools`).
ЛЕЧЕНИЕ: `git -C D:\AI\tools checkout HEAD -- agent/plm_reader/STRATEGY_PLM.md` → 1281 строка,
        124 731 Б, SHA256 F04717EB… — файл на месте, статус чист.
ГРАБЛЯ: **сверять `git status` ПОСЛЕ каждой пачки правок**, не только до. Удаление чужого файла
        может прийти «сбоку» (автосейв) — заметить и восстановить из HEAD немедленно.
```

### 🧩 ЭТАП 0 (V160) — ЧИСТОЕ ЯДРО: ЦИКЛ `creo_read ↔ engine` РАЗОРВАН

**Слово владельца:** «нужен ЧИСТЫЙ ЭСТЕТИЧНЫЙ КОД, реэкспорт не нужен» · «в шапке файла — его роль».

**СДЕЛАНО (доказано прогоном):**
```
1. `creo_read.py` БОЛЬШЕ НЕ ИМПОРТИРУЕТ `engine` (было 4 × `import engine` В ТЕЛЕ role).
   `role()` строит роль ЛОКАЛЬНО по байтам. Файл — чистая библиотека чтения.
2. Примитивы байтов ПЕРЕНЕСЕНЫ в `creo_read`: `_CREO_PREFIX` · `_clean_name_bytes` · `_name_at`
   (их дом — библиотека; engine теперь берёт их оттуда — одна стрелка вниз, без цикла).
3. Мёртвые ДУБЛИ в `engine.py` сняты: `stem`/`parse_toc`/`real`/`params`/`role` остались
   алиасами `= _CR.*` (определения-дубли удалены). Одна реализация — в `creo_read`.
4. `_EXT_ROLE` в `creo_read` — ТОЧНАЯ КОПИЯ `engine.ROLE_BY_EXT` (роль расширений не изменилась).

ЖИВОЙ ДЕФЕКТ, НАЙДЕННЫЙ ПО ХОДУ: смещение якоря `\xe0\x0aname\x00` = 7 БАЙТ (я взял 8) —
   съедал первую букву: `SBORKA_MM` → `BORKA_MM`, `CTKD-…` → `TKD-…`. ФАКТ из hex:
   `...6e616d6500 53424f524b415f4d4d00` = `name\x00` + `SBORKA_MM`. Исправлено.

СВЕРКА С ЭТАЛОНОМ (старая версия из git, 10 живых файлов): **OK=10 · DIFF=0**.

ГРАБЛИ ЭТАПА 0:
1. 🔴 ПРАВКА БЛОКОВ ВНУТРИ БОЛЬШОЙ ФУНКЦИИ — 3 промаха ПОДРЯД (сломал `compose`, IndentationError).
   ЛЕКАРСТВО: **заменять ФУНКЦИЮ/БОЛЬШОЙ БЛОК ЦЕЛИКОМ** одним якорем, а не «хирургией» строчек.
   После 2 промахов — ОТКАТ из git и новый подход (§5.1).
2. **АРИФМЕТИКА БАЙТОВ — ТОЛЬКО ИЗ HEX.** «Похоже, 8 байт» дало потерю буквы в КАЖДОМ имени.
3. **Перекрытие определений** (`def role` ниже `role = _CR.role`) делало обёртки МЁРТВЫМИ —
   проверять, что не перекрыто.

### 🧩 ЭТАП 1 (V160) — ОДИН СКАНЕР: `plm_scanner.py` СОЗДАН
**СДЕЛАНО (доказано прогоном):**
```
1. `plm_scanner.py` (1395 строк) = слияние `scanner_plm.py` + `scanner_write.py`.
   Шапка-РОЛЬ: читает Creo 1 раз → пишет в СВОИ таблицы. Один файл = одна роль.
2. Добавлена запись `snapshots` в `write_item` (РАНЬШЕ НЕ ПИСАЛАСЬ ВООБЩЕ — отсюда «0/20»).
   Добавлена в схему `SCHEMA_V141` (копия `engine.SCHEMA` — одна схема).
3. `scan_item_new` дополняет снапшот полями ФС: size/mtime/created + volume (из mass_props)
   + role (из `creo_read.role`). designation/name — из шва `pack()`.
4. `engine.do_scan`: ДВОЙНОЙ ПУТЬ УДАЛЁН. Было: `scan_item` + `scanner_plm` по ТЕМ ЖЕ байтам
   + `scanner_write`, под флагами `scanner_new`/`scanner_extra` (жили с 30.10).
   Стало: ОДИН вызов `plm_scanner.scan_item_new` → `new_to_old` → `write_item`.
5. Флаги `scanner_new`/`scanner_extra` удалены из кода.

ПРОВЕНО (живой склад, папка `001_15 ЦТКД Электон`):
   399 файлов за 9.0 с · 0 ОШИБОК ЧТЕНИЯ · snapshots=399 строк · designation заполнен у 184.
   8 файлов → 13 таблиц с данными; volume 71302.3 / 90903.8 / 34.28 — как в эталоне.

ГРАБЛЯ ЭТАПА 1 (важная):
   🔴 ПЕРЕНОС `plm_scan.py`/`plm_parse.py` в `старое/` СЛОМАЛ ОКНО — `plm_reader.py` импортирует
   их НА ВЕРХНЕМ УРОВНЕ (строки 384, 448), не в try. ФАЙЛЫ ВОЗВРАЩЕНЫ В КОРЕНЬ.
   ВЫВОД: закон «один сканер» касается СКАНЕРА, а `plm_scan`/`plm_parse` — распил ОКНА, не сканер.
   Их место — корень, пока окно их импортирует. Перенос — только вместе с правкой окна.

### 🔧 ЭТАП 2 (V160) — МЕХАНИЗМ МИГРАЦИЙ СХЕМЫ (Database стал владельцем схемы)

**ЧТО БЫЛО (факт):** `plm_database.py` (180 строк) умел только stats/check/validate/publish/
indexes/vacuum/backup. **Миграций НЕ БЫЛО**, хотя README §ПРАВИЛО 1 их обещал.
`schema_version` в базе **не заведён** (проверено: `meta` = 4 записи, версии нет).

**ЧТО СТАЛО:** добавлены `schema_version()` · `set_schema_version()` · `schema()` · `migrate()` ·
`MIGRATIONS` (реестр в ОДНОМ месте) · `SCHEMA_VERSION = 1` · `_arg_db()`.

**🔴 НАЙДЕН И ИСПРАВЛЕН ОПАСНЫЙ ДЕФЕКТ:** функции звали `_live_db()` напрямую, и `--db ПУТЬ`
**ИГНОРИРОВАЛСЯ** — проба на КОПИИ молча шла в **БОЕВУЮ базу (на шаре!)**. Лечение: `_arg_db()`
берёт явный путь → `--db` → только потом боевую.

**ДОКАЗАНО НА КОПИИ БОЕВОЙ БАЗЫ (1 249.6 МБ):**
```
ДО:   snapshots 47389 · changes 569225 · history 1492401 · links 82290 · derived 50485
      family 21753 · folders 7620 · params 1135928 · props 51 · health 0 · integrity ok
migrate --db <копия>  →  бэкап в backup\pre_migrate_*.db → миграция 0→1 OK
ПОСЛЕ: все 10 таблиц 1:1 · integrity ok · schema_version = 1
ПОВТОРНЫЙ migrate → «схема актуальна» (ИДЕМПОТЕНТНО)
ВЕРДИКТ: ДАННЫЕ ЦЕЛЫ
```

**ПРАВИЛА МИГРАЦИЙ (в README + в коде):**
1. Бэкап перед миграцией — обязателен (без него миграция отменяется).
2. Только `ALTER TABLE ADD COLUMN` / `CREATE ... IF NOT EXISTS`. Данные не трогаем.
3. `DROP`/переименование — ЗАПРЕЩЕНО без прямого слова владельца.
4. Заполнение новых колонок — ОТДЕЛЬНЫМ проходом (сканер), не в миграции.
5. Идемпотентность обязательна.
6. `N > M` (база новее кода) → СТОП.

### 🧬 ХРАНЕНИЕ (описано в README — закон владельца)
```
README §«ХРАНЕНИЕ ДАННЫХ: СНИМОК + ГИБРИДНАЯ ДЕЛЬТА» + §«МИГРАЦИИ СХЕМЫ».
История = ГИБРИД «Снимок + Дельта» (STRATEGY стр. 1094).
snapshots(текущее) + changes(дельта-события) + history(хроника) + item_ver(версии)
+ db\backup\(снимки) + db\media\(превью ссылкой).
⚠️ СТАРУЮ БАЗУ НЕ ЛОМАТЬ: history 1.49 млн и changes 569 тыс. — ПРОДОЛЖАЮТСЯ, не сбрасываются.
```

### 🔴 ЭТАП 3 (V160) — ИМЯ ФАЙЛА ПЕРВЫМ + item_key С РАСШИРЕНИЯМИ

**Слово владельца:** «нужно ПРЯМ ТАК И ЗАПИСЫВАТЬ С РАСШИРЕНИЯМИ! тогда будет понятно что есть что,
а где реально дубли. т.е. прям ИМЯ ФАЙЛА писать первым!» + «item_key должен учитывать расширения».

**СДЕЛАНО:**
```
snapshots: + file_name (имя С расширением, БЕЗ .1/.2/.3) + file_ext + file_version
item_key : был  папка + '\' + model          (DF.PRT и DF.ASM СЛИВАЛИСЬ!)
           стал папка + '\' + file_name      (DF.PRT ≠ DF.ASM ≠ DF.DRW — РАЗНЫЕ)
path_parts: расширений стало 17 (+m_p/tph/xpr/crc/neu/idx/stk/dsn/mrd/pdf)
migrate  : SCHEMA_VERSION 1 → 2 (_mig_1_to_2, только ADD COLUMN)
```

**ДОКАЗАНО (папка `000_51 DF Держатели форм`):**
```
snapshots: df-stp2-gdf.prt / .asm / .drw / .m_p / _z.prt / .tph  ← ВИДНО ЧТО ЕСТЬ ЧТО
items:     df-stp2-gdf.prt   n_files=1 n_ver=1
           df-stp2-gdf.asm   n_files=1 n_ver=1   ← НЕ слились!
           df-stp2-sh-02.asm n_files=2 n_ver=2   ← версии 2 и 3 в ОДНОМ изделии
           df-stp2-vdf.asm   n_files=2 n_ver=2   ← версии 3 и 4
           df-stp2-vdf_z.prt n_files=2 n_ver=2
item_ver:  версии по каждому изделию (asm v=2, v=3) — база для ИСТОРИИ
```

### 🖼️ ЭТАП 4 (V160) — ПОКАЗ БОЛЬШЕ НЕ ЧИТАЕТ ФАЙЛЫ (закон)

**БЫЛО (3 места `open(path,"rb")` в показе):** `collect_by_path` (363),
`collect_from_db` (534), `collect_from_snapshots` (661).
`main()` звал ТРИ построения по очереди (граф → по путям → по именам → файлы).

**СТАЛО:**
```
main(): collect_from_graph_db → collect_from_db → «НЕТ ДАННЫХ, просканируйте»
collect_from_db: превью — ИЗ КЭША (media_cache.json), ФАЙЛ НЕ ОТКРЫВАЕТСЯ
kind/mfg — из РОЛИ/ПУТИ (база), не из чтения байтов
collect_by_path / collect_from_snapshots — ПОМЕЧЕНЫ УСТАРЕВШИМИ, из main убраны
⚠️ ОСТАТОК: plm_history.py:283 (`read_bytes` + резерв `open(p,"rb")`) — история по запросу;
   вырезать при переводе истории на базу.
```

### 📖 README (описаны все механизмы)
```
+ §МИГРАЦИИ СХЕМЫ (механизм, 6 правил, порядок, доказательство на копии)
+ §ХРАНЕНИЕ ДАННЫХ: СНИМОК + ГИБРИДНАЯ ДЕЛЬТА (слои, правила, поток)
+ §БЕСШОВНОЕ ОБНОВЛЕНИЕ (V160): манифест несёт schema_version+remove[], порядок,
  таблица «почему переживает 5–20 версий», грабля пробного прогона, проба
README: 1512 → 1607 строк, BOM=True, CRLF, bareLF=0.
```

### 🔄 ЭТАП 5 (V160) — БЕСШОВНОЕ ОБНОВЛЕНИЕ ЧЕРЕЗ 5–20 ВЕРСИЙ
**ПРОБЛЕМА (владелец):** «есть обновления-исправления багов, а есть меняющие саму БД.
Кто-то обновится через неделю — БЕСШОВНОГО СЛИЯНИЯ НЕ БУДЕТ».

**ЧТО БЫЛО (факт из кода):**
```
sync_by_manifest(files) — менял ТОЛЬКО файлы:
  • БАЗА НЕ МИГРИРОВАЛАСЬ (schema_version в манифесте не было);
  • устаревшие удалялись ТОЛЬКО .py/.bat/.md (html/json/txt оставались навсегда);
  • «что удалить» бралось из ТЕКУЩЕГО манифеста → прыжок через 20 версий НЕ чистил.
make_version_json.py: CODE_FILES без schema_version и без списка удаления.
```

**ЧТО СТАЛО:**
```
make_version_json.py: + REMOVED_FILES (НАКОПИТЕЛЬНЫЙ) + schema_version в манифесте
engine.check_updates(): отдаёт schema_version и remove
engine.sync_by_manifest(files, remove, schema_version):
  • удаляет по remove[] (ЛЮБОЕ расширение) → obsolete\
  • чистит лишнее по 9 код-расширениям (было 3)
  • keep: settings/db/log/__pycache__/debug/старое/_diag/version.json
  • МИГРИРУЕТ БАЗУ ЭТОЙ ПАПКИ (HERE\db) — шаг за шагом, с бэкапом
plm_toolwin: передаёт remove+schema_version; итог показывает схему и удаления
plm_reader: APP_VERSION → V160
CODE_FILES: +plm_scanner.py +STATE.md +CONCEPT_PLM.md +PLAN_ONE_SCANNER.md
```

**🔴 ГРАБЛЯ, найденная пробой:** `migrate()` без пути брал `engine.active_db()`, а тот
**по своему порядку** тянет базу БОЕВОЙ папки склада (Z:) ⇒ обновление чужой папки
**меняло схему боевой базы**. Лечение: явный путь `HERE\db\plm_reader.db`.

**ДОКАЗАНО ПРОБОЙ (`probe_update.py`, эмуляция прыжка через 20 версий):**
```
ДО: 6 старых файлов в папке + старая база (схема 0)
СИНХРОНИЗАЦИЯ: updated=28 · obsolete=6 · removed=4 · миграция 0→2
ПОСЛЕ: старых файлов НЕТ · schema_version=2 · колонки file_name/file_ext/file_version
       snapshots 47389 (целы) · integrity: ok
```

### 🐞 ЭТАП 6 (V160) — НАЙДЕНЫ И ЗАКРЫТЫ 4 РЕГРЕССА ПЕРЕВОДА НА ОДИН СКАНЕР

Перевод `do_scan` на `plm_scanner` сломал то, что делал старый сканер `scan_item`.
Все четыре найдены **пробами на живом складе** (399 файлов) и закрыты:

| # | Регресс | Симптом | Причина | Лечение |
|---|---|---|---|---|
| 1 | **`history` перестала собираться** | 26 367 записей с ПУСТОЙ датой | `new_to_old` не заполнял `hist2` (`[]`) ⇒ `do_scan` писал пусто | `hist2` из `creo_read.user_time` + `last_hist` |
| 2 | **`snapshots` без `file_name`** | колонки пусты | `engine.SCHEMA` не знал новых колонок ⇒ `no such column` | схема синхронизирована |
| 3 | **399 ОШИБОК чтения** | скан «обработано 0 из 399» | `do_scan` INSERT без `file_name` при НОВОЙ схеме | INSERT дополнен 3 колонками |
| 4 | **мусорный материал** | `material='PTC_MASTER_MATERIAL'` | `master_name` = ССЫЛКА на таблицу, а не материал | фильтр `PTC_/PRO_/MM_/NEUT_` в `pack` и `new_to_old` |

**🔴 ГЛАВНЫЙ УРОК НОГИ:** при замене сканера **проверять КАЖДУЮ таблицу, которую писал старый**
(`history` · `snapshots` · `changes` · `links` · `derived` · `params`), а не только новые.
`py_compile` это НЕ видит — только прогон на живых файлах со счётом строк.

**ДОКАЗАНО (399 файлов, папка `001_15 ЦТКД Электон`):**
```
ОШИБОК ЧТЕНИЯ 0 · новых 399 · 7.9 с
snapshots 399 · file_name 399/399 · material-мусор 0 · history 51525 (с датой 51512)
changes 399 · links 358 · derived 232 · bodies 430 · materials 358 · items 399
СВЕРКА со старым сканером (25 файлов): ЛУЧШЕ 22 · ХУЖЕ 0 → «ХУЖЕ НЕ СТАЛО»
```

### 🖼️ ЭТАП 4-БИС (V160) — ИСТОРИЯ ИЗ БАЗЫ (показ не читает файлы)
```
plm_history.history_rows_from_db(path): читает `history`+`changes` ИЗ БАЗЫ
history_rows(): СНАЧАЛА база, файл — только если в базе пусто (старая база)
Проверено: g9650.prt.1 → 26 367 записей из БАЗЫ (без чтения файла).
```

**ОСТАТКИ — ЗАКРЫТЫ ЭТАПОМ 10 (V160.2):**
- ~~`engine.scan_item`~~ — **УДАЛЁН**;
- ~~`plm_graph.collect_by_path` / `collect_from_snapshots`~~ — **УДАЛЕНЫ**;
- `plm_history` — теперь **сначала БАЗА** (`history_rows_from_db`, `version_diff_from_db`,
  `copy_source_of_db`); чтение файла — только если в базе по записи пусто (старая база).

### 🧹 ЭТАП 10 (V160.2) — ЗАКРЫТЫ ПОСЛЕДНИЕ ЧТЕНИЯ ФАЙЛОВ В ПОКАЗЕ

```
plm_history.version_diff_from_db(path)  — версии (.1/.2/.3) ИЗ `snapshots` (паспорта версий)
plm_history.copy_source_of_db(paths)    — «скопирована от» ИЗ `derived` (канал `копия`)
plm_history.history_rows_from_db(path)  — история ИЗ `history` + `changes` (ЭТАП 4-БИС)
Все три: вызывающий СНАЧАЛА база → файл только при пустой базе.
```
**ИТОГ ПО ЗАКОНУ «ФАЙЛЫ CREO ЧИТАЕТ ТОЛЬКО СКАНЕР»:**
```
plm_scanner.py  ✅ единственный читатель
creo_read.py    ✅ библиотека (зовёт сканер)
engine.py       ❌ не читает  (scan_item удалён)
plm_graph.py    ❌ не читает  (collect_* удалены)
plm_history.py  ⚠️ файл — ТОЛЬКО если в базе пусто (резерв для старых баз)
```

### 🔍 ЭТАП 7 (V160) — ПОЛНЫЙ АУДИТ СКАНА + РЫЧАГ RAM

Проба `audit_scan.py`: ① настройки → ② рычаг RAM → ③ скан → ④ сверка → ⑤ рычаг ВЫКЛ.

**НАЙДЕНО И ЗАКРЫТО (аудит):**
| # | Дыра | Симптом | Лечение |
|---|---|---|---|
| 1 | **`snapshots` ПУСТАЯ** | `write_item` вызывается АВТОНОМНО (пробы/аудит) — снапшот не писался | снапшот пишет `write_item` (одно место) |
| 2 | **`scanner_new`/`scanner_extra` в настройках** | мёртвые ключи остались в `settings.json` | удалены (45 → 43 ключа) |
| 3 | **Рычаг дампа: только 10 файлов** | `dump_raw_limit=10` мешал аудиту | 0 = ВСЕ; имя = файл+хеш |
| 4 | **Ложная «РАСХОЖДЕНИЕ» дампа** | имя дампа не сопоставлялось с файлом | имя = `<имя файла>__<хеш6>.bin` |

**РЕЗУЛЬТАТ АУДИТА (25 файлов):**
```
① настройки: файл есть · 43 ключа · scanner_new/extra = НЕТ (убраны)
② рычаг RAM : 25 файлов → 25 дампов · сверка с диском СОВПАЛО · 50 сейфов · 19 якорей
③ запись    : 13 таблиц · ПУСТЫХ 0 (было: snapshots пуста)
④ сверка    : 12/12 OK · паспорт file_name 25/25 · rev 21/25 · author 23/25
⑤ рычаг     : ВЫКЛЮЧЕН (dump_raw_dir = '')
ВЕРДИКТ: ЧИСТО
```

### 🖱️ ЭТАП 14 (V162) — КНОПКА ТОЛЬКО ЗАПУСКАЕТ СКАН (жалоба владельца)

> **Владелец:** «кнопка должна только запускать скан, а как читать/перечитывать — это настройки,
> не кнопка. Ты опять выкатил как рабочий вариант — не рабочий скан».

**ЧТО БЫЛО СЛОМАНО (найдено по коду, 4 места):**
```
plm_toolwin.py:574-575  галочка «перечитать всё» в панели ПОКАЗА (grp_show)
plm_toolwin.py:4870     opts = {..., "full": var_full.get()}   ← кнопка читала галочку
plm_toolwin.py:4888     settings["full"] = var_full.get()      ← ПИСАЛАСЬ В settings.json
plm_toolwin.py:5195     settings["full"] = True                ← «залипала» навсегда
```
**Следствие:** один раз включив галочку, владелец получал **ПОЛНЫЙ пересчёт на КАЖДОМ скане**.
При `full=True` кэш `размер+время` отключён (`engine.do_scan`: `if not full and ...`), поэтому
перечитывались ВСЕ 60 000 файлов и перезаписывались все таблицы — отсюда и минуты на прогон.

**ЛЕЧЕНИЕ (V162):**
1. Галочка **УБРАНА**. Есть **РАЗОВАЯ кнопка** «Перечитать всё» → `go(full=True)`.
2. `go(full=None)` — режим берётся из **АРГУМЕНТА кнопки**, а не из настройки.
3. `"full"` в `settings.json` **НЕ пишется** (`settings.pop("full", None)` — и при скане, и при закрытии).
4. Статус-строка сразу показывает режим: `скан изменённого…` / `ПОЛНЫЙ скан (перечитать всё)…`.

**✅ ЗАМЕР (одна база, 399 файлов):**
```
1) Сканировать (база пуста)   : new=0 mod=0   skipped=0    9.3 с
2) Сканировать ПОВТОРНО       : new=0 mod=0   skipped=399  0.0 с  ← КЭШ
3) Перечитать всё (разово)    : new=0 mod=399 skipped=0    9.7 с  ← ПОЛНЫЙ
4) Сканировать ПОСЛЕ полного  : new=0 mod=0   skipped=399  0.0 с  ← СНОВА КЭШ
changes: 399 (не растёт)
```

### 💥 ЭТАП 13 (V161) — НОМЕР ВЕРСИИ НЕ РОС → ОБНОВЛЕНИЕ НЕ ДОСТАВЛЯЛОСЬ

> **Владелец:** «нет обновления для шары, чем блять читать».

**ПРИЧИНА:** `APP_VERSION` в `plm_reader.py` оставался `"V160"` при ШЕСТИ правках (V160.1…V160.6).
`check_updates` сравнивает `_ver_num(remote) > _ver_num(local)` = `160 > 160` = **False** →
окно писало **«обновлений нет (версия V160)»**, хотя файлы на GitHub были НОВЫЕ.
**Доказано SHA:** 8 из 28 файлов на шаре отличались от GitHub, но версия совпадала.

**ЛЕЧЕНИЕ:** `APP_VERSION = "V161"` (манифест берёт номер именно оттуда) → GitHub `V161 (num=161)`
> шара `V160` → обновление предлагается.

**🔴 ПРАВИЛО НА БУДУЩЕЕ: номер версии ОБЯЗАН расти при КАЖДОЙ правке кода.**

### 💥 ЭТАП 12 (V160.5) — РАЗДУВАНИЕ БАЗЫ: ПРИЧИНА НАЙДЕНА И УСТРАНЕНА

> **Жалоба владельца:** «база 48 ГБ, скоро жёсткий умрёт» · «твои тесты ничего не стоят».

**УДАЛЕНО (проверено, по указанию владельца):** 3 файла по **47.92 ГБ** + WAL/SHM = **144 ГБ**.
Рабочая база `plm_reader_20261103_103500.db` (1.34 ГБ) сохранена и переименована в `plm_reader.db`.

**ЧТО БЫЛО НЕ ТАК — ЗАМЕР (норма = рабочая база 1.34 ГБ):**
| Таблица | Норма | Раздутая | Рост |
|---|---|---|---|
| `history` | 1 475 226 | **103 719 875** | ×70 |
| `unknown_fields` | 2 419 | **21 572 989** | ×8917 |
| `snapshots` | 47 394 | 1 050 015 | ×22 |
| `matrices` | 149 | 1 365 280 | ×9162 |
| `params` | 1 078 484 | 5 477 540 | ×5 |
| **файлов в базе** | 47 394 | **18 753** (меньше!) | — |

**🔴 КОРЕНЬ (главный урок):** в `plm_scanner.py` **НЕ БЫЛО НИ ОДНОГО `DELETE FROM`**.
Таблицы `unknown_fields`, `matrices`, `dim_all`, `bodies`, `materials`, `tools`, `master_mat`
писались **ТОЛЬКО `INSERT`** — при каждом перескане строки **добавлялись заново**, старые не сносились.
Плюс `links[mentions]` (engine) и `links/derived[built]` (достройка) — та же беда.
Итог: **22 перескана = база ×22** (у `unknown_fields` ×8917 — писалось по строке на поле).

**🔧 ЛЕЧЕНИЕ (V160.4/V160.5):**
1. `plm_scanner.write_item` — **`DELETE` по `path` ПЕРЕД записью** для 17 таблиц (раз на файл).
2. `engine.do_scan` — добавлен `DELETE links WHERE parent=? AND source='mentions'`.
3. `plm_build_links.build` — `DELETE ... WHERE origin='built'` перед достройкой (идемпотентность РЕАЛЬНАЯ).
4. `creo_read.user_time` — **возвращены ОБЕ раскладки** (`STAMP`/`STAMP2`): `STAMP2` (`\xe1\xf6\xe1`) —
   рабочая, даёт имена `USER`/`ADMIN`; `STAMP` (`\xf7\x14`) — ловит мусор.

**✅ ЖЁСТКИЙ ТЕСТ «НЕ РАСТЁТ» (5 сканов подряд, 399 файлов):**

```
=== full=True (галочка «перечитать всё») ===
snapshots 399·399·399·399·399 · params 12648×5 · history 51525×5
unknown_fields 388×5 · matrices 41554×5 · links 358×5 · changes 0×5
ВЕРДИКТ: база НЕ растёт
=== full=False (обычный скан) ===
все 15 таблиц стабильны, размер 39.1 МБ — ни байта роста
```

**УТЕЧЕК БЫЛО ТРИ (все найдены замерами, не догадками):**
1. `plm_scanner.py` — **0 вхождений `DELETE FROM`**: `unknown_fields`/`matrices`/`dim_all`/`bodies`/`materials`/`tools`/`master_mat` копились при перескане.
2. `engine.do_scan` — `links[source='mentions']` без очистки (+52/скан).
3. `engine.do_scan` — `changes` писал «ложную правку» при `full=True` (+355/прогон).
4. `plm_build_links` — `links/derived[origin='built']` без очистки (идемпотентность была ложной).

**🔴 УРОК О ТЕСТАХ (принято от владельца):** прошлая приёмка проверяла «скан завершился»
и «файлы найдены» — **но НЕ проверяла, что база не растёт при повторном скане**. Проверка
идемпотентности теперь — **обязательный пункт приёмки** (`tmp\check_grow7.py`).

### 💥 ЭТАП 11 (V160.3) — РАЗДУВАНИЕ БАЗЫ 1.3 ГБ → 47.9 ГБ (ИСПРАВЛЕНО)

> **Симптом владельца:** «30+ секунд на перескане без "перечитать всё"» ·
> «0 новых, а сканировало почти 200 секунд».

**РАЗОБРАНО ЗАМЕРАМИ:**
```
обход 60 167 файлов          : 1.8 с
сравнение с базой            : 0.0 с
БАЗА (БОЕВАЯ)                : 47.9 ГБ   ← была 1.3 ГБ (раздулась в 36 раз!)
копирование базы в черновик  : ≈ 180 с   ← ЭТО И ЕСТЬ 194 СЕКУНДЫ
3 копии базы на шаре          : 144 ГБ
```

**ПРИЧИНА — МОЯ ПРАВКА ЭТОЙ НОГИ.** Я «вернул» запись `params` (адаптер отдавал `[]` —
данные собирались и выбрасывались), но записал их **ГРУБО**: отбор «любая строка + значение»
давал **344 имени на файл** (служебные поля схемы Creo). При 60 000 файлов — десятки млн строк.

**ЛЕЧЕНИЕ — ТОЧНЫЙ РАЗБОР (как старый сканер `engine.creo_params`):**
```
ПАРАМЕТР = <ИМЯ>\x00 + ТЕГ ЗНАЧЕНИЯ (\xe2\x33 — параметр, '\x88 \xe3\x33 — отношение)
           + необязательный префикс \xf7\x1c-\x1f + значение\x00
ИМЯ      = с БУКВЫ (латиница/кириллица/_), 2..31 знак, буквы/цифры/_/точка
Служебные поля (без тега значения) НЕ теряются — они в `unknown_fields`.
```

**ЗАМЕР (после исправления):**
```
40 файлов → 917 params = 22.9/файл   (эталон старой базы: 23/файл)
399 файлов → 9.4 с · 0 ошибок · params 12 648 (31.7/файл) · база 39.1 МБ
прогноз склада: params 1.4 млн строк (было бы 20+ млн) — БЕЗ раздувания
Примеры: ОБОЗНАЧЕНИЕ='CTKD-KALIBR-25X1X9G' · ФОРМАТ='А3' · ТИП='Производство'
```

**🔴 УРОК:** «восстановить потерянную запись» ≠ «записать всё подряд». Сначала — **сверить
объём с эталоном** (старая база: 23/файл), потом включать. Иначе база растёт в 36 раз,
и **каждый скан копирует её по сети** — 194 с вместо 2 с.

**⚠️ РУЧНЫЕ ДЕЙСТВИЯ ВЛАДЕЛЬЦА (шара — только он):**
удалить раздутые `plm_reader.db` + 2 копии (по 47.9 ГБ), оставить `plm_reader_20261103_103500.db`
(1.3 ГБ, до раздувания) как рабочую; либо почистить текущую (`DELETE` мусорных `params` + `VACUUM`).


**Владелец:** «что-то прям очень долго сканируется» (окно: 50300/60167 · прочитано 0 · 846 с).

**РАЗОБРАНО ЗАМЕРАМИ:**
| # | Факт | Лечение |
|---|---|---|
| 1 | **ОКНО ВРАЛО**: `progress_cb` отдавал `0,0` ВСЕГДА (`q.put(("prog",n,total,"",0,0))`) | передаём `new+mod` и `skipped` |
| 2 | `unknown_fields` = 30 343 строки на 20 файлов (92% записи) | **1 строка на файл** (JSON) → 388 |
| 3 | `params` собирали 29 452 значения и ВЫБРАСЫВАЛИ (`cparams: []`) | теперь пишутся (137 484/399) |
| 4 | в `params` лезли битые байты и поля схемы | отсев: `PTC_*`/`PRO_*`/кириллица/простые |
| 5 | `extract_params` плодил повторы (`type` ×97) | одна строка на имя |

**ЗАМЕРЫ (399 файлов):**
```
ПЕРВЫЙ скан : 11.3 с (28 мс/файл) → прогноз склада 60 167 ≈ 27 мин
ПОВТОРНЫЙ   : 0.0 с · пропущено 399 · прочитано 0   ← КЭШ size+mtime РАБОТАЕТ (проверено)
счётчики    : 1-й (прочитано 375, пропущено 0) · 2-й (прочитано 0, пропущено 375)
```

**🔴 ЧЕСТНЫЙ ВЫВОД:** 846 с на 50 300 файлов = **16.8 мс/файл — НОРМА** для чтения по сети `Z:`.
Долгим казалось, потому что **счётчики показывали нули** (скан шёл, а окно врало).
Кэш работает: неизменившиеся файлы не перечитываются.
Самый большой реальный тормоз — **база на шаре** (коммит каждые 10 с по сети).



| Что | Было | Стало |
|---|---|---|
| **`engine.scan_item`** (старый сканер) | 63 строки мёртвого кода в `engine.py` | **УДАЛЁН** (заменён ссылкой-комментарием) |
| **`plm_graph.collect_by_path`** (читал файлы) | 298 строк | **УДАЛЁН** |
| **`plm_graph.collect_from_snapshots`** (читал файлы) | 64 строки | **УДАЛЁН** |
| `plm_graph.py` | 1463 строки, 3 чтения файлов Creo | **1017 строк, 0 чтений Creo** (осталось: чтение `settings.json`, `media_cache.json`, шаблона/запись HTML) |

**Проверено после удаления:**
```
все 16 .py  → КОМПИЛИРУЮТСЯ
plm_graph импорт OK · функции: collect_from_graph_db · collect_from_db · main · build_html · plm_edges
реальных чтений ФАЙЛОВ CREO в показе: 0
полный скан (399 файлов): ОШИБОК 0 · snapshots 399 · history 51 525
```

**ИТОГ ПО ЗАКОНУ «ФАЙЛЫ CREO ЧИТАЕТ ТОЛЬКО СКАНЕР»:**
| Файл | Читает Creo? |
|---|---|
| `plm_scanner.py` | ✅ ДА (единственный) |
| `creo_read.py` | ✅ библиотека (зовёт сканер) |
| `engine.py` | ❌ нет (движок/база/CLI) |
| `plm_graph.py` | ❌ нет (только база) |
| `plm_history.py` | ⚠️ только если в базе пусто (резерв) |

## V226 (09.12.2026) — БД-работник превью + schema v5

- **Схема:** `SCHEMA_VERSION = 5`; `_mig_4_to_5` делает таблицу `media` (BLOB превью) ШТАТНОЙ частью
  схемы (раньше жила только в `plm_schema.SCHEMA`/`engine.connect`). Её создаёт любой `migrate()` /
  `auto_maintain` на любой машине. Реестр `MIGRATIONS` 0→5.
- **`plm_db_worker.py` (новый):** фаза A1 — кэш→BLOB (проверка заголовка PNG/JPEG + `LENGTH>0`);
  A2 — добор из CAD порциями по курсору; B — перенос в урну ТОЛЬКО для проверенной `media`, сироты →
  `orphans/`. Урна по умолчанию — `<папка_базы>/urn_legacy_previews/<ts>/` (переносимо, без D:\AI).
  Состояние — `.db_worker.json`; бэкап `backup/pre_db_worker_<ts>.db` перед apply.
- **Автопилот:** `_auto_maintain_inner` → `plm_db_worker.tick()` (A1/A2 порцией/B), сбои `_soft_log`.
- **UI:** окно «Аудит / БД» → блок «Превью (BLOB)» (диагностика RO, кэш→БД, добор из CAD, уборка в урну);
  строка состояния после скана показывает «превью X/Y · кэш Z · сироты W».
- **Настройки:** `db_worker_auto` (true), `db_worker_batch` (300), `db_worker_urn` ("" = рядом с базой).
- **Тесты:** `smoke_plm_reader.py` тест 6 — миграция v3→v5 + BLOB + урна + неверифицированное цело;
  все `tests\` 26/26 зелёные. `APP_VERSION = V226`, `version.json` пересобран, `--verify` сходится.
- V226 в коде/на GitHub; на `Z:` владелец обновил вручную (schema=5, media пишется). Массовый импорт/
  уборку на шаре автоматически не запускали (по слову владельца).

## V227 (09.12.2026) — ВСЕ 4 моста управления `plm_db_worker`

- **Файловый API** (`plm_api_adapter.py`): `db_worker_diagnose` (read) — точные счётчики превью/кэша/
  сирот; `db_worker_run` (write, требует `apply=true`; `phases` = `A1,A2,B|all`, `batch`, `urn`).
- **`tool.json` → `commands`**: `["db_worker_diagnose","db_worker_run"]` — кнопки быстрого запуска в
  веб-витрине Агента.
- **HTTP** (`plm_http.py`, 127.0.0.1:8767): `GET /api/db_worker/diagnose`,
  `POST /api/db_worker/run` (без `apply:true` — только план) + CORS/OPTIONS.
- **UI** (уже было в V226): окно «Аудит / БД → Превью (BLOB)».
- **CLI** (уже было): `python plm_db_worker.py diagnose|run [--apply] [--batch N] [--urn P]`.
- **Единый движок:** все мосты вызывают `plm_db_worker.run/diagnose` — одна правда, не дублируем логику.
- **Тесты:** smoke тест 7 — все 4 моста (CLI subprocess + API schema + UI attrs + HTTP GET/POST);
  `tests\` — 26/26. `APP_VERSION = V227`, `version.json` пересобран, `--verify` сходится.
- **Боевая шара `Z:` в V227 не трогалась** (только домашняя папка).


```
```



