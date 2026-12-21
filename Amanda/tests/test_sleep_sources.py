# -*- coding: utf-8 -*-
"""§28: сон и внешние источники — третий свидетель и противоречие.

  * kartaslov.ru даёт только цитату/ассоциацию (kind=quote): доверие НЕ
    поднимает, но фиксируется в checks и цитате;
  * цитата из Википедии перепроверяется kartaslov как третий источник;
  * явное противоречие (знак наоборот) блокирует перенос в граф, даже
    если другой источник говорит «да»; ребро уходит человеку;
  * ребро из Википедии не подтверждает сама Википедия (self_source).
"""
import sys

ROOT = "/home/tohter/LipidQwen/Amanda"
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _base(rel="INCREASES", source_type="textbook", conf=0.5):
    return {
        "entities": {"слово": {"id": 1}, "дело": {"id": 2}},
        "synapses": [],
        "quarantine": [{
            "source": 1, "target": 2, "rel": rel,
            "confidence": conf, "origin": "rwn_sense", "evidence": 1,
            "checks": [], "source_type": source_type,
        }],
    }


def _quiet_web(monkeypatch, check=None, wd=False, oa=False):
    from engine import web_check
    monkeypatch.setattr(web_check, "check_edge",
                        check or (lambda *a, **k: {
                            "ok": False, "sign": None, "quote": None,
                            "why": "none"}))
    monkeypatch.setattr(web_check, "wd_entity", lambda *a, **k: wd)
    monkeypatch.setattr(web_check, "oa_mention", lambda *a, **k: oa)


def test_kartaslov_quote_recorded_but_does_not_raise_trust(monkeypatch):
    from engine import sleep
    from tools import kartaslov_check as kc
    base = _base(conf=0.5)
    _quiet_web(monkeypatch)
    monkeypatch.setattr(kc, "check_edge", lambda *a, **k: {
        "ok": True, "kind": "quote", "quote": "слово и дело рядом",
        "hits": 2, "how": "example", "why": "example", "sign": None})
    st = sleep.run(base, use_wiki=False, online=True, ask_user=True)
    assert st["kartaslov_found"] == 1
    assert st["promoted"] == 0
    assert st["confirmed"] == 0
    item = base["quarantine"][0]
    assert "kartaslov" in item["checks"]
    assert item["confidence"] == 0.5
    assert "рядом" in item.get("kartaslov_quote", "")
    # цитата не доказывает знак — спрашиваем человека
    assert sleep.pending_questions(base)


def test_kartaslov_verifies_wikipedia_quote_still_weak(monkeypatch):
    from engine import sleep
    from tools import kartaslov_check as kc
    base = _base(conf=0.5)
    _quiet_web(monkeypatch, check=lambda *a, **k: {
        "ok": False, "sign": None, "quote": "фраза из вики",
        "why": "quote"})
    monkeypatch.setattr(kc, "check_edge", lambda *a, **k: {
        "ok": True, "kind": "quote", "quote": "фраза из корпуса",
        "hits": 1, "how": "example", "why": "example", "sign": None})
    st = sleep.run(base, use_wiki=False, online=True, ask_user=True)
    assert st["kartaslov_found"] == 1 and st["promoted"] == 0
    item = base["quarantine"][0]
    assert "web_phrase" in item["checks"]
    assert "kartaslov" in item["checks"]
    assert item["confidence"] == 0.5
    assert item.get("web_quote") == "фраза из вики"
    assert item.get("kartaslov_quote") == "фраза из корпуса"


def test_gramota_conflict_blocks_even_fact_confirmation(monkeypatch):
    from engine import sleep
    from tools import gramota_check as gc
    from tools import kartaslov_check as kc
    base = _base(rel="DECREASES", conf=0.3825)
    _quiet_web(monkeypatch, wd=True)
    monkeypatch.setattr(gc, "check_edge", lambda *a, **k: {
        "ok": False, "sign": 1, "why": "conflict"})
    monkeypatch.setattr(kc, "check_edge", lambda *a, **k: {
        "ok": False, "kind": None, "quote": "", "why": "none"})
    st = sleep.run(base, use_wiki=False, online=True, ask_user=True)
    assert st["source_conflicts"] == 1
    assert st["promoted"] == 0
    item = base["quarantine"][0]
    assert "conflict" in item["checks"]
    assert item["confidence"] == 0.3825
    assert sleep.pending_questions(base), "противоречие отдаём человеку"


def test_web_conflict_blocks_promotion(monkeypatch):
    from engine import sleep
    from tools import kartaslov_check as kc
    base = _base(rel="INCREASES", conf=0.5)
    _quiet_web(monkeypatch, check=lambda *a, **k: {
        "ok": False, "sign": -1, "quote": None, "why": "conflict"},
        wd=True)
    monkeypatch.setattr(kc, "check_edge", lambda *a, **k: {
        "ok": False, "kind": None, "quote": "", "why": "none"})
    st = sleep.run(base, use_wiki=False, online=True, ask_user=True)
    assert st["source_conflicts"] == 1
    assert st["promoted"] == 0
    assert "conflict" in base["quarantine"][0]["checks"]


def test_encyclopedia_edge_is_not_confirmed_by_wiki(monkeypatch):
    from engine import sleep
    base = _base(rel="INCREASES", source_type="encyclopedia", conf=0.5)
    monkeypatch.setattr(sleep, "_wiki_confirms", lambda *a, **k: True)
    st = sleep.run(base, use_wiki=True, online=False, ask_user=False)
    assert st["confirmed"] == 0
    assert st["promoted"] == 0
    assert "wiki" not in base["quarantine"][0]["checks"]
