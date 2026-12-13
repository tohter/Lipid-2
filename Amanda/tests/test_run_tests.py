#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ТРИ УРОВНЯ: тест самой оболочки tools/run_tests.py.

Проверяем не скорость (она зависит от машины), а правильность выбора:
  * smoke собирает только быстрые файлы и не тянет slow/integration/bench;
  * full не тянет bench без флага;
  * офлайн включён по умолчанию через conftest.py.
"""
import os
import re
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TOOLS = os.path.join(ROOT, "tools")
sys.path.insert(0, ROOT)

from tools import run_tests  # noqa: E402


class RunTestsTest(unittest.TestCase):
    def test_smoke_files_are_cheap_and_exist(self):
        """Каждый smoke-файл существует; тяжёлых в списке нет."""
        heavy = {"test_scale_1m.py", "test_candidate_integrity.py"}
        for rel in run_tests._SMOKE_FILES:
            path = os.path.join(ROOT, rel)
            self.assertTrue(os.path.isfile(path), rel)
            self.assertNotIn(os.path.basename(path), heavy, rel)

    def test_smoke_collects_only_cheap(self):
        """pytest по smoke-файлам не добирает тесты из slow-файлов."""
        files = [f for f in run_tests._SMOKE_FILES
                 if os.path.exists(os.path.join(ROOT, f))]
        res = subprocess.run([sys.executable, "-m", "pytest", "-q",
                              "--collect-only"] + files,
                             cwd=ROOT, capture_output=True, text=True,
                             timeout=300)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        for name in ("test_scale_1m", "test_candidate_integrity",
                     "test_teacher_cell_nucleus"):
            self.assertNotIn(name, res.stdout)

    def test_full_excludes_bench_by_default(self):
        """Аргументы full без флага держат выражение «not bench» как одно целое.

        Внимание: `-m` в списке ДВА — «-m pytest» и маркерный «-m». Первый —
        запуск модуля, второй — маркер; проверяем ИМЕННО последний.
        """
        args = run_tests._pytest_args("not bench", None)
        self.assertEqual(args.count("-m"), 2)
        self.assertIn("not bench", args)
        self.assertNotIn("bench", args)

    def test_pytest_args_marker_is_two_tokens(self):
        """Маркер идёт ДВУМЯ элементами: '-m', 'not bench'. Отдельного
        элемента 'bench' быть не должно — иначе pytest примет его за путь."""
        args = run_tests._pytest_args("not bench", ["tests/test_labels.py"])
        self.assertIn("not bench", args)
        self.assertNotIn("bench", args)
        self.assertIn("tests/test_labels.py", args)

    def test_conftest_sets_offline_by_default(self):
        """conftest.py включает офлайн, если переменная не задана явно."""
        text = open(os.path.join(ROOT, "conftest.py"), encoding="utf-8").read()
        self.assertIn("AMANDA_OFFLINE", text)
        self.assertRegex(text, r"ВЫКЛ|offline|офлайн")


class OfflineDefaultTest(unittest.TestCase):
    def test_env_is_offline_under_pytest(self):
        """При прогоне под pytest офлайн включён."""
        self.assertEqual(os.environ.get("AMANDA_OFFLINE"), "1")

    def test_lexicon_respects_offline(self):
        """Модуль лексики видит офлайн-режим."""
        from teachers import lexicon
        self.assertTrue(lexicon._OFFLINE)


if __name__ == "__main__":
    unittest.main()
