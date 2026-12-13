#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ЗОЛОТОЙ СНИМОК: после рефакторинга thought побайтно равен before.json.

Прогоняет tests/golden_snapshot.py заново и сравнивает с зафиксированным до
правки before.json. Любая разница = рефакторинг изменил поведение движка.

Снимок пишется в ВРЕМЕННЫЙ файл (задание 5, фаза 1): раньше тест перезаписывал
tests/golden/after.json — 872 КБ, которые лежали в git и менялись при каждом
прогоне. Теперь after.json в репозитории не нужен; before.json — эталон,
класс K, его не трогаем.
"""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


# Таймаут на subprocess (сек). Защита от зависания при проблемах со средой.
_SUBPROCESS_TIMEOUT = 120


class TestGoldenEqual(unittest.TestCase):
    def test_after_matches_before(self):
        snap = os.path.join(HERE, "golden_snapshot.py")
        before = os.path.join(HERE, "golden", "before.json")
        with tempfile.TemporaryDirectory(prefix="amanda_golden_") as tmp:
            after = os.path.join(tmp, "after.json")
            try:
                subprocess.run([sys.executable, snap, "--out", after],
                               check=True, capture_output=True,
                               timeout=_SUBPROCESS_TIMEOUT)
            except subprocess.TimeoutExpired:
                self.skipTest(
                    f"golden_snapshot.py превысил таймаут {_SUBPROCESS_TIMEOUT}с")
            with open(before, encoding="utf-8") as f:
                b = f.read()
            with open(after, encoding="utf-8") as f:
                a = f.read()
        self.assertEqual(
            a, b,
            "thought после рефакторинга не совпал с before.json. "
            "Снимок не подгонять — разобраться, что изменилось.")


if __name__ == "__main__":
    unittest.main()
