# -*- coding: utf-8 -*-
"""
brain/smart_search.py — УМНЫЙ ПОИСК (новый, изолированный).

ЗАДАЧА (хозяин): выводить НЕЯВНЫЕ связи между действующими лицами из
ОПРЕДЕЛЕНИЙ базы, а не захардкоженными правилами. Классика: в тексте нет
слова «невестка», только «жена Егора», «Егор — сын Зинаиды», имя «Лена»; в
базе лежит «невестка = жена сына». Движок должен сам понять, что «жена сына»
= невестка, применить к паре (Лена, Зинаида) и присвоить Лене статус невестки
относительно Зинаиды. Причём это должно работать для ЛЮБОГО определения базы
(зять, тёща, свекровь…), а не только для невестки.

ПРИНЦИПЫ (совпадают с вердиктами по касту):
  * Активность в движке, база минимальна (только определения как факты).
  * Определение базы вида «X — A B» -> таблица композиции (A, B) -> X.
  * Применение идёт к УЖЕ установленным фактам каста (кто кому кем), не к тексту.
  * Не выдумывать: нет пары, подходящей под ключ композиции, — не связывать.
  * Обратная роль выводится той же композицией по обратному определению базы
    («свекровь = мать мужа»), не домысливается.
  * ИЗОЛИРОВАН: не пишет в базу, не трогает мир. Чистая функция от мира+каста.

СТРУКТУРА:
  build_composition(defs) -> List[Composition]
      «невестка=жена сына» -> {("жена","сын"): "невестка"}; лемматизация.
  apply(cast, defs) -> List[CharacterRelation]
      Применяет композицию к фактам каста, возвращает НОВЫЕ составные связи
      (не меняет cast). Вызов в refresh после захардкоженного блока.

МЕХАНИЗМ ПРИМЕНЕНИЯ (для композиции (A,B) -> X):
  ищем две связи каста: p1 --A--> mid и mid --B--> p2.
  Тогда p1 = X p2. Прямое ребро (p1, p2, kind=X).
  Обратная роль: ищем в базе определение (B,A) -> Y (например «мать мужа» ->
  свекровь), и если есть пара p2 --B--> p1 в фактах (или по той же цепочке),
  ставим обратное ребро (p2, p1, kind=Y). Если обратного определения в базе
  нет — обратную связь НЕ выдумываем (оставляем UNKNOWN).

ОПОРА: lang.ru.pronouns.lemma_of для лемматизации ролей (справочная категория G,
без потолка). core.morph НЕ импортируется (закон границы: S_seam_sites=6).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from lang.ru.pronouns import lemma_of as _lem

from brain.cast import (
    KIN,
    SURE,
    CharacterRelation,
    _closeness_for,
    _CONF_SURE,
)

# Шаблон определения «X — A B» / «X = A B» (слово + два слова).
_DEF_RE = re.compile(
    r"([А-Яа-яЁё]+)\s*(?:—|–|-|=[ \t]*)\s*([А-Яа-яЁё]+)\s+([А-Яа-яЁё]+)")


@dataclass
class Composition:
    """Одна строка таблицы композиции из определения базы."""
    result: str          # X: итоговая роль («невестка»)
    role1: str           # A: первая роль в цепочке («жена»)
    role2: str           # B: вторая роль в цепочке («сын»)
    source_concept: str  # от какого понятия базы («невестка»)
    definition: str      # сырое определение


def build_composition(defs: Optional[Dict[str, Any]]) -> List[Composition]:
    """Из определений базы «X — A B» строит список композиций (лемматизируя).

    defs: {concept: определение-строка}, тот же формат, что
    cast._extract_definitions. Лемматизация — чтобы «сына»/«мужа»/«дочери»
    стали ключами «сын»/«муж»/«дочь», совпадающими с ролями из текста.
    """
    comps: List[Composition] = []
    if not defs:
        return comps
    for concept, defn in defs.items():
        if not defn:
            continue
        m = _DEF_RE.search(str(defn))
        if not m:
            continue
        comps.append(Composition(
            result=_lem(m.group(1)),
            role1=_lem(m.group(2)),
            role2=_lem(m.group(3)),
            source_concept=concept,
            definition=str(defn).strip(),
        ))
    return comps


def _find_by_kind(relations: List[CharacterRelation], kind: str) \
        -> List[Tuple[str, str]]:
    """Все пары (a, b) из каста, где связь a kind b (a — родственник b)."""
    return [(r.a, r.b) for r in relations if r.kind == kind]


def _reverse_composition(comps: List[Composition], B: str, A: str) \
        -> Optional[Composition]:
    """Ищет определение базы вида «Y — B A» для обратной роли.

    Для композиции (A,B)->X ищем обратную (B,A)->Y: напр. из (жена,сын)->
    невестка ищем (сын,жена)->? (нет), но из базы «свекровь=мать мужа»
    берётся (мать,муж)->свекровь — это отдельное определение, которое
    применяется к той же паре через цепочку (см. apply). Здесь — общий
    поиск обратного определения с теми же ролями, переставленными.
    """
    for c in comps:
        if (c.role1, c.role2) == (B, A):
            return c
    return None


def apply(relations: List[CharacterRelation],
          defs: Optional[Dict[str, Any]]) -> List[CharacterRelation]:
    """Применить композиции из базы к установленным фактам каста.

    Возвращает СПИСОК новых составных связей (не мутирует relations/каст).
    Вызов из cast.refresh после прямых связей. Не выдумывает: нет пары под ключ
    — пусто.

    Правило для композиции (A, B) -> X:
      если в касте есть p1 --A--> mid И mid --B--> p2, то p1 --X--> p2.
      Прямое ребро (p1, p2, kind=X).
      Обратная роль: ищем определение (B, A) -> Y ИЛИ (C, D) -> Y, применимое
      к обратной паре; для (A,B)=(жена,сын)->невестка ищем в базе определение,
      чьи роли дают обратную связь «мать мужа» для p2 к p1. Простейший и
      честный случай: определение (мать, муж) -> свекровь применяется, если
      p2 --мать--> p1 (p2 — мать p1) и p1 --муж--> p2. Такие факты обычно
      уже есть в касте (мать сына, муж жены). Если обратного определения в
      базе нет — обратную связь не выдумываем.
    """
    if not relations or not defs:
        return []
    comps = build_composition(defs)
    if not comps:
        return []
    new_rels: List[CharacterRelation] = []
    seen = {(r.a, r.b) for r in relations}

    by_kind: Dict[str, List[Tuple[str, str]]] = {}
    for comp in comps:
        by_kind.setdefault(comp.role1, _find_by_kind(relations, comp.role1))
        by_kind.setdefault(comp.role2, _find_by_kind(relations, comp.role2))

    for comp in comps:
        A, B, X = comp.role1, comp.role2, comp.result
        for (p1, mid) in by_kind.get(A, []):
            for (mid2, p2) in by_kind.get(B, []):
                if mid != mid2 or p1 == p2:
                    continue
                if (p1, p2) in seen:
                    continue
                seen.add((p1, p2))
                new_rels.append(CharacterRelation(
                    a=p1, b=p2, kind=X, type=KIN, sureness=SURE,
                    confidence=_CONF_SURE, closeness=_closeness_for(X),
                    provenance=("умный поиск: %s = %s %s (база)"
                                % (X, A, B)),
                    sources=[comp.source_concept]))
                # Обратная роль (p2, p1): ищем определение (B, A) -> Y в базе.
                rev = _reverse_composition(comps, B, A)
                if rev is not None and (p2, p1) not in seen:
                    seen.add((p2, p1))
                    new_rels.append(CharacterRelation(
                        a=p2, b=p1, kind=rev.result, type=KIN, sureness=SURE,
                        confidence=_CONF_SURE,
                        closeness=_closeness_for(rev.result),
                        provenance=("умный поиск: %s = %s %s (база, обратная)"
                                    % (rev.result, B, A)),
                        sources=[rev.source_concept]))
    return new_rels