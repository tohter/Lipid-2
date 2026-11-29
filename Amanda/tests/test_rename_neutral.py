#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ПЕРЕИМЕНОВАНИЕ: движок не читает имён ящиков и концептов.

Во временной копии базы переименовываем ящики и ключи концептов
(доверие -> box_a, partner_knows -> c1, violation -> c2 и т.д.). Числовые
результаты BoxHandler (знание, ожидание, эмоции) должны остаться теми же —
это доказывает, что движок читает содержание из карточки (watches, roles,
on_command), а не имена.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from engine.compiler import compile_to_binary
from engine.box_handler import BoxHandler
from engine.graph import Graph

DATA = os.path.join(ROOT, "data", "lipid_base.json")


def _handler_for(base_blob):
    graph = Graph()
    graph.meta = {}
    graph.load_binary(base_blob)
    return BoxHandler(graph)


def _blob_of(doc):
    return compile_to_binary(doc)


def _events():
    return [
        {"subject": 1001, "action": 3107, "obj": 0, "recipient": 0,
         "about": 4201, "audience_id": 1, "mood": [], "negated": False},  # видит
        {"subject": 1002, "action": 9102, "obj": 0, "recipient": 0,
         "about": 4201, "audience_id": 1, "mood": [], "negated": False},  # разболтала
        {"subject": 1001, "action": 3101, "obj": 0, "recipient": 1002,
         "about": 4201, "audience_id": 0, "mood": [], "negated": False},  # поделилась
    ]


def _result_of(doc, focus=1001, target=1002):
    return _handler_for(_blob_of(doc)).analyze_story(
        {"flags": ["relations"], "focus_id": focus, "target_id": target},
        _events())


def _renamed_doc():
    """Копия базы с переименованными ящиками и ключами концептов."""
    with open(DATA, encoding="utf-8") as _f:
        doc = json.load(_f)
    ent = doc["entities"]
    # ящики: переименуем леммы box-сущностей (числовые id оставляем)
    rename = {"доверие": "box_a", "близость": "box_b", "emotions": "box_c",
              "knowledge": "box_d"}
    mapping = {}
    for lem in list(ent.keys()):
        if lem in rename:
            mapping[lem] = rename[lem]
    for old, new in mapping.items():
        ent[new] = ent.pop(old)
    # концепты знания: ключи карты -> нейтральные имена
    kn = ent["box_d"]
    if "concepts" in kn:
        kn["concepts"] = {"c1": kn["concepts"].get("partner_knows"),
                          "c2": kn["concepts"].get("violation")}
    # key_box сущности ссылаются на имена ящиков — переведём и их
    for lem, meta in ent.items():
        if isinstance(meta, dict) and meta.get("key_box") in mapping:
            meta["key_box"] = mapping[meta["key_box"]]
    return doc


class TestRenameNeutral(unittest.TestCase):
    def test_numeric_results_unchanged_after_renaming(self):
        with open(DATA, encoding="utf-8") as _f:
            _orig_doc = json.load(_f)
        orig = _result_of(_orig_doc)
        ren = _result_of(_renamed_doc())

        self.assertEqual(orig["expectations"], ren["expectations"])
        self.assertEqual(orig["knowledge"], ren["knowledge"])
        # эмоции по всем сущностям
        o_emo = {e["entity"]: e for e in orig["emotions"]}
        r_emo = {e["entity"]: e for e in ren["emotions"]}
        self.assertEqual(o_emo, r_emo)

        # базовые привязки тоже не зависят от имён
        self.assertEqual(
            [s for s in orig["box_states"] if s["box_id"] == 9005],
            [s for s in ren["box_states"] if s["box_id"] == 9005])

    def test_expectation_and_betrayal_detected(self):
        """На переименованной базе логика знания/ожидания/эмоции работает."""
        ren = _result_of(_renamed_doc())
        self.assertEqual(ren["expectations"], {(1001, 4201): True})
        self.assertIn(9501, [k["content"] for k in ren["knowledge"][1001]])
        cat = next(e for e in ren["emotions"] if e["entity"] == 1001)
        self.assertEqual(cat["bad"], 230)


if __name__ == "__main__":
    unittest.main()