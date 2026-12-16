# -*- coding: utf-8 -*-
"""Думалка «почему» (`lang/ru/think_why.py`) и провенанс связей.

Строим МАЛЕНЬКУЮ базу вручную — ровно те рёбра, которые добываются из
источников отдельными тестами (`test_mine_*`). Здесь проверяется только
вывод: из рёбер реестра думалка обязана собрать ответ, не зная ни одного
предметного слова.

Ожидаемая цепочка:
    автомобиль -[REL_CAN_DO]-> остановиться -[OBJECT_OF]-> красный
    красный -[RELATED]- светофор -[PREVENTS]-> движение
    -> «потому что красный светофор запрещает движение»
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from lang.ru.think_why import Graph, think_why  # noqa: E402

QUESTION = ("Автомобиль подъехал к перекрёстку и остановился на красный. "
            "Почему он остановился?")


def _mini_base() -> dict:
    """Мини-база: только добытые рёбра, ничего лишнего."""
    ents = {
        "автомобиль": {"id": 1, "kind": "entity"},
        "перекрёсток": {"id": 2, "kind": "entity"},
        "красный": {"id": 3, "kind": "entity"},
        "остановиться": {"id": 4, "kind": "action"},
        "светофор": {"id": 5, "kind": "entity"},
        "движение": {"id": 6, "kind": "entity"},
    }
    syn = [
        {"source": 1, "target": 4, "rel": "REL_CAN_DO", "weight": 200,
         "quote": "Автомобиль ... остановился на красный.", "source_type": "text"},
        {"source": 4, "target": 3, "rel": "OBJECT_OF", "weight": 255,
         "quote": "Автомобиль ... остановился на красный.", "source_type": "text"},
        {"source": 3, "target": 5, "rel": "RELATED", "weight": 200,
         "quote": "на красный сигнал светофора", "source_type": "wiki"},
        {"source": 5, "target": 6, "rel": "PREVENTS", "weight": 200,
         "quote": "Светофор разрешает или запрещает движение", "source_type": "wiki"},
    ]
    return {"entities": ents, "synapses": syn}


# ── граф ────────────────────────────────────────────────────────────────

def test_graph_reads_names_and_edges():
    g = Graph(_mini_base())
    assert g.name(1) == "автомобиль"
    assert [e["target"] for e in g.edges(5, "PREVENTS")] == [6]
    # RELATED ищется в ОБЕ стороны
    assert g.neighbours(3, "RELATED") == [5]
    assert g.neighbours(5, "RELATED") == [3]


def test_graph_ignores_unknown_fields():
    base = _mini_base()
    base["synapses"].append({"target": 6, "rel": "RELATED"})  # без source
    base["synapses"].append({"source": 1, "target": 2})       # без rel
    g = Graph(base)          # не падает на мусоре
    assert g.name(6) == "движение"
    assert all(e["rel"] for e in g.out.get(1, []))


# ── разбор вопроса ──────────────────────────────────────────────────────

def test_pronoun_resolves_to_previous_subject():
    """«Почему он остановился?» — «он» = субъект прошлого предложения."""
    g = Graph(_mini_base())
    res = think_why(QUESTION, _mini_base())
    assert res["found"] is True
    assert res["chain"]["subject"] == "автомобиль"
    assert res["chain"]["action"] == "остановиться"


def test_subject_by_name_in_question():
    """Без местоимения: «Почему автомобиль остановился?»"""
    q = ("Почему автомобиль остановился на красный?")
    res = think_why(q, _mini_base())
    assert res["found"] is True
    assert res["chain"]["subject"] == "автомобиль"


# ── вывод ───────────────────────────────────────────────────────────────

def test_answer_is_the_required_meaning():
    res = think_why(QUESTION, _mini_base())
    assert res["found"] is True
    let = res["answer"].lower()
    assert "красн" in let
    assert "светофор" in let
    assert "запрещ" in let
    assert "движен" in let


def test_answer_comes_with_quotes():
    """Каждый шаг вывода опирается на цитату-факт."""
    res = think_why(QUESTION, _mini_base())
    quotes = res["chain"]["quotes"]
    assert quotes, "вывод без цитат не доказан"
    assert any("светофор" in q.lower() for q in quotes)


def test_no_reason_no_answer():
    """Нет запрета в базе — думалка не врёт, а молчит."""
    base = _mini_base()
    base["synapses"] = [s for s in base["synapses"]
                        if s["rel"] != "PREVENTS"]
    res = think_why(QUESTION, base)
    assert res["found"] is False
    assert res["answer"] == ""


def test_without_attribute_link_no_answer():
    """Есть запрет, но признак «красный» с ним не связан — молчим."""
    base = _mini_base()
    base["synapses"] = [s for s in base["synapses"]
                        if not (s["rel"] == "RELATED")]
    res = think_why(QUESTION, base)
    assert res["found"] is False


def test_empty_base_does_not_crash():
    res = think_why(QUESTION, {"entities": {}, "synapses": []})
    assert res["found"] is False


def test_direction_matters():
    """Ребро PREVENTS читается из запретчика НАРУЖУ, не наоборот."""
    base = _mini_base()
    for s in base["synapses"]:
        if s["rel"] == "PREVENTS":
            s["source"], s["target"] = s["target"], s["source"]
    res = think_why(QUESTION, base)
    assert res["found"] is False


# ── провенанс ───────────────────────────────────────────────────────────

def test_draft_keeps_quote_through_sqlite(tmp_path):
    """Цитата переживает круговорот JSON -> SQLite-черновик -> обратно.

    Раньше `Store.load_draft` собирал синапсы из фиксированных колонок и
    молча терял `quote`/`source_type` — вывод оставался без доказательства.
    """
    from engine.store import Store

    base_path = str(tmp_path / "b.json")
    db_path = str(tmp_path / "b.db")
    draft_id = str(tmp_path / "b.json.draft")
    store = Store(db_path)
    store.save_draft(draft_id, _mini_base())

    loaded = store.load_draft(draft_id)
    assert loaded is not None
    quotes = [s.get("quote") for s in loaded.get("synapses", [])]
    assert any(q for q in quotes), "цитаты потеряны при чтении черновика"
    assert any(s.get("source_type") for s in loaded["synapses"])


# ── интеграция (долго: локальный индекс + дамп Вики) ────────────────────

@pytest.mark.skipif(os.environ.get("AMANDA_SLOW") != "1",
                    reason="долго: ~50 с, нужен локальный индекс Вики; "
                           "включается AMANDA_SLOW=1")
def test_end_to_end_text_to_answer(tmp_path):
    """Текст -> база (учитель + RWN + Вики) -> ответ «почему»."""
    from tools import build_base as bb

    text = "Автомобиль подъехал к перекрёстку и остановился на красный."
    base = bb.build(text, str(tmp_path / "base.json"), depth=1,
                    wiki=True, wiki_limit=2, log=lambda *a, **k: None)
    res = think_why(text + " Почему он остановился?", base)
    assert res["found"] is True
    let = res["answer"].lower()
    assert "светофор" in let and "запрещ" in let and "движен" in let
