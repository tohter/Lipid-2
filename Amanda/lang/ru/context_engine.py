#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""КОНТЕКСТНЫЙ ДВИЖОК: поиск «сути происходящего» по близким понятиям.

Зачем отдельный проход. Синапсы (`PREVENTS`, `CAUSES`, `OBJECT_OF`…)
отвечают на прямой вопрос «что с чем связано». Но понимание ситуации часто
требует соседнего понятия: признак (`красный`) непосредственно не запрещает
движение — он относится к светофору, а уже светофор запрещает. Такие
ассоциативные связи живут в поле карточки `relate` (с `relate_meta`:
цитата/источник/условие) и в иерархии `parent`.

Правило обхода (без предметных слов, только типы связей):
  1. ближние понятия раньше дальних (кратчайший путь);
  2. при равной длине сначала сильные/ассоциативные синапсы
     (`RELATED`, `SYNONYM`, `IS_A`, `DOMAIN`), затем `relate`, затем `parent`;
  3. у каждого шага сохраняется провенанс ребра — вывод проверяем фактом;
  4. никаких догадок: если пути к запрету/причине нет, движок молчит.

Модуль не знает слов предметной области; на входе — граф (`think_why.Graph`)
и id понятия, на выходе — узлы с путём и цитатами.
"""
from __future__ import annotations

import heapq
from typing import Callable, Dict, Iterator, List, Optional, Tuple

# Синапсы, которые допустимо использовать как ассоциативный шаг контекста.
# Направленные причинные/ролевые рёбра (`PREVENTS`, `CAUSES`, `OBJECT_OF`,
# `REL_CAN_DO`…) проверяются по делу и НЕ размываются в контекстный обход.
ASSOC_SYNAPSE_RELS = frozenset({"RELATED", "SYNONYM", "IS_A", "DOMAIN"})


def _edge(other: int, rel: str, kind: str, priority: int, weight: int,
          quote: str, source_type: str, condition: str) -> Dict:
    return {"id": int(other), "rel": rel, "kind": kind,
            "priority": int(priority), "weight": int(weight or 0),
            "quote": quote or "", "source_type": source_type or "",
            "condition": condition or ""}


def context_neighbours(g, eid: int, include_parent: bool = True) -> List[Dict]:
    """Соседи понятия для контекстного обхода, упорядоченные по силе.

    Возвращает записи `{id, rel, kind, priority, weight, quote,
    source_type, condition}`. Один и тот же сосед не дублируется: побеждает
    более сильный тип связи (синапс > relate > parent).
    """
    eid = int(eid)
    items: List[Dict] = []

    def add(other, rel, kind, priority, weight, quote, source_type,
            condition):
        if other and int(other) != eid:
            items.append(_edge(other, rel, kind, priority, weight, quote,
                               source_type, condition))

    # 1. Синапсы (ассоциативные типы) — в обе стороны.
    for e in g.out.get(eid, []):
        if e.get("rel") in ASSOC_SYNAPSE_RELS:
            add(e["target"], e["rel"], "synapse", 0,
                e.get("weight", 128), e.get("quote", ""),
                e.get("source_type", ""), e.get("condition", ""))
    for e in g.inc.get(eid, []):
        if e.get("rel") in ASSOC_SYNAPSE_RELS:
            add(e["source"], e["rel"], "synapse", 0,
                e.get("weight", 128), e.get("quote", ""),
                e.get("source_type", ""), e.get("condition", ""))

    # 2. Поле карточки relate (ненаправленная близость/контекст).
    for rec in (getattr(g, "relate_adj", {}) or {}).get(eid, []):
        add(rec.get("target"), rec.get("rel", "RELATE"), "relate", 1,
            rec.get("weight", 100), rec.get("quote", ""),
            rec.get("source_type", ""), rec.get("condition", ""))

    # 3. Иерархия parent (подъём к классу и спуск к потомкам).
    if include_parent:
        for rec in (getattr(g, "parent_adj", {}) or {}).get(eid, []):
            add(rec.get("target"), rec.get("rel", "PARENT"), "parent", 2,
                rec.get("weight", 80), rec.get("quote", ""),
                rec.get("source_type", ""), rec.get("condition", ""))

    # дедуп: лучший (меньший priority, больший weight) сосед остаётся
    best: Dict[int, Dict] = {}
    for it in items:
        old = best.get(it["id"])
        if old is None or (it["priority"], -it["weight"]) < (
                old["priority"], -old["weight"]):
            best[it["id"]] = it
    out = sorted(best.values(),
                 key=lambda x: (x["priority"], -x["weight"], x["id"]))
    return out


def iter_context(g, start: int, max_depth: int = 3) -> Iterator[Dict]:
    """Обход контекста от `start` по возрастанию (расстояние, тип связи).

    Отдаёт словари `{id, depth, cost, path}` где `path` — список рёбер
    (каждое с id-соседом и провенансом). Ближние узлы идут раньше дальних;
    при равной длине — сначала синапсы, затем relate, затем parent.
    """
    start = int(start)
    if not start:
        return
    counter = 0
    heap: List[Tuple[int, int, int, int, List[Dict]]] = [
        (0, 0, counter, start, [])]
    best: Dict[int, Tuple[int, int]] = {start: (0, 0)}
    emitted: Dict[int, Tuple[int, int]] = {}
    max_depth = max(0, int(max_depth))
    while heap:
        depth, cost, _order, node, path = heapq.heappop(heap)
        key = (depth, cost)
        if best.get(node) != key:
            continue
        if node in emitted:
            continue
        emitted[node] = key
        yield {"id": node, "depth": depth, "cost": cost, "path": path}
        if depth >= max_depth:
            continue
        for nb in context_neighbours(g, node):
            nxt = nb["id"]
            nd = depth + 1
            nc = cost + 1 + nb["priority"]
            nkey = (nd, nc)
            if nxt in emitted:
                continue
            old = best.get(nxt)
            if old is not None and old <= nkey:
                continue
            best[nxt] = nkey
            counter += 1
            step = dict(nb)
            step["from"] = node
            heapq.heappush(heap, (nd, nc, counter, nxt, path + [step]))


def find_forbidders(g, start: int, subject_id: int = 0,
                    max_depth: int = 3) -> List[Dict]:
    """Найти запретчиков, связанных с понятием `start` по контексту.

    Для каждого достижимого узла `x` смотрим его исходящие `PREVENTS`:
    `x -[PREVENTS]-> m`. Возвращает кандидатов, упорядоченных контекстным
    обходом (ближние/синапс раньше дальних/relate/parent). У каждого —
    путь, рёбра и цитаты.
    """
    max_depth = max(0, int(max_depth))
    out: List[Dict] = []
    start_name = g.name(start) if hasattr(g, "name") else ""

    def _emit(source, step, e):
        path = step["path"]
        quotes = [q for q in ([p.get("quote") for p in path] +
                              [e.get("quote")]) if q]
        out.append({
            "forbidder": source,
            "edge": e,
            "depth": step["depth"],
            "cost": step["cost"],
            "path": path,
            "quotes": quotes,
        })

    for step in iter_context(g, start, max_depth=max_depth):
        x = step["id"]
        if subject_id and x == int(subject_id):
            continue
        x_name = g.name(x) if hasattr(g, "name") else ""
        # Составное имя «признак + сущность» («сигнал красный»): запрет
        # может стоять на нём, а не на голом общем понятии.
        composed = []
        if start_name and x_name and x != start:
            for cand in ("%s %s" % (x_name, start_name),
                         "%s %s" % (start_name, x_name)):
                cid = g.id_of.get(cand) if hasattr(g, "id_of") else None
                if cid and cid not in (x, start):
                    composed.append(cid)
        for source in [x] + composed:
            for e in g.edges(source, "PREVENTS", "out"):
                _emit(source, step, e)
    return out


def context_path_names(g, path: List[Dict]) -> List[str]:
    """Имена понятий/отношений пути — для отчёта и проверки вывода."""
    names = []
    for step in path or []:
        names.append("%s -[%s]-> %s" % (
            g.name(step.get("from", 0)) or step.get("from", ""),
            step.get("rel", ""),
            g.name(step.get("id", 0)) or step.get("id", "")))
    return names
