#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка усвоения: задаём простые вопросы к базе, построенной учителем
из 4 научных текстов. Базу строим заново из nauka.txt (быстро: кеш уже на
диске), затем simulate.ask."""
import json, os, sys, re, tempfile, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import simulate
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher

with open("nauka.txt", encoding="utf-8") as f:
    raw = f.read()
parts = [p.strip() for p in re.split(r"\n(?=Текст\s+\d+\.)", raw) if p.strip()]

tmp = tempfile.mkdtemp(prefix="amanda_nauka_q_")
base = os.path.join(tmp, "base.json")
draft = os.path.join(tmp, "learned.json")
shutil.copy(simulate.DATA, base)
with open(draft, "w", encoding="utf-8") as f:
    json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
w = AmandaWriter(base_path=base, draft_path=draft)
for p in parts:
    TextTeacher(writer=w).train(p)
merge_learned(base_path=base, draft_path=draft)
with open(base, encoding="utf-8") as f:
    d = json.load(f)
print("final entities:", len(d["entities"]), "synapses:", len(d["synapses"]))

_saved = simulate.DATA
simulate.DATA = base
Q = [
    "Из чего создаётся глюкоза?",
    "Что необходимо для фотосинтеза?",
    "Что вызывает землетрясения?",
    "Что вызывает вулканическую активность?",
    "Что усиливает напряжение в коллективе?",
    "Что влияет на сплочённость группы?",
    "Что уменьшает трение?",
    "Что позволяет перемещать тяжёлые грузы?",
    "Что зависит от шероховатости материалов?",
    "Что создаёт сопротивление сдвигу?",
]
for q in Q:
    r = simulate.ask(q)
    print(f"\nQ: {q}\n  -> {r.get('answer_status')} | {r.get('answer','')}")
simulate.DATA = _saved
shutil.rmtree(tmp, ignore_errors=True)
