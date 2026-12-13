#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ТОЧНОСТЬ КАНДИДАТОВ по размеченной таблице (Задание 4, фаза 1).

Читает таблицу, которую размечает Виктор (`verdict`, `reason_code`), и
печатает:

  * точность `✓ / (✓ + ✗)` — «?» в знаменатель НЕ идёт и показывается
    отдельно (требование к честности: две цифры, а не одна);
  * ту же точность в двух видах: `all` — по всем строкам, `clean` — без
    строк, где разметка сомнительна (код C), потому что это не решение о
    качестве правила, а решение о качестве разметки;
  * разбивку по кодам причин (в скольких ошибочных строках встретился код);
  * разбивку по наборам (`group`: promoted / strongest / other /
    strongest_noun) — чтобы видеть, где именно врёт правило.

Никаких порогов и списков слов здесь нет: инструмент только считает.

Запуск:
  ../.venv/bin/python tools/candidate_precision.py \\
      reports/candidates_sample_pilot_climate_labeled.csv
  ../.venv/bin/python tools/candidate_precision.py file.csv --json
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

YES = "✓"
NO = "✗"
MAYBE = "?"

#: Код, которым Виктор помечает сомнительную РАЗМЕТКУ, а не ошибку правила.
#: Такие строки вычитаются из «чистой» точности.
UNCERTAIN_CODES = ("C",)


def _codes(raw: str):
    """Коды причин из ячейки: «D», «A,D», «AD» — всё в список кодов."""
    raw = (raw or "").strip()
    if not raw:
        return []
    out = []
    for chunk in raw.replace(";", ",").replace(" ", ",").split(","):
        chunk = chunk.strip()
        if chunk:
            out.append(chunk)
    return out


def load(path: str):
    with open(path, encoding="utf-8") as f:
        sample = f.read(4096)
        f.seek(0)
        delim = ";" if sample.count(";") > sample.count(",") else ","
        return list(csv.DictReader(f, delimiter=delim))


def precision(rows) -> dict:
    """Точность по строкам: все цифры отдельно, ничего не теряется."""
    yes = sum(1 for r in rows if (r.get("verdict") or "").strip() == YES)
    no = sum(1 for r in rows if (r.get("verdict") or "").strip() == NO)
    maybe = sum(1 for r in rows if (r.get("verdict") or "").strip() == MAYBE)
    unlabeled = len(rows) - yes - no - maybe

    def ratio(a, b):
        return round(a / b, 4) if b else None

    return {
        "rows": len(rows),
        "yes": yes,
        "no": no,
        "maybe": maybe,
        "unlabeled": unlabeled,
        "precision_all": ratio(yes, yes + no),
        "precision_with_maybe": ratio(yes, yes + no + maybe),
    }


def clean_rows(rows):
    """Строки, где сама разметка не под сомнением (нет кодов из UNCERTAIN)."""

    def ok(r):
        codes = _codes(r.get("reason_code") or "")
        return not any(c in UNCERTAIN_CODES for c in codes)

    return [r for r in rows if ok(r)]


def build_report(rows) -> dict:
    labeled = [r for r in rows
               if (r.get("verdict") or "").strip() in (YES, NO, MAYBE)]
    codes = collections.Counter()
    codes_by_verdict = collections.defaultdict(collections.Counter)
    for r in labeled:
        for code in _codes(r.get("reason_code") or ""):
            codes[code] += 1
            codes_by_verdict[code][(r.get("verdict") or "").strip()] += 1
    groups = collections.defaultdict(list)
    for r in labeled:
        groups[(r.get("group") or "-").strip() or "-"].append(r)
    return {
        "all": precision(labeled),
        "clean": precision(clean_rows(labeled)),
        "codes": dict(codes.most_common()),
        "codes_by_verdict": {k: dict(codes_by_verdict[k])
                             for k in codes},
        "by_group": {g: precision(rs) for g, rs in sorted(groups.items())},
    }


def print_report(rep: dict) -> None:
    def pct(x):
        return "—" if x is None else f"{x:.3f}"

    for name, key in (("ВСЕ СТРОКИ (all)", "all"),
                      ("БЕЗ СOMНИТЕЛЬНОЙ РАЗМЕТКИ (clean)", "clean")):
        p = rep[key]
        print(f"\n=== {name} ===")
        print(f"  строк: {p['rows']}   ✓ {p['yes']}   ✗ {p['no']}   "
              f"? {p['maybe']}   без разметки {p['unlabeled']}")
        print(f"  точность ✓/(✓+✗)        = {pct(p['precision_all'])}")
        print(f"  точность ✓/(✓+✗+?)      = "
              f"{pct(p['precision_with_maybe'])}")

    if rep["codes"]:
        print("\n=== ПРИЧИНЫ (по кодам Виктора) ===")
        for code, n in rep["codes"].items():
            per = rep["codes_by_verdict"].get(code, {})
            extra = ", ".join(f"{k}={v}" for k, v in sorted(per.items()))
            print(f"  {code}: {n}   ({extra})")

    print("\n=== ПО НАБОРАМ ===")
    for group, p in rep["by_group"].items():
        print(f"  {group:16s} ✓ {p['yes']:3d}  ✗ {p['no']:3d}  "
              f"? {p['maybe']:3d}   точность {pct(p['precision_all'])}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Точность кандидатов по разметке")
    ap.add_argument("table", help="размеченная таблица (csv)")
    ap.add_argument("--json", action="store_true", help="только JSON")
    args = ap.parse_args(argv)

    path = args.table
    if not os.path.isabs(path) and not os.path.exists(path):
        path = os.path.join(ROOT, path)
    rows = load(path)
    rep = build_report(rows)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(f"файл: {path}")
        print_report(rep)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
