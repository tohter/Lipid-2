#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ВТОРОЙ ПРОГОН — ВИКИПЕДИЯ: из статьи добыть предложение-факт и связь.

Порядок (дешёвое сначала, лучше пропустить, чем соврать):
  1) ЛОКАЛЬНЫЙ ИНДЕКС (`textbooks/wiki/wiki_index.sqlite`, без сети):
     ищем статьи, где ОБА слова есть в заголовке или в lead.
     Здесь же — самая сильная подсказка: статья, в ЗАГОЛОВКЕ которой есть
     оба слова («Правый поворот на красный свет»).
  2) ПОЛНЫЙ ТЕКСТ статьи — оттуда берём ПРЕДЛОЖЕНИЕ, где стоят оба слова
     (или хотя бы одно из них — тогда это не связь, а упоминание).
     Офлайн: из дампа по смещению (`wiki_search.full_text`, ~20 с/статья).
     Онлайн: `wiki_api.text` (быстрее, но сеть; гейт AMANDA_OFFLINE).
  3) СВЯЗЬ: синапс a -[RELATED]-> b с цитатой (предложением).

Чего НЕ делает: не выдумывает вид связи («CAUSES», «IS_A») из свободного
текста — это работа учителя (`train_text`). Здесь только «источник сказал,
что эти понятия рядом» + цитата. Вид отношения у свободного текста —
RELATED (соседство), и вес по тому, где нашлось.

Запуск:
  python tools/mine_wiki.py --pair перекрёсток красный [--local] [--limit 5]
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from typing import Dict, List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("AMANDA_OFFLINE", "1")

from tools import wiki_search as wsearch  # noqa: E402

_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"[а-яёa-z0-9\-]+", re.IGNORECASE)


def _lemmas(text: str) -> List[str]:
    """Леммы слов текста (pymorphy, лениво)."""
    global _MORPH
    if _MORPH is None:
        try:
            from pymorphy3 import MorphAnalyzer
            _MORPH = MorphAnalyzer()
        except Exception:
            _MORPH = False
    out = []
    for w in _WORD.findall((text or "").lower()):
        if not _MORPH:
            out.append(w)
            continue
        try:
            out.append(_MORPH.parse(w)[0].normal_form.lower())
        except Exception:
            out.append(w)
    return out


_MORPH = None


def _lemmaset(text: str) -> set:
    return set(_lemmas(text))


def texts_for(titles: List[str], local: bool = True) -> Dict[str, str]:
    """Полные тексты статей одним заходом (один проход по индексу дампа).

    Локально: `wiki_corpus.offsets_for` (один проход по multistream-индексу
    на все статьи) + `read_articles` (seek по блокам). Онлайн: wiki_api.
    """
    out: Dict[str, str] = {}
    titles = [t for t in dict.fromkeys(titles) if t]
    if local:
        try:
            from tools import wiki_corpus as wc
            offs = wc.offsets_for(set(titles), wsearch.DUMP_IDX)
            for t, wikitext in wc.read_articles(wsearch.DUMP, offs):
                out[t] = "\n\n".join(wc.paragraphs(wikitext))
        except Exception:
            pass
    missing = [t for t in titles if not out.get(t)]
    if missing:
        try:
            from tools import wiki_api
            if not wiki_api.offline():
                for t in missing:
                    body = wiki_api.text(t)
                    if body:
                        out[t] = body
        except Exception:
            pass
    return out


def article_text(title: str, local: bool = True) -> str:
    """Полный текст одной статьи."""
    return texts_for([title], local=local).get(title, "")


def sentences_for(title: str, words: List[str], local: bool = True,
                  body: Optional[str] = None) -> List[Dict]:
    """Предложения статьи, где есть слова пары.

    Возвращает [{"text":…, "hit": сколько слов пары в предложении,
                 "all": все ли слова}] — полные (hit=2), потом частичные.
    """
    body = body if body is not None else article_text(title, local=local)
    if not body:
        return []
    want = [_lemmaset(w) for w in words]
    found = []
    for s in _SENT_SPLIT.split(body):
        s = s.strip()
        if len(s) < 20 or len(s) > 600:
            continue
        low = _lemmaset(s)
        hits = sum(1 for w in want if w and w <= low)
        if hits:
            found.append({"text": s, "hit": hits, "all": hits == len(words)})
    found.sort(key=lambda x: -x["hit"])
    return found


def cooccur(concepts: List[str], quotes: List[str],
            min_count: int = 2) -> List[Dict]:
    """Понятия, которые встречаются В ОДНОМ предложении.

    Это НЕ вывод и не смысл — это голос источника: «в одной мысли оба
    слова рядом» (12 предложений про «красный» и «светофор» — не случайность).
    Возвращает отсортированный по числу свидетельств список:
      [{"a":…, "b":…, "count": N, "quote": первый цитата}]
    """
    want = {c: _lemmaset(c) for c in concepts}
    counts: Dict[tuple, int] = {}
    quote: Dict[tuple, str] = {}
    for s in quotes:
        low = _lemmaset(s)
        hits = [c for c in concepts if want[c] and want[c] <= low]
        for i, a in enumerate(hits):
            for b in hits[i + 1:]:
                key = (a, b) if a <= b else (b, a)
                counts[key] = counts.get(key, 0) + 1
                quote.setdefault(key, s)
    out = [{"a": a, "b": b, "count": n, "quote": quote[(a, b)]}
           for (a, b), n in counts.items() if n >= min_count]
    out.sort(key=lambda x: -x["count"])
    return out


def mine_pairs(pairs: List[List[str]], limit: int = 3,
               local: bool = True) -> List[Dict]:
    """Найти статьи под КАЖДУЮ пару и вернуть факты с цитатами.

    Сначала собираем кандидатов по локальному индексу (быстро, без сети),
    потом ОДНИМ заходом читаем полные тексты, потом режем на предложения.
    """
    cand: Dict[str, List[str]] = {}
    for a, b in pairs:
        titles = []
        try:
            for r in wsearch.search([a, b], limit=limit):
                titles.append(r["title"])
        except Exception:
            pass
        cand[(a, b)] = titles
    all_titles = [t for ts in cand.values() for t in ts]
    bodies = texts_for(all_titles, local=local) if all_titles else {}
    out = []
    for a, b in pairs:
        arts = []
        for t in cand[(a, b)]:
            sents = sentences_for(t, [a, b], local=local,
                                  body=bodies.get(t) or "")
            if not sents:
                continue
            arts.append({"title": t, "sentences": sents})
        out.append({"a": a, "b": b, "articles": arts})
    return out


def mine_pair(a: str, b: str, limit: int = 5, local: bool = True,
              titles: Optional[List[str]] = None) -> Dict:
    """Факты по одной паре (заворачиваем в mine_pairs)."""
    return mine_pairs([[a, b]], limit=limit, local=local)[0]


def mine_titles(concepts: List[str], local: bool = True,
                min_hit: int = 2) -> List[Dict]:
    """ВОЛНА 2: статьи, чьё ИМЯ — само понятие («светофор» -> «Светофор»).

    Зачем: локальный индекс хранит только LEAD, а нужное предложение может
    жить в теле статьи («Светофор»: «красный — движение запрещается»).
    Поэтому: для каждого понятия ищем статью с точно таким заголовком,
    читаем её полный текст одним заходом и берём предложения, где есть
    хотя бы `min_hit` понятий из набора (по умолчанию 2 — связь, а не
    просто упоминание).
    """
    titles: Dict[str, str] = {}
    for c in concepts:
        try:
            row = wsearch.title_exact(c)
        except Exception:
            row = None
        if row and row.get("title"):
            titles[row["title"]] = c
    if not titles:
        return []
    bodies = texts_for(list(titles), local=local)
    out = []
    for title, concept in titles.items():
        body = bodies.get(title) or ""
        if not body:
            continue
        arts = sentences_for(title, concepts, local=local, body=body)
        arts = [s for s in arts if s["hit"] >= min_hit]
        # LEAD — определение понятия из первых рук («Светофор разрешает
        # или запрещает движение…»): в нём может быть ТОЛЬКО одно
        # понятие, но это именно связь «понятие — его действие».
        try:
            row = wsearch.article_row(title) or {}
        except Exception:
            row = {}
        lead = (row.get("lead") or "").strip()
        if lead:
            seen = {s["text"] for s in arts}
            for s in sentences_for(title, [concept], local=local, body=lead):
                if s["text"] not in seen:
                    arts.insert(0, s)
        out.append({"title": title, "concept": concept, "sentences": arts})
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Википедия: предложение-факт")
    ap.add_argument("--pair", nargs=2, action="append", default=None,
                    metavar=("A", "B"))
    ap.add_argument("--limit", type=int, default=3)
    ap.add_argument("--online", action="store_true",
                    help="брать полный текст через API (нужна сеть)")
    ap.add_argument("--titles", nargs="+", default=None,
                    metavar="CONCEPT",
                    help="волна 2: статьи с названием=понятие")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.titles:
        items = mine_titles(args.titles, local=not args.online)
        if args.json:
            import json
            print(json.dumps(items, ensure_ascii=False, indent=2))
            return 0
        for it in items:
            print("== статья «%s» (понятие %s)" % (it["title"], it["concept"]))
            for s in it["sentences"][:6]:
                print("   [%d] %s" % (s["hit"], s["text"][:200]))
        return 0

    if not args.pair:
        print("нужна пара (--pair) или понятия (--titles)", file=sys.stderr)
        return 2
    res = mine_pairs([list(p) for p in args.pair], limit=args.limit,
                     local=not args.online)
    if args.json:
        import json
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    for item in res:
        print("== %s + %s" % (item["a"], item["b"]))
        for art in item["articles"]:
            print("  «%s»" % art["title"])
            for s in art["sentences"][:2]:
                print("     [%d] %s" % (s["hit"], s["text"][:200]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
