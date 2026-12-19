# -*- coding: utf-8 -*-
"""Карантин и сон (ночь §22).

Проверяем три вещи:
  * доверие считается из данных (source_types.trust × способ вывода);
  * слабый вывод (имя смысла RuWordNet) идёт в карантин, а не в граф;
  * рамка текста из прозы попадает в граф как «возможно» (may), а сон
    подтверждает и поднимает доверие.

Предметных слов в тесте нет: берём абзац из лирики только как образец
прозы (он про ремесло, ничего специфичного для движка).
"""
import json

import pytest

from engine import sleep, trust

PARA = (
    "Пожилой мастер Сергей Иванович молча наблюдал за ним со своего верстака, "
    "протирая стамеску ветошью. Он хорошо знал эту ловушку: когда новичок "
    "сталкивается с повторяющейся неудачей и пытается ускориться, чтобы "
    "быстрее исправить брак, точность движений падает ещё сильнее, а "
    "количество ошибок только растёт. Спешка в тонкой ручной работе почти "
    "всегда оборачивается лишней тратой материала и времени."
)


def test_trust_comes_from_config_data():
    """Порог и доверие источников — из sleep_config.json, не из кода."""
    cfg = trust.load_config()
    assert trust.threshold(cfg) == pytest.approx(0.85)
    assert trust.source_trust("prose", cfg) < trust.source_trust("textbook", cfg)
    assert trust.source_trust("prose", cfg) == pytest.approx(0.45)


def test_reliable_frame_in_prose_is_may_not_must(tmp_path):
    """Рамка из прозы: в граф, но как «возможно» (may), с доверием."""
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher

    bp, dp = tmp_path / "b.json", tmp_path / "d.json"
    for p in (bp, dp):
        p.write_text(json.dumps({"entities": {}, "synapses": []}),
                     encoding="utf-8")
    w = AmandaWriter(base_path=str(bp), draft_path=str(dp))
    st = TextTeacher(writer=w).train(PARA)
    w.save()
    assert st.get("genre") == "prose"
    draft = json.loads(dp.read_text(encoding="utf-8"))
    assert draft["synapses"], "рамка из прозы должна дойти до графа"
    assert all(s.get("modality") == "may" for s in draft["synapses"])
    assert draft["synapses"][0].get("confidence") < trust.threshold()


def test_rwn_sense_names_go_to_quarantine(tmp_path):
    """Имя смысла RuWordNet — сомнительно: в карантин, не в граф."""
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher

    bp, dp = tmp_path / "b.json", tmp_path / "d.json"
    for p in (bp, dp):
        p.write_text(json.dumps({"entities": {}, "synapses": []}),
                     encoding="utf-8")
    w = AmandaWriter(base_path=str(bp), draft_path=str(dp))
    TextTeacher(writer=w).train(PARA)
    w.save()
    draft = json.loads(dp.read_text(encoding="utf-8"))
    q = draft.get("quarantine") or []
    assert q, "сомнительные связи должны попасть в карантин"
    assert all(item.get("origin") == "rwn_sense" for item in q)


def test_sleep_does_not_confirm_its_own_source(tmp_path):
    """Сон не подтверждает ребро тем же источником (тавтология RuWordNet)."""
    base = {"entities": {}, "synapses": [], "quarantine": []}
    stats = sleep.run(base, use_wiki=False)
    assert stats["promoted"] == 0

    # ребро из имени смысла: RuWordNet его не «подтверждает» как независимое
    base["quarantine"].append({
        "source": 1, "target": 2, "rel": "INCREASES", "confidence": 0.38,
        "origin": "rwn_sense", "evidence": 1, "checks": []})
    base["entities"] = {"а": {"id": 1}, "б": {"id": 2}}
    stats = sleep.run(base, use_wiki=False)
    assert stats["confirmed"] == 0


def test_sleep_promotes_after_repeat(tmp_path):
    """Повторное свидетельство поднимает доверие; сон повышает до графа."""
    base = {"entities": {"а": {"id": 1}, "б": {"id": 2}},
            "synapses": [],
            "quarantine": [{"source": 1, "target": 2, "rel": "INCREASES",
                            "confidence": 0.3825, "origin": "rwn_sense",
                            "evidence": 2, "checks": []}]}
    stats = sleep.run(base, use_wiki=False, config={
        "routing": {"direct_base_trust": 0.5},
        "source_types": {"textbook": {"trust": 0.85}}})
    assert stats["confirmed"] >= 1
    assert stats["promoted"] == 1
    assert any(s.get("origin") == "sleep" for s in base["synapses"])


def test_quarantine_survives_json_roundtrip(tmp_path):
    """Карантин переживает круговорот JSON -> SQLite -> JSON."""
    from engine.store import open_store_for_base

    p = tmp_path / "base.json"
    data = {"entities": {"а": {"id": 1}}, "synapses": [],
            "quarantine": [{"source": 1, "target": 2, "rel": "CAUSES",
                            "confidence": 0.3, "origin": "rwn_sense"}]}
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    store = open_store_for_base(str(p), db_path=str(tmp_path / "base.db"))
    out = store.export_to_json()
    assert out.get("quarantine")
    assert out["quarantine"][0]["rel"] == "CAUSES"


# ── рамки прозы: склонность, прекращение (ночь §22) ──────────────────────

def test_modal_sklonnost_is_can_do():
    """«память склонна идеализировать прошлое» -> способность действия."""
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher
    import tempfile, os
    d = tempfile.mkdtemp()
    t = TextTeacher(writer=AmandaWriter(
        base_path=os.path.join(d, "b.json"),
        draft_path=os.path.join(d, "d.json")))
    got = t._analyze_can_do(
        "С возрастом человеческая память склонна идеализировать прошлое.")
    assert got and got[0] == "память" and got[1] == "идеализировать"


def test_stop_verb_is_loss():
    """«человек перестаёт замечать ошибки» -> прекращение действия."""
    from lang.ru import frames
    assert frames.stop_sign("перестать") == -1
    assert frames.stop_sign("переставать") == -1
    assert frames.stop_sign("расти") is None


def test_why_change_answers_about_cause(tmp_path):
    """«Почему растёт растерянность?» — по ребру CAUSES из цитаты."""
    from lang.ru import think_why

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
    r = think_why.think_why("Почему растёт растерянность?", base)
    assert r.get("found") and "встреч" in (r.get("answer") or "")
