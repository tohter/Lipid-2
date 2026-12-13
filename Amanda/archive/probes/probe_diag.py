#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Диагностика: для текста 1 (психология) считаем, сколько слов требуют
Wiktionary (нет RuWordNet description / многозначны). БЕЗ сети."""
import json, os, sys, re, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from teachers import lexicon
from teachers.train_text import TextTeacher

with open("/home/tohter/LipidQwen/Amanda/nauka.txt", encoding="utf-8") as f:
    raw = f.read()
parts = [p.strip() for p in re.split(r"\n(?=Текст\s+\d+\.)", raw) if p.strip()]
text = parts[0]  # Текст 1. Психология

tt = TextTeacher(writer=None)
context = tt._text_context(text)
concepts = sorted(set(tt._extract_concepts(text)))
print("total concepts:", len(concepts))

t0 = time.time()
needs_wikt = []
has_desc = []
for c in concepts:
    syns = lexicon._synsets_of(c)
    if not syns:
        needs_wikt.append((c, "no synsets"))
        continue
    # есть ли хоть один синсет с описанием
    if any(s.get("definition") for s in syns):
        has_desc.append(c)
    else:
        needs_wikt.append((c, "no ruw desc"))
    if len(syns) > 1:
        # многозначное — слабый сигнал тянет _wikt_desc_words
        needs_wikt.append((c, f"multi({len(syns)})"))
t1 = time.time()
print(f"scan time: {round(t1-t0,1)}s")
print("with ruw description:", len(has_desc))
print("NEEDS Wiktionary:", len(set(l for l,_ in needs_wikt)))
print("  reasons:", {r: sum(1 for _,rr in needs_wikt if rr==r) for _,rr in needs_wikt})
print("  examples:", sorted(set(l for l,r in needs_wikt))[:40])
