#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Русский кодек вопроса: текст -> числовой IR для думалки.

Из базы используются только словарь лемма/вариант -> ID. Любой глагол
фиксируется по морфологической части речи, даже если его нет в базе.
"""
import re
from typing import Dict, List

from pymorphy3 import MorphAnalyzer

_MORPH = MorphAnalyzer()
_TOKEN_RE = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*", re.UNICODE)
_VERB_POS = {"VERB", "INFN", "PRTF", "GRND", "PRTS"}


def _entity_index(entities: Dict) -> Dict[str, int]:
    """Леммы и перечисленные базой варианты -> числовой ID концепта."""
    index = {}
    for lemma, meta in entities.items():
        if not isinstance(meta, dict) or "id" not in meta:
            continue
        eid = int(meta["id"])
        index[lemma.lower()] = eid
        for variant in meta.get("variants", []):
            index[str(variant).lower()] = eid
    return index


def question_to_ir(question: str, entities: Dict) -> dict:
    """Преобразовать вопрос в числовой IR сущностей, глаголов и ролей."""
    entity_index = _entity_index(entities or {})
    clauses: List[dict] = []
    for sentence in re.split(r"[.!?…]+", question or ""):
        mentions = []
        verb_positions = []
        tokens = []
        for position, word in enumerate(_TOKEN_RE.findall(sentence.lower())):
            parsed = _MORPH.parse(word)[0]
            lemma = parsed.normal_form.lower()
            eid = entity_index.get(lemma, entity_index.get(word.lower(), 0))
            token = {
                "position": position,
                "id": int(eid or 0),
                "pos": parsed.tag.POS,
                "case": parsed.tag.case,
            }
            tokens.append(token)
            if token["id"] and parsed.tag.POS not in _VERB_POS:
                mentions.append({"id": token["id"], "position": position})
            if parsed.tag.POS in _VERB_POS:
                verb_positions.append(position)

        query_events = []
        for verb_position in verb_positions:
            subject_candidates = [t for t in tokens
                                  if t["id"] and t["case"] == "nomn"
                                  and t["pos"] not in _VERB_POS]
            object_candidates = [t for t in tokens
                                 if t["id"] and t["case"] == "accs"
                                 and t["pos"] not in _VERB_POS]
            subject = min(subject_candidates,
                          key=lambda m: abs(m["position"] - verb_position),
                          default=None)
            obj = min(object_candidates,
                      key=lambda m: abs(m["position"] - verb_position),
                      default=None)
            verb_token = next(t for t in tokens
                              if t["position"] == verb_position)
            if subject or obj:
                query_events.append({
                    "subject": subject["id"] if subject else 0,
                    "action": verb_token["id"],
                    "object": obj["id"] if obj else 0,
                    "position": verb_position,
                })

        if mentions or verb_positions:
            clauses.append({"entities": mentions, "verbs": verb_positions,
                            "events": query_events})
    return {
        "clauses": clauses,
        "events": [event for clause in clauses for event in clause["events"]],
    }
