# -*- coding: utf-8 -*-
"""§32: расширенные формы вопросов (языковый слой + маршрутизация).

Классификатор `lang.ru.question_forms.classify_question` распознаёт формы:
определение («что такое X?», «кто такой X?»), объяснение («можешь
объяснить X?»), количество/время («на какое время … можно X?», «сколько
… X?», «когда X?»), причина («что вызвало X?», «что было причиной X?»),
поиск связи («найди связь A и B»). Ответы строятся из данных базы
(description, синапсы с цитатами), без хардкода предметных слов.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

BASE = os.path.join(ROOT, "data", "lipid_base.json")


def test_classify_question_forms():
    from lang.ru.question_forms import classify_question
    cases = {
        "Что такое пассажир?": "definition",
        "Кто такой пассажир?": "definition",
        "Что это остановка?": "definition",
        "Можешь объяснить перекрёсток?": "explain",
        "Объясни остановка?": "explain",
        "На какое время максимально можно сделать остановку?": "property",
        "На сколько можно сделать остановку?": "property",
        "Максимальное время остановки?": "property",
        "Когда остановка?": "property",
        "Что вызвало красный сигнал?": "cause",
        "Что было причиной красный сигнал?": "cause",
        "Попробуй найти связь сигнал и движение": "find_relation",
        "Найди связь между перекрёсток и водитель": "find_relation",
    }
    for q, want in cases.items():
        assert classify_question(q) == want, q


def test_ask_who_is_passenger():
    import simulate
    res = simulate.ask("Кто такой пассажир?")
    assert res["answer_status"] == "explained"
    low = res["answer"].lower()
    assert "пассажир" in low and "водител" in low


def test_ask_explain_intersection():
    import simulate
    res = simulate.ask("Можешь объяснить перекрёсток?")
    assert res["answer_status"] == "explained"
    low = res["answer"].lower()
    assert "перекрёсток" in low and "пересечения" in low


def test_ask_how_long_stop():
    """«На какое время максимально можно сделать остановку?» →
    определение «остановка» из базы (в нём — «на время до 5 минут»)."""
    import simulate
    res = simulate.ask("На какое время максимально можно сделать остановку?")
    assert res["answer_status"] == "explained"
    low = res["answer"].lower()
    assert "остановка" in low and "5 минут" in low


def test_ask_when_stop():
    import simulate
    res = simulate.ask("Когда остановка?")
    assert res["answer_status"] == "explained"
    low = res["answer"].lower()
    assert "остановка" in low and "5 минут" in low


def test_ask_find_relation_signal_movement():
    import simulate
    res = simulate.ask("Попробуй найти связь сигнал и движение")
    assert res["answer_status"] == "explained"
    low = res["answer"].lower()
    assert "связаны" in low and "движение" in low


def test_ask_find_relation_none_is_honest():
    import simulate
    res = simulate.ask("Найди связь между перекрёсток и водитель")
    assert res["answer_status"] == "no_event"


def test_ask_cause_question_is_honest():
    """Причина по «что вызвало X?» ищется по графу; нет связи — честный отказ."""
    import simulate
    res = simulate.ask("Что вызвало красный сигнал?")
    assert res["answer_status"] in ("explained", "no_event")
    if res["answer_status"] == "no_event":
        low = res["answer"].lower()
        assert "не нашлось" in low or "нет связи" in low
