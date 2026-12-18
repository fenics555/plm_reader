# -*- coding: utf-8 -*-
r"""mesh_codec.py — V247: ультра-сжатая ячейка 3D для таблицы `mesh_blobs`.

Формат `.s3d` (магика `S3D1`):
  - заголовок: числа bbox (min по 3 осям, span по 3 осям) — float32;
  - вершины: int16 относительно центра bbox, шаг квантования = span/65535 на ось
    (точность ≤ span/131070 мм — при габарите < 1310 мм это < 0.01 мм);
  - грани и полилинии: индексы unsigned LEB128;
  - всёpayload — zlib level 9 (~4–12 КБ на деталь).
Если span по какой-то оси ≥ 1310 мм — флаг FL32: вершины float32 без квантования
(точность сохраняется, размер растёт — записываем честно, не теряя цифры).

Использование: encode(verts, faces, lines) -> bytes;  decode(blob) -> dict.
Z: не трогает. Инлайн `python -c` не использует.
"""
import struct
import zlib

MAGIC = b"S3D1"
MAGIC2 = b"S3D2"   # цветной заголовок: RGB 3 байта на грань внутри zlib-потока
MAGIC3 = b"S3D3"   # V254: группы — varint n_groups в заголовке + varint groupIndex на грань в payload
FLAG_Q16 = 1   # int16 bbox-квантование
FLAG_F32 = 2   # float32 (габарит > порога точности)
ACC_LIMIT_MM = 1310.0

Q = struct.Struct("<h").pack
F3 = struct.Struct("<3f").pack
F6 = struct.Struct("<6f").pack


def accuracy_mm(span):
    """Худшая полушаговая ошибка квантования (мм) при данном span по оси."""
    if span <= 0.0:
        return 0.0
    return span / 131070.0


def _varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _varlen(data, i):
    val, shift = 0, 0
    while True:
        b = data[i]
        i += 1
        val |= (b & 0x7F) << shift
        if not b & 0x80:
            return val, i
        shift += 7
        if shift > 49:
            raise ValueError("varint повреждён")


def _bbox(verts):
    mins = [min(v[a] for v in verts) for a in range(3)]
    maxs = [max(v[a] for v in verts) for a in range(3)]
    return mins, maxs


def encode(verts, faces=None, lines=None, colors=None, groups=None):
    """Сжать сетку (verts=[(x,y,z)], faces=[(i,j,k)], lines=[[i,...]]) в байты .s3d.

    colors=[(r,g,b)] — по одному RGB на грань: магия S3D2 (3 байта/грань в payload).
    groups=[g] — groupIndex на грань: магия S3D3 (varint n_groups в заголовке после
    n_colors, varint groupIndex на грань в конце payload). Без groups — S3D1/S3D2."""
    if not verts:
        raise ValueError("пустая сетка")
    faces = faces or []
    lines = lines or []
    colors = colors or []
    groups = groups or []
    mins, maxs = _bbox(verts)
    span = [maxs[a] - mins[a] for a in range(3)]
    use_f32 = any(accuracy_mm(s) >= 0.01 for s in span)
    flag = FLAG_F32 if use_f32 else FLAG_Q16

    head = bytearray(MAGIC3 if groups else (MAGIC2 if colors else MAGIC))
    head.append(flag)
    head += F6(*mins, *span)
    head += _varint(len(verts)) + _varint(len(faces)) + _varint(len(lines))
    if groups:
        head += _varint(len(colors)) + _varint(len(set(groups)))
    elif colors:
        head += _varint(len(colors))

    body = bytearray()
    if use_f32:
        for v in verts:
            body += struct.pack("<3f", *v)
    else:
        center = [mins[a] + span[a] / 2.0 for a in range(3)]
        step = [s / 65535.0 for s in span]
        for v in verts:
            for a in range(3):
                q = 0 if step[a] == 0 else int(round((v[a] - center[a]) / step[a]))
                q = max(-32768, min(32767, q))
                body += Q(q)
    for f in faces:
        for i in f:
            body += _varint(i)
    for ln in lines:
        body += _varint(len(ln))
        for i in ln:
            body += _varint(i)
    for c in colors:
        body += bytes((max(0, min(255, int(c[0]))), max(0, min(255, int(c[1]))),
                       max(0, min(255, int(c[2])))))
    for g in groups:
        body += _varint(g)

    return bytes(head) + zlib.compress(bytes(body), 9)


def decode(blob):
    """Разобрать .s3d в dict: bbox, verts, faces, lines, colors, flag, size.

    Читает S3D1 (без цветов) и S3D2 (RGB на грань) — полная обратная совместимость."""
    if not blob or blob[:4] not in (MAGIC, MAGIC2, MAGIC3):
        raise ValueError("не .s3d: нет магии S3D1/S3D2/S3D3")
    colored = blob[:4] in (MAGIC2, MAGIC3)
    has_groups = blob[:4] == MAGIC3
    flag = blob[4]
    if flag not in (FLAG_Q16, FLAG_F32):
        raise ValueError("неизвестный флаг кодека: %d" % flag)
    head = blob[5:]
    hs = struct.unpack("<6f", head[:24])
    mins, span = hs[:3], hs[3:]
    n_verts, i = _varlen(head, 24)
    n_faces, i = _varlen(head, i)
    n_lines, i = _varlen(head, i)
    n_colors = 0
    if colored:
        n_colors, i = _varlen(head, i)
    n_groups = 0
    if has_groups:
        n_groups, i = _varlen(head, i)
    body = zlib.decompress(head[i:])

    verts = []
    if flag == FLAG_F32:
        for k in range(n_verts):
            verts.append(struct.unpack("<3f", body[k * 12:k * 12 + 12]))
    else:
        center = [mins[a] + span[a] / 2.0 for a in range(3)]
        step = [s / 65535.0 for s in span]
        for k in range(n_verts):
            base = k * 6
            v = []
            for a in range(3):
                q = struct.unpack("<h", body[base + a * 2:base + a * 2 + 2])[0]
                v.append(center[a] + q * step[a])
            verts.append(tuple(v))

    p = n_verts * (12 if flag == FLAG_F32 else 6)
    faces = []
    for _ in range(n_faces):
        f = []
        for _ in range(3):
            idx, p = _varlen(body, p)
            f.append(idx)
        faces.append(tuple(f))
    lines = []
    for _ in range(n_lines):
        ln_len, p = _varlen(body, p)
        ln = []
        for _ in range(ln_len):
            idx, p = _varlen(body, p)
            ln.append(idx)
        lines.append(tuple(ln))

    colors = []
    for _ in range(n_colors):
        colors.append(tuple(body[p:p + 3]))
        p += 3

    groups = []
    if has_groups:
        for _ in range(n_faces):
            g, p = _varlen(body, p)
            groups.append(g)

    return {"flag": flag,
            "bbox": (tuple(mins), tuple(mins[a] + span[a] for a in range(3))),
            "n_verts": n_verts, "n_faces": n_faces, "n_lines": n_lines,
            "n_groups": n_groups,
            "verts": verts, "faces": faces, "lines": lines, "colors": colors,
            "groups": groups, "size": len(blob)}
