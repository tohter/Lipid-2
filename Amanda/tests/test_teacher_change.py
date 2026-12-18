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
            assert "неудача" in cond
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
