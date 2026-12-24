# -*- coding: utf-8 -*-
"""Симулятор отвечает «почему» и окно оставляет только учителя и симулятор.

1. `simulate.ask` на вопросе «почему» подключает думалку (`lang.ru.think_why`)
   и возвращает ответ из имён базы (без предметных слов в коде).
2. Главное окно Amanda (порт из архива) держит ровно две вкладки —
   учитель и симулятор; вкладок «рассказ», «сон» и канала вопросов нет.
"""
import inspect
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

AMANDA_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(AMANDA_DIR, "data", "lipid_base.json")
CASE = ("Автомобиль подъехал к перекрёстку и остановился на красный. "
        "Почему он остановился?")


def test_ask_uses_think_why_for_why_question():
    """«Почему» -> ответ думалки по графу базы.

    Ключевое звено новой базы (ПДД) — «сигнал красный», а не «светофор»
    (старая база из Википедии): п.6.2 «КРАСНЫЙ СИГНАЛ ... запрещает движение».
    """
    if not os.path.exists(BASE):
        pytest.skip("нет рабочей базы %s" % BASE)
    import simulate
    # база фиксируется явно: тест не должен зависеть от AMANDA_BASE в окружении
    old = simulate.DATA
    try:
        simulate.DATA = BASE
        res = simulate.ask(CASE)
    finally:
        simulate.DATA = old
    assert res["answer_status"] == "explained"
    low = res["answer"].lower()
    assert "сигнал" in low and "движение" in low


def test_simulate_does_not_name_case_words():
    """В коде симулятора (не в комментариях/докстрингах) нет слов теста."""
    import ast
    tree = ast.parse(open(os.path.join(ROOT, "simulate.py"),
                          encoding="utf-8").read())
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)):
            body = getattr(node, "body", []) or []
            if body and isinstance(body[0], ast.Expr) \
                    and isinstance(body[0].value, ast.Constant):
                docs.add(id(body[0].value))
    literals = " ".join(
        n.value for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
        and id(n) not in docs)
    for word in ("светофор", "автомобиль", "перекрёсток", "перекресток"):
        assert word not in literals.lower()


def test_window_has_only_two_tabs():
    """В окне остались только вкладки учителя и симулятора."""
    src = open(os.path.join(ROOT, "ui", "gui_tabs.py"), encoding="utf-8").read()
    assert '("learn"' in src and '("sim"' in src
    for gone in ("_build_story_tab", "_build_sleep_tab", "story_combo",
                 "sleep_dry_btn", "askbar"):
        assert gone not in src, gone


def test_presenter_has_no_story_layer():
    """Слой «рассказа» (поиск файлов, разбор вопроса к рассказу) убран."""
    import ui.presenter as presenter
    for gone in ("discover_stories", "read_story", "story_question",
                 "StoryFile"):
        assert not hasattr(presenter, gone), gone
