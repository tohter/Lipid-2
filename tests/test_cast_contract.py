# -*- coding: utf-8 -*-
"""
Слой каста действующих лиц (brain/cast.py): движок сам понимает, КТО есть кто.

Хозяин: «невестка Зинаиды» и «жена Егора» — ОДНО лицо (молодая баба). Модель
должна вывести это сама: активность в движке, база минимальна (только
«невестка = жена сына»). Вариант Б (хозяин): сначала роли-персонажи, потом
схлопывание; count=3 — РЕЗУЛЬТАТ разрешения, не входное допущение.

ИЗОЛЯЦИЯ: каст НЕ пишет в базу, НЕ трогает мир. Тест проверяет ПРОЦЕСС.
"""
from __future__ import annotations

import unittest

from brain import cast as C

STORY = (
    "Зинаида гостит в семье своего сына Егора. Она недолюбливает невестку и "
    "постоянно к ней придирается. Жена Егора пожаловалась мужу и попросила "
    "его поговорить с матерью, чтобы та не портила ей настроение. Егор любит "
    "жену, но боится мамы. Он пообещал жене, что поговорит с мамой, но "
    "обещание своё не выполнил. Жена затаила обиду."
)

WORLD = {"entities": {
    "невестка": {"definition": "Невестка — жена сына.", "concept": "невестка"},
}}


def resolve_cast():
    c = C.initial_build(STORY, WORLD)
    return C.refresh(c, WORLD, STORY)


class TestCastContract(unittest.TestCase):
    def test_cast_has_three_characters(self):
        # count=3 — РЕЗУЛЬТАТ разрешения: Зинаида, Егор, жена(невестка).
        cast = resolve_cast()
        self.assertEqual(cast.count, 3, [a.name for a in cast.actors])
        names = [a.name for a in cast.actors]
        self.assertIn("зинаида", names)
        self.assertIn("егор", names)
        self.assertIn("жена", names)
        self.assertNotIn("невестка", names,
                         "невестка должна схлопнуться в жену")

    def test_egor_is_son_of_zinaida(self):
        cast = resolve_cast()
        egor = cast.actor(cast.coref_groups["егор"])
        zina = cast.actor(cast.coref_groups["зинаида"])
        rel = next(r for r in cast.relations
                   if r.a == egor.actor_id and r.b == zina.actor_id
                   and r.kind == "сын")
        self.assertEqual(rel.sureness, C.SURE)
        self.assertEqual(rel.type, C.KIN)
        self.assertEqual(rel.closeness, C.CLOSENESS_KIN)

    def test_zinaida_is_mother_of_egor(self):
        cast = resolve_cast()
        egor = cast.actor(cast.coref_groups["егор"])
        zina = cast.actor(cast.coref_groups["зинаида"])
        rel = next(r for r in cast.relations
                   if r.a == zina.actor_id and r.b == egor.actor_id
                   and r.kind == "мама")
        self.assertEqual(rel.sureness, C.SURE)
        self.assertEqual(rel.type, C.KIN)

    def test_zhena_is_wife_of_egor(self):
        cast = resolve_cast()
        egor = cast.actor(cast.coref_groups["егор"])
        zhena = cast.actor(cast.coref_groups["жена"])
        rel = next(r for r in cast.relations
                   if r.a == zhena.actor_id and r.b == egor.actor_id
                   and r.kind == "жена")
        self.assertEqual(rel.sureness, C.SURE)
        self.assertEqual(rel.closeness, C.CLOSENESS_INTIMATE)

    def test_zhena_is_daughter_in_law_of_zinaida(self):
        # «невестка Зинаиды» = «жена Егора»: по базе «невестка = жена сына».
        cast = resolve_cast()
        zhena = cast.actor(cast.coref_groups["жена"])
        zina = cast.actor(cast.coref_groups["зинаида"])
        rel = next(r for r in cast.relations
                   if r.a == zhena.actor_id and r.b == zina.actor_id
                   and r.kind == "невестка")
        self.assertEqual(rel.sureness, C.SURE)
        self.assertEqual(rel.closeness, C.CLOSENESS_IN_LAW)

    def test_zinaida_is_mother_in_law_of_zhena(self):
        cast = resolve_cast()
        zhena = cast.actor(cast.coref_groups["жена"])
        zina = cast.actor(cast.coref_groups["зинаида"])
        rel = next(r for r in cast.relations
                   if r.a == zina.actor_id and r.b == zhena.actor_id
                   and r.kind == "свекровь")
        self.assertEqual(rel.sureness, C.SURE)
        self.assertEqual(rel.closeness, C.CLOSENESS_IN_LAW)

    def test_cast_does_not_write_to_world(self):
        # Каст НЕ пишет в базу: мир после построения не изменился.
        world_snapshot = {
            k: (dict(v) if isinstance(v, dict) else v)
            for k, v in WORLD.items()
        }
        resolve_cast()
        self.assertEqual(world_snapshot, WORLD,
                         "каст не должен менять мир/базу")

    def test_isolated_two_person_story(self):
        # Другой рассказ — другой состав, изоляция scope.
        txt = "Пётр живёт со своим братом Иваном."
        c = C.initial_build(txt, {})
        c2 = C.refresh(c, {}, txt)
        self.assertEqual(c2.count, 2, [a.name for a in c2.actors])


if __name__ == "__main__":
    unittest.main()