#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ЛОКАЛЬНЫЙ ПОИСК ПО ИНДЕКСУ ВИКИПЕДИИ (фаза 1, первый ход).

Правила поиска выведены из замеров индекса, а не из желания:

  * Индекс хранит только `lead` (первые ~300 знаков статьи) и таблицу
    `lemma (lemma, title, weight)`. Полный текст статьи — только в дампе.
  * Стартовать надо с РЕДКОГО слова: у частого слова («красный») тысячи
    статей, пересечение с ним ничего не отсекает.
  * Пара слов бьёт тройку: третье слово обычно отсекает нужное.
  * `ё` в индексе значима: «перекрёсток» 828 статей, «перекресток» — 0.

Порядок работы (локально, без сети):
  1. `search(words)` -> статьи, где встречаются ВСЕ слова (в lead или в
     заголовке), отсортированные по редкости суммы: чем реже слова, тем
     выше статья.
  2. `full_text(title)` -> полный вики-текст статьи из дампа (смещение из
     `multistream-index`), чистится теми же функциями, что и индекс.

Сеть здесь не используется вообще. Онлайн — отдельный слой (`tools/wiki_api`),
который зовут только когда локальный поиск ничего не дал.
"""
import argparse
import json
import os
import re
import sqlite3
import sys
from typing import Dict, Iterable, List, Optional, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

INDEX = os.path.join(ROOT, "textbooks", "wiki", "wiki_index.sqlite")


def _path(name: str, default: str = "") -> str:
    """Путь из data/paths.json/env (аудит 19.12.2026, R4: пути — в конфиг)."""
    try:
        from engine import paths
        got = paths.get(name)
        if got:
            return got
    except Exception:
        pass
    return default


DUMP = _path("wiki_dump")
DUMP_IDX = _path("wiki_dump_index")

_TOKEN = re.compile(r"[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z\-]*")


def index_path(path: Optional[str] = None) -> str:
    return path or os.environ.get("AMANDA_WIKI_INDEX") or INDEX


def _connect(path: Optional[str] = None) -> sqlite3.Connection:
    p = index_path(path)
    if not os.path.exists(p):
        raise FileNotFoundError(p)
    return sqlite3.connect("file:%s?mode=ro" % p, uri=True)


def _norm(word: str) -> str:
    """Слово к виду индекса: нижний регистр. ё НЕ заменяется на е —
    в индексе «перекрёсток» есть (828) и «перекресток» нет (0)."""
    return word.strip().lower()


_MORPH = None
_LEMMA_CACHE: Dict[str, str] = {}


def _lemma(word: str) -> str:
    """Словоформа -> лемма (индекс хранит ЛЕММЫ: «правила» там нет,
    есть «правило»). _MORPH лениво, чтобы импорт tools не тянул pymorphy.
    Кэш в процессе: ранжирование по заголовку зовёт это тысячи раз."""
    global _MORPH
    if word in _LEMMA_CACHE:
        return _LEMMA_CACHE[word]
    if _MORPH is None:
        from pymorphy3 import MorphAnalyzer
        _MORPH = MorphAnalyzer()
    out = _MORPH.parse(word)[0].normal_form.lower()
    _LEMMA_CACHE[word] = out
    return out


def words_of(text: str) -> List[str]:
    return [w.lower() for w in _TOKEN.findall(text or "")]


def _flatten(words: Iterable[str]) -> List[str]:
    """Строка из нескольких слов — это НЕСКОЛЬКО слов запроса."""
    out: List[str] = []
    for w in words:
        out.extend(words_of(w) or [_norm(w)])
    return [w for w in out if w]


def df(words: Iterable[str], path: Optional[str] = None) -> Dict[str, int]:
    """Сколько разных статей знают каждое слово (частота в индексе)."""
    flat = _flatten(words)
    conn = _connect(path)
    try:
        return {w: conn.execute(
            "SELECT COUNT(DISTINCT title) FROM lemma WHERE lemma=?",
            (_lemma(w),)).fetchone()[0] for w in flat}
    finally:
        conn.close()


def search(words: List[str], limit: int = 20,
           path: Optional[str] = None) -> List[Dict]:
    """Статьи, где есть ВСЕ слова (в lead-леммах или в заголовке).

    Сортировка: сначала статьи, где слова попали в ЗАГОЛОВОК (там статья
    именно про это), потом по суммарному весу слов в lead.
    """
    ws = []
    for w in _flatten(words):
        n = _norm(w)
        if not n:
            continue
        # индекс хранит леммы; словоформа («правила») станет «правило»
        lem = _lemma(n)
        ws.append(lem if lem and lem != n else n)
    ws = list(dict.fromkeys(ws))
    if not ws:
        return []
    conn = _connect(path)
    try:
        q_marks = ",".join("?" for _ in ws)
        sql = (
            "SELECT l.title, COUNT(*) AS n, SUM(l.weight) AS w"
            " FROM lemma l"
            " WHERE l.lemma IN (" + q_marks + ")"
            " GROUP BY l.title"
            " HAVING COUNT(DISTINCT l.lemma) = " + str(len(ws))
            + " ORDER BY w DESC")
        # Кандидатов берём с запасом: вес у всех слов 1.0, поэтому
        # сотни статей имеют один счёт, а статья-ответ может оказаться
        # за пределами LIMIT. Ранжирование по заголовку — в Python.
        rows = conn.execute(sql, ws).fetchall()
        out = []
        for title, n, w in rows[:4000]:
            low = (title or "").lower()
            title_lemmas = {_lemma(t) for t in words_of(low)}
            hit = sum(1 for x in ws if x in low or x in title_lemmas)
            out.append({
                "title": title,
                "in_title": hit,
                "matched": n,
                "weight": round(float(w), 3),
            })
        out.sort(key=lambda r: (-r["in_title"], -r["weight"]))
        return out[:limit]
    finally:
        conn.close()


def title_exact(word: str, path: Optional[str] = None) -> Optional[Dict]:
    """Статья с таким точно заголовком (без учёта регистра).

    SQLite `lower()` понимает только латиницу, поэтому сравнение — в Python:
    кандидаты берутся по леммам заголовка из индекса `lemma` (то есть
    «правила дорожного движения» -> «правило», «дорожный», «движение»).
    """
    conn = _connect(path)
    try:
        row = conn.execute(
            "SELECT title, lead, categories, lead_tokens"
            "  FROM article WHERE title = ?", (word.strip(),)).fetchone()
        if row is None:
            want = _norm(word)
            lemmas = sorted({_lemma(w) for w in words_of(want)})
            if not lemmas:
                return None
            marks = ",".join("?" for _ in lemmas)
            # lower() в SQLite понижает только латиницу, поэтому сравнение — в Python
            cand = conn.execute(
                "SELECT DISTINCT title FROM lemma WHERE lemma IN (" + marks
                + ")", lemmas).fetchall()
            titles = [t[0] for t in cand if _norm(t[0] or "") == want]
            if titles:
                row = conn.execute(
                    "SELECT title, lead, categories, lead_tokens"
                    "  FROM article WHERE title = ?", (titles[0],)).fetchone()
        if row:
            return {"title": row[0], "lead": row[1],
                    "categories": json.loads(row[2] or "[]"),
                    "lead_tokens": row[3]}
        return None
    finally:
        conn.close()


def article_row(title: str, path: Optional[str] = None) -> Optional[Dict]:
    conn = _connect(path)
    try:
        row = conn.execute(
            "SELECT title, lead, categories, world, lead_tokens"
            "  FROM article WHERE title = ?", (title,)).fetchone()
        if not row:
            return None
        return {"title": row[0], "lead": row[1],
                "categories": json.loads(row[2] or "[]"),
                "world": row[3], "lead_tokens": row[4]}
    finally:
        conn.close()


def full_text(title: str, dump_path: str = DUMP,
              dump_idx: str = DUMP_IDX) -> Optional[str]:
    """Полный текст статьи из дампа (вики-разметка снята).

    Чтение идёт через `multistream-index`: смещение статьи в несжатом
    потоке -> `wiki_dump.articles(start=...)` читает только оттуда.
    """
    from tools import wiki_corpus as wc

    offsets = wc.offsets_for({title}, dump_idx)
    off = offsets.get(title)
    if off is None:
        return None
    for got_title, wikitext in wc.read_articles(dump_path, {title: off}):
        if got_title != title:
            continue
        # чистка та же, что в индексе: шаблоны, ссылки, таблицы —
        # абзацами, как их читает корпус
        return "\n\n".join(wc.paragraphs(wikitext))
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="локальный поиск по индексу Вики")
    ap.add_argument("words", nargs="+", help="слова запроса")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--full", metavar="TITLE", default=None,
                    help="напечатать полный текст статьи")
    ap.add_argument("--index", default=None)
    args = ap.parse_args(argv)
    if args.full:
        text = full_text(args.full)
        print(text if text else "(не найдено в дампе)")
        return 0
    print("частота (df):", df(args.words, args.index))
    for r in search(args.words, limit=args.limit, path=args.index):
        print("  %-50s title=%%%d w=%s" % (r["title"], r["in_title"],
                                           r["weight"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
