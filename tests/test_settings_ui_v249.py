# -*- coding: utf-8 -*-
r"""test_settings_ui_v249.py (V249) — вкладка «Настройки» /plm/ и ручки GET/POST /api/plm/settings.

Проверяет:
  * статику: plm index.html (вкладка «Настройки», V249), plm.js (loadSettings, поиск,
    «Сохранить»/«Сбросить к умолчанию»), plm.css (.st-panel);
  * функции plm_settings: полный реестр (special включён), валидация по реестру,
    запись через update_settings с бэкапом settings.json.pre_* и reset —
    ТОЛЬКО в песочнице (%TEMP%\kilo\settings_ui_v249), боевой settings.json НЕ трогается;
  * живой roundtrip 8765 (GET реестра, 403 без apply, 400 на битом значении) —
    SKIP, если витрина не поднята.
Выход: 0 — ок, 1 — провал.
"""
import io
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))          # plm_reader
AG = os.path.join(os.path.dirname(HOME), "agent")
PLM_UI = os.path.join(HOME, "ui", "plm")
BASE = "http://127.0.0.1:8765"
SANDBOX = os.path.join(tempfile.gettempdir(), "kilo", "settings_ui_v249")
fails = []


def check(ok, label, info=""):
    print(("OK  " if ok else "FAIL ") + label + ((" | " + info) if info else ""))
    if not ok:
        fails.append(label)


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


# ── 1. Статика: вкладка и ручки ──
try:
    with open(os.path.join(HOME, "version.json"), encoding="utf-8") as _vf:
        APP_VER = json.load(_vf).get("version") or "V0"
except Exception:
    APP_VER = "V0"
idx = _read(os.path.join(PLM_UI, "index.html"))
js = _read(os.path.join(PLM_UI, "plm.js"))
css = _read(os.path.join(PLM_UI, "plm.css"))
api = _read(os.path.join(HOME, "plm_web_api.py"))
nav = _read(os.path.join(AG, "plm_nav_api.py"))
check('data-mode="settings"' in idx and "Настройки" in idx, "index.html: вкладка «Настройки»")
check(APP_VER in idx, "%s: index.html: версия %s" % (APP_VER, APP_VER))
check("?v=" + APP_VER in idx,
      "%s: index.html: сброс кэша по ?v=%s (иначе браузер берёт старый plm.js/plm.css)"
      % (APP_VER, APP_VER))
check("function loadSettings" in js and "/api/plm/settings" in js,
      "plm.js: loadSettings → /api/plm/settings")
check("st-search" in js and "st-save" in js and "st-resetall" in js,
      "plm.js: поиск + «Сохранить» + «Сбросить к умолчанию»")
check("Сохранить" in js and "Сбросить к умолчанию" in js, "plm.js: подписи кнопок")
check(".st-panel" in css and ".st-row" in css, "plm.css: стили вкладки (.st-panel/.st-row)")
check("padding-bottom:120px" in css, "V250: plm.css: нижний отступ списка настроек (120px)")
check("st-eff" in js, "V250: plm.js: вывод фактического пути special-полей (st-eff)")
check("settings_registry_json" in api, "plm_web_api: GET-ручка использует полный реестр")
check('p == "/api/plm/settings"' in api, "plm_web_api: ручка /api/plm/settings")
check("update_settings" in api, "plm_web_api: POST использует plm_settings.update_settings")
check("без apply=true" in api, "plm_web_api: apply-гейт на POST")
check("/api/plm/settings" in nav and "_proxy" in nav, "plm_nav_api: прокси settings")

# ── 2. Функции plm_settings (песочница, боевой файл не трогаем) ──
sys.path.insert(0, HOME)
import plm_settings as S

os.makedirs(SANDBOX, exist_ok=True)
spath = os.path.join(SANDBOX, "settings.json")
reg = S.settings_registry_json(S.load_settings_file(spath))
check(reg.get("ok") and len(reg.get("entries", [])) > 50,
      "реестр: полный (>50 ключей)", "n=%d" % len(reg.get("entries", [])))
special = {e["key"] for e in reg.get("entries", []) if e["type"] == "special"}
check("config_pro" in special and "db_dir" in special,
      "реестр: special-ключи (config_pro, db_dir)", ",".join(sorted(special)))
types = {e["type"] for e in reg.get("entries", [])}
check({"int", "bool", "choice", "list", "text", "special"} <= types,
      "реестр: типы int/bool/choice/list/text/special", ",".join(sorted(types)))
check(all(e.get("group") and e.get("label") and e.get("default") is not None and
          "value" in e for e in reg.get("entries", [])),
      "реестр: группа/описание/дефолт/значение у каждой строки")
check(any(e["key"] == "max_size_mb" and e["group"] == "СКАН" for e in reg.get("entries", [])),
      "реестр: max_size_mb в группе СКАН")
need_keys = {"backup_keep", "mirror_keep", "mirror_full_only", "db_dir",
             "purge_backup_dir", "config_pro", "schedule_enabled", "schedule_time",
             "schedule_days", "log_retention_days", "log_layers",
              "folders", "exclude", "db_mirror", "template_folders", "service_models",
             "dump_raw_dir", "dump_raw_limit", "columns", "history_columns",
             "param_designation", "param_name", "param_material", "db_worker_urn"}
keys = {e["key"] for e in reg.get("entries", [])}
check(need_keys <= keys, "V250/V251: полнота — все настройки выведены (backup/mirror/paths/расписание/логи)",
      ",".join(sorted(need_keys - keys)) or "все")
pu = [e for e in reg.get("entries", []) if e.get("group") == "ПУТИ"]
check(any(e["key"] == "folders" for e in pu), "V266: папки сканирования в реестре (группа ПУТИ)",
      ",".join(sorted(e["key"] for e in pu)))
check(any(e["key"] == "folders" and e.get("storage_key") == "folders" for e in pu),
      "V266: единый ключ `folders` без алиаса (сканер читает его)")
check(not any(e["key"] == "allowed_roots" for e in pu),
      "V266: политика корней `allowed_roots` удалена из реестра")
check(all(e.get("effective_value") is not None for e in reg.get("entries", [])
          if e.get("group") == "ПУТИ"), "V251: effective_value у всех путей/папок")
sp = {e["key"]: e.get("effective_value") for e in reg.get("entries", []) if e.get("group") == "ПУТИ"}
real = S.load_settings_file()          # только чтение боевого файла
check(bool(S.scan_roots_of(real)) and all(r.startswith("Z:\\PTC") for r in S.scan_roots_of(real)),
      "V251: фактические папки сканирования (боевой settings.json)",
      ", ".join(S.scan_roots_of(real)[:2]))
check("pathsBlock" in js and "st-path" in js, "V251: plm.js — блок фактических путей + многострочное поле")
# ── 1.1. Этап 1 плана PLAN_PLM_UI_SETTINGS_SCAN_TABS: формат строк блока «Фактические пути» ──
block = js[js.index("function pathsBlock"):js.index("function loadSettings")]
check("var a = d.scan_roots_actual || {};" in block and "var roots = a.roots || [];" in block and
      "var saved = (d.entries || [])" in block,
      "Этап 1: счётчики — из scan_roots_actual.roots, сохранённые — из реестра (d.entries)")
check("roots.join(" not in block,
      "Этап 1: объекты корней не склеиваются join'ом (нет [object Object])")
check("d.entries" in block and 'data-key="folders"' in block,
      "Этап 1: сохранённые папки берутся из реестра (значение строки)",
      "V266: ключ реестра — `folders`, подписи без имён ключей (нога P17)")
rootrow = block[block.index("roots.forEach"):block.index("top.forEach")]
check(re.search(r"esc\(r\.root\).* — .*st-eff.*r\.rows", rootrow),
      "Этап 1: формат строки корня — `корень — счётчик` (st-eff)", rootrow.strip()[:120])
check("if (r.rows)" not in block and "r.rows &&" not in block,
      "Этап 1: нули по корню печатаются, а не отбрасываются")
check("top_roots" in block and
      "top.forEach(function (t) {" in block and "только после скана" in block,
      "Этап 1: top_roots — что реально в базе по последнему скану, с пояснением")
rows = block.count('<div class="st-row st-static"')
check(rows >= 4 and ('data-key="folders"' in block or 'data-key="scan_roots"' in block),
      "Этап 1: единый формат st-row/st-lab; V266: data-key `folders` после правки plm.js (нога P17)",
      "rows=%d" % rows)
check("white-space:normal" in css, "V251: plm.css — описания переносятся, а не режутся троеточием")
eff = {e["key"]: e.get("effective_value") for e in reg.get("entries", []) if e["type"] == "special"}
check(all("effective_value" in e for e in reg.get("entries", []) if e["type"] == "special"),
      "V250: effective_value у каждого special-поля")
check(eff.get("db_dir") == S.DATA_DIR and eff.get("purge_backup_dir") == os.path.join(S.DATA_DIR, "_purge_backup"),
      "V250: фактические пути при пустом special (автоопределение)", str(eff.get("db_dir")))

# ── 1.2. V252/V266: редактируемые блоки списков (данные — только из реестра d.entries) ──
for sec in ("ПАПКИ СКАНИРОВАНИЯ", "ПАПКИ ИСКЛЮЧЕНИЯ", "ЗЕРКАЛО БАЗЫ",
            "ПАПКИ ШАБЛОНОВ", "СЛУЖЕБНЫЕ СТВОЛЫ"):
    check(('data-sec="' + sec) in js, "V266: блок data-sec «%s»" % sec)
check("var ST_ORDER = ['ПУТИ', 'СКАН', 'РАСПИСАНИЕ', 'ПОКАЗ', 'СБОРКА', 'ПРЕВЬЮ', 'ПАРАМЕТРЫ', 'СТОЛБЦЫ', 'БАЗА', 'ЛОГ']" in js,
      "V266: порядок групп аккордеона по заданию")
check('data-sec="Фактические пути сканирования"' in js, "V266: блок фактических путей — тоже папочка")
check("function stListBlock" in js and "var ST_LIST_SECS = [" in js,
      "V252: блоки собираются функцией stListBlock из ST_LIST_SECS")
check("st-add" in js and "st-del" in js and ">добавить<" in js and ">удалить<" in js,
      "V252: кнопки добавить/удалить (st-add/st-del)")
check("e.target.closest('.st-del')" in js and "e.target.closest('.st-head')" in js,
      "V266: делегированный клик на контейнере (st-del/st-head) — устойчив к перерисовке")
# V266 (нога P17): в строке — только русский label и значение: без имён ключей и «умолч./факт.»
check("умолч.: " not in js and "факт.: " not in js, "V266: подписи без «умолч./факт.»")
check("'<b>' + esc(e.key)" not in js, "V266: в подписи нет английского имени ключа")
check("📁 " in js and "📂 " in js, "V266: заголовок папочки 📁/📂 с числом N")
check("запись только в локальную базу" in js,
      "V268: Blueprint/скан — политика локальной записи описана в UI (V266-запрет снят)")
check("st-acc" in js and ".st-acc" in css and ".st-head" in css,
      "V266: аккордеон-папочка (st-acc/.st-head) в js и css")
check("e.key === 'folders'" in js, "V266: скан (savedScanRoots) читает единый ключ `folders`")
check(".st-list" in js and ".st-items" in js and ".st-item" in js,
      "V252: разметка списка (.st-list/.st-items/.st-item)")
check(".st-item" in css, "V252: plm.css — стили элементов списка (.st-item)")
check("insertAdjacentHTML" in js and "classList.add('mod')" in js,
      "V252: добавить/удалить — изменение значения ключа (массив) без нового роута")
check("values[row.dataset.key]" in js and ".st-row.mod" in js,
      "V252: сохранение — только изменённые ключи (.st-row.mod), тем же POST apply=true")
check("byKey" in js and "d.entries" in js and "Z:\\PTC" not in js and "^[DdZz]:" not in js,
      "V252: UI без собственных списков папок/корней — только реестр (d.entries)")
check("st-items" in js.split("function stInputValue")[1][:500],
      "V252: stInputValue читает список из элементов (.st-items)")

r1 = S.update_settings({"show_limit": "abc"}, path=spath)
check((not r1.get("ok")) and "не число" in (r1.get("error") or ""),
      "валидация: не-число отклонено", r1.get("error", ""))
r2 = S.update_settings({"graph_image_mode": "kvadratik"}, path=spath)
check(not r2.get("ok") and "не из списка" in (r2.get("error") or ""),
      "валидация: choice вне списка отклонён", r2.get("error", ""))
r3 = S.update_settings({"ключ_не_в_реестре": 1}, path=spath)
check(not r3.get("ok") and "не в реестре" in (r3.get("error") or ""),
      "валидация: ключ вне реестра отклонён", r3.get("error", ""))

r4 = S.update_settings({"show_limit": 500, "write_mentions": True,
                        "param_pick": "d1, d2"}, path=spath)
check(r4.get("ok") and any(c["key"] == "show_limit" and c["to"] == 500
                           for c in r4.get("changed", [])),
      "POST: int/bool/list сохранены", str(r4.get("changed"))[:120])
pre = [f for f in os.listdir(SANDBOX) if f.startswith("settings.json.pre_")]
check(len(pre) >= 1, "POST: бэкап settings.json.pre_* создан", pre[0] if pre else "")
saved = json.load(open(spath, encoding="utf-8"))
check(saved.get("show_limit") == 500 and saved.get("write_mentions") is True and
      saved.get("param_pick") == ["d1", "d2"], "POST: значения легли в settings.json")

r5 = S.update_settings(reset=["show_limit", "param_glue"], path=spath)
saved2 = json.load(open(spath, encoding="utf-8"))
check(r5.get("ok") and saved2.get("show_limit") == S.DEFAULT_SETTINGS.get("show_limit") and
      saved2.get("param_glue") == S.DEFAULT_SETTINGS.get("param_glue"),
      "reset: значения вернулись к дефолту", str(r5.get("changed"))[:120])

# V252/V266: добавить/удалить элемента списка = новое значение ключа-массива (тот же путь, без отдельного API)
r6 = S.update_settings({"exclude": ["build", "tmp"]}, path=spath)
saved3 = json.load(open(spath, encoding="utf-8"))
check(r6.get("ok") and saved3.get("exclude") == ["build", "tmp"] and
      "allowed_roots" not in saved3,
      "V266: элемент списка — изменение значения ключа (массив); политика корней удалена",
      str(r6.get("changed"))[:120])

# ── 3. Живые ручки 8765 (не пишут боевой файл: только GET и отклонённые POST) ──
tk = ""
try:
    d = json.load(open(os.path.join(AG, "login.json"), encoding="utf-8"))
    req = urllib.request.Request(BASE + "/login",
                                 data=json.dumps({"login": d.get("login") or "",
                                                  "password": d.get("password") or ""}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        tk = json.loads(r.read().decode("utf-8")).get("token") or ""
except Exception as e:
    print("SKIP живые ручки: витрина 8765 не отвечает (%s)" % e)

if tk:
    def jcall(path, body=None, method=None):
        hdr = {"X-Token": tk, "Content-Type": "application/json"}
        req = urllib.request.Request(BASE + path,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers=hdr, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.getcode(), json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read().decode("utf-8"))
            except Exception:
                return e.code, {}
        except Exception as e:
            return "ERR", {}

    code, j = jcall("/api/plm/settings")
    check(code == 200 and j.get("ok") is True and len(j.get("entries", [])) > 50,
          "GET /api/plm/settings через витрину", "code=%s n=%s" % (code, len(j.get("entries", []))))
    code, j = jcall("/api/plm/settings", {"values": {"show_limit": 101}}, "POST")
    check(code == 403, "POST без apply → 403", "code=%s" % code)
    code, j = jcall("/api/plm/settings", {"values": {"show_limit": "abc"}, "apply": True}, "POST")
    check(code == 400, "POST с битым значением → 400", "code=%s" % code)
    check(any(e["type"] == "special" for e in jcall("/api/plm/settings")[1].get("entries", [])),
          "GET через витрину: special-ключи в реестре")
    code, j2 = jcall("/api/plm/settings")
    check(all(e.get("effective_value") is not None for e in j2.get("entries", []) if e.get("type") == "special"),
          "V250: GET через витрину: effective_value у special-полей")
    check(j2.get("scan_roots_actual", {}).get("ok") and
          any(e["key"] == "folders" and e.get("group") == "ПУТИ"
              for e in j2.get("entries", [])),
          "V266: GET через витрину: фактические папки скана из базы (scan_roots_actual)",
          "rows=%s" % j2.get("scan_roots_actual", {}).get("rows"))

print("\nИТОГ: " + ("ОК — вкладка «Настройки» и API готовы" if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))


def test_settings_ui_v249():
    """pytest-сбор: итоги модульных проверок (статика + песочница + витрина)."""
    assert not fails, "; ".join(fails)


if __name__ == "__main__":
    sys.exit(0 if not fails else 1)
