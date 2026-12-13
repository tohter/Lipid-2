# -*- coding: utf-8 -*-
"""Тесты сборки корпуса из дампа (Задание 4, фаза 3).

Дамп не читаем: проверяем чистку разметки, деление на абзацы, дедупликацию
и выбор названий по доменам — на синтетическом вики-тексте.
"""
import json
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import wiki_corpus as wc  # noqa: E402

pytestmark = pytest.mark.integration


WIKITEXT = """
{{Карточка|имя=Тест|изображение=File:Test.png}}
'''Сила тока''' — физическая величина, равная отношению заряда ко времени.

== Раздел ==
Второй абзац с [[ссылка|текстом]] и сноской<ref>источник</ref>.
Третья строка того же абзаца.

* список один
* список два

<gallery>
Файл:One.jpg|Подпись
</gallery>

Финальный абзац про напряжённость электрического поля в вакууме и в веществе,
который содержит достаточно слов для корпуса и не является служебным.
"""


def test_paragraphs_drop_markup():
    paras = list(wc.paragraphs(WIKITEXT))
    joined = "\n".join(paras)
    assert "{{" not in joined and "}}" not in joined
    assert "[[" not in joined and "]]" not in joined
    assert "<ref>" not in joined and "<gallery>" not in joined
    assert "Файл:" not in joined
    assert "список" not in joined  # списки выкинуты
    # текст статьи остался
    assert any("физическая величина" in p for p in paras)
    assert any("напряжённость" in p for p in paras)


def test_paragraphs_strip_accents_and_space_punct():
    text = "У́гол по́ля изображе́ния — угол , образованный ."
    paras = list(wc.paragraphs(text))
    assert paras, "абзац не должен исчезнуть"
    para = paras[0]
    assert "\u0301" not in para
    assert " ," not in para and " ." not in para


def test_paragraphs_drop_empty_parens():
    paras = list(wc.paragraphs("Фасция ( ) — оболочка, покрывающая органы."))
    assert paras
    assert "()" not in paras[0] and "( )" not in paras[0]


def test_norm_hash_stable():
    a = wc.norm_hash("Сила тока — величина.")
    b = wc.norm_hash("сила тока - величина")
    assert a == b


def test_sentence_set_order_independent():
    a = wc.sentence_set("Первое. Второе.")
    b = wc.sentence_set("второе. первое.")
    assert a == b


def test_dedup_in_build(tmp_path):
    # два одинаковых абзаца в разных статьях -> второй отброшен
    body = ("Первый абзац с достаточно длинным текстом про электрическое поле "
            "и его свойства в вакууме и в веществе для проверки дедупа. " * 2)
    article_a = f"'''Статья A''' — тест.\n\n{body}\n"
    article_b = f"'''Статья B''' — тест.\n\n{body}\n"

    def fake_read(dump_path, offsets, batch=0):
        yield "Статья A", article_a
        yield "Статья B", article_b

    def fake_pick(settings, index_path=None):
        return [{"title": "Статья A", "domain": "физика"},
                {"title": "Статья B", "domain": "физика"}]

    def fake_offsets(titles, index_path=None):
        return {"Статья A": 1, "Статья B": 2}

    original = (wc.read_articles, wc.pick_titles, wc.offsets_for)
    wc.read_articles, wc.pick_titles, wc.offsets_for = (
        fake_read, fake_pick, fake_offsets)
    try:
        out = str(tmp_path / "corpus.jsonl")
        settings = {"min_article_chars": 10, "max_article_chars": 100000,
                    "seed": 1, "articles_per_domain": 40, "domains": []}
        stats = wc.build(out_path=out, settings=settings, quiet=True)
    finally:
        wc.read_articles, wc.pick_titles, wc.offsets_for = original

    assert stats["docs"] == 1, "повтор абзаца должен быть отброшен"
    assert stats["dup_paragraph"] >= 1
    with open(out, encoding="utf-8") as fh:
        records = [json.loads(line) for line in fh]
    assert len(records) == 1
    record = records[0]
    assert record["source_type"] == "encyclopedia"
    assert record["domain"] == "физика"
    assert set(record) >= {"doc", "doc_hash", "source_type", "title",
                           "domain", "categories", "text"}


def test_domains_config_is_data():
    settings = wc.load_domains()
    assert settings["domains"], "в конфиге должны быть домены"
    assert settings["articles_per_domain"] >= 1
    for domain in settings["domains"]:
        assert domain["name"] and domain["categories"]
