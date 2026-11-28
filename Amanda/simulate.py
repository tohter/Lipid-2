#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
simulate.py — СБОРКА движения: русский текст -> состояние мира.

Единая точка запуска симуляции. GUI и тесты пользуются ЭТОЙ функцией,
чтобы не дублировать логику сборки. Вся настройка — в базе данных
(Amanda/data/lipid_base.json); движок читает из бинарника .amnda.

Числовая симуляция — современный BoxHandler. Языковой слой — BaseContext
(метаданные из бинарника для понималки и подписей). Никакого сюжета в коде:
поведение читается из карточки ящиков в данных.
"""
import os
import tempfile

from engine.compiler import compile_file
from engine.meta import BaseContext
from engine.graph import Graph
from engine.box_handler import BoxHandler
from engine.ir import REL, REL_BY_CODE
from lang.ru.understand import understand, lemmas_of
from lang.ru.split import split_hist_question
from lang.ru.question_ir import question_to_ir
from lang.ru.question_verify import verify_question_against_text

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "data", "lipid_base.json")


def _build_engine():
    """Компилирует базу в бинарник и возвращает (ctx, handler, graph).

    ctx  — BaseContext: метаданные для понималки и подписей (леммы<->id,
           одушевлённые, ключевые слова ящиков).
    handler — BoxHandler: современный числовой движок.
    graph — бинарный граф (нужен BoxHandler и вопросному IR).
    """
    tmp = tempfile.mktemp(suffix=".amnda")
    try:
        compile_file(DATA, tmp)
        g = Graph()
        g.load_file(tmp)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return BaseContext(g), BoxHandler(g), g


def _build_graph() -> Graph:
    """Компилирует базу и возвращает бинарный граф (для прямого BoxHandler)."""
    _ctx, _h, g = _build_engine()
    return g


def _auto_question(events: list, ctx: BaseContext) -> dict:
    """Авто-перспектива из событий (как в стенде): первый анимированный
    субъект -> focus, его партнёр -> target."""
    focus = target = 0
    for ev in events:
        s = int(ev.get("subject", 0))
        p = int(ev.get("recipient", ev.get("obj", 0)))
        if s in ctx.animated and p in ctx.animated:
            focus, target = s, p
            break
    return {"flags": ["relations"], "focus_id": focus,
            "target_id": target, "question_action": 0}


def run(text: str) -> dict:
    """text -> современный числовой прогон (для GUI и тестов).

    Возвращает {events, thought, question, history}: thought = box_states,
    dynamic_synapses, emotions, journal, knowledge, expectations.
    """
    ctx, handler, _graph = _build_engine()
    events = understand(text, ctx.ctx())
    question = _auto_question(events, ctx)
    thought = handler.analyze_story(question, events)
    return {"history": text, "question": question, "events": events,
            "thought": thought}


def ask(text: str) -> dict:
    """Разделить текст на историю и вопрос, прогнать историю, честно ответить.

    Возвращает историю, вопрос, события и числовой thought. answer_status:
    'explained' | 'no_reason' | 'no_event'. ЧЕСТНОСТЬ: объяснение строится
    ТОЛЬКО из того, что движок реально вывел (knowledge о нарушении и
    нарушенное ожидание в thought). Дефолтной причины нет.
    """
    history, questions = split_hist_question(text)
    ctx, handler, graph = _build_engine()
    qtext = questions[0] if questions else (text if "?" in text else "")
    entities = graph.meta.get("entities", {})
    question_ir = question_to_ir(qtext, entities) if qtext else {"clauses": []}
    verification = verify_question_against_text(
        qtext, history, entities) if qtext else {
        "valid": False, "question_terms": [], "matched_terms": [],
        "missing_terms": [],
    }
    thought = (handler.analyze_question(question_ir)
               if verification["valid"] else {"flags": [], "trace": []})

    events = []
    # Рассказ разбирается только после лексической верификации вопроса.
    if history and verification["valid"]:
        events = understand(history, ctx.ctx())
        question = _auto_question(events, ctx)
        thought = handler.analyze_story(question, events)

    status, answer = _honest_answer(qtext, events, ctx, thought, graph)
    # структурный ответ движка -> русский текст только в говорилке
    if isinstance(answer, dict):
        from lang.ru.speak_answer import speak_answer
        answer = speak_answer(answer, answer.get("verb", ""), status,
                              entities=entities)
    return {
        "history": history,
        "question": questions[0] if questions else "",
        "answer": answer,
        "answer_status": status,
        "events": events,
        "question_ir": question_ir,
        "thought": thought,
        "question_verification": verification,
    }


def _honest_answer(qtext: str, events: list, ctx: BaseContext,
                   thought: dict, graph: Graph) -> tuple:
    """Строит честный ответ из thought, без сюжета в коде.

    Объяснение только если движок реально вывел знание о нарушении у
    участника вопроса (концепт нарушения — из данных). Если действия-глагола
    вопроса в истории не было -> no_event. Иначе честный отказ no_reason.
    """
    if not qtext:
        return "no_event", {"reason": "no_question"}
    # участники — из thought (движок их уже вывел), не из хрупких лемм.
    # Это чинит морфологию «ворону»->«ворон»: лиса/ворона распознаны
    # движком, а леммы вопроса про это не знают.
    who_id = int(thought.get("focus_id") or 0)
    what_id = int(thought.get("target_id") or 0)
    who = ctx.label(who_id) if who_id else None
    what = ctx.label(what_id) if what_id else None
    if not (who and what) or who == what:
        return "no_event", {"reason": "no_participants"}

    # действие-глагол из вопроса (первый глагол-действие); было ли в истории
    qlemmas = lemmas_of(qtext)
    verb_lem = None
    for l in qlemmas:
        meta = ctx.base["entities"].get(l, {})
        if meta.get("kind") == "action":
            verb_lem = l
            break
    happened = bool(verb_lem and any(
        ctx.label(int(ev.get("action", 0))) == verb_lem for ev in events))
    if not happened:
        return "no_event", {"reason": "no_event", "who": who,
                             "what": what, "verb": verb_lem or ""}

    # концепты нарушения — из карточки knowledge (не хардкод)
    violation_ids = set()
    src = ctx.base.get("entities", {})
    for meta in src.values():
        if not isinstance(meta, dict) or meta.get("kind") != "knowledge":
            continue
        for specs in meta.get("on_command", {}).values():
            for spec in specs:
                if spec.get("kind") == "holder_detects_violation" \
                        and spec.get("content") is not None:
                    violation_ids.add(int(spec["content"]))

    # знание о нарушении (концепт из данных) у участника вопроса
    w_known = set(know.get("content", 0)
                  for know in thought.get("knowledge", {}).get(
                      ctx.eid.get(who, -1), []))
    if w_known & violation_ids:
        return _composite_answer(qtext, events, ctx, thought, graph,
                                 who, what, violation_ids)
    return "no_reason", {"reason": "no_reason", "who": who,
                          "what": what, "verb": verb_lem or ""}


def _can_do(graph: Graph, agent_id: int, action_id: int):
    """Может ли агент совершить действие (наследование дельт по IS_A).

    Двунаправленный поиск: forward по IS_A+CAN_DO от агента, backward по
    CAN_DO от действия до владельца способности. Возвращает id класса-
    владельца способности (например Хищник) либо None. Имена рёбер из
    ir.REL (данные), а не числовые литералы в коде.
    """
    if not action_id:
        return None
    ISA, CAN = REL["IS_A"], REL["REL_CAN_DO"]
    incoming = {}
    for eid in graph.entities:
        for tgt, rel, _l, _w in graph.synapses_of(eid):
            incoming.setdefault(tgt, []).append((eid, rel))
    seen_f, seen_b = {agent_id: 0}, {action_id: 0}
    ff, fb = [agent_id], [action_id]
    depth = 0
    while ff or fb:
        depth += 1
        nf = []
        for node in ff:
            for tgt, rel, _l, _w in graph.synapses_of(node):
                if rel not in (ISA, CAN):
                    continue
                if tgt not in seen_f:
                    seen_f[tgt] = depth
                    nf.append(tgt)
        nb = []
        for node in fb:
            for src, rel in incoming.get(node, []):
                if rel != CAN:
                    continue
                if src not in seen_b:
                    seen_b[src] = depth
                    nb.append(src)
        ff, fb = nf, nb
        # пересечение = класс, реально владеющий способностью
        for node in seen_f:
            if node in seen_b:
                return node
    return None


def _composite_answer(qtext: str, events: list, ctx: BaseContext, thought: dict,
                      graph: Graph, who: str, what: str,
                      violation_ids: set) -> tuple:
    """Комплексный ответ как ЦЕПОЧКА выведенных фактов (не три слота).

    Каждый узел — факт, который движок реально вывел в thought, с типом из
    карточки данных (knowledge / emotion / REL_CAN_DO), в порядке журнала.
    Текст собирает говорилка lang/ru. Ни сюжета, ни слов в коде: глагол из
    вопроса, тип эмоции из шкалы, класс-способность из графа.
    """
    who_id = ctx.eid.get(who, 0)
    what_id = ctx.eid.get(what, 0)
    verb_lem = None
    for l in lemmas_of(qtext):
        meta = ctx.base["entities"].get(l, {})
        if meta.get("kind") == "action":
            verb_lem = l
            break
    if not verb_lem:
        return "no_reason", {"reason": "no_verb", "who": who,
                              "what": what, "verb": ""}
    action_id = ctx.eid.get(verb_lem, 0)

    facts = []
    # (a) предательство — ожидание нарушено (тип из карточки knowledge)
    betrayed_about = [a for (e, a) in thought.get("expectations", {})
                      if e == who_id]
    if betrayed_about:
        about = ctx.label(betrayed_about[0]) or ""
        facts.append({"kind": "knowledge", "who": who, "what": what,
                      "about": about})
    # (b) эмоция, рождённая из числа bad (динам. синапсы с маркером emotion)
    born = [d for d in thought.get("dynamic_synapses", [])
            if d.get("source") == who_id and "emotion" in d]
    if born:
        facts.append({"kind": "emotion", "who": who,
                      "emotion": born[0].get("emotion", ""),
                      "bad": born[0].get("weight", 0)})
    # (c) способность — класс-владелец из графа (REL_CAN_DO)
    owner_id = _can_do(graph, who_id, action_id)
    if owner_id:
        facts.append({"kind": "can_do", "who": who, "action": verb_lem,
                      "via": ctx.label(owner_id)})

    if not facts:
        return "no_reason", {"reason": "no_reason", "who": who,
                              "what": what, "verb": verb_lem}
    return "explained", {"type": "composite", "who": who, "what": what,
                          "verb": verb_lem, "facts": facts}


if __name__ == "__main__":
    TEXT = ("Кошка дружно жила с канарейкой и весело с ней играла. "
            "Кошка разрабатывала искусственный интеллект и поделилась "
            "секретами проекта с канарейкой, просила никому не рассказывать.")
    r = run(TEXT)
    t = r["thought"]
    print("СОБЫТИЙ:", len(r["events"]))
    print("EMOTIONS:", t.get("emotions"))
    print("BOX_STATES:", t.get("box_states"))
    print("KNOWLEDGE:", t.get("knowledge"))
    print("EXPECTATIONS:", t.get("expectations"))