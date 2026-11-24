"""Data and behavior contracts for the standalone Boxes engine."""
import json
from pathlib import Path
import re
import tempfile
import unittest

from Boxes.adapter import events_from_text
from Boxes.engine import BoxWorld, Engine, tokenize


ROOT = Path(__file__).resolve().parents[1]
BOXES = ROOT / "Boxes"
CASES = json.loads((BOXES / "data" / "contract_cases.json").read_text(encoding="utf-8"))


def events(case_name):
    return events_from_text(CASES[case_name])


def boxes_by_shape(world=None):
    world = world or BoxWorld()
    pair_boxes = [(name, body) for name, body in world.boxes.items()
                  if body.get("scope") == "pair"]
    entity_boxes = [(name, body) for name, body in world.boxes.items()
                    if body.get("scope") == "entity"]
    trust = next(name for name, body in pair_boxes
                 if "animate" in body.get("applies_to", {}).get("object", []))
    fidelity = next(name for name, body in pair_boxes
                    if "abstract" in body.get("applies_to", {}).get("object", []))
    integrity = entity_boxes[0][0]
    return trust, fidelity, integrity


class BoxDataContracts(unittest.TestCase):
    def test_exactly_three_configured_production_boxes(self):
        self.assertEqual(len(BoxWorld().boxes), 3)

    def test_each_box_declares_scope_types_initial_and_thresholds(self):
        for body in BoxWorld().boxes.values():
            self.assertIn(body["scope"], {"entity", "pair"})
            self.assertIn("subject", body["applies_to"])
            self.assertIn("object", body["applies_to"])
            self.assertIsInstance(body["initial"], int)
            self.assertTrue(0 <= body["initial"] <= 255)
            self.assertTrue(body["thresholds"])

    def test_entity_box_starts_at_configured_maximum(self):
        _, _, integrity = boxes_by_shape()
        engine = Engine()
        self.assertEqual(engine.world.boxes[integrity]["initial"], 255)
        self.assertEqual(engine.threshold_label(integrity, 255),
                         engine.world.boxes[integrity]["default_label"])

    def test_role_overlap_requires_explicit_override(self):
        for name, body in BoxWorld().boxes.items():
            appearances = {}
            for role in ("raise", "lower", "betray"):
                for verb in body.get(role, {}):
                    appearances.setdefault(verb, set()).add(role)
            declared = set(body.get("overrides", []))
            duplicates = {verb for verb, roles in appearances.items() if len(roles) > 1}
            self.assertLessEqual(duplicates, declared, f"{name}: {duplicates!r}")

    def test_engine_source_has_no_data_vocabulary_literals(self):
        source = (BOXES / "engine.py").read_text(encoding="utf-8").lower()
        world = BoxWorld()
        terms = set()
        for body in world.boxes.values():
            for role in ("raise", "lower", "betray"):
                terms.update(body.get(role, {}).keys())
        for word, entry in world.words.items():
            terms.add(word)
            terms.update(entry.get("synonyms", []))
        for pattern in world.publicity_patterns:
            terms.update(pattern.get("verbs", []))
        for audience in world.audience_types.values():
            terms.update(audience)
        for term in terms:
            for lemma in tokenize(term):
                if re.search(r"[\u0430-\u044f\u0451]", lemma):
                    self.assertNotRegex(
                        source, rf"(?<![\u0430-\u044f\u0451]){re.escape(lemma)}(?![\u0430-\u044f\u0451])",
                        f"engine.py contains configured lexical item {lemma!r}")

    def test_new_box_can_be_added_through_data_only(self):
        new_case = CASES["new_box_test"]
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            words_path = temp / "words.json"
            boxes_path = temp / "boxes.json"
            types_path = temp / "types.json"
            words_path.write_text(json.dumps({new_case["word"]: {
                "Key_Box": [new_case["box"]]}}), encoding="utf-8")
            boxes_path.write_text(json.dumps({new_case["box"]: {
                "scope": "entity", "applies_to": {
                    "subject": [new_case["type"]], "object": [new_case["type"]]},
                "object_optional": True, "initial": new_case["initial"],
                "default_label": "ready", "thresholds": [],
                "raise": {new_case["verb"]: new_case["step"]},
                "lower": {}, "betray": {},
            }}), encoding="utf-8")
            types_path.write_text(json.dumps({new_case["type"]: [new_case["word"]]}),
                                  encoding="utf-8")
            world = BoxWorld(str(words_path), str(boxes_path), str(types_path))
            engine = Engine(world)
            state = engine.feed_events([{
                "subject": new_case["word"], "action": new_case["verb"], "obj": "",
                "evidence": new_case["word"], "negated": False,
            }])
            self.assertEqual(state[(new_case["box"], new_case["word"])],
                             new_case["initial"] + new_case["step"])


class ExtractorAdapterContracts(unittest.TestCase):
    def test_adapter_preserves_event_roles_evidence_and_negation(self):
        item = events("trust_negated")[1]
        expected = CASES["adapter_expected"]
        self.assertEqual(item["subject"], expected["subject"])
        self.assertEqual(item["action"], expected["action"])
        self.assertEqual(item["negated"], expected["negated"])
        self.assertIn("улица", tokenize(item["evidence"]))


class TrustPairContracts(unittest.TestCase):
    def test_public_disclosure_lowers_only_the_existing_pair(self):
        trust, _, _ = boxes_by_shape()
        engine = Engine()
        state = engine.feed_events(events("trust_positive"))
        pair = (trust, CASES["participants"]["holder"],
                CASES["participants"]["target"])
        self.assertEqual(state[pair], 0)
        self.assertEqual([(step["before"], step["after"]) for step in engine.trace],
                         [(0, 6), (6, 0)])
        self.assertEqual([step["label"] for step in engine.threshold_trace],
                         [engine.threshold_label(trust, 6),
                          engine.threshold_label(trust, 0)])

    def test_negated_public_disclosure_is_logged_without_mutation(self):
        trust, _, _ = boxes_by_shape()
        engine = Engine()
        state = engine.feed_events(events("trust_negated"))
        pair = (trust, CASES["participants"]["holder"],
                CASES["participants"]["target"])
        self.assertEqual(state[pair], 6)
        self.assertEqual(engine.trace[-1]["role"], "negation")
        self.assertEqual(engine.trace[-1]["before"], engine.trace[-1]["after"])

    def test_other_discloser_does_not_change_cat_canary_pair(self):
        trust, _, _ = boxes_by_shape()
        engine = Engine()
        state = engine.feed_events(events("trust_raven"))
        pair = (trust, CASES["participants"]["holder"],
                CASES["participants"]["target"])
        self.assertEqual(state[pair], 6)
        self.assertEqual(len(engine.trace), 1)

    def test_sharing_food_does_not_excitate_trust_without_carrier(self):
        trust, _, _ = boxes_by_shape()
        engine = Engine()
        state = engine.feed_events(events("trust_food"))
        self.assertNotIn(trust, engine.find_boxes_in_text(CASES["trust_food"]))
        self.assertEqual(state, {})

    def test_private_disclosure_does_not_trigger_public_betrayal(self):
        engine = Engine()
        state = engine.feed_events(events("trust_private"))
        trust, _, _ = boxes_by_shape()
        pair = (trust, CASES["participants"]["holder"],
                CASES["participants"]["target"])
        self.assertEqual(state[pair], 6)
        self.assertEqual([step["role"] for step in engine.trace], ["raise"])

    def test_answer_returns_current_threshold_and_trace(self):
        trust, _, _ = boxes_by_shape()
        engine = Engine()
        engine.feed_events(events("trust_positive"))
        answer = engine.answer(CASES["trust_question"],
                               holder=CASES["participants"]["holder"],
                               target=CASES["participants"]["target"])
        self.assertIn(engine.threshold_label(trust, 0), answer)
        self.assertIn("0/255", answer)
        self.assertIn("0 -> 6", answer)
        self.assertIsNone(engine.answer(CASES["unrelated_question"]))

    def test_verb_target_object_reverses_pair_direction(self):
        trust, _, _ = boxes_by_shape()
        engine = Engine()
        state = engine.feed_events(events("trust_slap_direction"))
        forward = (trust, "кошка", "канарейка")
        reverse = (trust, "канарейка", "кошка")
        self.assertEqual(state[forward], 6)
        self.assertEqual(state[reverse], 0)
        self.assertEqual(engine.trace[-1]["key"], reverse)

    def test_audience_members_trigger_public_betrayal(self):
        trust, _, _ = boxes_by_shape()
        for case_name in ("trust_public_whole_street", "trust_public_all",
                          "trust_public_neighbors", "trust_public_city"):
            with self.subTest(case=case_name):
                engine = Engine()
                state = engine.feed_events(events(case_name))
                self.assertEqual(state[(trust, "кошка", "канарейка")], 0)
                self.assertEqual(engine.trace[-1]["role"], "betray")


class PhysicalIntegrityContracts(unittest.TestCase):
    def test_repair_targets_event_object_entity(self):
        _, _, integrity = boxes_by_shape()
        engine = Engine()
        state = engine.feed_events(events("repair_direction"))
        self.assertEqual(state[(integrity, "блок")], 195)
        self.assertEqual([step["after"] for step in engine.trace], [160, 195])

    def test_unknown_artifact_is_logged_for_teacher_without_state_change(self):
        _, _, integrity = boxes_by_shape()
        engine = Engine()
        state = engine.feed_events(events("unknown_artifact"))
        self.assertEqual(state, {})
        unknown = [row for row in engine.trace if row["role"] == "unknown_type"]
        self.assertTrue(unknown)
        self.assertEqual(unknown[0]["entity"], "двигатель")
        self.assertEqual(unknown[0]["teacher_question"]["recipient"], "Teacher")
        self.assertEqual(unknown[0]["teacher_question"]["entity"], "двигатель")
        self.assertNotIn("двигатель", sum(engine.world.types.values(), []))
    def test_cylinder_block_heating_then_cracking_crosses_damage_threshold(self):
        _, _, integrity = boxes_by_shape()
        engine = Engine()
        state = engine.feed_events(events("physical_damage"))
        key = (integrity, CASES["participants"]["entity"])
        self.assertEqual(state[key], 125)
        self.assertEqual([step["action"] for step in engine.trace],
                         CASES["physical_expected_actions"])
        self.assertEqual(engine.threshold_trace[-1]["label"],
                         engine.world.boxes[integrity]["thresholds"][-1]["label"])
        answer = engine.answer(CASES["physical_question"],
                               entity=CASES["participants"]["entity"])
        self.assertIn(engine.threshold_trace[-1]["label"], answer)

    def test_integrity_rejects_animate_subject_by_configured_type(self):
        _, _, integrity = boxes_by_shape()
        engine = Engine()
        engine.feed_events(events("animate_control"))
        self.assertFalse(any(key[0] == integrity for key in engine.state))
        self.assertTrue(engine.rejections)
        self.assertTrue(all(item["reason"] == "type_mismatch"
                            for item in engine.rejections))

    def test_promise_action_changes_word_fidelity_pair_not_integrity(self):
        _, fidelity, integrity = boxes_by_shape()
        engine = Engine()
        state = engine.feed_events(events("promise"))
        key = (fidelity, CASES["participants"]["holder"], CASES["promise_object"])
        self.assertEqual(state[key], 138)
        self.assertFalse(any(key[0] == integrity for key in state))

    def test_verbal_noun_overheating_should_yield_ordered_heat_event(self):
        """Deverbal noun "перегрев" is normalized to the verb "перегреться"
        and ordered before the main action (Boxes.adapter)."""
        actions = [event["action"] for event in events("noun_gap")]
        self.assertEqual(actions, CASES["physical_expected_actions"])


if __name__ == "__main__":
    unittest.main()
