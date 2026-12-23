#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""КАРАНТИН СПОРНЫХ КАРТОЧЕК ПОНЯТИЙ (§10 инструкции).

Автосборщик кладёт в `spornye.json` карточки, которые сам собрать не
смог (непонятное значение, нет родителя, нет толкования). Этот инструмент
переносит их в очередь вопросов БАЗЫ (`questions` в lipid_base.json/db) —
человек разбирает их в режиме учителя.

Запись вопроса:
  {
    "kind": "card",
    "ask": "карточка «невезуха»: непонятно значение",
    "card": {...},                # заготовка карточки как собралась
    "word": "невезуха",
    "confusion": ["sense"],       # sense|parent|description|synonyms
    "candidates": [ {...}, ... ], # варианты с глоссами (из синсетов)
    "attempts": ["RuWordNet: ...", "Викисловарь: ..."],
    "status": "waiting",
    "origin": "autobuild",
    "confidence": 0.0
  }

Запуск:
  .venv/bin/python Amanda/tools/cards_quarantine.py spornye.json
  .venv/bin/python Amanda/tools/cards_quarantine.py spornye.json --dry
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AMANDA = os.path.dirname(HERE)
ROOT = os.path.dirname(AMANDA)
if AMANDA not in sys.path:
    sys.path.insert(0, AMANDA)
if ROOT not in sys.path:
    sys.path.append(ROOT)

BASE_JSON = os.path.join(AMANDA, "data", "lipid_base.json")

# Причина в spornye.json -> в чём именно не поняла (confusion)
CONFUSION_RULES = (
    ("нет толкования", "description"),
    ("нет родителя", "parent"),
    ("родитель-заглушка", "parent"),
    ("значение не подтверждено", "sense"),
    ("полисемное", "sense"),
    ("нет в RuWordNet", "sense"),
    ("нет синонимов", "synonyms"),
)


def confusion_of(reason):
    """Список: кого именно не поняла (sense/parent/description/synonyms)."""
    out = []
    r = (reason or "").lower()
    for marker, kind in CONFUSION_RULES:
        if marker.lower() in r and kind not in out:
            out.append(kind)
    return out or ["sense"]


def candidates_of(word, limit=4):
    """Варианты значения слова с глоссами (из синсетов RuWordNet)."""
    try:
        from teachers import lexicon as lex
        synsets = lex._synsets_of(word) or []
    except Exception:
        return []
    out = []
    for s in synsets[:limit]:
        out.append({
            "id": s.get("id", ""),
            "title": (s.get("title") or "").strip(),
            "gloss": (s.get("definition") or "").strip()[:160],
            "senses": (s.get("senses") or [])[:4],
        })
    if not out:
        # RuWordNet слова не знает — кандидат один: то, что дал Викисловарь
        try:
            from tools.facts_probe import _sqlite_lead, WIKT
            lead = (_sqlite_lead(WIKT, word) or "").strip()
        except Exception:
            lead = ""
        if lead:
            out.append({"id": "", "title": word.lower(), "gloss": lead[:160],
                        "senses": []})
    return out


def question_for(entry):
    """Запись spornye.json -> запись вопроса для базы."""
    card = entry.get("card") or {}
    word = card.get("lemma") or entry.get("word") or ""
    reason = entry.get("reason") or ""
    conf = confusion_of(reason)
    where = ", ".join(conf)
    return {
        "kind": "card",
        "ask": "карточка «%s»: непонятно (%s) — %s" % (word, where, reason),
        "word": word,
        "card": card,
        "confusion": conf,
        "candidates": candidates_of(word),
        "attempts": ["автосборщик: %s" % reason],
        "status": "waiting",
        "origin": "autobuild",
        "confidence": 0.0,
    }


def add_questions(base, spornye, dry=False):
    """Дописать вопросы в base['questions']. Возвращает число добавленных."""
    questions = base.setdefault("questions", [])
    have = {(q.get("word"), (q.get("ask") or "")[:60])
            for q in questions if q.get("kind") == "card"}
    added = 0
    for entry in spornye:
        q = question_for(entry)
        key = (q["word"], q["ask"][:60])
        if key in have:
            continue
        if not dry:
            questions.append(q)
        have.add(key)
        added += 1
    return added


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("spornye", help="файл spornye.json от cards_autobuild")
    ap.add_argument("--base", default=BASE_JSON, help="JSON-база")
    ap.add_argument("--dry", action="store_true", help="только показать")
    args = ap.parse_args(argv)

    with open(args.spornye, encoding="utf-8") as fh:
        spornye = json.load(fh)
    if not spornye:
        print("спорных нет")
        return 0
    with open(args.base, encoding="utf-8") as fh:
        base = json.load(fh)

    added = add_questions(base, spornye, dry=args.dry)
    if not args.dry and added:
        with open(args.base, "w", encoding="utf-8") as fh:
            json.dump(base, fh, ensure_ascii=False, indent=1)
    print("в карантин: %d (всего в очереди %d)"
          % (added, len(base.get("questions") or [])))
    for e in spornye:
        q = question_for(e)
        print("  -", q["ask"][:100])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
