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
    r"D:\AI\log\plm_reader" if os.path.isdir(r"D:\AI\log") else os.path.join(HOME, "log"))


def ui_dir():
    """Дом витрины; fallback — старая web_ui, если дома нет."""
    return UI_HOME if os.path.isdir(UI_HOME) else os.path.join(HOME, "web_ui")


def db_path():
    return DB_FILE
