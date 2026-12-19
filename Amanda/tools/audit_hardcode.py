#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
АУДИТ ХАРДКОДА: поиск слов предметной области и числовых ID в коде.

Проверяет файлы в engine/, lang/, simulate.py, teachers/ на:
  1. Строковые литералы со словами предметной области (не служебные слова)
  2. Числовые ID сущностей (0x01-0xFF в контексте REL, или конкретные числа)

Исключения (допустимо в коде):
  - Служебные слова языка (предлоги, союзы, частицы)
  - Грамматические категории (части речи, падежи)
  - REL-константы в engine/ir.py (это реестр отношений)
  - Таблицы языковых рамок (link_verbs.py) — пока не мигрированы

Запуск:
  python tools/audit_hardcode.py [--verbose]
"""
import os
import re
import sys
import ast
from pathlib import Path
from typing import Set, List, Tuple

# Служебные слова языка (допустимы в коде).
# Аудит 19.12.2026: единый источник — lang/ru/prepositions.py.
# Раньше здесь лежала вторая копия предлогов-союзов-частиц; теперь
# база взята ОТТУДА (PREPOSITIONS), а сверху — то, что нужно только
# аудиту (вопросительные слова, тех.идентификаторы), чего нет в языке.
import sys as _sys
from pathlib import Path as _Path

_root = _Path(__file__).resolve().parent.parent
if str(_root) not in _sys.path:
    _sys.path.insert(0, str(_root))
from lang.ru.prepositions import PREPOSITIONS as _LANG_PREPOSITIONS  # noqa: E402

SERVICE_WORDS = set(_LANG_PREPOSITIONS) | {
    # местоимения, которых нет в списке предлогов
    "я", "ты", "мы", "вы", "его", "её", "их", "себя", "свой",
    "ей", "им",
    # вопросительные слова
    "кто", "куда", "откуда", "когда", "как", "почему", "зачем",
    "какой", "какая", "какое", "какие", "чей", "сколько",
    # служебные глаголы
    "быть", "есть", "стать", "являться", "может", "могут", "умеет",
    # общие слова (не предметная область)
    "слово", "поле", "значение", "тип", "код", "имя", "id", "rel",
    "entity", "synapse", "box", "trigger", "publicity",
    # технические
    "true", "false", "none", "null", "int", "str", "list", "dict",
    "open", "read", "write", "close", "load", "save",
}

# Языковые ресурсы: файлы, где списки слов — это ЯЗЫК, а не предметная
# область. Аудит их знает и не считает находками, но требует причины.
LANGUAGE_RESOURCE_FILES = {
    "lang/ru/hearst_patterns.py":
        "языковой ресурс шаблонов Хёрст (служебные слова, не предметка)",
}

# Слова предметной области из тестов и nauka.txt (для примера)
DOMAIN_WORDS_SAMPLE = {
    "кошка", "канарейка", "светофор", "автомобиль", "дождь", "огонь",
    "пожар", "клетка", "ядро", "фотосинтез", "глюкоза", "трение",
    "доверие", "предательство", "агрессия", "секрет",
}


def extract_string_literals(filepath: Path) -> List[Tuple[int, str]]:
    """Извлечь все строковые литералы из Python-файла.

    Докстринги и модульные комментарии (строковое выражение-документация)
    в список НЕ попадают: это текст для человека, а не исполняемые данные,
    которые учитель мог бы принять за знание.
    """
    try:
        with open(filepath, encoding="utf-8") as f:
            source = f.read()
        tree = ast.parse(source)
    except Exception as e:
        return [(0, f"ERROR: {e}")]

    # Собираем узлы-докстринги (первое выражение модуля/класса/функции).
    doc_nodes = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            body = getattr(node, "body", None) or []
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                doc_nodes.add(id(body[0].value))

    literals = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in doc_nodes:
                continue  # докстринг — не данные
            literals.append((node.lineno, node.value))
        elif isinstance(node, ast.JoinedStr):
            # f-строки: извлекаем строковые части
            for value in node.values:
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    literals.append((node.lineno, value.value))
    return literals


def extract_numeric_ids(filepath: Path) -> List[Tuple[int, int]]:
    """Извлечь числовые литералы, похожие на ID сущностей.

    Числа в диапазоне ID (1000–99999) — кандидаты. Но не всякое такое число
    есть ID: размеры кэшей (`maxsize=8192` у `lru_cache`) — это объём памяти,
    а не идентификатор сущности. Такие числа пропускаем.
    """
    try:
        with open(filepath, encoding="utf-8") as fh:
            source = fh.read()
        tree = ast.parse(source)
    except Exception:
        return []

    ids = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, int)):
            continue
        # Ищем числа в диапазоне ID сущностей (1000-9999 обычно)
        if not (1000 <= node.value <= 99999):
            continue
        ids.append((node.lineno, node.value))

    # Размеры кэшей в аргументах — не ID: гасим позиции `maxsize=`.
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "maxsize":
            if isinstance(node.value, ast.Constant):
                skip.add((node.value.lineno, node.value.value))
    if skip:
        ids = [p for p in ids if p not in skip]
    return ids


def _relative_path(filepath: Path) -> str:
    root = Path(__file__).resolve().parent.parent
    try:
        return str(Path(filepath).resolve().relative_to(root)).replace(os.sep, "/")
    except ValueError:
        return str(filepath)


def audit_file(filepath: Path, verbose: bool = False) -> Tuple[List[str], List[str]]:
    """Аудит одного файла. Возвращает (string_findings, numeric_findings)."""
    rel = _relative_path(filepath)
    if rel in LANGUAGE_RESOURCE_FILES:
        if verbose:
            print(f"{rel}: языковой ресурс — {LANGUAGE_RESOURCE_FILES[rel]}")
        return [], []

    string_findings = []
    numeric_findings = []
    
    literals = extract_string_literals(filepath)
    for lineno, s in literals:
        # Ищем слова предметной области в строках
        words = re.findall(r'[а-яё]{3,}', s.lower())
        for w in words:
            if w in DOMAIN_WORDS_SAMPLE and w not in SERVICE_WORDS:
                string_findings.append(f"{filepath}:{lineno}: слово '{w}' в {s[:50]!r}")
    
    ids = extract_numeric_ids(filepath)
    for lineno, num in ids:
        numeric_findings.append(f"{filepath}:{lineno}: числовой ID {num}")
    
    return string_findings, numeric_findings


def audit_directory(dirpath: Path, verbose: bool = False) -> Tuple[List[str], List[str]]:
    """Аудит всех Python-файлов в директории."""
    all_strings = []
    all_numbers = []
    
    if not dirpath.exists():
        return all_strings, all_numbers
    
    for pyfile in dirpath.rglob("*.py"):
        if "__pycache__" in str(pyfile):
            continue
        s, n = audit_file(pyfile, verbose)
        all_strings.extend(s)
        all_numbers.extend(n)
    
    return all_strings, all_numbers


def main():
    verbose = "--verbose" in sys.argv or "-v" in sys.argv
    
    root = Path(__file__).parent.parent
    dirs_to_audit = [
        root / "engine",
        root / "lang",
        root / "teachers",
    ]
    files_to_audit = [
        root / "simulate.py",
    ]
    
    total_strings = []
    total_numbers = []
    
    for d in dirs_to_audit:
        s, n = audit_directory(d, verbose)
        total_strings.extend(s)
        total_numbers.extend(n)
    
    for f in files_to_audit:
        if f.exists():
            s, n = audit_file(f, verbose)
            total_strings.extend(s)
            total_numbers.extend(n)
    
    print("=" * 60)
    print("АУДИТ ХАРДКОДА")
    print("=" * 60)
    print(f"\nСтроковых литералов со словами предметной области: {len(total_strings)}")
    for line in total_strings[:20]:
        print(f"  {line}")
    if len(total_strings) > 20:
        print(f"  ... и ещё {len(total_strings) - 20}")
    
    print(f"\nЧисловых ID сущностей: {len(total_numbers)}")
    for line in total_numbers[:20]:
        print(f"  {line}")
    if len(total_numbers) > 20:
        print(f"  ... и ещё {len(total_numbers) - 20}")
    
    print("\n" + "=" * 60)
    print(f"ИТОГО находок: {len(total_strings) + len(total_numbers)}")
    print("=" * 60)
    
    return len(total_strings) + len(total_numbers)


if __name__ == "__main__":
    sys.exit(0 if main() == 0 else 1)
