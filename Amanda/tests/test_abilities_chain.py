#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""СПОСОБНОСТИ ЧЕРЕЗ СИНАПСЫ (двунаправленный поиск, ближайшее пересечение).

Эксперимент-прототип (не входит в story-движок relations):
по ЧИСЛОВЫМ синапсам из базы увязать «кошка» и «сожрать»:
кошка не умеет сожрать напрямую — она Хищник, а Хищник умеет сожрать.

Математика:
  - два фронта: forward от агента (по исходящим IS_A/CAN_DO),
                 backward от действия (по ВХОДЯЩИМ рёбрам к цели);
  - фронты расширяются поуровнево (BFS), ВСЕ шаги складываются в стек;
  - пересечение = узел, достигнутый обоими фронтами;
  - выбирается БЛИЖАЙШЕЕ: минимум (dist_forward + dist_backward),
    чтобы не улететь по IS_A вверх до «животное»/«эукариота».

Синапс в графе Amanda ОДНОНАПРАВЛЕННЫЙ: рёбра хранятся только исходящими.
Поэтому для backward-фронта строится инверсный индекс incoming().
"""
import json
import os
import struct
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from engine.compiler import compile_to_binary
from engine.graph import Graph
from engine.ir import REL


def build_graph(data_path):
    """Компилирует демо-JSON в бинарный граф и возвращает (graph, incoming)."""
    with open(data_path, encoding="utf-8") as f:
        data = json.load(f)
    g = Graph()
    g.load_binary(compile_to_binary(data))
    # инверсный индекс: target -> [(source, rel)]  (для backward-фронта)
    incoming = {}
    for eid in g.entities:
        for tgt, rel, _layer, _w in g.synapses_of(eid):
            incoming.setdefault(tgt, []).append((eid, rel))
    return g, incoming, data


def nearest_intersection(g, incoming, start_a, start_b,
                         forward_rels=None, backward_rels=None):
    """Двунаправленный BFS до ближайшего пересечения.

    Возвращает (meet_node, dist_a, dist_b, path_a, path_b) или None,
    если пути не пересекаются. ВСЕ шаги обоих фронтов — в стеках (dict).
    forward_rels/backward_rels — разрешённые коды отношений (None = все).
    """
    # стек посещённых: узел -> глубина от старта
    seen_f = {start_a: 0}
    seen_b = {start_b: 0}
    frontier_f = [start_a]   # текущий уровень forward
    frontier_b = [start_b]   # текущий уровень backward
    prev_f = {start_a: None}  # откуда пришли (для восстановления пути)
    prev_b = {start_b: None}
    depth = 0

    while frontier_f or frontier_b:
        depth += 1
        # ── forward: расширяемся по исходящим рёбрам ──
        next_f = []
        for node in frontier_f:
            for tgt, rel, _l, _w in g.synapses_of(node):
                if forward_rels and rel not in forward_rels:
                    continue
                if tgt in seen_f:
                    continue
                seen_f[tgt] = depth
                prev_f[tgt] = node
                next_f.append(tgt)
        # ── backward: расширяемся по входящим рёбрам (инверсно) ──
        next_b = []
        for node in frontier_b:
            for src, rel in incoming.get(node, []):
                if backward_rels and rel not in backward_rels:
                    continue
                if src in seen_b:
                    continue
                seen_b[src] = depth
                prev_b[src] = node
                next_b.append(src)
        frontier_f, frontier_b = next_f, next_b

        # ── ищем ближайшее пересечение (min dist_f + dist_b) ──
        best = None
        best_sum = None
        for node in seen_f:
            if node in seen_b:
                s = seen_f[node] + seen_b[node]
                if best_sum is None or s < best_sum:
                    best, best_sum = node, s
        if best is not None:
            return best, seen_f[best], seen_b[best], \
                _backtrack(best, prev_f), _backtrack(best, prev_b)
    return None


def _backtrack(node, prev):
    """Восстанавливает путь узел -> ... -> старт (переворачивает)."""
    path = []
    cur = node
    while cur is not None:
        path.append(cur)
        cur = prev[cur]
    return path  # от старта к node (уже развёрнуто, т.к. prev шёл от старта)


def label_of(g, eid):
    """Лемма сущности из string-pool по id (для читаемого вывода)."""
    for lem, meta in g.meta.get("entities", {}).items():
        if isinstance(meta, dict) and int(meta.get("id", 0)) == eid:
            return lem
    return f"#{eid}"


def chain_str(g, path):
    return " -> ".join(label_of(g, e) for e in path)


class TestAbilitiesChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g, cls.incoming, cls.data = build_graph(
            os.path.join(ROOT, "data", "abilities_demo.json"))
        # коды отношений
        cls.ISA = REL["IS_A"]
        cls.CAN_DO = REL["REL_CAN_DO"]

    def test_graph_has_hierarary(self):
        """В графе есть цепочка кошка -IS_A-> Хищник и Хищник -CAN_DO-> сожрать."""
        cat, pred, eat = 1001, 5101, 3104
        isa_targets = {t for t, r, _l, _w in self.g.synapses_of(cat)}
        self.assertIn(pred, isa_targets)
        pred_can = {t for t, r, _l, _w in self.g.synapses_of(pred)
                    if r == self.CAN_DO}
        self.assertIn(eat, pred_can)

    def test_forward_only_reaches_too_far(self):
        """Только forward от кошки разбегается вверх по IS_A до эукариоты —
        это мотивация для двунаправленного поиска с ближайшим пересечением."""
        cat = 1001
        # forward BFS без ограничения: доходит до эукариоты (5104)
        visited = set()
        frontier = [cat]
        while frontier:
            nxt = []
            for node in frontier:
                for tgt, _r, _l, _w in self.g.synapses_of(node):
                    if tgt not in visited:
                        visited.add(tgt)
                        nxt.append(tgt)
            frontier = nxt
        self.assertIn(5104, visited)   # эукариота достижима (плохо для «ближайшего»)

    def test_backward_has_incoming_index(self):
        """У сожрать есть входящий синапс от Хищника (incoming-индекс работает)."""
        eat = 3104
        sources = [src for src, _r in self.incoming.get(eat, [])]
        self.assertIn(5101, sources)   # Хищник умеет сожрать
        self.assertNotIn(1001, sources)  # кошка НЕ умеет напрямую

    def test_nearest_intersection_is_predator(self):
        """Ближайшее пересечение фронтов = Хищник (а не млекопитающее/животное/
        эукариота). Путь: кошка -> Хищник <- сожрать."""
        cat, eat = 1001, 3104
        meet, df, db, path_f, path_b = nearest_intersection(
            self.g, self.incoming, cat, eat,
            forward_rels={self.ISA, self.CAN_DO},
            backward_rels={self.ISA, self.CAN_DO})
        self.assertEqual(meet, 5101)            # Хищник
        self.assertEqual(df, 1)                  # кошка на глубине 1
        self.assertEqual(db, 1)                  # сожрать на глубине 1
        # _backtrack идёт от точки встречи к старту: [Хищник, кошка]
        self.assertEqual(path_f[-1], cat)        # конец = кошка (старт)
        self.assertEqual(path_f[0], 5101)        # встреча в Хищнике
        self.assertEqual(path_b[0], 5101)        # встреча в Хищнике
        self.assertEqual(path_b[-1], eat)        # конец = сожрать (старт)
        # полная цепочка: кошка -> Хищник -> сожрать
        full = list(reversed(path_f)) + path_b[1:]
        self.assertEqual([label_of(self.g, e) for e in full],
                         ["кошка", "Хищник", "сожрать"])

    def test_sum_is_minimum_not_diverged(self):
        """Сумма (dist_f + dist_b) минимальна именно у Хищника — не у высших
        классов. Прямая проверка метрики ближайшего пересечения."""
        cat, eat = 1001, 3104
        # суммы по всем узлам, достижимым с обеих сторон
        meet, df, db, _pf, _pb = nearest_intersection(
            self.g, self.incoming, cat, eat)
        self.assertEqual(df + db, 2)   # 1+1 у Хищника < 2+2 у млекопитающего
        self.assertEqual(meet, 5101)

    def test_inheritance_deltas_what_cat_can_do(self):
        """Наследование признаков по дельтам классов (модель хозяина):
        кошка = признаки хищника + дельта {мурлыкать};
        хищник = признаки млекопитающего + дельта {охотиться};
        млекопитающее = дельта {кормить молоком}.
        Значит кошка умеет: охотиться (хищник), кормить молоком (млекопитающее),
        мурлыкать (своя дельта). Поиск: forward по IS_A+CAN_DO, backward по
        CAN_DO -> встреча в БЛИЖАЙШЕМ классе, владеющем способностью.
        """
        cat = 1001
        own = {"мурлыкать": 3141}
        from_hl = {"охотиться": 3110, "сожрать": 3104}
        from_mammal = {"кормить молоком": 3140}
        idb = {n: m["id"] for n, m in self.data["entities"].items()}

        def owner(verb_eid):
            meet, _df, _db, _pf, _pb = nearest_intersection(
                self.g, self.incoming, cat, verb_eid,
                forward_rels={self.ISA, self.CAN_DO},
                backward_rels={self.CAN_DO})
            return meet

        # своя дельта кошки
        self.assertEqual(owner(idb["мурлыкать"]), 1001)
        # дельта хищника (охотиться, сожрать)
        self.assertEqual(owner(idb["охотиться"]), 5101)
        self.assertEqual(owner(idb["сожрать"]), 5101)
        # дельта млекопитающего (кормить молоком) — наследование через Хищника
        self.assertEqual(owner(idb["кормить молоком"]), 5102)


if __name__ == "__main__":
    unittest.main(verbosity=2)