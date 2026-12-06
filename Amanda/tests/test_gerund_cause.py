#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Объект деепричастия не становится источником причины.

«…дорисовывая детали и стирая серость, поэтому встреча вызывает
растерянность» — источник причины «встреча», а не «серость»: «серость»
зависит от деепричастия «стирая», а деепричастие наследует подлежащее
главной клаузы.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher


def _links(phrases):
    """Синапсы (источник, rel, цель) после обучения на фразах."""
    tmp = tempfile.mkdtemp(prefix="amanda_gerund_")
    base = os.path.join(tmp, "base.json")
    draft = os.path.join(tmp, "learned.json")
    for p in (base, draft):
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
    w = AmandaWriter(base_path=base, draft_path=draft)
    for ph in phrases:
        TextTeacher(writer=w).train(ph)
    merge_learned(base_path=base, draft_path=draft)
    d = json.load(open(base, encoding="utf-8"))
    shutil.rmtree(tmp, ignore_errors=True)
    rev = {m["id"]: l for l, m in d["entities"].items()}
    return {(rev.get(int(s["source"])), s["rel"], rev.get(int(s["target"])))
            for s in d["synapses"]}


class GerundCauseTest(unittest.TestCase):
    CONTROL = "почва содержит минеральные частицы."

    def test_gerund_object_is_not_cause(self):
        """Полный случай из лирики: «поэтому» вводит главную клаузу."""
        links = _links([
            "Память идеализирует прошлое, дорисовывая детали и стирая "
            "серость, поэтому встреча вызывает растерянность."
        ])
        self.assertIn(("встреча", "CAUSES", "растерянность"), links)
        self.assertNotIn(("серость", "CAUSES", "растерянность"), links)

    def test_gerund_object_is_not_cause_without_marker(self):
        """Даже без «поэтому» объект деепричастия не субъект главного глагола."""
        links = _links([
            "Дорисовывая детали и стирая серость, встреча вызывает "
            "растерянность."
        ])
        self.assertIn(("встреча", "CAUSES", "растерянность"), links)
        self.assertNotIn(("серость", "CAUSES", "растерянность"), links)

    def test_subject_before_gerund_survives(self):
        """Подлежащее перед оборотом («Память, дорисовывая…») не теряется."""
        links = _links([
            "Память, дорисовывая детали, вызывает растерянность."
        ])
        self.assertIn(("память", "CAUSES", "растерянность"), links)

    def test_subject_after_gerund_survives(self):
        """Подлежащее после оборота («Идеализируя прошлое, память…») цело."""
        links = _links([
            "Идеализируя прошлое, память вызывает растерянность."
        ])
        self.assertIn(("память", "CAUSES", "растерянность"), links)

    def test_other_learning_still_works(self):
        """Защита не мешает обычному обучению в том же прогоне."""
        links = _links([self.CONTROL])
        self.assertIn(("почва", "HAS_PART", "частица"), links)

    def test_gerund_forms(self):
        """Форма деепричастия распознаётся, инфинитив — нет."""
        t = TextTeacher.__new__(TextTeacher)
        toks = t._tokens_with_morph(
            "дорисовывая стирая прочитав идеализировать читать")
        by_raw = {x["raw"]: x for x in toks}
        self.assertTrue(t._is_gerund_token(by_raw["дорисовывая"]))
        self.assertTrue(t._is_gerund_token(by_raw["стирая"]))
        self.assertTrue(t._is_gerund_token(by_raw["прочитав"]))
        self.assertFalse(t._is_gerund_token(by_raw["идеализировать"]))
        self.assertFalse(t._is_gerund_token(by_raw["читать"]))


if __name__ == "__main__":
    unittest.main()
