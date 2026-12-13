"""Падеж по СОГЛАСОВАНИЮ и ПОЗИЦИИ: мусорные понятия не пишутся.

Причина (вариант А, п.3 задания 4): pymorphy отдаёт первым самый частый
разбор формы, а не верный по контексту. У формы «пар» первый разбор —
родительный падеж от «пара» (вес 0,92), у «водяной» — существительное.
Из-за этого в базу попадало мусорное понятие «пара» вместо «пар»,
и связи `located_in`/`rel_can_do` получали не того родителя.

Лечим в движке, а не отключением связей: разбор выбирается
  1) по согласованию с определением слева («водяной пар» → «пар»),
  2) по позиции подлежащего («Пар содержится в воздухе» → «пар»).

Знаний тут нет — только грамматика, поэтому тесты проверяют формы,
а не слова из предметной области.
"""
import os
import unittest

from teachers.train_text import TextTeacher


class AgreementLemmaTest(unittest.TestCase):
    """Разбор выбирается по согласованию, а не по весу словаря."""

    def setUp(self):
        self.t = TextTeacher(writer=None)

    def _lem(self, sent):
        return [(x["raw"], x["lemma"]) for x in self.t._tokens_with_morph(sent)
                if x["pos"] == "NOUN"]

    def test_adjective_agreement_picks_masculine(self):
        """«водяной пар» → «пар»: определение masc/nomn отсекает «пара» femn/gent."""
        lemmas = dict(self._lem("водяной пар содержит влагу"))
        self.assertEqual(lemmas.get("пар"), "пар")

    def test_agreement_does_not_touch_other_nouns(self):
        """Соседние слова с согласованием не портятся."""
        lemmas = dict(self._lem("водяной пар содержит влагу"))
        self.assertEqual(lemmas.get("влагу"), "влага")

    def test_subject_position_gives_nominative(self):
        """Слово перед сказуемым в начале клаузы — подлежащее, именительный."""
        lemmas = dict(self._lem("Пар содержится в воздухе при нагревании."))
        self.assertEqual(lemmas.get("Пар"), "пар")

    def test_genitive_after_noun_is_kept(self):
        """Родительный при имени не «исправляется» в именительный."""
        lemmas = dict(self._lem("Плотность зависит от температуры."))
        self.assertEqual(lemmas.get("температуры"), "температура")


class ConceptsHaveNoCaseJunkTest(unittest.TestCase):
    """Понятия из текста не должны содержать падежный мусор."""

    def setUp(self):
        self.t = TextTeacher(writer=None)

    def test_par_not_para(self):
        """«Пар содержится в воздухе» не рождает понятие «пара»."""
        concepts = self.t._extract_concepts(
            "Пар содержится в воздухе при нагревании.")
        self.assertIn("пар", concepts)
        self.assertNotIn("пара", concepts)

    def test_water_vapour_concept(self):
        """«водяной пар» тоже даёт «пар», а не «пара»."""
        concepts = self.t._extract_concepts("Водяной пар находится в воздухе.")
        self.assertIn("пар", concepts)
        self.assertNotIn("пара", concepts)

    def test_plain_noun_not_changed(self):
        """Обычное понятие остаётся собой."""
        concepts = self.t._extract_concepts("Информация хранится в ядре.")
        self.assertIn("информация", concepts)
        self.assertIn("ядро", concepts)


class LocativeUsesAgreedLemmaTest(unittest.TestCase):
    """Локативная связка берёт готовые леммы, не пере-лемматизирует."""

    def setUp(self):
        self.t = TextTeacher(writer=None)

    def test_content_is_par(self):
        pair = self.t._analyze_locative(
            "Водяной пар, содержащийся в воздухе, достигает насыщения.")
        self.assertIsNotNone(pair)
        place, content = pair
        self.assertEqual(content, "пар")
        self.assertEqual(place, "воздух")

    def test_content_is_informaciya(self):
        pair = self.t._analyze_locative("Информация хранится в ядре.")
        self.assertEqual(pair, ("ядро", "информация"))


if __name__ == "__main__":
    unittest.main()
