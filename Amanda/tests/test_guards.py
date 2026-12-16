# -*- coding: utf-8 -*-
"""СТРАЖИ ПРОЕКТА: хардкод и импорты.

Оба стража — не про логику, а про правила хозяина:
  • никаких слов предметной области в коде движка (русские списки живут в
    `lang/ru/` или в `data/*.json`);
  • все обязательные импорты разрешаются (нет мёртвых ссылок на удалённые
    модули).

Числа — базовая линия 16.12.2026. Уменьшилась — молодец; выросла — стоп.
"""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable

MAX_HARDCODE = 10


def _run(script, *args):
    return subprocess.run([PY, os.path.join(ROOT, "tools", script), *args],
                          cwd=ROOT, capture_output=True, text=True,
                          timeout=300)


def test_hardcode_audit_does_not_grow():
    # rc=1 у аудита означает «находки есть» — это не ошибка запуска
    r = _run("audit_hardcode.py")
    tail = [l for l in r.stdout.splitlines() if "ИТОГО находок" in l]
    assert tail, r.stdout[-500:]
    n = int(tail[-1].split(":")[-1])
    assert n <= MAX_HARDCODE, (
        "хардкода стало %d (было %d):\n%s" % (n, MAX_HARDCODE, r.stdout[-2000:]))


def test_imports_resolve():
    r = _run("check_imports.py", "--quiet")
    assert r.returncode == 0, (r.stdout + r.stderr)[-1500:]
