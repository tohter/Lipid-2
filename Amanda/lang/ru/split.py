#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lang/ru/split.py — РАЗДЕЛЯЛКА история/вопрос (русский слой).

Перенесена из материнского проекта (brain/splitter.py). Если в одно поле
пришёл смешанный блок — повествование + вопрос («почему кошка сожрала
канарейку?») — движок сначала прогоняет историю через тики, потом отвечает
на вопрос по пополненному миру.

Признак вопроса: предложение кончается на «?» ИЛИ начинается вопросительным
маркером (почему/зачем/что/кто/как/когда/...). Честная граница: если смеси
нет — история и вопрос не разделяются.
"""
import re
from typing import List, Tuple

_SENT_RE = re.compile(r"[^.!?…]+[.!?…]*")

_QUESTION_STARTERS = frozenset({
    "почему", "зачем", "что", "кто", "когда", "как", "где", "куда",
    "откуда", "какой", "какая", "какие", "какое", "каков", "какова",
    "кем", "кому", "чей", "чья", "чьё", "сколько", "можно", "может",
    "могут", "существует", "есть", "правда", "верно", "неужели",
})


def _split_sentences_keep(text: str) -> List[str]:
    return [s.strip() for s in _SENT_RE.findall(text or "")
            if len(s.strip()) >= 2]


def _is_question(sentence: str) -> bool:
    s = sentence.strip()
    if not s:
        return False
    if s.endswith("?"):
        return True
    first = s.lower().split()[0].strip(".,!?:;\"\'()[]{}")
    if first not in _QUESTION_STARTERS:
        return False
    # Без «?» вопросительное слово в начале сложного предложения — это
    # придаточное («Когда человек долго не курит, уровень падает…»), а не
    # вопрос. Вопрос без «?» — короткая фраза без запятой («что такое никотин»).
    return "," not in s


def split_hist_question(text: str) -> Tuple[str, List[str]]:
    """Вход -> (история, [вопросы]). Разделяем ТОЛЬКО при реальной смеси."""
    sentences = _split_sentences_keep(text)
    if len(sentences) < 2:
        return "", []
    history_parts, questions = [], []
    for s in sentences:
        (questions if _is_question(s) else history_parts).append(s)
    if not history_parts or not questions:
        return "", []

    def _punct(s: str, end: str) -> str:
        s = s.strip()
        if not s:
            return ""
        return s if s[-1] in ".!?…;" else s + end

    history = " ".join(_punct(p, ".") for p in history_parts).strip()
    questions = [q if q.endswith("?") else q + "?" for q in questions]
    return history, questions
