# -*- coding: utf-8 -*-
"""Тесты читателя словаря (фаза 6, словарный индекс).

Проверяют `tools/build_wiktionary_index.extract_definition` — извлечение
первого определения слова из wikitext-страницы Викисловаря: только первое
определение первой части речи, редиректы и заглушки пропускаются, разметка
чистится.
"""
import os
import sys
import unittest
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.build_wiktionary_index import extract_definition  # noqa: E402


pytestmark = pytest.mark.integration


class ExtractDefinitionTest(unittest.TestCase):
    def test_first_definition_of_first_part_of_speech(self):
        # Несколько частей речи — берём определение первой (кошка[1]).
        wt = """= {{-ru-}} =
== {{з|I}} ==
==== Значение ====
# {{зоол.|ru}} [[домашнее животное]], небольшое хищное [[млекопитающее]].
# другое значение.
==== Синонимы ====
# [[животное]]
= {{-en-}} =
==== Значение ====
# an animal."""
        d = extract_definition(wt)
        self.assertIsNotNone(d)
        self.assertIn("домашнее животное", d)
        self.assertNotIn("an animal", d)

    def test_markup_cleaned(self):
        wt = """= {{-ru-}} =
==== Значение ====
# {{зоол.|ru}} [[домашнее]] [[животное]] (''кошка'').
"""
        d = extract_definition(wt)
        self.assertIsNotNone(d)
        self.assertNotIn("[[", d)
        self.assertNotIn("''", d)
        self.assertNotIn("{{", d)

    def test_redirect_skipped(self):
        self.assertIsNone(extract_definition("#REDIRECT [[аршин]]"))

    def test_no_value_section_returns_none(self):
        self.assertIsNone(extract_definition(
            "==== Синонимы ====\n# [[кот]]"))

    def test_only_translation_returns_none(self):
        # определение = только перевод — это не толкование
        self.assertIsNone(extract_definition(
            "==== Значение ====\n# {{перевод|ru}} кошка"))

    def test_empty_returns_none(self):
        self.assertIsNone(extract_definition(""))


if __name__ == "__main__":
    unittest.main()
