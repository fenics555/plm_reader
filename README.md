# plm_reader V254 — данные изделий ИЗ ФАЙЛОВ Creo (без CREO)

**V254 (18.12.2026, батл 3D):** S3D3 — канал групп (varint `n_groups`, `groupIndex[nF]`); `Normal`+`normalIndex`
→ smooth-группы union-find, `lines` = границы групп + single-face; пер-frame edge-фильтр в `widget3d.js`,
`Просмотр_3D.html`, `WP_СНИППЕТ_3D_ПЛЕЕР.php`: single / groupBoundary / silhouette (`s1*s2<0`),
LEQUAL + bias 5e-4 только на lines (окно ≈0.13% габарита), CULL_FACE OFF, `n_groups=0` — валидное
состояние с fallback (dihedral 25° / silhouette+single). Тесты codec 10/10, builder 12/12, smoke 8/8.


**V248 (16.12.2026, слово владельца):** бейдж статуса регенерации. Канон `reg_status\0` + 1 байт
(`0x00` = clean, ненулевой = dirty, ключа нет = архив `PART 797`) пишется в `health.regen_state`
(схема V12); при открытии карточки пустой статус дочитывается сканером
(`plm_scanner.ensure_regen_status`); UI `/plm/` — цветной бейдж у имени файла и фильтр
«Требует регенерации» в Аудите КД (`/api/plm/audit/duplicates?regen=dirty`).

Факты — свежие цитаты из кода (09.12.2026). Исправлено: «57 ключей» (в реестре 44), ссылки на
несуществующие `fix_plm.py`/`fix_scanner.py`, строка `settings_version` (это `CURRENT_SETTINGS_VERSION = 3`,
plm_settings.py:27). Бэкап: `data\backup\pre_plm_e3_README.md`.

## 1. Назначение
- `plm_scanner.py` — «ЕДИНСТВЕННЫЙ, кто читает файлы Creo» (стр. 2), по КАРТЕ `#UGC_TOC`, «ОДИН раз в
  RAM (дисковый кеш ЗАПРЕЩЁН)» (стр. 4–5); Creo не запускается, CREOSON не нужен.
- Данные — SQLite-база `db\plm_reader.db`; показ — HTML-витрина `plm_graph.py` + `plm_graph_page.html`
  и Tk-окно. `engine.py` читает базу, публикует черновик скана, файлы Creo НЕ читает (стр. 7–8).

## 2. Архитектура
Сканер пишет только свои таблицы (стр. 6–10); связи — `plm_build_links.py`; показ — `plm_graph.py`.
Закон скана:
- «ПИШЕМ ВСЁ, что вернул сканер (закон: ничего не отбрасывать)» (стр. 1514);
- «НЕ изменился (размер+время[+хэш]) — НЕ читаем и не трогаем» (engine.py:2402; `_scan_unchanged`,
  engine.py:2391); при `scan_verify_hash` — SHA-256 против `meta` (`sha:<путь>`);
- перед записью файл чистится по `path` — перескан ЗАМЕНЯЕТ, не накапливает (стр. 1532–1546);
- V225: буфер строк на таблицу, затем `executemany` (стр. 1523, 1736–1739); `except: pass` на DELETE —
  счётчик `_del_err` (стр. 1529).

БД: `plm_schema.py` — единый источник схемы, 33 таблицы (счётчик `CREATE TABLE`), `media` (BLOB,
`sha UNIQUE`) и `occurrences` (вхождения) — стр. 172/33; тест `tests/test_schema_parity.py` (33/33).
Журнал — `journal_mode=WAL` + `busy_timeout=5000` (plm_database.py:206–207, «Единый журнал — WAL»,
владелец 09.12.2026).

Схема версионируется: `SCHEMA_VERSION = 7` (plm_database.py:69); пошаговые `MIGRATIONS` 0→7, каждая —
`CREATE/ADD/INDEX IF NOT EXISTS` + обязательный бэкап `backup/pre_migrate_*`. `_mig_4_to_5` делает
таблицу `media` (BLOB превью) штатной, `_mig_5_to_6` — статусы/систему/FTS5, `_mig_6_to_7` —
`occurrences`; их создаёт любой `migrate()`/`auto_maintain`, а не только `engine.connect`.

Превью старых баз: `plm_db_worker.py` — кэш→BLOB (A1), добор из CAD порциями (A2), безопасная уборка
в урну ТОЛЬКО после проверки `media` (B). Урна по умолчанию — `<папка_базы>/urn_legacy_previews/<ts>/`.
Автотик подключён в `auto_maintain` (настройка `db_worker_auto`), сбои не ломают скан.

HTTP: `plm_http.py` — `/preview/<id>` из `media.preview_blob`; порт 8767 на 127.0.0.1, аргумент или
`PLM_PREVIEW_PORT` (стр. 5, 92–97); fallback без BLOB — `media_cache.json` + папка `media`; порт 8765 и
витрину `ui\*`, `web\*` не трогает (стр. 4). V227 — JSON-мосты превью-работника:
`GET /api/db_worker/diagnose` и `POST /api/db_worker/run` (`{"apply":true,"phases":"A1,A2,B|all","batch":N}`;
без `apply:true` — только план).

Витрина: карточки узлов; фильтры `fm` (материал), `fd` (обозначение), `fr` (ревизия), `fdate` (дата)
(plm_graph_page.html:479–484); «показано N из M» при обрезке (стр. 579); каналы `db`, `inherit`, `dwg`,
`mfg` (plm_graph.py:288–303; plm_build_links.py:86–94).

## 3. Настройки — 47 записей `SETTINGS_SPEC` (plm_settings.py:140–234)
Дефолты — из `DEFAULT_SETTINGS` (стр. 28–132). Группы: С=СКАН, П=ПОКАЗ, СБ=СБОРКА, ПР=ПРЕВЬЮ, ПА=ПАРАМЕТРЫ.

| гр | ключ | тип | дефолт | что меняет |
|---|---|---|---|---|
| С | max_size_mb | int | 24 | порог размера |
| С | recurse | bool | true | подпапки |
| С | latest_only | bool | true | фильтр показа (скан берёт все итерации) |
| С | depth | int | 0 | глубина (0 = все) |
| С | full | bool | false | полный скан |
| С | scan_verify_hash | bool | false | сверка SHA-256 |
| С | auto_refresh | bool | true | автообновление |
| С | show_limit | int | 50000 | строк за раз |
| С | purge_keep | int | 2 | версий (Purge) |
| С | write_mentions | bool | true | mentions (39% базы) |
| П | graph_graph_layout | choice | row | строй графа |
| П | graph_card_layout | choice | row | строй связей |
| П | graph_depth | int | 3 | уровней |
| П | graph_nodes_max | int | 120 | узлов |
| П | graph_children_max | int | 25 | связей у узла |
| П | graph_list_max | int | 800 | строк |
| П | graph_links_max | int | 120 | связей в карточке |
| П | graph_card_h | int | 230 | карточка, px |
| П | graph_thumb | int | 40 | миниатюра, px |
| П | graph_page_nodes | int | 60000 | узлы страницы |
| П | graph_chunk_nodes | int | 1200 | порция узлов |
| П | lazy_first_chunk | int | 1500 | строк сразу |
| П | graph_open_browser | bool | true | браузер |
| П | graph_show_loose | bool | true | одиночки |
| П | river_step | choice | неделя | шаг бинов |
| П | river_periods | int | 0 | периоды (0=вся) |
| П | river_top | int | 10 | потоки |
| П | river_new | bool | false | новые |
| СБ | post_scan_build_links | bool | true | links |
| СБ | post_scan_build_graph | bool | true | граф-связи |
| ПР | graph_media | bool | true | ПР |
| ПР | graph_image_mode | choice | auto | auto/pict/draw/none |
| ПР | graph_media_limit | int | 0 | предел превью |
| ПР | graph_scan_budget | int | 120 | бюджет, сек |
| ПР | db_worker_auto | bool | true | авто-добор превью в BLOB после скана |
| ПР | db_worker_batch | int | 300 | CAD-файлов за один проход добора |
| ПР | db_worker_urn | text | "" | урна старых превью (пусто = рядом с базой) |
| ПА | param_layout | choice | col | в строку / под столб |
| ПА | param_glue | text | ` · ` | разделитель |
| ПА | param_max | int | 0 | максимум (0=все) |
| ПА | param_pick | list | [] | только эти |

СPECIAL (тип `special` не рисуется общим циклом, plm_settings.py:239–242): `db_dir` `""` — папка базы,
пусто = автопоиск «склад → папка инструмента» (стр. 220–222); `purge_backup_dir` `""` — бэкап Purge
(пусто = `_purge_backup\ГГГГММДД`); `config_pro` `""` — источник папок Creo; `mirror_keep` 3;
`mirror_full_only` true; `backup_keep` 3 (engine.py:714).

## 4. CLI
- `python plm_reader.py --folder --csv --max-mb --no-recurse --history ФАЙЛ[ы] --history-csv --backfill`
  (plm_reader.py:523–530); `--backfill` — добор превью в `media` (стр. 532–541).
- `python plm_reader.py rules-list|rules-preview|rules-check|analog-search|analog-index|geo-index|health [--json]`
  (V236 bridges, `plm_bridges.py`); `python self_diag.py [--json]` — тот же health через self-diag.
- `python geo_similarity_worker.py --status | --run | --top МОДЕЛЬ [--topn N] | --stop [--db ПУТЬ] [--batch N] [--rebuild] [--no-fts]`
  (V237, Этап A2): blended-близость 0.5·текст (`typename`) + 0.3·гео (гистограмма `dim_all`, бакет 1 мм)
  + 0.2·топология (соседи `graph_edges`); отпечаток — `plm_analog_sig.sim_geo`/`sim_hash` (схема V9),
  наполнение FTS `plm_search_content`. Тот же движок: `geo-index` через мост, API-команды
  `geo_index_run`/`geo_index_status`/`geo_similar`, HTTP `/api/plm/geo?model=…&top=N`, состояние
  `db\.geo_worker.json`, стоп-файл `db\.geo_worker.stop`.
- `python plm_database.py backfill-media [--db ПУТЬ]` (стр. 33, 2652); без команды — `stats`.
- `python plm_db_worker.py diagnose | run [--apply] [--batch N] [--urn ПУТЬ] [--db ПУТЬ]` —
  превью: `diagnose` (RO: без превью/в кэше/сироты) и `run` (A1 кэш→BLOB, A2 порция из CAD, B уборка
  в `<папка_базы>/urn_legacy_previews/`). Также кнопки в окне «Аудит / БД → Превью (BLOB)».
- `python plm_http.py [порт]` (аргумент или `PLM_PREVIEW_PORT`).
- `python engine.py <cmd> [model] [new]` + `--roots --limit --max-mb --n --depth --max-depth --full`
  (engine.py:4169–4182): scan · check · count · where · changes · tree · rename-plan.

## 5. API
`plm_api.py` — файловый транспорт `api\in\<имя>.json` → `api\out\<имя>.json` (стр. 4–5), пути от файла
(стр. 10), реестр `add(cmd, fn, doc, read=True, meta)`; handler `backfill_media` — write;
V227: `db_worker_diagnose` (read) и `db_worker_run` (write, `apply=true`; фазы `A1,A2,B|all`, `batch`) —
те же 4 моста, что CLI/HTTP/UI; имена в `tool.json` → `commands` для веб-витрины Агента.
V236: `rules-list` (read), `rules-preview` (read), `rules-check` (read), `analog-search` (read, `json|csv`),
`analog-index` (write, `start|stop|rebuild|status`; `apply=true` для write-действий), `health` (read) —
`self_diag.py` / `plm_bridges.py`; HTTP `GET /api/plm/health`; UI common uses `tool.json` commands.
V268: `GET /api/plm/blueprint` (read) — сводка 4 узлов конвейера для Blueprint-карты
«Карта работы» в /plm/ (ro-COUNT, TTL-кэш 60 с, к шаре не обращается); прокси 8765→8767 —
`agent\plm_nav_api.py`. Тест: `tests/test_blueprint_v268.py`.

## 6. Обновление / релиз
- `APP_VERSION` на диске — `V228` (plm_reader.py:37); `version.json` пересобирается из него.
  V229: ремонт локальных файлов по манифесту (repair) + GUI manifest; V228: P2 — `occurrences` (схема 7), API вариантов/ревизий, `.docx`-экспорт; V227: ВСЕ 4 моста
  `plm_db_worker` — CLI (`plm_db_worker.py diagnose|run`), файловый API (`db_worker_diagnose`/`db_worker_run`),
  HTTP (`/api/db_worker/diagnose|run`), UI («Аудит/БД → Превью (BLOB)»); `tool.json` → `commands`.
  V226: `SCHEMA_VERSION=5` (`_mig_4_to_5`), тик в `auto_maintain`, настройки `db_worker_*`.
- `python make_version_json.py "<notes>"` — поля `version`, `version_num`, `date`, `notes`,
  `schema_version`, `files`, `remove`; хеш `sha256` нормализованного (CRLF→LF); `--verify` сверяет
  манифест с диском, выход 1 при расхождениях (0 = 100% сходимость).
- **Манифест version.json (обязательно):** любая правка `engine.py`, `plm_api_adapter.py`,
  `plm_reader.py`, `plm_toolwin.py` или `tool.json` требует пересборки
  `python make_version_json.py "<notes>"` и `python make_version_json.py --verify`. Иначе обновление
  на Z/Гит падает с `SHA-256 mismatch: [engine.py, plm_api_adapter.py]`. В окне PLM есть кнопка
  **«Манифест version.json»** с текущими `version/schema/files`; pre-push автоматически зовёт
  `--verify` и блокирует push при расхождении.
- Релизный репозиторий — `fenics555/plm_reader` (ветка `master`, вынос из `creo-agent` 17.12.2026). Правило шары: `Z:\PTC\CREO-START\plm_reader` агент
  не трогает, `sync_to_share.ps1` не запускать (AGENTS.md §1–2).
- Гейт перед push: py_compile → `smoke_plm_reader.py` (`SMOKE OK`, headless) → тесты `tests\` →
  `make_version_json.py --verify`. `smoke_plm_reader.py` ЕСТЬ на диске (V225+): тест 6 — миграция
  `schema_version=3 → 7` + BLOB + урна; тест 7 — все 4 моста `plm_db_worker` (CLI + файловый API + UI +
  HTTP `/api/db_worker/diagnose|run`); P2: `smoke_plm_nav.py` проверяет occurrences/variants/revisions/docx/compare.
