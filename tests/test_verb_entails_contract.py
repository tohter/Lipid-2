"""Контракт направленного семантического родства глаголов (ENTAILS).

Механизм Жозефины (решение владельца): «сожрать» и «съесть» связываются НЕ
поиском по корню (корни «есть»/«жрать» разные) и НЕ обычным графом IS_A, а
направленным лексическим отношением в данных (колонка entails в
verb_classification.csv). Направленность — главное свойство:

  «сожрать» влечёт «съесть»:  если действие «сожрать» произошло, произошло и
                             «съесть». Вопрос «почему сожрала» находит
                             событие «съела».
  «съесть» НЕ влечёт «сожрать»:  обратное недопустимо — «сожрать» несёт
                             агрессивный оттенок, «съесть» нейтрально.
                             Вопрос «почему съела» НЕ должен подхватывать
                             агрессивное «сожрала».

Данные — в data/, код (тонкая прослойка brain/verb_entails.py) только читает.
Ядро (парсер, схемы, граф, core.morph) не трогается. Нет данных о родстве —
матчинг остаётся точным (честный отказ, а не выдумка).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from brain.verb_entails import entails_targets, verbs_match


class TestVerbEntails(unittest.TestCase):
    # ── направленность (главный закон Жозефины) ────────────────
    def test_entails_forward(self):
        """«сожрать» направленно влечёт «съесть»: вопрос о «сожрать» находит
        событие «съесть»."""
        self.assertTrue(verbs_match("сожрать", "съесть"))

    def test_entails_not_backward(self):
        """«съесть» НЕ влечёт «сожрать»: обратное недопустимо. Иначе подменим
        агрессивный оттенок нейтральным."""
        self.assertFalse(verbs_match("съесть", "сожрать"))

    def test_exact_match_still_works(self):
        """Точное совпадение лемм — по-прежнему да."""
        self.assertTrue(verbs_match("сожрать", "сожрать"))
        self.assertTrue(verbs_match("съесть", "съесть"))

    # ── честность ───────────────────────────────────────────────
    def test_no_relation_is_false(self):
        """Нет данных о родстве — не выдумываем связь."""
        self.assertFalse(verbs_match("сожрать", "убить"))
        self.assertFalse(verbs_match("рассказать", "рассказывать"))

    def test_empty_lemma_false(self):
        """Пустые леммы — не матчим."""
        self.assertFalse(verbs_match("", "съесть"))
        self.assertFalse(verbs_match("сожрать", ""))
        self.assertFalse(verbs_match("", ""))

    # ── данные, не код ──────────────────────────────────────────
    def test_entails_targets_from_data(self):
        """Цели ENTAILS читаются из данных: у «сожрать» — «съесть»."""
        self.assertIn("съесть", entails_targets("сожрать"))

    def test_unknown_lemma_no_targets(self):
        """Неизвестная лемма — пустые цели (нет выдумки)."""
        self.assertEqual(entails_targets("съесть"), frozenset())
        self.assertEqual(entails_targets("несуществующий_глагол"), frozenset())


if __name__ == "__main__":
    unittest.main()