"""ЖАНР ТЕКСТА — языковой признак, а не список предметных слов.

Нужен, чтобы учитель знал, насколько доверять тексту: справочник и
энциклопедия — «textbook»/«encyclopedia» (доверие 0.85–0.9), проза —
«prose» (0.45), прямая речь героя — «character_speech» (0.2).

Признаки — чисто языковые (морфология и разметка):
    * прямая речь и диалог (тире в начале строки, кавычки-ёлочки);
    * имена собственные в середине предложения (заглавные буквы);
    * повествование в прошедшем времени (доля глаголов прош. вр.);
    * «речевые» глаголы говорения/восприятия (сказал, подумал, смотрел).

Ни один признак не является предметным словом: «сказать», «смотреть» —
общая лексика любого языка.
"""
from __future__ import annotations

import re
from typing import Dict

_SPEECH_VERBS = {"сказать", "говорить", "спросить", "ответить", "подумать",
                 "смотреть", "наблюдать", "услышать", "промолвить",
                 "шепнуть", "крикнуть", "говорить"}
_DIALOG_RE = re.compile(r"(^|\n)\s*[—–-]\s+[А-ЯЁA-Z]")
_QUOTE_RE = re.compile(r"«[^»]{3,}»")
_NAME_RE = re.compile(r"(?<=[\s(«|\u0023])[А-ЯЁ][а-яё]{2,}")


def _sentences(text: str):
    return [s.strip() for s in re.split(r"(?<=[.!?…])\s+", text or "")
            if s.strip()]


def features(text: str) -> Dict[str, float]:
    """Доли языковых признаков прозы (0..1)."""
    sents = _sentences(text)
    n = max(1, len(sents))
    dialog = len(_DIALOG_RE.findall(text or ""))
    quotes = len(_QUOTE_RE.findall(text or ""))
    # имена собственные в середине предложения (не первое слово)
    names = 0
    for s in sents:
        body = s[1:]
        names += len(_NAME_RE.findall(body))
    try:
        from pymorphy3 import MorphAnalyzer
        morph = MorphAnalyzer()
    except Exception:
        morph = None
    past = speech = verbs = 0
    if morph is not None:
        for s in sents:
            for w in re.findall(r"[А-Яа-яЁё]+", s.lower()):
                p = morph.parse(w)[0]
                if p.tag.POS in ("VERB", "VERB"):
                    verbs += 1
                    if p.tag.tense == "past":
                        past += 1
                    if p.normal_form in _SPEECH_VERBS:
                        speech += 1
    denom = max(1, verbs)
    return {
        "dialog": round(dialog / n, 3),
        "quotes": round(quotes / n, 3),
        "names": round(names / n, 3),
        "past": round(past / denom, 3),
        "speech": round(speech / denom, 3),
    }


def classify(text: str) -> str:
    """Какой это источник: textbook / prose / character_speech.

    Пороги — долями (язык, не предмет): проза — там, где повествование
    (прошедшее время) и/или диалог/имена собственные заметны.
    """
    f = features(text)
    proza = (0.6 * min(1.0, f["past"]) * 0.5 + min(1.0, f["names"] / 2) * 0.3
             + min(1.0, f["dialog"] + f["quotes"]) * 0.2)
    if f["dialog"] >= 0.15 or f["quotes"] >= 0.15:
        return "character_speech" if f["dialog"] >= 0.15 else "prose"
    if f["names"] >= 0.5 and f["past"] >= 0.3:
        return "prose"
    # мало текста: 3–4 предложения с именем собственным и рассказом в
    # прошедшем времени — уже повествование, а не справочная статья
    if f["names"] > 0 and f["past"] >= 0.25:
        return "prose"
    if proza >= 0.25:
        return "prose"
    return "textbook"
