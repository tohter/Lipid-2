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


def adapt_events(sentences, deverbal: Optional[Dict[str, str]] = None) -> List[Dict]:
    """Flatten sentence facts while retaining event order and negation.

    Deverbal nouns are normalized to verb events before the main action, so a
    nominal cause ("после перегрева") is ordered as if it had happened first.
    """
    deverbal = deverbal if deverbal is not None else _load_deverbal_map()
    output = []
    for sentence_index, sentence in enumerate(sentences):
        expanded = _tokens_with_verbs(sentence, deverbal)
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
    """Extract text through the existing parser without changing it."""
    if extractor is None:
        from core.extract import SimpleExtractor
        extractor = SimpleExtractor()
    return adapt_events(extractor.extract_text(text))