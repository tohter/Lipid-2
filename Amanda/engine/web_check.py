#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ПОДТВЕРЖДЕНИЕ ИЗ ИНТЕРНЕТА (ночь §22, шаг 1).

Сон проверяет карантин. Если локальные источники (RuWordNet, наш индекс
Википедии) молчат — идём в сеть. Сеть нужна ровно для двух вещей:

  1. **найти ТЕКСТ**, где связь названа словами (цитата-свидетельство);
  2. **проверить ЗНАК** связи (растёт или падает) через номинализацию:
     «снижение веса» против «увеличение веса».

Что НЕ считается подтверждением:

  * присутствие фразы в Википедии само по себе НЕ доказывает знак:
    «уменьшить вес» и «увеличить вес» — обе нормальные русские фразы.
    Поэтому цитата — свидетельство «фраза существует», и одна она
    НЕ поднимает доверие выше порога.
  * ребро с `source_type == "encyclopedia"` родом из Википедии —
    Википедия не может подтверждать сама себя.
  * ребро из `rwn_sense` Википедией подтверждать можно — это другой
    источник.

Про сеть: `AMANDA_OFFLINE=1` (и тесты) — `offline()` → True, запросов
нет и результат «offline». Сеть — только в явном `online=True`.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

UA = "Amanda/0.2 (meaning engine research; offline-first)"
WIKI_API = "https://ru.wikipedia.org/w/api.php"
OPENALEX_API = "https://api.openalex.org/works"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"

#: Правило частоты (заказчик): не больше 4 запросов в минуту → 15 с между
#: запросами (Википедия отдаёт 429 при частых). OpenAlex — тем же темпом.
WIKI_DELAY = 15.0
OPENALEX_DELAY = 15.0

#: Перевес одной из сторон для знака: раз в порог — и знак признан.
SIGN_RATIO = 3

#: Кэши ответов (слова/фразы повторяются у разных рёбер карантина).
_COUNT_CACHE: Dict[str, int] = {}
_ENTITY_CACHE: Dict[str, Optional[str]] = {}
_MENTION_CACHE: Dict[str, bool] = {}


def reset_cache() -> None:
    """Очистить кэши сети (для тестов)."""
    _COUNT_CACHE.clear()
    _ENTITY_CACHE.clear()
    _MENTION_CACHE.clear()

#: Словарь номинализаций живёт в языке, не в движке (страж R1).
from lang.ru import nominalisations as _nom  # noqa: E402


def offline() -> bool:
    return os.environ.get("AMANDA_OFFLINE", "").strip() in ("1", "true", "yes")


def _http_get(url: str, timeout: int = 25) -> Optional[Dict]:
    """GET → JSON. Сеть выключена (AMANDA_OFFLINE) — сразу None."""
    if offline():
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "ignore"))
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError):
        return None


def nominal(verb: str) -> Optional[str]:
    """Существительное-«знак» от глагола изменения (снизить → снижение)."""
    return _nom.nominal(verb)


# ── Википедия: фраза есть в тексте ───────────────────────────────────────


def wiki_phrase(a: str, b: str, limit: int = 2) -> Optional[str]:
    """Точная фраза «a b» в Википедии: возвращает цитату или None.

    Свидетельство СЛАБОЕ: «такая фраза в языке есть», но не про знак.
    """
    if not a or not b or offline():
        return None
    phrase = '"{} {}"'.format(a, b)
    url = (WIKI_API + "?action=query&list=search&srsearch="
           + urllib.parse.quote(phrase)
           + "&srlimit=%d&srprop=snippet&format=json&formatversion=2" % limit)
    data = _http_get(url)
    if not data:
        return None
    hits = (data.get("query") or {}).get("search") or []
    for hit in hits[:limit]:
        title = hit.get("title") or ""
        if not title:
            continue
        url2 = (WIKI_API + "?action=query&prop=extracts&titles="
                + urllib.parse.quote(title)
                + "&explaintext=1&redirects=1&format=json&formatversion=2")
        page = _http_get(url2)
        if not page:
            continue
        pages = (page.get("query") or {}).get("pages") or []
        body = (pages[0].get("extract") or "") if pages else ""
        for sent in re.split(r"(?<=[.!?])\s+", body):
            low = sent.lower()
            if a.lower() in low and b.lower() in low:
                return sent.strip()
    return None


# ── OpenAlex: знак через номинализацию ───────────────────────────────────


def abstract_count(phrase: str) -> int:
    """Число русских аннотаций OpenAlex с точной фразой (с кэшем)."""
    if offline() or not phrase:
        return 0
    key = " ".join(phrase.strip().lower().split())
    if key in _COUNT_CACHE:
        return _COUNT_CACHE[key]
    flt = 'language:ru,abstract.search:"%s"' % key.replace('"', "")
    url = OPENALEX_API + "?filter=" + urllib.parse.quote(flt) + "&per-page=1"
    data = _http_get(url)
    value = int((data.get("meta") or {}).get("count") or 0) if data else 0
    _COUNT_CACHE[key] = value
    return value


def wikidata_entity(word: str) -> Optional[str]:
    """Q-номер сущности Wikidata по слову (или None). С кэшем по слову."""
    if offline() or not (word or "").strip():
        return None
    key = " ".join(word.strip().lower().split())
    if key in _ENTITY_CACHE:
        return _ENTITY_CACHE[key]
    params = urllib.parse.urlencode({
        "action": "wbsearchentities", "search": key, "language": "ru",
        "uselang": "ru", "format": "json", "limit": 1})
    data = _http_get(WIKIDATA_API + "?" + params)
    qid = None
    if data:
        hits = data.get("search") or []
        if hits and isinstance(hits[0], dict):
            qid = hits[0].get("id")
    _ENTITY_CACHE[key] = qid
    return qid


def wd_entity(source: str, target: str,
              source_type: Optional[str] = None) -> bool:
    """Фактическое свидетельство: оба понятия есть в Wikidata (Q-номера).

    Слабая проверка существования понятий (не связи), поэтому в сне идёт по
    шагу факта. Энциклопедия (Википедия) сама себя не подтверждает.
    """
    if offline():
        return False
    if (source_type or "").strip().lower() == "encyclopedia":
        return False
    a, b = (source or "").strip().lower(), (target or "").strip().lower()
    if not a or not b:
        return False
    return bool(wikidata_entity(a) and wikidata_entity(b))


def oa_mention(source: str, target: str) -> bool:
    """Фактическое свидетельство: фраза «A B» встречается в аннотациях
    OpenAlex (русский корпус). Не про знак — только про употребление."""
    if offline():
        return False
    a, b = (source or "").strip().lower(), (target or "").strip().lower()
    if not a or not b:
        return False
    phrase = "{} {}".format(a, b)
    if phrase in _MENTION_CACHE:
        return _MENTION_CACHE[phrase]
    count = abstract_count(phrase)
    # темп OpenAlex: после запроса пауза (как у sign_by_nominalisation)
    time.sleep(OPENALEX_DELAY)
    _MENTION_CACHE[phrase] = count > 0
    return _MENTION_CACHE[phrase]


def sign_by_nominalisation(verb: str, noun: str) -> Optional[int]:
    """Знак изменения (1 / -1 / 0 / None) по перевесу аннотаций OpenAlex.

    Стороны — по номинализациям: «снижение веса» против «увеличение веса».
    Возврат: -1 (падает), 1 (растёт), 0 (ничья — не знаем), None (нельзя
    проверить: глагол не из таблицы или сеть молчит).
    """
    nom = nominal(verb)
    if not nom or not noun or offline():
        return None
    neg = nom if nom in _nom.NEG_SIDE else None
    pos = nom if nom in _nom.POS_SIDE else None
    # Если сторона не названа — берём противоположную пару из языка.
    if neg is None:
        other = _nom.opposite(nom)
        neg = other if other in _nom.NEG_SIDE else None
    if pos is None:
        other = _nom.opposite(nom)
        pos = other if other in _nom.POS_SIDE else None
    if not neg or not pos:
        return None
    cn = abstract_count("{} {}".format(neg, noun))
    time.sleep(OPENALEX_DELAY)
    cp = abstract_count("{} {}".format(pos, noun))
    time.sleep(OPENALEX_DELAY)
    if cn == 0 and cp == 0:
        return None
    if cn >= max(SIGN_RATIO * cp, SIGN_RATIO):
        return -1
    if cp >= max(SIGN_RATIO * cn, SIGN_RATIO):
        return 1
    return 0


# ── Общий шаг: одно ребро ────────────────────────────────────────────────


def check_edge(src: str, tgt: str, rel: str,
               source_type: Optional[str] = None,
               delay: bool = True) -> Dict:
    """Проверить ребро в интернете.

    Возвращает {'ok', 'quote', 'sign', 'why'}:
      ok     — подтверждение есть (знак совпал или найдена цитата);
      quote  — найденный текст из Википедии (или None);
      sign   — знак по номинализации: 1 / -1 / 0 / None;
      why    — 'offline' | 'self_source' | 'quote' | 'sign' | 'none'.
    """
    out = {"ok": False, "quote": None, "sign": None, "why": "offline"}
    if offline():
        return out
    # Википедия не подтверждает то, что сама же и породила.
    if (source_type or "").strip().lower() == "encyclopedia":
        out["why"] = "self_source"
        return out
    a = (src or "").strip().lower()
    b = (tgt or "").strip().lower()
    if not a or not b:
        out["why"] = "none"
        return out
    sign = None
    if rel in ("INCREASES", "DECREASES"):
        sign = sign_by_nominalisation(a, b)
        if sign:
            # знак совпал с тем, что записано в ребре?
            want = 1 if rel == "INCREASES" else -1
            if sign != want:
                # знак противоречит — это не подтверждение
                out.update(ok=False, sign=sign, why="conflict")
                return out
    quote = None
    if not sign:
        quote = wiki_phrase(a, b)
        if delay:
            time.sleep(WIKI_DELAY)
    ok = bool(sign) or bool(quote)
    out.update(ok=ok, quote=quote, sign=sign,
               why=("sign" if sign else ("quote" if quote else "none")))
    return out
