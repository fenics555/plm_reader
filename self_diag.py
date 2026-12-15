# -*- coding: utf-8 -*-
"""self_diag.py — самодиагностика PLM Reader V236."""
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.abspath(os.path.join(HERE, ".."))
for _p in (HERE, AGENT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import plm_bridges


def default_paths():
    return plm_bridges.default_paths()


def login_token(paths=None):
    """Токен витрины 8765 по login.json (как в test_v236_e2e_http.py)."""
    paths = paths or default_paths()
    login_json = os.path.join(AGENT, "login.json")
    if not os.path.isfile(login_json):
        return ""
    try:
        d = json.load(open(login_json, encoding="utf-8"))
        req = urllib.request.Request(paths.get("vitrine_base", "") + "/login",
                                    data=json.dumps({"login": d.get("login") or "",
                                                     "password": d.get("password") or ""}).encode(),
                                    headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            j = json.loads(r.read().decode("utf-8", "replace"))
        return str(j.get("token") or "")
    except Exception:
        return ""


def check(paths=None, token=None):
    paths = default_paths() if paths is None else paths
    if token is None:
        token = login_token(paths)
    return plm_bridges.health(paths, token=token)


def run(paths=None):
    return check(paths)


def main(argv=None):
    argv = list(argv if argv is not None else sys.argv[1:])
    as_json = "--json" in argv
    result = check()
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("self_diag: " + ("ok" if result.get("ok") else "problem"))
        for issue in result.get("issues", []):
            print(" - " + issue)
    return result


if __name__ == "__main__":
    main()
