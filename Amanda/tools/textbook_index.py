#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ИНДЕКС УЧЕБНИКОВ: локальные источники знаний для учителя.

Зачем. Википедия и RuWordNet неполны и шумны; заведомо надёжный источник
(ПДД, учебник, справочник) скачан в `textbooks/<slug>/` (см.
`tools/textbook_fetch.py`) и читается здесь как факт.

Что строим: `textbooks/<slug>/index.sqlite` — тот же принцип, что у
`textbooks/wiki/wiki_index.sqlite`:
  * `clause(id, doc, chapter, number, line_no, text, sha1)` — каждая
    единица (абзац/пункт) с точной цитатой и местом;
  * `lemma(lemma, clause_id, doc)` — мешок лемм единицы (поиск);
  * `article`/`category` совместимы со схемой wiki-индекса? Нет: корпус
    линеен, место — (doc, chapter, number);
  * `fts` (FTS5) — быстрый поиск по словам (если SQLite собран с FTS5),
    иначе используется таблица `lemma`.

Единица = строка файла главы; номер пункта берётся из начала строки по
общему признаку («13.3. …», «6.11. …»), без предметных слов. Новую главу
нумеруем по-своему, если пункт без номера (абзац с тем же номером, что у
последнего).

Поиск: `search(slug, words, limit)` -> единицы, где встречаются ВСЕ леммы,
с числом совпадений и цитатой.

Запуск:
  python tools/textbook_index.py textbooks/pdd_2026
  python tools/textbook_index.py textbooks/pdd_2026 --query "красный сигнал запрещает"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

WORD_RE = re.compile(r"[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z\-]*")
NUMBER_RE = re.compile(r"^\s*(\d+(?:\.\d+)*(?:\(\d+\))?)[.\s]\s*")

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clause (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc TEXT NOT NULL,
    chapter TEXT NOT NULL,
    number TEXT NOT NULL DEFAULT '',
    line_no INTEGER NOT NULL,
    text TEXT NOT NULL,
    sha1 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lemma (
    lemma TEXT NOT NULL,
    clause_id INTEGER NOT NULL,
    doc TEXT NOT NULL,
    PRIMARY KEY (lemma, clause_id)
);
CREATE INDEX IF NOT EXISTS idx_lemma ON lemma(lemma);
"""

_MORPH = None


def _lemmatize(word: str) -> str:
    """Лемма через pymorphy3 (лениво); нет pymorphy — слово как есть."""
    global _MORPH
    if _MORPH is None:
        try:
            from pymorphy3 import MorphAnalyzer
            _MORPH = MorphAnalyzer()
        except Exception:  # noqa: BLE001 - индекс строится и без морфологии
            _MORPH = False
    if not _MORPH:
        return word.lower()
    try:
        return _MORPH.parse(word.lower())[0].normal_form.lower()
    except Exception:  # noqa: BLE001
        return word.lower()


def lemmas(text: str, stop: Optional[Iterable[str]] = None) -> List[str]:
    """Уникальные леммы текста в порядке появления (служебные — из stops)."""
    stops = set(stop or ())
    out, seen = [], set()
    for w in WORD_RE.findall(text or ""):
        lw = w.lower()
        if len(lw) < 2 or lw in stops:
            continue
        lem = _lemmatize(lw)
        if lem in seen:
            continue
        seen.add(lem)
        out.append(lem)
    return out


def _stop_words() -> set:
    """Служебные слова из языкового ресурса (если он уже есть)."""
    try:
        from lang.ru.prepositions import PREPOSITIONS
        return set(PREPOSITIONS)
    except Exception:  # noqa: BLE001
        return set()


def _chapter_lines(path: str) -> List[str]:
    with open(path, encoding="utf-8") as fh:
        return [ln.strip() for ln in fh if ln.strip()]


def _open(path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def _has_fts(conn: sqlite3.Connection) -> bool:
    try:
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5("
                     "text, clause_id UNINDEXED)")
        return True
    except Exception:  # noqa: BLE001 - SQLite без FTS5
        return False


def build_index(textbook_dir: str, rebuild: bool = True) -> Dict:
    """Построить `index.sqlite` по `meta.json` и `chapters/*.txt`."""
    textbook_dir = os.path.abspath(textbook_dir)
    meta = json.load(open(os.path.join(textbook_dir, "meta.json"),
                          encoding="utf-8"))
    slug = meta.get("slug") or os.path.basename(textbook_dir)
    index_path = os.path.join(textbook_dir, "index.sqlite")
    if rebuild and os.path.exists(index_path):
        os.remove(index_path)
    conn = _open(index_path)
    stops = _stop_words()
    use_fts = _has_fts(conn)
    n_clause = 0
    n_lemma = 0
    for ch in meta.get("chapters", []):
        ch_name = ch.get("title") or ch.get("number") or ch.get("id") or ""
        path = os.path.join(textbook_dir, "chapters", ch["file"])
        if not os.path.exists(path):
            continue
        last_number = ""
        for line_no, line in enumerate(_chapter_lines(path), 1):
            m = NUMBER_RE.match(line)
            number = m.group(1) if m else last_number
            if m:
                last_number = number
            cur = conn.execute(
                "INSERT INTO clause(doc, chapter, number, line_no, text, sha1)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (slug, ch_name, number, line_no, line,
                 hashlib.sha1(line.encode("utf-8")).hexdigest()[:16]))
            cid = cur.lastrowid
            n_clause += 1
            rows = [(lem, cid, slug) for lem in lemmas(line, stops)]
            if rows:
                conn.executemany(
                    "INSERT OR IGNORE INTO lemma(lemma, clause_id, doc)"
                    " VALUES (?, ?, ?)", rows)
                n_lemma += len(rows)
            if use_fts:
                conn.execute("INSERT INTO fts(text, clause_id) VALUES (?, ?)",
                             (line, cid))
    for k, v in (("slug", slug), ("title", meta.get("title", "")),
                 ("source_type", meta.get("source_type", "")),
                 ("authority", meta.get("authority", "")),
                 ("use_fts", "1" if use_fts else "0")):
        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
                     (k, str(v)))
    conn.commit()
    n_docs = conn.execute("SELECT COUNT(DISTINCT chapter) FROM clause"
                          ).fetchone()[0]
    conn.close()
    return {"slug": slug, "clauses": n_clause, "lemmas": n_lemma,
            "chapters": n_docs, "fts": use_fts, "index": index_path}


# ── поиск ─────────────────────────────────────────────────────────────

def open_index(textbook_dir: str) -> Optional[sqlite3.Connection]:
    path = os.path.join(os.path.abspath(textbook_dir), "index.sqlite")
    if not os.path.exists(path):
        return None
    return sqlite3.connect("file:%s?mode=ro" % path, uri=True)


def _clause_rows(conn, ids: Sequence[int]) -> Dict[int, Dict]:
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    rows = conn.execute(
        "SELECT id, doc, chapter, number, line_no, text FROM clause"
        " WHERE id IN (%s)" % marks, list(ids)).fetchall()
    return {r[0]: {"id": r[0], "doc": r[1], "chapter": r[2],
                   "number": r[3], "line_no": r[4], "text": r[5]}
            for r in rows}


def search(textbook_dir: str, query: str, limit: int = 10,
           mode: str = "clause") -> List[Dict]:
    """Найти единицы, где есть ВСЕ леммы запроса.

    `mode`: "clause" — одна строка (пункт/абзац); "window" — та же строка
    плюс следующая (абзац-продолжение пункта). Возвращает
    [{id, doc, chapter, number, line_no, text, hits}], лучше первыми.
    """
    conn = open_index(textbook_dir)
    if conn is None:
        return []
    try:
        qlemmas = [l for l in lemmas(query, _stop_words()) if l]
        if not qlemmas:
            return []
        marks = ",".join("?" for _ in qlemmas)
        rows = conn.execute(
            "SELECT clause_id, COUNT(*) AS n FROM lemma"
            " WHERE lemma IN (%s) GROUP BY clause_id"
            " HAVING n = ? ORDER BY n DESC" % marks,
            qlemmas + [len(qlemmas)]).fetchall()
        ids = [r[0] for r in rows[:limit * 4]]
        data = _clause_rows(conn, ids)
        out = []
        for cid, n in rows:
            if cid not in data:
                continue
            row = dict(data[cid])
            row["hits"] = int(n)
            out.append(row)
            if len(out) >= limit:
                break
        if mode == "window":
            for row in out:
                nxt = conn.execute(
                    "SELECT id, doc, chapter, number, line_no, text FROM clause"
                    " WHERE doc=? AND chapter=? AND line_no=?",
                    (row["doc"], row["chapter"], row["line_no"] + 1)).fetchone()
                if nxt and nxt[5] and not NUMBER_RE.match(nxt[5]):
                    row["next"] = nxt[5]
        return out
    finally:
        conn.close()


def clauses_for_doc(textbook_dir: str) -> List[Dict]:
    """Все единицы учебника (для учителя: читать как текст)."""
    conn = open_index(textbook_dir)
    if conn is None:
        return []
    try:
        rows = conn.execute(
            "SELECT id, doc, chapter, number, line_no, text FROM clause"
            " ORDER BY id").fetchall()
        return [{"id": r[0], "doc": r[1], "chapter": r[2], "number": r[3],
                 "line_no": r[4], "text": r[5]} for r in rows]
    finally:
        conn.close()


def list_textbooks(root: str) -> List[Dict]:
    """Все источники в `textbooks/` с их meta (если есть)."""
    out = []
    if not os.path.isdir(root):
        return out
    for name in sorted(os.listdir(root)):
        d = os.path.join(root, name)
        meta_path = os.path.join(d, "meta.json")
        if os.path.isfile(meta_path):
            try:
                meta = json.load(open(meta_path, encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            meta["path"] = d
            meta["indexed"] = os.path.exists(os.path.join(d, "index.sqlite"))
            out.append(meta)
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="индекс учебников")
    ap.add_argument("path", nargs="?", default="textbooks",
                    help="каталог одного учебника или корень textbooks/")
    ap.add_argument("--query", default="", help="поиск после индексации")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--window", action="store_true")
    args = ap.parse_args(argv)
    if os.path.isfile(os.path.join(args.path, "meta.json")):
        dirs = [args.path]
    else:
        dirs = [m["path"] for m in list_textbooks(args.path)]
    for d in dirs:
        st = build_index(d)
        print("индекс:", st["slug"], "единиц", st["clauses"],
              "лемм", st["lemmas"], "глав", st["chapters"],
              "fts", st["fts"])
        if args.query:
            for row in search(d, args.query, limit=args.limit,
                              mode="window" if args.window else "clause"):
                print("  [%s п.%s] %s" % (row["chapter"], row["number"],
                                         row["text"][:200]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
