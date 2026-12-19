#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ВОПРОСЫ К ПОЛЬЗОВАТЕЛЮ О СВЯЗЯХ (ночь §22, шаг 2).

Сон сначала пробует подтвердить связь из карантина сам (RuWordNet,
локальная Википедия, интернет). Если не вышло — связь попадает в очередь
вопросов. Этот инструмент показывает очередь и принимает ответы.

    python tools/sleep_questions.py              # показать очередь
    python tools/sleep_questions.py --yes 0      # ответить «да» на вопрос 0
    python tools/sleep_questions.py --no 1       # ответить «нет» на вопрос 1

Ответ «да» переносит связь в граф с `origin: "user"` и доверием 1.0;
«нет» удаляет её из карантина. Без `--yes/--no` ничего не меняет.

Сеть здесь не используется: вопросы — это то, что сон уже собрал.
"""
import argparse
import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from engine import sleep as sleep_module  # noqa: E402
from engine import trust as trust_module  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("base", nargs="?", default=os.path.join(
        _ROOT, "data", "lipid_base.json"),
        help="JSON-база (по умолчанию data/lipid_base.json)")
    ap.add_argument("--yes", type=int, default=None, metavar="N",
                    help="ответ «да» на вопрос N")
    ap.add_argument("--no", type=int, default=None, metavar="N",
                    help="ответ «нет» на вопрос N")
    ap.add_argument("--list", action="store_true",
                    help="только перечислить вопросы")
    args = ap.parse_args(argv)

    with open(args.base, encoding="utf-8") as handle:
        base = json.load(handle)

    if args.yes is not None or args.no is not None:
        idx = args.yes if args.yes is not None else args.no
        ok = args.yes is not None
        stats = sleep_module.answer_question(base, idx, ok)
        with open(args.base, "w", encoding="utf-8") as handle:
            json.dump(base, handle, ensure_ascii=False, indent=1)
        print("ответ принят:", stats)
        return 0

    pending = sleep_module.pending_questions(base)
    if not pending:
        print("очередь вопросов пуста")
        return 0
    print("ждут ответа: %d" % len(pending))
    for i, q in enumerate(base.get("questions") or []):
        if (q.get("status") or "waiting") != "waiting":
            continue
        print("  [%d] %s   (доверие %.2f)" % (
            i, q.get("ask") or "", float(q.get("confidence", 0.0))))
        for attempt in (q.get("attempts") or []):
            print("        уже проверено: %s" % attempt)
    print("\nответить: --yes N  или  --no N")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
