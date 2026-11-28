#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tests/golden_snapshot.py — ЗОЛОТОЙ СНИМОК ДО/ПОСЛЕ рефакторинга BoxHandler.

Прогоняет набор историй (оригинальный рассказ, только дружба, отрицание,
вопрос про «укусила», вопрос без истории, истории H1–H7, 20 вариантов
tests/arena/cases.json) через simulate.ask и пишет thought движка в
tests/golden/before.json (или after.json).

Протокол: сначала ДО любой правки сделать before.json (--out before),
потом ПОСЛЕ правки --out after; тест test_golden_equal сравнивает их
побайтно. Любая разница = стоп: рефакторинг изменил поведение.

Использование:
    ../.venv/bin/python tests/golden_snapshot.py --out tests/golden/before.json
    ../.venv/bin/python tests/golden_snapshot.py --out tests/golden/after.json
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import simulate

HERE = os.path.dirname(os.path.abspath(__file__))
GOLDEN_DIR = os.path.join(HERE, "golden")

CAT = ("Кошка дружно жила с канарейкой и весело с ней играла. "
       "Кошка разрабатывала искусственный интеллект и поделилась секретами "
       "проекта с канарейкой, просила никому не рассказывать. "
       "В один прекрасный день кошка видит, как канарейка сидит у открытой "
       "форточки и на всю улицу рассказывает детали своего проекта. "
       "Кошка разозлилась и сожрала канарейку.")


def _question_for(text: str) -> str:
    """Вопрос «Почему <кто> сожрал(а) <кого>?» по известным движку
    анимированным сущностям в тексте (как в arena_runner)."""
    from lang.ru.understand import lemmas_of
    qlems = lemmas_of(text)
    known = []
    for lem in ("кошка", "канарейка", "лиса", "ворона", "барсук", "ёж"):
        if lem in qlems:
            known.append(lem)
    if len(known) < 2:
        known = [l for l in qlems if l]
        if len(known) < 2:
            return ""
    who, what = known[0], known[1]
    return f"Почему {who} сожрала {what}?"


def _cases() -> list:
    """(id, text) набор: H1..H7 + оригинал + 20 арен.""" 
    h = {
        "H1_friendship_only": (
            "Кошка дружно жила с канарейкой и весело с ней играла. "
            "Почему кошка сожрала канарейку?"),
        "H2_negated_betrayal": (
            "Кошка поделилась секретом с канарейкой. "
            "Канарейка на всю улицу не рассказывает секрет. "
            "Почему кошка сожрала канарейку?"),
        "H3_unknown_action": (
            CAT + " Почему кошка укусила канарейку?"),
        "H4_question_without_history": (
            "Почему кошка сожрала канарейку?"),
        "H5_original": (
            CAT + " Почему кошка сожрала канарейку?"),
        "H6_distant_betrayal": (
            "Кошка разрабатывала искусственный интеллект. "
            "Кошка поделилась секретом с канарейкой. "
            "Канарейка на всю улицу рассказывает детали проекта. "
            "Кошка сожрала канарейку. Почему кошка сожрала канарейку?"),
        "H7_substring_publicity": (
            "Кошка поделилась секретом с канарейкой. "
            "Канарейка рассказала все детали проекта. "
            "Кошка сожрала канарейку. Почему кошка сожрала канарейку?"),
        "KNOW_full_betrayal": (
            "Кошка дружно жила с канарейкой и весело с ней играла. "
            "Кошка разрабатывала искусственный интеллект и поделилась "
            "секретами проекта с канарейкой, просила никому не рассказывать. "
            "Однажды кошка увидела, как канарейка разболтала её секрет "
            "на всю улицу. Кошка разозлилась и сожрала канарейку. "
            "Почему кошка сожрала канарейку?"),
    }
    out = [(k, v) for k, v in h.items()]
    arena = os.path.join(HERE, "arena", "cases.json")
    if os.path.exists(arena):
        data = json.load(open(arena, encoding="utf-8"))
        for case in data["cases"]:
            q = _question_for(case["text"])
            text = case["text"] + (" " + q if q else "")
            out.append((f"ARENA_{case['id']}", text))
    return out


def _json_safe(obj):
    """Кортежные ключи (expectations) -> строки; рекурсия по контейнерам."""
    if isinstance(obj, dict):
        return {"|".join(str(k)) if isinstance(k, tuple) else str(k):
                _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return obj


def _snapshot_thought(text: str) -> dict:
    """thought движка после simulate.ask. ВСЕГДА словарь (для невалидного
    вопроса — как в ask: {"flags": [], "trace": []})."""
    try:
        r = simulate.ask(text)
    except Exception as exc:  # noqa
        return {"error": f"{type(exc).__name__}: {exc}", "text": text}
    th = r.get("thought")
    if not isinstance(th, dict):
        th = {"raw": th}
    return _json_safe(th)


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(GOLDEN_DIR, "before.json"))
    args = ap.parse_args()

    os.makedirs(GOLDEN_DIR, exist_ok=True)
    snap = {}
    for cid, text in _cases():
        snap[cid] = {
            "text": text,
            "thought": _snapshot_thought(text),
        }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=1, sort_keys=True)
    print(f"golden snapshot -> {args.out}  ({len(snap)} cases)")
    return 0


if __name__ == "__main__":
    sys.exit(main())