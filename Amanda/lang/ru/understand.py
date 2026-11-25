#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lang/ru/understand.py — ЯЗЫКОВОЙ ДВИЖОК: русский текст -> события ядра.

Это ОТДЕЛЬНЫЙ языковой слой Amanda (по решению хозяина: русский язык живёт
здесь, ядро слов не знает). Лемматизация — pymorphy3; роли — по предлогу и
падежу (как в lang/ru/parser.py материнского проекта: «с»+твор. -> соучастник,
«по секрету» -> приватно, «на всю улицу» -> публично). Ядро получает готовые
события в числах через кодек.

ГЛАВНЫЙ ЗАКОН: ложная связь хуже отсутствующей. Если предложение не понято
(нет глагола / нет субъекта) — событие не выдумываем.

Вход:  строка русского текста + база Amanda (лемма -> id, карточки).
Выход: список событий {subject:int, action:int, obj:int, recipient:int,
                        about:int, text:str, negated:bool} для движка.
"""
from typing import Dict, List, Optional

from pymorphy3 import MorphAnalyzer

_MORPH = MorphAnalyzer()

# ролевые предлоги (зеркально говорилке/понималке материнского проекта)
_COMP_PREP = "с"        # «с канарейкой» — соучастник (твор.)

# ключевые слова аудитории (private/public) — из базы, но префиксы здесь
_PUBLIC_PREFIXES = ("на всю", "всем", "всему", "на улицу", "на всю улицу")
_PRIVATE_PREFIXES = ("по секрету", "шепотом", "только тебе", "по секрету,")

_VERB_POS = {"VERB", "INFN", "PRTF", "GRND", "PRTS"}
_NOUN_POS = {"NOUN", "NPRO", "Name"}
_ANIM_CASES = {"nomn", "gent", "datv", "accs", "ablt"}


def _tag(word: str) -> dict:
    t = _MORPH.parse(word)[0]
    return {
        "word": word,
        "lemma": t.normal_form,
        "pos": t.tag.POS,
        "case": t.tag.case,
        "animacy": t.tag.animacy,
    }


def _words(text: str) -> List[str]:
    out = []
    for w in text.replace("—", " ").split():
        w = w.strip(".,!?;:«»\"'()…")
        if w:
            out.append(w)
    return out


def split_sentences(text: str) -> List[str]:
    """Разбивает текст на предложения по .!?…"""
    import re
    parts = re.split(r"[.!?…]+", text)
    return [p.strip() for p in parts if p.strip()]


def understand(text: str, base: Dict) -> List[dict]:
    """Русский текст -> список событий (в числах через базу)."""
    eid = base.get("eid", {})          # лемма -> id
    key_box_words = set(base.get("key_box_words", []))  # секрет, тайна
    comm_verbs = set(base.get("comm_verbs", []))        # поделиться, рассказать...
    events: List[dict] = []

    for sent in split_sentences(text):
        toks = [_tag(w) for w in _words(sent)]
        if not toks:
            continue

        # ── ищем глаголы ──────────────────────────────────────────────
        verbs = [t for t in toks if t["pos"] in _VERB_POS]
        if not verbs:
            continue                      # нет глагола — не событие

        # ── субъект: первое одушевлённое существительное (им. падеж) ──
        subject = None
        for t in toks:
            if t["pos"] in _NOUN_POS and t["case"] == "nomn" and t["animacy"] == "anim":
                subject = t["lemma"]
                break
        # если нет одушевлённого в им. — берём первое существительное им.падежа
        if subject is None:
            for t in toks:
                if t["pos"] in _NOUN_POS and t["case"] == "nomn":
                    subject = t["lemma"]
                    break
        if subject is None or subject not in eid:
            continue                      # субъект не знаем — не выдумываем

        # ── объект/соучастник: после предлога «с» в твор. падеже ─────
        recipient = None
        for i, t in enumerate(toks):
            if (i > 0 and toks[i - 1]["lemma"] == _COMP_PREP
                    and t["pos"] in _NOUN_POS and t["case"] == "ablt"):
                recipient = t["lemma"]
                break
        # ── предмет доверия: слово с key_box (секрет/тайна) ──────────
        about = None
        for t in toks:
            if t["lemma"] in key_box_words:
                about = t["lemma"]
                break

        # ── отрицание в ТЕКУЩЕМ предложении ────────────────────────────
        negated = any(t["lemma"] in ("не", "никто", "ни", "никому")
                      for t in toks)

        for v in verbs:
            vlem = v["lemma"]
            if vlem not in eid:
                continue                  # глагол вне базы — пропускаем
            ev = {
                "subject": eid.get(subject, 0),
                "action": eid[vlem],
                "obj": eid.get(recipient, 0) if recipient else 0,
                "recipient": eid.get(recipient, 0) if recipient else 0,
                "about": eid.get(about, 0) if about else 0,
                "text": sent,
                "negated": negated,
            }
            events.append(ev)

    return events


# ── определение флага аудитории (private/public) для движка ─────────────
def is_public(text: str) -> bool:
    return any(p in text.lower() for p in _PUBLIC_PREFIXES)