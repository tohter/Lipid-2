#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ЗАМЕР ПОИСКА по индексу дампа (фаза 5, выход задания).

Требование выхода Фазы 5: «быстрый поиск по леммам лидов и по категориям
работает, замеры времени запроса записаны». Вот это и есть замер: берём
настоящий индекс, делаем выборку запросов и печатаем время каждого и сводку.

Индекс открывается ТОЛЬКО НА ЧТЕНИЕ: замер не должен ничего портить.

    ../.venv/bin/python tools/wiki_query_bench.py [--db ...] [--repeat 20]
"""
import argparse
import json
import os
import sqlite3
import statistics
import sys
import time
from typing import Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.path.join(ROOT, "data", "wiki_index.sqlite")


def open_readonly(path: str) -> sqlite3.Connection:
    """Открыть индекс только для чтения."""
    if not os.path.exists(path):
        raise SystemExit(f"индекса нет: {path}")
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.execute("PRAGMA busy_timeout=20000")
    return connection


def by_lemma(connection: sqlite3.Connection, lemma: str,
             limit: int = 20) -> List[tuple]:
    """Статьи, в лиде которых есть эта лемма."""
    return connection.execute(
        "SELECT a.title, a.lead FROM lemma l JOIN article a ON a.title = l.title"
        " WHERE l.lemma = ? LIMIT ?", (lemma, limit)).fetchall()


def by_title(connection: sqlite3.Connection, title: str) -> Optional[tuple]:
    """Статья по точному заголовку."""
    return connection.execute(
        "SELECT title, lead, categories, world FROM article WHERE title = ?",
        (title,)).fetchone()


def by_category(connection: sqlite3.Connection, category: str,
                limit: int = 20) -> List[str]:
    """Статьи из категории."""
    return [row[0] for row in connection.execute(
        "SELECT title FROM category WHERE category = ? LIMIT ?",
        (category, limit))]


def by_lead_word(connection: sqlite3.Connection, word: str,
                 limit: int = 20) -> List[str]:
    """Грубый полнотекстовый поиск по лидам (когда леммы не хватило)."""
    return [row[0] for row in connection.execute(
        "SELECT title FROM article WHERE lead LIKE ? LIMIT ?",
        (f"%{word}%", limit))]


def sample_values(connection: sqlite3.Connection, count: int) -> Dict[str, List]:
    """Взять настоящие леммы и категории из индекса, а не выдуманные."""
    lemmas = [r[0] for r in connection.execute(
        "SELECT lemma FROM lemma ORDER BY RANDOM() LIMIT ?", (count,))]
    categories = [r[0] for r in connection.execute(
        "SELECT category FROM category ORDER BY RANDOM() LIMIT ?", (count,))]
    titles = [r[0] for r in connection.execute(
        "SELECT title FROM article ORDER BY RANDOM() LIMIT ?", (count,))]
    return {"lemma": lemmas, "category": categories, "title": titles}


def measure(function, values: List, repeat: int) -> Dict:
    """Прогнать запрос и вернуть время: медиана и максимум, мс."""
    times: List[float] = []
    hits = 0
    for _ in range(repeat):
        for value in values:
            started = time.perf_counter()
            result = function(value)
            times.append((time.perf_counter() - started) * 1000.0)
            hits += 1 if result else 0
    return {"count": len(times),
            "median_ms": round(statistics.median(times), 3),
            "max_ms": round(max(times), 3),
            "p95_ms": round(sorted(times)[int(len(times) * 0.95)], 3),
            "nonempty": hits}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Замер поиска по индексу")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--values", type=int, default=20,
                        help="сколько разных значений брать на запрос")
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    connection = open_readonly(args.db)
    sizes = {
        "articles": connection.execute("SELECT COUNT(*) FROM article").fetchone()[0],
        "lemmas": connection.execute("SELECT COUNT(*) FROM lemma").fetchone()[0],
        "categories": connection.execute("SELECT COUNT(*) FROM category").fetchone()[0],
    }
    values = sample_values(connection, args.values)
    report = {"db": args.db, "sizes": sizes, "queries": {}}
    report["queries"]["lemma"] = measure(
        lambda v: by_lemma(connection, v), values["lemma"], args.repeat)
    report["queries"]["title"] = measure(
        lambda v: by_title(connection, v), values["title"], args.repeat)
    report["queries"]["category"] = measure(
        lambda v: by_category(connection, v), values["category"], args.repeat)
    report["queries"]["lead_like"] = measure(
        lambda v: by_lead_word(connection, v), values["lemma"], args.repeat)
    connection.close()

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0

    print(f"индекс: {args.db}")
    print(f"  статей {sizes['articles']}, лемм {sizes['lemmas']}, "
          f"категорий {sizes['categories']}")
    print(f"  {'запрос':<12}{'медиана, мс':>13}{'p95, мс':>10}"
          f"{'макс, мс':>10}{'с ответом':>11}")
    for name, data in report["queries"].items():
        print(f"  {name:<12}{data['median_ms']:>13}{data['p95_ms']:>10}"
              f"{data['max_ms']:>10}{data['nonempty']:>11}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
