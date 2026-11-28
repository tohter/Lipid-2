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
    variants = base.get("variants", {}) # лемма-вариант -> каноническая лемма
    mood_words = base.get("mood_words", {})  # наречие-настроение -> id (весело, грустно)
    synonyms = base.get("synonyms", {})      # синоним -> канон.лемма (кошка/мурлыка)
    parents = base.get("parents", {})        # категория -> [леммы-потомки] (птица/канарейка)
    events: List[dict] = []

    # известные в истории сущности (леммы-субъекты) — для контекстного спуска
    # «категория -> потомок» (птичка/птица -> единственная птица в рассказе).
    known_lemmas = set()
    for sent in split_sentences(text):
        for t in _words(sent):
            lem = _tag(t)["lemma"]
            if lem in eid:
                known_lemmas.add(lem)
            elif synonyms.get(lem) in eid:
                known_lemmas.add(synonyms[lem])

    def _canon(lem: str) -> str:
        """Сводит лемму к канонической из базы (видовые пары и т.п.)."""
        if lem in eid:
            return lem
        return variants.get(lem, lem)

    def _resolve(lem: str) -> int:
        """Лемма -> id сущности. Цепочка: прямой -> синоним -> категория.
        Слово-родитель («птица») или его синоним («птичка») спускается к
        единственному потомку среди известных в истории (канарейка); при
        неоднозначности/отсутствии остаётся на категории или не распознаётся."""
        canon = lem if lem in eid else synonyms.get(lem)
        if canon not in eid:
            return 0
        kids = set(parents.get(canon, [])) & known_lemmas
        if kids and len(kids) == 1:
            return eid[list(kids)[0]]
        return eid[canon]

    for sent in split_sentences(text):
        toks = [_tag(w) for w in _words(sent)]
        if not toks:
            continue

        # ── ищем глаголы ──────────────────────────────────────────────
        verbs = [t for t in toks if t["pos"] in _VERB_POS]
        if not verbs:
            continue                      # нет глагола — не событие

        # Отрицание должно относиться к конкретному глаголу, а не ко всему
        # предложению. Маркеры передаются данными из базы.
        negation_markers = set(base.get(
            "negation_markers", {"не", "никто", "ни", "никому"}))
        public_keywords = base.get("public_keywords", _PUBLIC_PREFIXES)
        audience_id = int(any(k in sent.lower() for k in public_keywords))

        # ── для каждого глагола: субъект = ближайшее сущ. (им.) перед ним ────
        # предмет доверия (по всему предложению): слово с key_box
        about = None
        for t in toks:
            if t["lemma"] in key_box_words:
                about = t["lemma"]
                break

        # настроение (наречия-эмоции: весело/грустно) — привязка к СВОЕМУ
        # глаголу, по одному разу. Наречие вешается на БЛИЖАЙШИЙ глагол:
        # «жили дружно, играли весело» -> «весело» только к «играли».
        # Наречие НЕ размазывается по всему предложению (иначе «жила» тоже
        # получило бы +настроение за «весело», что противоречит модели: жить
        # вместе влияет только на близость, а не на настроение).
        verb_mood = {id(v): [] for v in verbs}
        for t in toks:
            if t["lemma"] not in mood_words:
                continue
            mi = toks.index(t)
            # ближайший глагол по позиции токена
            nearest = min(verbs,
                          key=lambda v: abs(toks.index(v) - mi))
            verb_mood[id(nearest)].append(mood_words[t["lemma"]])

        for v in verbs:
            vlem = v["lemma"]
            canon = _canon(vlem)
            if canon not in eid:
                continue            # глагол вне базы — пропускаем
            vlem = canon
            vi = toks.index(v)
            negated = vi > 0 and toks[vi - 1]["lemma"] in negation_markers

            # субъект: ВСЕ им. сущ. в им.падеже ПЕРЕД глаголом
            # (поддержка координации «и»: «кошка и канарейка жили» -> оба)
            pre_idxs = [i for i in range(vi)
                        if toks[i]["pos"] in _NOUN_POS
                        and toks[i]["case"] == "nomn"]
            pre = [toks[i] for i in pre_idxs]
            anim_pre = [p for p in pre if p["animacy"] == "anim"] or pre
            if len(pre_idxs) >= 2:
                joined = any(t["lemma"] == "и"
                             for t in toks[pre_idxs[0]:pre_idxs[-1]])
            else:
                joined = False
            subjects = [p["lemma"] for p in anim_pre
                        if _resolve(p["lemma"])]  # синонимы и категории
            if not subjects:
                continue            # субъект не знаем — не выдумываем
            if not joined:
                subjects = subjects[-1:]   # только ближайший (прежнее поведение)

            # получатель: сущ. в твор.падеже после предлога «с»
            recipient = None
            for k in range(vi + 1, len(toks)):
                if (k > 0 and toks[k - 1]["lemma"] == _COMP_PREP
                        and toks[k]["pos"] in _NOUN_POS
                        and toks[k]["case"] == "ablt"):
                    recipient = toks[k]["lemma"]
                    break
            # анафора: «с ней / с ним / с нею» -> последнее анимированное сущ.
            if recipient is None:
                # «с ней» может стоять как ПОСЛЕ, так и ПЕРЕД глаголом
                for window in (range(vi + 1, len(toks)),
                               range(0, vi)):
                    for k in window:
                        if (k > 0 and toks[k - 1]["lemma"] == _COMP_PREP
                                and toks[k]["pos"] == "NPRO"):
                            for t2 in reversed(toks[:vi]):
                                if (t2["pos"] in _NOUN_POS
                                        and t2["animacy"] == "anim"):
                                    recipient = t2["lemma"]
                                    break
                            break
                    if recipient is not None:
                        break

            # дательный получатель «кому»: доверила канарейке, вверил ежу
            # (одушевлённое сущ. в дат.падеже, после глагола; fallback после
            # «с+твор.» и анафоры)
            if recipient is None:
                for k in range(vi + 1, len(toks)):
                    if (toks[k]["pos"] in _NOUN_POS
                            and toks[k]["case"] == "datv"
                            and toks[k]["animacy"] == "anim"):
                        recipient = toks[k]["lemma"]
                        break

            # объект: ближайшее сущ. в винительном падеже ПОСЛЕ глагола
            obj = None
            for k in range(vi + 1, len(toks)):
                if (toks[k]["pos"] in _NOUN_POS
                        and toks[k]["case"] == "accs"):
                    obj = toks[k]["lemma"]
                    break

            # событие НА КАЖДОГО участника при координации «и»
            for subject in subjects:
                ev = {
                    "subject": _resolve(subject),   # синоним/категория
                    "action": eid[vlem],
                    "verb_word": v["word"],  # сырая форма глагола
                    "obj": _resolve(obj) if obj else 0,
                    "recipient": _resolve(recipient) if recipient else 0,
                    "about": eid.get(about, 0) if about else 0,
                    "audience_id": audience_id,
                    "mood": list(verb_mood.get(id(v), [])),
                    "text": sent,
                    "negated": negated,
                }
                events.append(ev)

    return events


# ── определение флага аудитории (private/public) для движка ─────────────
def is_public(text: str) -> bool:
    return any(p in text.lower() for p in _PUBLIC_PREFIXES)

# ── леммы слов текста (для поиска сущностей в вопросе) ─────────────────
def lemmas_of(text: str) -> set:
    """Множество лемм всех слов текста (для вопроса/запроса)."""
    return {_tag(w)["lemma"] for w in _words(text) if _tag(w)["lemma"]}
