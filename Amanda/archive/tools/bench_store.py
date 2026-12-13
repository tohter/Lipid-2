#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
БЕНЧМАРК STORE: поиск и добавление слова на 100 000 сущностей.

Меряет именно Store (SQLite), а не JSON-фасад: поиск идёт по индексу
word_norm, добавление — одна вставка + счётчик id. Это те две операции,
которые заданы критерием фазы 3.

Запуск:
  python tools/bench_store.py
  python tools/bench_store.py --entities 100000 --queries 500 --adds 500
  python tools/bench_store.py --output /tmp/store_bench.json
"""
import argparse
import json
import os
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from engine.store import Store  # noqa: E402


def _word(i: int) -> str:
    """Детерминированное слово-лемма для генератора базы."""
    return "слово_%d" % i


def build_store(path: str, n_entities: int, n_synapses_per: int = 1) -> float:
    """Заполнить Store n сущностями одной транзакцией; вернуть секунды."""
    store = Store(path)
    started = time.perf_counter()
    with store.transaction():
        for i in range(n_entities):
            eid = store.add_entity(_word(i), {
                "kind": "entity",
                "description": "сущность %d" % i,
                "synonyms": ["синоним_%d" % i],
            })
            if n_synapses_per and i:
                target = 1000 + random.randrange(i)
                store.link(eid, "CAUSES", target, weight=100)
    elapsed = time.perf_counter() - started
    return elapsed


def measure_find(store: Store, n_entities: int, queries: int) -> Dict:
    """Замерить поиск существующих слов и промахов (в миллисекундах)."""
    words = [_word(random.randrange(n_entities)) for _ in range(queries)]
    misses = ["нет_такого_%d" % i for i in range(max(1, queries // 10))]
    found, not_found = [], []

    for word in words:
        t0 = time.perf_counter()
        ids = store.find(word)
        found.append((time.perf_counter() - t0) * 1000)
        if not ids:
            raise RuntimeError("слово не найдено: %s" % word)

    for word in misses:
        t0 = time.perf_counter()
        store.find(word)
        not_found.append((time.perf_counter() - t0) * 1000)

    return _stats(found, "find_hit") | _stats(not_found, "find_miss")


def measure_add(store: Store, adds: int) -> Dict:
    """Замерить добавление новых слов по одному (в миллисекундах)."""
    times: List[float] = []
    base = time.time_ns()
    for i in range(adds):
        word = "новое_%d_%d" % (base, i)
        t0 = time.perf_counter()
        store.add_entity(word, {"kind": "entity"})
        times.append((time.perf_counter() - t0) * 1000)
    return _stats(times, "add")


def _stats(values: List[float], prefix: str) -> Dict:
    ordered = sorted(values)
    p95 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]

    def avg():
        return statistics.mean(values) if values else 0.0

    return {
        prefix + "_avg_ms": round(avg(), 4),
        prefix + "_median_ms": round(statistics.median(values), 4)
        if values else 0.0,
        prefix + "_p95_ms": round(p95, 4),
        prefix + "_max_ms": round(max(values), 4) if values else 0.0,
        prefix + "_count": len(values),
    }


def run(entities: int, queries: int, adds: int, keep_db: str = None) -> Dict:
    """Сгенерировать базу и вернуть измерения."""
    tmpdir = tempfile.mkdtemp(prefix="amanda_bench_")
    db_path = keep_db or os.path.join(tmpdir, "bench.db")
    try:
        gen_sec = build_store(db_path, entities)
        store = Store(db_path)
        try:
            result = {
                "db_path": os.path.abspath(db_path),
                "db_size_bytes": os.path.getsize(db_path),
                "entities": entities,
                "generation_sec": round(gen_sec, 3),
                "generation_per_entity_ms": round(gen_sec * 1000 / entities, 4),
            }
            result.update(measure_find(store, entities, queries))
            result.update(measure_add(store, adds))
            result["entities_after"] = entities + adds
            result["total_db_size_bytes"] = os.path.getsize(db_path)
            return result
        finally:
            store.close()
    finally:
        if not keep_db:
            for suffix in ("", "-wal", "-shm"):
                try:
                    os.unlink(db_path + suffix)
                except OSError:
                    pass
            try:
                os.rmdir(tmpdir)
            except OSError:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entities", type=int, default=100_000)
    parser.add_argument("--queries", type=int, default=500)
    parser.add_argument("--adds", type=int, default=500)
    parser.add_argument("--db", default=None, help="оставить базу по этому пути")
    parser.add_argument("--output", default=None, help="записать JSON-отчёт")
    args = parser.parse_args()

    random.seed(42)
    result = run(args.entities, args.queries, args.adds, keep_db=args.db)

    print("Store: %d сущностей" % result["entities"])
    print("  генерация: %.2f с (%.4f мс/сущность)"
          % (result["generation_sec"], result["generation_per_entity_ms"]))
    print("  поиск:  avg=%.3f мс, med=%.3f мс, p95=%.3f мс, max=%.3f мс"
          % (result["find_hit_avg_ms"], result["find_hit_median_ms"],
             result["find_hit_p95_ms"], result["find_hit_max_ms"]))
    print("  промах: avg=%.3f мс, med=%.3f мс, p95=%.3f мс, max=%.3f мс"
          % (result["find_miss_avg_ms"], result["find_miss_median_ms"],
             result["find_miss_p95_ms"], result["find_miss_max_ms"]))
    print("  добавление: avg=%.3f мс, med=%.3f мс, p95=%.3f мс, max=%.3f мс"
          % (result["add_avg_ms"], result["add_median_ms"],
             result["add_p95_ms"], result["add_max_ms"]))
    print("  размер базы: %.1f МБ" % (result["total_db_size_bytes"] / 1024 / 1024))

    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2)
        print("  JSON: %s" % args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
