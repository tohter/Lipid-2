#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
АКТИВНЫЙ движок — сквозной тест на двух предложениях из CatCanary.

Предложения:
  1. «Кошка дружно жила с канарейкой и весело с ней играла.»
  2. «Кошка разрабатывала искусственный интеллект и поделилась секретами
     проекта с канарейкой, просила никому не рассказывать.»

Вход — события в числовом виде (субъект/действие/объект через кодек).
Движок АКТИВНО возбуждается по триггерам и строит две линии:
  Relations (>=2 animated)  и  Доверие (word.key_box='доверие').
"""
import sys, json, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "Amanda"))
from engine.active import ActiveEngine

BASE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "Amanda", "data", "lipid_base.json")


def build():
    """Лемма -> id из базы. Компилируем JSON в бинарник и грузим движок из него."""
    # движок теперь работает с БИНАРНОЙ базой .amnda (главный принцип)
    import tempfile, os as _os
    jf = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    jf = os.path.join(jf, "Amanda", "data", "lipid_base.json")
    from engine.compiler import compile_file
    tmp = tempfile.mktemp(suffix=".amnda")
    compile_file(jf, tmp)
    eng = ActiveEngine.from_file(tmp)
    _os.unlink(tmp)
    base = eng.base
    eid = {lem: meta["id"] for lem, meta in base["entities"].items()}
    return base, eid, eng


def main():
    base, eid, eng = build()

    # два предложения -> события (числовые через кодек/базу)
    events = [
        # Предложение 1: жила вместе (близость +50)
        {"subject": eid["кошка"], "action": eid["жить"],
         "obj": eid["канарейка"], "text": "Кошка дружно жила с канарейкой",
         "negated": False},
        # Предложение 1: весело играла (+50)
        {"subject": eid["кошка"], "action": eid["играть"],
         "obj": eid["канарейка"], "text": "весело с ней играла",
         "negated": False},
        # Предложение 2: поделилась секретом (триггер доверия, private)
        {"subject": eid["кошка"], "action": eid["поделиться"],
         "obj": eid["канарейка"], "about": eid["секрет"],
         "text": "поделилась секретами проекта с канарейкой",
         "negated": False},
        # Предложение 2: просила никому не рассказывать (ожидание)
        {"subject": eid["кошка"], "action": eid["просить"],
         "obj": 0, "text": "просила никому не рассказывать",
         "negated": True},
    ]

    eng.feed(events)
    r = eng.report()
    print("=" * 66)
    print("АКТИВНЫЙ ДВИЖОК — результат на двух предложениях")
    print("=" * 66)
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
    if r["trust"]:
        for c in r["trust"]:
            print(f"  {c['who']} доверяет {c['whom']} "
                  f"(предмет «{c['about']}») сила {c['strength']} флаг {c['flag']}")
    else:
        print("  (нет доверительных карточек)")

    print("\n--- ЛИНИЯ RELATIONS (ожидание/реальность) ---")
    for rel in r["relations"]:
        print(f"  {rel['entity']}: близость {rel['closeness']} "
              f"ожидание={rel['expectation']}")

    # ── проверки (контракт) ─────────────────────────────────────────────
    ok = True
    def check(name, cond):
        nonlocal ok
        print(f"  [{'OK' if cond else 'FAIL'}] {name}")
        if not cond:
            ok = False

    print("\n--- ПРОВЕРКИ КОНТРАКТА ---")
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