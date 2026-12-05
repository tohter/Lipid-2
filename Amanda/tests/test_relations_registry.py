#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Тесты реестра отношений (Фаза 2)."""
import unittest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.relations import (
    REGISTRY, RelationsRegistry, Relation,
    multiply_signs, can_traverse, get_inverse_name, get_sign,
    get_rel_dict, get_rel_by_code
)


class TestRelationsRegistry(unittest.TestCase):
    """Тесты реестра отношений."""
    
    def test_basic_relations_exist(self):
        """Базовые отношения зарегистрированы."""
        self.assertIsNotNone(REGISTRY.get_by_name("IS_A"))
        self.assertIsNotNone(REGISTRY.get_by_name("CAUSES"))
        self.assertIsNotNone(REGISTRY.get_by_name("REQUIRES"))
    
    def test_new_relations_exist(self):
        """Новые отношения (Фаза 2) зарегистрированы."""
        self.assertIsNotNone(REGISTRY.get_by_name("HAS_PART"))
        self.assertIsNotNone(REGISTRY.get_by_name("MADE_FROM"))
        self.assertIsNotNone(REGISTRY.get_by_name("LOCATED_IN"))
        self.assertIsNotNone(REGISTRY.get_by_name("DEPENDS_ON"))
        self.assertIsNotNone(REGISTRY.get_by_name("HAS_PROPERTY"))
        self.assertIsNotNone(REGISTRY.get_by_name("SYNONYM"))
    
    def test_ids_match_ir_py(self):
        """Числовые ID совпадают с ir.py."""
        from engine.ir import REL
        
        # Базовые отношения должны совпадать
        self.assertEqual(REGISTRY.get_id("IS_A"), REL["IS_A"])
        self.assertEqual(REGISTRY.get_id("CAUSES"), REL["CAUSES"])
        self.assertEqual(REGISTRY.get_id("REQUIRES"), REL["REQUIRES"])
        self.assertEqual(REGISTRY.get_id("INCREASES"), REL["INCREASES"])
        self.assertEqual(REGISTRY.get_id("DECREASES"), REL["DECREASES"])
    
    def test_new_ids_unique(self):
        """Новые отношения имеют уникальные ID."""
        ids = REGISTRY.all_ids()
        self.assertEqual(len(ids), len(set(ids)), "Дубликаты ID!")
    
    def test_inverse_relations(self):
        """Обратные отношения определены."""
        self.assertEqual(REGISTRY.inverse_of("IS_A"), "IS_A_INVERSE")
        self.assertEqual(REGISTRY.inverse_of("HAS_PART"), "PART_OF")
        self.assertEqual(REGISTRY.inverse_of("LOCATED_IN"), "CONTAINS")
    
    def test_transitive_relations(self):
        """Транзитивность определена."""
        self.assertTrue(REGISTRY.is_transitive("IS_A"))
        self.assertTrue(REGISTRY.is_transitive("TRANSFORMS_TO"))
        self.assertTrue(REGISTRY.is_transitive("SYNONYM"))
        self.assertFalse(REGISTRY.is_transitive("CAUSES"))
        self.assertFalse(REGISTRY.is_transitive("HAS_PART"))
    
    def test_signs(self):
        """Знаки влияния определены."""
        self.assertEqual(REGISTRY.sign_of("INCREASES"), +1)
        self.assertEqual(REGISTRY.sign_of("DECREASES"), -1)
        self.assertEqual(REGISTRY.sign_of("CAUSES"), +1)
        self.assertEqual(REGISTRY.sign_of("IS_A"), 0)
        self.assertEqual(REGISTRY.sign_of("HAS_PART"), 0)


class TestSignMultiplication(unittest.TestCase):
    """Тесты перемножения знаков."""
    
    def test_positive_times_positive(self):
        self.assertEqual(multiply_signs(+1, +1), +1)
    
    def test_positive_times_negative(self):
        self.assertEqual(multiply_signs(+1, -1), -1)
    
    def test_negative_times_negative(self):
        self.assertEqual(multiply_signs(-1, -1), +1)
    
    def test_zero_times_anything(self):
        self.assertEqual(multiply_signs(0, +1), 0)
        self.assertEqual(multiply_signs(0, -1), 0)
        self.assertEqual(multiply_signs(0, 0), 0)


class TestTraversalRules(unittest.TestCase):
    """Тесты правил обхода графа."""
    
    def test_can_traverse_transitive(self):
        self.assertTrue(can_traverse("IS_A"))
        self.assertTrue(can_traverse("SYNONYM"))
    
    def test_cannot_traverse_non_transitive(self):
        self.assertFalse(can_traverse("CAUSES"))
        self.assertFalse(can_traverse("HAS_PART"))
    
    def test_get_inverse_name(self):
        self.assertEqual(get_inverse_name("HAS_PART"), "PART_OF")
        self.assertEqual(get_inverse_name("LOCATED_IN"), "CONTAINS")
    
    def test_get_sign(self):
        self.assertEqual(get_sign("INCREASES"), +1)
        self.assertEqual(get_sign("DECREASES"), -1)
        self.assertEqual(get_sign("IS_A"), 0)


class TestExportFunctions(unittest.TestCase):
    """Тесты функций экспорта для совместимости."""
    
    def test_get_rel_dict(self):
        """Словарь имя -> ID."""
        d = get_rel_dict()
        self.assertIn("IS_A", d)
        self.assertIn("HAS_PART", d)
        self.assertEqual(d["IS_A"], 0x01)
    
    def test_get_rel_by_code(self):
        """Словарь ID -> имя."""
        d = get_rel_by_code()
        self.assertIn(0x01, d)
        self.assertEqual(d[0x01], "IS_A")


class TestCustomRegistry(unittest.TestCase):
    """Тесты с кастомным реестром."""
    
    def test_custom_registry(self):
        """Можно создать свой реестр."""
        reg = RelationsRegistry()
        # По умолчанию содержит все отношения
        self.assertIsNotNone(reg.get_by_name("IS_A"))
        self.assertIsNotNone(reg.get_by_name("HAS_PART"))


if __name__ == "__main__":
    unittest.main()
