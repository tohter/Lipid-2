#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ТЕСТ УЧИТЕЛЯ СВЯЗНОГО ТЕКСТА на «энциклопедическом» абзаце (фотосинтез).

Проверяет, что учитель train_text из короткого учебного абзаца записывает базу,
из которой в принципе можно ответить на «энциклопедические» вопросы:
  - «Что делает хлорофилл?»        -> хлорофилл REL_CAN_DO захват (+ захват OBJECT_OF свет)
  - «Что захватывает свет?»        -> то же
  - «Из чего создаётся глюкоза?»   -> глюкоза REQUIRES {свет, вода, углекислый газ}
  - «Что поддерживает кислород?»   -> фотосинтез ... (анaфора, см. примечание)
"""
import json
import os
import sys
import tempfile
import unittest
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from teachers.amanda_writer import AmandaWriter
from teachers.train_text import TextTeacher

pytestmark = pytest.mark.slow

# Абзац — короткое учебное описание фотосинтеза.
ABZAC = (
    "Растения используют солнечный свет, воду и углекислый газ, чтобы "
    "создавать глюкозу и выделять кислород. Этот процесс идёт в хлоропластах — "
    "особых структурах клеток, где за захват света отвечает зелёный пигмент "
    "хлорофилл. Без фотосинтеза невозможна жизнь большинства организмов на "
    "Земле, поскольку он поддерживает уровень кислорода в атмосфере и служит "
    "основой пищевых цепочек."
)


def _empty_writer():
    """Writer с пустой базой и черновиком (в tempdir), чтобы не тащить существующую базу."""
    tmp = tempfile.mkdtemp(prefix="amanda_test_")
    base = os.path.join(tmp, "base.json")
    draft = os.path.join(tmp, "learned.json")
    with open(base, "w", encoding="utf-8") as f:
        json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
    with open(draft, "w", encoding="utf-8") as f:
        json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
    return AmandaWriter(base_path=base, draft_path=draft), tmp


class TestTeacherPhotosynthesis(unittest.TestCase):
    def setUp(self):
        self.writer, self.tmpdir = _empty_writer()
        self.tt = TextTeacher(writer=self.writer)
        self.tt.train(ABZAC)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _synapses(self):
        return self.writer.draft.get("synapses", [])

    def _ids(self):
        return {lem: meta["id"] for lem, meta in self.writer.draft["entities"].items()}

    def _has_syn(self, rel, src, tgt):
        ids = self._ids()
        s = ids.get(src)
        t = ids.get(tgt)
        if s is None or t is None:
            return False
        return any(int(x.get("source")) == s and int(x.get("target")) == t
                   and x.get("rel") == rel for x in self._synapses())

    def test_entities_created(self):
        """В базе появились карточки ключевых понятий."""
        ids = self._ids()
        for concept in ("хлорофилл", "глюкоза", "фотосинтез", "растение",
                        "свет", "вода", "углекислый газ"):
            self.assertIn(concept, ids, f"нет сущности «{concept}»")

    def test_chlorophyll_can_do_capture(self):
        """«за захват света отвечает хлорофилл» -> хлорофилл can_do захват."""
        ids = self._ids()
        self.assertIn("хлорофилл", ids)
        card = self.writer.draft["entities"]["хлорофилл"]
        self.assertIn("захват", card.get("can_do", []),
                      "у хлорофилла должно быть can_do захват")
        self.assertTrue(self._has_syn("REL_CAN_DO", "хлорофилл", "захват"))

    def test_capture_object_of_light(self):
        """захват OBJECT_OF свет — для вопроса «что захватывает свет»."""
        self.assertTrue(self._has_syn("OBJECT_OF", "захват", "свет"))

    def test_glucose_requires_ingredients(self):
        """«из чего глюкоза»: глюкоза REQUIRES свет, вода, углекислый газ.
        «солнечный» НЕ склеивается с «свет» (признак) — движок свяжет их отдельно;
        ингредиенты — отдельные сущности свет, вода, углекислый газ."""
        ids = self._ids()
        self.assertIn("солнечный", ids, "«солнечный» — отдельное понятие (признак света)")
        self.assertIn("свет", ids)
        for ing in ("свет", "вода", "углекислый газ"):
            self.assertTrue(self._has_syn("REQUIRES", "глюкоза", ing),
                            f"глюкоза должна REQUIRES «{ing}»")

    def test_plant_causes_products(self):
        """растение создаёт/выделяет: растение CAUSES глюкоза и кислород."""
        self.assertTrue(self._has_syn("CAUSES", "растение", "глюкоза"))
        self.assertTrue(self._has_syn("CAUSES", "растение", "кислород"))


if __name__ == "__main__":
    unittest.main()