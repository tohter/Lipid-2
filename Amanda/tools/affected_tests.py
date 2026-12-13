#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""СЕЛЕКТОР ЗАТРОНУТЫХ ТЕСТОВ: изменённый файл -> какие тестовые файлы гонять.

Зачем. Полный прогон — 3,5 минуты, и 72 % этого времени уходит на два теста
(`test_scale_1m` — миллион сущностей, `test_candidate_integrity` — весь корпус
`nauka`), которые к правке в `lang/ru/*` отношения не имеют. В рабочем цикле
достаточно гонять то, что правка действительно задела.

Как строится граф.
  1. **Импорты.** AST каждого `.py`, с относительными импортами (level>0).
     Ребро "тестовый файл -> модуль проекта" строится по транзитивному
     замыканию: если тест импортирует `teachers.train_text`, а тот импортирует
     `lang.ru.frames`, то правка в `lang.ru.frames` тоже задевает этот тест.
  2. **Данные и конфигурации.** Явная таблица `DATA_TESTS`: файл данных или
     таблица рамок -> тесты, которые его читают. Автоматически такое ребро не
     вывести (путь собирается в строке), поэтому таблица ведётся руками.

Порог центральности. Модуль, затрагивающий больше `CENTRAL_THRESHOLD` тестовых
файлов, считается центральным: правка в нём расширяет прогон до полного набора.
Это не перестраховка — при 16 затронутых файлах из 50 гонять половину значит
гадать, что ещё сломалось.

Запуск:
  python tools/affected_tests.py                    # относительно base-ветки
  python tools/affected_tests.py --base main
  python tools/affected_tests.py --files a.py b.py  # явный список (для тестов)
  python tools/affected_tests.py --list-modules     # таблица модулей

Код возврата 0 всегда: инструмент только печатает список для run_tests.py.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARENT = os.path.dirname(ROOT)

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules",
             "Wiki", "archive", "tests/archive", ".mypy_cache",
             ".pytest_cache"}

# Модуль, затрагивающий больше стольких тестовых файлов, — центральный.
# Порог взят из графа фазы 0 задания 5 (reports/INVENTORY.md, раздел 6):
# teachers.train_text 16, teachers.amanda_writer 15, simulate 14,
# engine.store 10 — далее резкий спад до 7.
CENTRAL_THRESHOLD = 10

# Тесты, которые читают файл данных или конфигурацию. Путь собирается в
# строке, поэтому AST-графа недостаточно. Значение None = ВСЕ тесты
# (глобальный эталон вроде базы).
DATA_TESTS: dict[str, list[str] | None] = {
    # языковые таблицы и правила
    "lang/ru/frames.py": ["tests/test_frames.py", "tests/test_link_verbs.py",
                          "tests/test_modality.py",
                          "tests/test_teacher_science.py",
                          "tests/test_encyclopedic_mode.py"],
    "lang/ru/link_verbs.py": ["tests/test_link_verbs.py"],
    "lang/ru/service_words.py": ["tests/test_pilot_hygiene.py",
                                 "tests/test_teacher_science.py"],
    "lang/ru/meta_words.py": ["tests/test_pilot_hygiene.py",
                              "tests/test_teacher_science.py"],
    "lang/ru/label_words.py": ["tests/test_labels.py"],
    "lang/ru/negation.py": ["tests/test_negation.py",
                            "tests/test_pilot_hygiene.py"],
    "lang/ru/frames_policy.py": ["tests/test_pilot_hygiene.py"],
    "lang/ru/hearst_patterns.py": ["tests/test_hearst.py",
                                   "tests/test_hearst_metrics.py"],
    "lang/ru/segmenter.py": ["tests/test_segmenter.py"],
    "lang/ru/lemma.py": ["tests/test_segmenter.py",
                         "tests/test_wiki_index.py"],
    "lang/ru/question_ir.py": ["tests/test_question_verification.py"],
    "lang/ru/question_verify.py": ["tests/test_question_verification.py"],
    "lang/ru/gui_text.py": ["tests/test_ui_presenter.py", "tests/test_ui_window.py"],
    # конфигурации
    "data/sleep_config.json": ["tests/test_sleep.py", "tests/test_sleep_gold.py",
                               "tests/test_sleep_verify.py",
                               "tests/test_router.py"],
    "data/role_config.json": ["tests/test_roles.py"],
    "data/wiki_config.json": ["tests/test_wiki_index.py",
                              "tests/test_wiki_corpus.py"],
    # эталоны
    "tests/heldout/sleep_gold.json": ["tests/test_sleep_gold.py"],
    "tests/heldout/hearst_cases.json": ["tests/test_hearst.py"],
    "tests/heldout/parents_gold.json": ["tests/test_teacher_science.py",
                                        "tests/test_candidate_integrity.py"],
    "tests/golden_snapshot.py": ["tests/test_golden_equal.py"],
    # глобальные эталоны: их читает большинство тестов через движок
    "data/lipid_base.json": None,
    "tests/golden/before.json": ["tests/test_golden_equal.py"],
}


def _skip(path: str) -> bool:
    parts = path.split(os.sep)
    return any(p in SKIP_DIRS for p in parts)


def collect() -> dict[str, str]:
    """Карта имя_модуля -> путь файла."""
    out: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(ROOT):
        rel_dir = os.path.relpath(dirpath, ROOT)
        if _skip(rel_dir if rel_dir != "." else ""):
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if not name.endswith(".py"):
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, ROOT)
            parts = rel[:-3].split(os.sep)
            if parts[-1] == "__init__":
                parts = parts[:-1]
            if parts:
                out[".".join(parts)] = rel
    return out


def _imports(path: str) -> set[str]:
    """Все модули, которые файл импортирует (включая относительные)."""
    try:
        tree = ast.parse(open(path, encoding="utf-8").read())
    except (SyntaxError, OSError):
        return set()
    parts = os.path.relpath(path, ROOT)[:-3].split(os.sep)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    mod = ".".join(parts)
    pkg = mod.rsplit(".", 1)[0] if "." in mod else ""
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg
                for _ in range(node.level - 1):
                    base = base.rsplit(".", 1)[0] if "." in base else ""
                target = (base + "." + node.module) if (base and node.module) \
                    else (base or node.module or "")
                if target:
                    out.add(target)
                for alias in node.names:
                    if alias.name != "*" and target:
                        out.add(target + "." + alias.name)
            elif node.module:
                out.add(node.module)
                for alias in node.names:
                    if alias.name != "*":
                        out.add(node.module + "." + alias.name)
    return out


def _matches(imp: str, mod: str) -> bool:
    """Импорт `imp` действительно загружает модуль `mod`.

    `import a.b.c` загружает a, a.b и a.b.c — поэтому импорт может быть
    КОРОЧЕ модуля (он загружает его как часть цепочки): `imp` — префикс `mod`.
    Обратное НЕВЕРНО: импорт `lang.ru.frames` НЕ загружает `lang.ru.negation`.
    Без этого различия замыкание раздувается: любой модуль пакета `lang.ru`
    начинает «затрагивать» все тесты пакета.
    """
    return imp == mod or mod.startswith(imp + ".")


def build_graph() -> tuple[dict[str, set[str]], dict[str, str]]:
    """-> (модуль -> тесты, которые его транзитивно используют; модуль -> путь).

    Строим рёбра «A импортирует B» в графе импортов, затем для каждого модуля
    M идём по рёбрам В ОБРАТНУЮ сторону: кто импортирует M, кто импортирует
    этого — и собираем все тестовые файлы, до которых дошли.
    """
    modules = collect()
    tests = {m: p for m, p in modules.items() if m.startswith("tests.")}
    # Пакеты (__init__.py) не участвуют в графе как ЦЕЛИ: импорт `from pkg import x`
    # загружает x, а не «весь пакет». Иначе любой модуль пакета замыкается
    # через пакет на все тесты, которые читают соседний модуль.
    packages = {m for m, p in modules.items()
                if p.endswith(os.path.join("__init__", "")[:-1] + ".py")}

    # импортирует: модуль -> множество модулей, которые он импортирует
    imports_of: dict[str, set[str]] = {}
    for m, path in modules.items():
        raw = _imports(path)
        # `from lang.ru import frames` даёт и «lang.ru», и «lang.ru.frames».
        # Голый пакет отбрасываем: он означает лишь «лежит в этой папке», а не
        # «загружает все её модули». Иначе правка в любом модуле пакета
        # задела бы всех, кто читает любой другой модуль той же папки.
        precise = {i for i in raw
                   if (i in modules and not os.path.exists(
                           os.path.join(ROOT, *i.split("."), "__init__.py")))
                   or not any(o.startswith(i + ".")
                              for o in raw if o != i)}
        found: set[str] = set()
        for imp in precise:
            for other in modules:
                if other in packages:
                    continue
                if imp == other:
                    found.add(other)
                    continue
                # `import a.b` (целиком) означает «загружает a и a.b»:
                # импорт может быть ДЛИННЕЕ модуля.
                if imp.startswith(other + "."):
                    found.add(other)
        imports_of[m] = found

    # обратные рёбра: модуль -> кто его импортирует
    imported_by: dict[str, set[str]] = {m: set() for m in modules}
    for m, imps in imports_of.items():
        for target in imps:
            imported_by[target].add(m)

    affected: dict[str, set[str]] = {m: set() for m in modules}
    for m in modules:
        seen: set[str] = set()
        stack = [m]
        while stack:
            cur = stack.pop()
            for user in imported_by.get(cur, ()):
                if user in seen:
                    continue
                seen.add(user)
                stack.append(user)
        affected[m] = {modules[u] for u in seen if u in tests}
    return affected, modules


def changed_files(base: str) -> list[str]:
    """Изменённые относительно base файлы (плюс неотслеживаемые)."""
    out: list[str] = []
    for args in (["diff", "--name-only", base],
                 ["ls-files", "--others", "--exclude-standard"]):
        try:
            res = subprocess.run(["git"] + args, cwd=ROOT,
                                 capture_output=True, text=True, timeout=60)
        except (subprocess.SubprocessError, OSError):
            continue
        for line in res.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            # git может отдавать пути относительно родительского корня
            if line.startswith("Amanda/"):
                line = line[len("Amanda/"):]
            out.append(line)
    return sorted(set(out))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", default="main")
    ap.add_argument("--files", nargs="*", help="явный список изменённых файлов")
    ap.add_argument("--list-modules", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    affected, modules = build_graph()

    if args.list_modules:
        ranked = sorted(((len(v), k) for k, v in affected.items()), reverse=True)
        for n, m in ranked:
            if n:
                mark = " ЦЕНТРАЛЬНЫЙ" if n > CENTRAL_THRESHOLD else ""
                print(f"{n:3d}  {m}{mark}")
        return 0

    files = args.files if args.files is not None else changed_files(args.base)
    if not files:
        print("изменённых файлов нет")
        if args.json:
            print(json.dumps({"tests": [], "full": False}))
        return 0

    # Карта путь -> модуль (в том числе для файлов данных)
    path_to_mod = {p.replace(os.sep, "/"): m for m, p in modules.items()}

    selected: set[str] = set()
    full = False
    reasons: list[str] = []

    for raw in files:
        rel = raw.replace("\\", "/").lstrip("./")
        if rel.startswith("Amanda/"):
            rel = rel[len("Amanda/"):]
        mod = path_to_mod.get(rel)

        # тест изменён сам — гоняем его
        if rel.startswith("tests/test_") and rel.endswith(".py"):
            selected.add(rel)
            reasons.append(f"{rel}: изменённый тест")
            continue

        # файл данных
        if rel in DATA_TESTS:
            tests = DATA_TESTS[rel]
            if tests is None:
                full = True
                reasons.append(f"{rel}: глобальный эталон -> полный набор")
            else:
                selected.update(t for t in tests if os.path.exists(
                    os.path.join(ROOT, t)))
                reasons.append(f"{rel}: файл данных -> {len(tests)} тестов")
            continue

        if mod is None:
            reasons.append(f"{rel}: не модуль Python и не в таблице данных")
            continue

        n = len(affected.get(mod, set()))
        if n > CENTRAL_THRESHOLD:
            full = True
            reasons.append(f"{rel}: ЦЕНТРАЛЬНЫЙ модуль ({n} тестовых файлов) "
                           f"-> полный набор")
        elif n:
            selected.update(affected[mod])
            reasons.append(f"{rel}: модуль {mod} -> {n} тестовых файлов")
        else:
            reasons.append(f"{rel}: модуль {mod} не задет ни одним тестом")

    tests = sorted(selected)
    if args.json:
        print(json.dumps({"tests": tests, "full": full, "reasons": reasons},
                         ensure_ascii=False, indent=1))
        return 0
    if not args.quiet:
        for r in reasons:
            print(f"  {r}")
        print()
    print(f"тестовых файлов: {len(tests)}"
          + ("  -> ПОЛНЫЙ НАБОР" if full else ""))
    for t in tests:
        print(t)
    return 0


if __name__ == "__main__":
    sys.exit(main())
