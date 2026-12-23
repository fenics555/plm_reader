# -*- coding: utf-8 -*-
r"""test_settings_accordion_v265.py (P10, волна 2) — аккордеон вкладки «⚙ Настройки».

Живой Tk запрещён (mainloop): НАСТОЯЩИЕ функции plm_toolwin.py (_sstore, _sgopen,
_sgonly, _sgclick, _sfield, _sbuild, settings_apply, settings_reset) извлекаются AST
и исполняются на mock-виджетах; plm_settings — настоящий. Песочница PLM_SANDBOX=1,
боевой settings.json не трогается. Самоочистка. Выход: 0 — ок, 1 — провал.
"""
import ast
import inspect
import json
import os
import sys
import tempfile
import types
import shutil

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

os.environ["PLM_SANDBOX"] = "1"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
TEMP_ROOT = os.environ.get("TEMP") or tempfile.gettempdir()
SANDBOX = os.path.join(TEMP_ROOT, "kilo", "settings_accordion_v265")
shutil.rmtree(SANDBOX, ignore_errors=True)
os.makedirs(SANDBOX, exist_ok=True)
FP = os.path.join(SANDBOX, "settings.json")
os.environ["PLM_SETTINGS"] = FP
os.environ["PLM_LOG"] = SANDBOX
import plm_settings as S  # noqa: E402

fails = []
def check(ok, label):
    print(("OK   " if ok else "FAIL ") + label)
    if not ok:
        fails.append(label)

CREATED = []
class Var:
    def __init__(s, v): s.v = v
    def get(s): return s.v
def mkvar(value=""):
    x = Var(value); CREATED.append(x); return x
class W:
    def __init__(s, parent, kind, text=""):
        s.parent = parent; s.kind = kind; s.text = text
        s.mapped = False; s.cmd = None; s.var = None; s.value = ""; s.h = {}; s.kids = []
        if parent is not None: parent.kids.append(s)
    def pack(s, **kw): s.mapped = True
    def pack_forget(s): s.mapped = False
    def config(s, **kw):
        if "text" in kw: s.text = kw["text"]
    def bind(s, ev, fn): s.h[ev] = fn
    def winfo_ismapped(s): return s.mapped
    def winfo_children(s): return list(s.kids)
    def destroy(s):
        if s.parent is not None: s.parent.kids.remove(s)
    def insert(s, i, v): s.value = str(v)
    def get(s): return s.var.get() if s.var is not None else s.value
def mk(p, kind, kw):
    w = W(p, kind, str(kw.get("text") or ""))
    if kw.get("command"): w.cmd = kw["command"]
    for nm in ("textvariable", "variable"):
        if kw.get(nm): CREATED.append(kw[nm])
    return w
TTK = types.SimpleNamespace(
    Label=lambda p, **k: mk(p, "label", k),
    Frame=lambda p, **k: mk(p, "frame", k),
    Button=lambda p, **k: mk(p, "button", k),
    Entry=lambda p, **k: mk(p, "entry", k),
    Spinbox=lambda p, **k: mk(p, "spinbox", k),
    Checkbutton=lambda p, **k: mk(p, "check", k),
    Combobox=lambda p, **k: mk(p, "combo", k))
TK = types.SimpleNamespace(StringVar=mkvar, BooleanVar=mkvar)
YESCALLS = []
MB = types.SimpleNamespace(
    askyesno=lambda *a: (YESCALLS.append(1), True)[1],
    showwarning=lambda *a: None, showinfo=lambda *a: None)
FD = types.SimpleNamespace(askopenfilename=lambda: "", askdirectory=lambda: "")

tree = ast.parse(open(os.path.join(HERE, "plm_toolwin.py"), encoding="utf-8").read())
WANT = ["_sstore", "_sgopen", "_sgonly", "_sgclick", "_sfield", "_sbuild",
        "settings_apply", "settings_reset"]
found = {}
for n in ast.walk(tree):
    if isinstance(n, ast.FunctionDef) and n.name in WANT:
        if n.name in found:
            fails.append("дубли def %s" % n.name)
        found[n.name] = n
ns = {"sgroups": {}, "sget": {}, "settings": {}, "s_order": [], "sbox": W(None, "frame"),
      "ttk": TTK, "tk": TK, "messagebox": MB, "filedialog": FD, "_ps": S,
      "save_settings_file": lambda settings, path=None: S.save_settings_file(settings, path or FP),
      "sync_left": lambda: None, "pull_paths": lambda: None, "redraw": lambda: None,
      "mirror_now": lambda: None}
for name in WANT:
    if name not in found:
        fails.append("нет функции %s" % name)
        continue
    exec(compile(ast.fix_missing_locations(ast.Module(body=[found[name]], type_ignores=[])),
         "<acc>", "exec"), ns)
sa = [n for n in ast.walk(tree) if isinstance(n, ast.Assign)
      and getattr(n.targets[0], "id", "") == "s_order"]
if sa:
    ns["s_order"] = ast.literal_eval(sa[0].value)

bykey = {}; calls = []; buildn = [0]
orig = ns["_sfield"]
def field(key, lab, typ, lo, hi, parent):
    e = S.spec_entry(key)
    calls.append((e[0] if e else "?", key))
    n0 = len(CREATED)
    r = orig(key, lab, typ, lo, hi, parent)
    bykey[key] = CREATED[n0:]
    return r
ns["_sfield"] = field
origbuild = ns["_sbuild"]
def build():
    buildn[0] += 1
    origbuild()
ns["_sbuild"] = build

settings = dict(S.DEFAULT_SETTINGS)
settings["folder"] = "old-dup"
settings["folders"] = ["d:\\test\\kilo\\x"]      # единый ключ реестра V266
ns["settings"] = settings
build()

ORDER = ["ПУТИ", "СКАН", "РАСПИСАНИЕ", "ПОКАЗ", "СБОРКА", "ПРЕВЬЮ",
         "ПАРАМЕТРЫ", "СТОЛБЦЫ", "БАЗА", "ЛОГ"]
def n(g): return sum(1 for it in S.SETTINGS_SPEC if it[0] == g)
check(ns["s_order"] == ORDER, "аккордеон: 10 групп, порядок по заданию")
check(len(calls) == len(S.SETTINGS_SPEC),
      "полный охват по счётчику: %d строк" % len(calls))
gc = {}
for g, k in calls: gc[g] = gc.get(g, 0) + 1
check(all(gc.get(g) == n(g) for g in ORDER), "без пропусков: счётчик каждой группы = реестру")
check(all(n(g) > 0 for g in ORDER), "все 10 групп непустые")

def title(g): return ns["sgroups"][g][0].text
def openn(): return sum(1 for g in ORDER if ns["sgroups"][g][1].mapped)
click = lambda g: ns["sgroups"][g][0].h["<Button-1>"](None)
check(title("ПУТИ").startswith("📂") and "(%d параметров)" % n("ПУТИ") in title("ПУТИ"),
      "заголовок 📂 с числом N (открытая ПУТИ)")
check(all(title(g).startswith("📁") and "(%d параметров)" % n(g) in title(g)
          for g in ORDER if g != "ПУТИ"), "заголовки 📁 с числом N (закрытые)")
click("СКАН")
check(openn() == 1 and title("СКАН").startswith("📂") and title("ПУТИ").startswith("📁"),
      "открытие папки сворачивает предыдущую")
click("СКАН")
check(openn() == 0, "повторный клик сворачивает")
click("БАЗА")
check(openn() == 1 and title("БАЗА").startswith("📂"), "клик по закрытой — открывает (≤1 открыта)")

v = lambda k: bykey[k][0]
v("max_size_mb").v = "42"; check(ns["sget"]["max_size_mb"]() == 42, "int: значение по счётчику типа")
v("schedule_enabled").v = True; check(ns["sget"]["schedule_enabled"]() is True, "bool")
v("river_step").v = "день"; check(ns["sget"]["river_step"]() == "день", "choice")
check(ns["sget"]["folders"]() == ["d:\\test\\kilo\\x"], "list: строки списка")
check(ns["sget"]["mirror_keep"]() == 3, "special mirror_keep (Spinbox)")
v("dump_raw_dir").v = "d:/test/kilo/y/"
check("os.replace" in inspect.getsource(S.save_settings_file), "атомарная запись (os.replace)")
ns["settings_apply"]()
d = json.load(open(FP, encoding="utf-8"))
check(d.get("max_size_mb") == 42 and d.get("schedule_enabled") is True, "цикл сохранения: файл")
check(d.get("folders") == ["d:\\test\\kilo\\x"] and "scan_roots" not in d,
      "единый ключ `folders`, алиаса `scan_roots` нет (V266)")
check(d.get("dump_raw_dir") == "d:\\test\\kilo\\y", "norm_path для PATH_KEYS")
check("folder" not in d and d.get("settings_version") == S.CURRENT_SETTINGS_VERSION,
      "дубль-ключи сняты, settings_version")
check(not any(f.endswith(".tmp") for f in os.listdir(SANDBOX)), "нет хвоста .tmp (атомарно)")
v("max_size_mb").v = "43"; ns["settings_apply"]()
d2 = json.load(open(FP, encoding="utf-8"))
check(d2.get("max_size_mb") == 43, "вторичная запись цикла")
ns["settings_apply"]()
d2b = json.load(open(FP, encoding="utf-8"))
check(d2b == d2 and not any(f.endswith(".tmp") for f in os.listdir(SANDBOX)),
      "повторная запись идентична, хвоста .tmp нет")

ns["settings_reset"]()
check(len(YESCALLS) == 1, "подтверждение запрошено (mock, без живого messagebox)")
check(buildn[0] == 2, "сброс перестроил аккордеон")
exp = {}
for k, dv in S.DEFAULT_SETTINGS.items():
    e = S.spec_entry(k)
    if not e:
        exp[k] = dv
    elif e[3] == "list":
        # поведение поля UI: строки списка (str+strip, пустые пропускаются)
        exp[k] = [str(x).strip() for x in dv if str(x).strip()]
    elif e[3] == "special" and k == "mirror_keep":
        exp[k] = int(dv)
    elif e[3] == "special" and k == "mirror_full_only":
        exp[k] = bool(dv)
    elif e[3] in ("text", "choice", "special"):
        exp[k] = str(dv).strip()
    else:
        exp[k] = dv
mis = sorted(k for k in exp if settings.get(k) != exp[k])
check(not mis, "сброс к умолчаниям (прямой вызов)" + (
    (" | " + "; ".join("%s: %r != %r" % (k, settings.get(k), exp[k]) for k in mis)) if mis else ""))
d3 = json.load(open(FP, encoding="utf-8"))
mis2 = sorted(k for k in exp if d3.get(k) != exp[k])
check(not mis2, "файл после сброса = умолчания" + (
    (" | " + "; ".join("%s: %r != %r" % (k, d3.get(k), exp[k]) for k in mis2)) if mis2 else ""))

os.remove(FP)
check(not os.path.isfile(FP), "самоочистка: временный settings.json снят")
shutil.rmtree(SANDBOX)
check(not os.path.isdir(SANDBOX), "самоочистка: песочница снята целиком")

# ── web-панель /plm/ (нога P17): аккордеон в plm.js/plm.css — ожидания нового рендера ──
js = open(os.path.join(HERE, "ui", "plm", "plm.js"), encoding="utf-8").read()
css = open(os.path.join(HERE, "ui", "plm", "plm.css"), encoding="utf-8").read()
check("var ST_ORDER = ['ПУТИ', 'СКАН', 'РАСПИСАНИЕ', 'ПОКАЗ', 'СБОРКА', 'ПРЕВЬЮ', 'ПАРАМЕТРЫ', 'СТОЛБЦЫ', 'БАЗА', 'ЛОГ']" in js,
      "web: порядок групп по заданию (ST_ORDER)")
check("function stHead" in js and "' (' + n + ')'" in js and "📂 " in js and "📁 " in js,
      "web: папочка 📁/📂 с числом N в заголовке")
check("function stToggle" in js and "document.querySelectorAll('.st-sec.open')" in js and "anc.indexOf(s) < 0" in js,
      "web: открыта ровно одна папочка (single-open), родитель списка остаётся")
check("function stHideBody" in js and "stHideBody(s, s.classList.contains('open'))" in js and "putOpen" not in js,
      "V266: старт — все папочки закрыты, корпус прячется атрибутом hidden (не зависит от кэша CSS)")
check("e.target.closest('.st-del')" in js and "e.target.closest('.st-head')" in js,
      "web: делегированный клик st-del/st-head на контейнере, устойчив к перерисовке")
check(".st-acc:not(.open) > .st-body{display:none}" in css, "web: закрытая папочка — тело скрыто")
check("function filterSt" in js and "sec.classList.add('open')" in js,
      "web: поиск не ломает аккордеон (filterSt раскрывает секции с совпадениями)")
check("умолч.: " not in js and "факт.: " not in js, "web: подписи без «умолч./факт.»")

print("")
print("ИТОГ: " + ("ОК — аккордеон V265" if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))

def test_settings_accordion_v265():
    assert not fails

if __name__ == "__main__":
    sys.exit(1 if fails else 0)
