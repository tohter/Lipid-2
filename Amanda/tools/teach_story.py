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


def _wiki_lead(title: str) -> str:
    """Лид статьи Википедии по названию (локальный индекс, без сети)."""
    from tools import wiki_search as ws
    row = ws.title_exact(title.lower())
    return (row or {}).get("lead") or ""


def build(story_text: str, wiki_lead: str = "",
          out_path: Optional[str] = None) -> Dict:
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
    # Шаблон модели и единичные ручные правки применяются в самом
    # TextTeacher.train (данные: knowledge_template.json, manual_notes.json).
    model = {}
    for name, card in writer.draft.get("entities", {}).items():
        if not isinstance(card, dict):
            continue
        if card.get("kind") == "knowledge":
            model["knowledge"] = card.get("id")
        elif card.get("kind") == "emotion" and card.get("box"):
            model["emotions"] = card.get("id")
        elif card.get("semantic") == "aggression":
            model["aggression"] = card.get("id")
    model["box"] = box_name
    note = {}
    manifests = []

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
    args = ap.parse_args(argv)
    story = open(args.story, encoding="utf-8").read()
    lead = _wiki_lead(args.wiki) if args.wiki else ""
    res = build(story, lead, args.out or None)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
