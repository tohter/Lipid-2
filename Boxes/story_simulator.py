"""Tick-based social explanation built on active Boxes and brain.emotions."""
from __future__ import annotations

import json
import os
import sys
from typing import Dict, List, Optional, Sequence

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from Boxes.adapter import events_from_text
from Boxes.engine import BoxWorld, Engine, tokenize
from brain.emotions import BAD_LEVELS, EmotionSystem
from brain.simulator import SimulationResult
from brain.verb_entails import verbs_match

_EMOTION_RULES = os.path.join(os.path.dirname(__file__), "data",
                              "story_emotions.json")


class StoryEmotionSimulator:
    """Explain an observed action through a witnessed betrayal and emotion ticks.

    The event stream and Boxes trace supply the cause. EmotionSystem supplies
    the time evolution. The simulator does not infer a social cause when the
    story has no prior trust, public betrayal, matching content, or later act.
    """

    def __init__(self, engine: Optional[Engine] = None,
                 emotion_factory=EmotionSystem, max_ticks: Optional[int] = None,
                 rules_path: str = _EMOTION_RULES):
        self.engine = engine or Engine()
        self.emotion_factory = emotion_factory
        try:
            with open(rules_path, encoding="utf-8") as fh:
                self.rules = json.load(fh)
        except (OSError, json.JSONDecodeError):
            self.rules = {}
        configured_ticks = self.rules.get("max_ticks", 64)
        self.max_ticks = max(1, int(max_ticks if max_ticks is not None
                                    else configured_ticks))
        self.emotions: Optional[EmotionSystem] = None
        self.timeline: List[Dict[str, int]] = []
        self._last_events: List[Dict] = []
        self._last_target = ("", "")

    @staticmethod
    def _content_terms(world: BoxWorld, evidence: str,
                       content_type: str = "abstract") -> set:
        tokens = tokenize(evidence)
        terms = set()
        for term in world.types.get(content_type, []):
            lemmas = tokenize(str(term))
            if lemmas and any(
                    tuple(tokens[i:i + len(lemmas)]) == tuple(lemmas)
                    for i in range(len(tokens) - len(lemmas) + 1)):
                terms.add(" ".join(lemmas))
        return terms

    @staticmethod
    def _event_for_trace(events: Sequence[Dict], trace: Dict) -> Optional[Dict]:
        for event in events:
            if (str(event.get("action") or "").strip().lower()
                    == str(trace.get("action") or "").strip().lower()
                    and str(event.get("evidence") or event.get("text") or "")
                    == str(trace.get("evidence") or "")):
                return event
        return None

    def why_acted(self, events: Sequence[Dict], agent: str, action: str,
                  obj: str = "", question: str = "") -> SimulationResult:
        """Return a causal explanation only when the event trail supports it."""
        agent = (agent or "").strip().lower()
        action = (action or "").strip().lower()
        obj = (obj or "").strip().lower()
        result = SimulationResult(question or f"Почему {agent} {action}?")
        ordered = [event for event in events if isinstance(event, dict)]
        self._last_events = ordered
        self._last_target = (agent, action)
        self.timeline = []

        action_index = next((i for i, event in enumerate(ordered)
                             if str(event.get("subject") or "").strip().lower() == agent
                             and verbs_match(action, str(event.get("action") or ""))
                             and (not obj or str(event.get("obj") or "").strip().lower() == obj)),
                            None)
        if action_index is None:
            result.missing.append(f"в рассказе нет события «{agent} {action} {obj}»")
            return result

        before_action = ordered[:action_index]
        self.engine.feed_events(before_action)
        trust_box = next((name for name, body in self.engine.world.boxes.items()
                          if body.get("scope") == "pair"
                          and "animate" in body.get("applies_to", {}).get("object", [])),
                         None)
        if trust_box is None:
            result.missing.append("в активных ящиках нет парного состояния доверия")
            return result

        candidates = []
        for trace in self.engine.trace:
            if trace.get("box") != trust_box or trace.get("role") != "betray":
                continue
            key = trace.get("key") or ()
            if len(key) != 3 or key[1] != agent or int(trace.get("before", 0)) <= 0:
                continue
            betrayal_event = self._event_for_trace(before_action, trace)
            if betrayal_event is not None:
                candidates.append((trace, betrayal_event))
        if not candidates:
            result.missing.append("до действия нет публичного нарушения ранее созданного доверия")
            return result

        betrayal, disclosure = candidates[-1]
        pair = betrayal["key"]
        prior_raise = next((row for row in self.engine.trace
                            if row.get("box") == trust_box
                            and row.get("role") == "raise"
                            and row.get("key") == pair
                            and row.get("after", 0) > row.get("before", 0)), None)
        if prior_raise is None:
            result.missing.append("не найдено событие, создавшее доверие этой пары")
            return result
        trust_event = self._event_for_trace(before_action, prior_raise)
        if trust_event is None:
            result.missing.append("не найдено свидетельство акта доверия")
            return result

        expectation_rules = self.rules.get("expectation", {})
        request_actions = set(expectation_rules.get("request_actions", []))
        negative_markers = {lemma for term in expectation_rules.get("negation_markers", [])
                            for lemma in tokenize(str(term))}
        forbidden_actions = {lemma for term in expectation_rules.get("forbidden_actions", [])
                             for lemma in tokenize(str(term))}
        expectation_event = next((event for event in before_action
                                  if str(event.get("subject") or "").strip().lower() == agent
                                  and str(event.get("action") or "").strip().lower()
                                  in request_actions
                                  and negative_markers.intersection(tokenize(
                                      str(event.get("evidence") or event.get("text") or "")))
                                  and forbidden_actions.intersection(tokenize(
                                      str(event.get("evidence") or event.get("text") or "")))),
                                  None)
        if expectation_event is None:
            result.missing.append("не найдено предшествующее ожидание не разглашать доверенное")
            return result

        shared_content = self._content_terms(
            self.engine.world, str(trust_event.get("evidence") or trust_event.get("text") or ""),
            str(self.rules.get("content_type", "abstract")))
        disclosed_content = self._content_terms(
            self.engine.world, str(disclosure.get("evidence") or disclosure.get("text") or ""),
            str(self.rules.get("content_type", "abstract")))
        common_content = sorted(shared_content & disclosed_content)
        if not common_content:
            result.missing.append("содержание раскрытия не совпадает с содержанием акта доверия")
            return result

        amount = abs(int(betrayal.get("step", 0)))
        if amount <= 0:
            result.missing.append("у события предательства нет положительного заряда для эмоции")
            return result
        closeness_rules = self.rules.get("closeness", {})
        close_actions = set(closeness_rules.get("actions", []))
        has_close_relation = any(
            str(event.get("action") or "").strip().lower() in close_actions
            and {str(event.get("subject") or "").strip().lower(),
                 str(event.get("obj") or "").strip().lower()} == {pair[1], pair[2]}
            for event in before_action)
        closeness = float(closeness_rules.get("established", 1.0)
                          if has_close_relation
                          else closeness_rules.get("base", 1.0))
        emotions = self.emotion_factory()
        self.emotions = emotions
        emotions.hurt(amount, closeness=closeness)
        action_level = str(self.rules.get("action_level", BAD_LEVELS[-1][1]))
        level = next(((threshold, label) for threshold, label in BAD_LEVELS
                      if label == action_level), None)
        if level is None:
            result.missing.append(f"неизвестный эмоциональный порог «{action_level}»")
            return result
        aggression_threshold, aggression_label = level
        self.timeline = []
        for _ in range(self.max_ticks):
            snap = emotions.tick()
            self.timeline.append(dict(snap))
            if emotions.bad_at_least(aggression_threshold):
                break
        if not emotions.bad_at_least(aggression_threshold):
            result.missing.append(
                f"негативная шкала не достигла порога действия {aggression_threshold} "
                f"за {self.max_ticks} тиков")
            return result

        disclosed_name = str(disclosure.get("obj") or common_content[0]).strip().lower()
        if not disclosed_name or self.engine.world.type_of(disclosed_name) != "abstract":
            disclosed_name = common_content[0]
        action_evidence = str(ordered[action_index].get("evidence")
                              or ordered[action_index].get("text") or "")
        final = self.timeline[-1]
        result.answer = (
            f"После просьбы «{expectation_event.get('evidence', '')}» "
            f"последовало публичное раскрытие (разглашение) доверенной тайны "
            f"«{disclosed_name}»: "
            f"«{disclosure.get('evidence', '')}». Это стало предательством "
            f"доверия. Плохая эмоция нарастала по тикам "
            f"(заряд {amount} x близость {closeness:.1f}) до "
            f"уровня «{aggression_label}» (ярость, порог действия "
            f"{aggression_threshold}), после чего в рассказе произошло "
            f"действие «{action_evidence}»."
        )
        result.chain.extend([
            f"доверие: «{trust_event.get('evidence', '')}» "
            f"({prior_raise['before']} -> {prior_raise['after']})",
            f"ожидание: «{expectation_event.get('evidence', '')}»",
            f"предательство: «{disclosure.get('evidence', '')}» "
            f"(доверие {betrayal['before']} -> {betrayal['after']}, "
            f"заряд {amount})",
            f"эмоция: 0 -> {final['bad']} за {len(self.timeline)} тиков; "
            f"порог {aggression_threshold} достигнут",
            f"после этого в рассказе следует действие: "
            f"{ordered[action_index].get('evidence') or actual_action}",
        ])
        result.ok = True
        return result

    def xray_text(self, agent: str = "", action: str = "",
                  result: Optional[SimulationResult] = None) -> str:
        """Render the actual event, relationship, Box, and emotion trace."""
        agent = agent or self._last_target[0]
        action = action or self._last_target[1]
        lines = ["X-RAY: след причинного вывода",
                 f"Запрос цели: {agent} → {action}",
                 "",
                 "Линия отношений: события между одушевлёнными участниками",
                 "Линия доверия: триггер → ящик → изменение состояния"]
        trace_by_evidence = {}
        for record in self.engine.trace:
            trace_by_evidence.setdefault(record.get("evidence", ""), []).append(record)

        relation_actions = set(self.rules.get("closeness", {}).get("actions", []))
        for index, event in enumerate(self._last_events, 1):
            subject = str(event.get("subject") or "").strip().lower()
            obj = str(event.get("obj") or "").strip().lower()
            verb = str(event.get("action") or "").strip().lower()
            evidence = str(event.get("evidence") or event.get("text") or "")
            lines.append(f"\nE{index}: {subject} —[{verb}]→ {obj or '(объект не выделен)'}")
            if evidence:
                lines.append(f"  свидетельство: «{evidence}»")
            if event.get("negated"):
                lines.append("  извлекатель: событие помечено отрицательным")

            both_animate = (self.engine.world.type_of(subject) == "animate"
                            and self.engine.world.type_of(obj) == "animate")
            if both_animate:
                lines.append("  триггер relations: активен (оба участника animate)")
                lines.append(f"  ребро отношений R{index}: {subject} —[{verb}]→ {obj}")
                if verb in relation_actions:
                    lines.append(f"  ребро отношений: {subject} —[{verb}]→ {obj}; "
                                 "близкая связь установлена")

            carriers = self.engine.find_boxes_in_text(evidence)
            publicity = self.engine.world.publicity_matches(evidence, "Доверие")
            records = trace_by_evidence.get(evidence, [])
            if carriers or publicity:
                lines.append("  триггер доверия: активен; обработчик Boxes.Engine")
            for record in records:
                key = record.get("key", ())
                pair = " → ".join(str(part) for part in key[1:])
                lines.append(
                    f"  узел {record.get('box')}[{pair}]: "
                    f"{record.get('role')} {record.get('before')} → "
                    f"{record.get('after')} (вес {record.get('step', 0):+})")
            if (carriers or publicity) and not records:
                lines.append("  ящик активирован свидетельством, но переход "
                             "состояния для этого действия не настроен")
            if publicity:
                audience = publicity[0].get("audience_type", "публичная")
                lines.append(f"  признак аудитории: {audience}; ребро доверия "
                             "активировано раскрытием")

            if verb in set(self.rules.get("expectation", {}).get("request_actions", [])):
                lines.append("  обработчик ожиданий: ищет запрет на разглашение "
                             "в свидетельстве события")

        if self.engine.threshold_trace:
            lines.append("\nПереходы порогов ящика:")
            for row in self.engine.threshold_trace:
                lines.append(f"  {row['box']} {row['before_label']} → {row['label']} "
                             f"({row['before']} → {row['after']})")
        if self.timeline:
            lines.append("\nЛиния эмоций (обработчик EmotionSystem):")
            for snap in self.timeline:
                marker = " ← достигнут порог" if snap is self.timeline[-1] else ""
                lines.append(f"  ярость/плохая шкала t{snap['t']}: "
                             f"{snap['bad']}/255{marker}")
            lines.append("  причинное ребро: предательство → рост эмоции → действие")
        if result is not None and result.missing:
            lines.append("\nНепройденные звенья:")
            lines.extend(f"  ? {reason}" for reason in result.missing)
        elif result is not None and result.ok:
            lines.append("\nВывод: доказанные события предшествуют целевому действию; "
                         "порог эмоции достигнут.")
        return "\n".join(lines)


STORY = (
    "Кошка дружила с канарейкой. "
    "Кошка поделилась с канарейкой секретом и попросила не рассказывать. "
    "Канарейка рассказала секрет на всю улицу. "
    "Кошка сожрала канарейку."
)


def main() -> None:
    sim = StoryEmotionSimulator()
    result = sim.why_acted(events_from_text(STORY), "кошка", "сожрать",
                           "канарейка", "Почему кошка сожрала канарейку?")
    print(result.as_text())
    if sim.timeline:
        print("\nДинамика эмоции:")
        for snap in sim.timeline:
            bad_at_tick = EmotionSystem._name(snap["bad"], BAD_LEVELS)
            print(f"  t={snap['t']:>2}: плохое={snap['bad']:>3} ({bad_at_tick})")


if __name__ == "__main__":
    main()
