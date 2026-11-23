# -*- coding: utf-8 -*-
"""
Контракт ЯЩИКОВ (активные семантические контуры) — модель хозяина 2026-11-23.

Что тут заперто и почему
------------------------
Владелец задал активные ящики: понятие («Доверие») держит глаголы с
НАПРАВЛЕННОСТЬЮ и шагом, а доверие между участниками — ЖИВАЯ переменная всего
эпизода. Три правила модели хозяина:

  1. ДОВЕРИЕ ЗАСЛУЖИТЬ ТРУДНО: raise-глаголы («доверить», «поделиться»,
     «признаться») дают МАЛЫЕ положительные шаги. Одиночный акт НЕ даёт
     полного доверия — оно копится пошагово.
  2. ОБРУШИТЬ В ОДИН МИГ: lower-глаголы («обмануть») резко роняют доверие.
  3. ПРЕДАТЕЛЬСТВО = ПОЛНОЕ ОБНУЛЕНИЕ: betray-глагол («выдать», «предать»)
     обнуляет до 0.

Дополнительно:
  • Шкала ЦЕЛОЧИСЛЕННАЯ 0..255 (решение хозяина, как эмоции MAX_EMOTION=255).
  • Направленность живёт в симуляторе: ребро relations[(A,B)] — доверие A->B.
  • Ящик = ДАННЫЕ (data/social/concepts.json), не код. Движок только читает.
  • Приоритет при пересечении ролей: betray > lower > raise.
  • Если ребра доверия ещё нет, одиночный не-акт глагол его НЕ создаёт
    (предательство без доверия — не предательство, как в замке эксперта).

Соблазн — снова зашить дискретное 1.0/0.0 (как было) и выдумывать полное
доверие из одного акта. Замки ниже требуют ЧЕСТНОЙ ГРАДУИРОВАННОЙ ТРАЕКТОРИИ.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("LIPID2_STATUS", "0")

from brain.social_sim import SocialSimulator
from brain import social_boxes as B

DB = os.path.join(ROOT, "experiments", "cat_canary_world.json")


def load_world():
    with open(DB, encoding="utf-8") as fh:
        return json.load(fh)


def run_script(script):
    """Запустить сценарий в свежем SocialSimulator."""
    return SocialSimulator(load_world(), script=script)


class TestBoxData(unittest.TestCase):
    """Ящики живут в ДАННЫХ, не в коде (замок эксперта)."""

    def test_concepts_file_is_json_data(self):
        """Файл ящиков — валидный JSON с понятием «Доверие»."""
        with open(os.path.join(ROOT, "data", "social", "concepts.json"),
                  encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertIn("Доверие", data, "ящик «Доверие» обязан быть в данных")
        for role in ("raise", "lower", "betray"):
            self.assertIn(role, data["Доверие"],
                          f"у «Доверие» обязан быть раздел {role}")

    def test_raise_steps_are_small_positive(self):
        """Заслужить трудно: raise-шаги МАЛЫЕ положительные (не полное 255)."""
        data = B._load_raw_concepts()
        raise_tab = data["Доверие"]["raise"]
        for verb, step in raise_tab.items():
            self.assertGreater(step, 0,
                               f"raise-шаг «{verb}» обязан быть положительным")
            self.assertLess(step, 255,
                            f"raise-шаг «{verb}» НЕ может быть полным доверием")

    def test_betray_is_full_zero(self):
        """Предательство = полное обнуление (шаг -255)."""
        data = B._load_raw_concepts()
        betray_tab = data["Доверие"]["betray"]
        for verb, step in betray_tab.items():
            self.assertEqual(step, -255,
                             f"предательство «{verb}» обязано обнулять (-255)")


class TestBoxEngine(unittest.TestCase):
    """Движок ящиков (brain/social_boxes.py) применяет шаги честно."""

    def test_resolve_raise_role(self):
        role, step = B.resolve_role("Доверие", "доверить")
        self.assertEqual(role, "raise")
        self.assertEqual(step, 8)

    def test_resolve_unknown_verb(self):
        role, step = B.resolve_role("Доверие", "съесть")
        self.assertIsNone(role)
        self.assertEqual(step, 0)

    def test_apply_step_clamps_0_255(self):
        # raise не уходит выше 255
        self.assertEqual(B.apply_step(250, "raise", 10), 255)
        # lower не уходит ниже 0
        self.assertEqual(B.apply_step(10, "lower", -60), 0)
        # betray обнуляет всегда
        self.assertEqual(B.apply_step(200, "betray", -255), 0)

    def test_betray_priority_over_lower(self):
        """Приоритет ролей: betray сильнее lower сильнее raise."""
        role, step = B.resolve_role("Доверие", "выдать")
        self.assertEqual(role, "betray")
        self.assertEqual(step, -255)


class TestTrustGrowsBySteps(unittest.TestCase):
    """Модель хозяина: доверие копится МАЛЫМИ шагами, не даётся сразу."""

    def test_single_trust_act_gives_small_trust(self):
        """Одиночный акт «доверила» даёт МАЛОЕ доверие (не 255) — заслужить трудно."""
        script = [
            {"do": "agent", "name": "кошка"},
            {"do": "agent", "name": "канарейка"},
            {"do": "event", "subject": "кошка", "action": "доверить",
             "obj": "канарейка", "text": "Кошка доверила канарейке свою тайну."},
        ]
        s = run_script(script)
        pair = s.relations.get(("кошка", "канарейка"))
        self.assertIsNotNone(pair)
        self.assertGreater(pair.trust, 0)
        self.assertLess(pair.trust, 255,
                        "один акт доверия НЕ должен давать полное доверие")
        self.assertEqual(pair.trust, 8, "«доверить» из ящика даёт шаг 8")

    def test_trust_accumulates_over_several_events(self):
        """Несколько доверенных событий копят доверие вверх."""
        script = [
            {"do": "agent", "name": "кошка"},
            {"do": "agent", "name": "канарейка"},
            {"do": "event", "subject": "кошка", "action": "доверить",
             "obj": "канарейка", "text": "Кошка доверила канарейке тайну."},
            {"do": "event", "subject": "кошка", "action": "поделиться",
             "obj": "канарейка", "text": "Кошка поделилась с канарейкой секретом."},
            {"do": "event", "subject": "кошка", "action": "признаться",
             "obj": "канарейка", "text": "Кошка призналась канарейке в слабости."},
        ]
        s = run_script(script)
        pair = s.relations.get(("кошка", "канарейка"))
        self.assertIsNotNone(pair)
        # 8 (доверить) + 6 (поделиться) + 5 (признаться) = 19
        self.assertEqual(pair.trust, 8 + 6 + 5,
                         "доверие копится пошагово по raise-глаголам ящика")


class TestTrustFallsOnBetrayal(unittest.TestCase):
    """Обрушить в один миг: предательство резко рушит доверие."""

    def _script(self, betrayal_action, betrayal_text):
        return [
            {"do": "agent", "name": "кошка"},
            {"do": "agent", "name": "канарейка"},
            {"do": "event", "subject": "кошка", "action": "доверить",
             "obj": "канарейка", "text": "Кошка доверила канарейке свою тайну."},
            {"do": "event", "subject": "кошка", "action": "поделиться",
             "obj": "канарейка", "text": "Кошка поделилась с канарейкой секретом."},
            {"do": "event", "subject": "кошка", "action": "признаться",
             "obj": "канарейка", "text": "Кошка призналась канарейке в слабости."},
            {"do": "event", "subject": "канарейка", "action": betrayal_action,
             "obj": "кошка", "text": betrayal_text},
        ]

    def test_betray_full_zero(self):
        """Предательство (выдать) полностью обнуляет доверие (было 19 -> 0)."""
        s = run_script(self._script(
            "выдать", "Канарейка выдала тайну кошки всем."))
        pair = s.relations.get(("кошка", "канарейка"))
        self.assertEqual(pair.trust, 0,
                         "предательство обнуляет всё накопленное доверие")

    def test_betray_no_relation_no_creation(self):
        """Без акта доверия ребра вообще нет: предательство не выдумывает доверие."""
        script = [
            {"do": "agent", "name": "кошка"},
            {"do": "agent", "name": "канарейка"},
            {"do": "event", "subject": "канарейка", "action": "выдать",
             "obj": "кошка", "text": "Канарейка выдала тайну кошки."},
        ]
        s = run_script(script)
        self.assertIsNone(s.relations.get(("кошка", "канарейка")),
                          "без доверия предательство не создаёт ребро")


class TestTrustDirectionalAndInt(unittest.TestCase):
    """Направленность в симуляторе + целочисленная шкала."""

    def test_trust_is_directed(self):
        """Доверие кошка->канарейка, но не наоборот."""
        script = [
            {"do": "agent", "name": "кошка"},
            {"do": "agent", "name": "канарейка"},
            {"do": "event", "subject": "кошка", "action": "доверить",
             "obj": "канарейка", "text": "Кошка доверила канарейке свою тайну."},
        ]
        s = run_script(script)
        fwd = s.relations.get(("кошка", "канарейка"))
        back = s.relations.get(("канарейка", "кошка"))
        self.assertIsNotNone(fwd)
        self.assertTrue(back is None or back.trust == 0,
                        "доверие кошки не создаёт доверие канарейки")

    def test_trust_is_int(self):
        """Доверие — ЦЕЛОЕ, а не float (шкала 0..255, как эмоции)."""
        from brain.social_sim import RelationState
        rs = RelationState()
        self.assertEqual(rs.trust, 0)
        self.assertIsInstance(rs.trust, int,
                              "доверие обязано быть int, а не float")


if __name__ == "__main__":
    unittest.main(verbosity=2)