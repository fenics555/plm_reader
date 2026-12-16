# -*- coding: utf-8 -*-
r"""creo_read  ЕДИНЫЙ САМОДОСТАТОЧНЫЙ ЧИТАТЕЛЬ ФАЙЛОВ CREO В ЛОБ (V181)."""
import datetime
import os
import re
import struct
from collections import Counter

TAIL = re.compile(rb"\xf7(.)\xe3([0-9]{1,7})\x00\x00(.{0,220}?)\x00((?:Creo )?[0-9][0-9.]*)\x00", re.S)
STAMP = re.compile(rb"\xf7\x14([\x20-\x7e\xc0-\xff]{1,24}?)\x00\xe2(.)(.)(.)(.)(.)(.)", re.S)
# 23.11.2026: ВТОРАЯ раскладка штампа истории (была утеряна в V181 вместе с passport).
# Без неё user_time() находит 0 штампов -> author/revdate паспорта пустые.
STAMP2 = re.compile(rb"\xe1\xf6\xe1([\x20-\x7e\xc0-\xff]{1,24}?)\x00\xe2(.)(.)(.)(.)(.)(.)", re.S)
NAME_B = re.compile(rb"[\x00-\x1f\x80-\xff]([A-Za-z0-9][A-Za-z0-9_\-\.]{3,47}\.(?:PRT|ASM))", re.IGNORECASE)

def clean_creo_font(s: str) -> str:
    if not s:
        return ""
    return s.replace("\x01n\x02", "Ø").replace("\x01$", "").replace("\x01", "").replace("\x02", "")

def smart_decode(data: bytes) -> str:
    if not data:
        return ""
    clean = data.strip(b"\x00\x13\x19\x1b\x1e\xe3\xe0\xe1\xe2\xf6\xf7\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a\x0b\x0c\x0d\x1c")
    if not clean:
        return ""
    try:
        s = clean.decode("utf-8")
    except UnicodeDecodeError:
        s = clean.decode("cp1251", errors="replace")
    return clean_creo_font(s).strip()

def smart_decode_strip(data: bytes) -> str:
    return smart_decode(data).strip("\x00")

def stem(name: str) -> str:
    n = (name or "").upper()
    # V195: набор расширений = как в `plm_scanner.path_parts` (было упущено `.XPR` и вспомогательные):
    # из-за этого `engine.do_scan` (s = stem(basename)) писал `params.model`/`links.parent` для `.xpr`
    # С расширением («ER20-A.XPR»), тогда как `snapshots.model` — без него («ER20-A») ⇒ 387 835 «фантомов».
    for ext in (".PRT", ".ASM", ".DRW", ".MFG", ".NEU", ".SEC", ".M_P",
                ".XPR", ".TPH", ".CRC", ".IDX", ".STK", ".DSN", ".MRD", ".PDF", ".FRM", ".LAY",
                ".PRT.", ".ASM."):
        if ext in n:
            n = n.split(ext).pop(0)
            break
    return re.sub(r"\.\d+$", "", n)

def canon_model(s) -> str:
    """ЕДИНЫЙ КАНОН ИМЕНИ МОДЕЛИ (V193): stem → отбросить обрывки → UPPER.

    ЗАЧЕМ: замер по базе шары — `snapshots.model` хранился СТРОЧНЫМИ, а `links.child`/`params.model`
    ПРОПИСНЫМИ ⇒ 910 127 строк `params` и 142 774 `links` числились «висячими», хотя это одни и те же
    изделия. Здесь — ОДНА точка правды; все писатели зовут `canon_model`.
    ⚠️ SQLite `upper()` в этой сборке ASCII-only (ICU нет) — регистр поднимает Python, не SQL.
    """
    try:
        t = stem(str(s or "").strip())
    except Exception:
        t = str(s or "").strip()
    t = (t or "").strip().rstrip(".").strip()   # V206: снять хвостовую точку-артефакт («0-2500.»)
    if not t or t.startswith("-"):      # обрывок парсера («-00», «-001-002.PRT»): не имя модели
        return ""
    return t.upper()


def read(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()

def parse_toc(raw: bytes) -> dict:
    fsize = len(raw)
    out = {}
    entry_re = re.compile(
        rb"(?:^|[\r\n\x00])([A-Za-z0-9_:#.-]{2,64})\s+"
        rb"([0-9a-fA-F]{2,8})\s+([0-9a-fA-F]{1,8})\s+([0-9a-fA-F]{1,8})\s+"
        rb"(\d{3,5})\s+(-?\d+)\s+(-?\d+)\s+([0-9a-fA-F]{4})\s+([0-9a-fA-F]{4})"
    )
    # V15.12.2026: строки с доп. полями (напр. "SolidPrimdata 3909 1ac 2a0 1911 a 1 afb7 f9eb")
    # не матчатся основным entry_re (4-е поле hex, 5-6 могут быть hex) -> второй проход.
    alt_re = re.compile(
        rb"(?:^|[\r\n\x00])([A-Za-z0-9_:#.-]{2,64})\s+"
        rb"([0-9a-fA-F]{2,8})\s+([0-9a-fA-F]{1,8})(?=[ \r\n#])"
    )
    for m in re.finditer(rb"#UGC_TOC", raw):
        chunk = raw[m.start():min(fsize, m.start() + 16384)]
        for em in entry_re.finditer(chunk):
            name = em.group(1).decode("ascii", "ignore")
            off = int(em.group(2), 16)
            ln = int(em.group(3), 16)
            if off + ln <= fsize and name != "NEXT_TOC_ENTRY" and name not in out:
                out[name] = (off, max(ln, 1))
        for em in alt_re.finditer(chunk):
            name = em.group(1).decode("ascii", "ignore")
            off = int(em.group(2), 16)
            ln = int(em.group(3), 16)
            if (ln > 0 and off + ln <= fsize and name != "NEXT_TOC_ENTRY"
                    and name not in out and " " not in name):
                out[name] = (off, ln)
    # 16.12.2026 (read_core §25, structural_recon §26): TOC-длины завышены —
    # реальная граница секции = следующий offset. Урезаем, не меняя off.
    order = sorted(out.items(), key=lambda kv: kv[1][0])
    for idx in range(len(order) - 1):
        nm, (off, ln) = order[idx]
        nxt = order[idx + 1][1][0]
        if 0 < nxt - off < ln:
            out[nm] = (off, nxt - off)
    return out

def real(raw: bytes, key: str):
    m = re.search(rb"\xe0\x02" + key.encode("ascii", "ignore") + rb"\x00\xed", raw)
    if not m or m.end() + 8 > len(raw):
        return None
    try:
        val, = struct.unpack(">d", raw[m.end():m.end() + 8])
        return val
    except Exception:
        return None

def read_creo_num(buf: bytes, pos: int):
    if pos >= len(buf):
        return 0, None
    tag = buf[pos]
    if tag in (0x28, 0x9B):
        return 1, 0.0
    # 15.12.2026, known-plaintext PRO_MP_TRF_11..TRF_43 (identity) на g4751/g8922/gost_bolt_vzm:
    # диагональ = 0x0F, вне диагонали = 0x18 -> однобайтовые константы 1.0 / 0.0.
    if tag == 0x0F:
        return 1, 1.0
    # 16.12.2026: 0x10 = -1.0 (подтверждено осью STEP (0,-0.0,-1.0) = байты 18 e4 10)
    if tag == 0x10:
        return 1, -1.0
    if tag == 0x18:
        return 1, 0.0
    if tag == 0xED and pos + 9 <= len(buf):
        try:
            val, = struct.unpack(">d", buf[pos + 1:pos + 9])
            if abs(val) < 1e12:
                return 9, val
        except Exception:
            pass
        return 9, None
    if tag in (0x2F, 0x48) and pos + 3 <= len(buf):
        b1, b2 = buf[pos + 1], buf[pos + 2]
        E = (b1 >> 4) & 0x0F
        F = ((b1 & 0x0F) << 8) | b2
        val = (2.0 ** (E + 1)) * (1.0 + F / 4096.0)
        return 3, (-val if tag == 0x48 else val)
    # 16.12.2026 (формула Google, ДОКАЗАНА на байтах): 8-байтовые теги — замена
    # старшего байта IEEE-754 double: top = 0x3C + (pos_tag - 0x19)//5; negative = pos + 0x19 (+0x80).
    # 0x19 -> top 0x3C (2^-53); 0x1E -> 0x3D; 0x23 -> 0x3E; 0x28 -> 0x3F; 0x2D -> 0x40.
    # Приёмка: 0x2D volume = 6998.9078515768269 (J-Link 6998.9078515768270);
    # 0x19 aa79... = +1.83697e-16; 0x32 = -1.83697e-16 (cos(3*pi/2)).
    if tag in (0x19, 0x1E, 0x23, 0x28, 0x2D, 0x32, 0x37, 0x3C, 0x41, 0x46) and pos + 8 <= len(buf):
        is_neg = tag >= 0x32
        pt = tag - 0x19 if is_neg else tag
        top = 0x3C + (pt - 0x19) // 5
        if is_neg:
            top |= 0x80
        try:
            val, = struct.unpack(">d", bytes([top]) + buf[pos + 1:pos + 8])
        except Exception:
            return 8, None
        return 8, val
    return 1, None

def outline_bbox_mm(raw: bytes):
    m = re.search(rb"outline\x00\xf9\x02\x03(.{48})", raw, re.S)
    if not m:
        return None
    buf = m.group(1)
    pos, nums = 0, []
    while len(nums) < 6 and pos < len(buf):
        st, v = read_creo_num(buf, pos)
        if v is not None:
            nums.append(v)
        pos += st
    if len(nums) == 6:
        xmin, ymin, zmin, xmax, ymax, zmax = nums
        dx, dy, dz = round(abs(xmax - xmin), 2), round(abs(ymax - ymin), 2), round(abs(zmax - zmin), 2)
        if 0 < max(dx, dy, dz) < 1e6:
            return (dx, dy, dz)
    return None
def params(raw: bytes, toc=None) -> dict:
    out = {}
    if toc is None:
        toc = parse_toc(raw)
    chunks = []
    if "LargeText" in toc:
        off, ln = toc["LargeText"]
        chunks.append(raw[off:off + ln])
    if "NeuPrtSld" in toc:
        off, ln = toc["NeuPrtSld"]
        chunks.append(raw[off:off + ln])
    if not chunks:
        chunks.append(raw)
    param_re = re.compile(rb"\xe3([A-Za-z_\x80-\xff][A-Za-z0-9_\-\.\x80-\xff]{1,60})\x00([^\xe3]{1,24}?)\xe3(.)([^\x00]{1,160}?)\x00")
    for ch in chunks:
        for m in param_re.finditer(ch):
            name = smart_decode(m.group(1))
            ptype = m.group(3)
            payload = m.group(4)
            if not name or name in out or "\ufffd" in name:
                continue
            if re.match(r"^Rz\d+$", name, re.I):
                continue
            if name.startswith(("PRO_MP_", "PTC_UNITS", "PTC_FAILURE_", "PTC_FATIGUE_", "PTC_INITIAL_BEND_", "PTC_MATERIAL_SUB_TYPE")):
                continue
            if name.startswith("Rz") and name[2:].isdigit():
                continue
            if ptype == b"3":
                val = smart_decode(payload)
                if val and val != "value(s_val)" and "\ufffd" not in val:
                    out[name] = " ".join(val.split())
            elif ptype == b"2" and len(payload) >= 8:
                try:
                    num, = struct.unpack(">d", payload[:8])
                    if abs(num) < 1e15:
                        out[name] = str(round(num, 6)).rstrip("0").rstrip(".")
                except Exception:
                    pass
    return out

def param(raw: bytes, names_list, default="") -> str:
    if isinstance(names_list, str):
        names_list = [names_list]
    pr = params(raw)
    upper = {k.upper(): v for k, v in pr.items()}
    for nm in names_list or ():
        k = (nm or "").strip()
        if not k:
            continue
        v = pr.get(k) or upper.get(k.upper())
        if v:
            return str(v)
    return default

def compose(raw: bytes, rule: str) -> str:
    if not rule:
        return ""
    pr = params(raw)
    upper = {k.upper(): v for k, v in pr.items()}
    out, i, n = [], 0, len(rule)
    while i < n:
        c = rule[i]
        if c == "{":
            j = rule.find("}", i)
            if j < 0:
                break
            key = rule[i + 1:j].strip()
            val = pr.get(key) or upper.get(key.upper()) or ""
            if val:
                out.append(str(val))
            i = j + 1
        elif c == '"':
            j = rule.find('"', i + 1)
            if j < 0:
                break
            out.append(rule[i + 1:j])
            i = j + 1
        elif c == "+":
            i += 1
        elif c.isspace():
            out.append(" ")
            i += 1
        else:
            j = i
            while j < n and rule[j] not in '{+"':
                j += 1
            out.append(rule[i:j])
            i = j
    return " ".join("".join(out).split())

_SOF = {0xC0, 0xC1, 0xC2, 0xC3}

def jpeg_size(blob: bytes):
    i, n = 2, len(blob)
    while i + 4 < n:
        if blob[i] != 0xFF:
            break
        mk = blob[i + 1]
        if mk in (0xD8, 0xD9) or (0xD0 <= mk <= 0xD7):
            i += 2
            continue
        ln = (blob[i + 2] << 8) | blob[i + 3]
        if mk in _SOF and i + 9 <= n:
            h = (blob[i + 5] << 8) | blob[i + 6]
            w = (blob[i + 7] << 8) | blob[i + 8]
            return w, h
        i += 2 + ln
    return 0, 0

def _find_jpg(raw: bytes):
    out, pos = [], 0
    while True:
        s = raw.find(b"\xff\xd8\xff", pos)
        if s < 0: break
        e = raw.find(b"\xff\xd9", s + 4)
        if e < 0: break
        blob = raw[s:e + 2]
        if 500 <= len(blob) <= 2_000_000:
            w, h = jpeg_size(blob)
            if w >= 32 and h >= 32:
                out.append((blob, "jpg"))
        pos = e + 2
    return out

def _find_bmp(raw: bytes):
    out, pos = [], 0
    while True:
        s = raw.find(b"BM", pos)
        if s < 0 or s + 26 > len(raw): break
        fsize, res1, res2, off = struct.unpack_from("<IHHI", raw, s + 2)
        if res1 == 0 and res2 == 0 and 54 <= off < fsize <= 4_000_000 and s + fsize <= len(raw):
            w, h = struct.unpack_from("<ii", raw, s + 18)
            if 32 <= abs(w) <= 4000 and 32 <= abs(h) <= 4000:
                out.append((raw[s:s + fsize], "bmp"))
                pos = s + fsize
                continue
        pos = s + 2
    return out

def cut_preview(raw: bytes, want="all"):
    if not raw: return []
    res = []
    if want in ("all", "jpg", "pict"): res.extend(_find_jpg(raw))
    if want in ("all", "bmp", "draw"): res.extend(_find_bmp(raw))
    return res

def role(raw: bytes, stems=frozenset(), me=""):
    if b"ASSEM_MFG" in raw[:400]: return "MFG"
    if b"MERGE_BASE_PART" in raw:
        m = re.search(rb"MERGE_BASE_PART.{0,80}?([A-Za-z0-9_\-]{5,40})\x00", raw, re.S)
        base = m.group(1).decode("latin-1") if m else ""
        if base and base.upper() not in ("MM_ASSY", "MM_PART"): return "nasled." + base
    for m in re.finditer(rb"ref_part_tab\x00", raw):
        nm = re.search(rb"name\x00([A-Za-z0-9_\-\.]{4,47})\x00", raw[m.end():m.end() + 200])
        if nm:
            s = stem(nm.group(1).decode("latin-1"))
            if s != me and (not stems or s in stems): return "proizv." + nm.group(1).decode("latin-1")
    return ""

def user_time(raw: bytes):
    out = []
    for rx in (STAMP, STAMP2):    # 23.11.2026: обе раскладки (STAMP2 вернулся вместе с passport)
        for m in rx.finditer(raw):
            s, mi, h, d, mo, y = (b[0] for b in m.groups()[1:])   # 23.11.2026: группы — bytes, нужен int
            try: dt = datetime.datetime(1900 + y, mo + 1, d, h, mi, s)
            except ValueError: continue
            if 1990 <= dt.year <= 2030:
                try: who = m.group(1).decode("utf-8")
                except UnicodeDecodeError: who = m.group(1).decode("cp1251", "replace")
                out.append((m.start(), who, dt))
    return sorted(set(out))

def last_hist(raw: bytes):
    st, last = user_time(raw), None
    for t in TAIL.finditer(raw):
        prev = [s for s in st if s[0] < t.start()]
        if prev:
            last_s = prev.pop()
            last = (t.group(2).decode(), last_s[1], last_s[2].strftime("%d.%m.%y %H:%M"))
        else:
            last = (t.group(2).decode(), "", "")
    return last

def names(raw: bytes):
    c = Counter()
    for m in NAME_B.finditer(raw):
        c[stem(m.group(1).decode("latin-1"))] += 1
    return c


def params_legacy(raw: bytes) -> dict:
    """Параметры по схеме ДО V181 (возвращено 23.11.2026 вместе с passport).

    ЗАЧЕМ: текущий `params()` (схема V181) ищет теги иначе и на эталонном файле не находит
    `PTC_MASTER_MATERIAL` и `НАИМЕНОВАНИЕ` (проверено diag4: 1 ключ против 5 у легаси).
    Скан: секция NeuPrtSld, затем ВЕСЬ файл (часть параметров лежит вне секции).
    """
    out = {}
    off, ln = parse_toc(raw).get("NeuPrtSld", (0, 0))
    tag_re = re.compile(rb"([\x20-\xff]{3,32})\x00(?:\xe2\x33|\x27\x88\x20\xe3\x33)(.{0,80}?)\x00", re.S)
    for src in (raw[off:off + ln], raw):
        for m in tag_re.finditer(src):
            t = re.search(r"[\w]+$", m.group(1).decode("utf-8", "replace"))
            try:
                v = m.group(2).decode("utf-8")
            except UnicodeDecodeError:
                continue
            if t and v and "\x00" not in v:
                out.setdefault(t.group(0), " ".join(v.split()))
    return out


def passport(path, stems=()):
    """Паспорт модели из файла (Creo не нужен).

    ВОЗВРАЩЁН 23.11.2026: функция исчезла в коммите f3fcfb4 (Release V181, 16.11.2026),
    хотя SKILL_creo_raw_reader.md и SUITE.md п.18 продолжали на неё ссылаться.
    Эталон дома (проверено на бэкапе 30.09.2026 и повторно 23.11.2026):
      passport(r'D:\\AI\\PROBA\\models\\00080-03.prt') ->
      size=61414, material=PTC_SYSTEM_MTRL_PROPS, rev=114, author=KAMESH, revdate='05.01.24 10:15'
    Регресс-проверка: tmp\\run_2026-11-23\\selftest_creo.py
    """
    raw = read(path)
    toc = parse_toc(raw)
    pr = params_legacy(raw)                      # схема до V181: материал / наименование / обозначение
    for k, v in params(raw, toc).items():
        pr.setdefault(k, v)                      # схема V181: добирает то, чего нет в легаси
    vol = real(raw, "volume") or real(raw, "mtrl_volume")
    nm = names(raw)
    refs = {c: nm[c] for c in nm if c != stem(os.path.basename(path)) and c in stems and len(c) >= 5}
    h = last_hist(raw) or ("", "", "")
    return {"path": path, "size": len(raw), "mtime": os.path.getmtime(path),
            "volume": vol or 0.0, "material": pr.get("PTC_MASTER_MATERIAL") or "",
            "name": pr.get("\u041d\u0410\u0418\u041c\u0415\u041d\u041e\u0412\u0410\u041d\u0418\u0415") or "",
            "designation": pr.get("\u041e\u0411\u041e\u0417\u041d\u0410\u0427\u0415\u041d\u0418\u0415") or "",
            "rev": h[0], "author": h[1], "revdate": h[2],
            "role": role(raw, stems, stem(os.path.basename(path))), "refs": refs}

def get_structural_data(raw: bytes) -> dict:
    return {"outline_mm": outline_bbox_mm(raw), "params": params(raw)}

def extract_family_info(raw: bytes): return []
def extract_drw_fields(raw: bytes): return {"sheets": [], "format": ""}
def extract_mfg_fields(raw: bytes): return {"operation_id": "", "workpiece": ""}

def record_numbers(raw: bytes, pos: int, count: int):
    """Читает count packed-чисел Creo подряд (0xED/0x2D/0x2F/0x46/0x48/0x28/0x9B)."""
    vals, p = [], pos
    for _ in range(count):
        ln, v = read_creo_num(raw, p)
        if v is None or ln <= 0:
            break
        vals.append(v)
        p += ln
    return vals, p

def outline6(raw: bytes):
    """Габарит (bbox) из записи `outline\\x00` + `f9 02 03` + 6 packed-чисел.

    Закрыто 15.12.2026 (Этап 2/3, Creo 13):
      g4751.prt          -> (-18.5385,-24.0,-10.0) .. (18.5304,30.9951,10.0)
      gost_bolt_vzm.asm  -> (-10.0,-18.5385,-36.9951) .. (172.1,18.5304,30.0)
    Возврат: (min_xyz, max_xyz) или None.
    """
    p = 0
    while True:
        i = raw.find(b"outline\x00", p)
        if i < 0:
            return None
        k = raw.find(b"\xf9\x02\x03", i + 8, i + 32)
        if k >= 0:
            vals, _ = record_numbers(raw, k + 3, 6)
            if len(vals) == 6:
                return (vals[:3], vals[3:])
        p = i + 1

def section_fields(raw: bytes, anchor: bytes, limit: int = 40, span: int = 4096):
    """Упорядоченные текстовые ключи структуры после anchor (e0-строки).

    Подтверждено 15.12.2026 на g4751/g8922/gost_bolt_vzm:
      section_fields(raw, b"page_id")   -> model_name, saved_pro_dls, eye, matrix, position, view_angle, focal_len, explode_state
      section_fields(raw, b"S2D0001")   -> segtab_ptr, type, dir, pointid, cntrid, arcorient, verhor, radius, radius2, ext_id, gen_info...
      section_fields(raw, b"explode_state") -> model_cosm_rev_num, zone_id, named_orient, named_all_state_id, is_active,
                                             current_model_outline, saved_model_outline
    """
    i = raw.find(anchor)
    if i < 0:
        return []
    seg = raw[i:i + span]
    out = []
    for m in re.finditer(rb"\xe0[\x00-\x03]([A-Za-z_][A-Za-z0-9_]{1,48})\x00", seg):
        nm = m.group(1).decode("ascii", "ignore")
        if nm and nm not in out:
            out.append(nm)
        if len(out) >= limit:
            break
    return out

def simp_rep_props(raw: bytes):
    """Имена PRO_MP_* из блока simp_rep (массовые свойства; схема 15.12.2026:
    chg_param_arr -> feat_id/feat_type -> name -> sym_props_arr -> props_attr -> PRO_MP_*)."""
    i = raw.find(b"simp_rep")
    if i < 0:
        return []
    seg = raw[i:i + 8192]
    return sorted(set(x.decode("ascii") for x in re.findall(rb"PRO_MP_[A-Z0-9_]+", seg)))

def mass_value(raw: bytes, key):
    """7-байтное значение mass_prop: `e3 32 [tag][6 байт]` (при tag==0xF7 -> пропуск `f7 20`).

    Схема (15.12.2026, доказана): top = 0x3E + (tag - 0x23)//5,
    value = struct('>d', bytes([top]) + body6 + b'\\x00').
    Приёмка: g4751/g8922 mass/(density*volume) = 1.000000000.
    """
    k = key if isinstance(key, bytes) else key.encode()
    i = raw.find(k)
    if i < 0:
        return None
    j = i + len(k)
    e = raw.find(b"\xe3\x32", j, j + 64)
    if e < 0:
        return None
    p = e + 2
    if raw[p] == 0xF7:
        p += 2
    tag = raw[p]
    # 16.12.2026: формула top=0x3E+(tag-0x23)//5 доказана только для 0x23/0x28/0x2D
    # (DENSITY/MASS/VOLUME). Иные теги (напр. 0xE3) — маркеры; иначе мусор 3.6e184 (z1.prt).
    if tag not in (0x23, 0x28, 0x2D):
        return None
    top = 0x3E + (tag - 0x23) // 5
    try:
        v = struct.unpack(">d", bytes([top]) + raw[p + 1:p + 7] + b"\x00")[0]
    except Exception:
        return None
    if not (1e-12 < abs(v) < 1e12):
        return None
    return v

def i_point_lines(raw: bytes):
    """Полилинии сплайнов без Creo: `i_points`/`i_pnts` -> [[(x,y,z),...], ...] (мм).

    16.12.2026: заголовок f9 XX YY 03 (count НЕ расшифрован), но поток чисел
    самоограничен следующим 0xE0-полем. z1.prt: 84 числа = 28 точек.
    """
    out = []
    for key in (b"i_points\x00", b"i_pnts\x00"):
        pos = 0
        while True:
            i = raw.find(key, pos)
            if i < 0:
                break
            p = i + len(key)
            if raw[p] == 0xF9:
                p += 4
            vals = []
            while p < len(raw) and raw[p] != 0xE0:
                n, v = read_creo_num(raw, p)
                if v is None or n <= 0:
                    break
                vals.append(v)
                p += n
                if len(vals) > 100000:
                    break
            pts = [tuple(vals[k:k + 3]) for k in range(0, len(vals) - len(vals) % 3, 3)]
            if pts:
                out.append(pts)
            pos = i + 1
    return out

def ipoints_meta(raw: bytes):
    """i_points с метаданными: [(owner_id, cols, [(x,y,z),...]), ...].

    16.12.2026 (Google + байты): header = f9 <owner_id varint> <cols>;
    owner_id < 0x80 -> 1 байт, иначе 2 байта (0x7F<<8 | b). cols обычно 3.
    Числа self-delimited (до структурного 0xE0). z1: owner 567/4680, g4751: 18.
    """
    out = []
    for m in re.finditer(rb"i_points\x00", raw):
        i = raw.find(b"\xf9", m.end(), m.end() + 20)
        if i < 0:
            continue
        b0 = raw[i + 1]
        if b0 < 0x80:
            owner, cols, p = b0, raw[i + 2], i + 3
        else:
            owner, cols, p = ((b0 & 0x7F) << 8) | raw[i + 2], raw[i + 3], i + 4
        vals = []
        while p < len(raw):
            n, v = read_creo_num(raw, p)
            if v is None or n <= 0:
                break
            vals.append(v)
            p += n
        pts = [tuple(vals[k:k + 3]) for k in range(0, len(vals) - len(vals) % 3, 3)]
        out.append((owner, cols, pts))
    return out

def srf_prims(raw: bytes):
    """Типы поверхностей из `srf_prim_ptr(<type>)`: [(type, radius_hex, height_hex)]."""
    res = []
    for m in re.finditer(rb"srf_prim_ptr\(([a-z0-9_]+)\)", raw):
        t = m.group(1).decode("ascii", "ignore")
        seg = raw[m.end():m.end() + 400]
        r = re.search(rb"radius1?\x00(.{0,3})", seg, re.S)
        h = re.search(rb"height\x00(.{0,3})", seg, re.S)
        res.append((t, r.group(1).hex() if r else "", h.group(1).hex() if h else ""))
    return res