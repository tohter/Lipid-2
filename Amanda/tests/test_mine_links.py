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

import pytest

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


# ── ФИЛЬТР 1: эпизод не становится знанием ──────────────────────────────

@pytest.fixture(scope="module")
def teacher():
    from teachers.train_text import TextTeacher
    return TextTeacher.__new__(TextTeacher)


def test_incident_sentence_is_not_trained(teacher):
    """Предложение-случай («Теракт в Анкаре») в обучение не идёт.

    Из него раньше родились `остановиться OBJECT_OF военный` и
    `сигнал REL_CAN_DO остановиться`.
    """
    from tools.build_base import _sentence_ok

    bad = ("В момент, когда на красный сигнал светофора остановился транспорт "
           "с военным персоналом Генерального штаба Турции, был совершен "
           "подрыв начинённого взрывчаткой автомобиля.")
    assert _sentence_ok(bad, teacher) is False


def test_definition_sentence_is_trained(teacher):
    from tools.build_base import _sentence_ok

    good = ("Светофор разрешает или запрещает движение транспорта и "
            "пешеходов в определённом направлении на небольшое время.")
    assert _sentence_ok(good, teacher) is True


def test_empty_sentence_is_not_trained(teacher):
    from tools.build_base import _sentence_ok
    assert _sentence_ok("", teacher) is False
    assert _sentence_ok("   ", teacher) is False


# ── ФИЛЬТР 3: статья-случай не источник правила ────────────────────────

def test_incident_articles_are_rejected():
    """«Теракт в Анкаре» — рассказ об одном событии, а не о правиле.

    Такую статью не отличить по совстречаемости слов, зато категории
    Вики говорят прямо: «Террористические акты 2016 года».
    """
    from tools.build_base import _article_is_incident

    assert _article_is_incident("Теракт в Анкаре (февраль 2016)") is True
    assert _article_is_incident("Убийство Тупака Шакура") is True


def test_topic_articles_are_kept():
    """А статьи о правилах и понятиях — источник знания."""
    from tools.build_base import _article_is_incident

    assert _article_is_incident("Светофор") is False
    assert _article_is_incident("Правый поворот на красный свет") is False


def test_incident_list_lives_in_data_not_code():
    """Список категорий-случаев — в data/wiki_config.json, а не в коде."""
    import json
    from tools.build_base import _ROOT

    with open(os.path.join(_ROOT, "data", "wiki_config.json"),
              encoding="utf-8") as f:
        cfg = json.load(f)
    assert cfg.get("incident_by_category"), "списка категорий-случаев нет"


# ── полисемия: у многозначного слова соседи — сборная солянка ────────────

def test_polysemous_word_gives_no_related():
    """«сторона» (5 СВОИХ значений: мнение, ориентирование, направление…)
    -> связи из РАЗНЫХ значений (ориентирование, мнение). Не пишем:
    такую связь не отличить от верной.

    Считаются СВОИ синсеты (см. _own_synset_ids): чужие значения
    («остановка» — кровотечения) уже отсечены, поэтому «остановка»
    (2 своих) связи пишет.
    """
    from tools import mine_links as ml

    assert ml._too_polysemous("сторона") is True
    assert ml._too_polysemous("светофор") is False
    # после отбора «своих» синсетов «остановка» уже не полисемна
    assert ml._too_polysemous("остановка") is False


def test_own_synsets_cut_foreign_senses():
    """Чужие значения отсекаются ДО связей: у «остановки» нет ни
    «кровотечения», ни «массажа сердца» (это другие значения)."""
    from tools import mine_links as ml

    f = ml.rwn_facts("остановка")
    related = " ".join(f["related"]).lower()
    assert "кровотечение" not in related
    assert "сердце" not in related
    assert "массаж" not in related
    assert f["own_synsets"], "свои синсеты должны быть отмечены"


def test_polysemous_mining_is_dry_run_clean():
    """Прогон добычи вхолостую: у слишком полисемного слова нет ни
    related, ни domain."""
    from tools import mine_links as ml

    res = ml.mine(["сторона"], writer=None, dry=True, depth=1)
    st = res["stats"]
    assert st.get("related_skipped", 0) >= 1
    assert st.get("domains_skipped", 0) >= 1
    assert st["domains"] == 0
