#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ТРИ ИСТОЧНИКА -> ГОЛОСА -> СВЯЗЬ С МЕТКОЙ (фаза 1).

Правило хозяина: «двойная или тройная проверка — кто-то подскажет новую
связь, а не только Википедия». Поэтому связь между двумя понятиями
добывается не из одного места, а голосованием источников:

  rwn   — RuWordNet: hypernym / related / domain (локально)
  wikt  — Викисловарь: определение (локально, из индекса)
  wiki  — Википедия: статья, где оба слова рядом в lead или в полном тексте
          (локальный индекс + дамп; сеть — только через API-слой)

Голосование:
  2+ источника сказали одно и то же      -> связь СИЛЬНАЯ (strong=True)
  1 источник                              -> связь СЛАБАЯ, source_type=<кто>
  источники разошлись                     -> связь НИКАКАЯ, расхождение
                                             запоминается как ЗНАНИЕ
                                             («disagreement — тоже факт»)

Связь всегда возвращается с ЦИТАТОЙ и именем источника: любой вывод можно
проверить фактом, а не поверить программе.

Здесь нет предметных слов. Есть только механика: спросить источники и
сосчитать голоса. Какие именно отношения поддержаны, решает грамматика
русского текста (учитель `TextTeacher`) и иерархия RuWordNet.
"""
import os
import re
import sys
from typing import Dict, List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools import wiki_search as wsearch  # noqa: E402

_LEXICON = None


def _lexicon():
    global _LEXICON
    if _LEXICON is None:
        from teachers import lexicon
        _LEXICON = lexicon
    return _LEXICON


# ── RuWordNet ───────────────────────────────────────────────────────────

def _bare(text: str) -> str:
    """Текст к сравнению без разницы ё/е и регистра (орфография RuWordNet)."""
    return (text or "").lower().replace("ё", "е").strip()


def _match_phrase(title: str, target: str) -> bool:
    """Синсет `title` и `target` — одно и то же имя.

    RuWordNet называет синсет полнее: «РЕГУЛИРУЕМЫЙ ПЕРЕКРЕСТОК» про
    «перекрёсток». Поэтому сравниваем НАБОРАМИ СЛОВ: все слова target есть
    в title (в любом порядке), и title не длиннее target больше чем на два
    слова (иначе «дорога» — это про всё на свете).
    """
    a = _bare(title)
    b = _bare(target)
    if not a or not b:
        return False
    if a == b:
        return True
    wa, wb = set(a.split()), set(b.split())
    return wb <= wa and len(wa) - len(wb) <= 2


def rwn_votes(child: str, parent: str, depth: int = 3) -> List[Dict]:
    """Голоса RuWordNet: hypernym (в пределах depth), related, domain."""
    lex = _lexicon()
    votes: List[Dict] = []
    if lex.rwn_has_hypernym(child, parent, depth=depth):
        votes.append({"rel": "IS_A", "source": "rwn",
                      "quote": "hypernym(%s) ⊇ %s" % (child, parent)})
    # related и domain — только если синсет выбран однозначно
    try:
        from ruwordnet import RuWordNet
        wn = lex._rwn()
        if wn is None:
            return votes
        senses = wn.get_senses(child) or wn.get_senses(
            child.replace("ё", "е"))
        # RuWordNet пишет без ё («ПЕРЕКРЕСТОК»), а речь — с ё
        # («перекрёсток»); сверяем в одной орфографии (та же поправка,
        # что в lexicon._synsets_of).
        target = _bare(parent)
        for sd in senses:
            syn = sd.synset
            for r in list(syn.related) + list(syn.domains):
                if _match_phrase(r.title, target):
                    rel = ("RELATED" if r in syn.related else "DOMAIN")
                    votes.append({"rel": rel, "source": "rwn",
                                  "quote": "%s: %s -> %s" % (
                                      rel, syn.title, r.title)})
    except Exception:
        pass
    return votes


# ── Викисловарь (локальный индекс) ─────────────────────────────────────

def wikt_votes(lemma: str, token: str) -> List[Dict]:
    """Слово и его сосед встречаются в одном определении Викисловаря."""
    path = os.path.join(ROOT, "textbooks", "wiki", "wiktionary_index.sqlite")
    if not os.path.exists(path):
        return []
    import sqlite3
    votes = []
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        try:
            rows = conn.execute(
                "SELECT title, lead FROM article WHERE lower(title) = ?",
                (lemma.lower(),)).fetchall()
            for title, lead in rows:
                low = (lead or "").lower()
                if token.lower() in low:
                    votes.append({"rel": "MENTIONS", "source": "wikt",
                                  "quote": "%s: %s" % (
                                      title, _snippet(low, token.lower()))})
        finally:
            conn.close()
    except Exception:
        pass
    return votes


# ── Википедия (локальный индекс) ───────────────────────────────────────

def wiki_votes(a: str, b: str, limit: int = 5) -> List[Dict]:
    """Статьи, где оба слова в одном lead (они рядом по смыслу)."""
    votes = []
    try:
        found = wsearch.search([a, b], limit=limit)
    except Exception:
        return []
    for row in found:
        votes.append({"rel": "MENTIONS", "source": "wiki",
                      "quote": "%s (title=%%%d w=%s)" % (
                          row["title"], row["in_title"], row["weight"])})
    return votes


# ── kartaslov.ru (только online; цитаты, не знак) ───────────────────────

def kartaslov_votes(a: str, b: str) -> List[Dict]:
    """Свидетельство kartaslov.ru: толкование/пример/ассоциация пары.

    Любое попадание — `MENTIONS` с цитатой (`kind="quote"`): портал не
    называет знак/направление, поэтому это слабый голос, а не `IS_A`.
    В офлайне/без сети — пусто (сам инструмент уважает AMANDA_OFFLINE).
    """
    try:
        from tools import kartaslov_check
        got = kartaslov_check.pair_evidence(a, b)
    except Exception:
        return []
    if not got or not got.get("ok"):
        return []
    return [{"rel": "MENTIONS", "source": "kartaslov",
             "quote": got.get("quote") or "",
             "kind": got.get("kind") or "quote",
             "hits": got.get("hits", 0)}]


def _snippet(text: str, token: str, width: int = 80) -> str:
    i = text.find(token)
    if i < 0:
        return text[:width]
    return text[max(0, i - width // 3):i + width // 2].strip()


# ── Голосование ────────────────────────────────────────────────────────

def relation(a: str, b: str, semantic: Optional[str] = None,
             online: bool = False) -> Dict:
    """Спросить все источники про связь `a -> b` и сосчитать голоса.

    `semantic` — вид связи, про который спрашиваем («IS_A», «RELATED»...):
    тогда голоса фильтруются по его имени и сверяются только с ним.
    `online` — добавить внешний kartaslov.ru (цитаты/ассоциации, не знак);
    по умолчанию выключен, как и вся сеть.
    """
    votes: List[Dict] = []
    votes += rwn_votes(a, b)
    votes += wikt_votes(a, b)
    votes += wiki_votes(a, b)
    if online:
        votes += kartaslov_votes(a, b)
    if semantic:
        votes = [v for v in votes if v["rel"] == semantic]

    # Голос — это «источник считает a и b связанными». Вид связи
    # у источников свой (rwn: RELATED/DOMAIN/IS_A, wiki: MENTIONS),
    # поэтому голоса НЕ группируются по имени отношения: иначе два
    # источника никогда не сойдутся (у них разные словари имён).
    sources = sorted({v["source"] for v in votes})
    kinds = {v["source"]: v["rel"] for v in votes}
    strong = len(sources) >= 2
    # Расхождение — тоже знание: источники говорят о разной СТЕПЕНИ
    # близости (rwn IS_A ≠ wiki MENTIONS). Не ошибка, а факт: «в словаре
    # это иерархия, в энциклопедии — соседство».
    disagreement = len(set(kinds.values())) > 1
    return {
        "a": a, "b": b,
        "rel": (semantic or (votes[0]["rel"] if votes else None)),
        "semantic": semantic,
        "sources": sources,
        "kinds": kinds,
        "strong": strong,
        "weak": bool(votes) and not strong,
        "disagreement": disagreement,
        "votes": votes,
        "quote": votes[0]["quote"] if votes else "",
    }


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="голоса источников о связи")
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--semantic", default=None)
    ap.add_argument("--online", action="store_true")
    args = ap.parse_args(argv)
    out = relation(args.a, args.b, args.semantic, online=args.online)
    import json
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
