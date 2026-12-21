#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V260: занятый порт 8767 — повторный старт открывает вкладку живого экземпляра.
Пуск: python tests/test_port_busy_browser_v260.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import plm_http


def _boom(winerror):
    class Boom(plm_http.ExclusiveHTTPServer):
        def __init__(self, *a, **k):
            e = OSError(0, "bind failed")
            e.winerror = winerror
            raise e
    return Boom


def run():
    fails = []
    opened = []
    port = 18767
    url = "http://127.0.0.1:%d/plm/" % port
    real_open = plm_http.webbrowser.open
    real_live = plm_http._live_instance
    real_cls = plm_http.ExclusiveHTTPServer
    plm_http.webbrowser.open = lambda u: opened.append(u)
    try:
        for werr in (10048, 10013):
            plm_http.ExclusiveHTTPServer = _boom(werr)
            plm_http._live_instance = lambda p: False
            opened.clear()
            plm_http.serve(port, open_browser=True)
            if opened != [url]:
                fails.append("winerror %s: вкладка не открыта" % werr)
        plm_http._live_instance = lambda p: True
        plm_http.ExclusiveHTTPServer = _boom(0)
        opened.clear()
        plm_http.serve(port, open_browser=True)
        if opened != [url]:
            fails.append("живой /status: вкладка не открыта")
        plm_http._live_instance = lambda p: False
        opened.clear()
        plm_http.serve(port, open_browser=True)
        if opened:
            fails.append("не-занятый OSError без живого экземпляра: вкладку открывать нельзя")
        plm_http._live_instance = lambda p: True
        opened.clear()
        plm_http.serve(port, open_browser=False)
        if opened:
            fails.append("open_browser=False: вкладку открывать нельзя")
    finally:
        plm_http.webbrowser.open = real_open
        plm_http._live_instance = real_live
        plm_http.ExclusiveHTTPServer = real_cls
    print("ИТОГ: " + ("ОК — занятый порт открывает вкладку живого экземпляра" if not fails
                      else "ПРОВАЛЫ: " + "; ".join(fails)))
    return not fails


if __name__ == "__main__":
    sys.exit(0 if run() else 1)
