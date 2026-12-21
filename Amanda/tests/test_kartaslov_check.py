# -*- coding: utf-8 -*-
"""§28: клиент kartaslov.ru — только цитаты/ассоциации, НЕ знак.

Сеть выключена (conftest: AMANDA_OFFLINE=1). Разбор HTML проверяем на
небольших фикстурах, доступ — подменой `_page`; сеть не трогаем.
"""
import sys

import pytest

ROOT = "/home/tohter/LipidQwen/Amanda"
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

WORD_HTML = """
<div class="v2-dict-entry">
  <ul><li class="v2-dict-entry-text">
    <p><b>ДОВЕРИЕ</b> — убеждённость, что риск обмана мал.</p>
  </li></ul>
  <p class="v2-dict-source">Источник: Тестовый словарь</p>
</div>
<div class="v3-cross-block">
  <h3>Ассоциации к слову &laquo;доверие&raquo;</h3>
  <div class="v3-cross-block-list-item">
    <a href='/x' class='map-item' title='Значение слова ОТКРЫТОСТЬ'>открытость</a>
  </div>
  <div class="v3-cross-block-list-item">
    <a href='/y' class='map-item' title='Значение слова ЧЕСТНОСТЬ'>честность</a>
  </div>
</div>
<div class="v3-cross-block">
  <h3>Синонимы к слову &laquo;доверие&raquo;</h3>
  <div class="v3-cross-block-list-item">
    <a href='/z' class="map-item" title='Значение слова ВЕРА'>вера</a>
  </div>
</div>
"""

SENT_HTML = """
<div class="v2-sentence-box">
  Доверие снижает риск в отношениях.
  <div class="v2-sentence-source">Иван Петров, Книга</div>
</div>
<div class="v2-sentence-box">
  Честность укрепляет доверие.<div class="v2-sentence-source">А. Автор</div>
</div>
"""

RISK_SENT_HTML = """
<div class="v2-sentence-box">
  Риск усиливает тревогу.<div class="v2-sentence-source">Б. Автор</div>
</div>
"""


def test_parse_word_page_definitions_associations_synonyms():
    from tools import kartaslov_check as kc
    info = kc.parse_word_page(WORD_HTML)
    assert len(info["definitions"]) == 1
    d = info["definitions"][0]
    assert "убеждённость" in d["text"]
    assert "Тестовый словарь" in d["source"]
    assert info["associations"] == ["открытость", "честность"]
    assert info["synonyms"] == ["вера"]


def test_parse_sentences_page_text_and_source():
    from tools import kartaslov_check as kc
    rows = kc.parse_sentences_page(SENT_HTML)
    assert len(rows) == 2
    assert "риск" in rows[0]["text"]
    assert rows[0]["source"] == "Иван Петров, Книга"
    assert "Честность" in rows[1]["text"]
    assert rows[1]["source"] == "А. Автор"


def test_offline_pair_evidence_never_fetches(monkeypatch):
    from tools import kartaslov_check as kc
    monkeypatch.setenv("AMANDA_OFFLINE", "1")
    monkeypatch.setattr(kc, "_fetch", lambda url: (_ for _ in ()).throw(
        AssertionError("сеть в офлайне")))
    kc.reset_cache()
    try:
        out = kc.pair_evidence("доверие", "риск")
        assert out["ok"] is False and out["why"] == "offline"
        assert out["kind"] is None and out["sign"] is None
    finally:
        kc.reset_cache()


def _fake_pages(monkeypatch):
    from tools import kartaslov_check as kc
    pages = {
        ("доверие", "word"): WORD_HTML,
        ("доверие", "sent"): """<div class="v2-sentence-box">
            Доверие снижает риск.<div class="v2-sentence-source">Книга</div>
            </div>""",
        ("риск", "word"): """<div class="v2-dict-entry"><ul>
            <li class="v2-dict-entry-text">Риск — возможность потери.
            </li></ul></div>""",
        ("риск", "sent"): RISK_SENT_HTML,
        ("тревога", "word"): """<div class="v3-cross-block">
            <h3>Ассоциации к слову &laquo;тревога&raquo;</h3>
            <div><a class='map-item' href='/t'>доверие</a></div></div>""",
        ("тревога", "sent"): "",
        ("погода", "word"): """<div class="v2-dict-entry"><ul>
            <li class="v2-dict-entry-text">Погода — состояние атмосферы.
            </li></ul></div>""",
        ("погода", "sent"): "",
    }
    monkeypatch.setattr(kc, "offline", lambda: False)
    monkeypatch.setattr(kc, "_page", lambda word, kind="word": pages.get(
        (" ".join(word.lower().split()), kind), ""))
    kc.reset_cache()


def test_pair_evidence_definition_example_association(monkeypatch):
    from tools import kartaslov_check as kc
    _fake_pages(monkeypatch)
    try:
        # толкование «доверия» называет риск
        d = kc.pair_evidence("доверие", "риск")
        assert d["ok"] and d["how"] == "definition"
        assert d["kind"] == "quote" and d["sign"] is None
        assert "риск" in d["quote"]
        # пример про риск содержит «тревогу» (лемма)
        e = kc.pair_evidence("риск", "тревога")
        assert e["ok"] and e["how"] == "example"
        assert "тревогу" in e["quote"]
        # ассоциация «тревоги» — доверие (обратная сторона пары)
        a = kc.pair_evidence("тревога", "доверие")
        assert a["ok"] and a["how"] == "association"
        # нет свидетельства — честное «нет»
        n = kc.pair_evidence("доверие", "погода")
        assert n["ok"] is False and n["why"] == "no_match"
        # даже для глагола изменения знак НЕ выдумывается
        ch = kc.check_edge("доверие", "риск", "INCREASES")
        assert ch["kind"] == "quote" and ch["sign"] is None
    finally:
        kc.reset_cache()


def test_word_pages_are_cached_and_not_fetched_twice(monkeypatch):
    from tools import kartaslov_check as kc
    kc.reset_cache()
    calls = []

    def fake_fetch(url):
        calls.append(url)
        if "значение-слова" in url:
            return WORD_HTML
        return SENT_HTML

    monkeypatch.setattr(kc, "offline", lambda: False)
    monkeypatch.setattr(kc, "DELAY", 0.0)
    monkeypatch.setattr(kc, "_fetch", fake_fetch)
    try:
        a = kc.pair_evidence("доверие", "риск")
        b = kc.pair_evidence("доверие", "риск")
        assert a["ok"] and b["ok"]
        # по одному запросу на каждую страницу: 2 слова + 2 предложения
        import urllib.parse
        dec = [urllib.parse.unquote(u) for u in calls]
        assert len(calls) == 4
        assert sum("значение-слова" in u for u in dec) == 2
        assert sum("предложения-со-словом" in u for u in dec) == 2
        # все URL с кириллицей закодированы (иначе urllib падает)
        assert all(all(ord(ch) < 128 for ch in u) for u in calls)
    finally:
        kc.reset_cache()


def test_kartaslov_votes_for_teacher_sources(monkeypatch):
    from teachers import train_sources as ts
    from tools import kartaslov_check as kc
    monkeypatch.setattr(kc, "pair_evidence", lambda a, b: {
        "ok": True, "kind": "quote", "quote": "цитата",
        "hits": 2, "how": "example", "sources": ["example"]})
    votes = ts.kartaslov_votes("доверие", "риск")
    assert votes and votes[0]["source"] == "kartaslov"
    assert votes[0]["rel"] == "MENTIONS"
    assert votes[0]["quote"] == "цитата"
    assert votes[0]["kind"] == "quote"


def test_train_sources_offline_does_not_call_kartaslov(monkeypatch):
    from teachers import train_sources as ts
    from tools import kartaslov_check as kc
    kc.reset_cache()
    called = []
    monkeypatch.setattr(kc, "offline", lambda: True)
    monkeypatch.setattr(kc, "_fetch", lambda url: called.append(url) or "")
    try:
        out = ts.relation("доверие", "риск", online=True)
        assert all(v["source"] != "kartaslov" for v in out["votes"])
        assert called == []
    finally:
        kc.reset_cache()
