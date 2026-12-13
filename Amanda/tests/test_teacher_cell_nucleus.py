#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ТЕСТ УЧИТЕЛЯ на научном тексте про клетки и ядро.

Проверяет два улучшения:
  1. СОГЛАСОВАННЫЙ ВЫБОР СИНСЕТА по смыслу текста (научный/биологический):
     - «клетка» -> гипероним «биологическая сущность» (КЛЕТКА ОРГАНИЗМА),
       а НЕ бытовое «помещение для животных»;
     - «ядро»   -> «середина, средняя часть» (центральная часть), а не «группа
       людей»/«снаряд»/«процессор».
  2. БОЛЬШЕ СИНАПСОВ из научного текста:
     - «тела состоят из клеток»          -> тело REQUIRES клетка;
     - «в ядре хранится ... информации»  -> информация LOCATED_IN ядро
       (локативная связка содержимое→место; для вопроса «где хранится
       информация?»). ФИКС B развёл REQUIRES («нужно для») и LOCATED_IN
       («хранится в»): локатив теперь пишется как LOCATED_IN, а не REQUIRES.
  Плюс сквозной энциклопедический ответ: «где хранится генетическая информация?»
  должен дать «ядро».
"""
import json
import os
import shutil
import tempfile
import unittest

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import simulate
import pytest
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher

pytestmark = pytest.mark.slow

CELL = (
    "Все сложные организмы — растения, грибы, животные и человек — "
    "на базовом уровне устроены схожим образом. Их тела состоят из клеток, "
    "в большинстве которых есть ядро. В ядре хранится основная часть "
    "генетической информации. Она управляет работой клетки и передаётся "
    "при делении."
)


class TestCellNucleusBase(unittest.TestCase):
    """Учитель правильно выбирает синсеты и извлекает синапсы из текста."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_cell_")
        self.base = os.path.join(self.tmp, "base.json")
        self.draft = os.path.join(self.tmp, "learned.json")
        with open(self.base, "w", encoding="utf-8") as f:
            json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
        with open(self.draft, "w", encoding="utf-8") as f:
            json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
        self.writer = AmandaWriter(base_path=self.base, draft_path=self.draft)
        TextTeacher(writer=self.writer).train(CELL)
        merge_learned(base_path=self.base, draft_path=self.draft)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _base(self):
        with open(self.base, encoding="utf-8") as f:
            return json.load(f)

    def _syn(self, rel, src, tgt):
        b = self._base()
        ids = {lem: meta["id"] for lem, meta in b["entities"].items()
               if isinstance(meta, dict) and meta.get("id")}
        s, t = ids.get(src), ids.get(tgt)
        if not s or not t:
            return False
        return any(int(x.get("source")) == s and int(x.get("target")) == t
                   and x.get("rel") == rel for x in b.get("synapses", []))

    def test_kletka_is_biological(self):
        """«клетка» -> биологическая сущность (КЛЕТКА ОРГАНИЗМА), не «помещение»."""
        b = self._base()
        card = b["entities"].get("клетка", {})
        self.assertEqual(card.get("parent"), "биологическая сущность",
                         f"«клетка» должна быть биологической, а не {card.get('parent')!r}")

    def test_yadro_is_serdcevina(self):
        """«ядро» -> «середина, средняя часть» (центральная часть), не «группа людей»."""
        b = self._base()
        card = b["entities"].get("ядро", {})
        self.assertIn("середина", card.get("parent", ""),
                      f"«ядро» должно быть сердцевиной, а не {card.get('parent')!r}")
        self.assertNotIn("людей", card.get("parent", ""))

    def test_telo_requires_kletka(self):
        """«тела состоят из клеток» -> тело HAS_PART клетка.

        ПЕРЕНОС НА РАМКИ: оборот «состоит из» теперь даёт HAS_PART (целое-часть)
        по таблице рамок frames.py, а не старое REQUIRES. Смысл тот же (тело —
        целое, клетка — часть), отношение уточнено осознанно.
        """
        self.assertTrue(self._syn("HAS_PART", "тело", "клетка"),
                        "нет синапса тело HAS_PART клетка")

    def test_yadro_located_in_informaciya(self):
        """«в ядре хранится ... информации» -> информация LOCATED_IN ядро.

        ФИКС B: локативная связка «X хранится в Y» пишется как
        содержимое LOCATED_IN место (направление содержимое→место), а не
        место REQUIRES содержимое. Раньше тест ждал ядро REQUIRES информация.
        """
        self.assertTrue(self._syn("LOCATED_IN", "информация", "ядро"),
                        "нет синапса информация LOCATED_IN ядро")


class TestCellNucleusEncyclopedic(unittest.TestCase):
    """Сквозной ответ понималки на вопросы из текста про клетки/ядро."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_cellq_")
        base = os.path.join(self.tmp, "base.json")
        draft = os.path.join(self.tmp, "learned.json")
        shutil.copy(simulate.DATA, base)
        with open(draft, "w", encoding="utf-8") as f:
            json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
        w = AmandaWriter(base_path=base, draft_path=draft)
        TextTeacher(writer=w).train(CELL)
        merge_learned(base_path=base, draft_path=draft)
        self._saved = simulate.DATA
        simulate.DATA = base

    def tearDown(self):
        simulate.DATA = self._saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_where_stored_info(self):
        """«где хранится генетическая информация?» -> «в ядре»."""
        r = simulate.ask("Где хранится генетическая информация?")
        self.assertEqual(r.get("answer_status"), "explained")
        self.assertIn("ядре", r.get("answer", "").lower())

    def test_from_what_bodies(self):
        """«из чего состоят тела организмов?» -> из клетки."""
        r = simulate.ask("Из чего состоят тела организмов?")
        self.assertEqual(r.get("answer_status"), "explained")
        self.assertIn("клетки", r.get("answer", "").lower())


if __name__ == "__main__":
    unittest.main()
