#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Тесты задания 4, фаза 4.5 (решения Виктора по разделу 6 отчёта).

  (а) кандидат хранит РЕАЛЬНЫЙ идентификатор правила (анализатор/рамка),
      а не постоянное «synapse»; связь, найденная двумя разными правилами,
      имеет n_patterns = 2;
  (б) служебные слова / модальные и вспомогательные глаголы / предикативы /
      инфинитивы не становятся аргументами связи, а отфильтрованное
      считается по причинам (не пропадает молча);
  (в) единица независимости документа — СТАТЬЯ (название), а не абзац.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher
from engine import router as R
from engine.store import open_store_for_base
from lang.ru import service_words


def _make_writer(tmp):
    base = os.path.join(tmp, "base.json")
    draft = os.path.join(tmp, "learned.json")
    for p in (base, draft):
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
    return AmandaWriter(base_path=base, draft_path=draft)


class PatternIdentityTest(unittest.TestCase):
    """(а) n_patterns считается по РЕАЛЬНОМУ правилу, а не по 'synapse'."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_patterns_")
        self.writer = _make_writer(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _candidate(self, child, rel, parent):
        for row in self.writer.store.get_candidate_edges(limit=100000):
            if (row["child"], row["parent"]) == (child, parent) \
                    and str(row["rel"]).upper() == rel.upper():
                return row
        return None

    def test_pattern_is_rule_identifier_not_synapse(self):
        # определение «Вода — это вещество.» даёт правило definition_is_a
        TextTeacher(writer=self.writer).train("Вода — это вещество.")
        row = self._candidate("вода", "IS_A", "вещество")
        self.assertIsNotNone(row, "связь вода IS_A вещество не найдена")
        patterns = {(s or {}).get("pattern") for s in row["sources"]
                    if (s or {}).get("pattern")}
        self.assertIn("definition_is_a", patterns)
        self.assertNotIn("synapse", patterns)

    def test_two_rules_give_n_patterns_two(self):
        # два РАЗНЫХ правила про одну и ту же пару (вода IS_A вещество):
        #  1) определение «Вода — это вещество.»  -> definition_is_a
        #  2) связка «Вода является веществом.»   -> link_verb
        # Оба абзаца — из РАЗНЫХ статей, чтобы пара подтверждалась.
        teacher = TextTeacher(writer=self.writer)
        teacher.train("Вода — это вещество.", document_id="Вода")
        teacher.train("Вода является веществом.", document_id="Вещество")
        row = self._candidate("вода", "IS_A", "вещество")
        self.assertIsNotNone(row, "связь вода IS_A вещество не найдена")
        self.assertGreaterEqual(int(row["n_patterns"]), 2,
                                f"n_patterns={row['n_patterns']}, "
                                f"sources={row['sources']}")


class ServiceArgumentFilterTest(unittest.TestCase):
    """(б) служебные слова/инфинитивы/предикативы — не аргументы связи."""

    def test_resource_is_language_data(self):
        self.assertTrue(service_words.is_forbidden_argument("быть"))
        self.assertTrue(service_words.is_forbidden_argument("мочь"))
        self.assertTrue(service_words.is_forbidden_argument("можно"))
        self.assertTrue(service_words.is_forbidden_argument("и"))
        self.assertFalse(service_words.is_forbidden_argument("вода"))
        self.assertFalse(service_words.is_forbidden_argument("гроза"))

    def test_infinitive_pos_is_forbidden_by_morphology(self):
        self.assertTrue(service_words.is_forbidden_argument("летать", "INFN"))
        self.assertTrue(service_words.is_forbidden_argument("нужно", "PRED"))

    def test_service_verb_does_not_become_link_argument(self):
        tmp = tempfile.mkdtemp(prefix="amanda_filter_")
        try:
            writer = _make_writer(tmp)
            teacher = TextTeacher(writer=writer)
            stats = teacher.train("Можно использовать воду.")
            # «можно» — предикатив: связь с «можно» не учится
            pairs = {(r["child"], r["parent"])
                     for r in writer.store.get_candidate_edges(limit=100000)}
            self.assertNotIn("можно", {c for c, _ in pairs})
            # отфильтрованное посчитано по причинам (не пропало молча)
            reasons = {k: v for k, v in stats.items()
                       if k.startswith("filtered_")}
            self.assertTrue(reasons, "нет счётчиков filtered_* в статистике")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_adjective_only_phrase_is_rejected(self):
        # фраза БЕЗ существительного-головы (только прилагательные) — не аргумент
        tmp = tempfile.mkdtemp(prefix="amanda_filter2_")
        try:
            writer = _make_writer(tmp)
            teacher = TextTeacher(writer=writer)
            self.assertFalse(teacher._arg_ok("общий глобальный"))
            # несогласованное прилагательное отбрасывается ТАМ, ГДЕ ЕСТЬ
            # ФОРМА СЛОВА — при сборке группы; аргумент сюда приходит уже
            # собранным, поэтому проверяем сборку, а не готовую лемму
            self.assertEqual(teacher.full_noun_group("общий минерализация"),
                             "минерализация")
            # согласованная группа — законный аргумент
            self.assertTrue(teacher._arg_ok("водяной смерч"))
            self.assertTrue(teacher._arg_ok("минерализация"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ArticleIndependenceTest(unittest.TestCase):
    """(в) единица независимости документа — статья, а не абзац."""

    def test_article_of_uses_title(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        from tools import run_pilot
        rec = {"doc": "abc123:4", "doc_hash": "abc123", "title": "Гроза"}
        self.assertEqual(run_pilot.article_of(rec), "Гроза")
        # без названия — префикс doc до номера абзаца
        self.assertEqual(run_pilot.article_of({"doc": "abc123:4"}),
                         "abc123")

    def test_chunks_do_not_split_article(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        from tools import run_pilot
        records = []
        for title in ("A", "B", "C", "D"):
            for i in range(3):
                records.append({"doc": f"{title}:{i}", "title": title,
                                "text": "x"})
        for chunk in run_pilot._chunks(records, 3):
            titles = [r["title"] for r in chunk]
            # каждая статья целиком в одном куске
            self.assertEqual(titles.count("A") in (0, 3), True)
            self.assertEqual(titles.count("B") in (0, 3), True)


class NounGroupFormTest(unittest.TestCase):
    """П. 2 и 4 решений Виктора: именная группа собирается на ФОРМЕ слова.

    Омонимичный разбор не должен решать за нас: «водяной» первым разбором
    существительное, «воды» первым родительный единственного. Группа
    принимается, если согласованная пара разборов СУЩЕСТВУЕТ.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_np_")
        self.writer = _make_writer(self.tmp)
        self.teacher = TextTeacher(writer=self.writer)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_adjective_kept_with_ambiguous_head(self):
        # «водяной» — существительное первым разбором, но здесь это
        # прилагательное к «смерч»; группа обязана сохранить оба слова
        self.assertEqual(self.teacher.full_noun_group("водяной смерч"),
                         "водяной смерч")

    def test_plural_agreement_kept(self):
        # «пресные воды»: «воды» первым разбором род. ед., но согласованная
        # пара (им. мн.) есть
        self.assertIn("вода", self.teacher.full_noun_group("пресные воды"))

    def test_disagreeing_modifier_dropped(self):
        # «общий минерализация» — род не совпадает: прилагательное
        # отбрасывается, остаётся голова
        self.assertEqual(self.teacher.full_noun_group("общий минерализация"),
                         "минерализация")

    def test_genitive_dependent_is_part_of_group(self):
        group = self.teacher.full_noun_group("плотность воздуха")
        self.assertIn("плотность", group)
        self.assertIn("воздух", group)

    def test_pluralia_tantum_not_touched(self):
        # у pluralia tantum рода нет — согласование по числу, группа цела
        self.assertEqual(self.teacher.full_noun_group("сливки"), "сливка")

    def test_hard_noun_only_group(self):
        # «нуль балл»: оба слова существительные, согласования нет
        # (родительный зависимый не определился) — берётся голова
        self.assertTrue(self.teacher.full_noun_group("нуль балл"))


class DefinitionFormCheckTest(unittest.TestCase):
    """П. 3 решений Виктора: проверки формы обеих сторон определения."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="amanda_def_")
        cls.teacher = TextTeacher(writer=_make_writer(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def defn(self, sent):
        return self.teacher._analyze_definition(sent)

    def test_plain_definition_kept(self):
        got = self.defn("Смерч — вихрь.")
        self.assertEqual(got[0], "смерч")
        self.assertEqual(got[1], "вихрь")

    def test_ordinal_left_side_rejected(self):
        self.assertIsNone(self.defn("Второй тип — пастбищники-номады."))

    def test_numeral_left_side_rejected(self):
        self.assertIsNone(self.defn("Один термометр — измерение."))

    def test_meta_word_right_side_rejected(self):
        self.assertIsNone(self.defn(
            "Тропическая волна — разновидность области низкого давления."))

    def test_proper_name_right_side_rejected(self):
        self.assertIsNone(self.defn("Основатель общества — Гэвин Претор-Пинни."))

    def test_relational_left_side_rejected(self):
        # «N + N» без общего падежа — отношение, а не термин
        self.assertIsNone(self.defn("Недостатки термоанемометров — прочность."))
        self.assertIsNone(self.defn("Плотность воздуха — функция давления."))

    def test_ambiguous_genitive_is_known_limit(self):
        """Известное ограничение морфологии, а не правило.

        У «применения» pymorphy даёт и родительный, и винительный разбор, хотя
        в этой фразе слово стоит в родительном. Неоднозначность не отличить
        без синтаксиса, поэтому такая строка проходит. Ограничение записано
        в отчёте фазы 4.6; списком слов не лечится.
        """
        self.assertIsNotNone(self.defn("Область применения — метеорология."))


class DirectBaseDocumentGateTest(unittest.TestCase):
    """П. 1 решений Виктора: одиночное свидетельство в базу не идёт."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_gate_")
        self.store = open_store_for_base(os.path.join(self.tmp, "b.json"))

    def tearDown(self):
        try:
            self.store.close()
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_config_threshold_is_data(self):
        cfg = R.load_config()
        self.assertGreaterEqual(
            int(cfg["routing"]["direct_base_min_documents"]), 2)

    def test_single_document_stays_quarantine(self):
        where = R.apply(self.store, "вода", "is_a", "вещество",
                        labels={"kind": "generic"}, source_type="encyclopedia",
                        pattern="definition_is_a", confidence=0.9,
                        document="doc1")
        self.assertEqual(where, R.QUARANTINE)

    def test_second_document_promotes(self):
        for doc in ("doc1", "doc2"):
            R.apply(self.store, "вода", "is_a", "вещество",
                    labels={"kind": "generic"}, source_type="encyclopedia",
                    pattern="definition_is_a", confidence=0.9, document=doc)
        edges = self.store.get_candidate_edges("promoted")
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["n_documents"], 2)


if __name__ == "__main__":
    unittest.main()
