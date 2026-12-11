#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Фаза 1 (задание 4): точность кандидатов и топ-3 причины отказов.

Читает разметку Виктора из `reports/candidates_sample_dev_round2.csv` и считает:
  * точность `all`  = ✓ / все строки;
  * точность `clean` = ✓ / (✓+✗), т.е. без спорных «?» — ДВЕ цифры, честно;
  * разбивку по наборам (nauka/long/lirika/heldout);
  * частоту кодов причины A–F и ТОП-3 главных кодов у неверных/спорных строк.

Код причины в поле «причина» — список вида «D, F (...)»; берём первый код как
главный. Запуск:  ../.venv/bin/python tools/analyze_sample.py
"""
import collections
import csv
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CSV = os.path.join(ROOT, "reports", "candidates_sample_dev_round2.csv")

CODE_MEANING = {
    "A": "лемма/форма слова неверна (осадка→осадки)",
    "B": "прилаг./причастие в роли существительного",
    "C": "выбран не тот смысл слова",
    "D": "неверное отношение или направление связи",
    "E": "эпизод, а не обобщение",
    "F": "другое (усечение/смысл/смешение)",
}

_CODE_RE = re.compile(r"[ABCDEF]")


def _codes(text: str) -> list:
    """Коды причины в порядке появления, из начала поля.

    Берём только ведущие одиночные заглавные буквы A–F до первой скобки/строчной
    буквы — чтобы не ловить латиницу внутри кириллических слов.
    """
    head = (text or "").split("(")[0]
    return _CODE_RE.findall(head)


def main() -> int:
    with open(CSV, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    n = len(rows)
    verd = collections.Counter(r["вердикт"] for r in rows)
    ok, bad, q = verd["✓"], verd["✗"], verd["?"]

    per = collections.defaultdict(collections.Counter)
    for r in rows:
        per[r["набор"]][r["вердикт"]] += 1

    all_codes = collections.Counter()
    main_codes = collections.Counter()
    for r in rows:
        codes = _codes(r["причина"])
        for c in codes:
            all_codes[c] += 1
        if r["вердикт"] in ("✗", "?") and codes:
            main_codes[codes[0]] += 1

    print("=== ТОЧНОСТЬ КАНДИДАТОВ (разметка Виктора, round2) ===")
    print(f"Всего строк: {n}   ✓={ok}  ✗={bad}  ?={q}")
    print(f"Точность all   = {ok}/{n}   = {ok / n:.3f}   (все строки)")
    print(f"Точность clean = {ok}/{ok + bad}   = {ok / (ok + bad):.3f}   "
          f"(без спорных «?»)")
    print()
    print("По наборам:")
    for s, c in per.items():
        tot = sum(c.values())
        print(f"  {s:<8} n={tot:<2}  ✓={c['✓']:<2} ✗={c['✗']:<2} ?={c['?']:<2} "
              f" точность all={c['✓'] / tot:.2f}")
    print()
    print("Частота кодов причины (все упоминания):")
    for code, cnt in all_codes.most_common():
        print(f"  {code}: {cnt:2d}  — {CODE_MEANING[code]}")
    print()
    print("ТОП-3 главных кода у неверных/спорных строк:")
    for code, cnt in main_codes.most_common(3):
        print(f"  {code}: {cnt}  — {CODE_MEANING[code]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
