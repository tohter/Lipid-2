#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""СТРАЖ ХАРДКОДА: в рабочем коде нет слов предметной области и ID-магии.

Зачем. Учитель и понималка обязаны брать слова предметной области из ДАННЫХ
(текст, база), а не из кода. Один раз захардкоженное слово («кошка», «ядро»)
превращает «движок смысла» в набор подсказок и убивает саму идею обучения.
Аудит `tools/audit_hardcode.py` печатал список, но не валил тесты — хардкод
мог просочиться незамеченным. Этот тест делает список обязательным.

Что допускается (белый список — по СВОЙСТВУ, а не по номерам строк):
  - докстринги: аудит их не считает (это текст для человека, не данные);
  - демо-примеры в `if __name__ == "__main__":` и значения по умолчанию CLI —
    это витрина, а не обучающие данные;
  - типовые примеры в промптах моделей (teacher1.py) — это инструкция модели,
    а не знание движка;
  - числовые константы — если это НЕ ID сущности, а арифметика/маска/лимит.

Если появилась НОВАЯ находка — тест падает и перечисляет её. Тогда решение
принимается явно: либо слово уходит в данные, либо находка обоснованно
добавляется в белый список ниже (с причиной).
"""
import ast
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import audit_hardcode as audit  # noqa: E402


# ── Белый список текущих находок ────────────────────────────────────────────
# Ключ — "относительный/путь.py:строка:краткий_маркер". Проверяем по пути и
# маркеру, НЕ по абсолютному номеру строки: переезд строки из-за правки выше
# не должен ломать страж (иначе он станет шумом и его отключат).
#
# Каждая запись — осознанное решение с причиной.
_ALLOWED = {
    # Числовые константы: это НЕ ID сущности, а арифметика/маски/лимиты.
    ("engine/compiler.py", "числовой ID 32767"): "маска 0x7FFF для кода ребра",
    ("engine/ir.py", "числовой ID 32768"): "STORY_MARK = 0x8000 (константа)",
    ("engine/store.py", "числовой ID 1000"): "старт счётчика next_id",
    ("engine/store.py", "числовой ID 10000"): "hash(name) % 10000",
    ("teachers/amanda_writer.py", "числовой ID 6110"): "_ID_START счётчика",
    ("teachers/teacher1.py", "числовой ID 4000"): "max_tokens по умолчанию",
    ("teachers/teacher_wiki.py", "числовой ID 1500"): "длина среза текста",
    ("teachers/teacher_wiki.py", "числовой ID 2000"): "длина среза текста",
    # Пример-текст в блоке __main__ (витрина, не обучающие данные).
    ("simulate.py", "слово 'кошка'"): "демо-текст в __main__",
    ("teachers/teacher_wiki_amanda.py", "слово 'дождь'"): "дефолт CLI в __main__",
    # Значения по умолчанию CLI и примеры в промптах (не данные движка).
    ("teachers/teacher1.py", "слово 'кошка'"): "дефолт run_agent / пример промпта",
    # Реестр отношений: description = смысловое имя связи, не данные предметки.
    ("engine/relations.py", "слово 'доверие'"): "description отношения REL_TRUST",
    ("engine/relations.py", "слово 'предательство'"): "description REL_BETRAYAL",
    ("engine/relations.py", "слово 'агрессия'"): "description REL_AGGRESSION",
    # UI-подсказка: весь русский текст по архитектуре живёт в lang/.
    ("lang/ru/gui_text.py", "слово 'кошка'"): "подсказка UI (языковой слой)",
}


def _relpath(p: Path) -> str:
    try:
        return str(Path(p).resolve().relative_to(ROOT)).replace(os.sep, "/")
    except ValueError:
        return str(p)


def _collect_findings():
    """Все находки аудита как (путь, маркер) + полная строка для отчёта."""
    dirs = [ROOT / "engine", ROOT / "lang", ROOT / "teachers"]
    files = [ROOT / "simulate.py"]
    findings = []
    for d in dirs:
        s, n = audit.audit_directory(d)
        findings.extend(s + n)
    for f in files:
        if f.exists():
            s, n = audit.audit_file(f)
            findings.extend(s + n)

    parsed = []
    for line in findings:
        # формат: "<абс.путь>:<строка>: <сообщение>"
        path_part, _, msg = line.partition(": ")
        rel = _relpath(Path(path_part.rsplit(":", 1)[0]))
        parsed.append((rel, msg, line))
    return parsed


def _match_allowed(rel: str, msg: str):
    """Ищем маркер в белом списке по (путь, начало сообщения)."""
    for (apath, amarker), reason in _ALLOWED.items():
        if apath == rel and msg.startswith(amarker):
            return reason
    return None


class TestNoHardcode(unittest.TestCase):
    """Рабочий код не содержит предметных слов и ID-магии сверх белого списка."""

    def test_no_new_hardcode(self):
        unexpected = []
        for rel, msg, line in _collect_findings():
            if _match_allowed(rel, msg) is None:
                unexpected.append(line)
        if unexpected:
            self.fail(
                "Появился НОВЫЙ хардкод (слово предметной области или ID-магия).\n"
                "Решение явное: слово — в данные (текст/база), либо добавь запись\n"
                "в _ALLOWED в tests/test_no_hardcode.py с причиной.\n\n"
                + "\n".join(f"  {u}" for u in unexpected))

    def test_audit_runs(self):
        """Аудит вообще находит файлы (защита от «тихо прошло»)."""
        findings = _collect_findings()
        self.assertGreater(len(findings), 0,
                           "аудит не вернул ни одной находки — проверь пути")


if __name__ == "__main__":
    unittest.main()
