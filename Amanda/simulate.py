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
from lang.ru.understand import understand, lemmas_of
from lang.ru.split import split_hist_question
from lang.ru.speak_answer import speak_answer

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
    # видовые пары: вариант леммы -> каноническая (из карточек базы)
    variants = {}
    for lem, meta in eng.base["entities"].items():
        for variant in meta.get("variants", []):
            variants[variant] = lem
    return {"eid": eid, "key_box_words": key_box_words,
            "comm_verbs": comm_verbs, "variants": variants}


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


# ── ответ на вопрос по уже пополненному миру ───────────────────────────
def _build_engine() -> ActiveEngine:
    """Компилирует базу и грузит движок из бинарника."""
    tmp = tempfile.mktemp(suffix=".amnda")
    try:
        compile_file(DATA, tmp)
        return ActiveEngine.from_file(tmp)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def ask(text: str) -> dict:
    """Разделить текст на историю и вопрос, прогнать историю, ответить.

    Возвращает {history, question, lines, report, answer} — где answer уже
    человеческий русский текст через говорилку."""
    history, questions = split_hist_question(text)
    eng = _build_engine()
    # прогоняем историю (если она есть) — пополняем мир
    if history:
        events = understand(history, _ctx(eng))
        eng.feed(events)
    # вопрос -> структура ответа
    answer = None
    if questions:
        qlemmas = lemmas_of(questions[0])
        who = what = None
        for e in eng.animated:
            l = eng.label(e)
            if l in qlemmas:
                if who is None:
                    who = l
                else:
                    what = l
        if who and what:
            # ищем структуру причины
            reason = "betrayal"
            old_trust = 0
            closeness = 0
            for r in eng.reasons:
                if eng.label(r["who"]) == who and eng.label(r["betrayer"]) == what:
                    reason = "betrayal"
                    old_trust = r.get("old_trust", 0)
                    pair = (min(r["who"], r["betrayer"]),
                            max(r["who"], r["betrayer"]))
                    closeness = eng.state.closeness.get(pair, 0)
                    break
            answer = speak_answer(who, what, reason, old_trust, closeness)
    return {
        "history": history,
        "question": questions[0] if questions else "",
        "lines": eng.lines,
        "report": eng.report(),
        "answer": answer,
    }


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