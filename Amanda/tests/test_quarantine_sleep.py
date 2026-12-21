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


# ── §25. Интернет-подтверждение и вопросы пользователю ───────────────


def test_web_check_offline_never_goes_online(monkeypatch):
    """AMANDA_OFFLINE=1 — сеть не трогаем, ответ «offline»."""
    monkeypatch.setenv("AMANDA_OFFLINE", "1")
    from engine import web_check
    assert web_check.offline() is True
    out = web_check.check_edge("снижать", "вес", "DECREASES")
    assert out["ok"] is False and out["why"] == "offline"


def test_web_check_refuses_self_source(monkeypatch):
    """Википедия не подтверждает ребро, порождённое самой Википедией."""
    monkeypatch.delenv("AMANDA_OFFLINE", raising=False)
    from engine import web_check
    monkeypatch.setattr(web_check, "offline", lambda: False)
    out = web_check.check_edge("снижать", "вес", "DECREASES",
                               source_type="encyclopedia")
    assert out["why"] == "self_source" and out["ok"] is False


def test_sign_by_nominalisation_reads_count(monkeypatch):
    """Знак считается по перевесу аннотаций (номинализация)."""
    monkeypatch.setattr("time.sleep", lambda *_a: None)
    from engine import web_check
    monkeypatch.setattr(web_check, "offline", lambda: False)
    counts = {"снижение вес": 0}
    calls = []

    def fake(phrase):
        calls.append(phrase)
        return {"снижение вес": 30, "увеличение вес": 3}.get(phrase, 0)

    monkeypatch.setattr(web_check, "abstract_count", fake)
    assert web_check.sign_by_nominalisation("снижать", "вес") == -1
    assert any("снижение" in c for c in calls)


def test_sleep_asks_user_when_nothing_confirms(monkeypatch):
    """Не подтверждено нигде -> вопрос в очереди `questions`."""
    from engine import sleep
    base = {
        "entities": {"писать": {"id": 1}, "текст": {"id": 2}},
        "synapses": [],
        "quarantine": [{"source": 1, "target": 2, "rel": "INCREASES",
                        "confidence": 0.3825, "origin": "rwn_sense",
                        "evidence": 1, "checks": []}],
    }
    st = sleep.run(base, use_wiki=False, online=False, ask_user=True)
    assert st["asked"] == 1
    q = base["questions"][0]
    assert "писать" in q["ask"] and "текст" in q["ask"]
    assert q["status"] == "waiting"


def test_user_answer_promotes_or_rejects():
    """Ответ «да» переносит связь в граф, «нет» — удаляет из карантина."""
    from engine import sleep
    base = {
        "entities": {"писать": {"id": 1}, "текст": {"id": 2},
                     "читать": {"id": 3}},
        "synapses": [],
        "quarantine": [
            {"source": 1, "target": 2, "rel": "INCREASES", "confidence": 0.3,
             "origin": "rwn_sense", "evidence": 1, "checks": []},
            {"source": 3, "target": 2, "rel": "INCREASES", "confidence": 0.3,
             "origin": "rwn_sense", "evidence": 1, "checks": []},
        ],
    }
    sleep.run(base, use_wiki=False, online=False, ask_user=True)
    assert len(sleep.pending_questions(base)) == 2
    yes = sleep.answer_question(base, 0, True)
    assert yes["promoted"] == 1
    edge = base["synapses"][-1]
    assert edge["origin"] == "user" and edge["confidence"] == 1.0
    no = sleep.answer_question(base, 1, False)
    assert no["rejected"] == 1
    assert len(base["quarantine"]) == 0
    assert len(sleep.pending_questions(base)) == 0


def test_web_sign_confirms_but_phrase_alone_does_not(monkeypatch):
    """Знак из сети поднимает доверие; одна цитата — нет, только вопрос."""
    from engine import sleep, web_check
    base = {
        "entities": {"снижать": {"id": 1}, "вес": {"id": 2},
                     "писать": {"id": 3}, "текст": {"id": 4}},
        "synapses": [],
        "quarantine": [
            {"source": 1, "target": 2, "rel": "DECREASES", "confidence": 0.5,
             "origin": "rwn_sense", "evidence": 1, "checks": []},
            {"source": 3, "target": 4, "rel": "INCREASES", "confidence": 0.5,
             "origin": "rwn_sense", "evidence": 1, "checks": []},
        ],
    }
    monkeypatch.setattr(web_check, "offline", lambda: False)

    def fake(src, tgt, rel, source_type=None, delay=True):
        if src == "снижать":
            return {"ok": True, "sign": -1, "quote": None, "why": "sign"}
        return {"ok": False, "sign": None, "quote": "он писал текст.",
                "why": "quote"}

    monkeypatch.setattr(web_check, "check_edge", fake)
    st = sleep.run(base, use_wiki=False, online=True, ask_user=True)
    # знак подтверждён -> доверие перешло порог -> ребро в графе
    assert st["web_confirmed"] == 1 and st["promoted"] == 1
    edge = [s for s in base["synapses"] if s["source"] == 1][0]
    assert "web" in edge["checks"] and edge["confidence"] >= 0.85
    # цитата есть, знака нет -> доверие не поднялось, ребро в карантине
    phrase_item = [x for x in base["quarantine"] if x["source"] == 3][0]
    assert phrase_item["confidence"] == 0.5
    assert "web_phrase" in phrase_item["checks"]
    # и оно спрашивает пользователя
    assert any("писать" in q["ask"] for q in base["questions"])


# ── §25. Грамота: словарный знак через антонимы ──────────────────────


def test_gramota_offline_never_goes_online(monkeypatch):
    """AMANDA_OFFLINE=1 — словари Грамоты не трогаем."""
    monkeypatch.setenv("AMANDA_OFFLINE", "1")
    from tools import gramota_check as gc
    assert gc.offline() is True
    out = gc.check_edge("снизить", "вес", "DECREASES")
    assert out["ok"] is False and out["why"] == "offline"


def test_gramota_sign_from_antonyms(monkeypatch):
    """Знак по антонимам: «снизить» Ант.=повысить → знак −1."""
    from tools import gramota_check as gc
    monkeypatch.setattr(gc, "offline", lambda: False)
    monkeypatch.setattr(gc, "antonyms", lambda w, depth=1: ["повысить", "увеличить"])
    assert gc.sign_from_antonyms("снизить") == -1
    monkeypatch.setattr(gc, "antonyms", lambda w, depth=1: ["уменьшить", "снизить"])
    assert gc.sign_from_antonyms("увеличить") == 1
    monkeypatch.setattr(gc, "antonyms", lambda w, depth=1: [])
    assert gc.sign_from_antonyms("писать") is None


def test_gramota_check_edge_matches_rel(monkeypatch):
    """Словарный знак должен совпасть с ребром; иначе — conflict."""
    from tools import gramota_check as gc
    monkeypatch.setattr(gc, "offline", lambda: False)
    monkeypatch.setattr(gc, "antonyms", lambda w, depth=1: ["увеличить", "повысить"])
    ok = gc.check_edge("снизить", "вес", "DECREASES")
    assert ok["ok"] is True and ok["sign"] == -1
    bad = gc.check_edge("снизить", "вес", "INCREASES")
    assert bad["ok"] is False and bad["why"] == "conflict"


def test_gramota_refuses_self_source(monkeypatch):
    """Википедия/энциклопедия сама себя не подтверждает."""
    from tools import gramota_check as gc
    monkeypatch.setattr(gc, "offline", lambda: False)
    out = gc.check_edge("снизить", "вес", "DECREASES",
                        source_type="encyclopedia")
    assert out["why"] == "self_source" and out["ok"] is False


def test_gramota_antonym_ref_goes_to_perfective(monkeypatch):
    """Несовершенный вид отсылает к совершенному («см. снизить»)."""
    from tools import gramota_check as gc
    monkeypatch.setattr(gc, "offline", lambda: False)
    seen = []

    def fake_get(word, mode="slovari"):
        seen.append(word)
        if word == "снижать":
            return "снижать БУС СНИЖАТЬ см. снизить ."
        return "снизить БУС Ант. повысить, поднять. С. уровень."

    monkeypatch.setattr(gc, "_get", fake_get)
    ants = gc.antonyms("снижать")
    assert "повысить" in ants and "снижать" in seen and "снизить" in seen


def test_sleep_marks_gramota_evidence(monkeypatch):
    """Сон ставит свидетельство gramota и поднимает доверие."""
    from engine import sleep, web_check
    from tools import gramota_check as gc
    base = {
        "entities": {"снижать": {"id": 1}, "вес": {"id": 2}},
        "synapses": [],
        "quarantine": [
            {"source": 1, "target": 2, "rel": "DECREASES", "confidence": 0.5,
             "origin": "rwn_sense", "evidence": 1, "checks": []},
        ],
    }
    monkeypatch.setattr(web_check, "offline", lambda: False)
    monkeypatch.setattr(gc, "offline", lambda: False)
    monkeypatch.setattr(gc, "antonyms", lambda w, depth=1: ["увеличить"])
    st = sleep.run(base, use_wiki=False, online=True, ask_user=True)
    assert st["web_confirmed"] >= 1
    # знак подтверждён словарём -> доверие перешло порог -> ребро в графе
    edges = [s for s in base["synapses"] if s["source"] == 1]
    assert edges and "gramota" in edges[0]["checks"]
    assert edges[0]["confidence"] >= 0.85


def test_sign_step_is_counted_once(monkeypatch):
    """web+gramota — ОДНО свидетельство знака, а не два.

    Знак подтверждён словарём (checks=['web','gramota']): доверие растёт на
    шаг `sign` (0.47) один раз -> 0.3825 + 0.47 = 0.8525, порог 0.85
    достигнут. Если считать два раза, вышло бы 1.0 — неверно.
    """
    from engine import sleep, web_check
    from tools import gramota_check as gc

    steps = (sleep.trust_module.load_config().get("sleep") or {}).get(
        "confidence_step") or {}
    assert steps.get("sign", 0) > steps.get("fact", 0), "знак твёрже факта"
    sign_step = float(steps["sign"])

    base = {
        "entities": {"усиливать": {"id": 1}, "контроль": {"id": 2}},
        "synapses": [],
        "quarantine": [{
            "source": 1, "target": 2, "rel": "INCREASES",
            "confidence": 0.3825, "origin": "rwn_sense", "evidence": 1,
            "checks": [],
        }],
    }
    monkeypatch.setattr(web_check, "offline", lambda: False)
    monkeypatch.setattr(gc, "offline", lambda: False)
    monkeypatch.setattr(gc, "antonyms", lambda w, depth=1: ["уменьшить"])
    st = sleep.run(base, use_wiki=False, online=True, ask_user=True)
    assert st["promoted"] == 1
    edge = [s for s in base["synapses"] if s["source"] == 1][0]
    assert round(edge["confidence"], 4) == round(0.3825 + sign_step, 4)
    assert edge["confidence"] < 1.0


def test_wiki_alone_does_not_reach_threshold():
    """Одного свидетельства Википедии (fact 0.4) порога не хватает."""
    conf = 0.3825 + 0.4
    assert conf < 0.85
    # а знак словаря (sign 0.47) — ровно хватает
    assert 0.3825 + 0.47 >= 0.85


# ── пункт 1 плана: объект из БТС (object_words) в сне ────────────────────


def test_gramota_confirms_object_by_lemma(monkeypatch):
    """Словарь назвал объект («текст») — сравнение по нормальной форме."""
    from tools import gramota_check as gc
    monkeypatch.setattr(gc, "offline", lambda: False)
    monkeypatch.setattr(gc, "object_words",
                        lambda w: ["создавать", "какой-л", "текст"])
    assert gc.confirms_object("создавать", "тексты") is True
    assert gc.confirms_object("создавать", "вес") is False
    # энциклопедия сама себя не подтверждает
    assert gc.confirms_object("создавать", "текст",
                              source_type="encyclopedia") is False


def test_sleep_marks_object_evidence(monkeypatch):
    """OBJECT_OF с объектом из БТС: свидетельство `object`, шаг факта."""
    from engine import sleep, web_check
    from tools import gramota_check as gc
    base = {
        "entities": {"создавать": {"id": 1}, "текст": {"id": 2}},
        "synapses": [],
        "quarantine": [{
            "source": 1, "target": 2, "rel": "OBJECT_OF",
            "confidence": 0.5, "origin": "rwn_sense", "evidence": 1,
            "checks": [],
        }],
    }
    monkeypatch.setattr(web_check, "offline", lambda: False)
    monkeypatch.setattr(web_check, "check_edge", lambda *a, **k: {
        "ok": False, "sign": None, "quote": None, "why": "none"})
    monkeypatch.setattr(gc, "offline", lambda: False)
    monkeypatch.setattr(gc, "object_words",
                        lambda w: ["создавать", "какой-л", "текст"])
    st = sleep.run(base, use_wiki=False, online=True, ask_user=True)
    assert st["object_confirmed"] == 1 and st["promoted"] == 1
    edge = [s for s in base["synapses"] if s["source"] == 1][0]
    assert "object" in edge["checks"]
    assert edge["confidence"] >= 0.85
    assert not sleep.pending_questions(base)


def test_sleep_object_evidence_needs_online(monkeypatch):
    """Без online (или offline) словарь не зовём — object не появляется."""
    from engine import sleep
    monkeypatch.setenv("AMANDA_OFFLINE", "1")
    base = {
        "entities": {"создавать": {"id": 1}, "текст": {"id": 2}},
        "synapses": [],
        "quarantine": [{
            "source": 1, "target": 2, "rel": "OBJECT_OF",
            "confidence": 0.3, "origin": "rwn_sense", "evidence": 1,
            "checks": [],
        }],
    }
    st = sleep.run(base, use_wiki=False, online=False, ask_user=False)
    assert st["object_confirmed"] == 0
    assert base["quarantine"] and "object" not in base["quarantine"][0]["checks"]
