# -*- coding: utf-8 -*-
"""§27 п.8: `trend` в карточке понятия читают не только «почему».

Учитель пишет знак изменения понятия в поле `trend` (+1 растёт / −1
падает). Теперь это поле — рабочий факт базы:
  * думалка (`_why_change`) выбирает понятие с подходящим знаком;
  * симулятор отвечает «что растёт/падает?», «X падает?», «что
    происходит с X?» по карточкам;
  * отсутствие причины при записанном trend — честный no_reason, а не
    no_event.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


TREND_ENTS = {
    "точность": {"id": 1, "kind": "entity", "trend": -1},
    "ошибка": {"id": 2, "kind": "entity", "trend": 1},
    "стресс": {"id": 3, "kind": "entity", "trend": 1},
    "спешка": {"id": 4, "kind": "entity"},
}


def _base(synapses=None):
    return {"entities": dict(TREND_ENTS),
            "synapses": list(synapses or []), "quarantine": []}


def _write_base(tmp_path, base):
    p = tmp_path / "base.json"
    p.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
    return str(p)


def test_why_change_prefers_concept_whose_trend_matches_question():
    """Кандидаты равны по падежу и длине — решает знак в карточке."""
    from lang.ru.think_why import think_why
    base = _base([{
        "source": 4, "target": 1, "rel": "DECREASES", "weight": 200,
        "quote": "Спешка снижает точность.", "source_type": "text",
    }])
    # «стресс» стоит в базе первым и тоже в именительном; без trend
    # думалка выбрала бы его. Но trend(стресс)=+1, а вопрос о падении (−1);
    # у «точности» trend=−1 и есть входящее ребро причины.
    res = think_why("Почему стресс и точность падает?", base)
    assert res["found"], res
    assert res["chain"]["subject"].startswith("точность")
    assert "спешка" in res["answer"].lower()


def test_ask_what_rises_and_falls_from_concept_cards(tmp_path):
    """«Что растёт?» / «Что падает?» — списки по полю trend."""
    import simulate
    p = _write_base(tmp_path, _base())
    old = simulate.DATA
    try:
        simulate.DATA = p
        up = simulate.ask("Что растёт?")
        down = simulate.ask("Что падает?")
    finally:
        simulate.DATA = old
    assert up["answer_status"] == "explained"
    assert "ошибка" in up["answer"] and "точность" not in up["answer"]
    assert down["answer_status"] == "explained"
    assert "точность" in down["answer"] and "ошибка" not in down["answer"]


def test_ask_trend_check_and_what_happens(tmp_path):
    """«Точность падает?» → да/нет; «Что происходит с точностью?» → падает."""
    import simulate
    p = _write_base(tmp_path, _base())
    old = simulate.DATA
    try:
        simulate.DATA = p
        yes = simulate.ask("Точность падает?")
        no = simulate.ask("Точность растёт?")
        what = simulate.ask("Что происходит с точностью?")
    finally:
        simulate.DATA = old
    assert yes["answer_status"] == "explained"
    assert yes["answer"].lower().startswith("да")
    assert no["answer_status"] == "explained"
    assert no["answer"].lower().startswith("нет")
    assert what["answer_status"] == "explained"
    assert "точность" in what["answer"].lower()
    assert "пада" in what["answer"].lower()


def test_trend_by_itself_gives_no_reason_not_no_event(tmp_path):
    """Trend в карточке = изменение известно, причины нет → no_reason."""
    import simulate
    p = _write_base(tmp_path, _base())
    old = simulate.DATA
    try:
        simulate.DATA = p
        r = simulate.ask("Точность падает. Почему падает точность?")
    finally:
        simulate.DATA = old
    assert r["answer_status"] == "no_reason"
