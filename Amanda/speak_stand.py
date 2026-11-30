#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
speak_stand.py — ИЗОЛИРОВАННЫЙ СТЕНД ГОВОРИЛКИ.

Запускает lang/ru/speak_answer.py НАПРЯМУЮ, БЕЗ движка и понималки.
Подаёт ей произвольные struct (сырые данные) и показывает, что она пишет.

Зачем:
  Говорилка — чистая функция speak_answer(struct, verb_lem, status, entities).
  Она не вызывает движок и понималку — вход только словарь struct + база.
  Значит её можно тренировать говорить связно, подавая любые struct руками,
  не гоняя всю модель и не придумывая end-to-end тестов.

Первый сценарий — слова Блока «Ночь, улица, фонарь, аптека».
"""
import json
import random
import sys

from lang.ru.speak_answer import speak_answer


def load_entities(path: str = "data/lipid_base.json") -> dict:
    """Карточки сущностей из базы (для рандомного выбора синонимов)."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)["entities"]


def show(title: str, struct: dict, verb: str = "",
         entities: dict | None = None):
    """Скормить говорилке один struct и напечатать её ответ."""
    random.seed(7)
    out = speak_answer(struct, verb, entities=entities)
    print(f"  [{title}]")
    print(f"    struct : {struct}")
    print(f"    говорит: {out}\n")


def main():
    entities = load_entities()
    print("=== ИЗОЛИРОВАННЫЙ СТЕНД ГОВОРИЛКИ ===\n")
    print("Только чистая говорилка: struct сочиняю сам, движок и понималка")
    print("НЕ участвуют. Слова могут быть даже не из базы (ночь/улица/...).\n")

    # ── ПЕРВОЕ ИСПЫТАНИЕ: «Ночь, улица, фонарь, аптека» (Блок) ──
    show("просто назвать 4 сущности (entity)",
         {"type": "composite", "who": "ночь",
          "facts": [
              {"kind": "entity", "who": "ночь"},
              {"kind": "entity", "who": "улица"},
              {"kind": "entity", "who": "фонарь"},
              {"kind": "entity", "who": "аптека"},
          ]},
         entities=entities)

    show("кто + что + verb (ночь освещала улицу)",
         {"type": "", "who": "ночь", "what": "улица", "verb": "освещать"},
         verb="освещать", entities=entities)

    show("кто + verb + что (фонарь светит)",
         {"type": "", "who": "фонарь", "what": "улица", "verb": "светить"},
         verb="светить", entities=entities)

    show("composite с фактами знания/эмоции",
         {"type": "composite", "who": "ночь", "what": "фонарь",
          "verb": "светить",
          "facts": [
              {"kind": "knowledge", "who": "ночь", "what": "улица",
               "about": "фонарь"},
              {"kind": "emotion", "who": "ночь", "emotion": "тоска",
               "bad": 230},
          ]},
         entities=entities)

    # ── ещё чистые испытания: разные роды/падежи ──
    show("девочка читала книгу (ж.р., вин.п.)",
         {"type": "", "who": "девочка", "what": "книга",
          "verb": "читать"},
         verb="читать", entities=entities)

    show("мальчик бросал мяч (м.р., вин.п.)",
         {"type": "", "who": "мальчик", "what": "мяч",
          "verb": "бросать"},
         verb="бросать", entities=entities)

    show("окно открывалось ветром (ср.р., твор.п.)",
         {"type": "", "who": "окно", "what": "ветер",
          "verb": "открываться"},
         verb="открываться", entities=entities)

    show("композиция с двумя фактами knowledge",
         {"type": "composite", "who": "ночь", "what": "фонарь",
          "verb": "освещать",
          "facts": [
              {"kind": "knowledge", "who": "ночь", "what": "аптека",
               "about": "лекарство"},
              {"kind": "knowledge", "who": "улица", "what": "фонарь",
               "about": "свет"},
          ]},
         entities=entities)


if __name__ == "__main__":
    main()