# -*- coding: utf-8 -*-
"""Тесты метрик прогона Хёрст (tools/run_hearst.py)."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools.run_hearst import (  # noqa: E402
    aggregate, normalize_lemma, pair_of, score_case,
)


class TestNormalize(unittest.TestCase):
    def test_lower_yo_spaces(self):
        self.assertEqual(normalize_lemma("  Хищная   ПТИЦА "), "хищная птица")
        self.assertEqual(normalize_lemma("орёл"), "орел")


class TestPairOf(unittest.TestCase):
    def test_dict_and_tuple(self):
        self.assertEqual(pair_of({"child": "a", "parent": "b"}), ("a", "b"))
        self.assertEqual(pair_of(("a", "b")), ("a", "b"))
        self.assertIsNone(pair_of({"child": "a"}))
        self.assertIsNone(pair_of("a,b"))


class TestScoreCase(unittest.TestCase):
    def _case(self):
        return {
            "id": "T1",
            "pattern": "Y, такие как A",
            "pairs": [
                {"child": "орёл", "parent_ok": ["птица", "хищная птица"]},
                {"child": "сокол", "parent_ok": ["птица"]},
            ],
            "forbid_parent": ["вещь"],
        }

    def test_all_correct(self):
        r = score_case(self._case(), [("Орёл", "ПТИЦА"), ("сокол", "птица")])
        self.assertEqual(r["correct"], 2)
        self.assertEqual(r["matched"], 2)
        self.assertEqual(r["returned"], 2)
        self.assertEqual(r["precision"], 1.0)
        self.assertEqual(r["recall"], 1.0)

    def test_forbidden_parent_is_false(self):
        r = score_case(self._case(), [("орёл", "вещь")])
        self.assertEqual(r["correct"], 0)
        self.assertEqual(r["matched"], 0)
        self.assertEqual(r["precision"], 0.0)
        self.assertEqual(len(r["false_pairs"]), 1)

    def test_duplicate_is_false(self):
        r = score_case(self._case(), [("орёл", "птица"), ("орёл", "птица")])
        self.assertEqual(r["correct"], 1)
        self.assertEqual(r["returned"], 2)
        self.assertEqual(r["precision"], 0.5)
        self.assertEqual(len(r["false_pairs"]), 1)

    def test_unknown_child_is_false(self):
        r = score_case(self._case(), [("воробей", "птица")])
        self.assertEqual(r["correct"], 0)
        self.assertEqual(len(r["false_pairs"]), 1)

    def test_aggregate(self):
        a = score_case(self._case(), [("орёл", "птица")])
        b = score_case(self._case(), [("сокол", "птица")])
        total = aggregate([a, b])
        self.assertEqual(total["expected"], 4)
        self.assertEqual(total["returned"], 2)
        self.assertEqual(total["correct"], 2)
        self.assertEqual(total["matched"], 2)
        self.assertEqual(total["precision"], 1.0)
        self.assertEqual(total["recall"], 0.5)


if __name__ == "__main__":
    unittest.main()
