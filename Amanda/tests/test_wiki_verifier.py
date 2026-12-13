# -*- coding: utf-8 -*-
"""Тесты верификатора кандидата по индексу Википедии (фаза 6 задания 3).

Проверяют `tools/wiki_verifier.WikiIndexVerifier` на МАЛЕНЬКОМ фейковом
индексе (та же схема, что у `data/wiki_index.sqlite` из фазы 5), чтобы тест
был быстрым и детерминированным и не зависел от 9-ГБ дампа.

Покрывают требования фазы 6:
  * п.1 «тот же разбор, а не совпадение слов» — переразбор лида решает;
  * типизированный источник (encyclopedia) весит больше всего;
  * п.3 мир по категориям, а не по факту нахождения в сети;
  * D — отрицание не превращается в подтверждение мифа;
  * интерфейс `check(candidate) -> Evidence` с полями задания;
  * `apply` ТОЛЬКО добавляет свидетельства к кандидату.
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.wiki_verifier import (  # noqa: E402
    SOURCE_TYPE, WikiIndexVerifier, WiktionaryVerifier, _hash_text)


def build_schema(connection):
    connection.executescript("""
        CREATE TABLE article (
            title TEXT PRIMARY KEY,
            lead TEXT NOT NULL,
            categories TEXT NOT NULL,
            world TEXT NOT NULL DEFAULT 'real',
            lead_tokens INTEGER NOT NULL DEFAULT 0,
            doc_hash TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE lemma (
            lemma TEXT NOT NULL,
            title TEXT NOT NULL,
            weight REAL NOT NULL DEFAULT 1.0,
            PRIMARY KEY (lemma, title)
        );
        CREATE TABLE category (
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            PRIMARY KEY (category, title)
        );
        CREATE INDEX idx_lemma_lemma ON lemma(lemma);
    """)


def add_article(connection, title, lead, world, categories, lemmas):
    """Статья фейкового индекса: лид, мир по категориям, нормализованные леммы."""
    connection.execute(
        "INSERT INTO article VALUES (?,?,?,?,?,?)",
        (title, lead, json.dumps(categories), world, 1, "h"))
    for lem in lemmas:
        connection.execute(
            "INSERT INTO lemma VALUES (?,?,?)", (lem, title, 1.0))
    for cat in categories:
        connection.execute(
            "INSERT INTO category VALUES (?,?)", (cat, title))


pytestmark = pytest.mark.integration


class WikiVerifierTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wiki_ver_test_")
        self.db = os.path.join(self.tmp, "index.sqlite")
        self.conn = sqlite3.connect(self.db)
        build_schema(self.conn)
        self._seed(self.conn)
        self.conn.commit()
        self.conn.close()
        self.verifier = WikiIndexVerifier(self.db)

    def tearDown(self):
        try:
            self.verifier.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def _seed(self, connection):
        raise NotImplementedError


class TestDirectMatch(WikiVerifierTestBase):
    """Прямое совпадение: разбор лида даёт ту же связь буквально."""

    def _seed(self, connection):
        add_article(
            connection, "Ведьма",
            "Ведьма — колдунья.",
            "fairy", ["Мифологические существа"],
            ["ведьма", "колдунья"])

    def test_direct_is_a(self):
        ev = self.verifier.check({
            "child": "ведьма", "rel": "IS_A",
            "parent": "колдунья",
            "polarity": 1, "world": "fairy"})
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0].source, "Ведьма")
        self.assertEqual(ev[0].world_hint, "fairy")
        self.assertTrue(ev[0].rel_match)
        self.assertEqual(ev[0].source_type, SOURCE_TYPE)

    def test_direct_wrong_world_gives_nothing(self):
        # Та же статья, но кандидат в мире реальности — мира не совпали.
        ev = self.verifier.check({
            "child": "ведьма", "rel": "IS_A",
            "parent": "колдунья",
            "polarity": 1, "world": "real"})
        self.assertEqual(ev, [])


class TestTransitiveTool(WikiVerifierTestBase):
    """Инструментальная связь: «ведьма умеет летать на метле» ⟹ CAN_DO метла."""

    def _seed(self, connection):
        add_article(
            connection, "Ведьма",
            "Ведьма может летать на метле.",
            "fairy", ["Мифологические существа"],
            ["ведьма", "мочь", "летать", "на", "метла"])

    def test_can_do_via_tool(self):
        ev = self.verifier.check({
            "child": "ведьма", "rel": "CAN_DO",
            "parent": "метла", "polarity": 1, "world": "fairy"})
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0].source, "Ведьма")
        self.assertEqual(ev[0].world_hint, "fairy")

    def test_wrong_rel_not_confirmed(self):
        ev = self.verifier.check({
            "child": "ведьма", "rel": "IS_A",
            "parent": "метла", "polarity": 1, "world": "fairy"})
        self.assertEqual(ev, [])


class TestWorldByCategory(WikiVerifierTestBase):
    """Мир — по категориям статьи, а не по факту нахождения в сети (п.3)."""

    def _seed(self, connection):
        # Одна и та же статья про «магию» в разных мирах не существует;
        # но два разных мира дают раздельные подтверждения.
        add_article(
            connection, "Колдунья",
            "Колдунья может колдовать с помощью зелья.",
            "fairy", ["Мифологические существа"],
            ["колдунья", "мочь", "колдовать", "зелье"])
        add_article(
            connection, "Травница",
            "Травница может колдовать с помощью зелья.",
            "real", ["Медицина"],
            ["травница", "мочь", "колдовать", "зелье"])

    def test_fairy_article_does_not_confirm_real(self):
        ev = self.verifier.check({
            "child": "колдунья", "rel": "CAN_DO",
            "parent": "зелье", "polarity": 1, "world": "real"})
        self.assertEqual(ev, [])

    def test_fairy_article_confirms_fairy(self):
        ev = self.verifier.check({
            "child": "колдунья", "rel": "CAN_DO",
            "parent": "зелье", "polarity": 1, "world": "fairy"})
        self.assertEqual(len(ev), 1)

    def test_real_article_confirms_real(self):
        ev = self.verifier.check({
            "child": "травница", "rel": "CAN_DO",
            "parent": "зелье", "polarity": 1, "world": "real"})
        self.assertEqual(len(ev), 1)


class TestNegationNotConfirmation(WikiVerifierTestBase):
    """D: отрицание не превращается в подтверждение мифа."""

    def _seed(self, connection):
        add_article(
            connection, "Кофе",
            "Кофе не вызывает болезнь.",
            "real", ["Напитки"],
            ["кофе", "вызывать", "болезнь"])
        # Лид с утверждением (polarity +1 в разборе).
        add_article(
            connection, "Усталость",
            "Усталость снижает критичность.",
            "real", ["Физиология"],
            ["усталость", "снижать", "критичность"])

    def test_negative_candidate_gets_no_evidence(self):
        # Кандидат «кофе НЕ вызывает болезнь» (polarity -1). Разбор лида не
        # умеет честно подтвердить отрицание, поэтому верификатор не выдаёт
        # свидетельства — иначе лид «вызывает болезнь» стал бы подтверждением.
        ev = self.verifier.check({
            "child": "кофе", "rel": "CAUSES",
            "parent": "болезнь", "polarity": -1, "world": "real"})
        self.assertEqual(ev, [])

    def test_positive_candidate_still_works(self):
        ev = self.verifier.check({
            "child": "усталость", "rel": "DECREASES",
            "parent": "критичность", "polarity": 1, "world": "real"})
        self.assertEqual(len(ev), 1)


class TestWordMatchIsNotEnough(WikiVerifierTestBase):
    """п.1: совпадение слов недостаточно — нужен тот же разбор."""

    def _seed(self, connection):
        # В лиде есть и «дракон», и «огонь», но связи «дракон CAUSES огонь» нет.
        add_article(
            connection, "Дракон в геральдике",
            "Дракон изображён на флаге рядом с огнём.",
            "real", ["Геральдика"],
            ["дракон", "огонь", "флаг", "изображён"])

    def test_words_alone_do_not_confirm(self):
        ev = self.verifier.check({
            "child": "дракон", "rel": "CAUSES",
            "parent": "огонь", "polarity": 1, "world": "real"})
        self.assertEqual(ev, [])


class TestEvidenceInterfaceFields(WikiVerifierTestBase):
    """Свидетельство несёт поля, требуемые заданием."""

    def _seed(self, connection):
        add_article(
            connection, "Ведьма",
            "Ведьма — колдунья.",
            "fairy", ["Мифологические существа"],
            ["ведьма", "колдунья"])

    def test_fields(self):
        ev = self.verifier.check({
            "child": "ведьма", "rel": "IS_A",
            "parent": "колдунья",
            "polarity": 1, "world": "fairy"})[0]
        self.assertEqual(ev.source, "Ведьма")          # источник
        self.assertEqual(ev.source_type, "encyclopedia")  # тип источника
        self.assertEqual(ev.polarity, 1)              # полярность
        self.assertTrue(ev.rel_match)                 # совпадение отношения
        self.assertEqual(ev.world_hint, "fairy")      # подсказка мира


class TestApplyAddsEvidence(WikiVerifierTestBase):
    """apply ТОЛЬКО добавляет свидетельства к кандидату (сон повышает)."""

    def _seed(self, connection):
        add_article(
            connection, "Ведьма",
            "Ведьма — колдунья.",
            "fairy", ["Мифологические существа"],
            ["ведьма", "колдунья"])

    def test_apply_adds_source_and_recounts(self):
        from engine.store import Store
        db = os.path.join(self.tmp, "store.sqlite")
        store = Store(db)
        edge_id = store.add_candidate_edge(
            "ведьма", "IS_A", "колдунья",
            polarity=1, world="fairy", kind="generic", status="quarantine",
            source={"document": "doc1", "pattern": "p1",
                    "source_type": "web", "confidence": 0.3})
        before = store.get_candidate_edge_by_id(edge_id)
        self.assertEqual(before["n_documents"], 1)

        ev = self.verifier.check(before)
        self.assertGreaterEqual(len(ev), 1)
        added = self.verifier.apply(store, edge_id, ev)
        self.assertGreaterEqual(added, 1)

        after = store.get_candidate_edge_by_id(edge_id)
        self.assertGreater(after["n_documents"], before["n_documents"])
        # Новый источник — энциклопедия с высоким весом.
        types = [s.get("source_type") for s in after["sources"]]
        self.assertIn(SOURCE_TYPE, types)
        self.assertGreater(after["trust"], before["trust"])
        store.close()


class TestApplyNeverDowngrades(WikiVerifierTestBase):
    """apply не откатывает уже повышенное в карантин."""

    def _seed(self, connection):
        add_article(
            connection, "Ведьма",
            "Ведьма — колдунья.",
            "fairy", ["Мифологические существа"],
            ["ведьма", "колдунья"])

    def test_promoted_stays_promoted(self):
        from engine.store import Store
        store = Store(os.path.join(self.tmp, "s2.sqlite"))
        edge_id = store.add_candidate_edge(
            "ведьма", "IS_A", "колдунья",
            polarity=1, world="fairy", kind="generic", status="promoted",
            source={"document": "d", "pattern": "p",
                    "source_type": "encyclopedia", "confidence": 0.9})
        ev = self.verifier.check(store.get_candidate_edge_by_id(edge_id))
        self.verifier.apply(store, edge_id, ev)
        after = store.get_candidate_edge_by_id(edge_id)
        self.assertEqual(after["status"], "promoted")
        store.close()


class TestHashDedup(unittest.TestCase):
    def test_same_text_same_hash(self):
        self.assertEqual(_hash_text("abc"), _hash_text("abc"))
        self.assertNotEqual(_hash_text("abc"), _hash_text("abd"))


class WiktionaryVerifierTest(unittest.TestCase):
    """Верификатор по определениям словаря (Викисловарь).

    Словарь — типизированный источник (`dictionary`), определения весят
    больше всех (п.2). Ищет статью-определение по заголовку слова. Без
    словарного индекса честно возвращает пусто.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wiktionary_")
        self.db = os.path.join(self.tmp, "idx.sqlite")
        self.conn = sqlite3.connect(self.db)
        build_schema(self.conn)
        add_article(
            self.conn, "ведьма", "Ведьма — колдунья, что знается с нечистой.",
            "fairy", ["Мифология"], ["ведьма", "колдунья"])
        add_article(
            self.conn, "метла", "Метла — предмет для подметания.",
            "real", ["Быт"], ["метла", "предмет"])
        self.conn.commit()
        self.conn.close()
        self.verifier = WiktionaryVerifier(self.db)

    def tearDown(self):
        try:
            self.verifier.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_dictionary_source_type(self):
        ev = self.verifier.check({
            "child": "ведьма", "rel": "IS_A",
            "parent": "колдунья", "polarity": 1, "world": "fairy"})[0]
        self.assertEqual(ev.source, "ведьма")
        self.assertEqual(ev.source_type, "dictionary")
        self.assertEqual(ev.world_hint, "fairy")

    def test_no_dict_index_returns_empty(self):
        # нет словарного индекса -> пусто, не падает
        v = WiktionaryVerifier(os.path.join(self.tmp, "none.sqlite"))
        try:
            self.assertEqual(v.check({
                "child": "ведьма", "rel": "IS_A",
                "parent": "колдунья", "polarity": 1,
                "world": "fairy"}), [])
        finally:
            v.close()

    def test_negation_not_confirmed_by_dictionary(self):
        # отрицание не подтверждается словарём (п.1, D)
        self.assertEqual(self.verifier.check({
            "child": "ведьма", "rel": "IS_A",
            "parent": "колдунья", "polarity": -1,
            "world": "fairy"}), [])


if __name__ == "__main__":
    unittest.main()
