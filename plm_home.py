# -*- coding: utf-8 -*-
r"""plm_home.py — ЕДИНЫЙ хозяин путей PLM Reader (Этап 2, план PLAN_PLM_EXTRACT_AND_RIVER_UI).

V242: проект стал самостоятельным (`D:\AI\tools\plm_reader\`), поэтому пути считаются
от папки проекта, а не от Агента. Переопределение — только через переменные окружения
(`PLM_DATA_DIR`, `PLM_SETTINGS`, `PLM_UI_HOME`, `PLM_LOG`, `AGENT_DIR`).

Один факт — один дом: здесь живут HOME, DB_DIR, DB, UI_HOME, LOG_DIR. Остальные модули
и мост Агента ССЫЛАЮТСЯ на этот файл, а не пересказывают пути.
"""
import os

HOME = os.environ.get("PLM_READER_HOME") or os.path.dirname(os.path.abspath(__file__))
TOOLS_DIR = os.path.dirname(HOME)
AGENT_DIR = os.environ.get("AGENT_DIR") or os.path.join(TOOLS_DIR, "agent")

DB_DIR = os.environ.get("PLM_DATA_DIR") or os.path.join(HOME, "db")
DB_FILE = os.path.join(DB_DIR, "plm_reader.db")
SETTINGS_FILE = os.environ.get("PLM_SETTINGS") or os.path.join(HOME, "settings", "settings.json")
UI_HOME = os.environ.get("PLM_UI_HOME") or os.path.join(HOME, "ui", "plm")
LOG_DIR = os.environ.get("PLM_LOG") or (
    r"D:\AI\tmp\log\plm_reader" if os.path.isdir(r"D:\AI\tmp\log") else os.path.join(HOME, "log"))


def ui_dir():
    """Дом витрины; fallback — старая web_ui, если дома нет."""
    return UI_HOME if os.path.isdir(UI_HOME) else os.path.join(HOME, "web_ui")


def db_path():
    return DB_FILE


# 🔴 V265 (шаг 2): ЕДИНЫЙ ДОМ временных файлов. Системный %TEMP% — свалка черновиков Creo;
# наши черновики живут только здесь. Переопределение — env `PLM_TMP`; `PLM_SANDBOX=1` — песочница.
TMP_HOME = os.environ.get("PLM_TMP") or r"D:\AI\tmp\plm_reader"
SANDBOX_HOME = os.environ.get("PLM_TMP") or r"D:\AI\tmp\plm_reader_sandbox"


def tmp_dir():
    """Каталог временных файлов PLM Reader (создаётся по требованию).

    Обычный режим — `D:\\AI\\tmp\\plm_reader`; при `PLM_SANDBOX=1` — песочница
    `D:\\AI\\tmp\\plm_reader_sandbox`. `tempfile.gettempdir()` (системный %TEMP% Creo)
    для черновиков НЕ используется."""
    d = SANDBOX_HOME if os.environ.get("PLM_SANDBOX") == "1" else TMP_HOME
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


def in_tmp(path):
    """Граница самоочистки: файл лежит внутри tmp_dir()/песочницы. Вне tmp — удалять нельзя."""
    d = os.path.normcase(os.path.abspath(tmp_dir()))
    p = os.path.normcase(os.path.abspath(path))
    return os.path.dirname(p) == d or p.startswith(d + os.sep)


def remove_tmp(path):
    """Самоочистка: кто создал временный файл — тот удаляет (+ sidecar `-wal`/`-shm`).

    Исключение: `PLM_KEEP_DRAFT=1`. Удаление — только внутри tmp_dir()/песочницы."""
    if os.environ.get("PLM_KEEP_DRAFT") == "1":
        return False
    if not in_tmp(path):
        return False
    ok = False
    for f in (path, path + "-wal", path + "-shm"):
        try:
            if os.path.isfile(f):
                os.remove(f)
                ok = True
        except OSError:
            pass
    return ok
