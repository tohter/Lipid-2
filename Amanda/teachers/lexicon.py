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
from functools import lru_cache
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


@lru_cache(maxsize=512)
def _synsets_of(lemma: str):
    """Все уникальные синсеты слова из RuWordNet (без загрузки источника).

    __Гиперонимы и имена синсетов берём ПАКЕТНО, одним SQL-запросом.__ Через
    ORM (`s.hypernyms`, `s.senses`) каждый синсет тянет отдельный ленивый
    запрос — на документ их сотни, и 85% времени уходило именно на это.
    Результат тот же: те же пары из той же таблицы, только без ORM-обвязки.
    Без кэша главное здесь не скорость SQL, а отсутствие ленивых загрузок.
    __Если прямой SQL недоступен — молча откатываемся на ORM.__
    """
    wn = _rwn()
    if wn is None:
        return []
    key = lemma.strip().lower()
    try:
        senses = wn.get_senses(key)
    except Exception:
        return []
    if not senses:
        # Орфографическая нормализация ё->е: RuWordNet местами пишет слово без
        # ё («перекресток», а не «перекрёсток»), и запрос по форме из текста
        # молча пропускал бы синсет. Это орфография, а не знание о мире.
        alt = key.replace("ё", "е")
        if alt != key:
            try:
                senses = wn.get_senses(alt)
            except Exception:
                return []

    uniq = []
    for sense in senses:
        s = sense.synset
        if s and all(s.id != x["id"] for x in uniq):
            uniq.append({"id": s.id, "title": s.title,
                         "definition": (s.definition or "").strip()})
    if not uniq:
        return []

    ids = [u["id"] for u in uniq]
    bulk = _bulk_synset_info(wn, ids)
    if bulk is None:
        # откат на ORM: тот же результат, только медленнее
        for sense in senses:
            s = sense.synset
            for u in uniq:
                if u["id"] == s.id:
                    u["senses"] = [x.name for x in s.senses]
                    u["hypernyms"] = [h.title for h in s.hypernyms]
                    break
        return [u for u in uniq if "senses" in u]

    out = []
    for u in uniq:
        names, hypers = bulk.get(u["id"], ([], []))
        out.append({"id": u["id"], "title": u["title"],
                    "definition": u["definition"],
                    "senses": names, "hypernyms": hypers})
    return out


def _bulk_synset_info(wn, ids):
    """Имена и гиперонимы для набора синсетов — двумя пакетными запросами.

    Возвращает `{id: ([имена], [гиперонимы])}` или None, если не вышло.
    Порядок имён — по id sense (как `order_by=Sense.id` в ORM), чтобы
    результат был тот же, что у ORM.
    """
    try:
        from sqlalchemy import text
        session = wn.session
        q_names = text(
            "select sense.synset_id, sense.name from sense "
            "where sense.synset_id in :ids order by sense.synset_id, sense.id"
        ).bindparams(__import__("sqlalchemy").bindparam("ids", expanding=True))
        q_hypers = text(
            "select r.hyponym_id, s.title from hypernym_relation r "
            "join synset s on s.id = r.hypernym_id "
            "where r.hyponym_id in :ids"
        ).bindparams(__import__("sqlalchemy").bindparam("ids", expanding=True))
        info = {i: [[], []] for i in ids}
        for sid, name in session.execute(q_names, {"ids": ids}):
            if sid in info and name is not None:
                info[sid][0].append(name)
        for sid, title in session.execute(q_hypers, {"ids": ids}):
            if sid in info and title is not None:
                info[sid][1].append(title)
        return {k: (v[0], v[1]) for k, v in info.items()}
    except Exception:
        return None


_STOP = {"и", "или", "а", "но", "да", "же", "ли", "не", "ни",
          "для", "из", "в", "во", "с", "со", "на", "по", "от", "о",
          "об", "за", "над", "под", "перед", "между", "при", "у", "к",
          "до", "это", "как", "так", "такой", "также", "который",
          "которая", "которое", "которые", "которого", "которых", "чей",
          "весь", "вся", "всё", "все", "ещё", "уже", "быть",
          "только", "тем", "то", "чтобы", "потому", "поскольку", "если",
          "будто", "хотя", "однако", "причём", "притом", "другой", "один",
          "сам", "сама", "само", "сами", "без", "про", "через", "надо"}


def _content_word(word: str) -> bool:
    """Знаменательное ли слово (не предлог/союз/частица/местоимение/числит.).
    Исключаем служебные слова из стоп-списка и по морфологии pymorphy."""
    w = word.strip().lower()
    if not w or w in _STOP or len(w) < 2:
        return False
    global _MORPH
    if _MORPH is None:
        try:
            import pymorphy3
            _MORPH = pymorphy3.MorphAnalyzer()
        except Exception:
            _MORPH = False
    if not _MORPH:
        return True
    try:
        tag = _MORPH.parse(w)[0].tag
        if tag.POS in ("PREP", "CONJ", "PRCL", "NPRO", "INTJ", "NUMR"):
            return False
        if tag.POS == "VERB" and w in ("быть", "есть", "стать", "являться"):
            return False
    except Exception:
        pass
    return True


def _synset_bag(syn: Dict, lemmatize) -> set:
    """Множество ЗНАМЕНАТЕЛЬНЫХ лемм из синсета: синонимы + гиперонимы +
    описание (служебные слова отфильтрованы, чтобы не давать ложных
    совпадений с текстом по «который», «состоять» и т.п.)."""
    bag = set()
    for name in syn["senses"]:
        for t in re.findall(r"[а-яё]+", name.lower()):
            if _content_word(t):
                bag.add(lemmatize(t))
    for h in syn["hypernyms"]:
        for t in re.findall(r"[а-яё]+", h.lower()):
            if _content_word(t):
                bag.add(lemmatize(t))
    for w in re.findall(r"[а-яё]+", syn["definition"].lower()):
        if _content_word(w):
            bag.add(lemmatize(w))
    return bag


def _synset_bag_raw(syn: Dict, lemmatize) -> set:
    """Неотфильтрованный bag (синонимы + гиперонимы + описание), БЕЗ отсева
    служебных слов. Нужен для СЛАБОГО Wiktionary-сигнала: там незначимые
    совпадения по «в»/«быть» бывают единственным различителем («вера» ->
    «убеждённость» совпадает с толкованием только через предлог «в»), и
    фильтрация их выкидывала, лишая сигнал силы."""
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


def _synset_name_bag(syn: Dict, lemmatize) -> set:
    """Только ИМЕННЫЕ смысловые слова синсета: синонимы + гиперонимы
    (БЕЗ описания). Описание бытовых значений длинное и засоряет выбор
    служебными/общими словами («состоять», «помещение»), поэтому для
    сильного контекстного сигнала берём только имена/гиперонимы."""
    bag = set()
    for name in syn["senses"]:
        for t in re.findall(r"[а-яё]+", name.lower()):
            if _content_word(t):
                bag.add(lemmatize(t))
    for h in syn["hypernyms"]:
        for t in re.findall(r"[а-яё]+", h.lower()):
            if _content_word(t):
                bag.add(lemmatize(t))
    return bag


def _synset_hypernyms(syn: Dict, lemmatize) -> set:
    """Леммы гиперонимов синсета (один уровень)."""
    out = set()
    for h in syn["hypernyms"]:
        for t in re.findall(r"[а-яё]+", h.lower()):
            if _content_word(t):
                out.add(lemmatize(t))
    return out


@lru_cache(maxsize=32)
def _topic_markers(context: frozenset) -> set:
    """ДОМИНИРУЮЩИЕ тематические маркеры текста: гиперонимы слов контекста
    (один уровень), встречающиеся НЕ МЕНЕЕ 2 РАЗ. Редкие гиперонимы
    (одноразовые, вроде «помещение»/«снаряд») отбрасываем, чтобы при ничьей
    по общим словам предпочесть синсет с тематическим гиперонимом текста
    (научный текст -> повторяющиеся биологические гиперонимы)."""
    freq = {}
    for w in context or ():
        if not _content_word(w):
            continue
        for s in _synsets_of(w):
            for h in s["hypernyms"]:
                for t in re.findall(r"[а-яё]+", h.lower()):
                    if _content_word(t):
                        lem = _lemmatize(t)
                        freq[lem] = freq.get(lem, 0) + 1
    return {k for k, v in freq.items() if v >= 2}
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


def _context_scores(synsets, context: set):
    """Оценки синсетов по контексту (сильный сигнал pick_synset).

    Возвращает список целых того же порядка, что synsets. Логика вынесена,
    чтобы её использовал и строгий выбор родителя (см. pick_parent).
    """
    context = context or set()
    marks = _topic_markers(frozenset(context))
    rows = []
    for s in synsets:
        nb = _synset_name_bag(s, _lemmatize)
        n = len(nb & context)
        # тематический бонус: гипероним синсета совпал с тематикой текста
        # (научный текст -> биологические гиперонимы "биологическая сущность").
        # Бонус только за ДВОЙНОЕ совпадение с доминирующими гиперонимами, чтобы
        # бытовые синсеты ("помещение для животных") не получали его по одиночному
        # совпадению со словом перечисления ("животное").
        if marks and len(_synset_hypernyms(s, _lemmatize) & marks) >= 2:
            n += 1
        rows.append(n)
    return rows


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

    # сильный сигнал: контекст по ИМЕННЫМ словам (без шумного описания)
    crows = list(zip(_context_scores(synsets, context), synsets))
    crows.sort(key=lambda r: r[0], reverse=True)
    if len(crows) > 1 and crows[0][0] >= 2 and crows[0][0] > crows[1][0]:
        return crows[0][1]

    # слабый сигнал: Wiktionary-толкование (с бонусом за контекст при равенстве)
    if use_wikt:
        wset = _wikt_desc_words(lemma)
        best = None
        best_score = -1
        for s in synsets:
            # Для Wiktionary берём НЕотфильтрованный bag (вкл. описание и
            # служебные): толкование согласуется с описанием синсета
            # («вера» -> «убеждённость»), а незначимые совпадения по «в»/«быть»
            # тут — рабочий различитель, их не выкидываем.
            bag = _synset_bag_raw(s, _lemmatize)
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
    out = {"description": description, "synonyms": synonyms,
           "hypernym": hypernym}
    # ЯЗЫКОВАЯ ПОМЕТКА ВОСПРИЯТИЯ: RuWordNet сам называет такие действия
    # «ВИДЕТЬ, ВОСПРИНИМАТЬ ЗРЕНИЕМ», «СЛЫШАТЬ, ВОСПРИНИМАТЬ НА СЛУХ» —
    # слово «воспринимать» в заголовке/смыслах синсета. Из неё —
    # semantic="perception" (его читает ящик знания как наблюдателя).
    text_head = " ".join([syn.get("title", "")] + list(syn["senses"])).lower()
    if "восприним" in text_head:
        out["semantic"] = "perception"
    return out


# ── Строгий выбор РОДИТЕЛЯ (фаза 5 задания 2) ────────────────────────
# Родитель — не просто первый гипероним первого синсета. Сначала выбираем
# значение с учётом формы заголовка, затем проверяем, что уточняющий
# родительный падеж подтверждён контекстом ПРЕДЛОЖЕНИЯ, где встретилось слово
# (а не всего документа: в большом тексте «процессор» из другого абзаца не
# должен делать «ядро» микросхемой).

_SERVICE_POS = {"PREP", "CONJ", "PRCL", "INTJ", "NPRO", "NUMR"}
_VERB_POS = {"INFN", "VERB", "GRND", "PRTF", "PRTS"}


def _ensure_morph():
    global _MORPH
    if _MORPH is None:
        try:
            import pymorphy3
            _MORPH = pymorphy3.MorphAnalyzer()
        except Exception:
            _MORPH = False
    return _MORPH or None


def _phrase_tokens(text: str):
    """(поверхность, POS, нормальная форма, тег) для слов фразы."""
    m = _ensure_morph()
    out = []
    for w in re.findall(r"[а-яёА-ЯЁ-]+", (text or "").lower()):
        if not m:
            out.append((w, "", w, None))
            continue
        try:
            p = m.parse(w)[0]
            out.append((w, p.tag.POS or "", p.normal_form.lower(), p.tag))
        except Exception:
            out.append((w, "", w, None))
    return out


def _title_exact(title: str, lemma: str) -> bool:
    return (title or "").strip().lower() == (lemma or "").strip().lower()


def _title_oblique(title: str, lemma: str) -> bool:
    """Заголовок начинается с КОСВЕННОЙ формы слова, а не с леммы.

    «ГОЛОВЫ (КОЛИЧЕСТВО)» при лемме «голова» — это другая словарная форма;
    предпочитаем синсет, где слово стоит в своей форме («ГОЛОВА ...»).
    """
    toks = _phrase_tokens(title)
    if not toks:
        return False
    surface, _pos, normal, _tag = toks[0]
    return (surface != (lemma or "").strip().lower()
            and normal == (lemma or "").strip().lower())


def _genitive_modifier(title: str, lemma: str):
    """Лемма зависимого сущ. в род. падеже для заголовка «ЛЕММА + сущ.род.»

    Скобочные пояснения («ДОМ (СВОЕ ЖИЛЬЕ)») не считаются: это глосса, а не
    уточнение значения. Возвращает "" если модели нет.
    """
    outside = re.sub(r"\([^)]*\)", "", title or "")
    content = [t for t in _phrase_tokens(outside) if t[1] not in _SERVICE_POS]
    if len(content) < 2:
        return ""
    _w0, pos0, nf0, _t0 = content[0]
    _w1, pos1, nf1, tag1 = content[1]
    if (nf0 == (lemma or "").strip().lower() and pos0 == "NOUN"
            and pos1 == "NOUN" and tag1 is not None
            and "gent" in tag1):
        return nf1
    return ""


def pick_parent(lemma: str, context: Optional[set] = None,
                sentence_context: Optional[set] = None):
    """Строгий родитель для карточки.

    Возвращает (parent, confidence, reason). parent == "" — родителя нет:
      * нет синсетов;
      * выбранный смысл — уточнённый родительным падежом, а уточнение не
        встречается в контексте предложения (``genitive_not_supported``);
      * у синсета нет гиперонима.
    confidence — грубая уверенность 0..1 для отчёта (не порог).
    """
    synsets = _synsets_of(lemma)
    if not synsets:
        return "", 0.0, "no_synsets"
    ctx = context or set()
    scores = _context_scores(synsets, ctx)

    best_i, best = -1, -10 ** 9
    for i, s in enumerate(synsets):
        sc = float(scores[i])
        title = s["title"]
        if _title_exact(title, lemma):
            sc += 3.0            # словарная форма — сильная примета
        if _title_oblique(title, lemma):
            sc -= 2.0            # «головы» вместо «голова»
        if sc > best:
            best, best_i = sc, i
    title = synsets[best_i]["title"]

    second = max([scores[i] for i in range(len(scores)) if i != best_i] or [0])
    conf = 0.45 + 0.08 * min(max(scores[best_i], 0), 5)
    conf += 0.12 * min(max(scores[best_i] - second, 0), 3)
    if _title_exact(title, lemma):
        conf += 0.15
    if _title_oblique(title, lemma):
        conf -= 0.15

    modifier = _genitive_modifier(title, lemma)
    # Уточнение родительным падежом проверяем только при НЕОДНОЗНАЧНОМ слове:
    # если синсет один, выбора смысла нет и уточнять нечего. Разрешаем, если
    # смысл ЯВНО поддержан всем документом (уточнение есть в контексте и это
    # строгий максимум): «клетка организма» в биологическом тексте.
    if (modifier and len(synsets) > 1 and sentence_context is not None
            and modifier not in sentence_context):
        second = max([scores[i] for i in range(len(scores))
                      if i != best_i] or [0])
        strong_document = (scores[best_i] >= 2
                           and scores[best_i] > second
                           and modifier in ctx)
        if not strong_document:
            return "", round(min(conf, 0.30), 2), "genitive_not_supported"

    self_names = {n.strip().lower() for n in synsets[best_i]["senses"]}
    parent = ""
    for h in synsets[best_i]["hypernyms"]:
        h = h.strip().lower()
        if h and h not in self_names:
            parent = h
            break
    why = "ok" if parent else "no_hypernym"
    return parent, round(max(0.05, min(0.99, conf)), 2), why


def _parent_variants(value: str) -> set:
    """Варианты имени родителя: целиком, части по запятой, без скобок."""
    out = set()
    whole = (value or "").strip().lower()
    if not whole:
        return out
    out.add(whole)
    out.add(re.sub(r"\s*\(.*?\)", "", whole).strip())
    for part in whole.split(","):
        part = part.strip()
        if not part:
            continue
        out.add(part)
        out.add(re.sub(r"\s*\(.*?\)", "", part).strip())
    return {x for x in out if x}


def rwn_has_hypernym(child: str, parent: str, depth: int = 3) -> bool:
    """Есть ли в RuWordNet путь child -> ... -> parent не длиннее depth."""
    want = _parent_variants(parent)
    if not want:
        return False
    seen = set()
    frontier = [(child or "").strip().lower()]
    for _ in range(max(1, int(depth))):
        nxt = []
        for lemma in frontier:
            if not lemma or lemma in seen:
                continue
            seen.add(lemma)
            for s in _synsets_of(lemma):
                for h in s["hypernyms"]:
                    variants = _parent_variants(h)
                    if variants & want:
                        return True
                    for v in variants:
                        if v not in seen:
                            nxt.append(v)
        frontier = nxt
    return False


def _root_stem(word: str) -> str:
    """Грубый корень глагола: снять известную приставку, взять 4 буквы."""
    from lang.ru.hearst_patterns import ROOT_PREFIXES
    w = (word or "").strip().lower()
    for prefix in sorted(ROOT_PREFIXES, key=len, reverse=True):
        if w.startswith(prefix) and len(w) - len(prefix) >= 3:
            w = w[len(prefix):]
            break
    return w[:4]


def _root_match(a: str, b: str) -> bool:
    return _root_stem(a) == _root_stem(b)


def lemma_pos(lemma: str) -> str:
    """Часть речи слова (для выбора родового слова словарного толкования)."""
    m = _ensure_morph()
    if not m:
        return ""
    try:
        return m.parse((lemma or "").strip().lower())[0].tag.POS or ""
    except Exception:
        return ""


def wiktionary_genus(lemma: str, mode: str = "root") -> str:
    """Родовое слово первого толкования Викисловаря.

    Существительное -> первое существительное толкования.
    Глагол -> инфинитив; режим ``root`` (точность) требует общего корня с
    исходным глаголом, режим ``all`` (охват) берёт любой инфинитив.
    Без сети/толкования -> "".
    """
    desc = wiktionary_description(lemma)
    if not desc:
        return ""
    m = _ensure_morph()
    if not m:
        return ""
    src = (lemma or "").strip().lower()
    pos = lemma_pos(src)
    for w in re.findall(r"[а-яёА-ЯЁ-]+", desc.lower()):
        try:
            p = m.parse(w)[0]
        except Exception:
            continue
        nf = p.normal_form.lower()
        if nf == src:
            continue
        if pos == "NOUN":
            if p.tag.POS == "NOUN":
                return nf
        elif p.tag.POS == "INFN":
            if mode == "all" or _root_match(src, nf):
                return nf
    return ""


def wiktionary_chain(lemma: str, max_depth: int = 4,
                     mode: str = "root"):
    """Цепочка родовых слов по толкованиям Викисловаря (до max_depth)."""
    chain = []
    cur = (lemma or "").strip().lower()
    for _ in range(max(1, int(max_depth))):
        genus = wiktionary_genus(cur, mode=mode)
        if not genus or genus == cur or genus in chain:
            break
        chain.append(genus)
        cur = genus
    return chain


def perception_mark(lemma: str) -> str:
    """Языковая помета восприятия по ВСЕМ синсетам слова.

    RuWordNet называет такие действия «ВИДЕТЬ, ВОСПРИНИМАТЬ ЗРЕНИЕМ»,
    «СЛЫШАТЬ, ВОСПРИНИМАТЬ НА СЛУХ» — слово «воспринимать» в заголовке
    или смыслах синсета. Есть хотя бы у одного синсета — слово может
    быть наблюдателем (ящик знания читает semantic="perception").
    """
    for syn in _synsets_of(lemma):
        head = " ".join([syn.get("title", "")] + list(syn.get("senses") or []))
        if "восприним" in head.lower():
            return "perception"
    return ""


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
_WIKT_NET_DOWN = False   # сетевая «рубильник»: при недоступности не дёргать сеть
_last_wikt = 0.0

# ── Офлайн-режим (AMANDA_OFFLINE=1) ──
# Без сети, без пауз, без кеша на диск. Для тестов и CI.
_OFFLINE = os.environ.get("AMANDA_OFFLINE", "").strip() in ("1", "true", "yes")


def _is_offline() -> bool:
    """Проверить офлайн-режим (можно переключить в рантайме)."""
    return _OFFLINE


def _http_get(url: str, timeout: int = 25) -> str:
    """HTTP GET с паузой между запросами. В офлайн-режиме сразу бросает OSError."""
    if _is_offline():
        raise OSError("AMANDA_OFFLINE: сеть отключена")
    import time
    global _last_wikt
    now = time.monotonic()
    if _last_wikt and (now - _last_wikt) < _WIKT_PAUSE:
        time.sleep(_WIKT_PAUSE - (now - _last_wikt))
    _last_wikt = time.monotonic()
    req = urllib.request.Request(url, headers=_UA)
    # timeout ниже: при заблокированной сети быстро падать, а не висеть
    with urllib.request.urlopen(req, timeout=min(timeout, 8)) as r:
        return r.read().decode("utf-8", "replace")


def _wiktionary_wikitext(lemma: str) -> str:
    """Сырой wikitext статьи (с кешем, паузой и 1 повтором при пустом ответе).
    Пустой ответ при живом интернете — почти всегда 429/временный сбой:
    пробуем ещё раз после паузы.

    Кеш ДВУХ уровней: память (_WIKT_CACHE) + диск (путь из data/paths.json).
    чтобы массовое обучение научных текстов не дёргало сеть заново после
    перезапуска процесса (первые прогоны медленные; повторные — без сети).

    В офлайн-режиме (AMANDA_OFFLINE=1) сразу возвращает пустую строку.
    """
    if _is_offline():
        return ""
    _disk_load()
    if lemma in _WIKT_CACHE:
        return _WIKT_CACHE[lemma]
    global _WIKT_NET_DOWN
    if _WIKT_NET_DOWN:
        return ""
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
            # сеть недоступна/заблокирована — не висим и не долбим дальше
            _WIKT_NET_DOWN = True
            wt = ""
            break
        if wt:
            break
        import time
        time.sleep(_WIKT_PAUSE)
    # НЕ кешируем пустой ответ при сетевом сбое — это зависимость от состояния сети
    if wt:
        _WIKT_CACHE[lemma] = wt
        _disk_save()
    return wt


_WIKT_DISK_LOADED = False


def _wikt_disk_path() -> str:
    """Путь кэша Викисловаря — из data/paths.json/env (аудит 19.12.2026,
    R4: жёсткие пути — в конфиг), а не литералом в коде."""
    try:
        from engine import paths
        return paths.get("wikt_cache", default="<tmp>/amanda_wikt_cache.json")
    except Exception:
        import tempfile, os
        return os.path.join(tempfile.gettempdir(), "amanda_wikt_cache.json")


def _disk_load():
    global _WIKT_DISK_LOADED
    if _WIKT_DISK_LOADED:
        return
    _WIKT_DISK_LOADED = True
    import json
    try:
        with open(_wikt_disk_path(), encoding="utf-8") as f:
            _WIKT_CACHE.update(json.load(f))
    except Exception:
        pass


def _disk_save():
    import json, tempfile, os
    try:
        disk = _wikt_disk_path()
        tmp = disk + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_WIKT_CACHE, f, ensure_ascii=False)
        os.replace(tmp, disk)
    except Exception:
        pass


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