#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ui/main_gui.py — ГЛАВНОЕ ОКНО Amanda.

Простое окно симуляции: поле ввода русского текста + вывод состояния мира
(активированные линии, настроение, близость, доверие, relations).

Вся ЛОГИКА — в simulate.run (тестируется без дисплея). Здесь только Tk:
ввод текста -> simulate.run -> текстовое поле с результатом.
"""
import os
import sys
import tkinter as tk
from tkinter import scrolledtext, ttk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import simulate


def _fmt_report(r: dict) -> str:
    lines = []
    # ответ на вопрос — человеческий текст через говорилку
    if r.get("answer"):
        lines.append("=== ОТВЕТ НА ВОПРОС ===")
        if r.get("question"):
            lines.append(f"  Вопрос: {r['question']}")
        lines.append(f"  {r['answer']}")
        lines.append("")
    if r.get("history"):
        lines.append("=== ИСТОРИЯ (прогнана по тикам) ===")
        lines.append(f"  {r['history']}")
        lines.append("")
    lines.append("=== АКТИВИРОВАННЫЕ ЛИНИИ ===")
    for line in r.get("lines", []):
        lines.append(f"  • {line}")
    lines.append("\n=== НАСТРОЕНИЕ (mood) ===")
    for who, m in r.get("mood", {}).items():
        lines.append(f"  {who}: хорошее={m['good']} плохое={m['bad']}")
    lines.append("\n=== БЛИЗОСТЬ (closeness) ===")
    for pair, v in r.get("closeness", {}).items():
        lines.append(f"  {pair}: {v}/255")
    lines.append("\n=== ЛИНИЯ ДОВЕРИЯ (trust) ===")
    for c in r.get("trust", []):
        lines.append(f"  {c['who']} доверяет {c['whom']} "
                     f"(предмет «{c['about']}») сила {c['strength']} "
                     f"флаг {c.get('flag')}")
    lines.append("\n=== ЛИНИЯ RELATIONS (ожидание) ===")
    for rel in r.get("relations", []):
        lines.append(f"  {rel['entity']}: близость {rel['closeness']} "
                     f"ожидание={rel['expectation']}")
    lines.append(f"\n(тиков: {r.get('ticks', 0)})")
    return "\n".join(lines)


class AmandaGUI:
    """Главное окно Amanda."""

    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Amanda — активный движок на ящиках и синапсах")

        frame = ttk.Frame(root, padding=10)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Русский текст (события для симуляции):").pack(
            anchor="w")
        self.input = scrolledtext.ScrolledText(frame, height=6)
        self.input.pack(fill="x", pady=5)
        self.input.insert("1.0",
                          "Кошка дружно жила с канарейкой и весело с ней "
                          "играла. Кошка разрабатывала искусственный "
                          "интеллект и поделилась секретами проекта с "
                          "канарейкой, просила никому не рассказывать. В один "
                          "прекрасный день кошка видит, как канарейка сидит у "
                          "открытой форточки и на всю улицу рассказывает детали "
                          "своего проекта. Кошка разозлилась и сожрала "
                          "канарейку. Почему кошка сожрала канарейку?")

        btns = ttk.Frame(frame)
        btns.pack(fill="x", pady=5)
        ttk.Button(btns, text="Запустить симуляцию",
                   command=self._run).pack(side="left")
        ttk.Button(btns, text="Очистить",
                   command=self._clear).pack(side="left", padx=8)

        ttk.Label(frame, text="Состояние мира после прогона:").pack(anchor="w")
        self.output = scrolledtext.ScrolledText(frame, height=22,
                                                state="disabled")
        self.output.pack(fill="both", expand=True, pady=5)

    def _run(self):
        text = self.input.get("1.0", "end").strip()
        # если есть вопрос — полный контур с говорилкой, иначе прогон
        res = simulate.ask(text)
        self.output.config(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("1.0", _fmt_report(res))
        self.output.config(state="disabled")

    def _clear(self):
        self.output.config(state="normal")
        self.output.delete("1.0", "end")
        self.output.config(state="disabled")


def main():
    root = tk.Tk()
    AmandaGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()