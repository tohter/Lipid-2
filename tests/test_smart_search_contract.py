# -*- coding: utf-8 -*-
"""
УМНЫЙ ПОИСК (brain/smart_search.py): вывод НЕЯВНЫХ связей из определений базы.

Хозяин: если в тексте НЕТ слова «невестка», только «жена Егора», «Егор — сын
Зинаиды», имя «Лена»; в базе «невестка = жена сына». Движок должен сам понять,
что «жена сына» = невестка, применить к паре и присвоить статус невестки.
Причём для ЛЮБОГО определения базы (зять, тёща, тёсть), а не только невестки.

Два уровня:
  1) build_composition: из определений базы «X = A B» строит композиции
     (лемматизируя генитив: «сына»->«сын»).
  2) refresh (через cast): _kinship_facts вытаскивает «X — роль Y» из текста,
     сведение генитива имён (Ани->Аня), затем apply() накладывает композицию.

ИЗОЛЯЦИЯ: умный поиск не пишет в базу, не трогает мир. Чистая функция.
"""
from __future__ import annotations

import unittest

from brain import cast as C
from brain import smart_search as S

WORLD = {"entities": {
    "невестка": {"definition": "Невестка — жена сына."},
    "зять": {"definition": "Зять — муж дочери."},
    "тёща": {"definition": "Тёща — мать жены."},
    "тёсть": {"definition": "Тёсть — отец жены."},
    "свекровь": {"definition": "Свекровь — мать мужа."},
}}


def build_cast(story):
    c = C.initial_build(story, WORLD)
    return C.refresh(c, WORLD, story)


def rels_by_kind(cast, kind):
    # Вернуть пары ИМЁН (r.a/r.b — это id актёров; переводим в имена).
    name_of = {a.actor_id: a.name for a in cast.actors}
    return [(name_of.get(r.a), name_of.get(r.b)) for r in cast.relations
            if r.kind == kind]


class TestBuildComposition(unittest.TestCase):

    def test_composition_лематтизация_генитива(self):
        comps = S.build_composition(WORLD["entities"])
        keys = {(c.role1, c.role2): c.result for c in comps}
        # «сына» лемматизируется в «сын», «дочери» в «дочь»
        self.assertEqual(keys.get(("жена", "сын")), "невестка")
        self.assertEqual(keys.get(("муж", "дочь")), "зять")
        self.assertEqual(keys.get(("мать", "жена")), "тёща")
        self.assertEqual(keys.get(("отец", "жена")), "тёсть")

    def test_empty_defs_returns_empty(self):
        self.assertEqual(S.build_composition({}), [])
        self.assertEqual(S.build_composition(None), [])

    def test_apply_empty_relations_returns_empty(self):
        self.assertEqual(S.apply([], WORLD["entities"]), [])


class TestKinshipFacts(unittest.TestCase):
    """Прямые факты «X — роль Y» из текста (сведение генитива имён)."""

    def test_anitya_doch_borisa(self):
        facts = C._kinship_facts(
            "Аня — дочь Бориса. Гриша — муж Ани.")
        self.assertIn(("аня", "дочь", "борис"), facts)
        # «Ани» (генитив Ани) сведён к «аня»
        self.assertIn(("гриша", "муж", "аня"), facts)

    def test_syn_egora(self):
        facts = C._kinship_facts("Егор — сын Зинаиды.")
        self.assertIn(("егор", "сын", "зинаида"), facts)


class TestSmartSearchThroughCast(unittest.TestCase):

    def test_zjat_from_base_without_word_zjat(self):
        # В тексте НЕТ слова «зять» — только «муж Ани» и «дочь Бориса».
        cast = build_cast(
            "Аня — дочь Бориса. Гриша — муж Ани.")
        # Гриша — муж дочери Бориса -> зять Бориса (по базе «зять = муж дочери»).
        self.assertIn(("гриша", "борис"), rels_by_kind(cast, "зять"))

    def test_nesvestka_from_base(self):
        # Канонический случай хозяина: невестка = жена сына.
        cast = build_cast(
            "Лена — жена Егора. Егор — сын Зинаиды.")
        # Лена — жена сына Зинаиды -> невестка Зинаиды.
        self.assertIn(("лена", "зинаида"), rels_by_kind(cast, "невестка"))

    def test_no_false_composition_without_pair(self):
        # Нет пары под ключ композиции — не выдумываем.
        cast = build_cast("Зинаида недолюбливает Лену.")
        for r in cast.relations:
            self.assertNotIn(r.kind, ("зять", "невестка", "тёща", "тёсть"))

    def test_cast_does_not_write_to_world(self):
        story = "Аня — дочь Бориса. Гриша — муж Ани."
        world_before = {"entities": dict(WORLD["entities"])}
        build_cast(story)
        self.assertEqual(world_before, WORLD)


if __name__ == "__main__":
    unittest.main()