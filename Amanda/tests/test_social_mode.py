# -*- coding: utf-8 -*-
"""§30: режимы «социальный симулятор» и «энциклопедия».

Социальный симулятор (ящики доверия/эмоций/знания) включается ТОЛЬКО
если в событиях есть два и более РАЗНЫХ одушевлённых предмета,
общающихся между собой. Иначе — энциклопедический режим: флага
`relations` нет, социальные ящики не запускаются, вопрос не получает
отказ «двух участников». Все мини-базы строятся в tempfile.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _write_base(tmp_path, entities, synapses=None):
    base = {"entities": entities,
            "synapses": list(synapses or []),
            "quarantine": []}
    p = tmp_path / "base.json"
    p.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
    return str(p), base


def _graph_ctx(base):
    from engine.compiler import compile_to_binary
    from engine.graph import Graph
    from engine.meta import BaseContext
    g = Graph()
    g.load_binary(compile_to_binary(base))
    return g, BaseContext(graph=g, base=base)


def _two_birds_base():
    return {
        "кошка": {"id": 1, "kind": "entity", "animated": True},
        "канарейка": {"id": 2, "kind": "entity", "animated": True},
        "играть": {"id": 3, "kind": "action"},
        "позвать": {"id": 4, "kind": "action"},
        "съесть": {"id": 5, "kind": "action"},
    }


def test_encyclopedia_without_communicating_pair():
    """Один одушевлённый, научный текст или «съела» без общения — энциклопедия."""
    from lang.ru.understand import understand
    from lang.ru import social_mode

    base = _two_birds_base()
    base["спешка"] = {"id": 10, "kind": "entity"}
    base["точность"] = {"id": 11, "kind": "entity"}
    base["снижать"] = {"id": 12, "kind": "action"}
    _, ctx = _graph_ctx({"entities": base, "synapses": [], "quarantine": []})

    single = understand("Кошка играла.", ctx.ctx())
    assert social_mode.mode_of(single, ctx) == "encyclopedia"

    science = understand("Спешка снижает точность.", ctx.ctx())
    assert social_mode.mode_of(science, ctx) == "encyclopedia"

    eating = understand("Кошка съела канарейку.", ctx.ctx())
    assert social_mode.mode_of(eating, ctx) == "encyclopedia"


def test_social_needs_two_animated_communicating():
    """Двое одушевлённых в общении/взаимодействии -> social."""
    from lang.ru.understand import understand
    from lang.ru import social_mode
    _, ctx = _graph_ctx({"entities": _two_birds_base(),
                         "synapses": [], "quarantine": []})

    # партнёр «с канарейкой» -> реципиент-одушевлённый
    pair = understand("Кошка играла с канарейкой.", ctx.ctx())
    gate = social_mode.classify(pair, ctx)
    assert gate["mode"] == "social"
    assert gate["pair"] == (1, 2)

    # речевой глагол с одушевлённым объектом
    speech = understand("Кошка позвала канарейку.", ctx.ctx())
    assert social_mode.mode_of(speech, ctx) == "social"


def test_simulate_ask_encyclopedia_does_not_ask_two_participants(tmp_path):
    """«Почему» без связи в базе — не отказ «двух участников», режим явный."""
    import simulate
    p, _ = _write_base(tmp_path, {
        "курение": {"id": 1, "kind": "entity"},
        "зависимость": {"id": 2, "kind": "entity"},
        "вызывать": {"id": 3, "kind": "action"},
    })
    old = simulate.DATA
    try:
        simulate.DATA = p
        r = simulate.ask("Почему курение вызывает зависимость?")
    finally:
        simulate.DATA = old
    assert r["mode"] == "encyclopedia"
    assert "encyclopedia" in r["thought"]["flags"]
    assert "relations" not in r["thought"]["flags"]
    assert "двух участников" not in r["answer"].lower()
    assert r["answer_status"] == "no_event"


def test_simulate_ask_change_works_in_encyclopedia(tmp_path):
    """Изменение из истории в энциклопедическом режиме отвечается как раньше."""
    import simulate
    p, _ = _write_base(tmp_path, {
        "спешка": {"id": 1, "kind": "entity"},
        "точность": {"id": 2, "kind": "entity"},
        "снижать": {"id": 3, "kind": "action"},
    })
    old = simulate.DATA
    try:
        simulate.DATA = p
        r = simulate.ask("Спешка снижает точность. "
                         "Почему падает точность?")
    finally:
        simulate.DATA = old
    assert r["answer_status"] == "explained"
    low = r["answer"].lower()
    assert "спешк" in low and "точность" in low
    assert r["mode"] == "encyclopedia"
    assert "двух участников" not in low


def test_simulate_ask_social_mode_for_two_characters(tmp_path):
    """Два одушевлённых, общающихся между собой -> social и флаг relations."""
    import simulate
    p, _ = _write_base(tmp_path, _two_birds_base())
    old = simulate.DATA
    try:
        simulate.DATA = p
        r = simulate.ask("Кошка играла с канарейкой. "
                         "Почему кошка играет с канарейкой?")
    finally:
        simulate.DATA = old
    assert r["mode"] == "social"
    assert "relations" in r["thought"]["flags"]
    assert "encyclopedia" not in r["thought"]["flags"]


def test_box_handler_analyze_question_reports_mode_and_flags():
    """Вопрос с двумя одушевлёнными и глаголом между ними — social."""
    from engine.box_handler import BoxHandler
    base = {"entities": {
        "кошка": {"id": 1, "kind": "entity", "animated": True},
        "канарейка": {"id": 2, "kind": "entity", "animated": True},
        "предмет": {"id": 3, "kind": "entity"},
        "играть": {"id": 4, "kind": "action"},
    }, "synapses": [], "quarantine": []}
    g, _ctx = _graph_ctx(base)
    bh = BoxHandler(g)

    social_ir = {"clauses": [{
        "entities": [{"id": 1, "position": 0}, {"id": 2, "position": 2}],
        "verbs": [1]}],
        "events": [{"subject": 1, "object": 2, "action": 4}]}
    res = bh.analyze_question(social_ir)
    assert res["mode"] == "social"
    assert "relations" in res["flags"]
    assert "encyclopedia" not in res["flags"]
    assert res["focus_id"] == 1 and res["target_id"] == 2

    encyclo_ir = {"clauses": [{
        "entities": [{"id": 1, "position": 0}, {"id": 3, "position": 2}],
        "verbs": [1]}], "events": []}
    res2 = bh.analyze_question(encyclo_ir)
    assert res2["mode"] == "encyclopedia"
    assert "encyclopedia" in res2["flags"]
    assert "relations" not in res2["flags"]


def test_box_handler_suppresses_social_boxes_in_encyclopedia():
    """В энциклопедии ящик доверия/эмоций не активируется даже ключом."""
    from engine.box_handler import BoxHandler
    base = {"entities": {
        "кошка": {"id": 8001, "kind": "entity", "animated": True},
        "канарейка": {"id": 8002, "kind": "entity", "animated": True},
        "секрет": {"id": 8003, "kind": "entity", "key_box": "доверие"},
        "поделиться": {"id": 8101, "kind": "action"},
        "доверие": {
            "id": 9005, "kind": "box", "box": True, "initial": 0,
            "minimum": 0, "maximum": 255,
            "activation_flags": ["relations"],
            "scope_fields": ["owner", "other", "about"],
            "scope_bindings": {"owner": "question.focus_id",
                               "other": "question.target_id",
                               "about": "event.about"},
            "source_field": "owner", "target_field": "other",
            "about_field": "about", "result_relation": "REL_TRUST",
            "synapses": [{
                "id": 9301, "command": "incr", "weight": 60,
                "match": {"action_id": 8101,
                          "partner_roles": ["recipient", "obj"],
                          "partner_animated": True},
            }],
        },
    }, "synapses": [{"source": 8003, "target": 9005,
                     "rel": "ACTIVATES"}], "quarantine": []}
    g, _ctx = _graph_ctx(base)
    event = {"action": 8101, "subject": 8001, "recipient": 8002,
             "obj": 0, "about": 8003, "audience_id": 0}

    bh = BoxHandler(g)
    enc = bh.analyze_story(
        {"mode": "encyclopedia", "flags": ["encyclopedia"], "trace": [],
         "focus_id": 8001, "target_id": 8002}, [event])
    assert enc["active_box_ids"] == []
    assert enc["state_changes"] == []
    assert enc["box_states"] == []
    assert enc["emotions"] == []

    bh2 = BoxHandler(g)
    soc = bh2.analyze_story(
        {"mode": "social", "flags": ["relations"], "trace": [],
         "focus_id": 8001, "target_id": 8002}, [event])
    assert 9005 in soc["active_box_ids"]
    changes = [c for c in soc["state_changes"] if c.get("kind") == "box"]
    assert changes and changes[0]["after"] == 60
