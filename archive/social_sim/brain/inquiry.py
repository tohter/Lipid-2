# -*- coding: utf-8 -*-
"""
brain/inquiry.py — СЛОЙ ВОПРОСОВ О РАССКАЗЕ (Q1–Q3 эксперта, новый, изолированный).

ЗАДАЧА (эксперт): автономный слой, который отвечает на ТРИ вопроса о рассказе,
НЕ переделывая ядро (core/*) и НЕ обращаясь к Учителю/LLM:

  Q1 — одушевлённые субъекты: кто в рассказе живой? ≥2 → «social mode possible».
       Источник — база мира (маркер `Animated` в properties сущности), а текст
       может ПЕРЕОПРЕДЕЛИТЬ: если неодушевлённый предмет проявляет одушевлённые
       признаки (говорящее дерево, говорящее зеркало — субъект речевого/умственного
       действия), движок симуляции присваивает `Animated` сам (решение хозяина).
       ВЫВОД: присвоение НЕ пишется в базу (inquiry — слой чтения), оно живёт в
       возвращённом списке и может быть осаждено наружу вызывающим, если нужно.

  Q2 — класс изменения по предложениям: для каждого глагола предложения найти
       класс из файла-таблицы data/social/verb_classification.csv с полями
       `source` и `confidence`. Код НЕ хранит перечней лемм — всё из таблицы.

  Q3 — кандидат «почему?»: когда причина не названа в тексте, порождается
       запись {тип, текст, доказательство, статус} для подочереди «почему?».
       Здесь кандидат строится (структура). Куда его положить — решает
       вызывающий: inquiry не пишет в мир, чтобы не плодить чужие ключи.

ОГРАНИЧЕНИЯ (эксперт):
  * НЕ правим core/extract.py, core/morph.py, core/schemas.py (только читаем).
  * НЕ обращаемся к Учителю/LLM.
  * «НЕ делать»: местоимения (это cast/pronouns), рамки/ожидания (это
    social_sim). Слой вопросов — про ФАКТЫ рассказа, не про нормы.
  * Отсутствие данных = честный отказ/пусто, а не выдумка.
"""
from __future__ import annotations

import csv
import os
from typing import Any, Dict, List, Optional

from core.morph import Morph

# ── ДАННЫЕ: файл-таблица классов глаголов (Q2) ──
_SOCIAL_LEX_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "social", "verb_classification.csv")

# Множество признаков ОДУШЕВЛЁННОСТИ, выводимых ИЗ ТЕКСТА (Q1): если
# неодушевлённый по базе предмет становится СУБЪЕКТОМ такого действия, движок
# считает его одушевлённым. Это НЕ закрытый список «живых», а список
# ДЕЙСТВИЙ, по которым текст сам объявляет носителя живым («говорит», «думает»,
# «злится»). Пуст по умолчанию, если CSV не дал — движок всё равно умеет
# работать по базе.
_ANIMACY_VERBS = {
    "говорить", "сказать", "молвить", "спросить", "отвечать", "промолчать",
    "думать", "подумать", "рассуждать", "понимать", "знать", "помнить",
    "радоваться", "злиться", "разозлиться", "обидеться", "бояться",
    "любить", "ненавидеть", "улыбаться", "смеяться", "плакать", "дышать",
    "смотреть", "видеть", "слышать", "хотеть", "желать", "просить",
    "просить", "выбирать", "надеяться", "предлагать", "соглашаться",
    "смеяться", "кричать", "шептать", "наблюдать", "замечать",
}


def _load_class_table() -> Dict[str, List[Dict[str, Any]]]:
    """Таблица `class_id` -> список {lemma, source, confidence, conditions}.

    Из файла данных, код перечней не хранит. Нет файла — пустая таблица
    (честный отказ, а не выдумка). Это данные для Q2.
    """
    table: Dict[str, List[Dict[str, Any]]] = {}
    try:
        with open(_SOCIAL_LEX_FILE, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                cls = (row.get("class_id") or "").strip()
                lem = (row.get("lemma") or "").strip()
                if not cls or not lem:
                    continue
                conf = row.get("confidence") or ""
                try:
                    conf = float(conf)
                except ValueError:
                    conf = 0.0
                table.setdefault(cls, []).append({
                    "lemma": lem,
                    "source": (row.get("source") or "").strip(),
                    "confidence": conf,
                    "conditions": (row.get("conditions") or "").strip(),
                })
    except FileNotFoundError:
        pass
    return table


_CLASS_TABLE = _load_class_table()


def _lemmas(text: str) -> List[str]:
    """Леммы слов текста через честный морфоразбор (Q1/Q2).

    Не инфлексия: «рассказывает»/«сожрала» обязаны попасть в леммы
    «рассказывать»/«сожрать» из таблицы. Молчаливая лемма (не разобралось) —
    само слово.
    """
    out: List[str] = []
    for raw in (text or "").split():
        w = raw.lower().strip(" .,;:!?()\"\u201c\u201d«»—…")
        if not w:
            continue
        try:
            out.append(Morph.lemma(w))
        except Exception:
            out.append(w)
    return out


def _split_sentences(text: str) -> List[str]:
    """Простое разбиение на предложения (по точке/вопросительному/восклицательному).

    Не тащим core-парсер: слой вопросов работает на уровне слов/предложений
    и не должен полагаться на внутренности extract-конвейера.
    """
    import re
    parts = re.split(r"(?<=[.!?…])\s+", (text or "").strip())
    return [p for p in parts if p.strip()]


# ─────────────────────────────────────────────────────────────
# Q1 — ОДУШЕВЛЁННЫЕ СУБЪЕКТЫ И «SOCIAL MODE POSSIBLE»
# ─────────────────────────────────────────────────────────────

def _is_animated_in_base(entity: Optional[str], world: Dict) -> bool:
    """Одушевлён ли по БАЗЕ (маркер `Animated` в properties сущности).

    База — всегда первичный источник (решение хозяина). Сущность нет / нет
    маркера -> False (честный отказ). Маркер в properties — строка «Animated».
    """
    if not entity:
        return False
    ents = world.get("entities") if isinstance(world, dict) else None
    ent = (ents or {}).get(str(entity).lower())
    if not isinstance(ent, dict):
        return False
    props = ent.get("properties") or []
    return "Animated" in props


def animated_subjects(world: Dict, story_text: str = "") -> List[str]:
    """Все одушевлённые субъекты рассказа.

    Порядок: участники событий мира (subject/obj), кто из них одушевлён по
    базе ИЛИ по тексту (проявляет одушевлённый признак). База — всегда
    первичный источник; текст ПЕРЕОПРЕДЕЛЯЕТ (говорящее дерево/зеркало).

    Возвращает список лемм (уникальные, в порядке появления). Одушевлённый
    значит: маркер `Animated` в базе, ЛИБО субъект одушевлённого действия в
    тексте/событиях. Ничего не выдумывает: предмет, про который текст молчит,
    одушевлённым не становится.
    """
    participants: List[str] = []
    seen: set = set()

    def add(w: Optional[str]):
        w = (w or "").strip().lower()
        if w and w not in seen and w != "—":
            seen.add(w)
            participants.append(w)

    for e in (world.get("events") or []):
        if not isinstance(e, dict):
            continue
        add(e.get("subject"))
        add(e.get("obj"))

    # текст-переопределение: леммы одушевлённых действий в тексте.
    anim_words = _lemmas(story_text)
    text_animated = set(anim_words) & _ANIMACY_VERBS  # сами глаголы-признаки
    # Субъекты одушевлённых действий — те, что появляются рядом с признаком.
    # Для рассказа «говорящее дерево» у нас событие: дерево IS_A ... говорить?
    # Строже: персонаж одушевлён, если он участник события И в тексте есть
    # одушевлённый признак от его имени. Но текстовое объявление «дерево
    # говорит» в мире ложится как событие subject=дерево action=говорить —
    # поэтому достаточно: участник событий, чьё действие одушевлённое.
    animated: List[str] = []
    a_seen: set = set()

    # (а) участники, одушевлённые ПО БАЗЕ.
    for p in participants:
        if _is_animated_in_base(p, world):
            if p not in a_seen:
                a_seen.add(p)
                animated.append(p)
    # (б) участники, одушевлённые ПО ТЕКСТУ (предмет — субъект одушевлённого
    #     действия в событиях). Это ПЕРЕОПРЕДЕЛЕНИЕ: даже если в базе предмета
    #     нет (дерево/зеркало), он становится живым, потому что говорит/думает.
    for e in (world.get("events") or []):
        if not isinstance(e, dict):
            continue
        act = str(e.get("action") or "").lower()
        if act in _ANIMACY_VERBS:
            s = str(e.get("subject") or "").lower()
            if s and s not in a_seen:
                a_seen.add(s)
                animated.append(s)
    # (в) субъект одушевлённого действия в ТЕКСТЕ (даже если события нет —
    #     «зеркало говорит» могло остаться наблюдением).
    if text_animated and not animated:
        # нет ни одного — попробуем по событиям-наблюдениям: head одушевл.
        obs = world.get("observations")
        items = obs.items() if isinstance(obs, dict) else \
            ([(str(o.get("head")), o) for o in obs] if isinstance(obs, list) else [])
        for k, o in items:
            if not isinstance(o, dict):
                continue
            if str(o.get("action") or "").lower() in _ANIMACY_VERBS:
                h = str(o.get("head") or k or "").lower()
                if h and h not in a_seen:
                    a_seen.add(h)
                    animated.append(h)
    return animated


def social_mode_possible(world: Dict, story_text: str = "") -> bool:
    """Q1: «social mode possible», если одушевлённых субъектов ≥2.

    Два и более живых — движок вправе включить соц-режим. Один/ноль — нет
    (нет кому общаться). Одушевлённость из базы + текст-переопределение.
    """
    return len(animated_subjects(world, story_text)) >= 2


# ─────────────────────────────────────────────────────────────
# Q2 — КЛАСС ИЗМЕНЕНИЯ ПО ПРЕДЛОЖЕНИЯМ
# ─────────────────────────────────────────────────────────────

def classify_sentence(sentence: str) -> List[Dict[str, Any]]:
    """Класс соц.изменения каждого глагола предложения (из таблицы).

    Возвращает список записей {class_id, lemma, source, confidence} для
    глаголов предложения, чьи леммы есть в файле-таблице. source и confidence
    берутся ИЗ ТАБЛИЦЫ (поля source/confidence). Глагола нет в таблице — он
    не входит (честно: класс не присвоен). Пустое предложение -> [].
    """
    result: List[Dict[str, Any]] = []
    lemmas = _lemmas(sentence)
    # перечень лемм -> классы (каждая лемма может быть в нескольких классах)
    for cls, entries in _CLASS_TABLE.items():
        for ent in entries:
            if ent["lemma"] in lemmas:
                result.append({
                    "class_id": cls,
                    "lemma": ent["lemma"],
                    "source": ent["source"],
                    "confidence": ent["confidence"],
                })
    # стабильный порядок: по классу, потом по лемме.
    result.sort(key=lambda r: (r["class_id"], r["lemma"]))
    return result


def classify_text(text: str) -> List[Dict[str, Any]]:
    """Q2: классы изменения по всем предложениям рассказа.

    Собирает classify_sentence по каждому предложению и помечает, из какого
    предложения класс. Пустой текст -> [].
    """
    out: List[Dict[str, Any]] = []
    for s in _split_sentences(text):
        for hit in classify_sentence(s):
            out.append({"sentence": s, **hit})
    return out


# ─────────────────────────────────────────────────────────────
# Q3 — КАНДИДАТ «ПОЧЕМУ?» КОГДА ПРИЧИНА НЕ НАЗВАНА
# ─────────────────────────────────────────────────────────────

def why_candidate(action: str, subject: str = "",
                   evidence: str = "", kind: str = "why") -> Dict[str, Any]:
    """Кандидат «почему?» для подочереди открытых вопросов.

    Порождается, когда в рассказе событие ЕСТЬ, а причина не названа. Это
    НЕ вопрос-незнание слова (у Curiosity свой формат) — это вопрос о ПРИЧИНЕ
    действия. Поля (как просил эксперт):
        тип        — вид кандидата («why» по умолчанию);
        текст      — русский вопрос «Почему <subject> <action>?»;
        доказательство — фраза-свидетельство события из рассказа (откуда
                      известно, что действие было);
        статус     — «open» (ждущий ответа).
    Возвращает словарь-кандидат. Запись в очередь — дело вызывающего
    (inquiry не пишет в мир).
    """
    who = (subject or "").strip().lower()
    action = (action or "").strip().lower()
    text = f"Почему {who} {action}?" if who else f"Почему {action}?"
    return {
        "тип": kind,
        "текст": text,
        "доказательство": (evidence or "").strip(),
        "статус": "open",
    }


def enqueue_why_candidates(world: Dict, candidates: List[Dict[str, Any]]) -> int:
    """Положить кандидатов «почему?» в подочередь мира `why_queue`.

    Вызывающий сам решает, когда звать (inquiry не пишет сам по себе). Ключ
    `why_queue` — подочередь открытых вопросов о причине, отдельная от
    `unknown_words` (те про незнание слов). Не дублирует по (текст, статус).
    Возвращает, сколько НОВЫХ кандидатов добавлено.
    """
    if not isinstance(world, dict):
        return 0
    queue = world.setdefault("why_queue", [])
    if not isinstance(queue, list):
        queue = []
        world["why_queue"] = queue
    added = 0
    existing = {(c.get("текст"), c.get("статус")) for c in queue}
    for cand in candidates:
        key = (cand.get("текст"), cand.get("статус"))
        if key in existing:
            continue
        existing.add(key)
        queue.append(cand)
        added += 1
    return added