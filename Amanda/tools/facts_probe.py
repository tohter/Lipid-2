#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ФАКТЫ ПО СЛОВУ ДЛЯ АГЕНТА (сборщик карточек, ничего не пишет в базу).

Запуск:
  cd /home/tohter/LipidQwen && .venv/bin/python Amanda/tools/facts_probe.py кошка
  .venv/bin/python Amanda/tools/facts_probe.py автомобиль светофор доверие

Отдаёт JSON: rwn (толкование/родитель/синонимы), wikt (Викисловарь),
wiki_lead (Википедия), synonyms_graph и antonyms (граф rusynonyms).
Только чтение. Сеть не используется.
"""
import collections
import json
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AMANDA = os.path.dirname(HERE)
ROOT = os.path.dirname(AMANDA)
if AMANDA not in sys.path:
    sys.path.insert(0, AMANDA)

WIKT = os.path.join(AMANDA, "textbooks", "wiki", "wiktionary_index.sqlite")
WIKI = os.path.join(AMANDA, "textbooks", "wiki", "wiki_index.sqlite")
RS_DIR = os.path.join(AMANDA, "textbooks", "services", "rusynonyms",
                      "ru_synonyms", "_data")

MAX_TEXT = 400
MAX_GRAPH = 30
MAX_ANT = 15


def _load_graph(fname):
    path = os.path.join(RS_DIR, fname)
    graph = collections.defaultdict(set)
    if not os.path.exists(path):
        return graph
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            parts = line.split()
            if not parts:
                continue
            head = parts[0]
            for other in parts[1:]:
                graph[head].add(other)
                graph[other].add(head)
    return graph


_SYN = _load_graph("synonyms.adjlist")
_ANT = _load_graph("antonyms.adjlist")


def _clean_graph(items, limit):
    out = []
    for word in sorted(items):
        w = word.strip()
        if len(w) < 2 or "?" in w or w.startswith("-"):
            continue
        out.append(w)
        if len(out) >= limit:
            break
    return out


def _sqlite_lead(path, title):
    if not os.path.exists(path):
        return None
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        row = conn.execute(
            "select lead from article where title=?", (title,)).fetchone()
        conn.close()
    except Exception:
        return None
    if not row or not row[0]:
        return None
    return str(row[0])[:MAX_TEXT]


def sqlite_lead_yo(path, title):
    """То же, что _sqlite_lead, но НЕЗАВИСИМО от «ё».

    Викисловарь различает «вперёд»/«вперед»: точный запрос молча
    промахивался. Сначала точный, потом поиск по lower(replace('ё','е')).
    """
    lead = _sqlite_lead(path, title)
    if lead:
        return lead
    if not os.path.exists(path):
        return None
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        key = title.lower().replace("ё", "е")
        row = conn.execute(
            "select lead from article where lower(replace(title,'ё','е'))=?"
            " limit 1", (key,)).fetchone()
        conn.close()
    except Exception:
        return None
    if not row or not row[0]:
        return None
    return str(row[0])[:MAX_TEXT]


def facts(word):
    """Собрать все доступные факты об одном слове."""
    out = {"lemma": word}
    norm = word.lower().replace("ё", "е")

    try:
        from teachers import lexicon as lex
        picked = lex.ruwordnet_pick(word)
    except Exception:
        picked = None
    if picked:
        out["rwn"] = {
            "description": picked.get("description") or "",
            "parent": picked.get("hypernym") or None,
            "synonyms": list(picked.get("synonyms") or []),
        }

    lead = _sqlite_lead(WIKT, word)
    if lead:
        out["wikt"] = lead

    wiki = _sqlite_lead(WIKI, word.capitalize())
    if not wiki:
        wiki = _sqlite_lead(WIKI, word)
    if wiki:
        out["wiki_lead"] = wiki

    if _SYN.get(norm):
        out["synonyms_graph"] = _clean_graph(_SYN[norm], MAX_GRAPH)
    if _ANT.get(norm):
        out["antonyms"] = _clean_graph(_ANT[norm], MAX_ANT)

    return out


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("-")]
    if not args:
        sys.stderr.write(
            "usage: facts_probe.py СЛОВО [СЛОВО2 ...]\n")
        return 2
    rows = [facts(w) for w in args]
    if len(rows) == 1:
        print(json.dumps(rows[0], ensure_ascii=False, indent=1))
    else:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
