#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""АВТОСБОРЩИК КАРТОЧЕК ПОНЯТИЙ (только чтение источников, без сети, без LLM).

Собирает карточки по слову из локальных энциклопедических источников:
  description — толкование синсета RuWordNet, иначе lead Викисловаря;
  parent      — гипероним синсета RuWordNet (одна ступень), иначе None;
  synonyms    — senses синсета + синонимы rusynonyms (с фильтром);
  relate      — related синсета + антонимы rusynonyms (тег [ant]);
  теги        — [slang] / [coll] / [childish] по словарям ниже,
                [ant] только в relate.

ПОЛИСЕМИЯ (§5): слово может дать НЕСКОЛЬКО карточек — по карточке на
каждый синсет RuWordNet («машина» → «автомобиль» и «техническое
устройство»). Ключ сущности — (lemma, description).

КАНОН (§4): если лемма — лишь форма другого слова (уменьшительная или
просторечная), карточка создаётся для КАНОНА, а слово уходит строкой
  {"lemma": "невезуха", "action": "синоним", "canon": "невезение"}
и сразу вписывается в synonyms карточки канона (с тегом, если нужно).
Канон ищется: (1) по Викисловарю — толкование сводится к слову из senses;
(2) по senses синсета (ПЕРО, ПЕРО ПТИЦ, ПЕРЫШКО → канон «перо»).

ЧТО УЖЕ В БАЗЕ (§6): перед сборкой слово ищется в SQLite-базе
(`entity.word_norm`, затем `synonym.form`). Найдено — карточка не
собирается, а возвращается пометка {status: "уже в базе", ...}.

Что собрать не удалось — попадает в spornye.json с причиной (там решает
модель или человек через карантин). В базу НИЧЕГО не пишет.

Запуск:
  cd /home/tohter/LipidQwen && .venv/bin/python Amanda/tools/cards_autobuild.py --word кошка
  .venv/bin/python Amanda/tools/cards_autobuild.py --words "кошка собака бегемот"
  .venv/bin/python Amanda/tools/cards_autobuild.py --list words.txt --out cards_ready.json
"""
import argparse
import json
import os
import re
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AMANDA = os.path.dirname(HERE)
ROOT = os.path.dirname(AMANDA)
# Amanda идёт ПЕРВОЙ: в корне есть свой пакет teachers и он перекрывает
# Amanda/teachers, если поставить ROOT раньше.
if AMANDA not in sys.path:
    sys.path.insert(0, AMANDA)
if ROOT not in sys.path:
    sys.path.append(ROOT)

from teachers import lexicon as lex  # noqa: E402
from tools.facts_probe import (  # noqa: E402
    _SYN, _ANT, _sqlite_lead, sqlite_lead_yo, WIKT, WIKI, _clean_graph)

MAX_GRAPH = 25
BASE_DB = os.path.join(AMANDA, "data", "lipid_base.db")

# --- классы-родители, которых нет в RuWordNet -----------------------------
# Наречия: RuWordNet их не знает вовсе (у синсета только N/Adj/V), поэтому
# родитель у всех наречий — класс «наречие» (решение Виктора). Список слов —
# данные, не код: Amanda/textbooks/lists/adverbs.txt (1000 наречий, по одному в строке).
ADVERBS_FILE = os.path.join(AMANDA, "textbooks", "lists", "adverbs.txt")
ADVERB_PARENT = "наречие"
_ADVERBS_CACHE = None


def _adverbs():
    """Множество наречий из textbooks/lists/adverbs.txt (читается один раз).

    Список — ДАННЫЕ (решение: «создать класс наречия вручную»), а не хардкод
    в коде. Файла нет — множество пустое (правило просто не работает).
    """
    global _ADVERBS_CACHE
    if _ADVERBS_CACHE is not None:
        return _ADVERBS_CACHE
    out = set()
    try:
        with open(ADVERBS_FILE, encoding="utf-8") as f:
            for line in f:
                w = line.strip().lower()
                if w:
                    out.add(norm(w))
    except OSError:
        pass
    _ADVERBS_CACHE = out
    return out


def _is_adverb(word):
    """Слово — наречие из нашего списка (textbooks/lists/adverbs.txt)?"""
    return norm(word) in _adverbs()

# --- цвета ----------------------------------------------------------------
# Решение Виктора: у всех цветов родитель — класс «цвет», а в описании
# хорошо бы сказать, чей это цвет (красный — цвет крови, белый — снега).
# Признак — по СИНСЕТУ, а не по списку слов: заголовок «X ЦВЕТ» или
# гипероним «ЦВЕТ, ОКРАСКА». Работает и для оттенков (алый, палевый…).
COLOR_PARENT = "цвет"
COLOR_HYPERNYM = "цвет, окраска"
# Ручные описания для цветов, у которых источник молчит или даёт мусор
# ({{значение, «относящийся к дереву апельсина»). Данные, не код: файл
# Amanda/textbooks/lists/colors_manual.json; правится человеком, цвета — их немного.
COLORS_MANUAL_FILE = os.path.join(AMANDA, "textbooks", "lists",
                                   "colors_manual.json")
_COLORS_MANUAL_CACHE = None


def _colors_manual():
    global _COLORS_MANUAL_CACHE
    if _COLORS_MANUAL_CACHE is not None:
        return _COLORS_MANUAL_CACHE
    try:
        with open(COLORS_MANUAL_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    _COLORS_MANUAL_CACHE = {norm(k): v for k, v in data.items()}
    return _COLORS_MANUAL_CACHE


def _is_color_synset(synset):
    """Синсет — про цвет? Заголовок «X ЦВЕТ» или гипероним «ЦВЕТ, ОКРАСКА»."""
    title = (synset.get("title") or "").upper().strip()
    if title.endswith(" ЦВЕТ") or title.endswith(" ЦВЕТА"):
        return True
    for h in (synset.get("hypernyms") or []):
        if norm(h) == norm(COLOR_HYPERNYM):
            return True
    return False


def _clean_definition(text):
    """Убрать мусор шаблонов Викисловаря из толкования."""
    t = (text or "").strip()
    if "{{" in t:
        t = t.split("{{")[0].strip()
    t = t.strip(" ;;,.")
    # «; с малой скоростью» — ведущая точка с запятой из шаблона
    t = t.lstrip("; ").strip()
    # мусор-пунктуация в начале («дура»: «, ; неумная, глупая женщина»)
    t = t.lstrip(",;:—- ").strip()
    if len(t) < 3 or t == "значение":
        return ""
    return t

# --- теги -----------------------------------------------------------------
# Сленг (жаргон): «тачка», «байк».
SLANG = {
    "тачка", "колымага", "драндулет", "велик", "мопед", "байк",
    "баранка", "сарай", "лихач", "трамка", "тормаз", "движок",
    "точило", "шайба", "рогатка", "ржавая", "ведро", "железка",
    "кидалово", "малява", "ксива", "менты", "хаза", "блат",
}
# Разговорное / просторечное ([coll]): «невезуха», «пруха».
COLL = {
    "невезуха", "пруха", "беспредел", "разборка", "замутить",
    "завала", "халтура", "халява", "лафа", "навар", "щупальца",
}
# Нецензурное ([vulgar]) — вручную, конвейером не добываем.
VULGAR = set()
# Детское слово-заменитель (ребёнок зовёт предмет вместо обычного слова).
# ВНИМАНИЕ: уменьшительные формы от леммы (самолётик, тротуарчик,
# скрепочка, карандашик, автобусик, бегемотик, канареечка, тормозок,
# ножнички) сюда НЕ входят — их вообще не пишем, см. _is_diminutive().
CHILDISH = {
    "бибика", "мурлыка", "киса", "киска", "бобик", "авка", "гавка",
    "мяу", "тявка", "дядя", "тётя",
}
# Слова-«заглушки»: родитель с таким именем ничего не классифицирует.
GENERIC_PARENTS = {
    "место", "объект", "предмет", "вещь", "нечто", "количество",
    "часть", "совокупность", "явление", "понятие", "нечто такое",
}
# Уменьшительные суффиксы: лемма + суффикс = форма того же слова.
DIM_SUFFIX = ("ик", "чик", "ок", "очк", "ечк", "ишк", "ушк", "юшк",
              "ышк", "ек", "к", "ц")

# Слова-«мусор» в графе rusynonyms (омонимы, ругательства, латиница,
# другая часть речи) — не берём ни при каких условия́х.
GRAPH_BLACKLIST = {
    "групповуха", "мосасыкл", "сарай", "богатырь", "driver",
    "нескладуха", "несоответствие", "пастель", "секатор", "дневка",
    "трелевочник", "втыкать", "горбатиться", "крот", "железный",
    "влюбиться", "вздорить", "давалка", "выдра", "дрек", "друг",
    "животное", "жить", "захват", "борт", "оружие", "физическое",
}

TAG_RE = re.compile(r"^\[([a-z]+)\]")

#: Вес тега тональности — единая инициализация (решение Виктора).
#: Дальше он корректируется обучением по учебным текстам.
SEM_WEIGHT = 50

#: Теги-поля карточки: имя в `properties` → что значит.
#: `sem:neg` — слово может быть ругательством (оценка «плохо»);
#: `sem:pos` — похвалой/комплиментом (оценка «хорошо»);
#: `anim` — одушевлённое (живое существо): только для него синонимы
#: обязаны совпадать по роду (Виктор).
SEM_TAGS = ("sem:neg", "sem:pos")
ANIM_TAG = "anim"


def sem_fields(word):
    """Тональность ОДНОЗНАЧНОГО слова → `{"sem:neg": 50}` / `sem:pos`.

    Источник — RuSentiLex 2017 (`tools/sem_probe.py`). РУГАТЕЛЬСТВО или
    КОМПЛИМЕНТ — это ОЦЕНКА ЧЕЛОВЕКА: существительное/прилагательное с
    источником `opinion` («дура», «умница», «хам»). Глаголы тоже бывают
    negative, но это действие, а не оценка — тег НЕ ставится.

    Многозначное слово сюда НЕ попадает (у «скотины» «негодяй» = negative,
    «животное» = neutral) — для него `sem_fields_for(word, description)`.
    """
    return _sem_by_rows(word, rows_filter=None)


def sem_fields_for(word, description, synset_id=None):
    """Тональность ЗНАЧЕНИЯ: синсет карточки ↔ понятие РуТез из словаря.

    У многозначных RuSentiLex даёт оценку ПО ЗНАЧЕНИЯМ, а имя значения —
    понятие РуТез в 6-м поле («скотина»: НЕГОДЯЙ = negative,
    СЕЛЬСКОХОЗЯЙСТВЕННОЕ ЖИВОТНОЕ = neutral).

    Как связываем: слово из понятия РуТез («негодяй») ищем в RuWordNet и
    берём его СИНСЕТ. Если этот синсет — тот же, что у карточки (synset_id),
    оценка наша. Это надёжнее сверки слов толкования: у «скотины»
    толкование «низкий в нравственном отношении человек…» слова «негодяй»
    не содержит, а синсет — тот же (111273-N).
    """
    w = (word or "").strip().lower()
    desc = (description or "").strip().lower()
    if not w:
        return {}
    try:
        from tools import sem_probe
    except Exception:
        return {}
    info = sem_probe.sentiment_of(w)
    if not info:
        return {}
    rows = [r for r in (info.get("all") or [])
            if (r.get("pos") or "") in ("Noun", "Adj")
            and (r.get("source") or "") == "opinion"]
    if not rows:
        return {}
    # 1. точная связка по синсету RuWordNet
    if synset_id:
        own_ids = _concept_synset_ids(rows)
        if synset_id in own_ids:
            return _sem_of_row(own_ids[synset_id])
        # синсет не совпал ни с одним понятием — оценку не берём
        if own_ids:
            return {}
    # 2. запасной путь: слова толкования ↔ имя понятия РуТез
    if not desc:
        return {}
    desc_stems = {_stem(x) for x in re.findall(r"[а-яё-]+", desc)
                  if len(x) >= 3}
    if not desc_stems:
        return {}
    for row in rows:
        concept = (row.get("concept") or "").strip('"').lower()
        if not concept:
            continue
        cw = {_stem(x) for x in re.findall(r"[а-яё-]+", concept)
              if len(x) >= 3}
        if cw & desc_stems:
            return _sem_of_row(row)
    return {}


def _sem_of_row(row):
    sent = (row or {}).get("sentiment") or ""
    if sent == "negative":
        return {"sem:neg": SEM_WEIGHT}
    if sent == "positive":
        return {"sem:pos": SEM_WEIGHT}
    return {}


def _concept_synset_ids(rows):
    """Синсеты RuWordNet для понятий РуТез: {synset_id: row}.

    «НЕГОДЯЙ» → синсет 111273-N (тот же, что у «скотины»-оценки и
    «свиньи»-оценки). Одно понятие — может дать несколько синсетов.
    """
    out = {}
    try:
        from teachers import lexicon as lex
        wn = lex._rwn()
    except Exception:
        return out
    for row in rows:
        concept = (row.get("concept") or "").strip('"').strip().lower()
        if not concept:
            continue
        words = [concept] + re.findall(r"[а-яё-]+", concept)
        for cw in words:
            if not cw:
                continue
            try:
                senses = wn.get_senses(cw)
            except Exception:
                senses = []
            for s in senses:
                sid = str(getattr(s.synset, "id", ""))
                if sid:
                    out.setdefault(sid, row)
            if senses:
                break
    return out


def _sem_by_rows(word, rows_filter=None):
    """Общий разбор: оценка-обращение среди строк RuSentiLex.

    Многозначное слово (есть opinion-строка со своим понятием РуТез и
    ДРУГИЕ значения — не-opinion или другое понятие) не получает тег
    на слово целиком: значение выбирает `sem_fields_for` по толкованию.
    """
    try:
        from tools import sem_probe
    except Exception:
        return {}
    w = (word or "").strip().lower()
    if not w:
        return {}
    info = sem_probe.sentiment_of(w)
    if not info:
        return {}
    rows = info.get("all") or []
    # оценка-обращение: сущ./прил. + opinion
    eval_rows = [r for r in rows
                 if (r.get("pos") or "") in ("Noun", "Adj")
                 and (r.get("source") or "") == "opinion"]
    if not eval_rows:
        return {}
    # многозначное: есть значение БЕЗ оценки (или с другим понятием) —
    # тег на слово целиком не ставим (тег пойдёт по толкованию)
    if len(rows) > len(eval_rows):
        return {}
    if len({(r.get("concept") or "") for r in rows}) > 1:
        return {}
    sentiments = {r.get("sentiment") for r in eval_rows}
    if len(sentiments) > 1:
        return {}
    sent = next(iter(sentiments)) or ""
    if sent == "negative":
        return {"sem:neg": SEM_WEIGHT}
    if sent == "positive":
        return {"sem:pos": SEM_WEIGHT}
    return {}


def split_tag(word):
    """'[slang]колымага' → ('slang', 'колымага'); без тега → (None, word)."""
    m = TAG_RE.match(word)
    if m:
        return m.group(1), word[m.end():]
    return None, word


def norm(s):
    return s.replace("ё", "е").replace("Ё", "Е").lower()


def _stem(s):
    """Грубая основа слова: без конечной гласной/ь и без окончания
    («ножницы» → «ножниц», «ножничка» → «ножнич»)."""
    w = norm(s)
    if w and w[-1] in "аоыуеиёьйя":
        w = w[:-1]
    if len(w) > 4 and w[-1] in "ыи":
        w = w[:-1]
    return w


def _is_diminutive(lemma, word):
    """word — уменьшительная форма от lemma? (самолётик от самолёт).

    Сравниваем по СУХОЙ основе (без последних 1-2 букв), чтобы ловить
    чередования: перо → пёрышко, утка → утёнок, лист → листик.
    """
    a, b = norm(lemma), norm(word)
    if a == b:
        return False
    # прямая основа (лист → листик)
    if b.startswith(a):
        tail = b[len(a):]
        if len(tail) <= 6 and any(tail == s or tail.startswith(s[:2])
                                  for s in DIM_SUFFIX):
            return True
    # основа без конечной гласной (или ь) + чередование:
    # перо→пёрышко, утка→утёнок, мышь→мышка
    stem = a[:-1] if a and a[-1] in "аоыуеиёь" else a
    if len(stem) >= 3 and b.startswith(stem):
        tail = b[len(stem):]
        if len(tail) <= 4 and any(tail.startswith(s[:2])
                                  for s in DIM_SUFFIX):
            return True
    return False


def _tag(word, lem=None):
    """Пометить слово тегом стиля, если оно в словарях."""
    w = word.strip()
    n = norm(w)
    if n in {norm(x) for x in SLANG}:
        return "[slang]" + w
    if n in {norm(x) for x in COLL}:
        return "[coll]" + w
    if n in {norm(x) for x in VULGAR}:
        return "[vulgar]" + w
    if n in {norm(x) for x in CHILDISH}:
        return "[childish]" + w
    return w


def _clean_word(w, lem, description=None, parent=None):
    """Отсеять слова, которые не должны попасть в synonyms/relate."""
    w = w.strip().lower()
    if len(w) < 2 or "?" in w or w.startswith("-"):
        return None
    if w == lem.lower():
        return None
    if norm(w) == norm(lem):
        return None
    if not all("а" <= c <= "я" or c == "ё" or c in "- " for c in w):
        return None  # латиница / цифры — нельзя (§6.7)
    if _is_diminutive(lem, w):
        return None  # уменьшительная форма — не синоним (§2.1)
    # род согласуется ТОЛЬКО у одушевлённых (Виктор): у «машины»
    # синоним «техническое устройство» остаётся, хотя оно другого рода.
    # Одушевлённость — по морфологии, а если она молчит («трус», «ссыкло»)
    # — по описанию/родителю: «человек, легко поддающийся…» → «трусиха»
    # (жен.) к «трусу» (муж.) НЕ идёт.
    if anim_field(lem, description, parent) and not _same_gender(lem, w):
        return None
    return w


# --- род: синоним должен согласовываться с леммой ------------------------
_MORPH = None


def _morph():
    global _MORPH
    if _MORPH is None:
        try:
            from pymorphy3 import MorphAnalyzer
            _MORPH = MorphAnalyzer()
        except Exception:
            _MORPH = False
    return _MORPH or None


def _gender_of(word):
    """Род слова по pymorphy3: 'masc'/'femn'/'neut' или None.

    Для словосочетания («дурак набитый», «олух царя небесного») берём
    род ПЕРВОЙ ГОЛОВЫ-существительного: pymorphy разбирает всё выражение
    как прилагательное/причастие и даёт мужской род без POS=NOUN.
    None — род не определяется (несогласуемое, общий род «балда»,
    «глупышка»): такие НЕ фильтруем.
    """
    m = _morph()
    if not m:
        return None
    w = word.strip().lower()
    if not w:
        return None
    try:
        ps = m.parse(w)
    except Exception:
        return None
    if not ps:
        return None
    tag = ps[0].tag
    # существительное целиком — род прямо в разборе
    if tag.POS == "NOUN" and tag.gender in ("masc", "femn", "neut"):
        return tag.gender
    # словосочетание/нестандартный разбор — смотрим первую голову
    if " " in w:
        head = w.split()[0]
        try:
            hp = m.parse(head)
        except Exception:
            return None
        for p in hp:
            if p.tag.POS == "NOUN" and p.tag.gender in ("masc", "femn", "neut"):
                return p.tag.gender
    return None


#: Слова-признаки одушевлённости в описании/родителе. pymorphy не всегда
#: знает anim («трус», «ссыкло» — NOUN без anim), а толкование прямо
#: говорит: «человек, легко поддающийся…», родитель — «человек по характеру».
ANIM_HINTS = ("человек", "люди", "животное", "птица", "зверь", "рыба",
              "насекомое", "млекопитающее", "существо")


def anim_field(word, description=None, parent=None):
    """Одушевлённость слова → `{"anim": 1}` либо `{}`.

    Решение Виктора: не отдельное поле, а тег `[anim]` в `properties`.
    Род синонимов применяется ТОЛЬКО к одушевлённым: у «машины»
    (неодушевлённой) синоним «техническое устройство» остаётся,
    хотя опо другого рода. У «дуры» — отсекается «дурак».

    Сначала пробуем морфологию (pymorphy3). У части слов она НЕ помечает
    одушевлённость («трус», «ссыкло») — тогда смотрим описание и родителя:
    толкование «человек, легко поддающийся чувству страха…» и родитель
    «человек по характеру» прямо называют живое существо.
    """
    m = _morph()
    if m:
        try:
            ps = m.parse(word.strip().lower())
        except Exception:
            ps = []
        if ps:
            tag = ps[0].tag
            if tag.POS == "NOUN" and "anim" in tag:
                return {ANIM_TAG: 1}
    # морфология не знает — смотрим описание/родителя
    for text in (description, parent):
        t = (text or "").strip().lower()
        if not t:
            continue
        for hint in ANIM_HINTS:
            if t.startswith(hint) or (" " + hint) in t or (hint + " ") in t:
                return {ANIM_TAG: 1}
    return {}


def _same_gender(lem, word, mon_accused=False):
    """Согласуется ли синоним с леммой по роду.

    RuWordNet не различает род в синсете: «ГЛУПЫЙ ЧЕЛОВЕК» содержит и
    «дурак» (муж.), и «идиотка» (жен.). Карточка «дура» (женщина) не
    должна получать мужские синонимы. Если род хотя бы одного из двух
    не определён — не мешаем (фильтруем только явное расхождение).
    """
    gl, gw = _gender_of(lem), _gender_of(word)
    if gl is None or gw is None:
        return True
    return gl == gw


# --- база: что уже есть (§6) ---------------------------------------------
_BASE_CACHE = {}


def _base_lookup(word):
    """Найти слово в SQLite-базе: лемма или синоним.

    Возвращает {'status': 'уже в базе'|'синоним существующего',
                'canon': каноническая лемма, 'entity_id': int,
                'empty': bool} или None.
    Поиск по индексам idx_entity_word_norm / idx_synonym_form (~10 мкс).
    ВАЖНО: store пишет word_norm как word.lower(), т.е. С «ё» («жёлтый»),
    а norm() делает ё→е. Поэтому ищем по ОБОИМ написаниям, иначе все
    ё-слова (жёлтый, чёрный, зелёный) в базе «не находились».
    """
    if not os.path.exists(BASE_DB):
        return None
    raw = word.strip().lower()
    variants = {norm(raw), raw}
    try:
        if "con" not in _BASE_CACHE:
            _BASE_CACHE["con"] = sqlite3.connect(
                "file:%s?mode=ro" % BASE_DB, uri=True)
        con = _BASE_CACHE["con"]
        row = None
        for w in variants:
            row = con.execute(
                "select id, word from entity where word_norm=? limit 1",
                (w,)).fetchone()
            if row:
                break
        if not row:
            # ё-независимый запасной путь («желтый» ↔ «жёлтый»)
            row = con.execute(
                "select id, word from entity where"
                " lower(replace(word_norm,'ё','е'))=? limit 1",
                (norm(raw),)).fetchone()
        if row:
            # Сущность в базе есть — но ПУСТАЯ (без описания)? Тогда не
            # «уже в базе», а дыра, которую надо заполнить: иначе «красный»
            # молча выпадает (entity 6122: только синоним «красноватый»).
            desc = con.execute(
                "select description from entity where id=? limit 1",
                (row[0],)).fetchone()
            empty = not (desc and (desc[0] or "").strip())
            return {"status": "уже в базе", "canon": row[1],
                    "entity_id": int(row[0]), "empty": bool(empty)}
        row = None
        for w in variants:
            row = con.execute(
                "select entity_id from synonym where form=? limit 1",
                (w,)).fetchone()
            if row:
                break
        if not row:
            row = con.execute(
                "select entity_id from synonym where"
                " lower(replace(form,'ё','е'))=? limit 1",
                (norm(raw),)).fetchone()
        if row:
            e = con.execute("select word from entity where id=? limit 1",
                            (row[0],)).fetchone()
            if e:
                return {"status": "синоним существующего", "canon": e[0],
                        "entity_id": int(row[0])}
    except Exception:
        return None
    return None


# --- RuWordNet ------------------------------------------------------------
def _synset_info(sid):
    """Синсет RuWordNet по id: definition/senses/hypernyms/related/antonyms."""
    s = None
    for cand in (lex._synsets_of_by_id if hasattr(lex, "_synsets_of_by_id")
                 else None,):
        pass
    return s


def _rwn_synsets(word):
    """Все синсеты слова (через lexicon: там ё→е и кэш). Список словарей."""
    try:
        synsets = lex._synsets_of(word.strip().lower())
    except Exception:
        synsets = None
    if not synsets:
        return []
    out = []
    for s in synsets:
        related, antonyms = [], []
        try:
            import ruwordnet
            rwn = ruwordnet.RuWordNet()
            syn = rwn.get_synset_by_id(s["id"])
            related = [r.title.strip() for r in (syn.related or [])] \
                if syn else []
            antonyms = [a.title.strip() for a in (syn.antonyms or [])] \
                if syn else []
        except Exception:
            pass
        out.append({
            "id": s.get("id", ""),
            "title": (s.get("title") or "").strip(),
            "definition": (s.get("definition") or "").strip(),
            "senses": list(s.get("senses") or []),
            "hypernyms": list(s.get("hypernyms") or []),
            "related": related,
            "antonyms": antonyms,
        })
    return out


def _synset_group(word, synsets):
    """Оставить синсеты, где лемма есть в senses, и отфильтровать мусор.

    У RuWordNet senses бывают общими для heteronym-групп («ВИЛКА, ПРОПАСТЬ,
    НОЖНИЦЫ МЕЖДУ») — лемма там есть, но значение чужое. Поэтому:
      * если есть синсеты С ОПРЕДЕЛЕНИЕМ — берём только их (у чужих
        значений определения обычно нет: «РАЗРЫВ (НЕСООТВЕТСТВИЕ)» у ножниц);
      * если определенье нет ни у кого — берём все, но предпочитаем те,
        где заголовок начинается с леммы («КАРАНДАШ», а не «КОСМЕТИЧЕСКИЙ
        КАРАНДАШ»).
    """
    w = norm(word)
    keep = [s for s in synsets if w in {norm(x) for x in s["senses"]}]
    if not keep:
        keep = list(synsets)
    # §5 ПОЛИСЕМИЯ: синсет «чей» — если заголовок это сам синоним-ряд,
    # в котором лемма — равноправное имя («ТЕХНИЧЕСКОЕ УСТРОЙСТВО» у машины:
    # senses = аппаратура, машина, техника, …). А при stick-hub-мусоре
    # («НОЖНИЦЫ» в синсете «ВИЛКА, ПРОПАСТЬ, РАЗРЫВ») заголовок НЕ из ряда,
    # а senses содержат чужие однословные леммы.
    with_def = [s for s in keep if s.get("definition")]
    # «свой» синсет: лемма в заголовке ИЛИ заголовок — ряд синонимов из
    # senses («СОБРАТЬСЯ, ВОЗНАМЕРИТЬСЯ») ИЛИ заголовок есть в senses
    # («БЕСПОКОИТЬСЯ» для «думать»), и — если заголовок ни то ни другое —
    # он всё равно свой при наличии глоссы (определения): «МЫСЛИТЕЛЬНЫЙ
    # ПРОЦЕСС» — законное значение глагола «думать». Не своим остаётся
    # stick-hub-мусор без глоссы («РАЗРЫВ (НЕСООТВЕТСТВИЕ)» у ножниц).
    def _own_synset(s):
        t = norm(s.get("title", ""))
        sens = {norm(x) for x in s["senses"]}
        if not t:
            return True
        if w in t or t in sens:
            return True
        parts = [x.strip() for x in t.split(",") if x.strip()]
        if parts and all(p in sens for p in parts):
            return True
        if s.get("definition") and w in sens:
            return True
        return False
    if len(keep) > 1:
        own = [s for s in keep if _own_synset(s)]
        if own:
            # «свои» синсеты есть — берём именно их (и НЕ режем по
            # наличию definition: иначе у полисемного слова терялось бы
            # целое значение, у которого глоссы нет: «машина» →
            # «техническое устройство»).
            keep = own
            pref = [s for s in keep
                    if norm(s.get("title", "")).startswith(w)]
            # заголовок начинается с леммы — явно «про это слово»
            # («КАРАНДАШ», а не «КОСМЕТИЧЕСКИЙ КАРАНДАШ» — но если и
            # тот и другой имеют глоссу, это полисемия: «мышь» →
            # «МЫШЬ» и «КОМПЬЮТЕРНАЯ МЫШЬ»).
            if pref:
                both_glossed = (all(s.get("definition") for s in keep)
                                and all(s.get("definition") for s in pref))
                return keep if both_glossed else pref
            return keep
    with_def = [s for s in keep if s.get("definition")]
    if with_def:
        return with_def
    pref = [s for s in keep if norm(s.get("title", "")).startswith(w)]
    return pref or keep


def _agrees(synset_definition, lead):
    """Совпадает ли толкование синсета с lead статьи по смыслу?"""
    if not synset_definition or not lead:
        return False
    wa = {w for w in re.findall(r"[\w\u0400-\u04ff]+", norm(synset_definition))
          if len(w) >= 5}
    wb = {w for w in re.findall(r"[\w\u0400-\u04ff]+", norm(lead))
          if len(w) >= 5}
    if not wa or not wb:
        return False
    if len(wa & wb) >= 2:
        return True
    # однокоренные: "электрическая" ~ "электрический"
    sa = {w[:max(4, len(w) - 3)] for w in wa}
    sb = {w[:max(4, len(w) - 3)] for w in wb}
    return len(sa & sb) >= 1


# --- канон (§4) -----------------------------------------------------------
def _canon_of_senses(word, synset):
    """Канон по senses синсета: 'ПЕРО', 'ПЕРО ПТИЦ', 'ПЕРЫШКО' → 'перо'.

    Канон — только когда САМО СЛОВО является уменьшительной формой
    (суффикс ик/чик/ок/очк/ишк/ушк/ышк...). Иначе слово — полноправное имя
    понятия («машина» рядом с «автомобилем» — не форма, а синоним).
    """
    w = norm(word)
    title = {norm(x.strip()) for x in
             re.split(r"[,;]", (synset.get("title") or "")) if x.strip()}
    cands = []
    for s in synset.get("senses") or []:
        n = norm(s.strip())
        if not n or n == w:
            continue
        if " " in n:
            continue                      # «ПЕРО ПТИЦ» — не канон, а уточнение
        # заголовок синсета (список через запятую) — не имя понятия сам по
        # себе, но если заголовок — «БАНТ, БАНТИК», то его части — синонимы;
        # канон всё равно определится правилом уменьшительности
        if n in title and not _is_diminutive(n, word):
            continue
        # слово-форма: каноном может быть только слово, от которого оно
        # образовано уменьшительным суффиксом (лист-ик → лист)
        if not _is_diminutive(n, word):
            continue
        cands.append(s.strip().lower())
    if cands:
        cands.sort(key=lambda x: (len(x), x))
        return cands[0]
    return None

def _canon_by_wikt(word, synset):
    """Канон по Викисловарю: толкование слова сводится к другому слову.

    «невезуха: постоянные неудачи, невезение» + senses синсета → канон
    «невезение». Требуем, чтобы найденное слово было в senses синсета,
    НЕ было синонимом самого слова-заголовка и стояло как короткое
    существительное в толковании (а не часть длинной фразы).
    """
    lead = (_sqlite_lead(WIKT, word) or "").strip().lower()
    if not lead:
        return None
    senses = [norm(s) for s in (synset.get("senses") or [])]
    w = norm(word)
    # слова толкования
    words = [x for x in re.findall(r"[а-яё]+", lead)]
    hits = []
    for i, x in enumerate(words):
        if x == w:
            continue
        if x in senses:
            # толкование должно быть КОРОТКИМ (2-4 слова) — ссылка на другое
            # слово, а не развёрнутое определение (иначе «автомобиль» →
            # «машина» по слову в длинном толковании)
            hits.append(x)
    if len(words) <= 4 and len(hits) == 1:
        return hits[0]
    # длинное толкование: искать конструкцию «X; Y»/«, Y» в самом конце.
    # Но только когда слово и впрямь ФОРМА (уменьшительное/просторечное):
    # иначе «автомобиль» сводился бы к «машине» (слово стоит в конце его
    # длинного толкования) — а это равноправный синоним, не форма.
    if not _is_form_word(word):
        return None
    tail = re.split(r"[,;]", lead.strip(" ."))[-1].strip()
    if tail and norm(tail) != w and norm(tail) in senses and \
            len(tail.split()) <= 2:
        return tail
    return None


def _is_form_word(word):
    """Слово похоже на уменьшительную/просторечную ФОРМУ другого слова.

    Такие слова сводятся к канону («невезуха» → «невезение»). Не путать
    с полноправными именами («машина» — не форма от «автомобиля»).
    """
    w = norm(word)
    for suf in DIM_SUFFIX:
        if len(w) > len(suf) + 2 and w.endswith(suf):
            return True
    for suf in ("ух", "юх", "ово", "ево"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            return True
    return False


def _parent_from_wikt(word):
    """Родитель из lead Викисловаря: «из семейства ...», «птица ...»."""
    w = _sqlite_lead(WIKT, word) or ""
    for marker in ("из семейства", "семейства"):
        if marker in w:
            tail = w.split(marker, 1)[1].strip().strip(".,;:")
            tail = tail.split(" ")[0].strip(".,;:")
            if tail and not _is_diminutive(word, tail):
                return tail.lower()
    return None



def _pos_of(word):
    """Часть речи слова по морфологии (pymorphy3) или None."""
    m = _morph()
    if not m:
        return None
    try:
        return m.parse(word)[0].tag.POS
    except Exception:
        return None


def _same_pos(lemma, word):
    """Слово и кандидат одной части речи? None у любого — не проверяем."""
    a, b = _pos_of(lemma), _pos_of(word)
    if not a or not b:
        return True
    return a == b

def _canon_by_wikt_plain(word):
    """Канон по одному толкованию Викисловаря (когда RuWordNet молчит).

    «пруха: удача, везение» → первый годный кандидат, у которого есть
    синсеты RuWordNet: «удача» (106660-N). Толкование должно быть
    КОРОТКИМ перечислением синонимов, а не описанием.
    """
    lead = (_sqlite_lead(WIKT, word) or "").strip().lower()
    if not lead:
        return None
    parts = [x.strip() for x in re.split(r"[,;]", lead.strip(" ."))]
    cands = []
    for x in parts[:3]:
        x = x.strip(" .")
        if not x or x == norm(word):
            continue
        if len(x.split()) > 2 or len(x) < 3:
            continue
        if not all("а" <= c <= "я" or c == "ё" or c == "-" for c in x):
            continue
        # кандидат годится только если у него есть синсет RuWordNet
        # и он той же части речи: «мудак: подлый, низкий человек» — канон
        # НЕ «подлый» (прилагательное у существительного).
        if _rwn_synsets(x) and _same_pos(word, x):
            cands.append(x)
    return cands[0] if cands else None


def _parent_lookup(word):
    """Найти родителя для слова через его синсеты (для канона)."""
    syns = _synset_group(word, _rwn_synsets(word))
    if syns and syns[0]["hypernyms"]:
        return syns[0]["hypernyms"][0].lower()
    return _parent_from_wikt(word)


# --- сборка ---------------------------------------------------------------
def _fill(synset, lem, card, reasons):
    """Заполнить карточку из одного синсета."""
    if synset.get("id"):
        # служебное: к какому синсету относится карточка (нужен для
        # сверки тональности значения с понятием РуТез); в базу не пишется
        card["_synset_id"] = str(synset["id"])
    card["description"] = _clean_definition(synset["definition"])
    if _is_color_synset(synset):
        # все цвета — потомки класса «цвет» (решение Виктора)
        card["parent"] = COLOR_PARENT
        # человек просил описание через образ («цвет снега, крови») —
        # оно точнее и понятнее, чем сухая дефиниция синсета
        man = _colors_manual().get(norm(lem))
        if man:
            card["description"] = man
    elif synset["hypernyms"]:
        card["parent"] = synset["hypernyms"][0].lower()
    # ОДУШЕВЛЁННОСТЬ нужна УЖЕ ЗДЕСЬ (фильтр синонимов по роду). Определение
    # синсета часто пустое («трус»), а описание приходит из Викисловаря
    # позже (_fallback_description) — поэтому тянем его сейчас, до фильтра:
    # описание «человек, легко поддающийся…» делает «трус» одушевлённым,
    # и «трусиха» (жен.) в синонимы не идёт.
    if not card["description"]:
        w = sqlite_lead_yo(WIKT, lem)
        if w:
            card["description"] = _clean_definition(w)
    had_senses = False
    for s in synset["senses"]:
        cw = _clean_word(s, lem, card.get("description"), card.get("parent"))
        if cw and cw not in card["synonyms"]:
            card["synonyms"].append(_tag(cw, lem))
        if cw is not None or norm(s) != norm(lem):
            had_senses = True
    # синсет синонимы ДАЛ (даже если род их отсеял: у «труса» отсеклась
    # «трусиха») — это НЕ «синсет однолеммный», подпорка графом тут не
    # нужна: иначе в карточку лезет шум из графа («буря», «душа», «кровь»).
    card["_had_senses"] = had_senses
    for r in synset["related"]:
        first = r.split(",")[0].split("(")[0].strip()
        cw = _clean_word(first, lem, card.get("description"), card.get("parent"))
        if cw and cw not in card["relate"]:
            card["relate"].append(_tag(cw, lem))


def _fallback_description(card, lem, reasons):
    """Описание, если синсет молчал: ручное (цвета), Викисловарь, Википедия."""
    if card["description"]:
        return True
    # ручное описание цвета (Виктор: цвета — вручную, их немного)
    man = _colors_manual().get(norm(lem))
    if man:
        card["description"] = man
        return True
    w = sqlite_lead_yo(WIKT, lem)
    if not w:
        w = _sqlite_lead(WIKI, lem.capitalize()) or _sqlite_lead(WIKI, lem)
    if w:
        # чистка та же, что для синсетов: в Викисловаре бывают
        # ведущие знаки («дура»: «, ; неумная, глупая женщина»)
        card["description"] = _clean_definition(w)
        if card["description"]:
            return True
    reasons.append("нет толкования")
    return False


def _finish(card, lem, reasons):
    """Добавить синонимы из графа, антонимы, проверить родителя."""
    # parent: если RuWordNet молчал — из lead Викисловаря
    if not card["parent"]:
        p = _parent_from_wikt(lem)
        if p:
            card["parent"] = p
    if not card["parent"]:
        reasons.append("нет родителя")
    elif norm(card["parent"]) in {norm(x) for x in GENERIC_PARENTS}:
        reasons.append("родитель-заглушка: %s" % card["parent"])

    # синонимы из графа rusynonyms — прямые соседи леммы.
    # Помеченные (сленг/разг./детское) берём всегда; нейтральные соседи
    # из сырого графа — ТОЛЬКО если синсет не дал ни одного синонима
    # (самолёт, тротуар, пешеход имеют однолеммные синсеты) и только из
    # «чистой» части графа (не чёрный список, не уменьшительные).
    graph = _SYN.get(norm(lem)) or set()
    known = {norm(split_tag(x)[1]) for x in card["synonyms"]}
    need_fill = not card["synonyms"] and not card.get("_had_senses")
    # Подпорка графом (нужна однолеммным синсетам: самолёт, тротуар,
    # пешеход) — берём только «чистые» соседи: НЕ из чёрного списка и
    # подтверждённые толкованием (lead) самого слова — иначе граф тащит
    # мусор («бант → шу», «ножницы → несоответствие»).
    _unconfirmed = []
    lead_here = ""
    if need_fill:
        lead_here = (_sqlite_lead(WIKT, lem) or "").lower()
    for g in _clean_graph(graph, MAX_GRAPH):
        cw = _clean_word(g, lem)
        if not cw or norm(cw) in known or len(card["synonyms"]) >= 12:
            continue
        if norm(cw) in {norm(x) for x in GRAPH_BLACKLIST}:
            continue
        if _tag(cw, lem) != cw or need_fill:
            # из графа берём только «чистое»: одно слово, без дефиса
            # и не составное («автотортуар» — производное от леммы)
            if need_fill and (norm(lem) in norm(cw)
                              and norm(cw) != norm(lem)):
                continue
            if need_fill and lead_here and norm(cw) not in lead_here \
                    and norm(cw)[:max(4, len(norm(cw)) - 3)] not in lead_here:
                # толкование слова не знает этого соседа — графу не верим
                # (но если ни один сосед не подтверждён, отступим ниже)
                _unconfirmed.append(cw)
                continue
            card["synonyms"].append(_tag(cw, lem))
            known.add(norm(cw))
            if need_fill and len(card["synonyms"]) >= 4:
                break
    # Отступной вариант: толкование вообще не помогло (самолёт: lead —
    # «летательный аппарат…», а граф даёт «авиалайнер, аэробус»). Берём
    # «чистых» неподтверждённых соседей, если иначе синонимов нет.
    if need_fill and not card["synonyms"]:
        for cw in _unconfirmed[:4]:
            if norm(cw) in known:
                continue
            # производные от леммы («гидроножница» к ножницам,
            # «микротрактор» к трактору) — не синонимы, а виды:
            # сверяем по основе (без конечной гласной/ь)
            sb, sw = _stem(norm(lem)), _stem(norm(cw))
            if sb and sw and (sb in sw or sw in sb):
                continue
            card["synonyms"].append(_tag(cw, lem))
            known.add(norm(cw))

    # антонимы — только из antonyms.adjlist, только в relate, с тегом [ant]
    ants = _clean_graph(_ANT.get(norm(lem)) or set(), 10)
    have = {norm(x) for x in card["relate"]}
    for a in ants:
        cw = _clean_word(a, lem)
        if not cw:
            continue
        tagged = "[ant]" + cw
        if tagged in card["relate"]:
            continue
        if norm(cw) in have:
            card["relate"] = [tagged if norm(x) == norm(cw) else x
                              for x in card["relate"]]
            continue
        card["relate"].append(tagged)

    # «нет синонимов» — это повод для спора, ТОЛЬКО когда синсет вообще
    # не дал senses (однолеммный синсет). Если senses были, но их отсёк
    # фильтр по роду («трус»: осталась одна «трусиха») — карточка честная,
    # без синонимов, спорить не о чем.
    if not card["synonyms"] and not card.get("_had_senses"):
        reasons.append("нет синонимов")
    if len(card["relate"]) > 8:
        card["relate"] = card["relate"][:8]

    # ТОНАЛЬНОСТЬ: слово может быть ругательством (`sem:neg`) или
    # похвалой (`sem:pos`) — оценка из RuSentiLex. Пишется в properties
    # с единым весом SEM_WEIGHT (50); у многозначных с разными оценками
    # тег НЕ ставится («ложная связь хуже пропущенной»).
    # Для многозначных сверяем с толкованием: если оно есть в словаре
    # как имя понятия РуТез — берём оценку именно этого значения.
    sem = sem_fields(lem)
    if not sem and (card.get("description") or card.get("_synset_id")):
        sem = sem_fields_for(lem, card.get("description"),
                             card.get("_synset_id"))
    if sem:
        props = card.setdefault("properties", {})
        props.update(sem)
    # ОДУШЕВЛЁННОСТЬ: тег `[anim]` в properties (решение Виктора).
    # Не отдельное поле: `animated` в базе остаётся, но автосборщик
    # помечает тегом — он же включает фильтр синонимов по роду.
    an = anim_field(lem, card.get("description"), card.get("parent"))
    if an:
        card.setdefault("properties", {}).update(an)
    # служебный синсет-код нужен был только для сверки — в карточку
    # (и тем более в базу) не идёт
    card.pop("_synset_id", None)
    card.pop("_had_senses", None)
    return card


def _make_card(lem):
    return {"lemma": lem, "description": "", "parent": None,
            "synonyms": [], "relate": []}


def _adverb_lead(word):
    """Толкование наречия из Викисловаря (чистое, без мусора).

    Викисловарь различает «ё» и «е» («вперёд» есть, «вперед» пусто),
    поэтому пробуем все варианты написания, как и для существительных.
    """
    lead = sqlite_lead_yo(WIKT, word) or ""
    lead = lead.strip().strip(";,.").strip()
    # служебный хвост-шаблон Викисловаря
    lead = lead.split("{{семантика")[0].strip()
    return lead.strip(" ;,.")


def _adverb_canon(word):
    """Канон наречия — по толкованию-ПЕРЕЧИСЛЕНИЮ синонимов.

    «неторопливо: медленно, не торопясь» → канон «медленно» (толкование
    состоит из наречий-синонимов, а не описывает смысл).
    «медленно: с малой скоростью, плавно» → НЕ перечисление (есть «с»,
    «малой», «скоростью» — описание) → «медленно» само себе канон.
    Защита от цикла: толкование кандидата не должно отсылать назад.
    """
    w = norm(word)
    if not _is_adverb(word):
        return None
    lead = _adverb_lead(word).lower()
    if not lead:
        return None
    # только перечисление: каждое слово толкования (после чистки скобок и
    # пунктуации) — либо наречие, либо деепричастие («не торопясь»)
    raw = lead.replace("(", " ").replace(")", " ").replace(";", ",")
    parts = [x.strip() for x in raw.split(",") if x.strip()]
    if not parts:
        return None
    cand_words = []
    for p in parts:
        toks = p.split()
        # слово-перечисление: короткое (1–2 слова) и без служебных слов
        if len(toks) > 2:
            return None
        for t in toks:
            # «не» разрешено (деепричастие «не торопясь»)
            if t in ("о", "в", "с", "на", "и", "по", "к", "для",
                     "при", "без", "из", "от", "до", "за"):
                return None
        if len(toks) == 1 and _is_adverb(toks[0]):
            cand_words.append(toks[0])
    if not cand_words:
        return None
    for c in cand_words[:3]:
        if norm(c) == w:
            continue
        cl = _adverb_lead(c)
        if not cl:
            continue
        # не циклимся: толкование кандидата не отсылает обратно к слову
        back = {norm(t) for t in re.findall(r"[\wё-]+", cl.lower())}
        if w in back:
            continue
        return c
    return None


def _build_adverb_cards(lem):
    """Карточка наречия: parent = «наречие», описание — Викисловарь.

    Синонимы — из графа rusynonyms; форма-синоним (неторопливо → медленно)
    карточку НЕ плодит, а становится синонимом в карточке канона (старое
    правило §4.6).
    """
    cards, aliases, sporn = [], [], []
    canon = _adverb_canon(lem)
    target = canon or lem
    target = canon or lem
    if canon:
        aliases.append({"lemma": lem, "action": "синоним", "canon": canon,
                        "reason": "синоним наречия"})

    card = _make_card(target)
    desc = _adverb_lead(target) or _adverb_lead(lem)
    card["description"] = desc
    card["parent"] = ADVERB_PARENT

    # синонимы — из графа rusynonyms, но ТОЛЬКО наречия (список textbooks/lists/adverbs.txt):
    # граф смешивает части речи, без фильтра «далеко» → бог, взять, витать.
    # Соседи вне списка не теряются — они получат свои карточки, когда
    # дойдёт очередь (канон/синоним).
    graph = _SYN.get(norm(target)) or set()
    for g in _clean_graph(graph, MAX_GRAPH):
        if not _is_adverb(g):
            continue
        cw = _clean_word(g, target)
        if not cw:
            continue
        nw = norm(cw)
        if nw == norm(target):
            continue
        if nw not in {norm(split_tag(x)[1]) for x in card["synonyms"]}:
            card["synonyms"].append(_tag(cw, target))
    # сама форма-синоним — в синонимы канона
    if canon and norm(lem) not in {norm(split_tag(x)[1])
                                   for x in card["synonyms"]}:
        card["synonyms"].append(_tag(lem, target))

    # антонимы — из графа, только наречия, в relate, с тегом [ant]
    for a in _clean_graph(_ANT.get(norm(target)) or set(), 10):
        if not _is_adverb(a):
            continue
        tagged = "[ant]" + a
        if tagged not in card["relate"]:
            card["relate"].append(tagged)
    if len(card["relate"]) > 8:
        card["relate"] = card["relate"][:8]

    if not card["description"]:
        sporn.append({"card": card, "reason": "наречие: нет толкования"})
        return cards, aliases, sporn
    if not card["synonyms"]:
        # синонимов нет — карточка всё равно годна (класс-родитель известен)
        pass
    cards.append(card)
    return cards, aliases, sporn


def build_cards(word):
    """Все карточки по слову. Возвращает (cards, aliases, spornye).

    cards   — список готовых карточек (по карточке на синсет/значение);
    aliases — список строк-синонимов существующих слов
              ({"lemma": ..., "action": "синоним", "canon": ...});
    spornye — список {"card": ..., "reason": ...} (решает модель/человек).
    """
    lem = word.strip().lower()
    cards, aliases, sporn = [], [], []

    # 1. Что уже есть в базе (§6): не плодим дубль — НО только когда других
    #    значений у слова нет. «Машина» уже синоним «автомобиля», однако и у
    #    неё самой (техническое устройство) есть своё значение — оно даёт
    #    карточку (§5, полисемия).
    hit = _base_lookup(lem)
    # Пустая сущность в базе (без описания) — не «готово», а дыра: собираем
    # карточку, чтобы дополнить её (команда Виктора: «красный» не должен
    # пропадать из-за пустой записи).
    if hit and hit.get("empty"):
        hit = None
    if hit and not _rwn_synsets(lem):
        aliases.append({"lemma": lem, "action": "синоним",
                        "canon": hit["canon"],
                        "reason": hit["status"]})
        return cards, aliases, sporn
    if hit:
        # в базе слово есть, но синсеты — проверим, есть ли У НИХ значение,
        # которого нет у найденного канона
        own = _synset_group(lem, _rwn_synsets(lem))
        canon_syns = _synset_group(hit["canon"],
                                   _rwn_synsets(hit["canon"]))
        canon_ids = {s["id"] for s in canon_syns}
        own = [s for s in own if s["id"] not in canon_ids]
        if not own:
            aliases.append({"lemma": lem, "action": "синоним",
                            "canon": hit["canon"],
                            "reason": hit["status"]})
            return cards, aliases, sporn
        aliases.append({"lemma": lem, "action": "синоним",
                        "canon": hit["canon"],
                        "reason": hit["status"]})
        # дальше собираем карточки по собственным (новым) значениям
        synsets = own
        lem_for_cards = lem
        return _cards_from_synsets(lem_for_cards, synsets, aliases, sporn,
                                   canon=None)

    # 1б. НАРЕЧИЯ: RuWordNet их не знает (у синсета только N/Adj/V), поэтому
    #      родитель — класс «наречие» (решение Виктора), описание — Викисловарь,
    #      синонимы — граф rusynonyms. Слово в списке — данные (textbooks/lists/adverbs.txt).
    if _is_adverb(lem):
        return _build_adverb_cards(lem)

    synsets = _synset_group(lem, _rwn_synsets(lem))

    # 2. Есть ли канон? Канон — только когда слово ФОРМА другого:
    #    (а) senses содержат слово, от которого оно образовано
    #        уменьшительным суффиксом (лист-ик → лист, мыш-к-а → мышь);
    #    (б) Викисловарь сводит толкование к слову из senses, и толкование
    #        короткое («невезуха: постоянные неудачи, невезение»).
    #    Полноправное имя («машина») канона НЕ имеет — это своё понятие.
    canon = None
    if synsets:
        s0 = synsets[0]
        canon = (_canon_of_senses(lem, s0)
                 or _canon_by_wikt(lem, s0))
        if canon and norm(canon) == norm(lem):
            canon = None
    else:
        # RuWordNet слова не знает (пруха, кидалово) — канон ищем по
        # короткому толкованию Викисловаря
        canon = _canon_by_wikt_plain(lem)
    if canon and _base_lookup(canon):
        # канон уже в базе — слово уходит к нему в синонимы
        aliases.append({"lemma": lem, "action": "синоним", "canon": canon,
                        "reason": "канон уже в базе"})
        return cards, aliases, sporn

    if not synsets:
        # 3. В RuWordNet слова нет, но есть КАНОН по Викисловарю (пруха→удача,
        #    кидалово→обман): собираем по синсетам канона — карточка канона,
        #    а слово уходит в её синонимы (с тегом).
        if canon and not _base_lookup(canon):
            csyn = _synset_group(canon, _rwn_synsets(canon))
            if csyn:
                return _cards_from_synsets(canon, csyn, aliases, sporn,
                                           canon=canon, word=lem)
        # 3б. Викисловарь токлько (1а)
        card = _make_card(canon or lem)
        if not _fallback_description(card, lem, []):
            sporn.append({"card": _make_card(lem),
                          "reason": "нет в RuWordNet и нет толкования"})
            return cards, aliases, sporn
        # родитель через сам Викисловарь, затем через синсеты канона
        p = None
        if canon:
            p = _parent_lookup(canon)
        if not p:
            p = _parent_from_wikt(lem)
        card["parent"] = p
        if canon or (norm(lem) in {norm(x) for x in COLL | SLANG}):
            card["synonyms"].append(_tag(lem, lem))
        card["description"] = card["description"]
        # синонимы/relate из графа
        _finish(card, card["lemma"], [])
        if not card["parent"]:
            sporn.append({"card": card, "reason": "нет в RuWordNet, родитель не найден"})
            return cards, aliases, sporn
        if not card["description"]:
            sporn.append({"card": card, "reason": "нет толкования"})
            return cards, aliases, sporn
        cards.append(card)
        if canon:
            aliases.append({"lemma": lem, "action": "синоним", "canon": canon,
                            "reason": "производное слово"})
        return cards, aliases, sporn

    # 4. Синсеты есть: карточка на КАЖДЫЙ значимый синсет (§5)
    target = canon or lem
    return _cards_from_synsets(target, synsets, aliases, sporn,
                              canon=canon, word=lem)


def _cards_from_synsets(target, synsets, aliases, sporn, canon=None,
                        word=None):
    """Собрать по карточке на КАЖДЫЙ синсет (§5, полисемия)."""
    word = word or target
    cards = []
    seen_desc = set()
    seen_parent = set()
    for s in synsets:
        card = _make_card(target)
        reasons = []
        # МНОГОЗНАЧНОСТЬ (решение Виктора): собираем ВСЕ синсеты по умолчанию,
        # как с «мышью»/«машиной» — без «значение не подтверждено толкованием».
        # Викисловарь описывает лишь одно значение, сверять по нему все
        # остальные — значит терять законные карточки («думать»: 4 значения).
        # Значение потом выберет симулятор, а не сборщик (§5).
        _fill(s, target, card, reasons)
        _fallback_description(card, target, reasons)
        _finish(card, target, reasons)
        # дубль: то же толкование или тот же родитель с тем же описанием
        # (троллейбус/корабль/катер — два синсета про одно и то же)
        key = norm(card["description"])[:80]
        if key and key in seen_desc:
            continue
        pk = (norm(card.get("parent") or ""), key)
        if pk in seen_parent:
            continue
        if key:
            seen_desc.add(key)
        seen_parent.add(pk)
        if reasons:
            sporn.append({"card": card, "reason": "; ".join(reasons)})
        else:
            cards.append(card)

    if canon:
        aliases.append({"lemma": word, "action": "синоним", "canon": canon,
                        "reason": "производное слово"})
        # вписать слово в synonyms карточки канона (3б)
        for c in cards:
            tagged = _tag(word, target)
            if norm(word) not in {norm(split_tag(x)[1]) for x in c["synonyms"]}:
                c["synonyms"].append(tagged)

    if not cards and not sporn:
        sporn.append({"card": _make_card(word),
                      "reason": "полисемное или нет в RuWordNet: реши сама"})
    return cards, aliases, sporn


def build_card(word):
    """Совместимость: первая карточка + причина (как раньше)."""
    cards, aliases, sporn = build_cards(word)
    if cards:
        return cards[0], None
    if sporn:
        return sporn[0]["card"], sporn[0]["reason"]
    if aliases:
        return _make_card(word), aliases[0].get("reason")
    return _make_card(word), "не собралось"


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--word")
    ap.add_argument("--words")
    ap.add_argument("--list", help="файл со словами (по одному в строке)")
    ap.add_argument("--out", default=os.path.join("/tmp",
                                                  "cards_ready.json"))
    args = ap.parse_args(argv[1:])

    words = []
    if args.word:
        words = [args.word]
    elif args.words:
        words = args.words.split()
    elif args.list:
        with open(args.list, encoding="utf-8") as fh:
            words = [w.strip() for w in fh if w.strip()]

    if not words:
        sys.stderr.write("usage: cards_autobuild.py --word X | --words 'a b c' "
                         "| --list file.txt\n")
        return 2

    ready, sporn, aliases = [], [], []
    for w in words:
        cards, al, sp = build_cards(w)
        ready.extend(cards)
        al_alias, al_sporn = [], []
        sporn.extend(sp)
        aliases.extend(al)
    out_dir = os.path.dirname(os.path.abspath(args.out)) or "."
    sporn_path = os.path.join(out_dir, "spornye.json")
    alias_path = os.path.join(out_dir, "aliases.json")

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(ready + [s["card"] for s in sporn], fh,
                  ensure_ascii=False, indent=1)
    with open(sporn_path, "w", encoding="utf-8") as fh:
        json.dump(sporn, fh, ensure_ascii=False, indent=1)
    with open(alias_path, "w", encoding="utf-8") as fh:
        json.dump(aliases, fh, ensure_ascii=False, indent=1)

    print("готово: %d  спорных: %d  синонимов-ссылок: %d"
          % (len(ready), len(sporn), len(aliases)))
    for s in sporn:
        print(" -", s["card"].get("lemma"), "::", s["reason"])
    for a in aliases:
        print(" ~", a["lemma"], "→", a.get("canon"), "::", a.get("reason"))
    print("файлы: %s %s %s" % (args.out, sporn_path, alias_path))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
