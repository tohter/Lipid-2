#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""РОЛИ КАК ЗАПРОСЫ К ГРАФУ (не хранятся как родители).

Роль вида «источник раздражения» — это не карточка и не родитель, а
ЗАПРОС: какие понятия имеют связь CAUSES/INCREASES/DECREASES к целевому
понятию. Хранить такую роль в базе значило бы дублировать уже имеющиеся
связи и раздувать граф.

Запрос ранжирует найденные понятия по трём поправкам:

  - редкость связи: чем МЕНЬШЕ понятий делят одну и ту же связь с целью,
    тем она информативнее (общая связь есть у всех и ничего не различает);
  - наследование: понятие-потомок наследует роль класса, но с штрафом за
    каждый шаг по IS_A (дальний потомок слабее прямого участника);
  - порог отрыва: если лучший кандидат почти не отличается от второго,
    роль не считается выраженной и результат пуст.

Модуль ничего не пишет в граф и не меняет ответы системы: это чистая
функция чтения. Пороги/веса — данные (``data/role_config.json``), не код.
"""
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Union
import json
import os

from .ir import REL

# Языковой/алгоритмический ресурс: имена отношений — это код реестра,
# а не слова предметной области. Значения по умолчанию перекрываются
# данными из data/role_config.json.
DEFAULT_CONFIG: Dict[str, object] = {
    "relations": ["CAUSES", "INCREASES", "DECREASES"],
    "inheritance_decay": 0.5,
    "rarity_power": 1.0,
    "min_separation": 0.0,
    "min_score": 0.0,
    "max_inheritance_depth": 3,
}


@dataclass(frozen=True)
class RoleMember:
    """Одно понятие-участник роли с оценкой силы участия."""

    concept_id: int
    label: str
    score: float
    steps: int              # 0 — прямой участник; >0 — наследование по IS_A
    relation: str           # через какую связь роль унаследована


def load_config(path: Optional[str] = None) -> Dict[str, object]:
    """Прочитать пороги роли из данных, дополнив умолчаниями.

    Файла может не быть — тогда работают умолчания (движок обязан
    запускаться без необязательного ресурса).
    """
    config = dict(DEFAULT_CONFIG)
    if path is None:
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(here, "data", "role_config.json")
    try:
        with open(path, encoding="utf-8") as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            config.update(loaded)
    except (OSError, ValueError):
        pass
    return config


def _merge_config(overrides: Optional[Dict[str, object]]) -> Dict[str, object]:
    config = load_config()
    if overrides:
        config.update(overrides)
    return config


def _relation_names(target_relation: Union[str, Iterable[str], None],
                    config: Dict[str, object]) -> List[str]:
    """Привести запрошенные отношения к списку имён реестра."""
    if target_relation is None:
        raw = config.get("relations") or []
    elif isinstance(target_relation, str):
        raw = [target_relation]
    else:
        raw = list(target_relation)
    return [name for name in raw if name in REL]


def _resolve_target(target_concept: Union[int, str],
                    label_of: Optional[Dict[int, str]]) -> Optional[int]:
    """Разрешить цель: числовой ID или лемма через карту подписей."""
    if isinstance(target_concept, int):
        return target_concept
    if label_of:
        for cid, label in label_of.items():
            if label == target_concept:
                return int(cid)
    return None


def role_members(graph,
                 target_relation: Union[str, Iterable[str], None],
                 target_concept: Union[int, str],
                 config: Optional[Dict[str, object]] = None,
                 label_of: Optional[Dict[int, str]] = None) -> List[RoleMember]:
    """Понятия, играющие роль по отношению к ``target_concept``.

    ``target_relation`` — имя связи (``CAUSES``) или список; ``None`` берёт
    набор влияния из конфигурации. ``target_concept`` — числовой ID или
    лемма (тогда нужна карта ``label_of`` id -> лемма).

    Возвращает участников, отсортированных по силе участия. Ничего не
    пишет в граф.
    """
    cfg = _merge_config(config)
    target_id = _resolve_target(target_concept, label_of)
    if target_id is None or target_id not in graph.entities:
        return []

    rel_names = _relation_names(target_relation, cfg)
    code_to_name = {REL[name]: name for name in rel_names}
    if not code_to_name:
        return []

    labels = label_of or {}

    # Прямые участники: входящие связи нужного типа к цели.
    direct: Dict[int, List[tuple]] = {}
    for src_id in graph.entities:
        if src_id == target_id:
            continue
        for tgt, code, _layer, weight in graph.synapses_of(src_id):
            if tgt != target_id or code not in code_to_name:
                continue
            direct.setdefault(src_id, []).append(
                (code_to_name[code], (weight or 0) / 255.0))
    if not direct:
        return []

    # Редкость: сколько разных понятий делят ту же связь с целью.
    share: Dict[str, int] = {}
    for pairs in direct.values():
        for name, _base in pairs:
            share[name] = share.get(name, 0) + 1
    power = float(cfg.get("rarity_power", 1.0) or 1.0)

    members: Dict[int, RoleMember] = {}
    for src_id, pairs in direct.items():
        for name, base in pairs:
            rarity = 1.0 / (max(1, share.get(name, 1)) ** power)
            candidate = RoleMember(
                concept_id=src_id,
                label=labels.get(src_id, str(src_id)),
                score=base * rarity,
                steps=0,
                relation=name,
            )
            old = members.get(src_id)
            if old is None or candidate.score > old.score:
                members[src_id] = candidate

    # Наследование: потомок получает роль класса со штрафом за шаг IS_A.
    is_a = REL["IS_A"]
    children_of: Dict[int, List[int]] = {}
    for eid in graph.entities:
        for tgt, code, _layer, _weight in graph.synapses_of(eid):
            if code == is_a:
                children_of.setdefault(tgt, []).append(eid)
    decay = float(cfg.get("inheritance_decay", 0.5) or 0.0)
    max_depth = int(cfg.get("max_inheritance_depth", 3) or 0)
    frontier = list(members)
    for _depth in range(max_depth):
        if not frontier:
            break
        nxt: List[int] = []
        for parent in frontier:
            parent_member = members[parent]
            for child in children_of.get(parent, []):
                if child in members:
                    continue
                inherited = RoleMember(
                    concept_id=child,
                    label=labels.get(child, str(child)),
                    score=parent_member.score * decay,
                    steps=parent_member.steps + 1,
                    relation=parent_member.relation,
                )
                if inherited.score <= 0:
                    continue
                members[child] = inherited
                nxt.append(child)
        frontier = nxt

    min_score = float(cfg.get("min_score", 0.0) or 0.0)
    result = [m for m in members.values() if m.score >= min_score]
    result.sort(key=lambda m: (-m.score, m.concept_id))
    if len(result) < 2:
        return result

    # Порог отрыва: лидер должен заметно опережать второго.
    separation = float(cfg.get("min_separation", 0.0) or 0.0)
    if separation > 0:
        best, second = result[0].score, result[1].score
        if best <= 0 or (best - second) < separation * best:
            return []
    return result
