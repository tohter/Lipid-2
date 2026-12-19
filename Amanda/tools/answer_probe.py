#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""СКВОЗНАЯ ПРОВЕРКА: текст -> база (учитель + RWN + Вики) -> ответ «почему?».

Один прогон:
  1. build_base.build(text)  — собрать базу из текста и двух источников;
  2. think_why.think_why(question, base) — найти причину по графу;
  3. печать ответа и цитат-источников каждого ребра вывода.

Запуск:
  python tools/answer_probe.py --text /tmp/t1.txt \
      --question "Автомобиль подъехал к перекрёстку и остановился на красный. Почему он остановился?" \
      --out /tmp/base.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("AMANDA_OFFLINE", "1")


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description="текст -> база -> ответ почему")
    ap.add_argument("--text", required=True)
    ap.add_argument("--question", required=True)
    ap.add_argument("--out", default=None,
                    help="куда писать базу (по умолчанию — во временный каталог)")
    ap.add_argument("--depth", type=int, default=1)
    ap.add_argument("--no-wiki", action="store_true")
    ap.add_argument("--wiki-limit", type=int, default=2)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    from tools import build_base as bb
    from lang.ru.think_why import think_why

    text = open(args.text, encoding="utf-8").read()
    if not args.out:
        import tempfile
        args.out = os.path.join(tempfile.gettempdir(), "answer_probe_base.json")
    log = (lambda *a, **k: None) if args.quiet else print
    base = bb.build(text, args.out, depth=args.depth, wiki=not args.no_wiki,
                    wiki_limit=args.wiki_limit, log=log)

    res = think_why(args.question, base)
    print("ВОПРОС:", args.question)
    if res.get("found"):
        print("ОТВЕТ :", res["answer"])
        chain = res.get("chain") or {}
        print("ЦЕПОЧКА:")
        for key in ("subject", "action", "attribute", "forbidder",
                    "forbidden"):
            if chain.get(key):
                print("   %-10s %s" % (key, chain[key]))
        for q in chain.get("quotes") or []:
            print("   цитата:", q[:200])
    else:
        print("ОТВЕТ : — (причина не найдена в базе)")
    if os.path.exists(args.out):
        print("база:", args.out,
              "сущностей", len(base.get("entities", {})),
              "синапсов", len(base.get("synapses", [])))
    return 0 if res.get("found") else 1


if __name__ == "__main__":
    sys.exit(main())
