# -*- coding: utf-8 -*-
"""§27 п.7: разбор прозы — деепричастия, голова именной группы, анафора.

Понималка не склеивает заголовок с предложением, ищет подлежащее в своей
клаузе (в т.ч. после возвратного глагола), берёт голову именной группы,
разрешает местоимения «он/она/оно/они» и «который» по роду/числу, а
деепричастие наследует подлежащее главной клаузы.
"""
import sys

ROOT = "/home/tohter/LipidQwen/Amanda"
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

ENTS = {
    "курение": {"id": 1, "kind": "entity"},
    "зависимость": {"id": 2, "kind": "entity"},
    "дым": {"id": 3, "kind": "entity"},
    "никотин": {"id": 4, "kind": "entity"},
    "кровь": {"id": 5, "kind": "entity"},
    "мозг": {"id": 6, "kind": "entity"},
    "чувство": {"id": 7, "kind": "entity"},
    "облегчение": {"id": 8, "kind": "entity"},
    "организм": {"id": 9, "kind": "entity"},
    "эффект": {"id": 10, "kind": "entity"},
    "привычка": {"id": 11, "kind": "entity"},
    "привыкание": {"id": 12, "kind": "entity"},
    "человек": {"id": 13, "kind": "entity"},
    "уровень": {"id": 14, "kind": "entity"},
    "тяга": {"id": 15, "kind": "entity"},
    "вызывать": {"id": 20, "kind": "action"},
    "содержаться": {"id": 21, "kind": "action"},
    "содержать": {"id": 22, "kind": "action"},
    "попадать": {"id": 23, "kind": "action"},
    "доходить": {"id": 24, "kind": "action"},
    "запоминать": {"id": 25, "kind": "action"},
    "формировать": {"id": 26, "kind": "action"},
    "курить": {"id": 27, "kind": "action"},
    "вдыхать": {"id": 28, "kind": "action"},
    "падать": {"id": 29, "kind": "action"},
    "появляться": {"id": 30, "kind": "action"},
    "бывать": {"id": 31, "kind": "action"},
    "бросить": {"id": 32, "kind": "action"},
}


def _ctx(entities=None):
    from engine.compiler import compile_to_binary
    from engine.graph import Graph
    from engine.meta import BaseContext
    base = {"entities": dict(entities or ENTS), "synapses": [],
            "quarantine": []}
    g = Graph()
    g.load_binary(compile_to_binary(base))
    return BaseContext(graph=g, base=base).ctx()


def _labels(evs, ents=ENTS):
    by_id = {v["id"]: k for k, v in ents.items()}
    return [(by_id.get(e["subject"]), by_id.get(e["action"]),
             by_id.get(e.get("obj") or 0)) for e in evs]


def test_title_line_does_not_become_subject():
    from lang.ru.understand import understand
    c = _ctx()
    evs = understand("Курение и зависимость\nКурение вызывает зависимость.",
                     c)
    assert _labels(evs) == [("курение", "вызывать", "зависимость")]


def test_subject_is_head_of_np_and_may_follow_verb():
    """«в табачном дыме содержится никотин»: подлежащее — никотин."""
    from lang.ru.understand import understand
    c = _ctx()
    evs = understand("В табачном дыме содержится никотин.", c)
    assert _labels(evs) == [("никотин", "содержаться", None)]
    evs2 = understand("Когда человек долго не курит, "
                      "уровень никотина падает, и появляется тяга.", c)
    got = _labels(evs2)
    assert ("человек", "курить", None) in got
    assert ("уровень", "падать", None) in got
    assert ("тяга", "появляться", None) in got
    # «уровень» — голова группы, а не зависимое «никотина»
    assert all(s != "никотин" for s, _, _ in got)


def test_pronoun_anaphora_between_sentences():
    """«Никотин — это алкалоид. Он попадает в кровь»: Он = никотин."""
    from lang.ru.understand import understand
    c = _ctx()
    evs = understand("Никотин — это алкалоид и лёгкий наркотик. "
                     "Он быстро попадает в кровь и доходит до мозга.", c)
    got = _labels(evs)
    assert got == [("никотин", "попадать", None),
                   ("никотин", "доходить", None)]


def test_relative_pronoun_anaphora_skips_parentheses():
    from lang.ru.understand import understand
    c = _ctx()
    evs = understand("Табачный дым содержит никотин "
                     "(алкалоид и лёгкий наркотик), который вызывает "
                     "привыкание.", c)
    got = _labels(evs)
    assert ("дым", "содержать", "никотин") in got
    assert ("никотин", "вызывать", "привыкание") in got


def test_gerund_inherits_main_subject_and_its_object_is_not_subject():
    from lang.ru.understand import understand
    c = _ctx()
    evs = understand("Никотин, попадая в кровь, доходит до мозга.", c)
    got = _labels(evs)
    assert ("никотин", "попадать", None) in got
    assert ("никотин", "доходить", None) in got
    evs2 = understand("Куря, человек вдыхает дым.", c)
    got2 = _labels(evs2)
    assert ("человек", "курить", None) in got2
    assert ("человек", "вдыхать", "дым") in got2
    assert all(s == "человек" for s, _, _ in got2)


def test_coordinated_verbs_share_subject_and_objects_are_heads():
    from lang.ru.understand import understand
    c = _ctx()
    evs = understand("Организм запоминает этот эффект и формирует привычку.",
                     c)
    got = _labels(evs)
    assert got == [("организм", "запоминать", "эффект"),
                   ("организм", "формировать", "привычка")]


def test_infinitive_object_is_not_subject():
    """«Бросить курение бывает трудно»: курение — объект, не подлежащее."""
    from lang.ru.understand import understand
    c = _ctx()
    evs = understand("Поэтому бросить курение бывает трудно.", c)
    got = _labels(evs)
    assert all(s != "курение" for s, _, _ in got)
