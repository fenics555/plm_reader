# -*- coding: utf-8 -*-
r"""conftest.py — единая песочница pytest для тестов PLM Reader (правило дисков, закон §4.2).

Песочница задаётся ДО импорта тестируемых модулей: боевые `settings.json` и журнал
не пишутся — тесты получают копию настроек и свой журнал. Проверяющие пути читают
значение из `os.environ` (единый дом), а не конкурируют со своим литералом.

%TEMP% берётся ЯВНО из окружения, не через `tempfile.gettempdir()`: `TMPDIR`
указывает на `D:\PTC\CREO-LOCAL-SETUP\TEMP` и уводил песочницу с боевого %TEMP%
(ERROR 16.12.2026 «publish: не удалось обновить … test_plm.db»). Оригинальные
настройки — только чтение; запись — в копию песочницы.
"""
import os
import shutil
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TEMP_ROOT = os.environ.get("TEMP") or tempfile.gettempdir()
SANDBOX = os.path.join(TEMP_ROOT, "kilo", "pytest_plm")
os.makedirs(SANDBOX, exist_ok=True)

settings_copy = os.path.join(SANDBOX, "settings.json")
original = os.path.join(HERE, "settings", "settings.json")
if os.path.isfile(original):
    shutil.copy2(original, settings_copy)

os.environ["PLM_SETTINGS"] = settings_copy
os.environ["PLM_LOG"] = SANDBOX

# Единый дом temp: gettempdir() больше не уводит тестовые песочницы на TMPDIR (D:\PTC\...),
# тесты пишут только в %TEMP%.
os.environ["TMPDIR"] = TEMP_ROOT
