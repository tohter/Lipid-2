#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Тесты модуля вопросов и думалки (Фаза 5)."""
import unittest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.questions import (
    QuestionType, QuestionClassifier, Thinker, Answer,
    answer_question
)
from engine.relations import REGISTRY


class TestQuestionClassifier(unittest.TestCase):
    """Тесты классификатора вопросов."""
    
    def setUp(self):
        self.classifier = QuestionClassifier()
    
    def test_definition_questions(self):
        """Вопросы-определения."""
        self.assertEqual(
            self.classifier.classify("что такое кошка?"),
            QuestionType.DEFINITION
        )
        self.assertEqual(
            self.classifier.classify("кто такой хищник?"),
            QuestionType.DEFINITION
        )
    
    def test_location_questions(self):
        """Вопросы о местоположении."""
        self.assertEqual(
            self.classifier.classify("где хранится информация?"),
            QuestionType.LOCATION
        )
        self.assertEqual(
            self.classifier.classify("где находится ядро?"),
            QuestionType.LOCATION
        )
    
    def test_cause_questions(self):
        """Вопросы о причине."""
        self.assertEqual(
            self.classifier.classify("что вызывает болезнь?"),
            QuestionType.CAUSE
        )
    
    def test_effect_questions(self):
        """Вопросы об эффекте."""
        self.assertEqual(
            self.classifier.classify("что усиливает иммунитет?"),
            QuestionType.EFFECT
        )
        self.assertEqual(
            self.classifier.classify("что ослабляет защиту?"),
            QuestionType.EFFECT
        )
    
    def test_composition_questions(self):
        """Вопросы о составе."""
        self.assertEqual(
            self.classifier.classify("из чего состоит клетка?"),
            QuestionType.COMPOSITION
        )
    
    def test_depends_questions(self):
        """Вопросы о зависимости."""
        self.assertEqual(
            self.classifier.classify("от чего зависит успех?"),
            QuestionType.DEPENDS
        )
    
    def test_action_questions(self):
        """Вопросы о действии."""
        self.assertEqual(
            self.classifier.classify("что делает кошка?"),
            QuestionType.ACTION
        )
    
    def test_capability_questions(self):
        """Вопросы о способности."""
        self.assertEqual(
            self.classifier.classify("может ли кошка летать?"),
            QuestionType.CAPABILITY
        )
    
    def test_unknown_questions(self):
        """Неизвестные вопросы."""
        self.assertEqual(
            self.classifier.classify("какая погода?"),
            QuestionType.UNKNOWN
        )


class TestQuestionTypes(unittest.TestCase):
    """Тесты типов вопросов."""
    
    def test_all_types_have_values(self):
        """Все типы вопросов имеют значения."""
        for qt in QuestionType:
            self.assertIsNotNone(qt.value)
    
    def test_question_types_count(self):
        """Количество типов вопросов."""
        self.assertGreaterEqual(len(list(QuestionType)), 8)


class TestThinkerInterface(unittest.TestCase):
    """Тесты интерфейса думалки."""
    
    def test_thinker_class_exists(self):
        """Класс Thinker существует."""
        self.assertTrue(callable(Thinker))
    
    def test_answer_question_function_exists(self):
        """Функция answer_question существует."""
        self.assertTrue(callable(answer_question))


class TestQuestionIntegration(unittest.TestCase):
    """Интеграционные тесты вопросов."""
    
    def test_classifier_covers_common_questions(self):
        """Классификатор покрывает частые вопросы."""
        classifier = QuestionClassifier()
        
        common_questions = [
            ("что такое X", QuestionType.DEFINITION),
            ("где хранится X", QuestionType.LOCATION),
            ("что вызывает X", QuestionType.CAUSE),
            ("что усиливает X", QuestionType.EFFECT),
            ("из чего состоит X", QuestionType.COMPOSITION),
            ("от чего зависит X", QuestionType.DEPENDS),
            ("что делает X", QuestionType.ACTION),
            ("может ли X", QuestionType.CAPABILITY),
        ]
        
        for question, expected_type in common_questions:
            result = classifier.classify(question)
            self.assertEqual(
                result, expected_type,
                f"Вопрос «{question}» классифицирован как {result}, ожидался {expected_type}"
            )


if __name__ == "__main__":
    unittest.main()
