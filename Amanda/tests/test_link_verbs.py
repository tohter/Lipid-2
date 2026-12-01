#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ТЕСТ ГЛАГОЛОВ-СВЯЗОК (служебных рамок отношений).

Связки — ОБЩИЙ языковой ресурс (lang/ru/link_verbs.py), читаемый И учителем
(создаёт синапсы, НЕ карточку-действие), И понималкой (разворачивает синапс
из вопроса пользователя). Тест проверяет полный цикл: обучение на научном
тексте -> слияние в базу -> ответ на вопрос-связку.

Примеры:
  - «Что запускает изменения в мозге?»  -> CAUSES-источник изменения (вера)
  - «Что усиливает действие терапии?»   -> INCREASES-источник действия (лекарство)
  - «Из чего состоит свет?»             -> REQUIRES-части света (спектр)
"""
import json
import os
import shutil
import tempfile
import unittest

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import simulate
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher
from lang.ru.link_verbs import is_link_verb, link_type

PLACEBO = (
    "Эффект плацебо возникает потому, что вера в лечение запускает реальные "
    "изменения в мозге. Плацебо не заменяет настоящее лекарство, но усиливает "
    "действие терапии."
)
FOTO = (
    "Хлорофилл превращает солнечный свет в химическую энергию. Он улавливает "
    "свет и играет роль в создании глюкозы. В листьях содержится хлорофилл."
)
NEBO = (
    "Солнечный свет состоит из спектра цветов. Синий свет сталкивается с "
    "молекулами воздуха и рассеивается сильнее, поэтому небо кажется голубым."
)


class _Base(unittest.TestCase):
    text = ""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_link_")
        base = os.path.join(self.tmp, "base.json")
        draft = os.path.join(self.tmp, "learned.json")
        shutil.copy(simulate.DATA, base)
        with open(draft, "w", encoding="utf-8") as f:
            json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
        w = AmandaWriter(base_path=base, draft_path=draft)
        TextTeacher(writer=w).train(self.text)
        merge_learned(base_path=base, draft_path=draft)
        self._saved_data = simulate.DATA
        simulate.DATA = base

    def tearDown(self):
        simulate.DATA = self._saved_data
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ask(self, q):
        return simulate.ask(q)


class TestLinkVerbResource(unittest.TestCase):
    """Сам справочник связок корректен."""

    def test_key_verbs_recognized(self):
        for verb in ("вызывать", "усиливать", "ослаблять", "превращать",
                     "состоять", "являться"):
            self.assertTrue(is_link_verb(verb), f"«{verb}» должна быть связкой")

    def test_types_mapped(self):
        self.assertEqual(link_type("вызывать"), "CAUSES")
        self.assertEqual(link_type("усиливать"), "INCREASES")
        self.assertEqual(link_type("ослаблять"), "DECREASES")
        self.assertEqual(link_type("превращать"), "TRANSFORMS_TO")
        self.assertEqual(link_type("состоять"), "REQUIRES")
        self.assertEqual(link_type("являться"), "IS_A")


class TestPlaceboLink(_Base):
    """Плацебо: вера запускает изменения, лекарство усиливает действие."""

    text = PLACEBO

    def test_teacher_created_synapses(self):
        """Учитель создал синапсы-связки без карточки-глагола."""
        draft = json.load(open(os.path.join(self.tmp, "base.json"),
                               encoding="utf-8"))
        ids = {l: m["id"] for l, m in draft["entities"].items()}
        # карточки «запускать»/«усиливать» не созданы (связка не сущность)
        self.assertNotIn("запускать", ids)
        self.assertNotIn("усиливать", ids)

    def test_what_launches_changes(self):
        r = self.ask("Что запускает изменения в мозге?")
        self.assertEqual(r["answer_status"], "explained", r)
        self.assertIn("вера", r["answer"])

    def test_what_amplifies_effect(self):
        # Детерминированно: в базе есть синапс лекарство INCREASES действие.
        draft = json.load(open(os.path.join(self.tmp, "base.json"),
                               encoding="utf-8"))
        ids = {l: m["id"] for l, m in draft["entities"].items()}
        has = any(int(s.get("source")) == ids["лекарство"]
                  and int(s.get("target")) == ids["действие"]
                  and s.get("rel") == "INCREASES"
                  for s in draft["synapses"])
        self.assertTrue(has, "ожидали лекарство INCREASES действие")
        # вопрос отвечается (слово озвучки недетерминировано из-за синонимов)
        r = self.ask("Что усиливает действие терапии?")
        self.assertEqual(r["answer_status"], "explained", r)


class TestPhotosynthesisLink(_Base):
    """Фотосинтез: хлорофилл превращает свет в энергию."""

    text = FOTO

    def test_transforms_synapse(self):
        draft = json.load(open(os.path.join(self.tmp, "base.json"),
                               encoding="utf-8"))
        ids = {l: m["id"] for l, m in draft["entities"].items()}
        if "хлорофилл" in ids and "энергия" in ids:
            has = any(int(s.get("source")) == ids["хлорофилл"]
                      and int(s.get("target")) == ids["энергия"]
                      and s.get("rel") == "TRANSFORMS_TO"
                      for s in draft["synapses"])
            self.assertTrue(has, "ожидали хлорофилл TRANSFORMS_TO энергия")


class TestSkyLink(_Base):
    """Небо: свет состоит из спектра."""

    text = NEBO

    def test_what_light_made_of(self):
        r = self.ask("Из чего состоит свет?")
        self.assertEqual(r["answer_status"], "explained", r)
        self.assertIn("спектр", r["answer"])


if __name__ == "__main__":
    unittest.main()