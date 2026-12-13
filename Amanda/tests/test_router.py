#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ФАЗА 3: связи-кандидаты, маршрутизатор, журнал эпизодов.

Проверяется то, без чего фаза 4 бессмысленна: дубли не плодят строк, счётчики
документов и шаблонов считаются по множествам, прямая запись в базу возможна
только по правилам владельца, эпизоды не становятся знаниями, а пороги лежат
в данных.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import router as R  # noqa: E402
from engine import store as S  # noqa: E402


class EdgeKeyTest(unittest.TestCase):
    """Нормализованный ключ связи."""

    def test_case_and_spaces_are_same_edge(self):
        """Регистр и лишние пробелы не рождают новую связь."""
        first = S.Store.edge_key("Вода", "ГАСИТЬ", " Огонь ")
        second = S.Store.edge_key("вода", "гасить", "огонь")
        self.assertEqual(first, second)

    def test_polarity_and_world_matter(self):
        """Отрицание и мир — часть ключа: это РАЗНЫЕ связи."""
        positive = S.Store.edge_key("вода", "гасить", "огонь", 1)
        negative = S.Store.edge_key("вода", "гасить", "огонь", -1)
        fairy = S.Store.edge_key("вода", "гасить", "огонь", 1, "fairy")
        self.assertNotEqual(positive, negative)
        self.assertNotEqual(positive, fairy)

    def test_relation_polarity_order_matters(self):
        """Обратная связь — не та же самая связь."""
        forward = S.Store.edge_key("вода", "гасить", "огонь")
        backward = S.Store.edge_key("огонь", "гасить", "вода")
        self.assertNotEqual(forward, backward)


class CandidateEdgeStoreTest(unittest.TestCase):
    """Хранение связей-кандидатов."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.store = S.Store(os.path.join(self.dir, "t.db"))

    def tearDown(self):
        self.store.close()

    def test_repeat_updates_not_duplicates(self):
        """Повтор повышает счётчики, а не плодит строки."""
        for _ in range(10):
            self.store.add_candidate_edge(
                "вода", "гасить", "огонь",
                source={"document": "d1", "pattern": "p1"})
        self.assertEqual(self.store.count_candidate_edges(), 1)
        edge = self.store.get_candidate_edges()[0]
        self.assertEqual(edge["n_documents"], 1)
        self.assertEqual(edge["n_patterns"], 1)

    def test_counters_use_sets(self):
        """Три разных документа и два шаблона — это 3 и 2, а не 6."""
        self.store.add_candidate_edge(
            "вода", "гасить", "огонь",
            source={"document": "d1", "pattern": "p1"})
        self.store.add_candidate_edge(
            "вода", "гасить", "огонь",
            source={"document": "d2", "pattern": "p1"})
        self.store.add_candidate_edge(
            "вода", "гасить", "огонь",
            source={"document": "d3", "pattern": "p2"})
        edge = self.store.get_candidate_edges()[0]
        self.assertEqual(edge["n_documents"], 3)
        self.assertEqual(edge["n_patterns"], 2)

    def test_provenance_list_kept(self):
        """Происхождение не теряется: каждый источник виден."""
        self.store.add_candidate_edge(
            "вода", "гасить", "огонь",
            source={"document": "d1", "source_type": "textbook",
                    "pattern": "p1", "extractor_version": "3",
                    "sentence_hash": "abc"})
        edge = self.store.get_candidate_edges()[0]
        self.assertEqual(len(edge["sources"]), 1)
        self.assertEqual(edge["sources"][0]["source_type"], "textbook")

    def test_promoted_not_reset_to_quarantine(self):
        """Подтверждённую связь нельзя «разжаловать» повтором из карантина."""
        self.store.add_candidate_edge("вода", "гасить", "огонь",
                                      status="promoted")
        self.store.add_candidate_edge("вода", "гасить", "огонь",
                                      status="quarantine")
        edge = self.store.get_candidate_edges()[0]
        self.assertEqual(edge["status"], "promoted")

    def test_status_filter(self):
        """Фильтр по статусу работает."""
        self.store.add_candidate_edge("а", "r", "б", status="quarantine")
        self.store.add_candidate_edge("в", "r", "г", status="promoted")
        self.assertEqual(self.store.count_candidate_edges("quarantine"), 1)
        self.assertEqual(self.store.count_candidate_edges("promoted"), 1)

    def test_figurative_flag_sticky(self):
        """Флаг образности не снимается последующим наблюдением."""
        self.store.add_candidate_edge("луна", "быть", "сыр", figurative=True)
        self.store.add_candidate_edge("луна", "быть", "сыр")
        self.assertTrue(self.store.get_candidate_edges()[0]["figurative"])

    def test_prune_keeps_confirmed(self):
        """Чистка сносит одиночный карантин и НЕ трогает подтверждённое."""
        self.store.add_candidate_edge("один", "r", "раз",
                                      source={"document": "d1",
                                              "pattern": "p1"})
        self.store.add_candidate_edge("два", "r", "раза",
                                      source={"document": "d1",
                                              "pattern": "p1"})
        self.store.add_candidate_edge("два", "r", "раза",
                                      source={"document": "d2",
                                              "pattern": "p2"})
        self.store.add_candidate_edge("три", "r", "раза",
                                      source={"document": "d9",
                                              "pattern": "p9"},
                                      status="promoted")
        self.assertEqual(self.store.count_candidate_edges(), 3)
        self.store.prune_edges(older_than_days=0)
        left = {e["child"] for e in self.store.get_candidate_edges()}
        self.assertEqual(left, {"два", "три"})


class EpisodeJournalTest(unittest.TestCase):
    """Журнал эпизодов."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.store = S.Store(os.path.join(self.dir, "t.db"))

    def tearDown(self):
        self.store.close()

    def test_episode_added_and_counted(self):
        """Эпизод попадает в журнал."""
        self.store.add_episode("Крыша поглотила болото.", {"kind": "episode"},
                               document="d1", ordinal=1)
        self.assertEqual(self.store.count_episodes(), 1)

    def test_episode_not_duplicated(self):
        """Тот же текст того же документа не дублируется."""
        for _ in range(5):
            self.store.add_episode("Крыша поглотила болото.", document="d1",
                                   ordinal=1)
        self.assertEqual(self.store.count_episodes(), 1)

    def test_episode_is_not_knowledge(self):
        """Эпизод не создаёт связь: это отдельная таблица."""
        self.store.add_episode("Крыша поглотила болото.", {"kind": "episode"},
                               document="d1", ordinal=1)
        self.assertEqual(self.store.count_candidate_edges(), 0)
        self.assertEqual(self.store.count_candidates(), 0)


class RouterDecisionTest(unittest.TestCase):
    """Решения маршрутизатора."""

    def test_episode_goes_to_journal(self):
        """Тип `episode` — в журнал, даже из энциклопедии."""
        self.assertEqual(R.route({"kind": "episode"}, "encyclopedia",
                                 "definition_class", 0.99), R.EPISODE)

    def test_direct_speech_is_episode(self):
        """Прямая речь персонажа — эпизод."""
        self.assertEqual(R.route({"kind": "generic", "speech": True},
                                 "prose", "p", 0.9), R.EPISODE)

    def test_trusted_definition_needs_two_documents(self):
        """Энциклопедия + определение + высокая уверенность, но ОДИН документ —
        карантин: одиночное свидетельство в базу не идёт (решение Виктора,
        фаза 4.6, обратимо через `routing.direct_base_min_documents`)."""
        self.assertEqual(R.route({"kind": "generic"}, "encyclopedia",
                                 "definition_class", 0.9), R.QUARANTINE)
        self.assertEqual(R.route({"kind": "generic"}, "encyclopedia",
                                 "definition_class", 0.9, n_documents=1),
                         R.QUARANTINE)

    def test_trusted_definition_goes_to_base(self):
        """Энциклопедия + шаблон определения + высокая уверенность и два
        независимых документа — в базу."""
        self.assertEqual(R.route({"kind": "generic"}, "encyclopedia",
                                 "definition_class", 0.9, n_documents=2),
                         R.BASE)

    def test_low_confidence_goes_to_quarantine(self):
        """Тот же источник с низкой уверенностью — в карантин."""
        self.assertEqual(R.route({"kind": "generic"}, "encyclopedia",
                                 "definition_class", 0.5), R.QUARANTINE)

    def test_wrong_pattern_goes_to_quarantine(self):
        """Доверенный источник с посторонним шаблоном — в карантин."""
        self.assertEqual(R.route({"kind": "generic"}, "encyclopedia",
                                 "hearst_hypernym", 0.99), R.QUARANTINE)

    def test_prose_never_goes_to_base(self):
        """Проза в базу напрямую не пишется никогда."""
        self.assertEqual(R.route({"kind": "generic"}, "prose",
                                 "definition_class", 1.0), R.QUARANTINE)

    def test_character_speech_never_goes_to_base(self):
        """Реплика персонажа в базу напрямую не пишется никогда."""
        self.assertEqual(R.route({"kind": "generic"}, "character_speech",
                                 "definition_class", 1.0), R.QUARANTINE)

    def test_irrealis_never_reaches_base(self):
        """Ирреальное знание в базу не идёт даже из энциклопедии."""
        self.assertEqual(R.route({"kind": "generic", "irrealis": True},
                                 "encyclopedia", "definition_class", 0.99),
                         R.QUARANTINE)

    def test_thresholds_live_in_data(self):
        """Пороги — в конфигурации, а не в коде маршрутизатора."""
        config = R.load_config()
        rules = config["routing"]
        self.assertIn("direct_base_trust", rules)
        source = (ROOT / "engine" / "router.py").read_text(encoding="utf-8")
        self.assertNotIn("0.85", source,
                         "порог доверия захардкожен в маршрутизаторе")

    def test_unknown_source_type_is_not_trusted(self):
        """Неизвестный тип источника не доверенный."""
        self.assertEqual(R.route({"kind": "generic"}, "какой-то", "p", 0.99),
                         R.QUARANTINE)


class RouterApplyTest(unittest.TestCase):
    """Маршрутизатор пишет в нужные таблицы."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.store = S.Store(os.path.join(self.dir, "t.db"))

    def tearDown(self):
        self.store.close()

    def test_episode_written_to_episodes(self):
        """Решение `episode` пишет строку в `episode`, а не в карантин."""
        stats = {}
        where = R.apply(self.store, "крыша", "поглотить", "болото",
                        labels={"kind": "episode"}, source_type="prose",
                        document="d1", sentence="Крыша поглотила болото.",
                        stats=stats)
        self.assertEqual(where, R.EPISODE)
        self.assertEqual(self.store.count_episodes(), 1)
        self.assertEqual(self.store.count_candidate_edges(), 0)
        self.assertEqual(stats.get("route_episode"), 1)

    def test_quarantine_written_to_edges(self):
        """Решение `quarantine` пишет связь-кандидат."""
        where = R.apply(self.store, "вода", "гасить", "огонь",
                        labels={"kind": "generic"}, source_type="prose",
                        pattern="p", confidence=0.3, document="d1")
        self.assertEqual(where, R.QUARANTINE)
        self.assertEqual(self.store.count_candidate_edges("quarantine"), 1)

    def test_base_written_promoted(self):
        """Решение `base` пишет связь уже подтверждённой.

        Прямая запись требует двух независимых документов (решение Виктора,
        фаза 4.6): одно свидетельство уходит в карантин, второе — из другого
        документа — поднимает связь в базу.
        """
        where = R.apply(self.store, "кит", "быть", "млекопитающее",
                        labels={"kind": "generic"}, source_type="encyclopedia",
                        pattern="definition_class", confidence=0.95,
                        document="enc1")
        self.assertEqual(where, R.QUARANTINE)
        self.assertEqual(self.store.get_candidate_edges("promoted"), [])
        R.apply(self.store, "кит", "быть", "млекопитающее",
                labels={"kind": "generic"}, source_type="encyclopedia",
                pattern="definition_class", confidence=0.95,
                document="enc2")
        edges = self.store.get_candidate_edges("promoted")
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["child"], "кит")

    def test_engine_does_not_read_edges(self):
        """Движок при ответах карантин не читает: в engine нет чтения edges."""
        for name in ("engine/compiler.py", "engine/answer.py"):
            path = ROOT / name
            if not path.exists():
                continue
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("candidate_edge", text,
                             f"{name} читает карантин — это запрещено")


class SourceWeightTest(unittest.TestCase):
    """Веса типов источников."""

    def test_types_from_config(self):
        """Все шесть типов источников описаны в конфигурации."""
        types = R.load_config()["source_types"]
        for name in ("encyclopedia", "dictionary", "textbook", "prose",
                     "character_speech", "web"):
            self.assertIn(name, types)

    def test_encyclopedia_weight_greater_than_prose(self):
        """Энциклопедия весит больше прозы и реплики персонажа."""
        self.assertGreater(R.source_weight("encyclopedia"),
                           R.source_weight("prose"))
        self.assertGreater(R.source_weight("prose"),
                           R.source_weight("character_speech"))

    def test_unknown_type_is_weakest(self):
        """Неизвестный тип — самый слабый вес."""
        self.assertLessEqual(R.source_weight("неизвестно"),
                             R.source_weight("character_speech"))


class SchemaVersionTest(unittest.TestCase):
    """Версия схемы поднята вместе с новыми таблицами."""

    def test_schema_version_is_three(self):
        """Схема 3 — фаза 3 задания 3."""
        self.assertEqual(S.SCHEMA_VERSION, 3)

    def test_new_tables_exist(self):
        """Таблицы `candidate_edge` и `episode` создаются на пустой базе."""
        directory = tempfile.mkdtemp()
        store = S.Store(os.path.join(directory, "t.db"))
        conn = store._connect()
        names = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        store.close()
        self.assertIn("candidate_edge", names)
        self.assertIn("episode", names)


if __name__ == "__main__":
    unittest.main()
