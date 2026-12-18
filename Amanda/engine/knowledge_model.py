#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""engine/knowledge_model.py — общий шаблон модели «знание / ожидание / эмоция».

Шаблон НЕ содержит слов предметной области: он лежит ДАННЫМИ в
`data/knowledge_template.json` (шкала эмоций, наречия настроения, сущность
эмоции, концепты знания, имена ящиков). Движок читает данные и добавляет
карточки, если их ещё нет.

    knowledge  — ящик знания: кто (holder) что-то узнал о предмете (about)
                 от партнёра (partner); кто-то нарушил ожидание — владелец
                 знает о нарушении;
    emotions   — шкала эмоций (good/bad) и их проявления через отношение
                 проявления (manifestation_rel из реестра);
    агрессия   — сущность-эмоция, к проявлениям которой ведут рёбра
                 manifestation_rel (сожрать, наорать, …; список слов — ручная
                 пометка вне движка).

Привязка к конкретному ящику отношения — по `result_relation` из реестра
(его имя берётся из шаблона): движок находит ящик с этим результатом.
"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional, Tuple

from engine.relations import REGISTRY

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE_PATH = os.path.join(_ROOT, "data", "knowledge_template.json")

# Запасные значения (если файла шаблона нет): это имена ОТНОШЕНИЙ реестра,
# не предметные слова.
WATCH_RELATION = "REL_TRUST"
MANIFESTATION_REL = "REL_AGGRESSION"


def load_template(path: Optional[str] = None) -> Dict:
    """Прочитать шаблон модели из данных (JSON)."""
    p = path or TEMPLATE_PATH
    with open(p, encoding="utf-8") as fh:
        data = json.load(fh)
    data.pop("_comment", None)
    return data


def _find_watch_box(entities: Dict, relation: str) -> Optional[Tuple[str, Dict]]:
    """Ящик, чей результат (result_relation) — отношение доверия."""
    for name, card in (entities or {}).items():
        if not isinstance(card, dict) or not card.get("box"):
            continue
        if card.get("result_relation") == relation:
            return name, card
    return None


def _ensure(writer, name: str, fields: Dict, parent: str = "") -> Dict:
    """Добавить/обновить карточку шаблона, не перетирая данные обучения."""
    return writer.add_entity(name, fields, parent=parent or None)


def attach_model(writer, template: Optional[Dict] = None) -> Dict:
    """Дописать в базу общий шаблон знания/эмоции под найденный ящик доверия.

    Возвращает итоговые карточки шаблона (что добавлено). Если ящика доверия
    в базе нет — шаблон не добавляется (нужен ящик, который наблюдать).
    """
    tpl = template or load_template()
    watch_rel = tpl.get("watch_relation", WATCH_RELATION)
    manifestation_rel = tpl.get("manifestation_rel", MANIFESTATION_REL)

    entities = writer.draft.get("entities", {})
    found = _find_watch_box(entities, watch_rel)
    if not found:
        return {}
    box_name, box = found
    watch_id = int(box["id"])
    scope_fields = list(box.get("scope_fields") or ["owner", "other", "about"])
    roles = {field: field for field in scope_fields}

    has_emotion = any(
        isinstance(c, dict) and c.get("kind") == "emotion"
        for c in entities.values())
    has_knowledge = any(
        isinstance(c, dict) and c.get("kind") == "knowledge"
        for c in entities.values())

    out: Dict = {"box": box_name, "box_id": watch_id}

    if not has_emotion:
        emo = _ensure(writer, tpl.get("emotion_box", "emotions"), {
            "kind": "emotion", "box": True, "initial": 0, "maximum": 255,
            "variables": ["good", "bad"],
            "manifestation_rel": manifestation_rel,
            "scales": tpl.get("scale_words") or {},
        })
        out["emotions"] = emo.get("id")

        for item in tpl.get("mood_adverbs") or []:
            _ensure(writer, item["word"],
                    {"kind": "adverb", "semantic": item.get("semantic", "mood")})

        agg_cfg = tpl.get("aggression_entity") or {}
        agg = _ensure(writer, agg_cfg.get("word", ""),
                      {"kind": "emotion",
                       "semantic": agg_cfg.get("semantic", "aggression")})
        out["aggression"] = agg.get("id")

        agg_id = int(agg["id"])
        for verb in _manifestation_verbs(entities, manifestation_rel):
            vid = int(entities[verb]["id"])
            exists = any(
                s.get("source") == agg_id and s.get("target") == vid
                and (s.get("rel") or "").upper() == manifestation_rel
                for s in writer.draft.get("synapses", []))
            if not exists:
                writer.add_synapse(agg_id, vid, manifestation_rel, 200)

    if not has_knowledge:
        viol_name = tpl.get("concept_violation", "violation")
        knows_name = tpl.get("concept_partner_knows", "partner_knows")
        viol = _ensure(writer, viol_name,
                       {"kind": "concept", "semantic": "knowledge_concept"})
        knows = _ensure(writer, knows_name,
                        {"kind": "concept", "semantic": "knowledge_concept"})
        viol_id = int(viol["id"])
        knows_id = int(knows["id"])
        weights = tpl.get("emotion_weights") or {}
        knowledge = _ensure(writer, tpl.get("knowledge_box", "knowledge"), {
            "kind": "knowledge", "box": True,
            "initial": 0, "maximum": 255,
            "activation_flags": [],
            "watches": watch_id,
            "roles": roles,
            "observer_semantic": "perception",
            "emotion": {
                "variable": "bad",
                "bad_with_expectation": int(
                    weights.get("bad_with_expectation", 230)),
                "bad_no_expectation": int(
                    weights.get("bad_no_expectation", 180)),
            },
            "concepts": {"partner_knows": knows_id, "violation": viol_id},
            "expectation": {"name": tpl.get("expectation_name", "expectation")},
            "on_command": {
                "incr": [
                    {"kind": "expect_holder", "concept": knows_id,
                     "content_is": "about"},
                    {"kind": "partner_learns", "content_is": "about"},
                ],
                "decr": [
                    {"kind": "holder_detects_violation",
                     "content": viol_id, "needs_observer": True},
                ],
            },
        })
        out["knowledge"] = knowledge.get("id")
        out["violation"] = viol_id
        out["partner_knows"] = knows_id

        # Ящик отношения ссылается на концепт нарушения (relate): если знание
        # о нарушении есть и ящик рухнул — причина читается по relate ящика.
        _ensure(writer, box_name, {"relate": [viol_name]})
    return out


def _manifestation_verbs(entities: Dict, manifestation_rel: str) -> List[str]:
    """Глаголы-проявления эмоции: помеченные ребром manifestation_rel.

    Проявления эмоции задаются рёбрами `REL_AGGRESSION` от сущности эмоции.
    Если учитель уже завёл глаголы с таким ребром — берём их. Иначе список
    пуст: шаблон не выдумывает слов.
    """
    out: List[str] = []
    for name, card in (entities or {}).items():
        if not isinstance(card, dict) or not card.get("id"):
            continue
        rel = card.get("relate")
        if isinstance(rel, list) and manifestation_rel in rel:
            out.append(name)
    return out


def registered_relations() -> List[str]:
    """Отношения реестра, которые читает шаблон (для проверок/тестов)."""
    tpl = load_template()
    names = (tpl.get("watch_relation", WATCH_RELATION),
             tpl.get("manifestation_rel", MANIFESTATION_REL))
    return [r for r in names if r in REGISTRY]
