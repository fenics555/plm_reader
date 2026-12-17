# -*- coding: utf-8 -*-
r"""mesh_builder.py — V247: двухуровневый 3D-построитель для таблицы `mesh_blobs`.

Уровень 1 — автономно без Creo (мгновенно):
  - соседний `.wrl`/`.obj`/`.stl` с тем же именем (sidecar);
  - набросок из байтовых экстракторов `creo_read`: `i_point_lines` (полилинии)
    + `srf_prims` (типы поверхностей — в счётчик) + `outline6` (габарит).
Уровень 2 — точно по кнопке (или в фоне): копия модели в локальный `%TEMP%` на `D:`
(без записи на `Z:`), прогон `creo_export.bat vrml` → парсим VRML → `mesh_blobs`.

Свежесть при сканировании: `src_sha` (sha256 исходника) + `mtime` — совпало, пересборку
не делаем. Приоритет источника: creo_vrml > sidecar > sketch (точный не перетирается
наброском). Z: не трогает. Инлайн `python -c` не использует.
"""
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

import mesh_codec as C

SIDE_EXT = (".wrl", ".obj", ".stl")
PRIORITY = {"creo_vrml": 3, "sidecar": 2, "sketch": 1}
CREO_EXPORT_BAT = os.environ.get("CREO_EXPORT_BAT") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "agent", "creo_export", "creo_export.bat")

TABLE = "mesh_blobs"
COLS = ["path", "model", "blob", "source", "n_verts", "n_faces", "n_lines",
        "size", "src_sha", "src_mtime", "ts"]


def _canon_model(name):
    return str(name or "").strip().upper()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def temp_base():
    """Локальный `%TEMP%` на `D:`; если TEMP не на D: — тестовая папка дома."""
    t = tempfile.gettempdir()
    if os.path.splitdrive(t)[0].upper() != "D:":
        t = r"D:\AI\PROBA\mesh_build"
    return t


def find_sidecar(path):
    stem = os.path.splitext(path)[0]
    for ext in SIDE_EXT:
        p = stem + ext
        if os.path.isfile(p):
            return p
    return None


def parse_wrl(text):
    """VRML97: point[...] -> вершины; coordIndex[...] (-1 группы) -> грани (fan-triangulation)."""
    m = re.search(r"point\s*\[([^\]]*)\]", text)
    if not m:
        return None
    nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", m.group(1))]
    verts = [(nums[i], nums[i + 1], nums[i + 2]) for i in range(0, len(nums) - 2, 3)]
    faces = []
    cm = re.search(r"coordIndex\s*\[([^\]]*)\]", text)
    if cm:
        group = []
        for tok in re.findall(r"-?\d+", cm.group(1)):
            if tok == "-1":
                for k in range(2, len(group)):
                    faces.append((group[0], group[k - 1], group[k]))
                group = []
            else:
                group.append(int(tok))
    return {"verts": verts, "faces": faces, "lines": [], "source": "sidecar"}


def parse_obj(text):
    verts, faces = [], []
    for line in text.splitlines():
        t = line.split()
        if len(t) >= 4 and t[0] == "v":
            verts.append((float(t[1]), float(t[2]), float(t[3])))
        elif len(t) >= 4 and t[0] == "f":
            idx = []
            for tok in t[1:]:
                tok = tok.split("/")[0]
                if not tok or int(tok) <= 0:
                    break
                idx.append(int(tok) - 1)
            for k in range(2, len(idx)):
                faces.append((idx[0], idx[k - 1], idx[k]))
    if not verts:
        return None
    return {"verts": verts, "faces": faces, "lines": [], "source": "sidecar"}


def parse_stl(raw):
    """STL: бинарный (шапка 80 + 84 байт/треуг.) или ASCII; вершины склеиваются по координатам."""
    if raw[:5] == b"solid":
        verts, faces, vmap = [], [], {}
        cur = []
        for line in raw.decode("utf-8", "replace").splitlines():
            t = line.split()
            if len(t) == 4 and t[0] == "vertex":
                key = (round(float(t[1]), 6), round(float(t[2]), 6), round(float(t[3]), 6))
                if key not in vmap:
                    vmap[key] = len(verts)
                    verts.append(key)
                cur.append(vmap[key])
            elif len(cur) == 3:
                faces.append(tuple(cur))
                cur = []
        return {"verts": verts, "faces": faces, "lines": [], "source": "sidecar"} if verts else None
    if len(raw) < 84:
        return None
    n = int.from_bytes(raw[80:84], "little")
    verts, faces, vmap = [], [], {}
    for k in range(n):
        off = 84 + k * 50
        if off + 50 > len(raw):
            break
        tri = []
        for a in range(3):
            b = off + 12 + a * 12
            xyz = tuple(round(float(x), 6) for x in struct.unpack("<3f", raw[b:b + 12]))
            if xyz not in vmap:
                vmap[xyz] = len(verts)
                verts.append(xyz)
            tri.append(vmap[xyz])
        faces.append(tuple(tri))
    return {"verts": verts, "faces": faces, "lines": [], "source": "sidecar"} if verts else None


def sketch(path, raw=None):
    """Набросок из прямых байтовых экстракторов creo_read (без Creo)."""
    import creo_read as CR
    import plm_parse
    if raw is None:
        raw = plm_parse.read_bytes(path, 24)
    if raw is None:
        return None
    lines_idx = []
    verts = []
    for ln in CR.i_point_lines(raw):
        idx = []
        for p in ln:
            verts.append(p)
            idx.append(len(verts) - 1)
        lines_idx.append(idx)
    bbox = CR.outline6(raw)
    if not verts:
        bb = [tuple(bbox[0]), tuple(bbox[1])]
        return {"verts": bb, "faces": [], "lines": [[0, 1]], "source": "sketch",
                "n_srf": len(CR.srf_prims(raw))}
    return {"verts": verts, "faces": [], "lines": lines_idx, "source": "sketch",
            "n_srf": len(CR.srf_prims(raw))}


def build(path, precise=False, raw=None):
    """Собрать сетку: sidecar → набросок; `precise` — hidden-Creo через creo_export.bat vrml."""
    side = find_sidecar(path)
    if side:
        data = None
        with open(side, "rb") as f:
            b = f.read()
        if side.lower().endswith(".wrl"):
            data = parse_wrl(b.decode("utf-8", "replace"))
        elif side.lower().endswith(".obj"):
            data = parse_obj(b.decode("utf-8", "replace"))
        else:
            data = parse_stl(b)
        if data:
            return data
    if precise:
        return build_via_creo(path)
    if re.search(r"\.(prt|asm)\.\d+$", path, re.IGNORECASE):
        return sketch(path, raw)
    return None


def merge_wrl(datas):
    """Склеить несколько VRML (компоненты сборки) в одну сетку со смещением индексов."""
    verts, faces, lines = [], [], []
    for d in datas:
        off = len(verts)
        verts.extend(d["verts"])
        faces.extend(tuple(i + off for i in f) for f in d.get("faces") or [])
        lines.extend(tuple(i + off for i in ln) for ln in d.get("lines") or [])
    return {"verts": verts, "faces": faces, "lines": lines, "source": "creo_vrml"}


def build_via_creo(path):
    """Точный путь: ASCII-копия в %TEMP% на D:, `creo_export.bat vrml`, парсинг VRML. Z: не трогает."""
    if not os.path.isfile(CREO_EXPORT_BAT):
        return None
    base = temp_base()
    out = os.path.join(base, "kilo", "mesh_creo")
    os.makedirs(out, exist_ok=True)
    # V251-fix: имя для Creo — без суффикса версии (.asm.1 -> .asm), тип модели сохраняется
    stem = re.sub(r"\.\d+$", "", os.path.basename(path))
    cp = os.path.join(out, stem)
    try:
        shutil.copy2(path, cp)
    except OSError:
        return None
    try:
        r = subprocess.run([CREO_EXPORT_BAT, "vrml", cp, out], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=180,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    files = [os.path.join(out, f) for f in os.listdir(out) if f.lower().endswith(".wrl")]
    if not files:
        return None
    datas = []
    for fp in sorted(files):
        with open(fp, "r", encoding="utf-8", errors="replace") as f:
            d = parse_wrl(f.read())
        if d and d["verts"]:
            datas.append(d)
    if not datas:
        return None
    data = datas[0] if len(datas) == 1 else merge_wrl(datas)
    if data:
        data["source"] = "creo_vrml"
    return data


# ═════════════════════════════════────────────────────────────────────────────
# Хранение в `mesh_blobs` + свежесть mtime/sha256
# ═════════════════════════════════────────────────────────────────────────────

def fetch_row(con, model):
    return con.execute("SELECT * FROM %s WHERE model=? ORDER BY ts DESC LIMIT 1" % TABLE,
                       (_canon_model(model),)).fetchone()


def is_fresh(con, path, row=None, src=None):
    """Свежа ли ячейка по ИСТОЧНИКУ сборки (sidecar или сам файл): mtime совпал;
    иначе сверяем sha256 с записанным src_sha."""
    row = row or con.execute("SELECT * FROM %s WHERE path=?" % TABLE, (path,)).fetchone()
    if not row:
        return False, None
    src = src or path
    try:
        st = os.stat(src)
    except OSError:
        return False, row
    if row["src_sha"] and sha256_file(src) == row["src_sha"]:
        con.execute("UPDATE %s SET src_mtime=? WHERE id=?" % TABLE, (st.st_mtime, row["id"]))
        con.commit()
        return True, row
    if not row["src_sha"] and abs(float(row["src_mtime"] or 0) - st.st_mtime) < 1.0:
        return True, row                 # хэша нет — доверяем часам
    return False, row


def store(con, path, model, mesh, src_sha=None, src_mtime=None, commit=True):
    """Записать/обновить ячейку с приоритетом источника (creo_vrml не перетирается наброском)."""
    old = con.execute("SELECT * FROM %s WHERE path=?" % TABLE, (path,)).fetchone()
    if old and PRIORITY.get(old["source"], 0) > PRIORITY.get(mesh["source"], 0):
        return old
    blob = C.encode(mesh["verts"], mesh.get("faces"), mesh.get("lines"))
    try:
        st = os.stat(path)
    except OSError:
        st = None
    row = (path, _canon_model(model), blob, mesh["source"], len(mesh["verts"]),
           len(mesh.get("faces") or []), len(mesh.get("lines") or []), len(blob),
           src_sha or (sha256_file(path) if st else ""),
           src_mtime if src_mtime is not None else (st.st_mtime if st else 0),
           time.strftime("%Y-%m-%dT%H:%M:%S"))
    con.execute("INSERT OR REPLACE INTO %s (path,model,blob,source,n_verts,n_faces,"
                "n_lines,size,src_sha,src_mtime,ts) VALUES (?,?,?,?,?,?,?,?,?,?,?)" % TABLE, row)
    if commit:
        con.commit()
    return con.execute("SELECT * FROM %s WHERE path=?" % TABLE, (path,)).fetchone()


def store_scan_mesh(con, path, model=None, commit=True):
    """Точка сканера (V247): свежесть → иначе автономная сборка; возврат (row, fresh)."""
    if not re.search(r"\.(prt|asm)\.\d+$", path, re.IGNORECASE):
        return None, False
    model = _canon_model(model or os.path.splitext(os.path.basename(path))[0])
    src = find_sidecar(path) or path
    fresh, row = is_fresh(con, path, src=src)
    if fresh:
        return row, True
    mesh = build(path)
    if not mesh:
        return None, False
    st = os.stat(src)
    return store(con, path, model, mesh, sha256_file(src), st.st_mtime, commit=commit), False
