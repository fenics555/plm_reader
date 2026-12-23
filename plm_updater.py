# -*- coding: utf-8 -*-
r"""plm_updater.py — V252: штатное обновление узла PLM Reader по манифесту version.json.

Обновляются только файлы манифеста (CODE_FILES make_version_json.py) и сам
version.json. `db\`, `settings\settings.json`, `log\`, `media\`, `backup\`, `data\`
не трогается. Каждый шаг — строка plm_logger (подслой `updater`).

Механизм:
  1) сверка версии и sha256 (нормализация CRLF — только make_version_json.sha256);
  2) автобэкап заменяемых файлов в `settings\backup_update\<stamp>` узла;
  3) замена файлов (байт-в-байт), удаление файлов из REMOVED_FILES;
  4) пост-проверка: sha256 каждого поставленного файла + compile() для .py;
  5) автооткат из бэкапа при любой ошибке пост-проверки;
  6) запись каждого шага в plm_logger (ACTION/INFO/ERROR).

Запуск:
  python plm_updater.py --status [--target <папка узла>]
  python plm_updater.py --apply  [--target <папка узла>]
Узел по умолчанию: настройки `update_target` или `PLM_UPDATE_TARGET`; если узел ==
папка этого файла — обновление из манифеста источника на себя (самосверка).
"""
import datetime
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import plm_home as _H
import plm_logger as _LOG
import make_version_json as MV

PROTECTED_DIRS = ("db", "settings", "log", "data", "media")  # P24: media — по шапке модуля
PROTECTED_ROOT_FILES = ("settings.json",)


def _log(op, ok=True, detail="", ms=0, level=None):
    return _LOG.emit("updater", level or ("ERROR" if not ok else "ACTION"),
                     op, ms, ok, detail)


def _protected(rel):
    parts = str(rel).replace("\\", "/").split("/")
    return parts[0] in PROTECTED_DIRS or parts[-1] in PROTECTED_ROOT_FILES


def target_dir(cli_target=None):
    t = cli_target or os.environ.get("PLM_UPDATE_TARGET")
    if not t:
        try:
            import plm_settings
            t = (plm_settings.load_settings_file().get("update_target") or "").strip()
        except Exception:                                  # noqa: BLE001
            t = ""
    return t or HERE


def _manifest(dir_path):
    p = os.path.join(dir_path, "version.json")
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def status(target=None, source=None):
    src = source or HERE
    tgt = target or target_dir()
    mf = _manifest(src)
    if mf is None:
        return {"ok": False, "error": "нет манифеста source version.json", "source": src,
                "target": tgt}
    tmf = _manifest(tgt)
    entries, skipped = [], []
    for rel, sha in (mf.get("files") or {}).items():
        if _protected(rel):
            skipped.append(rel)
            continue
        sp = os.path.join(src, rel)
        tp = os.path.join(tgt, rel)
        if not os.path.isfile(sp):
            continue
        ssha = MV.sha256(sp)
        tsha = MV.sha256(tp) if os.path.isfile(tp) else None
        act = "same" if tsha == ssha else ("add" if tsha is None else "update")
        entries.append({"file": rel, "sha_src": ssha, "sha_dst": tsha, "action": act})
    extra = sorted(n for n in (mf.get("remove") or [])
                   if os.path.isfile(os.path.join(tgt, n)))
    return {"ok": True, "source": src, "target": tgt,
            "source_version": mf.get("version"), "target_version": (tmf or {}).get("version"),
            "source_num": mf.get("version_num"), "target_num": (tmf or {}).get("version_num"),
            "total": len(entries),
            "changed": [e for e in entries if e["action"] != "same"],
            "remove": extra,
            "protected_skipped": skipped}


def check(target=None, source=None):
    """P24: расширенный dry-run. Локальный эталон (version.json + CODE_FILES) vs узел.

    Если `source` — http(s) — делегируем engine.check_updates (дом истины для GitHub,
    хэш-подсчёт не дублируется). Возвращает: версия источника и узла, статус
    ('актуально'/'доступно обновление'), изменённые файлы (rel, sha_local, sha_target),
    notes.
    """
    src = source or HERE
    tgt = target or target_dir()
    if str(src).lower().startswith("http"):
        try:
            import engine as _E
            r = _E.check_updates()
        except Exception as ex:                             # noqa: BLE001
            return {"ok": False, "error": "engine.check_updates: %s" % ex,
                    "source": src, "target": tgt}
        return {"ok": bool(r.get("ok")), "mode": "github", "source": src, "target": tgt,
                "source_version": r.get("remote"), "target_version": r.get("local"),
                "status": "доступно обновление" if r.get("available") else "актуально",
                "changed": [{"rel": n, "sha_local": None, "sha_target": None,
                             "action": "manifest"} for n in (r.get("files") or {})],
                "remove": r.get("remove") or [], "notes": r.get("notes") or "",
                "error": r.get("error") or ""}
    st = status(target, source)
    if not st.get("ok"):
        return st
    changed = [{"rel": e["file"], "sha_local": e["sha_src"], "sha_target": e["sha_dst"],
                "action": e["action"]} for e in st.get("changed") or []]
    state = "доступно обновление" if (changed or st.get("remove")) else "актуально"
    notes = str((_manifest(src) or {}).get("notes") or "").strip()
    _log("update_check", True, "status=%s changed=%d target=%s" % (state, len(changed), tgt))
    return {"ok": True, "mode": "local", "source": st["source"], "target": st["target"],
            "source_version": st["source_version"], "target_version": st["target_version"],
            "status": state, "changed": changed, "remove": st.get("remove") or [],
            "protected_skipped": st.get("protected_skipped") or [], "notes": notes}


def apply(target=None, apply_flag=False, note="", source=None):
    if not apply_flag:
        return {"ok": False, "error": "обновление запрещено без apply=true", "code": 403}
    st = status(target, source)
    if not st.get("ok"):
        _log("update_apply", False, st.get("error") or "")
        return st
    tgt = st["target"]
    src = st["source"]
    changed = st["changed"]
    remove = st["remove"]
    steps = []
    t0 = _t()
    _log("update_start", True, "target=%s src=%s changed=%d remove=%d note=%s"
         % (tgt, src, len(changed), len(remove), note))

    backup = None
    if changed or remove:  # P24: снимок нужен и при переносе устаревших
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = os.path.join(tgt, "settings", "backup_update", stamp)
        os.makedirs(backup, exist_ok=True)
        for e in changed:
            tp = os.path.join(tgt, e["file"])
            if os.path.isfile(tp):
                dst = os.path.join(backup, e["file"].replace("/", os.sep))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(tp, dst)
        if os.path.isfile(os.path.join(tgt, "version.json")):
            shutil.copy2(os.path.join(tgt, "version.json"), os.path.join(backup, "version.json"))
        _log("update_backup", True, "backup=%s files=%d" % (backup, len(changed)), _t() - t0)
        steps.append("backup: %s" % backup)

    # P24: pre-check — сверка SHA источника ДО замены (единый хеш MV.sha256)
    if changed:
        mismatches = [e["file"] for e in changed
                      if MV.sha256(os.path.join(src, e["file"])) != e["sha_src"]]
        if mismatches:
            _log("update_precheck", False, "sha до замены: " + "; ".join(mismatches), _t() - t0)
            return {"ok": False, "error": "pre-check SHA: " + "; ".join(mismatches),
                    "steps": steps, "target": tgt}
        stage = os.path.join(backup, "_new")
        os.makedirs(stage, exist_ok=True)
        for e in changed:
            dst = os.path.join(stage, e["file"].replace("/", os.sep))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(os.path.join(src, e["file"]), dst)
    # P24: атомарная замена файлов (tmp + os.replace — стандарт дома)
    for e in changed:
        tp = os.path.join(tgt, e["file"])
        os.makedirs(os.path.dirname(tp), exist_ok=True)
        tmp = tp + ".tmp_update"
        shutil.copy2(os.path.join(stage, e["file"].replace("/", os.sep)), tmp)
        os.replace(tmp, tp)
    # version.json узла — копия манифеста источника (сам манифест не защищён)
    vj = os.path.join(tgt, "version.json")
    tmpv = vj + ".tmp_update"
    shutil.copy2(os.path.join(src, "version.json"), tmpv)
    os.replace(tmpv, vj)
    # P24: устаревшие — перенос в obsolete\ внутри снимка (паттерн engine.sync_by_manifest)
    moved = []
    if backup:
        obsolete = os.path.join(backup, "obsolete")
        os.makedirs(obsolete, exist_ok=True)
        for n in remove:
            tp = os.path.join(tgt, n)
            try:
                shutil.move(tp, os.path.join(obsolete, n.replace("/", os.sep)))
                moved.append(n)
            except OSError as ex:
                _log("update_remove", False, "%s: %s" % (n, ex))
    _log("update_copy", True, "copied=%d obsolete=%d" % (len(changed), len(moved)), _t() - t0)
    steps.append("copy: %d файлов (tmp+os.replace), obsolete: %d" % (len(changed), len(moved)))

    # пост-проверка: sha256 поставленного + compile() для .py
    problems = []
    for e in changed:
        tp = os.path.join(tgt, e["file"])
        if MV.sha256(tp) != e["sha_src"]:
            problems.append("sha mismatch: %s" % e["file"])
        if e["file"].endswith(".py"):
            try:
                with open(tp, "rb") as f:
                    compile(f.read().decode("utf-8-sig", "replace"), e["file"], "exec")
            except SyntaxError as ex:
                problems.append("compile fail: %s: %s" % (e["file"], ex))
    if problems:
        if backup:
            rolled = 0
            for e in changed:
                bp = os.path.join(backup, e["file"].replace("/", os.sep))
                tp = os.path.join(tgt, e["file"])
                if os.path.isfile(bp):
                    shutil.copy2(bp, tp)
                    rolled += 1
                elif e["action"] == "add":
                    try:
                        os.remove(tp)
                        rolled += 1
                    except OSError as ex:
                        _log("update_rollback_item", False, "%s: %s" % (e["file"], ex), 0)
            src_vj = os.path.join(src, "version.json")
            if os.path.isfile(os.path.join(backup, "version.json")):
                shutil.copy2(os.path.join(backup, "version.json"), os.path.join(tgt, "version.json"))
            _log("update_rollback", False, "; ".join(problems) + " — rolled_back=%d" % rolled,
                 _t() - t0)
            steps.append("rollback: %d файлов восстановлено" % rolled)
            return {"ok": False, "error": "post-check: " + "; ".join(problems),
                    "rollback": True, "backup": backup, "steps": steps}
        _log("update_postcheck", False, "; ".join(problems), _t() - t0)
        return {"ok": False, "error": "post-check: " + "; ".join(problems),
                "rollback": False, "steps": steps}
    # P24: миграция схемы БД ЦЕЛЕВОГО узла (базу «активной» папки не трогаем — урок V160)
    migrated = None
    try:
        import plm_database as _DB
        dbp = os.path.join(tgt, "db", "plm_reader.db")
        if os.path.isfile(dbp):
            v_res = _DB.migrate(dbp, quiet=True)            # шаг за шагом + бэкап внутри
            migrated = {"from": v_res[0], "to": v_res[1]}
            _log("update_migrate", True, "схема %s: %s" % (migrated, dbp), _t() - t0)
            steps.append("migrate: %s" % migrated)
        else:
            _log("update_migrate", True, "база узла не найдена: %s" % dbp, _t() - t0)
    except Exception as ex:                                 # noqa: BLE001
        migrated = {"error": str(ex)}
        _log("update_migrate", False, str(ex), _t() - t0)
    _log("update_done", True, "version=%s -> %s ok" % (st["source_version"], tgt), _t() - t0)
    steps.append("post-check OK")
    return {"ok": True, "applied": len(changed), "removed": len(remove),
            "obsolete": moved, "migrated": migrated,
            "version": st["source_version"], "backup": backup, "steps": steps,
            "target": tgt}


def _t():
    return int(time.time() * 1000)


def main():
    args = sys.argv[1:]
    apply_flag = "--apply" in args
    target = None
    for i, a in enumerate(args):
        if a == "--target" and i + 1 < len(args):
            target = args[i + 1]
    if apply_flag:
        r = apply(target, apply_flag=True, note="CLI")
    elif "--check" in args:                                 # P24: расширенный dry-run
        r = check(target)
    else:
        r = status(target)
    print(json.dumps(r, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
