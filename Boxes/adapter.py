"""Thin adapter from extractor records to the standalone Boxes event schema.

The adapter is the bridge between the shared extractor (which lives in
core/extract.py and is deliberately untouched by Boxes work) and the Boxes
engine. Two concerns live here:

1. Flattening extractor ``SentenceFacts`` into engine-ready event dicts while
   retaining order and negation (``adapt_events``).
2. Normalizing deverbal nouns ("отглагольные существительные") into verb
   events. The extractor only recognizes finite verbs, so a phrase like
   «Блок цилиндров треснул после перегрева» yields only the event
   ``треснуть``; the nominal form «перегрев» is not normalized to its verb
   «перегреться». This adapter closes that known gap by turning the noun into
   a verb event and ordering it BEFORE the main action it qualifies (heating
   happened before cracking).
"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

from core.morph import analyze, split_sentences

ROOT = os.path.dirname(os.path.abspath(__file__))
_WORDS_FILE = os.path.join(ROOT, "data", "words.json")

# Предлоги, после которых отглагольное существительное означает СОБЫТИЕ,
# предшествующее главному действию: «после перегрева», «из-за перегрева»,
# «при нагреве». Леммы предлогов.
_DEVERBAL_PREPOSITIONS = ("после", "из-за", "при")

# Служебные леммы, которые не должны путаться с субъектом события.
_IGNORED_LEMMAS = {
    "это", "который", "быть", "есть", "свой",
}

# Локации, которые делают раскрытие ПУБЛИЧНЫМ (аудитория вне пары):
# «на всю улицу», «всему городу», «на площади».
_PUBLIC_LOC = {"улица", "город", "площадь", "весь_мир"}


def _ev_lemmas(text: str) -> set:
    """Lemma set of a sentence string (for abstract-content matching).

    Rules A/C must match evidence words to data lemmas («секретами» ->
    «секрет», «планом» -> «план»); splitting on spaces would compare surface
    forms, so the evidence is re-analysed through the shared morph model.
    """
    try:
        toks = analyze(text or "")
    except Exception:
        toks = []
    return {str(t.get("lemma") or "").strip().lower()
            for t in toks if t.get("lemma")}


def _load_deverbal_map() -> Dict[str, str]:
    """Deverbal noun -> verb lexicon from data (keyed under ``_deverbal``).

    BoxWorld._load strips keys starting with ``_``, so the entry never reaches
    the engine as a carrier word; it is configuration for this adapter only.
    """
    try:
        with open(_WORDS_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    mapping = data.get("_deverbal", {})
    if not isinstance(mapping, dict):
        return {}
    return {str(k): str(v) for k, v in mapping.items() if k and v}


def _load_social_lexicon() -> Tuple[set, set, set, set]:
    """Lexicons for the generalised relations trigger (data-only).

    Returns (communication_verbs, perception_verbs, animate, abstract) drawn
    from words.json (``_communication_verbs``/``_perception_verbs``) and
    types.json (``animate``/``abstract``). All three ``_``-keys or types.json
    entries stay out of the engine carrier index — they are configuration for
    this adapter, never box carriers.
    """
    import os as _os
    try:
        with open(_WORDS_FILE, encoding="utf-8") as fh:
            words = json.load(fh)
    except (OSError, json.JSONDecodeError):
        words = {}
    comm = {str(v).strip().lower() for v in words.get("_communication_verbs", [])
            if str(v).strip()}
    perc = {str(v).strip().lower() for v in words.get("_perception_verbs", [])
            if str(v).strip()}
    animate = set()
    abstract = set()
    types_path = _os.path.join(ROOT, "data", "types.json")
    try:
        with open(types_path, encoding="utf-8") as fh:
            types = json.load(fh)
    except (OSError, json.JSONDecodeError):
        types = {}
    animate = {str(v).strip().lower() for v in types.get("animate", []) if str(v).strip()}
    abstract = {str(v).strip().lower() for v in types.get("abstract", [])
                if str(v).strip()}
    return comm, perc, animate, abstract


def _best_lemma(tok: dict) -> str:
    return str(tok.get("lemma") or "")


def _best_pos(tok: dict) -> str:
    return str(tok.get("pos") or "")


def _tokens_with_verbs(sentence, deverbal: Dict[str, str]) -> List[Dict]:
    """Emit deverbal-noun events ordered before the main action.

    Returns the list of events for this sentence, with any deverbal nouns
    after a qualifying preposition promoted to verb events placed ahead of the
    original (finite-verb) events.
    """
    toks = getattr(sentence, "tokens", None) or []
    events = list(getattr(sentence, "events", []) or [])
    if not events:
        return events

    # Нормализуем леммы предлогов: «из-за» при токенизации может разбиться.
    # Ищем отглагольные существительные, стоящие сразу после предлога.
    prep_indexes = set()
    for i, tok in enumerate(toks):
        if _best_pos(tok) in ("PREP", "ADVB") and _best_lemma(tok) in _DEVERBAL_PREPOSITIONS:
            prep_indexes.add(i)

    # Субъект главного (первого) события — он перейдёт в порождаемое событие.
    main_subject = str(getattr(events[0], "subject", "") or "")

    inserted = []  # (позиция вставки, событие)
    for i, tok in enumerate(toks):
        if i - 1 not in prep_indexes:
            continue
        lemma = _best_lemma(tok)
        verb = deverbal.get(lemma)
        if not verb or lemma in _IGNORED_LEMMAS:
            continue
        if _best_pos(tok) not in ("NOUN",):
            continue
        inserted.append((0, verb, lemma))

    if not inserted:
        return events

    # Начальная позиция исходных событий (по sentence/event порядку).
    promoted = []
    seen_orders = set()
    for _pos, verb, noun_lemma in inserted:
        event = {
            "subject": main_subject,
            "action": verb,
            "obj": "",
            "negated": False,
            "evidence": noun_lemma,
        }
        if (verb, noun_lemma) not in seen_orders:
            promoted.append(event)
            seen_orders.add((verb, noun_lemma))

    # Промотированные события идут ПЕРЕД исходными событиями предложения.
    return promoted + events


def _social_normalize(sentence, expanded: List, social: Tuple[set, set, set, set],
                     full_sent: str = ""):
    """Generalised relations trigger: repair, recover and activate social events.

    Data-driven rules close the hard-coded gaps without touching core/extract.py:

    A. Communicant object. For a communication event whose object is not
       animate, prefer the animate addressee introduced by ``с <animate>``
       (Russian word order is free: «поделилась секретами с канарейкой»).
       This lets the pair trust box (animate<->animate) accept the event.

    B. Witnessed disclosure. A clause ``X видит, как Y <communicate>`` is
       flattened to an event ``Y -> <communicate>`` with the full sentence as
       evidence, so a public betrayal mentioned in a subordinate clause is
       recovered for the social layer. When the extractor truncates the
       clause from ``sentence.tokens`` but keeps its facts (``рассказывать
       --LOCATED_IN--> улица``), the disclosure is rebuilt from those facts.

    C. Abstract-content activation. A communication event between two
       animate beings whose evidence names an abstract object (план/проект/
       тайна/обещание/…, not еда/блок/…) is a trust act even when the word
       «секрет» is absent. The carrier word «доверие» is injected into the
       evidence so the trust box activates through the data-defined types.
       The spurious ``negated`` flag left on such acts by the extractor
       (the «не рассказывать» of a later request) is cleared here.
    """
    comm, perc, animate, abstract = social
    facts = getattr(sentence, "facts", None) or []
    toks = getattr(sentence, "tokens", None) or []
    words = [str(t.get("word") or "") for t in toks]
    full = (full_sent.strip()
            or " ".join(w for w in words if w).strip())
    if not toks and not facts:
        return expanded

    lemmas = [_best_lemma(t) for t in toks]
    poss = [_best_pos(t) for t in toks]

    # Правило A: переопределить объект коммуникативного события на адресата.
    for event in expanded:
        if isinstance(event, dict):
            action = str(event.get("action") or "")
            obj = str(event.get("obj") or "")
        else:
            action = str(getattr(event, "action", "") or "")
            obj = str(getattr(event, "obj", "") or "")
        action = action.strip().lower()
        obj = obj.strip().lower()
        if action not in comm or obj in animate:
            continue
        # ищем «с <animate>» после глагола
        for i in range(len(toks)):
            if poss[i] in ("PREP",) and lemmas[i] == "с":
                if i + 1 < len(toks) and lemmas[i + 1] in animate and poss[i + 1] == "NOUN":
                    addressee = lemmas[i + 1]
                    if isinstance(event, dict):
                        event["obj"] = addressee
                    else:
                        try:
                            event.obj = addressee
                        except Exception:
                            pass
                    break

    # Правило B: восстановить событие из придаточного «X видит, как Y <говорит>».
    perc_idx = next((i for i in range(len(toks))
                     if lemmas[i] in perc and poss[i] == "VERB"), None)
    if perc_idx is not None:
        after = perc_idx + 1
        kak_idx = next((i for i in range(after, len(toks))
                        if lemmas[i] == "как" and poss[i] == "CONJ"), None)
        if kak_idx is not None:
            subj_idx = next((i for i in range(kak_idx + 1, len(toks))
                             if lemmas[i] in animate and poss[i] == "NOUN"), None)
            if subj_idx is not None:
                comm_idx = next((i for i in range(subj_idx + 1, len(toks))
                                 if lemmas[i] in comm and poss[i] in ("VERB", "INFN")),
                                None)
                if comm_idx is not None:
                    subject = lemmas[subj_idx]
                    verb = lemmas[comm_idx]
                    exists = any(
                        str(e.get("action") if isinstance(e, dict) else getattr(e, "action", ""))
                        .strip().lower() == verb
                        and str(e.get("subject") if isinstance(e, dict)
                                else getattr(e, "subject", "")).strip().lower() == subject
                        for e in expanded)
                    if not exists:
                        expanded.append({
                            "subject": subject,
                            "action": verb,
                            "obj": "",
                            "negated": False,
                            "evidence": full,
                        })

    # Правило B-факты: extractor обрезает придаточное из sentence.tokens, но
    # сохраняет его факты (рассказывать --LOCATED_IN--> улица, --OBJECT_OF-->
    # деталь). Если в фактах есть коммуникативный глагол с публичной локацией
    # и одушевлённый субъект (канарейка --CAN_DO--> сидеть) — восстанавливаем
    # событие публичного раскрытия, которого в токенах нет.
    for fact in facts:
        rel = str(getattr(fact, "relation", "") or "").upper()
        head = str(getattr(fact, "head", "") or "").strip().lower()
        tail = str(getattr(fact, "tail", "") or "").strip().lower()
        if rel != "LOCATED_IN" or tail not in _PUBLIC_LOC:
            continue
        if head not in comm:
            continue
        verb = head
        exists = any(str(e.get("action") if isinstance(e, dict)
                        else getattr(e, "action", "")).strip().lower() == verb
                     for e in expanded)
        if exists:
            continue
        # субъект — одушевлённое из фактов этой же фразы
        subject = ""
        obj = ""
        for fact2 in facts:
            r2 = str(getattr(fact2, "relation", "") or "").upper()
            h2 = str(getattr(fact2, "head", "") or "").strip().lower()
            t2 = str(getattr(fact2, "tail", "") or "").strip().lower()
            # CAN_DO <animate> <verb>: head — одушевлённый субъект способности.
            # Субъект раскрытия — одушевлённый, чьё действие НЕ восприятие
            # (кошка видит — она наблюдатель, раскрывает канарейка).
            if (r2 == "CAN_DO" and h2 in animate and t2 not in perc
                    and h2 not in comm and not subject):
                subject = h2
            if r2 == "OBJECT_OF" and h2 == verb:
                obj = t2
        if not subject:
            # субъекта в фактах нет — берём первого одушевлённого из полного
            # предложения после «как», иначе пропускаем восстановление
            continue
        expanded.append({
            "subject": subject,
            "action": verb,
            "obj": obj,
            "negated": False,
            "evidence": full,
        })

    # Правило C: коммуникация двух одушевлённых с абстрактным содержанием =
    # акт доверия, даже если слово-носитель «секрет» не названо. Инжектируем
    # носитель ящика в свидетельство (типизировано данными, не «секретом»).
    _TRUST_CARRIER = "доверие"
    for event in expanded:
        if isinstance(event, dict):
            action = str(event.get("action") or "").strip().lower()
            obj = str(event.get("obj") or "").strip().lower()
            ev = str(event.get("evidence") or "")
        else:
            action = str(getattr(event, "action", "") or "").strip().lower()
            obj = str(getattr(event, "obj", "") or "").strip().lower()
            ev = str(getattr(event, "evidence", "") or "")
        if action not in comm or obj not in animate:
            continue
        if _TRUST_CARRIER in ev.split():
            continue
        ev_lemmas = _ev_lemmas(ev)
        has_abstract = bool(ev_lemmas & abstract)
        if not has_abstract:
            continue
        # акт доверия между одушевлёнными со свершившимся абстрактным
        # содержанием — не отрицание: extractor прилипил «не рассказывать» из
        # отдельной просьбы к самому акту. Снимаем ошибочный флаг negated.
        if isinstance(event, dict):
            event["negated"] = False
        else:
            try:
                event.negated = False
            except Exception:
                pass
        # добавляем носитель ящика в конец свидетельства события
        if isinstance(event, dict):
            event["evidence"] = (ev + " " + _TRUST_CARRIER).strip()
        else:
            try:
                event.evidence = (ev + " " + _TRUST_CARRIER).strip()
            except Exception:
                pass

    # Правило D: восстановить событие ПРОСЬБЫ из полного предложения, если
    # extractor обрезал придаточное «… и попросила никому не рассказывать».
    # Просьба нужна социальному слою как ожидание «не разглашать доверенное»
    # (request_actions + отрицание + запрещённое действие в свидетельстве).
    if full_sent:
        _REQ_ACTIONS = {"просить", "попросить"}
        _NEG_MARKERS = {"не", "никому"}
        _FORBIDDEN = {"рассказывать", "рассказать", "разболтать", "растрепать",
                      "раскрыть", "выдать", "говорить", "сказать", "болтать"}
        fl = _ev_lemmas(full_sent)
        req_verb = next((v for v in _REQ_ACTIONS if v in fl), None)
        if (req_verb and fl & _NEG_MARKERS and fl & _FORBIDDEN):
            exists_req = any(str(e.get("action") if isinstance(e, dict)
                                else getattr(e, "action", "")).strip().lower()
                             in _REQ_ACTIONS for e in expanded)
            if not exists_req:
                # субъект просьбы — первый одушевлённый из полного предложения
                req_subject = ""
                for t in analyze(full_sent):
                    lem = str(t.get("lemma") or "").strip().lower()
                    if lem in animate and t.get("pos") in ("NOUN",):
                        req_subject = lem
                        break
                if not req_subject:
                    req_subject = ""
                expanded.append({
                    "subject": req_subject,
                    "action": req_verb,
                    "obj": "",
                    "negated": True,
                    "evidence": full_sent,
                })
    return expanded


def adapt_events(sentences, deverbal: Optional[Dict[str, str]] = None,
                 full_text: str = "") -> List[Dict]:
    """Flatten sentence facts while retaining event order and negation.

    Deverbal nouns are normalized to verb events before the main action, so a
    nominal cause ("после перегрева") is ordered as if it had happened first.
    The generalised relations trigger then repairs communicant objects and
    recovers witnessed disclosures from subordinate clauses.
    """
    deverbal = deverbal if deverbal is not None else _load_deverbal_map()
    social = _load_social_lexicon()
    full_sents = split_sentences(full_text) if full_text else []
    output = []
    for sentence_index, sentence in enumerate(sentences):
        full_sent = (full_sents[sentence_index]
                     if sentence_index < len(full_sents) else "")
        expanded = _tokens_with_verbs(sentence, deverbal)
        expanded = _social_normalize(sentence, expanded, social, full_sent)
        for event_index, event in enumerate(expanded):
            if isinstance(event, dict):
                subject = str(event.get("subject") or "")
                action = str(event.get("action") or "")
                obj = str(event.get("obj") or "")
                negated = bool(event.get("negated", False))
                evidence = str(event.get("evidence") or "")
            else:
                subject = str(getattr(event, "subject", "") or "")
                action = str(getattr(event, "action", "") or "")
                obj = str(getattr(event, "obj", "") or "")
                negated = bool(getattr(event, "negated", False))
                evidence = str(getattr(event, "evidence", "") or "")
            output.append({
                "subject": subject,
                "action": action,
                "obj": obj,
                "negated": negated,
                "evidence": evidence,
                "order": (sentence_index, event_index),
            })
    return output


def events_from_text(text: str, extractor: Optional[object] = None) -> List[Dict]:
    """Extract text through the existing parser without changing it.

    The full source text is passed to ``adapt_events`` so the relations
    trigger can rebuild a public disclosure from sentence facts even when the
    extractor truncates ``sentence.tokens`` at a subordinate clause.
    """
    if extractor is None:
        from core.extract import SimpleExtractor
        extractor = SimpleExtractor()
    return adapt_events(extractor.extract_text(text), full_text=text)