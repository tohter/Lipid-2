#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Тесты хранилища SQLite (Фаза 3)."""
import unittest
import tempfile
import os
import json
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.store import Store, create_store, migrate_json_to_sqlite
from engine.relations import REGISTRY


class TestStoreBasic(unittest.TestCase):
    """Базовые тесты хранилища."""
    
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.store = create_store(self.tmp.name)
    
    def tearDown(self):
        self.store.close()
        os.unlink(self.tmp.name)
    
    def test_add_entity(self):
        """Добавление сущности."""
        eid = self.store.add_entity("кошка", {
            "kind": "entity",
            "description": "хищное животное",
            "animated": True,
            "synonyms": ["киска", "мурлыка"]
        })
        
        self.assertIsInstance(eid, int)
        self.assertGreater(eid, 0)
    
    def test_find_entity(self):
        """Поиск сущности по слову."""
        eid = self.store.add_entity("кошка", {"animated": True})
        
        ids = self.store.find("кошка")
        self.assertIn(eid, ids)
    
    def test_find_by_synonym(self):
        """Поиск по синониму."""
        eid = self.store.add_entity("кошка", {
            "synonyms": ["киска", "мурлыка"]
        })
        
        ids = self.store.find("киска")
        self.assertIn(eid, ids)
    
    def test_get_entity(self):
        """Получение карточки сущности."""
        eid = self.store.add_entity("кошка", {
            "description": "хищное животное",
            "animated": True
        })
        
        card = self.store.get_entity(eid)
        self.assertIsNotNone(card)
        self.assertEqual(card.word, "кошка")
        self.assertTrue(card.animated)
    
    def test_link_synapse(self):
        """Добавление синапса."""
        eid1 = self.store.add_entity("кошка", {})
        eid2 = self.store.add_entity("мышь", {})
        
        self.store.link(eid1, "CAUSES", eid2, weight=100)
        
        neighbors = self.store.neighbors(eid1, "CAUSES")
        self.assertEqual(len(neighbors), 1)
        self.assertEqual(neighbors[0][0], eid2)
    
    def test_incoming(self):
        """Входящие связи."""
        eid1 = self.store.add_entity("кошка", {})
        eid2 = self.store.add_entity("хищник", {})
        
        # eid2 IS_A eid1 (хищник - это кошка? нет, наоборот)
        # Для теста: eid1 имеет входящую связь от eid2
        self.store.link(eid2, "IS_A", eid1)
        
        incoming = self.store.incoming(eid1, "IS_A")
        self.assertEqual(len(incoming), 1)
        self.assertEqual(incoming[0][0], eid2)


class TestStoreBoxes(unittest.TestCase):
    """Тесты ящиков."""
    
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.store = create_store(self.tmp.name)
    
    def tearDown(self):
        self.store.close()
        os.unlink(self.tmp.name)
    
    def test_set_get_box(self):
        """Сохранение и получение ящика."""
        self.store.set_box("доверие", {
            "id": 9001,
            "kind": "box",
            "synapses": []
        })
        
        box = self.store.get_box("доверие")
        self.assertIsNotNone(box)
        self.assertEqual(box["name"], "доверие")
    
    def test_add_trigger(self):
        """Добавление триггера."""
        self.store.add_trigger("секрет", 9001)
        
        triggers = self.store.get_triggers("секрет")
        self.assertIn(9001, triggers)


class TestStorePublicity(unittest.TestCase):
    """Тесты публичности."""
    
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.store = create_store(self.tmp.name)
    
    def tearDown(self):
        self.store.close()
        os.unlink(self.tmp.name)
    
    def test_set_get_publicity(self):
        """Сохранение и получение публичности."""
        self.store.set_publicity("public", ["на всю", "всем"])
        
        prefixes = self.store.get_publicity("public")
        self.assertEqual(prefixes, ["на всю", "всем"])


class TestStoreMigration(unittest.TestCase):
    """Тесты миграции JSON → SQLite."""
    
    def setUp(self):
        self.tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp_db.close()
        self.store = create_store(self.tmp_db.name)
    
    def tearDown(self):
        self.store.close()
        os.unlink(self.tmp_db.name)
    
    def test_import_export_roundtrip(self):
        """Круговая сходимость JSON → SQLite → JSON."""
        # Исходные данные
        original = {
            "entities": {
                "кошка": {
                    "id": 1001,
                    "kind": "entity",
                    "description": "хищное животное",
                    "animated": True,
                    "synonyms": ["киска"]
                }
            },
            "synapses": [
                {"source": 1001, "target": 1002, "rel": "IS_A", "weight": 100}
            ],
            "boxes": {},
            "triggers": [],
            "publicity": {}
        }
        
        # Импорт
        self.store.import_from_json(original)
        
        # Экспорт
        exported = self.store.export_to_json()
        
        # Проверка
        self.assertIn("кошка", exported["entities"])
        self.assertEqual(exported["entities"]["кошка"]["id"], 1001)
        self.assertEqual(len(exported["synapses"]), 1)

    def test_real_base_roundtrip_is_lossless(self):
        """Реальная база: JSON -> SQLite -> JSON без потерь полей и порядка."""
        import json
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        base_path = os.path.join(root, "data", "lipid_base.json")
        with open(base_path, encoding="utf-8") as handle:
            original = json.load(handle)

        self.store.import_from_json(original)
        exported = self.store.export_to_json()
        self.assertEqual(list(original.keys()), list(exported.keys()))
        self.assertEqual(original, exported)


class TestStoreTransaction(unittest.TestCase):
    """Тесты транзакций."""
    
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.store = create_store(self.tmp.name)
    
    def tearDown(self):
        self.store.close()
        os.unlink(self.tmp.name)
    
    def test_transaction_rollback(self):
        """Откат транзакции при ошибке."""
        try:
            with self.store.transaction():
                self.store.add_entity("кошка", {})
                raise ValueError("Ошибка для теста")
        except ValueError:
            pass
        
        # Сущность не должна быть добавлена
        ids = self.store.find("кошка")
        self.assertEqual(len(ids), 0)

    def test_replace_all_rollback_keeps_previous_base(self):
        """Слияние всей партии атомарно: сбой на середине не меняет базу."""
        original = {
            "entities": {"кошка": {"id": 1001}},
            "synapses": [],
            "boxes": {},
            "triggers": [],
            "publicity": {},
        }
        self.store.import_from_json(original)

        from unittest import mock
        with mock.patch.object(self.store, "_insert_document",
                               side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                self.store.replace_all({
                    "entities": {"кот": {"id": 2002}},
                    "synapses": [],
                })

        exported = self.store.export_to_json()
        self.assertIn("кошка", exported["entities"])
        self.assertNotIn("кот", exported["entities"])


class TestStoreScale(unittest.TestCase):
    """Тесты масштаба."""
    
    def test_bulk_insert(self):
        """Пакетная вставка."""
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        store = create_store(tmp.name)
        
        import time
        n = 1000
        
        start = time.perf_counter()
        for i in range(n):
            store.add_entity(f"слово_{i}", {"description": f"описание {i}"})
        elapsed = time.perf_counter() - start
        
        # Должно быть быстро (индексы работают)
        self.assertLess(elapsed, 5.0, f"Вставка {n} сущностей заняла {elapsed:.2f}с")
        
        store.close()
        os.unlink(tmp.name)
    
    def test_bulk_find(self):
        """Пакетный поиск."""
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        store = create_store(tmp.name)
        
        # Вставляем сущности
        n = 1000
        for i in range(n):
            store.add_entity(f"слово_{i}", {})
        
        import time
        start = time.perf_counter()
        for i in range(n):
            store.find(f"слово_{i}")
        elapsed = time.perf_counter() - start
        
        # Поиск должен быть быстрым (индекс по word)
        self.assertLess(elapsed, 1.0, f"Поиск {n} слов занял {elapsed:.2f}с")
        
        store.close()
        os.unlink(tmp.name)


if __name__ == "__main__":
    unittest.main()
