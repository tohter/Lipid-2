"""Машина ящиков: понималка -> BoxHandler.

Стенд на минимальной синтетической базе: доверие растёт от «поделиться»
и обваливается, когда ПАРТНЁР публично разглашает предмет доверия.
Ни слов, ни ролей движок не знает — всё в данных карточек.
"""
import os
import sys

os.environ.setdefault("AMANDA_OFFLINE", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from engine.box_handler import BoxHandler
from engine.compiler import compile_to_binary
from engine.graph import Graph
from engine.meta import BaseContext
from lang.ru.understand import understand

BOX_ID = 9005


def _base():
    entities = {
        "кошка": {"id": 8001, "kind": "entity", "animated": True},
        "канарейка": {"id": 8002, "kind": "entity", "animated": True},
        # слово-ключ ящика: встретилось в тексте -> ящик обязан включиться
        "секрет": {"id": 8003, "kind": "entity", "key_box": "доверие"},
        "поделиться": {"id": 8101, "kind": "action"},
        "рассказать": {"id": 8106, "kind": "action",
                       "audience_canon": {"0": "рассказать",
                                          "1": "разболтать"}},
        "разболтать": {"id": 8104, "kind": "action"},
        "доверие": {
            "id": BOX_ID, "kind": "box", "box": True, "initial": 0,
            "minimum": 0, "maximum": 255,
            "scope_fields": ["owner", "other", "about"],
            "scope_bindings": {"owner": "question.focus_id",
                               "other": "question.target_id",
                               "about": "event.about"},
            "source_field": "owner", "target_field": "other",
            "about_field": "about", "result_relation": "REL_TRUST",
            "synapses": [
                {"id": 9301, "command": "incr", "weight": 60,
                 "match": {"action_id": 8101,
                           "partner_roles": ["recipient", "obj"],
                           "partner_animated": True}},
                {"id": 9303, "command": "decr", "weight": 255,
                 "match": {"action_id": 8104, "audience_id": 1,
                           "subject_role": "target"}},
            ]},
    }
    synapses = [{"source": 8003, "target": BOX_ID, "rel": "ACTIVATES"}]
    return {"entities": entities, "synapses": synapses, "boxes": {},
            "triggers": [],
            "publicity": {"public": {"keywords": ["улица", "всем", "все"]}}}


def _handler(base):
    graph = Graph()
    graph.load_binary(compile_to_binary(base))
    return graph, BoxHandler(graph)


def _run(base, story):
    graph, handler = _handler(base)
    ctx = BaseContext(graph=graph, base=base)
    events = understand(story, ctx.ctx())
    question = {"flags": ["relations"], "trace": [],
                "focus_id": 8001, "target_id": 8002}
    return events, handler.analyze_story(question, events)


def test_trust_grows_when_secret_is_shared():
    events, res = _run(_base(), "Кошка поделилась секретом с канарейкой.")
    assert len(events) == 1
    assert events[0]["about"] == 8003          # предмет из key_box
    state = res["box_states"][0]
    assert state["box_id"] == BOX_ID
    assert state["value"] == 60
    assert state["scope"] == {"owner": 8001, "other": 8002, "about": 8003}
    dyn = res["dynamic_synapses"][0]
    assert (dyn["source"], dyn["target"], dyn["rel"]) == (8001, 8002,
                                                          "REL_TRUST")


def test_public_disclosure_by_partner_collapses_trust():
    story = ("Кошка поделилась секретом с канарейкой. "
             "Канарейка рассказала секрет на всю улицу.")
    events, res = _run(_base(), story)
    assert [e["audience_id"] for e in events] == [0, 1]
    changes = [(c["before"], c["after"], c["command"])
               for c in res["state_changes"]]
    assert changes == [(0, 60, "incr"), (60, 0, "decr")]


def test_owner_telling_own_secret_does_not_collapse_trust():
    story = ("Кошка поделилась секретом с канарейкой. "
             "Кошка рассказала секрет на всю улицу.")
    _, res = _run(_base(), story)
    changes = [(c["before"], c["after"], c["command"])
               for c in res["state_changes"]]
    assert changes == [(0, 60, "incr")]


def test_box_is_mandatory_when_key_word_appears():
    """Встретилось слово с key_box — ящик активен и его правила проверены."""
    graph, handler = _handler(_base())
    ctx = BaseContext(graph=graph, base=_base())
    events = understand("Кошка поделилась секретом с канарейкой.", ctx.ctx())
    res = handler.analyze_story({"flags": [], "trace": [],
                                 "focus_id": 8001, "target_id": 8002},
                                events)
    assert BOX_ID in res["active_box_ids"]


def test_publicity_comes_from_grammar_without_word_list():
    """Всеобщность («весь»: Apro+Subx) — публичность без списка слов-меток."""
    base = _base()
    base["publicity"] = {"public": {"keywords": []}}   # словарь пуст
    graph = Graph()
    graph.load_binary(compile_to_binary(base))
    ctx = BaseContext(graph=graph, base=base)
    c = ctx.ctx()
    cases = {
        "Канарейка рассказала секрет на всю улицу.": 1,
        "Канарейка рассказала секрет всем.": 1,
        "Канарейка рассказала секрет одному мне.": 0,
        "Кошка поделилась секретом с канарейкой.": 0,
    }
    for sent, expected in cases.items():
        events = understand(sent, c)
        assert [e["audience_id"] for e in events] == [expected], sent
