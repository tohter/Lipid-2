#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Лексическая проверка: подтверждены ли термины вопроса рассказом."""
import re
from typing import Dict, Set

from pymorphy3 import MorphAnalyzer

_MORPH = MorphAnalyzer()
_TOKEN_RE = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*", re.UNICODE)
_TAG_RE = re.compile(r"\[\[[^]]+]]|\[[^]]+]")
_CONTENT_POS = {"NOUN", "VERB", "INFN", "ADJF", "ADJS", "PRTF", "PRTS"}
_QUESTION_WORDS = {
    "кто", "что", "какой", "который", "чей", "сколько", "почему",
    "зачем", "где", "куда", "откуда", "когда", "как", "кем", "кому",
}
_AUXILIARIES = {"быть"}


def _canonical_terms(text: str, aliases: Dict[str, str]) -> Set[str]:
    terms = set()
    for word in _TOKEN_RE.findall((text or "").lower()):
        parsed = _MORPH.parse(word)[0]
        lemma = parsed.normal_form.lower()
        if (parsed.tag.POS not in _CONTENT_POS
                or lemma in _QUESTION_WORDS
                or lemma in _AUXILIARIES):
            continue
        terms.add(aliases.get(lemma, lemma))
    return terms


def _variant_aliases(entities: Dict) -> Dict[str, str]:
    aliases = {}
    for lemma, meta in (entities or {}).items():
        if not isinstance(meta, dict):
            continue
        canonical = _MORPH.parse(str(lemma).lower())[0].normal_form.lower()
        aliases[canonical] = canonical
        for variant in meta.get("variants", []):
            variant_lemma = _MORPH.parse(str(variant).lower())[0].normal_form.lower()
            aliases[variant_lemma] = canonical
        # синонимы: имя-синоним -> каноническая лемма (кошка/мурлыка).
        # Теги [slang]/[[fem]] снимаются — они для говорилки, не для резолва.
        for syn in meta.get("synonyms", []):
            syn_clean = _TAG_RE.sub("", str(syn)).strip()
            syn_lemma = _MORPH.parse(syn_clean.lower())[0].normal_form.lower()
            aliases[syn_lemma] = canonical
        # родительский признак: потомок стягивается к своей категории
        parent = meta.get("parent")
        if parent:
            parent_lemma = _MORPH.parse(str(parent).lower())[0].normal_form.lower()
            aliases[canonical] = parent_lemma
    return aliases


def verify_question_against_text(question: str, text: str,
                                 entities: Dict) -> dict:
    """Require every content term in the question to be grounded in the text.

    Terms are compared by pymorphy lemma; database variants collapse to their
    canonical concept. The result includes evidence for the debug trace.
    """
    aliases = _variant_aliases(entities)
    question_terms = _canonical_terms(question, aliases)
    text_terms = _canonical_terms(text, aliases)
    missing = sorted(question_terms - text_terms)
    return {
        "valid": bool(question_terms) and not missing,
        "question_terms": sorted(question_terms),
        "matched_terms": sorted(question_terms & text_terms),
        "missing_terms": missing,
    }
