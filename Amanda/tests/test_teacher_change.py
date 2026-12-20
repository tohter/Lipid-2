# -*- coding: utf-8 -*-
"""Учитель: слышит ИЗМЕНЕНИЕ СВОЙСТВА и его УСЛОВИЕ (языковые рамки).

Абзац про мастера и ученика:
  «когда новичок сталкивается с повторяющейся неудачей и пытается
   ускориться, ... точность движений падает ещё сильнее, а количество
   ошибок только растёт»

Из него учитель должен вынести знание:
  ускориться DECREASES точность движений (условие: повторяющаяся неудача)
  ускориться INCREASES количество ошибок

Рамки общие, без предметных слов:
  * `_analyze_change`  — «<сущ> падает/растёт» (знак — из lang/ru/frames)
  * `_condition_span`  — «когда <A>, <B>»: A условие, B следствие
  * `_condition_agents` — действия условия; толчок — ближайшее к следствию
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PARA = (
    "Пожилой мастер Сергей Иванович молча наблюдал за ним со своего верстака, "
    "протирая стамеску ветошью. Он хорошо знал эту ловушку: когда новичок "
    "сталкивается с повторяющейся неудачей и пытается ускориться, чтобы "
    "быстрее исправить брак, точность движений падает ещё сильнее, а "
    "количество ошибок только растёт. Спешка в тонкой ручной работе почти "
    "всегда оборачивается лишней тратой материала и времени."
)

SENT = (
    "Он хорошо знал эту ловушку: когда новичок сталкивается с повторяющейся "
    "неудачей и пытается ускориться, чтобы быстрее исправить брак, точность "
    "движений падает ещё сильнее, а количество ошибок только растёт."
)


@pytest.fixture(scope="module")
def teacher():
    from teachers.train_text import TextTeacher
    return TextTeacher.__new__(TextTeacher)


@pytest.fixture(scope="module")
def draft(tmp_path_factory):
    """Прогон абзаца через учителя во временную пустую базу."""
    import json

    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher

    d = tmp_path_factory.mktemp("change")
    bp, dp = d / "base.json", d / "draft.json"
    for p in (bp, dp):
        p.write_text(json.dumps({"entities": {}, "synapses": []}),
                     encoding="utf-8")
    w = AmandaWriter(base_path=str(bp), draft_path=str(dp))
    TextTeacher(writer=w).train(PARA)
    return w.draft


# ── рамка изменения ─────────────────────────────────────────────────────

def test_change_is_heard(teacher):
    """«точность движений падает, а количество ошибок растёт» — два изменения."""
    got = teacher._analyze_change(SENT)
    names = {name: sign for name, sign, _ in got}
    assert names.get("точность движение") == -1
    assert names.get("количество ошибка") == +1


@pytest.mark.parametrize("sentence", [
    "Он молча наблюдал за ним.",
    "Мастер протирал стамеску ветошью.",
    "",
])
def test_change_is_silent_without_change(teacher, sentence):
    assert not teacher._analyze_change(sentence)


def test_condition_span_splits_into_clause_and_main(teacher):
    cond = teacher._condition_span(SENT)
    assert cond is not None
    cond_toks, main_toks = cond
    assert any(t.get("lemma") == "ускориться" for t in cond_toks)
    assert any(t.get("lemma") == "падать" for t in main_toks)


def test_condition_agent_is_the_last_verb(teacher):
    """Толчок — ближайшее к следствию действие: «ускориться»."""
    cond = teacher._condition_span(SENT)
    agents = teacher._condition_agents(cond[0])
    assert agents and agents[-1] == "ускориться"
    assert "сталкиваться" in agents     # остальные — обстоятельство


# ── что учитель записал в базу ──────────────────────────────────────────

def _edges(draft):
    byid = {int(c["id"]): n for n, c in draft["entities"].items()
            if isinstance(c, dict) and c.get("id")}
    out = []
    for s in draft["synapses"]:
        if s.get("rel") in ("INCREASES", "DECREASES") and s.get("weight") == 200:
            out.append((byid.get(int(s["source"])), s["rel"],
                        byid.get(int(s["target"])), s.get("condition") or "",
                        s.get("quote") or ""))
    return out


def test_urgency_raises_errors_and_lowers_precision(draft):
    got = {(a, rel, b) for a, rel, b, _, _ in _edges(draft)}
    assert ("ускориться", "DECREASES", "точность движение") in got
    assert ("ускориться", "INCREASES", "количество ошибка") in got


def test_knowledge_edge_carries_condition_and_quote(draft):
    for a, rel, b, cond, quote in _edges(draft):
        if a == "ускориться" and b == "точность движение":
            assert "неудач" in cond
            assert "точность" in quote      # цитата-источник едет с ребром
            return
    raise AssertionError("ребра нет")


def test_trend_is_written_to_the_concept_card(draft):
    """Знак изменения — в карточку понятия (trend), а не выдумывается заново."""
    assert (draft["entities"]["точность движение"].get("trend")) == -1
    assert (draft["entities"]["количество ошибка"].get("trend")) == +1


# ── следствие: «X оборачивается Y» (творительный) → CAUSES ──────────────

def test_urgency_turns_into_waste(draft):
    """«Спешка ... оборачивается лишней тратой материала и времени»."""
    byid = {int(c["id"]): n for n, c in draft["entities"].items()
            if isinstance(c, dict) and c.get("id")}
    got = {(byid.get(int(s["source"])), byid.get(int(s["target"])))
           for s in draft["synapses"] if s.get("rel") == "CAUSES"}
    assert ("спешка", "трата") in got


# ── думалка: «Почему <величина> растёт/падает?» ──────────────────────────

def test_why_change_is_answered_from_the_mined_edges(tmp_path):
    """Вопрос «почему» отвечается по рёбрам INCREASES/DECREASES учителя."""
    import json

    from lang.ru.think_why import think_why
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher

    bp, dp = tmp_path / "b.json", tmp_path / "d.json"
    for p in (bp, dp):
        p.write_text(json.dumps({"entities": {}, "synapses": []}),
                     encoding="utf-8")
    w = AmandaWriter(base_path=str(bp), draft_path=str(dp))
    TextTeacher(writer=w).train(PARA)
    w.save()
    base = json.loads(dp.read_text(encoding="utf-8"))

    r = think_why("Почему количество ошибок растёт?", base)
    assert r["found"] and "ускориться" in r["answer"]
    assert "количество" in r["answer"]

    r2 = think_why("Почему точность движений падает?", base)
    assert r2["found"] and "ускориться" in r2["answer"]
    assert "точность" in r2["answer"]


def test_why_link_answers_about_relation_not_change():
    """«Почему сокрытие усиливает тревожность?» — ответ по ребру INCREASES.

    Глагол «усиливать» есть и в рамках связи, и в глаголах изменения:
    вопрос с ДВУМЯ понятиями базы — про связь, а не про «величина растёт».
    """
    from lang.ru.think_why import think_why

    base = {
        "entities": {
            "сокрытие": {"id": 1, "kind": "entity"},
            "тревожность": {"id": 2, "kind": "entity"},
        },
        "synapses": [{
            "source": 1, "target": 2, "rel": "INCREASES", "weight": 200,
            "confidence": 0.45, "modality": "may", "origin": "frame",
            "quote": "сокрытие значимой информации усиливает тревожность",
            "source_type": "prose",
        }],
        "quarantine": [],
    }
    r = think_why("Почему сокрытие усиливает тревожность?", base)
    assert r["found"] and r["answer"] == "потому что сокрытие усиливает тревожность"
    assert r["quotes"] and "тревожность" in r["quotes"][0]


def test_why_link_does_not_take_a_change_question_for_a_link():
    """«Почему растёт растерянность?» — вопрос о величине, не о связи."""
    from lang.ru.think_why import think_why

    base = {
        "entities": {
            "растерянность": {"id": 1, "kind": "entity"},
            "встреча": {"id": 2, "kind": "entity"},
        },
        "synapses": [{
            "source": 2, "target": 1, "rel": "CAUSES", "weight": 200,
            "confidence": 0.45, "modality": "may", "origin": "frame",
            "quote": "встреча вызывает растерянность", "source_type": "prose",
        }],
        "quarantine": [],
    }
    r = think_why("Почему растёт растерянность?", base)
    assert r["found"] and "встреч" in r["answer"]


def test_why_link_does_not_guess_a_missing_link():
    """Связи нет — «не знаю», а не перетолкование в «величина растёт»."""
    from lang.ru.think_why import think_why

    base = {
        "entities": {
            "близость": {"id": 1, "kind": "entity"},
            "тревожность": {"id": 2, "kind": "entity"},
            "нарушение": {"id": 3, "kind": "entity"},
        },
        "synapses": [{
            "source": 3, "target": 2, "rel": "INCREASES", "weight": 200,
            "confidence": 0.45, "modality": "may", "origin": "frame",
            "quote": "нарушение усиливает тревожность", "source_type": "prose",
        }],
        "quarantine": [],
    }
    r = think_why("Почему близость усиливает тревожность?", base)
    assert r["found"] is False and not r["answer"]


def test_why_link_finds_multiword_entity():
    """Имя в базе многословное («плотность столкновение») — ищем по леммам."""
    from lang.ru.think_why import think_why

    base = {
        "entities": {
            "плотность столкновение": {"id": 1, "kind": "entity"},
            "кластеризация": {"id": 2, "kind": "entity"},
            "плотность": {"id": 3, "kind": "entity"},
        },
        "synapses": [{
            "source": 1, "target": 2, "rel": "CAUSES", "weight": 200,
            "confidence": 0.45, "modality": "may", "origin": "frame",
            "quote": "плотность столкновений вызывает кластеризацию",
            "source_type": "prose",
        }],
        "quarantine": [],
    }
    r = think_why("Почему плотность столкновение порождает кластеризацию?", base)
    assert r["found"] and "кластеризацию" in r["answer"]


def test_why_link_accusative_object_and_causes_verb():
    """«требует проверку», «порождает кластеризацию» — винительный падеж."""
    from lang.ru.think_why import think_why

    base = {
        "entities": {
            "утверждение": {"id": 1, "kind": "entity"},
            "проверка": {"id": 2, "kind": "entity"},
        },
        "synapses": [{
            "source": 1, "target": 2, "rel": "REQUIRES", "weight": 200,
            "confidence": 0.45, "modality": "may", "origin": "frame",
            "quote": "утверждение может требовать проверки",
            "source_type": "prose",
        }],
        "quarantine": [],
    }
    r = think_why("Почему утверждение требует проверки?", base)
    assert r["found"] and r["answer"].endswith("проверку")


def test_why_link_depends_on_genitive_with_preposition():
    """«устойчивость зависит от способности» — «от» + родительный падеж."""
    from lang.ru.think_why import think_why
    base = {
        "entities": {"устойчивость": {"id": 1}, "способность": {"id": 2}},
        "synapses": [{"source": 1, "target": 2, "rel": "DEPENDS_ON",
                      "quote": "устойчивость зависит от способности"}],
    }
    r = think_why("Почему устойчивость зависит от способности?", base)
    assert r.get("found")
    assert "зависит от способности" in r["answer"]


def test_why_link_chain_of_two_edges():
    """«Почему близость провоцирует симптом?» — цепочка из двух рёбер."""
    from lang.ru.think_why import think_why
    base = {
        "entities": {"близость": {"id": 1}, "провоцировать": {"id": 2},
                     "симптом": {"id": 3}},
        "synapses": [
            {"source": 1, "target": 2, "rel": "REL_CAN_DO",
             "quote": "близость может провоцировать"},
            {"source": 2, "target": 3, "rel": "OBJECT_OF",
             "quote": "провоцирует симптом"},
        ],
    }
    r = think_why("Почему близость провоцирует симптом?", base)
    assert r.get("found"), r
    assert "провоцирует" in r["answer"]
    assert r["chain"]["via"] == ["REL_CAN_DO", "OBJECT_OF"]


def test_why_link_chain_does_not_invent():
    """Цепочки нет — ответа нет (не выдумываем причину)."""
    from lang.ru.think_why import think_why
    base = {
        "entities": {"близость": {"id": 1}, "провоцировать": {"id": 2},
                     "симптом": {"id": 3}},
        "synapses": [
            {"source": 1, "target": 2, "rel": "REL_CAN_DO"},
        ],
    }
    r = think_why("Почему близость провоцирует симптом?", base)
    assert not r.get("found")


def test_determine_is_causes_frame():
    """«баланс определяет кинетику» — CAUSES по рамке глагола."""
    from lang.ru import frames
    assert frames.is_link_verb("определять")
    assert frames.link_type("определять") == "CAUSES"
