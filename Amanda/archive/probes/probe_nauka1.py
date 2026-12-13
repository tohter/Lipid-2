#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Probe: обучаем TextTeacher на ТЕКСТЕ 1 из nauka.txt во ВРЕМЕННУЮ базу,
замеряем время и смотрим сколько сущностей/синапсов/связей получилось."""
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher

NAUKA = "/home/tohter/LipidQwen/Amanda/nauka.txt"
with open(NAUKA, encoding="utf-8") as f:
    text = f.read()

# Разбиваем на тексты по маркерам «Текст N.»
import re
parts = re.split(r"\n(?=Текст\s+\d+\.)", text)
print("parts:", len(parts))
for i, p in enumerate(parts):
    first = p.strip().splitlines()[0] if p.strip() else ""
    print(f"  [{i}] len={len(p)} head={first[:50]!r}")

TEXT1 = parts[1].strip() if len(parts) > 1 else text.strip()

tmp = tempfile.mkdtemp(prefix="amanda_nauka1_")
base = os.path.join(tmp, "base.json")
draft = os.path.join(tmp, "learned.json")
with open(base, "w", encoding="utf-8") as f:
    json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
with open(draft, "w", encoding="utf-8") as f:
    json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)

w = AmandaWriter(base_path=base, draft_path=draft)
tt = TextTeacher(writer=w)
t0 = time.time()
st = tt.train(TEXT1)
t1 = time.time()
merge_learned(base_path=base, draft_path=draft)
with open(base, encoding="utf-8") as f:
    merged = json.load(f)

print("TIME seconds:", round(t1 - t0, 1))
print("TRAIN STATS:", st)
print("MERGED entities:", len(merged["entities"]), "synapses:", len(merged["synapses"]))
# печатаем синапсы
ids = {l: m["id"] for l, m in merged["entities"].items() if isinstance(m, dict) and m.get("id")}
rev = {v: k for k, v in ids.items()}
for s in merged["synapses"]:
    src = rev.get(int(s.get("source")))
    tgt = rev.get(int(s.get("target")))
    print(f"  {src} --{s.get('rel')}--> {tgt}")
