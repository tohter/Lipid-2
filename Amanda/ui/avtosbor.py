#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ТЕСТОВОЕ ОКНО АВТОСБОРЩИКА КАРТОЧЕК (ручная возня с одним словом).

Три вещи: поле ввода слова, кнопка «Собрать», окно вывода карточки.
Окно НИЧЕГО не пишет в базу — только зовёт `tools.cards_autobuild.build_cards`
(он тоже только читает источники) и показывает, что получилось:

  * готовые карточки (по карточке на значение — полисемия);
  * спорные (с причиной: решит модель/человек);
  * синонимы-ссылки (слово — форма канона: «пруха» → «удача»).

Запуск:
  cd /home/tohter/LipidQwen && .venv/bin/python Amanda/ui/avtosbor.py
  cd /home/tohter/LipidQwen && .venv/bin/python -m ui.avtosbor
"""
from __future__ import annotations

import json
import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

BG = "#2d2d2d"
BG_PANEL = "#252526"
BG_INPUT = "#1e1e1e"
FG = "#e0e0e0"
FG_DIM = "#8a8a8a"
ACCENT = "#ff4081"
OK = "#4ecdc4"
WARN = "#e5c07b"


def _load_builder():
    """Ленивый импорт автосборщика (тяжёлые источники — без них окно живо)."""
    from tools import cards_autobuild as ca
    return ca


def format_result(word, cards, aliases, sporn):
    """Человекочитаемый текст: карточки, спорные, синонимы-ссылки."""
    out = []
    out.append("слово: %s" % word)
    out.append("готово: %d   спорных: %d   синонимов-ссылок: %d"
               % (len(cards), len(sporn), len(aliases)))
    out.append("=" * 68)

    for i, card in enumerate(cards, 1):
        out.append("")
        out.append("КАРТОЧКА %d" % i)
        out.append(json.dumps(card, ensure_ascii=False, indent=2))
        props = card.get("properties") or {}
        if props:
            out.append("  свойства: %s" % ", ".join(
                "%s=%s" % (k, v) for k, v in props.items()))

    for s in sporn:
        out.append("")
        out.append("СПОРНАЯ — реши модель/человек")
        out.append("  причина: %s" % s.get("reason", ""))
        out.append(json.dumps(s.get("card"), ensure_ascii=False, indent=2))

    for a in aliases:
        out.append("")
        out.append("СИНОНИМ-ССЫЛКА: %s → %s  (%s)"
                   % (a.get("lemma"), a.get("canon"), a.get("reason", "")))

    if not (cards or sporn or aliases):
        out.append("")
        out.append("ничего не собралось")
    return "\n".join(out)


class AvtosborWindow:
    """Окно: поле слова → кнопка → вывод карточки."""

    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Автосборщик карточек — проба одного слова")
        root.geometry("880x700")
        root.minsize(620, 460)
        root.configure(bg=BG)

        top = tk.Frame(root, bg=BG)
        top.pack(fill="x", padx=10, pady=(10, 6))

        tk.Label(top, text="Слово:", bg=BG, fg=FG).pack(side="left")

        self.var_word = tk.StringVar()
        self.entry = tk.Entry(top, textvariable=self.var_word, bg=BG_INPUT,
                              fg=FG, insertbackground=FG, relief="flat",
                              width=26)
        self.entry.pack(side="left", padx=(6, 8), ipady=3)
        self.entry.bind("<Return>", lambda e: self.on_build())
        self.entry.focus_set()

        self.btn = tk.Button(top, text="Собрать", command=self.on_build,
                             bg=ACCENT, fg="#ffffff", activebackground=ACCENT,
                             activeforeground="#ffffff", relief="flat",
                             padx=16, pady=3, cursor="hand2")
        self.btn.pack(side="left")

        self.status = tk.Label(top, text="", bg=BG, fg=FG_DIM)
        self.status.pack(side="left", padx=10)

        body = tk.Frame(root, bg=BG_PANEL)
        body.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.text = tk.Text(body, bg=BG_INPUT, fg=FG, insertbackground=FG,
                            relief="flat", wrap="word", padx=10, pady=8,
                            font=("monospace", 10))
        self.text.pack(side="left", fill="both", expand=True)

        sb = tk.Scrollbar(body, command=self.text.yview)
        sb.pack(side="right", fill="y")
        self.text.configure(yscrollcommand=sb.set)
        self.text.configure(state="disabled")

    # ── вывод ────────────────────────────────────────────────────────
    def _show(self, text, color=None):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        if color:
            self.text.configure(fg=color)
        self.text.configure(state="disabled")

    # ── нажатие кнопки ───────────────────────────────────────────────
    def on_build(self):
        word = self.var_word.get().strip()
        if not word:
            self._show("введи слово", WARN)
            return
        self.btn.configure(state="disabled")
        self.status.configure(text="собираю…", fg=FG_DIM)
        self._show("собираю «%s»…" % word)
        # дать окну перерисоваться, пока идёт сборка
        try:
            self.root.update_idletasks()
        except Exception:
            pass

        # СБОРКА ИДЁТ В ГЛАВНОМ ПОТОКЕ. RuWordNet (SQLAlchemy/SQLite)
        # открывает соединение в том потоке, где его впервые спросили, и
        # любой другой поток получает «SQLite objects created in a thread
        # can only be used in that same thread». Сборка одного слова
        # быстрая (первая — с прогревом источников), так что окно не виснет.
        try:
            ca = _load_builder()
            cards, aliases, sporn = ca.build_cards(word)
            text = format_result(word, cards, aliases, sporn)
            self.status.configure(text="готово: %s" % word, fg=OK)
            self._show(text)
        except Exception as exc:  # noqa: BLE001
            err = "%s: %s" % (type(exc).__name__, exc)
            self.status.configure(text="ошибка", fg="#ff6b6b")
            self._show(err, "#ff6b6b")
        finally:
            self.btn.configure(state="normal")
            self.entry.focus_set()


def main():
    root = tk.Tk()
    AvtosborWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
