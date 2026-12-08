#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ТЕСТ РОЛЕЙ КАК ЗАПРОСОВ К ГРАФУ.

Роль («источник раздражения») не хранится в базе: это запрос к связям
CAUSES/INCREASES/DECREASES. Проверяем на синтетическом графе: редкость
связи, затухание по шагам наследования, порог отрыва и что запрос ничего
не меняет в графе.
"""
import unittest

from engine.graph import Graph
from engine.ir import Entity, REL
from engine.roles import RoleMember, role_members


def _make_graph(edges):
    """Граф из рёбер (источник, имя связи, цель, вес)."""
    g = Graph()
    ids = set()
    for src, _rel, tgt, _weight in edges:
        ids.add(src)
        ids.add(tgt)
    for eid in ids:
        g.entities[eid] = Entity(eid)
    for src, rel, tgt, weight in edges:
        g.entities[src].synapses.append((tgt, REL[rel], 0, weight))
    return g


class TestDirectMembers(unittest.TestCase):
    def test_members_sorted_by_score(self):
        g = _make_graph([
            (10, "CAUSES", 50, 255),
            (11, "INCREASES", 50, 128),
        ])
        members = role_members(g, None, 50)
        self.assertEqual([m.concept_id for m in members], [10, 11])
        self.assertGreater(members[0].score, members[1].score)
        self.assertEqual(members[0].steps, 0)
        self.assertEqual(members[0].relation, "CAUSES")

    def test_target_missing_returns_empty(self):
        g = _make_graph([(10, "CAUSES", 50, 255)])
        self.assertEqual(role_members(g, None, 999), [])
        self.assertEqual(role_members(g, None, "нет-такого"), [])

    def test_label_resolves_target_and_names(self):
        g = _make_graph([(10, "CAUSES", 50, 255)])
        labels = {10: "источник", 50: "цель"}
        members = role_members(g, None, "цель", label_of=labels)
        self.assertEqual(len(members), 1)
        self.assertEqual(members[0].label, "источник")


class TestRarity(unittest.TestCase):
    def test_shared_link_is_less_informative(self):
        # CAUSES делят три понятия, INCREASES — одно: редкое информативнее.
        g = _make_graph([
            (10, "CAUSES", 50, 255),
            (11, "CAUSES", 50, 255),
            (12, "CAUSES", 50, 255),
            (13, "INCREASES", 50, 255),
        ])
        members = role_members(g, None, 50)
        self.assertEqual(members[0].concept_id, 13)
        self.assertAlmostEqual(members[0].score, 1.0)
        for m in members[1:]:
            self.assertAlmostEqual(m.score, 1.0 / 3.0)


class TestInheritance(unittest.TestCase):
    def test_decay_per_step(self):
        g = _make_graph([
            (100, "CAUSES", 50, 255),
            (101, "IS_A", 100, 255),
            (102, "IS_A", 101, 255),
        ])
        by_id = {m.concept_id: m for m in role_members(g, None, 50)}
        self.assertEqual(by_id[100].steps, 0)
        self.assertEqual(by_id[101].steps, 1)
        self.assertEqual(by_id[102].steps, 2)
        self.assertAlmostEqual(by_id[101].score, 0.5)
        self.assertAlmostEqual(by_id[102].score, 0.25)
        # потомок наследует ту же связь, что и класс-участник
        self.assertEqual(by_id[101].relation, "CAUSES")
        self.assertEqual(by_id[102].relation, "CAUSES")

    def test_max_depth_is_respected(self):
        g = _make_graph([
            (100, "CAUSES", 50, 255),
            (101, "IS_A", 100, 255),
            (102, "IS_A", 101, 255),
        ])
        found = {m.concept_id for m in role_members(
            g, None, 50, config={"max_inheritance_depth": 1})}
        self.assertIn(100, found)
        self.assertIn(101, found)
        self.assertNotIn(102, found)

    def test_deeper_is_weaker(self):
        g = _make_graph([
            (100, "CAUSES", 50, 255),
            (101, "IS_A", 100, 255),
            (102, "IS_A", 101, 255),
        ])
        members = role_members(g, None, 50)
        scores = {m.concept_id: m.score for m in members}
        self.assertGreater(scores[100], scores[101])
        self.assertGreater(scores[101], scores[102])


class TestSeparation(unittest.TestCase):
    def test_near_tie_gives_no_role(self):
        g = _make_graph([
            (10, "CAUSES", 50, 255),
            (11, "CAUSES", 50, 255),
        ])
        self.assertEqual(
            role_members(g, None, 50, config={"min_separation": 0.1}), [])
        # без порога оба участника возвращаются
        self.assertEqual(len(role_members(g, None, 50)), 2)

    def test_clear_leader_survives(self):
        g = _make_graph([
            (10, "INCREASES", 50, 255),
            (11, "CAUSES", 50, 255),
            (12, "CAUSES", 50, 255),
        ])
        members = role_members(g, None, 50, config={"min_separation": 0.5})
        # отрыв достаточен: роль есть, лидер первый (слабые не отбрасываются)
        self.assertEqual(members[0].concept_id, 10)
        self.assertEqual(len(members), 3)


class TestRelationFilter(unittest.TestCase):
    def test_only_requested_relations(self):
        g = _make_graph([
            (10, "CAUSES", 50, 255),
            (11, "PREVENTS", 50, 255),
        ])
        default = {m.concept_id for m in role_members(g, None, 50)}
        self.assertEqual(default, {10})
        prevents = {m.concept_id for m in role_members(g, "PREVENTS", 50)}
        self.assertEqual(prevents, {11})

    def test_unknown_relation_returns_empty(self):
        g = _make_graph([(10, "CAUSES", 50, 255)])
        self.assertEqual(role_members(g, "НЕТ_ТАКОЙ", 50), [])


class TestReadOnly(unittest.TestCase):
    def test_query_does_not_change_graph(self):
        g = _make_graph([
            (100, "CAUSES", 50, 255),
            (101, "IS_A", 100, 255),
        ])
        before = {eid: list(e.synapses) for eid, e in g.entities.items()}
        role_members(g, None, 50)
        after = {eid: list(e.synapses) for eid, e in g.entities.items()}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
