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
        self.publicity_phrases = box_data.pop("publicity_phrases", [])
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
        for pattern in self.publicity_phrases:
            verbs = [tuple(tokenize(term)) for term in _as_list(pattern.get("verbs"))]
            audience = tuple(tokenize(" ".join(_as_list(pattern.get("audience")))))
            matched = any(
                any(self._find_sequences(tokens, verb))
                and self._has_audience_after(tokens, verb, audience)
                for verb in verbs if verb
            )
            if matched:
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
        if not audience:
            return False
        for start in BoxWorld._find_sequences(tokens, verb):
            begin = start + len(verb)
            if any(BoxWorld._find_sequences(tokens[begin:], audience)):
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
            roles[role] = ({str(verb): int(step) for verb, step in table.items()}
                           if isinstance(table, dict) else {})
        return roles

    def type_of(self, entity: str) -> Optional[str]:
        key = self._terms(entity)
        found = self._type_index.get(key, [])
        return found[0] if found else None

    def publicity_matches(self, text: str, box: Optional[str] = None) -> List[dict]:
        """Return configured public patterns present in one event's evidence."""
        tokens = tokenize(text)
        matches = []
        for pattern in self.publicity_phrases:
            boxes = _as_list(pattern.get("boxes"))
            if box is not None and box not in boxes:
                continue
            verbs = [tuple(tokenize(term)) for term in _as_list(pattern.get("verbs"))]
            audience = tuple(tokenize(" ".join(_as_list(pattern.get("audience")))))
            if any(self._has_audience_after(tokens, verb, audience)
                   for verb in verbs if verb):
                matches.append(pattern)
        return matches


def role_step(box_roles: Dict[str, Dict[str, int]], action: str
              ) -> Tuple[Optional[str], int]:
    """Resolve the configured role with terminal, lower, raise precedence."""
    for role in _ROLE_PRIORITY:
        table = box_roles.get(role) or {}
        if action in table:
            return role, int(table[action])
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

    def reset(self) -> None:
        self.state.clear()
        self.trace = []
        self.threshold_trace = []
        self.rejections = []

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
        subject_type = state_key[1]
        if not self._allowed(subject_type, _as_list(applies.get("subject")),
                             self.world):
            return False
        if body.get("scope") == "pair":
            object_type = state_key[2]
            return self._allowed(object_type, _as_list(applies.get("object")),
                                 self.world)
        event_object = str(event.get("obj") or "").strip().lower()
        return self._allowed(event_object, _as_list(applies.get("object")),
                             self.world, optional=bool(body.get("object_optional")))

    def _state_keys(self, box: str, role: str, event: Dict,
                    context_pair: Optional[Tuple[str, str]]) -> List[Tuple[str, ...]]:
        body = self.world.boxes[box]
        subject = str(event.get("subject") or "").strip().lower()
        obj = str(event.get("obj") or "").strip().lower()
        if body.get("scope") == "entity":
            return [(box, subject)] if subject else []
        if body.get("scope") != "pair":
            return []
        if role != "betray":
            if context_pair:
                return [(box, context_pair[0], context_pair[1])]
            return [(box, subject, obj)] if subject and obj else []
        # A betrayal by a current pair member lowers trust toward that member.
        keys = [key for key in self.state
                if len(key) == 3 and key[0] == box and key[2] == subject]
        if context_pair and context_pair[1] == subject:
            contextual = (box, context_pair[0], context_pair[1])
            if contextual in self.state and contextual not in keys:
                keys.append(contextual)
        return sorted(keys)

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
        for event in events:
            evidence = str(event.get("evidence") or event.get("text") or "")
            excited = self.find_boxes_in_text(evidence)
            if not excited:
                continue
            action = str(event.get("action") or "").strip().lower()
            is_negated = bool(event.get("negated", False))
            for box in excited:
                roles = self.world.box_roles(box)
                role, step = role_step(roles, action)
                patterns = self.world.publicity_matches(evidence, box)
                if patterns:
                    pattern = patterns[0]
                    pattern_role = str(pattern.get("role") or "betray")
                    if _ROLE_PRIORITY.index(pattern_role) < _ROLE_PRIORITY.index(role or "raise"):
                        role = pattern_role
                        step = int(pattern.get("step", -BOX_MAX))
                    elif role is None:
                        role = pattern_role
                        step = int(pattern.get("step", -BOX_MAX))
                if role is None:
                    continue
                keys = self._state_keys(box, role, event, context_pair)
                for key in keys:
                    if not self._applicable(box, key, event):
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
