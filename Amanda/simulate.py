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
import re
from typing import Optional

from engine.compiler import compile_to_binary
from engine.meta import BaseContext
from engine.graph import Graph
from engine.box_handler import BoxHandler
from engine.store import open_store_for_base, Store
from engine.ir import REL, REL_BY_CODE
from lang.ru.understand import (understand, lemmas_of, resolve_anaphora, resolve_action_relate, whats_going_on)
from lang.ru.split import split_hist_question
from lang.ru.question_ir import question_to_ir
from lang.ru.question_verify import verify_question_against_text
from lang.ru.frames import (is_link_verb, link_type, link_obj_case,
                            is_origin_verb, is_necessity_question)

def _working_base() -> str:
    """Путь к рабочей базе. Переменная окружения AMANDA_BASE переключает
    базу БЕЗ правки кода — например, на базу, собранную из учебника:
    ``AMANDA_BASE=data/pdd_2026_base.json``. Относительный путь отсчитывается
    от каталога проекта; дефолт — прежняя рабочая база."""
    root = os.path.dirname(os.path.abspath(__file__))
    env = os.environ.get("AMANDA_BASE")
    if env:
        return env if os.path.isabs(env) else os.path.join(root, env)
    return os.path.join(root, "data", "lipid_base.json")


DATA = _working_base()


def _build_engine():
    """Собирает базу из Store (SQLite) в бинарник и возвращает контекст.

    ctx  — BaseContext: метаданные для понималки и подписей (леммы<->id,
           одушевлённые, ключевые слова ящиков). Метаданные читаются из
           Store, а не из JSON-файла.
    handler — BoxHandler: современный числовой движок.
    graph — бинарный граф (нужен BoxHandler и вопросному IR).
    """
    store = _open_store(DATA)
    try:
        data = store.export_to_json()
        g = Graph()
        g.load_binary(compile_to_binary(data))
        # Граф скомпилирован из Store и содержит и карточки, и производные
        # таблицы компилятора (edge_modality и т.п.) — контекст строится по нему.
        ctx = BaseContext.from_store(store, graph=g)
    finally:
        store.close()
    return ctx, BoxHandler(g), g


def _build_graph() -> Graph:
    """Компилирует базу и возвращает бинарный граф (для прямого BoxHandler)."""
    _ctx, _h, g = _build_engine()
    return g


def _auto_question(events: list, ctx: BaseContext, qtext: str = "") -> dict:
    """Авто-перспектива из событий (как в стенде): первый анимированный
    субъект -> focus, его партнёр -> target.

    РЕЖИМ (§30): социальный симулятор включается ТОЛЬКО если в событиях
    есть два разных одушевлённых участника, общающихся/взаимодействующих
    между собой (см. `lang.ru.social_mode`). Иначе — режим `encyclopedia`:
    флага `relations` нет, социальные ящики не активны, вопрос идёт
    определительным/энциклопедическим/правиловым/why-путём.

    ЯВНАЯ АНАФОРА: если в вопросе есть местоимение «он/она/оно/они»,
    focus берётся из resolve_anaphora (языковой слой): род+число -> единственный
    анимированный участник истории. Неоднозначность/отсутствие -> честный отказ
    (reason), не угадываем. Если пары нет — правила-сценарий (один анимированный
    + ключевое слово светофор с ящиком правил) ставит флаг rules; ящик правил
    активируется сам через ACTIVATES от ключевого слова.
    """
    from lang.ru import social_mode
    gate = social_mode.classify(events, ctx, qtext)
    mode = gate["mode"]
    social = mode == "social"
    pair = gate.get("pair")
    social_flags = ["relations"] if social else ["encyclopedia"]
    if qtext:
        an_id, ok = resolve_anaphora(qtext, events, ctx.animated, ctx.label,
                                      ctx.eid, ctx.canon_of)
        if not ok:
            return {"flags": ["refuse"], "mode": mode, "focus_id": 0,
                    "target_id": 0, "question_action": 0,
                    "reason": "no_anaphora"}
        if an_id:
            # правила-сценарий (если ключевое слово-ящик правил в истории)
            rules = any(
                int(ev.get("about", 0))
                and ctx.is_rules_box(int(ev.get("about", 0)))
                for ev in events)
            return {"flags": ["rules" if rules else social_flags[0]],
                    "mode": mode, "focus_id": an_id, "target_id": 0,
                    "question_action": 0}
    if pair:
        s, p = pair
        return {"flags": social_flags, "mode": mode,
                "focus_id": s, "target_id": p, "question_action": 0}
    # rules-сценарий: ключевое слово-ящик правил + одиночный ДЕЯТЕЛЬ
    for ev in events:
        about = int(ev.get("about", 0))
        if about and ctx.is_rules_box(about):
            s = int(ev.get("subject", 0))
            if s and s not in ctx.animated:
                return {"flags": ["rules"], "mode": mode, "focus_id": s,
                        "target_id": 0, "question_action": 0}
            if s in ctx.animated:
                return {"flags": ["rules"], "mode": mode, "focus_id": s,
                        "target_id": 0, "question_action": 0}
    # прежнее поведение: relations-флаг (в social) и focus по умолчанию
    for ev in events:
        s = int(ev.get("subject", 0))
        if s in ctx.animated:
            return {"flags": social_flags, "mode": mode, "focus_id": 0,
                    "target_id": 0, "question_action": 0}
    return {"flags": social_flags, "mode": mode, "focus_id": 0,
            "target_id": 0, "question_action": 0}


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


def _open_store(base_path):
    """Store для базы; если базы нет — не создаём пустой файл базы.

    `open_store_for_base` создаёт SQLite-файл даже когда ни JSON, ни
    SQLite ещё нет (побочный эффект: пустая база на диске). Наш вызов
    только ЧИТАЕТ базу, поэтому при отсутствии файлов отдаём пустой Store
    в памяти.
    """
    from engine.store import db_path_for
    json_ok = os.path.exists(base_path)
    db_ok = os.path.exists(db_path_for(base_path))
    if not json_ok and not db_ok:
        return Store(":memory:")
    return open_store_for_base(base_path)


def ask(text: str) -> dict:
    """Разделить текст на историю и вопрос, прогнать историю, честно ответить.

    Возвращает историю, вопрос, события и числовой thought. answer_status:
    'explained' | 'no_reason' | 'no_event'. ЧЕСТНОСТЬ: объяснение строится
    ТОЛЬКО из того, что движок реально вывел (knowledge о нарушении и
    нарушенное ожидание в thought). Дефолтной причины нет.
    """
    history, questions = split_hist_question(text)
    ctx, handler, graph = _build_engine()
    store = _open_store(DATA)
    try:
        full_base = store.export_to_json()
    finally:
        store.close()
    qtext = questions[0] if questions else (text if "?" in text else "")
    if not qtext and text:
        # вопрос без «?» — если форма распознана (кто такой X, найди связь
        # A и B и т.п.), считаем весь текст вопросом (язык, не хардкод).
        from lang.ru.question_forms import classify_question
        if classify_question(text):
            qtext = text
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
        question = _auto_question(events, ctx, qtext)
        thought = handler.analyze_story(question, events)

    # Режим всегда явный: без истории/событий социальный симулятор
    # невозможен — энциклопедический режим.
    if "mode" not in thought:
        thought["mode"] = "encyclopedia"
    if thought.get("mode") == "encyclopedia":
        fl = list(thought.get("flags") or [])
        if "relations" not in fl and "encyclopedia" not in fl:
            fl.append("encyclopedia")
        thought["flags"] = fl
    status, answer = _honest_answer(qtext, events, ctx, thought, graph,
                                    question_ir, base=full_base)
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
        "mode": thought.get("mode", "encyclopedia"),
        "thought": thought,
        "question_verification": verification,
    }




def _agent_can_act(graph: Graph, agent_id: int, action_id: int) -> bool:
    """Может ли агент совершить действие: есть ли REL_CAN_DO от агента
    (или его родителя по IS_A) к действию. Имена рёбер из ir.REL (данные).
    """
    if not agent_id or not action_id:
        return False
    ISA, CAN = REL["IS_A"], REL["REL_CAN_DO"]
    queue = [agent_id]
    seen = {agent_id}
    while queue:
        node = queue.pop(0)
        for tgt, rel, _l, _w in graph.synapses_of(node):
            if rel == CAN and tgt == action_id:
                return True
            if rel == ISA and tgt not in seen:
                seen.add(tgt)
                queue.append(tgt)
    return False


def _action_hits_object(graph: Graph, action_id: int, obj_id: int) -> bool:
    """Затрагивает ли действие объект: есть ли ребро от действия к объекту
    (прямо или через IS_A объекта). Тип ребра в базе — OBJECT_OF/предмет;
    не полагаемся на хрупкий числовой код, проверяем любую исходящую
    связь действия к объекту вопроса.
    """
    if not action_id or not obj_id:
        return False
    ISA = REL["IS_A"]
    # объект сам и его родители по IS_A
    targets = {obj_id}
    queue = [obj_id]
    while queue:
        node = queue.pop(0)
        for tgt, rel, _l, _w in graph.synapses_of(node):
            if rel == ISA and tgt not in targets:
                targets.add(tgt)
                queue.append(tgt)
    # есть ли от действия ребро к объекту (или его родителю)
    for tgt, rel, _l, _w in graph.synapses_of(action_id):
        if rel != ISA and tgt in targets:
            return True
        if rel == ISA:
            pass  # действия по IS_A не наследуют объекты напрямую
    return False


def _convergence_concept(word: str, ctx: BaseContext) -> Optional[str]:
    """Конвергенция путей: понятие, к которому сходится больше всего дуг.

    Видение пользователя: правильный ответ на «что такое/подразумевается
    X» — то понятие, имя которого содержит X и к которому привязано
    больше всего рёберных дуг (конвергенция), а не ближайший сосед.
    При равенстве дуг побеждает понятие, НЕ совпадающее со словом (иначе
    «X — это X»), а из равных — более общее имя (меньше слов): «сигнал
    зелёный» общнее «сигнал зелёный мигать».
    """
    word_lower = (word or "").lower().strip()
    if not word_lower:
        return None
    word_parts = word_lower.split()
    # Считаем дуги (входящие + исходящие) для каждой сущности. Синапсы
    # живут в бинарном графе (ctx.graph), а не в ctx.base (там только
    # метаданные-карточки), поэтому обходим граф: у каждой синаптической
    # записи графа target — фактический id, источник — ключ entities.
    arc_counts = {}
    graph = ctx.graph
    if graph is not None:
        for eid, ent in graph.entities.items():
            for tgt, _rel, _layer, _weight in ent.synapses:
                arc_counts[eid] = arc_counts.get(eid, 0) + 1
                arc_counts[tgt] = arc_counts.get(tgt, 0) + 1
    candidates = []
    for lem, meta in ctx.base["entities"].items():
        if not isinstance(meta, dict) or not meta.get("id"):
            continue
        lem_parts = lem.lower().split()
        # Имя понятия содержит все слова вопроса?
        if all(p in lem_parts for p in word_parts):
            eid = int(meta["id"])
            # is_self: имя понятия совпадает со словом вопроса — такое
            # понятие не даёт ответа «X — это X», поэтому исключается из
            # конвергенции (если есть другие кандидаты).
            is_self = lem_parts == word_parts
            candidates.append((lem, arc_counts.get(eid, 0), len(lem_parts), is_self))
    if not candidates:
        return None
    # Конвергенция: больше дуг — сильнее; при равенстве — НЕ само слово;
    # из равных — более общее имя (меньше слов): «сигнал зелёный» общнее
    # «сигнал зелёный мигать».
    candidates.sort(key=lambda c: (-c[1], c[3], c[2]))
    return candidates[0][0]


def _definition_or_capability_answer(qtext: str, question_ir: Optional[dict],
                                     ctx: BaseContext, graph: Graph):
    """Этап 4: ответы на определения и способности прямо из базы.

    - «Что такое X?» -> вернуть description карточки (тип definition).
    - «X — это Y?» -> проверить IS_A (тип is_a).
    - «X может/умеет делать Y?» -> проверить REL_CAN_DO и связь действия
      с объектом в графе (тип capability), да/нет.

    Движок слов не знает — всё из данных (description, рёбра графа).
    Субъект/объект определяем по ПОЗИЦИИ токенов (падеж неодушевлённых
    ненадёжен: accs=nomn по форме), а не по падежу понималки.
    """
    if not question_ir:
        return None
    low = qtext.lower()
    capability_q = any(w in low for w in ("может", "мочь", "умеет",
                                          "умел", "умела", "способен",
                                          "способна", "способно",
                                          "погасить", "гасить"))
    # Формы вопроса по маркерам (язык): «что такое X?», «кто такой X?»,
    # «можешь объяснить X?» — все ведут к ответу-определению из базы.
    from lang.ru.question_forms import classify_question
    qkind = classify_question(qtext)
    definition_q = qkind in ("definition", "explain", "meaning")
    isa_q = (not capability_q) and (
        " это " in low or low.startswith("это ") or " — это " in low
        or "— это" in low)
    if not capability_q and not definition_q and not isa_q \
            and qkind != "property":
        return None

    # Участники и позиции глаголов берём ИЗ question_ir (понималка уже
    # применила многословную склейку «лесной пожар» и дала id из базы).
    # Субъект/объект восстанавливаем по позиции, а не по падежу (accs=nomn
    # у неодушевлённых ненадёжен).
    mentions = []
    verb_pos = []
    for clause in question_ir.get("clauses", []) or []:
        mentions = clause.get("entities", []) or []
        verb_pos = clause.get("verbs", []) or []
        if mentions or verb_pos:
            break

    # (0) вопрос-необходимость «что необходимо/нужно/требуется для X?» ->
    # что нужно X (исходящие REQUIRES сущности X). Маркеры необходимости —
    # языковой ресурс (frames.is_necessity_question), не хардкод. Этот вопрос
    # НЕ определение, поэтому ветку ставим ДО ветки определения.
    if is_necessity_question(low):
        REQ = REL["REQUIRES"]
        reqs = []
        for m in mentions:
            mid = int(m["id"])
            for tgt, rel, _l, _w in graph.synapses_of(mid):
                if rel == REQ:
                    lab = ctx.label(tgt) or ""
                    if lab and lab not in reqs:
                        reqs.append(lab)
        if reqs:
            return {"type": "encyclopedic", "sub": "requires",
                    "who": ctx.label(int(mentions[0]["id"])) if mentions else "",
                    "what": "", "verb": "", "list": reqs}
        # нет данных о необходимости — честно «не знаю», НЕ проваливаемся
        # в ветку определения (там был бы ложный ответ «X — это ...»).
        return None

    # (1a) вопросы о количестве/времени («сколько ... X?», «когда X?»):
    # тема — единственный сущностный участник; из определения X берём
    # КОНКРЕТНЫЙ фрагмент про время/количество («на время до 5 минут»),
    # а не весь description; если фрагмента нет — полное определение.
    if qkind == "property" and len(mentions) == 1:
        eid = int(mentions[0]["id"])
        for lem, meta in ctx.base["entities"].items():
            if not isinstance(meta, dict):
                continue
            if int(meta.get("id") or 0) == eid and meta.get("description"):
                from lang.ru.question_forms import property_fragment
                frag = property_fragment(meta["description"])
                if frag:
                    return {"type": "property", "who": lem,
                            "about": frag}
                return {"type": "definition", "who": lem,
                        "about": meta["description"]}
        return None

    # (1) определение: один участник, нет глагола-действия.
    # Для форм «объясни X?»/«что означает X?» глаголы объяснения — не
    # действия, поэтому verb_pos не мешает.
    if definition_q and len(mentions) == 1 and (
            not verb_pos or qkind in ("explain", "meaning")):
        eid = int(mentions[0]["id"])
        for lem, meta in ctx.base["entities"].items():
            if not isinstance(meta, dict):
                continue
            if int(meta.get("id") or 0) == eid and meta.get("description"):
                return {"type": "definition", "who": lem,
                        "about": meta["description"]}
        # нет description -> конвергентный анализ (видение пользователя):
        # правильный ответ на «что такое X» — то понятие, имя которого
        # содержит X и к которому привязано больше всего рёберных дуг
        # (конвергенция путей), а не ближайший сосед. Учитель нашёл X
        # в учебнике (контекст нормы «КРАСНЫЙ СИГНАЛ ... запрещает»).
        word = ctx.label(eid) or ""
        conv = _convergence_concept(word, ctx)
        if conv and conv != word:
            return {"type": "convergence", "who": word, "concept": conv}
        # конвергенции нет -> честный отказ: не знаем определения.
        # None -> движок скажет «не знаю», а не пустое «X — это .»
        return None

    # (2) IS_A: «X — это Y?» два участника
    if isa_q and len(mentions) == 2 and not verb_pos:
        a = int(mentions[0]["id"])
        b = int(mentions[1]["id"])
        return {"type": "is_a", "who": ctx.label(a) or "",
                "what": ctx.label(b) or "", "yes": _is_a(graph, a, b)}

    # (3) способность: субъект = участник ПЕРЕД действием, объект = ПОСЛЕ.
    # Первое РАСПОЗНАННОЕ действие (id в базе), не модальный глагол «может».
    if capability_q and verb_pos:
        action_id = 0
        action_pos = -1
        for ev in question_ir.get("events", []) or []:
            if int(ev.get("action", 0)):
                action_id = int(ev["action"])
                action_pos = int(ev.get("position", -1))
                break
        if action_id:
            before = [m for m in mentions if int(m["position"]) < action_pos]
            after = [m for m in mentions if int(m["position"]) > action_pos]
            subj = int(before[0]["id"]) if before else (
                int(mentions[0]["id"]) if mentions else 0)
            obj = int(after[0]["id"]) if after else 0
            s_label = ctx.label(subj) or ""
            a_label = ctx.label(action_id) or ""
            o_label = ctx.label(obj) or ""
            # «Вода может гасить огонь»: субъ — вода, действие — гасить, объ — огонь
            yes = _agent_can_act(graph, subj, action_id) and (
                _action_hits_object(graph, action_id, obj) or not obj)
            # Модальность ребра REL_CAN_DO: «склонна/любит/привык» — это may
            # (тенденция), а не факт о способности (аудит 19.12.2026).
            mod = _edge_modality(ctx, subj, action_id, "REL_CAN_DO")
            return {"type": "capability", "who": s_label, "verb": a_label,
                    "what": o_label, "yes": bool(yes),
                    "modality": mod}
    return None


def _is_a(graph: Graph, a_id: int, b_id: int) -> bool:
    """Есть ли путь IS_A от a_id к b_id (прямо или по транзитивности)."""
    if not a_id or not b_id:
        return False
    ISA = REL["IS_A"]
    queue = [a_id]
    seen = {a_id}
    while queue:
        node = queue.pop(0)
        for tgt, rel, _l, _w in graph.synapses_of(node):
            if rel == ISA:
                if tgt == b_id:
                    return True
                if tgt not in seen:
                    seen.add(tgt)
                    queue.append(tgt)
    return False


def _action_objects(ctx: BaseContext, graph: Graph, action_id: int) -> list:
    """Объекты действия: сущности, на которые указывает действие не-IS_A ребром
    (OBJECT_OF/предмет) — прямо или через IS_A объекта. Имена не хардкодим,
    типы рёбер берём из графа, как в _action_hits_object."""
    if not action_id:
        return []
    ISA = REL["IS_A"]
    out = []
    for tgt, rel, _l, _w in graph.synapses_of(action_id):
        if rel == ISA:
            continue
        out.append(tgt)
        # и дочерние по IS_A объекта
        stack = [tgt]
        while stack:
            node = stack.pop()
            for tt, rr, _ll, _ww in graph.synapses_of(node):
                if rr == ISA and tt not in out:
                    out.append(tt)
                    stack.append(tt)
    return out


def _agents_with_modality(ctx: BaseContext, graph: Graph, action_id: int) -> list:
    """Кто умеет действие (лемма, модальность ребра REL_CAN_DO).

    Модальность — свойство ребра, а не типа, поэтому возвращаем парой.
    """
    if not action_id:
        return []
    out = []
    for lem, meta in ctx.base["entities"].items():
        if not (isinstance(meta, dict) and meta.get("id")):
            continue
        eid = int(meta["id"])
        if eid == action_id:  # действие не бывает само своим агентом
            continue
        if _can_do(graph, eid, action_id):
            out.append((lem, _edge_modality(ctx, eid, action_id, "REL_CAN_DO")))
    return out


def _action_object_modality(ctx: BaseContext, graph: Graph, action_id: int,
                            obj_id: int) -> str:
    """Модальность ребра действие -> объект (самое слабое из подходящих)."""
    mod = "must"
    ISA = REL["IS_A"]
    targets = {obj_id}
    queue = [obj_id]
    while queue:
        cur = queue.pop()
        for tgt, rel, _l, _w in graph.synapses_of(cur):
            if rel == ISA and tgt not in targets:
                targets.add(tgt)
                queue.append(tgt)
    seen = False
    for t in targets:
        m = _edge_modality(ctx, action_id, t, "OBJECT_OF")
        mod = _weaker_modality(mod, m)
        if m != "must":
            seen = True
    return mod if seen else "must"


def _weaker_modality(a: str, b: str) -> str:
    """Самая слабая из двух модальностей (must сильнее may сильнее probably_not)."""
    from engine.relations import modality_code
    order = {"must": 3, "may": 2, "probably_not": 1, "not": 0}
    a = a or "must"
    b = b or "must"
    return a if order.get(a, 3) <= order.get(b, 3) else b


def _edge_modality(ctx, src_id: int, tgt_id: int, rel: str) -> str:
    """Модальность конкретного ребра (must по умолчанию).

    Модальность — свойство ребра, а не типа отношения (см. engine/relations.py).
    В 7-байтный синапс графа она не влезает, поэтому компилятор кладёт её
    в meta картой «src:tgt:REL» -> mod.
    """
    table = ctx.base.get("edge_modality") or {}
    key = "%s:%s:%s" % (int(src_id), int(tgt_id), (rel or "").upper())
    return table.get(key) or "must"


def _question_link_rel(low: str):
    """Тип синапса, если в вопросе есть глагол-связка (общий ресурс link_verbs).

    «что вызывает дождь» -> CAUSES; «что усиливает эффект» -> INCREASES.
    Возвращает None, если связки нет (вопрос падает в обычный путь).
    """
    from pymorphy3 import MorphAnalyzer
    try:
        _m = MorphAnalyzer()
    except Exception:
        return None
    for word in re.findall(r"[а-яёА-ЯЁ]+", low):
        try:
            lemma = _m.parse(word)[0].normal_form.lower()
        except Exception:
            continue
        if lemma in ("что", "кто", "какой", "какая", "какое", "какие",
                     "почему", "зачем", "как", "где", "когда", "чей"):
            continue
        if is_link_verb(lemma):
            return link_type(lemma)
    return None


def _encyclopedic_answer(qtext: str, question_ir: Optional[dict],
                         ctx: BaseContext, graph: Graph) -> Optional[dict]:
    """Справочный (энциклопедический) режим без сюжета.

    Вопрос приходит один, истории нет (events пуст). Ответ строится ТОЛЬКО из
    данных базы (REL_CAN_DO / OBJECT_OF / REQUIRES):
      - «Что делает X?»               -> действия X и их объекты
      - «Что/кто + глагол + объект?»  -> агент, умеющий действие над объектом
      - «Из чего создаётся Y?»        -> ингредиенты Y (REQUIRES)
    Движок слов не знает — сущности и связи читаются из графа.
    """
    if not question_ir:
        return None
    low = (qtext or "").lower().strip()
    if not low:
        return None
    mentions = []
    for clause in question_ir.get("clauses", []) or []:
        mentions = clause.get("entities", []) or []
        if mentions:
            break

    # (0.2) ВОПРОСЫ О ТРЕНДЕ ПОНЯТИЯ — по полю `trend` (+1/-1) в карточке.
    # Это второй потребитель trend после думалки: «что растёт?»,
    # «что падает?», «X растёт?», «что происходит с X?».
    from lang.ru.frames import change_sign  # noqa: F401 (язык знаков)
    qsign, qverb = _question_change(qtext)
    asking_reason = ("почему" in low or "зачем" in low)
    cards = []
    for lem, meta in (ctx.base.get("entities") or {}).items():
        if not (isinstance(meta, dict) and meta.get("id")):
            continue
        if meta.get("trend") is None:
            continue
        try:
            tr = int(meta.get("trend"))
        except (TypeError, ValueError):
            continue
        if tr in (-1, 1):
            cards.append((lem, int(meta["id"]), tr))
    def _trend_card(mentions_list):
        """Карточка trend для упоминания: по id или по составному имени.

        Учитель пишет многословное имя изменения («уровень никотин»),
        а вопрос называет части по отдельности («уровнем никотина»).
        Сопоставляем по всем словам имени карточки, а не только по id.
        """
        mids = {int(m["id"]) for m in mentions_list if m.get("id")}
        labels = {(ctx.label(i) or "").strip().lower() for i in mids}
        labels.discard("")
        for lem, eid, tr in cards:
            if eid in mids:
                return lem, eid, tr
            words = set((lem or "").lower().split())
            if len(words) >= 2 and words <= labels:
                return lem, eid, tr
        return None

    if not asking_reason:
        if qsign and mentions:
            # «X растёт?» — сверяем знак с карточкой упомянутого понятия
            hit = _trend_card(mentions)
            if hit:
                lem, eid, tr = hit
                return {"type": "trend_check",
                        "who": ctx.label(eid) or lem,
                        "verb": qverb, "sign": qsign,
                        "yes": tr == qsign}
            return None
        if qsign and not mentions:
            names = sorted(lem for lem, _e, tr in cards if tr == qsign)
            if names:
                return {"type": "encyclopedic", "sub": "trend",
                        "who": "", "what": "", "verb": qverb,
                        "sign": qsign, "list": names}
            return None
        if (low.startswith("что происходит")
                or low.startswith("что произошло")
                or low.startswith("что случилось")):
            # «что происходит с X?» — знак изменения из карточки X
            hit = _trend_card(mentions)
            if hit:
                lem, eid, tr = hit
                return {"type": "trend",
                        "who": ctx.label(eid) or lem,
                        "verb": "расти" if tr > 0 else "падать",
                        "sign": tr}
            return None

    if not mentions:
        return None
    first_id = int(mentions[0]["id"])
    first_lem = ctx.label(first_id) or ""

    # (0.5) «где хранится/находится/есть X?» -> место P, где X LOCATED_IN P
    # Глагол-связку берём из таблицы рамок (frames.TABLE), а не из списка в коде:
    # «где <слово> X» — если это слово даёт LOCATED_IN, вопрос о месте.
    if low.startswith("где "):
        where_ok = False
        try:
            from pymorphy3 import MorphAnalyzer
            _m = MorphAnalyzer()
        except Exception:
            _m = None
        for w in re.findall(r"[а-яё]+", low):
            lemma = w
            if _m is not None:
                try:
                    lemma = _m.parse(w)[0].normal_form.lower()
                except Exception:
                    lemma = w
            if link_type(lemma) == "LOCATED_IN":
                where_ok = True
                break
    else:
        where_ok = False
    if where_ok:
        LOC = REL["LOCATED_IN"]
        # тема — сущность, чьё МЕСТО ищем. «где хранится генетическая информация»:
        # mentions[0]=генетический(признак), mentions[1]=информация(тема). Поэтому
        # перебираем ВСЕ mentions как кандидатов (не только первое).
        for cand_id in (int(m["id"]) for m in mentions):
            containers = []
            for tgt, rel, _l, _w in graph.synapses_of(cand_id):
                if rel != LOC:
                    continue
                lem = ctx.label(tgt) or ""
                if lem and lem not in containers:
                    containers.append(lem)
            if containers:
                return {"type": "encyclopedic", "sub": "where",
                        "who": ctx.label(cand_id) or "", "what": containers[0],
                        "verb": "", "list": containers}
        return None

    # (1) «из чего создаётся/состоит Y?» -> ингредиенты Y
    if "из чего" in low:
        # Отношения берём из таблицы рамок, а не пишем имена в коде:
        # «состоять из» → HAS_PART, «создаваться/образоваться из» → MADE_FROM.
        # REQUIRES — старое отношение для того же оборота (совместимость базы).
        codes = {REL[link_type("состоять")],
                 REL[link_type("создаваться")],
                 REL["REQUIRES"]}
        codes.discard(None)
        ings = []
        for tgt, rel, _l, _w in graph.synapses_of(first_id):
            if rel in codes:
                lem = ctx.label(tgt) or ""
                if lem and lem not in ings:
                    ings.append(lem)
        if ings:
            return {"type": "encyclopedic", "sub": "from_what",
                    "who": first_lem, "what": "", "verb": "",
                    "list": ings}
        return None

    # (1.5) «от чего зависит X?» / «что от чего зависит» -> факторы Y с DEPENDS_ON->X.
    # Учитель пишет «X -[DEPENDS_ON]-> Y» (X зависит от Y). Вопрос «от чего
    # зависит X» спрашивает про цели этих связей.
    if low.startswith("от чего") or low.startswith("отчего"):
        DEP = REL["DEPENDS_ON"]
        for cand_id in (int(m["id"]) for m in mentions):
            factors = []
            for tgt, rel, _l, _w in graph.synapses_of(cand_id):
                if rel != DEP:
                    continue
                lem = ctx.label(tgt) or ""
                if lem and lem not in factors:
                    factors.append(lem)
            if factors:
                return {"type": "encyclopedic", "sub": "depends",
                        "who": ctx.label(cand_id) or "", "what": "",
                        "verb": "", "list": factors}
        return None

    # (1.6) «что связано с X?» / «что зависит от X?» -> источники DEPENDS_ON->X.
    # Здесь вопрос об источниках зависимости, а не о факторах X.
    if low.startswith("что связано") or low.startswith("что связ") \
            or low.startswith("что зависит") or low.startswith("кто связан"):
        DEP = REL["DEPENDS_ON"]
        for cand_id in (int(m["id"]) for m in mentions):
            related = []
            for lem, meta in ctx.base["entities"].items():
                if not (isinstance(meta, dict) and meta.get("id")):
                    continue
                eid = int(meta["id"])
                if eid == cand_id:
                    continue
                for tgt, rel, _l, _w in graph.synapses_of(eid):
                    if rel == DEP and tgt == cand_id:
                        if lem not in related:
                            related.append(lem)
                        break
            if related:
                return {"type": "encyclopedic", "sub": "agent",
                        "who": related[0], "what": ctx.label(cand_id) or "",
                        "verb": "", "list": related}
        return None

    # (2) «что делает X?» -> действия X (REL_CAN_DO) и их объекты
    if low.startswith("что делает "):
        CAN = REL["REL_CAN_DO"]
        acts = []
        for tgt, rel, _l, _w in graph.synapses_of(first_id):
            if rel != CAN:
                continue
            a_lem = ctx.label(tgt) or ""
            objs = [ctx.label(o) or "" for o in _action_objects(ctx, graph, tgt)]
            objs = [o for o in objs if o]
            acts.append({"action": a_lem, "objects": objs})
        if acts:
            return {"type": "encyclopedic", "sub": "does",
                    "who": first_lem, "what": "", "verb": "",
                    "list": acts}
        return None

    # (2.5) «что вызывает/усиливает/ослабляет X?» -> источники X по связке.
    # Глагол-связку понималка распознаёт по таблице рамок frames.TABLE (та же
    # рамка, что и у учителя): «что вызывает дождь» -> сущности с CAUSES->дождь.
    # Берём только каузальные/влияющие связки: этот вопрос — про источники
    # влияния, не про локатив/материал/свойство (их ведут свои ветки).
    link_rel = _question_link_rel(low) if (low.startswith("что ")
                                            or low.startswith("кто ")) else None
    INFLUENCE_RELS = {"CAUSES", "INCREASES", "DECREASES"}
    if link_rel not in INFLUENCE_RELS:
        link_rel = None
    if link_rel:
        target_code = REL[link_rel]  # связка возвращает имя типа, в графе — код
        # цель — одна из упомянутых сущностей (первая может быть прилагательным-
        # признаком, как «вулканическая активность»); перебираем все mentions
        candidates = []
        seen = set()
        for m in mentions:
            i = int(m["id"])
            if i in seen:
                continue
            seen.add(i)
            candidates.append(i)
        for target_id in candidates:
            target_lem = ctx.label(target_id) or ""
            sources = []
            src_mod = "must"
            for lem, meta in ctx.base["entities"].items():
                if not (isinstance(meta, dict) and meta.get("id")):
                    continue
                eid = int(meta["id"])
                if eid == target_id:
                    continue
                hit = False
                for tgt, rel, _l, _w in graph.synapses_of(eid):
                    if rel == target_code and tgt == target_id:
                        if lem not in sources:
                            sources.append(lem)
                        hit = True
                        break
                if hit:
                    # модальность: самое слабое звено (may слабее must)
                    src_mod = _weaker_modality(
                        src_mod, _edge_modality(ctx, eid, target_id, link_rel))
            if sources:
                return {"type": "encyclopedic", "sub": "agent",
                        "who": sources[0], "what": target_lem, "verb": "",
                        "list": sources, "modality": src_mod}
        # нет источников-связок -> обычный путь (агент действия над объектом)

    # (3) «что/кто + конкретный глагол + объект?» -> агент действия над объектом
    if low.startswith("что ") or low.startswith("кто "):
        # объект действия — первый mention, но для конструкции «уровень кислорода»
        # первым идёт мера (уровень), а объект действия — следующее слово; поэтому
        # перебираем mentions по порядку как кандидатов на объект
        candidates = []
        seen = set()
        for m in mentions:
            i = int(m["id"])
            if i in seen:
                continue
            seen.add(i)
            candidates.append(i)
        for obj_id in candidates:
            obj_lem = ctx.label(obj_id) or ""
            agents = []
            agent_mods = {}
            for lem, meta in ctx.base["entities"].items():
                if not (isinstance(meta, dict) and meta.get("id")):
                    continue
                aid = int(meta["id"])
                if not aid or not _action_hits_object(graph, aid, obj_id):
                    continue
                obj_mod = _action_object_modality(ctx, graph, aid, obj_id)
                for ag, ag_mod in _agents_with_modality(ctx, graph, aid):
                    mod = _weaker_modality(ag_mod, obj_mod)
                    if ag not in agents:
                        agents.append(ag)
                        agent_mods[ag] = mod
                    else:
                        agent_mods[ag] = _weaker_modality(agent_mods[ag], mod)
            if agents:
                return {"type": "encyclopedic", "sub": "agent",
                        "who": agents[0], "what": obj_lem, "verb": "",
                        "list": agents,
                        "modality": agent_mods.get(agents[0], "must")}
        return None

    return None


def _question_change(qtext: str):
    """Глагол изменения в вопросе: (знак, лемма) или (0, '').

    «Почему падает точность?» -> (-1, 'падать'). Словарь глаголов изменения —
    языковая таблица frames.CHANGE_VERBS (не предметные слова).
    """
    from lang.ru.frames import change_sign
    words = re.findall(r"[а-яёА-ЯЁ]+", qtext or "")
    if not words:
        return 0, ""
    try:
        from pymorphy3 import MorphAnalyzer
        morph = MorphAnalyzer()
    except Exception:
        return 0, ""
    for i, w in enumerate(words):
        try:
            lemma = morph.parse(w.lower())[0].normal_form
        except Exception:
            continue
        sign = change_sign(lemma)
        if sign is None:
            continue
        if i > 0 and words[i - 1].lower() in ("не", "ни"):
            sign = -sign
        return int(sign), lemma
    return 0, ""


def _question_entity_ids(qtext: str, ctx: BaseContext) -> set:
    """id сущностей базы, упомянутых в вопросе (включая многословные имена)."""
    from lang.ru.understand import lemmas_of
    qlemmas = lemmas_of(qtext)
    ids = set()
    for lem in qlemmas:
        cid = ctx.eid.get(ctx.canon_of(lem)) or ctx.eid.get(lem)
        if cid:
            ids.add(int(cid))

    def _hit(part: str) -> bool:
        if part in qlemmas:
            return True
        stem = part[:4]
        return len(stem) >= 4 and any(
            q[:4] == stem for q in qlemmas if len(q) >= 4)

    for lem, eid in ctx.eid.items():
        parts = lem.split()
        if len(parts) > 1 and all(_hit(p) for p in parts):
            ids.add(int(eid))
    return ids


def _change_event_answer(qtext: str, events: list, ctx: BaseContext,
                         base: Optional[dict] = None):
    """Ответ «почему X растёт/падает?» из СОБЫТИЙ рассказа со знаком.

    Понималка кладёт в событие знак (sign) и модальность (modality).
    Если в истории есть событие с тем же знаком, которое вызывает изменение
    величины X (агентом — другой участник), это и есть причина.
    Возвращает (struct_причины, видели_ли_само_изменение):
       * struct — объяснение с агентом и модальностью;
       * (None, True) — изменение X в истории есть, но причины нет (честный
         no_reason, а не no_event);
       * (None, False) — в истории об этом изменении ничего нет.
    """
    qsign, qverb = _question_change(qtext)
    if not qsign:
        return None, False
    qids = _question_entity_ids(qtext, ctx)
    if not qids:
        return None, False
    from lang.ru.frames import change_sign
    # TREND В КАРТОЧКЕ ПОНЯТИЯ — тоже факт изменения: если в базе
    # записано «X падает» (trend -1), то «почему падает X?» — вопрос о
    # существующем изменении (no_reason при отсутствии причины), а не no_event.
    seen = False
    entities = ((base or {}).get("entities")
                or ctx.base.get("entities") or {})
    for _lem, meta in entities.items():
        if not (isinstance(meta, dict) and meta.get("id")):
            continue
        if int(meta["id"]) not in qids or meta.get("trend") is None:
            continue
        try:
            if int(meta["trend"]) == qsign:
                seen = True
                break
        except (TypeError, ValueError):
            continue
    if not events:
        return None, seen
    for ev in events:
        ev_sign = int(ev.get("sign") or 0)
        action_id = int(ev.get("action") or 0)
        action_label = ctx.label(action_id) or ""
        if not ev_sign:
            cs = change_sign(action_label)
            if cs is not None:
                ev_sign = int(cs)
                if ev.get("negated"):
                    ev_sign = -ev_sign
        if ev_sign != qsign:
            continue
        obj_id = int(ev.get("obj") or 0)
        subj_id = int(ev.get("subject") or 0)
        act_change = change_sign(action_label) is not None
        target = obj_id or (subj_id if act_change else 0)
        if target not in qids:
            continue
        seen = True
        if obj_id and subj_id and subj_id != obj_id:
            return {
                "type": "change_event",
                "who": ctx.label(target) or "",
                "what": ctx.label(target) or "",
                "verb": action_label,
                "agent": ctx.label(subj_id) or ev.get("subject_word") or "",
                "agent_word": ev.get("subject_word") or "",
                "question_verb": qverb,
                "modality": ev.get("modality") or "must",
                "quote": ev.get("text") or "",
            }, True
    return None, seen


def _find_relation_answer(qtext: str, question_ir: Optional[dict],
                          ctx: BaseContext, graph: Graph,
                          base: Optional[dict]) -> Optional[dict]:
    """«Найди связь A и B?»: показать отношения из базы между A и B.

    Участники — из question_ir (понималка уже нашла сущности); связь —
    прямые синапсы базы между ними (в любую сторону), текст — цитаты из
    источника (данные, без придуманных связок).
    """
    if not question_ir or not base:
        return None
    ids = []
    for clause in question_ir.get("clauses", []) or []:
        for m in clause.get("entities", []) or []:
            mid = int(m.get("id") or 0)
            if mid and mid not in ids:
                ids.append(mid)
    if len(ids) < 2:
        return None
    a, b = ids[0], ids[1]
    pair = {a, b}
    hits = []
    for s in base.get("synapses", []) or []:
        src = int(s.get("source") or 0)
        tgt = int(s.get("target") or 0)
        if src == tgt:
            continue
        if src in pair and tgt in pair:
            hits.append(s)
    if not hits:
        return None
    quotes = []
    for s in hits:
        q = (s.get("quote") or "").strip()
        if q and q not in quotes:
            quotes.append(q)
    la = ctx.label(a) or ""
    lb = ctx.label(b) or ""
    from lang.ru import think_words as _w
    quote_text = " ".join(quotes[:2])
    text = ((_w.ANSWER_RELATION_FMT % (la, lb, quote_text))
            if quote_text else (_w.ANSWER_RELATION_PLAIN_FMT % (la, lb)))
    return {"type": "why", "text": text,
            "chain": [{"source": a, "target": b,
                       "rel": s.get("rel", "")} for s in hits],
            "quotes": quotes}


def _meaning_answer(qtext: str, question_ir: Optional[dict],
                    ctx: BaseContext, graph: Graph,
                    base: Optional[dict]) -> Optional[dict]:
    """«Что означает X?»: значение из правила (PREVENTS/REL_CAN_DO).

    Ищем синапс-правило, имя источника которого целиком состоит из слов
    вопроса («сигнал красный» ⊂ «что означает красный сигнал светофора»),
    и отдаём цитату-значение из источника (данные, не выдумка).
    """
    if not base:
        return None
    words = set(re.findall(r"[а-яё]+", (qtext or "").lower()))
    if not words:
        return None
    best = None
    for s in base.get("synapses", []) or []:
        rel = (s.get("rel") or "").upper()
        if rel not in ("PREVENTS", "REL_CAN_DO"):
            continue
        src = int(s.get("source") or 0)
        src_name = (ctx.label(src) or "").lower()
        toks = set(src_name.split())
        if not toks or not toks <= words:
            continue
        score = len(toks)
        if best is None or score > best[0]:
            best = (score, s, ctx.label(src) or "",
                    ctx.label(int(s.get("target") or 0)) or "")
    if best is None:
        return None
    _score, s, src_name, tgt_name = best
    quote = (s.get("quote") or "").strip()
    if quote:
        # ПДД пишет термины капсом («КРАСНЫЙ СИГНАЛ, …») — нормализуем
        # ведущие заглавные слова в строчные (остальной текст уже обычный).
        m = re.match(r"^([А-ЯЁ][А-ЯЁ\s]+)", quote)
        if m:
            quote = m.group(1).lower() + quote[m.end():]
        text = quote
    else:
        from lang.ru import think_words as _w
        rel = (s.get("rel") or "").upper()
        if rel == "REL_CAN_DO":
            text = _w.ANSWER_ALLOWS_FMT % (src_name, tgt_name)
        else:
            text = _w.ANSWER_MEANING_PREVENTS_FMT % (src_name, tgt_name)
    return {"type": "meaning", "text": text,
            "quotes": [quote] if quote else []}


def _permission_answer(qtext: str, question_ir: Optional[dict],
                       ctx: BaseContext, graph: Graph,
                       base: Optional[dict]) -> Optional[dict]:
    """«Можно … X?»: если для X есть запретчик PREVENTS — ответ «нет…»."""
    if not base or not question_ir:
        return None
    from lang.ru.think_why import Graph as _WhyGraph
    from lang.ru.context_engine import find_forbidders
    from lang.ru import think_words as _w
    g = _WhyGraph(base)
    mids = []
    for clause in question_ir.get("clauses", []) or []:
        for m in clause.get("entities", []) or []:
            mid = int(m.get("id") or 0)
            if mid and mid not in mids:
                mids.append(mid)
    qwords = set(re.findall(r"[а-яё]+", (qtext or "").lower()))
    best = None
    for mid in mids:
        for cand in find_forbidders(g, mid, max_depth=3):
            x = cand["forbidder"]
            e = cand["edge"]
            x_name = g.name(x) or ""
            m_name = g.name(int(e.get("target") or 0)) or ""
            if not x_name or not m_name:
                continue
            toks = set(x_name.lower().split())
            overlap = len(toks & qwords)
            key = (-overlap, cand.get("cost", 0), cand.get("depth", 0))
            if best is None or key < best[0]:
                best = (key, x_name, m_name, cand)
    if best is None:
        return None
    _key, x_name, m_name, cand = best
    parts = x_name.split()
    subj = x_name
    if len(parts) >= 2:
        for p in parts:
            if p in qwords:
                rest = [w for w in parts if w != p]
                subj = "%s %s" % (p, " ".join(rest))
                break
    return {"type": "why",
            "text": _w.ANSWER_PERMISSION_FMT % (subj, m_name),
            "chain": cand.get("path", []),
            "quotes": cand.get("quotes", [])}


def _question_verb_lemma(qtext: str) -> str:
    """Лемма глагола-действия вопроса (первый глагольный токен).

    «В каких случаях используются проблесковые маячки?» -> «использоваться».
    Говорилка согласует его с субъектом ( русский слой): «маячок
    используется в следующих случаях: …». Пустая строка — если в вопросе
    нет глагола (тогда говорилка оформит перечень нейтрально).
    """
    from pymorphy3 import MorphAnalyzer
    morph = MorphAnalyzer()
    verb_pos = {"VERB", "INFN", "PRTF", "GRND", "PRTS"}
    for word in re.findall(r"[а-яё\-]+", (qtext or "").lower()):
        try:
            parsed = morph.parse(word)[0]
        except Exception:  # noqa: BLE001
            continue
        if parsed.tag.POS in verb_pos:
            return parsed.normal_form.lower()
    return ""


def _cases_answer(qtext: str, question_ir: Optional[dict],
                  ctx: BaseContext, graph: Graph,
                  base: Optional[dict]) -> Optional[dict]:
    """«В каких случаях …?»: список случаев из поля `cases` карточки субъекта.

    Субъект — упомянутая в вопросе сущность, у которой в базе есть поле
    cases (перечень случаев с провенансом пункта: цитата + номер). Движок
    не знает предметных слов — всё из данных. Нет данных — честный отказ.
    """
    if not base or not question_ir:
        return None
    mids = []
    for clause in question_ir.get("clauses", []) or []:
        for m in clause.get("entities", []) or []:
            mid = int(m.get("id") or 0)
            if mid and mid not in mids:
                mids.append(mid)
    if not mids:
        return None
    for mid in mids:
        for lem, meta in ctx.base["entities"].items():
            if not isinstance(meta, dict):
                continue
            if int(meta.get("id") or 0) != mid:
                continue
            cases = meta.get("cases") or []
            if cases:
                return {"type": "cases", "who": lem, "cases": cases}
    return None


def _honest_answer(qtext: str, events: list, ctx: BaseContext,
                   thought: dict, graph: Graph,
                   question_ir: Optional[dict] = None,
                   base: Optional[dict] = None) -> tuple:
    """Строит честный ответ из thought, без сюжета в коде.

    Объяснение только если движок вывел причинную цепочку от изменения
    состояния к спрашиваемому действию. Если действия-глагола вопроса в
    истории не было -> no_event. Иначе честный отказ no_reason.

    Дополнительный путь (Этап 4): ответы на вопросы-определения («что такое X?»)
    и вопросы-способности («может ли X делать Y?») — прямо из базы (description
    и REL_CAN_DO/OBJECT_OF), без сюжета и без хардкода.
    """
    if not qtext:
        return "no_event", {"reason": "no_question"}
    # отказ по анафоре: вопрос с местоимением, но кандидат неоднозначен/
    # отсутствует (resolve_anaphora поставил флаг refuse) — честно не угадываем
    if "refuse" in (thought.get("flags") or []):
        reason = thought.get("reason") or "no_participants"
        return "no_event", {"reason": reason}
    # Вопрос о ИЗМЕНЕНИИ («почему X растёт/падает?»): сначала граф (think_why),
    # потом события рассказа со знаком (понималка кладёт sign и modality).
    change_sign_q = _question_change(qtext)[0]
    low_q = (qtext or "").lower()
    if change_sign_q and ("почему" in low_q or "зачем" in low_q):
        why = _think_why_answer(qtext, base)
        if why:
            return "explained", why
    change_struct, change_seen = _change_event_answer(qtext, events, ctx,
                                                      base)
    if change_struct:
        return "explained", change_struct
    # Этап 4: определение / способность — раньше сюжетного пути, но только
    # если вопрос НЕ про историю (не было прочитано событий-действий).
    if not events:
        from lang.ru.question_forms import classify_question
        qkind = classify_question(qtext)
        if qkind == "cause":
            why = _think_why_answer(qtext, base)
            if why:
                return "explained", why
            # причина не найдена по графу — честный отказ, не проваливаемся
            return "no_event", {"reason": "no_relation"}
        if qkind == "find_relation":
            rel = _find_relation_answer(qtext, question_ir, ctx, graph, base)
            if rel:
                return "explained", rel
            return "no_event", {"reason": "no_relation"}
        if qkind == "meaning":
            ans = _meaning_answer(qtext, question_ir, ctx, graph, base)
            if ans:
                return "explained", ans
        if qkind == "permission":
            ans = _permission_answer(qtext, question_ir, ctx, graph, base)
            if ans:
                return "explained", ans
            return "no_event", {"reason": "no_relation"}
        if qkind == "cases":
            # «в каких случаях …?» — список случаев из поля cases карточки
            # субъекта (учитель собрал его из учебника). Нет данных — честно.
            ans = _cases_answer(qtext, question_ir, ctx, graph, base)
            if ans:
                # глагол вопроса («используются», «проявляется») — в struct:
                # говорилка согласует его с субъектом
                ans["verb"] = _question_verb_lemma(qtext)
                return "explained", ans
            return "no_event", {"reason": "no_cases"}
        etapa = _definition_or_capability_answer(qtext, question_ir, ctx, graph)
        if not etapa:
            # Этап 5: энциклопедический (справочный) режим без сюжета:
            # вопрос один, истории нет; ответ по данным базы
            # (REL_CAN_DO/OBJECT_OF/REQUIRES).
            etapa = _encyclopedic_answer(qtext, question_ir, ctx, graph)
        if etapa:
            return "explained", etapa
    # участники — из thought (движок их уже вывел), не из хрупких лемм.
    # Это чинит морфологию «ворону»->«ворон»: лиса/ворона распознаны
    # движком, а леммы вопроса про это не знают.
    who_id = int(thought.get("focus_id") or 0)
    what_id = int(thought.get("target_id") or 0)
    # Если в САМОМ вопросе назван субъект действия («Почему Надя отомстила
    # Васе?»), берём участников из вопросного IR: focus истории — вася (он
    # сказал), а действовала надя. IR уже разобрал падежи (субъект в
    # именительном, объект — в дательном/винительном).
    qev = None
    for clause in (question_ir or {}).get("clauses", []) or []:
        for ev in clause.get("events", []) or []:
            if ev.get("subject") and ev.get("action"):
                qev = ev
                break
        if qev:
            break
    if qev:
        subj = int(qev.get("subject") or 0)
        obj = int(qev.get("object") or qev.get("recipient") or 0)
        # если объект не распознан как роль (бывает при «ему» без объекта),
        # берём второго анимированного участника из сущностей вопроса
        # («Надя … Васе»: 6221, 6220)
        if not obj:
            for clause in (question_ir or {}).get("clauses", []) or []:
                for ent in clause.get("entities", []) or []:
                    eid = int(ent.get("id") or 0)
                    if eid and eid != subj and eid in ctx.animated:
                        obj = eid
                        break
                if obj:
                    break
        # подменяем только если субъект вопроса — анимированный участник
        if subj and subj in ctx.animated:
            who_id = subj
            if obj and obj in ctx.animated:
                what_id = obj
    who = ctx.label(who_id) if who_id else None
    what = ctx.label(what_id) if what_id else None

    # действие-глагол из вопроса (первый глагол-действие); было ли в истории
    qlemmas = lemmas_of(qtext)
    verb_lem = None
    _ctx = ctx.ctx()
    relate = _ctx.get("relate", {})
    for l in qlemmas:
        canon = ctx.canon_of(l)       # вариант -> канон (поехать -> ехать)
        meta = ctx.base["entities"].get(canon, {})
        if meta.get("kind") == "action":
            verb_lem = canon
            break
        # близкое действие по relate («приближаться»->подъехать/подойти/встать):
        # семантическая близость из данных, ядро слов не знает
        via = resolve_action_relate(canon, relate, ctx.eid)
        if via and ctx.base["entities"].get(via, {}).get("kind") == "action":
            verb_lem = via
            break

    # Правила-атрибутный путь (без relations): вопрос о действии на ключевое
    # слово (светофор) с атрибутом (цвет). Единственный анимированный субъект
    # -> who, правило читается из ящика правил (данные, не хардкод).
    if not (who and what) or who == what:
        rules_ans = _rules_answer(qtext, events, ctx, graph, who_id, verb_lem)
        if rules_ans:
            return "explained", rules_ans
        # «почему» по графу базы: PREVENTS + OBJECT_OF + RELATED
        # (см. lang/ru/think_why.py). Только по рёбрам, с цитатами.
        why = _think_why_answer(qtext, base)
        if why:
            return "explained", why
        if change_sign_q and change_seen:
            return "no_reason", {"reason": "no_reason",
                                 "who": who or "", "what": what or "",
                                 "verb": verb_lem or ""}
        # §30: в энциклопедическом режиме социальный симулятор не ищет
        # «двух участников» — причина не найдена по связям базы.
        mode = thought.get("mode") or (
            "social" if "relations" in (thought.get("flags") or [])
            else "encyclopedia")
        if mode == "encyclopedia":
            return "no_event", {"reason": "no_relation",
                                "who": who or "", "what": what or "",
                                "verb": verb_lem or ""}
        return "no_event", {"reason": "no_participants"}

    if change_sign_q and change_seen:
        return "no_reason", {"reason": "no_reason", "who": who or "",
                             "what": what or "", "verb": verb_lem or ""}
    happened = bool(verb_lem and any(
        ctx.label(int(ev.get("action", 0))) == verb_lem for ev in events))
    if not happened:
        return "no_event", {"reason": "no_event", "who": who,
                             "what": what, "verb": verb_lem or ""}

    # Самовопрос «почему»: причину ищет общий проход по числовым изменениям
    # состояния. Если проявление эмоции, переход и связь relate не подтверждены,
    # _composite_answer вернёт честный no_reason.
    return _composite_answer(qtext, events, ctx, thought, graph,
                             who, what, verb_lem)


def _think_why_answer(qtext: str, base: Optional[dict]) -> Optional[dict]:
    """Ответ «почему» из графа: think_why по рёбрам базы.

    Возвращает struct {type: why, text, chain, quotes} или None.
    Никаких предметных слов: только имена базы.
    """
    if "?" not in (qtext or "") or not base:
        return None
    from lang.ru.think_why import think_why
    res = think_why(qtext, base)
    if not res.get("found"):
        return None
    return {"type": "why", "text": res.get("answer", ""),
            "chain": res.get("chain", {}), "quotes": res.get("quotes", [])}


def _rules_answer(qtext: str, events: list, ctx: BaseContext, graph: Graph,
                  who_id: int, verb_lem: str) -> Optional[dict]:
    """Ответ по правилу ящика (без relations): действие на ключевое слово
    (светофор) с атрибутом (цвет). Если в истории было событие с действием
    вопроса, задевшее ключевое слово с атрибутом, и ящик правил сработал
    — возвращаем struct {type:rules, who, verb, about, attribute}. Иначе None.

    Всё читается из данных: about/attribute — из события (понималка), правило
    — из карточки ящика kind=='rules' в языке. Движок слов не знает.
    """
    if not verb_lem or not who_id:
        return None
    who = ctx.label(who_id)
    for ev in events:
        if ctx.label(int(ev.get("action", 0))) != verb_lem:
            continue
        about_id = int(ev.get("about", 0))
        attr_id = int(ev.get("attribute", 0))
        if not attr_id:
            continue
        if about_id:
            # прямой путь: слово-ключ (светофор) + атрибут (цвет)
            return {"type": "rules", "who": who or "",
                    "verb": verb_lem,
                    "about": ctx.label(about_id) or "",
                    "attribute": ctx.label(attr_id) or "",
                    "role_cause": "причина", "role_effect": "следствие"}
        # разговорная форма без слова-ключа («остановился на красный»):
        # глубокий поиск — две цепочки должны встретиться на одном ящике.
        # Прямой (обычный) путь входит сюда только если у нас есть субъект.
        box_id = whats_going_on(who_id, attr_id, ctx)
        if box_id:
            # подтверждённый ящик. Носителя атрибута (светофор) берём из
            # ДАННЫХ ящика (инструмент с этим атрибутом -> match.about_id),
            # а не из прибитого attribute_of карточки.
            about_label = ""
            for _lem, _meta in graph.meta.get("entities", {}).items():
                if not (isinstance(_meta, dict) and _meta.get("id") == box_id):
                    continue
                for _syn in _meta.get("synapses", []) or []:
                    _m = _syn.get("match") or {}
                    if int(_m.get("attribute_id") or 0) == attr_id:
                        _a = _m.get("about_id")
                        if _a:
                            about_label = ctx.label(int(_a)) or ""
                        break
                break
            return {"type": "rules", "who": who or "",
                    "verb": verb_lem,
                    "about": about_label,
                    "attribute": ctx.label(attr_id) or "",
                    "role_cause": "причина", "role_effect": "следствие"}
    return None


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


def _emotion_manifestation_cause(events: list, ctx: BaseContext,
                                 thought: dict, who_id: int, what_id: int,
                                 action_id: int) -> Optional[dict]:
    """Причина-ЭМОЦИЯ: переменная выросла -> родилась эмоция -> действие.

    Не требует ящика доверия/knowledge: работает по числовому следу
    состояний. Цепочка:
      1. в dynamic_synapses есть проявление: source=who_id, target=action_id,
         маркер emotion и variable;
      2. до действия было изменение той же переменной у who_id
         (kind=variable, origin=event), которое ПЕРЕСЕКЛО СТУПЕНЬ шкалы
         (after == weight проявления — то же число);
      3. между причинным событием и действием есть третье событие
         (обида: «сказал, что дура» -> «обиделась» -> «решила») —
         само действие эмоции считаем проявлением, не причиной.
    Слов движок не знает: имена шагов читаются из базы (данные).
    """
    manifestations = [
        d for d in thought.get("dynamic_synapses", [])
        if d.get("source") == who_id and d.get("target") == action_id
        and d.get("emotion") and d.get("variable")
    ]
    if not manifestations:
        return None
    steps = [i for i, ev in enumerate(events)
             if int(ev.get("action", 0)) == action_id
             and int(ev.get("subject", 0)) == who_id]
    if not steps:
        return None
    action_step = max(steps)
    changes = thought.get("state_changes", [])
    for manifestation in reversed(manifestations):
        var = manifestation.get("variable")
        weight = int(manifestation.get("weight", -1))
        cands = [c for c in changes
                 if c.get("kind") == "variable"
                 and int(c.get("entity", 0)) == who_id
                 and c.get("variable") == var
                 and int(c.get("after", -1)) == weight
                 and 0 <= int(c.get("event_index", -1)) < action_step]
        cands.sort(key=lambda c: int(c.get("event_index", -1)), reverse=True)
        for change in cands:
            ei = int(change.get("event_index", -1))
            ev = events[ei] if 0 <= ei < len(events) else {}
            actor = int(ev.get("subject", 0)) or 0
            return {
                "emotion": manifestation.get("emotion", ""),
                "variable": var,
                "from": int(change.get("before", 0)),
                "to": int(change.get("after", 0)),
                "event_index": ei,
                "event_action": int(ev.get("action", 0)),
                "actor": ctx.label(actor) if actor else "",
                "actor_id": actor,
                "said_about": int(ev.get("attribute", 0)
                                  or ev.get("object", 0) or 0),
            }
    return None


def _last_state_cause(events: list, ctx: BaseContext, thought: dict,
                      who_id: int, what_id: int, action_id: int) -> Optional[dict]:
    """Последняя подтверждённая причина действия в числовом следе состояний.

    Действие вопроса -> проявление рождённой эмоции -> последний переход её
    переменной перед действием -> обрушение связанного ящика на том же событии
    -> понятие, одновременно присутствующее в knowledge и relate ящика.
    """
    manifestations = [
        d for d in thought.get("dynamic_synapses", [])
        if d.get("source") == who_id and d.get("target") == action_id
        and "emotion" in d and d.get("variable")
    ]
    action_steps = [i for i, ev in enumerate(events)
                    if int(ev.get("action", 0)) == action_id
                    and int(ev.get("subject", 0)) == who_id
                    and what_id in (int(ev.get("obj", 0)),
                                    int(ev.get("recipient", 0)))]
    if not action_steps:
        return None
    action_step = max(action_steps)
    changes = thought.get("state_changes", [])
    box_changes = [c for c in changes if c.get("kind") == "box"]
    for manifestation in reversed(manifestations):
        candidates = [
            c for c in changes
            if c.get("kind") == "variable"
            and c.get("origin") == "knowledge"
            and int(c.get("entity", 0)) == who_id
            and c.get("variable") == manifestation.get("variable")
            and int(c.get("after", -1)) == int(manifestation.get("weight", -2))
            and 0 <= int(c.get("event_index", -1)) < action_step
        ]
        candidates.sort(key=lambda c: int(c.get("event_index", -1)),
                        reverse=True)
        for change in candidates:
            box_id = int(change.get("box_id", 0))
            ei = int(change.get("event_index", -1))
            about = int(change.get("about", 0))
            box_lemma = ctx.label(box_id)
            box_meta = ctx.base.get("entities", {}).get(box_lemma, {})
            minimum = int(box_meta.get("minimum", 0))
            collapsed = any(
                int(c.get("box_id", 0)) == box_id
                and int(c.get("event_index", -1)) == ei
                and int(c.get("after", 0)) == minimum
                and int(c.get("before", 0)) > int(c.get("after", 0))
                and who_id in (c.get("scope") or [])
                and what_id in (c.get("scope") or [])
                and about in (c.get("scope") or [])
                for c in box_changes)
            if not collapsed:
                continue
            related_ids = {ctx.eid[name] for name in box_meta.get("relate", [])
                           if name in ctx.eid}
            known_ids = {
                int(k.get("content", 0))
                for k in thought.get("knowledge", {}).get(who_id, [])
                if int(k.get("event_index", -1)) == ei
                and int(k.get("about", 0)) == about
            }
            concept_ids = [int(c) for c in change.get("concept_ids", [])
                           if int(c) in related_ids and int(c) in known_ids]
            if not concept_ids:
                continue
            concept_id = concept_ids[-1]
            concept_lemma = ctx.label(concept_id)
            concept_meta = ctx.base.get("entities", {}).get(concept_lemma, {})
            event = events[ei]
            return {
                "concept": concept_lemma,
                "concept_id": concept_id,
                "cause_preposition": concept_meta.get("cause_preposition", ""),
                "cause_case": concept_meta.get("cause_case", ""),
                "actor": ctx.label(int(event.get("subject", 0))) or "",
                "action": ctx.label(int(event.get("action", 0))) or "",
                "about": ctx.label(about) or "",
                "owner": ctx.label(who_id) or "",
                "event_index": ei,
            }
    return None


def _composite_answer(qtext: str, events: list, ctx: BaseContext, thought: dict,
                      graph: Graph, who: str, what: str,
                      verb_lem: str) -> tuple:
    """Комплексный ответ как ЦЕПОЧКА выведенных фактов (не три слота).

    Каждый узел — факт, который движок реально вывел в thought. Сначала
    доказывается последняя причина из state_changes; эмоция и способность
    добавляются только после неё, поэтому сами по себе не создают объяснение.
    Текст собирает говорилка lang/ru.
    """
    who_id = ctx.eid.get(who, 0)
    what_id = ctx.eid.get(what, 0)
    if not verb_lem:
        return "no_reason", {"reason": "no_verb", "who": who,
                              "what": what, "verb": ""}
    action_id = ctx.eid.get(verb_lem, 0)

    cause = _last_state_cause(events, ctx, thought, who_id, what_id, action_id)
    if not cause:
        # второй путь причины — ЭМОЦИЯ (переменная -> ступень шкалы ->
        # рождённая эмоция -> её REL_AGGRESSION-проявление = действие вопроса)
        emo = _emotion_manifestation_cause(events, ctx, thought, who_id,
                                           what_id, action_id)
        if emo:
            said_by = emo["actor"]
            said_about = (ctx.label(emo["said_about"])
                          if emo["said_about"] else "")
            facts = [{"kind": "emotion_change", "role": "причина",
                      "who": who, "variable": emo["variable"],
                      "from": emo["from"], "to": emo["to"],
                      "emotion": emo["emotion"],
                      "event_index": emo["event_index"],
                      "actor": said_by,
                      "actor_action": ctx.label(emo["event_action"]),
                      "said_about": said_about},
                     {"kind": "emotion", "role": "эмоция", "who": who,
                      "emotion": emo["emotion"], "bad": emo["to"]}]
            owner_id = _can_do(graph, who_id, action_id)
            if owner_id:
                facts.append({"kind": "can_do", "role": "способность",
                              "who": who, "action": verb_lem,
                              "via": ctx.label(owner_id)})
            return "explained", {"type": "composite", "who": who,
                                  "what": what, "verb": verb_lem,
                                  "facts": facts}
        return "no_reason", {"reason": "no_reason", "who": who,
                              "what": what, "verb": verb_lem}
    facts = [
        {"kind": "concept", "role": "причина", "who": who, "what": what,
         **{k: cause[k] for k in ("concept", "concept_id",
                                  "cause_preposition", "cause_case")}},
        {"kind": "knowledge", "role": "причина", "who": who, "what": what,
         **{k: cause[k] for k in ("actor", "action", "about", "owner",
                                  "event_index")}},
    ]
    # (b) эмоция, рождённая из числа bad (динам. синапсы с маркером emotion)
    born = [d for d in thought.get("dynamic_synapses", [])
            if d.get("source") == who_id and "emotion" in d]
    if born:
        facts.append({"kind": "emotion", "role": "эмоция", "who": who,
                      "emotion": born[0].get("emotion", ""),
                      "bad": born[0].get("weight", 0)})
    # (c) способность — класс-владелец из графа (REL_CAN_DO)
    owner_id = _can_do(graph, who_id, action_id)
    if owner_id:
        facts.append({"kind": "can_do", "role": "способность",
                      "who": who, "action": verb_lem,
                      "via": ctx.label(owner_id)})

    if not facts:
        return "no_reason", {"reason": "no_reason", "who": who,
                              "what": what, "verb": verb_lem}
    return "explained", {"type": "composite", "who": who, "what": what,
                          "verb": verb_lem, "facts": facts}


