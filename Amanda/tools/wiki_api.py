#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ВИКИПЕДИЯ ЧЕРЕЗ API (сеть — только когда разрешено).

Как устроено:
  * Любой вызов сети проходит через `_get`, который ОТКАЗЫВАЕТ, если
    `AMANDA_OFFLINE=1` (в тестах и в офлайн-прогоне сеть выключена).
  * `search(query)` — полнотекстовый поиск API. Возвращает заголовки и
    подсветку найденного (snippet). Умеет операторы CirrusSearch: кавычки
    «для точной фразы», `insource:` для поиска по тексту статьи.
  * `text(title)` — полный ВИКИ-текст статьи (prop=extracts, plain).
  * `sentences(title, words)` — предложения статьи, где есть ВСЕ слова:
    это и есть «цитата из источника», которой можно проверить связь.

Этот модуль — только ЗАПРОС к источнику. Решать, верить ли — делу
`train_sources` (голоса) и человека.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Dict, List, Optional

API = "https://ru.wikipedia.org/w/api.php"
UA = "Amanda/0.1 (meaning engine research; offline-first)"
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"[а-яёa-z0-9\-]+", re.IGNORECASE)


def offline() -> bool:
    return os.environ.get("AMANDA_OFFLINE", "").strip() in ("1", "true", "yes")


_TEXT_CACHE: Dict[str, str] = {}


def _get(params: Dict[str, str], retry: int = 1) -> Dict:
    if offline():
        raise RuntimeError("AMANDA_OFFLINE=1 — сеть выключена")
    import time
    import httpx
    params = dict(params)
    params.setdefault("format", "json")
    params.setdefault("formatversion", "2")
    for attempt in range(retry + 1):
        r = httpx.get(API, params=params, timeout=25,
                      headers={"User-Agent": UA})
        if r.status_code == 429 and attempt < retry:
            time.sleep(3.0 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError("википедия: слишком много запросов (429)")


def _clean(snippet: str) -> str:
    """Снять HTML-подсветку <span class="searchmatch">…</span>."""
    return re.sub(r"<[^>]+>", "", snippet or "")


def search(query: str, limit: int = 5) -> List[Dict]:
    """Полнотекстовый поиск: [{title, snippet}], лучшие первыми."""
    d = _get({"action": "query", "list": "search", "srsearch": query,
              "srlimit": str(limit), "srprop": "snippet"})
    out = []
    for x in (d.get("query") or {}).get("search") or []:
        out.append({"title": x.get("title", ""),
                    "snippet": _clean(x.get("snippet", ""))})
    return out


def text(title: str) -> str:
    """Полный текст статьи (plain extract). Кэшируется в памяти."""
    if title in _TEXT_CACHE:
        return _TEXT_CACHE[title]
    d = _get({"action": "query", "prop": "extracts", "titles": title,
              "explaintext": "1", "redirects": "1"})
    pages = (d.get("query") or {}).get("pages") or []
    out = "" if not pages else (pages[0].get("extract") or "")
    _TEXT_CACHE[title] = out
    return out


def _lemmas(word: str) -> str:
    """Грубая лемма для сверки (pymorphy, лениво) — без словарей языка."""
    try:
        from pymorphy3 import MorphAnalyzer
        global _MORPH
        if _MORPH is None:
            _MORPH = MorphAnalyzer()
        return _MORPH.parse(word.lower())[0].normal_form.lower()
    except Exception:
        return word.lower()


_MORPH = None


def sentences(title: str, words: List[str]) -> List[str]:
    """Предложения статьи, где есть ВСЕ слова (по леммам)."""
    body = text(title)
    if not body:
        return []
    want = {_lemmas(w) for w in words}
    out = []
    for s in _SENT_SPLIT.split(body):
        low = {_lemmas(w) for w in _WORD.findall(s.lower())}
        if want <= low:
            out.append(s.strip())
    return out


def main(argv: Optional[List[str]] = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Википедия через API")
    ap.add_argument("query")
    ap.add_argument("--title", action="store_true",
                    help="query — точный заголовок: печатать предложения")
    ap.add_argument("--words", nargs="*", default=[])
    ap.add_argument("--limit", type=int, default=5)
    args = ap.parse_args(argv)
    if args.title:
        for s in sentences(args.query, args.words or []):
            print("*", s)
        return 0
    for r in search(args.query, limit=args.limit):
        print("-", r["title"], "|", r["snippet"][:160])
    return 0


if __name__ == "__main__":
    sys.exit(main())
