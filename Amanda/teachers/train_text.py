#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ТЕКСТОВЫЙ УЧИТЕЛЬ: извлекает сущности и статические связи из связного текста.

Правила хозяина:
  - каждое слово = сущность, кроме предлогов;
  - поля минимальны, комплект — только по надобности;
  - перед записью проверяем существующие слова и синонимы (не плодим дубли);
  - классовая иерархия: свойства — у верхнего родителя;
  - база = статика (правила мира), а не готовые пары сил;
  - родителя создаём на одну ступень вверх (режим бесконечного обучения — потом).

Распознаваемые конструкции русского текста:
  - «X — это Y» / «X — это Y с Z»   -> IS_A / parent
  - «X называют Y»                   -> имя-синоним (Y -> X, родитель X)
  - «X способна гасить Y»            -> can_do (X может Y)
  - «X может погасить Y»             -> can_do
  - «X создаёт Y»                    -> CAUSES (X -> Y)
  - «X состоит из Y»                 -> HAS_PART (X -> Y)
  - антонимы/соседи                  -> relate

Не пишем в базу готовые «ливень тушит пожар» — это динамика симулятора.
Пишем статику: вода может гасить огонь; ливень — разновидность дождя;
пожар создаёт высокую температуру; испарение — превращение жидкости в газ.
"""
import json
import os
import re
import sys
import hashlib
from functools import lru_cache

from .amanda_writer import AmandaWriter
from . import lexicon
from . import parent_gate
from lang.ru import frames as link_verbs
from lang.ru import meta_words
from lang.ru import service_words
from . import syntax_uvod
from engine import labels as label_module
from engine import router as route_module
from lang.ru import hearst
from lang.ru.segmenter import get_segmenter

# Предлоги и служебные — НЕ сущности (живут в понималке).
# Предлоги и служебные слова — ЕДИНСТВЕННЫЙ источник правды:
# `lang/ru/prepositions.py` (аудит 19.12.2026, R3: было 5 копий).
from lang.ru.prepositions import PREPOSITIONS as _PREPOSITIONS_SET  # noqa: E402
from lang.ru import teacher_words as _tw  # noqa: E402
from lang.ru import teacher_patterns as _tp  # noqa: E402
_CLAUSE_BOUNDARIES = _tw._CLAUSE_BOUNDARIES
_LOCATIVE_VERBS = _tw._LOCATIVE_VERBS
_LOCATIVE_SKIP_PLACE = _tw._LOCATIVE_SKIP_PLACE
_INTENSIFIERS = _tw._INTENSIFIERS
_LOCATIVE_PREPS = _tw._LOCATIVE_PREPS
_MODAL_CAN = _tw._MODAL_CAN
_BIND_VERBS = _tw._BIND_VERBS
_PRO_SUBJECTS = _tw._PRO_SUBJECTS
_SYNTAX_FRAMES = _tw._SYNTAX_FRAMES
_NAUKA_PASSIVE = _tw._NAUKA_PASSIVE
_NAUKA_REQUIRE_PREDS = _tw._NAUKA_REQUIRE_PREDS
_NAUKA_MADE_FROM = _tw._NAUKA_MADE_FROM
_PROHIBIT_VERBS = _tw._PROHIBIT_VERBS
_LOSS_MARKERS = _tw._LOSS_MARKERS
_GAIN_MARKERS = _tw._GAIN_MARKERS
_DEMONSTRATIVE = _tw._DEMONSTRATIVE
_GENERIC_HEADS = _tw._GENERIC_HEADS
_ORIGIN_PREPS = _tw._ORIGIN_PREPS
_DIRECTION_PREPS = _tw._DIRECTION_PREPS
_SKIP_OBJECT_PREPS = _tw._SKIP_OBJECT_PREPS
_SCIENCE_CAUSE_VERBS = _tw._SCIENCE_CAUSE_VERBS
_CONDITION_STARTS = _tw._CONDITION_STARTS
_NEGATIVE_PREFIX = _tw._NEGATIVE_PREFIX
_RELATION_HYPER = _tw._RELATION_HYPER
_RELATION_DEF_WORD = _tw._RELATION_DEF_WORD
_ANAPHORA_PRONOUNS = _tw._ANAPHORA_PRONOUNS
_INFINITIVE_ENDINGS = _tw._INFINITIVE_ENDINGS
_GERUND_ENDINGS = _tw._GERUND_ENDINGS
_VERB_INF_END = _tw._VERB_INF_END
PREPOSITIONS = set(_PREPOSITIONS_SET)

# связки-глаголы/служебные, которые не сущности (или уже в понималке)
_SERVICE = PREPOSITIONS

# Тип источника по умолчанию, если учителя не сказали иного.
# Веса и доверие типов — в `data/sleep_config.json`, здесь только имя.
_DEFAULT_SOURCE_TYPE = "textbook"


def _parse(word: str):
    """Разбор слова через pymorphy с кэшем на процесс.

    `MorphAnalyzer.parse` — самая частая тяжёлая операция учителя: одно и то же
    слово встречается в тексте десятки раз, а разбор каждый раз считается
    заново. Кэш общий для всех вызовов ниже (`_lemma`, граммемы, падеж),
    поэтому берём по нормализованной форме слова.

    Возвращает тот же список разборов, что `_MORPH.parse` (может быть пустым).
    Смысл не меняется: кэш хранит только идентичный результат.
    """
    if _MORPH is None:
        return []
    return _parse_cached(word)


@lru_cache(maxsize=8192)
def _parse_cached(word: str):
    """Кэш разборов. Отдельно от `_parse`, чтобы не кэшировать None морфологии."""
    try:
        return _MORPH.parse(word)
    except Exception:  # noqa: BLE001
        return []


def _lemma_by(word: str, reading) -> str:
    """Нормальная форма слова ИЗ ВЫБРАННОГО разбора.

    `_lemma` берёт первый разбор, а он на омонимии бывает чужим
    («пар» → «пара»). Здесь нормальная форма берётся у того самого чтения,
    которое прошло согласование.
    """
    if not word:
        return ""
    if isinstance(reading, dict):
        # уже словарь-разбор: осталось найти нормальную форму у pymorphy
        want_case = reading.get("case")
        want_pos = reading.get("pos")
        for p in _parse(word.lower()):
            if str(p.tag.POS or "") != (want_pos or ""):
                continue
            if want_case and str(p.tag.case or "") != want_case:
                continue
            return p.normal_form.lower()
        return ""
    try:
        return reading.normal_form.lower()
    except Exception:  # noqa: BLE001
        return ""


_WORD_RE = re.compile(r"[а-яёА-ЯЁ]+(?:-[а-яёА-ЯЁ]+)?")

# границы клаузы (запятая или подчинительный союз) — для локального поиска
# субъекта связки, не лопатя весь текст (правило хозяина).

# Локативные связки «в МЕСТЕ есть/хранится СОДЕРЖИМОЕ» -> МЕСТО REQUIRES СОДЕРЖИМОЕ.
# «есть» обрабатываем как локатив ТОЛЬКО если рядом стоит предлог-место (в/на).
# Кванторные/неинформативные «места», которые не дают полезного синапса
# («в большинстве которых есть ядро» -> большинство НЕ место).

_MORPH = None
_MORPH_TRIED = False


def _is_proper_name(word: str) -> bool:
    """Имя собственное (антропоним/топоним/аббревиатура по граммемам *Name/*Surn/
    *Patr/*Geox/*Orgn/*Trad/*Abbr) или слово с заглавной НЕ в начале фразы.

    Нужно для правила хозяина: имена собственные (учёные, города, названия
    приборов) НЕ учить и не запоминать. Обычное слово с заглавной (начало
    предложения) в тексте приходит ЗАГЛАВНЫМ первым и сюда НЕ попадает по
    второму признаку — только по граммемам pymorphy (Name/Surn/...).
    """
    raw = (word or "").strip()
    if not raw:
        return False
    if not _MORPH_TRIED:
        return False
    if _MORPH is None:
        return False
    try:
        tag = _parse(raw)[0].tag
    except Exception:
        return False
    for g in ("Name", "Surn", "Patr", "Geox", "Orgn", "Trad", "Abbr",
              "Poss"):
        try:
            if g in tag:
                return True
        except Exception:
            pass
    return False


def _labels_dict(labels) -> dict:
    """Ярлыки как словарь для `provenance`; пусто, если их нет."""
    if labels is None or not hasattr(labels, "as_dict"):
        return {}
    return labels.as_dict()


def _aspect_of(word: str):
    """Граммема вида глагола (`perf`/`impf`) для токена; None — нет."""
    if _MORPH is None:
        return None
    try:
        return _parse(word)[0].tag.aspect
    except Exception:  # noqa: BLE001
        return None


def _tense_of(word: str):
    """Граммема времени глагола (`pres`/`past`/`futr`); None — нет."""
    if _MORPH is None:
        return None
    try:
        return _parse(word)[0].tag.tense
    except Exception:  # noqa: BLE001
        return None


def _lemma(word: str, prev_word: str = "") -> str:
    """Словарная форма слова через pymorphy3 (если доступен).

    Многословная строка («высокую температуру») — лемматизирует каждое слово
    и собирает обратно; число/падеж прилагательных не выравниваем (для
    идентификации сущности важна основа, а не согласование).

    `prev_word` — слово СЛЕВА (определение). Когда оно есть, разбор
    выбирается по согласованию с ним, а не по весу словаря: у «пар» первый
    разбор — родительный от «пара» (вес 0,92), и без контекста pymorphy
    отдаёт именно его. С «водяной» (masc, nomn) согласуется только «пар».  
    Знаний тут нет — только грамматическое согласование.
    """
    global _MORPH, _MORPH_TRIED
    raw = (word or "").strip()
    if not raw:
        return ""
    if not _MORPH_TRIED:
        _MORPH_TRIED = True
        try:
            import pymorphy3
            _MORPH = pymorphy3.MorphAnalyzer()
        except Exception:
            _MORPH = None
    if _MORPH is None:
        return raw.lower()
    parts = raw.lower().split()
    # Многословие («высокую температуру»): согласуем последнее слово с
    # предыдущим в САМОЙ строке — «водяного пара» даёт «пар», а не «пара».
    out = []
    for i, w in enumerate(parts):
        prev = parts[i - 1] if i else (prev_word or "").strip().lower()
        try:
            out.append(_best_lemma(w, prev) if prev else
                       _pick_lemma(w))
        except Exception:
            out.append(w)
    return " ".join(out)


def _nominative(word: str):
    """Нормальная форма слова в ИМЕНИТЕЛЬНОМ падеже (или None).

    Нужна там, где по форме падеж неотличим, а позиция говорит, что слово —
    подлежащее: «Пар содержится в воздухе» → «пар», а не «пара».
    Если в именительном форме нет — возвращаем None (не гадаем).
    """
    if not word:
        return None
    try:
        ps = _parse(word.lower())
    except Exception:  # noqa: BLE001
        return None
    for p in ps:
        if str(p.tag.POS or "") not in ("NOUN", "PROPN", "NPRO"):
            continue
        if str(p.tag.case or "") != "nomn":
            continue
        return p.normal_form.lower()
    return None


def _pick_lemma(w: str) -> str:
    """Лемма по первому разбору (поведение без контекста) — старое."""
    p = _parse(w)
    return p[0].normal_form.lower() if p else w


def _best_lemma(w: str, prev: str) -> str:
    """Лемма с учётом определения слева: выбираем СОГЛАСОВАННЫЙ разбор.

    Если слева не прилагательное или ни один разбор не согласуется —
    откат на первое чтение (поведение не меняется).
    """
    head = _parse(w)
    if not head:
        return w
    mod = _parse(prev)
    adj_cases = [(str(q.tag.gender) if q.tag.gender else None,
                  str(q.tag.number) if q.tag.number else None,
                  str(q.tag.case) if q.tag.case else None)
                 for q in mod if str(q.tag.POS or "") in
                 ("ADJF", "ADJS", "PRTF", "PRTS", "COMP")]
    if not adj_cases:
        return head[0].normal_form.lower()
    for h in head:
        if str(h.tag.POS or "") not in ("NOUN", "PROPN", "NPRO"):
            continue
        hg = str(h.tag.gender) if h.tag.gender else None
        hn = str(h.tag.number) if h.tag.number else None
        hc = str(h.tag.case) if h.tag.case else None
        for mg, mn, mc in adj_cases:
            if hn and mn and hn != mn:
                continue
            if hn == "sing" and mn == "sing" and hg and mg and hg != mg:
                continue
            if hc and mc and hc != mc:
                continue
            return h.normal_form.lower()
    return head[0].normal_form.lower()


def _is_adjective(word: str) -> bool:
    """Прилагательное/причастие (для пропуска при поиске существительного-родителя)."""
    if _MORPH is None:
        return False
    try:
        p = _parse(word)
        if p and str(p[0].tag.POS) in ("ADJF", "ADJS", "PRTF", "PRTS", "COMP"):
            return True
    except Exception:
        pass
    return False


def _group_name(tokens, indices) -> str:
    """Имя именной группы: голова + родительные зависимые, без определений.

    «красный сигнал светофора» -> «сигнал светофора» (прилагательное —
    признак, а не имя участника); «горные породы» -> «порода».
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
    head_i = indices[head]
    words = [_lemma(tokens[head_i].get("lemma")
                    or tokens[head_i].get("raw"))]
    for i in indices[head + 1:]:
        tk = tokens[i]
        if tk.get("pos") == "NOUN" and tk.get("case") == "gent":
            # родительный зависимый остаётся в своей ПАДЕЖНОЙ форме:
            # так строятся естественные имена («пересечение дорог»,
            # «сигнал светофора») в резюме и в RuWordNet.
            words.append((tk.get("raw") or tk.get("lemma") or "").lower())
    return " ".join(w for w in words if w).strip()


def _is_adverb(word: str) -> bool:
    """Наречие/предикатив («иногда», «всегда», «громко»).

    Нужно, чтобы «иногда» перед модальным словом не становилось
    подлежащим рамки: «Кошка иногда умеет ловить мышей» давало
    субъект «иногда». Правило грамматическое (POS=ADVB), а не список слов.
    """
    if _MORPH is None:
        return False
    try:
        p = _parse(word)
        if p and str(p[0].tag.POS) in ("ADVB", "PRCL", "CONJ"):
            return True
    except Exception:
        pass
    return False


def _noun_of(phrase: str) -> str:
    """Последнее существительное фразы (для subject/object из многословия).

    «сильный ливень» -> «ливень»; «высокую температуру» -> «температура»;
    «лесной пожар» -> «пожар». Если существительного нет — вся фраза.
    Убирает хвостовую пунктуацию («пожар.» -> «пожар»).
    """
    words = re.findall(r"[а-яёА-ЯЁ]+", phrase)
    for w in reversed(words):
        lw = _lemma(w)
        if lw and not _is_adjective(lw) and not _is_adverb(lw) \
                and lw not in _SERVICE \
                and lw not in _INTENSIFIERS:
            return lw
    return _lemma(phrase)


class TextTeacher:
    """Извлекает сущности и связи из связного текста в черновик Amanda."""

    def __init__(self, writer: AmandaWriter = None):
        self.writer = writer or AmandaWriter()
        self._cur_stats = None

    # ── токенизация ──

    def tokens(self, text: str):
        """Все слова текста, приведённые к строчным, без предлогов/службы."""
        out = []
        for m in _WORD_RE.finditer(text):
            w = m.group(0).lower()
            if w in _SERVICE:
                continue
            out.append(w)
        return out

    def sentences(self, text: str):
        """Предложения текста.

        Разбиение делает адаптер `lang.ru.segmenter.Segmenter`: по умолчанию
        `auto` — библиотека razdel, если она установлена, иначе наш регулярный
        разбор (старое поведение). Поверх любого разбиения действует фильтр
        заголовков: строка без точки в конце (короткая, до ~12 слов) —
        заголовок — не склеивается со следующим абзацем. Без этого
        «Физика:\nКвантовая декогеренция...\nВ классической...» становилось
        ОДНИМ «предложением», и первое тире в тексте ошибочно считалось
        определением («декогеренция — это Физика...»).

        Откат на старый разбор: `AMANDA_SEGMENTER=regex`.
        """
        return get_segmenter().sentences(text)

    # ── анализ конструкций ──

    def _words_in(self, text: str):
        ws = []
        for w in _WORD_RE.findall(text):
            wl = w.lower()
            if wl in _SERVICE or wl in _INTENSIFIERS:
                continue
            ws.append(wl)
        return ws

    def _first_word(self, sent: str):
        ws = self._words_in(sent)
        return ws[0] if ws else ""

    # метаслова родового понятия: «X — вид/разновидность/тип Y» —
    # это НЕ определение через понятие Y, а родовая отсылка. Ресурс в языке.
    _META_HEAD_WORDS = meta_words.META_HEADS

    def _definition_side_ok(self, phrase_tokens, side: str):
        """Годится ли сторона определения (решение Виктора, п. 3).

        Общие грамматические требования, без предметных списков:
          * СЛЕВА: голова — существительное; порядковые/количественные
            числительные (NUMR, граммема Anum) запрещены — «второй тип»
            не термин;
          * СПРАВА: голова — существительное в ИМЕНИТЕЛЬНОМ падеже (или
            падеж не определился); имя собственное запрещено («Гэвин
            Претор-Пинни» — не понятие); метаслово рода («вид»,
            «разновидность», «тип») запрещено, если оно голова.
        Возвращает (ok, reason) — причина нужна для счётчиков.
        """
        if not phrase_tokens:
            return False, "filtered_empty"
        idx = self.head_index(phrase_tokens)
        if idx < 0:
            return False, "filtered_adjective_head"
        head = phrase_tokens[idx]
        for t in phrase_tokens:
            readings = self._readings(t)
            if t.get("pos") == "NUMR" or any(r.get("anum") for r in readings):
                return False, "filtered_numeral"
        if side == "right":
            if any(t.get("proper") for t in phrase_tokens):
                return False, "filtered_proper_name"
            if (head.get("lemma") or "") in self._META_HEAD_WORDS:
                return False, "filtered_meta_word"
            cases = [r.get("case") for r in self._readings(head)]
            if cases and not ({"nomn"} & {c for c in cases if c}):
                # справа ожидается именительное понятие
                if None not in cases:
                    return False, "filtered_not_nominative"
        return True, ""

    @classmethod
    def _ends_with_genitive(cls, tokens) -> bool:
        """Кончается ли группа существительным в родительном («N + N(gent)»).

        Такая группа называет отношение двух понятий, а не одно понятие.
        """
        if not tokens or len(tokens) < 2:
            return False
        # «N + N»: два существительных подряд, у которых НЕТ общего падежа,
        # — это управление (родительный зависимый), то есть отношение
        # («область применения», «недостатки термоанемометров»), а не термин.
        # У «радужные облака» второго существительного нет; «водяной смерч»
        # отсеивается отдельно — «водяной» определение.
        cls_head = cls._head_index_static(tokens)
        if cls_head is None or cls_head >= len(tokens) - 1:
            return False
        head_cases = {r.get("case") for r in cls._readings(tokens[cls_head])
                      if r.get("pos") in ("NOUN", "PROPN", "NPRO")} - {None}
        dep = tokens[cls_head + 1]
        dep_cases = {r.get("case") for r in cls._readings(dep)
                     if r.get("pos") in ("NOUN", "PROPN", "NPRO")} - {None}
        if not dep_cases:
            return False
        return not (head_cases & dep_cases)

    @classmethod
    def _head_index_static(cls, tokens):
        """Индекс головы без self (для проверок класса)."""
        for i, t in enumerate(tokens):
            pos = t.get("pos")
            if pos in ("PUNCT", "ADVB", None, ""):
                continue
            if cls.is_modifier(t):
                continue
            if pos in ("NOUN", "PROPN", "NPRO"):
                return i
            return None
        return None

    def _analyze_definition(self, sent: str):
        """«X — это Y» / «X — Y» -> (subject, parent, predicate).

        Проверки формы (решения Виктора, п. 3):
          * слева — именная группа, голова существительное, без
            числительных/порядковых;
          * если слева «признак + слово», а не полная группа, справа
            ОБЯЗАН повториться тот же головной смысл, иначе это склейка
            двух кусков («недостаток термоанемометр — прочность»);
          * справа — именительное существительное, не имя собственное, не
            метаслово рода («вид/разновидность/тип»).
        """
        m = _tp.DEFINITION_THIS_RE.match(sent)
        if m:
            left = m.group(1).strip()
            pred = m.group(2).strip()
        else:
            m2 = _tp.DEFINITION_DASH_RE.match(sent)
            if not m2:
                return None
            left = m2.group(1).strip()
            pred = m2.group(2).strip()
            # слева — не больше 3 слов: длинная часть — уже не термин
            if len(left.split()) > 3:
                return None

        if any(w.lower() in _SERVICE for w in left.split()):
            return None
        left_tokens = [t for t in self._tokens_with_morph(left)
                       if t.get("pos") != "PUNCT"]
        ok, _why = self._definition_side_ok(left_tokens, "left")
        if not ok:
            return None
        # полная именная группа слева (голова + согласованные определения)
        group = self.full_noun_group(left_tokens)
        subj = group or _lemma(left)

        # справа: первая именная группа — родовое понятие
        pred_tokens = [t for t in self._tokens_with_morph(pred)
                       if t.get("pos") != "PUNCT"]
        if not pred_tokens:
            return None
        pidx = self.head_index(pred_tokens)
        if pidx < 0:
            return None
        # Склейка вместо термина: если слева БОЛЬШЕ ОДНОГО существительного,
        # то это не «признак + голова», а два понятия подряд. Тогда голова
        # левой части обязана повториться справа — «область применения —
        # область …» так и бывает, а «недостатки термоанемометров — низкая
        # прочность» и «нуль баллов — река» — склейки, их отбрасываем.
        # Левая часть определения — ТЕРМИН, а не отношение. Группа
        # «существительное + существительное в родительном» («недостатки
        # термоанемометров», «область применения», «плотность воздуха»)
        # называет отношение между понятиями, а не понятие: определением она
        # не бывает. Правило грамматическое и общее; Виктор такие строки
        # разметил как ошибочные (D).
        if self._ends_with_genitive(left_tokens):
            return None
        pgroup = self.noun_group(pred_tokens, pidx)
        right_tokens = pred_tokens[pgroup[0]:pgroup[1] + 1] if pgroup else \
            [pred_tokens[pidx]]
        ok, _why = self._definition_side_ok(right_tokens, "right")
        if not ok:
            return None
        parent = pgroup[2] if pgroup else _lemma(pred_tokens[pidx].get("raw"))
        if not parent:
            return None
        return subj, parent, pred

    def _analyze_naming(self, sent: str):
        """«X называют Y» -> (признак X, имя Y)."""
        m = _tp.NAMING_RE.match(sent)
        if not m:
            return None
        qualifier = m.group(1).strip().lower()  # «сильный дождь»
        name = _lemma(m.group(2).strip())       # «ливнем» -> «ливень»
        qws = [w for w in self._words_in(qualifier)]
        base = ""
        for w in reversed(qws):
            lw = _lemma(w)
            if lw in _SERVICE or lw in _INTENSIFIERS or _is_adjective(lw):
                continue
            base = lw
            break
        return qualifier, name, base

    # Модальные связки склонности: «память склонна идеализировать прошлое»,
    # «привык ускоряться», «любит повторять». Общая лексика языка.
    _MODAL_CAN = _tw._MODAL_CAN
    def _can_do_class(self, sent: str):
        """Семантический класс модального слова РАМКИ can_do.

        Аудит 19.12.2026: ``склонна/любит/привык`` — это TENDENCY, а не
        доказательство способности; ребро всё равно извлекается (рамка),
        но модальность ставится явно по классу: способность → must,
        склонность → may.

        Класс берётся по МОДАЛЬНОМУ СЛОВУ рамки (и следующему за ним
        инфинитиву), а не по всему предложению: «иногда умеет ловить» —
        это способность (must), а не частота (may): иначе одно слово
        «иногда» перекрашивает знание из факта в догадку.
        """
        from lang.ru import modality as _mod
        clause = (re.split(r"[:;,]", sent)[0] if sent else "").strip()
        words = clause.lower().replace("ё", "е").split()
        modals = set(self._MODAL_CAN)
        for i, w in enumerate(words):
            if w in modals:
                # модальное слово + до двух слов после (инфинитив)
                frag = " ".join(words[i:i + 3])
                cls = _mod.detect_class(frag)
                if cls == _mod.CAN:
                    # «может» без вида инфинитива — смотрим на вид глагола
                    # так, как это делает _modality_of по всему предложению
                    cls = _mod.detect_class(sent)
                return cls, _mod.modality_of(frag if cls != _mod.CAN
                                              else sent)
        cls = _mod.detect_class(sent)
        return cls, _mod.modality_of(sent)

    def _analyze_can_do(self, sent: str):
        """«X способна гасить Y» / «X может погасить Y» -> (субъект, глагол, объект)."""
        # берём только первую клаузу (до двоеточия/запятой-перечисления)
        clause = re.split(r"[:;,]", sent)[0].strip()
        modals = "|".join(self._MODAL_CAN)
        m = re.match(r"\s*([а-яёА-ЯЁ\- ]+?)\s+(?:" + modals + r")\s+"
                     r"([а-яёА-ЯЁ\-]+?)\s+(.+)$", clause)
        if not m:
            return None
        subj = _noun_of(_lemma(m.group(1).strip()))
        verb = _lemma(m.group(2).strip())
        obj = _noun_of(_lemma(m.group(3).strip()))
        return subj, verb, obj

    def _analyze_stop(self, sent: str):
        """«человек перестаёт замечать ошибки» -> (субъект, глагол, объект).

        Прекращение действия = потеря способности. Грамматическая рамка:
        глагол прекращения (frames.STOP_VERBS) + инфинитив + (объект).
        Двоеточие не граница: рамка может стоять во второй части фразы.
        """
        from lang.ru import frames as _fr
        segs = [x for x in re.split(r"[:;]", sent) if x.strip()] or [sent]
        for clause in segs:
            toks = re.findall(r"[А-Яа-яЁё\-]+", clause)
            for i, w in enumerate(toks):
                if _fr.stop_sign(_lemma(w)) is None:
                    continue
                if i == 0 or i + 1 >= len(toks):
                    continue
                subj = _noun_of(_lemma(toks[i - 1]))
                verb = _lemma(toks[i + 1])
                obj = (_noun_of(_lemma(toks[i + 2]))
                       if i + 2 < len(toks) else "")
                return subj, verb, obj
        return None

    def _analyze_causes(self, sent: str):
        """«X создаёт Y» / «X превращает Y в Z» -> (субъект, объект...)."""
        m = _tp.CAUSES_RE.match(sent)
        if m:
            return _noun_of(_lemma(m.group(1).strip())), _noun_of(_lemma(m.group(2).strip()))
        return None

    # ── ЭНЦИКЛОПЕДИЧЕСКИЕ СВЯЗКИ (общие русские глаголы, не под конкретный текст) ──

    # Переходные глаголы-связки «X [глагол] Y» -> X can_do глагол, глагол OBJECT_OF Y.
    # Общий алгоритм: субъект и прямой объект соединяем через глагол как действие.
    _BIND_VERBS = _tw._BIND_VERBS

    def _split_enum(self, chunk: str):
        """Разбирает перечисление «свет, воду и углекислый газ» -> список понятий.
        Склейку устойчивых терминов («углекислый газ») решает ТА ЖЕ логика, что в
        _noun_phrase: обычные прилагательные-признаки («солнечный свет») НЕ
        склеиваются — «солнечный» и «свет» идут отдельными понятиями."""
        parts = _tp.ENUM_SPLIT_RE.split(chunk)
        out = []
        for p in parts:
            for item in re.split(r",\s*", p):
                it = item.strip()
                if not it:
                    continue
                # понятия из элемента (тот же разбор, что для карточек-понятий)
                out.extend(self._concepts_of_chunk(it))
        return out

    def _lead_is_nominative(self, chunk: str, subject: str) -> bool:
        """Стоит ли слово subject в ИМЕНИТЕЛЬНОМ падеже в своём сегменте.

        Однородные подлежащие — всегда именительный. Если слово в сегменте
        «…несовпадение слов и ПОСТУПКОВ» — родительный (поступков, родительный
        при «несовпадение»), оно не равноправный субъект.
        """
        for seg in self._enum_segments(chunk):
            lead = self._noun_chain_lead(seg)
            if lead != subject:
                continue
            toks = self._tokens_with_morph(seg, keep_punct=True)
            for tt in toks:
                if tt["pos"] == "NOUN" and tt["lemma"] == subject:
                    case = tt.get("case")
                    if case in ("nomn", None):
                        return True
                    # Омонимия форм (ср.род -ие: «нарушение» — это и им., и вин.):
                    # слово допускает именительный — значит может быть
                    # подлежащим. Закрытый родительный («поступков») — нет.
                    return self._accepts_case(tt["raw"], "nomn")
        return True

    def _accepts_case(self, word: str, case: str) -> bool:
        """Допускает ли слово этот падеж (хоть одним разбором)."""
        m = lexicon._ensure_morph()
        return any(p.tag.case == case for p in m.parse(word))

    def _enum_segments(self, chunk: str):
        """Разбивает перечисление на ФРАГМЕНТЫ-строки (по «и/или» и запятым),
        не трогая внутренности фрагмента. «уровень доверия, прозрачность задач и
        предсказуемость обратной связи» -> [«уровень доверия», «прозрачность
        задач», «предсказуемость обратной связи»].
        Используется там, где нужно взять ОДНО главное понятие на фрагмент."""
        parts = _tp.ENUM_SPLIT_RE.split(chunk)
        out = []
        for p in parts:
            for item in re.split(r",\s*", p):
                it = item.strip()
                if it:
                    out.append(it)
        return out

    def _concepts_of_chunk(self, chunk: str) -> list:
        """Понятия из текстового фрагмента: существительные + устойчивые составные
        термины (через _noun_phrase). Прилагательные-признаки — отдельными понятиями."""
        ws = _WORD_RE.findall(chunk)
        return [ph for ph in self._noun_phrase(ws) if ph.strip()]

    def _analyze_use_to_make(self, sent: str):
        """«X использует A, B и C, чтобы создавать D и выделять E»
        -> (X, [A,B,C], [(создавать,D),(выделять,E)])."""
        m = _tp.USE_TO_MAKE_RE.search(sent)
        if not m:
            return None
        subj = _noun_of(_lemma(m.group(1).strip()))
        ingredients = self._split_enum(m.group(2).strip())
        acts_raw = m.group(3).strip()
        # перечисление действий: «создавать глюкозу и выделять кислород»
        actions = []
        for part in self._split_enum(acts_raw):
            actions.append(part)
        # каждый элемент — {verb: глагол, obj: объект}: ловим «глагол объект»
        acts = []
        for act_word in _tp.ENUM_SPLIT_RE.split(acts_raw):
            aw = act_word.strip()
            if not aw:
                continue
            ws = _lemma(aw).split()
            if len(ws) >= 2:
                acts.append((ws[0], _noun_of(" ".join(ws[1:]))))
            elif ws:
                acts.append((ws[0], ""))
        if subj and ingredients and acts:
            return subj, ingredients, acts
        return None

    # местоимения/служебные, не годящиеся в субъект действия
    _PRO_SUBJECTS = _tw._PRO_SUBJECTS
    # слова-меры перед объектом: «уровень кислорода» -> объект «кислород»
    _MEASURE_WORDS = _tw._MEASURE_WORDS

    _PRONOUN_GENDER = _tw._PRONOUN_GENDER

    def _gender_of(self, word: str):
        """Род существительного через pymorphy3 (или None)."""
        global _MORPH
        if _MORPH is None:
            return None
        try:
            p = _parse(word)
            return p[0].tag.gender if p else None
        except Exception:
            return None

    def _resolve_pronoun(self, sent: str, pron: str, obj: str):
        """Местоимение («он») -> ближайшее существительное того же рода в предложении.

        Ищет первое существительное (не объект действия), чей род совпадает с
        местоимением. Общий алгоритм анaфорического разрешения по роду.
        """
        need = self._PRONOUN_GENDER.get(pron)
        if not need:
            return None
        for w in self._words_in(sent):
            lw = _lemma(w)
            if lw in _SERVICE or lw in _INTENSIFIERS:
                continue
            if lw == obj or lw in self._PRO_SUBJECTS:
                continue
            if self._gender_of(lw) == need:
                return lw
        return None

    def _analyze_bind_verb(self, sent: str):
        """«X поддерживает Y», «X выделяет Y», «X содержит Y» -> (X, глагол, Y)."""
        for verb, rel in self._BIND_VERBS.items():
            root = verb[:-2] if verb.endswith(_VERB_INF_END) else verb
            pat = rf"\s*([а-яёА-ЯЁ\- ]+?)\s+{root}[а-яё]*\s+(.+?)[\.,]?\s*$"
            m = re.search(pat, sent)
            if not m:
                continue
            # субъект = последний токен перед глаголом (обычно подлежащее)
            subj_words = m.group(1).strip().split()
            subj = _lemma(subj_words[-1]) if subj_words else ""
            obj_chunk = _lemma(m.group(2).strip())
            ow = re.split(r"\s+", obj_chunk)
            while ow and ow[0] in self._MEASURE_WORDS:
                ow.pop(0)
            # объект = ПЕРВОЕ существительное группы (не последнее):
            # «поддерживает уровень кислорода в атмосфере» -> кислород.
            obj = ""
            for w in ow:
                lw = _lemma(w)
                if lw in _SERVICE or lw in _INTENSIFIERS \
                        or _is_adjective(lw):
                    continue
                obj = _noun_of(lw)
                break
            if subj in self._PRO_SUBJECTS:
                subj = self._resolve_pronoun(sent, subj, obj)
            if subj and obj:
                return subj, verb, rel, obj
        return None

    def _analyze_responsible(self, sent: str):
        """«за захват света отвечает хлорофилл» -> (действие, объект, субъект)."""
        m = _tp.RESPONSIBLE_RE.search(sent)
        if not m:
            return None
        resp_group = m.group(1).strip()   # «захват света»
        subj = _noun_of(_lemma(m.group(2).strip()))  # хлорофилл
        rws = [w for w in resp_group.split() if w.strip()]
        if not rws:
            return None
        action = _lemma(rws[0])            # «захват»
        obj = _noun_of(_lemma(" ".join(rws[1:]))) if len(rws) > 1 else ""
        if subj and action:
            return action, obj, subj
        return None

    def _tokens_with_morph(self, sent: str, keep_punct: bool = False):
        """Токены предложения с морфологией: лемма, ПОС, падеж, одушевлённость,
        имя-собственное (флаг proper).

        keep_punct=True сохраняет запятые/точки/тире как токены с pos=PUNCT —
        нужно анализаторам связок, чтобы видеть границу клаузы и отличать
        «деепричастие, подлежащее» от «деепричастие объект».
        """
        out = []
        pattern = r"[а-яёА-ЯЁ]+(?:-[а-яёА-ЯЁ]+)?"
        if keep_punct:
            pattern += r"|[,.!?;:—–]"
        for w in re.findall(pattern, sent):
            lw = _lemma(w)
            if keep_punct and not re.match(r"[а-яёА-ЯЁ]", w):
                out.append({"raw": w, "lemma": w, "pos": "PUNCT",
                            "case": None, "cases": None, "anim": None,
                            "proper": False})
                continue
            # ПОС, падеж, время и вид берутся у ФОРМЫ (raw), а не у леммы:
            # лемма глагола — инфинитив, и pymorphy честно отвечает INFN,
            # хотя в тексте стоит финитный глагол («подъехал» = VERB, past).
            # Ярлык эпизода и грамматика связок из-за леммы теряли время.
            pos = self._pos(w) or self._pos(lw) or ""
            case = None
            cases = None
            anim = None
            gender = None
            number = None
            readings = []
            # Имя собственное по НАПИСАНИЮ: слово с заглавной, которое стоит
            # не в начале предложения. Граммема *Name у pymorphy ненадёжна
            # (обычное «октамер» помечается Name, «Гэвин» — нет), поэтому
            # решает орфография, а не разбор.
            proper = bool(w[:1].isupper()) and bool(sent[:sent.find(w)]
                                                    .strip())
            if pos in ("NOUN", "NPRO", "ADJF", "ADJS", "PRTF", "PRTS", "COMP"):
                try:
                    parses = _parse(w)
                    p = parses[0]
                    # pymorphy возвращает GrammarTag-объект: сравнение с
                    # чужой граммемой (напр. "inf" у глагольного разбора)
                    # поднимает ValueError. Приводим к обычной строке
                    # сразу, чтобы падеж можно было безопасно сравнивать.
                    case = str(p.tag.case) if p.tag.case else None
                    anim = str(p.tag.animacy) if p.tag.animacy else None
                    # род и число ФОРМЫ (не леммы): нужны для согласования
                    # именной группы. У pluralia tantum рода нет — тогда
                    # согласуем только по числу.
                    gender = str(p.tag.gender) if p.tag.gender else None
                    number = str(p.tag.number) if p.tag.number else None
                    # ВСЕ разборы формы: одиночный разбор ошибается на
                    # омонимии («водяной» первым идёт как существительное,
                    # «воды» первым как родительный ед.), и согласование
                    # именной группы нельзя решать по первому.
                    readings = [{"pos": str(q.tag.POS) if q.tag.POS else None,
                                 "gender": str(q.tag.gender) if q.tag.gender
                                 else None,
                                 "number": str(q.tag.number) if q.tag.number
                                 else None,
                                 "case": str(q.tag.case) if q.tag.case
                                 else None,
                                 # Anum — счётное прилагательное («один»,
                                 # «второй»): числительное по граммеме,
                                 # а не по списку слов
                                 "anum": "Anum" in q.tag.grammemes,
                                 # Apro — местоименное прилагательное
                                 # («любой», «другой», «каждый»):
                                 # не понятие, решается граммемой
                                 "apro": "Apro" in q.tag.grammemes}
                                for q in parses]
                    # все падежные разборы формы: нужны, чтобы отличить
                    # омонимию им./вин. («в ядро») от предложного («в ядре»)
                    cases = {str(q.tag.case) for q in parses if q.tag.case}
                except Exception:
                    pass
            out.append({"raw": w, "lemma": lw, "pos": pos,
                       "case": case, "cases": cases, "anim": anim,
                       "gender": gender, "number": number,
                       "readings": readings,
                       "proper": proper,
                       "aspect": _aspect_of(w) if pos in ("VERB", "INFN",
                                                          "GRND", "PRTF",
                                                          "PRTS") else None,
                       "tense": _tense_of(w) if pos in ("VERB", "INFN") else None})
        # Согласование имён: если перед существительным стоит определение,
        # выбираем у существительного разбор, согласованный с ним, а не
        # первый по весу словаря. Иначе «водяной пар» даёт лемму «пара»
        # (первый разбор «пар» — родительный от «пара», вес 0,92).
        # Грамматика, не списки слов; результат меняется только там, где
        # первый разбор противоречил согласованию.
        for i in range(1, len(out)):
            head_tok, mod_tok = out[i], out[i - 1]
            if head_tok.get("pos") not in ("NOUN", "PROPN", "NPRO"):
                continue
            if not self.is_modifier(mod_tok):
                continue
            chosen = self._choose_reading(head_tok, mod_tok)
            if not chosen:
                continue
            head_tok["case"] = chosen.get("case")
            head_tok["gender"] = chosen.get("gender")
            head_tok["number"] = chosen.get("number")
            lemma = _lemma_by(head_tok.get("raw") or "", chosen)
            if lemma:
                head_tok["lemma"] = lemma
        # Согласование с ГЛАГОЛОМ: слово перед финитным глаголом в начале
        # клаузы — подлежащее, значит именительный падеж. Без этого «Пар
        # содержится в воздухе» даёт «пара» (первый разбор «пар» — gent
        # от «пара», вес 0,92), и в базу попадает мусорное понятие.
        # Правило грамматическое (позиция), не список слов.
        for i, tok in enumerate(out):
            if tok.get("pos") not in ("NOUN", "PROPN", "NPRO"):
                continue
            nxt = out[i + 1] if i + 1 < len(out) else None
            if not nxt or nxt.get("pos") not in ("VERB", "INFN"):
                continue
            # слева — граница клаузы (начало/запятая/предлог): слово главное
            prev = out[i - 1] if i else None
            if prev is not None and prev.get("pos") not in ("PUNCT", "CONJ"):
                continue
            fix = _nominative(tok.get("raw") or "")
            if fix:
                tok["lemma"], tok["case"] = fix, "nomn"
        return out

    # ── именная группа на уровне ФОРМЫ (решения Виктора, пп. 2–4) ──

    _ADJ_POS = ("ADJF", "ADJS", "PRTF", "PRTS", "COMP")
    _NP_STOP_POS = ("VERB", "INFN", "GRND", "PRED", "CONJ", "PREP", "PRCL",
                    "INTJ", "NUMR")

    @staticmethod
    def _readings(tok):
        """Все разборы токена (pos/род/число/падеж); пустой список — нет."""
        if not tok:
            return []
        got = tok.get("readings")
        if got:
            return got
        # запасной путь: разбор восстановлен по первому чтению токена
        if tok.get("pos"):
            return [{"pos": tok.get("pos"), "gender": tok.get("gender"),
                     "number": tok.get("number"), "case": tok.get("case")}]
        return []

    @classmethod
    def _choose_reading(cls, head_tok, mod_tok):
        """Выбрать разбор головы по согласованию с определением СЛЕВА.

        Зачем: pymorphy ошибается на омонимии, и первый разбор бывает чужим.
        «водяной пар» → первым у «пар» стоит родительный от «пара» (вес 0,92),
        а верный именительный «пар» — вторым (0,03). Из-за этого связь
        получалась `пара LOCATED_IN воздух` вместо `пар`.

        Согласование с определением решает без списков слов: «водяной»
        (masc, nomn) отсекает «пара» (femn, gent) и оставляет «пар».

        Возвращает разбор-словарь или None, если согласованного нет.
        """
        if not head_tok or not mod_tok:
            return None
        head_rs = cls._readings(head_tok)
        mod_rs = cls._readings(mod_tok)
        if not head_rs or not mod_rs:
            return None
        for h in head_rs:
            if h.get("pos") not in ("NOUN", "PROPN", "NPRO"):
                continue
            for m in mod_rs:
                if m.get("pos") not in cls._ADJ_POS:
                    continue
                if not cls._pair_agrees(h, m):
                    continue
                # падеж тоже: определение и голова стоят в одном падеже
                hc, mc = h.get("case"), m.get("case")
                if hc and mc and hc != mc:
                    continue
                return h
        return None

    @classmethod
    def _pair_agrees(cls, head_r, mod_r) -> bool:
        """Согласуется ли ОДНА пара разборов по числу и роду.

        * разные числа (ед. vs мн.) — нет;
        * оба ед. ч., род известен у обоих и разный — нет;
        * у pluralia tantum рода нет (или число мн.) — согласуем только по
          числу, отсутствие рода расхождением НЕ считаем (Виктор: pluralia
          tantum не трогать).
        """
        hn, mn = head_r.get("number"), mod_r.get("number")
        if hn and mn and hn != mn:
            return False
        if hn == "sing" and mn == "sing":
            hg, mg = head_r.get("gender"), mod_r.get("gender")
            if hg and mg and hg != mg:
                return False
        return True

    @classmethod
    def agrees(cls, head, mod) -> bool:
        """Согласуется ли модификатор с головой по роду и числу (на ФОРМЕ).

        Грамматика, а не списки слов, и на МНОЖЕСТВЕ разборов: у омонимичной
        формы верный разбор не всегда первый («водяной» — существительное
        первым, а в «водяной смерч» это прилагательное; «воды» первым идёт
        родительным ед., а в «пресные воды» это именительный мн.). Поэтому
        группа принимается, если СУЩЕСТВУЕТ согласованная пара разборов.
        """
        if not head or not mod:
            return False
        head_rs = cls._readings(head)
        mod_rs = cls._readings(mod)
        if not head_rs or not mod_rs:
            return False
        # модификатор должен быть признаком хотя бы в одном разборе
        adjs = [r for r in mod_rs if r.get("pos") in cls._ADJ_POS] or mod_rs
        nouns = [r for r in head_rs
                 if r.get("pos") in ("NOUN", "PROPN", "NPRO")] or head_rs
        for h in nouns:
            for m in adjs:
                if cls._pair_agrees(h, m):
                    return True
        return False

    @classmethod
    def is_modifier(cls, tok) -> bool:
        """Годится ли токен в определение перед головой (в ЛЮБОМ разборе)."""
        if not tok:
            return False
        return any(r.get("pos") in cls._ADJ_POS for r in cls._readings(tok))

    def noun_group(self, tokens, head_index: int):
        """Полная именная группа вокруг головы: (начало, конец, строка).

        Слева жадно берём согласованные прилагательные/причастия (только
        вплотную к голове, согласование проверяется по ФОРМЕ); справа —
        родительный зависимый (существительное в `gent`), потому что
        «область применения» — одно понятие, а не два. На несогласованном
        слове слева останавливаемся: «общий минерализация» так и остаётся
        огрызком, и его честно отбраковывает `_arg_ok`.
        """
        if not tokens or head_index is None or not (0 <= head_index < len(tokens)):
            return None
        head = tokens[head_index]
        left = head_index
        while left - 1 >= 0:
            prev = tokens[left - 1]
            # определение: слово, которое в КАКОМ-ТО разборе прилагательное
            # («водяной смерч», «пресные воды»); согласование — по форме
            if not self.is_modifier(prev):
                break
            if not self.agrees(head, prev):
                break
            left -= 1
        right = head_index
        if head_index + 1 < len(tokens):
            nxt = tokens[head_index + 1]
            genitive = any(r.get("case") == "gent"
                           for r in self._readings(nxt))
            can_be_noun = any(r.get("pos") in ("NOUN", "NPRO")
                              for r in self._readings(nxt))
            # родительный зависимый — часть того же понятия
            # («область применения», «плотность воздуха»)
            if can_be_noun and genitive:
                right = head_index + 1
        words = [t["lemma"] for t in tokens[left:right + 1]
                 if t.get("lemma") and t.get("pos") not in ("PUNCT",)]
        if not words:
            return None
        return left, right, " ".join(words)

    def head_index(self, tokens) -> int:
        """Индекс головы именной группы (по МНОЖЕСТВУ разборов).

        Голова — первое слово, которое НЕ МОЖЕТ быть определением, то есть
        ни в одном разборе не прилагательное/причастие. «водяной» имеет
        разбор ADJF, поэтому головой становится «смерч», а не «водяной».
        Наречие/пунктуация пропускаются как признаки. -1 — головы нет.
        """
        for i, t in enumerate(tokens):
            pos = t.get("pos")
            if pos in ("PUNCT", "ADVB", None, ""):
                continue
            if self.is_modifier(t):
                # может быть прилагательным — это определение, не голова
                if any(r.get("pos") in ("NOUN", "PROPN", "NPRO")
                       for r in self._readings(t)) and i == len(tokens) - 1 \
                        and not any(self.is_modifier(x)
                                    for x in tokens[i + 1:]):
                    # единственное слово и оно может быть существительным —
                    # без правого соседа-существительного считаем головой
                    return i
                continue
            if pos in ("NOUN", "PROPN", "NPRO"):
                return i
            return -1
        # все слова — определения: головы нет
        return -1

    def full_noun_group(self, phrase) -> str:
        """Полная именная группа из ФОРМЫ фразы (п. 4 решений Виктора).

        Аргументом связи делается голова вместе с согласованными
        прилагательными и родительным зависимым: «область применения», а не
        «применение» и не «область». Несогласованные куски отбрасываются.
        """
        if isinstance(phrase, str):
            tokens = self._tokens_with_morph(phrase)
        else:
            tokens = list(phrase or [])
        tokens = [t for t in tokens if t.get("pos") != "PUNCT"]
        if not tokens:
            return ""
        idx = self.head_index(tokens)
        if idx < 0:
            return ""
        group = self.noun_group(tokens, idx)
        return group[2] if group else ""

    @staticmethod
    def _is_gerund_token(tok) -> bool:
        """Деепричастие ли это (по форме, а не по лемме).

        pymorphy часто даёт деепричастию лемму инфинитива и POS=INFN
        («дорисовывая» -> «дорисовывать»/INFN), поэтому смотрим окончание
        исходной формы. Инфинитивы оканчиваются на -ть/-ти/-чь.
        """
        if tok["pos"] == "GRND":
            return True
        if tok["pos"] != "INFN":
            return False
        raw = tok["raw"].lower()
        if raw.endswith(_INFINITIVE_ENDINGS):
            return False
        return raw.endswith(_GERUND_ENDINGS)

    def _is_gerund_object(self, toks, start: int, idx: int) -> bool:
        """Существительное — прямой объект деепричастного оборота?

        «…дорисовывая яркие детали и стирая серость»: «детали» и «серость»
        зависят от деепричастий, а не являются подлежащим главного глагола.
        Деепричастие наследует подлежащее главной клаузы, поэтому его объект
        нельзя делать источником причинной связи.
        """
        j = idx - 1
        while j >= start and toks[j]["pos"].startswith(("ADJ", "ADV", "NUM")):
            j -= 1
        if j < start or not self._is_gerund_token(toks[j]):
            return False
        # между деепричастием и существительным не должно быть другого
        # существительного: иначе это уже следующий участник клаузы
        return not any(t["pos"] == "NOUN" for t in toks[j + 1:idx])

    def _is_gerund_comma(self, toks, idx: int) -> bool:
        """Запятая обрамляет деепричастный оборот, а не режет клаузу.

        «Память, дорисовывая детали, вызывает…»: обе запятые принадлежат
        обороту, подлежащее «Память» стоит до него и не должно отрезаться.
        """
        if idx < 0 or idx >= len(toks):
            return False
        if toks[idx]["pos"] != "PUNCT" or toks[idx]["raw"] != ",":
            return False
        n = idx + 1
        while n < len(toks) and toks[n]["pos"] == "PUNCT":
            n += 1
        if n < len(toks) and self._is_gerund_token(toks[n]):
            return True
        p = idx - 1
        while p >= 0 and toks[p]["pos"] == "PUNCT":
            p -= 1
        return (p >= 0 and toks[p]["pos"] == "NOUN"
                and self._is_gerund_object(toks, 0, p))

    def _is_direction_object(self, toks, idx):
        """Объект введён предлогом «в/на» и стоит в винительном падеже —
        это направление («куда?»), а не место/часть («где?»).

        «заготовка входила в паз» (куда?) не даёт заготовка HAS_PART паз.
        Прилагательные между предлогом и существительным пропускаем
        («в дубовый паз»).

        Омонимию им./вин. («в ядро»: pymorphy может дать nomn первым)
        разрешает предлог: с «в/на» именительный невозможен, поэтому если
        у формы НЕТ предложного разбора («в ядре» = loct), это направление.
        """
        if idx is None or idx < 0 or idx >= len(toks):
            return False
        j = idx - 1
        while j >= 0 and toks[j]["pos"].startswith("ADJ"):
            j -= 1
        if j < 0:
            return False
        cases = toks[idx].get("cases")
        if cases is None:  # морфология недоступна — только явный винительный
            return (toks[idx]["case"] == "accs"
                    and toks[j]["lemma"] in link_verbs.DIRECTION_PREPS)
        return link_verbs.is_direction_phrase(toks[j]["lemma"], cases)

    #: УЗКИЙ НАБОР РАМОК с минимальным синтаксисом (решение Виктора, 4.7):
    #: подлежащее по ИМ. падежу своей клаузы, дополнение по управлению
    #: глагола (падеж + предлог), полная именная группа с зависимым
    #: родительным. Глагол -> (падеж, обязательные предлоги).
    _SYNTAX_FRAMES = _tw._SYNTAX_FRAMES

    _SCIENCE_LINK_VERBS = _tw._SCIENCE_LINK_VERBS

    def _analyze_link_verb(self, sent: str):
        """Служебная связка «X [глагол] Y» -> (субъект, объект, тип_синапса, направление).

        Связка НЕ создаёт карточку-действие (в отличие от обычных глаголов):
        только синапс между участниками. Неоднозначность решается ЛОКАЛЬНО:
          - «происходит» — связка происхождения, только если есть предлог от/из;
          - «вызывает» с одушевлённым объектом (вин. падеж) — обычное действие.
        """
        toks = self._tokens_with_morph(sent, keep_punct=True)
        for i, t in enumerate(toks):
            if t["pos"] not in ("VERB", "INFN", "GRND", "PRTF", "PRTS"):
                continue
            lemma = t["lemma"]
            if not link_verbs.is_link_verb(lemma):
                continue
            # «происходит»: связка только с предлогом от/из/с/со рядом
            if link_verbs.is_origin_verb(lemma):
                tail = " ".join(x["lemma"] for x in toks[i+1:i+5])
                if not any(p in tail.split() for p in _ORIGIN_PREPS):
                    continue
            obj_case = link_verbs.link_obj_case(lemma)
            direction = link_verbs.link_direction(lemma)
            rel = link_verbs.link_type(lemma)
            # Единственная неоднозначная связка — «превращаться»:
            # «превращаться чем» -> CAUSES (ablt) и «превращаться в» ->
            # TRANSFORMS_TO (accs). Выбор — по предлогу в тексте,
            # а не по порядку в таблице (аудит 19.12.2026).
            if rel is None and link_verbs.is_link_verb(lemma):
                has_in = any(
                    toks[j]["lemma"] in _DIRECTION_PREPS or
                    (j + 1 < len(toks)
                     and toks[j + 1]["lemma"] in _DIRECTION_PREPS)
                    for j in range(i + 1, min(i + 6, len(toks))))
                fr = link_verbs.TABLE.get_frame(
                    lemma, obj_case="accs" if has_in else None,
                    prep_phrase=has_in)
                if fr is not None:
                    rel, obj_case, direction = (
                        fr.rel, fr.obj_case, fr.direction)
            # ── УЗКИЙ НАБОР РАМОК: участники берутся СИНТАКСИСОМ ──────
            # Решение Виктора (4.7): для «состоит из», «содержит», «вызывает»,
            # «приводит к», «зависит от», «находится в», «усиливает» подлежащее
            # определяется по ИМ. падежу в СВОЕЙ клаузе, дополнение — по
            # управлению глагола (падеж + предлог), причём обе стороны — полные
            # именные группы. Если синтаксис не дал пары, это НЕ повод брать
            # «слово рядом»: пропускаем (лучше без связи, чем ложная).
            syn = self._SYNTAX_FRAMES.get(lemma)
            if syn is not None:
                case, preps = syn
                # сначала дополнение по управлению глагола, потом подлежащее:
                # объект не должен быть взят подлежащим при омонимии падежа
                obj_i = syntax_uvod.object_of(toks, i, case, preps)
                subj_i = syntax_uvod.subject_of(toks, i, avoid=obj_i)
                if subj_i is None or obj_i is None or obj_i <= subj_i:
                    continue
                subj_group = syntax_uvod.noun_group(toks, subj_i)
                obj_group = syntax_uvod.noun_group(toks, obj_i)
                subj_lemmas = syntax_uvod.group_lemmas(toks, subj_group)
                obj_lemmas = syntax_uvod.group_lemmas(toks, obj_group)
                if not subj_lemmas or not obj_lemmas:
                    continue
                # Участник связи — ГОЛОВА полной именной группы, а не вся группа.
                # Полнота группы нужна, чтобы найти ПРАВИЛЬНУЮ голову (без неё
                # ведущим становилось прилагательное: «вечный мерзлота»), но в
                # базу идёт понятие: «айсберг HAS_PART пузырёк», «мерзлота
                # HAS_PART порода». Многословное имя («головной боль») ломает
                # чтение базы: вопрос «что вызывает боль» перестаёт находить
                # связь. Зависимые слова не выбрасываются — они видны в улике.
                subj = syntax_uvod.group_head(toks, subj_group) or subj_lemmas[0]
                obj = syntax_uvod.group_head(toks, obj_group) or obj_lemmas[-1]
                # полная группа — в описание текущей улики (данные, не код)
                self.cur_group_note = (
                    syntax_uvod.group_phrase(toks, subj_group),
                    syntax_uvod.group_phrase(toks, obj_group))
                if obj in _SKIP_OBJECT_PREPS:
                    continue
                if link_verbs.anim_suppresses_link(lemma, False, case):
                    continue
                return subj, obj, rel, direction
            # Глаголы LOCATED_IN / MADE_FROM / DEPENDS_ON / HAS_PROPERTY и «это»
            # разбираются своими анализаторами (_analyze_locative / _made_from /
            # _depends_on / _can_do / _definition) — не дублируем их здесь, иначе
            # после перехода на таблицу рамок получим двойные/конкурирующие связи.
            if rel in ("LOCATED_IN", "MADE_FROM", "DEPENDS_ON", "HAS_PROPERTY"):
                continue
            # научные связки («способствует», «коррелирует с», «проявляется в»)
            # разбирает отдельный анализатор _analyze_science_link
            if lemma in self._SCIENCE_LINK_VERBS:
                continue
            # Субъект — первое существительное-именительное СВОЕЙ клаузы, а не всего
            # предложения: в «...потому что вера в лечение запускает...» связка
            # «запускает» имеет подлежащее «вера», а не «эффект» из главной клаузы.
            # Граница клаузы — запятая или подчинительный союз слева от глагола.
            start = 0
            for j in range(i - 1, -1, -1):
                if (toks[j]["lemma"] in _CLAUSE_BOUNDARIES
                        and not self._is_gerund_comma(toks, j)):
                    start = j + 1
                    break
            # ВСТАВКА В ТИРЕ: «Нарушение доверия — например, сокрытие … —
            # усиливает тревожность». Внутри вставки свои подлежащие, а настоящий
            # субъект глагола стоит ДО открывающего тире. Если клауза
            # начинается после тире, идём к его паре и берём подлежащее оттуда
            # («запускает» — от «нарушение», а не от «сокрытие»).
            # Тире может быть не ближайшей границей (между ним и глаголом
            # стоит «, например»), поэтому смотрим левее до первого тире.
            if start > 0:
                for j in range(start - 1, max(-1, start - 12), -1):
                    if toks[j]["lemma"] in ("—", "–") and j != i:
                        for k2 in range(j - 1, -1, -1):
                            if toks[k2]["lemma"] in ("—", "–") or toks[k2].get("pos") == "PUNCT":
                                start = k2 + 1
                                break
                        else:
                            start = 0
                        break
            # Анафора: если в клаузе перед глаголом есть местоимение-ПОДЛЕЖАЩЕЕ
            # (в им. падеже: «он поддерживает уровень кислорода») — реальный
            # субъект — антецедент (фотосинтез), связка его не разрешает.
            # Притяжательное «их» (род. «их тела состоят…») — НЕ подлежащее и
            # связке не мешает.
            if any(tt["pos"] == "NPRO" and tt["case"] == "nomn"
                   for tt in toks[start:i]):
                continue
            subj = None
            for k, tt in enumerate(toks[start:i], start):
                if (tt["pos"] == "NOUN" and tt["case"] == "nomn"
                        and not self._is_gerund_object(toks, start, k)):
                    subj = tt["lemma"]
                    break
            if not subj:
                # Омонимия им./вин. у среднего рода («нарушение» — accs в разборе,
                # но форма — именительный). Слово допускает именительный → берём,
                # если перед ним в клаузе нет предлога и нет другого кандидата.
                for k, tt in enumerate(toks[start:i], start):
                    if (tt["pos"] == "NOUN"
                            and not self._is_gerund_object(toks, start, k)
                            and self._accepts_case(tt["raw"], "nomn")):
                        prev = toks[k - 1] if k > 0 else None
                        if prev is not None and prev.get("pos") == "PREP":
                            continue
                        subj = tt["lemma"]
                        break
            # Именительный-омоним (ср.род -ие) может стоять РАНЬШЕ другого
            # именительного: «НАРУШЕНИЕ доверия … — усиливает…» (нарушение —
            # accs в разборе). Если левее найденного subj есть существительное,
            # допускающее именительный — это и есть подлежащее.
            if subj:
                for k, tt in enumerate(toks[start:i], start):
                    if tt["lemma"] == subj:
                        break
                    if (tt["pos"] == "NOUN"
                            and not self._is_gerund_object(toks, start, k)
                            and self._accepts_case(tt["raw"], "nomn")):
                        prev = toks[k - 1] if k > 0 else None
                        if prev is not None and prev.get("pos") == "PREP":
                            continue
                        subj = tt["lemma"]
                        break
            if not subj:
                # несклоняемые/в начале предложения («плацебо»->gent): берём первое
                # существительное клаузы как подлежащее, но не объект деепричастия.
                # НО: существительное в косвенном падеже (особенно после
                # предлога — «при наличии», «в процессе») подлежащим быть не
                # может: «…но при наличии барьеров это может нарушаться и
                # требовать проверки» давало ложное наличие REQUIRES проверка.
                # Берём только именительный (nomn) либо несклоняемые слова, у
                # которых pymorphy не определил падеж (case None).
                for k, tt in enumerate(toks[start:i], start):
                    if (tt["pos"] == "NOUN"
                            and tt.get("case") in ("nomn", None)
                            and not self._is_gerund_object(toks, start, k)):
                        subj = tt["lemma"]
                        break
            # Подлежащего в СВОЕЙ клаузе нет (безличное «требовать
            # проверки», «может нарушаться и требовать...»). Брать
            # существительное из ЧУЖОЙ клаузы нельзя: «что РОСТ частоты
            # ускоряет…, но … требовать проверки» давало ложное
            # рост частота REQUIRES проверка. Лучше без связи, чем ложная.
            # объект — для превращения «X превращает A в B» цель = сущ. после предлога
            # «в»/«во»; для остальных — первый существительный в нужном падеже справа.
            obj = None
            obj_idx = None
            if rel == "TRANSFORMS_TO":
                for j in range(i + 1, len(toks)):
                    if toks[j]["lemma"] in _DIRECTION_PREPS:
                        # Явный маркер превращения — ПЕРЕХОДНАЯ рамка
                        # «X превращает A в B»: между глаголом и «в» стоит
                        # прямой объект. Возвратное/непереходное
                        # «X превращается в Y» (объекта нет) часто метафора
                        # («прошлое превращается в опору»), поэтому без
                        # объекта не учим. Местоимение («превращает их в пар»)
                        # объектом не считаем — как и раньше.
                        if not any(toks[k]["pos"] == "NOUN"
                                   for k in range(i + 1, j)):
                            break
                        for k in range(j + 1, len(toks)):
                            if toks[k]["pos"] == "NOUN":
                                obj = toks[k]["lemma"]
                                obj_idx = k
                                break
                        break
            else:
                for j in range(i + 1, len(toks)):
                    tt = toks[j]
                    if tt["pos"] != "NOUN":
                        continue
                    ok_case = (obj_case is None or tt["case"] == obj_case
                               or (obj_case == "accs" and tt["case"] in ("nomn", "gent")))
                    if ok_case and tt["lemma"] != subj:
                        obj = tt["lemma"]
                        obj_idx = j
                        break
            if not subj or not obj:
                continue
            # СТОРОЖ: объект из именных причинных существительных
            # («причина», «следствие», «результат», «последствие») — это НЕ
            # IS_A и не другая связка общей рамки: разбирается своим
            # анализатором _analyze_cause_noun («курение является причиной
            # рака» → курение CAUSES рак, а не курение IS_A причина).
            if rel == "IS_A" and _lemma(obj) in {
                    _lemma(x) for x in self._CAUSE_NOUNS + self._EFFECT_NOUNS}:
                continue
            # «в/на + винительный» — направление, а не часть:
            # «заготовка входила в паз» (куда?) не даёт HAS_PART.
            if rel == "HAS_PART" and self._is_direction_object(toks, obj_idx):
                continue
            # одушевлённый объект снимает связку (обычное действие)
            obj_anim = False
            for j in range(i + 1, len(toks)):
                if toks[j]["pos"] == "NOUN" and toks[j]["lemma"] == obj:
                    obj_anim = toks[j]["anim"] == "anim"
                    break
            if link_verbs.anim_suppresses_link(lemma, obj_anim, obj_case):
                continue
            return subj, obj, rel, direction
        return None

    # ── ЛОКАТИВНАЯ СВЯЗКА: «в МЕСТЕ есть/хранится СОДЕРЖИМОЕ» ────────
    def _analyze_locative(self, sent: str):
        """Локативная конструкция: содержимое LOCATED_IN место.
        Поддерживаются оба порядка:
        1. «[в/внутри/на] МЕСТО [хранится/есть/...] СОДЕРЖИМОЕ» (место ПЕРЕД глаголом)
        2. «СОДЕРЖИМОЕ [хранится/есть/...] [в/на] МЕСТО» (место ПОСЛЕ глагола)
        -> (место, содержимое)."""
        toks = self._tokens_with_morph(sent)
        for i, t in enumerate(toks):
            if t["pos"] not in ("VERB", "INFN", "GRND", "PRTF", "PRTS"):
                continue
            lemma = t["lemma"]
            if lemma not in _LOCATIVE_VERBS:
                continue
            # Порядок 1: место ПЕРЕД глаголом («в ядре хранится информация»)
            place_before = None
            for j in range(i - 1, -1, -1):
                if toks[j]["pos"] == "NOUN":
                    if j > 0 and toks[j - 1]["lemma"] in _LOCATIVE_PREPS:
                        place_before = toks[j]["lemma"]
                    elif j + 1 < i and toks[j + 1]["lemma"] in _LOCATIVE_PREPS:
                        place_before = toks[j]["lemma"]
                    if place_before:
                        break
            # Порядок 2: место ПОСЛЕ глагола («информация хранится в ядре»)
            # Ищем сущ. с предлогом «в/на» слева (пропуская прилагательные)
            place_after = None
            for j in range(i + 1, len(toks)):
                if toks[j]["pos"] == "NOUN":
                    # ищем предлог «в/на» где-то слева от сущ. (пропуская ADJF)
                    for k in range(j - 1, max(i, j - 4), -1):
                        if toks[k]["lemma"] in _LOCATIVE_PREPS:
                            place_after = toks[j]["lemma"]
                            break
                        if not toks[k]["pos"].startswith("ADJ"):  # не прилагательное — стоп
                            break
                    if place_after:
                        break
            # Содержимое: зависит от порядка
            content = None
            if place_before:
                # Порядок 1: содержимое ПОСЛЕ глагола (последнее сущ.).
                # НО для пассива («ДНК упакована в хроматин») содержимое —
                # ПОДЛЕЖАЩЕЕ перед глаголом; место — с предлогом после.
                if t["pos"] == "PRTS":
                    for j in range(i - 1, -1, -1):
                        if toks[j]["pos"] == "NOUN":
                            content = toks[j]["lemma"]
                            break
                else:
                    for j in range(i + 1, len(toks)):
                        if toks[j]["pos"] == "NOUN":
                            content = toks[j]["lemma"]
            elif place_after:
                # Порядок 2: содержимое ПЕРЕД глаголом (подлежащее)
                for j in range(i - 1, -1, -1):
                    if toks[j]["pos"] == "NOUN":
                        content = toks[j]["lemma"]
                        break
            # Выбор: если место найдено в любом порядке — используем его
            place = place_before or place_after
            if not place or _lemma(place) in _LOCATIVE_SKIP_PLACE:
                continue
            if not content or content == place:
                continue
            return place, content
        return None

    def _teach_locative(self, place, content, stats):
        """«в ядре хранится информация»: содержимое LOCATED_IN место
        (место-вместилище содержит содержимое). Для вопроса «где хранится X».
        Отдельный тип LOCATED_IN, НЕ REQUIRES: REQUIRES — необходимость
        («для X нужны A»), LOCATED_IN — локатив. Направление содержимое -> место."""
        self.writer.cur_pattern = "locative"
        # Леммы приходят УЖЕ готовыми из токенов, где разбор выбран по
        # согласованию с определением («водяной пар» → «пар»). Повторный
        # вызов _lemma() без контекста откатил бы его назад в «пара»
        # (первый разбор «пар» — родительный от «пара»), поэтому здесь
        # слова только чистим, но не пере-лемматизируем (№5).
        place = (place or "").strip().lower()
        content = (content or "").strip().lower()
        self.writer.add_entity(place, {"kind": "entity"}, parent=None)
        self.writer.add_entity(content, {"kind": "entity"}, parent=None)
        self._link_located_in(content, place)
        stats["entities"] += 2

    # ── НАУЧНЫЕ СВЯЗКИ (общие русские рамки научного текста) ─────
    # Служебные рамки Pass 2, которых нет в link_verbs (инверсия, перечисление,
    # пассивный разворот, «необходимо для», «зависит от»). Не хардкод знаний:
    # только грамматика. Все новые связи ложатся в существующие типы REL.
    _NAUKA_PASSIVE = _tw._NAUKA_PASSIVE
    _NAUKA_REQUIRE_PREDS = _tw._NAUKA_REQUIRE_PREDS
    _NAUKA_MADE_FROM = _tw._NAUKA_MADE_FROM
    _CAUSE_NOUNS = _tw._CAUSE_NOUNS
    _EFFECT_NOUNS = _tw._EFFECT_NOUNS

    def _noun_chain_lead(self, chunk: str):
        """Главное существительное фрагмента: убираем меры-слова и прилагательные,
        берём первое существительное («уровень доверия» -> доверие)."""
        ws = _WORD_RE.findall(_lemma(chunk))
        for w in ws:
            lw = _lemma(w)
            if lw in _SERVICE or lw in _INTENSIFIERS or lw in self._MEASURE_WORDS:
                continue
            if _is_adjective(lw):
                continue
            return _noun_of(lw)
        return _noun_of(_lemma(chunk))

    def _analyze_influenced_by(self, sent: str):
        """Инверсия влияния: «На X (напрямую) влияют A, B и C»
        -> A CAUSES X, B CAUSES X, C CAUSES X. Объект — сущ. после «на»
        ДО глагола; источники — перечисление ПОСЛЕ глагола."""
        sent = sent.lower()
        m = _tp.INFLUENCED_BY_RE.search(sent)
        if not m:
            return None
        target = self._noun_chain_lead(m.group(1).strip())
        sources = [self._noun_chain_lead(p) for p in self._enum_segments(m.group(2).strip())]
        sources = [s for s in sources if s and s != target]
        if not target or not sources:
            return None
        return target, sources

    def _teach_influenced_by(self, target, sources, stats):
        self.writer.cur_pattern = "influenced_by"
        for s in sources:
            self.writer.add_entity(s, {"kind": "entity"}, parent=None)
            self._link_causes(s, target)
        self.writer.add_entity(target, {"kind": "entity"}, parent=None)
        stats["entities"] += 1 + len(sources)

    def _analyze_depends_on(self, sent: str):
        """«X зависит от A, B и C» -> X DEPENDS_ON A, X DEPENDS_ON B, ...

        Правильное направление: зависит ЯВЛЕНИЕ X, а от факторов A,B,C.
        Раньше тут ошибочно писалось «A CAUSES X» (перевёрнуто и не та
        связь — разметка Виктора, причина D).
        """
        sent = sent.lower()
        m = _tp.DEPENDS_ON_RE.search(sent)
        if not m:
            return None
        target = self._noun_chain_lead(m.group(1).strip())
        factors = [self._noun_chain_lead(p) for p in self._enum_segments(m.group(2).strip())]
        factors = [f for f in factors if f and f != target]
        if not target or not factors:
            return None
        return target, factors

    def _teach_depends_on(self, target, factors, stats):
        self.writer.cur_pattern = "depends_on"
        # общую голову дотягиваем родительным из клаузы («сила»->«сила тока», F)
        target = self._expand_truncated_head(target)
        self.writer.add_entity(target, {"kind": "entity"}, parent=None)
        for f in factors:
            f = self._expand_truncated_head(f)
            self.writer.add_entity(f, {"kind": "entity"}, parent=None)
            # target ЗАВИСИТ ОТ фактора: направление target -> factor,
            # связь DEPENDS_ON (не CAUSES — это была ошибка, причина D).
            self._link(target, f, "DEPENDS_ON")
        stats["entities"] += 1 + len(factors)

    def _analyze_requires_list(self, sent: str):
        """«для X необходимы A, B и C» -> X REQUIRES A, X REQUIRES B, X REQUIRES C.
        Закрывает вопрос «Что необходимо для X?»."""
        sent = sent.lower()
        m = re.search(_tp.REQUIRES_LIST_FMT % "|".join(self._NAUKA_REQUIRE_PREDS), sent)
        if not m:
            return None
        target = self._noun_chain_lead(m.group(1).strip())
        items = [self._noun_chain_lead(p) for p in self._enum_segments(m.group(2).strip())]
        items = [it for it in items if it and it != target]
        if not target or not items:
            return None
        return target, items

    def _teach_requires_list(self, target, items, stats):
        self.writer.cur_pattern = "requires_list"
        self.writer.add_entity(target, {"kind": "entity"}, parent=None)
        for it in items:
            self.writer.add_entity(it, {"kind": "entity"}, parent=None)
            self._link_requires(target, it)
        stats["entities"] += 1 + len(items)

    def _analyze_passive_cause(self, sent: str):
        """Пассивная причина: «Y обусловлено/вызвано/порождено X»
        -> X CAUSES Y (разворот: источник в творительном, субъект до глагола).
        Закрывает «движение плит обусловлено конвективными потоками»."""
        sent = sent.lower()
        m = re.search(_tp.PASSIVE_CAUSE_FMT % "|".join(self._NAUKA_PASSIVE), sent)
        if not m:
            return None
        target = self._noun_chain_lead(m.group(1).strip())
        source = self._noun_chain_lead(m.group(3).strip())
        if not target or not source or source == target:
            return None
        return source, target

    def _teach_passive_cause(self, source, target, stats):
        self.writer.cur_pattern = "passive_cause"
        self.writer.add_entity(source, {"kind": "entity"}, parent=None)
        self.writer.add_entity(target, {"kind": "entity"}, parent=None)
        self._link_causes(source, target)
        stats["entities"] += 2

    # ── ИМЕННЫЕ ПРИЧИННЫЕ СВЯЗКИ: «X является причиной Y» ──────────
    # «X является причиной Y» → CAUSES (X → Y).
    # «X является следствием/результатом/последствием Y» → CAUSES (Y → X).
    # Именные группы разбираются ДО общей рамки «являться + твор. → IS_A»
    # (иначе вырожденное «курение IS_A причина», см. ШАГ 0 задания).
    def _analyze_cause_noun(self, sent: str):
        """Именная причина: «X является причиной/следствием Y».

        Возвращает (источник, цель) — направление уже развёрнуто так, что
        источник ПРИЧИНА. Без объекта («X является причиной») — None.
        """
        sent_l = sent.lower()
        # сначала обратная связка (следствие/результат/последствие):
        # формулировки не пересекаются с «причиной», но порядок важен
        bases = "|".join(b.rstrip("аяоеёиы") for b in self._EFFECT_NOUNS)
        m = re.search(_tp.EFFECT_NOUN_FMT % bases, sent_l)
        if m:
            subj = self._noun_chain_lead(m.group(1).strip())
            obj = self._noun_chain_lead(m.group(3).strip())
            if not subj or not obj or subj == obj:
                return None
            return obj, subj          # X — следствие Y ⇒ Y CAUSES X
        bases = "|".join(b.rstrip("аяоеёиы") for b in self._CAUSE_NOUNS)
        m = re.search(_tp.CAUSE_NOUN_FMT % bases, sent_l)
        if m:
            subj = self._noun_chain_lead(m.group(1).strip())
            obj = self._noun_chain_lead(m.group(3).strip())
            if not subj or not obj or subj == obj:
                return None
            return subj, obj
        return None

    # ── СЛЕДОВАНИЕ: «X следует из Y» / «Из Y следует X» → DEPENDS_ON ──
    # НЕ CAUSES: причинность не утверждаем (прецедент «коррелирует с»).
    # Сторож: только с предлогом «из» — «следует отметить/учитывать»
    # (модальность) рёбер не даёт.
    def _analyze_follows_from(self, sent: str):
        """«X следует из Y» → (X, Y); «Из Y следует X» → (X, Y)."""
        sent_l = sent.lower()
        m = re.search(_tp.FOLLOWS_FROM_FMT, sent_l)
        if m:
            subj = self._noun_chain_lead(m.group(1).strip())
            base = self._noun_chain_lead(m.group(2).strip())
        else:
            m = re.search(_tp.FOLLOWS_FROM_INV_FMT, sent_l)
            if not m:
                return None
            base = self._noun_chain_lead(m.group(1).strip())
            subj = self._noun_chain_lead(m.group(2).strip())
        if not subj or not base or subj == base:
            return None
        return subj, base

    def _teach_follows_from(self, subj, base, stats):
        self.writer.cur_pattern = "follows_from"
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        self.writer.add_entity(base, {"kind": "entity"}, parent=None)
        self._link(subj, base, "DEPENDS_ON")
        stats["entities"] += 2

    def _teach_cause_noun(self, source, target, stats):
        self.writer.cur_pattern = "cause_noun"
        self.writer.add_entity(source, {"kind": "entity"}, parent=None)
        self.writer.add_entity(target, {"kind": "entity"}, parent=None)
        self._link_causes(source, target)
        stats["entities"] += 2

    # ── СВЯЗКИ НАУЧНОГО РЕГИСТРА («способствует», «коррелирует с», «проявляется в») ──
    # Общие русские глаголы научного стиля связывают явления не через «влияет»,
    # а через «способствует формированию», «коррелирует с», «проявляется в».
    # Рамки (rel/падеж) — в lang/ru/frames.TABLE; здесь только разбор клаузы.
    def _analyze_science_link(self, sent: str):
        """«X способствует формированию Y» -> X CAUSES Y.
        «X коррелирует с Y» / «X связан с Y» -> X DEPENDS_ON Y.
        «X проявляется в Y» / «X характеризуется Y» -> X HAS_PROPERTY Y.
        Возвращает список (subj, obj, rel, direction)."""
        toks = self._tokens_with_morph(sent, keep_punct=True)
        out = []
        for i, t in enumerate(toks):
            if t["pos"] not in ("VERB", "INFN", "GRND", "PRTF", "PRTS"):
                continue
            lemma = t["lemma"]
            if not link_verbs.is_link_verb(lemma):
                continue
            rel = link_verbs.link_type(lemma)
            if rel not in ("DEPENDS_ON", "HAS_PROPERTY", "CAUSES"):
                continue
            # только НОВЫЕ научные рамки (обычные CAUSES идёт своим путём)
            if rel == "CAUSES" and lemma not in _SCIENCE_CAUSE_VERBS:
                continue
            obj_case = link_verbs.link_obj_case(lemma)
            direction = link_verbs.link_direction(lemma)
            # клауза-начало: по запятой/союзу слева
            start = 0
            for j in range(i - 1, -1, -1):
                if (toks[j]["lemma"] in _CLAUSE_BOUNDARIES
                        and not self._is_gerund_comma(toks, j)):
                    start = j + 1
                    break
            if any(tt["pos"] == "NPRO" and tt["case"] == "nomn"
                   for tt in toks[start:i]):
                continue
            subj = None
            for k, tt in enumerate(toks[start:i], start):
                if (tt["pos"] == "NOUN" and tt["case"] == "nomn"
                        and not self._is_gerund_object(toks, start, k)):
                    subj = tt["lemma"]
                    break
            if not subj:
                # «Нарушения ландшафта связаны с...»: подлежащее-словосочетание
                # в род. падеже — берём первое существительное клаузы
                # (тот же fallback, что в _analyze_link_verb)
                for k, tt in enumerate(toks[start:i], start):
                    if (tt["pos"] == "NOUN"
                            and not self._is_gerund_object(toks, start, k)):
                        subj = tt["lemma"]
                        break
            if not subj:
                continue
            obj = None
            for j in range(i + 1, len(toks)):
                tt = toks[j]
                if tt["pos"] != "NOUN":
                    continue
                if obj_case is None or tt["case"] == obj_case:
                    if tt["lemma"] != subj:
                        obj = tt["lemma"]
                        break
            if not obj:
                continue
            out.append((subj, obj, rel, direction))
        return out or None

    def _teach_science_link(self, subj, obj, rel, direction, stats):
        self.writer.cur_pattern = "science_link"
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
        if rel == "CAUSES":
            self._link_causes(subj, obj)
        elif rel == "DEPENDS_ON":
            self._link(subj, obj, "DEPENDS_ON", direction)
        elif rel == "HAS_PROPERTY":
            self._link(subj, obj, "HAS_PROPERTY", direction)
        stats["science_link"] = stats.get("science_link", 0) + 1
        stats["entities"] += 2

    def _analyze_made_from(self, sent: str):
        """«D создаётся/образуется/получается из A и B»
        -> D REQUIRES A, D REQUIRES B. Закрывает «Из чего создаётся D?»."""
        sent = sent.lower()
        m = re.search(_tp.MADE_FROM_FMT % "|".join(self._NAUKA_MADE_FROM), sent)
        if not m:
            return None
        product = self._noun_chain_lead(m.group(1).strip())
        mats = [self._noun_chain_lead(p) for p in self._enum_segments(m.group(3).strip())]
        mats = [ma for ma in mats if ma and ma != product]
        if not product or not mats:
            return None
        return product, mats

    def _teach_made_from(self, product, mats, stats):
        self.writer.cur_pattern = "made_from"
        self.writer.add_entity(product, {"kind": "entity"}, parent=None)
        for ma in mats:
            self.writer.add_entity(ma, {"kind": "entity"}, parent=None)
            self._link_requires(product, ma)
        stats["entities"] += 1 + len(mats)

    # Запрет/помеха — общая рамка (не предметная область): «X запрещает Y»
    # -> X PREVENTS Y. Глаголы языка, не слова задачи.
    _PROHIBIT_VERBS = _tw._PROHIBIT_VERBS

    # ── ИЗМЕНЕНИЕ СВОЙСТВА И ЕГО УСЛОВИЕ (языковые рамки) ─────────────
    # «точность движений падает», «количество ошибок растёт» — подлежащее
    # само меняет величину. Глаголы изменения (падать/расти/снижаться/...)
    # лежат в языковом ресурсе lang/ru/link_verbs.CHANGE_VERBS со знаком.
    # Знание о мире — связь «что меняется», её пишет учитель цитатой.

    def _analyze_change(self, sent: str):
        """«<сущ> падает/растёт» -> [(имя_понятия, знак, глагол_лемма)].

        Субъект изменения — именная группа в именительном перед глаголом
        (та же логика, что у запрета: _group_name без определений).
        Возвращает список: в одной клаузе бывает два изменения
        («точность падает, а количество растёт»).
        """
        toks = self._tokens_with_morph(sent, keep_punct=True)
        out = []
        for i, t in enumerate(toks):
            if t.get("pos") not in ("VERB", "INFN"):
                continue
            sign = link_verbs.change_sign(t.get("lemma"))
            if sign is None:
                continue
            _, stop = syntax_uvod.clause_bounds(toks, i)
            subj_i = syntax_uvod.subject_of(toks, i)
            if subj_i is None or subj_i > i:
                continue
            ng = syntax_uvod.noun_group(toks, subj_i, stop=stop)
            name = _group_name(toks, ng)
            if not name:
                continue
            # имя понятия — в леммах (иначе «точность движений» и
            # «точность движение» станут двумя разными сущностями)
            out.append((_lemma(name), sign, t["lemma"]))
        return out

    def _condition_span(self, sent: str):
        """Придаточное условия/времени и главная часть: (cond_toks, main_toks).

        Языковая рамка: «когда/если <A>, <B>» — A условие, B следствие.
        Возвращает (список токенов A, список токенов B) или None.
        """
        toks = self._tokens_with_morph(sent, keep_punct=True)
        starts = _CONDITION_STARTS
        ci = None
        for i, t in enumerate(toks):
            if (t.get("lemma") or t.get("raw") or "").lower() in starts:
                ci = i
                break
        if ci is None:
            return None
        # граница придаточного — запятая после союза (ближайшая)
        comma = None
        for j in range(ci + 1, len(toks)):
            if (toks[j].get("pos") == "PUNCT"
                    and (toks[j].get("raw") or "").strip()
                    in (",", "—", ";")):
                comma = j
                break
        if comma is None or comma <= ci + 1 or comma >= len(toks) - 1:
            return None
        return toks[ci + 1:comma], toks[comma + 1:]

    def _condition_agents(self, cond_toks):
        """Действия-источники из придаточного условия: леммы глаголов.

        «когда новичок сталкивается с неудачей и пытается ускориться» ->
        [«сталкиваться», «пытаться», «ускориться»] — каждый глагол условия
        может оказаться толчком к изменению в главной части.
        """
        out = []
        for t in cond_toks:
            if t.get("pos") not in ("VERB", "INFN"):
                continue
            lem = t.get("lemma") or ""
            if not lem or lem in _SERVICE or lem in out:
                continue
            if link_verbs.change_sign(lem) is not None:
                continue                    # сам глагол изменения — не толчок
            out.append(lem)
        return out

    def _condition_text(self, cond_toks) -> str:
        """Подпись условия в исходной форме («повторяющаяся неудача»):
        определения и существительные придаточного, без глаголов/служебных."""
        words = []
        for t in cond_toks:
            pos = t.get("pos") or ""
            if pos in ("PUNCT", "CONJ", "PREP", "VERB", "INFN", "GRND",
                       "PRTS", "NPRO"):
                continue
            w = (t.get("raw") or t.get("lemma") or "").strip()
            if w:
                words.append(w.lower())
        return " ".join(words)[:120]

    def _teach_stop(self, subj, verb, obj, stats) -> None:
        """«человек перестаёт замечать ошибки» -> человек DECREASES ошибки.

        Прекращение действия = уменьшение способности. Пишем ребро
        `субъект DECREASES объект` (или само действие, если объекта нет) с
        цитатой — дальше оно живёт как обычное знание изменения.
        """
        self.writer.cur_pattern = "stop_action"
        if not subj or not verb:
            return
        subj, verb = _lemma(subj), _lemma(verb)
        if not subj or not verb or subj == verb:
            return
        if subj in _SERVICE or verb in _SERVICE:
            return
        a = self._id_of(subj)
        if not a:
            return
        target = _lemma(obj) if obj else verb
        if not target or target in _SERVICE or target == subj:
            return
        self.writer.add_entity(target, {"kind": "entity"}, parent=None)
        b = self._id_of(target)
        if not a or not b or a == b:
            return
        if self.writer.add_synapse(a, b, "DECREASES", 200):
            stats["stop_action"] = stats.get("stop_action", 0) + 1

    def _teach_change(self, name, sign, verb, stats) -> None:
        """Пишем знание «падает/растёт ЧТО»: понятие + его изменение.

        Знак не выдумываем: ребро изменения — это синапс
        `изменение -> понятие`? Нет: у нас нет узла-«изменения», поэтому
        сам факт пишется как свойство понятия `trend` (+1/-1) с цитатой,
        а связь с причиной — отдельными синапсами INCREASES/DECREASES
        (см. _teach_condition_link).
        """
        self.writer.cur_pattern = "change_direction"
        if not name or not verb:
            return
        self.writer.add_entity(name, {"kind": "entity"}, parent=None)
        card = self.writer.add_entity(
            name, {"kind": "entity", "trend": int(sign)})
        stats["change_direction"] = stats.get("change_direction", 0) + 1

    def _teach_condition_link(self, agent, name, sign, condition, stats):
        """«когда <условие>, <понятие> падает/растёт» -> agent INCREASES/
        DECREASES name (+ условие в цитате и в поле condition).

        Знак: если понятие ВЫРОСЛО (sign +1) — действие агента его
        УВЕЛИЧИВАЕТ (INCREASES); если УПАЛО (sign -1) — DECREASES.
        """
        self.writer.cur_pattern = "condition_change"
        if not agent or not name:
            return
        agent, name = _lemma(agent), _lemma(name)
        if not agent or not name or agent == name:
            return
        if agent in _SERVICE or name in _SERVICE:
            return
        rel = "INCREASES" if sign > 0 else "DECREASES"
        self._action_card(agent)
        self.writer.add_entity(name, {"kind": "entity"}, parent=None)
        a, b = self._id_of(agent), self._id_of(name)
        if not a or not b or a == b:
            return
        self.writer.add_synapse(a, b, rel, 200, condition=condition or "")
        stats["condition_change"] = stats.get("condition_change", 0) + 1

    def _analyze_prohibition(self, sent: str):
        """«Красный сигнал светофора запрещает движение» ->
        ("сигнал светофора", глагол, "движение").

        Субъект и объект — ЦЕЛЫЕ ИМЕННЫЕ ГРУППЫ (определения + родительный
        зависимый), а не последнее слово: «красный сигнал светофора» — это
        сигнал, а не светофор. Прилагательное-определение («красный») НЕ входит
        в имя субъекта: оно признак, а не участник (для него своя карточка -
        свойство).
        """
        toks = self._tokens_with_morph(sent, keep_punct=True)
        for i, t in enumerate(toks):
            if t["pos"] not in ("VERB", "INFN"):
                continue
            if t["lemma"] not in self._PROHIBIT_VERBS:
                continue
            _, stop = syntax_uvod.clause_bounds(toks, i)
            obj_i = syntax_uvod.object_of(toks, i, "accs")
            if obj_i is None:
                continue
            # подлежащее ищется с ОГЛЯДКОЙ на дополнение: омоним падежа
            # («движение» — и им., и вин.) иначе сыграет роль подлежащего
            subj_i = syntax_uvod.subject_of(toks, i, avoid=obj_i)
            if subj_i is None:
                continue
            if subj_i == obj_i or subj_i > i or obj_i <= i:
                continue
            sp = syntax_uvod.noun_group(toks, subj_i, stop=stop)
            op = syntax_uvod.noun_group(toks, obj_i, stop=stop)
            # имя группы БЕЗ определений: голова + родительные зависимые
            s_phrase = _group_name(toks, sp)
            o_phrase = _group_name(toks, op)
            if s_phrase and o_phrase:
                return s_phrase, t["lemma"], o_phrase
        return None

    def _analyze_substantive_object(self, sent: str):
        """«X остановился на красный» -> (субъект, действие, предлог, объект).

        Субстантивированное прилагательное — прилагательное в роли
        существительного после предлога («на красный», «в новое»).
        Объект здесь не NOUN, и обычные рамки его теряют, а между тем это
        полноценный участник: прилагательное — имя признака, а не только
        определение. Правило чисто грамматическое:
          1. Глагол-сказуемое в своей клаузе (то же правило, что везде).
          2. Справа от него предлог + слово, у которого есть разбор ADJF,
             согласованный по падежу с предлогом (у «на красный» — винительный,
             но pymorphy даёт и им. — берём именно падежную форму предлога).
          3. Никаких списков слов: подходит любое прилагательное.
        Субъект — подлежащее клаузы (общее правило `subject_of`).
        """
        toks = self._tokens_with_morph(sent, keep_punct=True)
        for i, t in enumerate(toks):
            if t["pos"] not in ("VERB", "INFN", "GRND", "PRTF", "PRTS"):
                continue
            _, stop = syntax_uvod.clause_bounds(toks, i)
            for j in range(i + 1, min(stop, len(toks))):
                if toks[j]["pos"] == "PUNCT":
                    break
                if toks[j]["pos"] != "PREP":
                    continue
                prep = toks[j]["lemma"]
                if j + 1 >= len(toks) or toks[j + 1]["pos"] == "PUNCT":
                    continue
                nxt = toks[j + 1]
                # местоименное прилагательное («любой», «другой», «каждый»)
                # — не признак, а указание: «в любом направлении» ничего
                # не называет. Правило грамматическое (граммема Apro),
                # без списков слов.
                if self._adj_is_pronoun(nxt):
                    continue
                # предлог допускает НЕСКОЛЬКО падежей («на» — и предложный, и
                # винительный); прилагательное должно иметь ХОТЯ БЫ ОДИН из них
                allowed = syntax_uvod.PREP_CASES.get(prep)
                if not allowed:
                    continue
                if not any(self._adj_has_case(nxt, need) for need in allowed):
                    continue
                subj_i = syntax_uvod.subject_of(toks, i)
                if subj_i is None or subj_i >= i:
                    continue
                subj = toks[subj_i]["lemma"]
                return subj, t["lemma"], prep, nxt["lemma"]
        return None

    def _teach_substantive_object(self, subj, verb, prep, obj, stats):
        """«автомобиль остановился на красный»: автомобиль REL_CAN_DO остановиться,
        остановиться OBJECT_OF красный, автомобиль -[RELated]-> красный.

        Связь субъект—объект пишется только тогда, когда оба уже есть в
        карточках: учитель не выдумывает имён, он соединяет известное.
        """
        self.writer.cur_pattern = "substantive_object"
        subj, verb, obj = _lemma(subj), _lemma(verb), _lemma(obj)
        if not subj or not verb or not obj:
            return
        if subj in _SERVICE or obj in _SERVICE or verb in _SERVICE:
            return
        if not self._arg_ok(subj) or not self._arg_ok(verb,
                                                      allow_infinitive=True):
            return
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        self._action_card(verb)
        self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
        self._add_can_do(subj, verb)
        self._link_object_of(verb, obj, substantive=True)
        c, v, o = self._id_of(subj), self._id_of(verb), self._id_of(obj)
        if c and v and o and c != o:
            # Контекстная связь (признак при действии) — не направленный
            # синапс, а поле relate с провенансом (цитата/источник).
            self.writer.add_relate(c, o, weight=160)
            stats["substantive_object"] = \
                stats.get("substantive_object", 0) + 1
            stats["entities"] += 3

    def _teach_prohibition(self, subj, verb, obj, stats):
        """«красный сигнал светофора запрещает движение»:
        сигнал светофора -[PREVENTS]-> движение; сигнал светофора CAN_DO
        запрещать, запрещать OBJECT_OF движение.
        """
        self.writer.cur_pattern = "prohibition"
        # имёна групп уже собраны _group_name: ГОЛОВА в лемме,
        # родительный зависимый — в своей падежной форме («сигнал светофора»);
        # _lemma по всему выражению сломал бы её обратно на лемму
        subj = (subj or "").strip().lower()
        verb = _lemma(verb)
        obj = (obj or "").strip().lower()
        if not subj or not verb or not obj:
            return
        if subj in _SERVICE or obj in _SERVICE or verb in _SERVICE:
            return
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        self._action_card(verb)
        self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
        self._add_can_do(subj, verb)
        self._link_object_of(verb, obj)
        c, v, o = self._id_of(subj), self._id_of(verb), self._id_of(obj)
        if c and v and o and c != o:
            self.writer.add_synapse(c, o, "PREVENTS", 200)
            stats["prohibition"] = stats.get("prohibition", 0) + 1
            stats["entities"] += 3

    @classmethod
    def _adj_has_case(cls, tok, need: str) -> bool:
        """Есть ли у прилагательного разбор в падеже `need`.

        Именительный у краткой/полной формы часто первый по весу («красный»
        — это и им., и вин.), а предлог однозначно задаёт падеж: у «на» +
        «красный» винительный мереем по НАЛИЧИЮ разбора, а не по первому.
        """
        for r in cls._readings(tok):
            if r.get("pos") not in ("ADJF", "ADJS"):
                continue
            if r.get("case") == need:
                return True
        return False

    def _adj_is_pronoun(cls, tok) -> bool:
        """Местоименное прилагательное (граммема Apro: «любой», «другой»).

        Такое слово — указание, а не признак («в любом направлении»
        ничего не называет). Решается граммемой, не списком слов:
        «красный», «военный» — ADJF без Apro и остаются понятиями.
        """
        return any(r.get("apro") for r in cls._readings(tok))

    # ── ИМЕНА СМЫСЛОВ RuWordNet («ТЕРЯТЬ ДОВЕРИЕ», «ОКАЗАТЬ ДОВЕРИЕ») ──
    # RuWordNet называет смысл глагола фразой «инфинитив + объект».
    # Имя смысла — такой же языковой текст, значит его разбирает та же
    # морфология: «ТЕРЯТЬ ДОВЕРИЕ» = терять(INFN) + доверие(accs).
    # Отсюда действие и объект его воздействия без списков слов:
    #   ДОВЕРЯТЬ, ИСПЫТЫВАТЬ ДОВЕРИЕ -> доверять INCREASES доверие
    #   НЕДОВЕРИЕ («отсутствие доверия») -> терять DECREASES доверие
    # Знак (+/-) — из карточки синсета, а не из списка глаголов:
    #   если определение синсета говорит «отсутствие/нарушение» или его
    #   имя начинается с «не-» — это потеря (DECREASES), иначе обретение
    #   (INCREASES).
    _LOSS_MARKERS = _tw._LOSS_MARKERS

    @staticmethod
    def _sense_name_pair(name: str):
        """Имя смысла «ИНФИНИТИВ + СУЩЕСТВИТЕЛЬНОЕ» -> (действие, объект).

        Чисто грамматически: первое слово — глагол-действие, второе —
        существительное в винительном падеже (объект воздействия).
        «ТЕРЯТЬ ДОВЕРИЕ» -> ("терять", "доверие").
        Имена из нескольких слов с союзами/предлогами пропускаем: они не
        дают чистой пары (одношаговая проверка длины).
        """
        words = [w.lower() for w in (name or "").split()]
        if len(words) != 2:
            return None
        morph = lexicon._ensure_morph()
        if not morph:
            return None
        a = morph.parse(words[0])[0]
        b = morph.parse(words[1])[0]
        if a.tag.POS not in ("INFN", "VERB"):
            return None
        if b.tag.POS != "NOUN":
            return None
        return a.normal_form, b.normal_form

    @staticmethod
    def _sense_is_loss(synset: dict) -> bool:
        """Синсет — «потеря/нарушение»? Смотрим его определение.

        «НЕДОВЕРИЕ» — «отсутствие доверия…»; «ИЗМЕНИТЬ (НАРУШИТЬ
        ВЕРНОСТЬ)» — «нарушить верность». Если в определении есть слово
        потери/нарушения — это DECREASES.
        """
        definition = (synset.get("definition") or "").lower()
        title = (synset.get("title") or "").lower()
        # Отрицание в заголовке — потеря, только если заголовок — ОДНО
        # слово-существительное («НЕДОВЕРИЕ»). Глагольная фраза
        # «ПРОМАХНУТЬСЯ, НЕ ПОПАСТЬ В ЦЕЛЬ» — не потеря: слово «не» там
        # часть описания движения, а не отрицание состояния.
        head = title.split(",")[0].strip()
        if (head.startswith(_NEGATIVE_PREFIX)
                or title.startswith(_NEGATIVE_PREFIX)) and " " not in head:
            return True
        return any(m in definition for m in TextTeacher._LOSS_MARKERS)

    # Знак ОБРЕТЕНИЯ в языке синсета (ночь §22, находка 19.12.2026).
    # Раньше знак выдумывался: нет маркера потери → значит INCREASES.
    # Так «ТЕРЯТЬ ВРЕМЯ» становилось «терять INCREASES время» — чушь.
    # Теперь знак берётся ТОЛЬКО из языка: маркер потери → DECREASES,
    # маркер обретения → INCREASES, иначе знака нет вовсе (None).
    _GAIN_MARKERS = _tw._GAIN_MARKERS
    _CAUSE_MARKERS = _tw._CAUSE_MARKERS

    @classmethod
    def _sense_change_sign(cls, synset: dict, action: str = ""):
        """Знак изменения из ЯЗЫКА синсета: "DECREASES"/"INCREASES"/None.

        Источники знака — только язык:
          1. ГЛАГОЛ имени смысла — глагол изменения («УМЕНЬШАТЬ ВРЕМЯ»,
             «УВЕЛИЧИТЬ ВРЕМЯ»): словарь `frames.CHANGE_VERBS`;
          2. определение синсета — маркер потери или обретения.
        None — «знака в языке нет». Такое ребро НЕ получает INCREASES:
        имя смысла даёт только пару «действие + объект» (факт языка),
        а не направление. Направление — от рамки текста или определения.
        """
        from lang.ru.frames import change_sign
        sign = change_sign(action) if action else None
        if sign is not None:
            return "INCREASES" if sign > 0 else "DECREASES"
        if cls._sense_is_loss(synset):
            return "DECREASES"
        definition = (synset.get("definition") or "").lower()
        title = (synset.get("title") or "").lower()
        both = title + " " + definition
        if any(m in both for m in cls._GAIN_MARKERS):
            return "INCREASES"
        # ПРИЧИНА, а не рост: «вызвать конфликт» — сделать так, чтобы он
        # возник, а не «увеличить конфликт». Язык различает — и связь тоже.
        if any(m in both for m in cls._CAUSE_MARKERS):
            return "CAUSES"
        # 3. Гипероним-действие само по себе НЕ основание для знака:
        # «ВЫРВАТЬ ВРЕМЯ» — тоже действие (гипероним-глагол), но ростом
        # времени оно не является. Поэтому знак здесь не выдумывается:
        # None — «язык направления не назвал».
        return None

    @staticmethod
    def _all_sense_names():
        """Все имена смыслов RuWordNet: [(synset_id, name), …] одним SQL.

        Пакетно, потому что ORM-обход `s.senses` тянет запрос на каждый
        синсет (59 тыс. синсетов = минуты); один SELECT — 0.3 с.
        """
        wn = lexicon._rwn()
        if wn is None:
            return []
        try:
            from sqlalchemy import text as sql_text
            rows = list(wn.session.execute(
                sql_text("select sense.synset_id, sense.name from sense")))
        except Exception:
            return []
        return [(sid, (name or "")) for sid, name in rows]

    @staticmethod
    def _synset_cards(ids):
        """Заголовок, определение и часть речи гиперонима: {id: (title, def, hyper_pos)}.

        `hyper_pos` — часть речи ГИПЕРОНИМА синсета ("V" — действие,
        "N" — состояние). Она решает знак: действие над понятием его
        устанавливает, состояние — только называет изменение.
        """
        wn = lexicon._rwn()
        if wn is None or not ids:
            return {}
        try:
            from sqlalchemy import text as sql_text, bindparam
            q = sql_text(
                "select synset.id, synset.title, synset.definition, "
                "(select s2.part_of_speech from hypernym_relation h "
                " join synset s2 on s2.id = h.hypernym_id "
                " where h.hyponym_id = synset.id limit 1) "
                "from synset where synset.id in :ids")
            q = q.bindparams(bindparam("ids", expanding=True))
            rows = list(wn.session.execute(q, {"ids": list(ids)}))
        except Exception:
            return {}
        return {i: (t or "", d or "", (p or "")) for i, t, d, p in rows}

    def _analyze_rwn_sense_names(self, concept: str, sense_rows=None):
        """Синсеты RuWordNet, называющие ДЕЙСТВИЕ НАД ПОНЯТИЕМ.

        Ход от ПОНЯТИЯ (существительного): ищем синсеты-действия, в
        заголовке или имени смысла которых есть само слово. У RuWordNet
        это прямая запись: «ТЕРЯТЬ ДОВЕРИЕ», «ОКАЗАТЬ ДОВЕРИЕ»,
        «ДОВЕРЯТЬ, ИСПЫТЫВАТЬ ДОВЕРИЕ» — всё это имена смыслов.
        Из имени строится связь «действие -> объект» (см. _sense_name_pair),
        знак (+/-) — из карточки синсета (см. _sense_is_loss).
        Слово-понятие берётся из текста, а не из списка в коде.
        """
        out = []
        key = (concept or "").strip().lower()
        if not key or " " in key:
            return out
        if sense_rows is None:
            sense_rows = self._all_sense_names()
        forms = {key, key.replace("ё", "е")}
        morph = lexicon._ensure_morph()
        if morph:
            try:
                forms |= {r.normal_form for r in morph.parse(key)[:4]}
            except Exception:
                pass
        # синсеты, где слово встречается в имени смысла
        hits = []
        for sid, name in sense_rows:
            if not str(sid).endswith("-V"):
                continue
            if not (set(re.findall(r"[а-яё]+", name.lower())) & forms):
                continue
            hits.append((sid, name))
        if not hits:
            return out
        cards = self._synset_cards({sid for sid, _ in hits})
        seen = set()
        for sid, name in hits:
            title, definition, hyper_pos = cards.get(sid, ("", "", ""))
            syn = {"id": sid, "title": title, "definition": definition,
                   "hyper_pos": hyper_pos}
            for nm in [name, title]:
                pair = self._sense_name_pair(nm)
                if not pair:
                    continue
                do, obj = pair
                if obj != key:
                    continue
                # ЗНАК — из глагола имени смысла или из определения;
                # None → ребра со знаком нет (пара «действие+объект» остаётся
                # фактом языка, но направление не выдумывается).
                rel = self._sense_change_sign(syn, action=do)
                if rel is None:
                    continue
                if do == obj or (do, obj, rel) in seen:
                    continue
                seen.add((do, obj, rel))
                out.append((do, obj, rel, sid))
        return out

    def _teach_rwn_sense_names(self, concept: str, stats: dict,
                               sense_rows=None) -> None:
        """Записать связи «действие -> объект» из имён смыслов глагола."""
        for do, obj, rel, sid in self._analyze_rwn_sense_names(
                concept, sense_rows=sense_rows):
            if do in _SERVICE or obj in _SERVICE:
                continue
            self.writer.cur_pattern = "rwn_sense_name"
            self._action_card(do)
            self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
            a, b = self._id_of(do), self._id_of(obj)
            if not a or not b or a == b:
                continue
            self.writer.add_synapse(a, b, rel, 180)
            stats["rwn_sense_names"] = stats.get("rwn_sense_names", 0) + 1

    # ── ЯЩИК ОТНОШЕНИЯ (собирается учителем из RuWordNet + реестра) ──
    # Понятие-отношение узнаётся по языку: гипероним «ОТНОШЕНИЯ» (класс
    # RuWordNet) или определение «отношение к …». Отношение — всегда между
    # двумя, значит область ящика: [owner, other, about].
    _RELATION_HYPER = _tw._RELATION_HYPER

    @staticmethod
    def _relation_of_concept(concept: str):
        """Как называется отношение в реестре для этого понятия?

        Мост «понятие -> result_relation» живёт в ДАННЫХ шаблона
        (`knowledge_template.relation_concepts`). Раньше он был спрятан в
        русских описаниях `engine.relations.REGISTRY` — движок знал слово
        «доверие» (находка аудита 19.12.2026).
        Не вышло — None, ящик не строим: лучше пропустить, чем соврать.
        """
        import json as _json
        path = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "data", "knowledge_template.json")
        try:
            tpl = _json.load(open(path, encoding="utf-8"))
        except Exception:
            return None
        bridge = tpl.get("relation_concepts") or {}
        key = (concept or "").strip().lower()
        if not key:
            return None
        morph = lexicon._ensure_morph()
        roots = {key}
        if morph:
            try:
                roots |= {r.normal_form for r in morph.parse(key)[:4]}
            except Exception:
                pass
        for rel_name, words in bridge.items():
            if rel_name.startswith("_"):
                continue
            for w in words or ():
                if str(w).strip().lower() in roots:
                    return rel_name
        return None

    def _analyze_relation_box(self, concept: str):
        """Стоит ли этому понятию быть ЯЩИКОМ-отношением?

        Берём синсеты-существительные; смотрим:
          * гипероним содержит «ОТНОШЕНИ» (МЕЖЛИЧНОСТНЫЕ ОТНОШЕНИЯ) — класс;
          * либо определение само говорит «отношение».
        Возвращает (result_relation, description) или None.
        """
        key = (concept or "").strip().lower()
        if not key or " " in key:
            return None
        rel = self._relation_of_concept(key)
        if not rel:
            return None
        try:
            synsets = lexicon._synsets_of(key)
        except Exception:
            return None
        for s in synsets:
            if not str(s.get("id", "")).endswith("-N"):
                continue
            hypers = " ".join(s.get("hypernyms") or []).lower()
            definition = (s.get("definition") or "").lower()
            if self._RELATION_HYPER in hypers or _RELATION_DEF_WORD in definition:
                return rel, (s.get("definition") or "")
        return None

    @staticmethod
    def _relation_box_signs(links, concept: str):
        """Знак действий над ОТНОШЕНИЕМ — из данных шаблона, не из выдумки.

        `links` — [action, concept, rel, synset_id] из имён смыслов RuWordNet.
        Сначала берётся языковой знак (маркер определения / глагол изменения).
        Если RuWordNet направления не назвал (rel всё равно INCREASES-
        по-умолчанию мы не ставим — такой связи просто нет), смотрим
        словарь действий над отношением в `data/knowledge_template.json`.
        """
        import json as _json
        path = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "data", "knowledge_template.json")
        try:
            tpl = _json.load(open(path, encoding="utf-8"))
        except Exception:
            return list(links)
        acts = tpl.get("relation_box_actions") or {}
        incr = set(acts.get("incr") or ())
        decr = set(acts.get("decr") or ())
        out = []
        seen = set()
        for action, obj, rel, sid in links:
            key = (action, obj, rel)
            if key in seen:
                continue
            seen.add(key)
            out.append((action, obj, rel, sid))
        have = {a for a, _o, _r, _s in out}
        # действия из словаря, которых RuWordNet не назвал (или назвал
        # без знака — они сюда не попали)
        for action in incr:
            if action in have:
                continue
            out.append((action, concept, "INCREASES", ""))
            have.add(action)
        for action in decr:
            if action in have:
                continue
            out.append((action, concept, "DECREASES", ""))
            have.add(action)
        return out

    def _teach_relation_box(self, concept: str, stats: dict,
                             sense_rows=None) -> None:
        """Учитель сам строит карточку ящика-отношения.

        Что берётся из языка (RuWordNet), а не из списка в коде:
          * понятие-отношение («доверие»: гипероним МЕЖЛИЧНОСТНЫЕ ОТНОШЕНИЯ);
          * название result_relation — из описания отношения в реестре;
          * правила incr/decr — из уже выученных связей INCREASES/DECREASES,
            ведущих в это понятие (имена смыслов: ОКАЗАТЬ ДОВЕРИЕ/ТЕРЯТЬ ДОВЕРИЕ).
        Что берётся из семантики ящика-отношения (одно для всех таких ящиков):
          * область [owner, other, about] и привязка к вопросу.
        """
        got = self._analyze_relation_box(concept)
        if not got:
            return
        rel_name, description = got
        # правила: кто повышает / понижает это отношение.
        # Имена смыслов RuWordNet зовут ДЕЙСТВИЕ над понятием (ОКАЗАТЬ
        # ДОВЕРИЕ / ТЕРЯТЬ ДОВЕРИЕ), но НАПРАВЛЕНИЯ RuWordNet не называет
        # (audit 19.12.2026). Знак для ящика-отношения берётся из данных
        # (knowledge_template.relation_box_actions — язык, курируемый
        # человеком), если в самом языке знака нет.
        links = self._analyze_rwn_sense_names(concept, sense_rows=sense_rows)
        links = self._relation_box_signs(links, concept)
        if not links:
            return
        rules = []
        for action, _obj, rel, _sid in links:
            action_id = self._id_of(action)
            if not action_id:
                # действие из словаря шаблона могло не встретиться в тексте —
                # тогда учитель его заводит сам (как и из имён смыслов)
                self.writer.cur_pattern = "relation_box"
                self.writer.add_entity(action, {"kind": "entity"}, parent=None)
                action_id = self._id_of(action)
            if not action_id:
                continue
            command = "incr" if rel == "INCREASES" else "decr"
            rules.append({"id": self.writer._alloc_id(), "command": command,
                          "weight": 60 if command == "incr" else 255,
                          "match": {"action_id": action_id}})
        if not rules:
            return
        self.writer.cur_pattern = "relation_box"
        self.writer.add_entity(concept, {"kind": "entity", "description": description},
                               parent=None)
        card = self.writer.add_entity(concept, {
            "kind": "box", "box": True, "initial": 0,
            "minimum": 0, "maximum": 255,
            "scope_fields": ["owner", "other", "about"],
            "scope_bindings": {"owner": "question.focus_id",
                               "other": "question.target_id",
                               "about": "event.about"},
            "source_field": "owner", "target_field": "other",
            "about_field": "about",
            "result_relation": rel_name,
            "scope_inherit_about": True,
            # ящик-отношение включается, когда вопрос спрашивает про
            # отношения между двумя (флаг «relations» ставит analyze_question)
            "activation_flags": ["relations"],
            "synapses": rules,
        }, parent=None)
        stats["relation_box"] = stats.get("relation_box", 0) + 1

    # ── КЛЮЧЕВОЕ СЛОВО ЯЩИКА (key_box) — через общий смысл RuWordNet ──
    # Секрет и доверие связаны не напрямую, а общим смыслом: у обоих
    # в related есть «ПОСВЯТИТЬ В ТАЙНУ». Если у слова и у ящика-отношения
    # есть общий RWN-сосед — это слово ключевое для ящика (а не список в коде).
    @staticmethod
    def _rwn_related_map() -> dict:
        """{synset_id: set(related synset_ids)} одним SQL."""
        wn = lexicon._rwn()
        if wn is None:
            return {}
        try:
            from sqlalchemy import text as sql_text
            rows = list(wn.session.execute(
                sql_text("select left_id, right_id from related_relation")))
        except Exception:
            return {}
        out = {}
        for a, b in rows:
            # related в RuWordNet — связь без направления
            out.setdefault(a, set()).add(b)
            out.setdefault(b, set()).add(a)
        return out

    def _teach_key_box(self, concept: str, box_words: dict, stats: dict,
                       related_map=None, synsets_cache=None) -> None:
        """Если у слова есть общий смысл с ящиком-отношением — оно его ключ.

        `box_words` — {имя ящика: [synset_id его понятия]}. Общий сосед в
        RuWordNet — языковая улика (не список слов): например, у «доверия»
        и «секрета» общий смысл «ПОСВЯТИТЬ В ТАЙНУ».
        """
        if not box_words or not concept or " " in concept:
            return
        if related_map is None:
            related_map = self._rwn_related_map()
        if not related_map:
            return
        own = synsets_cache.get(concept) if synsets_cache is not None else None
        if own is None:
            try:
                own = [s["id"] for s in lexicon._synsets_of(concept)]
            except Exception:
                own = []
        if not own:
            return
        # соседи слова
        mine = set()
        for sid in own:
            mine |= related_map.get(sid, set())
        if not mine:
            return
        for box_name, box_ids in box_words.items():
            if box_name == concept:
                continue
            theirs = set()
            for sid in box_ids:
                theirs |= related_map.get(sid, set())
            common = mine & theirs
            if not common:
                continue
            # улика: общий смысл -> слово становится ключом ящика
            self.writer.cur_pattern = "key_box"
            self.writer.add_entity(concept, {"key_box": box_name}, parent=None)
            # и ребро-активатор: слово в тексте -> ящик обязан включиться
            a, b = self._id_of(concept), self._id_of(box_name)
            if a and b:
                self.writer.add_synapse(a, b, "ACTIVATES", 200)
            # ДЕЙСТВИЯ НАД КЛЮЧОМ — тоже правила ящика: если действие
            # уменьшает/увеличивает ключевое слово (РАСКРЫТЬ СЕКРЕТ,
            # ДОВЕРИТЬ ТАЙНУ), оно меняет и само отношение.
            self._teach_key_actions(concept, box_name, stats)
            stats["key_box"] = stats.get("key_box", 0) + 1
            return

    def _teach_key_actions(self, key: str, box_name: str, stats: dict) -> None:
        """Связи «действие -> ключ» становятся правилами ящика этого ключа."""
        box_id = self._id_of(box_name)
        card = self.writer._entity_cache.get(box_name) or {}
        if not box_id or not isinstance(card, dict):
            return
        rules = list(card.get("synapses") or [])
        have = {(int(r.get("match", {}).get("action_id", 0)),
                 r.get("command")) for r in rules}
        added = 0
        sense_rows = self._all_sense_names()
        for do, obj, rel, sid in self._analyze_rwn_sense_names(
                key, sense_rows=sense_rows):
            if obj != key or do in _SERVICE:
                continue
            # без определения синсета рост не отличить от омонима
            # (СЕКРЕЦИЯ = «выделяется секрет» — это секрет железы)
            if rel == "INCREASES":
                _title, definition = self._synset_cards({sid}).get(sid, ("", ""))
                if not (definition or "").strip():
                    continue
            action_id = self._id_of(do)
            if not action_id:
                continue
            command = "incr" if rel == "INCREASES" else "decr"
            if (action_id, command) in have:
                continue
            have.add((action_id, command))
            rules.append({"id": self.writer._alloc_id(),
                          "command": command,
                          "weight": 60 if command == "incr" else 255,
                          "match": {"action_id": action_id}})
            added += 1
        if added:
            self.writer.cur_pattern = "key_box_rule"
            self.writer.add_entity(box_name, {"synapses": rules}, parent=None)
            stats["key_box_rules"] = stats.get("key_box_rules", 0) + added

    def _analyze_enum_subject(self, sent: str):
        """Составное подлежащее + связка: «A, B и C [создают/усиливают] D»
        -> A REL D, B REL D, C REL D. Рел из link_verbs или _BIND_VERBS.
        Закрывает «микронеровности поверхностей и межмолекулярное
        взаимодействие создают сопротивление сдвигу»."""
        low = sent.lower()
        toks = self._tokens_with_morph(low)
        for i, t in enumerate(toks):
            if t["pos"] not in ("VERB", "INFN", "GRND", "PRTF", "PRTS"):
                continue
            lemma = t["lemma"]
            rel = link_verbs.link_type(lemma) if link_verbs.is_link_verb(lemma) else None
            if rel is None:
                for v, r in self._BIND_VERBS.items():
                    root = v[:-2] if v.endswith(_VERB_INF_END) else v
                    if lemma.startswith(root):
                        rel = r
                        break
            if rel is None or rel in ("TRANSFORMS_TO", "IS_A", "REQUIRES"):
                continue
            # подстрока ДО глагола — из оригинальной строки (сохраняем
            # запятые и «и», чтобы сегменты перечисления не слиплись)
            end = low.find(t["raw"])
            if end < 0:
                continue
            pre = low[:end]
            # урезаем до последней границы клаузы (запятая/союз/точка),
            # чтобы подлежащее бралось ТОЛЬКО из своей клаузы:
            # «эффект плацебо возникает потому, что вера запускает ...» -> «вера»
            for b in _CLAUSE_BOUNDARIES:
                last = pre.rfind(" " + b + " ")
                if last > -1:
                    pre = pre[last + len(b) + 2:]
            last = pre.rfind(".")
            if last > -1:
                pre = pre[last + 1:]
            # разбиваем по «и»/запятым; в каждом сегменте — первый существительный
            subjects = [self._noun_chain_lead(p) for p in self._enum_segments(pre)]
            # только чистые существительные (отсекаем причастия «накопленный»,
            # наречия «напротив» как мнимые подлежащие)
            subjects = [s for s in subjects if s and self._pos(s) == "NOUN"]
            # Однородное подлежащее — ВСЕГДА именительный падеж. Если сегмент
            # начинается существительным в косвенном падеже («…несовпадение
            # слов и ПОСТУПКОВ»), это зависимое слово чужой группы, а не
            # равноправный субъект — иначе получаем ложное «поступок
            # INCREASES тревожность».
            subjects = [s for s in subjects if self._lead_is_nominative(pre, s)]
            subjects = list(dict.fromkeys(subjects))
            if len(subjects) < 2:
                continue
            # объект — первое существительное после глагола (кроме субъектов)
            obj = None
            obj_idx = None
            for j in range(i + 1, len(toks)):
                tt = toks[j]
                if tt["pos"] != "NOUN":
                    continue
                if tt["lemma"] in subjects:
                    continue
                obj = tt["lemma"]
                obj_idx = j
                break
            if not obj:
                continue
            # «в/на + винительный» — направление, а не часть (то же правило,
            # что в _analyze_link_verb): «каждый раз заготовка входила в паз»
            # не даёт перечислению HAS_PART к пазу.
            if rel == "HAS_PART" and self._is_direction_object(toks, obj_idx):
                continue
            return subjects, rel, obj
        return None

    def _teach_enum_subject(self, subjects, rel, obj, stats):
        self.writer.cur_pattern = "enum_subject"
        self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
        for s in subjects:
            # служебные слова («и», «эта») — не понятия — не учим и не связываем
            if s in _SERVICE or obj in _SERVICE:
                continue
            # п. б: служебное слово/предикатив/инфинитив — не аргумент связи
            if not self._arg_ok(s) or not self._arg_ok(obj):
                continue
            self.writer.add_entity(s, {"kind": "entity"}, parent=None)
            c, o = self._id_of(s), self._id_of(obj)
            if c and o and c != o:
                self.writer.add_synapse(c, o, rel, 200)
        stats["entities"] += 1 + len(subjects)

    # ── ПРОХОД 1: выучить новые слова ──

    def _pos(self, word: str):
        """Часть речи слова через pymorphy3 (или None)."""
        if _MORPH is None:
            return None
        try:
            p = _parse(word)
            return str(p[0].tag.POS) if p else None
        except Exception:
            return None

    def _is_verb(self, word: str) -> bool:
        """Глагол/причастие/деепричастие (такие слова — синапсы, не карточки)."""
        return self._pos(word) in ("VERB", "INFN", "GRND", "PRTF", "PRTS",
                                   "COMP", "LATIV")

    def _is_noun(self, word: str) -> bool:
        return self._pos(word) == "NOUN"

    _DEMONSTRATIVE = _tw._DEMONSTRATIVE

    def _noun_phrase(self, tokens):
        """Собирает фразы прилагательное+существительное как ОДНО понятие.

        Склеиваем ТОЛЬКО устойчивые термины — те, что RuWordNet знает как
        единый синсет («углекислый газ», «пищевая цепочка»). Обычные
        прилагательные-признаки («солнечный», «зелёный», «особый») НЕ
        склеиваем: и прилагательное, и существительное идут отдельными
        понятиями (движок свяжет их сам). Глаголы, служебные, местоимения
        пропускаем — они не дают карточек-понятий."""
        if not tokens:
            return []
        groups = []
        cur = None
        prev_raw = ""
        for t in tokens:
            # Токен может прийти и словарём (из _tokens_with_morph — там
            # лемма уже выбрана по согласованию и позиции), и сырой строкой
            # (старые вызовы). В обоих случаях берём лемму и ПОС.
            if isinstance(t, dict):
                lw = t.get("lemma") or t.get("raw") or ""
                pos = t.get("pos") or ""
                prev_raw = lw
            else:
                # «водяной пар» → «пар», а не «пара»: лемма выбирается по
                # согласованию с определением слева
                lw = _lemma(t, prev_raw)
                prev_raw = t
                pos = self._pos(lw)
            if lw in _SERVICE or lw in _INTENSIFIERS:
                continue
            if pos in ("VERB", "INFN", "GRND", "PRTF", "PRTS", "COMP",
                       "LATIV"):
                continue
            if pos in ("ADJF", "ADJS", "ADVB", "NPRO", "PRED", "NUMR",
                       "PREP", "CONJ", "PRCL", "INTJ"):
                # прилагательное может начать составной термин (кроме указательных)
                if pos in ("ADJF", "ADJS") and lw not in self._DEMONSTRATIVE:
                    cur = [lw] if cur is None else cur
                continue
            # существительное (NOUN или иное предметное)
            if cur and _is_adjective(_lemma(cur[-1])) \
                    and cur[-1] not in self._DEMONSTRATIVE:
                # устойчивый термин «прилаг + сущ» (RuWordNet знает его как synset)
                phrase = " ".join(str(w).strip()
                                  for w in cur + [lw]).strip()
                if self._is_stable_term(phrase):
                    groups.append(cur + [lw])
                    cur = None
                    continue
                # не устойчивый — прилагательное и сущность раздельно
                groups.append(list(cur))
                groups.append([lw])
                cur = None
            else:
                groups.append([lw])
                cur = None
        if cur and _is_adjective(_lemma(cur[-1])):
            groups.append(cur)
        out = []
        for g in groups:
            # имена собственные не учим (правило хозяина): «шрёдингер», «це»,
            # «гильберт» — не понятия предметной области. Проверяем САМОЕ
            # слово-существительное группы (последнее в г+сущ термame).
            if any(_is_proper_name(w) for w in g):
                continue
            # g уже содержит ГОТОВЫЕ леммы (они выбраны выше с учётом
            # согласования). Повторный _lemma() без контекста откатил бы
            # «пар» обратно в «пара» — поэтому слова берём как есть.
            joined = " ".join(str(w).strip() for w in g if str(w).strip())
            if joined:
                out.append(joined)
        return out

    def _is_stable_term(self, phrase: str) -> bool:
        """Устойчивый ли составной термин: RuWordNet знает его как САМОСТОЯТЕЛЬНОЕ
        понятие с описанием. «углекислый газ» — да (есть описание); «солнечный
        свет» — нет (это гипоним света, описания у него нет — не склеиваем)."""
        try:
            return any(s.get("definition") for s in lexicon._synsets_of(phrase))
        except Exception:
            return False

    def _extract_concepts(self, text: str):
        """Все существительные-понятия и составные термины текста (без служебных
        и без глаголов — глаголы остаются синапсами, без карточек-описаний)."""
        concepts = []
        for sent in self.sentences(text):
            # Берём СЛОВА С МОРФОЛОГИЕЙ, а не сырые: _tokens_with_morph
            # уже выбрал разбор по согласованию и позиции («Пар
            # содержится...» → «пар», а не «пара»). На сырых словах это
            # правило не работает: _lemma("Пар") = «пара» (первый разбор
            # «пар» — родительный от «пара»).
            toks = self._tokens_with_morph(sent)
            for ph in self._noun_phrase(toks):
                if not ph.strip():
                    continue
                concepts.append(ph)
        # уникальные, в порядке появления
        seen = set()
        out = []
        for c in concepts:
            if c not in seen:
                seen.add(c)
                out.append(c)
        return out

    def _parent_desc(self, parent: str, context: set):
        """Description для карточки родителя (согласованный по контексту).
        Без углубления выше: только сама карточка родителя."""
        rw = lexicon.ruwordnet_pick(parent, context)
        if rw and rw.get("description"):
            return rw["description"]
        return lexicon.wiktionary_description(parent)

    def _text_context(self, text: str) -> set:
        """Леммы всех слов текста — контекст для выбора значения слова."""
        m = lexicon._ensure_morph()
        if not m:
            return set()
        ctx = set()
        for w in re.findall(r"[а-яёА-ЯЁ]+", text):
            try:
                l = m.parse(w)[0].normal_form.lower()
            except Exception:
                continue
            if len(l) > 3:
                ctx.add(l)
        return ctx

    def _record_parent_candidate(self, child: str, parent: str, source: str,
                                 reason: str, confidence: float = 0.5,
                                 document_id: str = "", sentence: str = "",
                                 status: str = "quarantine"):
        """Отправить отклонённого/спорного родителя в карантин."""
        store = getattr(self.writer, "store", None)
        if store is None or not (parent or "").strip():
            return
        try:
            store.add_candidate(
                child, parent, source=source, pattern="", documents=1,
                trust=float(confidence), status=status,
                provenance={
                    "module": "teachers.lexicon",
                    "reason": reason,
                    "confidence": float(confidence),
                    "document": document_id or getattr(self, "_document_id", ""),
                    "sentence": (sentence or "")[:300],
                    "labels": _labels_dict(getattr(self, "_cur_labels", None)),
                })
        except Exception:
            # Кандидат — вспомогательный канал, сбой не отменяет обучение.
            pass

    def _gate_parent(self, child: str, parent: str, source: str,
                     stats: dict, confidence: float = 0.5,
                     sentence: str = "") -> str:
        """Проверить родителя воротами; вернуть принятого или "".

        Жёстко неверный родитель (часть речи/общее слово) просто не пишется и
        помечается ``rejected``: это не «спорный» кандидат. Глагольный
        родитель — экспериментальный, он идёт в карантин (``quarantine``).
        """
        if not (parent or "").strip():
            return ""
        ok, reason = parent_gate.allow(child, parent)
        if ok:
            return parent
        stats["parent_rejected"] = stats.get("parent_rejected", 0) + 1
        status = "quarantine" if reason == "verb_experimental" else "rejected"
        self._record_parent_candidate(child, parent, source, reason,
                                      confidence=confidence, sentence=sentence,
                                      status=status)
        return ""

    def _teach_new_words(self, text: str, stats: dict,
                         document_id: str = "") -> None:
        """Проход 1: заводит карточку для каждого нового понятия текста.

        Значение многозначного слова СОГЛАСУЕТСЯ по контексту текста и
        Wiktionary-толкованию (см. lexicon.pick_synset). Description — из
        выбранного синсета RuWordNet, при пустом — Wiktionary (сеть), запас —
        контекст предложения. Синонимы — из ЭТОГО ЖЕ синсета. Родитель
        выбирается СТРОГО (lexicon.pick_parent): по форме заголовка и
        предложению, где встретилось слово; затем ворота части речи и общих
        слов (parent_gate). Не прошедший родитель остаётся кандидатом.
        """
        context = self._text_context(text)
        ctx_map = {}
        anim_map = {}
        for sent in self.sentences(text):
            for c in self._extract_concepts(sent):
                if c not in ctx_map:
                    ctx_map[c] = sent
            for tok in self._tokens_with_morph(sent):
                if tok.get("anim") == "anim" and tok.get("lemma") \
                        and tok["lemma"] not in anim_map:
                    anim_map[tok["lemma"]] = True
        sctx_cache = {}

        def sentence_context(concept: str) -> set:
            sent = ctx_map.get(concept)
            if not sent:
                return context
            if sent not in sctx_cache:
                sctx_cache[sent] = self._text_context(sent)
            return sctx_cache[sent]

        for concept in self._extract_concepts(text):
            meta = self.writer._entity_cache.get(concept)
            has = bool(isinstance(meta, dict) and "id" in meta)
            has_desc = bool(isinstance(meta, dict) and meta.get("description"))
            # слово известно и с описанием — не трогаем
            if has and has_desc and meta.get("synonyms") is not None:
                continue
            # согласованные данные из RuWordNet (один синсет), запас — Wiktionary
            rw = lexicon.ruwordnet_pick(concept, context)
            desc = ""
            if has and has_desc:
                desc = meta["description"]
            else:
                if rw and rw.get("description"):
                    desc = rw["description"]
                if not desc:
                    desc = lexicon.wiktionary_description(concept)
                # НЕ берём предложение-цитату из текста как описание:
                # «гистон — это N-концевые хвосты гистонов...» — тавтология,
                # а не определение. Нет словарного описания — пусть будет
                # честное «нет данных».
            synonyms = (rw or {}).get("synonyms") or []
            fields = {"kind": "entity"}
            if desc:
                fields["description"] = desc[:220]
            if synonyms:
                fields["synonyms"] = synonyms
            # одушевлённость — из морфологии текста (кто живой, тот живой)
            head = concept.split()[0] if concept else ""
            if anim_map.get(concept) or anim_map.get(head):
                fields["animated"] = True
            if (rw or {}).get("semantic"):
                fields["semantic"] = rw["semantic"]
            elif lexicon.perception_mark(concept):
                fields["semantic"] = "perception"

            existing_parent = meta.get("parent") if isinstance(meta, dict) else ""
            parent = ""
            if not existing_parent:
                # родитель — на ОДНУ ступень вверх, строго выбранный синсет
                sctx = sentence_context(concept)
                parent, conf, why = lexicon.pick_parent(concept, context, sctx)
                baseline_parent = (rw or {}).get("hypernym") or ""
                if baseline_parent and parent != baseline_parent:
                    # старый (смысловой) родитель не пропадает молча:
                    # он остаётся кандидатом с причиной и уверенностью
                    self._record_parent_candidate(
                        concept, baseline_parent, "rwn",
                        why if not parent else "sense_override",
                        confidence=conf, document_id=document_id,
                        sentence=ctx_map.get(concept, ""))
                if parent:
                    parent = self._gate_parent(
                        concept, parent, "rwn", stats, confidence=conf,
                        sentence=ctx_map.get(concept, ""))
                    if parent:
                        fields["parent_confidence"] = conf
                        fields["parent_source"] = "rwn"

            self._ensure_parent(parent, stats, context)
            self.writer.add_entity(concept, fields, parent=parent or None)
            if not has:
                stats["entities"] += 1
            elif not has_desc:
                stats["descriptions_added"] = stats.get("descriptions_added", 0) + 1

    def _ensure_parent(self, parent: str, stats: dict, context: set) -> None:
        """Создаёт карточку родителя (на одну ступень), если её ещё нет.
        Родитель получает description и синонимы — но без углубления выше."""
        if not parent:
            return
        meta = self.writer._entity_cache.get(parent)
        if isinstance(meta, dict) and "id" in meta:
            return
        desc = self._parent_desc(parent, context)
        rw = lexicon.ruwordnet_pick(parent, context)
        synonyms = (rw or {}).get("synonyms") or []
        fields = {"kind": "class"}
        if desc:
            fields["description"] = desc[:220]
        if synonyms:
            fields["synonyms"] = synonyms
        self.writer.add_entity(parent, fields)
        stats["entities"] += 1

    # ── основной прогон ──

    def train(self, text: str, document_id: str = "") -> dict:
        """Извлекает сущности и связи из текста. Возвращает статистику.

        ``document_id`` — идентификатор независимого документа. Кандидаты
        накапливают РАЗНЫЕ документы (повторы одного текста не считаются).
        Если не передан, берётся хэш текста.
        """
        doc_id = document_id or hashlib.sha1(
            (text or "").encode("utf-8")).hexdigest()[:16]
        self._document_id = doc_id
        stats = {"entities": 0, "synapses": 0, "definitions": 0,
                 "naming": 0, "can_do": 0, "causes": 0, "synonyms_added": 0,
                 "use_to_make": 0, "bind_verb": 0, "responsible": 0,
                 "link_verbs": 0, "locative": 0,
                 "substantive_object": 0, "prohibition": 0,
                 "rwn_sense_names": 0, "relation_box": 0, "key_box": 0, "key_box_rules": 0,
                 "action_cards": 0,
                 "hearst_candidates": 0, "hearst_proper": 0,
                 "hearst_pronoun": 0, "hearst_generic": 0,
                 "parent_rejected": 0}
        # текущая статистика — чтобы _arg_ok мог считать отфильтрованное по причинам
        self._cur_stats = stats
        # ЖАНР текста (языковой признак, lang/ru/genre.py): проза/прямая речь
        # получают меньше доверия (sleep_config: prose 0.45, character_speech
        # 0.2) — знание из них идёт в карантин, а не в граф. Явно заданный
        # source_type (вызывающий знает лучше) не перетираем.
        if not getattr(self, "source_type", None):
            try:
                from lang.ru import genre as _genre
                self.source_type = _genre.classify(text)
            except Exception:  # noqa: BLE001 - жанр не должен ронять обучение
                pass
        if getattr(self, "source_type", None):
            stats["genre"] = self.source_type
        # ПРОХОД 1: выучить новые слова (карточки с обязательным description)
        self._teach_new_words(text, stats, document_id=doc_id)
        # ПРОХОД 1а: глаголам текста — карточки действий (понималка читает
        # действие по id; без карточки событие теряет действие)
        self._teach_verb_cards(text, stats)
        # ПРОХОД 1б: имена смыслов RuWordNet — «ТЕРЯТЬ ДОВЕРИЕ»,
        # «ОКАЗАТЬ ДОВЕРИЕ» — связи «действие -> объект» (INCREASES/DECREASES)
        sense_rows = self._all_sense_names()
        for concept in self._extract_concepts(text):
            self._teach_rwn_sense_names(concept, stats, sense_rows=sense_rows)
        # ПРОХОД 1в: понятие-отношение становится ЯЩИКОМ (сборка из RWN)
        concepts = self._extract_concepts(text)
        for concept in concepts:
            self._teach_relation_box(concept, stats, sense_rows=sense_rows)
        # ПРОХОД 1г: у кого есть общий смысл RWN с ящиком — тому key_box
        box_words = {}
        for concept in concepts:
            meta = self.writer._entity_cache.get(concept) or {}
            if not isinstance(meta, dict) or not meta.get("box"):
                continue
            try:
                box_words[concept] = [s["id"] for s in lexicon._synsets_of(concept)]
            except Exception:
                pass
        if box_words:
            related_map = self._rwn_related_map()
            for concept in concepts:
                self._teach_key_box(concept, box_words, stats, related_map)
        # ПРОХОД 2: определить связи между понятиями
        for sent in self.sentences(text):
            # кандидаты «вид — класс» (Хёрст) — в карантин, не в базу
            self._learn_hearst(sent, stats, document_id=doc_id)
            # длинное научное предложение разбираем также ПО КЛАУЗАМ:
            # «...метильные группы привлекают белки с доменами, которые
            # уплотняют хроматин» — в полном предложении подлежащее теряется,
            # в клаузе оно видно. Делим по запятой/двоеточию/точке с запятой.
            units = [sent]
            if len(_WORD_RE.findall(sent)) > 12:
                for part in re.split(r"[,;:]\s*", sent):
                    part = part.strip()
                    if len(_WORD_RE.findall(part)) < 3:
                        continue
                    # берём только клаузы С ГЛАГОЛОМ (сказуемым):
                    # «уровень кислорода в атмосфере» — это группа
                    # существительного, из неё родится мусорное подлежащее «уровень»
                    toks = self._tokens_with_morph(part)
                    if any(t["pos"] in ("VERB", "INFN", "PRTS", "GRND", "PRTF")
                           for t in toks):
                        units.append(part)
            for unit in units:
                if len(units) > 1 and unit is not sent:
                    unit = self._resolve_clause_anaphor(unit, sent)
                self._pass2(unit, stats)
        # Общий шаблон модели знания/эмоции (данные: knowledge_template.json)
        # и единичные ручные правки (данные: manual_notes.json). Шаблон
        # добавляется, только если учитель построил ящик отношения.
        try:
            from engine.knowledge_model import attach_model
            attach_model(self.writer)
        except Exception:
            pass
        try:
            from teachers.manual_notes import apply_manual_notes
            apply_manual_notes(self.writer)
        except Exception:
            pass
        self.writer.save()
        return stats

    def _learn_hearst(self, sent: str, stats: dict,
                      document_id: str = "") -> None:
        """Извлечь пары «вид — класс» и положить их в карантин.

        В базу и в staging-черновик ничего не пишется: `candidate` — отдельная
        таблица с происхождением (источник, шаблон, предложение). Повышение
        в IS_A — задача следующей фазы, поэтому даже правильная пара здесь
        остаётся кандидатом.
        """
        local = {}
        pairs = hearst.extract(sent, stats=local)
        stats["hearst_candidates"] += len(pairs)
        stats["hearst_proper"] += (local.get("proper_children", 0)
                                   + local.get("proper_parents", 0))
        stats["hearst_pronoun"] += local.get("pronoun_children", 0)
        stats["hearst_generic"] += local.get("generic_parents", 0)

        store = getattr(self.writer, "store", None)
        if not pairs or store is None:
            return
        for item in pairs:
            try:
                store.add_candidate(
                    item["child"], item["parent"],
                    source=item.get("source", "hearst"),
                    pattern=item.get("pattern", ""),
                    documents=1, trust=0.5, status="quarantine",
                    provenance={
                        "module": "lang.ru.hearst",
                        "sentence": item.get("sentence", ""),
                        "child_phrase": item.get("child_phrase", ""),
                        "parent_phrase": item.get("parent_phrase", ""),
                        "document": document_id,
                        "labels": _labels_dict(getattr(self, "_cur_labels", None)),
                    },
                )
            except Exception:
                # Кандидат — вспомогательный канал: его сбой не должен
                # отменять уже извлечённые основные связи.
                stats["hearst_errors"] = stats.get("hearst_errors", 0) + 1


    def _resolve_clause_anaphor(self, clause: str, full: str) -> str:
        """Подставляет подлежащее вместо местоимения в клаузе.

        «…поскольку он поддерживает уровень кислорода» — «он» надо понять как
        подлежащее всего предложения, иначе анализатор возьмёт за подлежащее
        «уровень» и выучит мусор. Подлежащее полного предложения берётся из
        уже выученной связки (svязи учителя), а не из приблизительного падежа:
        порядок слов в научной фразе инвертирован («невозможна жизнь»).
        """
        if not _tp.ANAPHORA_RE.search(clause):
            return clause
        prev = self._subject_of(full)
        if not prev:
            return clause
        return _tp.ANAPHORA_RE.sub(prev, clause, count=1)

    def _subject_of(self, sent: str) -> str:
        """Подлежащее-существительное предложения для разрешения анафоры.

        В научном тексте порядок слов инвертирован, поэтому просто «первое
        сущ. в им. падеже» неверно (в «Невозможна жизнь организмов» возьмёт
        из группы род. падежа). Берём первое сущ., которое стоит перед
        ФИНИТНЫМ глаголом (VERB) — это подлежащее прямого порядка; если
        такого нет — первое сущ. в любом падеже.
        """
        toks = self._tokens_with_morph(sent)
        first_noun = ""
        for i, t in enumerate(toks):
            if t["pos"] != "NOUN":
                continue
            if not first_noun:
                first_noun = t["lemma"]
            if any(x["pos"] in ("VERB", "INFN") for x in toks[i + 1:]):
                return t["lemma"]
        return first_noun

    _COMPARATIVE_END_RE = re.compile(r"[,;:—]")

    def _strip_comparative_tail(self, sent: str) -> str:
        """Отрезать сравнительный оборот, сохранив главную часть клаузы.

        «Тон наставника снижает напряжение, словно прохладная вода» ->
        «Тон наставника снижает напряжение». Образ — не знание, но он не
        должен отменять главную часть (раньше is_hedged выбрасывал ВСЮ клаузу).

        Если после удаления оборота не остаётся сказуемого (главной части
        нет), возвращаем исходное — тогда is_hedged отбросит клаузу целиком.
        Обрываем оборот по границе клаузы (запятая/двоеточие/точка с запятой/
        тире), а не до конца предложения: «… словно вода: следствие» сохраняет
        «следствие».
        """
        pos = link_verbs.find_comparative_marker(sent)
        if not pos:
            return sent
        start, end = pos
        prefix = sent[:start].rstrip(" ,;:—-")
        rest = sent[end:]
        boundary = self._COMPARATIVE_END_RE.search(rest)
        if boundary:
            rest = rest[boundary.start():]
        else:
            rest = ""
        if not prefix:
            # образ стоял в начале: главная часть и есть «хвост»
            cleaned = rest.lstrip(" ,;:—-").strip()
        elif not rest:
            cleaned = prefix
        else:
            # сохраняем границу клаузы, чтобы не склеить два сказуемых
            punct, tail = rest[0], rest[1:].lstrip()
            if punct == "—":
                cleaned = f"{prefix} — {tail}".strip()
            else:
                cleaned = f"{prefix}{punct} {tail}".strip()
        toks = self._tokens_with_morph(cleaned)
        if not any(t["pos"] in ("VERB", "INFN", "PRTS", "GRND", "PRTF")
                   for t in toks):
            return sent
        return cleaned

    def _record_episode(self, sent: str, stats: dict = None) -> None:
        """Единичный случай/реплика — в журнал эпизодов, не в базу.

        Правило берётся у маршрутизатора (`router.route`), чтобы не заводить
        второй список «что такое эпизод». Порядок внутри документа — счётчик
        уже записанных эпизодов этого документа.
        """
        labels = getattr(self._cur_labels, "as_dict", lambda: {})() \
            if getattr(self, "_cur_labels", None) is not None else {}
        try:
            decision = route_module.route(
                labels, source_type=getattr(self, "source_type",
                                            _DEFAULT_SOURCE_TYPE),
                pattern="clause",
                confidence=float(getattr(self.writer, "cur_confidence", 0.5)))
            if decision != route_module.EPISODE:
                return
            store = getattr(self.writer, "store", None)
            if store is None:
                return
            document = getattr(self, "_document_id", "") or ""
            ordinal = getattr(self, "_episode_ordinal", 0)
            store.add_episode(text=sent, labels=labels, document=document,
                              ordinal=ordinal, source="clause")
            self._episode_ordinal = ordinal + 1
            if stats is not None:
                stats["route_episode"] = stats.get("route_episode", 0) + 1
        except Exception:  # noqa: BLE001 - журнал не должен ронять обучение
            pass

    def _labels_for(self, sent: str, stats: dict):
        """Посчитать ярлыки клаузы и свести их в счётчики статистики."""
        try:
            tokens = self._tokens_with_morph(sent)
            labels = label_module.label_sentence(tokens, sent, _MORPH)
        except Exception:  # noqa: BLE001 - ярлыки вспомогательны
            return None
        stats[f"label_aspect_{labels.aspect}"] = \
            stats.get(f"label_aspect_{labels.aspect}", 0) + 1
        stats[f"label_kind_{labels.kind}"] = \
            stats.get(f"label_kind_{labels.kind}", 0) + 1
        if labels.polarity < 0:
            stats["label_negated"] = stats.get("label_negated", 0) + 1
        if labels.speech:
            stats["label_speech"] = stats.get("label_speech", 0) + 1
        if labels.irrealis:
            stats["label_irrealis"] = stats.get("label_irrealis", 0) + 1
        return labels

    def _pass2(self, sent: str, stats: dict) -> None:
        """Разбирает одно предложение/клаузу в связи (Проход 2).

        Модальность и образ/чужое мнение определяются здесь и действуют на
        всю клаузу:
          - клауза с маркером образа/мнения («будто», «казалось», «был
            уверен») — НЕ источник знания: связи не пишутся (только слова
            выучены в Проходе 1).
          - модальные маркеры («может», «иногда», «редко») понижают
            уверенность ребра: may / probably_not.
        """
        sent = self._strip_comparative_tail(sent)
        # Ярлыки разбора (фаза 2 задания 3): считаются ЗДЕСЬ и действуют на
        # всю клаузу. Они не выбрасывают единицу (это делает маршрутизатор
        # фазы 3), а едут с кандидатом в `provenance['labels']`.
        self._cur_labels = self._labels_for(sent, stats)
        # Контекст для карантина (фаза 3): маршрутизатор читает его из
        # writer при каждом add_synapse.
        self.writer.cur_labels = (self._cur_labels.as_dict()
                                 if self._cur_labels is not None else {})
        # Эпизод идёт в журнал сразу по ярлыку, ДО разбора связей: единичный
        # случай или реплика не станут знанием, даже если разбор что-то нашёл.
        self._record_episode(sent, stats)
        self.writer.cur_sentence = sent
        self.writer.cur_document = getattr(self, "_document_id", "")
        self.writer.cur_source_type = getattr(self, "source_type",
                                             _DEFAULT_SOURCE_TYPE)
        if link_verbs.is_hedged(sent):
            # образ/чужое мнение — не источник знания: связей нет.
            # Эпизод всё равно в журнал: это единичный случай, а не знание.
            self._record_episode(sent)
            # модальность сбрасываем, чтобы не утекла в следующую клаузу
            self._cur_modality = "must"
            self.writer.cur_modality = "must"
            stats["skipped_hedge"] = stats.get("skipped_hedge", 0) + 1
            return
        self._cur_modality = link_verbs.detect_modality(sent)
        # одна точка правды: все прямые add_synapse тоже получат модальность
        self.writer.cur_modality = self._cur_modality
        stats["modality_" + self._cur_modality] = \
            stats.get("modality_" + self._cur_modality, 0) + 1
        # Модальность тоже нужна карантину: may != must. Веса — в конфиге.
        self.writer.cur_confidence = float(
            (route_module.load_config().get("modality_confidence") or {})
            .get(self._cur_modality, 0.5))
        # «X использует A,B,C, чтобы создавать D» (ищем по всему предложению)
        utm = self._analyze_use_to_make(sent)
        if utm:
            subj, ingredients, acts = utm
            stats["use_to_make"] += 1
            self._teach_use_to_make(subj, ingredients, acts, stats)
        # «за Y отвечает X» (по всему предложению, напр. внутри «где за ... отвечает X»)
        resp = self._analyze_responsible(sent)
        if resp:
            action, obj, subj = resp
            stats["responsible"] += 1
            self._teach_responsible(action, obj, subj, stats)
        # «X может/способна Y» — по первой клаузе (ищем по всему предложению)
        cd = self._analyze_can_do(sent)
        if cd:
            subj, verb, obj = cd
            if subj and verb and obj:
                stats["can_do"] += 1
                self._teach_can_do(subj, verb, obj, stats)
        # «X создаёт Y»
        cause = self._analyze_causes(sent)
        if cause:
            subj, obj = cause
            stats["causes"] += 1
            self._teach_causes(subj, obj, stats)
        # «X поддерживает/выделяет/содержит Y» (только если не сработал use_to_make:
        #  у них один «шанс» на предложение, чтобы не дублировать действия из «чтобы»)
        if not utm:
            bv = self._analyze_bind_verb(sent)
            if bv:
                subj, verb, rel, obj = bv
                stats["bind_verb"] += 1
                self._teach_bind_verb(subj, verb, rel, obj, stats)
        # научная инверсия «На X влияют A, B и C» -> источники CAUSES X.
        # Обрабатываем ДО link_verb: «влияют» есть в link_verbs (CAUSES) и
        # активный разбор дал бы мусорное «сплочённость CAUSES уровень».
        ib = self._analyze_influenced_by(sent)
        if ib:
            target, sources = ib
            stats["influenced_by"] = stats.get("influenced_by", 0) + 1
            self._teach_influenced_by(target, sources, stats)
        # запрет/помеха: «X запрещает Y» -> X PREVENTS Y
        pr = self._analyze_prohibition(sent)
        if pr:
            self._teach_prohibition(*pr, stats)
        # ИЗМЕНЕНИЕ СВОЙСТВА: «точность падает, количество ошибок растёт».
        # Факт изменения — в карточку понятия (trend); связь с толчком —
        # из придаточного условия «когда ... ускориться».
        # ПРЕКРАЩЕНИЕ: «человек перестаёт замечать ошибки» -> DECREASES
        stp = self._analyze_stop(sent)
        if stp:
            self._teach_stop(*stp, stats)
        ch = self._analyze_change(sent)
        if ch:
            cond = self._condition_span(sent)
            # ТОЛЧОК — ближайшее к следствию действие условия (последний
            # глагол придаточного): «…и пытается ускориться» -> ускориться.
            # Остальные глаголы — обстоятельство (повторяющаяся неудача).
            all_agents = self._condition_agents(cond[0]) if cond else []
            agents = all_agents[-1:] if all_agents else []
            cond_text = self._condition_text(cond[0]) if cond else ""
            for name, sign, verb in ch:
                self._teach_change(name, sign, verb, stats)
                for agent in agents:
                    self._teach_condition_link(agent, name, sign,
                                               cond_text, stats)
        # субстантивированное прилагательное-дополнение: «остановился на
        # красный» — прилагательное в роли имени (объект предлога)
        so = self._analyze_substantive_object(sent)
        if so:
            self._teach_substantive_object(*so, stats)
        # «X зависит от A, B и C» -> факторы CAUSES X
        dp = self._analyze_depends_on(sent)
        if dp:
            target, factors = dp
            stats["depends_on"] = stats.get("depends_on", 0) + 1
            self._teach_depends_on(target, factors, stats)
        # «для X необходимы A, B и C» -> X REQUIRES A/B/C
        rq = self._analyze_requires_list(sent)
        if rq:
            target, items = rq
            stats["requires_list"] = stats.get("requires_list", 0) + 1
            self._teach_requires_list(target, items, stats)
        # именная причинная связка «X является причиной Y» / «X является
        # следствием Y»: разбирается ДО общей рамки «являться → IS_A»
        cn = self._analyze_cause_noun(sent)
        if cn:
            source, target = cn
            stats["cause_noun"] = stats.get("cause_noun", 0) + 1
            self._teach_cause_noun(source, target, stats)
        # «X следует из Y» / «Из Y следует X» -> X DEPENDS_ON Y (следование)
        ff = self._analyze_follows_from(sent)
        if ff:
            subj, base = ff
            stats["follows_from"] = stats.get("follows_from", 0) + 1
            self._teach_follows_from(subj, base, stats)
        # пассивная причина «Y обусловлено/вызвано X» -> источник CAUSES Y
        pc = self._analyze_passive_cause(sent)
        if pc:
            source, target = pc
            stats["passive_cause"] = stats.get("passive_cause", 0) + 1
            self._teach_passive_cause(source, target, stats)
        # «D создаётся/образуется из A и B» -> D REQUIRES A/B
        mf = self._analyze_made_from(sent)
        if mf:
            product, mats = mf
            stats["made_from"] = stats.get("made_from", 0) + 1
            self._teach_made_from(product, mats, stats)
        # составное подлежащее + связка: «A, B и C [создают/усиливают] D»
        es = self._analyze_enum_subject(sent)
        if es:
            subjects, rel, obj = es
            stats["enum_subject"] = stats.get("enum_subject", 0) + 1
            self._teach_enum_subject(subjects, rel, obj, stats)
        # служебная связка «X вызывает/усиливает/состоит из Y»
        # (общий ресурс link_verbs; связка не создаёт карточку-действие).
        # Пропускаем, если инверсия влияния уже дала правильные источники.
        lv = None if ib else self._analyze_link_verb(sent)
        if lv:
            subj, obj, rel, direction = lv
            stats["link_verbs"] += 1
            self._teach_link_verb(subj, obj, rel, direction, stats)
        # локативная связка «в МЕСТЕ хранится/есть СОДЕРЖИМОЕ»
        # (общий ресурс link_verbs не трогаем: рамка своя, с предлогом-местом)
        lc = self._analyze_locative(sent)
        if lc:
            place, content = lc
            stats["locative"] += 1
            self._teach_locative(place, content, stats)
        # научные связки: «способствует формированию», «коррелирует с»,
        # «проявляется в», «характеризуется» (DAT/твор./предл. падеж)
        for sl in (self._analyze_science_link(sent) or []):
            self._teach_science_link(*sl, stats)
        # определение: X — это Y (ищем по всему предложению)
        defn = self._analyze_definition(sent)
        if defn:
            subj, parent, pred = defn
            stats["definitions"] += 1
            self._teach_definition(subj, parent, pred, stats)
        # называние: X называют Y
        naming = self._analyze_naming(sent)
        if naming:
            qualifier, name, base = naming
            stats["naming"] += 1
            self._teach_naming(base, name, stats)

    # ── обучение конструкциям ──

    def _teach_definition(self, subj, parent, pred, stats):
        """«X — это Y»: X IS_A Y (родитель), X description из предиката."""
        self.writer.cur_pattern = "definition_is_a"
        # Пустой субъект/родитель — не определение, а обрывок предложения.
        # Пропускаем: пустая лемма в карточке — мусор в базе, а не знание.
        if not (subj or "").strip() or not (parent or "").strip():
            return
        # создаём родителя, если нет (одна ступень)
        self.writer.add_entity(parent, {"kind": "class"}, parent=None)
        parent = self._gate_parent(subj, parent, "definition", stats,
                                   confidence=0.8)
        card = self.writer.add_entity(subj, {"kind": "entity",
                                             "description": pred[:220]},
                                      parent=parent or None)
        if parent:
            self._link_is_a(subj, parent)
        stats["entities"] += 1

    def _teach_naming(self, base, name, stats):
        """«сильный дождь называют ливнем»: ливень IS_A дождь."""
        self.writer.cur_pattern = "naming_is_a"
        if not base:
            base = name
        self.writer.add_entity(base, {"kind": "entity"}, parent=None)
        accepted = self._gate_parent(name, base, "naming", stats,
                                     confidence=0.8)
        self.writer.add_entity(name, {"kind": "entity"}, parent=accepted or None)
        if accepted:
            self._link_is_a(name, accepted)
        stats["entities"] += 1

    def _action_card(self, verb: str) -> None:
        """Карточка действия; языковая помета восприятия из RuWordNet."""
        fields = {"kind": "action"}
        if verb and lexicon.perception_mark(verb):
            fields["semantic"] = "perception"
        self.writer.add_entity(verb, fields, parent=None)

    def _teach_verb_cards(self, text: str, stats: dict) -> None:
        """ПРОХОД 1а: карточка на каждый глагол текста, если её ещё нет.

        Понималка читает действие по id карточки: глагол без карточки —
        событие без действия. Поэтому глаголу текста нужна карточка
        (kind=action) с определением из RuWordNet (если есть).
        """
        seen = set()
        for sent in self.sentences(text):
            for tok in self._tokens_with_morph(sent):
                if tok.get("pos") not in ("VERB", "INFN", "GRND", "PRTF",
                                          "PRTS"):
                    continue
                verb = tok.get("lemma") or ""
                if not verb or verb in seen or verb in _SERVICE:
                    continue
                seen.add(verb)
                meta = self.writer._entity_cache.get(verb)
                if isinstance(meta, dict) and meta.get("id"):
                    continue
                rw = lexicon.ruwordnet_pick(
                    verb, self._text_context(text), use_wikt=False) or {}
                fields = {"kind": "action"}
                desc = rw.get("description") or ""
                if desc:
                    fields["description"] = desc[:220]
                if rw.get("synonyms"):
                    fields["synonyms"] = rw["synonyms"]
                if lexicon.perception_mark(verb):
                    fields["semantic"] = "perception"
                self.writer.add_entity(verb, fields, parent=None)
                stats["action_cards"] = stats.get("action_cards", 0) + 1

    def _teach_can_do(self, subj, verb, obj, stats):
        """«вода способна гасить огонь»: вода can_do гасить, гасить OBJECT_OF огонь.

        Модальность ребра — ЯВНО по семантическому классу: способность
        даёт must, склонность/предположение — may (аудит 19.12.2026).
        """
        self.writer.cur_pattern = "can_do"
        cls, mod = self._can_do_class(
            getattr(self.writer, "cur_sentence", "") or "")
        subj, verb, obj = _lemma(subj), _lemma(verb), _lemma(obj)
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        self._action_card(verb)
        self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
        self._add_can_do(subj, verb, modality=mod, semantic_class=cls)
        self._link_object_of(verb, obj)
        stats["entities"] += 3

    def _teach_causes(self, subj, obj, stats):
        """«пожар создаёт высокую температуру»: пожар CAUSES температура."""
        self.writer.cur_pattern = "causes_verb"
        subj, obj = _lemma(subj), _lemma(obj)
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
        self._link_causes(subj, obj)
        stats["entities"] += 2

    def _teach_use_to_make(self, subj, ingredients, acts, stats):
        """«X использует A,B,C, чтобы создавать D и выделять E»: X CAUSES D,
        X CAUSES E, D/E REQUIRES {A,B,C}."""
        self.writer.cur_pattern = "use_to_make"
        subj = _lemma(subj)
        ing = [_lemma(i) for i in ingredients if i]
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        for i in ing:
            self.writer.add_entity(i, {"kind": "entity"}, parent=None)
        for verb, obj in acts:
            verb = _lemma(verb)
            obj = _lemma(obj) if obj else ""
            if obj:
                self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
                # X создаёт/выделяет D
                self._link_causes(subj, obj)
                # D требует ингредиентов (для «из чего D»)
                for i in ing:
                    self._link_requires(obj, i)
        stats["entities"] += 1 + len(ing)

    def _teach_responsible(self, action, obj, subj, stats):
        """«за захват света отвечает хлорофилл»: хлорофилл can_do захват,
        захват OBJECT_OF свет."""
        self.writer.cur_pattern = "responsible"
        action = _lemma(action)
        obj = _lemma(obj) if obj else ""
        subj = _lemma(subj)
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        self._action_card(action)
        self._add_can_do(subj, action)
        if obj:
            self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
            self._link_object_of(action, obj)
        stats["entities"] += 2

    def _teach_bind_verb(self, subj, verb, rel, obj, stats):
        """«X поддерживает/выделяет/содержит Y»: X REL_CAN_DO verb, verb OBJECT_OF Y."""
        self.writer.cur_pattern = "bind_verb"
        subj, verb, obj = _lemma(subj), _lemma(verb), _lemma(obj)
        # служебное слово («и», «эта») — ошибка разбора, не знание
        if subj in _SERVICE or obj in _SERVICE:
            return
        # служебные слова/предикативы/инфинитивы — не аргументы связи (п. б)
        if not self._arg_ok(subj) or not self._arg_ok(obj) \
                or not self._arg_ok(verb, allow_infinitive=True):
            return
        # общая голова без зависимого («рост»/«рост спроса») — дотягиваем (F)
        subj = self._expand_truncated_head(subj)
        obj = self._expand_truncated_head(obj)
        # омонимичный аргумент («белки» = белка/белок) — пропускаем (A)
        if self._is_ambiguous_homonym(subj) or self._is_ambiguous_homonym(obj):
            return
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        self._action_card(verb)
        self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
        self._add_can_do(subj, verb)
        self._link_object_of(verb, obj)
        # дополнительная смысловая связь (CAUSES/REQUIRES/HAS_PART)
        c, o = self._id_of(subj), self._id_of(obj)
        if c and o and c != o:
            self.writer.add_synapse(c, o, rel, 200)
        stats["entities"] += 3

    def _teach_link_verb(self, subj, obj, rel, direction, stats):
        """Связка «X вызывает/усиливает/состоит из Y»: синапс между участниками.

        В отличие от обычных глаголов-действий, САМА связка карточкой НЕ
        создаётся (она не сущность): только сущности участников и синапс.
        Направление: src->dst (субъект -> объект) либо dst<-src (субъект
        содержит/является объектом: объект остаётся самостоятельной сущностью,
        но смысловая стрелка идёт объект -> субъект для структуры).
        """
        self.writer.cur_pattern = "link_verb"
        subj, obj = _lemma(subj), _lemma(obj)
        if not subj or not obj or subj == obj:
            return
        # НИКОГДА не связываем служебными словами («и», «эта», «такой»...):
        # местоимение/союз/предлог — не понятие. Такая находка — всегда ошибка
        # разбора подлежащего, а не знание.
        if subj in _SERVICE or obj in _SERVICE:
            return
        # служебные слова/предикативы/инфинитивы — не аргументы связи (п. б)
        if not self._arg_ok(subj) or not self._arg_ok(obj):
            return
        # общая голова без зависимого («рост»/«рост спроса») — дотягиваем (F)
        subj = self._expand_truncated_head(subj)
        obj = self._expand_truncated_head(obj)
        # омонимичный аргумент («белки» = белка/белок) — пропускаем (A)
        if self._is_ambiguous_homonym(subj) or self._is_ambiguous_homonym(obj):
            return
        # сущности участников (оба — понятия, не связки)
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
        c, o = self._id_of(subj), self._id_of(obj)
        if not c or not o or c == o:
            return
        # синапс субъект -> объект (тип CAUSES/INCREASES/DECREASES/IS_A/REQUIRES
        # уже несёт смысл; direction лишь документирует рамку)
        self.writer.add_synapse(c, o, rel, 200)
        stats["entities"] += 2

    # ── связи ──

    def _arg_ok(self, word, stats=None, allow_infinitive=False) -> bool:
        """Годится ли аргумент связи (решения Виктора, пп. 2 и 6).

        Всё решается на ФОРМЕ слова и на МНОЖЕСТВЕ разборов, без списков
        предметных слов. Запреты:
          * служебная лемма (союз/предлог/частица/местоимение, модальный и
            вспомогательный глагол, предикатив) — ресурс
            `lang/ru/service_words.py`;
          * часть речи вне именной группы: наречие, предлог, союз, частица,
            местоимение, глагол;
          * числительное: `NUMR` либо счётное прилагательное (граммема
            `Anum`: «один», «второй») — «один термометр» не понятие;
          * голова не существительное (признак в роли понятия) либо головы
            нет вовсе (фраза из одних прилагательных).
        Слоговая позиция действия (`allow_infinitive=True`) принимает
        инфинитив/причастие: «умеет ЛЕТАТЬ».
        Отфильтрованное не пропадает молча — считается по причинам.
        """
        stats = self._cur_stats if stats is None else stats
        raw = (word or "").strip()
        if not raw:
            return self._reject_arg(stats, "filtered_service_pos")
        tokens = [t for t in self._tokens_with_morph(raw)
                  if t.get("pos") != "PUNCT"]
        if not tokens:
            return self._reject_arg(stats, "filtered_service_pos")

        # 1) служебные леммы и части речи вне именной группы
        for t in tokens:
            lw = t.get("lemma") or ""
            if lw in service_words.SERVICE_VERBS:
                return self._reject_arg(stats, "filtered_service_verb")
            if lw in service_words.PREDICATIVES:
                return self._reject_arg(stats, "filtered_service_predicative")
            if lw in service_words.FUNCTION_WORDS:
                return self._reject_arg(stats, "filtered_service_function")
            if t.get("pos") in ("ADVB", "PREP", "CONJ", "PRCL", "NPRO",
                                "INTJ", "VERB", "GRND"):
                return self._reject_arg(stats, "filtered_service_pos")

        # 2) позиция действия: инфинитив/причастие — законный участник
        if allow_infinitive and tokens[-1].get("pos") in ("INFN", "PRTF",
                                                          "PRTS", "GRND"):
            return True

        # 3) числительное (NUMR или счётное прилагательное по граммеме Anum)
        for t in tokens:
            readings = self._readings(t)
            if t.get("pos") == "NUMR" or any(r.get("anum") for r in readings):
                return self._reject_arg(stats, "filtered_numeral")

        # 3а) местоименное прилагательное (граммема Apro: «любой», «другой»,
        #     «каждый», «такой») — тоже НЕ понятие. Слово «любой» без
        #     существительного ни на что не указывает: из него рождались
        #     «движение REL_CAN_DO запретить», «запретить OBJECT_OF любой».
        #     Решается по граммеме, а не списком слов: «красный», «военный»
        #     — ADJF без Apro и остаются понятиями.
        for t in tokens:
            if any(r.get("apro") for r in self._readings(t)):
                return self._reject_arg(stats, "filtered_pronoun_adjective")

        # 4) голова группы: слово, которое не может быть определением
        idx = self.head_index(tokens)
        if idx < 0:
            return self._reject_arg(stats, "filtered_adjective_head")
        head_pos = tokens[idx].get("pos")
        if head_pos not in ("NOUN", "PROPN", "NPRO"):
            return self._reject_arg(stats, "filtered_service_pos")

        # 5) Согласование определения с головой проверять здесь НЕЛЬЗЯ:
        #    аргумент приходит уже в нормальной форме (леммами), а лемма
        #    прилагательного — мужской род единственного числа («атмосферный»
        #    от «атмосферное явление»). Сравнение рода на леммах отвергало бы
        #    верные группы. Согласование проверяется ОДИН раз и там, где есть
        #    форма слова — в `full_noun_group`; сюда попадает уже собранная
        #    группа, и повторная проверка только портит.
        if idx > 0:
            for prev in tokens[:idx]:
                if self.is_modifier(prev) and not self.agrees(tokens[idx], prev):
                    # это НЕ отказ: причина считается, группа остаётся
                    if stats is not None:
                        stats["soft_disagreement"] = \
                            stats.get("soft_disagreement", 0) + 1
        return True

    def _reject_arg(self, stats, key: str) -> bool:
        """Учесть отфильтрованный аргумент по причине (не молча) и вернуть False."""
        if stats is not None:
            stats[key] = stats.get(key, 0) + 1
        return False

    def _id_of(self, lemma):
        # ТОЛЬКО точный ключ: разрешение синонимов здесь давало ложные связки
        # («материал», «растение» становились источниками) — синоним и точка
        # входа в базу это разные вещи, связка пишется на точное слово.
        meta = self.writer._entity_cache.get(lemma)
        if isinstance(meta, dict) and "id" in meta:
            return int(meta["id"])
        # Исключение — СОСТАВНЫЕ имена («движение транспорта»): RWN дал это
        # выражение синонимом «движения», и add_entity честно положил его в
        # synonyms. Однословная омонимия — другое дело (там синоним может быть
        # другим значением), а составное имя — это то же понятие.
        if lemma and " " in lemma:
            try:
                canon, card = self.writer.find_existing(lemma)
            except Exception:
                return None
            if isinstance(card, dict) and "id" in card:
                return int(card["id"])
        return None

    def _link_is_a(self, child, parent):
        if not self._arg_ok(child) or not self._arg_ok(parent):
            return
        c, p = self._id_of(child), self._id_of(parent)
        if c and p and c != p:
            self.writer.add_synapse(c, p, "IS_A", 255)

    def _add_can_do(self, subj, verb, modality=None, semantic_class=None):
        # модальные/вспомогательные глаголы, предикативы, инфинитивы и
        # служебные слова — не аргументы связи (п. б).
        if not self._arg_ok(subj) or not self._arg_ok(verb,
                                                       allow_infinitive=True):
            return
        # служебное слово («и», «эта») — не понятие: такая находка всегда
        # ошибка разбора подлежащего, а не знание.
        if _lemma(subj) in _SERVICE or _lemma(verb) in _SERVICE:
            return
        # can_do и в поле карточки, и связью REL_CAN_DO
        meta = self.writer._entity_cache.get(subj)
        if isinstance(meta, dict):
            meta.setdefault("can_do", [])
            if verb not in meta["can_do"]:
                meta["can_do"].append(verb)
            self.writer._write_back(subj, meta)
        c, v = self._id_of(subj), self._id_of(verb)
        if c and v:
            kw = {}
            if modality:
                kw["modality"] = modality
            if semantic_class:
                kw["condition"] = "class:%s" % semantic_class
            self.writer.add_synapse(c, v, "REL_CAN_DO", 200, **kw)

    def _link_object_of(self, verb, obj, substantive: bool = False):
        """Синапс «глагол ОБЪЕКТ». `substantive=True` — объект-
        субстантивированное прилагательное («остановился на красный»):
        это законная голова, хотя `_arg_ok` обычно требует NOUN.
        Исключение узкое — только для этой рамки.
        """
        if not self._arg_ok(verb, allow_infinitive=True):
            return
        if not substantive and not self._arg_ok(obj):
            return
        if _lemma(verb) in _SERVICE or _lemma(obj) in _SERVICE:
            return
        v, o = self._id_of(verb), self._id_of(obj)
        if v and o and v != o:
            self.writer.add_synapse(v, o, "OBJECT_OF", 255)

    # Общие головные слова, которые без родительного зависимого усечены
    # («сила» вместо «сила тока», «рост» вместо «рост спроса»).
    _GENERIC_HEADS = _tw._GENERIC_HEADS

    def _expand_truncated_head(self, word) -> str:
        """Расширить общую голову родительным зависимым из текущего
        предложения («сила» -> «сила трения»). Всё прочее — как есть.

        Причина F: без этого аргумент терял зависимое слово и смысл
        («сила тока» -> «сила»). Если родительного нет — возвращаем слово.
        """
        lemma = _lemma(word)
        if not lemma or " " in lemma or lemma not in self._GENERIC_HEADS:
            return lemma
        sent = (getattr(self.writer, "cur_sentence", "") or "").lower()
        if not sent:
            return lemma
        toks = self._tokens_with_morph(sent)
        for i, t in enumerate(toks):
            if t["lemma"] != lemma:
                continue
            for nt in toks[i + 1:]:
                if _is_adjective(nt["lemma"]) or nt["lemma"] in self._MEASURE_WORDS:
                    continue
                if nt["pos"] == "NOUN" and nt.get("case") == "gent":
                    return lemma + " " + nt["lemma"]
                break
        return lemma

    def _is_ambiguous_homonym(self, word) -> bool:
        """True если слово (лемма) в текущем предложении — омоним с
        равновесными разборами («белки» = белка/белок, причина A).
        Такой аргумент нельзя разобрать в смысле без справочника —
        пропускаем связь («ложная связь хуже отсутствующей»).
        """
        lemma = _lemma(word)
        if _MORPH is None:
            return False
        if not lemma or " " in lemma:
            return False
        sent = (getattr(self.writer, "cur_sentence", "") or "").lower()
        if not sent:
            return False
        for tok in _WORD_RE.findall(sent):
            try:
                parses = _parse(tok)
            except Exception:
                continue
            if not parses:
                continue
            top = parses[0].score
            best = {p.normal_form for p in parses if p.score >= top - 1e-9}
            # токен-омоним, один из смыслов которого — наш аргумент
            if len(best) > 1 and lemma in best:
                return True
        return False

    def _link_causes(self, subj, obj):
        subj = self._expand_truncated_head(subj)
        obj = self._expand_truncated_head(obj)
        if not self._arg_ok(subj) or not self._arg_ok(obj):
            return
        if _lemma(subj) in _SERVICE or _lemma(obj) in _SERVICE:
            return
        if self._is_ambiguous_homonym(subj) or self._is_ambiguous_homonym(obj):
            return
        c, o = self._id_of(subj), self._id_of(obj)
        if c and o and c != o:
            self.writer.add_synapse(c, o, "CAUSES", 200)

    def _link_requires(self, product, ingredient):
        """Продукт требует/сделан из ингредиента (для «из чего D»)."""
        if not self._arg_ok(product) or not self._arg_ok(ingredient):
            return
        c, o = self._id_of(product), self._id_of(ingredient)
        if c and o and c != o:
            self.writer.add_synapse(c, o, "REQUIRES", 180)

    def _link_located_in(self, content, place):
        """Содержимое расположено в месте (для «где хранится X»)."""
        if not self._arg_ok(content) or not self._arg_ok(place):
            return
        c, p = self._id_of(content), self._id_of(place)
        if c and p and c != p:
            self.writer.add_synapse(c, p, "LOCATED_IN", 180)

    def _link(self, src, dst, rel, direction="src->dst", weight=180):
        """Связь по имени отношения.

        Падеж/направление из frames уже учтены ВЫЗЫВАЮЩИМ кодом: subj —
        подлежащее, obj — объект в нужном падеже. Синапс всегда идёт
        «subj -[REL]-> obj» (как в ir.REL: DEPENDS_ON = «X ЗАВИСИТ ОТ Y»).
        Параметр direction оставлен для совместимости сигнатуры.

        Модальность берётся из текущей клаузы (self._cur_modality): учитель
        выставляет её в _pass2 перед разбором единицы текста.
        """
        src = self._expand_truncated_head(src)
        dst = self._expand_truncated_head(dst)
        if not self._arg_ok(src) or not self._arg_ok(dst):
            return
        a, b = self._id_of(src), self._id_of(dst)
        if not a or not b or a == b:
            return
        if _lemma(src) in _SERVICE or _lemma(dst) in _SERVICE:
            return
        if self._is_ambiguous_homonym(src) or self._is_ambiguous_homonym(dst):
            return
        self.writer.add_synapse(a, b, rel, weight,
                                modality=getattr(self, "_cur_modality", "must"))

def train_text_file(path: str, writer: AmandaWriter = None) -> dict:
    """Тренирует учителя на текстовом файле (Python-модуль с TRAIN_TEXT)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("_corpus", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    text = getattr(mod, "TRAIN_TEXT", "")
    tt = TextTeacher(writer=writer)
    return tt.train(text)


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "experiments/rain_fire_corpus.py"
    st = train_text_file(path)
    print("train stats:", st)