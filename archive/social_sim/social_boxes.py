"""
brain/social_boxes.py — ЯЩИКИ (активные семантические контуры).

ЧТО ЭТО
-------
Ящик — активный семантический контур (модель хозяина). Понятие («Доверие»,
«Целостность») держит набор глаголов с НАПРАВЛЕННОСТЬЮ и шагом. Движок читает
ящик как ДАННЫЕ (data/social/concepts.json) и по глаголу события пошагово
меняет ЖИВОЕ состояние между парой сущностей. Направленность живёт в
симуляторе: ребро relations[(A,B)] — доверие именно A к B.

МОДЕЛЬ ХОЗЯИНА (зафиксирована 2026-11-23):
  • ДОВЕРИЕ ЗАСЛУЖИТЬ ТРУДНО  — raise-глаголы дают МАЛЫЕ положительные шаги;
  • ОБРУШИТЬ В ОДИН МИГ       — lower-глаголы дают РЕЗКИЕ отрицательные шаги;
  • ПРЕДАТЕЛЬСТВО = ОБНУЛЕНИЕ — betray-глагол обнуляет состояние до 0;
  • шкала ЦЕЛОЧИСЛЕННАЯ 0..255 (как эмоции MAX_EMOTION=255);
  • ящик = ДАННЫЕ, не код (учитель при обучении разносит глаголы по ящикам).

ПРИОРИТЕТ РОЛЕЙ
---------------
Один глагол может быть в нескольких ролях (напр. «разболтать» и lower, и
betray). При пересечении побеждает более сильное действие:
    betray > lower > raise
(предательство важнее понижения, понижение важнее повышения).

ЗАМОК ЭКСПЕРТА
--------------
В КОДЕ НЕТ закрытых лексиконов ящиков: глаголы и шаги живут ТОЛЬКО в
data/social/concepts.json. Движок только читает их. Новой лемме место в
данных, а не в коде.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Dict, Optional, Tuple

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# Шкала ящиков: целочисленная 0..255 (решение хозяина, как эмоции MAX_EMOTION).
BOX_MAX = 255
BOX_MIN = 0

_CONCEPTS_FILE = os.path.join(_ROOT, "data", "social", "concepts.json")


def _load_raw_concepts(path: Optional[str] = None) -> Dict:
    """Прочитать ящики из данных (concepts.json).

    Если файла нет — пустой словарь: движок честно откажется повышать/ронять
    доверие, а не выдумает шаги. Структура файла:
        { "Понятие": { "raise": {глагол: шаг},
                       "lower": {глагол: шаг},
                       "betray": {глагол: шаг} } }
    Служебные ключи ("_comment", "_comment_*") пропускаются.
    """
    path = path or _CONCEPTS_FILE
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    out: Dict = {}
    for concept, body in data.items():
        if str(concept).startswith("_"):
            continue  # служебные ключи файла не понятия
        if not isinstance(body, dict):
            continue
        out[concept] = body
    return out


_CONCEPTS = _load_raw_concepts()


def _role_priority() -> Tuple[str, ...]:
    """Порядок приоритета ролей: betray сильнее lower, lower сильнее raise."""
    return ("betray", "lower", "raise")


def resolve_role(concept: str, verb: str) -> Tuple[Optional[str], int]:
    """Роль и шаг глагола в ящике concept (приоритет betray > lower > raise).

    Возвращает (role, step): role в {"raise","lower","betray"} либо None, если
    глагола в ящике нет; step — шаг из данных (betray обычно -255). Один глагол
    в нескольких ролях — побеждает сильнейшая по приоритету.
    """
    body = _CONCEPTS.get(concept)
    if not isinstance(body, dict):
        return None, 0
    for role in _role_priority():
        table = body.get(role)
        if isinstance(table, dict) and verb in table:
            return role, int(table[verb])
    return None, 0


def has_concept(concept: str) -> bool:
    """Есть ли понятие-ящик в данных."""
    return concept in _CONCEPTS


def apply_step(trust: int, role: Optional[str], step: int,
               low: int = BOX_MIN, high: int = BOX_MAX) -> int:
    """
    Применить шаг роли к текущему состоянию доверия (целочисленная шкала).

      betray -> 0                    (полное обнуление — предательство);
      lower  -> max(low, trust+step) (резкое понижение, но не ниже 0);
      raise  -> min(high, trust+step)(малое повышение, но не выше 255);
      None/0 -> trust без изменений.
    Числа целые, никакого float-дрейфа: 0..255 живёт как в эмоциях.
    """
    if role == "betray":
        return low
    if role == "lower":
        return max(low, int(trust) + int(step))
    if role == "raise":
        return min(high, int(trust) + int(step))
    return int(trust)


def trust_by_verb(concept: str, verb: str, trust: int = 0) -> int:
    """Удобная обёртка: разрешить глагол в ящике и применить к состоянию.

    Используется там, где нужен один вызов: новое = trust_by_verb("Доверие",
    глагол, текущее). Если глагола в ящике нет — состояние НЕ меняется.
    """
    role, step = resolve_role(concept, verb)
    return apply_step(trust, role, step)