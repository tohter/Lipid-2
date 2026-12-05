#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
STORE: хранилище базы Amanda на SQLite.

Интерфейс Store — узкий контракт для работы с базой:
  - find(word) → список entity_id (для многозначных слов)
  - add_entity(...) → entity_id
  - add_synonym(entity_id, form)
  - link(src, rel, dst, weight)
  - neighbors(id, rel, depth, limit)
  - транзакции

Никаких методов вида «верни все слова» — только точечные запросы.
"""
import os
import sqlite3
import json
from typing import Dict, List, Optional, Tuple, Any, Set
from contextlib import contextmanager
from dataclasses import dataclass

from engine.relations import REGISTRY


@dataclass
class EntityCard:
    """Карточка сущности из базы."""
    id: int
    word: str
    kind: str = "entity"
    description: str = ""
    animated: bool = False
    synonyms: List[str] = None
    parent_id: Optional[int] = None
    relate: List[int] = None
    can_do: List[int] = None
    properties: List[Any] = None
    
    def __post_init__(self):
        if self.synonyms is None:
            self.synonyms = []
        if self.relate is None:
            self.relate = []
        if self.can_do is None:
            self.can_do = []
        if self.properties is None:
            self.properties = []


class Store:
    """Хранилище базы Amanda на SQLite."""
    
    def __init__(self, path: str):
        self.path = path
        self._conn: Optional[sqlite3.Connection] = None
        self._ensure_schema()
    
    def _connect(self) -> sqlite3.Connection:
        """Открыть соединение."""
        if self._conn is None:
            self._conn = sqlite3.connect(self.path)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
        return self._conn
    
    def _ensure_schema(self):
        """Создать схему если её нет."""
        conn = self._connect()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS entity (
                id INTEGER PRIMARY KEY,
                word TEXT NOT NULL,
                kind TEXT DEFAULT 'entity',
                description TEXT DEFAULT '',
                animated INTEGER DEFAULT 0,
                parent_id INTEGER,
                data JSON DEFAULT '{}'
            );
            
            CREATE TABLE IF NOT EXISTS synonym (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entity_id INTEGER NOT NULL,
                form TEXT NOT NULL,
                UNIQUE(entity_id, form)
            );
            
            CREATE TABLE IF NOT EXISTS synapse (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                src INTEGER NOT NULL,
                dst INTEGER NOT NULL,
                rel INTEGER NOT NULL,
                weight INTEGER DEFAULT 100,
                layer TEXT DEFAULT 'KINETIC',
                UNIQUE(src, dst, rel)
            );
            
            CREATE TABLE IF NOT EXISTS box (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                kind TEXT DEFAULT 'box',
                data JSON DEFAULT '{}'
            );
            
            CREATE TABLE IF NOT EXISTS trigger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT NOT NULL,
                box_id INTEGER NOT NULL
            );
            
            CREATE TABLE IF NOT EXISTS publicity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                prefixes JSON DEFAULT '[]'
            );
            
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value JSON
            );
            
            CREATE INDEX IF NOT EXISTS idx_entity_word ON entity(word);
            CREATE INDEX IF NOT EXISTS idx_synonym_form ON synonym(form);
            CREATE INDEX IF NOT EXISTS idx_synapse_src ON synapse(src, rel);
            CREATE INDEX IF NOT EXISTS idx_synapse_dst ON synapse(dst, rel);
            CREATE INDEX IF NOT EXISTS idx_trigger_word ON trigger(word);
        """)
        conn.commit()
    
    def close(self):
        """Закрыть соединение."""
        if self._conn:
            self._conn.close()
            self._conn = None
    
    @contextmanager
    def transaction(self):
        """Контекст транзакции."""
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    
    # ── Счётчик ID ──
    
    def _next_id(self) -> int:
        """Получить следующий свободный ID."""
        conn = self._connect()
        row = conn.execute(
            "SELECT value FROM meta WHERE key = 'next_entity_id'"
        ).fetchone()
        if row:
            # value может быть int или str (JSON)
            val = row["value"]
            if isinstance(val, int):
                next_id = val
            else:
                next_id = json.loads(val)
        else:
            next_id = 1000
        
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            ("next_entity_id", str(next_id + 1))
        )
        return next_id
    
    # ── Сущности ──
    
    def find(self, word: str) -> List[int]:
        """Найти entity_id по слову (лемме или синониму).
        
        Возвращает список ID (может быть несколько для омонимов).
        """
        conn = self._connect()
        word_lower = word.strip().lower()
        
        # Прямой поиск по word
        rows = conn.execute(
            "SELECT id FROM entity WHERE word = ?", (word_lower,)
        ).fetchall()
        ids = [r["id"] for r in rows]
        
        # Поиск по синонимам
        rows = conn.execute(
            "SELECT entity_id FROM synonym WHERE form = ?", (word_lower,)
        ).fetchall()
        ids.extend(r["entity_id"] for r in rows)
        
        return list(set(ids))
    
    def get_entity(self, entity_id: int) -> Optional[EntityCard]:
        """Получить карточку сущности по ID."""
        conn = self._connect()
        row = conn.execute(
            "SELECT * FROM entity WHERE id = ?", (entity_id,)
        ).fetchone()
        
        if not row:
            return None
        
        # Загрузить синонимы
        syn_rows = conn.execute(
            "SELECT form FROM synonym WHERE entity_id = ?", (entity_id,)
        ).fetchall()
        synonyms = [r["form"] for r in syn_rows]
        
        data = json.loads(row["data"]) if row["data"] else {}
        
        return EntityCard(
            id=row["id"],
            word=row["word"],
            kind=row["kind"],
            description=row["description"],
            animated=bool(row["animated"]),
            synonyms=synonyms,
            parent_id=row["parent_id"],
            relate=data.get("relate", []),
            can_do=data.get("can_do", []),
            properties=data.get("properties", [])
        )
    
    def add_entity(self, word: str, card: Dict[str, Any] = None) -> int:
        """Добавить сущность. Возвращает entity_id."""
        if card is None:
            card = {}
        
        conn = self._connect()
        entity_id = card.get("id") or self._next_id()
        
        conn.execute(
            """INSERT OR REPLACE INTO entity 
               (id, word, kind, description, animated, parent_id, data)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                entity_id,
                word.strip().lower(),
                card.get("kind", "entity"),
                card.get("description", ""),
                1 if card.get("animated") else 0,
                card.get("parent"),
                json.dumps(card, ensure_ascii=False)
            )
        )
        
        # Синонимы
        for syn in card.get("synonyms", []):
            self._add_synonym_internal(conn, entity_id, syn)
        
        return entity_id
    
    def _add_synonym_internal(self, conn, entity_id: int, form: str):
        """Добавить синоним (внутренний, без коммита)."""
        conn.execute(
            "INSERT OR IGNORE INTO synonym (entity_id, form) VALUES (?, ?)",
            (entity_id, form.strip().lower())
        )
    
    def add_synonym(self, entity_id: int, form: str):
        """Добавить синоним к сущности."""
        conn = self._connect()
        self._add_synonym_internal(conn, entity_id, form)
        conn.commit()
    
    # ── Синапсы ──
    
    def link(self, src: int, rel: str, dst: int, weight: int = 100,
             layer: str = "KINETIC"):
        """Добавить синапс (связь) между сущностями."""
        rel_id = REGISTRY.get_id(rel)
        if rel_id is None:
            raise ValueError(f"Неизвестное отношение: {rel}")
        
        conn = self._connect()
        conn.execute(
            """INSERT OR REPLACE INTO synapse 
               (src, dst, rel, weight, layer)
               VALUES (?, ?, ?, ?, ?)""",
            (src, dst, rel_id, weight, layer)
        )
        conn.commit()
    
    def neighbors(self, entity_id: int, rel: str = None, 
                  depth: int = 1, limit: int = 100) -> List[Tuple[int, int, int]]:
        """Получить соседей сущности.
        
        Возвращает список (target_id, rel_id, weight).
        """
        conn = self._connect()
        
        if rel:
            rel_id = REGISTRY.get_id(rel)
            if rel_id is None:
                return []
            rows = conn.execute(
                """SELECT dst as target_id, rel, weight 
                   FROM synapse WHERE src = ? AND rel = ?
                   LIMIT ?""",
                (entity_id, rel_id, limit)
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT dst as target_id, rel, weight 
                   FROM synapse WHERE src = ?
                   LIMIT ?""",
                (entity_id, limit)
            ).fetchall()
        
        return [(r["target_id"], r["rel"], r["weight"]) for r in rows]
    
    def incoming(self, entity_id: int, rel: str = None,
                 limit: int = 100) -> List[Tuple[int, int, int]]:
        """Получить входящие связи сущности."""
        conn = self._connect()
        
        if rel:
            rel_id = REGISTRY.get_id(rel)
            if rel_id is None:
                return []
            rows = conn.execute(
                """SELECT src as target_id, rel, weight 
                   FROM synapse WHERE dst = ? AND rel = ?
                   LIMIT ?""",
                (entity_id, rel_id, limit)
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT src as target_id, rel, weight 
                   FROM synapse WHERE dst = ?
                   LIMIT ?""",
                (entity_id, limit)
            ).fetchall()
        
        return [(r["target_id"], r["rel"], r["weight"]) for r in rows]
    
    # ── Ящики ──
    
    def get_box(self, name: str) -> Optional[Dict]:
        """Получить ящик по имени."""
        conn = self._connect()
        row = conn.execute(
            "SELECT * FROM box WHERE name = ?", (name,)
        ).fetchone()
        
        if not row:
            return None
        
        data = json.loads(row["data"]) if row["data"] else {}
        return {
            "id": row["id"],
            "name": row["name"],
            "kind": row["kind"],
            **data
        }
    
    def set_box(self, name: str, data: Dict):
        """Сохранить ящик."""
        conn = self._connect()
        conn.execute(
            """INSERT OR REPLACE INTO box (id, name, kind, data)
               VALUES (?, ?, ?, ?)""",
            (
                data.get("id", hash(name) % 10000),
                name,
                data.get("kind", "box"),
                json.dumps(data, ensure_ascii=False)
            )
        )
        conn.commit()
    
    # ── Триггеры ──
    
    def add_trigger(self, word: str, box_id: int):
        """Добавить триггер."""
        conn = self._connect()
        conn.execute(
            "INSERT OR REPLACE INTO trigger (word, box_id) VALUES (?, ?)",
            (word.strip().lower(), box_id)
        )
        conn.commit()
    
    def get_triggers(self, word: str) -> List[int]:
        """Получить box_id для слова."""
        conn = self._connect()
        rows = conn.execute(
            "SELECT box_id FROM trigger WHERE word = ?",
            (word.strip().lower(),)
        ).fetchall()
        return [r["box_id"] for r in rows]
    
    # ── Публичность ──
    
    def set_publicity(self, name: str, prefixes: List[str]):
        """Установить префиксы публичности."""
        conn = self._connect()
        conn.execute(
            """INSERT OR REPLACE INTO publicity (name, prefixes)
               VALUES (?, ?)""",
            (name, json.dumps(prefixes, ensure_ascii=False))
        )
        conn.commit()
    
    def get_publicity(self, name: str) -> List[str]:
        """Получить префиксы публичности."""
        conn = self._connect()
        row = conn.execute(
            "SELECT prefixes FROM publicity WHERE name = ?", (name,)
        ).fetchone()
        
        if not row:
            return []
        return json.loads(row["prefixes"])
    
    # ── Импорт/экспорт JSON ──
    
    def import_from_json(self, data: Dict):
        """Импортировать базу из JSON."""
        with self.transaction() as conn:
            # Сущности
            for word, card in data.get("entities", {}).items():
                entity_id = card.get("id")
                if entity_id:
                    conn.execute(
                        """INSERT OR REPLACE INTO entity 
                           (id, word, kind, description, animated, parent_id, data)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (
                            entity_id,
                            word.strip().lower(),
                            card.get("kind", "entity"),
                            card.get("description", ""),
                            1 if card.get("animated") else 0,
                            card.get("parent"),
                            json.dumps(card, ensure_ascii=False)
                        )
                    )
                    
                    # Синонимы
                    for syn in card.get("synonyms", []):
                        conn.execute(
                            "INSERT OR IGNORE INTO synonym (entity_id, form) VALUES (?, ?)",
                            (entity_id, syn.strip().lower())
                        )
            
            # Синапсы
            for syn in data.get("synapses", []):
                rel_name = syn.get("rel", "CAUSES")
                rel_id = REGISTRY.get_id(rel_name)
                if rel_id is not None:
                    conn.execute(
                        """INSERT OR REPLACE INTO synapse 
                           (src, dst, rel, weight, layer)
                           VALUES (?, ?, ?, ?, ?)""",
                        (
                            syn.get("source"),
                            syn.get("target"),
                            rel_id,
                            syn.get("weight", 100),
                            syn.get("layer", "KINETIC")
                        )
                    )
            
            # Ящики
            for name, box_data in data.get("boxes", {}).items():
                conn.execute(
                    """INSERT OR REPLACE INTO box (id, name, kind, data)
                       VALUES (?, ?, ?, ?)""",
                    (
                        box_data.get("id", hash(name) % 10000),
                        name,
                        box_data.get("kind", "box"),
                        json.dumps(box_data, ensure_ascii=False)
                    )
                )
            
            # Триггеры
            for trigger in data.get("triggers", []):
                conn.execute(
                    "INSERT OR REPLACE INTO trigger (word, box_id) VALUES (?, ?)",
                    (trigger.get("word", "").strip().lower(), trigger.get("box_id"))
                )
            
            # Публичность
            for name, prefixes in data.get("publicity", {}).items():
                conn.execute(
                    """INSERT OR REPLACE INTO publicity (name, prefixes)
                       VALUES (?, ?)""",
                    (name, json.dumps(prefixes, ensure_ascii=False))
                )
    
    def export_to_json(self) -> Dict:
        """Экспортировать базу в JSON."""
        conn = self._connect()
        
        result = {
            "entities": {},
            "synapses": [],
            "boxes": {},
            "triggers": [],
            "publicity": {}
        }
        
        # Сущности
        for row in conn.execute("SELECT * FROM entity").fetchall():
            data = json.loads(row["data"]) if row["data"] else {}
            word = row["word"]
            result["entities"][word] = {
                "id": row["id"],
                "kind": row["kind"],
                "description": row["description"],
                "animated": bool(row["animated"]),
                **data
            }
        
        # Синонимы (добавляем к сущностям)
        for row in conn.execute("SELECT * FROM synonym").fetchall():
            entity_id = row["entity_id"]
            form = row["form"]
            # Найти слово сущности
            ent_row = conn.execute(
                "SELECT word FROM entity WHERE id = ?", (entity_id,)
            ).fetchone()
            if ent_row:
                word = ent_row["word"]
                if word in result["entities"]:
                    if "synonyms" not in result["entities"][word]:
                        result["entities"][word]["synonyms"] = []
                    result["entities"][word]["synonyms"].append(form)
        
        # Синапсы
        for row in conn.execute("SELECT * FROM synapse").fetchall():
            rel_name = REGISTRY.get_name(row["rel"])
            if rel_name:
                result["synapses"].append({
                    "source": row["src"],
                    "target": row["dst"],
                    "rel": rel_name,
                    "weight": row["weight"],
                    "layer": row["layer"]
                })
        
        # Ящики
        for row in conn.execute("SELECT * FROM box").fetchall():
            name = row["name"]
            box_data = json.loads(row["data"]) if row["data"] else {}
            result["boxes"][name] = {
                "id": row["id"],
                "kind": row["kind"],
                **box_data
            }
        
        # Триггеры
        for row in conn.execute("SELECT * FROM trigger").fetchall():
            result["triggers"].append({
                "word": row["word"],
                "box_id": row["box_id"]
            })
        
        # Публичность
        for row in conn.execute("SELECT * FROM publicity").fetchall():
            result["publicity"][row["name"]] = json.loads(row["prefixes"])
        
        return result


def create_store(path: str) -> Store:
    """Создать хранилище."""
    return Store(path)


def migrate_json_to_sqlite(json_path: str, sqlite_path: str):
    """Мигрировать базу из JSON в SQLite."""
    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)
    
    store = create_store(sqlite_path)
    store.import_from_json(data)
    store.close()
