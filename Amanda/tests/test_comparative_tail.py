#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Образ в хвосте клаузы не отменяет главную часть.

Раньше маркер образа («словно», «будто», «как будто») выбрасывал ВСЮ
клаузу: «тон снижает напряжение, словно прохладная вода» не давало
DECREASES. Теперь образ-хвост отрезается, а главная часть учится.
Одиночное «как» не режем — оно слишком многозначно
(«как известно», «в то время как»).
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from lang.ru.frames import find_comparative_marker
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher

pytestmark = pytest.mark.slow


def _links(phrases):
    """Синапсы (источник, rel, цель) после обучения на фразах."""
    tmp = tempfile.mkdtemp(prefix="amanda_comparative_")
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


class ComparativeTailTest(unittest.TestCase):
    CONTROL = "почва содержит минеральные частицы."

    def test_trailing_comparative_keeps_main(self):
        """«X снижает Y, словно вода» — главная часть остаётся."""
        links = _links(["Спокойный тон наставника снижает напряжение, "
                        "словно прохладная вода."])
        self.assertIn(("тон", "DECREASES", "напряжение"), links)

    def test_leading_comparative_keeps_main(self):
        """«Словно вода, X снижает Y» — образ в начале тоже отрезается."""
        links = _links(["Словно прохладная вода, спокойный тон наставника "
                        "снижает напряжение."])
        self.assertIn(("тон", "DECREASES", "напряжение"), links)

    def test_multiword_marker(self):
        """«как будто» — один маркер, а не два отдельных слова."""
        links = _links(["Спокойный тон наставника снижает напряжение, "
                        "как будто прохладная вода."])
        self.assertIn(("тон", "DECREASES", "напряжение"), links)

    def test_pure_image_not_learned(self):
        """Если главной части нет, клауза-образ по-прежнему не учится."""
        links = _links(["Будто время ушло безвозвратно.", self.CONTROL])
        self.assertIn(("почва", "HAS_PART", "частица"), links)
        self.assertFalse([x for x in links if "время" in x],
                         f"образ выучен как факт: {links}")

    def test_opinion_still_not_learned(self):
        """«думал, что…» — чужое мнение, не сравнение: резать нельзя."""
        links = _links(["Он думал, что музыка вызывает мурашки.", self.CONTROL])
        self.assertIn(("почва", "HAS_PART", "частица"), links)
        self.assertFalse([x for x in links if x[1] == "CAUSES"],
                         f"мнение выучено как причина: {links}")

    def test_plain_kak_is_not_a_marker(self):
        """Одиночное «как» не считаем образом-хвостом."""
        self.assertIsNone(find_comparative_marker("как известно, вода кипит"))
        self.assertIsNotNone(find_comparative_marker("словно вода"))
        self.assertIsNotNone(find_comparative_marker("как будто вода"))


if __name__ == "__main__":
    unittest.main()
