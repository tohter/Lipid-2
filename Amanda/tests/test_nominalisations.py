# -*- coding: utf-8 -*-
"""§27 п.5: покрытие номинализаций и стороны знака.

Таблица — язык словообразования: писать→написание, вызывать→вызывание,
продлить/удлинить/продлять→продление/удлинение. Все глаголы изменения из
data/lang_tables.json имеют номинализацию, а стороны знака замкнуты.
"""
import sys

ROOT = "/home/tohter/LipidQwen/Amanda"
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def test_plan_examples_are_nominalised():
    from lang.ru import nominalisations as nom
    assert nom.nominal("писать") == "написание"
    assert nom.nominal("вызывать") == "вызывание"
    assert nom.nominal("продлить") == "продление"
    assert nom.nominal("удлинить") == "удлинение"
    assert nom.nominal("продлять") == "продление"
    assert nom.nominal("неизвестное") is None


def test_every_change_verb_has_nominalisation():
    from lang.ru import frames, nominalisations as nom
    missing = [v for v in frames.CHANGE_VERBS if not nom.nominal(v)]
    assert not missing, missing
    # «продлять» — тоже глагол изменения, без статьи gramota
    assert frames.change_sign("продлять") == 1


def test_sign_sides_are_closed_pairs():
    from lang.ru import nominalisations as nom
    for n in nom.POS_SIDE:
        opp = nom.opposite(n)
        assert opp in nom.NEG_SIDE, (n, opp)
    for n in nom.NEG_SIDE:
        opp = nom.opposite(n)
        assert opp in nom.POS_SIDE, (n, opp)


def test_sign_by_nominalisation_works_for_udlinit(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda *_a: None)
    from engine import web_check
    monkeypatch.setattr(web_check, "offline", lambda: False)
    calls = []

    def fake(phrase):
        calls.append(phrase)
        return {"удлинение срок": 20, "укорочение срок": 2}.get(phrase, 0)

    monkeypatch.setattr(web_check, "abstract_count", fake)
    # номинализация «удлинить» → удлинение; противоположное — укорочение
    assert web_check.sign_by_nominalisation("удлинить", "срок") == 1
    assert "удлинение срок" in calls and "укорочение срок" in calls
