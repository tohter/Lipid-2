# -*- coding: utf-8 -*-
"""Тесты проверки пар по RuWordNet (tools/rwn_check.py) на синтетическом графе."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools.rwn_check import (  # noqa: E402
    CONFIRMED, NOT_CONFIRMED, UNKNOWN, find_hypernym, parent_variants,
)


class FakeSense:
    def __init__(self, name, synset=None):
        self.name = name
        self.synset = synset


class FakeSynset:
    def __init__(self, sid, title, hypernyms=None, senses=None):
        self.id = sid
        self.title = title
        self.hypernyms = list(hypernyms or [])
        self.senses = [FakeSense(x) for x in (senses or [])]


class FakeWN:
    def __init__(self, graph):
        self.graph = graph

    def get_senses(self, word):
        return [FakeSense(s.title, s) for s in self.graph.get(word, [])]


def _graph():
    animal = FakeSynset("3", "ЖИВОТНОЕ")
    bird = FakeSynset("2", "ПТИЦА", [animal])
    eagle = FakeSynset("1", "ОРЁЛ", [bird], ["орёл"])
    return FakeWN({"орел": [eagle], "птица": [bird], "животное": [animal]})


class TestParentVariants(unittest.TestCase):
    def test_comma_and_parentheses(self):
        v = parent_variants("выполнить, исполнить (сделать)")
        self.assertIn("выполнить, исполнить (сделать)", v)
        self.assertIn("выполнить", v)
        self.assertIn("исполнить", v)
        self.assertIn("выполнить, исполнить", v)


class TestFindHypernym(unittest.TestCase):
    def test_confirmed_at_depth_2(self):
        r = find_hypernym(_graph(), "орёл", "животное", depth=3)
        self.assertEqual(r["status"], CONFIRMED)
        self.assertEqual(r["level"], 2)
        self.assertTrue(r["child_known"])

    def test_confirmed_with_yo(self):
        r = find_hypernym(_graph(), "орёл", "птица", depth=1)
        self.assertEqual(r["status"], CONFIRMED)
        self.assertEqual(r["level"], 1)

    def test_depth_limit(self):
        r = find_hypernym(_graph(), "орёл", "животное", depth=1)
        self.assertEqual(r["status"], NOT_CONFIRMED)

    def test_not_confirmed(self):
        r = find_hypernym(_graph(), "орёл", "стол", depth=3)
        self.assertEqual(r["status"], NOT_CONFIRMED)
        self.assertTrue(r["child_known"])

    def test_unknown_child(self):
        r = find_hypernym(_graph(), "фывапролдж", "птица", depth=3)
        self.assertEqual(r["status"], UNKNOWN)
        self.assertFalse(r["child_known"])


if __name__ == "__main__":
    unittest.main()
