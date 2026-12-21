# -*- coding: utf-8 -*-
"""§27 п.6: кэш по словам, батч Грамоты для карантина, wd_entity/oa_mention."""
import sys

ROOT = "/home/tohter/LipidQwen/Amanda"
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def test_gramota_word_cache_and_prefetch(monkeypatch):
    from tools import gramota_check as gc
    gc.reset_cache()
    monkeypatch.setattr(gc, "offline", lambda: False)
    monkeypatch.setattr(gc, "time", __import__("time"))
    monkeypatch.setattr("time.sleep", lambda *_a: None)
    calls = []

    def fake_fetch(word, mode="slovari"):
        calls.append((word, mode))
        if word == "снижать":
            return "СНИЖАТЬ см. снизить"
        return "Ант. повысить, увеличить."

    monkeypatch.setattr(gc, "_fetch", fake_fetch)
    try:
        assert gc.prefetch(["снизить", "снижать", "снизить"],
                           kind="antonyms") == 2
        first = list(calls)
        assert len(first) == 2
        # повторное чтение — из кэша, без сети
        gc.sign_from_antonyms("снизить")
        gc.check_edge("снизить", "вес", "DECREASES")
        assert calls == first
    finally:
        gc.reset_cache()


def test_sleep_batches_gramota_by_unique_source_word(monkeypatch):
    """Пять рёбер одного глагола — один запрос к Грамоте, не пять."""
    from engine import sleep, web_check
    from tools import gramota_check as gc
    gc.reset_cache()
    base = {
        "entities": {"снижать": {"id": 1}, "а": {"id": 2}, "б": {"id": 3},
                     "в": {"id": 4}},
        "synapses": [],
        "quarantine": [
            {"source": 1, "target": t, "rel": "DECREASES",
             "confidence": 0.3825, "origin": "rwn_sense", "evidence": 1,
             "checks": []}
            for t in (2, 3, 4)],
    }
    monkeypatch.setattr(web_check, "offline", lambda: False)
    monkeypatch.setattr(gc, "offline", lambda: False)
    monkeypatch.setattr("time.sleep", lambda *_a: None)
    monkeypatch.setattr(web_check, "check_edge",
                        lambda *a, **k: {"ok": False, "sign": None,
                                         "quote": None, "why": "none"})
    calls = []

    def fake_fetch(word, mode="slovari"):
        calls.append(word)
        return "Ант. повысить, увеличить."

    monkeypatch.setattr(gc, "_fetch", fake_fetch)
    try:
        st = sleep.run(base, use_wiki=False, online=True, ask_user=False)
        assert calls == ["снижать"]
        assert st["gramota_prefetched"] == 1
        assert st["web_confirmed"] == 3
        assert st["promoted"] == 3
    finally:
        gc.reset_cache()


def test_web_check_wd_entity_and_oa_mention(monkeypatch):
    from engine import web_check
    web_check.reset_cache()
    monkeypatch.setattr(web_check, "offline", lambda: False)
    monkeypatch.setattr("time.sleep", lambda *_a: None)
    http_calls = []

    def fake_http(url, timeout=25):
        http_calls.append(url)
        if "wikidata" in url:
            return {"search": [{"id": "Q42"}]}
        return {"meta": {"count": 7}}

    monkeypatch.setattr(web_check, "_http_get", fake_http)
    try:
        assert web_check.wikidata_entity("доверие") == "Q42"
        assert web_check.wikidata_entity("доверие") == "Q42"
        assert len(http_calls) == 1          # кэш по слову
        assert web_check.wd_entity("доверие", "обман") is True
        # энциклопедия сама себя не подтверждает
        assert web_check.wd_entity("доверие", "обман",
                                   source_type="encyclopedia") is False
        assert web_check.oa_mention("доверие", "обман") is True
        assert web_check.oa_mention("доверие", "обман") is True
        # фраза OpenAlex спрошена один раз (кэш)
        assert sum("abstract.search" in u for u in http_calls) == 1
    finally:
        web_check.reset_cache()


def test_sleep_connects_wd_entity_and_oa_mention_evidence(monkeypatch):
    from engine import sleep, web_check
    base = {
        "entities": {"писать": {"id": 1}, "текст": {"id": 2}},
        "synapses": [],
        "quarantine": [{
            "source": 1, "target": 2, "rel": "INCREASES",
            "confidence": 0.5, "origin": "rwn_sense", "evidence": 1,
            "checks": [], "source_type": "textbook",
        }],
    }
    monkeypatch.setattr(web_check, "offline", lambda: False)
    monkeypatch.setattr(web_check, "check_edge",
                        lambda *a, **k: {"ok": False, "sign": None,
                                         "quote": None, "why": "none"})
    monkeypatch.setattr(web_check, "wd_entity", lambda *a, **k: True)
    monkeypatch.setattr(web_check, "oa_mention", lambda *a, **k: False)
    st = sleep.run(base, use_wiki=False, online=True, ask_user=True)
    assert st["wd_entity_confirmed"] == 1
    edge = [s for s in base["synapses"] if s["source"] == 1][0]
    assert "wd_entity" in edge["checks"]
    assert edge["confidence"] >= 0.85

    base2 = {
        "entities": {"писать": {"id": 1}, "текст": {"id": 2}},
        "synapses": [],
        "quarantine": [{
            "source": 1, "target": 2, "rel": "INCREASES",
            "confidence": 0.5, "origin": "rwn_sense", "evidence": 1,
            "checks": [], "source_type": "textbook",
        }],
    }
    monkeypatch.setattr(web_check, "wd_entity", lambda *a, **k: False)
    monkeypatch.setattr(web_check, "oa_mention", lambda *a, **k: True)
    st2 = sleep.run(base2, use_wiki=False, online=True, ask_user=True)
    assert st2["oa_mention_confirmed"] == 1
    edge2 = [s for s in base2["synapses"] if s["source"] == 1][0]
    assert "oa_mention" in edge2["checks"]
