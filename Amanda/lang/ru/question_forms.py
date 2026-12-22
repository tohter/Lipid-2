#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Классификация формы вопроса по маркерам (языковый слой).

Видение пользователя: учитель задаёт разные формы вопросов — «что
такое X?», «кто такой X?», «сколько времени можно X сделать?»,
«что вызвало X?», «можешь объяснить X?», «найди связь между X и Y?» и
т.п. Движок не знает предметных слов: маркеры вопроса — это языковые
высказывания, ответы строятся из данных базы (description, рёбра).

Возвращаемый вид:
  "definition"  — «что такое X?», «кто такой X?», «что это X?»
  "explain"    — «можешь объяснить X?», «объясни X?»
  "property"    — вопросы о количестве/времени: «сколько ... X?»,
                   «на сколько ... X?», «максимальное время X?»,
                   «какое время ... X?», «когда X?»
  "cause"       — «что вызвало X?», «что было причиной X?»
  "find_relation" — «найди связь между X и Y?», «попробуй найти связь X и Y»

None — форма не распознана (это прежнее поведение: почему/зачем и т.п.).
"""
from __future__ import annotations

import re

# Маркеры форм (языковые высказывания, не предметные слова).
_DEFINITION_MARKERS = ("что такое", "что это", "кто такой", "кто это")
_EXPLAIN_MARKERS = ("объяснить", "объясни", "объясните")
_CAUSE_MARKERS = ("что вызвало", "что было причиной", "что послужило причиной")
_FIND_RELATION_MARKERS = ("найти связь", "найди связь",
                          "найти, что связано", "найди, что связано")
# Вопросы о количестве/времени (слова-маркеры перед темой).
_QUANTITY_RE = re.compile(
    r"\b(сколько|на сколько|максимальное время|какое время|каково время|"
    r"какая длительность)\b")
_WHEN_RE = re.compile(r"\bкогда\b")


def classify_question(qtext: str) -> str | None:
    """Классификация формы вопроса. None — форма не распознана."""
    if not qtext:
        return None
    low = (qtext or "").lower()
    # Длинные (специфичные) маркеры — раньше общего «что ...».
    if any(m in low for m in _CAUSE_MARKERS):
        return "cause"
    if any(m in low for m in _FIND_RELATION_MARKERS):
        return "find_relation"
    for m in _DEFINITION_MARKERS:
        if m in low:
            return "definition"
    if any(m in low for m in _EXPLAIN_MARKERS):
        return "explain"
    if low.startswith("что "):
        return "definition"
    if _QUANTITY_RE.search(low) or _WHEN_RE.search(low):
        return "property"
    return None
