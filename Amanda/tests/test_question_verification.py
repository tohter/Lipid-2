#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import simulate
from lang.ru.question_verify import verify_question_against_text
from engine.compiler import load_json


class TestQuestionVerification(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = load_json(simulate.DATA)
        cls.entities = base["entities"]

    def test_matching_terms_allow_relations_flag(self):
        story = "Кошка сожрала канарейку."
        question = "Почему кошка сожрала канарейку?"
        result = simulate.ask(story + " " + question)
        self.assertTrue(result["question_verification"]["valid"])
        self.assertIn("relations", result["thought"]["flags"])
        self.assertTrue(result["events"])

    def test_unmentioned_tractor_is_rejected_before_story_analysis(self):
        story = "Кошка сожрала канарейку."
        question = "Какого цвета трактор?"
        result = simulate.ask(story + " " + question)
        self.assertFalse(result["question_verification"]["valid"])
        self.assertEqual(result["thought"]["flags"], [])
        self.assertEqual(result["events"], [])
        self.assertTrue(result["question_verification"]["missing_terms"])

    def test_inflection_and_base_variants_match(self):
        result = verify_question_against_text(
            "Почему кошка съела канарейку?",
            "Кошка сожрала канарейку.", self.entities)
        self.assertTrue(result["valid"], result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
