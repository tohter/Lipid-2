#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lang/ru/speak_answer.py — ГОВОРИЛКА Amanda (русский слой).

Превращает структурный ответ движка в ГРАММАТИЧЕСКИ корректное русское
предложение. Принцип — как в материнском проекте: движок НЕ пишет по-русски,
он отдаёт семантическую структуру; язык живёт ТОЛЬКО здесь (lang/ru/).

Движок (engine/active.py) — чисто числа. Русский текст на выходе строит эта
говорилка: инлектит леммы через pymorphy3, согласует глагол прошедшего
времени с родом субъекта («кошка СЪЕЛА», «канарейка РАЗБОЛТАЛА»).

Вход:  speak_answer(who, what, reason, closeness) — леммы + причина.
Выход: человеческое русское предложение-объяснение.
"""
from typing import Optional

from pymorphy3 import MorphAnalyzer

_M = MorphAnalyzer()

# короткое -> полное (для inflect, как в старой говорилке)
_GRAM = {
    "nom": "nomn", "acc": "accs", "dat": "datv", "gen": "gent",
    "ins": "ablt", "loc": "loct",
    "sg": "sing", "pl": "plur",
    "m": "masc", "f": "femn", "n": "neut",
    "past": "past", "3per": "3per", "pres": "pres", "inf": "INFN",
}


def _infl(lemma: str, grams) -> str:
    """Лемма + короткие граммемы -> словоформа."""
    if not lemma:
        return ""
    full = {_GRAM.get(g, g) for g in grams}
    p = _M.parse(lemma)[0]
    form = p.inflect(full)
    return form.word if form is not None else lemma


def _gender_of(lemma: str) -> Optional[str]:
    """Род существительного: masc/femn/neut/None."""
    p = _M.parse(lemma)[0]
    return p.tag.gender


def _verb_past(lemma: str, gender) -> str:
    """Глагол прошедшего времени, согласованный с родом субъекта."""
    grams = ["past", "sg"]
    if gender:
        grams.append(gender)
    return _infl(lemma, grams)


def _noun_acc(lemma: str) -> str:
    """Существительное в винительном падеже."""
    return _infl(lemma, ["acc", "sg"])


def speak_answer(who: str, what: str, reason: str,
                 old_trust: int = 0, closeness: int = 0) -> str:
    """Собрать объяснение «почему who сожрал(а) what» человеческим текстом.

    reason: 'betrayal' — предательство (по умолчанию); иначе — агрессия.
    """
    g = _gender_of(who)               # род агрессора (кошка -> femn)
    ate = _verb_past("сожрать", g)    # сожрал / сожрала
    who_n = _infl(who, ["nom"])
    what_a = _noun_acc(what)          # канарейка -> канарейку

    if reason == "betrayal":
        bg = _gender_of(what)         # род предателя (канарейка -> femn)
        blabbed = _verb_past("разболтать", bg)  # разболтал / разболтала
        secret = "секрет"
        trust_fall = (" Доверие рухнуло: было %d, стало 0."
                      % old_trust) if old_trust else ""
        close_note = (" Обида близкого оказалась слишком сильной."
                      if closeness else "")
        return ("%s %s %s, потому что %s %s на всю улицу "
                "доверенный ей %s.%s%s"
                % (who_n, ate, what_a, what, blabbed, secret,
                   trust_fall, close_note))

    # агрессия без явного предательства
    return ("%s %s %s: у неё накопилась сильная злость."
            % (who_n, ate, what_a))
