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


def _lemma_of(word: str) -> str:
    """Лемма слова вопроса (pymorphy)."""
    word = (word or "").strip().lower()
    if not word:
        return ""
    try:
        return _MORPH.parse(word)[0].normal_form.lower()
    except Exception:  # noqa: BLE001
        return word


def _match_phrase(tokens, parts, skip=None):
    """Найти последовательность лемм `parts` в `tokens` (любые ненужные
    слова между — определения/предлоги, но не разрыв в 4+ слова).

    Возвращает (индекс_начала, индекс_конца) в `tokens` или None.
    """
    skip = skip or set()
    lemmas = [_lemma_of(t["word"]) for t in tokens]
    k = 0
    while k < len(lemmas):
        if k in skip:
            k += 1
            continue
        i, j = k, 0
        found = []
        while i < len(lemmas) and j < len(parts) and i < k + 6:
            if i in skip:
                i += 1
                continue
            if lemmas[i] == parts[j]:
                found.append(i)
                j += 1
                i += 1
            else:
                i += 1
        if j == len(parts):
            return found[0], found[-1]
        k += 1
    return None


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
                "word": word.lower(),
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

        # многословные имена («лесной пожар», «транспортное средство»):
        # ищем в вопросе ЛЕММЫ фразы-ключа базы (порядок и пропуски
        # определений допускаются): «транспортное средство» = «транспортный
        # средство». Ключи — данные (нужна лемма каждого слова фразы).
        keys = sorted(
            ((k, v) for k, v in entity_index.items() if " " in k),
            key=lambda kv: -len(kv[0].split()))
        covered = set()
        for key, peid in keys:
            parts = [_lemma_of(p) for p in key.split()]
            parts = [x for x in parts if x]
            if len(parts) < 2:
                continue
            span = _match_phrase(tokens, parts,
                                 skip={p for s_ in covered for p in (s_,)})
            if not span:
                continue
            lo, hi = span
            pos_lo = tokens[lo]["position"]
            pos_hi = tokens[hi]["position"]
            covered.update(range(lo, hi + 1))
            mentions[:] = [m for m in mentions
                           if not (pos_lo <= m["position"] <= pos_hi)]
            mentions.append({"id": peid, "position": pos_lo})
            for ev in query_events:
                if ev["subject"] and any(
                        pos_lo <= t["position"] <= pos_hi
                        and t["id"] == ev["subject"] for t in tokens):
                    ev["subject"] = peid
                if ev["object"] and any(
                        pos_lo <= t["position"] <= pos_hi
                        and t["id"] == ev["object"] for t in tokens):
                    ev["object"] = peid
        # после склейки держим mentions в порядке появления в тексте
        mentions.sort(key=lambda m: int(m["position"]))

        if mentions or verb_positions:
            clauses.append({"entities": mentions, "verbs": verb_positions,
                            "events": query_events})
    return {
        "clauses": clauses,
        "events": [event for clause in clauses for event in clause["events"]],
    }
