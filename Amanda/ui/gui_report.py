# -*- coding: utf-8 -*-
"""Readable state report for a simulation answer."""
from lang.ru import gui_text


class ReportMixin:
    def _ctx(self):
        if self._ctx_obj is None:
            from engine.meta import BaseContext
            self._graph = self._build_graph_cached()
            self._ctx_obj = BaseContext(self._graph)
        return self._ctx_obj

    def _build_graph_cached(self):
        import simulate
        return simulate._build_graph()

    def _box_label(self, box_id):
        for lemma, meta in self._ctx().base.get("entities", {}).items():
            if isinstance(meta, dict) and int(meta.get("id", 0)) == box_id:
                return lemma
        return str(box_id)

    def _emotion_vars(self):
        for meta in self._ctx().base.get("entities", {}).values():
            if isinstance(meta, dict) and meta.get("kind") == "emotion":
                return meta.get("variables", ["good", "bad"])
        return ["good", "bad"]

    def _format_report(self, result):
        thought = result.get("thought", {}) or {}
        lines = []
        if result.get("answer"):
            lines.append(gui_text.SIM_ANSWER_HEAD)
            if result.get("question"):
                lines.append(gui_text.SIM_QUESTION.format(
                    question=result["question"]))
            lines.append(gui_text.SIM_STATUS.format(
                status=result.get("answer_status")))
            lines.append(gui_text.SIM_ANSWER.format(answer=result["answer"]))
            lines.append("")
        if result.get("history"):
            lines.append(gui_text.SIM_HISTORY_HEAD)
            lines.append(gui_text.SIM_HISTORY.format(
                history=result["history"]))
            lines.append("")
        verify = result.get("question_verification") or {}
        if verify:
            lines.append(gui_text.SIM_VERIFY_HEAD)
            total = len(verify.get("question_terms", []))
            matched = len(verify.get("matched_terms", []))
            lines.append(gui_text.SIM_VERIFY_OK.format(
                matched=matched, total=total))
            missing = verify.get("missing_terms", [])
            if missing:
                lines.append(gui_text.SIM_VERIFY_MISSING.format(
                    terms=", ".join(missing)))
            lines.append("")
        lines.append(gui_text.SIM_BOXES_HEAD)
        lines.append("  " + str(thought.get("active_box_ids", [])))
        lines.append(gui_text.SIM_BOX_STATES_HEAD)
        states = thought.get("box_states", [])
        if states:
            for state in states:
                scope = " / ".join(
                    "{}={}".format(key, value) for key, value
                    in state.get("scope", {}).items())
                lines.append(gui_text.SIM_BOX_LINE.format(
                    label=self._box_label(int(state.get("box_id", 0))),
                    box_id=state.get("box_id"), value=state.get("value"),
                    scope=(gui_text.SIM_BOX_SCOPE.format(scope=scope)
                           if scope else "")))
        else:
            lines.append(gui_text.SIM_NONE)
        lines.append(gui_text.SIM_EMOTIONS_HEAD)
        emotions = thought.get("emotions", [])
        if emotions:
            variables = self._emotion_vars()
            for emotion in emotions:
                values = " ".join(
                    "{}={}".format(name, emotion.get(name, 0))
                    for name in variables)
                if not emotion.get("good") and not emotion.get("bad"):
                    # Участник не сдвинул эмоции и не участвовал в событиях:
                    # не показываем его в рентгене.
                    continue
                lines.append(gui_text.SIM_EMOTION_LINE.format(
                    label=self._ctx().label(int(emotion.get("entity", 0))),
                    values=values))
        else:
            lines.append(gui_text.SIM_NONE)
        lines.append(gui_text.SIM_KNOWLEDGE_HEAD)
        knowledge = thought.get("knowledge", {})
        if knowledge:
            for entity_id, stack in knowledge.items():
                for item in stack:
                    lines.append(gui_text.SIM_KNOWLEDGE_LINE.format(
                        label=self._ctx().label(int(entity_id)),
                        content=self._box_label(int(item.get("content", 0))),
                        about=self._ctx().label(int(item.get("about", 0))),
                        event=item.get("event_index")))
        else:
            lines.append(gui_text.SIM_NONE)
        lines.append(gui_text.SIM_EXPECTATIONS_HEAD)
        expectations = thought.get("expectations", {})
        if expectations:
            for key, value in expectations.items():
                if not value:
                    continue
                owner, about = ((key[0], key[1]) if isinstance(key, tuple)
                                and len(key) >= 2 else (key, ""))
                lines.append(gui_text.SIM_EXPECTATION_LINE.format(
                    owner=self._ctx().label(int(owner))
                    if str(owner).isdigit() else owner,
                    about=self._ctx().label(int(about))
                    if str(about).isdigit() else about,
                    value=value))
        else:
            lines.append(gui_text.SIM_NONE)
        lines.append(gui_text.SIM_DYNAMIC_HEAD)
        dynamic = thought.get("dynamic_synapses", [])
        if dynamic:
            for item in dynamic:
                if isinstance(item, dict):
                    lines.append(gui_text.SIM_DYNAMIC_LINE.format(
                        source=self._ctx().label(int(item.get("source", 0))),
                        rel=item.get("rel", "?"),
                        target=self._ctx().label(int(item.get("target", 0))),
                        weight=item.get("weight", "?"),
                        about=" " + str(item.get("about", ""))
                        if item.get("about") else ""))
                else:
                    lines.append("  * " + str(item))
        else:
            lines.append(gui_text.SIM_NONE)
        lines.append(gui_text.SIM_MATCHED_COUNT.format(
            count=len(thought.get("matched_synapses", []))))
        return "\n".join(lines)
