# -*- coding: utf-8 -*-
"""Добыча связей: совместная встреча понятий в предложениях Википедии.

`tools/mine_wiki.py::cooccur` — единственное место, где понятия получают
ребро RELATED «просто потому, что источник сказал их рядом». Тесты держат
два свойства, оба обязательны:

  • ПОРОГ. Одно случайное упоминание — не связь (min_count=2);
  • СВИДЕТЕЛЬ. У каждой пары есть цитата-предложение, иначе связь не
    проверяема фактом.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools.mine_wiki import cooccur  # noqa: E402

QUOTES = [
    "На красный сигнал светофора остановился транспорт с военным персоналом.",
    "При использовании сигнальных огней различают светофоры с цветными "
    "сигналами — зелёным, жёлтым, красным.",
    "Светофор разрешает или запрещает движение транспорта и пешеходов.",
    "Автомобиль подъехал к перекрёстку и остановился.",
]


def test_pair_with_two_sentences_is_linked():
    pairs = cooccur(["красный", "светофор"], QUOTES)
    assert [(p["a"], p["b"]) for p in pairs] == [("красный", "светофор")]
    assert pairs[0]["count"] == 2


def test_single_mention_is_not_a_link():
    """«автомобиль» и «перекрёсток» встретились один раз — связи нет."""
    pairs = cooccur(["автомобиль", "перекрёсток"], QUOTES)
    assert pairs == []


def test_every_link_has_a_quote():
    pairs = cooccur(["красный", "светофор", "движение", "транспорт"], QUOTES)
    assert pairs
    for p in pairs:
        assert p.get("quote"), "связь без цитаты не проверяема"
        assert p["count"] >= 2


def test_order_does_not_matter():
    """Пара (a, b) — то же, что (b, a): ключ канонический."""
    a = cooccur(["красный", "светофор"], QUOTES)
    b = cooccur(["светофор", "красный"], QUOTES)
    assert a == b


def test_lemma_forms_are_matched():
    """«светофора» и «светофоры» — одно понятие «светофор»."""
    pairs = cooccur(["светофор", "красный"], QUOTES)
    assert pairs and pairs[0]["count"] >= 2


def test_no_quotes_no_links():
    assert cooccur(["красный", "светофор"], []) == []


def test_unknown_concepts_do_not_appear():
    pairs = cooccur(["кошка", "светофор"], QUOTES)
    assert all(p["a"] != "кошка" and p["b"] != "кошка" for p in pairs)
