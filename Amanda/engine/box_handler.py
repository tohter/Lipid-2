#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Общий исполнитель правил из поля synapses карточек ящиков."""
from typing import Dict, Iterable, List, Optional

from engine.ir import REL


class BoxHandler:
    """Применяет описанные базой правила к IR без знания типов ящиков."""

    def __init__(self, graph):
        self.graph = graph
        self.dynamic_synapses: List[dict] = []
        self._born_emotion: List[dict] = []  # рождённые эмоции-сущности
        self.entities = graph.meta.get("entities", {})
        self.animated_ids = {
            int(meta["id"]) for meta in self.entities.values()
            if isinstance(meta, dict) and meta.get("id") and meta.get("animated")
        }
        self.boxes = {
            int(meta["id"]): meta for meta in self.entities.values()
            if isinstance(meta, dict) and meta.get("id") and meta.get("box")
        }
        # эмоции: НЕ ящик-контейнер, а шкалы + синапсы для переменных good/bad,
        # развёрнутых на каждой живой сущности. Движок НЕ знает слова «эмоция» —
        # читает шкалу и синапсы из базы (kind='emotion').
        self.emotion_box = next(
            (b for b in self.boxes.values()
             if isinstance(b, dict) and b.get("kind") == "emotion"), None)
        self._emotion_mood_ids = set()
        if self.emotion_box:
            for syn in self.emotion_box.get("synapses", []):
                mw = syn.get("match", {}).get("mood_word")
                if mw:
                    self._emotion_mood_ids.add(int(mw))
        # ТОНАЛЬНОСТЬ СЛОВА (тег [sem:neg]/[sem:pos] из карточки, поле
        # `properties`): id сущности -> вес. Движок НЕ знает слов «дура»
        # или «умница» — он видит только число, которое поставлено в
        # карточке (данные). Вес — заготовка (сейчас 50 у всех), позже
        # уточняется обучением по текстам.
        self.sem_weight: Dict[int, int] = {}
        self.sem_polarity: Dict[int, str] = {}
        for meta in self.entities.values():
            if not isinstance(meta, dict) or not meta.get("id"):
                continue
            props = meta.get("properties") or {}
            if not isinstance(props, dict):
                continue
            for key, polarity in (("sem:neg", "neg"), ("sem:pos", "pos")):
                if key in props:
                    try:
                        w = int(props[key])
                    except (TypeError, ValueError):
                        continue
                    self.sem_weight[int(meta["id"])] = w
                    self.sem_polarity[int(meta["id"])] = polarity

    def sem_of(self, eid: int) -> tuple:
        """(вес, знак) тональности слова или (0, "") если тега нет."""
        eid = int(eid or 0)
        return (int(self.sem_weight.get(eid, 0)),
                str(self.sem_polarity.get(eid, "")))

    def emotion_scale(self) -> dict:
        """Шкала «число -> слово» из базы (kind='emotion'). Движок не знает
        слов «агрессия/радость» — они данные."""
        if not self.emotion_box:
            return {"good": [], "bad": []}
        return self.emotion_box.get("scales", {"good": [], "bad": []})

    def analyze_question(self, question_ir: Dict) -> Dict:
        flags = set()
        trace: List[dict] = []
        for clause_index, clause in enumerate(question_ir.get("clauses", [])):
            animated = [m for m in clause.get("entities", [])
                        if int(m.get("id", 0)) in self.animated_ids]
            unique_ids = sorted({int(m["id"]) for m in animated})
            positions = [int(m["position"]) for m in animated]
            between = []
            if len(unique_ids) >= 2:
                left, right = min(positions), max(positions)
                between = [int(pos) for pos in clause.get("verbs", [])
                           if left < int(pos) < right]
            passed = len(unique_ids) >= 2 and bool(between)
            trace.append({"clause": clause_index, "animated_ids": unique_ids,
                          "verb_positions_between": between, "relations": passed})
            if passed:
                flags.add("relations")

        focus = target = action = 0
        for event in question_ir.get("events", []):
            subj = int(event.get("subject", 0))
            obj = int(event.get("object", 0))
            if subj in self.animated_ids and obj in self.animated_ids:
                focus, target = subj, obj
                action = int(event.get("action", 0))
                break
        trace.append({"question_focus": focus, "question_target": target,
                      "question_action": action})
        mode = "social" if "relations" in flags else "encyclopedia"
        if mode == "encyclopedia":
            flags.add("encyclopedia")
        return {"flags": sorted(flags), "mode": mode, "trace": trace,
                "focus_id": focus, "target_id": target,
                "question_action": action}

    @staticmethod
    def _path(root: dict, path: str):
        value = root
        for key in path.split("."):
            if not isinstance(value, dict):
                return None
            value = value.get(key)
        return value

    def _scope(self, box: dict, question: dict, event: dict,
               states: Optional[dict] = None) -> tuple:
        sources = {"question": question, "event": event}
        values = []
        bindings = box.get("scope_bindings", {})
        for field in box.get("scope_fields", []):
            source = bindings.get(field, "")
            root_name, _, path = source.partition(".")
            values.append(int(self._path(sources.get(root_name, {}), path) or 0))
        # обрушение доверия по событию, которое не назвало предмет (about=0):
        # наследуем предмет установленного доверия той же пары (owner, other),
        # чтобы decr бил в ТОТ ЖЕ скоуп (а не плодил параллельное 0-состояние).
        # Управляется данными: флаг scope_inherit_about в карточке ящика.
        if states and box.get("scope_inherit_about"):
            fields = box.get("scope_fields", [])
            if "about" in fields:
                apos = fields.index("about")
                if values[apos] == 0:
                    best = None
                    bestv = -1
                    for (bid, sc), v in states.items():
                        if bid != int(box.get("id", 0)):
                            continue
                        if len(sc) != len(values) or sc[apos] == 0:
                            continue
                        if sc[:apos] != tuple(values[:apos]):
                            continue
                        if v > bestv:
                            best = sc
                            bestv = v
                    if best is not None:
                        values[apos] = best[apos]
        return tuple(values)

    def _matches(self, event: dict, pattern: dict, question: dict) -> tuple:
        checks = []
        for key in ("action_id", "audience_id", "about_id", "attribute_id"):
            if key in pattern:
                event_key = {"action_id": "action", "about_id": "about",
                             "attribute_id": "attribute"}.get(key, key)
                ok = int(event.get(event_key, 0)) == int(pattern[key])
                checks.append({"field": event_key, "expected": int(pattern[key]),
                               "actual": int(event.get(event_key, 0)), "passed": ok})
                if not ok:
                    return False, 0, checks
        for event_field, role_key in (("subject", "subject_role"),
                                      ("object", "object_role"),
                                      ("recipient", "recipient_role")):
            role = pattern.get(role_key)
            if role:
                expected = int(question.get(f"{role}_id", 0))
                actual = int(event.get(event_field, 0))
                ok = bool(expected and actual == expected)
                checks.append({"field": event_field, "role": role,
                               "expected": expected, "actual": actual,
                               "passed": ok})
                if not ok:
                    return False, 0, checks
        # ТОНАЛЬНОСТЬ ПРЕДМЕТА СОБЫТИЯ (тег [sem:neg]/[sem:pos] в карточке).
        # Условие — ДАННЫЕ: какие роли события считаются предметом
        # (`sem_roles`, по умолчанию object, attribute, about) и какой
        # знак требуется (`sem_polarity`: "neg"/"pos", "" — любой).
        # Вес тега движок берёт из карточки (sem_weight), а не из правила.
        if "sem_polarity" in pattern or "sem_roles" in pattern:
            want = str(pattern.get("sem_polarity", "") or "")
            roles = pattern.get("sem_roles") or [
                "object", "attribute", "about"]
            hits = []
            for r in roles:
                eid = int(event.get(r, 0) or 0)
                if not eid:
                    continue
                w, pol = self.sem_of(eid)
                if w and (not want or pol == want):
                    hits.append({"role": r, "entity": eid,
                                 "weight": w, "polarity": pol})
            ok = bool(hits)
            checks.append({"field": "sem", "want": want,
                           "roles": list(roles), "hits": hits,
                           "passed": ok})
            if not ok:
                return False, 0, checks
        partner = 0
        roles = pattern.get("partner_roles", [])
        for role in roles:
            candidate = int(event.get(role, 0))
            if candidate in self.animated_ids:
                partner = candidate
                break
        if pattern.get("partner_role"):
            expected = int(question.get(f"{pattern['partner_role']}_id", 0))
            ok = bool(expected and partner == expected)
            checks.append({"field": "partner", "expected": expected,
                           "actual": partner, "passed": ok})
            if not ok:
                return False, partner, checks
        if pattern.get("partner_animated") and not partner:
            checks.append({"field": "partner_animated", "passed": False})
            return False, 0, checks
        return True, partner, checks

    @staticmethod
    def _is_social_box(box: dict) -> bool:
        """Социальный ли ящик: доверие/отношения, эмоции, знание-ожидание."""
        if not isinstance(box, dict):
            return False
        if box.get("kind") in ("emotion", "knowledge"):
            return True
        return "relations" in (box.get("activation_flags") or [])

    def analyze_story(self, question_result: Dict,
                      events: Iterable[dict]) -> Dict:
        result = dict(question_result)
        self._born_emotion = []
        flags = set(result.get("flags", []))
        # §30: социальный симулятор — только в social-режиме. Без поля
        # `mode` (старые вызовы/тесты) сохраняем прежнее поведение.
        mode = result.get("mode")
        if mode is None:
            social = True
        elif mode == "social":
            social = True
            flags.add("relations")
        else:
            social = False
            flags.discard("relations")
        states = {}
        state_changes = []
        box_history = []   # состояния ящиков по шагам (для is_increased)
        active_boxes = set()
        matched = []
        trace = list(result.get("trace", []))

        # Флаг выбирает ящики по декларации в базе; графовые триггеры могут
        # активировать остальные ящики во время чтения событий.
        for box_id, box in self.boxes.items():
            if not social and self._is_social_box(box):
                continue
            if flags.intersection(box.get("activation_flags", [])):
                active_boxes.add(box_id)

        for index, event in enumerate(events):
            about = int(event.get("about", 0))
            triggered = set()
            if about:
                for rel, box_id, _layer, _weight in self.graph.outgoing(about) or []:
                    if rel == "ACTIVATES" and box_id in self.boxes:
                        if not social and self._is_social_box(self.boxes[box_id]):
                            continue
                        active_boxes.add(box_id)
                        triggered.add(box_id)
            trace.append({"event": index, "about": about,
                          "activated_boxes": sorted(triggered)})
            if event.get("negated"):
                trace.append({"event": index, "matched": False,
                              "reason": "negated"})
                box_history.append(dict(states))
                continue

            for box_id in sorted(active_boxes):
                box = self.boxes[box_id]
                for rule_index, rule in enumerate(box.get("synapses", [])):
                    pattern = rule.get("match", {})
                    if pattern.get("requires_trigger_in_event") and box_id not in triggered:
                        continue
                    if pattern.get("requires_active_box") and box_id not in active_boxes:
                        continue
                    passed, partner, checks = self._matches(event, pattern, result)
                    trace.append({"event": index, "box_id": box_id,
                                  "rule": rule_index, "checks": checks,
                                  "matched": passed})
                    if not passed:
                        continue
                    scope = self._scope(box, result, event, states)
                    key = (box_id, scope)
                    old = states.get(key, int(box.get("initial", 0)))
                    weight = int(rule.get("weight", 0))
                    command = rule.get("command")
                    if command == "incr":
                        new = min(int(box.get("maximum", 255)), old + weight)
                    elif command == "decr":
                        new = max(int(box.get("minimum", 0)), old - weight)
                    elif command == "set":
                        new = weight
                    else:
                        trace.append({"event": index, "box_id": box_id,
                                      "rule": rule_index,
                                      "error": "unknown_command"})
                        continue
                    states[key] = new
                    match_result = {"box_id": box_id, "rule": rule_index,
                                    "scope": list(scope), "command": command,
                                    "weight": weight, "before": old, "after": new,
                                    "event_index": index, "partner_id": partner}
                    matched.append(match_result)
                    if new != old:
                        state_changes.append({
                            "kind": "box", "box_id": box_id,
                            "scope": list(scope), "event_index": index,
                            "before": old, "after": new,
                            "command": command,
                        })
                    trace.append({**match_result, "matched": True})
            box_history.append(dict(states))

        # ── ЭМОЦИИ: переменные good/bad на каждой живой сущности ──────────
        # Эмоция — свойство animated (по умолчанию 0), НЕ ящик-контейнер.
        # Ящик emotions (kind='emotion') — таблица синапсов «событие -> сдвиг»,
        # применяется ко всем событиям перебором, как и прочие ящики. Движок НЕ
        # знает слова «доверие»: синапс is_increased ссылается на box_id ящика,
        # а рост проверяется по журналу состояний между шагами.
        if social:
            participants = {int(v) for ev in events for v in
                            (ev.get("subject"), ev.get("recipient"),
                             ev.get("obj")) if v}
            # Стартовые значения переменных — из карточки ящика (`initial`
            # словарём по переменным, если задан; иначе 0). Так шкала
            # «качество» может стартовать с нейтрали (100), а good/bad — с 0.
            emo_init = (self.emotion_box or {}).get("initial") or {}
            if not isinstance(emo_init, dict):
                emo_init = {}
            emo_default = (emo_init.get("default", 0)
                           if isinstance(emo_init, dict) else 0)
            emotions = {
                eid: {"entity": eid,
                      **{v: int(emo_init.get(v, emo_default))
                         for v in (self.emotion_box or {}).get(
                             "variables", ["good", "bad"])}}
                for eid in sorted(self.animated_ids & participants)}
            journal = []
            # Единый числовой след всех изменений: и непосредственных, и выведенных
            # позже из знаний. Он нужен для поиска причины по before/after, а не по
            # имени события или ящика.
            # переменные эмоций читаются из карточки (good/bad в данных); формат
            # вывода не меняется. Определяем заранее — его использует и блок знаний.
            emo_vars = (self.emotion_box.get("variables", ["good", "bad"])
                        if self.emotion_box else ["good", "bad"])
            if self.emotion_box:
                emo_synapses = self.emotion_box.get("synapses", [])
                emo_max = int(self.emotion_box.get("maximum", 255))
                for index, event in enumerate(events):
                    before = [{"entity": e["entity"],
                                **{v: e[v] for v in emo_vars}}
                               for e in emotions.values()]
                    mood_ids = {int(m) for m in event.get("mood", [])}
                    prev_boxes = box_history[index - 1] if index > 0 else {}
                    cur_boxes = box_history[index] if index < len(box_history) else {}
                    for rule in emo_synapses:
                        match = rule.get("match", {})
                        eff = rule.get("effect", {})
                        variable = eff.get("variable")
                        command = eff.get("command")
                        weight = int(rule.get("weight", 0))
                        targets = []
                        if "is_increased" in match:
                            # динамическая сущность выросла между шагами журнала:
                            # синапс ссылается на box_id ящика (напр. доверие 9005),
                            # рост проверяется по состоянию ящика на этом шаге vs прошлом.
                            spec = match["is_increased"]
                            box_id = int(spec.get("box_id", 0))
                            on_role = spec.get("on", "recipient")
                            tgt = int(event.get(on_role, 0))
                            increased = False
                            for key, cur in cur_boxes.items():
                                if key[0] != box_id or tgt not in key[1]:
                                    continue
                                box = self.boxes.get(box_id, {})
                                prev = prev_boxes.get(key, int(box.get("initial", 0)))
                                if cur > prev:
                                    increased = True
                                    break
                            if increased:
                                targets = [tgt] if tgt in self.animated_ids else []
                        else:
                            mw = match.get("mood_word")
                            if mw and int(mw) not in mood_ids:
                                continue
                            # ТОНАЛЬНОСТЬ ПРЕДМЕТА СОБЫТИЯ (тег [sem:neg]/[sem:pos]
                            # из карточки). Правило ссылается на ЗНАК (данные), а вес
                            # берёт из карточки слова (`weight_from: "sem"`) — чтобы
                            # тег был ОДНИМ числом на слово, а не числом в каждом правиле.
                            sem_hits = []
                            if "sem_polarity" in match or "sem_roles" in match \
                                    or rule.get("weight_from") == "sem":
                                want = str(match.get("sem_polarity", "") or "")
                                sroles = match.get("sem_roles") or [
                                    "object", "attribute", "about"]
                                for r in sroles:
                                    eid = int(event.get(r, 0) or 0)
                                    if not eid:
                                        continue
                                    w, pol = self.sem_of(eid)
                                    if w and (not want or pol == want):
                                        sem_hits.append({"role": r,
                                                         "entity": eid,
                                                         "weight": w})
                                if not sem_hits:
                                    continue
                                if rule.get("weight_from") == "sem":
                                    weight = int(sem_hits[0]["weight"])
                            # на кого действует: оба / субъект / партнёр
                            if eff.get("entity") == "both":
                                targets = [int(event.get("subject", 0)),
                                           int(event.get("recipient", event.get("obj", 0)))]
                            elif eff.get("entity") == "subject":
                                targets = [int(event.get("subject", 0))]
                            elif eff.get("entity") == "partner":
                                p = int(event.get("recipient", event.get("obj", 0)))
                                targets = [p] if p in self.animated_ids else []
                            elif eff.get("entity") == "sem_subject":
                                # субъект, сказавший слово с тегом (говорящий)
                                targets = [int(event.get("subject", 0))]
                            elif eff.get("entity") in ("recipient", "object"):
                                # адресат/объект события (тот, о ком сказано)
                                role = eff.get("entity")
                                tgt = int(event.get(role, 0) or 0)
                                if not tgt:
                                    tgt = int(event.get("object", 0) or 0)
                                if tgt in self.animated_ids:
                                    targets = [tgt]
                        for tgt in targets:
                            if tgt not in emotions or variable not in emo_vars:
                                continue
                            old = emotions[tgt][variable]
                            if command == "incr":
                                emotions[tgt][variable] = min(emo_max, old + weight)
                            elif command == "decr":
                                emotions[tgt][variable] = max(0, old - weight)
                            elif command == "set":
                                emotions[tgt][variable] = min(emo_max, weight)
                    for previous in before:
                        eid = previous["entity"]
                        for variable in emo_vars:
                            old = int(previous.get(variable, 0))
                            new = int(emotions[eid].get(variable, 0))
                            if old != new:
                                state_changes.append({
                                    "kind": "variable", "origin": "event",
                                    "entity": eid, "variable": variable,
                                    "event_index": index,
                                    "before": old, "after": new,
                                })
                                # РОЖДЕНИЕ ЭМОЦИИ-СУЩНОСТИ ОТ СИНАПСА (не только
                                # от знания): переменная пересекла СТУПЕНЬ шкалы
                                # (напр. bad 0->50 при пороге обиды 50) — рождается
                                # сущность-ступень и её REL_AGGRESSION-рёбра
                                # (возможные проявления: отомстить, ударить...).
                                # Пороги и слова — в данных (scales), движок слов
                                # не знает.
                                if variable == "bad":
                                    self._birth_emotion_entity(
                                        eid, new, variable, emo_max)
                    journal.append({
                        "event_index": index,
                        "before": list(before),
                        "after": [{"entity": e["entity"],
                                    **{v: e[v] for v in emo_vars}}
                                   for e in emotions.values()],
                        "emotions": [{"entity": e["entity"],
                                       **{v: e[v] for v in emo_vars}}
                                      for e in emotions.values()],
                    })

            # ── ЗНАНИЕ + ОЖИДАНИЕ (после журнала) ─────────────────────────────
            # Стек знаний на каждой живой сущности + булево ожидание неразглашения.
            # Строится ПОСЛЕ журнала из сработавших синапсов ящика доверия:
            #   incr (поделилась/доверилась секретом) -> ожидание у владельца,
            #       владелец знает, что партнёр знает секрет; партнёр знает секрет;
            #   decr публично (разболтала) -> если владелец наблюдал (видел) ->
            #       владелец знает о предательстве.
            # Эмоция: знание о предательстве + нарушенное ожидание -> bad=230;
            # знание о предательстве без ожидания -> bad=180. Веса — из базы.
            knowledge = {eid: [] for eid in sorted(self.animated_ids & participants)}
            expectations = {}          # (owner, about) -> True  (неразглашение)
            knowledge_box = next(
                (b for b in self.boxes.values()
                 if isinstance(b, dict) and b.get("kind") == "knowledge"), None)
            if knowledge_box is not None:
                # ВСЯ привязка к содержанию читается из карточки knowledge:
                # какой ящик наблюдать (watches), имена ролей области (roles),
                # семантика наблюдателя (observer_semantic), карта команда -> действия
                # (on_command), значения эмоций (emotion). Движок не знает слов.
                emo_cfg = knowledge_box.get("emotion", {})
                bad_var = emo_cfg.get("variable", "bad")
                bad_with = int(emo_cfg.get("bad_with_expectation", 0))
                bad_without = int(emo_cfg.get("bad_no_expectation", 0))
                kb_max = int(knowledge_box.get("maximum", 255))
                watch_id = int(knowledge_box.get("watches", 0))
                roles = knowledge_box.get("roles", {})
                holder_f = roles.get("holder", "owner")
                partner_f = roles.get("partner", "other")
                about_f = roles.get("about", "about")
                observer_sem = knowledge_box.get("observer_semantic", "")
                on_command = knowledge_box.get("on_command", {})
                watch_box = self.boxes.get(watch_id, {})
                scope_fields = watch_box.get("scope_fields", [])
                positions = {f: i for i, f in enumerate(scope_fields)}
                hpos = positions.get(holder_f, 0)
                ppos = positions.get(partner_f, 1)
                apos = positions.get(about_f, 2)
                # наблюдатели: субъект события-глагола с семантикой observer_semantic
                observer_action_ids = {
                    int(meta["id"]) for meta in self.entities.values()
                    if isinstance(meta, dict)
                    and meta.get("semantic") == observer_sem}
                observers = {int(ev.get("subject", 0)) for ev in events
                             if int(ev.get("action", 0)) in observer_action_ids}
                # концепты-нарушения: из decr-действий (это двигает эмоцию)
                violation_ids = {
                    int(spec["content"]) for specs in on_command.values()
                    for spec in specs
                    if spec.get("kind") == "holder_detects_violation"
                    and spec.get("content") is not None}
                if watch_id in self.boxes:
                    for ms in matched:
                        if int(ms.get("box_id", 0)) != watch_id:
                            continue
                        sc = list(ms.get("scope", []))
                        if len(sc) < 3:
                            continue
                        holder = int(sc[hpos])
                        partner = int(sc[ppos])
                        about = int(sc[apos])
                        ei = int(ms.get("event_index", -1))
                        cmd = ms.get("command")
                        for spec in on_command.get(cmd, []):
                            kind = spec.get("kind")
                            if kind == "expect_holder":
                                # ожидание у владельца + владелец знает, что партнёр
                                # знает (концепт из данных)
                                expectations[(holder, about)] = True
                                concept = int(spec.get("concept", 0))
                                if holder in knowledge:
                                    knowledge[holder].append(
                                        {"content": concept, "about": about,
                                         "event_index": ei})
                            elif kind == "partner_learns":
                                # партнёр узнал сам предмет (значение about)
                                if partner in knowledge:
                                    knowledge[partner].append(
                                        {"content": about, "about": 0,
                                         "event_index": ei})
                            elif kind == "holder_detects_violation" \
                                    and holder in observers:
                                # публичное разглашение, и владелец наблюдал
                                concept = int(spec.get("content", 0))
                                if holder in knowledge:
                                    knowledge[holder].append(
                                        {"content": concept, "about": about,
                                         "event_index": ei})
                # эмоция: знание о нарушении -> bad (с ожиданием или без)
                for eid, stack in knowledge.items():
                    violations = [k for k in stack
                                  if k.get("content") in violation_ids]
                    betrayed = [k["about"] for k in violations]
                    if not betrayed:
                        continue
                    has_exp = any((eid, a) in expectations for a in betrayed)
                    val = bad_with if has_exp else bad_without
                    if eid in emotions and bad_var in emo_vars:
                        old = emotions[eid][bad_var]
                        emotions[eid][bad_var] = min(kb_max, val)
                        source = max(violations,
                                     key=lambda k: int(k.get("event_index", -1)))
                        ei = int(source.get("event_index", -1))
                        if old != emotions[eid][bad_var]:
                            state_changes.append({
                                "kind": "variable", "origin": "knowledge",
                                "entity": eid, "variable": bad_var,
                                "event_index": ei, "before": old,
                                "after": emotions[eid][bad_var],
                                "box_id": watch_id,
                                "concept_ids": [int(k["content"])
                                                for k in violations
                                                if int(k.get("event_index", -1)) == ei],
                                "about": int(source.get("about", 0)),
                            })
                        # РОЖДЕНИЕ СУЩНОСТИ ЭМОЦИИ ИЗ ЦИФРЫ (данно-управляемо).
                        # Порог — в шкале emotion-ящика (scales[<bad_var>]); по числу
                        # bad ищем слово-ступень (последний порог <= значение) и
                        # превращаем его в сущность. Её исходящие REL_AGGRESSION-рёбра
                        # — возможные проявления (сожрать, наорать...): движок их не
                        # знает словами, только кодами рёбер из графа.
                        self._birth_emotion_entity(eid, val, bad_var, kb_max)

        else:
            emotions = {}
            journal = []
            knowledge = {}
            expectations = {}

        self.dynamic_synapses = []
        box_states = []
        for (box_id, scope), value in states.items():
            box = self.boxes[box_id]
            fields = box.get("scope_fields", [])
            state = {"box_id": box_id, "value": value,
                     "scope": dict(zip(fields, scope))}
            box_states.append(state)
            bindings = box.get("scope_bindings", {})
            endpoint = {field: scope[pos] for pos, field in enumerate(fields)}
            dynamic = {"box_id": box_id,
                       "source": endpoint.get(box.get("source_field", ""), 0),
                       "target": endpoint.get(box.get("target_field", ""), 0),
                       "rel": box.get("result_relation"), "weight": value}
            if box.get("about_field"):
                dynamic["about"] = endpoint.get(box["about_field"], 0)
            self.dynamic_synapses.append(dynamic)

        # рождённые эмоции-сущности (агрессия и её проявления) — данные-driven
        born = getattr(self, "_born_emotion", [])
        if born:
            self.dynamic_synapses.extend(born)

        result.update({"box_states": box_states,
                       "dynamic_synapses": list(self.dynamic_synapses),
                       "matched_synapses": matched,
                       "active_box_ids": sorted(active_boxes),
                       "trace": trace,
                       "emotions": list(emotions.values()),
                       "journal": journal,
                       "knowledge": knowledge,
                       "expectations": expectations,
                       "state_changes": state_changes})
        return result

    def _birth_emotion_entity(self, eid: int, val: int,
                              bad_var: str, kb_max: int) -> None:
        """Из числа эмоции рождает сущность и её проявления (данно-управляемо).

        Шкала «число -> слово» берётся из emotion-ящика (emotion_scale); по числу
        val ищем последнюю ступень, чей порог <= val (bad=230 -> «агрессия»).
        Слово-ступень — это ЛЕММА сущности-эмоции (напр. агрессия=9420). Её
        исходящие REL_AGGRESSION-рёбра — возможные проявления (сожрать, наорать,
        оскорбить, ударить, насилие, убить). Движок не знает слов — только коды.
        """
        scales = self.emotion_scale().get(bad_var, [])
        if not scales:
            return
        word = scales[0]["word"]
        for step in scales:
            if val >= int(step.get("to", 0)):
                word = step["word"]
        ent = self.entities.get(word)
        if not isinstance(ent, dict) or not ent.get("id"):
            return
        entity_id = int(ent["id"])
        # какие рёбра сущности-эмоции считать проявлениями — имя отношения
        # из карточки emotion-ящика (в данных); нет поля — проявлений нет.
        agg_name = (self.emotion_box or {}).get("manifestation_rel")
        agg_code = REL.get(agg_name, 0)
        for tgt, rel_code, _layer, _w in self.graph.synapses_of(entity_id):
            if rel_code != agg_code:
                continue
            self._born_emotion.append({
                "box_id": (self.emotion_box or {}).get("id"),
                "source": eid,
                "target": tgt,
                "rel": agg_name,
                "weight": val,
                "emotion": word,
                "emotion_id": entity_id,
                "variable": bad_var,
            })
