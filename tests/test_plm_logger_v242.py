# -*- coding: utf-8 -*-
r"""Тест V242 (Этап 2): сквозной журнал PLM Reader по подслоям + ротация 7 дней.

Проверяет:
  • строка журнала имеет обязательные поля ts, layer, level, op, ms, ok, detail;
  • запись идёт по подслоям db/scanner/worker/bridge_api/bridge_cli/bridge_http/ui/scheduler;
  • фильтр `errors_only` оставляет только ok=false;
  • глубина хранения — 7 дней по умолчанию (settings), авто-очистка переносит старые строки
    в архив и живые строки меньше порога;
  • ручка GET /api/plm/logs (мокрый хэндлер, без живого порта) отвечает JSON с фильтром.
Z: не трогает. Всё пишется в песочницу %TEMP%\kilo\logger_v242. Выход: 0 — ок, 1 — провал.
"""
import io
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

# %TEMP% берётся явно: на этой машине TMPDIR указывает на D:\PTC\CREO-LOCAL-SETUP\TEMP,
# и `tempfile.gettempdir()` уводил тестовую песочницу с боевого %TEMP% (правило дисков).
SANDBOX = os.path.join(os.environ.get("TEMP") or tempfile.gettempdir(), "kilo", "logger_v242")
os.makedirs(SANDBOX, exist_ok=True)
os.environ["PLM_LOG"] = SANDBOX
os.environ["PLM_SETTINGS"] = os.path.join(SANDBOX, "settings.json")

import plm_logger as L   # noqa: E402
import plm_settings as s  # noqa: E402

FAILS = []
FIELDS = ("ts", "layer", "level", "op", "ms", "ok", "detail")


def check(name, cond, note=""):
    if cond:
        print("OK   %s%s" % (name, (" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL %s%s" % (name, (" (%s)" % note) if note else ""))


# 1) поля и подслой
row = L.emit("db", "ACTION", "query", 15, True, "SELECT 1")
check("поля строки журнала", all(k in row for k in FIELDS), ",".join(sorted(row.keys())))
check("подслой db пишется в db.jsonl", os.path.isfile(os.path.join(L.LAYER_DIR, "db.jsonl")))
sub = L.emit("scanner", "ERROR", "read_file", 9, False, "нет файла")
check("подслой scanner — отдельный файл",
      os.path.isfile(os.path.join(L.LAYER_DIR, "scanner.jsonl")))
check("err_kind классифицирован", sub.get("err_kind") in
      ("DB_SQL", "PARSE_IO", "NET_TIMEOUT", "AUTH_PERM", "CONTRACT", "RUNTIME"),
      str(sub.get("err_kind")))

# 2) фильтр errors_only
rows = L.read(errors_only=True)
check("errors_only только ok=false", all(not r.get("ok") for r in rows) and len(rows) >= 1,
      "строк=%d" % len(rows))
check("фильтр по подслою", all(r.get("sublayer") == "db" for r in L.read(sublayer="db")))

# 3) настройки журнала: retention 7 по умолчанию, запись через set_val
check("log_retention_days = 7 по умолчанию", s.DEFAULT_SETTINGS.get("log_retention_days") == 7)
r = s.set_val("log_retention_days", 900)
check("set_val ограничивает порог (1..365)", r.get("ok") and r.get("value") == 365, str(r.get("value")))
r = s.set_val("log_retention_days", 7)
check("set_val вернул 7", r.get("value") == 7)
check("группа ЛОГ в реестре настроек",
      any(e[0] == "ЛОГ" and e[1] == "log_retention_days" for e in s.SETTINGS_SPEC))

# 4) ротация: строка старше 7 дней уходит из живого файла
old = dict(row, ts=time.strftime("%Y-%m-%dT%H:%M:%S",
                                 time.gmtime(time.time() - 9 * 86400)))
with open(os.path.join(L.LAYER_DIR, "db.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps(old, ensure_ascii=False) + "\n")
archived, deleted = L.cleanup()
check("старая строка архивирована", archived >= 1, "archived=%d" % archived)
check("живой журнал короче порога", all(
    time.mktime(time.strptime(str(r["ts"])[:19], "%Y-%m-%dT%H:%M:%S"))
    >= time.time() - 7 * 86400 for r in L.read(sublayer="db")))

# 5) ручка GET /api/plm/logs (мокрый хэндлер, без живого порта)
import plm_web_api as api   # noqa: E402


class FakeHandler:
    def __init__(self):
        self.wfile = io.BytesIO()
        self.code = 200
        self.headers_out = []

    def send_response(self, code):
        self.code = code

    def send_header(self, name, value):
        self.headers_out.append((name, value))

    def end_headers(self):
        pass

    def send_error(self, code, msg=""):
        self.wfile.write(("%s %s" % (code, msg)).encode("utf-8"))


inst = FakeHandler()
ok = api.handle_get(inst, "/api/plm/logs", {"layer": ["db"], "errors_only": ["1"]})
body = inst.wfile.getvalue().decode("utf-8", "replace")
data = json.loads(body) if body else {}
check("ручка /api/plm/logs отвечает JSON", ok and data.get("ok"), body[:60])
check("фильтр layer в ручке", data.get("layer") == "db" and data.get("retention_days") == 7,
      "retention=%s" % data.get("retention_days"))
inst.wfile = io.BytesIO()
ok2 = api.handle_get(inst, "/api/plm/logs", {"errors_only": ["1"]})
rows2 = json.loads(inst.wfile.getvalue().decode("utf-8", "replace")).get("rows", [])
check("ошибочный фильтр errors_only работает", ok2 and rows2 and all(not r.get("ok") for r in rows2),
      "строк=%d" % len(rows2))

# 6) Этап 5: честный уровень по факту — что реально видит читалка
import plm_dbview as D   # noqa: E402

row_act = L.emit("ui", "ACTION", "level_check", 0, True, "запись настроек применена")
check("уровень ACTION сохраняется читалкой", row_act.get("level") == "ACTION" and row_act.get("ok"),
      str(row_act.get("level")))
row_info = L.emit("ui", "INFO", "level_check", 0, True, "нейтральная строка")
check("уровень INFO сохраняется читалкой", row_info.get("level") == "INFO")
row_err = L.emit("ui", "ERROR", "level_check", 0, False, "отказ записи")
check("ERROR — только при отказе (ok=false)",
      row_err.get("level") == "ERROR" and not row_err.get("ok"),
      "%s/%s" % (row_err.get("level"), row_err.get("ok")))
check("чужое имя уровня не проходит — читалка видит INFO",
      L.emit("ui", "SETTINGS", "level_check", 0, True, "неизвестный уровень").get("level") == "INFO")

# plm_settings.log_line пишет честный уровень (раньше — текстовая строка без уровня)
s.log_line("Этап 5: уровень ACTION", "ACTION")
s.log_line("Этап 5: не удалось — проверка ERROR", "ERROR")
rows_db = L.read(sublayer="db")
check("plm_settings.log_line читается как ACTION",
      any(r.get("level") == "ACTION" and "уровень ACTION" in str(r.get("detail")) for r in rows_db))
check("plm_settings.log_line читается как ERROR при отказе",
      any(r.get("level") == "ERROR" and "проверка ERROR" in str(r.get("detail")) for r in rows_db))
check("журнал теста — песочница, не боевой",
      L.LOG_DIR == SANDBOX and D.log_dir() == SANDBOX, L.LOG_DIR)

print("")
print("ИТОГ: " + ("OK" if not FAILS else "ПРОВАЛ"))
for f in FAILS:
    print("  " + f)


def test_plm_logger_v242():
    """pytest-сбор: итоги модульных проверок (поля, подслой, уровни ACTION/INFO/ERROR)."""
    assert not FAILS, "; ".join(FAILS)


if __name__ == "__main__":
    sys.exit(0 if not FAILS else 1)
