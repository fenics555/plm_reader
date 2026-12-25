# -*- coding: utf-8 -*-
r"""Тест V276 (находка P1 ревьюера plm-4): фолбэк plm_logger при сбое записи журнала.

Проверяет:
  • `_claim()` при недоступном пути подслоя (путь-файл вместо каталога) не бросает и
    возвращает None — однократный фолбэк пишет в stderr и в общий журнал дома;
  • `_append()` при невозможности открыть файл подслоя (имя подслоя — каталог) не бросает,
    операция не падает;
  • `emit()` при отказе записи возвращает строку без исключения;
  • мост в дом (`_home`) отрабатывает и сам не роняет операцию: если `home_log.emit`
    падает, `_home()` и `emit()` молча проходят (рекурсии нет — `_home` пишет через
    `home_log.emit`, а не через `emit`/`_append`).
Z: не трогает. Всё пишется в песочницу D:\AI\tmp\kilo\logger_fallback_v276.
Выход: 0 — ок, 1 — провал.
"""
import io
import os
import sys
import types

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

SANDBOX = r"D:\AI\tmp\kilo\logger_fallback_v276"
os.makedirs(SANDBOX, exist_ok=True)
os.environ["PLM_SANDBOX"] = "1"
os.environ["PLM_SETTINGS"] = os.path.join(SANDBOX, "settings.json")
os.environ["PLM_LOG"] = SANDBOX

import plm_logger as L   # noqa: E402

FAILS = []
HOME_CALLS = []


def fake_emit(layer, level, program, event, msg="", run_id=None, **fields):
    HOME_CALLS.append((layer, level, event, msg))
    return "fallback_v276"


fake = types.ModuleType("home_log")
fake.emit = fake_emit
fake.get_run_id = lambda: "fallback_v276"
PREV_HOME_LOG = sys.modules.get("home_log")
sys.modules["home_log"] = fake


def check(name, cond, note=""):
    if cond:
        print("OK   %s%s" % (name, (" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL %s%s" % (name, (" (%s)" % note) if note else ""))


def attempt(fn):
    """Вызов с перехватом stderr (фолбэк) и контролем, что исключения нет."""
    old = sys.stderr
    buf = io.StringIO()
    sys.stderr = buf
    try:
        return fn(), buf.getvalue(), None
    except Exception as exc:                                  # noqa: BLE001 — тест ловит сам фолбэк
        return None, buf.getvalue(), exc
    finally:
        sys.stderr = old


try:
    # 1) недоступный путь подслоя: путь-файл вместо каталога слоёв
    blocked = os.path.join(SANDBOX, "layers_as_file")
    with open(blocked, "w", encoding="utf-8") as f:
        f.write("scaffold")
    L.LAYER_DIR = blocked
    res, err, exc = attempt(L._claim)
    check("1. _claim при недоступном пути не бросает", exc is None, str(exc))
    check("   и возвращает None", res is None, str(res))
    check("   stderr-фолбэк сработал", "lock_stale" in err, err.strip()[:70])
    check("   фолбэк ушёл в дом (_home)",
          any(c[1] == "WARN" and c[2] == "plm.db" for c in HOME_CALLS), str(HOME_CALLS[:1]))

    # 2) файл подслоя недоступен — имя подслоя стал каталогом (exist_ok — повторный запуск)
    layers = os.path.join(SANDBOX, "layers")
    os.makedirs(layers, exist_ok=True)
    db_path = os.path.join(layers, "db.jsonl")
    os.makedirs(db_path, exist_ok=True)
    L.LAYER_DIR = layers
    res, err, exc = attempt(lambda: L._append(db_path, '{"op": "probe"}'))
    check("2. _append при отказе записи не бросает", exc is None, str(exc))
    check("   stderr-фолбэк сработал", "append" in err, err.strip()[:70])
    check("   фолбэк ушёл в дом (_home)",
          any(c[1] == "ERROR" and c[2] == "plm.db" for c in HOME_CALLS), str(HOME_CALLS[1:2]))

    # 2b) latch: повторный вызов при том же отказе — без новой строки и без роста сверх ожидаемого
    home_before = len(HOME_CALLS)
    res2, err2, exc2 = attempt(lambda: L._append(db_path, '{"op": "probe-repeat"}'))
    check("2b. latch: повторный вызов при том же отказе не бросает", exc2 is None, str(exc2))
    check("   повтор не добавляет строку в stderr", err2 == "", err2.strip()[:70])
    check("   повтор не добавляет вызов в дом", len(HOME_CALLS) == home_before, str(HOME_CALLS))
    check("   счётчик фолбэка не растёт сверх ожидаемого (== 2)",
          L._STATE.get("append_err") == 2, str(L._STATE.get("append_err")))

    # 3) операция не падает: emit продолжает работать после отказа записи
    row, err, exc = attempt(lambda: L.emit("db", "ERROR", "fallback_probe", 3, False, "сбой записи"))
    check("3. emit при отказе записи не бросает", exc is None, str(exc))
    check("   и возвращает строку (операция жива)", row is not None, str(row))

    # 4) падение самого моста в дом не роняет операцию
    def broken_emit(*a, **kw):
        raise RuntimeError("home journal недоступен")
    fake.emit = broken_emit
    res, err, exc = attempt(lambda: L._append(db_path, '{"op": "probe2"}'))
    check("4. падение моста в дом не роняет _append", exc is None, str(exc))
    row2, err, exc = attempt(lambda: L.emit("db", "ERROR", "fallback_probe2", 4, False, "мост упал"))
    check("   падение моста в дом не роняет emit", exc is None, str(exc))
    check("   emit возвращает строку", row2 is not None, str(row2))
finally:
    # teardown: прежнее значение home_log — тест не протекает в другие тесты
    if PREV_HOME_LOG is None:
        sys.modules.pop("home_log", None)
    else:
        sys.modules["home_log"] = PREV_HOME_LOG

print("")
print("ИТОГ: " + ("OK" if not FAILS else "ПРОВАЛ"))
for f in FAILS:
    print("  " + f)


def test_logger_fallback_v276():
    """pytest-сбор: фолбэк журнала не бросает, дом-канал отрабатывает."""
    assert not FAILS, "; ".join(FAILS)


if __name__ == "__main__":
    sys.exit(0 if not FAILS else 1)
