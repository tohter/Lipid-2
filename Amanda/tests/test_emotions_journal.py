#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Эмоции и журнал — фундамент нового декларативного движка.

Проверяет:
  1. У каждой animated-сущности движок разворачивает good/bad = 0 по умолчанию.
  2. «весело» в ящике emotions (вес 60) поднимает good ОБОИМ участникам игры.
  3. Есть журнал состояний по шагам (порядок событий сохраняется).
  4. Движок НЕ знает слов «эмоция/агрессия»: шкала и синапсы читаются из базы.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import simulate
from engine.box_handler import BoxHandler


class TestEmotionsJournal(unittest.TestCase):
    def test_emotions_unfolded_per_animated_default_zero(self):
        graph = simulate._build_graph()
        thinker = BoxHandler(graph)
        # событие без «весело» — только игра; эмоции всё равно должны
        # развернуться у animated, но остаться 0 (нет триггера настроения)
        event = {"subject": 1001, "action": 2102, "obj": 0,
                 "recipient": 1002, "about": 0, "audience_id": 0,
                 "negated": False, "mood": []}
        result = thinker.analyze_story({
            "flags": ["relations"], "trace": [],
            "focus_id": 1001, "target_id": 1002,
        }, [event])
        self.assertIn("emotions", result)
        emo = {e["entity"]: e for e in result["emotions"]}
        # обе animated-сущности есть, bad = 0
        self.assertIn(1001, emo)
        self.assertIn(1002, emo)
        self.assertEqual(emo[1001]["bad"], 0)
        self.assertEqual(emo[1002]["bad"], 0)

    def test_veselo_raises_good_for_both_players(self):
        graph = simulate._build_graph()
        thinker = BoxHandler(graph)
        event = {"subject": 1001, "action": 2102, "obj": 0,
                 "recipient": 1002, "about": 0, "audience_id": 0,
                 "negated": False, "mood": [9402]}  # 9402 = «весело»
        result = thinker.analyze_story({
            "flags": ["relations"], "trace": [],
            "focus_id": 1001, "target_id": 1002,
        }, [event])
        emo = {e["entity"]: e for e in result["emotions"]}
        # «весело» (вес 60) поднимает good обоим
        self.assertEqual(emo[1001]["good"], 60)
        self.assertEqual(emo[1002]["good"], 60)
        self.assertEqual(emo[1001]["bad"], 0)

    def test_journal_records_stepwise_states(self):
        graph = simulate._build_graph()
        thinker = BoxHandler(graph)
        events = [
            {"subject": 1001, "action": 2102, "obj": 0, "recipient": 1002,
             "about": 0, "audience_id": 0, "negated": False, "mood": [9402]},
        ]
        result = thinker.analyze_story({
            "flags": ["relations"], "trace": [],
            "focus_id": 1001, "target_id": 1002,
        }, events)
        self.assertIn("journal", result)
        self.assertTrue(result["journal"], "журнал пуст")
        # в журнале должен быть шаг с event_index 0
        self.assertEqual(result["journal"][0]["event_index"], 0)
        # у шага есть состояния эмоций
        self.assertIn("emotions", result["journal"][0])

    def test_scale_is_data_not_code(self):
        # шкала «число -> слово» читается из базы, а не зашита в движок
        graph = simulate._build_graph()
        think = BoxHandler(graph)
        scale = think.emotion_scale()
        self.assertIn("bad", scale)
        self.assertIn("good", scale)
        # агрессия в «плохой» шкале — слово, а не код
        words_bad = [level["word"] for level in scale["bad"]]
        self.assertIn("агрессия", words_bad)
        # слово «радость» — в «хорошей» шкале
        words_good = [level["word"] for level in scale["good"]]
        self.assertIn("радость", words_good)


if __name__ == "__main__":
    unittest.main(verbosity=2)