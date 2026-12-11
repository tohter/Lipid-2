#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ПРОГОН МОДУЛЯ ХЁРСТ НА ЭТАЛОННОМ НАБОРЕ.

Запуск:
  python tools/run_hearst.py [путь/к/hearst_cases.json] [--json]

Модуль берётся из `lang.ru.hearst`:
  extract(text) -> [{"child": "...", "parent": "...",
                     "pattern": "...", "sentence": "..."}, ...]
Допускаются также кортежи/списки (child, parent).

Пока модуля нет, прогон честно показывает базовый результат: 0 пар,
precision 0, recall 0, ложных пар на отрицательных 0.

Набор `tests/heldout/hearst_cases.json` дан Виктором и НЕ используется
для настройки правил: только для измерения.
"""
import argparse
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    # Запуск как `python tools/run_hearst.py`: корень проекта не попадает в
    # sys.path автоматически (туда попадает только tools/).
    sys.path.insert(0, ROOT)
DEFAULT_CASES = os.path.join(ROOT, "tests", "heldout", "hearst_cases.json")


# ── нормализация и разбор ответа модуля ──────────────────────────────

def normalize_lemma(value: Any) -> str:
    """Лемма для сравнения: нижний регистр, ё→е, без лишних пробелов/знаков."""
    s = str(value or "").strip().lower().replace("ё", "е")
    s = re.sub(r"\s+", " ", s)
    s = s.strip(" .,;:!?\"'«»")
    return s


def pair_of(item: Any) -> Optional[Tuple[str, str]]:
    """Приводит элемент ответа модуля к паре (ребёнок, родитель)."""
    if isinstance(item, dict):
        child = item.get("child") or item.get("hyponym") or item.get("term")
        parent = item.get("parent") or item.get("hypernym") or item.get("class")
        if child and parent:
            return str(child), str(parent)
        return None
    if isinstance(item, (tuple, list)) and len(item) >= 2:
        return str(item[0]), str(item[1])
    return None


def load_extractor():
    """Возвращает функцию extract или None, если модуль ещё не реализован."""
    try:
        from lang.ru import hearst  # noqa: WPS433 (ленивый импорт)
    except ImportError:
        return None
    fn = getattr(hearst, "extract", None) or getattr(hearst, "extract_pairs", None)
    return fn if callable(fn) else None


def extract_checked(fn, text: str) -> List[Tuple[str, str]]:
    """Вызывает модуль и приводит ответ к списку пар; ошибки не глотаем."""
    raw = fn(text) or []
    out = []
    for item in raw:
        pair = pair_of(item)
        if pair:
            out.append(pair)
    return out


# ── метрики ──────────────────────────────────────────────────────────

def score_case(case: Dict, returned: List[Tuple[str, str]]) -> Dict:
    """Считает метрики одного положительного предложения.

    Пара засчитывается, если ребёнок совпал, родитель входит в parent_ok
    и не входит в forbid_parent. Лишние/повторные пары — ложные.
    """
    expected = case.get("pairs") or []
    forbid = case.get("forbid_parent") or []
    forbid_norm = {normalize_lemma(x) for x in forbid}

    matched = set()
    correct = 0
    false_pairs = []
    for child, parent in returned:
        c, p = normalize_lemma(child), normalize_lemma(parent)
        hit = None
        for i, exp in enumerate(expected):
            if i in matched:
                continue
            if normalize_lemma(exp.get("child")) != c:
                continue
            allowed = {normalize_lemma(x) for x in (exp.get("parent_ok") or [])}
            if p in allowed and p not in forbid_norm:
                hit = i
                break
        if hit is None:
            false_pairs.append({"child": child, "parent": parent})
        else:
            matched.add(hit)
            correct += 1

    exp_n = len(expected)
    ret_n = len(returned)
    return {
        "id": case.get("id"),
        "pattern": case.get("pattern", ""),
        "expected": exp_n,
        "returned": ret_n,
        "correct": correct,
        "matched": len(matched),
        "false_pairs": false_pairs,
        "precision": (correct / ret_n) if ret_n else 0.0,
        "recall": (len(matched) / exp_n) if exp_n else 0.0,
    }


def score_negatives(cases: List[Dict],
                    extractor) -> Tuple[List[Dict], List[Dict]]:
    """Возвращает (детали, все ложные пары на отрицательных)."""
    details = []
    all_false = []
    for case in cases:
        returned = extract_checked(extractor, case.get("text", "")) if extractor else []
        details.append({
            "id": case.get("id"),
            "returned": len(returned),
            "pairs": [{"child": c, "parent": p} for c, p in returned],
            "why": case.get("why", ""),
        })
        for child, parent in returned:
            all_false.append({
                "id": case.get("id"),
                "child": child,
                "parent": parent,
            })
    return details, all_false


def aggregate(case_scores: List[Dict]) -> Dict:
    exp = sum(c["expected"] for c in case_scores)
    ret = sum(c["returned"] for c in case_scores)
    cor = sum(c["correct"] for c in case_scores)
    mat = sum(c["matched"] for c in case_scores)
    return {
        "expected": exp,
        "returned": ret,
        "correct": cor,
        "matched": mat,
        "precision": (cor / ret) if ret else 0.0,
        "recall": (mat / exp) if exp else 0.0,
    }


def by_pattern(case_scores: List[Dict]) -> List[Dict]:
    groups = {}
    for c in case_scores:
        key = c["pattern"] or "—"
        g = groups.setdefault(key, {"pattern": key, "cases": 0,
                                    "expected": 0, "returned": 0,
                                    "correct": 0, "matched": 0})
        g["cases"] += 1
        for k in ("expected", "returned", "correct", "matched"):
            g[k] += c[k]
    out = []
    for g in groups.values():
        g["precision"] = (g["correct"] / g["returned"]) if g["returned"] else 0.0
        g["recall"] = (g["matched"] / g["expected"]) if g["expected"] else 0.0
        out.append(g)
    return sorted(out, key=lambda x: x["pattern"])


def run(cases_path: str = DEFAULT_CASES, use_json: bool = False) -> Dict:
    with open(cases_path, encoding="utf-8") as f:
        data = json.load(f)
    positives = data.get("positives") or []
    negatives = data.get("negatives") or []

    extractor = load_extractor()
    case_scores = []
    for case in positives:
        returned = extract_checked(extractor, case.get("text", "")) if extractor else []
        case_scores.append(score_case(case, returned))
    neg_details, false_on_neg = score_negatives(negatives, extractor)
    total = aggregate(case_scores)

    result = {
        "cases": os.path.abspath(cases_path),
        "module": ("lang.ru.hearst" if extractor else None),
        "positives": {
            "sentences": len(positives),
            "pairs": total,
            "by_pattern": by_pattern(case_scores),
            "details": case_scores,
        },
        "negatives": {
            "sentences": len(negatives),
            "false_pairs": false_on_neg,
            "details": neg_details,
        },
    }

    if use_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return result

    print("=" * 74)
    print("МОДУЛЬ ХЁРСТ: %s" % os.path.basename(cases_path))
    print("=" * 74)
    print("Модуль: %s" % ("lang.ru.hearst.extract" if extractor
                          else "НЕ НАЙДЕН — базовый результат (0 пар)"))
    print("Положительных предложений: %d, ожидаемых пар: %d"
          % (len(positives), total["expected"]))
    print("Отрицательных предложений: %d" % len(negatives))
    print("-" * 74)
    print("ИТОГО positives: returned=%d correct=%d precision=%.3f recall=%.3f"
          % (total["returned"], total["correct"],
             total["precision"], total["recall"]))
    print("Отрицательные: ложных пар %d" % len(false_on_neg))
    print("-" * 74)
    print("По шаблонам:")
    for g in result["positives"]["by_pattern"]:
        print("  %-52s cases=%d exp=%d ret=%d cor=%d P=%.3f R=%.3f"
              % (g["pattern"][:52], g["cases"], g["expected"], g["returned"],
                 g["correct"], g["precision"], g["recall"]))
    print("-" * 74)
    print("Детали по positives:")
    for c in case_scores:
        print("  %-4s exp=%d ret=%d cor=%d R=%.3f  %s"
              % (c["id"], c["expected"], c["returned"], c["correct"],
                 c["recall"], c["pattern"][:44]))
        for fp in c["false_pairs"]:
            print("       ЛОЖНАЯ: %s -> %s" % (fp["child"], fp["parent"]))
    if false_on_neg:
        print("Ложные пары на отрицательных:")
        for fp in false_on_neg:
            print("  %s: %s -> %s" % (fp["id"], fp["child"], fp["parent"]))
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Прогон модуля Хёрст на наборе.")
    parser.add_argument("cases", nargs="?", default=DEFAULT_CASES,
                        help="путь к hearst_cases.json")
    parser.add_argument("--json", action="store_true", help="машинный вывод")
    args = parser.parse_args(argv)
    run(args.cases, args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
