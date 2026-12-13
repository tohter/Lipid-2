#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ТОЧНОСТЬ ПО РАМКАМ разбора (решение Виктора, фаза 4.7).

Рамка (frame) — идентификатор правила, которым найдена связь: он пишется в
улику кандидата (`source["pattern"]`) и попадает в выборку колонкой `frame`.
Здесь считается точность КАЖДОЙ рамки и принимается решение, какую рамку
держать включённой.

Решения Виктора:
  * точность рамки ниже порога (по умолчанию 0,5 на размеченных выборках) —
    рамка ОТКЛЮЧАЕТСЯ от записи даже в карантин, пока не исправлена;
  * остальные включаются ПО ОДНОЙ (в `enabled` пишется только то, что
    проверено и проходит порог).

Точность считается по УНИКАЛЬНЫМ рёбрам: одно ребро — один голос. Дубли
строк выборки (одно ребро дважды) не должны раздувать цифру.

Запуск:
  ../.venv/bin/python tools/frame_precision.py \\
      "/home/tohter/Рабочий стол/candidates_sample_pilot_reserve_labeled.csv" \\
      reports/candidates_sample_pilot_climate_labeled.csv --write
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POLICY = os.path.join(ROOT, "data", "frames_policy.json")

YES, NO, MAYBE = "✓", "✗", "?"


_FRAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def _frame_of(row) -> str:
    """Рамка строки: колонка `frame`, иначе первая из `frames`, иначе `patterns`.

    Старые выборки хранили в `patterns` ЧИСЛО улик, а не имя правила. Рамка —
    это идентификатор (`bind_verb`, `depends_on`), поэтому значение, не
    похожее на идентификатор, считать рамкой нельзя: иначе точность посчиталась
    бы по «рамкам» с именами «1» и «2».
    """
    for col in ("frame", "frames", "patterns"):
        value = (row.get(col) or "").strip()
        if not value:
            continue
        for part in value.split("|"):
            part = part.strip()
            if _FRAME_RE.match(part):
                return part
    return ""


def _verdict(row) -> str:
    return (row.get("verdict") or "").strip()


def _edge_key(row) -> tuple:
    return ((row.get("child") or "").strip().lower(),
            (row.get("rel") or "").strip().lower(),
            (row.get("parent") or "").strip().lower())


def load_unique(paths):
    """Строки всех файлов, но каждое РЕБРО — один раз (первое вхождение).

    Дубль ребра в файле и повтор того же ребра во втором файле не дают
    второго голоса: голос — это ребро, а не строка.
    """
    seen = set()
    out = []
    for path in paths:
        if not os.path.isabs(path) and not os.path.exists(path):
            path = os.path.join(ROOT, path)
        with open(path, encoding="utf-8") as handle:
            head = handle.read(4096)
            handle.seek(0)
            delim = ";" if head.count(";") > head.count(",") else ","
            for row in csv.DictReader(handle, delimiter=delim):
                key = _edge_key(row)
                if key in seen:
                    continue
                if not _verdict(row):
                    continue
                seen.add(key)
                out.append(row)
    return out


def by_frame(rows, unknown=None) -> dict:
    """Точность по рамкам. Строки без имени рамки в решение НЕ идут.

    Старые выборки не хранили рамку. Если записать такие строки под именем
    «?», политика отключила бы несуществующую рамку, а настоящие рамки
    остались бы без решения — поэтому имя неизвестной рамки учитывается
    отдельным счётчиком (`unknown`), но в `frames` не попадает.
    """
    per = collections.defaultdict(collections.Counter)
    unknown = unknown if unknown is not None else collections.Counter()
    for row in rows:
        name = _frame_of(row)
        if not name:
            unknown[_verdict(row) or "?"] += 1
            continue
        counter = per[name]
        verdict = _verdict(row)
        counter["yes" if verdict == YES else
                "no" if verdict == NO else "maybe"] += 1
    out = {}
    for frame, counter in per.items():
        decided = counter["yes"] + counter["no"]
        out[frame] = {
            "yes": counter["yes"],
            "no": counter["no"],
            "maybe": counter["maybe"],
            "rows": counter["yes"] + counter["no"] + counter["maybe"],
            "precision": (round(counter["yes"] / decided, 4) if decided
                          else None),
        }
    return dict(sorted(out.items(),
                       key=lambda kv: (-(kv[1]["precision"] or 0),
                                       -kv[1]["rows"])))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Точность по рамкам разбора")
    ap.add_argument("tables", nargs="+", help="размеченные таблицы (csv)")
    ap.add_argument("--threshold", type=float, default=0.5,
                    help="порог точности рамки (по умолчанию 0,5)")
    ap.add_argument("--write", action="store_true",
                    help="записать data/frames_policy.json")
    args = ap.parse_args(argv)

    rows = load_unique(args.tables)
    unknown = collections.Counter()
    frames = by_frame(rows, unknown)

    print(f"\nстрок (уникальных рёбер, размеченных): {len(rows)}\n")
    if unknown:
        print(f"без имени рамки (в решение не идут): {sum(unknown.values())} "
              f"строк — ✓{unknown[YES]} ✗{unknown[NO]} ?{unknown[MAYBE]}"
              f"\n  выборки без колонки frame нельзя использовать для политики "
              f"рамок: перегенерируйте их (tools/run_pilot.py пишет frame)\n")
    print(f"{'рамка':22s} {'✓':>4s} {'✗':>4s} {'?':>4s}  точность  решение")
    enabled, disabled = [], []
    for frame, stat in frames.items():
        precision = stat["precision"]
        if precision is None:
            decision = "нет решения"
        elif precision >= args.threshold:
            decision = "ВКЛЮЧЕНА"
            enabled.append(frame)
        else:
            decision = "ОТКЛЮЧЕНА"
            disabled.append(frame)
        shown = "—" if precision is None else f"{precision:.3f}"
        print(f"{frame:22s} {stat['yes']:4d} {stat['no']:4d} "
              f"{stat['maybe']:4d}  {shown:>8s}  {decision}")

    print(f"\nвключено: {len(enabled)}  отключено: {len(disabled)}")
    if disabled:
        print("отключены: " + ", ".join(disabled))

    if args.write:
        policy = {
            "_comment": "Какие рамки разбора вправе писать связи. Правит "
                        "Виктор; движок только читает. Рамка с точностью ниже "
                        "порога на размеченных выборках отключена от записи "
                        "даже в карантин, пока не исправлена. Остальные "
                        "включаются по одной.",
            "schema_version": 1,
            "threshold": args.threshold,
            "enabled": enabled,
            "disabled": disabled,
            "precision": {frame: stat["precision"]
                          for frame, stat in frames.items()},
        }
        with open(POLICY, "w", encoding="utf-8") as handle:
            json.dump(policy, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        print(f"записано: {POLICY}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
