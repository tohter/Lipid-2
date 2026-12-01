#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
LEXICON: внешние лексикографические источники для учителя.

Два уровня источников, чтобы не перегружать сеть и получать честные
толкования для ВСЕХ частей речи:

  RuWordNet  (локальная БД, ~100 МБ) — первый источник:
    - description (толкование синсета);
    - synonyms   (синсет — синонимический ряд);
    - hypernym   (родительское понятие, ОДНА ступень).
    Локально, без сети, без rate-limit. Слова, которых нет в тезаурусе,
    возвращают None.

  Wiktionary (ru.wiktionary.org, сеть) — второй источник, ЗАПАС:
    - description: первое словарное толкование («# ...»), вычищенное от
      вики-разметки и примеров.

Согласованность значения: многозначные слова (свет, атмосфера, клетка...)
имеют разные синсеты с разными смыслами. Чтобы НЕ склеить описание из одного
значения с синонимами из другого, выбор синсета СОГЛАСУЕТСЯ по двум сигналам:

  - КОНТЕКСТ текста: слова учебного абзаца, пересекающиеся с синонимами/
    гиперонимами/описанием синсета. Сильный сигнал: если один синсет резко
    пересекается с контекстом, берём его.
  - WIKT-ТОЛКОВАНИЕ: первое словарное толкование слова из Wiktionary;
    синсет, чей словарь ближе всего к нему по пересечению. Слабый сигнал,
    решает ничьи и случаи, где контекст не дал ответа.

Итог: все данные (description, synonyms, hypernym) берутся из ОДНОГО выбранного
синсета, поэтому не расходятся между собой.

Правила хозяина:
  - description — обязательное поле для карточек понятий;
  - синонимы — из синсета (только основное значение, без жаргона других);
  - родитель — на ОДНУ ступень вверх (гипероним), карточка создаётся
    автоматически;
  - слова храним в нижнем регистре (RuWordNet даёт ВЕРХНИМ).
"""
import os
import re
import urllib.parse
import urllib.request
from typing import Dict, Optional

_UA = {"User-Agent": "LipidQwen/1.0 (learning)"}


# ── RuWordNet (локальная БД) ──
_RWN = None
_RWN_TRIED = False


def _rwn():
    """Ленивая загрузка RuWordNet (один раз на процесс)."""
    global _RWN, _RWN_TRIED
    if not _RWN_TRIED:
        _RWN_TRIED = True
        try:
            from ruwordnet import RuWordNet
            _RWN = RuWordNet()
        except Exception:
            _RWN = None
    return _RWN


def _synsets_of(lemma: str):
    """Все уникальные синсеты слова из RuWordNet (без загрузки источника)."""
    wn = _rwn()
    if wn is None:
        return []
    try:
        senses = wn.get_senses(lemma.strip().lower())
    except Exception:
        return []
    synsets = []
    for sense in senses:
        s = sense.synset
        if s and all(s.id != x.get("id") for x in synsets):
            synsets.append({"id": s.id, "title": s.title,
                            "definition": (s.definition or "").strip(),
                            "senses": [x.name for x in s.senses],
                            "hypernyms": [h.title for h in s.hypernyms]})
    return synsets


def _synset_bag(syn: Dict, lemmatize) -> set:
    """Множество лемм слов из синсета: синонимы + гиперонимы + описание."""
    bag = set()
    for name in syn["senses"]:
        for t in re.findall(r"[а-яё]+", name.lower()):
            bag.add(lemmatize(t))
    for h in syn["hypernyms"]:
        for t in re.findall(r"[а-яё]+", h.lower()):
            bag.add(lemmatize(t))
    for w in re.findall(r"[а-яё]+", syn["definition"].lower()):
        bag.add(lemmatize(w))
    return bag


def _lemmatize(word: str) -> str:
    """Лемматизация через pymorphy3 (с ленивой инициализацией)."""
    global _MORPH
    if _MORPH is None:
        try:
            import pymorphy3
            _MORPH = pymorphy3.MorphAnalyzer()
        except Exception:
            _MORPH = False
    if not _MORPH:
        return word.lower()
    try:
        return _MORPH.parse(word)[0].normal_form.lower()
    except Exception:
        return word.lower()


_MORPH = None


def _wikt_desc_words(lemma: str) -> set:
    """Леммы слов первого словарного толкования Wiktionary (для согласования).
    Если сети нет — пустое множество, тогда выбор идёт только по контексту."""
    wt = _wiktionary_wikitext(lemma)
    for line in wt.splitlines():
        s = line.strip()
        if s.startswith("# ") and "==" not in s:
            t = re.sub(r"\{\{[^{}]*\}\}", "", s[2:])
            t = re.sub(r"\[\[([^|\]]*)\|?[^\]]*\]\]", r"\1", t)
            t = t.replace("|", "").strip(" *")
            t = re.sub(r"\{\{пример[^{}]*\}\}", "", t)
            t = re.sub(r"\s+", " ", t).strip()
            t = re.split(r"\{\{пример", t)[0].strip()
            if t:
                return {_lemmatize(w) for w in re.findall(r"[а-яё]+", t.lower())}
    return set()


def pick_synset(lemma: str, context: Optional[set] = None,
                use_wikt: bool = True) -> Optional[Dict]:
    """
    Выбирает ОДИН синсет слова, согласованный по контексту текста и
    Wiktionary-толкованию. Возвращает синсет-словарь RuWordNet или None.

    Стратегия:
      1. Контекст текста — сильный сигнал. Если один синсет пересекается с
         контекстом РЕЗКО (>=2 слов и строго больше всех остальных), берём его.
      2. Иначе Wiktionary-толкование — слабый сигнал: синсет, чей словарь
         больше всего пересекается со словами первого толкования. Решает
         ничьи по контексту и выбирает значение, когда контекст молчит.
      3. Если ни тот, ни другой не дал отличий — первый синсет.
    """
    synsets = _synsets_of(lemma)
    if not synsets:
        return None
    context = context or set()

    # один синсет — выбирать не из чего: Wiktionary для ВЫБОРА не нужен
    # (описание при пустом возьмёт Wiktionary отдельно, в _teach_new_words)
    if len(synsets) == 1:
        return synsets[0]

    # сильный сигнал: контекст
    crows = [(len(_synset_bag(s, _lemmatize) & context), s) for s in synsets]
    crows.sort(key=lambda r: r[0], reverse=True)
    if len(crows) > 1 and crows[0][0] >= 2 and crows[0][0] > crows[1][0]:
        return crows[0][1]

    # слабый сигнал: Wiktionary-толкование (с бонусом за контекст при равенстве)
    if use_wikt:
        wset = _wikt_desc_words(lemma)
        best = None
        best_score = -1
        for s in synsets:
            bag = _synset_bag(s, _lemmatize)
            score = len(bag & wset) + len(bag & context)
            if score > best_score:
                best_score = score
                best = s
        if best is not None and best_score > 0:
            return best

    return synsets[0]


def _pack(syn: Dict, lemma: str) -> Dict:
    """Из выбранного синсета собирает данные для карточки: description,
    synonyms, hypernym (одна ступень). Всё из ОДНОГО синсета."""
    description = syn["definition"]
    self_names = {n.strip().lower() for n in syn["senses"]}
    synonyms = []
    for n in sorted(self_names):
        n = n.strip().lower()
        if n and n != lemma.strip().lower():
            synonyms.append(n)
    hypernym = ""
    for h in syn["hypernyms"]:
        h = h.strip().lower()
        if h and h not in self_names:
            hypernym = h
            break
    return {"description": description, "synonyms": synonyms,
            "hypernym": hypernym}


def ruwordnet_pick(lemma: str, context: Optional[set] = None,
                   use_wikt: bool = True) -> Optional[Dict]:
    """
    Главный вход для учителя: согласованные данные по слову для карточки.
    Выбирает синсет (контекст + Wiktionary), затем возвращает
    {description, synonyms[], hypernym} из ЭТОГО синсета. None, если слова нет.
    Для однозначных слов Wiktionary не дёргаем (выбирать не из чего).
    """
    synsets = _synsets_of(lemma)
    if not synsets:
        return None
    # однозначное слово — без сети: первый (единственный) синсет
    if len(synsets) == 1:
        return _pack(synsets[0], lemma)
    syn = pick_synset(lemma, context, use_wikt)
    if syn is None:
        return None
    return _pack(syn, lemma)


# ── Совместимость: старый API без согласования (первый синсет) ──

def ruwordnet_lookup(lemma: str) -> Optional[Dict]:
    """
    Старый вход: первый синсет без согласования. Оставлен для совместимости.
    Учитель должен использовать ruwordnet_pick (согласованный).
    """
    synsets = _synsets_of(lemma)
    if not synsets:
        return None
    # description: первый синсет с непустым толкованием (старое поведение)
    for syn in synsets:
        if syn["definition"]:
            return _pack(syn, lemma)
    return _pack(synsets[0], lemma)


# ── Wiktionary (ru.wiktionary.org) — запас для description ──

_WIKT_CACHE = {}
_WIKT_PAUSE = 3.0   # сек между запросами (429 при частых запросах)
_last_wikt = 0.0


def _http_get(url: str, timeout: int = 25) -> str:
    import time
    global _last_wikt
    now = time.monotonic()
    if _last_wikt and (now - _last_wikt) < _WIKT_PAUSE:
        time.sleep(_WIKT_PAUSE - (now - _last_wikt))
    _last_wikt = time.monotonic()
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _wiktionary_wikitext(lemma: str) -> str:
    """Сырой wikitext статьи (с кешем, паузой и 1 повтором при пустом ответе).
    Пустой ответ при живом интернете — почти всегда 429/временный сбой:
    пробуем ещё раз после паузы."""
    if lemma in _WIKT_CACHE:
        return _WIKT_CACHE[lemma]
    import json
    wt = ""
    for attempt in (0, 1):
        try:
            url = ("https://ru.wiktionary.org/w/api.php?action=parse"
                   "&page=%s&prop=wikitext&format=json"
                   % urllib.parse.quote(lemma.strip()))
            wt = json.loads(_http_get(url)).get("parse", {}).get("wikitext", {}) \
                .get("*", "")
        except Exception:
            wt = ""
        if wt:
            break
        import time
        time.sleep(_WIKT_PAUSE)
    _WIKT_CACHE[lemma] = wt
    return wt


def wiktionary_description(lemma: str) -> str:
    """Первое словарное толкование слова из Викисловаря (вычищенное).

    Возвращает пустую строку, если сети нет / статьи нет / толкования нет.
    Дёргать только когда RuWordNet не дал description. Кеш + пауза против 429.
    """
    wt = _wiktionary_wikitext(lemma)
    for line in wt.splitlines():
        s = line.strip()
        if s.startswith("# ") and "==" not in s:
            t = re.sub(r"\{\{[^{}]*\}\}", "", s[2:])
            t = re.sub(r"\[\[([^|\]]*)\|?[^\]]*\]\]", r"\1", t)
            t = t.replace("|", "").strip(" *")
            t = re.sub(r"\{\{пример[^{}]*\}\}", "", t)
            t = re.sub(r"\{\{пример\|[^{}]*\}\}", "", t)
            t = re.sub(r"\s+", " ", t).strip()
            t = re.split(r"\{\{пример", t)[0].strip()
            if t:
                return t[:220]
    return ""