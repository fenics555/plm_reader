# -*- coding: utf-8 -*-
r"""Тест V243: кнопка-лаунчер START_PLM.bat + plm_launcher.py.

Проверяет:
  • `port_live()` определяет живой и мёртвый порт (реальный сокет, без живых сервисов);
  • `ensure()` не спавнит лишнего, когда порты живые, и спавнит `pythonw` + `ctl.py up`,
    когда порт поднят фейк-проверкой только со второго прохода;
  • `pythonw()` выбирает оконный интерпретатор (без чёрного окна);
  • `login_token()` читает `login.json` из дома `plm_home.AGENT_DIR` и берёт токен ответа
    POST /login (ответ подменён, сети нет); при отсутствии файла — пустая строка;
  • `build_url()` формирует URL витрины с автоподстановкой токена (`?token=`, quote);
  • `START_PLM.bat` — ASCII, `pythonw`, без `cmd /c start`;
  • ни launcher, ни bat не обращаются к шарке `Z:`; UI читает токен из URL.
Z: не трогает. Песочница — %TEMP%\kilo\launcher_v243. Выход: 0 — ок, 1 — провал.
"""
import json
import os
import socket
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

SANDBOX = os.path.join(tempfile.gettempdir(), "kilo", "launcher_v243")
os.makedirs(SANDBOX, exist_ok=True)
os.environ["AGENT_DIR"] = SANDBOX

import plm_launcher as L   # noqa: E402

FAILS = []
BAT = os.path.join(HERE, "START_PLM.bat")
JS = [os.path.join(HERE, "ui", "plm", "plm.js"),
      os.path.join(HERE, "..", "agent", "ui", "app.js")]


def check(name, cond, note=""):
    if cond:
        print("OK   %s%s" % (name, (" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL %s%s" % (name, (" (%s)" % note) if note else ""))


srv = socket.socket()
srv.bind(("127.0.0.1", 0))
srv.listen(1)
live_port = srv.getsockname()[1]
free = socket.socket()
free.bind(("127.0.0.1", 0))
free_port = free.getsockname()[1]
free.close()
check("1. port_live видит живой порт", L.port_live(live_port), "port=%d" % live_port)
check("2. port_live видит мёртвый порт", not L.port_live(free_port), "port=%d" % free_port)
srv.close()

orig_live, orig_popen = L.port_live, L.subprocess.Popen
L.port_live = lambda p, host="127.0.0.1", timeout=1.5: True
spawned = []
L.subprocess.Popen = lambda *a, **k: spawned.append(list(a[0]))
missing, live = L.ensure([8767, 8765], wait=1)
check("3. при живых портах лаунчер ничего не спавнит", not spawned and not missing, str(spawned))

open(os.path.join(SANDBOX, "ctl.py"), "w", encoding="utf-8").close()
hits = {}
def fake_live(p, host="127.0.0.1", timeout=1.5):
    if int(p) == 8765:
        return True
    hits[int(p)] = hits.get(int(p), 0) + 1
    return hits[int(p)] > 1
L.port_live = fake_live
spawned = []
missing, live = L.ensure([8767, 8765], wait=3)
check("4. недостающий порт поднимается через pythonw + ctl.py up",
      len(spawned) == 1 and any("pythonw" in x for x in spawned[0])
      and any("ctl.py" in x for x in spawned[0]) and sorted(live) == [8765, 8767],
      str(spawned[0] if spawned else ""))
check("5. интерпретатор без окна (pythonw)", os.path.basename(L.pythonw()).lower().startswith("pythonw"),
      L.pythonw())

if os.path.isfile(L.login_path()):
    os.remove(L.login_path())
check("6. login.json читается из дома путей plm_home",
      L.login_path() == os.path.join(SANDBOX, "login.json") and not os.path.isfile(L.login_path())
      and L.login_token(live_port) == "", "нет файла -> пустой токен")

with open(L.login_path(), "w", encoding="utf-8") as f:
    json.dump({"login": "admin", "password": "1945"}, f)
fake_resp = {"token": "T/OK+1"}
class FakeUrlopen:
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False
    def read(self):
        return json.dumps(fake_resp).encode()
orig_urlopen = L.urllib.request.urlopen
L.urllib.request.urlopen = lambda *a, **k: FakeUrlopen()
check("7. токен берётся из ответа POST /login", L.login_token(live_port) == "T/OK+1",
      "подменённый ответ")
L.urllib.request.urlopen = orig_urlopen

url = L.build_url("T/OK+1", 8765)
check("8. URL витрины `/plm/` с автоподстановкой токена",
      url == "http://127.0.0.1:8765/plm/?token=T%2FOK%2B1", url)
check("9. без токена — чистый URL витрины `/plm/`",
      L.build_url("", 8765) == "http://127.0.0.1:8765/plm/", url)

bat = open(BAT, encoding="utf-8").read()
check("10. bat — ASCII и без окна", all(ord(c) < 128 for c in bat) and "pythonw" in bat, BAT)
check("11. bat не использует cmd /c start", "cmd /c start" not in bat.lower(), "старт через start pythonw")

src = open(os.path.join(HERE, "plm_launcher.py"), encoding="utf-8").read() + bat
check("12. лаунчер и bat не обращаются к Z:",
      "Z:" not in src.upper() and "\\\\server" not in src and "//server" not in src,
      "только localhost")
check("13. UI читает токен из URL (автоподстановка)",
      all("URLSearchParams" in open(p, encoding="utf-8").read() for p in JS),
      "ui\\plm\\plm.js + agent\\ui\\app.js")

L.port_live, L.subprocess.Popen = orig_live, orig_popen

print("ИТОГ: " + ("ВСЁ ОК" if not FAILS else "ПРОВАЛЫ: " + ", ".join(FAILS)))
sys.exit(0 if not FAILS else 1)
