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

# ролевые предлоги — ЕДИНСТВЕННЫЙ источник правды в `lang/ru/prepositions.py`
# (аудит 19.12.2026, R3: было 5 копий). Фолбэк-дубликата больше нет:
# при сбое импорта лучше упасть, чем молча жить со своей копией.
from lang.ru.prepositions import PREPOSITIONS as _PREPOSITIONS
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
        "pos": t.tag.POS,
        "case": t.tag.case,
        "cases": cases,
        "animacy": t.tag.animacy,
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
    """Разбивает текст на предложения по .!?…"""
    import re
    parts = re.split(r"[.!?…]+", text)
    return [p.strip() for p in parts if p.strip()]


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
        """Сводит лемму к канонической из базы (видовые пары и синонимы)."""
        canon = synonyms.get(lem, lem if lem in eid else variants.get(lem, lem))
        if canon not in eid:
            canon = synonyms.get(canon, canon)
        return canon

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

        # Омонимия: если первый разбор pymorphy неизвестен базе, но другой
        # разбор является известным глаголом/синонимом или существительным,
        # берём его. Это общее правило морфологии, не список исключений.
        for i, token in enumerate(toks):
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
                        "lemma": parsed.normal_form,
                        "pos": parsed.tag.POS,
                        "case": parsed.tag.case,
                        "cases": token.get("cases") or set(),
                        "animacy": parsed.tag.animacy,
                    }
                    break

        # ── ищем глаголы ──────────────────────────────────────────────
        verbs = [t for t in toks if t["pos"] in _VERB_POS]
        if not verbs:
            continue                      # нет глагола — не событие

        # Отрицание должно относиться к конкретному глаголу, а не ко всему
        # предложению. Маркеры передаются данными из базы.
        negation_markers = set(base.get(
            "negation_markers", {"не", "никто", "ни", "никому"}))
        # Метки публичности берём из ДАННЫХ базы в порядке приоритета:
        #   publicity.public.keywords (основное место) -> public_keywords
        #   (совместимость) -> константа _PUBLIC_PREFIXES (последний резерв).
        # Код не должен диктовать, какие слова означают «вслух/всем».
        public_keywords = (
            (base.get("publicity") or {}).get("public", {}).get("keywords")
            or base.get("public_keywords")
            or _PUBLIC_PREFIXES
        )
        # Публичность — по ЛЕММАМ, а не подстрокой: в тексте «на всю улицу»,
        # а ключ в данных «улица»; подстрока «улица» в «улицу» не входит.
        # Плюс грамматический признак всеобщности: «весь» (Apro+Subx) в любом
        # падеже — «на всю улицу», «всем рассказал» — это тоже публично.
        sent_lemmas = {t["lemma"] for t in toks}
        totality = any(t.get("apro") and t.get("subx") for t in toks)
        audience_id = int(totality
                          or any(k in sent_lemmas for k in public_keywords))
        # публичность относится к БЛИЖАЙШЕМУ глаголу, а не ко всему
        # предложению: «кошка видит, как канарейка … на всю улицу
        # рассказывает» — публичен один глагол (рассказывает), а не «видит».
        public_positions = [i for i, t in enumerate(toks)
                            if (t.get("apro") and t.get("subx"))
                            or t["lemma"] in public_keywords]
        verb_audience = {}
        for v in verbs:
            vi0 = toks.index(v)
            if audience_id and public_positions:
                nearest = min(public_positions, key=lambda i: abs(i - vi0))
                # публичность — только БЛИЖАЙШЕМУ глаголу предложения
                verb_audience[id(v)] = 1 if vi0 == _nearest_verb(
                    verbs, toks, nearest) else 0
            else:
                verb_audience[id(v)] = audience_id


        # ── для каждого глагола: субъект = ближайшее сущ. (им.) перед ним ────
        # предмет доверия (по всему предложению): слово с key_box
        about = None
        for t in toks:
            if t["lemma"] in key_box_words:
                about = t["lemma"]
                break

        # атрибут-прилагательное (цвет светофора): из данных kind=='attribute'.
        # Берём первый из слов-атрибутов в предложении (красный/зелёный/жёлтый).
        attribute = None
        for t in toks:
            if t["lemma"] in attributes:
                attribute = t["lemma"]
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
            audience_id = verb_audience.get(id(v), 0)
            by_audience = base.get("audience_canon", {}).get(canon, {})
            canon = by_audience.get(str(audience_id), canon)
            if canon not in eid:
                continue            # глагол вне базы — пропускаем
            vlem = canon
            vi = toks.index(v)
            negated = vi > 0 and (toks[vi - 1]["lemma"] in negation_markers
                                  or toks[vi - 1].get("prcl"))
            # ЗНАК и ОТНОШЕНИЕ из языка (рамки/глаголы изменения): «усиливать»
            # -> INCREASES, «снижать» -> DECREASES, «падать» -> -1. Это не
            # догадка о мире, а значение глагола; понималка сообщает его
            # движку, чтобы событие «X снижает Y» несло знак, а не только
            # имена участников.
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
            # МОДАЛЬНОСТЬ клаузы: «может/обычно/редко/склонен…» — класс из
            # lang/ru/modality.py (must/may/probably_not), а не ярлык.
            sent_modality = _frames.detect_modality(sent)

            # субъект: ВСЕ им. сущ. в им.падеже ПЕРЕД глаголом
            # (поддержка координации «и»: «кошка и канарейка жили» -> оба)
            pre_idxs = [i for i in range(vi)
                        if toks[i]["pos"] in _NOUN_POS
                        and _has_case(toks[i], "nomn")]
            pre = [toks[i] for i in pre_idxs]
            anim_pre = [p for p in pre if p["animacy"] == "anim"] or pre
            if len(pre_idxs) >= 2:
                joined = any(t["lemma"] == "и"
                             for t in toks[pre_idxs[0]:pre_idxs[-1]])
            else:
                joined = False
            subjects = [p["lemma"] for p in anim_pre
                        if _resolve(p["lemma"])]  # синонимы и категории
            # Инфинитив-субъект: «ускоряться снижает точность» — деятель
            # выражен инфинитивом (рамка условия/изменения), а не именем.
            if not subjects:
                for j in range(vi - 1, -1, -1):
                    if toks[j]["pos"] in ("INFN", "GRND"):
                        if toks[j]["lemma"] in eid or _canon(
                                toks[j]["lemma"]) in eid:
                            subjects = [toks[j]["lemma"]]
                            joined = True
                        break
                    if toks[j]["pos"] == "VERB":
                        break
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
                        and _has_case(toks[k], "accs")):
                    # предложный падеж: «на всю улицу», «в детали» — это
                    # обстоятельство, а не прямой объект (не «видит улицу»)
                    if k > 0 and toks[k - 1]["lemma"] in _PREPOSITIONS:
                        continue
                    obj = toks[k]["lemma"]
                    break

            # событие НА КАЖДОГО участника при координации «и»
            for subject in subjects:
                ev = {
                    "subject": _resolve(subject),   # синоним/категория
                    "subject_word": subject,  # исходное слово в тексте (для рода)
                    "action": eid[vlem],
                    "verb_word": v["word"],  # сырая форма глагола
                    "obj": _resolve(obj) if obj else 0,
                    "recipient": _resolve(recipient) if recipient else 0,
                    "about": eid.get(about, 0) if about else 0,
                    "attribute": eid.get(attribute, 0) if attribute else 0,
                    "audience_id": audience_id,
                    "mood": list(verb_mood.get(id(v), [])),
                    "text": sent,
                    "negated": negated,
                    "sign": sign,
                    "rel": rel,
                    "modality": sent_modality,
                }
                events.append(ev)

    return events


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
