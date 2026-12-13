#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка ответов на научные вопросы по энциклопедическому режиму."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher
from simulate import ask

PHRASES = [
    "На сплочённость группы напрямую влияют уровень доверия, прозрачность задач и предсказуемость обратной связи.",
    "Неопределённость, конкуренция и претензии усиливают напряжение и провоцируют конфликты.",
    "Сила трения скольжения зависит от природы и шероховатости материалов, наличия смазки и силы давления.",
    "Микронеровности и межмолекулярное взаимодействие создают сопротивление сдвигу.",
    "Для фотосинтеза необходимы свет, вода и углекислый газ.",
    "Движение плит обусловлено конвективными потоками.",
    "Глюкоза создаётся из углекислого газа и воды.",
    "Смазка уменьшает трение.",
    "Колёса, подшипники и ролики позволяют перемещать тяжёлые грузы.",
    "Сила трения препятствует перемещению.",
    "Разрядка напряжений порождает землетрясения.",
    "Трение качения создаёт меньшее сопротивление, чем трение скольжения.",
    "Вулканическая активность вызвана движением магмы.",
    "Модель дрейфа материков описывает движение литосферных плит.",
]

QUESTIONS = [
    "Что необходимо для фотосинтеза?",
    "Что вызывает землетрясения?",
    "Что усиливает напряжение в коллективе?",
    "Что влияет на сплочённость группы?",
    "Что уменьшает трение?",
    "Что зависит от шероховатости материалов?",
    "Что создаёт сопротивление сдвигу?",
    "Из чего создаётся глюкоза?",
    "Что вызывает вулканическую активность?",
]

tmp = tempfile.mkdtemp(prefix="amanda_q2_")
base = os.path.join(tmp, "base.json")
draft = os.path.join(tmp, "learned.json")
for p in (base, draft):
    open(p, "w", encoding="utf-8").write(json.dumps({"entities": {}, "synapses": []}, ensure_ascii=False))
w = AmandaWriter(base_path=base, draft_path=draft)
for ph in PHRASES:
    TextTeacher(writer=w).train(ph)
merge_learned(base_path=base, draft_path=draft)
d = json.load(open(base, encoding="utf-8"))
rev = {m["id"]: l for l, m in d["entities"].items()}
print("synapses:", len(d["synapses"]))
for s in d["synapses"]:
    print(f"  {rev.get(int(s['source']))} --{s['rel']}--> {rev.get(int(s['target']))}")
print("\n=== QUESTIONS ===")
for q in QUESTIONS:
    try:
        r = ask(q)
        print(f"Q: {q}\n  -> {r.get('type')}/{r.get('sub')} who={r.get('who')} list={r.get('list')}")
    except Exception as e:
        print(f"Q: {q}\n  !! {type(e).__name__}: {e}")
shutil.rmtree(tmp, ignore_errors=True)
