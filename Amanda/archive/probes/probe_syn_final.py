#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, sys
sys.path.insert(0, "/home/tohter/LipidQwen/Amanda")
from simulate import DATA

d = json.load(open(DATA, encoding="utf-8"))
rev = {m["id"]: l for l, m in d["entities"].items()}
print("entities:", len(d["entities"]), "synapses:", len(d["synapses"]))
print("=== ALL SYNAPSES ===")
for s in d["synapses"]:
    print(f"  {rev.get(int(s['source']))} --{s['rel']}--> {rev.get(int(s['target']))}")
