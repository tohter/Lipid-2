#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ВОПРОСЫ К ПОЛЬЗОВАТЕЛЮ: О СВЯЗЯХ (ночь §22, шаг 2) И О КАРТОЧКАХ (§10).

Сон сначала пробует подтвердить связь из карантина сам (RuWordNet,
локальная Википедия, интернет). Если не вышло — связь попадает в очередь
вопросов. Автосборщик карточек (tools/cards_quarantine.py) кладёт туда же
спорные КАРТОЧКИ (`kind: "card"`). Этот инструмент показывает очередь и
принимает ответы человека.

Связи (kind != "card"):
    python tools/sleep_questions.py              # показать очередь
    python tools/sleep_questions.py --yes 0      # ответить «да» на вопрос 0
    python tools/sleep_questions.py --no 1       # ответить «нет» на вопрос 1

Карточки (kind == "card", §10):
    python tools/sleep_questions.py --pick 2 1   # взять вариант 1 вопроса 2
    python tools/sleep_questions.py --text 2 "украшение из ленты"
                                                # дать своё описание/ответ
Ответ человека сохраняется с `origin: "user"` и `confidence: 1.0`.

Без --yes/--no/--pick/--text ничего не меняет. Сеть не используется.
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


def _card_questions(base):
    """[ (индекс_в_questions, запись) ] для карточек, ждущих ответа."""
    out = []
    for i, q in enumerate(base.get("questions") or []):
        if q.get("kind") != "card":
            continue
        if (q.get("status") or "waiting") != "waiting":
            continue
        out.append((i, q))
    return out


def _resolve_card(base, q, text):
    """Ответ пользователя по карточке: пишем в карточку и в вопрос."""
    card = q.setdefault("card", {})
    word = q.get("word") or card.get("lemma") or ""
    card["lemma"] = word
    if text:
        card["description"] = text
    card["origin"] = "user"
    card["confidence"] = 1.0
    q["status"] = "approved"
    q["answer"] = text or ""
    # карточку переносим в сущности базы (если ещё нет)
    ents = base.setdefault("entities", {})
    if word and word not in ents and card.get("parent"):
        ent = {k: v for k, v in card.items()
               if k in ("lemma", "description", "parent", "synonyms",
                        "relate")}
        ent["kind"] = "entity"
        ent["origin"] = "user"
        ents[word] = ent
    return q


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("base", nargs="?", default=os.path.join(
        _ROOT, "data", "lipid_base.json"),
        help="JSON-база (по умолчанию data/lipid_base.json)")
    ap.add_argument("--yes", type=int, default=None, metavar="N",
                    help="ответ «да» на вопрос N")
    ap.add_argument("--no", type=int, default=None, metavar="N",
                    help="ответ «нет» на вопрос N")
    ap.add_argument("--pick", nargs=2, type=int, metavar=("N", "M"),
                    help="для карточки-вопроса N взять вариант M")
    ap.add_argument("--text", nargs=2, metavar=("N", "ТЕКСТ"),
                    help="для карточки-вопроса N дать свой текст")
    ap.add_argument("--list", action="store_true",
                    help="только перечислить вопросы")
    args = ap.parse_args(argv)

    with open(args.base, encoding="utf-8") as handle:
        base = json.load(handle)

    # --- ответы по карточкам (§10) ---
    if args.pick is not None or args.text is not None:
        questions = base.get("questions") or []
        if args.pick is not None:
            idx, variant = args.pick
            if not (0 <= idx < len(questions)):
                print("нет вопроса %d" % idx)
                return 1
            q = questions[idx]
            cands = q.get("candidates") or []
            if not (0 <= variant < len(cands)):
                print("нет варианта %d (их %d)" % (variant, len(cands)))
                return 1
            chosen = cands[variant]
            text = chosen.get("gloss") or chosen.get("title") or ""
            card = q.setdefault("card", {})
            card["description"] = text
            card["parent"] = (chosen.get("title") or "").split(",")[0] \
                .strip().lower() or card.get("parent")
            _resolve_card(base, q, text)
        else:
            idx, text = int(args.text[0]), args.text[1]
            if not (0 <= idx < len(questions)):
                print("нет вопроса %d" % idx)
                return 1
            _resolve_card(base, questions[idx], text)
        with open(args.base, "w", encoding="utf-8") as handle:
            json.dump(base, handle, ensure_ascii=False, indent=1)
        print("ответ по карточке принят")
        return 0

    # --- ответы по связям ---
    if args.yes is not None or args.no is not None:
        idx = args.yes if args.yes is not None else args.no
        ok = args.yes is not None
        stats = sleep_module.answer_question(base, idx, ok)
        with open(args.base, "w", encoding="utf-8") as handle:
            json.dump(base, handle, ensure_ascii=False, indent=1)
        print("ответ принят:", stats)
        return 0

    # --- показ очереди ---
    pending = sleep_module.pending_questions(base)
    if not pending:
        print("очередь вопросов пуста")
        return 0
    print("ждут ответа: %d" % len(pending))
    for i, q in enumerate(base.get("questions") or []):
        if (q.get("status") or "waiting") != "waiting":
            continue
        if q.get("kind") == "card":
            print("  [%d] КАРТОЧКА  %s" % (i, q.get("ask") or ""))
            card = q.get("card") or {}
            if card.get("description"):
                print("        описание: %s" % card["description"][:100])
            for m, c in enumerate(q.get("candidates") or []):
                print("        вариант %d: %s — %s"
                      % (m, c.get("title", "")[:40],
                         (c.get("gloss") or "")[:70]))
            print("        ответить: --pick %d M  или  --text %d \"...\""
                  % (i, i))
            continue
        print("  [%d] %s   (доверие %.2f)" % (
            i, q.get("ask") or "", float(q.get("confidence", 0.0))))
        for attempt in (q.get("attempts") or []):
            print("        уже проверено: %s" % attempt)
    print("\nответить: --yes N / --no N  (связи),  --pick N M / --text N ... ("
          "карточки)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
