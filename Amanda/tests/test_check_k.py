#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""КОНТРОЛЬ НЕПРИКОСНОВЕННОГО (класс K): тест самого инструмента.

`tools/check_k.py` — страховка чистки. Отчёт фазы 0 говорит «K не тронут»,
и это утверждение должно быть проверяемым, а не на слово. Тест ломает
временную копию и смотрит, что страховка срабатывает.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from tools import check_k  # noqa: E402


class CheckKTest(unittest.TestCase):
    def test_hashes_present(self):
        """Манифест хэшей существует и непуст."""
        path = os.path.join(HERE, "heldout", "K_HASHES.txt")
        self.assertTrue(os.path.isfile(path))
        self.assertTrue(check_k._load(path))

    def test_check_passes_now(self):
        """Текущее состояние K совпадает с манифестом."""
        path = os.path.join(HERE, "heldout", "K_HASHES.txt")
        self.assertEqual(check_k.check(path), 0)

    def test_detects_change(self):
        """Один лишний байт в K-файле — расхождение."""
        with tempfile.TemporaryDirectory(prefix="amanda_k_") as tmp:
            victim = os.path.join(ROOT, "tests", "heldout", "cases.json")
            backup = os.path.join(tmp, "cases.json")
            shutil.copy2(victim, backup)
            manifest = os.path.join(tmp, "K.txt")
            try:
                self.assertEqual(check_k.save(manifest), 0)
                with open(victim, "a", encoding="utf-8") as f:
                    f.write(" ")
                self.assertEqual(check_k.check(manifest), 1)
            finally:
                shutil.copy2(backup, victim)
            self.assertEqual(check_k.check(manifest), 0)

    def test_global_reference_is_in_K(self):
        """Эталон базы и before.json — в списке K."""
        targets = check_k._targets()
        self.assertIn("data/lipid_base.json", targets)
        self.assertIn("tests/golden/before.json", targets)

    def test_generated_db_is_not_in_K(self):
        """`lipid_base.db` НЕ в K: он стрится из JSON и недетерминирован.

        SQLite пишет служебные байты по-разному, а содержимое из одного
        JSON одно и то же. Хэшировать его — ловить ложное расхождение.
        """
        targets = check_k._targets()
        self.assertNotIn("data/lipid_base.db", targets)

    def test_generated_files_are_not_in_K(self):
        """Пилотные и разметочные файлы НЕ в K (их можно убирать)."""
        targets = check_k._targets()
        for rel in targets:
            self.assertNotIn("corpus_climate", rel)
            self.assertNotIn("candidates_sample", rel)
            self.assertFalse(os.path.basename(rel).startswith("pilot_"))


if __name__ == "__main__":
    unittest.main()
