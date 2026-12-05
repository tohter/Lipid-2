#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ретрайнинг nauka.txt (4 текста) поверх data/lipid_base.json.
Бэкап уже сделан в /tmp/lipid_base_backup_pre_nauka.json.
Прогресс сохраняется после каждого текста."""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher

ROOT = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(ROOT, "data", "lipid_base.json")
DRAFT = os.path.join(ROOT, "data", "learned_nauka_draft.json")
NAUKA = os.path.join(ROOT, "nauka.txt")

def split_texts(path):
    text = open(path, encoding="utf-8").read()
    # заголовки «Текст N.»
    parts = re.split(r"(?m)^\s*Текст\s*\d+\s*\.", text)
    return [p.strip() for p in parts if p.strip()]

def main():
    if not os.path.exists(BASE):
        print("no base", BASE)
        sys.exit(1)
    texts = split_texts(NAUKA)
    print("texts:", len(texts))
    # черновик накапливает обучение; merge после каждого текста
    if os.path.exists(DRAFT):
        draft = json.load(open(DRAFT, encoding="utf-8"))
    else:
        draft = {"entities": {}, "synapses": []}
    for idx, txt in enumerate(texts, 1):
        t0 = time.time()
        w = AmandaWriter(base_path=BASE, draft_path=DRAFT)
        w.draft = draft
        st = TextTeacher(writer=w).train(txt)
        # прогресс: сохранить черновик и слить в базу
        w.save()
        merge_learned(base_path=BASE, draft_path=DRAFT)
        # очистить черновик для следующего текста
        draft = {"entities": {}, "synapses": []}
        json.dump(draft, open(DRAFT, "w", encoding="utf-8"), ensure_ascii=False)
        d = json.load(open(BASE, encoding="utf-8"))
        print(f"[{idx}] entities={len(d['entities'])} synapses={len(d['synapses'])} "
              f"stats={ {k:v for k,v in st.items() if v} } time={time.time()-t0:.1f}s")
    # финал
    if os.path.exists(DRAFT):
        os.unlink(DRAFT)
    d = json.load(open(BASE, encoding="utf-8"))
    print("FINAL entities:", len(d["entities"]), "synapses:", len(d["synapses"]))

if __name__ == "__main__":
    main()
