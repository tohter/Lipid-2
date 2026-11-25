#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
АКТИВНЫЙ ДВИЖОК — сквозной тест на двух предложениях из CatCanary.

Полный контур:  русский текст → понималка (lang/ru/understand) → события
(числа через базу) → активный движок (из бинарника .amnda) → две линии
relations и доверие.

Предложения:
  1. «Кошка дружно жила с канарейкой и весело с ней играла.»
  2. «Кошка разрабатывала искусственный интеллект и поделилась секретами
     проекта с канарейкой, просила никому не рассказывать.»
"""
import sys, os, json, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "Amanda"))

from engine.compiler import compile_file
from engine.active import ActiveEngine
from lang.ru.understand import understand

BASE = os.path.join(ROOT, "Amanda", "data", "lipid_base.json")
TEXT = ("Кошка дружно жила с канарейкой и весело с ней играла. "
        "Кошка разрабатывала искусственный интеллект и поделилась секретами "
        "проекта с канарейкой, просила никому не рассказывать.")


def build_engine():
    """Компилируем базу в бинарник и грузим движок из него."""
    tmp = tempfile.mktemp(suffix=".amnda")
    compile_file(BASE, tmp)
    eng = ActiveEngine.from_file(tmp)
    os.unlink(tmp)
    return eng


def make_base_context(eng):
    """Из движка строим контекст для понималки: лемма->id, ключ. слова."""
    eid = eng.eid
    key_box_words = {lem for lem, meta in eng.base["entities"].items()
                     if meta.get("key_box")}
    # глаголы общения — из ящика доверия + семантика communication
    comm_verbs = set()
    tb = eng.base["boxes"].get("доверие", {})
    for grp in (tb.get("raise", {}), tb.get("betray", {})):
        comm_verbs.update(grp.keys())
    for lem, meta in eng.base["entities"].items():
        if meta.get("semantic") == "communication":
            comm_verbs.add(lem)
    return {"eid": eid, "key_box_words": key_box_words,
            "comm_verbs": comm_verbs}


def main():
    eng = build_engine()
    ctx = make_base_context(eng)

    # русский текст -> события
    events = understand(TEXT, ctx)
    print("=" * 66)
    print("СКВОЗНОЙ ТЕСТ: текст -> понималка -> движок")
    print("=" * 66)
    print("\n--- ПОНЯТЫЕ СОБЫТИЯ (из текста) ---")
    for ev in events:
        print("  •", eng.label(ev["subject"]), "-", eng.label(ev["action"]),
              "->", eng.label(ev.get("recipient") or ev.get("obj")) or "(нет)",
              "| about:", eng.label(ev.get("about")) or "-",
              "| neg:", ev.get("negated"))

    # движок прогоняет события по тикам
    eng.feed(events)
    r = eng.report()

    print("\n--- АКТИВИРОВАННЫЕ ЛИНИИ (журнал) ---")
    for line in r["lines"]:
        print("  •", line)

    print("\n--- НАСТРОЕНИЕ (mood) ---")
    for who, m in r["mood"].items():
        print(f"  {who}: хорошее={m['good']} плохое={m['bad']}")

    print("\n--- БЛИЗОСТЬ (closeness) ---")
    for pair, v in r["closeness"].items():
        print(f"  {pair}: {v}/255")

    print("\n--- ЛИНИЯ ДОВЕРИЯ (trust) ---")
    for c in r["trust"]:
        print(f"  {c['who']} доверяет {c['whom']} "
              f"(предмет «{c['about']}») сила {c['strength']} флаг {c['flag']}")

    print("\n--- ЛИНИЯ RELATIONS (ожидание) ---")
    for rel in r["relations"]:
        print(f"  {rel['entity']}: близость {rel['closeness']} "
              f"ожидание={rel['expectation']}")

    # ── проверки контракта ──────────────────────────────────────────────
    ok = True
    def check(name, cond):
        nonlocal ok
        print(f"  [{'OK' if cond else 'FAIL'}] {name}")
        if not cond:
            ok = False

    print("\n--- ПРОВЕРКИ КОНТРАКТА ---")
    check("понималка дала >=4 события (жить, играть, поделиться, просить)",
          len(events) >= 4)
    check("близость кошка~канарейка = 100 (50 жить + 50 играть)",
          r["closeness"].get("кошка~канарейка") == 100)
    check("доверие кошка->канарейка сила 160 на секрет",
          any(c["who"] == "кошка" and c["whom"] == "канарейка"
              and c["strength"] == 160 and c["about"] == "секрет"
              for c in r["trust"]))
    check("канарейке приятнее доверия (хорошее >= кошки)",
          r["mood"]["канарейка"]["good"] >= r["mood"]["кошка"]["good"])
    check("relations: ожидание неразглашения у кошки",
          any(rel["entity"] == "кошка"
              and rel["expectation"] == {"keep_secret": True}
              for rel in r["relations"]))
    print("\nИТОГ:", "ВСЁ ОК ✓" if ok else "ЕСТЬ ПРОБЛЕМЫ ✗")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())