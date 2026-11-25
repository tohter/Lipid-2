#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_catcanary.py — полный контур CatCanary: история+вопрос -> человеческий ответ.

Проверяет логический итог истории: предательство канарейкой секрета
(«на всю улицу») обрушивает доверие кошки до 0, злость растёт по тикам,
кошка переходит в агрессию («сожрала») и движок отвечает на вопрос
человеческим русским текстом через говорилку.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import simulate

FULL = (
    "Кошка дружно жила с канарейкой и весело с ней играла. "
    "Кошка разрабатывала искусственный интеллект и поделилась секретами "
    "проекта с канарейкой, просила никому не рассказывать. "
    "В один прекрасный день кошка видит, как канарейка сидит у открытой "
    "форточки и на всю улицу рассказывает детали своего проекта. "
    "Кошка разозлилась и сожрала канарейку. "
    "Почему кошка сожрала канарейку?"
)


def main() -> int:
    ok = True
    r = simulate.ask(FULL)
    lines = r["lines"]
    report = r["report"]

    def check(name, cond):
        nonlocal ok
        ok = ok and bool(cond)
        print(f"  [{'OK' if cond else 'FAIL'}] {name}")

    print("--- ПОЛНАЯ ИСТОРИЯ ---")
    print("  вопрос: ", r["question"])

    print("--- АКТИВИРОВАННЫЕ ЛИНИИ (по тикам) ---")
    for line in lines:
        print("  •", line)

    print("--- ОТВЕТ (говорилка) ---")
    print(" ", r["answer"])

    print("--- ПРОВЕРКИ КОНТРАКТА ---")
    check("история и вопрос разделены", bool(r["history"]) and bool(r["question"]))
    check("предательство зафиксировано", any("ПРЕДАТЕЛЬСТВО" in l for l in lines))
    check("агрессия достигнута", any(l.startswith("aggression:") for l in lines))
    check("доверие обрушилось до 0",
          any(c["strength"] == 0 for c in report["trust"]))
    check("кошка в злости (bad > 0)",
          report["mood"].get("кошка", {}).get("bad", 0) > 0)
    check("ответ — человеческий текст (говорилка)",
          isinstance(r["answer"], str)
          and "потому что" in r["answer"]
          and "канарейк" in r["answer"])

    print("\nИТОГ:", "ВСЁ ОК ✓" if ok else "ЕСТЬ ПРОБЛЕМЫ ✗")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())