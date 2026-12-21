# -*- coding: utf-8 -*-
"""СЛОВА ДУМАЛКИ «ПОЧЕМУ» — языковые маркеры и шаблоны вывода.

Аудит §30: из `lang/ru/think_why.py` вынесены русские слова и шаблоны
фразы ответа, чтобы думалка была чистой механикой над графом, а язык жил
в отдельном ресурсе.
"""
from __future__ import annotations

#: Вопрос-«почему» (маркер вопроса, не предметное слово).
WHY_WORD = "почему"

#: Глаголы изменения для вывода по card.trend.
CHANGE_VERB_RISE = "растёт"
CHANGE_VERB_FALL = "падает"

#: Оценочные слова вопроса («почему <A> плохо/хорошо?»).
EVAL_BAD = frozenset({"плохо", "вредно", "опасно", "губительно", "неверно"})
EVAL_GOOD = frozenset({"хорошо", "полезно", "важно", "верно", "правильно"})

#: Предикаты последствия изменения.
PRED_DECREASE = "уменьшает"
PRED_INCREASE = "увеличивает"

#: Шаблоны фразы ответа (только имена из базы).
ANSWER_CAUSE_CHANGE_FMT = "%s %s из-за %s"
ANSWER_CAUSE_AGENT_FMT = "%s: %s %s"
ANSWER_CAUSE_LINK_FMT = "потому что %s %s %s"
ANSWER_PREVENTS_FMT = "потому что %s запрещает %s"
CONDITION_SUFFIX_FMT = " (при условии: %s)"

#: Родительный предлог для DEPENDS_ON («зависит от …»).
DEPENDS_PREP = "от "

__all__ = [
    "WHY_WORD", "CHANGE_VERB_RISE", "CHANGE_VERB_FALL",
    "EVAL_BAD", "EVAL_GOOD", "PRED_DECREASE", "PRED_INCREASE",
    "ANSWER_CAUSE_CHANGE_FMT", "ANSWER_CAUSE_AGENT_FMT",
    "ANSWER_CAUSE_LINK_FMT", "ANSWER_PREVENTS_FMT",
    "CONDITION_SUFFIX_FMT", "DEPENDS_PREP",
]
