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
from engine.meta import BaseContext

# один раз компилируем базу для подписей (леммы<->id, ящики)
_GRAPH = None
_CTX = None


def _graph():
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = simulate._build_graph()
    return _GRAPH


def _ctx():
    global _CTX
    if _CTX is None:
        _CTX = BaseContext(_graph())
    return _CTX


def _box_label(box_id: int) -> str:
    """Лемма-подпись ящика (или id), для читаемости отчёта."""
    for lem, meta in _ctx().base.get("entities", {}).items():
        if isinstance(meta, dict) and int(meta.get("id", 0)) == box_id:
            return lem
    return str(box_id)


def _box_states(r: dict) -> list:
    """Текущие состояния ящиков из thought: (label, value, scope)."""
    out = []
    for s in r.get("thought", {}).get("box_states", []):
        lab = _box_label(int(s.get("box_id", 0)))
        scope = " / ".join(f"{k}={v}" for k, v in
                            s.get("scope", {}).items())
        out.append(f"  • {lab}[{s.get('box_id')}] = {s.get('value')}"
                   + (f"  ({scope})" if scope else ""))
    return out


def _emotions(r: dict) -> list:
    """Эмоциональные шкалы участников из thought."""
    out = []
    emo_vars = []
    kb = next((b for b in _ctx().base.get("entities", {}).values()
               if isinstance(b, dict) and b.get("kind") == "emotion"), None)
    if isinstance(kb, dict):
        emo_vars = kb.get("variables", ["good", "bad"])
    for e in r.get("thought", {}).get("emotions", []):
        lab = _ctx().label(int(e.get("entity", 0)))
        vals = " ".join(f"{v}={e.get(v, 0)}" for v in emo_vars)
        out.append(f"  • {lab}: {vals.strip()}")
    return out


def _knowledge(r: dict) -> list:
    """Знания участников из thought: (label, content-concept, about)."""
    out = []
    for eid_str, stack in r.get("thought", {}).get("knowledge", {}).items():
        lab = _ctx().label(int(eid_str))
        for k in stack:
            c = _box_label(int(k.get("content", 0)))
            about = _ctx().label(int(k.get("about", 0)))
            out.append(f"  • {lab} знает [{c}] о «{about}» (ев. {k.get('event_index')})")
    return out


def _expectations(r: dict) -> list:
    out = []
    for key, val in r.get("thought", {}).get("expectations", {}).items():
        if not val:
            continue
        # ключ — кортеж (holder, about) в безопасном строковом виде
        out.append(f"  • ожидание {key} = {val}")
    return out


def _fmt_report(r: dict) -> str:
    lines = []
    if r.get("answer"):
        lines.append("=== ОТВЕТ НА ВОПРОС ===")
        if r.get("question"):
            lines.append(f"  Вопрос: {r['question']}")
        lines.append(f"  Статус: {r.get('answer_status')}")
        lines.append(f"  {r['answer']}")
        lines.append("")
    if r.get("history"):
        lines.append("=== ИСТОРИЯ (прогнана по тикам) ===")
        lines.append(f"  {r['history']}")
        lines.append("")
    lines.append("=== АКТИВНЫЕ ЯЩИКИ ===")
    lines.append(f"  {r.get('thought', {}).get('active_box_ids', [])}")
    lines.append("\n=== СОСТОЯНИЯ ЯЩИКОВ (box_states) ===")
    bs = _box_states(r)
    lines.extend(bs if bs else ["  (нет)"])
    lines.append("\n=== ЭМОЦИИ ===")
    em = _emotions(r)
    lines.extend(em if em else ["  (нет)"])
    lines.append("\n=== ЗНАНИЯ (knowledge) ===")
    kn = _knowledge(r)
    lines.extend(kn if kn else ["  (нет)"])
    lines.append("\n=== ОЖИДАНИЯ (expectations) ===")
    ex = _expectations(r)
    lines.extend(ex if ex else ["  (нет)"])
    lines.append("\n=== ДИНАМИЧЕСКИЕ СИНАПСЫ ===")
    for s in r.get("thought", {}).get("dynamic_synapses", []):
        lines.append(f"  • {s}")
    lines.append(f"\n(сработавших синапсов: {len(r.get('thought', {}).get('matched_synapses', []))})")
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