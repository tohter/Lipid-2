#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Задание 4: целостность кандидатов — аргументы берутся ИЗ предложения.

Регрессия бага «в карантин писался сессионный числовой id». Проверяем, что
после исправления (`amanda_writer.add_synapse` ставит cur_child_word/
cur_parent_word из той же базы, где выдан id) в `router.apply` уходят ЛЕММЫ,
присутствующие в предложении-источнике, на наборах nauka, long, heldout,
lirika. Доля несовпадений обязана быть 0.
"""
import os
import re
import sys
import tempfile
import unittest
import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pymorphy3  # noqa: E402

from engine.store import open_store_for_base  # noqa: E402
from engine import router as route_module  # noqa: E402
from teachers.amanda_writer import AmandaWriter, merge_learned  # noqa: E402
from teachers.train_text import TextTeacher  # noqa: E402

pytestmark = pytest.mark.slow

_WORD_RE = re.compile(r"[А-Яа-яЁёA-Za-z-]+")
_MORPH = pymorphy3.MorphAnalyzer()


def _all_lemmas(word: str) -> set:
    w = (word or "").strip().split()
    if not w:
        return set()
    try:
        parses = _MORPH.parse(w[-1].lower())
    except Exception:
        return {w[-1].lower()}
    return {p.normal_form.lower() for p in parses} | {w[-1].lower()}


def _sent_lemmas(sentence: str) -> set:
    out = set()
    for tok in _WORD_RE.findall(sentence or ""):
        out |= _all_lemmas(tok)
    return out


# По одному характерному документу из каждого набора. Достаточно, чтобы
# прогнать полный путь учитель → маршрутизатор → карантин без сети.
SAMPLES = {
    "nauka": "На сплочённость группы напрямую влияют уровень доверия "
             "между участниками и прозрачность задач.",
    "long": "Характерное время декогеренции критически зависит от масштаба "
            "системы и силы связи с окружением.",
    "lirika": "Сильная усталость опасна тем, что снижает критичность "
              "оценки и повышает риск ошибок.",
    "heldout": "Рост спроса повышает цену, а падение спроса её снижает.",
}


class CandidateIntegrityTest(unittest.TestCase):
    """Аргументы кандидатов — леммы из предложения, не числовые id."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.base = os.path.join(self.dir, "lipid.json")
        self.draft = os.path.join(self.dir, "_draft.json")
        self.store = open_store_for_base(self.base)
        self.writer = AmandaWriter(base_path=self.base,
                                   draft_path=self.draft,
                                   store=self.store)
        self.captured = []
        self._orig_apply = route_module.apply

    def tearDown(self):
        route_module.apply = self._orig_apply
        self.store.close()

    def _run(self, name, text):
        def _spy(store_, child, rel, parent, **kw):
            self.captured.append((str(child), str(rel), str(parent),
                                  kw.get("sentence", "")))
            return self._orig_apply(store_, child, rel, parent, **kw)

        route_module.apply = _spy
        teacher = TextTeacher(writer=self.writer)
        teacher.source_type = "textbook"
        teacher.train(text, document_id=name)
        self.writer.save()
        merge_learned(base_path=self.base, draft_path=self.draft)
        self.writer.clear()
        route_module.apply = self._orig_apply

    def test_arguments_are_lemmas_not_ids(self):
        """Ни один аргумент в candidate_edge не является голым числом."""
        for name, text in SAMPLES.items():
            self._run(name, text)
        for child, _rel, parent, _sent in self.captured:
            self.assertFalse(child.isdigit(),
                             f"источник — числовой id: {child!r}")
            self.assertFalse(parent.isdigit(),
                             f"цель — числовой id: {parent!r}")

    def test_arguments_come_from_sentence(self):
        """Доля кандидатов с аргументами НЕ из предложения равна 0."""
        for name, text in SAMPLES.items():
            self._run(name, text)
        bad = []
        for child, rel, parent, sent in self.captured:
            lemmas = _sent_lemmas(sent)
            if not (_all_lemmas(child) & lemmas) or \
                    not (_all_lemmas(parent) & lemmas):
                bad.append((child, rel, parent, sent[:60]))
        self.assertEqual(bad, [],
                         f"аргументы не из предложения: {bad[:5]}")

    def test_candidate_table_stores_words(self):
        """В таблице карантина child/parent — слова, а не '6134'."""
        self._run("nauka", SAMPLES["nauka"])
        rows = self.store.get_candidate_edges(None, 1000)
        self.assertTrue(rows, "карантин пуст — нечего проверять")
        for row in rows:
            child = str(row.get("child"))
            parent = str(row.get("parent"))
            self.assertFalse(child.isdigit())
            self.assertFalse(parent.isdigit())


if __name__ == "__main__":
    unittest.main()
