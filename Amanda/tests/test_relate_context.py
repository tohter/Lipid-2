# -*- coding: utf-8 -*-
"""§29: relate — поле карточки для контекстных связей, движок читает relate/parent.

Проверяем без данных проекта (мини-базы):
  * `AmandaWriter.add_relate` пишет лемму в `relate` и провенанс в `relate_meta`
    (`quote` / `source_type` / `condition`), переживая слияние;
  * `think_why` выводит цепочку через `relate`, как раньше через синапс RELATED;
  * контекстный движок идёт по `parent` и предпочитает ближний шаг и
    синапс перед relate.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _base_relate() -> dict:
    ents = {
        "автомобиль": {"id": 1, "kind": "entity"},
        "перекрёсток": {"id": 2, "kind": "entity"},
        "красный": {"id": 3, "kind": "entity",
                    "relate": ["светофор"],
                    "relate_meta": {"светофор": {
                        "quote": "на красный сигнал светофора",
                        "source_type": "wiki",
                        "condition": "cooccur:2"}}},
        "остановиться": {"id": 4, "kind": "action"},
        "светофор": {"id": 5, "kind": "entity"},
        "движение": {"id": 6, "kind": "entity"},
    }
    syn = [
        {"source": 1, "target": 4, "rel": "REL_CAN_DO", "weight": 200,
         "quote": "Автомобиль ... остановился на красный.", "source_type": "text"},
        {"source": 4, "target": 3, "rel": "OBJECT_OF", "weight": 255,
         "quote": "Автомобиль ... остановился на красный.", "source_type": "text"},
        {"source": 5, "target": 6, "rel": "PREVENTS", "weight": 200,
         "quote": "Светофор ... запрещает движение", "source_type": "wiki"},
    ]
    return {"entities": ents, "synapses": syn}


QUESTION = ("Автомобиль подъехал к перекрёстку и остановился на красный. "
            "Почему он остановился?")


def test_think_why_reads_relate_card_field():
    from lang.ru.think_why import Graph, think_why
    base = _base_relate()
    g = Graph(base)
    assert g.neighbours(3, "RELATED") == [5]
    assert g.quote_of(3, 5, "RELATED") == "на красный сигнал светофора"
    res = think_why(QUESTION, base)
    assert res["found"] is True
    assert "светофор" in res["answer"].lower()
    assert res["chain"]["via"] == ["RELATE"]
    assert any("красный сигнал светофора" in q for q in res["chain"]["quotes"])


def test_context_engine_follows_parent_and_nearest_first():
    from lang.ru.context_engine import find_forbidders
    from lang.ru.think_why import Graph
    base = {
        "entities": {
            "признак": {"id": 1, "kind": "attribute", "parent": "класс"},
            "класс": {"id": 2, "kind": "class",
                      "relate": ["запретчик"],
                      "relate_meta": {"запретчик": {
                          "quote": "класс связан с запретчиком",
                          "source_type": "wiki"}}},
            "запретчик": {"id": 3, "kind": "entity"},
            "цель": {"id": 4, "kind": "entity"},
        },
        "synapses": [
            {"source": 3, "target": 4, "rel": "PREVENTS", "weight": 200,
             "quote": "запретчик запрещает цель", "source_type": "text"},
        ],
    }
    g = Graph(base)
    found = find_forbidders(g, 1, subject_id=0, max_depth=3)
    assert found, "контекст не дошёл по parent -> relate до запретчика"
    assert found[0]["forbidder"] == 3
    assert found[0]["depth"] == 2
    assert [e["rel"] for e in found[0]["path"]] == ["PARENT", "RELATE"]
    assert found[0]["quotes"]


def test_context_prefers_synapse_over_relate_and_near_over_far():
    from lang.ru.context_engine import context_neighbours
    from lang.ru.think_why import Graph
    base = {
        "entities": {
            "a": {"id": 1, "kind": "entity",
                  "relate": ["r_near"],
                  "relate_meta": {"r_near": {
                      "quote": "q1", "source_type": "wiki"}}},
            "r_near": {"id": 2, "kind": "entity",
                       "relate": ["s_far"],
                       "relate_meta": {"s_far": {
                           "quote": "q2", "source_type": "wiki"}}},
            "s_near": {"id": 3, "kind": "entity"},
            "s_far": {"id": 4, "kind": "entity"},
        },
        "synapses": [
            {"source": 1, "target": 3, "rel": "RELATED", "weight": 200,
             "quote": "q3", "source_type": "wiki"},
        ],
    }
    g = Graph(base)
    nb = context_neighbours(g, 1)
    # при равной длине синапс RELATED идёт раньше relate
    assert [x["id"] for x in nb] == [3, 2]
    assert nb[0]["kind"] == "synapse"
    assert nb[1]["kind"] == "relate"


def test_add_relate_keeps_provenance_and_merges(tmp_path):
    from engine.store import open_store_for_base
    from teachers.amanda_writer import AmandaWriter, merge_learned
    base_path = str(tmp_path / "base.json")
    draft_path = str(tmp_path / "draft.json")
    with open(base_path, "w", encoding="utf-8") as f:
        json.dump({"entities": {
            "один": {"id": 1, "kind": "entity"},
            "два": {"id": 2, "kind": "entity"},
        }, "synapses": []}, f, ensure_ascii=False)
    store = open_store_for_base(base_path)
    w = AmandaWriter(base_path=base_path, draft_path=draft_path, store=store)
    assert w.add_relate(1, 2, weight=140, quote="цитата-связь",
                        source_type="wiki", condition="cooccur:2")
    card = w.draft["entities"]["один"]
    assert "два" in card["relate"]
    meta = card["relate_meta"]["два"]
    assert meta["quote"] == "цитата-связь"
    assert meta["source_type"] == "wiki"
    assert meta["condition"] == "cooccur:2"
    # повторная запись не плодит дубль, но дополняет пустое
    assert w.add_relate(1, 2, weight=150, quote="другая",
                        source_type="wikt", condition="")
    assert card["relate"].count("два") == 1
    assert card["relate_meta"]["два"]["quote"] == "цитата-связь"
    w.save()
    merge_learned(base_path=base_path, draft_path=draft_path, store=store)
    data = store.export_to_json()
    card2 = data["entities"]["один"]
    assert "два" in card2.get("relate", [])
    assert card2["relate_meta"]["два"]["source_type"] == "wiki"
