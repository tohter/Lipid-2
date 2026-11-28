#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ДВИЖОК НЕЙТРАЛЕН: box_handler.py ссылается только на данные.

Проверки БЕЛЫМ списком вместо чёрного:
  1. Нет строковых литералов с кириллицей вне докстрингов.
  2. Имена отношений (REL_*) в коде движка — только из ir.REL
     (белый список = словарь данных; движок не изобретает своих).
  3. Нет шестнадцатеричных опкодов (0x15 и т.п.) — только имена из ir.REL.
  4. Ветвление по kind допустимо ТОЛЬКО для набора {"emotion", "knowledge"}.
"""
import ast
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BH = os.path.join(ROOT, "engine", "box_handler.py")

CYRILLIC = re.compile(r"[\u0400-\u04FF]")
ALLOWED_KIND = {"emotion", "knowledge"}


def _allowed_rel_names():
    """Белый список имён отношений — из ir.REL (словарь данных)."""
    sys.path.insert(0, ROOT)
    from engine import ir
    return set(ir.REL.keys())


class TestEngineNeutral(unittest.TestCase):
    def _string_literals(self):
        with open(BH, encoding="utf-8") as _f:
            src = _f.read()
        tree = ast.parse(src)
        literals = []
        docstrings = set()
        for node in ast.walk(tree):
            if (isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.Module))
                    and node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                docstrings.add(id(node.body[0].value))
            if (isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and id(node) not in docstrings):
                literals.append(node.value)
        return literals

    def test_no_cyrillic_literals_outside_docstrings(self):
        bad = [lit for lit in self._string_literals() if CYRILLIC.search(lit)]
        self.assertEqual(bad, [], "в движке есть кириллические литералы: "
                         f"{bad}")

    def test_no_hex_opcodes_in_code(self):
        """Движок не знает числовых кодов отношений — ссылается на них
        только именами из ir.REL (белый список). Ищем шестнадцатеричные
        литералы-опкоды 0xNN в форме, а не по значению (веса/пороги —
        тоже маленькие числа, но записываются десятично)."""
        with open(BH, encoding="utf-8") as _f:
            src = _f.read()
        tree = ast.parse(src)
        bad = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                continue
            if isinstance(node, ast.Constant) and isinstance(node.value, int):
                # шестнадцатеричный литерал 0xNN в исходнике
                line = src.split(chr(10))[node.lineno - 1]
                if re.search(r"0x[0-9a-fA-F]", line):
                    bad.append((node.lineno, line.strip()))
        self.assertEqual(bad, [], "в движке есть шестнадцатеричные опкоды: "
                         f"{bad}")

    def test_rel_names_only_from_ir(self):
        """Белый список: каждое имя REL_*, встреченное в коде движка
        (вне докстрингов), обязано быть в ir.REL — словаре данных."""
        allowed = _allowed_rel_names()
        bad = [lit for lit in self._string_literals()
               if lit.startswith("REL") and lit not in allowed]
        self.assertEqual(bad, [], "имя отношения вне ir.REL (белый список): "
                         f"{bad}")

    def test_kind_branching_only_emotion_knowledge(self):
        """Любое сравнение значения с 'kind' должно встречаться только для
        разрешённого набора. Смотрим литералы-сравнения."""
        with open(BH, encoding="utf-8") as _f:
            src = _f.read()
        tree = ast.parse(src)
        offending = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Compare):
                continue
            for cmp_side, op in zip(node.comparators, node.ops):
                left = node.left
                kind_read = (isinstance(left, ast.Subscript)
                             and isinstance(left.slice, ast.Constant)
                             and left.slice.value == "kind")
                if isinstance(op, ast.Eq) and isinstance(cmp_side, ast.Constant) \
                        and isinstance(cmp_side.value, str) and kind_read:
                    if cmp_side.value not in ALLOWED_KIND:
                        offending.append(cmp_side.value)
        self.assertEqual(offending, [],
                         "ветвление по kind вне набора "
                         f"{sorted(ALLOWED_KIND)}: {offending}")

    def test_module_compiles_and_imports(self):
        import importlib
        sys.path.insert(0, ROOT)
        from engine import box_handler as _b  # noqa
        self.assertTrue(callable(_b.BoxHandler))


if __name__ == "__main__":
    unittest.main()