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

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

BASE = os.path.join(ROOT, "data", "lipid_base.json")


def _need_base():
    """Тест требует рабочей базы; её нет (пересборка) — пропускаем."""
    if not os.path.exists(BASE):
        pytest.skip("нет рабочей базы %s" % BASE)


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


def _write_temp_base(tmp_path, entities):
    import json
    base = {"entities": entities, "synapses": [], "quarantine": []}
    p = tmp_path / "base.json"
    p.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
    return str(p)


def test_ask_who_is_passenger(tmp_path):
    """Форма «кто такой X?» — на временной базе: рабочая база собрана
    по рассказу про автомобиль и намеренно не тащит «пассажира»."""
    import simulate
    p = _write_temp_base(tmp_path, {
        "пассажир": {
            "id": 1, "kind": "entity",
            "description": "лицо, кроме водителя, находящееся в "
                           "транспортном средстве (на нем), а также лицо, "
                           "входящее в транспортное средство (садящееся в "
                           "него) или выходящее из него (сходящее с него).",
        },
        "водитель": {"id": 2, "kind": "entity",
                     "description": "лицо, управляющее транспортным "
                                    "средством."},
    })
    old = simulate.DATA
    try:
        simulate.DATA = p
        res = simulate.ask("Кто такой пассажир?")
    finally:
        simulate.DATA = old
    assert res["answer_status"] == "explained"
    low = res["answer"].lower()
    assert "пассажир" in low and "водител" in low


def test_ask_explain_intersection():
    _need_base()
    import simulate
    res = simulate.ask("Можешь объяснить перекрёсток?")
    assert res["answer_status"] == "explained"
    low = res["answer"].lower()
    assert "перекрёсток" in low and "пересечения" in low


def test_ask_how_long_stop():
    """«На какое время максимально можно сделать остановку?» →
    определение «остановка» из базы (в нём — «на время до 5 минут»)."""
    _need_base()
    import simulate
    res = simulate.ask("На какое время максимально можно сделать остановку?")
    assert res["answer_status"] == "explained"
    low = res["answer"].lower()
    assert "остановка" in low and "5 минут" in low


def test_ask_when_stop():
    _need_base()
    import simulate
    res = simulate.ask("Когда остановка?")
    assert res["answer_status"] == "explained"
    low = res["answer"].lower()
    assert "остановка" in low and "5 минут" in low


def test_ask_find_relation_signal_movement():
    """Связь в новой компактной базе — на составном имени правила
    («сигнал красный» запрещает движение)."""
    _need_base()
    import simulate
    res = simulate.ask("Попробуй найти связь сигнал красный и движение")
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


def test_property_extracts_time_fragment():
    """«На какое время …?» — ответ про время, а не весь description."""
    _need_base()
    import simulate
    res = simulate.ask("На какое время максимально можно сделать остановку?")
    assert res["answer_status"] == "explained"
    low = res["answer"].lower()
    assert "5 минут" in low
    assert "преднамеренное прекращение" not in low


def test_property_fragment_unit():
    from lang.ru.question_forms import property_fragment
    frag = property_fragment("преднамеренное прекращение движения "
                             "транспортного средства на время до 5 минут, "
                             "а также на большее.")
    assert frag is not None and "5 минут" in frag
    assert property_fragment("элемент дороги, примыкающий к проезжей части.") is None


def test_meaning_signal_red():
    """«Что означает красный сигнал светофора?» → цитата правила."""
    _need_base()
    import simulate
    res = simulate.ask("Что означает красный сигнал светофора?")
    assert res["answer_status"] == "explained"
    low = res["answer"].lower()
    assert "красный сигнал" in low and "запрещает движение" in low
    assert "может автомобиль" not in low


def test_meaning_single_entity_definition():
    _need_base()
    import simulate
    res = simulate.ask("Что означает остановка?")
    assert res["answer_status"] == "explained"
    assert "остановка" in res["answer"].lower()


def test_permission_red_light_is_forbidden():
    """«Можно … на красный свет?» → нет, красный сигнал запрещает движение."""
    _need_base()
    import simulate
    res = simulate.ask("Можно ехать на красный свет светофора?")
    assert res["answer_status"] == "explained"
    low = res["answer"].lower()
    assert "нет" in low and "красный сигнал" in low
    assert "запрещает" in low


def test_permission_without_data_is_honest():
    import simulate
    res = simulate.ask("Можно ехать по обочине?")
    assert res["answer_status"] == "no_event"


def test_classify_meaning_and_permission():
    from lang.ru.question_forms import classify_question
    assert classify_question("Что означает красный сигнал?") == "meaning"
    assert classify_question("Что значит остановка?") == "meaning"
    assert classify_question("Можно ехать на красный?") == "permission"
    assert classify_question("Можно ли ехать по обочине?") == "permission"
