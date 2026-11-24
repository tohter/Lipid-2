"""Standalone, data-driven engine for active semantic boxes.

The engine does not contain box names or Russian action vocabulary. Words,
roles, types, scopes, initial values, publicity patterns and labels live in
``Boxes/data``. A box is activated by its configured carrier in the event
evidence; configured public patterns can also activate a box.

Three data layers describe the model:
  * words.json maps carrier words to Key_Box and synonyms;
  * boxes.json defines scopes, applicability, effects and threshold labels;
  * types.json maps known entities to participant types.

The integer state is bounded to 0..255. Raise and lower use configured steps;
the configured terminal role resets a value to its minimum. If roles overlap,
terminal effects take precedence over lower and raise effects.
"""
from __future__ import annotations

import json
import os
import re
import sys
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

_ROOT = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_ROOT)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

BOX_MAX = 255
BOX_MIN = 0
_DATA_DIR = os.path.join(_ROOT, "data")
_WORDS_FILE = os.path.join(_DATA_DIR, "words.json")
_BOXES_FILE = os.path.join(_DATA_DIR, "boxes.json")
_TYPES_FILE = os.path.join(_DATA_DIR, "types.json")
_ROLE_PRIORITY = ("betray", "lower", "raise")


def tokenize(text: str) -> List[str]:
    """Return normalized word lemmas; use the project's morphology service."""
    try:
        from core.morph import Morph
    except Exception:
        Morph = None
    out = []
    for word in re.findall(r"[а-яёa-z0-9]+", (text or "").lower()):
        try:
            lemma = Morph.lemma(word) if Morph is not None else word
        except Exception:
            lemma = word
        if lemma:
            out.append(lemma)
    return out


def _surface_tokens(text: str) -> List[str]:
    return re.findall(r"[а-яёa-z0-9]+", (text or "").lower())


def _action_step(value) -> int:
    if isinstance(value, dict):
        value = value.get("step", 0)
    return int(value)


def _as_list(value) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return [str(item) for item in value]


def _story_sentences(text: str) -> List[str]:
    """Split text at sentence boundaries while preserving event order."""
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", text or "")
            if part.strip()]


class BoxWorld:
    """Load configured boxes, carrier words, types and public patterns."""

    def __init__(self, words_path: Optional[str] = None,
                 boxes_path: Optional[str] = None,
                 types_path: Optional[str] = None):
        self.words_path = words_path or _WORDS_FILE
        self.boxes_path = boxes_path or _BOXES_FILE
        self.types_path = types_path or _TYPES_FILE
        self.words = self._load(self.words_path)
        box_data = self._load(self.boxes_path)
        self.publicity_patterns = box_data.pop("publicity_patterns", [])
        self.audience_types = box_data.pop("audience_types", {})
        self.boxes = box_data
        self.types = self._load(self.types_path)
        self._word_index = self._build_word_index()
        self._legacy_word_index = self._build_legacy_word_index()
        self._type_index = self._build_type_index()

    @staticmethod
    def _load(path: str) -> Dict:
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {key: value for key, value in data.items()
                if not str(key).startswith("_")}

    @staticmethod
    def _terms(value: str) -> Tuple[str, ...]:
        return tuple(tokenize(value))

    def _build_word_index(self) -> Dict[Tuple[str, ...], List[str]]:
        """Index carrier terms and synonyms by their configured Key_Box."""
        index: Dict[Tuple[str, ...], List[str]] = {}
        for word, entry in self.words.items():
            if not isinstance(entry, dict):
                continue
            boxes = _as_list(entry.get("Key_Box"))
            for term in [str(word)] + _as_list(entry.get("synonyms")):
                key = self._terms(term)
                if not key:
                    continue
                index.setdefault(key, [])
                for box in boxes:
                    if box not in index[key]:
                        index[key].append(box)
        return index

    def _build_legacy_word_index(self) -> Dict[Tuple[str, ...], List[str]]:
        """Keep the former lookup API readable without activating legacy keys."""
        index: Dict[Tuple[str, ...], List[str]] = {}
        for word, entry in self.words.items():
            if not isinstance(entry, dict):
                continue
            for box in _as_list(entry.get("legacy_Key_Box")):
                for term in [str(word)] + _as_list(entry.get("synonyms")):
                    key = self._terms(term)
                    if key:
                        index.setdefault(key, []).append(box)
        return index

    def _build_type_index(self) -> Dict[Tuple[str, ...], List[str]]:
        """Index entity terms from the separate type data file."""
        index: Dict[Tuple[str, ...], List[str]] = {}
        for type_name, terms in self.types.items():
            for term in _as_list(terms):
                key = self._terms(term)
                if key:
                    index.setdefault(key, []).append(type_name)
        return index

    @staticmethod
    def _find_sequences(tokens: Sequence[str], pattern: Sequence[str]):
        size = len(pattern)
        if not size:
            return
        for start in range(len(tokens) - size + 1):
            if tuple(tokens[start:start + size]) == tuple(pattern):
                yield start

    def boxes_for_text(self, text: str) -> List[str]:
        """Find boxes activated by Key_Box carriers or configured patterns."""
        tokens = tokenize(text)
        excited: List[str] = []
        for term, boxes in self._word_index.items():
            if next(self._find_sequences(tokens, term), None) is not None:
                for box in boxes:
                    if box in self.boxes and box not in excited:
                        excited.append(box)
        for pattern in self.publicity_matches(text):
            for box in _as_list(pattern.get("boxes")):
                if box in self.boxes and box not in excited:
                    excited.append(box)
        return excited

    def boxes_for_word(self, word: str) -> List[str]:
        """Compatibility lookup for one configured carrier term."""
        key = self._terms(word)
        return list(dict.fromkeys(self._word_index.get(key, [])
                                  + self._legacy_word_index.get(key, [])))

    @staticmethod
    def _has_audience_after(tokens: Sequence[str], verb: Sequence[str],
                            audience: Sequence[str]) -> bool:
        # Русский порядок слов свободен: обстоятельство аудитории может стоять
        # и ПОСЛЕ глагола («рассказал на всю улицу»), и ДО него
        # («на всю улицу рассказывает»). Ищем аудиторию в пределах предложения
        # относительно позиции глагола в любую сторону.
        if not audience:
            return False
        for start in BoxWorld._find_sequences(tokens, verb):
            begin = start + len(verb)
            if next(BoxWorld._find_sequences(tokens[begin:], audience),
                    None) is not None:
                return True
            if next(BoxWorld._find_sequences(tokens[:start], audience),
                    None) is not None:
                return True
        return False

    def box_roles(self, box: str) -> Dict[str, Dict[str, int]]:
        """Configured action roles and integer steps for one box."""
        body = self.boxes.get(box)
        if not isinstance(body, dict):
            return {}
        roles = {}
        for role in _ROLE_PRIORITY:
            table = body.get(role)
            roles[role] = ({str(verb): _action_step(value)
                            for verb, value in table.items()}
                           if isinstance(table, dict) else {})
        return roles

    def action_config(self, box: str, action: str) -> Optional[dict]:
        """Return one data-defined action's role, step, target and activation."""
        body = self.boxes.get(box)
        if not isinstance(body, dict):
            return None
        for role in _ROLE_PRIORITY:
            table = body.get(role) or {}
            if action not in table:
                continue
            raw = table[action]
            config = dict(raw) if isinstance(raw, dict) else {"step": raw}
            config["role"] = role
            config["step"] = int(config.get("step", 0))
            config.setdefault("target", "subject")
            config.setdefault("activate_without_carrier", False)
            return config
        return None

    def type_of(self, entity: str) -> Optional[str]:
        key = self._terms(entity)
        found = self._type_index.get(key, [])
        return found[0] if found else None

    def publicity_matches(self, text: str, box: Optional[str] = None) -> List[dict]:
        """Match a configured action and any member of its audience type."""
        tokens = tokenize(text)
        surfaces = _surface_tokens(text)
        matches = []
        for pattern in self.publicity_patterns:
            boxes = _as_list(pattern.get("boxes"))
            if box is not None and box not in boxes:
                continue
            verb_terms = [tuple(tokenize(term))
                          for term in _as_list(pattern.get("verbs"))
                          if tokenize(term)]
            has_verb = any(any(self._find_sequences(tokens, term))
                           for term in verb_terms)
            audience_name = str(pattern.get("audience_type") or "")
            audience_terms = _as_list(self.audience_types.get(audience_name))
            has_audience = False
            for term in audience_terms:
                lemma_term = tuple(tokenize(term))
                surface_term = tuple(_surface_tokens(term))
                if (any(self._has_audience_after(tokens, verb, lemma_term)
                        for verb in verb_terms if lemma_term)
                        or any(self._has_audience_after(surfaces, verb, surface_term)
                               for verb in [tuple(_surface_tokens(v)) for v in
                                            _as_list(pattern.get("verbs"))]
                               if surface_term)):
                    has_audience = True
                    break
            if has_verb and has_audience:
                matches.append(pattern)
        return matches


def role_step(box_roles: Dict[str, Dict[str, int]], action: str
              ) -> Tuple[Optional[str], int]:
    """Resolve the configured role with terminal, lower, raise precedence."""
    for role in _ROLE_PRIORITY:
        table = box_roles.get(role) or {}
        if action in table:
            return role, _action_step(table[action])
    return None, 0


def apply_step(value: int, role: Optional[str], step: int) -> int:
    """Apply one configured step and clamp its integer result to 0..255."""
    current = max(BOX_MIN, min(BOX_MAX, int(value)))
    if role == "betray":
        return BOX_MIN
    if role in ("raise", "lower"):
        return max(BOX_MIN, min(BOX_MAX, current + int(step)))
    return current


class Engine:
    """Standalone data-driven box engine."""

    def __init__(self, world: Optional[BoxWorld] = None):
        self.world = world or BoxWorld()
        # Entity keys are (box, entity); pair keys are (box, subject, object).
        self.state: Dict[Tuple[str, ...], int] = {}
        # Action/negation trace and threshold transitions are separate lines.
        self.trace: List[Dict] = []
        self.threshold_trace: List[Dict] = []
        self.rejections: List[Dict] = []
        self._pattern_target = None

    def reset(self) -> None:
        self.state.clear()
        self.trace = []
        self.threshold_trace = []
        self.rejections = []
        self._pattern_target = None

    # ── EXCITED BOX DISCOVERY ──────────────────────────────────
    def find_boxes_in_text(self, text: str) -> List[str]:
        """Return configured boxes referenced by carrier words or patterns."""
        return self.world.boxes_for_text(text)

    def _initial(self, box: str) -> int:
        raw = self.world.boxes[box].get("initial", BOX_MIN)
        return max(BOX_MIN, min(BOX_MAX, int(raw)))

    def threshold_label(self, box: str, value: int) -> str:
        """Read the current label from the box's configured thresholds."""
        body = self.world.boxes[box]
        candidates = sorted(body.get("thresholds") or [],
                            key=lambda item: int(item.get("below", BOX_MAX + 1)))
        for threshold in candidates:
            if int(value) < int(threshold.get("below", BOX_MIN)):
                return str(threshold.get("label", ""))
        return str(body.get("default_label", ""))

    @staticmethod
    def _allowed(value: str, allowed: Iterable[str], world: BoxWorld,
                 optional: bool = False) -> bool:
        if not value:
            return optional
        entity_type = world.type_of(value)
        return entity_type is not None and entity_type in set(allowed)

    def _applicable(self, box: str, state_key: Tuple[str, ...],
                    event: Dict) -> bool:
        body = self.world.boxes[box]
        applies = body.get("applies_to") or {}
        if body.get("scope") == "pair":
            if self._pattern_target == "existing_pair":
                subject_type = self.world.type_of(state_key[1])
                object_type = self.world.type_of(state_key[2])
            else:
                subject_type = self.world.type_of(str(event.get("subject") or ""))
                object_type = self.world.type_of(str(event.get("obj") or ""))
            return (subject_type in set(_as_list(applies.get("subject")))
                    and object_type in set(_as_list(applies.get("object"))))
        config = self.world.action_config(box, str(event.get("action") or "")) or {}
        target = config.get("target", "subject")
        entity = str(event.get(target) or "").strip().lower()
        return self._allowed(entity, _as_list(applies.get(target)), self.world,
                             optional=bool(body.get("object_optional")) and target == "object")

    def _state_keys(self, box: str, role: str, event: Dict,
                    context_pair: Optional[Tuple[str, str]]) -> List[Tuple[str, ...]]:
        body = self.world.boxes[box]
        subject = str(event.get("subject") or "").strip().lower()
        obj = str(event.get("obj") or "").strip().lower()
        if body.get("scope") == "entity":
            config = self.world.action_config(box, str(event.get("action") or "")) or {}
            target = config.get("target", "subject")
            entity = subject if target == "subject" else obj
            return [(box, entity)] if entity else []
        if body.get("scope") != "pair":
            return []
        pattern_target = getattr(self, "_pattern_target", None)
        if role == "betray" and pattern_target == "existing_pair":
            return sorted(key for key in self.state
                          if len(key) == 3 and key[0] == box and key[2] == subject)
        config = self.world.action_config(box, str(event.get("action") or "")) or {}
        if role != "betray" or pattern_target != "existing_pair":
            if context_pair:
                return [(box, context_pair[0], context_pair[1])]
            if not subject or not obj:
                return []
            return [(box, subject, obj)]
        return []

    def _record_threshold(self, box: str, key: Tuple[str, ...],
                          before: int, after: int, event: Dict) -> None:
        old = self.threshold_label(box, before)
        new = self.threshold_label(box, after)
        if old != new:
            self.threshold_trace.append({
                "box": box, "key": key, "before": before, "after": after,
                "before_label": old, "label": new,
                "action": event.get("action", ""),
                "evidence": event.get("evidence", ""),
            })

    # ── CHRONOLOGICAL EVENT DYNAMICS ───────────────────────────
    def feed_events(self, events: List[Dict],
                    context_pair: Optional[Tuple[str, str]] = None
                    ) -> Dict[Tuple[str, ...], int]:
        """Apply extractor-shaped events in order, respecting scope and types.

        Accepted fields are subject, action, obj, negated and evidence. A
        negated event is retained in the trace but cannot mutate box state.
        """
        self.reset()
        unknown_logged = set()
        for event in events:
            evidence = str(event.get("evidence") or event.get("text") or "")
            excited = self.find_boxes_in_text(evidence)
            action = str(event.get("action") or "").strip().lower()
            excited = list(excited)
            for box in self.world.boxes:
                config = self.world.action_config(box, action)
                if config and config.get("activate_without_carrier") and box not in excited:
                    excited.append(box)
            is_negated = bool(event.get("negated", False))
            for box in excited:
                roles = self.world.box_roles(box)
                role, step = role_step(roles, action)
                patterns = self.world.publicity_matches(evidence, box)
                self._pattern_target = None
                if patterns:
                    pattern = patterns[0]
                    pattern_role = str(pattern.get("role") or "betray")
                    if _ROLE_PRIORITY.index(pattern_role) < _ROLE_PRIORITY.index(role or "raise"):
                        role = pattern_role
                        step = int(pattern.get("step", -BOX_MAX))
                        self._pattern_target = pattern.get("target")
                    elif role is None:
                        role = pattern_role
                        step = int(pattern.get("step", -BOX_MAX))
                        self._pattern_target = pattern.get("target")
                if role is None:
                    continue
                config = self.world.action_config(box, action) or {}
                keys = self._state_keys(box, role, event, context_pair)
                if not keys and self.world.boxes[box].get("scope") == "entity":
                    target_role = config.get("target", "subject")
                    entity = str(event.get(target_role) or "").strip().lower()
                    if entity and self.world.type_of(entity) is None:
                        marker = (box, entity)
                        if marker not in unknown_logged:
                            unknown_logged.add(marker)
                            self.trace.append({
                                "box": box, "key": (box, entity),
                                "role": "unknown_type", "action": action,
                                "entity": entity, "before": None, "after": None,
                                "teacher_question": {"recipient": "Teacher",
                                                     "request": "entity_type",
                                                     "entity": entity},
                                "evidence": evidence,
                            })
                        continue
                for key in keys:
                    if not self._applicable(box, key, event):
                        if self.world.boxes[box].get("scope") == "entity":
                            target_role = config.get("target", "subject")
                            entity = str(event.get(target_role) or "").strip().lower()
                            if entity and self.world.type_of(entity) is None:
                                marker = (box, entity)
                                if marker not in unknown_logged:
                                    unknown_logged.add(marker)
                                    self.trace.append({
                                        "box": box, "key": key,
                                        "role": "unknown_type", "action": action,
                                        "entity": entity, "before": None, "after": None,
                                        "teacher_question": {"recipient": "Teacher",
                                                             "request": "entity_type",
                                                             "entity": entity},
                                        "evidence": evidence,
                                    })
                                continue
                        self.rejections.append({"box": box, "key": key,
                                                "reason": "type_mismatch",
                                                "event": event})
                        continue
                    before = self.state.get(key, self._initial(box))
                    if is_negated:
                        self.trace.append({
                            "box": box, "key": key, "role": "negation",
                            "action": action, "evidence": evidence,
                            "before": before, "after": before,
                        })
                        continue
                    after = apply_step(before, role, step)
                    self.state[key] = after
                    self.trace.append({
                        "box": box, "key": key, "role": role,
                        "action": action, "step": step,
                        "before": before, "after": after,
                        "evidence": evidence,
                    })
                    self._record_threshold(box, key, before, after, event)
        self._pattern_target = None
        return dict(self.state)

    def feed_text(self, text: str, holder: Optional[str] = None,
                  target: Optional[str] = None) -> Dict:
        """Compatibility text path; production contracts use the event adapter.

        This path keeps the original single-pair convenience API. It reads
        verbs and patterns from data and replays their token order; typed event
        behavior is provided by ``feed_events``.
        """
        self.reset()
        pair = ((holder or "actor").strip().lower(),
                (target or "other").strip().lower())
        tokens = tokenize(text)
        excited = self.find_boxes_in_text(text)
        states = {}
        for box in excited:
            roles = self.world.box_roles(box)
            key = (box, pair[0], pair[1])
            current = self._initial(box)
            patterns = self.world.publicity_matches(text, box)
            pattern_verbs = {tuple(tokenize(term))
                             for pattern in patterns
                             for term in _as_list(pattern.get("verbs"))}
            for index, action in enumerate(tokens):
                role, step = role_step(roles, action)
                if any(verb and tuple(tokens[index:index + len(verb)]) == verb
                       for verb in pattern_verbs):
                    pattern = patterns[0]
                    pattern_role = str(pattern.get("role") or "betray")
                    role = pattern_role
                    step = int(pattern.get("step", -BOX_MAX))
                if role is None:
                    continue
                before = current
                current = apply_step(current, role, step)
                self.trace.append({
                    "box": box, "key": key, "word": action,
                    "action": action, "role": role, "step": step,
                    "before": before, "after": current,
                })
                self._record_threshold(box, key, before, current,
                                       {"action": action, "evidence": text})
            self.state[key] = current
            states[key] = current
            states[box] = current
        return states

    # ── ANSWER FROM CONFIGURED STATE ────────────────────────────
    def answer(self, question: str, holder: Optional[str] = None,
               target: Optional[str] = None,
               entity: Optional[str] = None) -> Optional[str]:
        """Return the trace and current configured threshold labels, or None."""
        excited = self.find_boxes_in_text(question)
        if not excited:
            return None
        holder = holder.strip().lower() if holder else None
        target = target.strip().lower() if target else None
        entity = entity.strip().lower() if entity else None
        selected = []
        for key, value in self.state.items():
            if key[0] not in excited:
                continue
            if len(key) == 3 and holder and key[1] != holder:
                continue
            if len(key) == 3 and target and key[2] != target:
                continue
            if len(key) == 2 and entity and key[1] != entity:
                continue
            selected.append((key, value))
        if not selected:
            return None
        lines = []
        selected_keys = {key for key, _ in selected}
        for key, value in selected:
            box = key[0]
            lines.append(f"{box}: {value}/255 — {self.threshold_label(box, value)}")
            for record in self.trace:
                if record.get("key") == key:
                    lines.append(f"  {record['role']}: {record['before']} -> "
                                 f"{record['after']} ({record.get('action', '')})")
            for record in self.threshold_trace:
                if record.get("key") == key:
                    lines.append(f"  threshold: {record['before_label']} -> "
                                 f"{record['label']} ({record['before']} -> "
                                 f"{record['after']})")
        return "\n".join(lines) if selected_keys else None


if __name__ == "__main__":
    from Boxes.demo_cat_canary import main
    main()
