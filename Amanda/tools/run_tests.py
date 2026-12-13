#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ТРИ УРОВНЯ ТЕСТИРОВАНИЯ: smoke | affected | full.

Зачем уровни. Полный прогон — 3,5 минуты, и 72 % этого времени уходит на
`test_scale_1m` (миллион сущностей) и `test_candidate_integrity` (весь корпус
`nauka`). При правке одного листового модуля они не нужны. Отсюда три уровня:

  smoke     ≤45 с. Импорт всех модулей, золотой снимок, audit_hardcode,
            базовые тесты хранилища. Тяжёлые исключены.
            Когда: после каждой мелкой правки.
  affected  ≤90 с. Тесты, которые задевает правка (git diff против base-ветки),
            по графу tools/affected_tests.py. Если изменён ЦЕНТРАЛЬНЫЙ модуль
            (затрагивает больше CENTRAL_THRESHOLD тестовых файлов) — уровень
            сам расширяется до full.
            Когда: рабочий цикл.
  full      Весь набор, кроме bench. Один раз перед отчётом фазы.

Оболочка ничего не решает сама: выбор тестов — в tools/affected_tests.py,
маркеры — в pytest.ini, здесь только порядок и учёт времени.

Запуск:
  python tools/run_tests.py --tier smoke
  python tools/run_tests.py --tier affected [--base main]
  python tools/run_tests.py --tier full [--with-bench]

Код возврата: код pytest (0 — зелёный).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
PYTHON = sys.executable

# Маркеры, которые исключаются из уровня. bench — отдельным флагом в full,
# gui — без дисплея всё равно пропустится, но и запускать его в smoke нечего.
_SMOKE_FILES = [
    "tests/test_golden_equal.py",
    "tests/test_no_hardcode.py",
    "tests/test_store.py",
    "tests/test_contract.py",
    "tests/test_engine_neutral.py",
]
_SMOKE_EXCLUDE = "not (slow or integration or bench or gui or network)"


def _run(cmd: list[str], env: dict | None = None) -> tuple[int, float]:
    started = time.time()
    print("$ " + " ".join(cmd), flush=True)
    res = subprocess.run(cmd, cwd=ROOT, env=env)
    return res.returncode, time.time() - started


def _pytest_args(markers: str | None, files: list[str] | None) -> list[str]:
    """Аргументы pytest. Маркер передаётся ДВУМЯ элементами: -m и выражение."""
    args = [PYTHON, "-m", "pytest"]
    if markers:
        args += ["-m", markers]
    if files:
        args += list(files)
    return args


def smoke() -> int:
    env = dict(os.environ, AMANDA_OFFLINE="1")
    total = 0.0
    # 1) импорт всех модулей
    code, dt = _run([PYTHON, os.path.join(TOOLS, "check_imports.py"), "--quiet"],
                    env=env)
    total += dt
    if code != 0:
        print(f"smoke: импорты сломаны ({dt:.1f} с)", file=sys.stderr)
        return code
    # 2) базовые тесты
    files = [f for f in _SMOKE_FILES if os.path.exists(os.path.join(ROOT, f))]
    code, dt = _run(_pytest_args(_SMOKE_EXCLUDE, files), env=env)
    total += dt
    print(f"\nsmoke: {dt:.1f} с (всего с проверкой импортов {total:.1f} с)")
    return code


def affected(base: str, files: list[str] | None = None) -> int:
    env = dict(os.environ, AMANDA_OFFLINE="1")
    cmd = [PYTHON, os.path.join(TOOLS, "affected_tests.py"),
           "--base", base, "--json"]
    if files:
        cmd += ["--files"] + list(files)
    res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                         env=env)
    raw = res.stdout.strip().splitlines()
    payload: dict = {}
    for line in reversed(raw):
        line = line.strip()
        if line.startswith("{"):
            start = res.stdout.index(line)
            payload = json.loads(res.stdout[start:])
            break
    if not payload:
        print("affected: селектор не дал результата\n" + res.stdout,
              file=sys.stderr)
        return 2
    if payload.get("full"):
        print("affected: изменён центральный модуль -> полный набор\n")
        for r in payload.get("reasons", []):
            print("  " + r)
        print()
        return full(with_bench=False)
    tests = payload.get("tests", [])
    for r in payload.get("reasons", []):
        print("  " + r)
    if not tests:
        print("\naffected: подходящих тестов нет (правка вне графа)")
        return 0
    print()
    # `gui` не гоняем ни в одном тире: `affected` тянет test_ui_window
    # напрямую по имени файла, маркер его не отсекает.
    code, dt = _run(_pytest_args("not gui", tests), env=env)
    print(f"\naffected: {dt:.1f} с, файлов {len(tests)}")
    return code


def full(with_bench: bool) -> int:
    env = dict(os.environ, AMANDA_OFFLINE="1")
    # `gui` — живые окна tkinter. По умолчанию НЕ гоняем: они выскакивают
    # поверх работы Виктора. Включаются только явным `-m gui`.
    markers = "not gui" if with_bench else "not bench and not gui"
    code, dt = _run(_pytest_args(markers, None), env=env)
    print(f"\nfull: {dt:.1f} с" + (" (с bench)" if with_bench else " (без bench)"))
    return code


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tier", choices=("smoke", "affected", "full"),
                    required=True)
    ap.add_argument("--base", default="main")
    ap.add_argument("--files", nargs="*",
                    help="явный список изменённых файлов (иначе git diff)")
    ap.add_argument("--with-bench", action="store_true")
    args = ap.parse_args()

    if args.tier == "smoke":
        return smoke()
    if args.tier == "affected":
        return affected(args.base, args.files)
    return full(args.with_bench)


if __name__ == "__main__":
    sys.exit(main())
