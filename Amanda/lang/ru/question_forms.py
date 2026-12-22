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
  "cases"       — вопросы о перечне случаев: «в каких случаях ...?»,
                   «в каком случае ...?»
  "cause"       — «что вызвало X?», «что было причиной X?»
  "find_relation" — «найди связь между X и Y?», «попробуй найти связь X и Y»

None — форма не распознана (это прежнее поведение: почему/зачем и т.п.).
"""
from __future__ import annotations

import re

# Маркеры форм (языковые высказывания, не предметные слова).
_DEFINITION_MARKERS = ("что такое", "что это", "кто такой", "кто это")
_MEANING_MARKERS = ("что означает", "что значит")
_EXPLAIN_MARKERS = ("объяснить", "объясни", "объясните")
_CAUSE_MARKERS = ("что вызвало", "что было причиной", "что послужило причиной")
_FIND_RELATION_MARKERS = ("найти связь", "найди связь",
                          "найти, что связано", "найди, что связано")
# Вопросы-разрешения: «можно ли …?», «можно …?», «разрешено ли …?»
_PERMISSION_STARTS = ("можно", "разрешено", "разрешается",
                      "допускается", "дозволено")
# Вопросы о количестве/времени (слова-маркеры перед темой).
_QUANTITY_RE = re.compile(
    r"\b(сколько|на сколько|максимальное время|какое время|каково время|"
    r"какая длительность)\b")
_WHEN_RE = re.compile(r"\bкогда\b")
# Вопросы о перечне случаев: «в каких случаях …?», «в каком случае …?».
# Языковая рамка (как «сколько»/«когда»), не предметное слово: список
# случаев берётся из данных базы (поле cases карточки субъекта).
_CASES_RE = re.compile(r"\bв\s+каких\s+случаях\b|\bв\s+каком\s+случае\b")
# Единицы времени/количества для извлечения фрагмента-ответа из определения.
# Явные словоформы (а не \w*), чтобы «час» не ловил «часть/частный» и т.п.
_UNIT = (
    r"(?:минут(?:а|ы|у|ой)?|час(?:а|ов|у|ам|ах)?|секунд(?:а|ы|у|ой)?|"
    r"сут(?:ки|ок|кам|ках)?|день|дня|дней|дню|днями|"
    r"недел(?:я|и|ю|ь)|месяц(?:а|ев|у|ам|ах)?|год(?:а|ов|у|ам|ах)?|"
    r"лет|раз(?:а|ов)?)"
)
_UNIT_RE = re.compile(r"\b" + _UNIT + r"\b", re.I)
_PROP_PREP_RE = re.compile(
    r"((?:на\s+время|на\s+срок|не\s+более|не\s+менее|более|менее|"
    r"около|свыше|до|за|через|в\s+течение)\s+[^,;]*?" + _UNIT + r")",
    re.I)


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
    if any(m in low for m in _MEANING_MARKERS):
        return "meaning"
    for m in _DEFINITION_MARKERS:
        if m in low:
            return "definition"
    if any(m in low for m in _EXPLAIN_MARKERS):
        return "explain"
    if low.startswith("что "):
        return "definition"
    first = low.lstrip().split()[0] if low.strip() else ""
    if first in _PERMISSION_STARTS or "можно ли" in low:
        return "permission"
    if _CASES_RE.search(low):
        return "cases"
    if _QUANTITY_RE.search(low) or _WHEN_RE.search(low):
        return "property"
    return None


def property_fragment(description: str) -> str | None:
    """Выделить из определения фрагмент-ответ про время/количество.

    «... на время до 5 минут, а также на большее, ...» → «на время до 5 минут».
    Сначала — фраза с предлогом и единицей времени; иначе — сегмент
    определения с числом/единицей времени. None — если в определении
    такого фрагмента нет.
    """
    if not description:
        return None
    for seg in re.split(r"[,;]", description):
        seg = seg.strip()
        if not seg:
            continue
        if not (_UNIT_RE.search(seg) and (re.search(r"\d", seg)
                                          or _UNIT_RE.search(seg))):
            continue
        m = _PROP_PREP_RE.search(seg)
        if m:
            return m.group(1).strip()
        return seg
    return None
