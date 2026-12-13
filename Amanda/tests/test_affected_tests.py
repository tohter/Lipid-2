#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ТЕСТ САМОГО СЕЛЕКТОРА: правка файла выбирает правильные тесты.

Селектор `tools/affected_tests.py` решает, что гонять после правки. Ошибка в
нём дорога в обе стороны:
  * выбрал мало — поломка проходит незамеченной (зелёный прогон при сломанном
    коде хуже отсутствия прогона);
  * выбрал всё — пропадает весь смысл уровней.

Три обязательных случая (критерий задания 5, фаза 1, п.4):
  1. листовой модуль -> только его тесты, не полный набор;
  2. центральный модуль -> расширение до полного набора;
  3. файл данных -> тесты, которые его читают.
"""
import os
import subprocess
import sys
import json
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from tools import affected_tests as affected  # noqa: E402


def _payload(files):
    res = subprocess.run(
        [sys.executable, os.path.join(ROOT, "tools", "affected_tests.py"),
         "--files"] + list(files) + ["--json", "--quiet"],
        cwd=ROOT, capture_output=True, text=True, timeout=300)
    text = res.stdout
    start = text.index("{")
    return json.loads(text[start:])


class SelectorTest(unittest.TestCase):
    """Селектор на трёх уровнях графа."""

    @classmethod
    def setUpClass(cls):
        cls.graph, cls.modules = affected.build_graph()

    def test_leaf_module_selects_only_its_tests(self):
        """Листовой модуль: не полный набор, и тесты существуют."""
        tests = self.graph["lang.ru.link_verbs"]
        self.assertTrue(tests, "листовой модуль должен задевать хоть один тест")
        self.assertLessEqual(
            len(tests), affected.CENTRAL_THRESHOLD,
            "листовой модуль не должен задевать больше порога центральности")
        for t in tests:
            self.assertTrue(os.path.isfile(os.path.join(ROOT, t)), t)

    def test_leaf_module_run_is_not_full(self):
        """Листовой в оболочке: common --tier affected не расширяется до full."""
        payload = _payload(["lang/ru/link_verbs.py"])
        self.assertFalse(payload["full"],
                         "листовая правка не должна расширять прогон до full")
        self.assertTrue(payload["tests"])
        self.assertIn("tests/test_link_verbs.py", payload["tests"])

    def test_central_module_expands_to_full(self):
        """Центральный модуль: оболочка расширяет прогон до полного набора."""
        payload = _payload(["engine/store.py"])
        self.assertTrue(payload["full"],
                        "правка центрального модуля обязана расширять до full")
        reasons = " ".join(payload["reasons"])
        self.assertIn("ЦЕНТРАЛЬНЫЙ", reasons)

    def test_data_file_selects_its_tests(self):
        """Файл данных: выбраны тесты из явной таблицы, не полный набор."""
        payload = _payload(["data/sleep_config.json"])
        self.assertFalse(payload["full"])
        for t in ("tests/test_sleep.py", "tests/test_router.py"):
            self.assertIn(t, payload["tests"],
                          f"{t} читает data/sleep_config.json")

    def test_global_reference_expands_to_full(self):
        """Глобальный эталон помечен None = все тесты."""
        self.assertIsNone(affected.DATA_TESTS["data/lipid_base.json"])
        payload = _payload(["data/lipid_base.json"])
        self.assertTrue(payload["full"])

    def test_changed_test_selects_itself(self):
        """Изменённый файл теста гоняется сам."""
        payload = _payload(["tests/test_labels.py"])
        self.assertIn("tests/test_labels.py", payload["tests"])

    def test_unknown_file_selects_nothing(self):
        """Файл вне графа и вне таблицы — ничего не выбираем, но не падаем."""
        payload = _payload(["docs/notes.md"])
        self.assertEqual(payload["tests"], [])
        self.assertFalse(payload["full"])

    def test_package_init_does_not_select_whole_package(self):
        """Пакет-родитель не «загружает» все свои модули."""
        self.assertLess(
            len(self.graph.get("lang.ru", set())), len(
                [m for m in self.modules if m.startswith("lang.ru.")]),
            "пакет не должен задевать все тесты всех своих подмодулей")


class CentralityThresholdTest(unittest.TestCase):
    """Порог центральности выведен из графа, а не выдуман."""

    def test_threshold_matches_inventory(self):
        from tools import affected_tests as a
        self.assertEqual(a.CENTRAL_THRESHOLD, 10)

    def test_known_central_modules_are_central(self):
        graph, _ = affected.build_graph()
        for m in ("teachers.train_text", "teachers.amanda_writer",
                  "engine.store", "simulate"):
            self.assertGreater(
                len(graph[m]), affected.CENTRAL_THRESHOLD,
                f"{m} в отчёте фазы 0 центральный")

    def test_known_leaf_modules_are_leaf(self):
        """Листовые — по ТРАНЗИТИВНОМУ графу, а не только по прямым импортам.

        В отчёте фазы 0 (reports/INVENTORY.md, раздел 6) считались ПРЯМЫЕ
        импорты тестов: `lang.ru.frames_policy` там числился листовым (1).
        Транзитивно он задевает 20 файлов — через `teachers.amanda_writer`.
        Это не ошибка графа, а уточнение: важна ЦЕПОЧКА, а не прямое ребро.
        """
        graph, _ = affected.build_graph()
        for m in ("lang.ru.link_verbs", "engine.roles"):
            self.assertLessEqual(
                len(graph[m]), affected.CENTRAL_THRESHOLD,
                f"{m} листовой и по транзитивному графу")

    def test_frames_policy_is_central_through_writer(self):
        """Проверка, что транзитивность работает: policy → amanda_writer → тесты."""
        graph, _ = affected.build_graph()
        self.assertGreater(len(graph["lang.ru.frames_policy"]),
                           affected.CENTRAL_THRESHOLD)


if __name__ == "__main__":
    unittest.main()
