#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""teachers/manual_notes.py — единичные ручные правки к базе (ДАННЫЕ).

Условие хозяина: основную базу делает учитель; руками можно править
единичные вещи, которым RuWordNet не учит. Такие правки лежат ДАННЫМИ в
`data/manual_notes.json` (слов предметной области в коде нет):

  publicity_canon      — публичность слова: при audience_id=1 это другое
                         действие (`audience_canon` карточки действия);
  action_rules         — правила ящика, которые следуют из этой правки
                         (публично разболтать -> доверие падает);
  emotion_manifestation — какой глагол считается проявлением эмоции
                         (ребро REL_AGGRESSION от сущности эмоции).

Модуль только ЧИТАЕТ данные и применяет их к черновику writer.
"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTES_PATH = os.path.join(_ROOT, "data", "manual_notes.json")


def load_notes(path: Optional[str] = None) -> Dict:
    p = path or NOTES_PATH
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as fh:
        data = json.load(fh)
    data.pop("_comment", None)
    return data


def apply_manual_notes(writer, notes: Optional[Dict] = None) -> Dict:
    """Применить ручные правки к черновику (только если есть кому).

    Возвращает итог: какие правки применены. Без данных — пусто.
    """
    n = notes if notes is not None else load_notes()
    if not n:
        return {}
    ents = writer.draft.setdefault("entities", {})
    syn = writer.draft.setdefault("synapses", [])
    out: Dict = {"canon": [], "rules": [], "manifest": []}

    # адресат правил ящика — ящик отношения (по result_relation из реестра)
    box_name = ""
    for name, card in ents.items():
        if isinstance(card, dict) and card.get("box") and \
                card.get("result_relation") == "REL_TRUST":
            box_name = name
            break

    for item in n.get("publicity_canon") or []:
        word = item.get("word", "")
        if word and word in ents:
            writer.add_entity(word, {"audience_canon": item.get("canon", {})})
            out["canon"].append(word)

    if box_name:
        box = ents[box_name]
        rules = box.setdefault("synapses", [])
        for rule in n.get("action_rules") or []:
            action = rule.get("action", "")
            card = ents.get(action)
            if not isinstance(card, dict) or not card.get("id"):
                # действие из ручной правки, которого учитель не завёл —
                # заводим карточку действия (имя задано данными)
                if action:
                    writer.add_entity(action, {"kind": "action"})
                    card = ents.get(action)
            if not isinstance(card, dict) or not card.get("id"):
                continue
            aid = int(card["id"])
            cmd = rule.get("command", "")
            if any(r.get("command") == cmd
                   and int(r.get("match", {}).get("action_id", 0)) == aid
                   for r in rules):
                continue
            rules.append({"id": writer._alloc_id(), "command": cmd,
                          "weight": int(rule.get("weight", 255)),
                          "match": {"action_id": aid,
                                    **dict(rule.get("match") or {})}})
            out["rules"].append(action)

    emo = n.get("emotion_manifestation") or {}
    verbs = emo.get("aggression_verb") or []
    if verbs:
        agg_name = ""
        for name, card in ents.items():
            if isinstance(card, dict) and card.get("semantic") == "aggression":
                agg_name = name
                break
        agg = ents.get(agg_name) if agg_name else None
        if isinstance(agg, dict) and agg.get("id"):
            aid = int(agg["id"])
            for verb in verbs:
                card = ents.get(verb)
                if not isinstance(card, dict) or not card.get("id"):
                    continue
                vid = int(card["id"])
                if any(s.get("source") == aid and s.get("target") == vid
                       and (s.get("rel") or "").upper() == "REL_AGGRESSION"
                       for s in syn):
                    continue
                writer.add_synapse(aid, vid, "REL_AGGRESSION", 200)
                out["manifest"].append(verb)
    return out
