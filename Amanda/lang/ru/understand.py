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
import re
from typing import Dict, List, Optional

from pymorphy3 import MorphAnalyzer

_MORPH = MorphAnalyzer()

# ролевые предлоги — ЕДИНСТВЕННЫЙ источник правды в `lang/ru/prepositions.py`
# (аудит 19.12.2026, R3: было 5 копий). Фолбэк-дубликата больше нет:
# при сбое импорта лучше упасть, чем молча жить со своей копией.
from lang.ru.prepositions import (PREPOSITIONS as _PREPOSITIONS,
                                   PREPOSITIONS_ONLY as _PREPOSITIONS_ONLY)
from lang.ru import frames as _frames

_COMP_PREP = "с"        # «с канарейкой» — соучастник (твор.)

# ключевые слова аудитории (private/public) — из базы, но префиксы здесь
_PUBLIC_PREFIXES = ("на всю", "всем", "всему", "на улицу", "на всю улицу")
_PRIVATE_PREFIXES = ("по секрету", "шепотом", "только тебе", "по секрету,")

_VERB_POS = {"VERB", "INFN", "PRTF", "GRND", "PRTS"}
_NOUN_POS = {"NOUN", "NPRO", "Name"}
_ANIM_CASES = {"nomn", "gent", "datv", "accs", "ablt"}

# личные местоимения: лемма -> (род, число). «они» — число, род не важен.
_PRONOUNS = {
    "он": ("masc", "sing"),
    "она": ("femn", "sing"),
    "оно": ("neut", "sing"),
    "они": (None, "plur"),
}


def _tag(word: str) -> dict:
    parses = _MORPH.parse(word)
    t = parses[0]
    cases = {p.tag.case for p in parses[:4]
             if p.tag.POS in _NOUN_POS and p.tag.case}
    if t.tag.case:
        cases.add(t.tag.case)
    return {
        "word": word,
        "lemma": t.normal_form,
        "pos": str(t.tag.POS) if t.tag.POS else None,
        "case": t.tag.case,
        "cases": cases,
        "animacy": t.tag.animacy,
        # род/число — для анафоры-местоимений («он» -> «никотин»)
        "gender": t.tag.gender,
        "number": t.tag.number,
        # местоименное прилагательное и его «тотальность» (весь/каждый):
        # «на всю улицу» — всеобщность без списка слов-меток.
        "apro": "Apro" in t.tag.grammemes,
        "subx": "Subx" in t.tag.grammemes,
        # частица отрицания (не/ни) — грамматика, а не список предметных слов
        "prcl": "PRCL" in t.tag.grammemes,
    }


def _has_case(tok: dict, case: str) -> bool:
    """Есть ли у токена разбор в падеже `case` (омонимия им./вин.)."""
    return tok.get("case") == case or case in (tok.get("cases") or set())


def _words(text: str) -> List[str]:
    out = []
    for w in text.replace("—", " ").split():
        w = w.strip(".,!?;:«»\"'()…")
        if w:
            out.append(w)
    return out


def split_sentences(text: str) -> List[str]:
    """Разбивает текст на предложения по .!?… и переносам строк.

    Заголовок без точки («Курение и зависимость») — отдельная строка,
    иначе он склеивался со следующим предложением и его слова становились
    подлежащими чужого глагола.
    """
    parts = re.split(r"[.!?…\n]+", text)
    return [p.strip() for p in parts if p.strip()]


# ── токенизация с пунктуацией (границы клауз и деепричастных оборотов) ──
_TOKEN_RE = re.compile(
    r"[А-Яа-яЁёA-Za-z0-9]+(?:-[А-Яа-яЁёA-Za-z0-9]+)?|[.,!?;:()—–]")
_PUNCT_WORDS = frozenset(".,!?;:()—–")
#: Подчинительные/сочинительные союзы и относительные местоимения:
#: начинают новую клаузу (подлежащее ищется в своей клаузе).
_CLAUSE_CONJ = frozenset({
    "когда", "пока", "потому", "что", "чтобы", "если", "хотя", "чем",
    "а", "но", "однако", "зато", "или", "либо", "поскольку", "будто",
    "который", "которая", "которое", "которые",
})
_COORD_WORDS = frozenset({"и", "а", "но", "однако", "зато", "или", "либо"})
#: Притяжательные местоимения — не подлежащее (грамматика).
_POSSESSIVE_PRONOUNS = frozenset({
    "их", "его", "её", "ее", "свой", "своя", "своё", "свое", "свои",
    "наш", "наши", "ваш", "ваши", "мой", "моя", "мои",
})


def _punct_token(raw: str) -> dict:
    return {"word": raw, "lemma": raw, "pos": "PUNCT", "case": None,
            "cases": set(), "animacy": None, "gender": None,
            "number": None, "apro": False, "subx": False, "prcl": False,
            "raw": raw}


def _tokens_of(sentence: str) -> List[dict]:
    """Токены предложения: слова с морфологией + знаки препинания.

    Пунктуация сохраняется как отдельные токены: без неё нельзя отделить
    клаузу, деепричастный оборот и вставку в скобках.
    """
    out: List[dict] = []
    for m in _TOKEN_RE.finditer(sentence):
        raw = m.group(0)
        if raw in _PUNCT_WORDS:
            out.append(_punct_token(raw))
            continue
        tok = _tag(raw)
        tok["raw"] = raw
        # «который» pymorphy помечает прилагательным, но в придаточном это
        # относительное местоимение-подлежащее.
        if tok["lemma"] in ("который", "которая", "которое", "которые"):
            tok["pos"] = "NPRO"
            tok["rel_pronoun"] = True
            if tok["case"]:
                tok.setdefault("cases", set()).add(tok["case"])
        out.append(tok)
    return out


def _paren_depths(toks: List[dict]) -> List[int]:
    """Глубина скобок для каждого токена (вставка в скобках = глубина > 0)."""
    depths: List[int] = []
    d = 0
    for t in toks:
        raw = t.get("word") or ""
        if raw == "(":
            d += 1
            depths.append(d)
        elif raw == ")":
            depths.append(d)
            d = max(0, d - 1)
        else:
            depths.append(d)
    return depths


def _atomic_chunks(toks: List[dict]) -> List[tuple]:
    """Клаузы-заготовки: разрезаны по пунктуации и подчинительным союзам."""
    chunks: List[tuple] = []
    start = None
    for i, t in enumerate(toks):
        if t["pos"] == "PUNCT":
            if start is not None and i > start:
                chunks.append((start, i))
            start = None
            continue
        is_boundary = (
            t.get("rel_pronoun")
            or (t.get("lemma") in _CLAUSE_CONJ
                and t["pos"] not in ("NOUN", "NPRO", "Name"))
        )
        if is_boundary:
            if start is not None and i > start:
                chunks.append((start, i))
            start = i
            continue
        if start is None:
            start = i
    if start is not None and start < len(toks):
        chunks.append((start, len(toks)))
    return chunks


def _prep_before(toks: List[dict], idx: int, floor: int) -> bool:
    """Перед существительным (через прилагательные) стоит предлог?"""
    j = idx - 1
    while j >= floor:
        t = toks[j]
        if t["pos"] in ("ADJF", "ADJS", "PRTF", "PRTS", "NUMR", "COMP"):
            j -= 1
            continue
        if t.get("lemma") in ("весь", "вся", "всё", "все", "этот", "эта",
                              "это", "эти", "такой", "такая", "такое",
                              "такие", "свой", "своя", "своё", "свои",
                              "мой", "моя", "мои", "наш", "наши", "ваш",
                              "ваши", "его", "её", "ее", "их"):
            j -= 1
            continue
        break
    return j >= floor and toks[j].get("lemma") in _PREPOSITIONS_ONLY


def _matches_pron(cand: dict, want_g, want_n) -> bool:
    """Совпадает ли род/число кандидата с местоимением."""
    cg, cn = cand.get("gender"), cand.get("number")
    if want_n and cn and cn != want_n:
        return False
    if want_g and cg and cg != want_g:
        return False
    return True


def _verb_allows_post_subject(tok: dict, canon: str) -> bool:
    """Может ли подлежащее стоять ПОСЛЕ глагола.

    В русском это возвратный/непереходный глагол («в дыме содержится
    никотин», «появляется тяга», «уровень падает»). Переходный глагол
    («содержит никотин») имеет после себя объект, а не подлежащее.
    """
    raw = (tok.get("raw") or tok.get("word") or "").lower()
    if raw.endswith(("ся", "сь")):
        return True
    if _frames.change_sign(canon) is not None:
        return True
    if _frames.change_sign(tok.get("lemma") or "") is not None:
        return True
    if _frames.stop_sign(canon) is not None:
        return True
    return False


def _nearest_verb(verbs, toks, pos):
    """Индекс токена ближайшего глагола к позиции pos (для публичности)."""
    best = None
    best_d = None
    for v in verbs:
        d = abs(toks.index(v) - pos)
        if best_d is None or d < best_d:
            best_d = d
            best = toks.index(v)
    return best if best is not None else -1



def understand(text: str, base: Dict) -> List[dict]:
    """Русский текст -> список событий (в числах через базу)."""
    eid = base.get("eid", {})          # лемма -> id
    key_box_words = set(base.get("key_box_words", []))  # секрет, тайна
    comm_verbs = set(base.get("comm_verbs", []))        # поделиться, рассказать...
    variants = base.get("variants", {}) # лемма-вариант -> каноническая лемма
    mood_words = base.get("mood_words", {})  # наречие-настроение -> id (весело, грустно)
    synonyms = base.get("synonyms", {})      # синоним -> канон.лемма (кошка/мурлыка)
    parents = base.get("parents", {})        # категория -> [леммы-потомки] (птица/канарейка)
    attributes = base.get("attribute_words", {})  # прилагательное-атрибут -> id (красный/зелёный)
    events: List[dict] = []

    negation_markers = set(base.get(
        "negation_markers", {"не", "никто", "ни", "никому"}))
    public_keywords = (
        (base.get("publicity") or {}).get("public", {}).get("keywords")
        or base.get("public_keywords")
        or _PUBLIC_PREFIXES
    )

    # известные в истории сущности (леммы-субъекты) — для контекстного спуска
    # «категория -> потомок» (птичка/птица -> единственная птица в рассказе).
    known_lemmas = set()
    for sent in split_sentences(text):
        for t in _tokens_of(sent):
            if t["pos"] == "PUNCT":
                continue
            lem = t["lemma"]
            if lem in eid:
                known_lemmas.add(lem)
            elif synonyms.get(lem) in eid:
                known_lemmas.add(synonyms[lem])

    def _canon(lem: str) -> str:
        """Сводит лемму к канонической из базы (видовые пары и синонимы)."""
        canon = synonyms.get(lem, lem if lem in eid else variants.get(lem, lem))
        if canon not in eid:
            canon = synonyms.get(canon, canon)
        return canon

    def _resolve(lem: str) -> int:
        """Лемма -> id сущности. Цепочка: прямой -> синоним -> категория."""
        canon = lem if lem in eid else synonyms.get(lem)
        if canon not in eid:
            return 0
        kids = set(parents.get(canon, [])) & known_lemmas
        if kids and len(kids) == 1:
            return eid[list(kids)[0]]
        return eid[canon]

    # История упоминаний для анафоры-местоимений между предложениями:
    # тема предложения (голова именной группы-подлежащего) + упоминания.
    history_topics: List[dict] = []
    history_mentions: List[dict] = []

    def _mention(lemma: str, tok: dict = None) -> Optional[dict]:
        if not lemma or not _resolve(lemma):
            return None
        g = (tok or {}).get("gender")
        n = (tok or {}).get("number")
        if not g or not n:
            p = _MORPH.parse(lemma)[0]
            g = g or p.tag.gender
            n = n or p.tag.number
        return {"lemma": lemma, "gender": g, "number": n}

    for sent in split_sentences(text):
        toks = _tokens_of(sent)
        if not toks:
            continue
        depths = _paren_depths(toks)

        # Омонимия: если первый разбор pymorphy неизвестен базе, но другой
        # разбор является известным глаголом/синонимом или существительным,
        # берём его. Это общее правило морфологии, не список исключений.
        for i, token in enumerate(toks):
            if token["pos"] == "PUNCT":
                continue
            known_verb = (token["pos"] in _VERB_POS
                          and _canon(token["lemma"]) in eid)
            known_noun = (token["pos"] == "NOUN"
                          and bool(_resolve(token["lemma"])))
            if known_verb or known_noun:
                continue
            for parsed in _MORPH.parse(token["word"])[1:]:
                verb_match = (parsed.tag.POS in _VERB_POS
                              and _canon(parsed.normal_form) in eid)
                noun_match = (parsed.tag.POS == "NOUN"
                              and bool(_resolve(parsed.normal_form)))
                if verb_match or noun_match:
                    toks[i] = {
                        "word": token["word"],
                        "raw": token.get("raw") or token["word"],
                        "lemma": parsed.normal_form,
                        "pos": str(parsed.tag.POS) if parsed.tag.POS else None,
                        "case": parsed.tag.case,
                        "cases": token.get("cases") or set(),
                        "animacy": parsed.tag.animacy,
                        "gender": parsed.tag.gender,
                        "number": parsed.tag.number,
                    }
                    break

        # Все глагольные токены (включая инфинитивы/деепричастия/причастия).
        verb_positions = [i for i, t in enumerate(toks)
                          if t["pos"] in _VERB_POS]
        if not verb_positions:
            # предложение без глагола: запоминаем тему для анафоры
            # («Никотин — это алкалоид…» -> тема «никотин» для «Он»).
            topic_tok = None
            for i, t in enumerate(toks):
                if (t["pos"] in ("NOUN", "Name") and _has_case(t, "nomn")
                        and depths[i] == 0 and not _prep_before(toks, i, 0)
                        and _resolve(t["lemma"])):
                    topic_tok = t
                    break
            m = _mention(topic_tok["lemma"], topic_tok) if topic_tok else None
            if m:
                history_topics.append(m)
                history_mentions.append(m)
            continue

        # ── метки публичности и настроения (по предложению) ──────────
        sent_lemmas = {t["lemma"] for t in toks if t["pos"] != "PUNCT"}
        totality = any(t.get("apro") and t.get("subx") for t in toks)
        audience_id = int(totality
                          or any(k in sent_lemmas for k in public_keywords))
        public_positions = [i for i, t in enumerate(toks)
                            if (t.get("apro") and t.get("subx"))
                            or t["lemma"] in public_keywords]
        verb_audience = {}
        for vi, v in enumerate(toks):
            if v["pos"] not in _VERB_POS:
                continue
            if audience_id and public_positions:
                nearest = min(public_positions, key=lambda i: abs(i - vi))
                verb_audience[id(v)] = 1 if vi == _nearest_verb_index(
                    toks, verb_positions, nearest) else 0
            else:
                verb_audience[id(v)] = audience_id

        about = None
        for t in toks:
            if t["lemma"] in key_box_words:
                about = t["lemma"]
                break
        attribute = None
        for t in toks:
            if t["lemma"] in attributes:
                attribute = t["lemma"]
                break
        verb_mood = {id(toks[i]): [] for i in verb_positions}
        for i, t in enumerate(toks):
            if t["lemma"] not in mood_words:
                continue
            nearest = min(verb_positions, key=lambda j: abs(j - i))
            verb_mood[id(toks[nearest])].append(mood_words[t["lemma"]])

        # ── клаузы: подлежащее — голова именной группы своей клаузы ──
        chunks = _atomic_chunks(toks)
        anchor_idx = []
        for ci, (cs, ce) in enumerate(chunks):
            if any(toks[k]["pos"] == "VERB" for k in range(cs, ce)):
                anchor_idx.append(ci)
        if not anchor_idx:
            # только инфинитивы/деепричастия без сказуемого — не событие
            continue
        # Модификаторы без глагола и деепричастные обороты присоединяем
        # к клаузе для поиска её подлежащего (но объект ищем в своём куске).
        owner = {}
        first_anchor = anchor_idx[0]
        for ci in range(len(chunks)):
            if ci in anchor_idx:
                owner[ci] = ci
                continue
            if ci < first_anchor:
                owner[ci] = first_anchor
            else:
                prev = None
                for a in anchor_idx:
                    if a < ci:
                        prev = a
                owner[ci] = prev if prev is not None else first_anchor

        def _resolve_pronoun(index: int):
            """Местоимение-подлежащее -> лемма антецедента (или None)."""
            tok = toks[index]
            want_g = tok.get("gender")
            want_n = tok.get("number")
            if tok.get("rel_pronoun"):
                # относительное местоимение: ближайшая голова именной группы
                # левее, вне вставки в скобках, того же рода/числа.
                d0 = depths[index] if index < len(depths) else 0
                for k in range(index - 1, -1, -1):
                    tk = toks[k]
                    if depths[k] > d0:
                        continue
                    if tk["pos"] not in ("NOUN", "Name"):
                        continue
                    if _prep_before(toks, k, 0):
                        continue
                    if _matches_pron(tk, want_g, want_n):
                        return tk["lemma"]
                # запасной путь: тема прошлого предложения
                for m in reversed(history_topics):
                    if _matches_pron(m, want_g, want_n):
                        return m["lemma"]
                return None
            # личное местоимение: тема последнего подходящего предложения
            for m in reversed(history_topics):
                if _matches_pron(m, want_g, want_n):
                    return m["lemma"]
            for m in reversed(history_mentions):
                if _matches_pron(m, want_g, want_n):
                    return m["lemma"]
            return None

        def _find_subject(group_start, first_finite, anchor_start,
                          anchor_end, prev_subject):
            """Голова именной группы-подлежащего клаузы (лемма) или []."""
            subj: List[str] = []
            saw_nonfinite = False
            j = group_start
            while j < first_finite:
                t = toks[j]
                if t["pos"] == "PUNCT":
                    j += 1
                    continue
                if t["pos"] in ("INFN", "GRND", "PRTF", "PRTS"):
                    saw_nonfinite = True
                    j += 1
                    continue
                if t["pos"] == "NPRO":
                    if t.get("rel_pronoun"):
                        res = _resolve_pronoun(j)
                        if res:
                            subj = [res]
                        break
                    if t["lemma"] in _PRONOUNS and _has_case(t, "nomn"):
                        res = _resolve_pronoun(j)
                        if res:
                            subj = [res]
                        break
                    # притяжательные/указательные/служебные — пропуск
                    j += 1
                    continue
                if t["pos"] in ("NOUN", "Name"):
                    if not _has_case(t, "nomn"):
                        j += 1
                        continue
                    if _prep_before(toks, j, group_start):
                        j += 1
                        continue
                    if depths[j] > 0:
                        j += 1
                        continue
                    # существительное после инфинитива/деепричастия в
                    # винительном — это его объект, а не подлежащее
                    # («бросить курение бывает трудно»).
                    if saw_nonfinite and _has_case(t, "accs"):
                        j += 1
                        continue
                    if not _resolve(t["lemma"]):
                        j += 1
                        continue
                    subj = [t["lemma"]]
                    # координация «кошка и канарейка»: однородные головы
                    k = j + 1
                    had_conj = False
                    while k < first_finite:
                        tk = toks[k]
                        if tk["lemma"] in ("и", "или", "либо") \
                                and tk["pos"] not in ("NOUN", "NPRO"):
                            had_conj = True
                        elif (tk["pos"] in ("NOUN", "Name")
                              and had_conj and _has_case(tk, "nomn")
                              and not _prep_before(toks, k, j)
                              and depths[k] == 0 and _resolve(tk["lemma"])):
                            subj.append(tk["lemma"])
                            had_conj = False
                        elif tk["pos"] in ("VERB", "INFN", "GRND", "PRTF",
                                           "PRTS"):
                            break
                        k += 1
                    break
                j += 1

            # Инфинитив-субъект: «Ускоряться снижает точность».
            if not subj:
                fv = toks[first_finite]
                if _canon(fv["lemma"]) in eid:
                    for j in range(group_start, first_finite):
                        t = toks[j]
                        if t["pos"] == "PUNCT":
                            continue
                        if t["pos"] == "INFN":
                            if t["lemma"] in eid or _canon(t["lemma"]) in eid:
                                subj = [t["lemma"]]
                                _inf_subject_ids.add(id(t))
                            break
                        if t["pos"] in ("NOUN", "Name", "NPRO"):
                            # имя перед инфинитивом: если оно не подошло
                            # (объект/обстоятельство), инфинитив-субъект
                            # всё равно проверяем
                            break

            # Постпозитивное подлежащее: «в дыме содержится никотин».
            if not subj:
                fv = toks[first_finite]
                if _verb_allows_post_subject(fv, _canon(fv["lemma"])):
                    for k in range(first_finite + 1, anchor_end):
                        t = toks[k]
                        if t["pos"] not in ("NOUN", "Name"):
                            continue
                        if not _has_case(t, "nomn"):
                            continue
                        if _prep_before(toks, k, anchor_start):
                            continue
                        if depths[k] > 0:
                            continue
                        if _resolve(t["lemma"]):
                            subj = [t["lemma"]]
                            _post_subject_ids.add(id(t))
                            break
            # Опущенное подлежащее при сочинительном союзе с запятой:
            # «Организм … , и формирует привычку».
            if not subj and prev_subject is not None and anchor_start < len(
                    toks) and toks[anchor_start].get("lemma") in _COORD_WORDS:
                subj = list(prev_subject)
            return subj

        _inf_subject_ids = set()
        _post_subject_ids = set()
        anchor_subjects = {}
        anchor_owner = {}
        prev_subj = None
        for a in anchor_idx:
            # диапазон группы: все куски, владелец которых этот anchor
            members = [chunks[ci] for ci in range(len(chunks))
                       if owner.get(ci) == a]
            gstart = min(cs for cs, _ in members)
            cs, ce = chunks[a]
            first_finite = next(k for k in range(cs, ce)
                                if toks[k]["pos"] == "VERB")
            subj = _find_subject(gstart, first_finite, cs, ce, prev_subj)
            anchor_subjects[a] = subj
            anchor_owner[a] = subj
            if subj:
                prev_subj = subj

        def _find_object(vi: int, cs: int, ce: int):
            # до следующего глагола в том же куске, чтобы не взять объект
            # соседнего сказуемого
            stop = ce
            for k in range(vi + 1, ce):
                if toks[k]["pos"] in _VERB_POS:
                    stop = k
                    break
            for k in range(vi + 1, stop):
                t = toks[k]
                if t["pos"] == "PUNCT":
                    continue
                if t["pos"] not in ("NOUN", "NPRO", "Name"):
                    continue
                if t["lemma"] in _PRONOUNS:
                    continue
                if not _has_case(t, "accs"):
                    continue
                if _prep_before(toks, k, cs):
                    continue
                if id(t) in _post_subject_ids:
                    continue
                if depths[k] > 0:
                    continue
                return t["lemma"]
            return None

        # ── события по глаголам клауз ─────────────────────────────────
        for ci, (cs, ce) in enumerate(chunks):
            chunk_verbs = [k for k in range(cs, ce)
                           if toks[k]["pos"] in _VERB_POS]
            if not chunk_verbs:
                continue
            own_anchor = ci if ci in anchor_idx else owner.get(ci)
            subjects_lem = list(anchor_subjects.get(own_anchor) or [])
            if not subjects_lem:
                continue            # субъект не знаем — не выдумываем
            # чисто инфинитивные придаточные без сказуемого пропускаем:
            # у них нет своего подлежащего («нужно пережить период»).
            has_finite_here = any(toks[k]["pos"] == "VERB"
                                  for k in chunk_verbs)
            if not has_finite_here and all(toks[k]["pos"] == "INFN"
                                           for k in chunk_verbs):
                continue
            for vi in chunk_verbs:
                v = toks[vi]
                if id(v) in _inf_subject_ids:
                    continue       # инфинитив-субъект, не событие
                # инфинитив после существительного-подлежащего в том же
                # куске — дополнение имени («тяга закурить»), не действие
                if v["pos"] == "INFN":
                    has_finite_before = any(
                        toks[k]["pos"] == "VERB"
                        for k in range(cs, vi))
                    if has_finite_before and any(
                            toks[k]["pos"] in ("NOUN", "Name")
                            and id(toks[k]) not in _post_subject_ids
                            for k in range(cs, vi)
                            if k > max([q for q in range(cs, vi)
                                        if toks[q]["pos"] == "VERB"]
                                       or [cs - 1])):
                        continue
                vlem = v["lemma"]
                canon = _canon(vlem)
                aud = verb_audience.get(id(v), 0)
                by_audience = base.get("audience_canon", {}).get(canon, {})
                canon = by_audience.get(str(aud), canon)
                if canon not in eid:
                    continue        # глагол вне базы — пропускаем
                vlem = canon
                negated = vi > 0 and (
                    toks[vi - 1]["lemma"] in negation_markers
                    or toks[vi - 1].get("prcl"))
                change = _frames.change_sign(vlem)
                if change is None:
                    change = _frames.change_sign(v["lemma"])
                rel = ""
                sign = 0
                if change is not None:
                    sign = int(change)
                    rel = "INCREASES" if sign > 0 else "DECREASES"
                else:
                    frs = _frames.TABLE.get_frames(vlem)
                    if len(frs) == 1:
                        rel = frs[0].rel
                        if rel == "INCREASES":
                            sign = 1
                        elif rel == "DECREASES":
                            sign = -1
                if negated and sign:
                    sign = -sign
                    rel = "INCREASES" if sign > 0 else "DECREASES"
                sent_modality = _frames.detect_modality(sent)

                recipient = None
                for k in range(vi + 1, ce):
                    if (k > 0 and toks[k - 1]["lemma"] == _COMP_PREP
                            and toks[k]["pos"] in _NOUN_POS
                            and toks[k]["case"] == "ablt"):
                        recipient = toks[k]["lemma"]
                        break
                if recipient is None:
                    for window in (range(vi + 1, ce), range(cs, vi)):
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
                if recipient is None:
                    for k in range(vi + 1, ce):
                        if (toks[k]["pos"] in _NOUN_POS
                                and toks[k]["case"] == "datv"
                                and toks[k]["animacy"] == "anim"):
                            recipient = toks[k]["lemma"]
                            break

                obj = _find_object(vi, cs, ce)
                for subject in subjects_lem:
                    ev = {
                        "subject": _resolve(subject),
                        "subject_word": subject,
                        "action": eid[vlem],
                        "verb_word": v["word"],
                        "obj": _resolve(obj) if obj else 0,
                        "recipient": _resolve(recipient) if recipient
                        else 0,
                        "about": eid.get(about, 0) if about else 0,
                        "attribute": eid.get(attribute, 0) if attribute
                        else 0,
                        "audience_id": aud,
                        "mood": list(verb_mood.get(id(v), [])),
                        "text": sent,
                        "negated": negated,
                        "sign": sign,
                        "rel": rel,
                        "modality": sent_modality,
                    }
                    events.append(ev)

        # ── запомнить тему/упоминания для следующего предложения ─────
        sent_events = [e for e in events if e.get("text") == sent]
        topic = None
        if sent_events:
            sw = sent_events[0].get("subject_word")
            if sw:
                topic = _mention(sw)
        if topic is None:
            for i, t in enumerate(toks):
                if (t["pos"] in ("NOUN", "Name") and _has_case(t, "nomn")
                        and depths[i] == 0 and not _prep_before(toks, i, 0)
                        and _resolve(t["lemma"])):
                    topic = _mention(t["lemma"], t)
                    break
        if topic:
            history_topics.append(topic)
            history_mentions.append(topic)
        for ev in sent_events:
            for key in ("subject_word",):
                sw = ev.get(key)
                if sw and (not topic or sw != topic.get("lemma")):
                    m = _mention(sw)
                    if m:
                        history_mentions.append(m)

    return events


def _nearest_verb_index(toks, verb_positions, pos):
    """Индекс токена ближайшего глагола к позиции pos (для публичности)."""
    best = None
    best_d = None
    for vi in verb_positions:
        d = abs(vi - pos)
        if best_d is None or d < best_d:
            best_d = d
            best = vi
    return best if best is not None else -1


# ── леммы слов текста (для поиска сущностей в вопросе) ─────────────────
def lemmas_of(text: str) -> set:
    """Множество лемм всех слов текста (для вопроса/запроса)."""
    return {_tag(w)["lemma"] for w in _words(text) if _tag(w)["lemma"]}


# ── явная анафора: местоимение в вопросе -> сущность истории ───────────
def resolve_anaphora(question: str, history_events: list,
                     animated_ids: set, label, eid=None, canon_of=None) -> tuple:
    """Местоимение «он/она/оно/они» в вопросе -> id сущности истории.

    Принцип: «он» — это тот, кто совершил действие, о котором спрашивают.
    1) находим в вопросе личное местоимение (он/она/оно/они);
    2) находим глагол-действие вопроса (вариант->канон через canon_of);
    3) кандидаты = участники ИСТОРИИ того же действия (subject/recipient/obj
       событий с таким action) — не обязательно анимированные;
    4) если кандидатов несколько — сужаем по роду+числу местоимения.
    Ровно один кандидат -> резолвим. Неоднозначность/нет -> честный отказ
    (0, False): «ложная связь хуже отсутствующей». Нет местоимения ->
    (0, True): резолвинг не требуется. Это языковой слой; ядро слов не знает.
    """
    if not question or not history_events:
        return 0, True
    # глагол-действие вопроса (первый глагол, вариант -> канон)
    q_lemma = None
    if canon_of is not None:
        for w in _words(question):
            tag = _tag(w)
            if tag["pos"] in _VERB_POS:
                q_lemma = canon_of(tag["lemma"])
                break
    for t in _words(question):
        tag = _tag(t)
        if tag["pos"] != "NPRO" or tag["lemma"] not in _PRONOUNS:
            continue
        want_g, want_n = _PRONOUNS[tag["lemma"]]
        cands = set()
        for ev in history_events:
            # событие с тем же действием -> участники
            same_action = (q_lemma is None or
                           (canon_of is not None
                            and ev.get("action")
                            and eid
                            and canon_of(label(int(ev["action"]))) == q_lemma))
            if not same_action:
                continue
            for key in ("subject", "recipient", "obj"):
                pid = int(ev.get(key) or 0)
                if not pid:
                    continue
                # род берём от ИСХОДНОГО слова в тексте (машина = ж.р.),
                # а не от канонической леммы в базе (автомобиль = м.р.)
                w = ev.get("subject_word") if key == "subject" else label(pid)
                if not w:
                    w = label(pid)
                p = _MORPH.parse(w)[0]
                if (p.tag.number == want_n
                        and (want_g is None or p.tag.gender == want_g)):
                    cands.add(pid)
        # без глагола действия в вопросе — ищем по роду/числу среди участников
        if not cands and q_lemma is None:
            for ev in history_events:
                for key in ("subject", "recipient", "obj"):
                    pid = int(ev.get(key) or 0)
                    if not pid:
                        continue
                    w = ev.get("subject_word") if key == "subject" else label(pid)
                    if not w:
                        w = label(pid)
                    p = _MORPH.parse(w)[0]
                    if (p.tag.number == want_n
                            and (want_g is None or p.tag.gender == want_g)):
                        cands.add(pid)
        if len(cands) == 1:
            return list(cands)[0], True
        if cands:
            return 0, False            # неоднозначно
        return 0, False                # нет кандидата
    return 0, True                # нет личного местоимения в вопросе


# ── близость действий по relate: «значение где-то рядом», не синонимы ──
def resolve_action_relate(vlem: str, relate: dict, eid: dict) -> Optional[str]:
    """Если лемма-глагол — не прямое действие, но упомянута в поле relate
    какого-то действия, вернуть канон того действия (семантическая близость:
    вопрос про «приближаться», а в базе действие «подъехать»).

    Это языковой слой: ядро не знает слов, близость описана данными (relate),
    а не в движке. Не найдено -> None (честно, без угадывания).
    """
    if vlem in eid:
        return vlem                      # уже прямое действие
    for action, rels in (relate or {}).items():
        if vlem in (rels or []):
            return action
    return None



def whats_going_on(subject_id: int, attribute_id: int,
                   ctx) -> Optional[int]:
    """Глубокий синаптический поиск «что происходит» в думалке.

    Прямой поиск (по synapses ящика) не нашёл правило — включаем глубокий:
    две НЕЗАВИСИМЫЕ цепочки должны ВСТРЕТИТЬСЯ на одном ящике:

      Цепочка A (субъект-деятель):
          субъект -> parent -> предок-класс -> relate -> имя ящика
      Цепочка B (атрибут):
          атрибут -> attribute_of -> носитель -> key_box -> имя ящика

    Совпадение обеих цепочек на одном id ящика = подтверждённая связь.
    Возвращаем id ящика, иначе None (честно, без угадывания).

    В перспективе: вытаскивать ВСЕ совпадения, не одно.
    """
    if not subject_id or not attribute_id:
        return None
    c = ctx.ctx()
    eid = c.get("eid", {})
    lemma = c.get("lemma", {})
    entities = ctx.base.get("entities", {})
    relate = c.get("relate", {})
    attribute_of = c.get("attribute_of", {})
    key_box = c.get("key_box", {})
    boxes = c.get("boxes_by_name", {})

    # ---- Цепочка A: субъект -> parent -> предок -> relate -> ящик ----
    chain_a = set()
    cur_lem = lemma.get(subject_id)
    seen = set()
    while cur_lem and cur_lem not in seen:
        seen.add(cur_lem)
        for rl in (relate.get(cur_lem) or []):
            bid = boxes.get(rl)
            if bid:
                chain_a.add(bid)
        meta = entities.get(cur_lem) or {}
        cur_lem = meta.get("parent")     # поднимаемся к предку-классу

    # ---- Цепочка B: атрибут -> attribute_of/relate -> носитель/ящик -------
    chain_b = set()
    # B1: атрибут -> attribute_of -> носитель -> key_box -> ящик
    holder = attribute_of.get(attribute_id)
    if holder:
        kb = key_box.get(holder)
        if kb:
            bid = boxes.get(kb)
            if bid:
                chain_b.add(bid)
    # B2: атрибут -> relate -> имя ящика (как в цепочке A).
    # «красный» может быть просто цветом, а связь с правилами — отдельным
    # знанием (relate), а не жёстким attribute_of на конкретный носитель.
    attr_lem = lemma.get(attribute_id)
    for rl in (relate.get(attr_lem) or []):
        bid = boxes.get(rl)
        if bid:
            chain_b.add(bid)

    hit = chain_a & chain_b
    if not hit:
        return None
    return min(hit)                      # один общий ящик (сейчас один)
