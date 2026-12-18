#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Демо-прогон simulate: рассказ про кошку и канарейку.

Вынесено из simulate.py (__main__), чтобы в движке не было предметных слов
рассказа. Запуск:

    AMANDA_OFFLINE=1 ../.venv/bin/python tools/simulate_demo.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("AMANDA_OFFLINE", "1")

import simulate

TEXT = ("Кошка дружно жила с канарейкой и весело с ней играла. "
        "Кошка разрабатывала искусственный интеллект и поделилась "
        "секретами проекта с канарейкой, просила никому не рассказывать.")

r = simulate.run(TEXT)
t = r["thought"]
print("СОБЫТИЙ:", len(r["events"]))
print("EMOTIONS:", t.get("emotions"))
print("BOX_STATES:", t.get("box_states"))
print("KNOWLEDGE:", t.get("knowledge"))
print("EXPECTATIONS:", t.get("expectations"))
