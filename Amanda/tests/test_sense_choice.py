"""Разные смыслы одного слова — разные карточки (задание Виктора).

«Водяной» значит:
  1. прилагательное от воды — «Водяной пар приводит в движение крыльчатку
     насоса» (смысл «влага, прозрачная бесцветная жидкость»);
  2. сказочное существо — «Водяной всплыл на поверхности озера» (хозяин
     водных вместилищ в поверьях).

Различатель смыслов — `lang/ru/context.py`, две приметы по порядку:
  * ПОС по ПОЗИЦИИ (определение перед существительным / подлежащее перед
    сказуемым) — первая;
  * синсет RuWordNet по контексту текста — вторая.

Главное свойство: РАЗНЫЕ смыслы дают РАЗНЫЕ ключи карточки, то есть
разные карточки и разные ID. Одинаковые смыслы — один ключ.
"""
import unittest

from lang.ru import context as ctx
from teachers.train_text import TextTeacher


VAPOUR = "Водяной пар приводит в движение крыльчатку насоса."
SPIRIT = "Водяной всплыл на поверхности озера."


class SenseOfVodyanoyTest(unittest.TestCase):
    """Ваш пример: два предложения — два смысла."""

    @classmethod
    def setUpClass(cls):
        cls.t = TextTeacher(writer=None)
        cls.cache = {}

    def _sense(self, sent):
        if sent in self.cache:
            return self.cache[sent]
        toks = self.t._tokens_with_morph(sent)
        prev = toks[0] if False else None
        nxt = toks[1] if len(toks) > 1 else None
        r = ctx.choose_sense("водяной", toks[0].get("readings") or [],
                             prev, nxt, context=set())
        self.cache[sent] = r
        return r

    def test_vapour_is_adjective(self):
        """«Водяной пар» — прилагательное."""
        self.assertEqual(self._sense(VAPOUR)["pos"], "ADJF")

    def test_spirit_is_noun(self):
        """«Водяной всплыл» — существительное."""
        self.assertEqual(self._sense(SPIRIT)["pos"], "NOUN")

    def test_different_keys(self):
        """Ключи РАЗНЫЕ: два смысла — две карточки, два ID."""
        k1 = ctx.sense_key("водяной", self._sense(VAPOUR)["synset"])
        k2 = ctx.sense_key("водяной", self._sense(SPIRIT)["synset"])
        self.assertNotEqual(k1, k2, msg=f"{k1} == {k2}")

    def test_keys_are_distinguishable(self):
        """Ключ содержит id синсета — значит карточки не слипнутся."""
        k1 = ctx.sense_key("водяной", self._sense(VAPOUR)["synset"])
        self.assertTrue(k1.startswith("водяной#"), k1)

    def test_meanings_differ(self):
        """Смыслы действительно разные (не один синсет на оба случая)."""
        d1 = self._sense(VAPOUR)["synset"]["definition"].lower()
        d2 = self._sense(SPIRIT)["synset"]["definition"].lower()
        self.assertNotEqual(d1, d2)
        # прилагательное говорит про воду/влага, существо — про поверья
        self.assertIn("влага", d1)
        self.assertIn("поверь", d2)

    def test_decided_by_pos(self):
        """Оба случая решены первой приметой — ПОС, а не контекстом."""
        self.assertEqual(self._sense(VAPOUR)["by"], "pos")
        self.assertEqual(self._sense(SPIRIT)["by"], "pos")


class SenselessKeepsLemmaTest(unittest.TestCase):
    """Где смысл не различить — ключ остаётся леммой (старое поведение)."""

    def setUp(self):
        self.t = TextTeacher(writer=None)

    def _key(self, word, sent):
        toks = self.t._tokens_with_morph(sent)
        r = ctx.choose_sense(word, toks[0].get("readings") or [], None,
                             toks[1] if len(toks) > 1 else None, context=set())
        return ctx.sense_key(word, r["synset"]), r

    def test_left_edge_single_meaning(self):
        """Слово с ОДНИМ синсетом не дробится: ключ = лемма.

        У «кошки» в RuWordNet три синсета (КОШАЧЬИ, КОШКИ ДЛЯ ЛАЗАНИЯ,
        ДОМАШНЯЯ КОШКА) — неоднозначность честная, а не ошибка. Без
        контекста её нельзя разрешить, поэтому ключ должен остаться
        леммой, а ambiguous быть True.
        """
        key, r = self._key("кошка", "Кошка спит.")
        self.assertEqual(key, "кошка")
        self.assertTrue(r["ambiguous"])

    def test_no_context_keeps_plain_key(self):
        """Без контекста и без ПОС синсет не выбирается — ключ чистый."""
        key, r = self._key("вода", "Вода гасит огонь.")
        self.assertEqual(key, "вода")
        self.assertIsNone(r["synset"])

    def test_no_synset_no_suffix(self):
        """Нет синсета — нет «#id»: ключ остаётся чистым словом."""
        key = ctx.sense_key("заумнослово", None)
        self.assertEqual(key, "заумнослово")


class PosByContextTest(unittest.TestCase):
    """ПОС по позиции — только грамматика."""

    def test_definition_before_noun(self):
        r = ctx.pos_by_context(
            [{"pos": "ADJF"}, {"pos": "NOUN"}],
            prev=None, nxt={"pos": "NOUN"})
        self.assertEqual(r, "ADJF")

    def test_subject_before_verb(self):
        r = ctx.pos_by_context(
            [{"pos": "ADJF"}, {"pos": "NOUN"}],
            prev=None, nxt={"pos": "VERB"})
        self.assertEqual(r, "NOUN")

    def test_unambiguous_form_is_not_guessed(self):
        """Форма только существительное — возвращаем её, спорить не о чем."""
        r = ctx.pos_by_context([{"pos": "NOUN"}], prev=None, nxt=None)
        self.assertEqual(r, "NOUN")

    def test_no_context_no_claim(self):
        """Двусмысленная форма без соседей — не гадаем."""
        r = ctx.pos_by_context([{"pos": "ADJF"}, {"pos": "NOUN"}],
                               prev=None, nxt=None)
        self.assertIsNone(r)


if __name__ == "__main__":
    unittest.main()
