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
            # нормальная именная группа с прилагательным — законный аргумент
            self.assertTrue(teacher._arg_ok("общий минерализация"))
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


if __name__ == "__main__":
    unittest.main()
