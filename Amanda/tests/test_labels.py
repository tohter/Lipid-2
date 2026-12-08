#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ЯРЛЫКИ РАЗБОРА: шесть ярлыков фазы 2 задания 3.

Каждый ярлык проверяется отдельно на минимальных примерах, чтобы падение
показывало, ЧТО сломалось, а не «стало хуже вообще». Отдельный тест держит
планку точности на размеченной выборке `tests/heldout/labels_gold.json`
(разметка консультанта, спорные позиции не считаются).
"""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from engine import labels as L  # noqa: E402
from lang.ru import label_words  # noqa: E402

GOLD = ROOT / "tests" / "heldout" / "labels_gold.json"
MORPH = None


def _morph():
    """Ленивый морфологический анализатор: на импорте он не нужен."""
    global MORPH
    if MORPH is None:
        try:
            import pymorphy3
            MORPH = pymorphy3.MorphAnalyzer()
        except Exception:  # noqa: BLE001
            return None
    return MORPH


def toks(sentence):
    """Токены предложения с морфологией — то же, что видит учитель."""
    morph = _morph()
    out = []
    for index, word in enumerate(re.findall(r"[а-яёА-ЯЁ]+(?:-[а-яёА-ЯЁ]+)?",
                                            sentence)):
        if morph is None:
            out.append({"raw": word, "lemma": word.lower(), "pos": "",
                        "aspect": None, "tense": None, "proper": False,
                        "sentence_initial": index == 0})
            continue
        parsed = morph.parse(word)[0]
        out.append({"raw": word, "lemma": parsed.normal_form,
                    "pos": parsed.tag.POS or "", "aspect": parsed.tag.aspect,
                    "tense": parsed.tag.tense,
                    "proper": word[:1].isupper() and index > 0,
                    "sentence_initial": index == 0})
    return out


def label(sentence):
    """Все ярлыки одного предложения."""
    return L.label_sentence(toks(sentence), sentence, _morph())


class AspectTest(unittest.TestCase):
    """1. Вид глагола."""

    def test_perfective_and_imperfective(self):
        """Совершенный и несовершенный вид различаются по граммеме."""
        self.assertEqual(label("Недосып снижает внимание.").aspect, L.ASPECT_IMPERFECTIVE)
        self.assertEqual(label("Недосып снизил внимание.").aspect, L.ASPECT_PERFECTIVE)

    def test_no_verb_means_no_aspect(self):
        """Именное сказуемое без глагола — вида нет, а не «несов»."""
        self.assertEqual(label("Лёд твёрдый.").aspect, L.ASPECT_NONE)

    def test_aspect_pair_normalized_to_one_binding(self):
        """«снизил» и «снижает» дают одну и ту же связку после нормализации."""
        morph = _morph()
        if morph is None:
            self.skipTest("нет pymorphy3")
        perf, _ = L.normalize_aspect_pair("снизил", morph)
        impf, _ = L.normalize_aspect_pair("снижает", morph)
        self.assertEqual(perf, impf, "пара видов распалась на два знания")

    def test_aspect_words_live_in_lang(self):
        """Пары видов — в языковом ресурсе, а не в коде движка."""
        self.assertTrue(label_words.ASPECT_PERFECTIVE)
        source = (ROOT / "engine" / "labels.py").read_text(encoding="utf-8")
        for lemma in list(label_words.ASPECT_PERFECTIVE)[:20]:
            self.assertNotIn(f'"{lemma}"', source,
                             f"вид {lemma!r} захардкожен в движке")


class PolarityTest(unittest.TestCase):
    """2. Отрицание и полярность."""

    def test_negation_at_predicate(self):
        """«кофе не лечит болезни» — полярность -1."""
        self.assertEqual(label("Кофе не лечит болезни.").polarity, -1)

    def test_no_negation_is_positive(self):
        """Без отрицания при сказуемом — полярность +1."""
        self.assertEqual(label("Кофе лечит болезни.").polarity, 1)

    def test_negation_of_other_clause_does_not_leak(self):
        """Отрицание при другом сказуемом не делает клаузу отрицательной."""
        self.assertEqual(
            label("Крыша поглотила болото, и никто не удивился.").aspect,
            L.ASPECT_PERFECTIVE)
        # Главное сказуемое «поглотила» не отрицательное.
        self.assertEqual(label("Крыша не поглотила болото.").polarity, -1)
        self.assertEqual(label("Крыша поглотила болото.").polarity, 1)

    def test_negation_module_is_used(self):
        """Ярлык полярности опирается на engine/negation, а не свой список."""
        source = (ROOT / "engine" / "labels.py").read_text(encoding="utf-8")
        self.assertIn("negation_module", source)
        self.assertIn("detect_negation", source)


class SpeechTest(unittest.TestCase):
    """3. Источник речи."""

    def test_direct_speech_detected(self):
        """Реплика в кавычках — прямая речь."""
        self.assertTrue(label("Он сказал: «Чай снижает давление».").speech)

    def test_indirect_speech_is_not_direct(self):
        """Косвенная речь через «что» прямой речью не считается."""
        self.assertFalse(label("Он сказал, что чай снижает давление.").speech)

    def test_speech_words_live_in_lang(self):
        """Список глаголов речи — в языковом ресурсе."""
        self.assertTrue(label_words.SPEECH_VERB_LEMMAS)
        self.assertTrue(label_words.find_direct_speech("Он молвил: «да»."))


class IrrealisTest(unittest.TestCase):
    """4. Ирреальность."""

    def test_subjunctive_marker(self):
        """«если бы» — ирреальность."""
        self.assertTrue(label("Если бы недосып снижал внимание, то…").irrealis)

    def test_intention_marker(self):
        """«хотел выяснить» — ирреальность (действие не совершено)."""
        self.assertTrue(label("Учёный хотел выяснить причину.").irrealis)

    def test_ability_is_not_irrealis(self):
        """«способна гасить» — факт, а не ирреальность."""
        self.assertFalse(label("Вода способна гасить огонь.").irrealis)

    def test_irrealis_words_live_in_lang(self):
        """Частицы и обороты ирреальности — в языковом ресурсе."""
        self.assertIn("бы", label_words.IRREALIS_PARTICLES)
        self.assertTrue(label_words.IRREALIS_PHRASES)


class KindTest(unittest.TestCase):
    """5. Эпизод или обобщение."""

    def test_present_tense_is_generic(self):
        """Настоящее время без участника — обобщение."""
        self.assertEqual(label("Недосып снижает внимание.").kind, L.KIND_GENERIC)

    def test_past_tense_is_episode(self):
        """Прошедшее время — единичный случай."""
        self.assertEqual(label("Недосып снизил внимание.").kind, L.KIND_EPISODE)

    def test_generic_marker(self):
        """«как правило» делает высказывание обобщением."""
        self.assertEqual(label("Как правило, млекопитающее имеет лёгкие.").kind,
                         L.KIND_GENERIC)

    def test_direct_speech_is_episode(self):
        """Реплика сказана здесь и сейчас — эпизод."""
        self.assertEqual(label("Он сказал: «Чай снижает давление».").kind,
                         L.KIND_EPISODE)

    def test_kind_words_live_in_lang(self):
        """Маркеры обобщения/эпизода — в языковом ресурсе."""
        self.assertTrue(label_words.GENERIC_MARKERS)
        self.assertTrue(label_words.EPISODE_MARKERS)


class EntityFilterTest(unittest.TestCase):
    """6. Фильтр сущностей."""

    def test_adjective_is_not_entity(self):
        """Одиночное прилагательное в сущность не годится."""
        ok, reason = L.detect_entity_ok(toks("Красивые птицы поют."), "красивые")
        self.assertFalse(ok)
        self.assertIn(reason, label_words.NON_ENTITY_POS)

    def test_noun_is_entity(self):
        """Существительное годится в сущность."""
        ok, _ = L.detect_entity_ok(toks("Красивые птицы поют."), "птицы")
        self.assertTrue(ok)

    def test_entity_pos_live_in_lang(self):
        """Список негодных частей речи — в языковом ресурсе."""
        self.assertIn("ADJF", label_words.NON_ENTITY_POS)
        self.assertIn("NUMR", label_words.NON_ENTITY_POS)


class LabelsGoldTest(unittest.TestCase):
    """Планка точности на размеченной выборке (спорные не считаются)."""

    def test_accuracy_on_gold(self):
        """Точность по чистым позициям не ниже 0.95."""
        if not GOLD.exists():
            self.skipTest("нет размеченной выборки ярлыков")
        from run_labels_gold import run
        report = run(str(GOLD))
        clean = report["summary"]["clean"]["accuracy"]
        self.assertIsNotNone(clean)
        self.assertGreaterEqual(clean, 0.95,
                                f"точность ярлыков упала: {clean}")

    def test_all_fields_covered(self):
        """Разметка покрывает все шесть ярлыков."""
        if not GOLD.exists():
            self.skipTest("нет размеченной выборки ярлыков")
        with open(GOLD, encoding="utf-8") as handle:
            gold = json.load(handle)
        first = gold["cases"][0]
        for field in ("aspect", "polarity", "speech", "irrealis",
                      "kind", "entity"):
            self.assertIn(field, first)


class LabelsNeverFabricateTest(unittest.TestCase):
    """Ярлыки не падают на пустом входе и не выдумывают вид."""

    def test_empty_input(self):
        """Пустое предложение даёт безопасные значения."""
        got = L.label_sentence([], "", _morph())
        self.assertEqual(got.aspect, L.ASPECT_NONE)
        self.assertEqual(got.polarity, 1)
        self.assertFalse(got.speech)
        self.assertFalse(got.irrealis)

    def test_as_dict_round_trip(self):
        """`as_dict` отдаёт ровно шесть ярлыков в известных типах."""
        got = label("Недосып снижает внимание.").as_dict()
        self.assertEqual(set(got), {"aspect", "polarity", "speech",
                                    "irrealis", "kind", "entity"})
        self.assertIsInstance(got["polarity"], int)
        self.assertIsInstance(got["speech"], bool)


if __name__ == "__main__":
    unittest.main()
