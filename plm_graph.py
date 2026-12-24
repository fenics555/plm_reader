# -*- coding: utf-8 -*-
"""plm_graph.py — PDM-Консоль: автономная HTML-страница графа изделий (без Creo).

Собирает из БАЗЫ plm_reader (таблицы snapshots/links/derived) один файл
`CREO_GRAPH.html` рядом с базой: список моделей с поиском/фильтрами, превью,
состав/входимость, SVG-граф с цветными связями (6 категорий).

Канон дома:
  * только stdlib; никаких внешних CDN — страница работает без интернета;
  * самопроверка JS перед выпуском (дисбаланс скобок / дубли функций → ОТКАЗ);
  * ничего не меняет в базе — только читает.

Запуск из инструмента:  «PDM-Консоль» → открывается в браузере.
Из командной строки:    python plm_graph.py [--no-open]
"""
import json
import os
import re
import sys
from collections import Counter as _Counter
from collections import defaultdict
from creo_read import canon_model as canon_model

HERE = os.path.dirname(os.path.abspath(__file__))


def _out_dir():
    """Куда писать страницу: КОРЕНЬ ИНСТРУМЕНТА НА СКЛАДЕ (рядом с папкой `db`), иначе — `HERE`.

    🔴 V145 (владелец: «в следующий раз окно ХТМЛ открыл — графа нет»): БЫЛО `DST` всегда
    в папке ИНСТРУМЕНТА (`D:` при запуске из `D:\\AI\\tools\\...`). А окно/ярлык владельца
    открывает страницу на ШАРЕ: `Z:\\PTC\\CREO-START\\plm_reader\\CREO_GRAPH.html` (проверено —
    именно этот путь в браузере). Итог: свежая страница ложилась в `D:`, а открывалась СТАРАЯ с
    шары («графа нет», «связи пустые»). Теперь пишем в КОРЕНЬ инструмента, найденный от активной
    базы: `<папка базы>\\..` (база лежит в `<инструмент>\\db\\plm_reader*.db`).
    """
    try:
        import engine as _e
        adb = _e.active_db()
        if adb:
            root = os.path.dirname(os.path.dirname(adb))     # <инструмент>\db\файл.db → <инструмент>
            if root and os.path.isdir(root) and os.path.basename(root).lower() != "db":
                return root
            # база лежит прямо в папке инструмента (не в db) — берём её папку
            d = os.path.dirname(adb)
            if d and os.path.isdir(d):
                return d
    except Exception:
        pass
    return HERE


DST = os.path.join(HERE, "CREO_GRAPH.html")     # значение по умолчанию (папка инструмента)


def dst_path():
    """АКТУАЛЬНЫЙ путь страницы: корень инструмента НА СКЛАДЕ (см. `_out_dir`).

    ⚠️ Считается В МОМЕНТ ВЫПУСКА, а не при импорте модуля: активная база становится
    известна позже (и на другой машине папка иная). Иначе `DST` «залипал» на папку базы
    (`…\\db\\`), и владелец снова не находил свежую страницу по своему ярлыку.
    """
    try:
        return os.path.join(_out_dir(), "CREO_GRAPH.html")
    except Exception:
        return os.path.join(HERE, "CREO_GRAPH.html")


def data_js_path():
    """АКТУАЛЬНЫЙ путь порций данных (рядом со страницей)."""
    try:
        return os.path.join(_out_dir(), "CREO_GRAPH_data.js")
    except Exception:
        return os.path.join(HERE, "CREO_GRAPH_data.js")
# Режим изображений из настроек (auto/pict/draw/none) — ставится в main/collect.
_media_mode = "auto"
# Предел чтения файлов и бюджет времени (сек) — из настроек; защита от зависания на сети Z:.
_media_max = 0                      # V107: 0 = БЕЗ ПРЕДЕЛА (собрать превью у всех файлов)
_scan_budget = 600.0                # V107: 120 → 600 с (полный сбор превью идёт фоном)
count_media = 0                     # сколько превью уже в кэше (глобально)
# Шаблон страницы: рядом с инструментом (переносимость), при отсутствии — из env.
TEMPLATE = os.path.join(HERE, "plm_graph_page.html")

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

try:
    import engine                      # рядом с этим файлом — самодостаточно
except Exception:                      # noqa: BLE001
    engine = None


# ---------------------------------------------------------------- данные из базы
def _norm(name):
    """Стем модели из имени файла/модели (как в engine)."""
    s = (name or "").strip()
    low = s.lower()
    for suf in (".prt.", ".asm.", ".prt", ".asm", ".drw."):
        i = low.find(suf)
        if i > 0:
            return s[:i].upper()
    return s.upper()


def _is_service(name):
    """V121: СЛУЖЕБНАЯ «база»/шаблон — НЕ модель (в `snapshots` её нет, узла не будет).

    `MM_ASSY`, `SBORKA_MM`, `MM_PART` в базе значатся как `base` у 58% записей `derived`
    (11 665 из 19 952), но самой модели нет → ребро через неё приклеивалось к ЧУЖОМУ узлу.
    Тот же список, что `SVC` в build_html — держать согласованным.
    """
    return bool(re.match(r"^(SBORKA_MM|SBORKA_MFG|MFG_NC|MFG_NC_NEW|INLBS_MFG_NC|MM_PART|"
                         r"MM_ASSY|MM_|TEMPLATE|REGEN_BACKUP|NONE|NULL)$",
                         (name or "").strip(), re.I))


def _kind_by_path(path):
    """Тип модели ПО РАСШИРЕНИЮ файла (без чтения) — чтобы .asm не показывался как PRT.

    V104: файл может быть недоступен (сеть/бюджет превью) — тип всё равно нужен.
    Точное уточнение (ASSEMBLY/ASSEM_MFG) делает чтение файла, когда оно есть.
    """
    low = (path or "").lower()
    if ".asm." in low or low.endswith(".asm"):
        return "ASSEMBLY"
    if ".prt." in low or low.endswith(".prt"):
        return "PART"
    if ".drw." in low or low.endswith(".drw"):
        return "DRAWING"
    return "?"


def _media_cache_path():
    """Путь к `media_cache.json` — РЯДОМ С АКТИВНОЙ БАЗОЙ (V142).

    🔴 Раньше: всегда `<папка инструмента>\\db\\media_cache.json`. Но превью и база живут
    на ШАРЕ (`Z:\\PTC\\CREO-START\\plm_reader\\db\\`), а инструмент — на `D:`. Итог: HTML
    показывал «узлов с превью: 0», хотя 33 725 превью лежали готовыми. Теперь кэш ищем
    рядом с активной базой (`engine.active_db()`), с откатом на папку инструмента.
    """
    try:
        import engine as _e
        adb = _e.active_db()
        if adb:
            p = os.path.join(os.path.dirname(adb), "media_cache.json")
            if os.path.isfile(p):
                return p
    except Exception:
        pass
    return os.path.join(HERE, "db", "media_cache.json")


def _load_media_cache():
    """Кэш: путь файла → (превью1, превью2). Чтобы НЕ читать файлы каждый раз (сеть Z:).

    Первый прогон — собирает и сохраняет; последующие берут готовое мгновенно.
    """
    p = _media_cache_path()
    if os.path.isfile(p):
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return {k: tuple(v) for k, v in data.items()}
        except Exception:              # noqa: BLE001
            pass
    return {}


def _save_media_cache(cache):
    try:
        d = os.path.dirname(_media_cache_path())
        if not os.path.isdir(d):
            os.makedirs(d)
        with open(_media_cache_path(), "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    except Exception as exc:                 # noqa: BLE001
        import plm_logger as _LOG
        _LOG.emit("db", "ERROR", "plm_graph media_cache_save", 0, False, str(exc))
        pass


def _media_ids(con):
    """V225: id строк таблицы `media` (BLOB в базе) — модель → id.

    Нужен для `/preview/<mid>` (сервер plm_http.py, порт 8767). Disk-fallback
    (`media_cache.json` + папка `media`) остаётся для file://.
    """
    out = {}
    try:
        for _mid, _mm in con.execute(
                "SELECT id, model FROM media WHERE preview_blob IS NOT NULL"):
            _k = canon_model(_mm) or _norm(_mm)
            if _k and _k not in out:
                out[_k] = _mid
    except Exception as exc:                 # noqa: BLE001
        import plm_logger as _LOG
        _LOG.emit("db", "WARN", "plm_graph media_ids", 0, False, str(exc))
        pass
    return out


def plm_edges():
    """V136: ЕДИНЫЙ ИСТОЧНИК СВЯЗЕЙ — ТЕПЕРЬ ПРОКСИ НА `plm_links.edges()` (ДОГМА §4/§5).

    Владелец: «разве могут быть несколько графов и связей в одной плм-ридере?» — «база одна,
    граф один, связи одни и те же»; 28.10.2026: «ВЕЗДЕ ВСЁ РАЗНОЕ. НО ТАКОГО НЕ МОЖЕТ БЫТЬ В ПЛМ».

    Раньше связь строилась ЗДЕСЬ своей реализацией, а рядом — ещё шесть чужих (`build_html`,
    `collect_by_path`, `collect_from_db`, окно, dbview). Теперь построение ОДНО — в `plm_links.py`;
    эта функция только переводит его в прежний формат {from,to,type,qty,channel}, чтобы не
    ломать существующих потребителей.
    """
    try:
        import plm_links as _L
    except Exception:                  # noqa: BLE001
        return []
    return _L.edges(engine)





_WARNED = set()            # plm-3: анти-спам — одна строка на op (функцию зовут в цикле)


def topo_neighbors(con, model):
    """V270: ЕДИНЫЙ источник соседей модели — `graph_edges`, при пустоте — fallback `links`.

    Дубль `graph_edges -> links` жил в `analog_index_worker._topo_sig` и
    `geo_similarity_worker._topo_set` (один код в двух worker'ах) — теперь дом один.
    Возвращает `set` без сортировки; фильтрация имён — на стороне вызывающего.
    """
    nb = set()
    try:                               # noqa: S110 — старой схемы может не быть
        for r in con.execute(
                "SELECT DISTINCT other FROM ("
                "SELECT \"to\" AS other FROM graph_edges WHERE \"from\"=? "
                "UNION SELECT \"from\" AS other FROM graph_edges WHERE \"to\"=?)", (model, model)):
            if r[0]:
                nb.add(r[0])
    except Exception as exc:           # noqa: BLE001, S110 — старой схемы может не быть
        if "graph_edges" not in _WARNED:
            _WARNED.add("graph_edges")
            import plm_logger as _LOG
            _LOG.emit("db", "WARN", "plm_graph topo_neighbors", 0, False, str(exc))
        pass
    if not nb:
        for r in con.execute("SELECT DISTINCT child FROM links WHERE parent=?", (model,)):
            if r[0]:
                nb.add(r[0])
        for r in con.execute("SELECT DISTINCT parent FROM links WHERE child=?", (model,)):
            if r[0]:
                nb.add(r[0])
    return nb


def collect_from_db(media_dir=None):
    """Узлы и рёбра из базы plm_reader (+ превью и размеры из файлов, если доступны).

    Схема (engine.SCHEMA): snapshots(path, model, folder, size, volume, material, name,
    designation, rev, author, revdate, role, seen, hist, creo, created);
    links(parent, child, qty, source); derived(child, base, kind, source).

    media_dir задан → из КАЖДОГО файла вырезается превью (по сигнатуре, SHA-256) и
    кладётся в media_dir. Возвращает (nodes, edges) или (None, None), если базы нет.
    """
    if engine is None:
        return None, None
    try:
        con = engine.connect()
    except Exception:                  # noqa: BLE001
        return None, None
    nodes, edges = {}, []
    import hashlib
    _c = _load_media_cache() if media_dir else {}
    _mid = _media_ids(con)          # V225: id превью в базе (`/preview/<mid>`)
    try:
        for row in con.execute("SELECT model, path, volume, material, creo, role, size, "
                               "designation, rev FROM snapshots"):
            model = _norm(row[0]) or _norm((row[1] or "").split("\\")[-1])
            if not model:
                continue
            role = (row[5] or "").upper()
            creo = (row[4] or "")
            v = ""
            if creo:
                v = creo if creo.upper().startswith("CREO") else ("Creo " + creo)
            path = row[1] or ""
            img = ""
            img2 = ""                                  # второй вид (чертёж), если есть
            # 🔴🔴 ПРЕВЬЮ — ИЗ КЭША, БЕЗ ЧТЕНИЯ ФАЙЛОВ (V160, закон «показ только базу»).
            # Раньше показ читал ФАЙЛЫ (open(path,"rb")) ради картинки. Но превью собирает
            # СКАНЕР в `db\media\` + индекс `media_cache.json` (файл = SHA-256, без дублей).
            # Здесь только берём готовое из кэша/папки. Файл Creo НЕ открываем.
            if media_dir and path:
                _hit = _c.get(path)
                if _hit:
                    img, img2 = (_hit + [""])[0], (_hit[1] if len(_hit) > 1 else "")
                else:
                    _fname = hashlib.sha256(path.encode("utf-8")).hexdigest()[:20]
                    for _ex in ("jpg", "bmp", "png"):
                        _p = os.path.join(media_dir, _fname + "." + _ex)
                        if os.path.isfile(_p):
                            img = _fname + "." + _ex
                            break
            # 🔴 V160: `kind`/`mfg` — ИЗ БАЗЫ (роль), а не из чтения файла.
            mfg = "MFG" in role or path.lower().endswith(".m_p")
            kind = ("ASSEMBLY" if path.lower().endswith(".asm") else
                    "DRAWING" if path.lower().endswith(".drw") else
                    "PART" if path.lower().endswith(".prt") else "?")
            if not img and model in nodes:          # уже есть узел с превью — не затираем
                continue
            nodes[model] = {"k": kind, "v": v, "c": v, "m": mfg, "i": img, "i2": img2,
                            "s": int(row[6] or 0), "p": path,
                            # V225 ЕДИНАЯ СХЕМА УЗЛА: все поля карточки — здесь же.
                            "vol": int(row[2] or 0), "d": row[7] or "", "r": row[8] or "",
                            "t": kind, "mid": _mid.get(canon_model(model) or model) or "",
                            "dm": {"Материал": row[3]} if row[3] else {},
                            "role": role}
        # V128: ЕДИНАЯ ЛОГИКА СВЯЗЕЙ (как в collect_by_path — «база одна, связи одни»).
        # Владелец: «разве могут быть несколько графов и связей в одной плм-ридере?»
        # Раньше ЗДЕСЬ (запасной путь) производность `derived` шла в ТОТ ЖЕ канал `db`, что и
        # физический состав `links`, и вид назывался «заготовка». Теперь — как в основном пути:
        # `links` → канал `db` (состав/входимость), `derived` → канал `inherit` (база наследования),
        # а вид связи берётся КАК ЗАПИСАНО В ФАЙЛЕ (копия / исполнение / производная).
        agg = {}

        def add_edge(fr, to, typ, q, ch="db"):
            if fr and to and fr != to and fr in nodes and to in nodes:
                k = (fr, to, typ, ch)
                agg[k] = agg.get(k, 0) + int(q or 1)

        # V134: источник различаем — `mentions` не связь, `family` = исполнения, `asm_comp` = структура
        # 🔴🔴 04.11.2026: ДОБАВЛЕНЫ НОВЫЕ КАНАЛЫ (`dwg`, `mfg`) — они писались в базу,
        # но граф отправлял их в `else` → показывались как «деталь» (НЕВЕРНО).
        #   `dwg` = ЧЕРТЁЖ → МОДЕЛЬ (Dwg_Models/Model_refs; у модели 1:N чертежей)
        #   `mfg` = МАНУФАКТУРИНГ → ИЗДЕЛИЕ (`ref_model_info`)
        # Владелец: «ХТМЛ переписал чтобы выводило как положено?» — теперь как положено.
        for row in con.execute("SELECT parent, child, qty, source FROM links"):
            _src = (row[3] or "").strip().lower()
            if _src == "mentions":
                continue
            _typ = ("исполнение" if _src == "family"
                    else "чертёж" if _src == "dwg"
                    else "мануфактуринг" if _src == "mfg"
                    else "структура" if _src == "asm_comp" else "деталь")
            add_edge(_norm(row[0]), _norm(row[1]), _typ, row[2], "db")
        for row in con.execute("SELECT child, base, kind FROM derived"):
            if _is_service(_norm(row[0])) or _is_service(_norm(row[1])):
                continue                     # служебные базы (MM_ASSY/SBORKA_MM) — не модели
            k0 = (row[2] or "").lower()
            if "коп" in k0:
                typ = "копия"
            elif "наслед" in k0:
                typ = "исполнение"
            else:
                typ = "производная"
            add_edge(_norm(row[0]), _norm(row[1]), typ, 1, "inherit")
        for (fr, to, typ, ch), q in agg.items():
            edges.append({"from": fr, "to": to, "type": typ, "qty": q, "channel": ch})
    except Exception as exc:                 # noqa: BLE001
        import plm_logger as _LOG
        _LOG.emit("db", "WARN", "plm_graph collect_from_db", 0, False, str(exc))
        pass
    finally:
        try:
            con.close()
        except Exception:              # noqa: BLE001
            pass
    return (nodes, edges) if nodes else (None, None)
# ------------------------------------------------------- превью и связи из файлов
PAT_COMP = re.compile("компонент id (\\d+) \\(([^)]{1,64}\\.(?:PRT|ASM))\\)".encode("utf-8"))
PAT_DN = re.compile(rb"d \d+ \(([A-Za-z0-9_\-\.]{2,60}?\.(?:PRT|ASM))\)", re.I)
PAT_COMPIDS = re.compile(rb"@comp_ids", re.I)
PAT_TYPE = re.compile(rb"#UGC:\d+\s+([A-Z/_]+)")
PAT_NAME = re.compile(rb"([A-Za-z0-9][A-Za-z0-9_\-\.]{3,47}\.(?:PRT|ASM))", re.I)
RE_CREO = re.compile(rb"#Creo\s+TM\s+([0-9]+(?:\.[0-9]+)?)")
RE_PROE = re.compile(rb"[Pp]ro/?[Ee]ngineer", re.I)
# --- ПРЕВЬЮ: ПЕРЕЕХАЛО В `creo_read.py` (V140, 28.10.2026) -------------------
# Владелец: «Скан же должен и превью собирать, если оно читается в лоб???»
# Правило §96.1: ПОКАЗ не читает файлы Creo. Вырезка превью читает файл → её место
# в общем модуле чтения `creo_read.py`, а собирает её СКАНЕР.
# Здесь оставлены ТОНКИЕ ПРОКСИ (§М.13.2 «выносить, а не удалять»), чтобы все прежние
# потребители (`collect_by_path`, `collect_from_db`, `collect_from_snapshots`) работали
# без правок. Удалять прокси можно, когда в них пропадёт нужда.
import creo_read as _CR_MEDIA

_SOF = _CR_MEDIA._SOF
jpeg_size = _CR_MEDIA.jpeg_size
_find_jpg = _CR_MEDIA._find_jpg
_find_bmp = _CR_MEDIA._find_bmp
cut_preview = _CR_MEDIA.cut_preview




# ---------------------------------------------------------------- самопроверка JS
def selfcheck(html):
    """Проверка перед выпуском (грабля 23.10.2026: дубль функции → ПУСТОЕ ОКНО).

    Без неё страница молча открывается пустой: JS падает на синтаксисе.
    Проверяем: баланс {}, отсутствие дублей функций, остатков литералов,
    экранированных \\uXXXX.
    """
    m = re.search(r"<script>(.*)</script>", html, re.S)
    if not m:
        return ["нет <script>"]
    js = m.group(1)
    errs = []
    # V225: `</script>` внутри строковых данных обрывает блок JS → страница ПУСТАЯ.
    # Генератор экранирует `</` → `<\/`; здесь — контроль, что экранирование не обошли.
    if "</script>" in js:
        errs.append("в данных есть </script> — браузер оборвёт блок JS (нужен эскейп <\\\\/)")
    code = re.sub(r'"(\\.|[^"\\])*"', '""', js)
    code = re.sub(r"'(\\.|[^'\\])*'", "''", code)
    code = re.sub(r"//[^\n]*", "", code)
    deep = 0
    for ch in code:
        if ch == "{":
            deep += 1
        elif ch == "}":
            deep -= 1
    if deep != 0:
        errs.append("дисбаланс фигурных скобок в JS: %+d" % deep)
    fns = re.findall(r"function\s+([A-Za-z_$][\w$]*)\s*\(", js)
    for name, cnt in _Counter(fns).items():
        if cnt > 1:
            errs.append("дубль функции %s (%d раз) — окно останется ПУСТЫМ" % (name, cnt))
    # ⚠️ ОТКАЗ ОТ ПРОВЕРКИ ДУБЛЕЙ `const/let`: без JS-парсера она НЕДОСТИЖИМА ТОЧНО.
    # Проверено 3 подхода (по числу вхождений, по отступу, по уровню `{}`) — ВСЕ дают ложные
    # срабатывания (`c`, `k`, `v`, `el` в разных функциях одного top-level уровня — это ЗАКОННО)
    # и БЛОКИРУЮТ выпуск рабочей страницы. Вред больше пользы.
    # Реальная защита от «пустой страницы» — ниже: проверка, что данные и ключевые функции
    # ВЫЖИЛИ в готовом HTML (`__DATA__` подставлен, узлы есть). Дубль `const cols` ловится
    # обычным тестом выпуска (см. приёмку в отчётах ноги).
    for lit in ("__DATA__", "__STATS__", "__MEDIA__", "__DEPTH__", "__NODESMAX__",
                "__CHILDMAX__", "__LISTMAX__", "__LINKSMAX__", "__CARDH__", "__THUMB__"):
        if lit in html:
            errs.append("не подставлен литерал %s" % lit)
    # `\u00XX` опасен ТОЛЬКО в КОДЕ JS. В данных (JSON-строках) это штатный эскейп
    # управляющих символов из базы Creo — он допустим. Поэтому сначала убираем строки.
    esc = re.findall(r"\\u00[0-9a-fA-F]{2}", code)
    if esc:
        errs.append("экранированные \\uXXXX в коде JS: %d" % len(esc))
    # ГРАБЛЯ 23.10.2026: граф пуст, если уровень считать как строку (depth * "d" = NaN).
    if re.search(r"\*\s*dir\b", js) and 'var dir' not in js and 'const sign' not in js:
        errs.append("граф: уровень считается как depth * dir (строка) → NaN → пустой граф")
    # Проверка картинок делается В PYTHON (plm_graph), а не в JS — поэтому здесь только
    # убеждаемся, что страница знает про два превью (i и i2).
    if '"i2"' not in js and "n.i2" not in js:
        errs.append("граф: страница не показывает второй вид (чертёж)")
    # 🔴 ГРАБЛЯ 24.10.2026: страница падала с `SyntaxError: Unexpected number` — в шаблоне
    # использовали ИМЯ вида `__LISTMAX__`, а генератор подставляет туда ЧИСЛО → `window.800`.
    # Проверяем, что после подстановки не осталось обращений `X.<число>` и `__ИМЯ__` в коде.
    js_nc = re.sub(r"//[^\n]*", "", js)                 # без комментариев (там бывают примеры)
    js_nc = re.sub(r"/\*.*?\*/", "", js_nc, flags=re.S)  # и без блочных
    bad_num = re.findall(r"(?:window|document|this|root)\s*\.\s*\d", js_nc)
    if bad_num:
        errs.append("битая подстановка: обращение к свойству числом (%d шт.) — "
                    "не используйте имена __XXX__ в JS" % len(bad_num))
    left = re.findall(r"__[A-Z_]{3,}__", js_nc)
    # допускаем ТОЛЬКО известные подставляемые литералы (они уже заменены генератором)
    left = [x for x in left if x not in ("__DATA__", "__STATS__", "__MEDIA__")]
    # 🔴🔴 V143 (живая находка 30.10.2026): `__XXX__` бывает ЧАСТЬЮ ИМЕНИ МОДЕЛИ из базы
    # (`CHIP_CONVEYOR__OPTION__ST30--13` — 64 модели, 448 связей!). Тогда это НЕ ошибка
    # подстановки, а ЗАКОННЫЕ данные (догма: «имена моделей задаются человеком и могут быть
    # любыми»). Раньше `selfcheck` отбивал страницу с сообщением «неподставленный литерал
    # __OPTION__» — и HTML НЕ ВЫПУСКАЛСЯ вовсе (владелец: «хтмл так и не открывается»).
    # Лечение: проверяем литералы ТОЛЬКО в коде JS (строки данных уже вырезаны выше в `code`;
    # тем же способом вырезаем строки в `js_nc`).
    js_code_only = re.sub(r'"(?:\\\\.|[^"\\\\])*"', '""', js_nc)
    js_code_only = re.sub(r"'(?:\\\\.|[^'\\\\])*'", "''", js_code_only)
    left = [x for x in left if x in re.findall(r"__[A-Z_]{3,}__", js_code_only)]
    if left:
        errs.append("в JS остались неподставленные литералы: %s" % ", ".join(sorted(set(left))[:5]))
    # баланс круглых/квадратных скобок (частая причина «страница пустая»)
    for op, cl, name in (("(", ")", "круглых"), ("[", "]", "квадратных")):
        code2 = re.sub(r'"(?:\\.|[^"\\])*"', '""', js)
        code2 = re.sub(r"'(?:\\.|[^'\\])*'", "''", code2)
        code2 = re.sub(r"//[^\n]*", "", code2)
        if code2.count(op) != code2.count(cl):
            errs.append("дисбаланс %s скобок в JS: %d vs %d"
                        % (name, code2.count(op), code2.count(cl)))
    return errs


# --------------------------------------------------------------------- HTML-страница
def load_settings():
    """Настройки графа из settings.json (правило дома: НЕ зашивать в код).

    Ключи: graph_depth, graph_nodes_max, graph_children_max, graph_list_max,
    graph_links_max, graph_card_h, graph_thumb, graph_media, graph_open_browser.
    Недостающие берутся из plm_settings.DEFAULT_SETTINGS.
    """
    # Умолчания графа. 23.10.2026: лимиты ПОДНЯТЫ по слову владельца («графа нет») —
    # при depth 3 / children 25 / nodes 120 на экран попадало 55 узлов из ветки на 344 связи,
    # и граф выглядел «пустым». Настройки читаются из settings.json, если ключи там есть.
    # V104: graph_page_nodes 12000 → 60000 — на боевой базе 21 868 моделей СО СВЯЗЯМИ, и при
    # старом лимите ~10 000 связанных моделей ВООБЩЕ не попадали в страницу (владелец не мог
    # найти DF-STP2-VDF / 170META-2-МОДЕЛЬ-ВЕРХА — «не выводит ни картинку, ни чертёж»).
    # Ленивая загрузка (порции) держит страницу быстрой даже при 60 000 узлов.
    cfg = {"graph_depth": 4, "graph_nodes_max": 400, "graph_children_max": 60,
           "graph_list_max": 800, "graph_links_max": 120, "graph_card_h": 230,
           "graph_thumb": 40, "graph_media": True, "graph_image_mode": "auto",
           "graph_chunk_nodes": 1200, "lazy_first_chunk": 1500,   # V104: показываем и их
           # V107: предел превью 25000 → 0 (без предела): потолок оставлял 22 000 файлов без
           # картинок, хотя превью в файлах есть. Бюджет времени 120 → 600 с (сбор идёт фоном).
           "graph_media_limit": 0, "graph_scan_budget": 600, "graph_page_nodes": 60000,
           # V120: библиотечные «одиночки» (эталоны без связей) — в страницу (338 моделей).
           "graph_show_loose": True,
           "graph_open_browser": True}
    try:
        import plm_settings
        cfg.update({k: v for k, v in plm_settings.load_settings_file().items() if k in cfg})
    except Exception:                  # noqa: BLE001
        try:
            p = os.path.join(HERE, "settings", "settings.json")
            if os.path.isfile(p):
                with open(p, encoding="utf-8") as fh:
                    raw = json.load(fh)
                cfg.update({k: v for k, v in raw.items() if k in cfg})
        except Exception:              # noqa: BLE001
            pass
    return cfg


def _js_json(obj):
    """V225: JSON для страницы — безопасный для JS-блока.

    `</` → `<\\/` (браузер не оборвёт `<script>` на строке данных),
    U+2028/U+2029 → эскейп (в JS это разделители строк → SyntaxError).
    """
    return (json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
            .replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def build_html(nodes, edges, media_dir, stats_extra=None):
    """Собирает автономную страницу (0 CDN) и возвращает текст HTML."""
    # V122: ОТДЕЛЬНОЕ соединение для «железной» сверки физических пар (`links`).
    # Рёбра приходят из `collect_by_path` уже разложенными по именам/путям, и `remap` может
    # привести соседа к «представителю имени» — пары, которой в базе НЕТ. Сверка нужна, чтобы на
    # карточке не появлялись чужие соседи (владелец: «DIN912 — входит в 5 сборок ))), хотя 2»).
    con_pairs = None
    try:
        if engine is not None:
            con_pairs = engine.connect()
    except Exception:                  # noqa: BLE001
        con_pairs = None
    # V104: ОДНА строка на МОДЕЛЬ-соседа (жалоба владельца «HB72501-401 подряд десятки раз»).
    # У имени бывает много путей (HB72501-401 — 98), и в «связях» появлялись все пути одной
    # модели подряд. Сворачиваем по ИМЕНИ соседа (+тип): количество суммируется, а путь-дубль
    # не показывается. Ключ узла (индекс) берём — самый «богатый» путь, чтобы ссылка вела.
    # Приоритет типа при склейке: «заготовка»/«копия» важнее «деталь» (их и показываем).
    _TPRI = {"деталь": 0, "заготовка": 1, "база/заготовка": 1, "копия": 2}

    # V121: ФИЗИЧЕСКИЕ связи (`channel="db"`) — в «Состав»/«Куда входит»; ПРОИЗВОДНОСТЬ
    # (`channel="inherit"`) — в ОТДЕЛЬНЫЙ блок «База наследования», иначе 44% рёбер на
    # карточке были «не своими» (владелец: «DIN912 — исполнения входят в кучу сборок»).
    def _merge(lst, side):
        """Одна строка на МОДЕЛЬ-соседа. Типы одной пары склеиваем (берём «сильнейший»)."""
        res = {}
        for e in lst:
            nm = (nodes.get(e[side], {}) or {}).get("n") or e[side]
            cur = res.get(nm)
            if cur is None:
                res[nm] = {"idx": e[side], "type": e.get("type", ""),
                           "qty": int(e.get("qty", 1) or 1)}
            else:
                cur["qty"] += int(e.get("qty", 1) or 1)
                if _TPRI.get(e.get("type", ""), 0) > _TPRI.get(cur["type"], 0):
                    cur["type"] = e.get("type", "")
        return [{"key": v["idx"], "type": v["type"], "qty": v["qty"]} for v in res.values()]

    # V121: разделяем рёбра на ФИЗИЧЕСКИЕ и ПРОИЗВОДНЫЕ (наследование базы).
    # 🔴 V145 (владелец: «внизу должен строиться графсвязей, окна пустые»): РАНЬШЕ
    # «Состав»/«Куда входит» строились ТОЛЬКО по `channel != "inherit"` — и у модели, где
    # связи ЕСТЬ, но все они наследование/копия/производная (`0_005`: 6 рёбер), обе колонки
    # были ПУСТЫ («0 связей»), хотя «БАЗА НАСЛЕДОВАНИЯ» показывала 4. Теперь СОСТАВ берём из
    # ВСЕХ рёбер, а вид (structure/inherit/derive/copy/variant) показывается в самой строке.
    # 🔴🔴 V156 (владелец: «в „состав“ выводит список исполнений, а должно быть: у детали —
    # УНАСЛЕДОВАННЫЕ (заготовка/отливка), у сборки — подсборки и детали; в „куда входит“ —
    # СБОРКИ + исполнения, а не только исполнения»): РАЗЛОЖЕНИЕ ПО СМЫСЛУ.
    # Что было: `_phys = ВСЕ рёбра` ⇒ `variant` (ИСПОЛНЕНИЯ семейства, 197 шт у `DIN94`)
    # попадали в «СОСТАВ». Это НЕ состав: исполнение — вариант семейства, а не компонент.
    # Теперь:
    #   СОСТАВ / КУДА ВХОДИТ  ← structure (компоненты сборки) + inherit/derive/copy (наследование)
    #   ИСПОЛНЕНИЯ            ← variant (отдельной колонкой)
    # 🔴🔴 V158 (владелец: «„Куда входит“ должно выводить СБОРКИ + исполнения; а в „Исполнения
    # семейства“ — только исполнения»): ИСПОЛНЕНИЯ ЛЕЗЛИ В «ВХОДИТ» ЧЕРЕЗ ВТОРОЙ КАНАЛ.
    # ЗАМЕР `DIN912`: `structure/down` 1378 · `structure/up` 1377 · `variant/down` 1375 —
    #   среди `structure` были ТЕ ЖЕ исполнения (`DIN912-M`, `DIN912-M10`…), т.е. одна связь
    #   лежала в базе ДВАЖДЫ (как `family` И как `structure`) ⇒ «КУДА ВХОДИТ» показывал
    #   исполнения вместо сборок.
    # ЛЕЧЕНИЕ: пары, которые УЖЕ есть в `variant` (исполнения), исключаем из `_phys`.
    _var_pairs = set()
    for _e in edges:
        if _e.get("kind") == "variant":
            _var_pairs.add((_e["from"], _e["to"]))
            _var_pairs.add((_e["to"], _e["from"]))     # обе стороны — это исполнение
    _down_pairs = set((_e["from"], _e["to"], _e.get("kind"))
                      for _e in edges if _e.get("dir") == "down")
    _variant = [e for e in edges if e.get("kind") == "variant"]
    _phys = [e for e in edges
             if e.get("kind") != "variant"
             and (e["from"], e["to"]) not in _var_pairs
             and not (e.get("dir") == "up"
                      and (e["from"], e["to"], e.get("kind")) in _down_pairs)]
    _inh = [e for e in edges if e.get("channel") == "inherit"]
    out_, in_ = defaultdict(list), defaultdict(list)
    for e in edges:
        out_[e["from"]].append(e)
        in_[e["to"]].append(e)
    # 🔴 V145: НАПРАВЛЕНИЕ — по `dir`, а НЕ по `from/to`. Рёбра достройки (`dir="up"`) идут
    # ОТ детали К сборке — по `from/to` они попали бы в «Состав» (перепутано!). Раскладываем:
    #   dir="down"/"base" → ребро в «СОСТАВ» (из чего состоит / на чём построена);
    #   dir="up"          → ребро в «КУДА ВХОДИТ» (достроенная обратная входимость).
    out_p, in_p = defaultdict(list), defaultdict(list)
    for e in _phys:
        d = e.get("dir", "down")
        if d == "up":
            in_p[e["from"]].append(e)      # «куда входит» для УЗЛА-детали
            out_p[e["to"]].append(e)       # обратная сторона: у сборки это состав
        else:
            out_p[e["from"]].append(e)
            in_p[e["to"]].append(e)
    # и ТОЛЬКО для производных (блок «База наследования»)
    out_i, in_i = defaultdict(list), defaultdict(list)
    for e in _inh:
        out_i[e["from"]].append(e)
        in_i[e["to"]].append(e)
    # V121: «Состав»/«Куда входит» строим ТОЛЬКО по ФИЗИЧЕСКИМ связям (`out_p`/`in_p`).
    out_m = {m: _merge(v, "to") for m, v in out_p.items()}
    in_m = {m: _merge(v, "from") for m, v in in_p.items()}
    # V121: производность (MERGE_BASE_PART) — отдельными картами для блока «База наследования».
    out_h = {m: _merge(v, "to") for m, v in out_i.items()}
    in_h = {m: _merge(v, "from") for m, v in in_i.items()}
    # 🔴 V156: ИСПОЛНЕНИЯ СЕМЕЙСТВА — ОТДЕЛЬНАЯ КОЛОНКА (`ov` — исполнения модели, `iv` — где
    # она сама исполнение). Владелец: «в „куда входит“ должны быть СБОРКИ + исполнения», т.е.
    # исполнения нужны, но СВОИМ блоком, а не вместо состава.
    out_v, in_v = defaultdict(list), defaultdict(list)
    for e in _variant:
        out_v[e["from"]].append(e)
        in_v[e["to"]].append(e)
    out_iv = {m: _merge(v, "to") for m, v in out_v.items()}
    in_iv = {m: _merge(v, "from") for m, v in in_v.items()}
    # КОМПАКТНО: в страницу идут только узлы, у которых ЕСТЬ связи или превью,
    # плюс ограничение объёма (иначе 46 МБ — браузер не отрисует).
    cfg0 = load_settings()
    limit_nodes = int(cfg0.get("graph_page_nodes", 60000))
    # ОТСЕВ ШАБЛОНОВ и служебных: они «входят в тысячи сборок» и портят список
    # (SBORKA_MM — 3682, SBORKA_MFG — 1975, MM_PART — 1847, папки ШАБЛОНЫ/НАСТРОЙКИ).
    SVC = re.compile(r"^(SBORKA_MM|SBORKA_MFG|MFG_NC|MFG_NC_NEW|INLBS_MFG_NC|MM_PART|MM_ASSY|"
                     r"MM_|TEMPLATE|REGEN_BACKUP|NONE|NULL)$", re.I)
    SVC_DIR = re.compile(r"(ШАБЛОН|НАСТРОЙК|TEMPLATE|\\СИСТЕМН)", re.I)

    def _svc(k):
        v = nodes[k]
        nm = (v.get("n") or "").upper()
        return bool(SVC.match(nm)) or bool(SVC_DIR.search(v.get("p") or ""))

    # ── V104: СВОРАЧИВАЕМ ОДНОИМЁННЫЕ ПУТИ В ОДИН УЗЕЛ ────────────────────────────────────────
    # У имени бывает десятки путей (HB72501-401 — 98). Раньше каждый путь = отдельный узел, и
    # модель показывалась в списке десятки раз, а превью (лежит на ОДНОМ из путей) могло не
    # попасть в страницу вовсе. Теперь: один узел на ИМЯ, превью берём с того пути, где оно есть.
    #
    # V109 ГРАБЛЯ (жалоба владельца «ASM ... не выводит картинку»): у имени есть .asm И .drw,
    # и при равных связях побеждал ЧЕРТЁЖ — владелец видел «нет картинки сборки». Поэтому в
    # приоритете выбора представителя — ТИП: сборка > деталь > чертёж (чертёж лишь дополняет).
    _KPRI = {"ASSEMBLY": 0, "PART": 1, "MFG": 1, "DRAWING": 2}
    # V120 ГРАБЛЯ (владелец: «библиотечные файлы не выдаёт HTML страница»): фильтр требовал
    # СВЯЗЬ ИЛИ ПРЕВЬЮ, и библиотечные модели-эталоны (на них не ссылаются, напр. taps_s/mills_s)
    # выбрасывались навсегда. Теперь «одиночки» (без связей) тоже могут попасть в страницу —
    # если включена настройка `graph_show_loose` (по умолчанию ДА) и у них есть превью
    # (иначе страница раздувается тысячами служебных «пустышек»).
    show_loose = bool(cfg0.get("graph_show_loose", True))
    live = [k for k, v in nodes.items()
            if (out_.get(k) or in_.get(k) or v.get("i") or (show_loose and v.get("i")))
            and not _svc(k)]
    if show_loose:
        # «одиночки» БЕЗ картинки — добавляем ТОЛЬКО из папки библиотеки (там эталоны,
        # ради которых владелец и открывает страницу); прочий «мусор» без связей не берём.
        lib_only = re.compile(r"\\Librar(y|ies)\\", re.I)
        live += [k for k, v in nodes.items()
                 if not (out_.get(k) or in_.get(k)) and not v.get("i")
                 and lib_only.search(v.get("p") or "") and not _svc(k)]
    live.sort(key=lambda k: (-(len(out_.get(k, ())) + len(in_.get(k, ()))),
                             # приоритет пути: сначала с превью (чтобы превью попало в узел)
                             0 if nodes[k].get("i") or nodes[k].get("i2") else 1,
                             # V109: при равенстве — тип (сборка важнее чертежа)
                             _KPRI.get((nodes[k].get("k") or "").upper(), 1),
                             k))
    # имя → лучший ключ-путь
    rep, rep_of = {}, {}
    for k in live:
        nm = nodes[k].get("n") or _norm((nodes[k].get("p") or k).split("\\")[-1])
        if nm not in rep:
            rep[nm] = k                     # первый в порядке приоритета = с превью
        rep_of[k] = nm
    keep_names = list(rep.keys())[:limit_nodes]
    keep = {rep[n] for n in keep_names}
    idx = {k: i for i, k in enumerate(sorted(keep))}      # ключ → номер (коротко)
    name_idx = {n: idx[rep[n]] for n in keep_names}       # имя → номер узла
    # перенос рёбер на «представителя» имени
    # V121 ГРАБЛЯ: раньше при отсутствии представителя возвращался ИСХОДНЫЙ ключ (`m`), и ребро
    # приклеивалось к ЧУЖОМУ узлу (грабля: `ST-30-35Y_XT_2009-2019_1 -> 10_A2-6_CHUCK_RETRACT_` —
    # в базе такой связи нет; это было ребро через служебную базу `SBORKA_MM`).
    # Теперь: нет представителя — ребро ОТБРАСЫВАЕТСЯ (None), а не «вырождается».
    def remap(m):
        nm = rep_of.get(m)
        if nm is None:
            return None                 # у узла нет имени-представителя → ребро не рисуем
        return rep.get(nm)              # None, если имя не попало в страницу
    out2, in2 = defaultdict(list), defaultdict(list)
    outh2, inh2 = defaultdict(list), defaultdict(list)     # V121: производность (наследование)
    out_v2, in_v2 = defaultdict(list), defaultdict(list)   # V156: ИСПОЛНЕНИЯ семейства
    # ── V122 ЖЕЛЕЗНАЯ ЗАЩИТА: «Состав / Куда входит» — ТОЛЬКО пары, ФИЗИЧЕСКИ записанные в `links`.
    # Владелец: «DIN912 — входит в 5 сборок ))), хотя физически — в 2». Причина: рёбра раскладываются
    # по ИМЕНАМ (`by_name`), у имени много путей, затем `remap` приводит к представителю — и на карточку
    # попадали соседи, которых в `links` с этой моделью НЕТ (напр. `◘G0O1IHU7…`, `07118252-06-M`).
    # Теперь каждая пара (имя-источника, имя-приёмника) СВЕРЯЕТСЯ с физическим множеством `links`.
    # Нет пары в `links` → ребро НЕ показываем (производность идёт отдельным блоком, см. `oh`/`ih`).
    _phys_pairs = set()
    try:
        # V134: «физическая» пара = настоящая связь. `mentions` (упоминание имени в байтах)
        # — НЕ связь (шум). А `family` (ИСПОЛНЕНИЯ семейства) — ЗАКОННАЯ СВЯЗЬ!
        # 🔴🔴 V152 ЖИВОЙ БАГ (владелец: «не показывает связи исполнений!»): здесь стояло
        # `NOT IN ('mentions','family')` — и ВСЕ 15 422 связи исполнений (`variant`) отбивались
        # (замер: у `DIN912` 1375 variant-рёбер, «физических» из них 0) ⇒ на графе исполнений
        # НЕ БЫЛО. Теперь `family` признаётся связью — остаётся только `mentions` (шум).
        for _r in con_pairs.execute("SELECT parent, child FROM links "
                                    "WHERE source IS NULL OR source NOT IN ('mentions')"):
            _phys_pairs.add((_norm(_r[0]), _norm(_r[1])))
        # 🔴 V145: связи НАСЛЕДОВАНИЯ/КОПИИ/ПРОИЗВОДНОЙ (`derived`) — тоже законные
        # (иначе у модели `0_005` обе колонки пусты при 6 живых связях).
        for _r in con_pairs.execute("SELECT child, base FROM derived WHERE child!='' AND base!=''"):
            _a, _b = _norm(_r[0]), _norm(_r[1])
            _phys_pairs.add((_a, _b))
            _phys_pairs.add((_b, _a))       # обратная сторона (достройка)
    except Exception:                  # noqa: BLE001
        _phys_pairs = None             # нет данных — не блокируем (страница важнее)

    def _is_physical(fr_name, to_name):
        """Есть ли в `links` физическая пара «родитель → ребёнок» (V122)."""
        if _phys_pairs is None:
            return True
        return (fr_name, to_name) in _phys_pairs

    for m in keep:
        # 🔴🔴 V145 КРИТИЧНО: имя берём из `"nm"` (а НЕ из `"n"`!). Здесь стояло
        # `nodes[m].get("n")` — но `"n"` в узле `collect_from_graph_db` НЕ создаётся, поэтому
        # `_src` был ПУСТОЙ строкой, `_is_physical("", …)` давал False и ВСЕ связи «Состава»/
        # «Куда входит» отбрасывались → окна ПУСТЫ («Состав (0)») при живых связях в базе
        # (владелец: «внизу должен строиться графсвязей, окна пустые»).
        _src = nodes[m].get("nm") or ""
        for e in out_m.get(m, []):
            t = remap(e["key"])
            if t and t in idx and t != m and _is_physical(_src, nodes[t].get("nm") or ""):
                out2[m].append({"key": t, "type": e["type"], "qty": e["qty"]})
        for e in in_m.get(m, []):
            f = remap(e["key"])
            if f and f in idx and f != m and _is_physical(nodes[f].get("nm") or "", _src):
                in2[m].append({"key": f, "type": e["type"], "qty": e["qty"]})
        for e in out_h.get(m, []):
            t = remap(e["key"])
            if t and t in idx and t != m:
                outh2[m].append({"key": t, "type": e["type"], "qty": e["qty"]})
        for e in in_h.get(m, []):
            f = remap(e["key"])
            if f and f in idx and f != m:
                inh2[m].append({"key": f, "type": e["type"], "qty": e["qty"]})
        # 🔴 V156: ИСПОЛНЕНИЯ СЕМЕЙСТВА (без сверки `_is_physical` — это их собственный канал).
        for e in out_iv.get(m, []):
            t = remap(e["key"])
            if t and t in idx and t != m:
                out_v2[m].append({"key": t, "type": e["type"], "qty": e["qty"]})
        for e in in_iv.get(m, []):
            f = remap(e["key"])
            if f and f in idx and f != m:
                in_v2[m].append({"key": f, "type": e["type"], "qty": e["qty"]})
    nd = {}
    for m in keep:
        v = nodes[m]
        full = v.get("p", "") or m
        nm = v.get("n") or _norm(full.split("\\")[-1])
        folder = full.rsplit("\\", 2)[-2] if "\\" in full else ""
        nd[idx[m]] = {"k": v.get("k", "?"), "v": v.get("v", ""), "m": bool(v.get("m")),
                      "a": v.get("a", ""),                    # V118: компьютер/автор из паспорта
                      "role": (v.get("role") or "").upper(),   # V111: MFG отдельно от сборки
                      "i": v.get("i", ""), "i2": v.get("i2", ""),
                      "h": (v.get("h") or [])[:40],          # V109: история изменений файла
                      "s": v.get("s", 0), "nm": nm, "dir": folder,
                      # o — состав (что использует модель), n — входимость (кто использует её).
                      # V104: [номер, тип, количество] — ОДНА строка на соседа (без дублей).
                      # V121: ЭТО ТОЛЬКО ФИЗИЧЕСКИЕ связи (`links`).
                      "o": [[idx[e["key"]], e["type"], e["qty"]] for e in out2.get(m, [])],
                      "n": [[idx[e["key"]], e["type"], e["qty"]] for e in in2.get(m, [])],
                      # V121: ПРОИЗВОДНОСТЬ (`MERGE_BASE_PART` / `derived`) — ОТДЕЛЬНО.
                      # oh — базы наследования этой модели; ih — кто наследует ОТ неё.
                      "oh": [[idx[e["key"]], e["type"], e["qty"]] for e in outh2.get(m, [])],
                      "ih": [[idx[e["key"]], e["type"], e["qty"]] for e in inh2.get(m, [])],
                      # 🔴 V156: ИСПОЛНЕНИЯ СЕМЕЙСТВА — отдельные блоки (`ov` — исполнения модели,
                      # `iv` — где она сама исполнение). Раньше попадали в «Состав» (неверно!).
                      "ov": [[idx[e["key"]], e["type"], e["qty"]] for e in out_v2.get(m, [])],
                      "iv": [[idx[e["key"]], e["type"], e["qty"]] for e in in_v2.get(m, [])],
                      # ── V130 ГЛАВНАЯ ГРАБЛЯ (владелец: «где мои параметры? висит твой паспорт»):
                      # узел УЖЕ нёс параметры (`dm`) и их историю (`dch`), но ЭТОТ словарь — то,
                      # что реально уходит в HTML, — их НЕ ПЕРЕНОСИЛ. Поэтому на странице были
                      # «паспорт/история», а параметров не было ВООБЩЕ. Теперь переносим.
                      "dm": v.get("dm") or {},                 # параметры модели (arch_dims)
                      "dch": (v.get("dch") or [])[:40],        # изменения параметров (arch_dim_ch)
                      # V225 ЕДИНАЯ СХЕМА УЗЛА — в страницу уходят ВСЕ поля карточки:
                      "d": v.get("d") or "",                   # обозначение
                      "c": v.get("c") or v.get("v") or "",     # Creo-версия (`v` — она же)
                      "r": v.get("r") or "",                   # ревизия
                      "t": v.get("t") or v.get("k") or "",     # тип
                      "p": v.get("p") or "",                   # путь
                      "vol": v.get("vol", 0),                  # объём — ОТДЕЛЬНО от версии
                      "mid": v.get("mid") or "",               # id строки `media` (`/preview/<mid>`)
                      "ts": v.get("ts") or 0, "dt": v.get("dt") or ""}
    # статистика — ПО СТРАНИЦЕ (в неё попадает часть узлов), а не по всей базе
    n_img = sum(1 for v in nd.values() if v.get("i"))
    n_e = sum(len(v.get("o") or []) for v in nd.values())
    st = {"nodes": len(nd), "edges": n_e, "media": n_img, "no_img": len(nd) - n_img,
          "all_nodes": len(nodes), "all_edges": len(edges)}
    # ── V122 ГЛАВНАЯ ГРАБЛЯ (владелец: «ГОСТ 11738 = 0», «DIN912 — 5 сборок?», и агент сверял
    # ДРУГУЮ базу): в каталоге базы живут И `plm_reader.db` (старый legacy от 05.10), И
    # `plm_reader_<дата>.db` (боевые, ротация `_rotate(3)`). `engine.active_db()` отдаёт
    # СВЕЖАЙШИЙ versioned-файл, а `plm_reader.db` остаётся «памятником» — на нём links 15 085
    # против 50 612 на активной. Любая диагностика «по plm_reader.db» уходит НЕ ТУДА.
    # Поэтому страница ОБЯЗАНА называть базу вслух: имя файла + дата правки + размер.
    st["db_name"], st["db_when"], st["db_mb"] = "", "", 0
    try:
        if engine is not None:
            _p = engine.active_db()
            st["db_name"] = os.path.basename(_p)
            if os.path.isfile(_p):
                import datetime as _dt
                st["db_when"] = _dt.datetime.fromtimestamp(os.path.getmtime(_p)).strftime("%d.%m.%Y %H:%M")
                st["db_mb"] = int(os.path.getsize(_p) / 1048576)
    except Exception:                  # noqa: BLE001
        pass
    if stats_extra:
        st.update(stats_extra)
    # 🔴 V143: `media_dir` может быть на ДРУГОМ диске (превью на шаре `Z:`, инструмент на `D:`) —
    # `os.path.relpath` между дисками падает (`ValueError: path is on mount 'Z:'`). Тогда
    # показываем АБСОЛЮТНЫЙ путь (страница на той же машине — ссылка рабочая).
    try:
        # V225: rel-путь превью — от ТУДА, ГДЕ ЛЕЖИТ СТРАНИЦА (`_out_dir()`), а не от HERE.
        rel = os.path.relpath(media_dir, _out_dir()).replace("\\", "/") if media_dir else "."
    except ValueError:
        rel = (media_dir or ".").replace("\\", "/")
    cfg = load_settings()
    # ГРАБЛЯ 23.10.2026: страница «пустая», если она гигантская — браузер не парсит 46 МБ.
    # Поэтому связи пишем КОМПАКТНО (короткие ключи) + ограничиваем список узлов в странице.
    page = load_page_template()
    for key, val in (("__DEPTH__", cfg["graph_depth"]), ("__NODESMAX__", cfg["graph_nodes_max"]),
                     ("__CHILDMAX__", cfg["graph_children_max"]),
                     ("__LISTMAX__", cfg["graph_list_max"]),
                     ("__LINKSMAX__", cfg["graph_links_max"]),
                     ("__CARDH__", cfg["graph_card_h"]), ("__THUMB__", cfg["graph_thumb"])):
        page = page.replace(key, str(val))
    st["cfg"] = {k: v for k, v in cfg.items() if k != "graph_media"}
    # V107: реестр настроек для панели «НАСТРОЙКИ» в HTML — ОДИН источник с окном PLM Reader.
    # ВАЖНО: plm_settings импортируется ЛЕНИВО и с разрывом цикла (plm_reader ↔ plm_settings),
    # иначе при запуске `plm_graph.py` как скрипта import падал и spec оставался пустым.
    try:
        if "plm_reader" not in sys.modules:
            try:
                import plm_reader  # noqa: F401  (разрыв цикла импортов)
            except Exception:
                pass
        import plm_settings
        st["spec"] = plm_settings.settings_spec_json()
        st["cfg"] = {k: v for k, v in plm_settings.load_settings_file().items()}
    except Exception as e:                 # noqa: BLE001
        print("настройки для страницы не прочитаны: %s" % e)
        st["spec"] = []
        st["cfg"] = {k: v for k, v in cfg.items()}
    # V103 (24.10.2026) ЛЕНИВАЯ ЗАГРУЗКА: в HTML кладём ПЕРВУЮ ПОРЦИЮ (сразу рисуется),
    # остальные узлы уезжают в `CREO_GRAPH_data.js` (window.PLM_CHUNKS) — страница открывается
    # мгновенно, а список/граф наполняются по мере поступления порций.
    _write_chunks(nd, st)
    first_chunk, rest = _split_chunks(nd, st)
    # V122: закрыть служебное соединение сверки физических пар.
    try:
        if con_pairs is not None:
            con_pairs.close()
    except Exception:                  # noqa: BLE001
        pass
    return (page.replace("__DATA__", _js_json(first_chunk["nodes"]))
                .replace("__STATS__", _js_json(first_chunk["stats"]))
                .replace("__MEDIA__", rel))


DATA_JS = os.path.join(HERE, "CREO_GRAPH_data.js")     # по умолчанию; актуально — data_js_path()


def _chunk_size():
    """Сколько узлов в одной порции (настройка `graph_chunk_nodes`, по умолчанию 1200)."""
    try:
        return max(200, int(load_settings().get("graph_chunk_nodes", 1200)))
    except Exception:
        return 1200


def _ordered_keys(nd):
    """Порядок узлов для страницы: сначала САМЫЕ СВЯЗАННЫЕ (они уходят в HTML сразу).

    V104: и `_split_chunks`, и `_write_chunks` ОБЯЗАНЫ идти по одному порядку — иначе первая
    порция и файл порций «разъезжаются», и часть моделей не попадает НИКУДА
    (грабля: `170META-2-МОДЕЛЬ-ВЕРХА` исчезала со страницы).
    """
    return sorted(nd.keys(),
                  key=lambda k: -(len(nd[k].get("o") or []) + len(nd[k].get("n") or [])))


def _split_chunks(nd, st):
    """Первую порцию — в HTML (сразу), остальные — в файл `CREO_GRAPH_data.js`."""
    keys = _ordered_keys(nd)
    size = _chunk_size()
    first_keys = keys[:size]
    first = {"nodes": {k: nd[k] for k in first_keys},
             "stats": dict(st, nodes=len(first_keys))}
    return first, [k for k in keys[size:]]


def _write_chunks(nd, st):
    """Записать ПОРЦИИ узлов в `CREO_GRAPH_data.js` (window.PLM_CHUNKS = [...]) — рядом с HTML.

    Порядок порций: сначала узлы С НАИБОЛЬШИМ числом связей (чтобы «живой» граф наполнялся
    осмысленно — первыми приходят самые связанные изделия).
    """
    size = _chunk_size()
    keys = _ordered_keys(nd)               # тот же порядок, что и в первой порции (V104)
    chunks = []
    for i in range(size, len(keys), size):
        part = {k: nd[k] for k in keys[i:i + size]}
        chunks.append({"nodes": part, "stats": dict(st, nodes=len(part))})
    try:
        with open(data_js_path(), "w", encoding="utf-8") as f:
            f.write("window.PLM_CHUNKS = ")
            f.write(_js_json(chunks))          # V225: то же экранирование, что и в HTML
            f.write(";\n")
    except Exception as e:                 # noqa: BLE001
        print("данные-порции не записаны: %s" % e)
    return len(chunks)


def load_page_template():
    """Шаблон страницы: файл `plm_graph_page.html` рядом с инструментом (переносимость).

    Приоритет: env PLM_GRAPH_TEMPLATE → TEMPLATE рядом → minimal PAGE.
    Так шаблон правится БЕЗ правки кода (требование «самодостаточный инструмент»).
    """
    for p in (os.environ.get("PLM_GRAPH_TEMPLATE", ""), TEMPLATE):
        if p and os.path.isfile(p):
            with open(p, encoding="utf-8") as fh:
                raw = fh.read()
            i, j = raw.find("<!DOCTYPE"), raw.rfind("</html>")
            if i >= 0 and j > i:
                return raw[i:j + 7]
    raise RuntimeError("load_page_template: нет шаблона страницы (ни PLM_GRAPH_TEMPLATE, ни plm_graph_page.html рядом)")


def collect_from_graph_db(media_dir=None):
    """УЗЛЫ И РЁБРА ИЗ ТАБЛИЦ ГРАФА (`graph_nodes`/`graph_edges`) — БЫСТРЫЙ ПОКАЗ (V142).

    🔴 ЗАКОН ВЛАДЕЛЬЦА (30.10.2026): «связи и графсвязи уже есть, единая база данных, иных
    связей нет и быть не может. И ХТМЛ окно должно не заново всё строить, а с нужными
    настройками просто выводить». Граф уже построен `plm_graph_build.py` — здесь ТОЛЬКО чтение.

    Возвращает (nodes, edges) или (None, None), если таблиц/данных нет (тогда — старый путь).
    Формат узлов/рёбер — как у `collect_by_path`, чтобы `build_html` не менялся.
    Превью берём из папки `media` (по индексу `media_cache.json`), файлы Creo НЕ читаем.
    """
    if engine is None:
        return None, None
    try:
        con = engine.connect(ro=True)
    except Exception:                  # noqa: BLE001
        return None, None
    try:
        n_total = con.execute("SELECT COUNT(*) FROM graph_nodes").fetchone()[0]
        if not n_total:
            return None, None
    except Exception:                  # noqa: BLE001  (таблиц нет — старая база)
        try:
            con.close()
        except Exception:
            pass
        return None, None
    nodes, edges = {}, []
    cache = _load_media_cache()        # путь → (превью1, превью2)
    mid_by_model = _media_ids(con)     # V225: модель → id строки `media` (BLOB в базе)
    # 🔴 V153 (владелец: «ПАРАМЕТРЫ МОДЕЛИ — ничего, ИЗМЕНЕНИЯ ПАРАМЕТРОВ — пусто»):
    # параметры лежат в `arch_dims` (JSON {«d26»: 27.19}), история — в `arch_dim_ch`.
    # В `collect_from_graph_db` (быстрый путь через `graph_nodes`) они НЕ читались ⇒
    # обе колонки всегда пусты. Теперь читаем — формат как у `collect_by_path` (`dm`/`dch`).
    dims_by_model = defaultdict(dict)
    dimch_by_model = defaultdict(list)
    hist = defaultdict(list)
    snap_meta = {}
    try:
        for _m, _des, _nam, _mat in con.execute(
                "SELECT model, designation, name, material FROM snapshots"):
            _k = _norm(_m)
            if not _k:
                continue
            cur = snap_meta.setdefault(_k, {"des": "", "nam": "", "mat": ""})
            if _des and not cur["des"]: cur["des"] = str(_des)
            if _nam and not cur["nam"]: cur["nam"] = str(_nam)
            if _mat and not cur["mat"]: cur["mat"] = str(_mat)
    except Exception as exc:             # noqa: BLE001
        import plm_logger as _LOG
        _LOG.emit("db", "WARN", "plm_graph snap_meta", 0, False, str(exc))
        pass
    # 🔴 V216: ВРЕМЯ модели (для сортировки «Сначала свежие» в HTML-списке): MAX(mtime/created).
    import datetime as _dt
    ts_by_model = {}
    try:
        for _m, _mx, _mc in con.execute(
                "SELECT model, MAX(mtime), MAX(created) FROM snapshots GROUP BY model"):
            _k = canon_model(_m)
            if not _k:
                continue
            _t = max(float(_mx or 0), float(_mc or 0))
            if _t > ts_by_model.get(_k, 0):
                ts_by_model[_k] = _t
    except Exception as exc:             # noqa: BLE001
        import plm_logger as _LOG
        _LOG.emit("db", "WARN", "plm_graph model_time", 0, False, str(exc))
        pass
    try:
        for _m, _pn, _pv in con.execute(
                "SELECT model, name, value FROM params WHERE name != '__EMPTY__' LIMIT 500000"):
            _k = _norm(_m)
            if _k and _pn and _pv and _pv != "~пусто":
                dims_by_model[_k].setdefault(str(_pn), str(_pv))
    except Exception as exc:             # noqa: BLE001
        import plm_logger as _LOG
        _LOG.emit("db", "WARN", "plm_graph params", 0, False, str(exc))
        pass
    try:
        for _m, _vol, _area, _mass in con.execute(
                "SELECT model, SUM(volume), SUM(surfarea), SUM(mass) FROM bodies GROUP BY model"):
            _k = _norm(_m)
            if not _k:
                continue
            if _mass and _mass > 0:
                dims_by_model[_k].setdefault("Масса расчётная, кг", str(round(float(_mass), 3)))
            if _area and _area > 0:
                dims_by_model[_k].setdefault("Площадь, мм", str(round(float(_area), 1)))
    except Exception as exc:             # noqa: BLE001
        import plm_logger as _LOG
        _LOG.emit("db", "WARN", "plm_graph bodies", 0, False, str(exc))
        pass
    try:
        for _m, _vals in con.execute(
                "SELECT model, vals FROM matrices WHERE field='outline_mm'"):
            _k = _norm(_m)
            if _k and _vals and "Габарит (XYZ), мм" not in dims_by_model[_k]:
                arr = json.loads(_vals)
                if isinstance(arr, list) and len(arr) == 3:
                    dx, dy, dz = arr
                    dims_by_model[_k]["Габарит (XYZ), мм"] = f"{dx}  {dy}  {dz}"
    except Exception as exc:             # noqa: BLE001
        import plm_logger as _LOG
        _LOG.emit("db", "WARN", "plm_graph outline", 0, False, str(exc))
        pass
    try:
        for _m, _dims in con.execute("SELECT model, dims FROM arch_dims "
                                     "ORDER BY arch_date DESC LIMIT 300000"):
            if not _m or not _dims:
                continue
            try:
                _d = json.loads(_dims)
            except Exception:
                continue
            if isinstance(_d, dict):
                for _k, _v in _d.items():
                    dims_by_model[_m].setdefault(str(_k), _v)
    except Exception as exc:             # noqa: BLE001
        import plm_logger as _LOG
        _LOG.emit("db", "WARN", "plm_graph arch_dims", 0, False, str(exc))
        pass
    try:
        for _m, _dim, _ov, _nv, _kind in con.execute(
                "SELECT model, dim, old_val, new_val, kind FROM arch_dim_ch "
                "ORDER BY arch_date DESC LIMIT 300000"):
            if _m and _dim:
                _f = lambda x: "".join(ch for ch in str(x or "") if ch >= " " or ch == "\t")
                dimch_by_model[_m].append([_f(_dim), _f(_ov), _f(_nv), _f(_kind)])
    except Exception as exc:             # noqa: BLE001
        import plm_logger as _LOG
        _LOG.emit("db", "WARN", "plm_graph arch_dim_ch", 0, False, str(exc))
        pass
    # история изменений файла (журнал `changes`) — как в `collect_by_path`
    try:
        for _item, _rev, _kind, _descr, _who, _ts in con.execute(
                "SELECT item,rev,kind,descr,who,ts FROM changes ORDER BY ts DESC LIMIT 200000"):
            if _item:
                _d = "".join(ch for ch in str(_descr or "") if ch >= " " or ch == "\t")
                _m2 = re.search(r"revdate:\s*[^→]*→([^;]+)", _d)
                hist[_item].append([(_m2.group(1).strip() if _m2 else (_ts or "")[:16]),
                                    "".join(ch for ch in str(_who or "") if ch >= " "),
                                    "".join(ch for ch in str(_rev or "") if ch >= " "),
                                    re.sub(r"revdate:\s*[^→]*→[^;]*", "", _d).strip(" ;")])
    except Exception as exc:             # noqa: BLE001
        import plm_logger as _LOG
        _LOG.emit("db", "WARN", "plm_graph changes", 0, False, str(exc))
        pass
    # ключи кэша могут отличаться регистром (Windows/сеть) — строим индекс в нижнем регистре
    lcache = {}
    by_stem = {}                       # ствол имени файла (без версии) → (превью1, превью2)
    try:
        for k, v in cache.items():
            ks = str(k).lower()
            lcache[ks] = v
            # 🔴 30.10.2026: у модели много ВЕРСИЙ (`.1`/`.2`/`.4`), а превью в кэше может быть
            # только у одной. Поэтому строим индекс по СТВОЛУ (имя без номера версии) — тогда
            # узел находит превью ЛЮБОЙ версии (владелец: «вместо картинки 0»).
            bn = os.path.basename(ks)
            stem = bn
            if bn[-1:].isdigit() and "." in bn:
                stem = bn.rsplit(".", 1)[0]
            _cs = canon_model(stem)
            if v and (v[0] or (len(v) > 1 and v[1])) and _cs not in by_stem:
                by_stem[_cs] = v
    except Exception:
        lcache, by_stem = {}, {}
    try:
        for m, kind, folder, path, size, vol, creo, rev, n_down, n_up, has_media in con.execute(
                "SELECT model,kind,folder,path,size,volume,creo,rev,n_down,n_up,has_media "
                "FROM graph_nodes"):
            m = canon_model(m)
            if not m:
                continue
            img, img2 = "", ""
            c = lcache.get(os.path.normcase(path or ""))
            if not c:
                bn = os.path.basename((path or "").lower())
                stem = bn.rsplit(".", 1)[0] if (bn[-1:].isdigit() and "." in bn) else bn
                c = by_stem.get(canon_model(stem))
            if c:
                img = c[0] if len(c) > 0 else ""
                img2 = c[1] if len(c) > 1 else ""
            # тип файла для бейджа Д/С/М/Ч: берём ЦЕЛОЕ имя (`.prt.4` → PRT, не «4»)
            _base = (path or "").rsplit("\\", 1)[-1].upper()
            _ext = ""
            for _m in (".DRW", ".ASM", ".PRT", ".MFG", ".SEC", ".NEU"):
                if _m in _base:
                    _ext = _m[1:]
                    break
            # 🔴 V144: имя для ПОКАЗА — расшифровка «имя кодами» (`_x2_0433...` → `_X2_гайка…`).
            try:
                import plm_links as _Lnk
                _nm_show = _Lnk.pretty_name(m)
            except Exception:
                _nm_show = m
            _ts = ts_by_model.get(m, 0) or ts_by_model.get(_nm_show, 0) or 0   # V216: время модели
            _des = (snap_meta.get(m) or snap_meta.get(_nm_show) or {}).get("des") or ""
            nodes[m] = {"nm": _nm_show, "k": _ext,
                        "t": kind or "", "p": path or "",
                        # V225: `d` = ОБОЗНАЧЕНИЕ (карточка), папку `build_html` берёт из `p`.
                        "d": _des,
                        "s": size or 0,
                        # V225: `v` = Creo-версия; объём — ОТДЕЛЬНЫЙ ключ `vol` (было `"v": vol`).
                        "v": creo or "", "vol": vol or 0, "c": creo or "", "r": rev or "",
                        "mid": mid_by_model.get(m) or mid_by_model.get(_nm_show) or "",
                        "i": img, "i2": img2,
                        # 🔴 V153: ПАРАМЕТРЫ (`arch_dims`) · ИХ ИСТОРИЯ (`arch_dim_ch`) ·
                        # ИСТОРИЯ ФАЙЛА (`changes`) — как в `collect_by_path`; иначе пусто.
                        "dm": (lambda _base_dm, _sm: dict(
                            [(k, v) for k, v in (("Обозначение", _sm.get("des")), ("Наименование", _sm.get("nam")), ("Материал", _sm.get("mat"))) if v]
                            + list(_base_dm.items())
                        ))(dims_by_model.get(m) or dims_by_model.get(_nm_show) or {}, snap_meta.get(m) or {}),
                        "dch": (dimch_by_model.get(m) or dimch_by_model.get(_nm_show) or [])[:40],
                        "h": (hist.get(m) or hist.get(_nm_show) or [])[:40],
                        # 🔴 V216: метка времени модели для сортировки «Сначала свежие» в списке.
                        "ts": _ts,
                        "dt": (_dt.datetime.fromtimestamp(_ts).strftime("%d.%m.%Y %H:%M")
                               if _ts else "")}
            # 🔴🔴 V145 КРИТИЧНО: ключи `o`/`n` НЕ создаём! В `build_html` они означают НЕ соседей,
            # а ИМЯ/ПАПКУ (`"n"` — имя модели, `"o"` — папка), и `_merge` читает `nodes[x]["n"]` как имя
            # соседа. Раньше здесь стояли `"o": [], "n": []` → `_merge` получал ПУСТОЕ имя → все связи
            # отбрасывались, и окна были ПУСТЫ («Состав (0)», «Куда входит (0)») при живых связях в базе.
        for a, b, k, d, org, q in con.execute(
                'SELECT "from","to",kind,dir,origin,qty FROM graph_edges'):
            a, b = canon_model(a), canon_model(b)
            if not a or not b:
                continue
            # ⚠️ `o`/`n` в узлах НЕ заполняем: `build_html` сам раскладывает связи из `edges`
            # (`out_`/`in_` по `from`/`to`). Заполнение их кортежами ломало сборку страницы
            # (`TypeError: cannot use 'list' as a dict key` — живая находка V143).
            edges.append({"from": a, "to": b, "type": k, "kind": k, "dir": d,
                          "origin": org, "qty": int(q or 1),
                          "channel": ("inherit" if d == "base" else "db")})
    except Exception as exc:                 # noqa: BLE001
        import plm_logger as _LOG
        _LOG.emit("db", "WARN", "plm_graph graph_edges", 0, False, str(exc))
        pass
    finally:
        try:
            con.close()
        except Exception:
            pass
    if not nodes:
        return None, None
    return nodes, edges


def main():
    no_open = "--no-open" in sys.argv
    global _media_mode, _media_max, _scan_budget, count_media
    cfg = load_settings()
    _media_mode = (cfg.get("graph_image_mode") or "auto").lower()
    _media_max = int(cfg.get("graph_media_limit", 0))       # V107: 0 = без предела
    _scan_budget = float(cfg.get("graph_scan_budget", 600))
    count_media = 0
    # 🔴 V143: папка превью — РЯДОМ С АКТИВНОЙ БАЗОЙ (шара Z:), а не в папке инструмента.
    # Раньше бралось `HERE\db\media` (локальная пустая) → «с превью 0» и лишние чтения файлов.
    try:
        _adb = engine.active_db() if engine else None
        _media_root = os.path.dirname(_adb) if _adb else os.path.join(HERE, "db")
    except Exception:
        _media_root = os.path.join(HERE, "db")
    media = None if _media_mode == "none" or not cfg.get("graph_media") \
        else os.path.join(_media_root, "media")
    # 🔴🔴 ЗАКОН «ПОКАЗ ТОЛЬКО ЧИТАЕТ БАЗУ» (V160):
    # Раньше показ ЛЕЗ В ФАЙЛЫ, если база пуста: `collect_by_path` (читал Z:),
    # `collect_from_snapshots` (читал Z:) — 3 места `open(path,"rb")`. Теперь показ
    # читает ТОЛЬКО базу. Нет данных в базе → честное сообщение, а не чтение склада.
    nodes, edges = collect_from_graph_db(media)   # ① готовый граф (graph_nodes/graph_edges)
    src = "граф (graph_nodes/graph_edges)"
    if not nodes:
        nodes, edges = collect_from_db(media)     # ② база (по именам)
        src = "база (по именам)"
    if not nodes:
        print("НЕТ ДАННЫХ: граф строится ТОЛЬКО из базы. Сначала просканируйте (Сканировать).")
        return 1
    print("источник графа:", src)
    html = build_html(nodes, edges, media)
    errs = selfcheck(html)
    if errs:
        print("ОТКАЗ: страница не выпущена:")
        for e in errs:
            print("   -", e)
        return 1
    with open(dst_path(), "w", encoding="utf-8") as f:
        f.write(html)
    n_chunks = 0
    try:
        if os.path.isfile(data_js_path()):
            n_chunks = os.path.getsize(data_js_path())
    except Exception:
        pass
    print("источник: %s | узлов %d | рёбер %d | с превью %d"
          % (src, len(nodes), len(edges), sum(1 for v in nodes.values() if v.get("i"))))
    print("-> %s  (+ порции: %s, %d КБ — догружаются страницей)"
          % (dst_path(), os.path.basename(data_js_path()), n_chunks // 1024))
    if not no_open and cfg.get("graph_open_browser", True):
        try:
            import webbrowser
            webbrowser.open("file:///" + dst_path().replace("\\", "/"))
        except Exception:              # noqa: BLE001
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
