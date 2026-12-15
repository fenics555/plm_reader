# -*- coding: utf-8 -*-
"""plm_graph_build.py — ГРАФ-ПОСТРОИТЕЛЬ (V142, слово владельца 30.10.2026).

🔴 ЗАКОН ВЛАДЕЛЬЦА (дословно):
    «ГРАФ-построитель по единой базе по системе ЧИТАЕТ ВСЁ, ПИШЕТ ТОЛЬКО В СВОЁ.
     Делает полный граф связей всей базы. Далее нам нужно будет ХТМЛ окно подключить
     к этой базе и основное окно ПЛМ ридера».
    «связи и графсвязи уже есть, единая база данных, иных связей нет и быть не может.
     И ХТМЛ окно должно не заново всё строить, а с нужными настройками просто выводить».

МЕСТО В КОНВЕЙЕРЕ (§2.1 STRATEGY_PLM.md):
    1. СКАНЕР      (engine.scan_to_base)      → ФАЙЛЫ → единая база (origin='real')
    2. ДОСТРОИТЕЛЬ (plm_build_links.py)       → БАЗА  → links/derived (origin='built')
    3. ГРАФ-ПОСТРОИТЕЛЬ (ЭТОТ ФАЙЛ)           → БАЗА  → graph_nodes/graph_edges/graph_metrics
    4. ПОКАЗ       (окно ПЛМ, HTML)           → только читает graph_*

СВЯЗИ НЕ ДУБЛИРУЮТСЯ: рёбра берутся из ЕДИНОГО источника `plm_links.edges()` (ДОГМА §4/§5),
который сам читает `links` + `derived`. Здесь — только раскладка по таблицам графа,
счётчики и метрики. Второго построения связей НЕТ.

ЗАПУСК:  python plm_graph_build.py            — построить граф (пишет в активную базу)
         python plm_graph_build.py --check    — только показать объём, НЕ писать
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import engine  # noqa: E402

NODES = "graph_nodes"
EDGES = "graph_edges"
METRICS = "graph_metrics"


def _kind_of_model(model, path):
    """ТИП модели (деталь/сборка/мануфактуринг/чертёж) — по расширению и имени файла.

    ⚠️ Не путать с ВИДОМ СВЯЗИ (он в рёбрах). Здесь — что за объект.
    """
    p = (path or model or "").lower()
    base = os.path.basename(p)
    if ".drw" in base:
        return "чертёж"
    if base.startswith("mfg") or "mfg" in base or "manufact" in base:
        return "мануфактуринг"
    if ".asm" in base:
        return "сборка"
    return "деталь"


def build(check_only=False, engine_mod=None):
    """ПОСТРОИТЬ ПОЛНЫЙ ГРАФ по единой базе. Возвращает словарь-отчёт.

    Читает ВСЁ (snapshots + links + derived — через `plm_links`), пишет ТОЛЬКО в
    `graph_nodes` / `graph_edges` / `graph_metrics`.
    """
    eng = engine_mod or engine
    t0 = time.time()
    import plm_links as L

    edges_raw = L.edges(eng)          # ЕДИНЫЙ источник рёбер (второго построения НЕТ!)
    con = eng.connect()
    res = {"nodes": 0, "edges": 0, "by_kind": {}, "by_dir": {}, "secs": 0.0}
    try:
        # ── узлы: из snapshots (модель, путь, папка, размер, объём, материал, Creo, ревизия)
        nodes = {}
        for row in con.execute("SELECT model, path, folder, size, volume, material, creo, rev "
                               "FROM snapshots"):
            m = (row[0] or "").strip()
            if not m or L.is_service(m):
                continue
            _, r_path, r_folder, r_size, r_vol, r_mat, r_creo, r_rev = row
            cur = nodes.get(m)
            _rk = {"чертёж": 1, "деталь": 2, "сборка": 3, "мануфактуринг": 4}
            new_r = _rk.get(_kind_of_model(m, r_path), 0)
            if cur is None:
                nodes[m] = [m, r_path or "", r_folder or "", int(r_size or 0),
                            float(r_vol or 0), r_mat or "", r_creo or "", r_rev or ""]
            else:
                _, c_path, _, c_size, *_ = cur
                old_r = _rk.get(_kind_of_model(m, c_path), 0)
                if new_r > old_r or (new_r == old_r and int(r_size or 0) >= int(c_size or 0)):
                    nodes[m] = [m, r_path or "", r_folder or "", int(r_size or 0),
                                float(r_vol or 0), r_mat or "", r_creo or "", r_rev or ""]
        # ── счётчики связей у узла (вниз/вверх) — честными проходами, без временных меток
        down, up = {}, {}
        for e in edges_raw:
            if e["dir"] == "down":
                down[e["from"]] = down.get(e["from"], 0) + 1
                up[e["to"]] = up.get(e["to"], 0) + 1
            elif e["dir"] == "up":
                up[e["from"]] = up.get(e["from"], 0) + 1
                down[e["to"]] = down.get(e["to"], 0) + 1

        if check_only:
            res["nodes"] = len(nodes)
            res["edges"] = len(edges_raw)
            for e in edges_raw:
                res["by_kind"][e["kind"]] = res["by_kind"].get(e["kind"], 0) + 1
                res["by_dir"][e["dir"]] = res["by_dir"].get(e["dir"], 0) + 1
            res["secs"] = round(time.time() - t0, 2)
            return res


        # ── ЗАПИСЬ: граф — производная базы, обновляется ЦЕЛИКОМ (всегда актуален)
        con.execute("DELETE FROM %s" % NODES)
        con.execute("DELETE FROM %s" % EDGES)
        con.execute("DELETE FROM %s" % METRICS)

        # 🔴 V144: признак превью — ИЗ ИНДЕКСА `media_cache.json` (путь файла → имена картинок).
        # Было: сверяли имя Creo-файла с именами в папке media — но там SHA-имена
        # (`8b83e68bb2c0243833c5.jpg`), поэтому у ВСЕХ 24 266 узлов стало `has_media=0`
        # (владелец: «у многих файлов нет картинки»). Кэш лежит РЯДОМ С АКТИВНОЙ БАЗОЙ.
        media_paths = set()
        media_by_stem = {}   # стебель имени файла (без версии) -> canon-путь превью, чтобы найти
                             # картинку модели даже после переноса/смены регистра пути
        try:
            _p = os.path.join(os.path.dirname(eng.active_db() or eng.DB), "media_cache.json")
            if os.path.isfile(_p):
                import json as _json
                with open(_p, encoding="utf-8") as _f:
                    _mc = _json.load(_f)
                for _k, _v in _mc.items():
                    if _v and (_v[0] or (len(_v) > 1 and _v[1])):
                        _nk = os.path.normcase(str(_k))
                        media_paths.add(_nk)
                        _bn = os.path.basename(_nk).upper()
                        if _bn[-1:].isdigit() and "." in _bn:
                            _bn = _bn.rsplit(".", 1)[0]
                        media_by_stem.setdefault(_bn, _nk)
        except Exception:
            media_paths = set()
            media_by_stem = {}

        # 🔴🔴 V152→V153 (владелец: «состав/куда входит — разная фигня, числа!»):
        # УЗЛЫ-ЦЕЛИ РЁБЕР добавляем ОСТОРОЖНО. Первая версия добавила ВСЁ подряд, включая
        # МУСОР из связей: имена-ЧИСЛА (`0`, `24434`, `24435`… — 12 734 «модели»!) и пустые —
        # они засорили «Состав»/«Куда входит» и список (владелец видел вместо имён числа).
        # ПРАВИЛО: добавляем ТОЛЬКО осмысленные имена-исполнения (`variant`-цели), т.е. имена,
        # которые НЕ чисто числовые и имеют в имени буквы.
        _num_rx = re.compile(r"^\d+$")
        for _e in edges_raw:
            if _e["kind"] != "variant":       # виртуальные нужны ТОЛЬКО для исполнений
                continue
            for _side in ("from", "to"):
                _nm = _e[_side]
                if (_nm and _nm not in nodes and not L.is_service(_nm)
                        and not _num_rx.match(_nm) and len(_nm) >= 3
                        and any(ch.isalpha() for ch in _nm)):
                    nodes[_nm] = [_nm, "", "", 0, 0.0, "", "", ""]
        # V197: СИММЕТРИЯ ГРАФА — цель КАЖДОГО ребра становится узлом (иначе from/to «висят»).
        for _e in edges_raw:
            for _side in ("from", "to"):
                _nm = _e[_side]
                if (_nm and _nm not in nodes and not L.is_service(_nm)
                        and not _num_rx.match(_nm) and len(_nm) >= 3
                        and any(ch.isalpha() for ch in _nm)):
                    nodes[_nm] = [_nm, "", "", 0, 0.0, "", "", ""]

        from creo_read import canon_model as _cm          # V193: единый канон имён (UPPER)
        nrows, n_kinds = [], {}
        for m, (mm, path, folder, size, vol, mat, creo, rev) in nodes.items():
            _mm = _cm(mm) or mm
            if not _mm:
                continue
            kind = _kind_of_model(_mm, path)
            n_kinds[kind] = n_kinds.get(kind, 0) + 1
            _has = 0
            if path:
                if os.path.normcase(path) in media_paths:
                    _has = 1
                else:
                    # fallback по стеблю имени (модель может быть под другим расширением/путём)
                    _bn = os.path.basename(path).upper()
                    if _bn[-1:].isdigit() and "." in _bn:
                        _bn = _bn.rsplit(".", 1)[0]
                    if _bn in media_by_stem:
                        _has = 1
            has_media = _has
            nrows.append((_mm, kind, folder, path, size, vol, mat, creo, rev,
                          down.get(mm, 0), up.get(mm, 0), has_media,
                          "creo", "real", "unverified"))
        con.executemany(
            "INSERT OR REPLACE INTO %s (model,kind,folder,path,size,volume,material,creo,rev,"
            "n_down,n_up,has_media,system,confidence,status) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)" % NODES, nrows)
        res["nodes"] = len(nrows)

        erows = [(_cm(e["from"]) or "", _cm(e["to"]) or "", e["kind"], e["dir"], e.get("origin", "real"),
                  int(e.get("qty") or 1), e.get("channel", ""), e.get("status") or ("built" if e.get("origin") == "built" else "unverified"),
                  e.get("system") or "creo", e.get("confidence") or ("built" if e.get("origin") == "built" else "real"))
                 for e in edges_raw]
        erows = [r for r in erows if r[0] and r[1] and r[0] != r[1]]   # V193: канон + без пустых/петель
        _seen_e = set()
        erows = [r for r in erows if not (r in _seen_e or _seen_e.add(r))]
        con.executemany(
            'INSERT INTO %s ("from","to",kind,dir,origin,qty,channel,status,system,confidence) '
            'VALUES (?,?,?,?,?,?,?,?,?,?)' % EDGES, erows)
        res["edges"] = len(erows)
        for e in edges_raw:
            res["by_kind"][e["kind"]] = res["by_kind"].get(e["kind"], 0) + 1
            res["by_dir"][e["dir"]] = res["by_dir"].get(e["dir"], 0) + 1

        # ── метрики: сводка графа (шапка/статистика читает отсюда, а не считает заново)
        met = [("built_at", time.strftime("%Y-%m-%d %H:%M:%S")),
               ("nodes", str(res["nodes"])), ("edges", str(res["edges"]))]
        for k, v in sorted(res["by_kind"].items()):
            met.append(("edges_" + k, str(v)))
        for k, v in sorted(res["by_dir"].items()):
            met.append(("edges_dir_" + k, str(v)))
        for k, v in sorted(n_kinds.items()):
            met.append(("nodes_" + k, str(v)))
        con.executemany("INSERT OR REPLACE INTO %s (k,v) VALUES (?,?)" % METRICS, met)
        con.commit()
        res["secs"] = round(time.time() - t0, 2)
    finally:
        try:
            con.close()
        except Exception:
            pass
    return res


def report(res, check_only=False):
    print("=== ГРАФ-ПОСТРОИТЕЛЬ — %s ===" % ("ПРОВЕРКА (не пишет)" if check_only else "ПОСТРОЕНО"))
    print("узлов :", res.get("nodes", 0))
    print("рёбер :", res.get("edges", 0))
    print("по видам:", res.get("by_kind", {}))
    print("по направлению:", res.get("by_dir", {}))
    print("за %.2f с" % res.get("secs", 0.0))


if __name__ == "__main__":
    chk = "--check" in sys.argv
    report(build(check_only=chk), chk)

