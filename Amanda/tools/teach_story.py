#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/teach_story.py — собрать базу для рассказа учителем.

Три слоя (все не-хардкодные, кроме одной ручной пометки публичности слова
«рассказать», разрешённой условием):

1. **Учитель** (`teachers.train_text.TextTeacher`) по тексту рассказа и по
   статье Википедии о ключевом понятии (по умолчанию «Доверие») строит:
   карточки слов, карточки действий, ящик отношения (доверие) и ключ
   (`секрет.key_box`), правила «действий над ключом» (раскрыть/выдать → decr).
2. **Общий шаблон модели знания/эмоции** (`engine.knowledge_model.attach_model`)
   — ящик `знание`, шкала `эмоции`, сущность `агрессия`. Слов предметной
   области в шаблоне нет.
3. **Ручная пометка публичности** одного слова: «рассказать» ->
   `audience_canon` {"0": "рассказать", "1": "разболтать"} и правило
   `decr` ящика доверия «разболтать публично -> доверие падает»
   (единичная правка, как разрешено условием).

Запуск:
    python tools/teach_story.py --story /path/CatCanary.txt \\
        --out data/amanda_story_base.json [--wiki доверие]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from typing import Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from teachers.amanda_writer import AmandaWriter          # noqa: E402
from teachers.train_text import TextTeacher              # noqa: E402
from engine.knowledge_model import attach_model           # noqa: E402


def _wiki_lead(title: str) -> str:
    """Лид статьи Википедии по названию (локальный индекс, без сети)."""
    from tools import wiki_search as ws
    row = ws.title_exact(title.lower())
    return (row or {}).get("lead") or ""


def _add_publicity_note(writer, box_name: str) -> Dict:
    """Ручная пометка публичности слова «рассказывать»/«рассказать».

    Учитель не выводит «рассказывать» как действие над своим ключом:
    RuWordNet не связывает его с «тайной». Условие разрешает ручную правку
    одного слова: «рассказать» при публичном употреблении (audience_id=1) —
    другое действие «разболтать»; оно уменьшает доверие. Поделиться — растёт.
    """
    ents = writer.draft.setdefault("entities", {})
    box = ents.get(box_name) or {}
    box_id = int(box.get("id", 0)) if isinstance(box, dict) else 0
    if not box_id:
        return {}
    tell_name = ("рассказывать" if "рассказывать" in ents
                 else "рассказать" if "рассказать" in ents else "")
    if not tell_name:
        return {}
    tell_id = int(ents[tell_name].get("id", 0))

    writer.add_entity("разболтать", {"kind": "action"})
    spoil = ents.get("разболтать") or {}
    spoil_id = int(spoil.get("id", 0))

    writer.add_entity(tell_name, {
        "audience_canon": {"0": tell_name, "1": "разболтать"}})

    rules = box.setdefault("synapses", [])
    if spoil_id and not any(
            r.get("command") == "decr"
            and int(r.get("match", {}).get("action_id", 0)) == spoil_id
            for r in rules):
        rules.append({
            "id": writer._alloc_id(),
            "command": "decr", "weight": 255,
            "match": {"action_id": spoil_id, "audience_id": 1,
                      "subject_role": "target"},
        })
    share = ents.get("поделиться") or {}
    share_id = int(share.get("id", 0)) if isinstance(share, dict) else 0
    if share_id and not any(
            r.get("command") == "incr"
            and int(r.get("match", {}).get("action_id", 0)) == share_id
            for r in rules):
        rules.append({
            "id": writer._alloc_id(),
            "command": "incr", "weight": 60,
            "match": {"action_id": share_id,
                      "partner_roles": ["recipient", "obj"],
                      "partner_animated": True},
        })
    return {"tell_id": tell_id, "spoil_id": spoil_id,
            "share_id": share_id, "box": box_name}


def _add_aggression_manifestation(writer, verbs_for_aggression: List[str]) -> List[int]:
    """Единичная ручная пометка: какие действия — проявления агрессии.

    RuWordNet не связывает «агрессию» с действиями («сожрать»): это ручная
    пометка (как в старой базе), отдельным списком глаголов.
    """
    ents = writer.draft.get("entities", {})
    agg = ents.get("агрессия") or {}
    agg_id = int(agg.get("id", 0)) if isinstance(agg, dict) else 0
    added: List[int] = []
    if not agg_id:
        return added
    for verb in verbs_for_aggression:
        card = ents.get(verb) or {}
        vid = int(card.get("id", 0)) if isinstance(card, dict) else 0
        if not vid:
            continue
        exists = any(
            int(s.get("source", 0)) == agg_id
            and int(s.get("target", 0)) == vid
            and (s.get("rel") or "").upper() == "REL_AGGRESSION"
            for s in writer.draft.get("synapses", []))
        if not exists:
            writer.add_synapse(agg_id, vid, "REL_AGGRESSION", 200)
            added.append(vid)
    return added


def build(story_text: str, wiki_lead: str = "",
          out_path: Optional[str] = None,
          manifest_verbs: Optional[List[str]] = None) -> Dict:
    """Собрать базу рассказа: учитель + шаблон модели + ручная пометка."""
    tmpdir = tempfile.mkdtemp(prefix="amanda_story_")
    base_path = os.path.join(tmpdir, "base.json")
    draft_path = os.path.join(tmpdir, "draft.json")
    json.dump({"entities": {}, "synapses": []}, open(base_path, "w"))
    json.dump({"entities": {}, "synapses": []}, open(draft_path, "w"))
    writer = AmandaWriter(base_path=base_path, draft_path=draft_path)
    teacher = TextTeacher(writer=writer)

    text = (wiki_lead + "\n" + story_text).strip()
    stats = teacher.train(text)

    # ящик доверия — тот, что построил учитель (result_relation REL_TRUST)
    box_name = ""
    for name, card in writer.draft.get("entities", {}).items():
        if isinstance(card, dict) and card.get("result_relation") == \
                "REL_TRUST":
            box_name = name
            break
    model = attach_model(writer)
    note = _add_publicity_note(writer, box_name) if box_name else {}
    manifests = _add_aggression_manifestation(
        writer, manifest_verbs if manifest_verbs is not None else ["сожрать"])

    base = json.loads(json.dumps(writer.draft))
    base.setdefault("boxes", {})
    if out_path:
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(base, fh, ensure_ascii=False, indent=1)
    return {"stats": stats, "model": model, "note": note,
            "manifests": manifests,
            "entities": len(base.get("entities", {})),
            "synapses": len(base.get("synapses", [])),
            "box": box_name, "out": out_path or ""}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--story", required=True, help="файл рассказа")
    ap.add_argument("--out", default="", help="куда писать JSON базы")
    ap.add_argument("--wiki", default="доверие",
                    help="статья Википедии о ключевом понятии")
    ap.add_argument("--manifest", default="сожрать",
                    help="глаголы-проявления агрессии через запятую")
    args = ap.parse_args(argv)
    story = open(args.story, encoding="utf-8").read()
    lead = _wiki_lead(args.wiki) if args.wiki else ""
    verbs = [v.strip() for v in args.manifest.split(",") if v.strip()]
    res = build(story, lead, args.out or None, manifest_verbs=verbs)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
