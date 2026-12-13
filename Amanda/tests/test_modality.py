#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Модальность ребра: must / may / probably_not / not (два бита).

Модальность — свойство РЕБРА, а не тип отношения. Поэтому:
  - реестр отношений (ir.REL) не растёт;
  - отсутствие поля = must (старые базы читаются как утверждённые);
  - «может вызывать» и «обычно не вызывает» — разные ответы,
    а не «да» и не «не знаю»;
  - образ («будто», «как будто») и чужое мнение («казалось») НЕ
    создают знание вовсе.
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.relations import (  # noqa: E402
    MOD_MUST, MOD_MAY, MOD_PROBABLY_NOT, MOD_NOT,
    hedge_word, is_asserted, is_negative, modality_code, modality_name,
)
from lang.ru.frames import (  # noqa: E402
    detect_modality, has_comparison, is_hedged,
)

pytestmark = pytest.mark.slow

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(ROOT, "data", "lipid_base.json")


class TestModalityBits(unittest.TestCase):
    """Два бита: 00 must, 01 may, 10 probably_not, 11 not."""

    def test_default_is_zero(self):
        # Ключевое свойство: must кодируется нулём, поэтому отсутствие
        # поля в базе = must, миграция не нужна.
        self.assertEqual(MOD_MUST, 0)
        self.assertEqual(modality_code("must"), 0)

    def test_bits_layout(self):
        self.assertEqual(modality_code("may"), 0b01)
        self.assertEqual(modality_code("probably_not"), 0b10)
        self.assertEqual(modality_code("not"), 0b11)
        self.assertEqual(MOD_MAY, 1)
        self.assertEqual(MOD_PROBABLY_NOT, 2)
        self.assertEqual(MOD_NOT, 3)

    def test_roundtrip(self):
        for name in ("must", "may", "probably_not", "not"):
            self.assertEqual(modality_name(modality_code(name)), name)

    def test_unknown_falls_back_to_must(self):
        self.assertEqual(modality_code(""), MOD_MUST)
        self.assertEqual(modality_code("чепуха"), MOD_MUST)
        # Код всегда 0..3 (два бита); маска не должна терять младшие биты
        for c in range(4):
            self.assertEqual(modality_code(modality_name(c)), c)

    def test_asserted_only_must(self):
        self.assertTrue(is_asserted("must"))
        self.assertFalse(is_asserted("may"))
        self.assertFalse(is_asserted("probably_not"))
        self.assertFalse(is_asserted("not"))

    def test_negative_words(self):
        self.assertFalse(is_negative("must"))
        self.assertFalse(is_negative("may"))
        self.assertTrue(is_negative("probably_not"))
        self.assertTrue(is_negative("not"))

    def test_hedge_words(self):
        self.assertEqual(hedge_word("must"), "")
        self.assertEqual(hedge_word("may"), "может")
        self.assertEqual(hedge_word("probably_not"), "обычно не")
        self.assertEqual(hedge_word("not"), "не")

    def test_registry_not_grown(self):
        # Модальность не добавляет отношений: 26 в ir.REL.
        from engine.ir import REL
        self.assertLessEqual(len(REL), 26)
        self.assertNotIn("MAY_CAUSES", REL)


class TestModalityMarkers(unittest.TestCase):
    """Маркеры — грамматика, не предметные слова."""

    def test_possible(self):
        for s in ("Музыка может вызывать мурашки.",
                  "Иногда музыка вызывает мурашки.",
                  "Музыка бывает причиной мурашек.",
                  "Музыка способна вызывать мурашки."):
            self.assertEqual(detect_modality(s), "may", s)

    def test_probably_not(self):
        for s in ("Музыка редко вызывает головную боль.",
                  "Обычно музыка не вызывает головную боль.",
                  "Музыка изредка вызывает боль."):
            self.assertEqual(detect_modality(s), "probably_not", s)

    def test_tendency_is_may(self):
        # «склонна/склонен» и «почти всегда» — тенденция, не категоричность.
        for s in ("Память склонна идеализировать прошлое.",
                  "Он склонен верить в лучшее.",
                  "Они склонны ошибаться.",
                  "Спешка почти всегда оборачивается потерей."):
            self.assertEqual(detect_modality(s), "may", s)

    def test_tendency_negated_is_probably_not(self):
        # «почти всегда не» — это «обычно нет», а не «может».
        self.assertEqual(
            detect_modality("Спешка почти всегда не снижает точность."),
            "probably_not")

    def test_plain_always_is_not_may(self):
        # Одиночное «всегда» — категоричность, маркером may не является.
        self.assertEqual(detect_modality("Всегда идёт дождь."), "must")

    def test_plain_is_must(self):
        self.assertEqual(detect_modality("Музыка вызывает мурашки."), "must")

    def test_hedge_markers(self):
        for s in ("Он чувствует, будто жизнь теряет смысл.",
                  "Казалось, что всё рушится.",
                  "Старик был уверен, что кофе лечит болезнь."):
            self.assertTrue(is_hedged(s), s)

    def test_comparison(self):
        self.assertTrue(has_comparison("Её слова были как нож."))
        self.assertFalse(has_comparison("Музыка вызывает мурашки."))


class _TrainCase(unittest.TestCase):
    """База-копия во временной папке; оригинал не трогаем."""

    texts = ()

    @classmethod
    def setUpClass(cls):
        import simulate
        cls._saved_data = getattr(simulate, "DATA", None)
        import teachers.lexicon as lx
        lx._WIKT_PAUSE = 0
        cls.tmp = tempfile.mkdtemp()
        cls.base = os.path.join(cls.tmp, "b.json")
        cls.draft = os.path.join(cls.tmp, "d.json")
        shutil.copy(BASE, cls.base)
        json.dump({"entities": {}, "synapses": []}, open(cls.draft, "w"))
        from teachers.amanda_writer import AmandaWriter, merge_learned
        from teachers.train_text import TextTeacher
        w = AmandaWriter(base_path=cls.base, draft_path=cls.draft)
        with contextlib.redirect_stdout(io.StringIO()):
            for t in cls.texts:
                TextTeacher(writer=w).train(t)
                w.save()
                merge_learned(base_path=cls.base, draft_path=cls.draft)

    @classmethod
    def tearDownClass(cls):
        # DATA глобальный: без восстановления следующие тесты читают удалённую п а п к у
        import simulate
        if cls._saved_data:
            simulate.DATA = cls._saved_data
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def edges(self):
        b = json.load(open(self.base, encoding="utf-8"))
        ids = {int(m["id"]): l for l, m in b["entities"].items()
               if isinstance(m, dict) and "id" in m}
        out = []
        for s in b["synapses"]:
            out.append((ids.get(int(s["source"])), s["rel"],
                        ids.get(int(s["target"])),
                        s.get("modality") or "must"))
        return out

    def answer(self, q):
        import simulate
        simulate.DATA = self.base
        return simulate.ask(q).get("answer") or ""


class TestModalityInBase(_TrainCase):
    texts = ("Приятная музыка может вызывать мурашки от удовольствия.",
             "Музыка редко вызывает головную боль.")

    def test_may_written(self):
        # suggest: музыка может вызывать мурашки — это ровно то, что
        # нужно выучить из «приятной музыки», а не факт.
        got = [e for e in self.edges() if e[1] == "CAUSES"]
        self.assertTrue(got, "модальный текст не дал причинной связи")
        mods = {(a, c): m for a, _r, c, m in got}
        self.assertEqual(mods.get(("музыка", "мурашки")), "may")
        # Фаза 4.7: аргумент — ПОЛНАЯ именная группа, поэтому цель не «боль»,
        # а «головной боль» (голова + согласованное определение). Ищем по голове.
        probably = [m for (a, c), m in mods.items()
                    if a == "музыка" and "боль" in (c or "")]
        self.assertEqual(probably, ["probably_not"])

    def test_hedge_gives_nothing(self):
        # «будто» — образ, знания нет: ни одного причинного ребра.
        causal = [e for e in self.edges() if e[1] == "CAUSES"]
        self.assertEqual([e for e in causal if e[0] == "жизнь"], [])

    def test_answer_says_may(self):
        self.assertIn("может", self.answer("Что вызывает мурашки?"))
        self.assertIn("музык", self.answer("Что вызывает мурашки?"))

    def test_answer_says_probably_not(self):
        self.assertIn("обычно не", self.answer("Что вызывает головную боль?"))

    def test_unknown_stays_unknown(self):
        # Про мурашки и ползти ничего не сказано — честное «не знаю».
        a = self.answer("Что вызывает фотосинтез?")
        self.assertTrue("не нашлось" in a or "не знаю" in a, a)


class TestTendencyInBase(_TrainCase):
    texts = ("Память склонна вызывать тревогу.",
             "Спешка почти всегда снижает точность.")

    def test_tendency_written_as_may(self):
        mods = {(a, c): m for a, _r, c, m in self.edges()}
        self.assertEqual(mods.get(("память", "тревога")), "may")
        self.assertEqual(mods.get(("спешка", "точность")), "may")


class TestModalityNotFromHedge(_TrainCase):
    texts = ("Он чувствует, будто жизнь теряет всякий смысл.",)

    def test_no_edges_from_hedge(self):
        # Образ/мнение — не знание: рёбер нет вовсе.
        bad = [e for e in self.edges()
               if e[0] in ("жизнь", "смысл") or e[2] in ("жизнь", "смысл")]
        self.assertEqual(bad, [])


class TestModalityCompatibility(unittest.TestCase):
    """Старые базы: рёбра без поля modality читаются как must."""

    def test_old_base_all_must(self):
        b = json.load(open(BASE, encoding="utf-8"))
        for s in b["synapses"]:
            self.assertIn(s.get("modality") or "must",
                          ("must", "may", "probably_not", "not"))


if __name__ == "__main__":
    unittest.main()
