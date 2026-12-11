# -*- coding: utf-8 -*-
"""ПОВЫШЕНИЕ КАНДИДАТОВ В БАЗУ (задание 2, фаза 5).

Кандидат (``engine.store.candidate``) — это пара «вид — класс» с источником,
шаблоном, числом НЕЗАВИСИМЫХ документов, доверием и происхождением. В базу
(поле ``parent`` + связь ``IS_A``) он попадает только по правилам:

  (а) найден минимум в ДВУХ независимых документах (``documents >= 2``);
  (б) словарное толкование Викисловаря подтверждает родителя, а RuWordNet
      подтверждает цепочку не длиннее 3 ступеней;
  (в) источник энциклопедический, а родитель не слишком общий.

Во всех случаях работают ворота части речи/общих слов
(``teachers.parent_gate``). Иначе кандидат остаётся в карантине.

Повышение синхронизирует ОБА представления иерархии: поле ``parent`` (его
читают ``understand``/``question_verify``) и связь ``IS_A`` (её читает
``simulate``). Метка происхождения кладётся в ``provenance['promoted_from']``
кандидата и в ``origin`` связи.
"""
import re
from typing import Dict, Tuple

from engine.store import sync_json
from teachers import lexicon, parent_gate

ENCYCLOPEDIC_SOURCES = {"encyclopedia", "wiki", "wiktionary", "britannica"}


def dictionary_supports(child: str, parent: str) -> bool:
    """Подтверждает ли первое толкование Викисловаря родовое слово родителя.

    Без сети/толкования -> False (решение принимают другие правила).
    """
    desc = lexicon.wiktionary_description(child)
    if not desc:
        return False
    head = parent_gate.head_lemma(parent)
    if not head:
        return False
    words = {lexicon._lemmatize(w)
             for w in re.findall(r"[а-яёА-ЯЁ-]+", desc.lower())}
    return head in words


def promotion_reason(candidate: Dict) -> Tuple[bool, str]:
    """Можно ли повысить кандидата и по какой причине."""
    child = candidate.get("child", "")
    parent = candidate.get("parent", "")
    ok, gate_reason = parent_gate.allow(child, parent)
    if not ok:
        return False, "gate:" + gate_reason

    documents = int(candidate.get("documents") or 0)
    if documents >= 2:
        return True, "independent_documents"

    # (б) словарь + RuWordNet (до 3 ступеней)
    if (dictionary_supports(child, parent)
            and lexicon.rwn_has_hypernym(child, parent, depth=3)):
        return True, "dictionary+rwn"

    # (в) энциклопедический источник + необщий родитель (уже проверено)
    if candidate.get("source", "") in ENCYCLOPEDIC_SOURCES:
        return True, "encyclopedic"

    return False, "not_confirmed"


def _next_free_id(used: set) -> int:
    value = (max(used) + 1) if used else 1
    while value in used:
        value += 1
    used.add(value)
    return value


def promote_candidates(store, base_path: str, dry_run: bool = False,
                       limit: int = 0) -> Dict:
    """Повысить подтверждённых кандидатов в базу. Возвращает статистику."""
    base = store.export_to_json()
    entities = base.setdefault("entities", {})
    synapses = base.setdefault("synapses", [])
    used = {int(c["id"]) for c in entities.values()
            if isinstance(c, dict) and c.get("id") is not None}
    for syn in synapses:
        for key in ("source", "target"):
            try:
                used.add(int(syn.get(key)))
            except (TypeError, ValueError):
                pass

    def ensure(name: str, kind: str) -> Dict:
        card = entities.get(name)
        if not isinstance(card, dict):
            card = {"id": _next_free_id(used), "kind": kind}
            entities[name] = card
        return card

    existing_triples = set()
    for syn in synapses:
        existing_triples.add((str(syn.get("source")), str(syn.get("target")),
                              syn.get("rel")))

    stats = {"promoted": 0, "skipped": 0, "conflicts": 0,
             "parents_set": 0, "synapses_added": 0, "reasons": {}}
    for candidate in store.get_candidates(status="quarantine",
                                          limit=limit or 1000000):
        ok, reason = promotion_reason(candidate)
        if not ok:
            stats["skipped"] += 1
            continue
        child = candidate["child"]
        parent = candidate["parent"]
        child_card = ensure(child, "entity")
        parent_card = ensure(parent, "class")
        current = str(child_card.get("parent") or "").strip().lower()
        if current and current != parent:
            # не затираем уже известного родителя (он мог быть верным)
            stats["conflicts"] += 1
            continue

        if current != parent:
            child_card["parent"] = parent
            stats["parents_set"] += 1
        triple = (str(child_card.get("id")), str(parent_card.get("id")), "IS_A")
        if triple not in existing_triples:
            synapses.append({
                "source": int(child_card["id"]),
                "target": int(parent_card["id"]),
                "rel": "IS_A",
                "weight": 255,
                "origin": candidate.get("source", ""),
            })
            existing_triples.add(triple)
            stats["synapses_added"] += 1

        if not dry_run:
            provenance = dict(candidate.get("provenance") or {})
            provenance["promoted_from"] = candidate.get("source", "")
            provenance["promotion_reason"] = reason
            store.update_candidate(
                candidate["id"], status="promoted",
                trust=max(float(candidate.get("trust") or 0), 0.8),
                provenance=provenance)
        stats["promoted"] += 1
        stats["reasons"][reason] = stats["reasons"].get(reason, 0) + 1

    if not dry_run and stats["promoted"]:
        store.replace_all(base)
        sync_json(base_path, store)
    return stats
