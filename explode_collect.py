# -*- coding: utf-8 -*-
r"""explode_collect.py — V255: сохранённые разнесённые состояния сборки → S3D4.

CREOSON (127.0.0.1:8080, env CREOSON_PORT): `view:list_exploded` + `view:activate`
(pfcView). CREOSON display-состояния НЕ активирует — только окна
(SKILL_creo_creoson_complete, строка ~97); `pfcAssembly$ExplodedState` недоступен.
Живые факты 18.12.2026 (копия D:\AI\tmp\j231017, 23-1017GRI):
  - sessionId резолвится на верхнем уровне запроса, model open — без суффикса версии;
  - `view:activate` требует `name`; viewlist этой сборки — display-состояния
    (JPEG / KATALOG / РАЗНЕСЕНИЕ ПО УМОЛЧАНИЮ), активация отказывает — состояние
    пишется в `states` с пустыми entries и причиной-нотой (НЕТ ДАННЫХ); нулевых
    фейков не пишем: entries только когда tf реально получен.
  - `file:get_transform` СУЩЕСТВУЕТ, но возвращает трансформ АКТИВНОЙ модели (identity
    origin/axes) и игнорирует instance/component (факт 18.12.2026, probe
    D:\AI\tmp\log\urn\kilo\3d_battle\probe_get_transform.py) → pfc-путь не даёт трансформов
    инстансов и дельт explode (DELTA по JPEG/KATALOG — [0,0,0]); VRML остаётся основным
    путём и тоже не отражает display-состояние (sum_transl=0) → по активированным
    состояниям честно: НЕТ ДАННЫХ.

Трансформ инстанса — из VRML `Transform` перед `Inline` (`Member_Info` `drag_trf`
пустой — D:\AI\tmp\log\urn\kilo\3d_battle\explode_live_measure.txt). VRML — из того же
живого Creo через `creo_export.bat vrml` (активация состояния остаётся в сессии).
Временные .wrl — ТОЛЬКО D:\AI\tmp и немедленное удаление после извлечения.
БД не трогается: .s3d пишется файлом на диске; запись в `mesh_blobs` только по явному
`--write-db`. .prt и сборки без разнесёнок — прежний путь (S3D1..S3D3), без изменений.

Запуск (скрипт-файл, `python -c` запрещён):
  python -X utf8 D:\AI\tools\plm_reader\explode_collect.py <path.asm> [--out <file.s3d>]
      [--write-db [--db base.db]]
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
import urllib.request

import mesh_builder as MB
import mesh_codec as C
import plm_parse

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

PORT = int(os.environ.get("CREOSON_PORT", "8080"))
TMP_ROOT = os.environ.get("EXPLODE_TMP") or os.path.join("D:", os.sep, "AI", "tmp", "exptest")
IDENT7 = [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]


def creoson(command, function, data, sid=None, timeout=20):
    body = {"command": command, "function": function, "data": data}
    if sid:
        body["sessionId"] = sid
    req = urllib.request.Request("http://127.0.0.1:%d/creoson" % PORT,
                                 json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        return {"status": {"error": True, "message": "transport: %s" % e}}


def _viewlist(res):
    d = res.get("data")
    if isinstance(d, list):
        return d
    if isinstance(d, dict):
        for k in ("viewlist", "view_list", "views", "states"):
            if isinstance(d.get(k), list):
                return d[k]
    return []


# Факт 18.12.2026 (23-1017GRI): состояние в бинарнике — `e3 8a <id> 81 f4 имя 00`;
# простой `81 f4` ловит мусор packed-данных — якорь `8a xx` обязателен.
_STATE_NAME_RE = re.compile(rb"\x8a[\x00-\xff]\x81\xf4([\x20-\x7e]{1,32})\x00")


def asm_state_names(path):
    """Резервный путь (бинарный .asm — SKILL_creo_not_parsed.md §6). Живые факты 18.12.2026
    (23-1017GRI): имена сохранённых состояний в бинарнике — `81 f4 имя 00` (JPEG, KATALOG);
    кириллическое имя в бинарнике отсутствует (utf-8/cp1251/utf-16-le/cp866 — все -1);
    `drag_trf`/`expl_status_s` — count 0, трансформ НЕ кэшируется в .asm
    (SKILL_creo_read_asm_matrix.md §3) → НЕТ ДАННЫХ, не выдумываем."""
    raw = plm_parse.read_bytes(path, 60)
    if raw is None:
        return None
    seen, out = set(), []
    for m in _STATE_NAME_RE.finditer(raw):
        name = m.group(1).decode("utf-8", "replace")
        if name not in seen:
            seen.add(name)
            out.append({"name": name, "offset": m.start(), "tf": None,
                        "note": "НЕТ ДАННЫХ: трансформ в .asm не кэшируется"})
    return out


def _tf7(tr, rot):
    """7 float: перевод + нормализованная ось + угол (VRML SFRotation)."""
    t = [float(x) for x in (list(tr) + [0.0, 0.0, 0.0])[:3]]
    if len(rot) < 4:
        return [t[0], t[1], t[2], 0.0, 0.0, 1.0, 0.0]
    ax, ay, az, ang = [float(x) for x in rot[:4]]
    n = math.sqrt(ax * ax + ay * ay + az * az)
    if n == 0.0 or abs(ang) < 1e-12:
        return [t[0], t[1], t[2], 0.0, 0.0, 1.0, 0.0]
    return [t[0], t[1], t[2], ax / n, ay / n, az / n, ang]


def tf7_axis_angle(m3, tr):
    """tf7 из матрицы 3x3 (row-major) и перевода; единичная матрица → [0,0,0, 0,0,1, 0]."""
    t = [float(x) for x in (list(tr) + [0.0, 0.0, 0.0])[:3]]
    c = max(-1.0, min(1.0, (m3[0] + m3[4] + m3[8] - 1.0) / 2.0))
    ang = math.acos(c)
    if ang < 1e-12:
        return [t[0], t[1], t[2], 0.0, 0.0, 1.0, 0.0]
    vx, vy, vz = m3[7] - m3[5], m3[2] - m3[6], m3[3] - m3[1]
    n = math.sqrt(vx * vx + vy * vy + vz * vz)
    if n == 0.0:
        return [t[0], t[1], t[2], 0.0, 0.0, 1.0, 0.0]
    return [t[0], t[1], t[2], vx / n, vy / n, vz / n, ang]


def tf7_delta(base, state):
    """Дельта tf7 состояния относительно базового: перевод + ось/угол относительной
    матрицы (R_state · R_base^T); единичная → [0,0,0, 0,0,1, 0]."""
    rs = MB._rot3([float(x) for x in state[3:7]])
    rb = MB._rot3([float(x) for x in base[3:7]])
    rbt = (rb[0], rb[3], rb[6], rb[1], rb[4], rb[7], rb[2], rb[5], rb[8])
    tr = [float(state[i]) - float(base[i]) for i in range(3)]
    return tf7_axis_angle(MB._mul3(rs, rbt), tr)


def vrml_instances(text):
    """Пары (url, tf7): Transforms перед Inline, на любой глубине — факт 18.12.2026:
    DEF Member_0_NN Group { ... Transform { rotation ... translation ...
    children [ Inline { url "xxx_prt.wrl" } ] } } (top-level `_vrml_nodes` их не видит)."""
    trs = []
    for m in re.finditer(r"\bTransform\s*\{", text):
        depth, k = 1, m.end()
        while k < len(text) and depth:
            if text[k] == "{":
                depth += 1
            elif text[k] == "}":
                depth -= 1
            k += 1
        trs.append((m.start(), text[m.end():k - 1]))
    out = []
    for m in re.finditer(r"\bInline\s*\{\s*url\s*\[?\s*\"?([^\"\]\s]+)", text):
        last = None
        for st, content in trs:
            if st >= m.start():
                break
            last = content
        tf = _tf7(MB._scalar(last, "translation"), MB._scalar(last, "rotation")) if last else list(IDENT7)
        out.append((m.group(1), tf))
    return out


def export_texts(model_path, out_dir, timeout=180):
    """VRML из живого Creo → {файл: текст}; .wrl гасит вызывающий после извлечения
    (wipe_wrl — слово владельца 17.12.2026)."""
    if not os.path.isfile(MB.CREO_EXPORT_BAT):
        return {}
    for old in os.listdir(out_dir):
        if old.lower().endswith(".wrl"):
            try:
                os.remove(os.path.join(out_dir, old))
            except OSError:
                pass
    try:
        # V255-факт 18.12.2026: bat/ CreoExport требует имя модели без суффикса версии
        # (`23-1017gri.asm`), иначе pfcExceptions$XUnknownModelExtension.
        model_full = os.path.join(os.path.dirname(os.path.abspath(model_path)),
                                  re.sub(r"\.\d+$", "", os.path.basename(model_path)))
        r = subprocess.run([MB.CREO_EXPORT_BAT, "vrml", model_full, out_dir],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if r.returncode != 0:
        return {}
    texts = {}
    for f in sorted(os.listdir(out_dir)):
        if not f.lower().endswith(".wrl"):
            continue
        p = os.path.join(out_dir, f)
        with open(p, "r", encoding="utf-8", errors="replace") as fh:
            texts[p] = fh.read()
    return texts


def wipe_wrl(out_dir):
    """Немедленно гасить .wrl после извлечения (слово владельца 17.12.2026)."""
    for f in os.listdir(out_dir):
        if f.lower().endswith(".wrl"):
            try:
                os.remove(os.path.join(out_dir, f))
            except OSError:
                pass


def pick_main(texts, stem):
    """Главный .wrl сборки: с Inline, имя по стему, содержит 'asm' (V253-правило)."""
    root = stem.split(".")[0].lower()
    for p in sorted(texts):
        b = os.path.basename(p).lower()
        if root in b and "asm" in b and re.search(r"\bInline\s*\{", texts[p]):
            return p
    for p in sorted(texts):
        if re.search(r"\bInline\s*\{", texts[p]):
            return p
    return None


def face_inst_map(main_text, texts, inst_pairs):
    """face_inst по блокам в порядке обхода `_wrl_walk`: грань root-файла → -1,
    затем грань каждого Inline-вхождения по порядку документа (`seen` — цепочка
    рекурсии, не глобальное «уже прочитано» — общий url даёт отдельный блок на
    каждое вхождение, грабли V253). Сумма блоков сверяется со merged-mesh — caller."""
    url_paths = {os.path.basename(p): p for p in texts}
    blocks = [-1] * len((MB.parse_wrl(main_text) or {}).get("faces") or [])
    for i, (u, _tf) in enumerate(inst_pairs):
        p = url_paths.get(u)
        n = len((MB.parse_wrl(texts[p]) or {}).get("faces") or []) if p else 0
        blocks.extend([i] * n)
    return blocks


def collect(path, out_dir=None):
    """Базовое состояние (0%) + сохранённые разнесённые →
    {mesh, instances, states, face_inst, error}. Базовые tf — реальные из VRML;
    entries — только реально полученные tf (НЕТ ДАННЫХ → пустые entries). БД не трогает."""
    out_dir = out_dir or TMP_ROOT
    os.makedirs(out_dir, exist_ok=True)
    stem = re.sub(r"\.\d+$", "", os.path.basename(path))
    error = None
    sid = None
    conn = creoson("connection", "connect", {})
    if conn.get("status", {}).get("error"):
        error = conn["status"]["message"]
    else:
        sid = conn.get("sessionId") or (conn.get("data") or {}).get("sessionId")
        if sid:
            o = creoson("file", "open", {"file": stem,
                                         "dirname": os.path.dirname(path) or ".",
                                         "display": False, "activate": True}, sid)
            if o.get("status", {}).get("error"):
                error = o["status"]["message"]
                sid = None
    texts = export_texts(path, out_dir)
    main = pick_main(texts, stem)
    if not main:
        return None
    mesh = MB.parse_wrl(texts[main], base_dir=out_dir)
    if not mesh or not mesh["verts"]:
        return None
    inst0 = vrml_instances(texts[main])
    base_tf = {u: tf for u, tf in inst0}
    blocks = face_inst_map(texts[main], texts, inst0)
    if blocks is None or len(blocks) != len(mesh.get("faces") or []):
        blocks = None                    # сверка блоков не прошла — mapping не выдумываем
    wipe_wrl(out_dir)
    res = {"source": "creo_vrml", "mesh": mesh,
           "instances": [{"name": u, "tf": [float(x) for x in tf]} for u, tf in inst0],
           "face_inst": blocks, "states": [], "error": error}
    bin_names = asm_state_names(path)
    if not sid:
        res["binary_states"] = bin_names
        return res
    for name in _viewlist(creoson("view", "list_exploded", {"file": stem}, sid)):
        act = creoson("view", "activate", {"file": stem, "name": name}, sid)
        st = {"name": name, "entries": [],
              "binary": any(b["name"] == name for b in (bin_names or []))}
        if act.get("status", {}).get("error"):
            st["note"] = (act["status"].get("message") or "activate refused") + " (НЕТ ДАННЫХ)"
            res["states"].append(st)
            continue
        texts2 = export_texts(path, out_dir)
        m2 = pick_main(texts2, stem)
        if not m2:
            st["note"] = "НЕТ ДАННЫХ: пустой VRML после активации"
            res["states"].append(st)
            continue
        inst2 = dict(vrml_instances(texts2[m2]))
        wipe_wrl(out_dir)
        # Свежий факт 18.12.2026 (D:\AI\tmp\log\urn\kilo\3d_battle\explode_live_measure.txt):
        # base==exp — children byte-identical, main VRML отличается только строкой имени
        # состояния; display-состояние CREOSON не активируется → tf не получен.
        # entries ТОЛЬКО при реально nonzero-дельте; иначе — имя + пустые entries (НЕТ ДАННЫХ).
        for i, u in enumerate([x[0] for x in inst0]):
            if u in inst2 and inst2[u] != base_tf[u]:
                st["entries"].append({"inst": i, "tf": tf7_delta(base_tf[u], inst2[u])})
        if st["entries"]:
            st["via"] = "view:activate"
        else:
            st["note"] = "НЕТ ДАННЫХ: трансформы после активации идентичны базовым"
        res["states"].append(st)
    creoson("connection", "disconnect", {}, sid)
    return res


def build_s3d(path, out=None, write_db=False, db=None):
    """Один .s3d (S3D4) для .asm: файл на диске; `mesh_blobs` только если write_db."""
    res = collect(path)
    if not res:
        return None
    stem = re.sub(r"\.\d+$", "", os.path.basename(path))
    if write_db:
        import engine as E
        con = E.connect(db=db)
        try:
            row = MB.store(con, path, stem, res["mesh"], instances=res["instances"],
                           states=res["states"], face_inst=res.get("face_inst"), commit=True)
        finally:
            con.close()
    else:
        row = MB.store(None, path, stem, res["mesh"], instances=res["instances"],
                       states=res["states"], face_inst=res.get("face_inst"), write_db=False)
    blob = row["blob"] if row else None
    out = out or os.path.join(os.path.dirname(os.path.abspath(path)), stem + ".s3d")
    if blob:
        with open(out, "wb") as f:
            f.write(blob)
    return {"out": out, "result": res, "row": row}


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Пересобрать один .s3d для .asm с разнесёнными состояниями (S3D4, CREOSON)")
    ap.add_argument("path", help=".asm (или версия, напр. 23-1017gri.asm.1)")
    ap.add_argument("--out", help="файл .s3d на диске (по умолчанию рядом с моделью)")
    ap.add_argument("--write-db", action="store_true",
                    help="также записать в `mesh_blobs` (по умолчанию — нет)")
    ap.add_argument("--db", help="база для --write-db")
    a = ap.parse_args(argv)
    if not re.search(r"\.asm(\.\d+)?$", a.path, re.IGNORECASE):
        print("Нужен .asm", flush=True)
        return 2
    built = build_s3d(a.path, out=a.out, write_db=a.write_db, db=a.db)
    if not built:
        print("СБОР НЕ УДАЛСЯ: CREOSON/Creo недоступны или пустой VRML", flush=True)
        return 1
    res = built["result"]
    print("OUT:", built["out"], flush=True)
    print("instances=%d states=%d face_inst=%d"
          % (len(res["instances"]), len(res["states"]),
             len(res.get("face_inst") or [])), flush=True)
    for s in res["states"]:
        print("STATE:", s["name"], "entries=%d" % len(s["entries"]),
              "| " + (s.get("note") or s.get("via") or ""), flush=True)
    if res["error"]:
        print("CREOSON:", res["error"], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
