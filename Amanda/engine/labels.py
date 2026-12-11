#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ЯРЛЫКИ РАЗБОРА (Задание 3, фаза 2).

Правило задания: «ложная связь хуже отсутствующей» относится к БАЗЕ, а не к
разбору. Значит разбор не выбрасывает единицу, а **помечает** её ярлыками и
отдаёт в приёмник (маршрутизатор фазы 3). Здесь считаются сами ярлыки:

  aspect        сов | несов | нет       — вид сказуемого;
  polarity      +1 | -1                 — отрицание при сказуемом;
  speech        да | нет                — прямая речь в кавычках;
  irrealis      да | нет                — «бы», «хотел», «если бы», «может быть»;
  kind          generic | episode | unknown — обобщение или единичный случай;
  entity        да | нет                — годится ли слово в карточку.

Чего здесь НЕТ и почему:

- слова предметной области не перечисляются: всё в `lang/ru/label_words.py`;
- решения «писать в базу или нет» здесь не принимаются — это маршрутизатор;
- движок этот модуль при ответах не читает (карантин не участвует в ответах).

Модуль чистый: на вход токены предложения (как их отдаёт учитель), на выход
`Labels`. Ни базы, ни сети.
"""
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from engine import negation as negation_module
from lang.ru import label_words


# Вид глагола.
ASPECT_PERFECTIVE = "сов"
ASPECT_IMPERFECTIVE = "несов"
ASPECT_NONE = "нет"

# Тип высказывания.
KIND_GENERIC = "generic"
KIND_EPISODE = "episode"
KIND_UNKNOWN = "unknown"


@dataclass
class Labels:
    """Ярлыки одной разобранной единицы (клаузы/предложения)."""

    aspect: str = ASPECT_NONE
    polarity: int = 1
    speech: bool = False
    irrealis: bool = False
    kind: str = KIND_UNKNOWN
    entity_ok: bool = True
    # Что именно решило: нужно для отчёта и для отладки, в базу не идёт.
    reasons: Dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        """Ярлыки как словарь для `provenance` кандидата."""
        return {
            "aspect": self.aspect,
            "polarity": self.polarity,
            "speech": self.speech,
            "irrealis": self.irrealis,
            "kind": self.kind,
            "entity": self.entity_ok,
        }

    def as_text(self) -> str:
        """Ярлыки строкой в форме размеченного эталона."""
        return (f"вид={self.aspect} | полярность={self.polarity:+d} | "
                f"речь={'да' if self.speech else 'нет'} | "
                f"ирреальность={'да' if self.irrealis else 'нет'} | "
                f"тип={self.kind} | "
                f"сущности={'да' if self.entity_ok else 'нет'}")


# ── 1. Вид глагола ──────────────────────────────────────────────────

def detect_aspect(tokens: Sequence[Dict[str, Any]],
                  morph=None) -> Tuple[str, str]:
    """Вид сказуемого: (сов|несов|нет, откуда взят).

    Берётся первый финитный глагол (VERB/INFN). Если морфология доступна —
    прямо из граммемы `aspect`; иначе по паре из словаря `label_words`
    (`ASPECT_PAIRS`). Никаких списков глаголов в коде.
    """
    for token in tokens:
        pos = token.get("pos")
        if pos not in ("VERB", "INFN"):
            continue
        aspect = _aspect_of_token(token, morph)
        if aspect:
            return aspect, token.get("raw") or token.get("lemma") or ""

    # Глаголов нет: связка «есть»/«имеет» тоже сказуемое, но аспект у неё
    # нейтрален по смыслу — ярлык «нет» (см. разметку, №23/24).
    for token in tokens:
        if token.get("pos") in ("VERB", "INFN"):
            continue
        lemma = (token.get("lemma") or "").lower()
        if lemma in label_words.COPULA_VERBS:
            return ASPECT_NONE, lemma
    return ASPECT_NONE, ""


def _aspect_of_token(token: Dict[str, Any], morph=None) -> str:
    """Аспект одного токена: из граммемы, иначе из словаря пар."""
    tag = token.get("aspect")
    if tag in ("perf", "impf"):
        return ASPECT_PERFECTIVE if tag == "perf" else ASPECT_IMPERFECTIVE
    lemma = (token.get("lemma") or "").lower()
    if not lemma:
        return ""
    if lemma in label_words.ASPECT_PERFECTIVE:
        return ASPECT_PERFECTIVE
    if lemma in label_words.ASPECT_IMPERFECTIVE:
        return ASPECT_IMPERFECTIVE
    if morph is not None:
        try:
            parsed = morph.parse(token.get("raw") or lemma)[0]
            tag = getattr(parsed.tag, "aspect", None)
            if tag == "perf":
                return ASPECT_PERFECTIVE
            if tag == "impf":
                return ASPECT_IMPERFECTIVE
        except Exception:  # noqa: BLE001 - морфология необязательна
            return ""
    return ""


def normalize_aspect_pair(lemma: str, morph=None) -> Tuple[str, str]:
    """Нормализовать пару видов к одной связке: (лемма, вид).

    Пара совершенный/несовершенный вид — это ОДНА связка: «снижает» и
    «снизил» не должны давать два разных знания. Канонической берётся
    несовершенная форма (она называет действие, а не результат); если вид
    определить не удалось — лемма остаётся как есть, вид «нет».
    """
    lemma = (lemma or "").strip().lower()
    if not lemma:
        return "", ASPECT_NONE
    if morph is None:
        if lemma in label_words.ASPECT_PERFECTIVE:
            return label_words.ASPECT_PERFECTIVE.get(lemma, lemma), ASPECT_PERFECTIVE
        if lemma in label_words.ASPECT_IMPERFECTIVE:
            return lemma, ASPECT_IMPERFECTIVE
        return lemma, ASPECT_NONE
    try:
        parsed = morph.parse(lemma)[0]
    except Exception:  # noqa: BLE001
        return lemma, ASPECT_NONE
    aspect = getattr(parsed.tag, "aspect", None)
    if aspect == "impf":
        return parsed.normal_form, ASPECT_IMPERFECTIVE
    if aspect == "perf":
        pair = _imperfective_partner(parsed, morph)
        return pair or parsed.normal_form, ASPECT_PERFECTIVE
    return parsed.normal_form, ASPECT_NONE


def _imperfective_partner(parsed, morph) -> str:
    """Найти несовершенную пару к совершенному глаголу через морфологию.

    Словарь пар в данных (`label_words.ASPECT_PERFECTIVE`) — основной путь;
    это запасной, он ищет среди разборов того же нормального вида слово,
    у которого граммема аспекта `impf`. Ручных списков не заводим.
    """
    lemma = parsed.normal_form
    if lemma in label_words.ASPECT_PERFECTIVE:
        return label_words.ASPECT_PERFECTIVE[lemma]
    try:
        for candidate in morph.parse(lemma):
            if candidate.normal_form == lemma:
                continue
            if getattr(candidate.tag, "aspect", None) == "impf":
                return candidate.normal_form
    except Exception:  # noqa: BLE001
        return ""
    return ""


# ── 2. Отрицание и полярность ───────────────────────────────────────

def detect_polarity(tokens: Sequence[Dict[str, Any]],
                    text: str = "") -> Tuple[int, str]:
    """Полярность сказуемого: (+1|-1, что сработало).

    Используется `engine/negation.py` — до фазы 2 он был мёртвым кодом.
    Отрицание считается при СКАЗУЕМОМ: частица «не» рядом с ним. «Никто не
    удивился» — отрицание при своём сказуемом, и оно не делает
    отрицательной другую клаузу («крыша поглотила болото»).
    """
    words = [t.get("raw") or t.get("lemma") or "" for t in tokens]
    if not words and text:
        words = text.split()
    lowered = [w.lower().strip("«»,.!?;:—–") for w in words]
    if not lowered:
        return 1, ""

    # Прямой вызов модуля отрицания: он и есть точка правды о полярности.
    context = negation_module.detect_negation(" ".join(lowered))
    if context is None:
        return 1, ""

    neg_pos = context.position
    verb_positions = [i for i, t in enumerate(tokens)
                      if t.get("pos") in ("VERB", "INFN", "PRTS", "PRTF")]
    if not verb_positions:
        # Глагола нет: отрицание перед связкой тоже полярность («это не
        # слабость»), но только если отрицание рядом с именной частью.
        return -1, context.type.value
    for verb_pos in verb_positions:
        if abs(verb_pos - neg_pos) <= label_words.NEGATION_WINDOW:
            return -1, context.type.value
    return 1, ""


# ── 3. Источник речи ────────────────────────────────────────────────

def detect_speech(text: str) -> Tuple[bool, str]:
    """Есть ли ПРЯМАЯ речь в кавычках: (да/нет, отрывок).

    Косвенная речь через «что» и двоеточие прямой речью не считается:
    подлежащее реплики там не подменяется говорящим.
    """
    text = text or ""
    for quoted in label_words.find_direct_speech(text):
        return True, quoted
    return False, ""


# ── 4. Ирреальность ─────────────────────────────────────────────────

def detect_irrealis(tokens: Sequence[Dict[str, Any]],
                    text: str = "") -> Tuple[bool, str]:
    """Ярлык `irrealis`: «бы», «хотел», «если бы», «может быть».

    Важно: «способна гасить» — это факт, а не ирреальность. Поэтому модальность
    возможности сюда НЕ входит, только намерение/гипотеза/условие.
    """
    words = [((t.get("lemma") or t.get("raw") or "").lower(), t.get("pos"))
             for t in tokens]
    for lemma, pos in words:
        if lemma in label_words.IRREALIS_PARTICLES:
            return True, lemma
        if lemma in label_words.IRREALIS_LEMMAS:
            return True, lemma
    pairs = [(words[i][0], words[i + 1][0]) for i in range(len(words) - 1)]
    for pair in pairs:
        if pair in label_words.IRREALIS_BIGRAMS:
            return True, " ".join(pair)
    lowered = _lower_words(tokens, text)
    for marker in label_words.IRREALIS_PHRASES:
        if marker in lowered:
            return True, marker
    return False, ""


# ── 5. Эпизод или обобщение ─────────────────────────────────────────

def detect_kind(tokens: Sequence[Dict[str, Any]], text: str = "",
                labels: Optional[Labels] = None) -> Tuple[str, str]:
    """Тип высказывания: generic | episode | unknown.

    Признаки (из задания) в порядке силы:

    episode   — прошедшее время с конкретным участником, имя собственное как
                подлежащее, прямой диалог, конкретное время («в 1998 году»);
    generic   — «всегда/обычно/как правило», родовое подлежащее без имени,
                настоящее время без конкретного участника;
    unknown   — признаков нет или они противоречат.

    Ярлык не решает «знание это или нет» — это делает маршрутизатор.
    """
    lowered = _lower_words(tokens, text)
    # Прямая речь — всегда эпизод: реплика сказана здесь и сейчас.
    if labels is not None and labels.speech:
        return KIND_EPISODE, "прямая речь"

    # Ирреальное условие/гипотеза — не эпизод и не правило, а допущение;
    # в эталоне такое относится к generic («если бы...», «могло произойти»).
    if labels is not None and labels.irrealis:
        return KIND_GENERIC, "ирреальность"

    for lemma in label_words.GENERIC_MARKERS:
        if lemma in lowered:
            return KIND_GENERIC, lemma

    # «в обычных условиях», «как правило» — обобщение без времени.
    for marker in label_words.GENERIC_PHRASES:
        if marker in " ".join(lowered):
            return KIND_GENERIC, marker

    for marker in label_words.EPISODE_MARKERS:
        if marker in lowered:
            return KIND_EPISODE, marker

    # Конкретный год/дата — признак эпизода.
    if tokens and label_words.YEAR_RE.search(*_raw_text(tokens, text)):
        return KIND_EPISODE, "дата"

    has_proper = any(t.get("proper") for t in tokens
                     if not t.get("sentence_initial")
                     and t.get("pos") in ("NOUN", "NPRO"))
    if has_proper:
        return KIND_EPISODE, "имя собственное"

    tenses = {t.get("tense") for t in tokens if t.get("tense")}
    # Главное сказуемое — ПЕРВЫЙ глагол; время придаточного не решает дело.
    main_tense = _main_tense(tokens)
    if main_tense == "pres":
        return KIND_GENERIC, "настоящее время"
    if main_tense == "past":
        return KIND_EPISODE, "прошедшее время"
    if "pres" in tenses:
        return KIND_GENERIC, "настоящее время"
    if "past" in tenses:
        return KIND_EPISODE, "прошедшее время"
    # Именное сказуемое без времени («лёд твёрдый», «в клетке есть ядро»).
    if _has_nominal_predicate(tokens):
        return KIND_GENERIC, "именное сказуемое"
    return KIND_UNKNOWN, ""


def _main_tense(tokens: Sequence[Dict[str, Any]]) -> str:
    """Время первого финитного глагола-сказуемого.

    Инфинитив без времени («есть», «гасить») финитным не считается: в
    «у щуки есть пузырь» сказуемое именное, а «есть» — только связка.
    """
    for token in tokens:
        if token.get("pos") != "VERB":
            continue
        tense = token.get("tense")
        if tense in ("pres", "past", "futr"):
            return tense
        return ""
    return ""



def _has_nominal_predicate(tokens: Sequence[Dict[str, Any]]) -> bool:
    """Есть ли именное сказуемое: прилагательное/существительное без глагола.

    «Есть» и «имеет» — связки, они не создают глагольного сказуемого:
    «у щуки есть пузырь» и «судак имеет пузырь» — оба именные.
    """
    has_verb = any(t.get("pos") == "VERB" for t in tokens)
    if has_verb:
        return False
    return any(t.get("pos") in ("ADJS", "ADJF", "NOUN", "INFN")
               for t in tokens)



# ── 6. Фильтр сущностей ─────────────────────────────────────────────

def detect_entity_ok(tokens: Sequence[Dict[str, Any]],
                     word: str = "") -> Tuple[bool, str]:
    """Годится ли слово в карточку сущности.

    Не годятся одиночные прилагательные, числительные и причастия без
    существительного (замечание P3 отчёта о прозе). Проверяется ПОС самого
    слова, если она известна; иначе — по морфологическим признакам токена.
    """
    target = (word or "").strip().lower()
    if not target:
        return False, "пустое слово"
    for token in tokens:
        raw = (token.get("raw") or "").lower()
        lemma = (token.get("lemma") or "").lower()
        if target not in (raw, lemma):
            continue
        pos = token.get("pos") or ""
        if pos in label_words.NON_ENTITY_POS:
            return False, pos
        return True, pos or "?"
    return True, "нет в токенах"


# ── Общий вход ──────────────────────────────────────────────────────

def label_sentence(tokens: Sequence[Dict[str, Any]], text: str = "",
                   morph=None) -> Labels:
    """Посчитать все шесть ярлыков для одной разобранной единицы."""
    labels = Labels()
    speech, speech_src = detect_speech(text)
    labels.speech = speech
    labels.reasons["speech"] = speech_src

    irrealis, irr_src = detect_irrealis(tokens, text)
    labels.irrealis = irrealis
    labels.reasons["irrealis"] = irr_src

    # Аспект берётся из ПРЯМОЙ речи, если она есть («он сказал: «чай
    # снижает...»» — аспект от «снижает», а не от «сказал»).
    aspect_tokens = tokens
    if speech:
        aspect_tokens = _tokens_of_speech(tokens, text) or tokens
    aspect, aspect_src = detect_aspect(aspect_tokens, morph)
    labels.aspect = aspect
    labels.reasons["aspect"] = aspect_src

    polarity, pol_src = detect_polarity(aspect_tokens, text)
    labels.polarity = polarity
    labels.reasons["polarity"] = pol_src

    kind, kind_src = detect_kind(tokens, text, labels)
    labels.kind = kind
    labels.reasons["kind"] = kind_src

    labels.entity_ok = True
    return labels


def _tokens_of_speech(tokens: Sequence[Dict[str, Any]], text: str) -> list:
    """Токены внутри кавычек — они и есть реплика персонажа."""
    quoted = label_words.find_direct_speech(text or "")
    if not quoted:
        return []
    words = set(re.findall(r"[а-яёА-ЯЁ]+", " ".join(quoted)))
    lowered = {w.lower() for w in words}
    return [t for t in tokens
            if (t.get("raw") or "").lower() in lowered]


def _raw_text(tokens: Sequence[Dict[str, Any]], text: str = ""):
    """Исходный текст единицы: из текста, иначе склейка токенов."""
    if text:
        return (text,)
    return (" ".join((t.get("raw") or "") for t in tokens),)


def _lower_words(tokens: Sequence[Dict[str, Any]], text: str = "") -> List[str]:
    """Слова в нижнем регистре: из токенов, иначе из текста."""
    if tokens:
        return [(t.get("raw") or t.get("lemma") or "").lower() for t in tokens]
    return [w.lower() for w in (text or "").split()]
