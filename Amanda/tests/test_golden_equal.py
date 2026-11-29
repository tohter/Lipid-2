#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ЗОЛОТОЙ СНИМОК: после рефакторинга thought побайтно равен before.json.

Прогоняет tests/golden_snapshot.py заново (--out after.json) и сравнивает с
зафиксированным до правки before.json. Любая разница = рефакторинг изменил
поведение движка.
"""
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class TestGoldenEqual(unittest.TestCase):
    def test_after_matches_before(self):
        snap = os.path.join(HERE, "golden_snapshot.py")
        before = os.path.join(HERE, "golden", "before.json")
        after = os.path.join(HERE, "golden", "after.json")
        subprocess.run([sys.executable, snap, "--out", after],
                       check=True, capture_output=True)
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