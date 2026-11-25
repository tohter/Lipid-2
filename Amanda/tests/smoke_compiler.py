#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Сквозной тест: JSON -> бинарник -> граф."""
import sys, os, json, tempfile
sys.path.insert(0, "Amanda")
from engine.compiler import compile_file, compile_to_binary
from engine.graph import Graph
from engine.ir import REL

DATA = {
    "entities": {
        "кошка": {"id": 1001},
        "канарейка": {"id": 1002},
        "поделиться": {"id": 3001},
        "рассказывать": {"id": 3002},
        "сожрать": {"id": 3003},
        "тайна": {"id": 5001},
    },
    "synapses": [
        {"source": 1001, "target": 3001, "rel": "CAUSES", "layer": "SEMIOTIC", "weight": 100},
        {"source": 3001, "target": 1002, "rel": "REL_TRUST", "layer": "SEMIOTIC", "weight": 120},
        {"source": 3002, "target": 5001, "rel": "REL_BETRAYAL", "layer": "SEMIOTIC", "weight": 255},
        {"source": 1001, "target": 3003, "rel": "CAUSES", "layer": "KINETIC", "weight": 200},
        {"source": 3003, "target": 1002, "rel": "CAUSES", "layer": "KINETIC", "weight": 100},
    ],
}


def main():
    # прямо в байты
    blob = compile_to_binary(DATA)
    print("blob size:", len(blob), "bytes")
    g = Graph()
    n = g.load_binary(blob)
    print("nodes:", g.node_count(), "| synapses:", n, "| pool:", g.pool)
    print("entity 1001 outgoing:", list(g.outgoing(1001)))
    print("trust-targets of 3001:", g.targets(3001, REL["REL_TRUST"]))
    print("betrayal-targets of 3002:", g.targets(3002, REL["REL_BETRAYAL"]))

    # через файл
    jf = tempfile.mktemp(suffix=".json")
    with open(jf, "w", encoding="utf-8") as f:
        json.dump(DATA, f, ensure_ascii=False)
    tmp = tempfile.mktemp(suffix=".amnda")
    size = compile_file(jf, tmp)
    g2 = Graph()
    n2 = g2.load_file(tmp)
    print("file roundtrip: size", size, "synapses", n2)
    os.unlink(jf)
    os.unlink(tmp)


if __name__ == "__main__":
    main()