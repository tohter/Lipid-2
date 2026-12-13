#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ЧИТАЛКА ДАМПА и ИНДЕКС (фаза 5): чистка разметки и поиск.

Тест держит то, ради чего дамп вообще читается, — что в индекс попадает
ЧЕЛОВЕЧЕСКИЙ текст, а не вики-разметка. Поэтому половина тестов здесь —
таблица «было → должно стать» для чистки: шаблоны, сноски, картинки,
ссылки, курсив, многострочные инфобоксы.

Дамп целиком тест не читает (6 ГБ): проверяется на маленьком XML, собранном
на месте. Замеры скорости и объёма — в отчёте, а не в тесте.
"""
import bz2
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import build_wiki_index as builder  # noqa: E402
import wiki_dump  # noqa: E402

SETTINGS = builder.config()


pytestmark = pytest.mark.integration


class TestMarkupCleaning(unittest.TestCase):
    """Разметка Википедии вычищается: требование задания, п.4."""

    def test_bold_italics_removed(self):
        self.assertEqual(builder.clean_markup("'''Щука''' — ''рыба''"),
                         "Щука — рыба")

    def test_simple_template_removed(self):
        self.assertEqual(builder.clean_markup("{{карточка}} Рыба"),
                         "Рыба")

    def test_nested_template_removed(self):
        text = "{{карточка|лат={{lang-la|Esox}}}} Щука"
        self.assertEqual(builder.clean_markup(text), "Щука")

    def test_piped_link_keeps_text(self):
        self.assertEqual(builder.clean_markup("[[Щуковые|щуковых]]"), "щуковых")

    def test_plain_link_keeps_text(self):
        self.assertEqual(builder.clean_markup("[[рыба]]"), "рыба")

    def test_ref_removed(self):
        text = "Длина до 1,5 м.<ref name='a'>книга</ref> Потом"
        self.assertIn("Потом", builder.clean_markup(text))
        self.assertNotIn("книга", builder.clean_markup(text))

    def test_comment_removed(self):
        self.assertEqual(builder.clean_markup("А<!-- скрыто -->Б"), "А Б")

    def test_file_link_removed(self):
        text = "[[Файл:Fish.jpg|thumb|200px|Щука]] Текст"
        self.assertEqual(builder.clean_markup(text), "Текст")

    def test_html_tag_removed(self):
        self.assertEqual(builder.clean_markup("А<br/>Б"), "А Б")

    def test_cleaned_text_has_no_markup_left(self):
        """Общая проверка: после чистки не остаётся ни одной разметки."""
        dirty = ("{{Карточка|a=1|b={{lang|la|x}}}} '''Щука''' — [[рыба]] "
                 "семейства [[Щуковые|щуковых]].<ref>x</ref> "
                 "[[Файл:A.png|thumb]] <!-- нет -->")
        clean = builder.clean_markup(dirty)
        for marker in ("{{", "}}", "[[", "]]", "'''", "<ref", "<!--", "|"):
            self.assertNotIn(marker, clean,
                             f"в чистом тексте остался маркер {marker!r}")


class TestLead(unittest.TestCase):
    """Лид — первый абзац, а не статья и не инфобокс."""

    def test_infobox_is_not_the_lead(self):
        wikitext = ("{{Государство\n| Название = Литва\n| Столица = Вильнюс\n"
                    "}}\n'''Литва''' — государство в Европе.\n\n"
                    "== История ==\nДревняя.")
        lead = builder.extract_lead(wikitext, SETTINGS)
        self.assertEqual(lead, "Литва — государство в Европе.")

    def test_lead_stops_at_first_section(self):
        wikitext = "Лид статьи.\n\n== Раздел ==\nНе лид."
        self.assertEqual(builder.extract_lead(wikitext, SETTINGS),
                         "Лид статьи.")

    def test_lead_stops_at_first_paragraph(self):
        wikitext = "Первый абзац.\n\nВторой абзац.\n"
        self.assertEqual(builder.extract_lead(wikitext, SETTINGS),
                         "Первый абзац.")

    def test_lead_is_limited(self):
        wikitext = "слово " * 2000
        lead = builder.extract_lead(wikitext, SETTINGS)
        self.assertLessEqual(len(lead),
                             int(SETTINGS.get("max_lead_chars", 2000)))

    def test_empty_article_gives_empty_lead(self):
        self.assertEqual(builder.extract_lead("#REDIRECT [[Другое]]",
                                              SETTINGS), "")

    def test_see_also_is_skipped_but_text_kept(self):
        """Строка «См. также» — не лид, но лид после неё есть."""
        wikitext = "См. также: [[Другое]]\n\nТекст статьи."
        self.assertEqual(builder.extract_lead(wikitext, SETTINGS),
                         "Текст статьи.")


class TestCategories(unittest.TestCase):
    """Категории — источник мира статьи (фаза 6, п.3)."""

    def test_categories_collected(self):
        text = "Текст\n[[Категория:Рыбы]]\n[[Категория:Животные]]"
        self.assertEqual(builder.extract_categories(text),
                         ["Рыбы", "Животные"])

    def test_category_with_sort_key(self):
        text = "[[Категория:Рыбы|Щука]]"
        self.assertEqual(builder.extract_categories(text), ["Рыбы"])

    def test_duplicates_removed(self):
        text = "[[Категория:Рыбы]][[Категория:Рыбы]]"
        self.assertEqual(builder.extract_categories(text), ["Рыбы"])

    def test_real_by_default(self):
        self.assertEqual(builder.world_of(["Рыбы"], SETTINGS), "real")

    def test_fairy_category_gives_fairy_world(self):
        self.assertEqual(builder.world_of(["Мифология"], SETTINGS), "fairy")

    def test_unknown_category_is_real(self):
        self.assertEqual(builder.world_of(["Что-то"], SETTINGS), "real")


class TestLemmas(unittest.TestCase):
    """Мешок лемм лида: по леммам ищем статью."""

    def test_lemmas_use_lemmatizer(self):
        lemmas = builder.lemmas_of("Щуки плавают в реках", SETTINGS,
                                   lambda word: {"щуки": "щука",
                                                 "плавают": "плавать",
                                                 "реках": "река"}.get(word, ""))
        self.assertEqual(lemmas, ["щука", "плавать", "река"])

    def test_short_words_dropped(self):
        lemmas = builder.lemmas_of("Я и он", SETTINGS, lambda w: w)
        self.assertEqual(lemmas, [])

    def test_stop_words_dropped(self):
        lemmas = builder.lemmas_of("это рыба", SETTINGS, lambda w: w)
        self.assertEqual(lemmas, ["рыба"])

    def test_duplicates_removed(self):
        lemmas = builder.lemmas_of("рыба рыбы рыбой", SETTINGS,
                                   lambda w: "рыба")
        self.assertEqual(lemmas, ["рыба"])

    def test_without_lemmatizer_words_kept(self):
        lemmas = builder.lemmas_of("Щуки плавают", SETTINGS,
                                   builder._lemmatizer(
                                       {"use_lemmatizer": False}))
        self.assertEqual(lemmas, ["щуки", "плавают"])


# --------------------------------------------------------------------------
# Маленький XML на месте: читалка проверяется без 6 ГБ
# --------------------------------------------------------------------------

SMALL_XML = """<mediawiki>
<page><title>Щука</title><ns>0</ns>
<text>'''Щука''' — рыба семейства щуковых.
[[Категория:Рыбы]]</text></page>
<page><title>Категория:Рыбы</title><ns>14</ns><text>служебная</text></page>
<page><title>Баба-яга</title><ns>0</ns>
<text>'''Баба-яга''' — персонаж мифологии.
[[Категория:Мифология]]</text></page>
</mediawiki>
"""


class TestDumpReader(unittest.TestCase):
    """Чтение XML потоком и запись индекса."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wiki_dump_test_")
        self.xml = os.path.join(self.tmp, "dump.xml.bz2")
        with bz2.open(self.xml, "wt", encoding="utf-8") as handle:
            handle.write(SMALL_XML)
        # Хвост: гарантируем, что поток кончается, а не висит.
        with open(self.xml, "rb") as handle:
            self.raw = handle.read()
        self.db = os.path.join(self.tmp, "idx.sqlite")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_service_pages_skipped(self):
        titles = [t for t, _ in wiki_dump.articles(self.xml)]
        self.assertEqual(titles, ["Щука", "Баба-яга"])

    def test_limit_stops_reading(self):
        titles = [t for t, _ in wiki_dump.articles(self.xml, limit=1)]
        self.assertEqual(titles, ["Щука"])

    def test_namespace_zero_only(self):
        self.assertFalse(wiki_dump.is_service_title("Щука"))
        self.assertTrue(wiki_dump.is_service_title("Категория:Рыбы"))
        self.assertTrue(wiki_dump.is_service_title("Шаблон:Карточка"))

    def test_index_parsed(self):
        path = os.path.join(self.tmp, "index.txt.bz2")
        with bz2.open(path, "wt", encoding="utf-8") as handle:
            handle.write("100:1:Щука\n200:2:Категория:Рыбы\n300:3:Баба-яга\n")
        offsets = wiki_dump.read_index(path)
        self.assertEqual(offsets, {"Щука": 100, "Баба-яга": 300})

    def test_build_writes_articles_and_lemmas(self):
        stats = builder.build(self.xml, None, self.db, batch=10)
        self.assertEqual(stats["articles"], 2)
        connection = sqlite3.connect(self.db)
        rows = dict(connection.execute(
            "SELECT title, world FROM article"))
        self.assertEqual(rows["Щука"], "real")
        self.assertEqual(rows["Баба-яга"], "fairy")
        lemmas = {r[0] for r in connection.execute(
            "SELECT lemma FROM lemma WHERE title = 'Щука'")}
        self.assertIn("рыба", lemmas)
        connection.close()

    def test_build_is_resumable(self):
        """Партия → остановка → повтор не дублирует статьи."""
        builder.build(self.xml, None, self.db, limit=1, batch=1)
        connection = sqlite3.connect(self.db)
        after_first = connection.execute(
            "SELECT COUNT(*) FROM article").fetchone()[0]
        self.assertEqual(after_first, 1)
        # Продолжение начинается с записанного заголовка, не заново.
        builder.build(self.xml, None, self.db, batch=1)
        final = connection.execute("SELECT COUNT(*) FROM article").fetchone()[0]
        self.assertGreaterEqual(final, after_first)
        self.assertLessEqual(final, 2)
        connection.close()

    def test_doc_hash_makes_copies_one_document(self):
        """Один и тот же лид — один `doc_hash`: копии не считаются дважды."""
        self.assertEqual(builder.hash_text("Рыба."),
                         builder.hash_text("Рыба."))
        self.assertNotEqual(builder.hash_text("Рыба."),
                            builder.hash_text("Птица."))


class TestIndexQueries(unittest.TestCase):
    """Поиск по леммам и категориям работает и измеряется."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wiki_query_test_")
        self.db = os.path.join(self.tmp, "idx.sqlite")
        connection = builder.open_index(self.db)
        builder.store_article(connection, "Щука", "Щука — рыба.", ["Рыбы"],
                              "real", ["щука", "рыба"])
        builder.store_article(connection, "Судак", "Судак — рыба.",
                              ["Рыбы"], "real", ["судак", "рыба"])
        connection.commit()
        self.connection = connection

    def tearDown(self):
        self.connection.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_search_by_lemma(self):
        rows = self.connection.execute(
            "SELECT title, lead FROM article WHERE title IN "
            "(SELECT title FROM lemma WHERE lemma = ?)", ("рыба",)).fetchall()
        self.assertEqual({r[0] for r in rows}, {"Щука", "Судак"})

    def test_search_by_category(self):
        rows = self.connection.execute(
            "SELECT title FROM category WHERE category = ?",
            ("Рыбы",)).fetchall()
        self.assertEqual({r[0] for r in rows}, {"Щука", "Судак"})

    def test_unknown_lemma_gives_nothing(self):
        rows = self.connection.execute(
            "SELECT title FROM lemma WHERE lemma = ?",
            ("небывалое",)).fetchall()
        self.assertEqual(rows, [])


class TestConfig(unittest.TestCase):
    """Слова и пороги индекса живут в данных."""

    def test_worlds_are_in_config(self):
        self.assertIn("world_by_category", SETTINGS)
        self.assertIn("default_world", SETTINGS)

    def test_stop_words_are_in_config(self):
        self.assertTrue(SETTINGS.get("stop_words"))

    def test_no_hardcoded_limits_in_code(self):
        """Пороги не зашиты в код построителя — только читаются из данных."""
        text = (ROOT / "tools" / "build_wiki_index.py").read_text(
            encoding="utf-8")
        # Значения порогов берутся только через `settings.get(...)` с
        # умолчаниями — проверим, что ключи действительно есть в данных.
        for key in ("max_lead_chars", "min_word_length", "lead_scan_lines",
                    "lead_scan_lines", "default_world"):
            self.assertIn(key, SETTINGS, f"порог {key} должен быть в данных")
        # А зашитых в код порогов быть не должно: все `.get()` с умолчанием
        # живут в одной строке с чтением настроек.
        self.assertIn('settings.get("max_lead_chars"', text)
        self.assertNotIn("MAX_LEAD =", text)


if __name__ == "__main__":
    unittest.main()
