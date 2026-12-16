# -*- coding: utf-8 -*-
r"""plm_launcher.py — V243: запуск витрины PLM Reader в 1 клик (без консольных окон).

Делает:
  1) проверяет живые порты 8767 (plm_http) и 8765 (витрина Агента);
  2) если сервиса нет — поднимает его в фоне (`pythonw`, штатно через `ctl.py up`);
  3) получает локальный токен по `login.json` штатным POST /login;
  4) открывает браузер по умолчанию на витрине с автоподстановкой токена (`?token=`),
     поэтому пароль вводить не нужно.
Шару владельца не трогает; к базе — только localhost.
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import plm_home as _H   # единый хозяин путей

PANEL_PORT = 8765
PREVIEW_PORT = 8767
WAIT_SEC = 30


def port_live(port, host="127.0.0.1", timeout=1.5):
    """Жив ли порт: эталон жизни — порт, а не pid-файл."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def pythonw():
    """pythonw — без чёрного окна; fallback на текущий интерпретатор."""
    exe = sys.executable
    name = os.path.basename(exe)
    if name.lower().startswith("python"):
        cand = os.path.join(os.path.dirname(exe), name.replace("python", "pythonw", 1))
        if os.path.isfile(cand):
            return cand
    return exe


def login_path():
    return os.path.join(_H.AGENT_DIR, "login.json")


def login_token(port=PANEL_PORT, timeout=5):
    """Токен витрины штатным POST /login по login.json (закон frame_reference: токен — POST /login)."""
    p = login_path()
    if not os.path.isfile(p):
        return ""
    try:
        d = json.load(open(p, encoding="utf-8"))
        body = json.dumps({"login": d.get("login") or "",
                           "password": d.get("password") or ""}).encode()
        req = urllib.request.Request("http://127.0.0.1:%d/login" % int(port), data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            j = json.loads(r.read().decode("utf-8", "replace"))
        return str(j.get("token") or "")
    except Exception:                                   # noqa: BLE001
        return ""


def ensure(ports, wait=WAIT_SEC):
    """Поднять недостающие порты в фоне. Возвращает (поднятые, живые после ожидания)."""
    missing = [int(p) for p in ports if not port_live(int(p))]
    if not missing:
        return [], [int(p) for p in ports]
    ctl = os.path.join(_H.AGENT_DIR, "ctl.py")
    args = [pythonw(), ctl, "up"] if os.path.isfile(ctl) else [pythonw(), os.path.join(HERE, "plm_http.py")]
    subprocess.Popen(args, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    while time.time() - t0 < wait:
        if all(port_live(p) for p in ports):
            break
        time.sleep(1)
    return missing, [int(p) for p in ports if port_live(p)]


def build_url(token="", port=PREVIEW_PORT):
    """URL витрины с автоподстановкой токена (UI читает `?token=` в localStorage)."""
    url = "http://127.0.0.1:%d/" % int(port)
    return url + ("?token=" + urllib.parse.quote(token, safe="") if token else "")


def run(ports=(PREVIEW_PORT, PANEL_PORT), open_browser=True, wait=WAIT_SEC):
    missing, live = ensure(list(ports), wait)
    tk = login_token(PANEL_PORT if PANEL_PORT in live else ports[0])
    url = build_url(tk, PREVIEW_PORT if PREVIEW_PORT in live else ports[0])
    status = {"missing": missing, "live": live, "token": bool(tk), "url": url}
    if open_browser and live:
        try:
            webbrowser.open(url)
        except Exception:                               # noqa: BLE001
            pass
    try:
        import plm_logger as _L
        _L.emit("ui", "ACTION", "launcher", 0, bool(live),
                "ports=%s live=%s token=%s" % (missing, live, bool(tk)))
    except Exception:                                   # noqa: BLE001
        pass
    return status


def main():
    st = run()
    print("launcher: поднято=%s живые=%s токен=%s" % (st["missing"], st["live"], st["token"]))
    print("launcher: " + st["url"])
    return 0 if st["live"] else 1


if __name__ == "__main__":
    sys.exit(main())
