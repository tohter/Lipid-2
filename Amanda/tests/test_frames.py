#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Тесты таблицы языковых рамок (Фаза 4)."""
import unittest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lang.ru.frames import (
    TABLE, Frame, FrameType,
    is_link_verb, link_type, link_direction, link_obj_case,
    get_frame_type, is_locative_context, anim_suppresses_link,
    LOCATIVE_PREPS, ANIM_SUPPRESS_VERBS
)
from engine.relations import REGISTRY


class TestFramesTable(unittest.TestCase):
    """Тесты таблицы рамок."""
    
    def test_table_has_causal_verbs(self):
        """Таблица содержит каузальные глаголы."""
        self.assertTrue(is_link_verb("вызывать"))
        self.assertTrue(is_link_verb("усиливать"))
        self.assertTrue(is_link_verb("ослаблять"))
    
    def test_causal_verb_rel(self):
        """Каузальный глагол → CAUSES."""
        self.assertEqual(link_type("вызывать"), "CAUSES")
        self.assertEqual(link_type("усиливать"), "INCREASES")
        self.assertEqual(link_type("ослаблять"), "DECREASES")
    
    def test_structure_verbs(self):
        """Глаголы структуры → HAS_PART или IS_A."""
        # «состоять из» → HAS_PART (новое!)
        self.assertEqual(link_type("состоять"), "HAS_PART")
        # «содержать» → HAS_PART
        self.assertEqual(link_type("содержать"), "HAS_PART")
        # «являться» → IS_A
        self.assertEqual(link_type("являться"), "IS_A")
    
    def test_locative_verbs(self):
        """Локативные глаголы → LOCATED_IN (новое!)."""
        self.assertEqual(link_type("храниться"), "LOCATED_IN")
        self.assertEqual(link_type("находиться"), "LOCATED_IN")
        self.assertEqual(link_type("располагаться"), "LOCATED_IN")
    
    def test_depends_verbs(self):
        """Глаголы зависимости → DEPENDS_ON (новое!)."""
        self.assertEqual(link_type("зависеть"), "DEPENDS_ON")
    
    def test_made_from_verbs(self):
        """Глаголы материала → MADE_FROM (новое!)."""
        self.assertEqual(link_type("создаваться"), "MADE_FROM")
        self.assertEqual(link_type("образоваться"), "MADE_FROM")
    
    def test_transform_verbs(self):
        """Глаголы превращения → TRANSFORMS_TO."""
        self.assertEqual(link_type("превращать"), "TRANSFORMS_TO")
        self.assertEqual(link_type("превращаться"), "TRANSFORMS_TO")
    
    def test_can_do_verbs(self):
        """Глаголы способности → HAS_PROPERTY (CAN_DO хранится как свойство)."""
        self.assertEqual(link_type("мочь"), "HAS_PROPERTY")
        self.assertEqual(link_type("уметь"), "HAS_PROPERTY")
    
    def test_frame_type(self):
        """Тип рамки определяется."""
        self.assertEqual(get_frame_type("вызывать"), FrameType.CAUSAL)
        self.assertEqual(get_frame_type("храниться"), FrameType.LOCATION)
        self.assertEqual(get_frame_type("зависеть"), FrameType.DEPENDS)
    
    def test_obj_case(self):
        """Падеж объекта определяется (граммемы pymorphy3: loct, nomn)."""
        self.assertEqual(link_obj_case("вызывать"), "accs")
        self.assertEqual(link_obj_case("храниться"), "loct")
        self.assertEqual(link_obj_case("зависеть"), "gent")
    
    def test_direction(self):
        """Направление определяется."""
        self.assertEqual(link_direction("вызывать"), "src->dst")
        self.assertEqual(link_direction("храниться"), "dst<-src")


class TestFramesRelations(unittest.TestCase):
    """Тесты связи рамок с реестром отношений."""
    
    def test_all_frame_rels_in_registry(self):
        """Все отношения из рамок есть в реестре."""
        for frame in TABLE.all_frames():
            rel_id = REGISTRY.get_id(frame.rel)
            self.assertIsNotNone(
                rel_id,
                f"Отношение {frame.rel} из рамки «{frame.pattern}» не в реестре"
            )
    
    def test_new_relations_used(self):
        """Новые отношения (HAS_PART, LOCATED_IN, DEPENDS_ON, MADE_FROM) используются."""
        rels_used = set()
        for frame in TABLE.all_frames():
            rels_used.add(frame.rel)
        
        # Проверяем что новые отношения есть
        self.assertIn("HAS_PART", rels_used)
        self.assertIn("LOCATED_IN", rels_used)
        self.assertIn("DEPENDS_ON", rels_used)
        self.assertIn("MADE_FROM", rels_used)


class TestLocativeContext(unittest.TestCase):
    """Тесты локативного контекста."""
    
    def test_is_locative_context(self):
        """Определение локативного контекста."""
        self.assertTrue(is_locative_context(["хранится", "в", "банке"]))
        self.assertTrue(is_locative_context(["находится", "на", "столе"]))
        self.assertFalse(is_locative_context(["вызывает", "болезнь"]))
    
    def test_locative_preps(self):
        """Локативные предлоги определены."""
        self.assertIn("в", LOCATIVE_PREPS)
        self.assertIn("на", LOCATIVE_PREPS)
        self.assertIn("под", LOCATIVE_PREPS)


class TestAnimSuppress(unittest.TestCase):
    """Тесты подавления связки одушевлённым объектом."""
    
    def test_anim_suppresses(self):
        """Одушевлённый объект снимает связку."""
        self.assertTrue(anim_suppresses_link("вызывать", True, "accs"))
        self.assertFalse(anim_suppresses_link("вызывать", False, "accs"))
        self.assertFalse(anim_suppresses_link("вызывать", True, "gent"))
    
    def test_anim_suppress_verbs(self):
        """Глаголы с подавлением определены."""
        self.assertIn("вызывать", ANIM_SUPPRESS_VERBS)
        self.assertIn("усиливать", ANIM_SUPPRESS_VERBS)


class TestFramesCoverage(unittest.TestCase):
    """Тесты покрытия таблицы."""
    
    def test_all_patterns_have_frames(self):
        """Все шаблоны имеют рамки."""
        for pattern in TABLE.all_patterns():
            frames = TABLE.get_frames(pattern)
            self.assertGreater(len(frames), 0, f"Шаблон {pattern} без рамок")
    
    def test_table_not_empty(self):
        """Таблица не пуста."""
        self.assertGreater(len(TABLE.all_patterns()), 20)
    
    def test_key_verbs_present(self):
        """Ключевые глаголы присутствуют."""
        key_verbs = [
            "вызывать", "усиливать", "ослаблять",
            "состоять", "содержать", "являться",
            "храниться", "находиться", "зависеть",
            "превращать", "мочь", "уметь",
        ]
        for verb in key_verbs:
            self.assertTrue(is_link_verb(verb), f"Глагол «{verb}» отсутствует")


class TestLinkVerbsParity(unittest.TestCase):
    """Сверка frames.TABLE со старым link_verbs (перед полным переносом).

    Падеж и направление КАЖДОЙ связки из link_verbs должны совпадать
    (кроме НАМЕРЕННОГО перевода REQUIRES→HAS_PART для глаголов
    целого-части). Это гарантия, что перенос не сломает извлечение.
    """

    # намеренный структурный перенос: REQUIRES -> HAS_PART
    STRUCTURAL = {"состоять", "содержать", "включать", "входить"}

    # СТАРЫЙ link_verbs писал творительный падеж как "inst" — это НЕ валидная
    # граммема pymorphy3 (там CPcase — "ablt"). frames пишет верное "ablt".
    # Сам старый код на фразе с творительным упал бы; равенство проверяем
    # после нормализации падежа к одной системе имён, чтобы тест не требовал
    # тащить в живой frames неработающую граммему.
    _CASE_ALIAS = {"inst": "ablt"}

    @classmethod
    def _norm_case(cls, c):
        return cls._CASE_ALIAS.get(c, c)

    def test_case_and_direction_match(self):
        from lang.ru import link_verbs as lv
        for verb in lv.LINK_VERBS:
            self.assertTrue(is_link_verb(verb),
                            f"Связка «{verb}» есть в link_verbs, но нет в frames")
            self.assertEqual(self._norm_case(link_obj_case(verb)),
                             self._norm_case(lv.link_obj_case(verb)),
                             f"«{verb}»: падеж объекта расходится")
            self.assertEqual(link_direction(verb), lv.link_direction(verb),
                             f"«{verb}»: направление расходится")
            if verb in self.STRUCTURAL:
                self.assertEqual(link_type(verb), "HAS_PART",
                                 f"«{verb}»: должно быть HAS_PART")
            else:
                self.assertEqual(link_type(verb), lv.link_type(verb),
                                 f"«{verb}»: тип отношения расходится")

    def test_prepyatstvovat_present(self):
        """«препятствовать» не потерян при переносе."""
        self.assertTrue(is_link_verb("препятствовать"))
        self.assertEqual(link_type("препятствовать"), "DECREASES")
        self.assertEqual(link_obj_case("препятствовать"), "datv")


if __name__ == "__main__":
    unittest.main()
