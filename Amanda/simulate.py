#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
simulate.py — СБОРКА движения: русский текст -> состояние мира.

Единая точка запуска симуляции. GUI и тесты пользуются ЭТОЙ функцией,
чтобы не дублировать логику сборки. Вся настройка — в базе данных
(Amanda/data/lipid_base.json); движок читает из бинарника .amnda.
"""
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

    Возвращает {history, question, lines, report, answer, answer_status,
    events}. answer — человеческий русский текст (или честный отказ).
    answer_status: 'explained' | 'no_reason' | 'no_event'.

    ЧЕСТНОСТЬ: ответ строится ТОЛЬКО из того, что движок реально вывел
    (eng.reasons). Дефолтной причины «betrayal» НЕТ. Если причины нет —
    честный отказ, без «предала»/«разболтала».
    """
    history, questions = split_hist_question(text)
    eng = _build_engine()
    events = []
    # прогоняем историю (если она есть) — пополняем мир
    if history:
        events = understand(history, _ctx(eng))
        eng.feed(events)

    # вопрос -> структурный ответ
    status = "no_event"
    answer = None
    struct = None
    # одиночный вопрос без истории тоже считаем вопросом (честный отказ)
    qtext = questions[0] if questions else (text if "?" in text else "")
    if qtext:
        qlemmas = lemmas_of(qtext)
        who = what = None
        for e in eng.animated:
            l = eng.label(e)
            if l in qlemmas:
                if who is None:
                    who = l
                else:
                    what = l
        # глагол из вопроса/события (не зашит): первое действие-лемма
        verb_lem = None
        for l in qlemmas:
            meta = eng.base["entities"].get(l, {})
            if meta.get("kind") == "action":
                verb_lem = l
                break
        # событие вопроса случилось в истории?
        happened = any(
            eng.label(ev.get("action")) == verb_lem for ev in events)
        if not (happened and who and what):
            status = "no_event"
        else:
            wid = eng.eid.get(who)
            hid = eng.eid.get(what)
            struct = eng.answer_why(wid, hid) if (wid and hid) else None
            if struct:
                status = "explained"
            else:
                status = "no_reason"
        if verb_lem is None:
            verb_lem = "сожрать"
        if struct:
            # структура из ядра в числах; говорилке нужны леммы-метки
            struct = dict(struct)
            struct["who"] = eng.label(struct["who"])
            struct["what"] = eng.label(struct["what"])
        else:
            # причины нет — для честного отказа передаём участников вопроса
            struct = {"who": who, "what": what}
        answer = speak_answer(struct, verb_lem, status)
    return {
        "history": history,
        "question": questions[0] if questions else "",
        "lines": eng.lines,
        "report": eng.report(),
        "answer": answer,
        "answer_status": status,
        "events": events,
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