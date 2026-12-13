#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка разбора на РАЗМЕЧЕННОЙ выборке (dev), без подгонки под неё.

Каждая строка выборки хранит предложение-источник и вердикт Виктора
(✓/✗/? + код причины). Инструмент заново прогоняет это предложение через
учителя и смотрит, ЧТО учитель теперь из него берёт:

  * `dropped`   — предложение больше не даёт этой связи (её отсекает
                  проверка формы);
  * `kept`      — связь по-прежнему извлекается;
  * `kept_moved` — связь извлекается, но аргумент стал полной именной
                  группой (или изменился родитель).

Главная цифра — сколько ОШИБОЧНЫХ (✗) строк перестало извлекаться, и
сколько ВЕРНЫХ (✓) при этом сохранилось. Это измерение, а не настройка:
пороги и списки по нему не подбираются.

Запуск:
  ../.venv/bin/python tools/eval_dev_sample.py \\
      --labeled reports/candidates_sample_pilot_climate_labeled.csv
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _observed(sentence: str, source_type: str = "encyclopedia"):
    """Что учитель извлекает из предложения: множество (child, rel, parent)."""
    from engine.store import open_store_for_base
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher

    tmp = tempfile.mkdtemp(prefix="amanda_eval_")
    try:
        base = os.path.join(tmp, "base.json")
        draft = os.path.join(tmp, "draft.json")
        for path in (base, draft):
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"entities": {}, "synapses": []}, f,
                          ensure_ascii=False)
        writer = AmandaWriter(base_path=base, draft_path=draft,
                              store=open_store_for_base(
                                  base, db_path=os.path.join(tmp, "cand.db")))
        teacher = TextTeacher(writer=writer)
        teacher.source_type = source_type
        teacher.train(sentence, document_id="dev")
        # связи читаем из карантина/базы: там уже леммы (в черновике — id)
        found = set()
        for edge in writer.store.get_candidate_edges(limit=10000):
            found.add((str(edge.get("child")).lower(),
                       str(edge.get("rel")).lower(),
                       str(edge.get("parent")).lower()))
        return found
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def _stems(words):
    """Основы слов без окончания: «осадка»/«осадки» — одно понятие.

    Грубо и без словарей, только для СРАВНЕНИЯ в измерении (в движке леммы
    уже приведены pymorphy). Отрезаем до 3 знаков окончания и сравниваем
    префиксы не короче 4 знаков.
    """
    out = set()
    for w in words:
        w = w.strip().lower()
        if not w:
            continue
        out.add(w)
        out.add(w[:max(4, len(w) - 3)])
    return out


def _matches(want, found) -> bool:
    """Совпадает ли ожидаемая связь с чем-то извлечённым (группы — по основам)."""
    from teachers.train_text import _lemma

    want_child, want_rel, want_parent = (x.strip().lower() for x in want)
    want_child_stems = _stems({_lemma(w) for w in want_child.split()})
    want_parent_stems = _stems({_lemma(w) for w in want_parent.split()})
    for child, rel, parent in found:
        if rel != want_rel:
            continue
        if not want_child_stems & _stems(child.split()):
            continue
        if not want_parent_stems & _stems(parent.split()):
            continue
        return True
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--labeled",
                    default="reports/candidates_sample_pilot_climate_labeled.csv")
    ap.add_argument("--csv", action="store_true", help="построчный вывод")
    args = ap.parse_args()

    path = args.labeled
    if not os.path.isabs(path):
        path = os.path.join(ROOT, path)
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    cache = {}
    stats = collections.Counter()
    by_verdict = collections.defaultdict(collections.Counter)
    examples = collections.defaultdict(list)

    for row in rows:
        sent = (row.get("sentence") or "").strip()
        verdict = (row.get("verdict") or "").strip()
        if not sent or verdict not in ("✓", "✗", "?"):
            stats["skipped"] += 1
            continue
        if sent not in cache:
            try:
                cache[sent] = _observed(sent)
            except Exception as exc:  # noqa: BLE001
                cache[sent] = set()
                stats["errors"] += 1
                examples["error"].append(f"{type(exc).__name__}: {exc}")
        found = cache[sent]
        kept = _matches((row.get("child", ""), row.get("rel", ""),
                         row.get("parent", "")), found)
        outcome = "kept" if kept else "dropped"
        stats[outcome] += 1
        by_verdict[verdict][outcome] += 1
        if kept and verdict == "✗":
            examples["wrong_kept"].append(
                f"{row.get('child')} {row.get('rel')} {row.get('parent')}"
                f"  <- {sent[:110]}")
        if not kept and verdict == "✓":
            examples["right_dropped"].append(
                f"{row.get('child')} {row.get('rel')} {row.get('parent')}"
                f"  <- {sent[:110]}")
        if args.csv:
            print(f"{verdict:2s} {outcome:8s} {row.get('child')} "
                  f"{row.get('rel')} {row.get('parent')}")

    report = {
        "rows": len(rows),
        "outcomes": dict(stats),
        "by_verdict": {k: dict(v) for k, v in sorted(by_verdict.items())},
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))

    def _pct(a, b):
        return round(100.0 * a / b, 1) if b else 0.0

    good = by_verdict.get("✓", collections.Counter())
    bad = by_verdict.get("✗", collections.Counter())
    print("\n=== ЧТО ИЗМЕНИЛОСЬ НА DEV (разметка Виктора) ===")
    print(f"  верных (✓) сохранено:   {good.get('kept', 0)}"
          f"/{good.get('kept', 0) + good.get('dropped', 0)}"
          f"  ({_pct(good.get('kept', 0), good.get('kept', 0) + good.get('dropped', 0))}%)")
    print(f"  ошибочных (✗) отсеяно:  {bad.get('dropped', 0)}"
          f"/{bad.get('kept', 0) + bad.get('dropped', 0)}"
          f"  ({_pct(bad.get('dropped', 0), bad.get('kept', 0) + bad.get('dropped', 0))}%)")
    if examples["right_dropped"]:
        print("\n  верные, которые теперь теряются (цена правки):")
        for line in examples["right_dropped"][:12]:
            print("   -", line)
    if examples["wrong_kept"]:
        print("\n  ошибочные, которые ещё проходят (остаток):")
        for line in examples["wrong_kept"][:12]:
            print("   -", line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
