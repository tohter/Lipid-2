#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ПРИОРИТЕТ РАССКАЗА НАД БАЗОЙ (динамический синапс с маркером «из рассказа»).

Сценарий хозяина: ромашка разговаривает с деревом. В базе ромашка/дерево —
растения, НЕ разумные существа, разговаривать не умеют. Но в рассказе они
связаны IS_A с классом «разумное существо» (умеет мыслить/разговаривать/
понимать). Эта связь рождается ДИНАМИЧЕСКИ в симуляторе и помечается
STORY_MARK (0x8000) — знаковый бит «это из рассказа».

Приоритет: рассказ > база. Без рассказа поиск «ромашка -> разговаривать» не
находит пересечения (ромашка растение). С рассказом — находит путь
ромашка -> разумное существо -> разговаривать.

Показывает, что:
  1) статической связи у ромашки с «разговаривать» НЕТ (база честна);
  2) динамическая связь из рассказа (0x8000) делает невозможное возможным;
  3) поиск пересечений умеет отличать ребро-из-рассказа по маркеру.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from engine.compiler import compile_to_binary
from engine.graph import Graph
from engine.ir import REL, STORY_MARK


def build_plants_graph(data_path):
    """Статическая база + динамические IS_A-связи из рассказа (0x8000)."""
    with open(data_path, encoding="utf-8") as f:
        data = json.load(f)
    g = Graph()
    g.load_binary(compile_to_binary(data))
    # ── из рассказа: ромашка и дерево оказываются разумными существами ──
    # ромашка(5203)/дерево(5204) --IS_A|STORY_MARK--> разумное существо(5201)
    ISA = REL["IS_A"]
    for eid in (5203, 5204):
        ent = g.entities[eid]
        ent.synapses.append((5201, ISA | STORY_MARK, 0, 255))
    # инверсный индекс для backward-фронта
    incoming = {}
    for eid in g.entities:
        for tgt, rel, _l, _w in g.synapses_of(eid):
            incoming.setdefault(tgt, []).append((eid, rel))
    return g, incoming, data


def nearest_intersection(g, incoming, start_a, start_b):
    """Двунаправленный BFS до ближайшего пересечения (миним. сумма глубин)."""
    seen_f, seen_b = {start_a: 0}, {start_b: 0}
    frontier_f, frontier_b = [start_a], [start_b]
    depth = 0
    while frontier_f or frontier_b:
        depth += 1
        nxt_f = []
        for node in frontier_f:
            for tgt, rel, _l, _w in g.synapses_of(node):
                if tgt in seen_f:
                    continue
                seen_f[tgt] = depth
                nxt_f.append(tgt)
        nxt_b = []
        for node in frontier_b:
            for src, rel in incoming.get(node, []):
                if src in seen_b:
                    continue
                seen_b[src] = depth
                nxt_b.append(src)
        frontier_f, frontier_b = nxt_f, nxt_b
        best = None
        best_sum = None
        for node in seen_f:
            if node in seen_b:
                s = seen_f[node] + seen_b[node]
                if best_sum is None or s < best_sum:
                    best, best_sum = node, s
        if best is not None:
            return best, seen_f[best], seen_b[best]
    return None


def label_of(g, eid):
    for lem, meta in g.meta.get("entities", {}).items():
        if isinstance(meta, dict) and int(meta.get("id", 0)) == eid:
            return lem
    return f"#{eid}"


def has_story_edge(g, eid, target):
    """Есть ли у eid синапс на target с маркером «из рассказа» (0x8000)."""
    for tgt, rel, _l, _w in g.synapses_of(eid):
        if tgt == target and (rel & STORY_MARK):
            return True
    return False


class TestStoryPriority(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g, cls.incoming, cls.data = build_plants_graph(
            os.path.join(ROOT, "data", "plants_demo.json"))
        cls.REASON = 5201      # разумное существо
        cls.TALK = 3211        # разговаривать
        cls.CHAMOMILE = 5203   # ромашка
        cls.TREE = 5204        # дерево

    def test_static_plant_cannot_talk(self):
        """В базе у ромашки НЕТ пути к «разговаривать»: она растение, не разумная.
        Поиск без рассказа не находит пересечения."""
        # static-only: без динамических связей
        data = self.data
        g = Graph()
        g.load_binary(compile_to_binary(data))
        incoming = {}
        for eid in g.entities:
            for tgt, rel, _l, _w in g.synapses_of(eid):
                incoming.setdefault(tgt, []).append((eid, rel))
        meet = nearest_intersection(g, incoming, self.CHAMOMILE, self.TALK)
        # ромашка-растение не может разговаривать: пути нет
        self.assertIsNone(meet)

    def test_story_edge_is_marked(self):
        """Связь из рассказа несёт знаковый бит STORY_MARK (0x8000); статические — нет."""
        self.assertTrue(has_story_edge(self.g, self.CHAMOMILE, self.REASON))
        self.assertTrue(has_story_edge(self.g, self.TREE, self.REASON))
        # статическая CAN_DO разумное->разговаривать НЕ помечена
        for tgt, rel, _l, _w in self.g.synapses_of(self.REASON):
            if tgt == self.TALK:
                self.assertFalse(rel & STORY_MARK)

    def test_story_makes_chamomile_talk(self):
        """С рассказом поиск находит пересечение в «разумном существе»:
        ромашка -> разумное существо -> разговаривать."""
        meet, df, db = nearest_intersection(
            self.g, self.incoming, self.CHAMOMILE, self.TALK)
        self.assertEqual(meet, self.REASON)      # разумное существо
        self.assertEqual(df, 1)                  # ромашка на глубине 1
        self.assertEqual(db, 1)                  # разговаривать на глубине 1
        # путь существует и опирается на связь из рассказа
        self.assertTrue(has_story_edge(self.g, self.CHAMOMILE, self.REASON))

    def test_tree_also_talks_via_story(self):
        """То же для дерева: дерево -> разумное существо -> разговаривать."""
        meet, _, _ = nearest_intersection(
            self.g, self.incoming, self.TREE, self.TALK)
        self.assertEqual(meet, self.REASON)

    def test_story_edge_win_over_base(self):
        """Проверка самого принципа приоритета: ромашка в рассказе ИМЕЕТ связь
        с «разумным существом», хотя статической такой связи нет (есть только
        ромашка -> растения). Поиск видит оба ребра, но связь из рассказа
        существует — это и есть «рассказ прав».
        """
        # исходящие ромашки: растение (static, без маркера) + разумное (story, с маркером)
        edges = self.g.synapses_of(self.CHAMOMILE)
        static_targets = {t for t, r, _l, _w in edges if not (r & STORY_MARK)}
        story_targets = {t for t, r, _l, _w in edges if (r & STORY_MARK)}
        self.assertIn(5202, static_targets)      # растения (база)
        self.assertIn(self.REASON, story_targets)  # разумное существо (рассказ)


if __name__ == "__main__":
    unittest.main(verbosity=2)