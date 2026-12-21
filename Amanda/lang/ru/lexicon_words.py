# -*- coding: utf-8 -*-
"""СЛОВА ЛЕКСИКОНА (учительский слой источников).

Аудит §30: из `teachers/lexicon.py` вынесены русские служебные слова и
разметка примеров Викисловаря. Это язык/формат источника, а не предметные
знания: место им — `lang/ru/`, код источника слов не хранит.
"""
from __future__ import annotations

import re

#: Глаголы-связки, которые не считаются знаменательными словами.
COPULA_VERBS = ("быть", "есть", "стать", "являться")

#: Корень языковой пометы восприятия в именах смыслов RuWordNet
#: («ВИДЕТЬ, ВОСПРИНИМАТЬ ЗРЕНИЕМ»).
PERCEPTION_MARKER = "восприним"

#: Шаблоны примеров Викисловаря (служебная разметка, не предметные слова).
WIKT_EXAMPLE_TEMPLATE_RE = re.compile(r"\{\{пример[^{}]*\}\}")
WIKT_EXAMPLE_FIELD_RE = re.compile(r"\{\{пример\|[^{}]*\}\}")
WIKT_EXAMPLE_SPLIT_RE = re.compile(r"\{\{пример")

__all__ = [
    "COPULA_VERBS", "PERCEPTION_MARKER",
    "WIKT_EXAMPLE_TEMPLATE_RE", "WIKT_EXAMPLE_FIELD_RE",
    "WIKT_EXAMPLE_SPLIT_RE",
]
