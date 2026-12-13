#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Диагностика скорости: обучаем Текст 1 с печатью времени на каждый concept."""
import json, os, sys, re, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher
from teachers import lexicon
import tempfile

with open("/home/tohter/LipidQwen/Amanda/nauka.txt", encoding="utf-8") as f:
    raw = f.read()
parts = [p.strip() for p in re.split(r"\n(?=Текст\s+\d+\.)", raw) if p.strip()]
text = parts[0]

# ручная трассировка _teach_new_words
tt = TextTeacher(writer=None)
context = tt._text_context(text)
concepts = sorted(set(tt._extract_concepts(text)))
print("concepts:", len(concepts))

# предзаполняем кеш сессий RuWordNet для сравнения
t0 = time.time()
for c in concepts:
    lexicon._synsets_of(c)
print(f"ruwordnet synsets for all: {round(time.time()-t0,1)}s")

# замер одного ruwordnet_pick для многозначных (без сети не получится; просто симуляция)
# считаем сколько слов многозначны
multi = [c for c in concepts if len(lexicon._synsets_of(c)) > 1]
no_syn = [c for c in concepts if not lexicon._synsets_of(c)]
no_desc = [c for c in concepts if lexicon._synsets_of(c) and not any(s.get("definition") for s in lexicon._synsets_of(c))]
print("multi:", len(multi), "no_syn:", len(no_syn), "no_desc:", len(no_desc))
