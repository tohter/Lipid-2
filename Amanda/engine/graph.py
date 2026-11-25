#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ГРАФ: загрузка бинарного .amnda в RAM и операции чтения.

Ядро хранит сущности по ID (число). Каждая сущность — набор синапсов:
(target_id, rel_code, layer, weight). Слова (леммы) живут в string-pool и
доступны ТОЛЬКО через кодек (lang/), не в логике.

Формат .amnda (см. engine/compiler.py):
  MAGIC(4) | n_ent(2) | n_syn(2)
  повтор n_ent раз:  id(4) count_syn(2)  синапсы(7 байт: tgt_idx(2) rel(2) layer(1) w(1))
  pool_len(2) | NUL-разделённые строки
"""
import json
import json
import struct
from typing import Dict, List, Optional, Tuple

from .ir import MAGIC, REL_BY_CODE, Entity


class Graph:
    """Бинарный граф Amanda в RAM: id-сущность -> Entity с синапсами."""

    def __init__(self):
        self.entities: Dict[int, Entity] = {}
        self.pool: List[str] = []          # string-pool (леммы), только для кодек
        self._idx_to_id: List[int] = []    # порядковый индекс -> фактический ID
        self.meta: Dict = {}               # карточки сущностей + ящики (из бинарника)

    # ── чтение бинарника ────────────────────────────────────────────────
    def load_binary(self, blob: bytes) -> int:
        """Разбирает .amnda-байты. Возвращает число синапсов."""
        if blob[:4] != MAGIC:
            raise ValueError("не тот магический заголовок (не .amnda)")
        pos = 4
        n_ent, n_syn = struct.unpack_from("<HH", blob, pos); pos += 4

        self.entities.clear()
        self._idx_to_id = []

        for _ in range(n_ent):
            eid, cnt = struct.unpack_from("<IH", blob, pos); pos += 6
            self._idx_to_id.append(eid)
            ent = Entity(eid)
            for _ in range(cnt):
                tgt_idx, rel, layer, weight = struct.unpack_from("<HHBB", blob, pos)
                pos += 6
                ent.synapses.append((tgt_idx, rel, layer, weight))
            self.entities[eid] = ent

        # приводим target-индекс -> фактический ID (после того как собрали _idx_to_id)
        for ent in self.entities.values():
            ent.synapses = [
                (self._idx_to_id[tgt_idx], rel, layer, weight)
                for tgt_idx, rel, layer, weight in ent.synapses
                if tgt_idx < len(self._idx_to_id)
            ]

        pool_len = struct.unpack_from("<H", blob, pos)[0]; pos += 2
        self.pool = []
        cur = bytearray()
        for i in range(pool_len):
            b = blob[pos + i]
            if b == 0:
                self.pool.append(cur.decode("utf-8", errors="replace"))
                cur = bytearray()
            else:
                cur.append(b)
        pos += pool_len
        # метаданные (карточки сущностей + ящики) — последний блок, если есть
        self.meta = {}
        if pos + 4 <= len(blob):
            meta_len = struct.unpack_from("<I", blob, pos)[0]; pos += 4
            if pos + meta_len <= len(blob):
                try:
                    self.meta = json.loads(blob[pos:pos + meta_len].decode("utf-8"))
                except Exception:
                    self.meta = {}
        return n_syn

    def load_file(self, path: str) -> int:
        with open(path, "rb") as f:
            return self.load_binary(f.read())

    # ── операции чтения ─────────────────────────────────────────────────
    def has(self, eid: int) -> bool:
        return eid in self.entities

    def synapses_of(self, eid: int) -> List[Tuple[int, int, int, int]]:
        ent = self.entities.get(eid)
        return ent.synapses if ent else []

    def targets(self, eid: int, rel_code: Optional[int] = None) -> List[int]:
        """Список ID, в которые ведут синапсы сущности (опционально по типу)."""
        out = []
        for tgt, rel, layer, weight in self.synapses_of(eid):
            if rel_code is None or rel == rel_code:
                out.append(tgt)
        return out

    def outgoing(self, eid: int):
        """Генератор синапсов: (rel_name, target_id, layer, weight)."""
        ent = self.entities.get(eid)
        if not ent:
            return
        for tgt, rel, layer, weight in ent.synapses:
            yield REL_BY_CODE.get(rel, f"0x{rel:02x}"), tgt, layer, weight

    def node_count(self) -> int:
        return len(self.entities)

    def __repr__(self):
        return f"<Graph {self.node_count()} nodes, {len(self.pool)} pool-strings>"