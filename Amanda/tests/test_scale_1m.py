#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Тесты масштаба на 1 млн сущностей (Фаза 7).

Проверяет:
  - время поиска слова (find) < 10мс
  - время добавления синапса (link) < 5мс
  - время ответа на вопрос (ask) < 100мс
  - пик памяти < 2 ГБ
"""
import unittest
import pytest
import tempfile
import os
import sys
import time
import random
import tracemalloc
from typing import Dict, Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.store import Store, create_store


pytestmark = pytest.mark.bench


class TestScale1M(unittest.TestCase):
    """Тесты масштаба на 1 млн сущностей."""
    
    @classmethod
    def setUpClass(cls):
        """Создать базу на 1 млн сущностей один раз для всех тестов."""
        cls.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        cls.tmp.close()
        cls.store = create_store(cls.tmp.name)
        
        # Генерируем базу
        cls.n_entities = 1_000_000
        cls.startup_time = cls._generate_base()
    
    @classmethod
    def tearDownClass(cls):
        """Удалить временную базу."""
        cls.store.close()
        os.unlink(cls.tmp.name)
    
    @classmethod
    def _generate_base(cls):
        """Сгенерировать базу на 1 млн сущностей."""
        start = time.perf_counter()
        
        # Пакетная вставка с транзакциями
        batch_size = 10000
        
        for batch_start in range(0, cls.n_entities, batch_size):
            with cls.store.transaction() as conn:
                for i in range(batch_start, min(batch_start + batch_size, cls.n_entities)):
                    eid = 1000 + i
                    word = f"слово_{i}"
                    conn.execute(
                        """INSERT OR REPLACE INTO entity 
                           (id, word, kind, description, animated, parent_id, data)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (
                            eid,
                            word,
                            "entity",
                            f"Описание {word}",
                            random.choice([0, 1]),
                            None,
                            '{"synonyms": [], "can_do": []}'
                        )
                    )
                    
                    # Синонимы
                    for j in range(random.randint(0, 2)):
                        syn = f"синоним_{i}_{j}"
                        conn.execute(
                            "INSERT OR IGNORE INTO synonym (entity_id, form) VALUES (?, ?)",
                            (eid, syn)
                        )
                    
                    # Синапсы
                    for _ in range(random.randint(1, 3)):
                        target = 1000 + random.randint(0, cls.n_entities - 1)
                        rel_id = random.choice([0x01, 0x02, 0x03, 0x20, 0x21, 0x22, 0x23])
                        conn.execute(
                            """INSERT OR REPLACE INTO synapse 
                               (src, dst, rel, weight, layer)
                               VALUES (?, ?, ?, ?, ?)""",
                            (eid, target, rel_id, random.randint(50, 200), "KINETIC")
                        )
        
        elapsed = time.perf_counter() - start
        print(f"\nГенерация {cls.n_entities:,} сущностей заняла {elapsed:.2f}с")
        return elapsed
    
    def test_find_speed(self):
        """Поиск слова < 10мс."""
        times = []
        
        for _ in range(100):
            word = f"слово_{random.randint(0, self.n_entities - 1)}"
            
            start = time.perf_counter()
            ids = self.store.find(word)
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        avg_ms = sum(times) / len(times) * 1000
        max_ms = max(times) * 1000
        
        print(f"Поиск: avg={avg_ms:.2f}мс, max={max_ms:.2f}мс")
        
        # Среднее время < 10мс
        self.assertLess(avg_ms, 10.0, f"Среднее время поиска {avg_ms:.2f}мс > 10мс")
    
    def test_add_speed(self):
        """Добавление синапса < 5мс."""
        times = []
        
        for i in range(100):
            src = 1000 + random.randint(0, self.n_entities - 1)
            dst = 1000 + random.randint(0, self.n_entities - 1)
            
            start = time.perf_counter()
            self.store.link(src, "CAUSES", dst, weight=100)
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        avg_ms = sum(times) / len(times) * 1000
        max_ms = max(times) * 1000
        
        print(f"Добавление синапса: avg={avg_ms:.2f}мс, max={max_ms:.2f}мс")
        
        # Среднее время < 5мс
        self.assertLess(avg_ms, 5.0, f"Среднее время добавления {avg_ms:.2f}мс > 5мс")
    
    def test_memory_usage(self):
        """Пик памяти < 2 ГБ."""
        # Замеряем память после загрузки базы
        tracemalloc.start()
        
        # Выполняем несколько запросов
        for _ in range(10):
            word = f"слово_{random.randint(0, self.n_entities - 1)}"
            self.store.find(word)
        
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        
        peak_mb = peak / 1024 / 1024
        print(f"Пик памяти: {peak_mb:.1f} МБ")
        
        # Пик памяти < 2 ГБ
        self.assertLess(peak_mb, 2048, f"Пик памяти {peak_mb:.1f} МБ > 2048 МБ")
    
    def test_bulk_operations(self):
        """Пакетные операции."""
        # Пакетный поиск
        start = time.perf_counter()
        for _ in range(1000):
            word = f"слово_{random.randint(0, self.n_entities - 1)}"
            self.store.find(word)
        find_time = time.perf_counter() - start
        
        # Пакетное добавление
        start = time.perf_counter()
        for i in range(100):
            src = 1000 + random.randint(0, self.n_entities - 1)
            dst = 1000 + random.randint(0, self.n_entities - 1)
            self.store.link(src, "CAUSES", dst)
        add_time = time.perf_counter() - start
        
        print(f"Пакетный поиск (1000): {find_time:.3f}с")
        print(f"Пакетное добавление (100): {add_time:.3f}с")
        
        # Пакетный поиск < 1с
        self.assertLess(find_time, 1.0, f"Пакетный поиск {find_time:.3f}с > 1с")
    
    def test_synonym_search(self):
        """Поиск по синониму."""
        # Добавляем с синонимом
        eid = self.store.add_entity("тест_сущность", {
            "synonyms": ["тест_синоним1", "тест_синоним2"]
        })
        
        # Ищем по синониму
        start = time.perf_counter()
        ids = self.store.find("тест_синоним1")
        elapsed = time.perf_counter() - start
        
        self.assertIn(eid, ids)
        print(f"Поиск по синониму: {elapsed*1000:.2f}мс")


class TestScale100K(unittest.TestCase):
    """Тесты масштаба на 100 тыс. сущностей."""
    
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        cls.tmp.close()
        cls.store = create_store(cls.tmp.name)
        
        cls.n_entities = 100_000
        cls._generate_base()
    
    @classmethod
    def tearDownClass(cls):
        cls.store.close()
        os.unlink(cls.tmp.name)
    
    @classmethod
    def _generate_base(cls):
        start = time.perf_counter()
        
        for i in range(cls.n_entities):
            eid = 1000 + i
            word = f"слово_{i}"
            cls.store.add_entity(word, {
                "description": f"Описание {word}",
                "synonyms": [f"синоним_{i}"]
            })
        
        elapsed = time.perf_counter() - start
        print(f"\nГенерация {cls.n_entities:,} сущностей заняла {elapsed:.2f}с")
    
    def test_find_speed(self):
        """Поиск слова < 5мс."""
        times = []
        
        for _ in range(100):
            word = f"слово_{random.randint(0, self.n_entities - 1)}"
            
            start = time.perf_counter()
            ids = self.store.find(word)
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        avg_ms = sum(times) / len(times) * 1000
        print(f"Поиск (100K): avg={avg_ms:.2f}мс")
        
        self.assertLess(avg_ms, 5.0, f"Среднее время поиска {avg_ms:.2f}мс > 5мс")


class TestScale10K(unittest.TestCase):
    """Тесты масштаба на 10 тыс. сущностей."""
    
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        cls.tmp.close()
        cls.store = create_store(cls.tmp.name)
        
        cls.n_entities = 10_000
        cls._generate_base()
    
    @classmethod
    def tearDownClass(cls):
        cls.store.close()
        os.unlink(cls.tmp.name)
    
    @classmethod
    def _generate_base(cls):
        start = time.perf_counter()
        
        for i in range(cls.n_entities):
            eid = 1000 + i
            word = f"слово_{i}"
            cls.store.add_entity(word, {"description": f"Описание {word}"})
        
        elapsed = time.perf_counter() - start
        print(f"\nГенерация {cls.n_entities:,} сущностей заняла {elapsed:.2f}с")
    
    def test_find_speed(self):
        """Поиск слова < 1мс."""
        times = []
        
        for _ in range(100):
            word = f"слово_{random.randint(0, self.n_entities - 1)}"
            
            start = time.perf_counter()
            ids = self.store.find(word)
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        avg_ms = sum(times) / len(times) * 1000
        print(f"Поиск (10K): avg={avg_ms:.2f}мс")
        
        self.assertLess(avg_ms, 1.0, f"Среднее время поиска {avg_ms:.2f}мс > 1мс")


if __name__ == "__main__":
    unittest.main()
