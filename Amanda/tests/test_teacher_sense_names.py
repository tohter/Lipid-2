# -*- coding: utf-8 -*-
"""Учитель читает имена смыслов RuWordNet: «ТЕРЯТЬ ДОВЕРИЕ».

RuWordNet называет смысл глагола фразой «инфинитив + объект». Это обычный
языковой текст, поэтому разбирается той же морфологией:

    _sense_name_pair("ТЕРЯТЬ ДОВЕРИЕ") -> ("терять", "доверие")

Из имени смысла учитель пишет связь «действие -> объект».

Знак (+/-) берётся ТОЛЬКО из ЯЗЫКА (находка 19.12.2026):
  • глагол имени смысла — глагол изменения (`frames.CHANGE_VERBS`):
    «УВЕЛИЧИТЬ ВРЕМЯ» → INCREASES, «УМЕНЬШАТЬ ВРЕМЯ» → DECREASES;
  • маркер в определении синсета: «отсутствие доверия» / «нарушить
    верность» → DECREASES, «увеличить продо́лжительность» → INCREASES.

Если язык направления не назвал (у «ОКАЗАТЬ ДОВЕРИЕ» синсет
«ДОВЕРИТЬСЯ» без маркера) — ребра СО ЗНАКОМ НЕТ. Раньше здесь
стояло «иначе INCREASES», и так «ТЕРЯТЬ ВРЕМЯ» становилось
«терять INCREASES время» — чушь (211 рёбер карантина).

Никаких списков предметных слов: перечень действий получается из имён
смыслов, которые RuWordNet уже назвал.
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


@pytest.fixture(scope="module")
def sense_rows(teacher):
    """Все имена смыслов RuWordNet — одним пакетным SQL."""
    return teacher._all_sense_names()


# ── разбор имени смысла ─────────────────────────────────────────────────

@pytest.mark.parametrize("name,expected", [
    ("ТЕРЯТЬ ДОВЕРИЕ", ("терять", "доверие")),
    ("УРОНИТЬ ДОВЕРИЕ", ("уронить", "доверие")),
    ("ОКАЗАТЬ ДОВЕРИЕ", ("оказать", "доверие")),
    ("НАРУШИТЬ ВЕРНОСТЬ", ("нарушить", "верность")),
])
def test_sense_name_gives_action_and_object(teacher, name, expected):
    assert teacher._sense_name_pair(name) == expected


@pytest.mark.parametrize("name", [
    "НЕ ДОВЕРЯТЬ",           # отрицание — не пара «действие + объект»
    "ПИТАТЬ ДОВЕРИЕ К",     # лишние слова
    "ДОВЕРИЕ",               # одно слово
    "",                      # пусто
])
def test_sense_name_is_strict(teacher, name):
    """Не пара «инфинитив + существительное» — None, а не догадка."""
    assert teacher._sense_name_pair(name) is None


# ── знак из карточки синсета ────────────────────────────────────────────

def test_loss_sign_comes_from_definition(teacher):
    """«отсутствие доверия» — потеря; «положительное отношение» — нет."""
    assert teacher._sense_is_loss(
        {"title": "НЕДОВЕРИЕ", "definition": "отсутствие доверия"}) is True
    assert teacher._sense_is_loss(
        {"title": "ДОВЕРИЕ", "definition": "положительное отношение"}) is False


def test_loss_sign_from_title_negation(teacher):
    assert teacher._sense_is_loss({"title": "НЕДОВЕРИЕ", "definition": ""}) is True
    assert teacher._sense_is_loss({"title": "ДОВЕРИЕ", "definition": ""}) is False


# ── связи из имён смыслов ───────────────────────────────────────────────

def test_trust_grows_from_action_names(teacher):
    """Глагол изменения в имени смысла — знак есть («УВЕЛИЧИТЬ ВРЕМЯ").

    Раньше тест требовал INCREASES для «ОКАЗАТЬ ДОВЕРИЕ» — но у синсета
    «ДОВЕРИТЬСЯ» направления в RuWordNet нет (audit 19.12.2026).
    Знак для ящика отношения теперь берётся из данных шаблона
    (`relation_box_actions`), см. test_teacher_relation_box.py.
    """
    links = teacher._analyze_rwn_sense_names("время")
    grown = {do for do, obj, rel, _ in links if rel == "INCREASES"}
    assert {"увеличить", "продлить"} <= grown
    fallen = {do for do, obj, rel, _ in links if rel == "DECREASES"}
    assert {"уменьшать", "сократить"} <= fallen


def test_no_sign_without_linguistic_basis(teacher):
    """«ТЕРЯТЬ ВРЕМЯ» — знака НЕТ: имя смысла называет пару, не знак."""
    links = teacher._analyze_rwn_sense_names("время")
    assert not any(do == "терять" for do, _o, _r, _s in links)
    # и у «доверия» язык направления не называет
    trust = teacher._analyze_rwn_sense_names("доверие")
    assert all(rel == "DECREASES" for _d, _o, rel, _s in trust)
    assert not any(do == "оказать" for do, _o, _r, _s in trust)


def test_trust_falls_from_action_names(teacher, sense_rows):
    """«ТЕРЯТЬ ДОВЕРИЕ», «УРОНИТЬ ДОВЕРИЕ» -> действие DECREASES доверие."""
    links = teacher._analyze_rwn_sense_names("доверие", sense_rows=sense_rows)
    fallen = {do for do, obj, rel, _ in links if rel == "DECREASES"}
    assert {"терять", "потерять", "уронить"} <= fallen


def test_violated_loyalty_is_a_loss(teacher, sense_rows):
    """«НАРУШИТЬ ВЕРНОСТЬ» — потеря, а не обретение."""
    links = teacher._analyze_rwn_sense_names("верность", sense_rows=sense_rows)
    fallen = {do for do, obj, rel, _ in links if rel == "DECREASES"}
    assert "нарушить" in fallen


def test_unknown_concept_gives_nothing(teacher, sense_rows):
    """Слово вне RuWordNet — пусто, а не шум."""
    assert teacher._analyze_rwn_sense_names("жюжюжь", sense_rows=sense_rows) == []


def test_every_link_target_is_the_concept(teacher, sense_rows):
    """Связь всегда ведёт к понятию, о котором спрашивали."""
    for do, obj, rel, sid in teacher._analyze_rwn_sense_names(
            "доверие", sense_rows=sense_rows):
        assert obj == "доверие"
        assert rel in ("INCREASES", "DECREASES")
        assert sid.endswith("-V")


def test_cause_markers_give_causes_not_increases():
    """«вызвать конфликт», «дать импульс» — CAUSES, а не INCREASES.

    Синсет «СТИМУЛИРОВАТЬ, ДАТЬ СТИМУЛ» и «СТОЛКНУТЬ, ВЫЗВАТЬ КОНФЛИКТ»
    содержат глаголы причины: язык различает «сделать так, чтобы возникло»
    и «увеличить». Связь тоже различает.
    """
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher

    t = TextTeacher(AmandaWriter())
    got = t._analyze_rwn_sense_names("конфликт")
    assert got and all(rel == "CAUSES" for _, _, rel, _ in got)
    got = t._analyze_rwn_sense_names("импульс")
    assert got and all(rel == "CAUSES" for _, _, rel, _ in got)
    # рост остаётся ростом
    got = t._analyze_rwn_sense_names("контроль")
    assert got and all(rel == "INCREASES" for _, _, rel, _ in got)
