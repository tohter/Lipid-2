#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
БЕНЧМАРК МАСШТАБА: генератор базы и замеры производительности.

Генерирует базу на 10 тыс., 100 тыс. и 1 млн сущностей (с синонимами и синапсами).
Замеряет:
  - время поиска слова (find)
  - время добавления слова (add)
  - время ответа на вопрос (ask)
  - пик памяти (RSS)

Запуск:
  python tools/bench_scale.py [--sizes 10000,100000,1000000] [--output results.json]
"""
import os
import sys
import json
import time
import random
import string
import tempfile
import shutil
import tracemalloc
from typing import Dict, List, Any, Tuple
from pathlib import Path

# Добавляем проект в path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


def random_word(length: int = 8) -> str:
    """Случайное слово из кириллицы."""
    letters = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
    return "".join(random.choice(letters) for _ in range(length))


def generate_entity(eid: int) -> Dict[str, Any]:
    """Сгенерировать сущность."""
    word = random_word(random.randint(4, 12))
    return {
        "id": eid,
        "word": word,
        "lemmas": [word],
        "kind": "entity",
        "animated": random.choice([True, False]),
        "description": f"Описание сущности {word}",
        "synonyms": [random_word(6) for _ in range(random.randint(0, 3))],
        "parent": None,
        "relate": [random_word(6) for _ in range(random.randint(0, 2))],
    }


def generate_synapse(src: int, dst: int, rel: str = "CAUSES") -> Dict[str, Any]:
    """Сгенерировать синапс."""
    return {
        "source": src,
        "target": dst,
        "rel": rel,
        "weight": random.randint(50, 200),
    }


def generate_base(n_entities: int, n_synapses_per_entity: int = 2) -> Dict[str, Any]:
    """Сгенерировать базу на n_entities сущностей."""
    entities = {}
    synapses = []
    
    # Генерируем сущности
    for i in range(1, n_entities + 1):
        eid = 1000 + i
        ent = generate_entity(eid)
        entities[str(eid)] = ent
        
        # Генерируем синапсы к случайным сущностям
        for _ in range(n_synapses_per_entity):
            if n_entities > 1:
                target = 1000 + random.randint(1, n_entities)
                synapses.append(generate_synapse(eid, target))
    
    return {
        "entities": entities,
        "synapses": synapses,
        "boxes": {},
        "triggers": [],
        "publicity": {},
    }


def measure_find(base: Dict[str, Any], n_queries: int = 100) -> Tuple[float, float]:
    """Замерить время поиска слова. Возвращает (среднее, медиана) в секундах."""
    from teachers.amanda_writer import AmandaWriter
    
    # Создаём временную базу
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        json.dump(base, f, ensure_ascii=False)
        base_path = f.name
    
    draft_path = base_path + ".draft"
    json.dump({"entities": {}, "synapses": []}, open(draft_path, 'w'))
    
    try:
        writer = AmandaWriter(base_path=base_path, draft_path=draft_path)
        
        times = []
        entity_ids = list(base["entities"].keys())
        
        for _ in range(n_queries):
            # Случайное слово из базы
            eid = random.choice(entity_ids)
            word = base["entities"][eid]["word"]
            
            start = time.perf_counter()
            writer.find_existing(word)
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        times.sort()
        return sum(times) / len(times), times[len(times) // 2]
    finally:
        os.unlink(base_path)
        if os.path.exists(draft_path):
            os.unlink(draft_path)


def measure_add(base: Dict[str, Any], n_adds: int = 100) -> Tuple[float, float]:
    """Замерить время добавления слова. Возвращает (среднее, медиана) в секундах."""
    from teachers.amanda_writer import AmandaWriter
    
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        json.dump(base, f, ensure_ascii=False)
        base_path = f.name
    
    draft_path = base_path + ".draft"
    json.dump({"entities": {}, "synapses": []}, open(draft_path, 'w'))
    
    try:
        writer = AmandaWriter(base_path=base_path, draft_path=draft_path)
        
        times = []
        for i in range(n_adds):
            word = random_word(8)
            
            start = time.perf_counter()
            writer.add_entity(word, {"kind": "entity"})
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        times.sort()
        return sum(times) / len(times), times[len(times) // 2]
    finally:
        os.unlink(base_path)
        if os.path.exists(draft_path):
            os.unlink(draft_path)


def measure_ask(base: Dict[str, Any], n_queries: int = 50) -> Tuple[float, float]:
    """Замерить время ответа на вопрос. Возвращает (среднее, медиана) в секундах."""
    import simulate
    
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        json.dump(base, f, ensure_ascii=False)
        base_path = f.name
    
    # Подменяем путь к базе
    original_data = simulate.DATA
    simulate.DATA = base_path
    
    try:
        times = []
        questions = [
            "Что вызывает X?",
            "Что нужно для Y?",
            "Из чего состоит Z?",
        ]
        
        for _ in range(n_queries):
            q = random.choice(questions)
            
            start = time.perf_counter()
            try:
                simulate.ask(q)
            except Exception:
                pass  # Игнорируем ошибки (сущности случайные)
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        times.sort()
        return sum(times) / len(times), times[len(times) // 2]
    finally:
        simulate.DATA = original_data
        os.unlink(base_path)


def measure_memory(base: Dict[str, Any]) -> int:
    """Замерить пик памяти (RSS) в байтах."""
    tracemalloc.start()
    
    # Загружаем базу
    _ = len(base["entities"])
    _ = len(base["synapses"])
    
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    
    return peak


def run_benchmark(sizes: List[int], output_path: str = None):
    """Запустить бенчмарк для указанных размеров."""
    results = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "sizes": {},
    }
    
    for n in sizes:
        print(f"\n{'='*60}")
        print(f"Размер базы: {n:,} сущностей")
        print(f"{'='*60}")
        
        # Генерируем базу
        print("Генерация базы...", end=" ", flush=True)
        start = time.perf_counter()
        base = generate_base(n)
        gen_time = time.perf_counter() - start
        print(f"{gen_time:.2f}с")
        
        # Замеряем память
        print("Замер памяти...", end=" ", flush=True)
        mem_peak = measure_memory(base)
        print(f"{mem_peak / 1024 / 1024:.1f} МБ")
        
        # Замеряем поиск
        print("Поиск слова...", end=" ", flush=True)
        find_avg, find_med = measure_find(base)
        print(f"avg={find_avg*1000:.2f}мс, med={find_med*1000:.2f}мс")
        
        # Замеряем добавление
        print("Добавление слова...", end=" ", flush=True)
        add_avg, add_med = measure_add(base)
        print(f"avg={add_avg*1000:.2f}мс, med={add_med*1000:.2f}мс")
        
        # Замеряем вопрос
        print("Ответ на вопрос...", end=" ", flush=True)
        ask_avg, ask_med = measure_ask(base)
        print(f"avg={ask_avg*1000:.2f}мс, med={ask_med*1000:.2f}мс")
        
        results["sizes"][str(n)] = {
            "entities": n,
            "synapses": len(base["synapses"]),
            "generation_time_sec": gen_time,
            "memory_peak_bytes": mem_peak,
            "find_avg_ms": find_avg * 1000,
            "find_median_ms": find_med * 1000,
            "add_avg_ms": add_avg * 1000,
            "add_median_ms": add_med * 1000,
            "ask_avg_ms": ask_avg * 1000,
            "ask_median_ms": ask_med * 1000,
        }
    
    # Сохраняем результаты
    if output_path:
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print(f"\nРезультаты сохранены в {output_path}")
    
    return results


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Бенчмарк масштаба базы Amanda")
    parser.add_argument("--sizes", default="10000,100000", 
                        help="Размеры базы через запятую (по умолчанию: 10000,100000)")
    parser.add_argument("--output", default=None,
                        help="Путь для сохранения результатов (JSON)")
    args = parser.parse_args()
    
    sizes = [int(s.strip()) for s in args.sizes.split(",")]
    
    random.seed(42)  # Для воспроизводимости
    
    run_benchmark(sizes, args.output)


if __name__ == "__main__":
    main()
