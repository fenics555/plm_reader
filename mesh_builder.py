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
import math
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
    """Единственное временное место — строго `D:\\AI\\tmp` (слово владельца 17.12.2026)."""
    return r"D:\AI\tmp"


def find_sidecar(path):
    stem = os.path.splitext(path)[0]
    for ext in SIDE_EXT:
        p = stem + ext
        if os.path.isfile(p):
            return p
    return None


_NUM = r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
_IDENT3 = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)


def _nums(text):
    return [float(x) for x in re.findall(_NUM, text)]


def _group(text, name, open_ch="[", close_ch="]"):
    """Содержимое списка/блока `name [ ... ]` с парным закрытием (вложенные скобки)."""
    m = re.search(r"\b%s\s*%s" % (re.escape(name), re.escape(open_ch)), text)
    if not m:
        return ""
    i, depth, j = m.end(), 1, m.end()
    while j < len(text) and depth:
        if text[j] == open_ch:
            depth += 1
        elif text[j] == close_ch:
            depth -= 1
        j += 1
    return text[i:j - 1]


def _strip_comments(text):
    """V253: снять VRML-комментарии `#...` до конца строки (вне кавычек)."""
    out, i, n = [], 0, len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            j = text.find('"', i + 1)
            if j < 0:
                out.append(text[i:])
                break
            out.append(text[i:j + 1])
            i = j + 1
        elif ch == "#":
            j = text.find("\n", i)
            if j < 0:
                break
            i = j
        else:
            out.append(ch)
            i += 1
    return "".join(out)


DEFAULT_RGB = (122, 138, 153)   # дефолтный сталь: (0.48, 0.54, 0.60)


def _rgb(vals):
    return tuple(max(0, min(255, int(round(v * 255.0)))) for v in vals[:3])


def _material_rgb(content, defs):
    """S3D2-цвет грани: `Material { diffuseColor R G B }`, DEF/USE Color."""
    m = re.search(r"\bdiffuseColor\s*(?:DEF\s+(\S+)\s+Color\s*\{([^}]*)\}|USE\s+(\S+)|((?:\s+" +
                  _NUM + r"){3}))", content)
    if not m:
        return DEFAULT_RGB
    if m.group(2):
        return _rgb(_nums(m.group(2)))
    if m.group(3):
        ref = defs.get(m.group(3))
        return _rgb(_nums(ref[1])) if ref and ref[0] == "Color" else DEFAULT_RGB
    return _rgb(_nums(m.group(4)))


def _resolve_color(target, defs):
    ref = defs.get(target)
    if not ref:
        return DEFAULT_RGB
    if ref[0] == "Material":
        return _material_rgb(ref[1], defs)
    if ref[0] == "Appearance":
        for d2, n2, c2 in _vrml_nodes(_strip_comments(ref[1])):
            if n2 == "Material":
                return _material_rgb(c2, defs)
    return DEFAULT_RGB


def _ifs_color(content, defs, fallback):
    """Материал конкретного IFS: inline DEF или USE (или colorIndex-наследник поля material)."""
    m = re.search(r"\bmaterial\s+(?:DEF\s+(\S+)\s+)?(?:Material\s*\{([^}]*)\}|USE\s+(\S+))", content)
    if m and (m.group(2) or m.group(3)):
        return _rgb(_nums(m.group(2))) if m.group(2) else _resolve_color(m.group(3), defs)
    m = re.search(r"\bappearance\s+(?:DEF\s+(\S+)\s+)?(?:Appearance\s*\{([^}]*)\}|USE\s+(\S+))", content)
    if m and (m.group(2) or m.group(3)):
        if m.group(2):
            for d2, n2, c2 in _vrml_nodes(_strip_comments(m.group(2))):
                if n2 == "Material":
                    return _material_rgb(c2, defs)
        else:
            return _resolve_color(m.group(3), defs)
    return fallback


_NODE_RE = re.compile(r"\b(?:DEF\s+(\S+)\s+)?(?:USE\s+(\S+)|([A-Za-z][A-Za-z0-9_]*)\s*\{)")


def _vrml_nodes(text):
    """V253: узлы текущего уровня: (DEF-имя, имя узла, содержимое); ссылка USE -> (None, 'USE', имя)."""
    out, i, n = [], 0, len(text)
    while i < n:
        m = _NODE_RE.search(text, i)
        if not m:
            break
        j = m.end()
        if m.group(2):
            out.append((m.group(1), "USE", m.group(2)))
            i = j
            continue
        depth, k = 1, j
        while k < len(text) and depth:
            if text[k] == "{":
                depth += 1
            elif text[k] == "}":
                depth -= 1
            k += 1
        out.append((m.group(1), m.group(3), text[j:k - 1]))
        i = k
    return out


def _scalar(text, name):
    """SF-поле без скобок (`translation 0 0 -0.0818`) или со скобками."""
    m = re.search(r"\b%s\s*(\[([^\]]*)\]|(?:[-\d.eE+]+(?:\s+[-\d.eE+]+)*)?)" % name, text)
    return _nums(m.group(1) or "") if m else []


def _rot3(vals):
    """SFRotation (axis + angle) -> 3x3 row-major."""
    if len(vals) < 4:
        return _IDENT3
    ax, ay, az, ang = vals[:4]
    n = (ax * ax + ay * ay + az * az) ** 0.5
    if n == 0.0:
        return _IDENT3
    ax, ay, az = ax / n, ay / n, az / n
    c, s, v = math.cos(ang), math.sin(ang), 1.0 - math.cos(ang)
    return (ax * ax * v + c, ax * ay * v - az * s, ax * az * v + ay * s,
            ay * ax * v + az * s, ay * ay * v + c, ay * az * v - ax * s,
            az * ax * v - ay * s, az * ay * v + ax * s, az * az * v + c)


def _mul3(a, b):
    return tuple(sum(a[r * 3 + k] * b[k * 3 + c] for k in range(3))
                 for r in range(3) for c in range(3))


def _apply(m3, tr, p):
    # единицы VRML97 — метры; кодек и плеер работают с bbox как с условными единицами
    return tuple(m3[r * 3] * p[0] + m3[r * 3 + 1] * p[1] + m3[r * 3 + 2] * p[2] + tr[r]
                 for r in range(3))


def _wrl_node(dname, name, content, base_dir, seen, m3, tr, out, coords, defs, guard, col=None,
              nmap=None):
    if col is None:
        col = DEFAULT_RGB
    if name == "USE":
        ref = defs.get(content)
        if not ref or content in guard:
            return col
        if ref[0] in ("Material", "Appearance"):
            col = _resolve_color(content, defs)
        return _wrl_node(content, ref[0], ref[1], base_dir, seen, m3, tr, out, coords, defs,
                         guard | {content}, col, nmap)
    if dname:
        defs[dname] = (name, content)
    if name in ("Material", "Appearance"):
        for d2, n2, c2 in _vrml_nodes(content):
            if d2:
                defs[d2] = (n2, c2)
        return _resolve_color(dname, defs) if dname else _material_rgb(content, defs)
    if name == "Normal":
        arr = _nums(_group(content, "normal"))
        base = len(out.setdefault("normals", []))
        out["normals"].extend(tuple(arr[k:k + 3]) for k in range(0, len(arr) - 2, 3))
        if dname:
            defs[dname] = (name, content)
        if nmap is not None:
            if dname:
                nmap[dname] = base
            if nmap.get(None) is None:
                nmap[None] = base
        return col
    if name == "Coordinate":
        if dname and dname in coords:
            return col                       # DEF уже выдан — USE переиспользует блок
        pts = _nums(_group(content, "point"))
        if len(pts) >= 3:
            start = len(out["verts"])
            for k in range(0, len(pts) - 2, 3):
                out["verts"].append(_apply(m3, tr, pts[k:k + 3]))
            block = (start, len(pts) // 3)
            coords[dname or None] = block
            if coords.get(None) is None:
                coords[None] = block      # глобальный Coordinate файла (на него ссылаются IFS без coord)
        return col
    elif name == "Transform":
        rot = _mul3(m3, _rot3(_scalar(content, "rotation")))
        sc = _scalar(content, "scale") or [1.0]
        if len(sc) == 1:
            sc = [sc[0]] * 3
        sm = tuple(rot[r * 3 + c] * sc[c] for r in range(3) for c in range(3))
        tv = _scalar(content, "translation") or [0.0, 0.0, 0.0]
        nt = tuple(sum(m3[r * 3 + c] * tv[c] for c in range(3)) + tr[r] for r in range(3))
        return _wrl_walk(_group(content, "children") or content, base_dir, seen, sm, nt, out,
                         coords, defs, guard, col, nmap)
    elif name in ("Group", "Switch", "Collision", "Anchor", "Billboard"):
        return _wrl_walk(_group(content, "children") or content, base_dir, seen, m3, tr, out,
                         coords, defs, guard, col, nmap)
    elif name == "Inline":
        for u in re.findall(r'"([^"]+)"', _group(content, "url") or content):
            fp = os.path.join(base_dir, u) if base_dir else None
            if not fp or not os.path.isfile(fp) or fp in seen:
                continue
            # один и тот же .wrl может быть инстансирован несколько раз (разные Transform):
            # seen — цепочка рекурсии (защита от цикла), а не глобальное «уже прочитано»
            with open(fp, "r", encoding="utf-8", errors="replace") as f:
                col = _wrl_walk(f.read(), base_dir, seen | {fp}, m3, tr, out, dict(coords),
                                dict(defs), guard, col, dict(nmap or {}))
        return col
    elif name in ("IndexedFaceSet", "IndexedLineSet"):
        ci = [int(float(x)) for x in _nums(_group(content, "coordIndex"))]
        if not ci:
            return col
        col = _ifs_color(content, defs, col)
        # Coordinate может быть вложена в первый IFS (`coordinate DEF FaceC Coordinate { point [...] }`)
        cnode = re.search(r"(?:DEF\s+(\S+)\s+)?Coordinate\s*\{([^}]*)\}", content)
        key, pts = (cnode.group(1), _nums(cnode.group(2))) if cnode else (None, [])
        if key is None:
            ref = re.search(r"\bcoord\s+(?:DEF\s+(\S+)|USE\s+(\S+)|(\S+))", content)
            key = next((g for g in ref.groups() if g), None) if ref else None
        block = coords.get(key) or coords.get(None)
        if block is None:
            pts = pts or _nums(_group(content, "point"))
            if len(pts) < 3:
                return col
            block = (len(out["verts"]), len(pts) // 3)
            for k in range(0, len(pts) - 2, 3):
                out["verts"].append(_apply(m3, tr, pts[k:k + 3]))
            coords[key or None] = block
            if coords.get(None) is None:
                coords[None] = block
        start, count = block
        nim = re.search(r"\bnormalIndex\s*\[([^\]]*)\]", content)
        ntoks = [int(float(x)) for x in _nums(nim.group(1))] if nim else []
        nbase = None
        if ntoks:
            m2 = re.search(r"\bNormal\s*\{([^}]*)\}", content)
            if m2:
                arr = _nums(_group(m2.group(1), "normal"))
                nbase = len(out.setdefault("normals", []))
                out["normals"].extend(tuple(arr[k:k + 3]) for k in range(0, len(arr) - 2, 3))
            elif nmap is not None:
                nbase = nmap.get(None, 0)
        groups, g, ngroups, ng = [], [], [], []
        for k, tok in enumerate(ci):
            if tok == -1:                      # -1 — разделитель групп (не индекс)
                if g:
                    groups.append(g)
                    ngroups.append(ng)
                g, ng = [], []
            elif 0 <= tok < count:
                g.append(tok)
                ng.append(ntoks[k] if ntoks else None)
        if g:
            groups.append(g)
            ngroups.append(ng)
        if name == "IndexedLineSet":
            for g in groups:
                if len(g) > 1:
                    out["lines"].append(tuple(start + i for i in g))
        else:
            colors = out.setdefault("colors", [])
            gmap = out.setdefault("groups", [])
            fni = out.setdefault("fni", [])
            gcount = out.setdefault("_gcount", 0)
            for gi, g in enumerate(groups):
                vni = ({start + pos: nbase + ngroups[gi][k] for k, pos in enumerate(g)}
                       if nbase is not None else {})
                for k in range(2, len(g)):
                    out["faces"].append((start + g[0], start + g[k - 1], start + g[k]))
                    colors.append(col)
                    gmap.append(gcount)
                    fni.append(vni)
                if len(g) >= 3:
                    gcount += 1
            out["_gcount"] = gcount
        return col
    else:
        return _wrl_walk(content, base_dir, seen, m3, tr, out, coords, defs, guard, col, nmap)


def _wrl_walk(text, base_dir, seen, m3, tr, out, coords, defs, guard=frozenset(), col=None,
              nmap=None):
    if col is None:
        col = DEFAULT_RGB
    text = _strip_comments(text)
    for dname, name, content in _vrml_nodes(text):
        # field `appearance/material` действует на последующие sibling-узлы того же уровня
        col = _wrl_node(dname, name, content, base_dir, seen, m3, tr, out, coords, defs, guard,
                        col, nmap)
    return col


def _face_normal(verts, f):
    a, b, c = verts[f[0]], verts[f[1]], verts[f[2]]
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    L = math.sqrt(nx * nx + ny * ny + nz * nz)
    return (0.0, 0.0, 0.0) if L == 0 else (nx / L, ny / L, nz / L)


def _smooth_groups(out, threshold=25.0):
    """V254 (раунды 12–13): seam = совпадающие normalIndex в общих вершинах (убрать);
    без ni — geometric fallback dihedral <= threshold. Границы групп -> lines."""
    faces = out.get("faces") or []
    if not faces:
        return
    fni = out.get("fni") or [{} for _ in faces]
    parent = list(range(len(faces)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    adj = {}
    for fi, f in enumerate(faces):
        for k in range(3):
            a, b = f[k], f[(k + 1) % 3]
            key = (a, b) if a < b else (b, a)
            adj.setdefault(key, []).append(fi)
    for key, fl in adj.items():
        for fi in fl[1:]:
            f0 = fl[0]
            seam = None
            for v in key:
                va, vb = fni[f0].get(v), fni[fi].get(v)
                if va is not None and vb is not None:
                    if va == vb:
                        seam = True
                        break
                    seam = False
            if seam is None:
                na, nb = _face_normal(out["verts"], faces[f0]), _face_normal(out["verts"], faces[fi])
                d = max(-1.0, min(1.0, sum(na[r] * nb[r] for r in range(3))))
                seam = math.degrees(math.acos(d)) <= threshold
            if seam:
                parent[find(f0)] = find(fi)
    roots = {}
    for fi in range(len(faces)):
        roots.setdefault(find(fi), len(roots))
        out["groups"][fi] = roots[find(fi)]
    lines = list(out.get("lines") or [])
    for key, fl in adj.items():
        if len(fl) == 1 or len({out["groups"][fi] for fi in fl}) > 1:
            lines.append((key[0], key[1]))
    out["lines"] = lines


def parse_wrl(text, base_dir=None, seen=None, defs=None):
    """VRML97: point[...] -> вершины; coordIndex[...] (-1 группы) -> грани (fan-triangulation).

    V252-fix (склейка сборки): читаются `Transform` (translation/rotation/scale) — в т.ч.
    вложенные, и `Inline { url "..." }` (файлы деталей рядом с главным `.wrl`); трансформации
    применяются к вершинам, индексы каждой детали смещаются на `vert_offset = len(all_verts)`.
    V253: комментарийный лексер, DEF/USE (defs + кэш Coordinate), Group/Switch/Collision/Anchor.
    """
    out = {"verts": [], "faces": [], "lines": [], "colors": [], "groups": [],
           "normals": [], "fni": [], "source": "sidecar"}
    _wrl_walk(text, base_dir, seen or set(), _IDENT3, (0.0, 0.0, 0.0), out, {}, defs or {},
              frozenset(), None, {})
    _smooth_groups(out)
    return out if out["verts"] else None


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
    """Склеить несколько VRML (компоненты сборки) в одну сетку со смещением индексов.

    V252-fix: `vert_offset = len(all_verts)` — индексы каждой следующей детали смещаются на
    уже накопленное число вершин; индексы, выходящие за свою деталь (битые), отбрасываются.
    """
    verts, faces, lines, colors = [], [], [], []
    for d in datas:
        off = len(verts)
        n = len(d["verts"])
        dc = d.get("colors") or []
        for k, f in enumerate(d.get("faces") or []):
            if all(0 <= i < n for i in f):
                faces.append(tuple(i + off for i in f))
                colors.append(dc[k] if k < len(dc) else DEFAULT_RGB)
        for ln in d.get("lines") or []:
            if all(0 <= i < n for i in ln):
                lines.append(tuple(i + off for i in ln))
    return {"verts": verts, "faces": faces, "lines": lines, "colors": colors,
            "source": "creo_vrml"}


def build_via_creo(path):
    """Точный путь: ASCII-копия в %TEMP% на D:, `creo_export.bat vrml`, парсинг VRML. Z: не трогает."""
    if not os.path.isfile(CREO_EXPORT_BAT):
        return None
    base = temp_base()
    out = base
    # V253: очистка temp-папки от .wrl прошлых запусков — sorted(files) не должен цеплять чужие файлы
    for old in os.listdir(out):
        if old.lower().endswith(".wrl"):
            try:
                os.remove(os.path.join(out, old))
            except OSError:
                pass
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
    texts = {}
    main = None
    for fp in sorted(files):
        with open(fp, "r", encoding="utf-8", errors="replace") as f:
            texts[fp] = f.read()
        if main is None and re.search(r"\bInline\s*\{", texts[fp]):
            main = fp
            if os.path.basename(fp).lower().startswith(stem.lower().split(".")[0]) and "asm" in os.path.basename(fp).lower():
                break    # V253: главный .wrl сборки (stem_asm) приоритетен
    if main:
        # сборка: главный .wrl с Transform + Inline url -> файлы деталей в той же папке
        data = parse_wrl(texts[main], base_dir=out)
    else:
        datas = [d for d in (parse_wrl(t) for t in texts.values()) if d and d["verts"]]
        if not datas:
            return None
        data = datas[0] if len(datas) == 1 else merge_wrl(datas)
    if not data:
        for fp in files:                   # слово владельца 17.12.2026: .wrl в память -> сразу гасим
            try:
                os.remove(fp)
            except OSError:
                pass
        return None
    for fp in files:
        try:
            os.remove(fp)
        except OSError:
            pass
    try:
        os.remove(cp)                      # временная копия модели в tmp — за собой убрать
    except OSError:
        pass
    data["source"] = "creo_vrml"
    return data


def _axis_from_matrix(m, ang):
    """Ось вращения: обычно — антисимметричная часть; для 180° она нулевая → из диагонали
    (знак оси не важен: R = 2aaᵀ − I инвариантен к a → −a)."""
    vx, vy, vz = m[7] - m[5], m[2] - m[6], m[3] - m[1]
    n = math.sqrt(vx * vx + vy * vy + vz * vz)
    if n > 1e-12:
        return [vx / n, vy / n, vz / n]
    d = [(m[0] + 1.0) / 2.0, (m[4] + 1.0) / 2.0, (m[8] + 1.0) / 2.0]
    k = max(range(3), key=lambda q: d[q])
    if d[k] < 1e-12:
        return [0.0, 0.0, 1.0]
    ak = math.sqrt(d[k])
    other = [q for q in range(3) if q != k]
    a = [0.0, 0.0, 0.0]
    a[k] = ak
    a[other[0]] = (m[k * 3 + other[0]] + m[other[0] * 3 + k]) / (4.0 * ak)
    a[other[1]] = (m[k * 3 + other[1]] + m[other[1] * 3 + k]) / (4.0 * ak)
    nn = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    return [x / nn for x in a] if nn > 1e-12 else [0.0, 0.0, 1.0]


def _tf7_matrix(m12, scale=1.0):
    """tf7 (перевод + ось/угол) из 12 чисел pfc-дампа: матрица 3x3 row-major + origin.
    pfc отдаёт координаты в мм, VRML/mesh — в метрах: scale = 1/1000."""
    t = [x * scale for x in m12[9:12]]
    m = list(m12[:9])
    c = max(-1.0, min(1.0, (m[0] + m[4] + m[8] - 1.0) / 2.0))
    ang = math.acos(c)
    if ang < 1e-12:
        return [t[0], t[1], t[2], 0.0, 0.0, 1.0, 0.0]
    ax = _axis_from_matrix(m, ang)
    return [t[0], t[1], t[2], ax[0], ax[1], ax[2], ang]


def _tf7_delta(base, state):
    """Дельта мирового преобразования в семантике viewers: v' = R_d·v + T_d.

    R_d = R_state·R_baseᵀ (по той же матрице), T_d = O_state − R_d·O_base.
    Раньше T_d считался как O_state − O_base, что верно только при R_d = I:
    при повороте терялся член R_d·O_base и деталь уезжала вбок от своей оси.
    С этим переводом при t = 1 вершина попадает ровно в мировую позицию состояния
    (M_exp·inv(M_base)), без накопления погрешности дельт.
    """
    rs = _rot3([float(x) for x in state[3:7]])
    rb = _rot3([float(x) for x in base[3:7]])
    rbt = (rb[0], rb[3], rb[6], rb[1], rb[4], rb[7], rb[2], rb[5], rb[8])
    m = _mul3(rs, rbt)
    ob = [float(x) for x in base[:3]]
    tr = [float(state[i]) - sum(m[i * 3 + k] * ob[k] for k in range(3)) for i in range(3)]
    c = max(-1.0, min(1.0, (m[0] + m[4] + m[8] - 1.0) / 2.0))
    ang = math.acos(c)
    if ang < 1e-12:
        return [tr[0], tr[1], tr[2], 0.0, 0.0, 1.0, 0.0]
    ax = _axis_from_matrix(m, ang)
    return [tr[0], tr[1], tr[2], ax[0], ax[1], ax[2], ang]


def _jlink_tf7(rec, mm_scale):
    if not rec or "tf1" not in rec:
        return None
    return _tf7_matrix(rec["tf1"], mm_scale)


def parse_inst_dump(text):
    """Строки `CreoExport inst`: {state: {member_id: {"file","path","tf1"}} }."""
    res = {}
    state = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("#STATE "):
            state = s.split(" ", 1)[1].split(" exploded")[0].strip()
            res[state] = {}
        elif s.startswith("#INST ") and state is not None:
            parts = s.split(" ", 4)
            if len(parts) < 5:
                continue
            res[state][parts[1]] = {"file": parts[3], "path": parts[4]}
        elif s.startswith("TF1 ") and state is not None:
            keys = list(res[state])
            if keys:
                vals = [float(x) for x in s.split()[1:]]
                if len(vals) == 12:
                    res[state][keys[-1]]["tf1"] = vals
    return res


def _vrml_tf7(body):
    seg_m = re.search(r"\bTransform\s*\{([^}]*)\}", body)
    if not seg_m:
        return None
    seg = seg_m.group(1)
    tr = re.search(r"\btranslation\s+([-0-9.eE+]+)\s+([-0-9.eE+]+)\s+([-0-9.eE+]+)", seg)
    rot = re.search(r"\brotation\s+([-0-9.eE+]+)\s+([-0-9.eE+]+)\s+([-0-9.eE+]+)\s+([-0-9.eE+]+)", seg)
    if not tr:
        return None
    ax = [float(x) for x in rot.groups()] if rot else [0.0, 0.0, 1.0, 0.0]
    return [float(x) for x in tr.groups()] + ax


def member_blocks(main_text):
    """Порядок DEF-блоков сборки = порядок обхода `_wrl_walk`: (member_id, url, def_name, tf7)."""
    out = []
    for m in re.finditer(r"\bDEF\s+(\S+)\s+Group\s*\{", main_text):
        i, depth, j = m.end(), 1, m.end()
        while j < len(main_text) and depth:
            if main_text[j] == "{":
                depth += 1
            elif main_text[j] == "}":
                depth -= 1
            j += 1
        body = main_text[i:j - 1]
        mid = re.search(r"\bmember_id\s+(\d+)", body)
        url = re.search(r"\bInline\s*\{\s*url\s*\[?\s*\"?([^\"\]\s]+)", body)
        if m.group(1).startswith("Member_") and mid and url:
            out.append((mid.group(1), url.group(1), m.group(1), _vrml_tf7(body)))
    return out


def build_from_live(vrml_dir, dump_text, mm_scale=1.0 / 1000.0):
    """S3D4-сборка: геометрия+цвета из VRML, tf7 из VRML-TRANSFORM; для states
    используются VRML state main (.wrl), если он есть; иначе J-Link-дамп pfc."""
    main = None
    for f in sorted(os.listdir(vrml_dir)):
        if f.lower().endswith(".wrl") and "asm" in f.lower():
            main = os.path.join(vrml_dir, f)
            break
    if not main:
        return None
    text = open(main, encoding="utf-8", errors="replace").read()
    mesh = parse_wrl(text, base_dir=vrml_dir)
    if not mesh or not mesh["verts"]:
        return None
    blocks = member_blocks(text)
    if not blocks:
        return None
    D = parse_inst_dump(dump_text)
    base = D.get("base") or {}
    parent = os.path.dirname(vrml_dir.rstrip(os.sep))
    instances = []
    for mid, url, _defname, tf7 in blocks:
        # tf инстанса = ровно тот VRML-Transform, которым geometry была запечена (тот же кадр);
        # J-Link-origin — это кад component-фичи, он НЕ совпадает с VRML-кадром по ориентации,
        # поэтому подмешивать его к запеченной геометрии нельзя.
        base_tf = tf7 if tf7 else [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]
        instances.append({"name": url, "tf": base_tf, "member_id": int(mid)})
    counts = {}
    face_inst = []
    for i, (mid, url, _d, _tf7) in enumerate(blocks):
        if url not in counts:
            p = os.path.join(vrml_dir, url)
            counts[url] = len((parse_wrl(open(p, encoding="utf-8", errors="replace").read()) or {}).get("faces") or [])
        face_inst.extend([i] * counts[url])
    if len(face_inst) != len(mesh.get("faces") or []):
        face_inst = None
    states = []
    for stname, d in D.items():
        if stname == "base":
            continue
        state_tf = {}
        via = "jlink ComponentPath.GetTransform(true)"
        state_dir = os.path.join(parent, stname)
        state_main = None
        if os.path.isdir(state_dir):
            for f in sorted(os.listdir(state_dir)):
                if f.lower().endswith(".wrl") and "asm" in f.lower():
                    state_main = os.path.join(state_dir, f)
                    break
        if state_main:
            via = "vrml state main .wrl"
            for mid, url, _d, tf7 in member_blocks(open(state_main, encoding="utf-8", errors="replace").read()):
                if tf7:
                    state_tf[int(mid)] = tf7
        entries = []
        for i, (mid, url, _d, base_tf7) in enumerate(blocks):
            if not base_tf7:
                continue            # геометрия запечена по VRML-родителю — своей дельты у блока нет
            st_tf = state_tf.get(int(mid))
            if st_tf is None:
                continue            # НЕТ ДАННЫХ: состояние для этого блока не выдумывается
            delta = _tf7_delta(base_tf7, st_tf)
            if any(abs(x) > 1e-7 for x in delta[:3]) or abs(delta[6]) > 1e-7:
                entries.append({"inst": i, "tf": delta})
        states.append({"name": stname, "entries": entries, "via": via})
    mesh["source"] = "creo_vrml"
    return {"mesh": mesh, "instances": instances, "states": states, "face_inst": face_inst}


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


def store(con, path, model, mesh, src_sha=None, src_mtime=None, commit=True,
          instances=None, states=None, face_inst=None, write_db=True):
    """Записать/обновить ячейку с приоритетом источника (creo_vrml не перетирается наброском).
    V255: instances/states/face_inst → S3D4; write_db=False — blob считается без обращения к `mesh_blobs`."""
    blob = C.encode(mesh["verts"], mesh.get("faces"), mesh.get("lines"),
                    mesh.get("colors") or None, mesh.get("groups") or None,
                    instances, states, face_inst)
    if not write_db:
        return {"path": path, "model": _canon_model(model), "blob": blob, "size": len(blob),
                "source": mesh["source"], "n_verts": len(mesh["verts"]),
                "n_faces": len(mesh.get("faces") or []), "n_lines": len(mesh.get("lines") or [])}
    old = con.execute("SELECT * FROM %s WHERE path=?" % TABLE, (path,)).fetchone()
    if old and PRIORITY.get(old["source"], 0) > PRIORITY.get(mesh["source"], 0):
        return old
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
