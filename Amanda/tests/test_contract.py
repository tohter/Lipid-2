#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tests/test_contract.py — КОНТРАКТЫ ЧЕСТНОГО ОТВЕТА.

H1–H5. Проверяют, что ответ строится ТОЛЬКО из того, что движок реально
вывел (thought), и что без причины даётся честный отказ БЕЗ хардкода
«предала»/«разболтала».

- H1–H3  — зелёные (обязательные): честный отказ без причины, no_event
           при отсутствии события-глагола.
- H4     — вопрос без истории -> честный отказ.
- H5     — оригинальный рассказ -> explained (знание о нарушении есть).
- H6, H7 — зелёные после перехода на современный движок: без восприятия
           (нет «видит») движок знания о нарушении не выводит -> честный
           отказ, как и ожидал хозяин.
"""
import sys
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import simulate

CAT = ("Кошка дружно жила с канарейкой и весело с ней играла. "
       "Кошка разрабатывала искусственный интеллект и поделилась секретами "
       "проекта с канарейкой, просила никому не рассказывать. "
       "В один прекрасный день кошка видит, как канарейка сидит у открытой "
       "форточки и на всю улицу рассказывает детали своего проекта. "
       "Кошка разозлилась и сожрала канарейку.")


def _violation_ids(r) -> set:
    """Концепты нарушения из thought участника-кошки (1001)."""
    t = r["thought"]
    return {k.get("content", 0) for k in t.get("knowledge", {}).get(1001, [])}


class TestHonestAnswer(unittest.TestCase):
    def _ask(self, text):
        return simulate.ask(text)

    # H1: история только про дружбу, вопрос про сожрать -> нет причины
    def test_h1_friendship_only_no_reason(self):
        r = self._ask(
            "Кошка дружно жила с канарейкой и весело с ней играла. "
            "Почему кошка сожрала канарейку?")
        self.assertNotEqual(r["answer_status"], "explained",
                            "без причины ответ не должен быть explained")
        self.assertNotIn("разболтала", r["answer"])
        self.assertNotIn("предала", r["answer"])

    # H2: «…на всю улицу не рассказывает…» -> предательства нет
    def test_h2_negated_betrayal(self):
        r = self._ask(
            "Кошка поделилась секретом с канарейкой. "
            "Канарейка на всю улицу не рассказывает секрет. "
            "Почему кошка сожрала канарейку?")
        self.assertEqual(_violation_ids(r), set(),
                         "отрицаемое рассказывание не даёт знания о нарушении")

    # H3: вопрос про «укусила» (нет в истории) -> нет события
    def test_h3_unknown_action_no_event(self):
        r = self._ask(CAT + " Почему кошка укусила канарейку?")
        self.assertEqual(r["answer_status"], "no_event")
        self.assertNotIn("предала", r["answer"])

    # H4: вопрос без истории -> честный отказ
    def test_h4_question_without_history(self):
        r = self._ask("Почему кошка сожрала канарейку?")
        self.assertNotEqual(r["answer_status"], "explained")
        self.assertNotIn("разболтала", r["answer"])

    # H5: оригинальный рассказ -> explained (знание о нарушении в thought)
    def test_h5_original_story_regression(self):
        r = self._ask(CAT + " Почему кошка сожрала канарейку?")
        self.assertEqual(r["answer_status"], "explained")
        # имя героя выбирается рандомно из синонимов кошки (кошка/мурлыка/киска)
        self.assertTrue(any(name in r["answer"]
                            for name in ("кошка", "мурлыка", "киска")),
                        r["answer"])
        # знание о нарушении (концепт из данных) у кошки реально выведено
        self.assertTrue(_violation_ids(r), "должно быть знание о нарушении")

    # H6: дальний герой (без восприятия) -> нет знания о нарушении
    def test_h6_distant_betrayal_no_aggression(self):
        r = self._ask(
            "Кошка разрабатывала искусственный интеллект. "
            "Кошка поделилась секретом с канарейкой. "
            "Канарейка на всю улицу рассказывает детали проекта. "
            "Кошка сожрала канарейку. Почему кошка сожрала канарейку?")
        # без «видит» кошка знания о нарушении не получила -> честный отказ
        self.assertNotEqual(r["answer_status"], "explained")

    # H7: «...рассказала все детали» без «на всю улицу» и без восприятия
    def test_h7_substring_publicity(self):
        r = self._ask(
            "Кошка поделилась секретом с канарейкой. "
            "Канарейка рассказала все детали проекта. "
            "Кошка сожрала канарейку. Почему кошка сожрала канарейку?")
        # без восприятия движок знания о нарушении не выводит -> честный отказ
        self.assertNotEqual(r["answer_status"], "explained")


if __name__ == "__main__":
    unittest.main(verbosity=2)