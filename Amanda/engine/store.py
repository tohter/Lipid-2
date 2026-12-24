#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
STORE: хранилище базы Amanda на SQLite — единственный источник правды.

JSON здесь — только канал импорта, экспорта и резервной копии. Рабочее
состояние читают и пишут через Store:
  - `find(word)` → список entity_id (для многозначных слов)
  - `add_entity(...)` → entity_id
  - `add_synonym(entity_id, form)`
  - `link(src, rel, dst, weight)`
  - `neighbors(id, rel, depth, limit)`
  - транзакции

Дополнительно Store хранит:
  - `candidate` — карантин пар из задания 2 (источник, шаблон, доверие,
    число независимых документов, статус);
  - `draft_entity` / `draft_synapse` — черновик учителя до явного слияния.
    Слияние (`replace_all`) выполняется одной транзакцией: либо вся партия
    знаний, либо ничего.

Старые базы SQLite (фаза 3) поддерживаются: недостающие колонки
добавляются при открытии.
"""
import hashlib
import json
import os
import sqlite3
import zlib
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from engine.relations import REGISTRY


SCHEMA_VERSION = 3

# Верхнеуровневые ключи JSON-базы, которые разложены по таблицам.
STANDARD_KEYS = ("entities", "synapses", "boxes", "triggers", "publicity")

# Политика нумерации: новые ID начинаются с младшего свободного.
_FIRST_ENTITY_ID = 1 << 10
# Пространство ID для ящиков, у которых id не задан.
_BOX_ID_SPACE = 10 ** 4


@dataclass
class EntityCard:
    """Карточка сущности из базы."""
    id: int
    word: str
    kind: str = "entity"
    description: str = ""
    animated: bool = False
    synonyms: List[str] = field(default_factory=list)
    parent_id: Optional[Any] = None
    parent: Optional[str] = None
    relate: List[int] = field(default_factory=list)
    can_do: List[int] = field(default_factory=list)
    properties: List[Any] = field(default_factory=list)


def _json_value(value: Any, default: Any) -> Any:
    """Разобрать JSON-значение из SQLite; при ошибке вернуть default."""
    if value is None:
        return default
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


class Store:
    """Хранилище базы Amanda на SQLite."""

    def __init__(self, path: str):
        self.path = path
        self._conn: Optional[sqlite3.Connection] = None
        self._tx_depth = 0
        self._ensure_schema()

    # ── соединение и схема ───────────────────────────────────────────

    def _connect(self) -> sqlite3.Connection:
        """Открыть соединение."""
        if self._conn is None:
            self._conn = sqlite3.connect(self.path, timeout=30)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA busy_timeout=30000")
        return self._conn

    def _ensure_column(self, table: str, column: str, decl: str):
        """Добавить колонку в старую базу (мягкая миграция)."""
        conn = self._connect()
        names = {row["name"] for row in conn.execute(
            "PRAGMA table_info(%s)" % table).fetchall()}
        if column not in names:
            conn.execute("ALTER TABLE %s ADD COLUMN %s %s"
                         % (table, column, decl))
            conn.commit()

    def _ensure_schema(self):
        """Создать схему и дотянуть старые базы до текущей версии."""
        conn = self._connect()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS entity (
                id INTEGER PRIMARY KEY,
                word TEXT NOT NULL,
                word_norm TEXT,
                kind TEXT DEFAULT 'entity',
                description TEXT DEFAULT '',
                animated INTEGER DEFAULT 0,
                parent_id INTEGER,
                parent TEXT,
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
                rel_name TEXT,
                weight INTEGER DEFAULT 100,
                layer TEXT,
                modality TEXT,
                data JSON DEFAULT '{}',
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
                word TEXT,
                box_id INTEGER,
                data JSON DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS publicity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                prefixes JSON DEFAULT '[]',
                data JSON DEFAULT '[]'
            );

            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value JSON
            );

            CREATE TABLE IF NOT EXISTS candidate (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                child TEXT NOT NULL,
                parent TEXT NOT NULL,
                source TEXT DEFAULT '',
                pattern TEXT DEFAULT '',
                documents INTEGER DEFAULT 1,
                trust REAL DEFAULT 0,
                status TEXT DEFAULT 'quarantine',
                provenance JSON DEFAULT '{}',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(child, parent, source, pattern)
            );

            CREATE TABLE IF NOT EXISTS candidate_edge (
                -- Кандидат-СВЯЗЬ (фаза 3 задания 3). В отличие от `candidate`
                -- (пара «вид—класс» из задания 2), это любая связь: субъект,
                -- отношение, объект. Уникальность — по нормализованному ключу:
                -- повтор не растёт числом строк, а поднимает счётчики.
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                child TEXT NOT NULL,
                rel TEXT NOT NULL,
                parent TEXT NOT NULL,
                polarity INTEGER DEFAULT 1,
                world TEXT DEFAULT 'real',
                modality TEXT DEFAULT 'must',
                conditions JSON DEFAULT '[]',
                kind TEXT DEFAULT 'unknown',
                status TEXT DEFAULT 'quarantine',
                by_analogy INTEGER DEFAULT 0,
                derived INTEGER DEFAULT 0,
                figurative INTEGER DEFAULT 0,
                sources JSON DEFAULT '[]',
                n_documents INTEGER DEFAULT 0,
                n_patterns INTEGER DEFAULT 0,
                trust REAL DEFAULT 0,
                first_seen TEXT DEFAULT CURRENT_TIMESTAMP,
                last_seen TEXT DEFAULT CURRENT_TIMESTAMP,
                key TEXT NOT NULL,
                UNIQUE(key)
            );

            CREATE TABLE IF NOT EXISTS episode (
                -- Журнал эпизодов (фаза 3, п. 4). Только приёмник: роли и
                -- события здесь НЕ извлекаются, движок таблицу не читает.
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document TEXT DEFAULT '',
                ordinal INTEGER DEFAULT 0,
                text TEXT NOT NULL,
                labels JSON DEFAULT '{}',
                source TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(document, ordinal, text)
            );

            CREATE TABLE IF NOT EXISTS draft_entity (
                draft_id TEXT NOT NULL,
                word TEXT NOT NULL,
                data JSON NOT NULL,
                PRIMARY KEY (draft_id, word)
            );

            CREATE TABLE IF NOT EXISTS draft_synapse (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                draft_id TEXT NOT NULL,
                src INTEGER,
                dst INTEGER,
                rel TEXT,
                weight INTEGER DEFAULT 255,
                layer TEXT,
                modality TEXT,
                data JSON DEFAULT '{}',
                UNIQUE(draft_id, src, dst, rel)
            );

            CREATE INDEX IF NOT EXISTS idx_entity_word ON entity(word);
            CREATE INDEX IF NOT EXISTS idx_synonym_form ON synonym(form);
            CREATE INDEX IF NOT EXISTS idx_synapse_src ON synapse(src, rel);
            CREATE INDEX IF NOT EXISTS idx_synapse_dst ON synapse(dst, rel);
            CREATE INDEX IF NOT EXISTS idx_trigger_word ON trigger(word);
            CREATE INDEX IF NOT EXISTS idx_candidate_status ON candidate(status);
            CREATE INDEX IF NOT EXISTS idx_candidate_child ON candidate(child);
            CREATE INDEX IF NOT EXISTS idx_edge_status ON candidate_edge(status);
            CREATE INDEX IF NOT EXISTS idx_edge_child ON candidate_edge(child);
            CREATE INDEX IF NOT EXISTS idx_edge_last_seen
                ON candidate_edge(last_seen);
            CREATE INDEX IF NOT EXISTS idx_episode_document
                ON episode(document, ordinal);
        """)
        # Мягкая миграция старых баз фазы 3.
        self._ensure_column("entity", "word_norm", "TEXT")
        self._ensure_column("entity", "parent", "TEXT")
        self._ensure_column("synapse", "rel_name", "TEXT")
        self._ensure_column("synapse", "modality", "TEXT")
        self._ensure_column("synapse", "data", "JSON DEFAULT '{}'")
        self._ensure_column("draft_synapse", "data", "JSON DEFAULT '{}'")
        self._ensure_column("trigger", "data", "JSON DEFAULT '{}'")
        self._ensure_column("publicity", "data", "JSON DEFAULT '[]'")
        conn.execute(
            "UPDATE entity SET word_norm = LOWER(word) "
            "WHERE word_norm IS NULL OR word_norm = ''")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_entity_word_norm "
            "ON entity(word_norm)")
        # Версию схемы пишем ТОЛЬКО при изменении. `INSERT OR REPLACE` без
        # проверки делает commit при каждом открытии: файл базы переписывается
        # (ненужный счётчик изменений в заголовке SQLite), и хэш эталона
        # `data/lipid_base.db` перестаёт совпадать — любой прогон тестов
        # выглядит как порча неприкосновенного (задание 5, класс K).
        row = conn.execute(
            "SELECT value FROM meta WHERE key = ?",
            ("schema_version",)).fetchone()
        current = _json_value(row["value"], None) if row else None
        if current != SCHEMA_VERSION:
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                ("schema_version", str(SCHEMA_VERSION)))
            conn.commit()
        elif conn.in_transaction:
            conn.commit()

    def close(self):
        """Закрыть соединение."""
        if self._conn:
            self._conn.close()
            self._conn = None

    def _commit(self):
        """Закоммитить, если мы не внутри внешней транзакции."""
        if self._tx_depth == 0:
            self._connect().commit()

    @contextmanager
    def transaction(self):
        """Контекст транзакции (вложенные вызовы участвуют во внешней)."""
        conn = self._connect()
        self._tx_depth += 1
        try:
            yield conn
        except Exception:
            self._tx_depth -= 1
            conn.rollback()
            raise
        else:
            self._tx_depth -= 1
            if self._tx_depth == 0:
                conn.commit()

    # ── Метаданные ───────────────────────────────────────────────────

    def meta_get(self, key: str, default: Any = None) -> Any:
        """Прочитать значение из meta."""
        row = self._connect().execute(
            "SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        if not row:
            return default
        return _json_value(row["value"], default)

    def meta_set(self, key: str, value: Any):
        """Записать значение в meta."""
        self._connect().execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            (key, json.dumps(value, ensure_ascii=False)))
        self._commit()

    def _meta_set_conn(self, conn, key: str, value: Any):
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            (key, json.dumps(value, ensure_ascii=False)))

    # ── Счётчик ID ───────────────────────────────────────────────────

    def _next_id(self) -> int:
        """Получить следующий свободный ID."""
        conn = self._connect()
        next_id = self.meta_get("next_entity_id", _FIRST_ENTITY_ID)
        try:
            next_id = int(next_id)
        except (TypeError, ValueError):
            next_id = _FIRST_ENTITY_ID
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            ("next_entity_id", json.dumps(next_id + 1)))
        return next_id

    def _bump_next_id(self, used: int):
        """Поднять счётчик, чтобы новые ID не сталкивались с импортом."""
        current = self.meta_get("next_entity_id", _FIRST_ENTITY_ID)
        try:
            current = int(current)
        except (TypeError, ValueError):
            current = _FIRST_ENTITY_ID
        if used >= current:
            self._meta_set_conn(self._connect(), "next_entity_id", used + 1)

    # ── Сущности ─────────────────────────────────────────────────────

    def find(self, word: str) -> List[int]:
        """Найти entity_id по слову (лемме или синониму).

        Возвращает список ID (может быть несколько для омонимов).
        """
        conn = self._connect()
        word_lower = word.strip().lower()
        # word_norm — индекс для быстрого поиска; word — запасной путь для
        # старых/прямых вставок, где нормализованная колонка не заполнена.
        rows = conn.execute(
            "SELECT id FROM entity WHERE word_norm = ? OR word = ?",
            (word_lower, word_lower)).fetchall()
        ids = [r["id"] for r in rows]
        rows = conn.execute(
            "SELECT entity_id FROM synonym WHERE form = ?",
            (word_lower,)).fetchall()
        ids.extend(r["entity_id"] for r in rows)
        return list(set(ids))

    def get_entity(self, entity_id: int) -> Optional[EntityCard]:
        """Получить карточку сущности по ID."""
        conn = self._connect()
        row = conn.execute(
            "SELECT * FROM entity WHERE id = ?", (entity_id,)).fetchone()
        if not row:
            return None
        syn_rows = conn.execute(
            "SELECT form FROM synonym WHERE entity_id = ?",
            (entity_id,)).fetchall()
        synonyms = [r["form"] for r in syn_rows]
        data = _json_value(row["data"], {})
        if not isinstance(data, dict):
            data = {}
        return EntityCard(
            id=row["id"],
            word=row["word"],
            kind=row["kind"],
            description=row["description"],
            animated=bool(row["animated"]),
            synonyms=synonyms,
            parent_id=row["parent_id"],
            parent=row["parent"] or data.get("parent"),
            relate=data.get("relate", []),
            can_do=data.get("can_do", []),
            properties=data.get("properties", []))

    def add_entity(self, word: str, card: Dict[str, Any] = None) -> int:
        """Добавить/заменить сущность. Возвращает entity_id."""
        card = dict(card or {})
        conn = self._connect()
        raw_id = card.get("id")
        if raw_id is None or raw_id == "":
            entity_id = self._next_id()
            card["id"] = entity_id
        else:
            entity_id = int(raw_id)
            card["id"] = entity_id

        parent = card.get("parent")
        word_text = word.strip()
        conn.execute(
            """INSERT OR REPLACE INTO entity
               (id, word, word_norm, kind, description, animated,
                parent_id, parent, data)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                entity_id,
                word_text,
                word_text.lower(),
                card.get("kind", "entity"),
                card.get("description", ""),
                1 if card.get("animated") else 0,
                parent,
                parent,
                json.dumps(card, ensure_ascii=False),
            ))
        for syn in card.get("synonyms", []) or []:
            self._add_synonym_internal(conn, entity_id, syn)
        self._bump_next_id(entity_id)
        self._commit()
        return entity_id

    def _add_synonym_internal(self, conn, entity_id: int, form: str):
        """Добавить синоним (внутренний, без коммита)."""
        conn.execute(
            "INSERT OR IGNORE INTO synonym (entity_id, form) VALUES (?, ?)",
            (entity_id, str(form).strip().lower()))

    def add_synonym(self, entity_id: int, form: str):
        """Добавить синоним к сущности."""
        self._add_synonym_internal(self._connect(), entity_id, form)
        self._commit()

    # ── Синапсы ──────────────────────────────────────────────────────

    def _rel_id(self, rel: str) -> int:
        rel_id = REGISTRY.get_id(rel)
        if rel_id is None:
            raise ValueError("Неизвестное отношение: %s" % rel)
        return rel_id

    def link(self, src: int, rel: str, dst: int, weight: int = 100,
             layer: str = "KINETIC", modality: Optional[str] = None,
             extra: Optional[Dict[str, Any]] = None):
        """Добавить синапс (связь) между сущностями.

        extra — провенанс ребра (quote/source_type/condition/origin/…).
        Железное правило Amanda: каждое ребро должно быть проверяемо
        фактом, поэтому провенанс едет в том же JSON, что и ребро.
        """
        rel_id = self._rel_id(rel)
        data = {"source": src, "target": dst, "rel": rel,
                "weight": weight, "layer": layer}
        if modality and modality != "must":
            data["modality"] = modality
        if extra:
            for k, v in dict(extra).items():
                if v is not None and v != "":
                    data[k] = v
        conn = self._connect()
        conn.execute(
            """INSERT OR REPLACE INTO synapse
               (src, dst, rel, rel_name, weight, layer, modality, data)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (src, dst, rel_id, rel, weight, layer, modality,
             json.dumps(data, ensure_ascii=False)))
        self._commit()

    def neighbors(self, entity_id: int, rel: str = None,
                  depth: int = 1, limit: int = 100
                  ) -> List[Tuple[int, int, int]]:
        """Получить соседей сущности: (target_id, rel_id, weight)."""
        conn = self._connect()
        if rel:
            rel_id = REGISTRY.get_id(rel)
            if rel_id is None:
                return []
            rows = conn.execute(
                """SELECT dst as target_id, rel, weight
                   FROM synapse WHERE src = ? AND rel = ?
                   LIMIT ?""",
                (entity_id, rel_id, limit)).fetchall()
        else:
            rows = conn.execute(
                """SELECT dst as target_id, rel, weight
                   FROM synapse WHERE src = ?
                   LIMIT ?""",
                (entity_id, limit)).fetchall()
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
                (entity_id, rel_id, limit)).fetchall()
        else:
            rows = conn.execute(
                """SELECT src as target_id, rel, weight
                   FROM synapse WHERE dst = ?
                   LIMIT ?""",
                (entity_id, limit)).fetchall()
        return [(r["target_id"], r["rel"], r["weight"]) for r in rows]

    # ── Ящики ────────────────────────────────────────────────────────

    def get_box(self, name: str) -> Optional[Dict]:
        """Получить ящик по имени."""
        row = self._connect().execute(
            "SELECT * FROM box WHERE name = ?", (name,)).fetchone()
        if not row:
            return None
        data = _json_value(row["data"], {})
        if not isinstance(data, dict):
            data = {}
        result = {"name": row["name"], **data}
        result.setdefault("id", row["id"])
        result.setdefault("kind", row["kind"])
        return result

    def set_box(self, name: str, data: Dict):
        """Сохранить ящик."""
        data = dict(data or {})
        box_id = data.get("id")
        if box_id is None:
            box_id = zlib.crc32(name.encode("utf-8")) % _BOX_ID_SPACE
        self._connect().execute(
            """INSERT OR REPLACE INTO box (id, name, kind, data)
               VALUES (?, ?, ?, ?)""",
            (box_id, name, data.get("kind", "box"),
             json.dumps(data, ensure_ascii=False)))
        self._commit()

    # ── Триггеры ─────────────────────────────────────────────────────

    def add_trigger(self, word: str, box_id: int):
        """Добавить триггер (совместимый со старым API)."""
        data = {"word": word.strip().lower(), "box_id": box_id}
        self._connect().execute(
            "INSERT INTO trigger (word, box_id, data) VALUES (?, ?, ?)",
            (data["word"], box_id, json.dumps(data, ensure_ascii=False)))
        self._commit()

    def get_triggers(self, word: str) -> List[int]:
        """Получить box_id для слова."""
        rows = self._connect().execute(
            "SELECT box_id FROM trigger WHERE word = ?",
            (word.strip().lower(),)).fetchall()
        return [r["box_id"] for r in rows]

    # ── Публичность ──────────────────────────────────────────────────

    def set_publicity(self, name: str, prefixes: Any):
        """Установить публичность: список префиксов или словарь из JSON-базы."""
        data_json = json.dumps(prefixes, ensure_ascii=False)
        prefixes_json = json.dumps(
            prefixes if isinstance(prefixes, list) else [], ensure_ascii=False)
        self._connect().execute(
            """INSERT OR REPLACE INTO publicity (name, prefixes, data)
               VALUES (?, ?, ?)""",
            (name, prefixes_json, data_json))
        self._commit()

    def get_publicity(self, name: str) -> Any:
        """Получить публичность (список или исходный словарь)."""
        row = self._connect().execute(
            "SELECT * FROM publicity WHERE name = ?", (name,)).fetchone()
        if not row:
            return []
        data = _json_value(row["data"], None)
        if data not in (None, []):
            return data
        return _json_value(row["prefixes"], [])

    # ── Импорт/экспорт JSON ──────────────────────────────────────────

    def _clear_base(self, conn):
        for table in ("entity", "synonym", "synapse", "box",
                      "trigger", "publicity"):
            conn.execute("DELETE FROM %s" % table)
        conn.execute(
            "DELETE FROM meta WHERE key IN "
            "('next_entity_id', 'extra', 'key_order')")

    def _insert_document(self, conn, data: Dict):
        """Разложить JSON-документ по таблицам (внутри транзакции)."""
        entities = data.get("entities", {}) or {}
        synapses = data.get("synapses", []) or []

        used_ids = set()
        for meta in entities.values():
            if isinstance(meta, dict) and meta.get("id") is not None:
                try:
                    used_ids.add(int(meta["id"]))
                except (TypeError, ValueError):
                    pass
        for syn in synapses:
            for key in ("source", "target"):
                try:
                    used_ids.add(int(syn.get(key)))
                except (TypeError, ValueError):
                    pass
        next_id = _FIRST_ENTITY_ID
        while next_id in used_ids:
            next_id += 1

        for word, meta in entities.items():
            if not isinstance(meta, dict):
                continue
            card = dict(meta)
            if card.get("id") is None or card.get("id") == "":
                while next_id in used_ids:
                    next_id += 1
                card["id"] = next_id
                used_ids.add(next_id)
                next_id += 1
            try:
                eid = int(card["id"])
            except (TypeError, ValueError):
                continue
            parent = card.get("parent")
            word_text = str(word).strip()
            conn.execute(
                """INSERT OR REPLACE INTO entity
                   (id, word, word_norm, kind, description, animated,
                    parent_id, parent, data)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    eid,
                    word_text,
                    word_text.lower(),
                    card.get("kind", "entity"),
                    card.get("description", ""),
                    1 if card.get("animated") else 0,
                    parent,
                    parent,
                    json.dumps(card, ensure_ascii=False),
                ))
            for syn in card.get("synonyms", []) or []:
                conn.execute(
                    "INSERT OR IGNORE INTO synonym (entity_id, form) "
                    "VALUES (?, ?)",
                    (eid, str(syn).strip().lower()))

        for syn in synapses:
            if not isinstance(syn, dict):
                continue
            try:
                src = int(syn.get("source"))
                dst = int(syn.get("target"))
            except (TypeError, ValueError):
                continue
            rel_name = str(syn.get("rel") or "CAUSES")
            rel_id = REGISTRY.get_id(rel_name)
            if rel_id is None:
                rel_id = 0
            weight = syn.get("weight", 100)
            layer = syn.get("layer")
            modality = syn.get("modality")
            conn.execute(
                """INSERT OR REPLACE INTO synapse
                   (src, dst, rel, rel_name, weight, layer, modality, data)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (src, dst, rel_id, rel_name, weight, layer, modality,
                 json.dumps(syn, ensure_ascii=False)))

        for name, box_data in (data.get("boxes", {}) or {}).items():
            if not isinstance(box_data, dict):
                box_data = {}
            box_id = box_data.get("id")
            if box_id is None:
                box_id = zlib.crc32(str(name).encode("utf-8")) % _BOX_ID_SPACE
            conn.execute(
                """INSERT OR REPLACE INTO box (id, name, kind, data)
                   VALUES (?, ?, ?, ?)""",
                (box_id, name, box_data.get("kind", "box"),
                 json.dumps(box_data, ensure_ascii=False)))

        for trigger in data.get("triggers", []) or []:
            if not isinstance(trigger, dict):
                continue
            word = trigger.get("word") or trigger.get("name") or ""
            box_id = trigger.get("box_id") or 0
            conn.execute(
                "INSERT INTO trigger (word, box_id, data) VALUES (?, ?, ?)",
                (str(word).strip().lower(), box_id,
                 json.dumps(trigger, ensure_ascii=False)))

        for name, value in (data.get("publicity", {}) or {}).items():
            prefixes = value if isinstance(value, list) else []
            conn.execute(
                """INSERT OR REPLACE INTO publicity
                   (name, prefixes, data) VALUES (?, ?, ?)""",
                (name, json.dumps(prefixes, ensure_ascii=False),
                 json.dumps(value, ensure_ascii=False)))

        extra = {key: value for key, value in data.items()
                 if key not in STANDARD_KEYS}
        self._meta_set_conn(conn, "extra", extra)
        self._meta_set_conn(conn, "key_order", list(data.keys()))
        max_id = max(used_ids) if used_ids else next_id
        self._meta_set_conn(conn, "next_entity_id", max(max_id + 1, next_id))

    def import_from_json(self, data: Dict):
        """Импортировать базу из JSON (полная замена рабочего состояния)."""
        with self.transaction() as conn:
            self._clear_base(conn)
            self._insert_document(conn, data)

    def replace_all(self, data: Dict):
        """Атомарно заменить рабочую базу документом (слияние черновика)."""
        self.import_from_json(data)

    def export_to_json(self) -> Dict:
        """Экспортировать базу в JSON-документ."""
        conn = self._connect()
        standard: Dict[str, Any] = {
            "entities": {}, "synapses": [], "boxes": {},
            "triggers": [], "publicity": {},
        }

        for row in conn.execute(
                "SELECT * FROM entity ORDER BY rowid").fetchall():
            card = _json_value(row["data"], {})
            if not isinstance(card, dict):
                card = {}
            card.setdefault("id", row["id"])
            syns = [r["form"] for r in conn.execute(
                "SELECT form FROM synonym WHERE entity_id = ? ORDER BY rowid",
                (row["id"],)).fetchall()]
            if syns and "synonyms" not in card:
                card["synonyms"] = syns
            standard["entities"][row["word"]] = card

        for row in conn.execute(
                "SELECT * FROM synapse ORDER BY rowid").fetchall():
            entry = _json_value(row["data"], {})
            if not isinstance(entry, dict):
                entry = {}
            entry.setdefault("source", row["src"])
            entry.setdefault("target", row["dst"])
            if row["rel_name"]:
                entry.setdefault("rel", row["rel_name"])
            else:
                name = REGISTRY.get_name(row["rel"])
                if name:
                    entry.setdefault("rel", name)
            if "weight" not in entry:
                entry["weight"] = row["weight"]
            if row["layer"] and "layer" not in entry:
                entry["layer"] = row["layer"]
            if row["modality"] and row["modality"] != "must":
                entry.setdefault("modality", row["modality"])
            standard["synapses"].append(entry)

        for row in conn.execute(
                "SELECT * FROM box ORDER BY rowid").fetchall():
            box_data = _json_value(row["data"], {})
            if not isinstance(box_data, dict):
                box_data = {}
            standard["boxes"][row["name"]] = box_data

        for row in conn.execute(
                "SELECT * FROM trigger ORDER BY rowid").fetchall():
            trigger = _json_value(row["data"], {})
            if not isinstance(trigger, dict) or not trigger:
                trigger = {"word": row["word"], "box_id": row["box_id"]}
            standard["triggers"].append(trigger)

        for row in conn.execute(
                "SELECT * FROM publicity ORDER BY rowid").fetchall():
            value = _json_value(row["data"], None)
            if value in (None, []):
                value = _json_value(row["prefixes"], [])
            standard["publicity"][row["name"]] = value

        extra = self.meta_get("extra", {})
        if not isinstance(extra, dict):
            extra = {}
        key_order = self.meta_get("key_order", None)
        if not isinstance(key_order, list):
            key_order = list(STANDARD_KEYS)

        result: Dict[str, Any] = {}
        for key in key_order:
            if key in standard:
                result[key] = standard[key]
            elif key in extra:
                result[key] = extra[key]
        for key in STANDARD_KEYS:
            if key not in result:
                result[key] = standard[key]
        for key, value in extra.items():
            if key not in result:
                result[key] = value
        return result

    # ── Черновик учителя (staging) ───────────────────────────────────

    def load_draft(self, draft_id: str) -> Dict:
        """Прочитать черновик из SQLite."""
        conn = self._connect()
        entities: Dict[str, Any] = {}
        for row in conn.execute(
                "SELECT word, data FROM draft_entity WHERE draft_id = ? "
                "ORDER BY rowid", (draft_id,)).fetchall():
            card = _json_value(row["data"], {})
            if isinstance(card, dict):
                entities[row["word"]] = card
        synapses: List[Dict[str, Any]] = []
        for row in conn.execute(
                "SELECT * FROM draft_synapse WHERE draft_id = ? "
                "ORDER BY rowid", (draft_id,)).fetchall():
            syn = {
                "source": row["src"], "target": row["dst"],
                "rel": row["rel"], "weight": row["weight"],
            }
            if row["layer"]:
                syn["layer"] = row["layer"]
            if row["modality"] and row["modality"] != "must":
                syn["modality"] = row["modality"]
            extra = _json_value(row["data"], {})
            if isinstance(extra, dict):
                for key, value in extra.items():
                    if key not in syn and value not in (None, "", [], {}):
                        syn[key] = value
            synapses.append(syn)
        return {"entities": entities, "synapses": synapses}

    def save_draft(self, draft_id: str, draft: Dict):
        """Атомарно сохранить черновик в SQLite."""
        with self.transaction() as conn:
            conn.execute("DELETE FROM draft_entity WHERE draft_id = ?",
                         (draft_id,))
            conn.execute("DELETE FROM draft_synapse WHERE draft_id = ?",
                         (draft_id,))
            for word, card in (draft.get("entities", {}) or {}).items():
                conn.execute(
                    "INSERT OR REPLACE INTO draft_entity "
                    "(draft_id, word, data) VALUES (?, ?, ?)",
                    (draft_id, str(word).strip().lower(),
                     json.dumps(card, ensure_ascii=False)))
            for syn in draft.get("synapses", []) or []:
                conn.execute(
                    """INSERT OR REPLACE INTO draft_synapse
                       (draft_id, src, dst, rel, weight, layer, modality, data)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (draft_id, syn.get("source"), syn.get("target"),
                     syn.get("rel"), syn.get("weight", 255),
                     syn.get("layer"), syn.get("modality"),
                     json.dumps(syn, ensure_ascii=False)))

    def clear_draft(self, draft_id: str):
        """Очистить черновик после успешного слияния."""
        with self.transaction() as conn:
            conn.execute("DELETE FROM draft_entity WHERE draft_id = ?",
                         (draft_id,))
            conn.execute("DELETE FROM draft_synapse WHERE draft_id = ?",
                         (draft_id,))

    # ── Кандидаты-СВЯЗИ (фаза 3 задания 3) ──────────────────────────

    @staticmethod
    def edge_key(child: str, rel: str, parent: str,
                 polarity: int = 1, world: str = "real") -> str:
        """Нормализованный ключ связи — от него зависит «дубль или новое».

        Регистр, лишние пробелы и порядок полей не должны рождать новую
        строку: «Вода/ГАСИТЬ/Огонь» и «вода гасить огонь» — одна связь.
        """
        def norm(value) -> str:
            return " ".join(str(value or "").lower().split())
        return "|".join((norm(child), norm(rel), norm(parent),
                         "+1" if int(polarity) >= 0 else "-1",
                         norm(world) or "real"))

    def add_candidate_edge(self, child: str, rel: str, parent: str,
                           polarity: int = 1, world: str = "real",
                           modality: str = "must",
                           conditions: Optional[List] = None,
                           kind: str = "unknown",
                           status: str = "quarantine",
                           by_analogy: bool = False, derived: bool = False,
                           figurative: bool = False,
                           source: Optional[Dict] = None,
                           trust: float = 0.0) -> int:
        """Добавить связь-кандидат. Повтор по ключу ОБНОВляет, а не плодит.

        ``source`` — происхождение одного наблюдения:
        ``{document, source_type, pattern, extractor_version, sentence_hash}``.
        Счётчики `n_documents` и `n_patterns` считаются по МНОЖЕСТВАМ, а не
        по числу вызовов: 10 копий одного текста одного шаблона дают
        ``n_documents=1, n_patterns=1``.
        """
        key = self.edge_key(child, rel, parent, polarity, world)
        conn = self._connect()
        row = conn.execute(
            "SELECT * FROM candidate_edge WHERE key = ?", (key,)).fetchone()
        incoming = dict(source or {})
        if row is None:
            sources = [incoming] if incoming else []
            conn.execute(
                """INSERT INTO candidate_edge
                   (child, rel, parent, polarity, world, modality, conditions,
                    kind, status, by_analogy, derived, figurative, sources,
                    n_documents, n_patterns, trust, key)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (str(child).strip().lower(), str(rel).strip().lower(),
                 str(parent).strip().lower(), int(polarity), world or "real",
                 modality, json.dumps(list(conditions or []), ensure_ascii=False),
                 kind, status, int(bool(by_analogy)), int(bool(derived)),
                 int(bool(figurative)),
                 json.dumps(sources, ensure_ascii=False),
                 len({s.get("document") for s in sources if s.get("document")}),
                 len({s.get("pattern") for s in sources if s.get("pattern")}),
                 float(trust), key))
            self._commit()
            found = conn.execute(
                "SELECT id FROM candidate_edge WHERE key = ?",
                (key,)).fetchone()
            return int(found["id"]) if found else 0

        sources = list(_json_value(row["sources"], []) or [])
        if incoming:
            sources.append(incoming)
        # Независимость считается по паре (документ, предложение): копия
        # одного предложения в другой статье — не второе свидетельство.
        try:
            from engine import router as _router
            n_documents = _router.independent_documents(sources)
        except Exception:  # noqa: BLE001
            n_documents = len({s.get("document") for s in sources
                               if s.get("document")})
        n_patterns = len({s.get("pattern") for s in sources
                          if s.get("pattern")})
        # `promoted`/`rejected` не откатываются назад карантином.
        status_out = (row["status"] if row["status"] in ("promoted", "rejected",
                                                          "figurative")
                      else status)
        # Обратное: кандидат, отложенный из-за нехватки независимых
        # документов, доходит до порога прямой записи — тогда в базу
        # (правило в данных, `routing.direct_base_min_documents`).
        if status_out == "quarantine" and row["status"] != "promoted":
            try:
                from engine import router as _router
                if _router.direct_base_ready(sources):
                    status_out = "promoted"
            except Exception:  # noqa: BLE001 - правило не должно ронять запись
                pass
        conn.execute(
            """UPDATE candidate_edge SET sources = ?, n_documents = ?,
               n_patterns = ?, trust = ?, status = ?, kind = ?,
               last_seen = CURRENT_TIMESTAMP,
               by_analogy = MAX(by_analogy, ?), derived = MAX(derived, ?),
               figurative = MAX(figurative, ?)
               WHERE id = ?""",
            (json.dumps(sources, ensure_ascii=False), n_documents, n_patterns,
             max(float(trust), float(row["trust"] or 0)), status_out, kind,
             int(bool(by_analogy)), int(bool(derived)), int(bool(figurative)),
             int(row["id"])))
        self._commit()
        return int(row["id"])

    def get_candidate_edges(self, status: Optional[str] = None,
                            limit: int = 500) -> List[Dict]:
        """Вернуть связи-кандидаты (опционально по статусу)."""
        conn = self._connect()
        if status:
            rows = conn.execute(
                "SELECT * FROM candidate_edge WHERE status = ? "
                "ORDER BY id LIMIT ?", (status, limit)).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM candidate_edge ORDER BY id LIMIT ?",
                (limit,)).fetchall()
        return [self._edge_row(row) for row in rows]

    def get_candidate_edge_by_id(self, edge_id: int) -> Optional[Dict]:
        """Вернуть одну связь-кандидат по id (или None)."""
        conn = self._connect()
        row = conn.execute(
            "SELECT * FROM candidate_edge WHERE id = ?",
            (int(edge_id),)).fetchone()
        return self._edge_row(row) if row else None

    def update_candidate_edge(self, edge_id: int, status: Optional[str] = None,
                              trust: Optional[float] = None,
                              kind: Optional[str] = None,
                              provenance_note: Optional[Dict] = None) -> bool:
        """Обновить связь-кандидат: статус, доверие, пометка о решении сна."""
        conn = self._connect()
        row = conn.execute(
            "SELECT sources FROM candidate_edge WHERE id = ?",
            (int(edge_id),)).fetchone()
        if row is None:
            return False
        updates = {"last_seen": "CURRENT_TIMESTAMP"}
        values: Dict[str, Any] = {}
        if status is not None:
            updates["status"] = "?"
            values["status"] = status
        if trust is not None:
            updates["trust"] = "?"
            values["trust"] = float(trust)
        if kind is not None:
            updates["kind"] = "?"
            values["kind"] = kind
        if provenance_note is not None:
            sources = _json_value(row["sources"], []) or []
            if isinstance(sources, list):
                sources.append(dict(provenance_note))
            updates["sources"] = "?"
            values["sources"] = json.dumps(sources, ensure_ascii=False)
        assignments = []
        params: List[Any] = []
        for column, value in updates.items():
            if value == "CURRENT_TIMESTAMP":
                assignments.append(f"{column} = CURRENT_TIMESTAMP")
            else:
                assignments.append(f"{column} = ?")
                params.append(values[column])
        params.append(int(edge_id))
        conn.execute(
            f"UPDATE candidate_edge SET {', '.join(assignments)} WHERE id = ?",
            params)
        self._commit()
        return True

    def count_candidate_edges(self, status: Optional[str] = None) -> int:
        """Число связей-кандидатов (опционально по статусу)."""
        conn = self._connect()
        if status:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM candidate_edge WHERE status = ?",
                (status,)).fetchone()
        else:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM candidate_edge").fetchone()
        return int(row["n"]) if row else 0

    @staticmethod
    def _edge_row(row) -> Dict:
        """Строка `candidate_edge` в словарь для отчётов и сна."""
        return {
            "id": row["id"], "child": row["child"], "rel": row["rel"],
            "parent": row["parent"], "polarity": row["polarity"],
            "world": row["world"], "modality": row["modality"],
            "conditions": _json_value(row["conditions"], []),
            "kind": row["kind"], "status": row["status"],
            "by_analogy": bool(row["by_analogy"]),
            "derived": bool(row["derived"]),
            "figurative": bool(row["figurative"]),
            "sources": _json_value(row["sources"], []),
            "n_documents": row["n_documents"],
            "n_patterns": row["n_patterns"], "trust": row["trust"],
            "first_seen": row["first_seen"], "last_seen": row["last_seen"],
        }

    # ── Журнал эпизодов (фаза 3, п. 4) ──────────────────────────

    def add_episode(self, text: str, labels: Optional[Dict] = None,
                    document: str = "", ordinal: int = 0,
                    source: str = "") -> int:
        """Записать эпизод. Повтор того же текста документа не дублируется."""
        conn = self._connect()
        conn.execute(
            """INSERT INTO episode (document, ordinal, text, labels, source)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(document, ordinal, text) DO UPDATE SET
                   labels = excluded.labels, source = excluded.source""",
            (document, int(ordinal), str(text),
             json.dumps(dict(labels or {}), ensure_ascii=False), source))
        self._commit()
        row = conn.execute(
            "SELECT id FROM episode WHERE document = ? AND ordinal = ? "
            "AND text = ?", (document, int(ordinal), str(text))).fetchone()
        return int(row["id"]) if row else 0

    def count_episodes(self) -> int:
        """Сколько эпизодов в журнале."""
        conn = self._connect()
        row = conn.execute("SELECT COUNT(*) AS n FROM episode").fetchone()
        return int(row["n"]) if row else 0

    def prune_edges(self, older_than_days: int = 0,
                    limit_per_document: Optional[int] = None) -> int:
        """Чистка карантина от связей без подтверждений (защита объёма).

        Удаляет только ``quarantine`` с одним документом и одним шаблоном,
        не встречавшиеся ``older_than_days`` дней: подтверждённое не трогаем.
        """
        conn = self._connect()
        delete = """DELETE FROM candidate_edge
            WHERE status = 'quarantine' AND n_documents <= 1
            AND n_patterns <= 1"""
        params: list = []
        if older_than_days:
            delete += (" AND julianday('now') - julianday(last_seen) >= ?")
            params.append(float(older_than_days))
        conn.execute(delete, params)
        removed = conn.total_changes
        self._commit()
        return int(removed)

    # ── Кандидаты (карантин задания 2) ───────────────────────────────

    def add_candidate(self, child: str, parent: str, source: str = "",
                      pattern: str = "", documents: int = 1,
                      trust: float = 0.0, status: str = "quarantine",
                      provenance: Optional[Dict] = None) -> int:
        """Добавить пару-кандидат. Повтор с теми же ключами обновляет её.

        ``documents`` — число НЕЗАВИСИМЫХ документов, а не повторов. Идентификатор
        документа берётся из ``provenance['document']`` (или списка
        ``provenance['documents']``) и накапливается в множестве при повторе.
        Так повтор одного текста не поднимает доверие, а два разных текста —
        поднимают. Существующие статусы ``promoted``/``rejected`` не сбрасываются
        обратно в карантин.
        """
        child = str(child).strip().lower()
        parent = str(parent).strip().lower()
        conn = self._connect()
        incoming = set()
        if isinstance(provenance, dict):
            doc = provenance.get("document")
            if doc:
                incoming.add(str(doc))
            for d in provenance.get("documents") or []:
                if d:
                    incoming.add(str(d))
        row = conn.execute(
            """SELECT * FROM candidate WHERE child = ? AND parent = ?
               AND source = ? AND pattern = ?""",
            (child, parent, source, pattern)).fetchone()
        if row:
            old = _json_value(row["provenance"], {})
            docs = set(old.get("documents") or [])
            if old.get("document"):
                docs.add(str(old["document"]))
            docs |= incoming
            merged = dict(old)
            if isinstance(provenance, dict):
                merged.update(provenance)
            merged["documents"] = sorted(docs)
            documents_out = max(int(documents), len(docs), int(row["documents"] or 0))
            trust_out = max(float(trust), float(row["trust"] or 0))
            status_out = (row["status"] if row["status"] in ("promoted", "rejected")
                          else status)
            conn.execute(
                """UPDATE candidate SET documents = ?, trust = ?, status = ?,
                   provenance = ?, updated_at = CURRENT_TIMESTAMP
                   WHERE id = ?""",
                (documents_out, trust_out, status_out,
                 json.dumps(merged, ensure_ascii=False), int(row["id"])))
            self._commit()
            return int(row["id"])

        prov = dict(provenance or {})
        if incoming:
            prov["documents"] = sorted(incoming)
        conn.execute(
            """INSERT INTO candidate
               (child, parent, source, pattern, documents, trust, status,
                provenance)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (child, parent, source, pattern,
             max(int(documents), len(incoming)), float(trust), status,
             json.dumps(prov, ensure_ascii=False)))
        self._commit()
        row = conn.execute(
            """SELECT id FROM candidate WHERE child = ? AND parent = ?
               AND source = ? AND pattern = ?""",
            (child, parent, source, pattern)).fetchone()
        return int(row["id"]) if row else 0

    def get_candidates(self, status: Optional[str] = None,
                       limit: int = 100) -> List[Dict]:
        """Вернуть кандидатов (опционально по статусу)."""
        conn = self._connect()
        if status:
            rows = conn.execute(
                "SELECT * FROM candidate WHERE status = ? ORDER BY id LIMIT ?",
                (status, limit)).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM candidate ORDER BY id LIMIT ?",
                (limit,)).fetchall()
        return [self._candidate_row(row) for row in rows]

    def update_candidate(self, candidate_id: int, **fields) -> bool:
        """Обновить поля кандидата (status/trust/documents/provenance)."""
        allowed = {"child", "parent", "source", "pattern", "documents",
                   "trust", "status", "provenance"}
        updates = {key: value for key, value in fields.items()
                   if key in allowed}
        if not updates:
            return False
        if "provenance" in updates and not isinstance(
                updates["provenance"], str):
            updates["provenance"] = json.dumps(
                updates["provenance"], ensure_ascii=False)
        assignments = ", ".join("%s = ?" % key for key in updates)
        values = list(updates.values()) + [candidate_id]
        conn = self._connect()
        conn.execute(
            "UPDATE candidate SET %s, updated_at = CURRENT_TIMESTAMP "
            "WHERE id = ?" % assignments, values)
        self._commit()
        return conn.total_changes > 0

    def count_candidates(self, status: Optional[str] = None) -> int:
        """Сколько кандидатов в карантине/всего."""
        conn = self._connect()
        if status:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM candidate WHERE status = ?",
                (status,)).fetchone()
        else:
            row = conn.execute("SELECT COUNT(*) AS n FROM candidate").fetchone()
        return int(row["n"]) if row else 0

    @staticmethod
    def _candidate_row(row) -> Dict:
        return {
            "id": row["id"], "child": row["child"],
            "parent": row["parent"], "source": row["source"],
            "pattern": row["pattern"], "documents": row["documents"],
            "trust": row["trust"], "status": row["status"],
            "provenance": _json_value(row["provenance"], {}),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }


# ── Открытие базы и синхронизация JSON ──────────────────────────────

def _is_sqlite_path(path: str) -> bool:
    return str(path).lower().endswith((".db", ".sqlite", ".sqlite3"))


def db_path_for(base_path: str, db_path: Optional[str] = None) -> str:
    """Путь к SQLite для JSON-базы (или явный путь)."""
    if db_path:
        return db_path
    if _is_sqlite_path(base_path):
        return base_path
    root, _ext = os.path.splitext(base_path)
    return root + ".db"


def file_sha256(path: str) -> str:
    """SHA-256 файла — для проверки, не изменился ли JSON-источник."""
    digest = hashlib.sha256()
    chunk_size = 1 << 16
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def save_json_file(path: str, data: Dict):
    """Атомарно записать JSON (экспорт/бэкап)."""
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def open_store_for_base(base_path: str, db_path: Optional[str] = None,
                        refresh: bool = True) -> Store:
    """Открыть Store для JSON-базы, импортировав её при необходимости.

    JSON читается только как канал импорта. Если файл изменился с момента
    последнего импорта/экспорта (хэш в meta), база переимпортируется.
    """
    if _is_sqlite_path(base_path) and not db_path:
        return Store(base_path)

    db_path = db_path_for(base_path, db_path)
    # Ни JSON, ни SQLite нет — отдаём ПУСТОЙ Store в памяти, не создавая
    # файл базы (иначе любой вызов писала бы пустую lipid_base.db на диске).
    if not os.path.exists(base_path) and not os.path.exists(db_path):
        return Store(":memory:")
    store = Store(db_path)
    if not os.path.exists(base_path):
        return store

    source_hash = file_sha256(base_path)
    stored_hash = store.meta_get("source_hash", None)
    if refresh and stored_hash != source_hash:
        with open(base_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        store.import_from_json(data)
        store.meta_set("source_path", os.path.abspath(base_path))
        store.meta_set("source_hash", source_hash)
    return store


def sync_json(base_path: str, store: Store):
    """Экспортировать Store в JSON-файл (бэкап) и запомнить его хэш."""
    data = store.export_to_json()
    save_json_file(base_path, data)
    store.meta_set("source_path", os.path.abspath(base_path))
    store.meta_set("source_hash", file_sha256(base_path))


def create_store(path: str) -> Store:
    """Создать хранилище."""
    return Store(path)


def migrate_json_to_sqlite(json_path: str, sqlite_path: str):
    """Мигрировать базу из JSON в SQLite."""
    with open(json_path, encoding="utf-8") as handle:
        data = json.load(handle)
    store = create_store(sqlite_path)
    store.import_from_json(data)
    store.meta_set("source_path", os.path.abspath(json_path))
    store.meta_set("source_hash", file_sha256(json_path))
    store.close()
