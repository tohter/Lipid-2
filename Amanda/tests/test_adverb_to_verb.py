#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Привязка наречия-настроения к своему глаголу (понималка).

Проверяет, что понималка вешает «весело» ТОЛЬКО на ближайший глагол, один раз,
а не размазывает по всему предложению. «Жили дружно, играли весело» ->
«весело» только к «играли»; «жила» (проживание) настроения не даёт.

Контракт по модели босса:
  * проживание (жила)   -> близость, НЕ настроение
  * игра (играла+весело) -> настроение +60
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import simulate
from lang.ru.understand import understand
from engine.meta import BaseContext
from engine.box_handler import BoxHandler


def _run_events(text: str):
    """Текст -> (события, результат думалки, реестр эмоций)."""
    g = simulate._build_graph()
    ctx = BaseContext(g)
    events = understand(text, ctx.ctx())
    res = BoxHandler(g).analyze_story({
        "flags": ["relations"], "trace": [],
        "focus_id": 1001, "target_id": 1002,
    }, events)
    return events, res


class TestAdverbToVerb(unittest.TestCase):
    def test_veselo_attaches_only_to_play_not_cohabitation(self):
        text = ("Кошка дружно жила с канарейкой и весело с ней играла. "
                "Кошка разрабатывала искусственный интеллект и поделилась "
                "секретами проекта с канарейкой.")
        events, res = _run_events(text)
        # находим события по глаголам
        by_verb = {}
        for ev in events:
            by_verb[ev["verb_word"]] = ev
        # «весело» (9402) привязано только к «играла», не к «жила»
        self.assertEqual(by_verb["жила"]["mood"], [], "проживание не даёт настроения")
        self.assertEqual(by_verb["играла"]["mood"], [9402],
                         "«весело» должно быть только у «играла»")

    def test_canary_mood_three_steps_data_model(self):
        text = ("Кошка дружно жила с канарейкой и весело с ней играла. "
                "Кошка разрабатывала искусственный интеллект и поделилась "
                "секретами проекта с канарейкой.")
        events, res = _run_events(text)
        emo = {e["entity"]: e for e in res["emotions"]}
        # доверие выросло (160) -> канарейке +50 (синапс 9412)
        self.assertEqual(emo[1002]["good"], 110, "60 (игра) + 50 (доверие)")
        # канарейке ПРИЯТНЕЕ от доверия, чем кошке (кошка не получала доверия)
        self.assertGreater(emo[1002]["good"], emo[1001]["good"])
        # проживание настроения не давало: кошка без «весело» = 0? нет, кошка
        # тоже получает +60 от игры (entity both). Проверяем именно порядок:
        # канарейка = кошка + 50 (только канарейке рост доверия).
        self.assertEqual(emo[1002]["good"] - emo[1001]["good"], 50)

    def test_verselo_in_separate_sentences_attaches_correctly(self):
        # «Жили дружно, играли весело» как два предложения
        text = ("Кошка дружно жила с канарейкой. "
                "Кошка весело играла с канарейкой.")
        events, _ = _run_events(text)
        by_verb = {ev["verb_word"]: ev for ev in events}
        self.assertEqual(by_verb["жила"]["mood"], [])
        self.assertEqual(by_verb["играла"]["mood"], [9402])


if __name__ == "__main__":
    unittest.main(verbosity=2)