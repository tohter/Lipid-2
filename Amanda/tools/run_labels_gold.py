#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ТОЧНОСТЬ ЯРЛЫКОВ РАЗБОРА (Задание 3, фаза 2).

Запуск:
    python tools/run_labels_gold.py [путь/к/labels_gold.json] [--json отчёт.json]

Меряет совпадение ярлыков `engine/labels.py` с разметкой
`tests/heldout/labels_gold.json` по каждому полю отдельно и в целом.

Две цифры, а не одна: `all` — по полной разметке, `clean` — без позиций,
помеченных `disputed` (там консультант расходится с языком, решение за
Виктором). Показывать обе — требование к честности: одной цифрой можно
случайно «доказать» что угодно.
"""
import argparse
import json
import os
import re
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
sys.path.insert(0, ROOT)

GOLD_DEFAULT = os.path.join(ROOT, "tests", "heldout", "labels_gold.json")

FIELDS = ("aspect", "polarity", "speech", "irrealis", "kind", "entity")


def tokenize(sentence: str, morph) -> list:
    """Токены предложения с морфологией — так же, как их видит учитель."""
    out = []
    words = re.findall(r"[а-яёА-ЯЁ]+(?:-[а-яёА-ЯЁ]+)?", sentence)
    for index, word in enumerate(words):
        parsed = morph.parse(word)[0]
        out.append({
            "raw": word,
            "lemma": parsed.normal_form,
            "pos": parsed.tag.POS or "",
            "aspect": parsed.tag.aspect,
            "tense": parsed.tag.tense,
            "proper": word[:1].isupper() and index > 0,
            "sentence_initial": index == 0,
        })
    return out


def load_morph():
    """Морфологический анализатор учителя (pymorphy3)."""
    try:
        import pymorphy3
    except Exception:  # noqa: BLE001
        return None
    return pymorphy3.MorphAnalyzer()


def norm_expected(field: str, value) -> object:
    """Привести ожидание из файла к типу ярлыка."""
    if field == "polarity":
        return int(str(value).replace("+", ""))
    if field in ("speech", "irrealis", "entity"):
        return str(value).strip() == "да"
    return str(value).strip()


def norm_actual(field: str, labels) -> object:
    """Привести фактический ярлык к тому же типу."""
    if field == "polarity":
        return int(labels.polarity)
    if field == "speech":
        return bool(labels.speech)
    if field == "irrealis":
        return bool(labels.irrealis)
    if field == "entity":
        return bool(labels.entity_ok)
    return getattr(labels, {"aspect": "aspect", "kind": "kind"}[field])


def run(gold_path: str) -> dict:
    """Прогнать разметку и собрать метрики по полям."""
    from engine import labels as labels_module

    with open(gold_path, encoding="utf-8") as handle:
        gold = json.load(handle)
    morph = load_morph()

    stats = {field: {"all": {"hit": 0, "total": 0},
                     "clean": {"hit": 0, "total": 0}} for field in FIELDS}
    misses = []
    for case in gold.get("cases") or []:
        sentence = case.get("sentence", "")
        tokens = tokenize(sentence, morph) if morph else []
        got = labels_module.label_sentence(tokens, sentence, morph)
        disputed = bool(case.get("disputed"))
        row_miss = []
        for field in FIELDS:
            if field not in case:
                continue
            want = norm_expected(field, case[field])
            have = norm_actual(field, got)
            ok = want == have
            for scope in ("all",) + (() if disputed else ("clean",)):
                stats[field][scope]["total"] += 1
                if ok:
                    stats[field][scope]["hit"] += 1
            if not ok:
                row_miss.append({"field": field, "want": want, "have": have,
                                 "reason": got.reasons.get(field, "")})
        if row_miss:
            misses.append({"id": case.get("id"), "sentence": sentence,
                           "disputed": disputed, "misses": row_miss})

    summary = {}
    for scope in ("all", "clean"):
        total = sum(stats[f][scope]["total"] for f in FIELDS)
        hit = sum(stats[f][scope]["hit"] for f in FIELDS)
        summary[scope] = {
            "accuracy": round(hit / total, 4) if total else None,
            "hit": hit, "total": total,
            "by_field": {f: (round(stats[f][scope]["hit"]
                                  / stats[f][scope]["total"], 4)
                            if stats[f][scope]["total"] else None)
                         for f in FIELDS},
        }
    return {"gold": gold_path, "cases": len(gold.get("cases") or []),
            "summary": summary, "misses": misses}


def format_report(report: dict) -> str:
    """Печать отчёта: точность по полям и список промахов."""
    lines = ["=== ТОЧНОСТЬ ЯРЛЫКОВ РАЗБОРА ===",
             f"разметка: {report['gold']}, кейсов: {report['cases']}", ""]
    for scope, name in (("all", "вся разметка"), ("clean", "без спорных")):
        block = report["summary"][scope]
        acc = "n/a" if block["accuracy"] is None else f"{block['accuracy']:.3f}"
        lines.append(f"{name}: точность {acc} "
                     f"({block['hit']}/{block['total']})")
        for field, value in block["by_field"].items():
            shown = "n/a" if value is None else f"{value:.3f}"
            lines.append(f"    {field:<10} {shown}")
        lines.append("")
    lines.append(f"предложений с промахами: {len(report['misses'])}")
    for item in report["misses"]:
        mark = " (спорное)" if item["disputed"] else ""
        lines.append(f"  {item['id']}{mark}: {item['sentence'][:60]}")
        for miss in item["misses"]:
            lines.append(f"      {miss['field']}: ждали {miss['want']!r}, "
                         f"получили {miss['have']!r} [{miss['reason']}]")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Точность ярлыков разбора")
    parser.add_argument("gold", nargs="?", default=GOLD_DEFAULT)
    parser.add_argument("--json", dest="json_out", default=None)
    args = parser.parse_args(argv)
    if not os.path.exists(args.gold):
        print(f"нет файла разметки: {args.gold}")
        return 2
    started = time.time()
    report = run(args.gold)
    report["seconds"] = round(time.time() - started, 2)
    print(format_report(report))
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=1, default=str)
        print(f"\nмашинный отчёт: {args.json_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
