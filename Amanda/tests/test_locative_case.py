#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Падеж при «в/на»: винительный — направление, предложный — место.

Регрессия лирики: «заготовка входила в паз» (куда?) раньше давала
заготовка HAS_PART паз. Это не часть целого, а направление движения.
Правило общее (грамматика, не предметные слова): «в/на + accs» не создаёт
структурную связь; «в/на + loct» по-прежнему даёт LOCATED_IN.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher

pytestmark = pytest.mark.slow


def _links(phrases):
    """Синапсы (источник, rel, цель) после обучения на фразах."""
    tmp = tempfile.mkdtemp(prefix="amanda_locative_")
    base = os.path.join(tmp, "base.json")
    draft = os.path.join(tmp, "learned.json")
    for p in (base, draft):
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
    w = AmandaWriter(base_path=base, draft_path=draft)
    for ph in phrases:
        TextTeacher(writer=w).train(ph)
    merge_learned(base_path=base, draft_path=draft)
    d = json.load(open(base, encoding="utf-8"))
    shutil.rmtree(tmp, ignore_errors=True)
    rev = {m["id"]: l for l, m in d["entities"].items()}
    return {(rev.get(int(s["source"])), s["rel"], rev.get(int(s["target"])))
            for s in d["synapses"]}


class DirectionVsPlaceTest(unittest.TestCase):
    CONTROL = "почва содержит минеральные частицы."

    # Фаза 4.7: аргумент связи — ПОЛНАЯ именная группа (голова +
    # согласованные определения), поэтому «почва содержит минеральные частицы»
    # даёт «почва HAS_PART минеральный частица». Проверяем наличие связи по
    # ГОЛОВЕ группы, а не по усечённой лемме.
    @staticmethod
    def _has_part(links, subj="почва", head="частица"):
        return any(rel == "HAS_PART" and src == subj and head in (dst or "")
                   for src, rel, dst in links)

    def test_direction_does_not_make_part(self):
        """«входила в паз» — направление, HAS_PART быть не должно."""
        links = _links(["заготовка входила в паз.", self.CONTROL])
        self.assertTrue(self._has_part(links))  # обучение идёт
        self.assertNotIn(("заготовка", "HAS_PART", "паз"), links)

    def test_direction_with_adjective_does_not_make_part(self):
        """Прилагательное между предлогом и существительным не мешает."""
        links = _links(["заготовка входила в дубовый паз.", self.CONTROL])
        self.assertTrue(self._has_part(links))
        self.assertNotIn(("заготовка", "HAS_PART", "паз"), links)

    def test_direction_homonym_nomn_accs(self):
        """«в ядро» — омонимия им./вин.; предлог делает форму направлением."""
        links = _links(["заготовка входила в ядро.", self.CONTROL])
        self.assertTrue(self._has_part(links))
        self.assertNotIn(("заготовка", "HAS_PART", "ядро"), links)

    def test_enum_subject_direction_does_not_make_part(self):
        """Перечисление не должно цеплять «каждый раз» как субъект к пазу."""
        links = _links([
            "Молодой подмастерье Кирилл уже третий день пытался подогнать "
            "шиповое соединение для дубовой рамы, но каждый раз заготовка "
            "входила в паз либо слишком туго, либо с заметным зазором.",
            self.CONTROL,
        ])
        self.assertTrue(self._has_part(links))
        self.assertFalse(
            [x for x in links if x[1] == "HAS_PART" and x[2] == "паз"],
            f"направление выучено как часть: {links}")

    def test_direct_object_still_makes_part(self):
        """«содержит Y» (прямой объект, без предлога) — HAS_PART остаётся."""
        links = _links([self.CONTROL])
        self.assertTrue(self._has_part(links))

    def test_place_still_located_in(self):
        """«хранится в ядре» (предложный) — LOCATED_IN остаётся."""
        links = _links(["информация хранится в ядре."])
        self.assertIn(("информация", "LOCATED_IN", "ядро"), links)


if __name__ == "__main__":
    unittest.main()
