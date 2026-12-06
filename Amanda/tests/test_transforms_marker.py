#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TRANSFORMS_TO только в переходной рамке «X превращает A в B».

Возвратное «X превращается в Y» (без прямого объекта) часто метафора:
«прошлое превращается в спокойную опору». Такое не учим как факт.
Переходная рамка с прямым объектом — явный маркер превращения:
«хлорофилл превращает свет в энергию».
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


def _links(phrases):
    """Синапсы (источник, rel, цель) после обучения на фразах."""
    tmp = tempfile.mkdtemp(prefix="amanda_transforms_")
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


class TransformsMarkerTest(unittest.TestCase):
    CONTROL = "почва содержит минеральные частицы."

    def test_transitive_transform_kept(self):
        """«превращает A в B» — есть прямой объект, связь остаётся."""
        links = _links(["хлорофилл превращает свет в энергию."])
        self.assertIn(("хлорофилл", "TRANSFORMS_TO", "энергия"), links)

    def test_reflexive_metaphor_not_learned(self):
        """«превращается в опору» — метафора, TRANSFORMS_TO быть не должно."""
        links = _links(["прошлое превращается в спокойную опору.",
                        self.CONTROL])
        self.assertIn(("почва", "HAS_PART", "частица"), links)  # обучение идёт
        self.assertFalse([x for x in links if x[1] == "TRANSFORMS_TO"],
                         f"метафора выучена как превращение: {links}")

    def test_reflexive_transform_not_learned(self):
        """Возвратное «превращается в Y» без объекта — консервативно не учим."""
        links = _links(["пар превращается в капли воды.", self.CONTROL])
        self.assertIn(("почва", "HAS_PART", "частица"), links)
        self.assertFalse([x for x in links if x[1] == "TRANSFORMS_TO"],
                         f"возвратное превращение выучено: {links}")

    def test_pronoun_object_not_learned(self):
        """«превращает их в пар» — местоимение не прямой объект."""
        links = _links(["огонь превращает их в пар.", self.CONTROL])
        self.assertIn(("почва", "HAS_PART", "частица"), links)
        self.assertFalse([x for x in links if x[1] == "TRANSFORMS_TO"],
                         f"местоимение принято за объект: {links}")


if __name__ == "__main__":
    unittest.main()
