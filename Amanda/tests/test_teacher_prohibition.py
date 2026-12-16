# -*- coding: utf-8 -*-
"""Учитель: слышит запрет и субстантивированное прилагательное.

Два анализатора, добавленные для тестового случая, но сформулированные
как общее грамматическое правило (никаких списков предметных слов):

  `_analyze_prohibition`  «X запрещает Y»        -> (X, запрещать, Y)
  `_analyze_substantive_object` «S остановился на красный»
                                                 -> (S, остановиться, на, красный)

Проверяется и то, что анализатор МОЛЧИТ там, где запрета нет:
лучше пропустить, чем соврать.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


@pytest.fixture(scope="module")
def teacher():
    from teachers.train_text import TextTeacher
    return TextTeacher.__new__(TextTeacher)


# ── запрет ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("sentence,expected", [
    ("Красный сигнал светофора запрещает движение.",
     ("сигнал светофора", "запрещать", "движение")),
    ("Светофор запрещает движение.", ("светофор", "запрещать", "движение")),
    ("Неработающий светофор запрещает движение.",
     ("светофор", "запрещать", "движение")),
    ("Закон запрещает остановку.", ("закон", "запрещать", "остановка")),
])
def test_prohibition_is_heard(teacher, sentence, expected):
    assert teacher._analyze_prohibition(sentence) == expected


@pytest.mark.parametrize("sentence", [
    "Светофор разрешает движение.",
    "Автомобиль подъехал к перекрёстку.",
    "Красный — цвет опасности.",
    "В книге написано о запрете.",
    "",
])
def test_no_prohibition_no_answer(teacher, sentence):
    """Нет глагола запрета — анализатор молчит (а не выдумывает)."""
    assert teacher._analyze_prohibition(sentence) is None


def test_adjective_is_not_the_subject(teacher):
    """«Красный сигнал светофора» — это СИГНАЛ, а не светофор и не красный.

    Прилагательное — признак, а не участник; родительный зависимый входит
    в имя группы.
    """
    subj, verb, obj = teacher._analyze_prohibition(
        "Красный сигнал светофора запрещает движение.")
    assert subj == "сигнал светофора"
    assert subj != "светофор"


# ── субстантивированное прилагательное ──────────────────────────────────

def test_substantive_object_is_heard(teacher):
    assert teacher._analyze_substantive_object(
        "Автомобиль остановился на красный.") == (
        "автомобиль", "остановиться", "на", "красный")


def test_substantive_object_needs_a_preposition(teacher):
    """Без предлога и падежной формы — не субстантивированное дополнение."""
    assert teacher._analyze_substantive_object(
        "Автомобиль остановился.") is None


def test_substantive_object_needs_a_verb(teacher):
    assert teacher._analyze_substantive_object("Красный сигнал.") is None


# ── составное имя следует синониму ──────────────────────────────────────

def test_id_of_follows_synonym_for_multyword_names():
    """«движение транспорта» — синоним «движения» из RWN.

    `_id_of` ищет по точному ключу, а составное имя лежит в `synonyms`.
    Без этого правила связь `светофор PREVENTS движение` терялась целиком.
    """
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher

    writer = AmandaWriter.__new__(AmandaWriter)
    writer._entity_cache = {
        "движение": {"id": 6113, "kind": "entity",
                     "synonyms": ["движение транспорта"]},
    }
    tt = TextTeacher.__new__(TextTeacher)
    tt.writer = writer
    assert tt._id_of("движение") == 6113
    assert tt._id_of("движение транспорта") == 6113
    assert tt._id_of("движение планет") is None   # чужое составное — не то
    assert tt._id_of("транспорт") is None         # однословная омонимия — нельзя


# ── местоименное прилагательное не понятие (граммема Apro) ──────────────

@pytest.mark.parametrize("word", ["любой", "другой", "каждый", "такой"])
def test_pronoun_adjective_is_not_a_concept(teacher, word):
    """«любой»/«другой» — указание, а не признак; в аргументы не пускаем.

    Отсюда раньше росли `движение REL_CAN_DO запретить`,
    `запретить OBJECT_OF любой`, `поворот RELATED другой`.
    """
    assert teacher._arg_ok(word, stats={}) is False


@pytest.mark.parametrize("word", ["красный сигнал", "военный персонал"])
def test_qualitative_adjective_is_not_filtered_as_pronoun(teacher, word):
    """«красный»/«военный» (ADJF без Apro) в именной группе — законны.

    Их отсекает не фильтр местоимений: причина отказа (если есть) другая.
    """
    stats = {}
    assert teacher._arg_ok(word, stats=stats) is True


def test_substantive_object_skips_pronoun_adjective(teacher):
    """«в любом направлении» — не «остановился на красный»."""
    assert teacher._analyze_substantive_object(
        "Движение без остановки запрещено в любом направлении.") is None


def test_substantive_object_still_works(teacher):
    assert teacher._analyze_substantive_object(
        "Автомобиль остановился на красный.") == (
        "автомобиль", "остановиться", "на", "красный")
