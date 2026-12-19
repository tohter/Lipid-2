# -*- coding: utf-8 -*-
"""СЕМАНТИЧЕСКИЕ КЛАССЫ МОДАЛЬНОСТИ — ЕДИНСТВЕННЫЙ ИСТОЧНИК ПРАВДЫ.

Аудит 19.12.2026 (задание «аудит и нормализация языковых понятий»).
До этого «может» жило в трёх независимых таблицах и означало три разных
вещи: степень уверенности ребра (frames.MODAL_MAY), способность делать
что-то (teacher_words._MODAL_CAN) и нереальность (label_words.
IRREALIS_LEMMAS). Одни и те же слова — разные роли, поэтому «кошка может
мяукать» и «кошка умеет мяукать» давали разную уверенность одному и тому
же знанию.

Здесь — РУССКАЯ ГРАММАТИКА И СЕМАНТИКА, а не предметные слова. Никакой
«химии», «физики» или сюжетов. Семь значений, которые нельзя смешивать:

  ABILITY          способность выполнить действие: «умеет», «способен»,
                   «в состоянии», «может» (в контексте навыка)
  EPISTEMIC        вероятность / предположение: «может быть», «возможно»,
                   «вероятно», «наверное», «похоже»
  PERMISSION       разрешение: «можно», «разрешено», «вправе», «позволено»
  OBLIGATION       обязанность / необходимость: «должен», «обязан», «надо»,
                   «нужно», «необходимо», «требуется»
  FREQUENCY        частота: «иногда», «порой», «редко», «изредка», «обычно»,
                   «как правило», «всегда», «никогда»
  TENDENCY         склонность / предпочтение / привычка: «склонен»,
                   «любит», «привык», «предпочитает»
  IRREALIS         условное / желаемое / ещё не совершённое: частица «бы»,
                   «хотеть», «пытаться», «собираться»

ПОЧЕМУ ОТДЕЛЬНЫМ СЛОЕМ. Модальность ребра в хранилище — два бита
(engine.relations: must/may/probably_not/not). Это честная мера
уверенности, и менять схему хранения нельзя. Но «сколько у меня
уверенности» и «о чём вообще речь» — два разных вопроса. Поэтому:

    detect_class(...) -> SemanticClass   # о ЧЁМ слово (этот модуль)
    modality_of(...)  -> "must"/"may"/... # НАСКОЛЬКО уверенно (ниже)

Жёсткие леммы — канонические: «может», «мог», «могла», «могут» приводятся
к инфинитиву морфологией, а не перечислением окончаний (см. lemmatize()).
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# ── 1. СЕМАНТИЧЕСКИЕ КЛАССЫ ─────────────────────────────────────────
ABILITY = "ability"
EPISTEMIC = "epistemic"
PERMISSION = "permission"
OBLIGATION = "obligation"
FREQUENCY = "frequency"
TENDENCY = "tendency"
IRREALIS = "irrealis"

CLASSES = (ABILITY, EPISTEMIC, PERMISSION, OBLIGATION, FREQUENCY, TENDENCY,
           IRREALIS)

# ── 2. ЛЕММЫ ПО КЛАССАМ ─────────────────────────────────────────────
#: Однозначные одиночные слова: их лемма и есть значение.
#: «может/мочь» сюда НЕ входит: у него только контекст решает,
#: способность это или возможность (см. §4 «неоднозначность»).
ABILITY_WORDS = frozenset({
    "уметь", "умеет", "умеют", "умел", "умела", "умели",
    "способный", "способен", "способна", "способно", "способны",
    "справляться", "справиться",
})

EPISTEMIC_WORDS = frozenset({
    "возможно", "вероятно", "наверное", "наверно", "похоже",
    "вероятный", "допустимо",
})

PERMISSION_WORDS = frozenset({
    "можно", "нельзя", "разрешено", "разрешается", "позволено",
    "вправе", "позволять", "разрешать",
})

OBLIGATION_WORDS = frozenset({
    "должен", "должна", "должно", "должны", "должны",
    "обязан", "обязана", "обязано", "обязаны",
    "надо", "нужно", "нужен", "нужна", "нужно", "нужны",
    "необходимо", "необходим", "необходима", "необходимы",
    "требуется", "требуются", "требовалось", "требовались",
})

FREQUENCY_WORDS = frozenset({
    "иногда", "порой", "редко", "изредка", "обычно", "частенько",
    "всегда", "никогда", "часто", "нередко", "подчас",
    # «бывает/случается» — тоже про частоту («бывает, что растёт»)
    "бывает", "бывают", "случается", "случаются", "бывало",
})

TENDENCY_WORDS = frozenset({
    "склонен", "склонна", "склонно", "склонны",
    "любить", "любит", "любят", "люблю",
    "привыкнуть", "привык", "привыкла", "привыкли",
    "предпочитать", "предпочитает", "предпочитают",
})

IRREALIS_WORDS = frozenset({
    "хотеть", "хочет", "хотят", "хотел", "хотела",
    "пытаться", "пытается", "пытаются", "пытался",
    "собираться", "собирается", "собираются", "собирался",
    "намереваться", "намеревается", "планировать", "планирует",
    "мечтать", "мечтает", "желать", "желает",
    "надеяться", "надеется",
})

#: Многословные обороты: проверяются по нормализованной строке.
#: Порядок — от длинных к коротким (не чтобы «бы» сработало раньше).
EPISTEMIC_PHRASES = ("может быть", "могло быть", "может статься",
                     "должно быть")
IRREALIS_PHRASES = ("если бы", "как если бы", "мог бы", "могло бы",
                    "могли бы", "хотел бы", "хотела бы", "хотелось бы",
                    "что бы")
FREQUENCY_PHRASES = ("как правило", "почти всегда", "почти никогда")
OBLIGATION_PHRASES = ("должен быть", "обязан")

# ── 3. НЕОДНОЗНАЧНЫЕ СЛОВА ──────────────────────────────────────────
#: «может»/«мочь» — зависит от контекста. Без контекста НЕ выбирается:
#: возвращается класс CAN_AMBIGUOUS, и потребитель решает.
AMBIGUOUS_WORDS = frozenset({
    "может", "могут", "могу", "можешь", "можем", "можете",
    "мочь", "мог", "могла", "могло", "могли", "смочь", "сможет",
})

CAN = "can"                # слово «может/мочь» без выбранного значения
CAN_CLASSES = (ABILITY, EPISTEMIC, PERMISSION)


# ── 4. ЛЕММАТИЗАЦИЯ ────────────────────────────────────────────────
_MORPH = None


def _morph():
    """Ленивый pymorphy3: без него — эвристика (не падаем)."""
    global _MORPH
    if _MORPH is None:
        try:
            import pymorphy3
            _MORPH = pymorphy3.MorphAnalyzer()
        except Exception:
            _MORPH = False
    return _MORPH or None


def lemmatize(word: str) -> str:
    """Лемма слова (морфологией, а не таблицей окончаний).

    «может»/«мог»/«могли» -> «мочь», «умеет»/«умел» -> «уметь».
    Без pymorphy3 — нижний регистр как есть.
    """
    w = (word or "").strip().lower()
    if not w or not re.search(r"[а-яё]", w):
        return w
    m = _morph()
    if not m:
        return w
    try:
        return m.parse(w)[0].normal_form.lower()
    except Exception:
        return w


def _tokens(text: str) -> List[str]:
    return [w.lower() for w in re.findall(r"[а-яёА-ЯЁ]+(?:-[а-яёА-ЯЁ]+)?", text or "")]


def _as_words(low_or_tokens) -> List[str]:
    """Строка или токены -> список слов в нижнем регистре."""
    if isinstance(low_or_tokens, str):
        return _tokens(low_or_tokens)
    return [str(w).lower() for w in (low_or_tokens or [])]


def _phrase_hit(joined: str, phrase: str) -> bool:
    pat = r"\b" + r"\s+".join(re.escape(w) for w in phrase.split()) + r"\b"
    return re.search(pat, joined) is not None


# ── 5. ОПРЕДЕЛЕНИЕ КЛАССА ──────────────────────────────────────────
def classes_in(text) -> List[str]:
    """Все семантические классы, встретившиеся в тексте (по убыванию силы).

    Не выбирает одно значение, когда их несколько: возвращает список,
    чтобы потребитель мог увидеть неоднозначность. «может» без
    поддерживающего контекста даёт класс CAN («не выбрано»).
    """
    words = _as_words(text)
    if not words:
        return []
    joined = " ".join(words)
    found = []

    # 1) многословные обороты — раньше одиночных слов
    if any(_phrase_hit(joined, p) for p in IRREALIS_PHRASES):
        found.append(IRREALIS)
    if any(_phrase_hit(joined, p) for p in EPISTEMIC_PHRASES):
        found.append(EPISTEMIC)
    if any(_phrase_hit(joined, p) for p in OBLIGATION_PHRASES):
        found.append(OBLIGATION)
    if any(_phrase_hit(joined, p) for p in FREQUENCY_PHRASES):
        found.append(FREQUENCY)

    # 2) одиночные слова (леммы + словоформы)
    lemma_words = {lemmatize(w) for w in words}
    both = set(words) | lemma_words
    if both & ABILITY_WORDS:
        found.append(ABILITY)
    if both & EPISTEMIC_WORDS:
        found.append(EPISTEMIC)
    if both & PERMISSION_WORDS:
        found.append(PERMISSION)
    if both & OBLIGATION_WORDS:
        found.append(OBLIGATION)
    if both & FREQUENCY_WORDS:
        found.append(FREQUENCY)
    if both & TENDENCY_WORDS:
        found.append(TENDENCY)
    if both & IRREALIS_WORDS:
        found.append(IRREALIS)

    # 3) «может/мочь» — только если контекст не выбрал иное
    if both & AMBIGUOUS_WORDS:
        if not (set(found) & set(CAN_CLASSES)):
            # «может быть» уже дало EPISTEMIC выше; одиночное «может»
            # остаётся неоднозначным
            if EPISTEMIC not in found:
                # «не может не» — двойное отрицание = утверждение:
                # это безусловная способность («он не может не петь»)
                if _has_double_negation(joined):
                    found.append(ABILITY)
                # «может + инфинитив» — способность выполнить действие
                # («он может программировать»): обычный вопрос о навыке.
                elif _can_with_infinitive(words):
                    found.append(ABILITY)
                else:
                    found.append(CAN)

    # 4) ирреальность частицей «бы» (не «чтобы», не «было»)
    if _particle_by(words) and IRREALIS not in found:
        found.append(IRREALIS)

    # стабильный порядок без повторов
    seen, out = set(), []
    for c in found:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _can_with_infinitive(words: Sequence[str]) -> bool:
    """«может/мочь» + инфинитив — способность («он может программировать»).

    Отличает от возможности «может быть, он дома»: там «быть» уже
    обработано многословным оборотом EPISTEMIC_PHRASES, а «дома» не
    инфинитив. Правило чисто грамматическое: после «может/мог» стоит
    глагол в инфинитиве НЕСОВЕРШЕННОГО вида — это умение.

    Вид решает: «может программировать» (impf) — способность,
    а «может случиться/произойти» (perf) — вероятность события.
    """
    m = _morph()
    if not m:
        return False
    for i, w in enumerate(words):
        if w not in AMBIGUOUS_WORDS:
            continue
        for nxt in words[i + 1:i + 4]:
            try:
                tag = m.parse(nxt)[0].tag
            except Exception:
                continue
            if tag.POS == "INFN":
                return "perf" not in tag.grammemes
            # прилагательное/наречие между «может» и инфинитивом
            if tag.POS in ("ADVB", "ADJF", "ADJS", "COMP"):
                continue
            break
    return False


#: Двойное отрицание «не может не» = утверждение (см. lang/ru/negation.py).
#: Сам механизм полярности остаётся там; здесь только класс смысла.
_DOUBLE_NEG = ("не может не", "не могут не", "не мог не", "не могла не",
               "не могли не", "нельзя не", "невозможно не",
               "не могу не", "не можешь не", "не можем не")


def _has_double_negation(joined: str) -> bool:
    return any(p in joined for p in _DOUBLE_NEG)


def _particle_by(words: Sequence[str]) -> bool:
    """Отдельная частица «бы»/«б» (не внутри «чтобы»/«был»)."""
    for i, w in enumerate(words):
        if w in ("бы", "б"):
            # «что бы» — тоже частица; «чтобы» — союз, его тут нет (слово целиком)
            return True
    return False


def detect_class(text) -> Optional[str]:
    """Одно главное значение или None, если неоднозначно / не найдено.

    Возвращает:
      * класс из CLASSES, если он один и не спорный;
      * CAN («не выбрано»), если в тексте только «может/мочь» и нет
        контекста, решающего за способность/возможность/разрешение;
      * None, если маркеров нет.
    """
    got = classes_in(text)
    if not got:
        return None
    if got[0] == CAN:
        return CAN
    # если есть и ABILITY, и EPISTEMIC — спорно; но для «может» это уже
    # обработано выше (оба не появляются одновременно без маркеров)
    return got[0]


# ── 6. МОДАЛЬНОСТЬ РЕБРА (два бита, engine.relations) ───────────────
def modality_of(text) -> str:
    """Степень уверенности ребра: must / may / probably_not.

    ПРАВИЛА (новое понимание аудита 19.12.2026):

      must          факт: способность («умеет»), разрешение («можно»),
                    обязанность («должен»); и обычное утверждение без
                    маркеров
      may           вероятность/предположение («может быть», «возможно»),
                    частотность («иногда», «обычно» — не «всегда»),
                    склонность («склонен», «любит», «привык»),
                    ирреальность («мог бы»)
      probably_not  «обычно не», «как правило не» — ТОЛЬКО сочетание с «не»

    «редко»/«изредка» — ЧАСТОТНОСТЬ, а не отрицательная вероятность:
    «он редко программирует» не значит «он не программирует». Поэтому
    они больше НЕ дают probably_not.
    """
    words = _as_words(text)
    if not words:
        return "must"
    joined = " ".join(words)

    # 1) «обычно не», «как правило не», «редко не» — отрицательная частота
    if "не" in words and (
        "обычно" in words or "как правило" in joined
        or "почти всегда" in joined
    ):
        return "probably_not"

    got = classes_in(text)
    # 2б) образ / чужое мнение -> may (даже если классов не нашлось:
    # «как будто» само по себе не класс, но снижает уверенность)
    if is_hedged(text):
        return "may"
    if not got:
        return "must"

    # 2) вероятность/предположение -> may
    if EPISTEMIC in got:
        return "may"
    # 3) частотность -> may (это «не всегда», а не факт)
    if FREQUENCY in got:
        return "may"
    # 4) склонность/привычка/предпочтение -> may (не факт о способности)
    if TENDENCY in got:
        return "may"
    # 5) ирреальность -> may (условное, не безусловный факт)
    if IRREALIS in got:
        return "may"
    # 6) «может/мочь» без контекста остаётся неоднозначным -> may
    #    (не подтверждённый факт; потребитель может спросить контекст)
    if CAN in got:
        return "may"
    # 7) ability / permission / obligation -> must (факт)
    return "must"


# ── 8. МАРКЕРЫ ОБРАЗА / ЧУЖОГО МНЕНИЯ (hedge) ─────────────────────
#: Не-фактивность: «будто», «кажется», «он подумал, что...». Ребро
#: понижается до may (или не пишется, см. учителя). Живёт здесь,
#: чтобы «будто» не превращалось в ирреальность (см. IRREALIS_PHRASES).
HEDGE_MARKERS = frozenset({
    "будто", "словно", "якобы", "как_будто", "как_если_бы",
    "казалось", "казался", "казалась", "казались", "кажется",
    "подумал", "подумала", "подумали", "думал", "думала", "думали",
    "верил", "верила", "верили", "верит",
    "мечтал", "мечтала", "мечтали",
})
HEDGE_PHRASES = ("как будто", "как если бы")


def is_hedged(text) -> bool:
    """Есть ли маркер образа / чужого мнения (образ-сравнение, мнение)."""
    words = _as_words(text)
    if not words:
        return False
    joined = " ".join(words)
    if any(_phrase_hit(joined, p) for p in HEDGE_PHRASES):
        return True
    return bool(set(words) & HEDGE_MARKERS)


# ── 9. СОВМЕСТИМОСТЬ: старые имена ─────────────────────────────────
#: Список слов, которые раньше лежали в frames.MODAL_MAY. Совместимость
#: для читающих. Новый код спрашивает detect_class/modality_of.
MODAL_MAY_WORDS = frozenset(
    EPISTEMIC_WORDS | FREQUENCY_WORDS | TENDENCY_WORDS | AMBIGUOUS_WORDS
)

__all__ = [
    "ABILITY", "EPISTEMIC", "PERMISSION", "OBLIGATION", "FREQUENCY",
    "TENDENCY", "IRREALIS", "CLASSES", "CAN",
    "ABILITY_WORDS", "EPISTEMIC_WORDS", "PERMISSION_WORDS",
    "OBLIGATION_WORDS", "FREQUENCY_WORDS", "TENDENCY_WORDS",
    "IRREALIS_WORDS", "AMBIGUOUS_WORDS", "MODAL_MAY_WORDS",
    "EPISTEMIC_PHRASES", "IRREALIS_PHRASES", "FREQUENCY_PHRASES",
    "OBLIGATION_PHRASES",
    "lemmatize", "classes_in", "detect_class", "modality_of",
]
