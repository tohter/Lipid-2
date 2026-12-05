#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Тесты модуля отрицания (Фаза 8)."""
import unittest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.negation import (
    Polarity, NegationType, NegationContext,
    NegationDetector, PolarityStore, NegationResolver,
    has_negation, detect_negation
)


class TestPolarity(unittest.TestCase):
    """Тесты полярности."""
    
    def test_polarity_values(self):
        """Значения полярности."""
        self.assertEqual(Polarity.NEGATIVE, -1)
        self.assertEqual(Polarity.NEUTRAL, 0)
        self.assertEqual(Polarity.POSITIVE, 1)
    
    def test_polarity_inversion(self):
        """Инверсия полярности."""
        self.assertEqual(Polarity(-Polarity.POSITIVE), Polarity.NEGATIVE)
        self.assertEqual(Polarity(-Polarity.NEGATIVE), Polarity.POSITIVE)


class TestNegationType(unittest.TestCase):
    """Тесты типов отрицания."""
    
    def test_negation_types_exist(self):
        """Все типы отрицания существуют."""
        self.assertIsNotNone(NegationType.NONE)
        self.assertIsNotNone(NegationType.NOT)
        self.assertIsNotNone(NegationType.WITHOUT)
        self.assertIsNotNone(NegationType.NEVER)
        self.assertIsNotNone(NegationType.NOBODY)
        self.assertIsNotNone(NegationType.NOTHING)
        self.assertIsNotNone(NegationType.NOWHERE)


class TestNegationDetector(unittest.TestCase):
    """Тесты детектора отрицаний."""
    
    def setUp(self):
        self.detector = NegationDetector()
    
    def test_detect_not(self):
        """Обнаружение «не»."""
        tokens = ["кошка", "не", "спит"]
        ctx = self.detector.detect(tokens)
        
        self.assertIsNotNone(ctx)
        self.assertEqual(ctx.type, NegationType.NOT)
        self.assertEqual(ctx.polarity, Polarity.NEGATIVE)
    
    def test_detect_without(self):
        """Обнаружение «без»."""
        tokens = ["без", "воды", "животных", "не", "выживает"]
        ctx = self.detector.detect(tokens)
        
        self.assertIsNotNone(ctx)
        self.assertEqual(ctx.type, NegationType.WITHOUT)
    
    def test_detect_never(self):
        """Обнаружение «никогда»."""
        tokens = ["кошка", "никогда", "не", "спит"]
        ctx = self.detector.detect(tokens)
        
        self.assertIsNotNone(ctx)
        self.assertEqual(ctx.type, NegationType.NEVER)
    
    def test_no_negation(self):
        """Нет отрицания."""
        tokens = ["кошка", "спит", "на", "диване"]
        ctx = self.detector.detect(tokens)
        
        self.assertIsNone(ctx)
    
    def test_negation_scope(self):
        """Область отрицания."""
        tokens = ["кошка", "не", "спит", "вчера"]
        ctx = self.detector.detect(tokens)
        
        self.assertIsNotNone(ctx)
        self.assertIn("спит", ctx.scope)


class TestPolarityStore(unittest.TestCase):
    """Тесты хранилища полярности."""
    
    def setUp(self):
        self.store = PolarityStore()
    
    def test_add_positive(self):
        """Добавление положительной связи."""
        self.store.add(1, 2, "CAUSES", Polarity.POSITIVE)
        
        syn = self.store.get(1, 2, "CAUSES")
        self.assertIsNotNone(syn)
        self.assertEqual(syn.polarity, Polarity.POSITIVE)
    
    def test_add_negative(self):
        """Добавление отрицательной связи."""
        self.store.add(1, 2, "CAUSES", Polarity.NEGATIVE)
        
        syn = self.store.get(1, 2, "CAUSES")
        self.assertIsNotNone(syn)
        self.assertEqual(syn.polarity, Polarity.NEGATIVE)
    
    def test_negate(self):
        """Инверсия полярности."""
        self.store.add(1, 2, "CAUSES", Polarity.POSITIVE)
        self.store.negate(1, 2, "CAUSES")
        
        syn = self.store.get(1, 2, "CAUSES")
        self.assertEqual(syn.polarity, Polarity.NEGATIVE)
    
    def test_find_by_polarity(self):
        """Поиск по полярности."""
        self.store.add(1, 2, "CAUSES", Polarity.POSITIVE)
        self.store.add(3, 4, "CAUSES", Polarity.NEGATIVE)
        
        positive = self.store.find_by_polarity(1, "CAUSES", Polarity.POSITIVE)
        self.assertEqual(len(positive), 1)
        
        negative = self.store.find_by_polarity(3, "CAUSES", Polarity.NEGATIVE)
        self.assertEqual(len(negative), 1)


class TestNegationResolver(unittest.TestCase):
    """Тесты разрешателя отрицаний."""
    
    def setUp(self):
        self.resolver = NegationResolver()
    
    def test_resolve_question_with_negation(self):
        """Вопрос с отрицанием."""
        has_neg, scope = self.resolver.resolve_question("что не вызывает болезнь?")
        
        self.assertTrue(has_neg)
        # scope содержит слова ПОСЛЕ отрицания, а не само отрицание
    
    def test_resolve_question_without_negation(self):
        """Вопрос без отрицания."""
        has_neg, scope = self.resolver.resolve_question("что вызывает болезнь?")
        
        self.assertFalse(has_neg)
        self.assertEqual(len(scope), 0)
    
    def test_apply_negation(self):
        """Применение отрицания к ответу."""
        answer = "Это кошка"
        
        negated = self.resolver.apply_negation(answer, True)
        self.assertTrue(negated.startswith("Не"))
        
        not_negated = self.resolver.apply_negation(answer, False)
        self.assertEqual(not_negated, answer)


class TestNegationFunctions(unittest.TestCase):
    """Тесты функций отрицания."""
    
    def test_has_negation(self):
        """Функция has_negation."""
        self.assertTrue(has_negation("кошка не спит"))
        self.assertFalse(has_negation("кошка спит"))
    
    def test_detect_negation(self):
        """Функция detect_negation."""
        ctx = detect_negation("кошка не спит")
        
        self.assertIsNotNone(ctx)
        self.assertEqual(ctx.type, NegationType.NOT)
        
        ctx = detect_negation("кошка спит")
        self.assertIsNone(ctx)


class TestNegationIntegration(unittest.TestCase):
    """Интеграционные тесты отрицания."""
    
    def test_negation_particles_registered(self):
        """Отрицательные частицы зарегистрированы."""
        detector = NegationDetector()
        
        self.assertIn("не", detector.NEGATION_PARTICLES)
        self.assertIn("без", detector.NEGATION_PARTICLES)
        self.assertIn("никогда", detector.NEGATION_PARTICLES)
        self.assertIn("никто", detector.NEGATION_PARTICLES)
    
    def test_negation_amplifiers_registered(self):
        """Усилители отрицания зарегистрированы."""
        detector = NegationDetector()
        
        self.assertIn("вовсе", detector.NEGATION_AMPLIFIERS)
        self.assertIn("отнюдь", detector.NEGATION_AMPLIFIERS)
    
    def test_negation_limiters_registered(self):
        """Ограничители отрицания зарегистрированы."""
        detector = NegationDetector()
        
        self.assertIn("только", detector.NEGATION_LIMITERS)
        self.assertIn("лишь", detector.NEGATION_LIMITERS)


if __name__ == "__main__":
    unittest.main()
