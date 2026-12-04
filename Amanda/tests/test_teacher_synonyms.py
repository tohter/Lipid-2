#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ТЕСТ УЧИТЕЛЯ: проверка базы (вкл. синонимы) перед добавлением слова.

Правило хозяина:
  1) Учитель ПЕРЕД записью проверяет существующие слова И синонимы.
  2) Если новое слово можно добавить как синоним существующего в базе —
     просто вставляется синоним, ОТДЕЛЬНАЯ сущность НЕ создаётся.

Проверяем на карточке «бегемот» + добавлении «гиппопотама» (RuWordNet знает
их синонимический ряд: гиппопотам -> бегемот).
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from teachers.amanda_writer import AmandaWriter
from teachers.train_text import TextTeacher

HIPPO = (
    "Гиппопотам живёт в Африке возле рек и озёр. Гиппопотам питается травой."
)
BEGEMOT_CARD = {
    "id": 9001, "kind": "entity",
    "description": "крупное млекопитающее с массивным телом и короткими ногами",
}


def _writer_with_begemot(synonyms=None):
    """Writer с базой, где уже есть карточка «бегемот» (можно с синонимами)."""
    tmp = tempfile.mkdtemp(prefix="amanda_syn_")
    base = os.path.join(tmp, "base.json")
    draft = os.path.join(tmp, "learned.json")
    card = dict(BEGEMOT_CARD)
    if synonyms:
        card["synonyms"] = list(synonyms)
    with open(base, "w", encoding="utf-8") as f:
        json.dump({"entities": {"бегемот": card}, "synapses": []},
                  f, ensure_ascii=False)
    with open(draft, "w", encoding="utf-8") as f:
        json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
    return AmandaWriter(base_path=base, draft_path=draft), tmp


class TestTeacherChecksBase(unittest.TestCase):
    """Пункт 1: учитель не плодит дубль, если слово — синоним существующего."""

    def setUp(self):
        # бегемот уже знает синоним «гиппопотам»
        self.writer, self.tmpdir = _writer_with_begemot(["гиппопотам"])

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_no_duplicate_entity(self):
        TextTeacher(writer=self.writer).train(HIPPO)
        ents = self.writer.draft["entities"]
        self.assertNotIn("гиппопотам", ents,
                         "гиппопотам НЕ должен стать отдельной сущностью")
        self.assertIn("бегемот", ents, "бегемот остаётся каноном")

    def test_synonym_kept(self):
        TextTeacher(writer=self.writer).train(HIPPO)
        card = self.writer.draft["entities"]["бегемот"]
        self.assertIn("гиппопотам", card.get("synonyms", []),
                      "гиппопотам остаётся синонимом бегемота")


class TestTeacherAddsSynonym(unittest.TestCase):
    """Пункт 2: слово добавляется как синоним существующего (через текст)."""

    def setUp(self):
        # бегемот БЕЗ синонима «гиппопотам»; текст несёт «гиппопотам»
        self.writer, self.tmpdir = _writer_with_begemot()

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_hippo_becomes_synonym_of_begemot(self):
        TextTeacher(writer=self.writer).train(HIPPO)
        ents = self.writer.draft["entities"]
        self.assertNotIn("гиппопотам", ents,
                         "гиппопотам не плодит отдельную сущность")
        card = ents["бегемот"]
        self.assertIn("гиппопотам", card.get("synonyms", []),
                      "гиппопотам добавлен в synonyms бегемота")

    def test_hippo_kept_description_of_begemot(self):
        TextTeacher(writer=self.writer).train(HIPPO)
        card = self.writer.draft["entities"]["бегемот"]
        self.assertEqual(card["description"], BEGEMOT_CARD["description"],
                         "description бегемота не затирается")


class TestAddEntityDirectSynonym(unittest.TestCase):
    """Прямой вызов add_entity: 'гиппопотам' с синонимом 'бегемот' в базе."""

    def setUp(self):
        self.writer, self.tmpdir = _writer_with_begemot()

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_add_entity_returns_existing(self):
        res = self.writer.add_entity(
            "гиппопотам",
            {"kind": "entity", "description": "то же, что бегемот",
             "synonyms": ["бегемот"]})
        self.assertEqual(int(res.get("id")), 9001,
                         "add_entity вернул карточку бегемота, не новую")
        self.assertNotIn("гиппопотам", self.writer.draft["entities"])
        card = self.writer.draft["entities"]["бегемот"]
        self.assertIn("гиппопотам", card.get("synonyms", []))


if __name__ == "__main__":
    unittest.main()