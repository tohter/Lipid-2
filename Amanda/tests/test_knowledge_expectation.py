#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ЗНАНИЕ + ОЖИДАНИЕ = ЭМОЦИЯ.

Стек знаний на каждом персонаже + булево ожидание неразглашения.

Сценарии:
- знание о предательстве + нарушенное ожидание -> bad = 230 (агрессия);
- знание о предательстве БЕЗ ожидания -> bad = 180 (злость);
- владелец НЕ видел нарушение -> знания о предательстве нет (ложная связь
  хуже отсутствующей), агрессии нет.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import simulate
from engine.box_handler import BoxHandler
from engine.compiler import compile_to_binary
from engine.graph import Graph


def _make_handler(events):
    """Обработчик + события без понималки (для изолированной проверки логики)."""
    handler = BoxHandler(Graph())
    graph = handler.graph
    graph.meta = {}
    import json as _json
    from engine.compiler import compile_to_binary
    with open(os.path.join(ROOT, "data", "lipid_base.json")) as _f:
        blob = compile_to_binary(_json.load(_f))
    graph.load_binary(blob)
    handler = BoxHandler(graph)
    question = {
        "flags": ["relations"],
        "focus_id": 1001, "target_id": 1002, "question_action": 3104,
    }
    return handler, handler.analyze_story(question, events)


def _ev(subject, action, about=0, recipient=0, aud=0):
    return {"subject": subject, "action": action, "obj": 0, "recipient": recipient,
            "about": about, "audience_id": aud, "mood": [], "negated": False}


class TestKnowledgeExpectation(unittest.TestCase):
    def test_betrayal_with_expectation_gives_aggression(self):
        """Полный рассказ: кошка видит разболтала её секрет ->
        знание предательство + ожидание -> bad=230 (агрессия)."""
        story = (
            "Кошка дружно жила с канарейкой и весело с ней играла. "
            "Кошка разрабатывала искусственный интеллект и поделилась секретами "
            "проекта с канарейкой, просила никому не рассказывать. "
            "Однажды кошка увидела, как канарейка разболтала её секрет на всю улицу. "
            "Кошка разозлилась и сожрала канарейку. "
        )
        result = simulate.ask(story + "Почему кошка сожрала канарейку?")
        th = result["thought"]

        # знание-стек у кошки: партнёр знает секрет (9502) + предательство (9501)
        cat_know = th["knowledge"][1001]
        contents = [k["content"] for k in cat_know]
        self.assertIn(9501, contents)          # предательство
        self.assertIn(9502, contents)          # партнёр знает секрет
        self.assertTrue(all(k["about"] == 4201 for k in cat_know))
        self.assertTrue(all("event_index" in k for k in cat_know))
        # знание у канарейки: сам предмет секрета
        canary_know = th["knowledge"][1002]
        self.assertIn(4201, [k["content"] for k in canary_know])
        # ожидание неразглашения у владельца (кошки) по секрету
        self.assertEqual(th["expectations"], {(1001, 4201): True})
        # агрессия
        cat = next(e for e in th["emotions"] if e["entity"] == 1001)
        self.assertEqual(cat["bad"], 230)

    def test_betrayal_without_expectation_gives_anger(self):
        """Знание о предательстве, но БЕЗ ожидания неразглашения -> bad=180
        (злость). Смоделировано на уровне обработчика: публичное разглашение
        есть, владелец видит, но доверие (и ожидание) не создавалось."""
        see = _ev(1001, 3107, about=4201, aud=1)
        blab = _ev(1002, 9102, about=4201, aud=1)
        _, thought = _make_handler([see, blab])
        self.assertEqual(thought["expectations"], {})
        self.assertIn(9501, [k["content"] for k in thought["knowledge"][1001]])
        cat = next(e for e in thought["emotions"] if e["entity"] == 1001)
        self.assertEqual(cat["bad"], 180)

    def test_betrayal_unseen_no_knowledge_no_aggression(self):
        """Владелец НЕ видел нарушение -> знания о предательстве нет,
        агрессии нет (кошка не может знать того, чего не наблюдала)."""
        share = _ev(1001, 3101, about=4201, recipient=1002)
        blab = _ev(1002, 9102, about=4201, aud=1)
        # НЕТ события «видит»: владелец нарушение не наблюдал
        _, thought = _make_handler([share, blab])
        self.assertEqual(thought["expectations"], {(1001, 4201): True})
        cat_know = [k["content"] for k in thought["knowledge"][1001]]
        self.assertNotIn(9501, cat_know)
        cat = next(e for e in thought["emotions"] if e["entity"] == 1001)
        self.assertEqual(cat["bad"], 0)


if __name__ == "__main__":
    unittest.main()