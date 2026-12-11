# -*- coding: utf-8 -*-
"""МОДУЛЬ ХЁРСТ ДЛЯ РУССКОГО ТЕКСТА: отношения «вид — класс».

Задача модуля — только ИЗВЛЕКАТЬ кандидатов. Он ничего не пишет в базу:
пары уходят в карантин (`candidate`) с происхождением, а правила повышения
живут в следующей фазе задания 2.

Конструкции (см. `hearst_patterns.py`):
  * «Y, такие как A, B и C», «такие, как», «такие Y, как»;
  * «A, B и другие/прочие/многие другие Y»;
  * «Y, включая / в том числе / в частности / особенно / например / вроде A»;
  * «A относится к Y», «A является Y», «A — это вид Y», «A и B — Y».

Разбор опирается на морфологию pymorphy3: лемма, часть речи, падеж, число,
одушевлённость, граммемы имён собственных. Поля токена совпадают с
`TextTeacher._tokens_with_morph`, но модуль самодостаточен: его можно
запускать из `tools/run_hearst.py` без Store и без учителя.

Защиты (общие правила, без подгонки под слова):
  * гипоним-местоимение отбрасывается;
  * отрицание внутри шаблона отменяет пару;
  * «такой, как все», «как и другие» — сравнение, а не перечисление;
  * «включая свет» — деепричастие: без именной группы слева пары нет;
  * после «особенно» прилагательное без существительного пары не даёт;
  * квантор не может быть родителем: берётся существительное после него
    («ряд заболеваний» -> «заболевание»);
  * слишком общий родитель («вещь», «штука», «ряд»…) отбрасывается;
  * имена собственные в роли гипонима считаются отдельным счётчиком и в
    пары не попадают.

Возвращаемый элемент:
    {"child": "орёл", "parent": "птица",
     "pattern": "Y, такие как A, B и C",
     "sentence": "...", "source": "hearst",
     "child_phrase": "орёл", "parent_phrase": "хищный птица"}
"""
import re
from typing import Callable, Dict, List, Optional

from . import hearst_patterns as P

_TOKEN_RE = re.compile(r"[а-яёА-ЯЁ]+(?:-[а-яёА-ЯЁ]+)?|[,.!?;:—–-]")
_WORD_START_RE = re.compile(r"[а-яёА-ЯЁ]")
_SENT_RE = re.compile(r"[^.!?]+[.!?]+|[^.!?]+$")

_MORPH = None


def _morph():
    """pymorphy3 поднимается лениво: импорт модуля не тянет морфологию."""
    global _MORPH
    if _MORPH is None:
        import pymorphy3
        _MORPH = pymorphy3.MorphAnalyzer()
    return _MORPH


def _choose_parse(parses, word: str):
    """Первый разбор, но строчное обычное слово важнее случайной фамилии.

    pymorphy3 для строчного «волков» первым отдаёт фамилию «Волков» (Surn),
    хотя в прозе это родительный падеж от «волк». Если слово написано со
    строчной и у него есть неименной разбор, берём его. Заглавное слово
    (имя собственное) оставляем именем.
    """
    first = parses[0]
    if word.islower() and any(g in first.tag for g in P.PROPER_GRAMS):
        for parse in parses:
            if not any(g in parse.tag for g in P.PROPER_GRAMS):
                return parse
    return first


def _tokens(sentence: str) -> List[Dict]:
    """Токены предложения с морфологией (поля как у `_tokens_with_morph`)."""
    out = []
    for index, word in enumerate(_TOKEN_RE.findall(sentence)):
        if not _WORD_START_RE.match(word):
            out.append({"raw": word, "lemma": word, "pos": "PUNCT",
                        "case": None, "anim": None, "proper": False})
            continue
        parse = _choose_parse(_morph().parse(word), word)
        tag = parse.tag
        # Заглавное слово не в начале фразы, которого нет в словаре, —
        # это имя/название (Зурека, Линдблада), а не предметное понятие.
        unknown_capital = (index > 0 and word[:1].isupper()
                           and not getattr(parse, "is_known", True))
        out.append({
            "raw": word,
            "lemma": parse.normal_form.lower(),
            "pos": str(tag.POS or ""),
            "case": tag.case,
            "anim": tag.animacy,
            "proper": (any(g in tag for g in P.PROPER_GRAMS)
                       or unknown_capital),
        })
    return out


# ── работа с именными группами ─────────────────────────────────────────

def _is_punct(tok) -> bool:
    return tok["pos"] == "PUNCT"


def _prev_sig(tokens, index: int) -> int:
    """Индекс предыдущего не-пунктуационного токена (или -1)."""
    index -= 1
    while index >= 0 and _is_punct(tokens[index]):
        index -= 1
    return index


def _parse_np(tokens, index: int):
    """Именная группа с позиции index: (голова, фраза, следующий индекс).

    Голова — последнее существительное; прилагательные сохраняются в фразе
    как модификатор («хищный птица»), но родителем считается существительное.
    """
    index = _skip_punct(tokens, index)
    if index >= len(tokens):
        return None
    start = index
    while index < len(tokens) and tokens[index]["pos"] in P.ADJ_POS:
        index += 1
    if index >= len(tokens) or tokens[index]["pos"] not in P.NOUN_POS:
        return None
    index += 1
    return tokens[index - 1], tokens[start:index], index


def _skip_punct(tokens, index: int) -> int:
    while index < len(tokens) and _is_punct(tokens[index]):
        index += 1
    return index


def _np_before(tokens, index: int):
    """Именная группа непосредственно перед index: (голова, фраза, начало)."""
    index = _prev_sig(tokens, index)
    if index < 0 or tokens[index]["pos"] not in P.NOUN_POS:
        return None
    end = index
    index -= 1
    while index >= 0 and tokens[index]["pos"] in P.ADJ_POS:
        index -= 1
    start = index + 1
    return tokens[end], tokens[start:end + 1], start


def _collect_after(tokens, index: int) -> List:
    """Список именных групп после маркера (через запятую и «и»).

    Между элементами обязан быть разделитель: «лизина гистона» — это не
    два примера, а цепочка родительных падежей.
    """
    out = []
    index = _skip_punct(tokens, index)
    while index < len(tokens):
        item = _parse_np(tokens, index)
        if not item:
            break
        head, phrase, index = item
        out.append((head, phrase))
        separator = False
        while index < len(tokens) and tokens[index]["raw"] in P.COMMA_LIKE:
            separator = True
            index += 1
        if index < len(tokens) and tokens[index]["raw"].lower() == P.AND:
            separator = True
            index = _skip_punct(tokens, index + 1)
        if not separator:
            break
    return out


def _collect_before(tokens, index: int) -> List:
    """Список именных групп перед маркером (через запятую и «и»)."""
    out = []
    index = _prev_sig(tokens, index)
    while index >= 0:
        if tokens[index]["pos"] not in P.NOUN_POS:
            break
        end = index
        index -= 1
        while index >= 0 and tokens[index]["pos"] in P.ADJ_POS:
            index -= 1
        phrase = tokens[index + 1:end + 1]
        out.append((tokens[end], phrase))
        comma = False
        while index >= 0 and _is_punct(tokens[index]):
            comma = True
            index -= 1
        if index >= 0 and tokens[index]["raw"].lower() == P.AND:
            index = _prev_sig(tokens, index)
            continue
        if comma and index >= 0 and tokens[index]["pos"] in P.MOD_POS:
            continue
        break
    return list(reversed(out))


def _negated(tokens, start: int, end: int) -> bool:
    return any(tok["lemma"] in P.NEGATIONS for tok in tokens[start:end])


def _is_pronoun(tok) -> bool:
    return tok["pos"] == "NPRO" or tok["lemma"] in P.PRONOUN_LEMMAS


def _nominative(tok) -> bool:
    """Существительное в именительном падеже (подлежащее связки)."""
    return tok["case"] == "nomn"


def _is_generic(tok) -> bool:
    return tok["lemma"] in P.GENERIC_PARENTS or tok["lemma"] in P.QUANTIFIER_LEMMAS


def _phrase_lemma(phrase) -> str:
    return " ".join(tok["lemma"] for tok in phrase)


def _emit(out, seen, child, parent, pattern: str, sentence: str, stats: Dict):
    """Добавить пару, если она проходит общие защиты."""
    child_head, child_phrase = child
    parent_head, parent_phrase = parent

    if child_head["proper"]:
        stats["proper_children"] = stats.get("proper_children", 0) + 1
        return
    if parent_head["proper"]:
        stats["proper_parents"] = stats.get("proper_parents", 0) + 1
        return
    if _is_pronoun(child_head):
        stats["pronoun_children"] = stats.get("pronoun_children", 0) + 1
        return
    if _is_pronoun(parent_head) or _is_generic(parent_head):
        stats["generic_parents"] = stats.get("generic_parents", 0) + 1
        return

    key = (child_head["lemma"], parent_head["lemma"], pattern)
    if child_head["lemma"] == parent_head["lemma"]:
        stats["self_pairs"] = stats.get("self_pairs", 0) + 1
        return
    if key in seen:
        return
    seen.add(key)
    stats["candidates"] = stats.get("candidates", 0) + 1
    stats["pattern:" + pattern] = stats.get("pattern:" + pattern, 0) + 1
    out.append({
        "child": child_head["lemma"],
        "parent": parent_head["lemma"],
        "pattern": pattern,
        "sentence": sentence,
        "source": "hearst",
        "child_phrase": _phrase_lemma(child_phrase),
        "parent_phrase": _phrase_lemma(parent_phrase),
    })


# ── шаблоны ────────────────────────────────────────────────────────────

def _takoy(tokens, sentence, out, seen, stats):
    """«Y, такие как A», «такие, как A», «такие Y, как A»."""
    for index, tok in enumerate(tokens):
        if tok["lemma"] != P.TAKOY_LEMMA:
            continue
        nxt = _skip_punct(tokens, index + 1)
        if nxt >= len(tokens):
            continue
        if tokens[nxt]["raw"].lower() == P.KAK:
            parent = _np_before(tokens, index)
            if not parent:
                continue
            head, phrase, start = parent
            if _negated(tokens, start, index):
                continue
            for child in _collect_after(tokens, nxt + 1):
                _emit(out, seen, child, (head, phrase), P.PATTERN_TAKOY,
                      sentence, stats)
            continue

        item = _parse_np(tokens, nxt)
        if not item:
            continue
        head, phrase, end = item
        after = _skip_punct(tokens, end)
        if after >= len(tokens) or tokens[after]["raw"].lower() != P.KAK:
            continue
        if index > 0 and tokens[index - 1]["lemma"] in P.NEGATIONS:
            continue
        if _negated(tokens, nxt, index):
            continue
        for child in _collect_after(tokens, after + 1):
            _emit(out, seen, child, (head, phrase), P.PATTERN_TAKOY_Y,
                  sentence, stats)


def _drugie(tokens, sentence, out, seen, stats):
    """«A, B и другие/прочие/многие другие Y»."""
    for index, tok in enumerate(tokens):
        if tok["lemma"] not in P.DRUGIE_LEMMAS:
            continue
        prev = _prev_sig(tokens, index)
        while prev >= 0 and (
                tokens[prev]["lemma"] in P.MANY_LEMMAS
                or tokens[prev]["raw"].lower() in P.MANY_SURFACES):
            prev = _prev_sig(tokens, prev)
        if prev < 0 or tokens[prev]["raw"].lower() != P.AND:
            continue
        before = _prev_sig(tokens, prev)
        if before >= 0 and tokens[before]["raw"].lower() == P.KAK:
            continue  # «как и другие» — сравнение
        parent = _parse_np(tokens, index + 1)
        if not parent:
            continue
        head, phrase, _ = parent
        children = _collect_before(tokens, prev)
        if not children:
            continue
        for child in children:
            _emit(out, seen, child, (head, phrase), P.PATTERN_DRUGIE,
                  sentence, stats)


def _prep(tokens, sentence, out, seen, stats):
    """«Y, включая / в том числе / в частности / особенно / например / вроде A»."""
    markers = []
    for index, tok in enumerate(tokens):
        low = tok["raw"].lower()
        if low in P.PREP_MARKERS:
            markers.append((index, index + 1, P.PREP_MARKERS[low]))
        elif low == "частности" and index > 0 \
                and tokens[index - 1]["raw"].lower() == P.V:
            markers.append((index - 1, index + 1, P.PATTERN_V_CHASTNOSTI))
        elif low == "числе" and index > 1 \
                and tokens[index - 1]["raw"].lower() == P.TOM \
                and tokens[index - 2]["raw"].lower() == P.V:
            markers.append((index - 2, index + 1, P.PATTERN_V_TOM_CHISLE))

    for start, end, pattern in markers:
        parent = _np_before(tokens, start)
        if not parent:
            continue
        head, phrase, parent_start = parent
        if _negated(tokens, parent_start, start):
            continue
        if end < len(tokens) and tokens[end]["raw"].lower() in ("бы", P.KAK):
            continue  # «вроде бы», «вроде как» — не шаблон
        for child in _collect_after(tokens, end):
            _emit(out, seen, child, (head, phrase), pattern, sentence, stats)


def _otnositsya(tokens, sentence, out, seen, stats):
    """«A относится к Y»."""
    for index, tok in enumerate(tokens):
        if tok["lemma"] != P.OTNOSITSYA or tok["pos"] not in ("VERB", "INFN"):
            continue
        child = _np_before(tokens, index)
        if not child:
            continue
        child_head, child_phrase, start = child
        if not _nominative(child_head) or _negated(tokens, start, index):
            continue
        nxt = index + 1
        while nxt < len(tokens) and tokens[nxt]["pos"] in ("PRCL", "ADV"):
            nxt += 1
        if nxt >= len(tokens) or tokens[nxt]["raw"].lower() != "к":
            continue
        parent = _parse_np(tokens, nxt + 1)
        if not parent:
            continue
        head, phrase, _ = parent
        _emit(out, seen, (child_head, child_phrase), (head, phrase),
              P.PATTERN_OTNOSITSYA, sentence, stats)


def _yavlyaetsya(tokens, sentence, out, seen, stats):
    """«A является Y» (в том числе «является видом Y»)."""
    for index, tok in enumerate(tokens):
        if tok["lemma"] != P.YAVLYATSYA:
            continue
        child = _np_before(tokens, index)
        if not child:
            continue
        child_head, child_phrase, start = child
        if not _nominative(child_head) or _negated(tokens, start, index):
            continue
        parent = _parse_np(tokens, index + 1)
        if not parent:
            continue
        head, phrase, end = parent
        if head["lemma"] in P.VID_LEMMAS:
            deeper = _parse_np(tokens, end)
            if deeper:
                head, phrase, _ = deeper
        if _negated(tokens, index + 1, end):
            continue
        _emit(out, seen, (child_head, child_phrase), (head, phrase),
              P.PATTERN_YAVLYATSYA, sentence, stats)


def _vid(tokens, sentence, out, seen, stats):
    """«A — это вид Y»."""
    for index, tok in enumerate(tokens):
        if tok["raw"] not in P.DASHES:
            continue
        nxt = _skip_punct(tokens, index + 1)
        if nxt >= len(tokens) or tokens[nxt]["lemma"] not in P.ETO_LEMMAS:
            continue
        vid = _skip_punct(tokens, nxt + 1)
        if vid >= len(tokens) or tokens[vid]["lemma"] not in P.VID_LEMMAS:
            continue
        child = _np_before(tokens, index)
        if not child:
            continue
        child_head, child_phrase, start = child
        if not _nominative(child_head) or _negated(tokens, start, index):
            continue
        parent = _parse_np(tokens, vid + 1)
        if not parent:
            continue
        head, phrase, _ = parent
        _emit(out, seen, (child_head, child_phrase), (head, phrase),
              P.PATTERN_VID, sentence, stats)


def _dash_list(tokens, sentence, out, seen, stats):
    """«A и B — Y» (перечисление перед тире)."""
    for index, tok in enumerate(tokens):
        if tok["raw"] not in P.DASHES:
            continue
        nxt = _skip_punct(tokens, index + 1)
        if nxt < len(tokens) and (
                tokens[nxt]["lemma"] in P.ETO_LEMMAS
                or tokens[nxt]["lemma"] in P.VID_LEMMAS
                or tokens[nxt]["lemma"] in P.NEGATIONS):
            continue
        children = _collect_before(tokens, index)
        children = [item for item in children if _nominative(item[0])]
        if len(children) < 2:
            continue
        parent = _parse_np(tokens, index + 1)
        if not parent:
            continue
        head, phrase, _ = parent
        for child in children:
            _emit(out, seen, child, (head, phrase), P.PATTERN_DASH_LIST,
                  sentence, stats)


# ── публичный вход ─────────────────────────────────────────────────────

def extract(text: str, stats: Optional[Dict] = None) -> List[Dict]:
    """Извлечь пары «вид — класс» из текста.

    stats (необязательный словарь) заполняется счётчиками: candidates,
    proper_children, pronoun_children, generic_parents и по шаблонам.
    В базу ничего не пишется — только возвращаются кандидаты.
    """
    stats = stats if stats is not None else {}
    out = []
    seen = set()
    for match in _SENT_RE.finditer(text or ""):
        sentence = match.group(0).strip()
        if not sentence:
            continue
        tokens = _tokens(sentence)
        _takoy(tokens, sentence, out, seen, stats)
        _drugie(tokens, sentence, out, seen, stats)
        _prep(tokens, sentence, out, seen, stats)
        _otnositsya(tokens, sentence, out, seen, stats)
        _yavlyaetsya(tokens, sentence, out, seen, stats)
        _vid(tokens, sentence, out, seen, stats)
        _dash_list(tokens, sentence, out, seen, stats)
    return out


__all__ = ["extract"]
