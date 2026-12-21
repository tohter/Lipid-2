#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kartaslov.ru: цитаты, толкования, ассоциации (НЕ знак).

Что портал даёт (проверено §25, §28):
  * толкования слова из нескольких словарей (Ушаков, Викисловарь, ...);
  * примеры употребления с автором и книгой (корпус);
  * ассоциации и синонимы к слову.
Чего НЕ даёт: направления/знака связи. «снижение веса» и «увеличение
веса» на портале встречаются одинаково часто (38 против 38) — поэтому
**знак здесь не выдумывается**: любое попадание — свидетельство «фраза
есть» (`kind="quote"`), не `sign`. Решает потом сон/человек.

Сеть: только при явном online (проверяется `AMANDA_OFFLINE=1` → отказ).
Пауза между запросами — Crawl-delay роботов kartaslov.ru (2 с), общая на
все запросы к порталу. Ответы кэшируются по (слово, вид страницы).
"""
from __future__ import annotations

import html
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, List, Optional

UA = "Amanda/0.2 (meaning engine research; offline-first)"
BASE = "https://kartaslov.ru/"

#: Crawl-delay 2 с из robots.txt kartaslov.ru.
DELAY = 2.0
RATE_WAIT = 60

_TOKEN = re.compile(r"[А-Яа-яЁёA-Za-z]+")

#: Кэши сырых страниц и разобранных данных.
_PAGE_CACHE: Dict[tuple, str] = {}
_INFO_CACHE: Dict[str, Dict] = {}
_SENT_CACHE: Dict[str, List[Dict]] = {}
_LAST_REQUEST: float = 0.0


def offline() -> bool:
    return os.environ.get("AMANDA_OFFLINE", "").strip() in ("1", "true", "yes")


def reset_cache() -> None:
    global _LAST_REQUEST
    _PAGE_CACHE.clear()
    _INFO_CACHE.clear()
    _SENT_CACHE.clear()
    _LAST_REQUEST = 0.0


def _wait_turn(delay: float = None) -> None:
    """Не чаще одного запроса за DELAY секунд (общий темп портала)."""
    global _LAST_REQUEST
    gap = DELAY if delay is None else float(delay)
    now = time.monotonic()
    wait = gap - (now - _LAST_REQUEST)
    if _LAST_REQUEST and wait > 0:
        time.sleep(wait)
    _LAST_REQUEST = time.monotonic()


def _fetch(url: str) -> str:
    """Сырой GET (без кэша; темп соблюдает `_page`)."""
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=25) as resp:
                return resp.read().decode("utf-8", "ignore")
        except urllib.error.HTTPError as err:
            if err.code in (429, 468) and attempt == 0:
                time.sleep(RATE_WAIT)
                continue
            return ""
        except (urllib.error.URLError, OSError):
            return ""
    return ""


def _url(word: str, kind: str) -> str:
    prefix = "значение-слова/" if kind == "word" else \
        "предложения-со-словом/"
    return BASE + urllib.parse.quote(prefix + word.strip().lower(),
                                     safe="/")


def _page(word: str, kind: str = "word") -> str:
    """Страница слова с кэшем и паузой; в офлайне — пустая строка."""
    if offline() or not (word or "").strip():
        return ""
    key = (" ".join((word or "").strip().lower().split()), kind)
    if key in _PAGE_CACHE:
        return _PAGE_CACHE[key]
    _wait_turn()
    raw = _fetch(_url(key[0], kind))
    _PAGE_CACHE[key] = raw
    return raw


# ── разбор HTML (чистые функции, без сети) ──────────────────────────────


def _plain(seg: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(
        re.sub(r"<[^>]+>", " ", seg or ""))).strip()


def _no_scripts(raw: str) -> str:
    return re.sub(r"<(script|style)[^>]*>.*?</\1>", " ",
                  raw or "", flags=re.S | re.I)


def _links_in(seg: str) -> List[str]:
    out: List[str] = []
    for m in re.finditer(
            r"<a[^>]*class=['\"]map-item['\"][^>]*>(.*?)</a>",
            seg or "", re.S):
        w = _plain(m.group(1))
        if w and w not in out:
            out.append(w)
    return out


def parse_word_page(raw: str) -> Dict:
    """Толкования, ассоциации, синонимы из страницы «значение слова».

    Возвращает:
      {"definitions": [{"text", "source"}], "associations": [...],
       "synonyms": [...]}
    """
    raw = _no_scripts(raw)
    defs: List[Dict] = []
    starts = [m.start() for m in
              re.finditer(r'<div\s+class=["\']v2-dict-entry["\']', raw)]
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else len(raw)
        stop = re.search(
            r'<div\s+class=["\'](?:v3-cross-block|v2-cross-link)',
            raw[s:e])
        if stop:
            e = s + stop.start()
        chunk = raw[s:e]
        msrc = re.search(
            r'<p\s+class=["\']v2-dict-source["\'][^>]*>(.*?)</p>',
            chunk, re.S)
        source = _plain(msrc.group(1)) if msrc else ""
        body = chunk[:msrc.start()] if msrc else chunk
        items = re.findall(
            r'<li\s+class=["\']v2-dict-entry-text["\'][^>]*>(.*?)</li>',
            body, re.S)
        texts = [_plain(x) for x in items] if items else [_plain(body)]
        for text in texts:
            if text and all(text != d["text"] for d in defs):
                defs.append({"text": text, "source": source})
    associations = _section_links(raw, "Ассоциации")
    synonyms = _section_links(raw, "Синонимы")
    return {"definitions": defs, "associations": associations,
            "synonyms": synonyms}


def _section_links(raw: str, title: str) -> List[str]:
    """Слова из блока `h3` «<title> к слову …»."""
    out: List[str] = []
    pat = re.compile(r"<h3[^>]*>\s*" + re.escape(title) + r"[^<]*</h3>",
                     re.S)
    for m in pat.finditer(raw):
        tail = raw[m.end():]
        nxt = re.search(
            r'<div\s+class=["\'](?:v3-cross-block|v2-cross-link|'
            r'v2-dict)(?:["\'\s])',
            tail)
        seg = tail[:nxt.start()] if nxt else tail[:4000]
        for w in _links_in(seg):
            if w not in out:
                out.append(w)
    return out


def parse_sentences_page(raw: str) -> List[Dict]:
    """Примеры употребления: [{"text", "source"}] со страницы предложений."""
    raw = _no_scripts(raw)
    out: List[Dict] = []
    starts = [m.start() for m in
              re.finditer(r'<div\s+class=["\']v2-sentence-box["\']', raw)]
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else len(raw)
        chunk = raw[s:e]
        msrc = re.search(
            r'<div\s+class=["\']v2-sentence-source["\'][^>]*>(.*?)</div>',
            chunk, re.S)
        if msrc:
            body = chunk[:msrc.start()]
            source = _plain(msrc.group(1))
        else:
            body, source = chunk, ""
        # убрать открывающий тег коробки
        body = re.sub(r"^<div[^>]*>", " ", body)
        text = _plain(body)
        if text:
            out.append({"text": text, "source": source})
    return out


# ── леммы и сравнение (без знаний о мире) ───────────────────────────────

_MORPH = None


def _lemmas_text(text: str) -> set:
    """Множество лемм слов текста (pymorphy лениво)."""
    global _MORPH
    if _MORPH is None:
        try:
            from pymorphy3 import MorphAnalyzer
            _MORPH = MorphAnalyzer()
        except Exception:
            _MORPH = False
    words = _TOKEN.findall((text or "").lower())
    out = set()
    for w in words:
        if not _MORPH:
            out.add(w)
            continue
        try:
            out.add(_MORPH.parse(w)[0].normal_form.lower())
        except Exception:
            out.add(w)
    return out


def _mentions(text: str, target: str) -> bool:
    want = _lemmas_text(target)
    return bool(want) and want <= _lemmas_text(text)


def _same_word(a: str, b: str) -> bool:
    return _lemmas_text(a) == _lemmas_text(b) and bool(_lemmas_text(a))


def _short(text: str, limit: int = 280) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


# ── данные с кэшем ──────────────────────────────────────────────────────


def word_info(word: str) -> Dict:
    """Разобранная страница «значение слова» (кэш по слову)."""
    key = " ".join((word or "").strip().lower().split())
    empty = {"definitions": [], "associations": [], "synonyms": []}
    if not key or offline():
        return empty
    if key not in _INFO_CACHE:
        _INFO_CACHE[key] = parse_word_page(_page(key, "word"))
    return _INFO_CACHE[key]


def sentences(word: str) -> List[Dict]:
    """Примеры употребления слова (кэш по слову)."""
    key = " ".join((word or "").strip().lower().split())
    if not key or offline():
        return []
    if key not in _SENT_CACHE:
        _SENT_CACHE[key] = parse_sentences_page(_page(key, "sent"))
    return _SENT_CACHE[key]


def definitions(word: str) -> List[Dict]:
    return list(word_info(word).get("definitions") or [])


def associations(word: str) -> List[str]:
    return list(word_info(word).get("associations") or [])


def synonyms(word: str) -> List[str]:
    return list(word_info(word).get("synonyms") or [])


def examples(word: str, target: Optional[str] = None) -> List[Dict]:
    """Примеры слова (если target — только где он встречается)."""
    rows = sentences(word)
    if target:
        rows = [r for r in rows if _mentions(r.get("text", ""), target)]
    return rows


def check_edge(src: str, tgt: str, rel: str = "",
               source_type: Optional[str] = None) -> Dict:
    """Проверить связь по kartaslov.ru. Возвращает свидетельство-цитату.

    Поля: ok, kind ("quote"/None), how (definition|example|association|
    synonym|None), quote, hits, sources, why, sign=None.
    Знак НЕ определяется (портал его не называет): kind никогда не "sign".
    """
    del source_type  # портал не является автором ребра из Википедии
    return pair_evidence(src, tgt)


def pair_evidence(a: str, b: str) -> Dict:
    """Есть ли на kartaslov.ru свидетельство связи пары a — b.

    Смотрим в обе стороны: толкования (a определяет b), примеры (a и b в
    одном предложении), ассоциации/синонимы (b назван соседом a). Любое
    попадание — цитата (`kind="quote"`), не знак.
    """
    empty = {"ok": False, "kind": None, "how": None, "quote": "",
             "hits": 0, "sources": [], "why": "none", "sign": None}
    if offline():
        return dict(empty, why="offline")
    a = " ".join((a or "").strip().lower().split())
    b = " ".join((b or "").strip().lower().split())
    if not a or not b:
        return dict(empty, why="empty")

    candidates: List[Dict] = []
    hits = {"definition": 0, "example": 0, "synonym": 0, "association": 0}
    sources: List[str] = []

    def add(how: str, quote: str, source: str = ""):
        if how not in sources:
            sources.append(how)
        candidates.append({"how": how, "quote": _short(quote),
                           "source": source})

    for word, other in ((a, b), (b, a)):
        info = word_info(word)
        for d in info.get("definitions") or []:
            if _mentions(d.get("text", ""), other):
                hits["definition"] += 1
                add("definition", d.get("text", ""), d.get("source", ""))
        for syn in info.get("synonyms") or []:
            if _same_word(syn, other):
                hits["synonym"] += 1
                add("synonym", "%s ≈ %s" % (word, syn))
        for assoc in info.get("associations") or []:
            if _same_word(assoc, other):
                hits["association"] += 1
                add("association", "%s → %s" % (word, assoc))
        for row in examples(word, other):
            hits["example"] += 1
            add("example", row.get("text", ""), row.get("source", ""))

    total = sum(hits.values())
    if not candidates:
        return dict(empty, why="no_match")
    rank = {"definition": 4, "example": 3, "synonym": 2, "association": 1}
    best = max(candidates, key=lambda c: rank.get(c["how"], 0))
    how = best["how"]
    if how in ("definition", "example"):
        quote = best["quote"]
    else:
        quote = "%s (%s)" % (best["quote"], how)
    return {
        "ok": True, "kind": "quote", "how": how,
        "quote": _short(quote), "hits": total, "sources": sources,
        "why": how, "sign": None,
    }


def main(argv=None):
    import argparse
    import json
    ap = argparse.ArgumentParser(description="kartaslov.ru: цитаты пары")
    ap.add_argument("a")
    ap.add_argument("b", nargs="?")
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args(argv)
    if args.offline:
        os.environ["AMANDA_OFFLINE"] = "1"
    if args.b:
        out = pair_evidence(args.a, args.b)
    else:
        out = {"definitions": definitions(args.a),
               "associations": associations(args.a),
               "synonyms": synonyms(args.a),
               "examples": examples(args.a)[:5]}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
