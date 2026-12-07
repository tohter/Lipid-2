#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ПРОВЕРКА ПАР ПО RuWordNet: родитель в цепочке гиперонимов (до 3 ступеней).

Запуск:
  python tools/rwn_check.py [путь/к/pairs.json] [--depth 3] [--json]
  python tools/rwn_check.py --pair орёл птица --pair пшеница злак

По умолчанию читает `tests/heldout/parents_gold.json` (поле `pairs`).
Формат файла: {"pairs": [{"child": "...", "parent": "..."}, ...]}
или просто список таких объектов.

Статусы:
  подтверждено     — родитель найден среди гиперонимов ребёнка (1..depth);
  не подтверждено  — ребёнок в RuWordNet есть, родителя в цепочке нет;
  слово неизвестно — ребёнка нет в RuWordNet.

«Не подтверждено» НЕ означает «неверно»: RuWordNet неполон. Это сигнал
для карантина кандидатов, а не приговор.
"""
import argparse
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PAIRS = os.path.join(ROOT, "tests", "heldout", "parents_gold.json")

CONFIRMED = "подтверждено"
NOT_CONFIRMED = "не подтверждено"
UNKNOWN = "слово неизвестно"


def normalize_lemma(value: Any) -> str:
    s = str(value or "").strip().lower().replace("ё", "е")
    s = re.sub(r"\s+", " ", s)
    return s.strip(" .,;:!?\"'«»")


def parent_variants(parent: str) -> set:
    """Варианты записи родителя: whole, без скобок, куски через запятую."""
    p = normalize_lemma(parent)
    out = {p} if p else set()
    if not p:
        return out
    no_paren = normalize_lemma(re.sub(r"\([^)]*\)", "", p))
    if no_paren:
        out.add(no_paren)
    before_paren = normalize_lemma(p.split("(", 1)[0])
    if before_paren:
        out.add(before_paren)
    for chunk in p.split(","):
        c = normalize_lemma(chunk)
        if c:
            out.add(c)
        c_no_paren = normalize_lemma(re.sub(r"\([^)]*\)", "", chunk))
        if c_no_paren:
            out.add(c_no_paren)
    return {x for x in out if x}


def synset_names(synset) -> set:
    names = {normalize_lemma(getattr(synset, "title", ""))}
    try:
        for sense in synset.senses:
            names.add(normalize_lemma(getattr(sense, "name", "")))
    except Exception:
        pass
    names.discard("")
    return names


def _child_synsets(wn, child: str) -> List:
    seen = set()
    out = []
    for sense in wn.get_senses(child):
        syn = sense.synset
        if syn is not None and syn.id not in seen:
            seen.add(syn.id)
            out.append(syn)
    return out


def find_hypernym(wn, child: str, parent: str,
                  depth: int = 3) -> Dict:
    """Ищет родителя в цепочке гиперонимов ребёнка до `depth` ступеней."""
    c = normalize_lemma(child)
    if not c:
        return {"status": UNKNOWN, "level": None, "chain": [],
                "child_known": False, "parent_known": False}
    synsets = _child_synsets(wn, c)
    parent_known = bool(wn.get_senses(normalize_lemma(parent)))
    if not synsets:
        return {"status": UNKNOWN, "level": None, "chain": [],
                "child_known": False, "parent_known": parent_known}

    wanted = parent_variants(parent)
    visited = {s.id for s in synsets}
    frontier = list(synsets)
    chain = []
    for level in range(1, max(1, depth) + 1):
        next_frontier = []
        level_titles = []
        for syn in frontier:
            try:
                hypernyms = list(syn.hypernyms)
            except Exception:
                hypernyms = []
            for h in hypernyms:
                names = synset_names(h)
                level_titles.append(getattr(h, "title", ""))
                if names & wanted:
                    chain.append(getattr(h, "title", ""))
                    return {"status": CONFIRMED, "level": level,
                            "chain": chain, "child_known": True,
                            "parent_known": parent_known}
                if h.id not in visited:
                    visited.add(h.id)
                    next_frontier.append(h)
        # сохраняем уровень в цепочке только для показа (не обязательно)
        chain.extend(level_titles)
        frontier = next_frontier
        if not frontier:
            break
    return {"status": NOT_CONFIRMED, "level": None, "chain": chain,
            "child_known": True, "parent_known": parent_known}


def load_pairs(path: str) -> List[Dict]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get("pairs") or []
    out = []
    for item in data or []:
        if not isinstance(item, dict):
            continue
        child = item.get("child") or item.get("hyponym")
        parent = item.get("parent") or item.get("hypernym")
        if child and parent:
            out.append({
                "id": item.get("id", ""),
                "child": str(child),
                "parent": str(parent),
                "verdict": item.get("verdict", ""),
            })
    return out


def run(pairs: List[Dict], depth: int = 3, as_json: bool = False) -> Dict:
    from ruwordnet import RuWordNet

    wn = RuWordNet()
    results = []
    for item in pairs:
        found = find_hypernym(wn, item["child"], item["parent"], depth)
        results.append({**item, **found})

    summary = {
        CONFIRMED: sum(1 for r in results if r["status"] == CONFIRMED),
        NOT_CONFIRMED: sum(1 for r in results if r["status"] == NOT_CONFIRMED),
        UNKNOWN: sum(1 for r in results if r["status"] == UNKNOWN),
    }
    out = {"depth": depth, "summary": summary, "results": results}

    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return out

    print("=" * 78)
    print("RuWordNet: проверка пар (глубина до %d)" % depth)
    print("=" * 78)
    print("Пар: %d | %s: %d | %s: %d | %s: %d"
          % (len(results), CONFIRMED, summary[CONFIRMED],
             NOT_CONFIRMED, summary[NOT_CONFIRMED],
             UNKNOWN, summary[UNKNOWN]))
    print("-" * 78)
    for r in results:
        chain = " > ".join(str(x) for x in (r.get("chain") or [])[:4])
        note = ""
        if r["status"] == NOT_CONFIRMED and not r["parent_known"]:
            note = " (родителя нет в RuWordNet)"
        print("%-6s %-18s -> %-32s %-17s %s%s"
              % (r.get("id", ""), r["child"][:18], r["parent"][:32],
                 r["status"], chain[:28], note))
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Проверка пар по цепочке гиперонимов RuWordNet.")
    parser.add_argument("pairs", nargs="?", default=DEFAULT_PAIRS,
                        help="JSON с парами (по умолчанию parents_gold.json)")
    parser.add_argument("--pair", nargs=2, action="append", metavar=("CHILD", "PARENT"),
                        help="проверить одну пару (можно повторять)")
    parser.add_argument("--depth", type=int, default=3, help="глубина, по умолчанию 3")
    parser.add_argument("--json", action="store_true", help="машинный вывод")
    args = parser.parse_args(argv)

    if args.pair:
        pairs = [{"id": "", "child": c, "parent": p, "verdict": ""}
                 for c, p in args.pair]
    else:
        pairs = load_pairs(args.pairs)
    run(pairs, args.depth, args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
