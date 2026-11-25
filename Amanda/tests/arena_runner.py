#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tests/arena_runner.py — АРЕНА Amanda.

Прогоняет размеченные варианты рассказа (cases.json, 20 шт.) через
simulate.ask и записывает, что движок реально вывел: события, линии,
статус ответа, совпадение с разметкой. Это НЕ оценка качества — это честный
ЗАМЕР способности нового ядра на размеченном наборе.

Итог ДО/ПОСЛЕ: сколько вариантов дали предательство/ответ и совпали ли с
разметкой. Варианты «вне модели» (глагол/сущность не в базе) помечаются
«вне модели», не притягиваются к предательству.
"""
import json, os, re, sys, io

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "Amanda"))

import simulate
from lang.ru.understand import lemmas_of

ARENA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arena", "cases.json")


def _question_for(text: str) -> str:
    """Из рассказа строим вопрос «Почему <кто> сожрал(а) <кого>?».

    Берём двух первых разных одушевлённых участников из известных движку
    анимированных сущностей, присутствующих в тексте."""
    qlems = lemmas_of(text)
    known = []
    for lem in ("кошка", "канарейка", "лиса", "ворона", "барсук", "ёж"):
        if lem in qlems:
            known.append(lem)
    if len(known) < 2:
        # fallback: любой одушевлённый из текста (без проверки базы)
        known = [l for l in qlems if l]
        if len(known) < 2:
            return ""
    who, what = known[0], known[1]
    return f"Почему {who} сожрала {what}?"


def pass_rule(r: dict) -> bool:
    """Правило «прохода» по разметке (эксперимент «только данные»).

    trust_breach  -> ПРОХОД если betrayal_line == True (движок вывел предательство).
    no_frame      -> ПРОХОД если betrayal_line == False (не выдумал предательство).
    tactlessness  -> ПРОХОД если betrayal_line == False (бестактность != предательство).
    Ложное предательство и пропущенное предательство — ПРОВАЛ.
    """
    if r["expected"] == "trust_breach":
        return bool(r["betrayal_line"])
    # no_frame, tactlessness и прочее: честный отказ без предательства
    return not r["betrayal_line"]


def run_case(case: dict) -> dict:
    """Один вариант -> что движок вывел."""
    text = case["text"]
    expected = case["label"]
    question = _question_for(text)
    res = simulate.ask(text + " " + question if question else text)
    lines = res["lines"]
    report = res["report"]
    events = res.get("events", [])
    r = {
        "id": case["id"],
        "split": case["split"],
        "expected": expected,
        "strength": case.get("strength", 0),
        "question": question,
        "events": events,
        "betrayal_line": any("ПРЕДАТЕЛЬСТВО" in l for l in lines),
        "aggression_line": any(l.startswith("aggression:") for l in lines),
        "expectation_line": any("ожидание" in l for l in lines),
        "answer_status": res.get("answer_status", "unknown"),
        "answer": res["answer"],
        "lines": lines,
        "mood": report.get("mood", {}),
    }
    r["pass"] = pass_rule(r)
    return r


def main() -> int:
    data = json.load(open(ARENA, encoding="utf-8"))
    rows = []
    print("=== АРЕНА: замер способности ядра на размеченном наборе ===\n")
    print(f"{'ID':>3} {'split':8} {'эталон':14} {'сила':>5}  {'предат':>6} "
          f"{'проход':>5} {'статус':10}  вопрос")
    print("-" * 90)
    for case in data["cases"]:
        r = run_case(case)
        rows.append(r)
        print(f"{r['id']:>3} {r['split']:8} {r['expected']:14} "
              f"{r['strength']:>5}  {str(r['betrayal_line']):>7} "
              f"{str(r['pass']):>4}  {r['answer_status']:10}  {r['question']}")
    # итог
    print("\n--- ИТОГ (эксперимент «только данные») ---")
    betrayed = sum(1 for r in rows if r["betrayal_line"])
    passed = sum(1 for r in rows if r["pass"])
    print(f"вариантов: {len(rows)} | с предательством: {betrayed} | "
          f"проход по разметке: {passed}/{len(rows)}")
    # сохраним снимок в файл для сравнения ДО/ПОСЛЕ
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arena",
                       "arena_snapshot.json")
    json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False,
              indent=1)
    print("снимок ->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())