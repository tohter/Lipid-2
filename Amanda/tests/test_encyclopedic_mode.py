#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ТЕСТ ЭНЦИКЛОПЕДИЧЕСКОГО РЕЖИМА движка.

Модель работает как справочная база: вопрос приходит ОДИН, без истории
(сюжета нет). Ответ строится ТОЛЬКО из данных базы:
  - «Что делает хлорофилл?»  -> REL_CAN_DO хлорофилла + его объекты
  - «Что захватывает свет?»  -> агент действия (REL_CAN_DO + OBJECT_OF)
  - «Из чего создаётся глюкоза?» -> REQUIRES глюкозы
  - «Что поддерживает кислород?» -> агент действия (поддерживать OBJECT_OF кислород)

Тест собирает временную базу = копия lipid_base.json + данные фотосинтеза,
временно подменяет simulate.DATA и гоняет simulate.ask.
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

ABZAC = (
    "Растения используют солнечный свет, воду и углекислый газ, чтобы "
    "создавать глюкозу и выделять кислород. Этот процесс идёт в хлоропластах — "
    "особых структурах клеток, где за захват света отвечает зелёный пигмент "
    "хлорофилл. Без фотосинтеза невозможна жизнь большинства организмов на "
    "Земле, поскольку он поддерживает уровень кислорода в атмосфере и служит "
    "основой пищевых цепочек."
)


class TestEncyclopedicMode(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_encyc_")
        base = os.path.join(self.tmp, "base.json")
        draft = os.path.join(self.tmp, "learned.json")
        shutil.copy(simulate.DATA, base)
        with open(draft, "w", encoding="utf-8") as f:
            json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
        w = AmandaWriter(base_path=base, draft_path=draft)
        TextTeacher(writer=w).train(ABZAC)
        merge_learned(base_path=base, draft_path=draft)
        self._saved_data = simulate.DATA
        simulate.DATA = base

    def tearDown(self):
        simulate.DATA = self._saved_data
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ask(self, q):
        return simulate.ask(q)

    def test_what_does_chlorophyll(self):
        r = self.ask("Что делает хлорофилл?")
        self.assertEqual(r["answer_status"], "explained", r)
        self.assertIn("хлорофилл", r["answer"])
        self.assertIn("захват", r["answer"])

    def test_what_captures_light(self):
        r = self.ask("Что захватывает свет?")
        self.assertEqual(r["answer_status"], "explained", r)
        self.assertIn("хлорофилл", r["answer"])

    def test_what_glucose_made_from(self):
        r = self.ask("Из чего создаётся глюкоза?")
        self.assertEqual(r["answer_status"], "explained", r)
        # падежи ингредиентов могут меняться — проверяем по основе слова
        for token in ("свет", "вод", "углекислый газ"):
            self.assertIn(token, r["answer"], r)

    def test_what_supports_oxygen(self):
        r = self.ask("Что поддерживает уровень кислорода в атмосфере?")
        self.assertEqual(r["answer_status"], "explained", r)
        self.assertIn("фотосинтез", r["answer"])


if __name__ == "__main__":
    unittest.main()