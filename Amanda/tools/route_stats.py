#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""СТАТИСТИКА МАРШРУТИЗАЦИИ (Задание 3, фаза 3, выход фазы).

Запуск:
    python tools/route_stats.py пути/к/тексту [ещё текст ...]

Учит временную копию базы указанными текстами и печатает, СКОЛЬКО единиц
попало в базу, в карантин и в журнал эпизодов. Временная копия обязательна:
оригинал `data/lipid_base.db` не трогаем (правило MEMORY).

Ничего не решает и не подгоняет: только замер.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
sys.path.insert(0, ROOT)

from engine import router as route_module  # noqa: E402

BASE_PATH = os.path.join(ROOT, "data", "lipid_base.json")
DB_PATH = os.path.join(ROOT, "data", "lipid_base.db")


def prepare_sandbox() -> str:
    """Скопировать базу во временную папку и вернуть путь копии."""
    directory = tempfile.mkdtemp(prefix="route_stats_")
    base_copy = os.path.join(directory, "lipid_base.json")
    if os.path.exists(BASE_PATH):
        shutil.copy2(BASE_PATH, base_copy)
    if os.path.exists(DB_PATH):
        shutil.copy2(DB_PATH, os.path.join(directory, "lipid_base.db"))
    return base_copy


def teach_text(base_copy: str, path: str) -> dict:
    """Выучить один текст и вернуть его собственную статистику учителя."""
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher
    writer = AmandaWriter(base_path=base_copy)
    teacher = TextTeacher(writer=writer)
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    stats = teacher.train(text, document_id=os.path.basename(path))
    writer.save()
    return stats


def summarize(store) -> dict:
    """Счётчики приёмников: база, карантин, эпизоды."""
    return {
        "edges_total": store.count_candidate_edges(),
        "edges_promoted": store.count_candidate_edges("promoted"),
        "edges_quarantine": store.count_candidate_edges("quarantine"),
        "episodes": store.count_episodes(),
        "candidate_pairs": store.count_candidates(),
    }


def format_stats(name: str, stats: dict) -> str:
    """Печать статистики одного текста."""
    lines = [f"--- {name} ---"]
    route_keys = sorted(k for k in stats if k.startswith("route_"))
    for key in route_keys:
        lines.append(f"  {key:<24} {stats[key]}")
    for key in ("label_aspect_сов", "label_aspect_несов", "label_aspect_нет",
                "label_kind_generic", "label_kind_episode",
                "label_kind_unknown", "label_negated", "label_speech",
                "label_irrealis", "skipped_hedge"):
        if key in stats:
            lines.append(f"  {key:<24} {stats[key]}")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Статистика маршрутизации")
    parser.add_argument("texts", nargs="+", help="файлы текстов")
    parser.add_argument("--json", dest="json_out", default=None)
    args = parser.parse_args(argv)

    from engine.store import open_store_for_base
    route_module.reset_config_cache()
    base_copy = prepare_sandbox()
    report = {"texts": []}
    per_text = {}
    for path in args.texts:
        if not os.path.exists(path):
            print(f"нет файла: {path}")
            continue
        stats = teach_text(base_copy, path)
        name = os.path.basename(path)
        per_text[name] = stats
        print(format_stats(name, stats))
        print()

    store = open_store_for_base(base_copy)
    totals = summarize(store)
    store.close()
    print("=== ИТОГО ПРИЁМНИКИ ===")
    for key, value in totals.items():
        print(f"  {key:<24} {value}")
    report["totals"] = totals
    report["texts"] = per_text
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=1, default=str)
        print(f"\nмашинный отчёт: {args.json_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
