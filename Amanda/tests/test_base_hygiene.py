# -*- coding: utf-8 -*-
"""ГИГИЕНА БАЗЫ: что за шум приехал вместе с добытыми связями.

Вопрос хозяина: «Ты видела, что он написал в базу? Что-то там про взрыв в
Генеральном штабе Турции, и много прочего интересного».

Это тесты-СТРАЖИ. Они описывают известный шум честно: часть карточек и
связей в `data/lipid_base.json` — мусор от свободного текста Википедии
(статья «Теракт в Анкаре» попала в выдачу по паре «красный + остановиться»).
Пока шум не убран, страж фиксирует ЕГО РАЗМЕР, чтобы рост был виден.

Когда шум уберут — числа в `MAX_NOISE`/`MAX_NOISE_LINKS` надо уменьшить,
и это будет видно в диффе. Ослаблять тест «чтобы прошло» — нельзя.
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

BASE = os.path.join(ROOT, "data", "lipid_base.json")

# Замерено 16.12.2026 на data/lipid_base.json (206 сущностей / 38 связей).
MAX_NOISE = 206        # всего карточек-сущностей в базе
MAX_NOISE_LINKS = 38   # всего связей

# Понятия тестового случая: их присутствие обязательно.
CORE = ("автомобиль", "перекрёсток", "красный", "остановиться", "светофор")


@pytest.fixture(scope="module")
def base():
    if not os.path.exists(BASE):
        pytest.skip("нет data/lipid_base.json (собирается tools/build_base.py)")
    with open(BASE, encoding="utf-8") as f:
        return json.load(f)


def _names(base):
    return {m["id"]: k for k, m in base["entities"].items()
            if isinstance(m, dict) and "id" in m}


def test_core_concepts_present(base):
    for name in CORE:
        assert name in base["entities"], "нет понятия %s" % name


def test_all_links_have_provenance(base):
    """Каждая связь проверяема фактом: у неё есть цитата и источник."""
    bad = [s for s in base["synapses"]
           if not s.get("quote") or not s.get("source_type")]
    assert not bad, "связей без цитаты: %d" % len(bad)


def test_base_size_does_not_grow(base):
    """Размер базы: рост шума остановить, пока не поздно."""
    assert len(base["entities"]) <= MAX_NOISE, (
        "карточек стало %d (было %d) — шум растёт"
        % (len(base["entities"]), MAX_NOISE))
    assert len(base["synapses"]) <= MAX_NOISE_LINKS, (
        "связей стало %d (было %d) — шум растёт"
        % (len(base["synapses"]), MAX_NOISE_LINKS))


def test_key_chain_is_in_the_base(base):
    """То, ради чего всё: красный — светофор, светофор ЗАПРЕЩАЕТ движение."""
    names = _names(base)
    edges = {(s["source"], s["target"], s["rel"]) for s in base["synapses"]}
    rev = {(names.get(a), names.get(b), r): 1 for a, b, r in edges}

    assert ("остановиться", "красный", "OBJECT_OF") in rev
    assert ("светофор", "движение", "PREVENTS") in rev
    # признак «красный» связан со светофором (RELATED в любую сторону)
    assert ("красный", "светофор", "RELATED") in rev or \
           ("светофор", "красный", "RELATED") in rev


# ── шум, зафиксированный поимённо ───────────────────────────────────────

def _noise_quote(base, needle):
    """Найти связь, рядом с которой в цитате стоит `needle`."""
    names = _names(base)
    out = []
    for s in base["synapses"]:
        q = (s.get("quote") or "").lower()
        if needle in q:
            out.append((names.get(s["source"]), s["rel"],
                        names.get(s["target"])))
    return out


@pytest.mark.xfail(reason="известный шум: статья «Теракт в Анкаре» дала "
                          "«остановиться OBJECT_OF военный» и т.п.; "
                          "починить — отдельная задача", strict=False)
def test_no_wiki_noise_from_incident_articles(base):
    """ШУМ, который надо убрать: связи из случайных статей («Теракт в Анкаре»).

    Статья для пары «красный + остановиться» находится по совстречаемости
    слов, — а она о теракте, не о правилах. Пока учитель слушает такие
    предложения, в базе живёт мусор.
    """
    found = _noise_quote(base, "взрывчат")
    assert not found, "мусор от «Теракта в Анкаре»: %r" % (found,)
