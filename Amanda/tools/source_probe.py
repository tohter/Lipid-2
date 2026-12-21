#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ОПРОБОВАТЬ ИСТОЧНИКИ ПО ОЧЕРЕДИ (один -> другой -> сверка с третьим).

Собирает упорядоченную цепочку из уже существующих проверок:
  локально (без сети): Википедия-индекс, RuWordNet, Викисловарь;
  онлайн (только explicit online): Грамота, kartaslov.ru, Википедия/OpenAlex,
  Wikidata, OpenAlex-фраза.

Сама механика падения/сверки — `engine/source_chain.py`. Здесь только
адаптеры источников к общему виду `{status, kind, quote, why}`. Вид
свидетельства сохраняется: `sign`/`object` сильные, `quote` слабая
(фраза есть, но не знак), `fact` фактическая.

Запуск:
  python tools/source_probe.py --pair доверие риск --rel DECREASES
  python tools/source_probe.py --pair никотин алкалоид --online --json
  python tools/source_probe.py --pairs pairs.json --online
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from engine import source_chain  # noqa: E402

os.environ.setdefault("AMANDA_OFFLINE", "1")


def _wiki_local(task: Dict) -> Dict:
    from teachers import train_sources
    votes = train_sources.wiki_votes(task["a"], task["b"], limit=3)
    if not votes:
        return {"status": "unknown", "why": "no_hit"}
    return {"status": "yes", "kind": "quote", "quote": votes[0]["quote"],
            "why": "index_lead", "hits": len(votes)}


def _rwn_local(task: Dict) -> Dict:
    from teachers import train_sources
    rel = str(task.get("rel") or "").upper()
    votes = train_sources.rwn_votes(task["a"], task["b"])
    hits = [v for v in votes if v.get("rel") == rel]
    if not hits:
        return {"status": "unknown", "why": "no_hit"}
    return {"status": "yes", "kind": "relation",
            "quote": hits[0].get("quote", ""), "why": "graph",
            "hits": len(hits)}


def _wikt_local(task: Dict) -> Dict:
    from teachers import train_sources
    votes = train_sources.wikt_votes(task["a"], task["b"])
    if not votes:
        return {"status": "unknown", "why": "no_hit"}
    return {"status": "yes", "kind": "quote", "quote": votes[0]["quote"],
            "why": "wikt_definition", "hits": len(votes)}


def _gramota(task: Dict) -> Dict:
    from tools import gramota_check
    a, b = task["a"], task["b"]
    rel = str(task.get("rel") or "").upper()
    st = task.get("source_type")
    if gramota_check.offline():
        return {"status": "unknown", "why": "offline"}
    if rel in ("INCREASES", "DECREASES"):
        got = gramota_check.check_edge(a, b, rel, source_type=st)
        if got.get("ok"):
            return {"status": "yes", "kind": "sign",
                    "quote": "gramota: sign %s (%s)" % (
                        got.get("sign"), got.get("why")),
                    "why": got.get("why", "sign")}
        if got.get("why") == "conflict":
            return {"status": "conflict", "kind": "sign",
                    "why": "sign_conflict", "sign": got.get("sign")}
        if got.get("why") == "self_source":
            return {"status": "self_source", "why": "self_source"}
        return {"status": "unknown", "why": got.get("why", "none")}
    if rel == "OBJECT_OF":
        if gramota_check.confirms_object(a, b, source_type=st):
            return {"status": "yes", "kind": "object",
                    "quote": "gramota: object %s of %s" % (b, a),
                    "why": "bts_object"}
        return {"status": "unknown", "why": "no_object"}
    return {"status": "unknown", "why": "unsupported"}


def _kartaslov(task: Dict) -> Dict:
    from tools import kartaslov_check
    got = kartaslov_check.check_edge(task["a"], task["b"],
                                     task.get("rel", ""),
                                     source_type=task.get("source_type"))
    if got.get("ok"):
        return {"status": "yes", "kind": "quote",
                "quote": got.get("quote", ""),
                "why": got.get("how") or got.get("why", "quote"),
                "hits": got.get("hits", 0)}
    return {"status": "unknown", "why": got.get("why", "none")}


def _web(task: Dict) -> Dict:
    from engine import web_check
    got = web_check.check_edge(task["a"], task["b"],
                               str(task.get("rel") or "").upper(),
                               source_type=task.get("source_type"))
    if got.get("sign") and got.get("ok"):
        return {"status": "yes", "kind": "sign",
                "quote": got.get("quote") or "web: sign %s" % got.get("sign"),
                "why": "sign"}
    if got.get("why") == "conflict":
        return {"status": "conflict", "kind": "sign",
                "why": "sign_conflict", "sign": got.get("sign")}
    if got.get("why") == "self_source":
        return {"status": "self_source", "why": "self_source"}
    if got.get("quote"):
        return {"status": "yes", "kind": "quote",
                "quote": got.get("quote"), "why": "quote"}
    return {"status": "unknown", "why": got.get("why", "none")}


def _wd(task: Dict) -> Dict:
    from engine import web_check
    if web_check.wd_entity(task["a"], task["b"],
                           source_type=task.get("source_type")):
        return {"status": "yes", "kind": "fact",
                "quote": "wikidata: both entities", "why": "entity"}
    return {"status": "unknown", "why": "no_entity"}


def _oa(task: Dict) -> Dict:
    from engine import web_check
    if web_check.oa_mention(task["a"], task["b"]):
        return {"status": "yes", "kind": "fact",
                "quote": "openalex: phrase %s %s" % (task["a"], task["b"]),
                "why": "mention"}
    return {"status": "unknown", "why": "no_mention"}


def build_sources(rel: str = "MENTIONS", online: bool = False,
                  use_web: bool = True) -> List[Dict]:
    """Упорядоченный список источников: локальные, затем (если online) сеть."""
    rel = str(rel or "").upper()
    srcs: List[Dict] = [
        {"name": "wiki", "check": _wiki_local},
        {"name": "rwn", "supports": ("IS_A", "RELATED", "DOMAIN"),
         "check": _rwn_local},
        {"name": "wikt", "check": _wikt_local},
    ]
    if online:
        srcs += [
            {"name": "gramota",
             "supports": ("INCREASES", "DECREASES", "OBJECT_OF"),
             "check": _gramota},
            {"name": "kartaslov", "check": _kartaslov},
        ]
        if use_web:
            srcs += [
                {"name": "web", "check": _web},
                {"name": "wd_entity", "check": _wd},
                {"name": "oa_mention", "check": _oa},
            ]
    return srcs


def probe_edge(a: str, b: str, rel: str = "MENTIONS", *,
               online: bool = False, source_type: Optional[str] = None,
               corroborate: bool = False, use_web: bool = True) -> Dict:
    """Опросить источники по очереди; вернуть результат `source_chain`."""
    task = {"a": a, "b": b, "rel": rel, "source_type": source_type}
    if (source_type or "").strip().lower() == "encyclopedia":
        # Википедия сама себя не подтверждает: локальный индекс и web/wiki
        # не спрашиваем; независимые внешние (грамота/kartaslov/…) можно.
        task["self_source"] = ["wiki", "web"]
    sources = build_sources(rel, online=online, use_web=use_web)
    return source_chain.run_chain(task, sources, corroborate=corroborate)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="цепочка источников")
    ap.add_argument("--pair", nargs=2, action="append", default=[],
                    metavar=("A", "B"))
    ap.add_argument("--pairs", help="JSON-файл: [[a,b], ...]")
    ap.add_argument("--rel", default="MENTIONS")
    ap.add_argument("--source-type", default=None)
    ap.add_argument("--online", action="store_true")
    ap.add_argument("--corroborate", action="store_true")
    ap.add_argument("--no-web", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    pairs = [list(x) for x in args.pair]
    if args.pairs:
        with open(args.pairs, encoding="utf-8") as fh:
            pairs += [list(x) for x in json.load(fh)]
    out = [probe_edge(a, b, args.rel, online=args.online,
                      source_type=args.source_type,
                      corroborate=args.corroborate,
                      use_web=not args.no_web)
           for a, b in pairs]
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for r in out:
            print("%s + %s [%s]: %s kind=%s source=%s verified=%s" % (
                r["a"], r["b"], r["rel"], r["status"], r["kind"],
                r["source"], r["verified_by"]))
            if r.get("quote"):
                print("   quote:", r["quote"][:200])
            for t in r["tried"]:
                print("   %-10s %-11s %s" % (
                    t["source"], t["status"], t.get("why") or t.get("kind")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
