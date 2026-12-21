# -*- coding: utf-8 -*-
"""§28: цепочка источников — один -> другой -> сверка с третьим.

Механика без предметных слов: источники подменяются словарями с
функциями-заглушками. Проверяем:
  * молчание первого → спрашиваем второго;
  * цитата слабая (не знак) → идём дальше за знаком/фактом;
  * противоречие не замалчивается: даже положительный голос не даёт
    подтверждения, пока третий источник не объяснит (а если и он молчит —
    ребро уходит человеку);
  * источник не подтверждает сам себя (`self_source`).
"""
import sys

ROOT = "/home/tohter/LipidQwen/Amanda"
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _src(name, status, kind=None, quote="", why="", **extra):
    def check(task):
        out = {"status": status, "kind": kind, "quote": quote, "why": why}
        out.update(extra)
        return out
    return {"name": name, "check": check}


TASK = {"a": "alpha", "b": "beta", "rel": "INCREASES"}


def test_unknown_first_falls_back_to_second():
    from engine.source_chain import run_chain
    r = run_chain(TASK, [
        _src("local", "unknown", why="no_hit"),
        _src("dict", "yes", "sign", quote="sign=+1", why="sign"),
    ])
    assert r["confirmed"] and r["source"] == "dict"
    assert r["kind"] == "sign"
    assert r["votes"] == {"local": "unknown", "dict": "yes"}
    assert [t["source"] for t in r["tried"]] == ["local", "dict"]


def test_quote_is_weak_and_chain_looks_for_sign():
    from engine.source_chain import run_chain
    r = run_chain(TASK, [
        _src("wiki", "yes", "quote", quote="фраза есть"),
        _src("gramota", "yes", "sign", quote="sign=+1"),
    ])
    assert r["confirmed"] is True
    assert r["kind"] == "sign"
    assert r["source"] == "gramota"
    # цитата Википедии не подтверждает ЗНАК — verified_by пуст
    assert r["verified_by"] is None and r["corroborated"] is False
    assert r["votes"] == {"wiki": "yes", "gramota": "yes"}


def test_quote_only_is_weak_not_confirmed():
    from engine.source_chain import run_chain
    r = run_chain(TASK, [
        _src("wiki", "yes", "quote", quote="фраза есть"),
        _src("kartaslov", "unknown"),
    ])
    assert r["found"] is True
    assert r["confirmed"] is False
    assert r["status"] == "weak"
    assert r["kind"] == "quote"


def test_quote_pair_is_weak_and_not_corroborated():
    from engine.source_chain import run_chain
    r = run_chain(TASK, [
        _src("wiki", "yes", "quote", quote="фраза есть"),
        _src("kartaslov", "yes", "quote", quote="фраза тоже есть"),
    ])
    assert r["status"] == "weak" and r["confirmed"] is False
    assert r["verified_by"] is None and r["corroborated"] is False
    assert r["votes"] == {"wiki": "yes", "kartaslov": "yes"}


def test_conflict_blocks_confirmation_even_with_yes():
    from engine.source_chain import run_chain
    r = run_chain(TASK, [
        _src("gramota", "yes", "sign", quote="sign=+1"),
        _src("web", "conflict", "sign", why="opposite"),
        _src("third", "yes", "sign", quote="sign=+1"),
    ], corroborate=True)
    assert r["conflict"] is True
    assert r["confirmed"] is False
    assert r["status"] == "conflict"
    assert r["conflicts"] == ["web"]
    assert r["verified_by"] == "third"
    assert set(r["votes"]) == {"gramota", "web", "third"}


def test_conflict_then_unknown_never_confirms():
    from engine.source_chain import run_chain
    r = run_chain(TASK, [
        _src("gramota", "conflict", "sign", why="opposite"),
        _src("web", "yes", "sign", quote="sign=+1"),
    ])
    assert r["confirmed"] is False
    assert r["status"] == "conflict"
    assert r["conflicts"] == ["gramota"]


def test_corroborate_asks_next_for_strong_yes():
    from engine.source_chain import run_chain
    calls = []

    def mk(name, status, kind=None):
        def check(task):
            calls.append(name)
            return {"status": status, "kind": kind, "quote": "q"}
        return {"name": name, "check": check}

    r = run_chain(TASK, [mk("a", "yes", "sign"), mk("b", "yes", "fact"),
                         mk("c", "yes", "sign")], corroborate=True)
    assert calls == ["a", "b"]
    assert r["confirmed"] is True
    assert r["verified_by"] == "b"
    assert r["corroborated"] is True


def test_self_source_is_not_asked_and_cannot_confirm():
    from engine.source_chain import run_chain
    called = []

    def bad(task):
        called.append("wiki")
        return {"status": "yes", "kind": "fact", "quote": "сам себя"}

    task = dict(TASK, self_source="wiki")
    r = run_chain(task, [
        {"name": "wiki", "check": bad},
        _src("dict", "yes", "sign", quote="sign=+1"),
    ])
    assert called == []
    assert r["confirmed"] is True and r["source"] == "dict"
    assert r["votes"]["wiki"] == "self_source"


def test_supports_filters_source_by_relation():
    from engine.source_chain import run_chain
    calls = []

    def sign(task):
        calls.append("sign")
        return {"status": "yes", "kind": "sign", "quote": "sign"}

    def other(task):
        calls.append("other")
        return {"status": "yes", "kind": "sign", "quote": "other"}

    r = run_chain(TASK, [
        {"name": "object_only", "supports": ("OBJECT_OF",),
         "check": other},
        {"name": "change", "supports": ("INCREASES", "DECREASES"),
         "check": sign},
    ])
    assert calls == ["sign"]
    assert r["confirmed"] and r["source"] == "change"


def test_probe_edge_wires_ordered_chain(monkeypatch):
    from tools import source_probe
    order = []

    def mk(name, status, kind=None, quote=""):
        def check(task):
            order.append(name)
            return {"status": status, "kind": kind, "quote": quote}
        return {"name": name, "check": check}

    monkeypatch.setattr(source_probe, "build_sources",
                        lambda rel, online=False, use_web=True: [
                            mk("wiki", "unknown"),
                            mk("gramota", "yes", "sign", "sign"),
                            mk("kartaslov", "yes", "quote", "q"),
                        ])
    r = source_probe.probe_edge("a", "b", "INCREASES", online=True)
    assert order == ["wiki", "gramota"]
    assert r["confirmed"] and r["source"] == "gramota"


def test_probe_encyclopedia_does_not_use_wiki_as_self_source():
    """Ребро из Википедии: wiki/web помечены self_source и не подтверждают."""
    from tools import source_probe as sp
    seen = []
    old = sp.source_chain.run_chain

    def spy(task, sources, corroborate=False):
        seen.append(task.get("self_source"))
        return old(task, [
            {"name": "wiki", "check": lambda t: {"status": "yes",
                                                 "kind": "fact"}},
            {"name": "web", "check": lambda t: {"status": "yes",
                                                "kind": "fact"}},
            {"name": "kartaslov", "check": lambda t: {
                "status": "yes", "kind": "quote", "quote": "q"}},
        ], corroborate=corroborate)

    sp.source_chain.run_chain = spy
    try:
        r = sp.probe_edge("a", "b", "MENTIONS", online=True,
                          source_type="encyclopedia")
    finally:
        sp.source_chain.run_chain = old
    assert seen == [["wiki", "web"]]
    assert r["votes"]["wiki"] == "self_source"
    assert r["votes"]["web"] == "self_source"
    assert r["source"] == "kartaslov"
    assert r["confirmed"] is False  # quote слабая
