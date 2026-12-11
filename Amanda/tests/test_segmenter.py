# -*- coding: utf-8 -*-
"""Тесты адаптера разбивки `lang.ru.segmenter` (фаза 4 задания 2).

Проверяем:
  * `RegexSegmenter` — точное старое поведение `TextTeacher.sentences()`;
  * `RazdelSegmenter` — сокращения, инициалы, дроби, кавычки, «?!»
    (тесты пропускаются, если razdel не установлен);
  * фильтр заголовков работает ПОВЕРХ любого разбиения;
  * выбор через `AMANDA_SEGMENTER` и откат на regex;
  * `TextTeacher.sentences()` делегирует адаптеру.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from lang.ru import segmenter  # noqa: E402
from lang.ru.segmenter import (  # noqa: E402
    RegexSegmenter, RazdelSegmenter, get_segmenter)
from teachers.train_text import TextTeacher  # noqa: E402

try:
    import razdel  # noqa: F401
    HAS_RAZDEL = True
except ImportError:
    HAS_RAZDEL = False


def _clear_cache():
    segmenter._CACHE.clear()


class TestRegexSegmenter(unittest.TestCase):
    """Старое поведение: регэксп + фильтр заголовков."""

    def setUp(self):
        self.seg = RegexSegmenter()

    def test_simple(self):
        self.assertEqual(
            self.seg.sentences("Первое предложение. Второе предложение."),
            ["Первое предложение.", "Второе предложение."])

    def test_abbreviations_split_old_way(self):
        # старое поведение: «т.е.» рвётся — это и есть минус regex-разбора,
        # который чинит razdel; фиксируем его как эталон отката
        self.assertEqual(
            self.seg.sentences("Это важно, т.е. очень важно."),
            ["Это важно, т.", "е.", "очень важно."])

    def test_heading_filtered(self):
        text = "Физика:\nКвантовая декогеренция описывает переход."
        self.assertEqual(self.seg.sentences(text),
                         ["Квантовая декогеренция описывает переход."])

    def test_empty(self):
        self.assertEqual(self.seg.sentences(""), [])
        self.assertEqual(self.seg.sentences(None), [])


@unittest.skipUnless(HAS_RAZDEL, "razdel не установлен (опциональная зависимость)")
class TestRazdelSegmenter(unittest.TestCase):
    def setUp(self):
        self.seg = RazdelSegmenter()

    def test_abbreviations(self):
        self.assertEqual(
            self.seg.sentences("Это важно, т.е. очень важно."),
            ["Это важно, т.е. очень важно."])
        self.assertEqual(
            self.seg.sentences("Нужны ложки, вилки и т.д. Потом пришёл он."),
            ["Нужны ложки, вилки и т.д.", "Потом пришёл он."])

    def test_initials_and_decimals(self):
        self.assertEqual(
            self.seg.sentences("Пришёл С. Иванов. Давление 3.14 атмосферы."),
            ["Пришёл С. Иванов.", "Давление 3.14 атмосферы."])

    def test_dialogue_author_words(self):
        # N10: слова автора после прямой речи — часть той же конструкции
        self.assertEqual(
            self.seg.sentences("— Отличная погода! — проворчал он, промокнув."),
            ["— Отличная погода! — проворчал он, промокнув."])

    def test_heading_filtered(self):
        # фильтр заголовков работает и поверх razdel
        text = "Физика:\nКвантовая декогеренция описывает переход."
        self.assertEqual(self.seg.sentences(text),
                         ["Квантовая декогеренция описывает переход."])

    def test_empty(self):
        self.assertEqual(self.seg.sentences(""), [])
        self.assertEqual(self.seg.sentences(None), [])


class TestFactory(unittest.TestCase):
    def setUp(self):
        _clear_cache()
        self._env = os.environ.pop("AMANDA_SEGMENTER", None)

    def tearDown(self):
        if self._env is None:
            os.environ.pop("AMANDA_SEGMENTER", None)
        else:
            os.environ["AMANDA_SEGMENTER"] = self._env
        _clear_cache()

    def test_explicit_regex(self):
        self.assertIsInstance(get_segmenter("regex"), RegexSegmenter)

    def test_auto_falls_back_without_razdel(self):
        # в общем .venv razdel нет: auto обязан дать regex, а не упасть
        seg = get_segmenter()
        self.assertIsInstance(seg, (RegexSegmenter, RazdelSegmenter))
        if not HAS_RAZDEL:
            self.assertIsInstance(seg, RegexSegmenter)

    def test_env_forces_regex(self):
        os.environ["AMANDA_SEGMENTER"] = "regex"
        _clear_cache()
        self.assertIsInstance(get_segmenter(), RegexSegmenter)

    @unittest.skipUnless(HAS_RAZDEL, "razdel не установлен")
    def test_env_forces_razdel(self):
        os.environ["AMANDA_SEGMENTER"] = "razdel"
        _clear_cache()
        self.assertIsInstance(get_segmenter(), RazdelSegmenter)

    def test_bad_env_value(self):
        os.environ["AMANDA_SEGMENTER"] = "что-то"
        _clear_cache()
        with self.assertRaises(ValueError):
            get_segmenter()

    def test_cache(self):
        self.assertIs(get_segmenter("regex"), get_segmenter("regex"))


class TestTeacherDelegation(unittest.TestCase):
    def setUp(self):
        _clear_cache()
        self._env = os.environ.pop("AMANDA_SEGMENTER", None)
        self.teacher = TextTeacher()

    def tearDown(self):
        if self._env is None:
            os.environ.pop("AMANDA_SEGMENTER", None)
        else:
            os.environ["AMANDA_SEGMENTER"] = self._env
        _clear_cache()

    def test_sentences_delegates(self):
        # TextTeacher.sentences() даёт то же, что адаптер
        text = "Кошка спит. Птица поёт."
        self.assertEqual(self.teacher.sentences(text),
                         get_segmenter().sentences(text))

    def test_heading_not_glued(self):
        # заголовок не склеивается с телом абзаца (оба сегментера)
        text = "Физика:\nКвантовая декогеренция описывает переход."
        self.assertEqual(self.teacher.sentences(text),
                         ["Квантовая декогеренция описывает переход."])


if __name__ == "__main__":
    unittest.main()
