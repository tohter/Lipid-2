#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
КОМПИЛЯТОР: JSON-база знаний -> компактный бинарный граф Amanda (.amnda).

Наследует идею Lip1 (json_to_graph.py): числовые opcode отношений + string-pool.
Сущности хранятся как ID, слова — один раз в пуле строк (дедупликация),
синапсы — 7-байт: target(2) rel(2) layer(1) weight(1).

Вход (JSON):
  {
    "entities": { "лемма": {"id": 1001, "category": "..."} },
    "synapses": [
      {"source": 1001, "target": 2001, "rel": "REL_TRUST", "layer": "SEMIOTIC", "weight": 120}
    ]
  }

Выход (.amnda) — бинарный формат:
  MAGIC "AMDA"  (4 байта)
  count_entities   (uint16)
  count_synapses   (uint16)
  для каждой сущности:
      id            (uint32)  — фактический ID сущности
      count_syn     (uint16)  — число синапсов
      сами синапсы  (7 байт)  — target(2) rel(2) layer(1) weight(1)
                              target = ИНДЕКС (порядковый номер) целевой сущности
  string_pool: count_pool_bytes (uint16) + NUL-разделённые строки
"""
import json
import os
import struct
from typing import Dict, List, Optional

from .ir import MAGIC, REL, LAYER


def load_json(path: str) -> Dict:
    """Читает JSON-базу Amanda."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_id_pool(data: Dict) -> Dict[str, int]:
    """Строит словарь «лемма -> ID» из сущностей. Леммы — для кодек-словаря."""
    pool: Dict[str, int] = {}
    entities = data.get("entities", {})
    next_id = 1
    if isinstance(entities, dict):
        for lem, meta in entities.items():
            if isinstance(meta, dict) and "id" in meta:
                pool[lem] = int(meta["id"])
            else:
                while next_id in pool.values():
                    next_id += 1
                pool[lem] = next_id
                next_id += 1
    return pool


def compile_to_binary(data: Dict) -> bytes:
    """Компилирует JSON-данные в бинарный .amnda."""
    synapses = data.get("synapses", [])

    pool = build_id_pool(data)                 # лемма -> фактический ID
    ordered_ids = sorted(set(pool.values()))   # фактические ID, по возрастанию
    id_to_idx = {cid: idx for idx, cid in enumerate(ordered_ids)}  # ID -> порядковый индекс

    string_pool: List[str] = []
    string_offsets: Dict[str, int] = {}

    def get_offset(s: str) -> int:
        s = str(s).strip().lower()
        if s in string_offsets:
            return string_offsets[s]
        off = sum(len(st.encode("utf-8")) + 1 for st in string_pool)
        string_offsets[s] = off
        string_pool.append(s)
        return off

    compiled: Dict[int, List[bytes]] = {cid: [] for cid in ordered_ids}
    compiled_count = 0

    for syn in synapses:
        src, tgt = syn.get("source"), syn.get("target")
        if src not in id_to_idx or tgt not in id_to_idx:
            continue
        src_idx = id_to_idx[src]
        tgt_idx = id_to_idx[tgt]

        rel_str = str(syn.get("rel", "CAUSES")).upper()
        if rel_str in REL:
            rel_code = REL[rel_str]
        else:
            off = get_offset(syn.get("action", rel_str))
            rel_code = (0x80 << 8) | (off & 0x7FFF)

        layer_str = str(syn.get("layer", "KINETIC")).upper()
        layer_byte = LAYER.get(layer_str, 0)

        try:
            weight = int(syn.get("weight", 100)) & 0xFF
        except (TypeError, ValueError):
            weight = 100

        compiled[src].append(struct.pack("<HHBB", tgt_idx, rel_code, layer_byte, weight))
        compiled_count += 1

    out = bytearray()
    out += MAGIC
    out += struct.pack("<HH", len(ordered_ids), compiled_count)

    for cid in ordered_ids:
        out += struct.pack("<IH", cid, len(compiled[cid]))
        for s in compiled[cid]:
            out += s

    pool_bytes = bytearray()
    for st in string_pool:
        pool_bytes.extend(st.encode("utf-8"))
        pool_bytes.append(0)
    out += struct.pack("<H", len(pool_bytes))
    out += pool_bytes

    # метаданные: карточки сущностей + ящики (всё, что нужно движку, кроме графа)
    # модальность рёбер: свойство ребра, в 7-байтный синапс не влезает,
    # поэтому храним картой «src:tgt:REL» -> mod. Пустая = все must.
    modality_map = {}
    for syn in synapses:
        mod = syn.get("modality")
        if mod and mod != "must":
            key = "%s:%s:%s" % (syn.get("source"), syn.get("target"),
                                str(syn.get("rel", "")).upper())
            modality_map[key] = mod
    meta = {
        "entities": {
            lem: meta
            for lem, meta in data.get("entities", {}).items()
            if isinstance(meta, dict)
        },
        "boxes": data.get("boxes", {}),
        "triggers": data.get("triggers", []),
        "publicity": data.get("publicity", {}),
    }
    if modality_map:
        meta["edge_modality"] = modality_map
    meta_bytes = json.dumps(meta, ensure_ascii=False).encode("utf-8")
    out += struct.pack("<I", len(meta_bytes))
    out += meta_bytes

    return bytes(out)


def compile_file(json_path: str, out_path: str) -> Optional[int]:
    """Компилирует JSON-файл в бинарный .amnda. Возвращает размер или None."""
    data = load_json(json_path)
    blob = compile_to_binary(data)
    if out_path and not out_path.lower().endswith(".amnda"):
        out_path = out_path + ".amnda"
    if out_path:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "wb") as f:
            f.write(blob)
    return len(blob)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        print("usage: python -m engine.compiler <in.json> <out.amnda>")
        sys.exit(1)
    size = compile_file(sys.argv[1], sys.argv[2])
    print(f"OK: compiled {size} bytes -> {sys.argv[2]}")