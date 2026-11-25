#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
simulate.py — СБОРКА движения: русский текст -> состояние мира.

Единая точка запуска симуляции. GUI и тесты пользуются ЭТОЙ функцией,
чтобы не дублировать логику сборки. Вся настройка — в базе данных
(Amanda/data/lipid_base.json); движок читает из бинарника .amnda.
"""
import json
import os
import tempfile

from engine.compiler import compile_file
from engine.active import ActiveEngine
from lang.ru.understand import understand

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "data", "lipid_base.json")


def _ctx(eng: ActiveEngine) -> dict:
    """Контекст для понималки: лемма->id, ключ. слова, глаголы общения."""
    eid = eng.eid
    key_box_words = {lem for lem, meta in eng.base["entities"].items()
                     if meta.get("key_box")}
    comm_verbs = set()
    tb = eng.base["boxes"].get("доверие", {})
    for grp in (tb.get("raise", {}), tb.get("betray", {})):
        comm_verbs.update(grp.keys())
    for lem, meta in eng.base["entities"].items():
        if meta.get("semantic") == "communication":
            comm_verbs.add(lem)
    return {"eid": eid, "key_box_words": key_box_words,
            "comm_verbs": comm_verbs}


def run(text: str) -> dict:
    """text -> отчёт симуляции (для GUI и тестов)."""
    tmp = tempfile.mktemp(suffix=".amnda")
    try:
        compile_file(DATA, tmp)
        eng = ActiveEngine.from_file(tmp)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    events = understand(text, _ctx(eng))
    eng.feed(events)
    return eng.report()


def run_engine_events(eng: ActiveEngine, events: list) -> dict:
    """Прогнать уже готовые события через движок."""
    eng.feed(events)
    return eng.report()


if __name__ == "__main__":
    TEXT = ("Кошка дружно жила с канарейкой и весело с ней играла. "
            "Кошка разрабатывала искусственный интеллект и поделилась "
            "секретами проекта с канарейкой, просила никому не рассказывать.")
    r = run(TEXT)
    print("ЛИНИИ:")
    for line in r["lines"]:
        print("  •", line)
    print("\nНАСТРОЕНИЕ:", r["mood"])
    print("БЛИЗОСТЬ:", r["closeness"])
    print("ДОВЕРИЕ:", r["trust"])
    print("RELATIONS:", r["relations"])