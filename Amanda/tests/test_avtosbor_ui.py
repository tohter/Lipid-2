# -*- coding: utf-8 -*-
"""Тестовое окно автосборщика (`ui/avtosbor.py`).

Окно — тонкая обёртка над `tools.cards_autobuild.build_cards`: поле слова,
кнопка «Собрать», окно вывода карточки. Ничего не пишет в базу.

Проверяем то, что можно проверить без дисплея (логика вывода), и, если
есть дисплей, — самая кнопка (сборка идёт в главном потоке: RuWordNet
привязан к потоку, где открыто его соединение).
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ui import avtosbor as av  # noqa: E402


def test_format_result_shows_card_aliases_spornye():
    """Вывод: карточка, синоним-ссылка и спорное — все три раздела."""
    cards, aliases, sporn = av._load_builder().build_cards("канарейка")
    text = av.format_result("канарейка", cards, aliases, sporn)
    assert "слово: канарейка" in text
    assert "КАРТОЧКА 1" in text
    assert '"lemma": "канарейка"' in text
    assert "anim=1" in text

    cards, aliases, sporn = av._load_builder().build_cards("пруха")
    text = av.format_result("пруха", cards, aliases, sporn)
    assert "СИНОНИМ-ССЫЛКА: пруха → удача" in text

    cards, aliases, sporn = av._load_builder().build_cards("мудак")
    text = av.format_result("мудак", cards, aliases, sporn)
    assert "СПОРНАЯ" in text
    assert "причина:" in text


def test_format_result_empty_is_honest():
    """Ничего не собралось — это сказано словами, а не тишиной."""
    text = av.format_result("нечто", [], [], [])
    assert "ничего не собралось" in text


@unittest.skipUnless(os.environ.get("DISPLAY"), "нет дисплея — GUI пропущен")
def test_window_builds_card_in_main_thread():
    """Кнопка «Собрать»: слово из поля → карточка в окне вывода."""
    import tkinter as tk
    root = tk.Tk()
    try:
        win = av.AvtosborWindow(root)
        win.var_word.set("канарейка")
        win.on_build()
        text = win.text.get("1.0", "end")
        assert "КАРТОЧКА 1" in text
        assert "певчая птица" in text
        assert "готово: канарейка" == win.status.cget("text")

        # пустой ввод — не падаем, просим слово
        win.var_word.set("")
        win.on_build()
        assert "введи слово" in win.text.get("1.0", "end")
    finally:
        root.destroy()
