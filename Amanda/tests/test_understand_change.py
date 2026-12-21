# -*- coding: utf-8 -*-
"""§27 п.2: понималка читает ЗНАК изменения и МОДАЛЬНОСТЬ; симулятор
отвечает на «почему X растёт/падает?» по событиям рассказа.

Раньше событие несло только имена участников: «снижает» и «повышает» были
неразличимы, «возможно» терялось, а вопрос «почему падает X?» падал в
no_event, даже если в тексте было «X снижает…».
"""
import json
import sys

ROOT = "/home/tohter/LipidQwen/Amanda"
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _ctx(entities):
    from engine.compiler import compile_to_binary
    from engine.graph import Graph
    from engine.meta import BaseContext
    base = {"entities": entities, "synapses": [], "quarantine": []}
    g = Graph()
    g.load_binary(compile_to_binary(base))
    return base, BaseContext(graph=g, base=base)


BASE_ENTS = {
    "спешка": {"id": 1, "kind": "entity"},
    "точность": {"id": 2, "kind": "entity"},
    "снижать": {"id": 3, "kind": "action"},
    "повышать": {"id": 4, "kind": "action"},
    "падать": {"id": 5, "kind": "action"},
    "расти": {"id": 6, "kind": "action"},
    "ускоряться": {"id": 7, "kind": "action"},
}


def test_understand_event_carries_sign_rel_modality():
    from lang.ru.understand import understand
    base, ctx = _ctx(BASE_ENTS)
    ev = understand("Спешка снижает точность.", ctx.ctx())[0]
    assert ev["sign"] == -1 and ev["rel"] == "DECREASES"
    assert ev["modality"] == "must"
    assert ev["obj"] == 2          # «точность» — винительный (омонимия снята)
    ev2 = understand("Спешка не снижает точность.", ctx.ctx())[0]
    assert ev2["negated"] and ev2["sign"] == 1 and ev2["rel"] == "INCREASES"
    ev3 = understand("Спешка, возможно, повышает точность.", ctx.ctx())[0]
    assert ev3["sign"] == 1 and ev3["modality"] == "may"
    ev4 = understand("Спешка повышает точность.", ctx.ctx())[0]
    assert ev4["sign"] == 1 and ev4["rel"] == "INCREASES"


def test_infinitive_subject_is_understood():
    """«Ускоряться снижает точность»: деятель — инфинитив (рамка изменения)."""
    from lang.ru.understand import understand
    _base, ctx = _ctx(BASE_ENTS)
    evs = understand("Ускоряться снижает точность.", ctx.ctx())
    assert evs and evs[0]["subject"] == 7 and evs[0]["sign"] == -1


def test_question_verification_matches_change_by_sign():
    """«падает» и «снижает» — один знак −1; «растёт» — другой знак."""
    from lang.ru.question_verify import verify_question_against_text
    ok = verify_question_against_text(
        "Почему падает точность?", "Спешка снижает точность.", BASE_ENTS)
    assert ok["valid"], ok
    bad = verify_question_against_text(
        "Почему растёт точность?", "Спешка снижает точность.", BASE_ENTS)
    assert not bad["valid"], bad


def _write_base(tmp_path, extra_synapses=None):
    base = {"entities": BASE_ENTS,
            "synapses": list(extra_synapses or []), "quarantine": []}
    p = tmp_path / "base.json"
    p.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
    return str(p)


def test_simulate_answers_why_change_from_story_event(tmp_path):
    """«Спешка снижает точность. Почему падает точность?» — explained."""
    import simulate
    p = _write_base(tmp_path)
    old = simulate.DATA
    try:
        simulate.DATA = p
        r = simulate.ask("Спешка снижает точность. Почему падает точность?")
    finally:
        simulate.DATA = old
    assert r["answer_status"] == "explained"
    low = r["answer"].lower()
    assert "спешк" in low and "точность" in low and "пада" in low


def test_simulate_change_without_cause_is_no_reason_not_no_event(tmp_path):
    """Изменение в истории есть, причины нет -> no_reason (не no_event)."""
    import simulate
    p = _write_base(tmp_path)
    old = simulate.DATA
    try:
        simulate.DATA = p
        r = simulate.ask("Точность падает. Почему падает точность?")
    finally:
        simulate.DATA = old
    assert r["answer_status"] == "no_reason"


def test_simulate_change_modality_is_voiced(tmp_path):
    """Модальность события («возможно») попадает в ответ."""
    import simulate
    p = _write_base(tmp_path)
    old = simulate.DATA
    try:
        simulate.DATA = p
        r = simulate.ask("Спешка, возможно, снижает точность. "
                         "Почему падает точность?")
    finally:
        simulate.DATA = old
    assert r["answer_status"] == "explained"
    assert "может" in r["answer"].lower() or "возможно" in r["answer"].lower()
