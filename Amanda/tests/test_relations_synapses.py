#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import simulate
from engine.box_handler import BoxHandler


class TestBoxSynapseInterpreter(unittest.TestCase):
    def test_cat_perspective_applies_three_database_factors(self):
        story = (
            "Кошка дружно жила с канарейкой и весело с ней играла. "
            "Кошка разрабатывала искусственный интеллект и поделилась секретами "
            "проекта с канарейкой, просила никому не рассказывать. "
            "В один прекрасный день мурлыка видит, как птичка сидит у открытой "
            "форточки и на всю улицу рассказывает детали своего проекта. "
            "Кошка разозлилась и сожрала канарейку. "
        )
        result = simulate.ask(story + "Почему кошка сожрала канарейку?")
        thought = result["thought"]

        self.assertTrue(result["question_verification"]["valid"])
        self.assertIn("relations", thought["flags"])
        self.assertEqual((thought["focus_id"], thought["target_id"]), (1001, 1002))
        closeness = next(state for state in thought["box_states"]
                         if state["box_id"] == 9001)
        self.assertEqual(closeness["value"], 150)
        self.assertEqual(closeness["scope"], {"owner": 1001, "other": 1002})
        self.assertEqual(len([rule for rule in thought["matched_synapses"]
                              if rule["box_id"] == 9001]), 3)
        self.assertIn({"box_id": 9001, "source": 1001, "target": 1002,
                       "rel": "REL_CLOSENESS", "weight": 150},
                      thought["dynamic_synapses"])
        self.assertIn(9005, thought["active_box_ids"])
        trust = next(state for state in thought["box_states"]
                     if state["box_id"] == 9005)
        # после предательства доверие обрушилось в ноль (не выжило)
        self.assertEqual(trust["value"], 0)
        self.assertEqual(trust["scope"], {
            "owner": 1001, "other": 1002, "about": 4201,
        })
        # доверие обрушилось: синапс REL_TRUST весит 0 (был 160 до предательства)
        self.assertIn({"box_id": 9005, "source": 1001, "target": 1002,
                       "rel": "REL_TRUST", "weight": 0, "about": 4201},
                      thought["dynamic_synapses"])

    def test_aggression_born_from_bad_and_composite_answer(self):
        """Сущность «агрессия» рождается из числа bad (по шкале 9401), и
        комплексный ответ «агрессия из-за предательства» собирается из фактов
        thought: предательство + агрессия + способность хищника."""
        story = (
            "Кошка дружно жила с канарейкой и весело с ней играла. "
            "Кошка разрабатывала ИИ и поделилась секретами с канарейкой, "
            "просила никому не рассказывать. В один день кошка видит, как "
            "канарейка на всю улицу рассказывает детали проекта. Кошка "
            "разозлилась и сожрала канарейку. "
        )
        result = simulate.ask(story + "Почему кошка сожрала канарейку?")
        thought = result["thought"]

        # (1) агрессия родилась из bad=230 -> динамический REL_AGGRESSION кошка->сожрать
        agg = [d for d in thought["dynamic_synapses"]
               if d.get("rel") == "REL_AGGRESSION"
               and d.get("source") == 1001 and d.get("target") == 3104]
        self.assertTrue(agg, "нет динамического REL_AGGRESSION кошка->сожрать")
        self.assertEqual(agg[0]["emotion"], "агрессия")
        self.assertEqual(agg[0]["weight"], 230)

        # (2) эмоция у кошки: bad = 230 (по шкале это агрессия)
        emo = next(e for e in thought["emotions"] if e["entity"] == 1001)
        self.assertEqual(emo["bad"], 230)

        # (3) комплексный ответ содержит все три части связки
        self.assertEqual(result["answer_status"], "explained")
        a = result["answer"]
        self.assertIn("разболтала", a)   # (a) предательство (разглашение секрета)
        self.assertIn("агрессия", a)     # (b) агрессия из bad
        self.assertIn("хищник", a.lower())  # (c) способность (класс из графа)

    def test_invariance_fox_same_answer_as_cat(self):
        """Инвариантность: одна история, герои (кошка, лиса) дают ОДИНАКОВЫЙ
        статус и одну связку ответа. Имя героя не должно влиять на логику.
        (Диагноз: движок выводит факты верно для лисы, но ответный слой
        падал на морфологии "ворону"->"ворон". Это чинено взятием
        участников из thought.focus/target, а не из лемм вопроса.)"""
        def ask_for(hero_nom, with_ins, seated_nom, ate_acc, q):
            story = (f"{hero_nom} дружно жила с {with_ins} и весело с ней играла. "
                     f"{hero_nom} разрабатывала ИИ и поделилась секретами проекта "
                     f"с {with_ins}, просила никому не рассказывать. "
                     f"В один день {hero_nom} видит, как {seated_nom} сидит у открытой "
                     f"форточки и на всю улицу рассказывает детали проекта. "
                     f"{hero_nom} разозлилась и сожрала {ate_acc}. " + q)
            return simulate.ask(story)

        cat = ask_for("Кошка", "канарейкой", "канарейка", "канарейку",
                      "Почему кошка сожрала канарейку?")
        fox = ask_for("Лиса", "вороной", "ворона", "ворону",
                      "Почему лиса сожрала ворону?")

        self.assertEqual(cat["answer_status"], "explained")
        self.assertEqual(fox["answer_status"], "explained",
                         "лиса обязана дать explained, как кошка")
        # Инвариант: связка «предательство -> агрессия» у обоих героев.
        # «как хищник» — данные-зависимо: только кошка IS_A->Хищник, у лисы
        # такой способности в базе нет, и честный ответ её не добавляет.
        for a in (cat["answer"], fox["answer"]):
            self.assertIn("разболтала", a)   # (a) предательство
            self.assertIn("агрессия", a)     # (b) агрессия из bad
        # кошка в иерархии Хищник -> у неё есть «как хищник»
        self.assertIn("хищник", cat["answer"].lower())
        self.assertNotIn("хищник", fox["answer"].lower())

    def test_synonyms_and_parent_resolution(self):
        """Синонимы и родительский признак: «мурлыка» -> кошка (1001),
        «птичка» (синоним категории «птица») -> единственная птица истории =
        канарейка (1002). Одно предложение истории написано синонимами,
        остальной текст — обычными именами."""
        story = (
            "Кошка дружно жила с канарейкой и весело с ней играла. "
            "Кошка разрабатывала искусственный интеллект и поделилась секретами "
            "проекта с канарейкой, просила никому не рассказывать. "
            "В один прекрасный день мурлыка видит, как птичка сидит у открытой "
            "форточки и на всю улицу рассказывает детали своего проекта. "
            "Кошка разозлилась и сожрала канарейку. "
        )
        result = simulate.ask(story + "Почему кошка сожрала канарейку?")
        # «мурлыка» распознан как кошка, «птичка» — как канарейка
        sight = [ev for ev in result["events"] if "мурлыка" in ev["text"]]
        self.assertTrue(any(ev["subject"] == 1001 for ev in sight))
        self.assertTrue(any(ev["subject"] == 1002 for ev in sight))
        # ответ тот же, что с обычными именами
        self.assertEqual(result["answer_status"], "explained")
        self.assertIn("канарейка разболтала", result["answer"])
        # имя кошки рандомно (кошка/мурлыка/киска) — проверяем по набору
        self.assertTrue(any(n in result["answer"] for n in
                            ("кошка разозлилась", "мурлыка разозлилась",
                             "киска разозлилась")), result["answer"])
        self.assertIn("хищник", result["answer"].lower())

    def test_set_synapses_assign_cohabitation_family_and_divorce_values(self):
        cases = ((2101, 0, 50), (0, 4210, 180), (0, 4211, 20))
        for action_id, about_id, expected in cases:
            graph = simulate._build_graph()
            thinker = BoxHandler(graph)
            event = {"subject": 1001, "action": action_id,
                     "obj": 0, "recipient": 1002, "about": about_id,
                     "audience_id": 0, "negated": False}
            result = thinker.analyze_story({
                "flags": ["relations"], "trace": [],
                "focus_id": 1001, "target_id": 1002,
            }, [event])
            closeness = next(state for state in result["box_states"]
                             if state["box_id"] == 9001)
            self.assertEqual(closeness["value"], expected)



if __name__ == "__main__":
    unittest.main(verbosity=2)
