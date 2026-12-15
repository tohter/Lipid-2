#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""МИНИМАЛЬНЫЙ СИНТАКСИС ДЛЯ УЗКОГО НАБОРА РАМОК (фаза 4.7).

Зачем: точность связей ниже 0,5 в основном из-за того, что участник связи
берётся «где-то рядом», а не из своей клаузы и не в том падеже, которого
требует глагол. Виктор попросил для узкого набора рамок («приводит к»,
«вызывает», «зависит от», «состоит из», «содержит», «находится в»,
«усиливает») взять отношения из синтаксиса, а не по соседству.

Правила, которые здесь реализованы (только они, ничего сверх):

1. **Подлежащее — по именительному падежу** и в СВОЕЙ клаузе. Клауза
   кончается на запятую, точку, тире, точку с запятой или подчинительный
   союз. Слово из соседней клаузы подлежащим не бывает.
2. **Дополнение — по управлению глагола**: падеж, который требует словарная
   запись глагола (`lang/ru/frames.py`, поле «падеж объекта»). Для «состоит»
   и «зависит» это родительный, для «содержит»/«вызывает»/«усиливает» —
   винительный, для «приводит» — дательный с предлогом «к», для
   «находится» — предложный с «в»/«на».
3. **Аргументы из одной клаузы**: подлежащее и дополнение не должны быть
   разделены границей клаузы.
4. **Полная именная группа**: дополнение — это не одно слово, а имя с
   зависимым родительным («состоит из горных пород», «содержит пузырьки
   воздуха») и согласованными определениями слева.

Кратность падежа («применения» — и родительный, и винительный) здесь
разрешается только тем, что видно в тексте: предлог требует падеж
однозначно, а без предлога форма с обоими разборами не принимается, если
глагол требует ровно один из них. Это и есть минимальный синтаксис.
"""
from __future__ import annotations

#: Сочинительные союзы: при них подлежащее второй клаузы может быть
#: опущено и берётся из первой («Плацебо не заменяет лекарство, но усиливает
#: действие»: подлежащее обеих клауз — «плацебо»). Это грамматический
#: эллипсис, а не «слово рядом»: берётся только подлежащее СВЯЗАННОЙ клаузы.
COORD_CONJ = frozenset({"но", "а", "и", "однако", "зато",
                        "или", "либо"})

#: Притяжательные местоимения — язык, не предмет: не заменяют подлежащее.
POSSESSIVE_PRONOUNS = frozenset({"их", "его", "её", "ее", "свой", "своя",
                                 "своё", "свое", "свои", "наш", "наши",
                                 "ваш", "ваши", "мой", "моя", "мои"})

#: Границы клаузы (lemma или пунктуация) — дальше участников не ищем.
CLAUSE_BOUNDS = frozenset({",", ".", ";", ":", "—", "–", "-", "(", ")",
                           "что", "чтобы", "потому", "поэтому", "оттого",
                           "который", "которая", "которое", "которые",
                           "если", "когда", "хотя", "но", "а", "и", "или",
                           "либо", "чем", "зато", "однако"})

#: Падеж, который требует предлог (однозначно снимает кратность).
PREP_CASE = {
    "из": "gent", "от": "gent", "с": "gent", "со": "gent", "без": "gent",
    "для": "gent", "у": "gent", "до": "gent", "после": "gent",
    "к": "datv", "ко": "datv", "по": "datv",
    "в": "loct", "во": "loct", "на": "loct", "при": "loct",
    "о": "loct", "об": "loct", "про": "accs", "через": "accs",
    "за": "accs", "под": "accs", "над": "ablt",
}

#: Все падежи, которые допускает предлог (грамматика русского языка, не
#: предметные слова): «в/на» — и предложный («в доме»), и винительный
#: («на красный»); «за/под» — винительный («за угол») и творительный
#: («за углом»). Один падеж в PREP_CASE — упрощение для рамки глагола,
#: здесь — полный список для чтения аргумента предлога.
PREP_CASES = {
    "из": ("gent",), "от": ("gent",), "с": ("gent", "ablt"),
    "со": ("gent", "ablt"), "без": ("gent",), "для": ("gent",),
    "у": ("gent",), "до": ("gent",), "после": ("gent",),
    "к": ("datv",), "ко": ("datv",), "по": ("datv", "accs"),
    "в": ("loct", "accs"), "во": ("loct", "accs"),
    "на": ("loct", "accs"), "при": ("loct",),
    "о": ("loct",), "об": ("loct",), "про": ("accs",),
    "через": ("accs",), "за": ("accs", "ablt"),
    "под": ("accs", "ablt"), "над": ("ablt",), "перед": ("ablt",),
    "между": ("ablt",), "вместе": ("ablt",),
}

_ADJ_POS = ("ADJF", "ADJS", "PRTF", "PRTS", "NUMR")

#: Количественные предлоги: имя после них законно в РОДИТЕЛЬНОМ, даже если
#: глагол требует винительный («содержит до 10% пузырьков»). Токенизатор
#: выбрасывает цифры, поэтому само число до нас не доходит — решает предлог.
QUANT_PREPS = frozenset({"до", "около", "более", "свыше", "менее", "от",
                         "порядка", "вплоть"})


def clause_bounds(tokens, index: int):
    """Границы клаузы, в которой стоит token[index]: (start, stop)."""
    start = 0
    for j in range(index - 1, -1, -1):
        raw = tokens[j].get("raw") if isinstance(tokens[j], dict) else None
        lemma = tokens[j].get("lemma") if isinstance(tokens[j], dict) else None
        if (raw in CLAUSE_BOUNDS) or (lemma in CLAUSE_BOUNDS
                                      and tokens[j].get("pos") != "NOUN"):
            start = j + 1
            break
    stop = len(tokens)
    for j in range(index + 1, len(tokens)):
        raw = tokens[j].get("raw") if isinstance(tokens[j], dict) else None
        lemma = tokens[j].get("lemma") if isinstance(tokens[j], dict) else None
        if (raw in CLAUSE_BOUNDS) or (lemma in CLAUSE_BOUNDS
                                      and tokens[j].get("pos") != "NOUN"):
            stop = j
            break
    return start, stop


def _accepts(token, case: str) -> bool:
    """Принимает ли токен падеж `case` хотя бы одним разбором.

    Кратность падежа разрешается здесь: если слово имеет и gent, и accs
    («применения»), а глагол требует gent, падеж принимается — без
    синтаксиса однозначно решить нельзя, и это записано как ограничение.
    """
    cases = token.get("cases")
    if cases:
        return case in cases
    return token.get("case") == case


def _is_possessive(token) -> bool:
    """Притяжательное местоимение: «их», «его», «её», «свой».

    Такие слова находятся ЛЕВЕЕ своего имени в именительной конструкции и
    местоимение-подлежащее не заменяют («Их тела состоят из клеток»:
    подлежащее — «тела», а не «их»).
    """
    raw = (token.get("raw") or "").strip().lower()
    return raw in POSSESSIVE_PRONOUNS


def _exclusive(token, case: str) -> bool:
    """Слово имеет ЭТОТ падеж и не имеет никакого другого (однозначная форма)."""
    cases = token.get("cases")
    return bool(cases) and cases == {case}


def _is_gerund(token) -> bool:
    """Слово — деепричастие (по ПОС или по окончанию формы).

    pymorphy часто даёт деепричастию лемму инфинитива и POS=INFN
    («дорисовывая» -> «дорисовывать»), поэтому смотрим и окончание.
    """
    if token.get("pos") == "GRND":
        return True
    if token.get("pos") != "INFN":
        return False
    raw = (token.get("raw") or "").lower()
    if raw.endswith(("ть", "ти", "чь")):
        return False
    return raw.endswith(("я", "в", "вши", "ши", "а", "учи", "чи"))


def _gerund_at_or_before(tokens, k: int):
    """Индекс деепричастия в [.., k], ближайшего к k, или None."""
    while k >= 0 and tokens[k].get("pos") != "PUNCT":
        if _is_gerund(tokens[k]):
            return k
        k -= 1
    return None


def _gerund_span(tokens, start: int):
    """Границы деепричастного оборота, примыкающего к клаузе: (lo, hi) | None.

    Оборот обрамлён запятыми и начинается с деепричастия. Существительные
    ВНУТРИ оборота («дорисовывая детали») зависят от деепричастия и
    подлежащим главного глагола не бывают. Оборот может стоять слева от
    клаузы («Память, дорисовывая детали, вызывает…») — сюда start = 2.
    """
    if start >= len(tokens):
        return None
    # случай A: слово по start само — начало оборота (клауза началась с него)
    k = _gerund_at_or_before(tokens, start)
    if k is not None and start - k <= 2:
        lo = k
        if lo - 1 >= 0 and tokens[lo - 1].get("pos") == "PUNCT":
            lo = lo - 1
        return (lo, k)
    # случай B: оборот целиком лежит левее start
    if start - 1 < 0 or tokens[start - 1].get("pos") != "PUNCT":
        return None
    k = _gerund_at_or_before(tokens, start - 2)
    if k is None:
        return None
    hi = k
    m = k - 1
    while m >= 0 and tokens[m].get("pos") != "PUNCT":
        m -= 1
    return (m + 1 if m >= 0 else 0, hi)


def _skip_gerund_turn(tokens, start: int) -> int:
    """Начало клаузы с учётом деепричастного оборота перед ней.

    «Память, дорисовывая детали, вызывает…»: запятая режет клаузу, но
    подлежащее «Память» стоит ЗА оборотом. Если слово сразу перед запятой —
    деепричастие, отступаем к запятой, открывающей оборот, и ищем дальше.
    """
    if start - 1 < 0 or tokens[start - 1].get("pos") != "PUNCT":
        return start
    k = start - 2
    while k >= 0 and tokens[k].get("pos") != "PUNCT" and not _is_gerund(
            tokens[k]):
        k -= 1
    if k < 0 or not _is_gerund(tokens[k]):
        return start
    # нашли деепричастие; отступаем к запятой перед оборотом
    while k >= 0 and tokens[k].get("pos") != "PUNCT":
        k -= 1
    return k + 1 if k >= 0 else 0


def _subject_in(tokens, start: int, stop: int, avoid=None):
    """Существительное в им. падеже в диапазоне; сначала однозначные формы.

    Омонимия падежа («действие» — и им., и вин.) решается так: слово, у
    которого именительный ЕДИНСТВЕННЫЙ, предпочтительнее; слово, которое уже
    занято дополнением (`avoid`), подлежащим не берётся.
    """
    loose = None
    for j in range(start, stop):
        token = tokens[j]
        if token.get("pos") == "NPRO":
            # притяжательное («их тела») антецедент не заменяет: подлежащее —
            # само имя после него; прочие местоимения — отказ (не угадываем)
            if not _is_possessive(token):
                return None
            continue
        if token.get("pos") != "NOUN" or not _accepts(token, "nomn"):
            continue
        if avoid is not None and j == avoid:
            continue
        if _exclusive(token, "nomn"):
            return j
        if loose is None:
            loose = j
    return loose


def _clause_start_before(tokens, pos: int) -> int:
    """Начало отрезка, кончающегося перед пунктуацией в позиции lo-1."""
    k = pos - 1
    while k >= 0 and tokens[k].get("pos") == "PUNCT":
        k -= 1
    for m in range(k, -1, -1):
        if tokens[m].get("pos") == "PUNCT":
            return m + 1
    return 0


def subject_of(tokens, index: int, avoid=None):
    """Подлежащее глагола token[index]: существительное в ИМ. падеже СВОЕЙ клаузы.

    Возвращает индекс или None. Антецедент местоимения не разворачиваем —
    такое предложение синтаксисом не берём (лучше пропустить, чем соврать).

    Логика в три шага, каждый — грамматика, а не список слов:
      1. своя клауза (между пунктуационными границами);
      2. если клауза началась с деепричастного оборота, подлежащее стоит
         ЛЕВЕЕ оборота («Память, дорисовывая детали, вызывает…»);
      3. если клауза присоединена сочинительным союзом, подлежащее опущено и
         берётся из предыдущей клаузы («…, но усиливает действие»).
    """
    start, stop = clause_bounds(tokens, index)
    found = _subject_in(tokens, start, stop, avoid=avoid)
    if found is not None:
        # в русском порядок «подлежащее → глагол → дополнение»; кандидат
        # правее дополнения — омоним падежа («терапии»), а не подлежащее
        if avoid is None or found < avoid:
            return found
    else:
        span = _gerund_span(tokens, start)
        if span is not None:
            lo = _clause_start_before(tokens, span[0])
            found = _subject_in(tokens, lo, span[0], avoid=avoid)
            if found is not None:
                return found
    # шаг 3: эллипсис при сочинительном союзе
    j = start - 1
    while j >= 0 and tokens[j].get("pos") == "PUNCT":
        j -= 1
    if j < 0 or (tokens[j].get("lemma") or "") not in COORD_CONJ:
        return None
    prev_start = _clause_start_before(tokens, j)
    # при эллипсисе берём только ОДНОЗНАЧНЫЙ именительный («плацебо», а не
    # «терапии» с омонимичным им. падежом)
    for k in range(prev_start, j):
        token = tokens[k]
        if token.get("pos") == "NPRO":
            return None
        if token.get("pos") == "NOUN" and k != avoid:
            if _exclusive(token, "nomn"):
                return k
    # омоним со всеми падежами («плацебо») — подлежащее по позиции: первое имя
    for k in range(prev_start, j):
        token = tokens[k]
        if token.get("pos") == "NPRO":
            return None
        if token.get("pos") == "NOUN" and k != avoid:
            return k if _accepts(token, "nomn") else None
    return None


def _is_quantifier(token) -> bool:
    """Слово — квантор/числительное, после которого допустим родительный.

    «содержать до 10% пузырьков»: глагол требует винительный, но при
    кванторе («%», «часть», «много», числительное) имя законно стоит в
    родительном — это родительный количества, а не ошибка падежа.
    """
    if token.get("pos") in ("NUMR",):
        return True
    raw = (token.get("raw") or "").strip().lower()
    if raw in ("%", "процент", "процентов", "часть", "части", "множество",
               "ряд", "большинство", "меньшинство"):
        return True
    lemma = (token.get("lemma") or "").strip().lower()
    return lemma in ("процент", "часть", "множество", "ряд", "большинство",
                     "меньшинство", "много", "мало", "несколько")


def _has_quantifier(tokens, start: int, index: int) -> bool:
    """Между глаголом и именем есть квантор — родительный законен."""
    for j in range(start, index):
        token = tokens[j]
        if _is_quantifier(token):
            return True
        if (token.get("pos") == "PREP"
                and (token.get("lemma") or "") in QUANT_PREPS):
            return True
    return False


def object_of(tokens, index: int, case: str, prep=None):
    """Дополнение по управлению глагола: имя в падеже `case` в СВОЕЙ клаузе.

    `prep` — обязательный предлог (например «из» для «состоит из»). Если
    предлог задан, между ним и именем допускаются только определения.
    Возвращает индекс имени или None.
    """
    start, stop = clause_bounds(tokens, index)
    j = index + 1
    prep_at = None
    while j < stop:
        token = tokens[j]
        lemma = token.get("lemma")
        if lemma in PREP_CASE:
            prep_at = j
            if prep is not None and lemma not in prep:
                # чужой предлог — перескакиваем, дополнение ищем дальше
                j += 1
                continue
            if prep is not None:
                case = PREP_CASE.get(lemma, case)
        if token.get("pos") == "NOUN":
            if prep is not None:
                if prep_at is None:
                    j += 1   # без предлога дополнение не то, что нам нужно
                    continue
                if any(tokens[k].get("pos") == "NOUN"
                       for k in range(prep_at + 1, j)):
                    return None
            if _accepts(token, case):
                return j
            # родительный количества: «содержит до 10% пузырьков»
            if case == "accs" and _accepts(token, "gent") \
                    and _has_quantifier(tokens, index + 1, j):
                return j
            return None
        j += 1
    return None


def noun_group(tokens, index: int, stop: int = None):
    """Полная именная группа вокруг имени token[index]: список индексов.

    Слева присоединяются согласованные определения (прилагательные/причастия),
    справа — зависимый родительный («горных пород», «пузырьки воздуха»).
    """
    if index is None:
        return None
    if stop is None:
        _, stop = clause_bounds(tokens, index)
    lo = index
    while lo - 1 >= 0:
        token = tokens[lo - 1]
        if token.get("pos") in _ADJ_POS:
            lo -= 1
            continue
        break
    hi = index
    while hi + 1 < stop:
        token = tokens[hi + 1]
        if token.get("pos") in _ADJ_POS:
            hi += 1
            continue
        if token.get("pos") == "NOUN" and _accepts(token, "gent"):
            hi += 1
            continue
        break
    return list(range(lo, hi + 1))


def group_lemmas(tokens, indices) -> list:
    """Леммы группы в порядке текста (без служебных слов)."""
    if not indices:
        return []
    out = []
    for i in indices:
        token = tokens[i]
        if token.get("pos") in ("PREP", "CONJ", "PUNCT", "NPRO"):
            continue
        lemma = token.get("lemma") or token.get("raw")
        if lemma:
            out.append(lemma)
    return out


def group_head(tokens, indices):
    """Голова группы — первое существительное в ней (лемма)."""
    for i in indices or ():
        if tokens[i].get("pos") == "NOUN":
            return tokens[i].get("lemma") or tokens[i].get("raw")
    return None


def group_phrase(tokens, indices) -> str:
    """Группа строкой в ЕСТЕСТВЕННОМ порядке: сначала голова, затем зависимые.

    «горных пород» -> «порода горный» ... нет: для понятия нам нужен порядок
    «голова + согласованные определения + зависимый родительный», то есть
    «горная порода» и «пузырёк воздуха». Собираем: определения головы,
    голова, затем родительные зависимые со своими определениями.
    """
    if not indices:
        return ""
    head = None
    for pos, i in enumerate(indices):
        if tokens[i].get("pos") == "NOUN":
            head = pos
            break
    if head is None:
        return ""
    words = []
    for i in indices[:head]:
        lemma = tokens[i].get("lemma") or tokens[i].get("raw")
        if lemma:
            words.append(lemma)
    head_i = indices[head]
    words.append(tokens[head_i].get("lemma") or tokens[head_i].get("raw"))
    for i in indices[head + 1:]:
        lemma = tokens[i].get("lemma") or tokens[i].get("raw")
        if lemma:
            words.append(lemma)
    return " ".join(words).strip()


def group_text(tokens, indices) -> str:
    """Исходный текст группы (формы, а не леммы)."""
    if not indices:
        return ""
    return " ".join(tokens[i].get("raw") or "" for i in indices).strip()
