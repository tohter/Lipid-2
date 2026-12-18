# -*- coding: utf-8 -*-
"""Учитель сам собирает ящик-отношение — и он работает.

Путь без хардкода:
  текст о доверии
    -> RuWordNet (гипероним «МЕЖЛИЧНОСТНЫЕ ОТНОШЕНИЯ», определение «отношение к…»)
    -> понятие признано ОТНОШЕНИЕМ
    -> описание отношения в реестре («REL_TRUST — доверие»)
    -> имена смыслов («ОКАЗАТЬ ДОВЕРИЕ», «ТЕРЯТЬ ДОВЕРИЕ»)
    -> правила incr/decr
    -> карточка ящика в базе
    -> BoxHandler считает доверие.

Ни одного списка предметных слов: всё это язык и данные реестра.
"""
import json
import os
import sys
import tempfile

os.environ.setdefault("AMANDA_OFFLINE", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

TRUST_TEXT = ("Доверие — это положительное отношение к объекту или субъекту, "
              "основанное на уверенности в его надёжности.")


@pytest.fixture(scope="module")
def drafted():
    """Учитель читает текст о доверии в пустую временную базу."""
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher

    tmp = tempfile.mkdtemp()
    base_path = os.path.join(tmp, "base.json")
    draft_path = os.path.join(tmp, "draft.json")
    empty = json.dumps({"entities": {}, "synapses": []})
    with open(base_path, "w", encoding="utf-8") as f:
        f.write(empty)
    with open(draft_path, "w", encoding="utf-8") as f:
        f.write(empty)
    writer = AmandaWriter(base_path=base_path, draft_path=draft_path)
    teacher = TextTeacher(writer=writer)
    stats = teacher.train(TRUST_TEXT)
    return writer.draft, stats


# ── учитель строит ящик ─────────────────────────────────────────────────

def test_teacher_makes_trust_a_box(drafted):
    base, stats = drafted
    card = base["entities"]["доверие"]
    assert card.get("box") is True
    assert card.get("kind") == "box"
    assert stats.get("relation_box", 0) >= 1


def test_box_scope_is_a_relation_between_two(drafted):
    """Отношение — всегда между двумя: область [owner, other, about]."""
    base, _ = drafted
    card = base["entities"]["доверие"]
    assert card["scope_fields"] == ["owner", "other", "about"]
    assert card["scope_bindings"]["owner"] == "question.focus_id"
    assert card["scope_bindings"]["other"] == "question.target_id"


def test_result_relation_comes_from_registry_description(drafted):
    """REL_TRUST назван по описанию отношения («доверие») — не списком слов."""
    base, _ = drafted
    card = base["entities"]["доверие"]
    assert card["result_relation"] == "REL_TRUST"
    assert card["initial"] == 0
    assert card["maximum"] == 254 or card["maximum"] == 255


def test_rules_split_into_grow_and_fall(drafted):
    """«ОКАЗАТЬ/ЗАВОЕВАТЬ ДОВЕРИЕ» -> incr, «ТЕРЯТЬ/УРОНИТЬ» -> decr."""
    base, _ = drafted
    rules = base["entities"]["доверие"]["synapses"]
    ids = {e["id"]: w for w, e in base["entities"].items()}
    by_action = {}
    for r in rules:
        by_action.setdefault(ids.get(r["match"]["action_id"]), set()).add(
            r["command"])
    assert "incr" in by_action.get("оказать", set())
    assert "incr" in by_action.get("завоевать", set())
    assert "decr" in by_action.get("терять", set())
    assert "decr" in by_action.get("уронить", set())


def test_activation_flag_is_relations(drafted):
    """Ящик включается, когда вопрос спрашивает про отношения между двумя."""
    base, _ = drafted
    assert base["entities"]["доверие"]["activation_flags"] == ["relations"]


def test_no_box_without_a_relation(drafted):
    """Обычное понятие (не отношение) ящиком не становится.

    Ящиков ровно два вида: ящик-ОТНОШЕНИЕ, построенный учителем из
    гиперонима («доверие»), и ящики ОБЩЕГО ШАБЛОНА модели психики
    (kind emotion / knowledge — данные knowledge_template.json, они
    добавляются только под уже найденный ящик отношения). Ни одно
    обычное понятие из текста ящиком не стало.
    """
    base, _ = drafted
    for word, card in base["entities"].items():
        if word == "доверие":
            continue
        if card.get("kind") in ("emotion", "knowledge"):
            continue          # ящики общего шаблона модели
        assert not card.get("box"), word


# ── ящик учителя исполняется BoxHandler ─────────────────────────────────

def _run_box(base, action_words, flags=("relations",)):
    from engine.box_handler import BoxHandler
    from engine.compiler import compile_to_binary
    from engine.graph import Graph

    graph = Graph()
    graph.load_binary(compile_to_binary(base))
    handler = BoxHandler(graph)
    card = base["entities"]["доверие"]
    events = []
    for word in action_words:
        action_id = next(
            r["match"]["action_id"] for r in card["synapses"]
            if base["entities"].get(word, {}).get("id") ==
            r["match"]["action_id"])
        events.append({"action": action_id, "subject": 8001,
                       "object": 8002, "recipient": 8002,
                       "about": 8003, "audience_id": 0})
    question = {"flags": list(flags), "trace": [],
                "focus_id": 8001, "target_id": 8002}
    return handler.analyze_story(question, events)


def test_box_from_teacher_counts_trust_up(drafted):
    """Ящик, собранный учителем, реально считает доверие: 0 -> 60."""
    base, _ = drafted
    res = _run_box(base, ["оказать"])
    assert res["state_changes"], "ящик не отработал"
    change = res["state_changes"][0]
    assert change["before"] == 0 and change["after"] == 60
    assert change["command"] == "incr"
    dyn = res["dynamic_synapses"][0]
    assert dyn["rel"] == "REL_TRUST"


def test_box_from_teacher_counts_trust_down(drafted):
    """Тот же ящик потом обрушивает доверие на «терять»: 60 -> 0."""
    base, _ = drafted
    res = _run_box(base, ["оказать", "терять"])
    changes = [(c["before"], c["after"], c["command"])
               for c in res["state_changes"]]
    assert changes == [(0, 60, "incr"), (60, 0, "decr")]


def test_box_stays_silent_without_the_relation_flag(drafted):
    """Нет в вопросе отношений — ящик не включается (0 изменений)."""
    base, _ = drafted
    res = _run_box(base, ["оказать"], flags=())
    assert res["state_changes"] == []


# ── ключевое слово ящика (key_box) через общий смысл RuWordNet ───────────

SECRET_TEXT = ("Доверие — это положительное отношение к объекту или субъекту, "
               "основанное на уверенности в его надёжности. "
               "Секрет — это тайна.")


@pytest.fixture(scope="module")
def drafted_with_secret():
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher

    tmp = tempfile.mkdtemp()
    base_path = os.path.join(tmp, "base.json")
    draft_path = os.path.join(tmp, "draft.json")
    empty = json.dumps({"entities": {}, "synapses": []})
    with open(base_path, "w", encoding="utf-8") as f:
        f.write(empty)
    with open(draft_path, "w", encoding="utf-8") as f:
        f.write(empty)
    writer = AmandaWriter(base_path=base_path, draft_path=draft_path)
    TextTeacher(writer=writer).train(SECRET_TEXT)
    return writer.draft


def test_secret_becomes_the_key_word_of_trust(drafted_with_secret):
    """У «секрета» и «доверия» общий смысл RWN -> секрет ключ ящика."""
    base = drafted_with_secret
    assert base["entities"]["секрет"].get("key_box") == "доверие"


def test_key_word_activates_the_box_by_edge(drafted_with_secret):
    """key_box пишется вместе с ребром слово -[ACTIVATES]-> ящик."""
    base = drafted_with_secret
    ids = {w: e["id"] for w, e in base["entities"].items()}
    acts = [(s["source"], s["target"]) for s in base["synapses"]
            if s.get("rel") == "ACTIVATES"]
    assert (ids["секрет"], ids["доверие"]) in acts


def test_box_turns_on_by_key_word_alone(drafted_with_secret):
    """Событие с предметом-ключом включает ящик без флага вопроса."""
    from engine.box_handler import BoxHandler
    from engine.compiler import compile_to_binary
    from engine.graph import Graph

    base = drafted_with_secret
    ids = {w: e["id"] for w, e in base["entities"].items()}
    card = base["entities"]["доверие"]
    action_id = next(r["match"]["action_id"] for r in card["synapses"]
                     if r["match"]["action_id"] == ids.get("оказать"))
    graph = Graph()
    graph.load_binary(compile_to_binary(base))
    handler = BoxHandler(graph)
    event = {"action": action_id, "subject": 8001, "object": 8002,
             "recipient": 8002, "about": ids["секрет"], "audience_id": 0}
    res = handler.analyze_story(
        {"flags": [], "trace": [], "focus_id": 8001, "target_id": 8002},
        [event])
    assert res["active_box_ids"] == [card["id"]]
    assert res["state_changes"][0]["after"] == 60


def test_key_actions_become_box_rules(drafted_with_secret):
    """Действия над ключом («РАСКРЫТЬ СЕКРЕТ») — правила его ящика."""
    base = drafted_with_secret
    ids = {w: e["id"] for w, e in base["entities"].items()}
    card = base["entities"]["доверие"]
    decr = {r["match"]["action_id"] for r in card["synapses"]
            if r.get("command") == "decr"}
    assert ids.get("раскрыть") in decr
    assert ids.get("выдать") in decr


def test_key_actions_do_not_bring_homonym_noise(drafted_with_secret):
    """Омоним «СЕКРЕЦИЯ» (выделяется секрет) в правила не попадает."""
    base = drafted_with_secret
    names = {e["id"]: w for w, e in base["entities"].items()}
    for rule in base["entities"]["доверие"]["synapses"]:
        action = names.get(rule["match"].get("action_id"))
        assert action != "выделяться"
