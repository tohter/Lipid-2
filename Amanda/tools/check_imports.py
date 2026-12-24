#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""СТАТИЧЕСКАЯ ПРОВЕРКА ИМПОРТОВ: каждый import разрешается в существующий модуль.

Зачем. GUI-тесты пропускаются без дисплея, и поломка в `ui/` тестами не
поймается. Перенос файлов в `archive/` ломает импорты молча. Этот инструмент
читает каждый `.py` в проекте (включая `ui/`, `tests/`, `tools/`), разбирает
`import` и `from ... import` по AST с учётом ОТНОСИТЕЛЬНЫХ импортов (level>0),
и для каждого проверяет, что целевой модуль существует одним из способов:

  * файл `pkg/mod.py` в корне проекта,
  * пакет `pkg/mod/__init__.py`,
  * модуль третьей стороны (импортируется по-настоящему, в изолированном
    подпроцессе, чтобы не тянуть побочные эффекты в свой процесс),
  * модуль из стандартной библиотеки.

`import x.y.z` в Python сначала импортирует `x`, затем `x.y`, затем `x.y.z`,
поэтому проверяется каждое звено цепочки.

Использование:
  python tools/check_imports.py            # проверить всё
  python tools/check_imports.py --quiet    # только сломанное и итог
  python tools/check_imports.py --list     # перечислить все проверенные импорты

Код возврата: 0 — всё разрешается, 1 — есть неразрешимые импорты.
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Родительский корень (LipidQwen): оттуда берутся общие модули `core.*`.
PARENT = os.path.dirname(ROOT)

# Папки, которые не содержат кода проекта.
# rusynonyms — сторонний распакованный архив-источник (textbooks/services/
# rusynonyms, там же,
# где дампы вики): его импорты к проекту отношения не имеют.
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules",
             "Wiki", ".mypy_cache", ".pytest_cache", "rusynonyms"}


def _local_exists(mod: str) -> bool:
    """Модуль проекта: файл или пакет в корне ROOT или в РОДИТЕЛЬСКОМ корне.

    Родительский корень важен: `teachers/teacher_wiki.py` и `lang/ru/lemma.py`
    зовут `core.*` (общие модули родительского LipidQwen), добавляя его в
    `sys.path` перед импортом (`build_wiki_index.py:440`). Проверка обязана
    видеть то же, что видит выполнение.
    """
    parts = mod.split(".")
    for base in (ROOT, PARENT):
        path = os.path.join(base, *parts)
        if (os.path.isfile(path + ".py")
                or os.path.isfile(os.path.join(path, "__init__.py"))):
            return True
    return False


def _third_party_ok(mod: str) -> bool:
    """Импортируется ли модуль в этом окружении (без побочных эффектов в нас)."""
    top = mod.split(".")[0]
    if top in sys.builtin_module_names:
        return True
    try:
        found = importlib.util.find_spec(top)
    except (ImportError, ValueError):
        # find_spec может бросить, если у пакета сломан __init__ — тогда пробуем
        # по-настоящему, отдельным процессом.
        found = None
    if found is not None:
        return True
    try:
        res = subprocess.run([sys.executable, "-c", f"import {top}"],
                             capture_output=True, timeout=60)
        return res.returncode == 0
    except (subprocess.SubprocessError, OSError):
        return False


def _module_names(path: str) -> list[str]:
    rel = os.path.relpath(path, ROOT)
    parts = rel[:-3].replace(os.sep, ".").split(".")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return parts


def _imports_of(tree: ast.AST, modname: str) -> list[tuple[str, int, bool]]:
    """Список (целевой модуль, строка, необязательный) для всех импортов файла.

    `необязательный` = импорт стоит в `try:` и рядом есть `except ImportError`.
    Такой импорт может не разрешаться — это штатный откат (razdel, core.morph).
    """
    guarded: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        catches_import = False
        for handler in node.handlers:
            names: list[str] = []
            if isinstance(handler.type, ast.Name):
                names = [handler.type.id]
            elif isinstance(handler.type, ast.Tuple):
                names = [e.id for e in handler.type.elts
                         if isinstance(e, ast.Name)]
            if {"ImportError", "ModuleNotFoundError", "Exception"} & set(names):
                catches_import = True
        if catches_import:
            for sub in ast.walk(node):
                if isinstance(sub, (ast.Import, ast.ImportFrom)):
                    guarded.add(id(sub))

    out: list[tuple[str, int, bool]] = []
    pkg = modname.rsplit(".", 1)[0] if "." in modname else ""
    for node in ast.walk(tree):
        opt = id(node) in guarded
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.append((alias.name, node.lineno, opt))
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg
                for _ in range(node.level - 1):
                    base = base.rsplit(".", 1)[0] if "." in base else ""
                if node.module:
                    target = (base + "." + node.module) if base else node.module
                    out.append((target, node.lineno, opt))
                    # from pkg import name — name может быть подмодулем
                    for alias in node.names:
                        if alias.name != "*":
                            out.append((target + "." + alias.name,
                                        node.lineno, opt))
                else:
                    for alias in node.names:
                        if alias.name != "*":
                            out.append(((base + "." + alias.name) if base
                                        else alias.name, node.lineno, opt))
            else:
                target = node.module or ""
                if target:
                    out.append((target, node.lineno, opt))
                    for alias in node.names:
                        if alias.name != "*":
                            out.append((target + "." + alias.name,
                                        node.lineno, opt))
    return out


def _resolve(mod: str, cache: dict[str, bool]) -> bool:
    """Разрешим ли модуль (любое звено цепочки отсутствует → нет)."""
    parts = mod.split(".")
    for i in range(1, len(parts) + 1):
        prefix = ".".join(parts[:i])
        if prefix in cache:
            if not cache[prefix]:
                return False
            continue
        if _local_exists(prefix):
            cache[prefix] = True
            continue
        # Последнее звено может быть не подмодулем, а ИМЕНЕМ внутри модуля
        # (`from core.morph import Morph`) — оно проверяется только если сам
        # модуль не нашёлся. Если родитель-модуль есть, имя считаем
        # существующим (иначе AST не отличит класс от подмодуля без импорта).
        if i == len(parts):
            parent = ".".join(parts[:-1])
            if parent and _local_exists(parent):
                cache[prefix] = True
                continue
            ok = _third_party_ok(mod)
        else:
            # промежуточное звено может быть не модулем, а атрибутом:
            # from os import path → os.path не модуль. Проверяем только
            # длину до последнего звена, поэтому начало цепочки обязано быть
            # модулем; но если это локальный пакет, звёздный атрибут может
            # быть подмодулем. Считаем разрешимым, если есть хоть что-то.
            ok = _local_exists(prefix) or _third_party_ok(prefix)
        cache[prefix] = ok
        if not ok:
            return False
    return True


# Известные опциональные импорты, которые НЕ обёрнуты в try на месте, но падение
# которых штатно ловит ВЫЗЫВАЮЩИЙ код. Формат: (файл, модуль) -> причина.
# Список намеренно короткий: каждый вход — с причиной, иначе чекер перестанет
# ловить настоящие поломки.
KNOWN_OPTIONAL = {
    ("lang/ru/segmenter.py", "razdel"):
        "внутри RazdelSegmenter.__init__; ImportError ловит get_segmenter() "
        "в режиме auto, явный выбор 'razdel' падает намеренно",
}


def _is_known_optional(rel: str, mod: str) -> str | None:
    for (path, target), why in KNOWN_OPTIONAL.items():
        if rel == path and (mod == target or mod.startswith(target + ".")):
            return why
    return None


def collect_files() -> list[str]:
    files = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name.endswith(".py"):
                files.append(os.path.join(dirpath, name))
    return sorted(files)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--quiet", action="store_true", help="только сломанное и итог")
    ap.add_argument("--list", action="store_true", help="перечислить все импорты")
    args = ap.parse_args()

    cache: dict[str, bool] = {}
    broken: list[tuple[str, int, str]] = []
    optional: list[tuple[str, int, str]] = []
    known_optional: list[tuple[str, int, str, str]] = []
    checked = 0
    files = collect_files()

    for path in files:
        rel = os.path.relpath(path, ROOT)
        try:
            tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
        except SyntaxError as exc:
            broken.append((rel, exc.lineno or 0, f"синтаксис: {exc.msg}"))
            continue
        modname = ".".join(_module_names(path))
        for target, lineno, opt in _imports_of(tree, modname):
            checked += 1
            if args.list:
                print(f"{rel}:{lineno}: {target}{'  (опц.)' if opt else ''}")
            if _resolve(target, cache):
                continue
            known = _is_known_optional(rel, target)
            if known is not None:
                known_optional.append((rel, lineno, target, known))
            elif opt:
                optional.append((rel, lineno, target))
            else:
                broken.append((rel, lineno, target))

    print(f"проверено файлов: {len(files)}")
    print(f"проверено импортов: {checked}")
    if optional:
        print(f"необязательные (в try/except ImportError, штатный откат): "
              f"{len(optional)}")
        seen = set()
        for rel, lineno, target in optional:
            top = target.split(".")[0]
            if not args.quiet and top not in seen:
                print(f"  {rel}:{lineno}: {target}")
                seen.add(top)
    if known_optional:
        print(f"известные опциональные (падение ловит вызывающий): "
              f"{len(known_optional)}")
        for rel, lineno, target, why in known_optional:
            print(f"  {rel}:{lineno}: {target} — {why}")
    if broken:
        print(f"НЕ РАЗРЕШАЕТСЯ: {len(broken)}")
        for rel, lineno, target in broken:
            print(f"  {rel}:{lineno}: {target}")
        return 1
    print("все обязательные импорты разрешаются: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
