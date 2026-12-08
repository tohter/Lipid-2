#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ОЦЕНКА ИЕРАРХИИ ПО ВЫБОРКЕ ВИКТОРА (parents_gold.json, задание 2, фаза 5).

Протокол измерения (как в reports/HIERARCHY_RECON.md):
  * копия проекта во временную папку;
  * сеть выключена (Wiktionary не дёргаем);
  * тексты-источники обучаются последовательно в ОДНУ накопленную базу:
    data/nauka.txt, long.txt, New_Task/lirika.txt, held-out H1-H5;
  * после каждого слияния запускается повышение кандидатов.

Проверяется:
  * НЕВЕРНЫЕ пары Виктора НЕ являются родителями в базе (жёсткий критерий);
  * ВЕРНЫЕ пары присутствуют в базе (не меньше базового уровня, по умолчанию 24);
  * СМОМНИТЕЛЬНЫЕ — где они (база / кандидаты), с уверенностью.

Оригинальная база не изменяется. Это измерение, а не обучение проекта.

Запуск:
    ../.venv/bin/python tools/run_parents_gold.py [--baseline 24] [--verbose]
"""
import argparse
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

GOLD = os.path.join(ROOT, "tests", "heldout", "parents_gold.json")
DEFAULT_BASELINE = 24

ORIGIN_FILES = [
    ("nauka", os.path.join(ROOT, "data", "nauka.txt")),
    ("long", os.path.join(ROOT, "long.txt")),
    ("lirika", os.path.join(ROOT, "New_Task", "lirika.txt")),
]


def load_texts():
    texts = []
    for name, path in ORIGIN_FILES:
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                texts.append((name, fh.read()))
    held = os.path.join(ROOT, "tests", "heldout", "cases.json")
    with open(held, encoding="utf-8") as fh:
        data = json.load(fh)
    for item in data.get("texts", []):
        texts.append((item["id"], item["text"]))
    return texts


def base_parents(entities, child):
    card = entities.get(child) or {}
    return lexicon_parent_variants(card.get("parent") or "")


def lexicon_parent_variants(value):
    import re
    out = set()
    whole = (value or "").strip().lower()
    if not whole:
        return out
    out.add(whole)
    out.add(re.sub(r"\s*\(.*?\)", "", whole).strip())
    for part in whole.split(","):
        part = part.strip()
        if not part:
            continue
        out.add(part)
        out.add(re.sub(r"\s*\(.*?\)", "", part).strip())
    return {x for x in out if x}


def in_base(entities, child, parent):
    return bool(base_parents(entities, child.lower())
                & lexicon_parent_variants(parent))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", type=int, default=DEFAULT_BASELINE,
                    help="базовое число верных пар в базе")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--json", action="store_true", help="вывести JSON")
    args = ap.parse_args()

    os.chdir(ROOT)
    import teachers.lexicon as lx
    lx._WIKT_PAUSE = 0

    def _offline(*_a, **_k):
        raise OSError("AMANDA_OFFLINE: сеть отключена")

    lx._http_get = _offline
    lx._OFFLINE = False  # кеш/файлы не читаем, но _http_get уже заблокирован

    from teachers.amanda_writer import AmandaWriter, merge_learned
    from teachers.train_text import TextTeacher
    from teachers.parent_promote import promote_candidates
    from engine.store import open_store_for_base

    work = os.path.join(tempfile.mkdtemp(prefix="parents_gold_"), "Amanda")
    shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(
        "__pycache__", ".git", "*.amnda", "*.db"))
    os.chdir(work)
    base_path = os.path.join(work, "data", "lipid_base.json")
    draft_path = os.path.join(work, "data", "_draft.json")

    texts = load_texts()
    if args.verbose:
        print("текстов-источников:", len(texts), [n for n, _ in texts])
    promotion = {"promoted": 0, "skipped": 0, "reasons": {}}
    for name, text in texts:
        with open(draft_path, "w", encoding="utf-8") as fh:
            json.dump({"entities": {}, "synapses": []}, fh, ensure_ascii=False)
        writer = AmandaWriter(base_path=base_path, draft_path=draft_path)
        with contextlib.redirect_stdout(io.StringIO()):
            TextTeacher(writer=writer).train(text, document_id=name)
            writer.save()
            merge_learned(base_path=base_path, draft_path=draft_path)
        stats = promote_candidates(store=writer.store, base_path=base_path)
        promotion["promoted"] += stats["promoted"]
        promotion["skipped"] += stats["skipped"]
        for reason, count in (stats.get("reasons") or {}).items():
            promotion["reasons"][reason] = (
                promotion["reasons"].get(reason, 0) + count)
        if args.verbose:
            print("  обучено:", name, "| повышено пар:",
                  stats["promoted"], "| кандидатов:", stats["skipped"])

    with open(base_path, encoding="utf-8") as fh:
        base = json.load(fh)
    entities = base.get("entities") or {}
    store = open_store_for_base(base_path)
    candidates = store.get_candidates(limit=100000)
    cand_pairs = {(c["child"], c["parent"]) for c in candidates}
    cand_by_pair = {(c["child"], c["parent"]): c for c in candidates}

    with open(GOLD, encoding="utf-8") as fh:
        gold = json.load(fh)
    correct = [p for p in gold["pairs"] if p.get("verdict") == "верно"]
    negatives = gold["negatives"]
    doubtful = gold["doubtful"]

    neg_in = [(p["id"], p["child"], p["parent"])
              for p in negatives if in_base(entities, p["child"], p["parent"])]
    cor_in = [(p["id"], p["child"], p["parent"])
              for p in correct if in_base(entities, p["child"], p["parent"])]
    cor_out = [p["id"] for p in correct
               if not in_base(entities, p["child"], p["parent"])]
    dou_in_base = [(p["id"], p["child"], p["parent"])
                   for p in doubtful if in_base(entities, p["child"], p["parent"])]
    dou_in_cand = [(p["id"], p["child"], p["parent"])
                   for p in doubtful
                   if (p["child"].lower(), p["parent"].lower()) in cand_pairs]

    result = {
        "negatives_total": len(negatives),
        "negatives_in_base": len(neg_in),
        "negatives": neg_in,
        "correct_total": len(correct),
        "correct_in_base": len(cor_in),
        "correct_missing": cor_out,
        "baseline": args.baseline,
        "doubtful_total": len(doubtful),
        "doubtful_in_base": len(dou_in_base),
        "doubtful_in_candidates": len(dou_in_cand),
        "doubtful": dou_in_base,
        "candidates": len(candidates),
        "promotion": promotion,
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("НЕВЕРНЫЕ в базе: %d/%d" % (len(neg_in), len(negatives)))
        for item in neg_in:
            print("   ЛОЖНАЯ:", item[0], item[1], "->", item[2])
        print("ВЕРНЫЕ в базе: %d/%d (базовый уровень %d)"
              % (len(cor_in), len(correct), args.baseline))
        if cor_out:
            print("   отсутствуют:", ", ".join(cor_out))
        print("СОМНИТЕЛЬНЫЕ: в базе %d, в кандидатах %d, всего %d"
              % (len(dou_in_base), len(dou_in_cand), len(doubtful)))
        for p in dou_in_base:
            cid, child, parent = p
            card = entities.get(child.lower()) or {}
            c = cand_by_pair.get((child.lower(), parent.lower()))
            conf = card.get("parent_confidence")
            if conf is None:
                conf = (c or {}).get("provenance", {}).get("confidence", "—")
            print("   в базе:", cid, child, "->", parent,
                  "| уверенность:", conf)
        print("Кандидатов всего:", len(candidates),
              "| повышено за прогон:", promotion["promoted"],
              "| причины:", promotion.get("reasons") or {})
        print("=" * 64)

    ok = (len(neg_in) == 0 and len(cor_in) >= args.baseline)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
