#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка новых научных связок: обучение целевых фраз, вывод синапсов."""
import json, os, sys, shutil, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher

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
    # анти-тесты (по боссу): не должны давать синапсов
    "Возникает сила трения.",
    "Он влияет на неё.",
    "Глюкоза служит источником энергии.",
]

tmp = tempfile.mkdtemp(prefix="amanda_nauka_")
base = os.path.join(tmp, "base.json")
draft = os.path.join(tmp, "learned.json")
with open(base, "w", encoding="utf-8") as f:
    json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
with open(draft, "w", encoding="utf-8") as f:
    json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
w = AmandaWriter(base_path=base, draft_path=draft)
for p in PHRASES:
    TextTeacher(writer=w).train(p)
merge_learned(base_path=base, draft_path=draft)
d = json.load(open(base, encoding="utf-8"))
ids = {l: m["id"] for l, m in d["entities"].items()}
rev = {m["id"]: l for l, m in d["entities"].items()}
print("entities:", len(ids), "synapses:", len(d["synapses"]))
print("\n=== SYNAPSES ===")
for s in d["synapses"]:
    src = rev.get(int(s["source"]), "?")
    tgt = rev.get(int(s["target"]), "?")
    print(f"  {src} --{s['rel']}--> {tgt}")
shutil.rmtree(tmp, ignore_errors=True)
