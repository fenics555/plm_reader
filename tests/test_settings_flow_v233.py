# -*- coding: utf-8 -*-
"""Регресс-тест V233: создание/перенос/дополнение настроек и СКВОЗНАЯ цепочка версий.

Проверяет без записи в боевые настройки (только temp-файлы) и без Z:
  1) ensure создаёт файл из умолчаний;
  2) v1 (folder/folder2) → v3 (folders/db_dir/db_mirror) сквозной миграцией;
  3) будущая версия (v100) не откатывается и не роняется;
  4) битый JSON → умолчания без падения;
  5) merge дополняет списки без дублей и сохраняет новые ключи;
  6) явный путь не пишет в штатный settings.json;
  7) пользовательские настройки не попадают в манифест (settings_paths_in).
"""
import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
import plm_settings as s  # noqa: E402

fails = []
tmp = tempfile.mkdtemp(prefix="plm_settings_v233_")


def _p(name):
    return os.path.join(tmp, name)


def check(name, cond, detail=""):
    print("%-6s %s %s" % ("OK" if cond else "FAIL", name, detail))
    if not cond:
        fails.append(name)


# 1) ensure создаёт из умолчаний
p_ensure = _p("ensure.json")
cfg = s.ensure_settings_file(p_ensure)
check("ensure_creates", os.path.isfile(p_ensure) and cfg.get("settings_version") == s.CURRENT_SETTINGS_VERSION,
      "version=%s" % cfg.get("settings_version"))
check("ensure_folders_list", isinstance(cfg.get("folders"), list))

# 2) v1 -> current: сквозная цепочка
p_v1 = _p("v1.json")
with open(p_v1, "w", encoding="utf-8") as f:
    json.dump({"settings_version": 1, "folder": "D:\\A", "folder2": "D:\\B", "auto_refresh": False}, f)
cfg1 = s.load_settings_file(p_v1)
check("v1_to_current_version", cfg1.get("settings_version") == s.CURRENT_SETTINGS_VERSION,
      "version=%s" % cfg1.get("settings_version"))
check("v1_folders_merged", (cfg1.get("folders") or [])[:2] == ["D:\\A", "D:\\B"],
      "folders=%s" % (cfg1.get("folders") or [])[:2])
check("v1_legacy_dropped", "folder" not in cfg1 and "folder2" not in cfg1)
check("v1_kept_value", cfg1.get("auto_refresh") is False)
check("v3_db_fields", cfg1.get("db_dir") == "" and isinstance(cfg1.get("db_mirror"), list))

# 3) будущая версия не откатывается
p_future = _p("future.json")
with open(p_future, "w", encoding="utf-8") as f:
    json.dump({"settings_version": 100, "custom_key": "keep"}, f)
cfg_f = s.load_settings_file(p_future)
check("future_version_kept", cfg_f.get("settings_version") == 100,
      "version=%s" % cfg_f.get("settings_version"))
check("future_custom_kept", cfg_f.get("custom_key") == "keep")

# 4) битый JSON -> умолчания
p_bad = _p("bad.json")
with open(p_bad, "w", encoding="utf-8") as f:
    f.write("{not-json")
cfg_b = s.load_settings_file(p_bad)
check("broken_json_defaults", cfg_b.get("settings_version") == s.CURRENT_SETTINGS_VERSION)

# 5) merge: объединение списков без дублей + новый ключ
p_merge = _p("merge.json")
with open(p_merge, "w", encoding="utf-8") as f:
    json.dump({"settings_version": s.CURRENT_SETTINGS_VERSION,
               "folders": ["D:\\A"], "auto_refresh": True}, f)
r = s.merge_settings({"folders": ["D:\\A", "D:\\B"], "new_key": 5}, p_merge, augment=True)
cfg_m = s.load_settings_file(p_merge)
check("merge_ok", bool(r.get("ok")))
check("merge_folders_union", cfg_m.get("folders") == ["D:\\A", "D:\\B"],
      "folders=%s" % cfg_m.get("folders"))
check("merge_new_key", cfg_m.get("new_key") == 5)

# 6) явный путь НЕ пишет в штатный settings.json
orig_settings = s.SETTINGS_FILE
s.SETTINGS_FILE = _p("canonical_should_not_exist.json")
try:
    s.load_settings_file(p_v1)
finally:
    s.SETTINGS_FILE = orig_settings
check("custom_path_no_write", not os.path.isfile(_p("canonical_should_not_exist.json")))

# 7) манифест не содержит настроек
spec = importlib.util.spec_from_file_location("mv", os.path.join(HERE, "make_version_json.py"))
mv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mv)
bad = mv.settings_paths_in(["settings/settings.json", "db/settings.json", "plm_reader.py",
                            "web_ui/plm.js"])
check("manifest_guard", bad == ["settings/settings.json", "db/settings.json"], "bad=%s" % bad)
try:
    with open(os.path.join(HERE, "version.json"), encoding="utf-8") as f:
        man = json.load(f)
    check("manifest_has_no_settings", mv.settings_paths_in(list(man.get("files") or {})) == [])
except Exception as e:
    check("manifest_read", False, str(e))

print("")
print("ИТОГ: " + ("ОК — настройки создаются/переносятся/дополняются, версии сквозные, в манифест не идут"
                  if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))
sys.exit(1 if fails else 0)
