#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Тесты научных связок: инверсия влияния, зависит от, необходимо для,
пассивная причина, создаётся из, составное подлежащее, анти-тесты."""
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


def _synapses(phrases):
    tmp = tempfile.mkdtemp(prefix="amanda_science_")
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
    return {(rev.get(int(s["source"])), int(s["source"]), int(s["target"]), s["rel"])
            for s in d["synapses"]}


def _pairs(d):
    rev = {m["id"]: l for l, m in d["entities"].items()}
    return [(rev.get(int(s["source"])), s["rel"], rev.get(int(s["target"])))
            for s in d["synapses"]]


def _links(phrases):
    tmp = tempfile.mkdtemp(prefix="amanda_science_")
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


class ScienceLinksTest(unittest.TestCase):
    def _has(self, links, src, rel, tgt):
        self.assertIn((src, rel, tgt), links,
                      f"expected {src} --{rel}--> {tgt} in {links}")

    def test_influenced_by(self):
        ph = ("На сплочённость группы напрямую влияют уровень доверия, "
              "прозрачность задач и предсказуемость обратной связи.")
        links = _links([ph])
        self._has(links, "доверие", "CAUSES", "сплочённость")
        self._has(links, "прозрачность", "CAUSES", "сплочённость")
        self._has(links, "предсказуемость", "CAUSES", "сплочённость")
        # мусор от активного link_verb подавлен
        self.assertNotIn(("сплочённость", "CAUSES", "уровень"), links)
        self.assertNotIn(("группа", "CAUSES", "уровень"), links)

    def test_enum_subject(self):
        ph = ("Неопределённость, конкуренция и претензии усиливают напряжение "
              "и провоцируют конфликты.")
        links = _links([ph])
        self._has(links, "неопределённость", "INCREASES", "напряжение")
        self._has(links, "конкуренция", "INCREASES", "напряжение")
        self._has(links, "претензия", "INCREASES", "напряжение")

    def test_enum_subject_multiword(self):
        ph = ("Микронеровности поверхностей и межмолекулярное взаимодействие "
              "создают сопротивление сдвигу.")
        links = _links([ph])
        self._has(links, "микронеровность", "CAUSES", "сопротивление")
        self._has(links, "взаимодействие", "CAUSES", "сопротивление")

    def test_depends_on(self):
        ph = ("Сила трения скольжения зависит от природы и шероховатости "
              "материалов, наличия смазки и силы нормального давления.")
        links = _links([ph])
        # ЯВЛЕНИЕ ЗАВИСИТ ОТ фактора: направление (сила трения) -> шероховатость,
        # связь DEPENDS_ON (не CAUSES — так было перевёрнуто; причина D).
        # Общая голова «сила» дотянута родительным «трения» (причина F).
        self._has(links, "сила трение", "DEPENDS_ON", "шероховатость")
        self.assertNotIn(("шероховатость", "CAUSES", "сила"), links)

    def test_requires_list(self):
        ph = "Для фотосинтеза необходимы свет, вода и углекислый газ."
        links = _links([ph])
        self._has(links, "фотосинтез", "REQUIRES", "свет")
        self._has(links, "фотосинтез", "REQUIRES", "вода")
        self._has(links, "фотосинтез", "REQUIRES", "газ")

    def test_passive_cause(self):
        ph = "Движение плит обусловлено конвективными потоками."
        links = _links([ph])
        self._has(links, "поток", "CAUSES", "движение")

    def test_made_from(self):
        ph = "Глюкоза создаётся из углекислого газа и воды."
        links = _links([ph])
        self._has(links, "глюкоза", "REQUIRES", "газ")
        self._has(links, "глюкоза", "REQUIRES", "вода")

    def test_origin_verb_gent_obj(self):
        ph = "Разрядка напряжений порождает землетрясения."
        links = _links([ph])
        self._has(links, "разрядка", "CAUSES", "землетрясение")

    def test_anti_no_synapse(self):
        for ph in ("Возникает сила трения.",
                   "Он влияет на неё.",
                   "Глюкоза служит источником энергии."):
            links = _links([ph])
            self.assertEqual(len(links), 0, f"{ph!r} must give no synapse, got {links}")

    def test_infinitive_object_no_grammeme_crash(self):
        """Регрессия фазы 4: объект-инфинитив не должен ронять разбор.

        На реальном тексте Википедии («Химия») _analyze_science_link сравнивал
        падеж токена (GrammarTag) с падежом рамки, а у глаголов способности
        («мочь/уметь/способный») в рамке стоит obj_case='inf'. Сравнение
        GrammTag == 'inf' поднимало ValueError: 'inf' is not a valid grammeme
        — и весь абзац терялся. Токены теперь хранят падеж строкой, так что
        сравнение безопасно и разбор не падает.
        """
        for ph in ("Постепенно люди умели готовить некоторые краски и лекарства.",
                   "Метод может определять содержание примесей.",
                   "Прибор умеет показывать значение величины."):
            try:
                _links([ph])
            except ValueError as exc:  # pragma: no cover - защита от регресса
                self.fail(f"разбор упал на падеже-граммеме ({ph!r}): {exc}")

    def test_empty_definition_parent_is_skipped(self):
        """Регрессия фазы 4: обрывок определения не роняет абзац.

        «Отсутствие эго — не то же самое, что анатман» давало IS_A с пустой
        правой частью, и _teach_definition падал на add_entity («пустая
        лемма») — терялся весь абзац. Пустое определение теперь пропускается.
        """
        try:
            links = _links(["Отсутствие эго — не то же самое, что анатман."])
        except ValueError as exc:  # pragma: no cover - защита от регресса
            self.fail(f"пустая лемма уронила разбор: {exc}")
        for _src, _rel, dst in links:
            self.assertTrue(dst, f"пустой родитель в связи: {links}")


if __name__ == "__main__":
    unittest.main()
