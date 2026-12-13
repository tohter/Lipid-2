#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Probe: обучаем все 4 текста nauka.txt в ОДНУ временную базу (накапливая).
Печатаем статистику по каждому тексту и итоговые синапсы."""
import json, os, sys, tempfile, time, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher

NAUKA = "/home/tohter/LipidQwen/Amanda/nauka.txt"
with open(NAUKA, encoding="utf-8") as f:
    raw = f.read()
parts = [p.strip() for p in re.split(r"\n(?=Текст\s+\d+\.)", raw) if p.strip()]
print("num texts:", len(parts))

tmp = tempfile.mkdtemp(prefix="amanda_nauka_all_")
base = os.path.join(tmp, "base.json")
draft = os.path.join(tmp, "learned.json")
with open(base, "w", encoding="utf-8") as f:
    json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
with open(draft, "w", encoding="utf-8") as f:
    json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)

w = AmandaWriter(base_path=base, draft_path=draft)
for i, p in enumerate(parts, 1):
    t0 = time.time()
    st = TextTeacher(writer=w).train(p)
    t1 = time.time()
    print(f"\n=== TEXT {i} ({round(t1-t0,1)}s) stats: {st}")

merge_learned(base_path=base, draft_path=draft)
with open(base, encoding="utf-8") as f:
    merged = json.load(f)
print("\n=== FINAL ===")
print("entities:", len(merged["entities"]), "synapses:", len(merged["synapses"]))
ids = {l: m["id"] for l, m in merged["entities"].items() if isinstance(m, dict) and m.get("id")}
rev = {v: k for k, v in ids.items()}
for s in merged["synapses"]:
    src = rev.get(int(s.get("source"))); tgt = rev.get(int(s.get("target")))
    print(f"  {src} --{s.get('rel')}--> {tgt}")
