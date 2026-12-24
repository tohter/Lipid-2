# -*- coding: utf-8 -*-
"""Общая настройка тестов Amanda (задание 5, фаза 1).

1. **Офлайн по умолчанию.** Один тест (`test_teacher_cell_nucleus::
   test_kletka_is_biological`) ходил за определениями в Википедию: 36,6 с
   вместо 6,9 с, и результат зависел от сети. Правило задания: сеть в тестах
   выключена, включается явно `AMANDA_OFFLINE=0`. Сеть отключается ДО импорта
   `teachers.lexicon` — флаг читается при загрузке модуля.

2. **Дорогие объекты — один раз на сеанс.** Морфология (pymorphy3) и
   RuWordNet уже кэшируются в своих модулях (`_MORPH`, `_RWN`), поэтому
   повторной загрузки нет; проверено ≤диноми при прогоне (файл
   `test_teacher_cell_nucleus.py` офлайн — 6,9 с). Отдельная session-фикстура
   не нужна: тесты создают `TextTeacher` в `setUp`, а тяжёлое состояние живёт
   в модульном кэше. Эта точка — место для такой фикстуры, если появится
   объект, который кэш не покрывает.

Ставится ДО любых импортов проекта: `conftest.py` грузится pytest раньше
всех тестовых модулей.
"""
import os
import sys

# 1. Офлайн по умолчанию (явно включается AMANDA_OFFLINE=0).
if os.environ.get("AMANDA_OFFLINE", "1").strip() not in ("0", "false", "no"):
    os.environ["AMANDA_OFFLINE"] = "1"

# 1b. Тесты герметичны к выбору рабочей базы: фоновый AMANDA_BASE из
# оболочки не должен протекать в simulate.DATA (иначе тесты, привязанные
# к дефолтной базе, начнут падать при запуске pytest с этой переменной).
# Тестам, которым нужна другая база, она выставляется явно через simulate.DATA.
os.environ.pop("AMANDA_BASE", None)

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# 2. Дисплей: GUI-тесты без DISPLAY пропускаются сами (skipUnless), но
# предупредим в итоговом отчёте, чтобы «пропущено» не выглядело как «прошло».
if not os.environ.get("DISPLAY"):
    os.environ.setdefault("AMANDA_NO_DISPLAY", "1")


def pytest_report_header(config):
    offline = os.environ.get("AMANDA_OFFLINE") == "1"
    display = "есть" if os.environ.get("DISPLAY") else "нет (GUI пропускаются)"
    return [f"Amanda: офлайн={offline}, дисплей {display}"]
