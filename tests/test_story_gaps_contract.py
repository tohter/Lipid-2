"""Narrow red contracts for unresolved story-level gaps."""
import json
from pathlib import Path
import unittest

from brain.social_sim import SocialSimulator, build_cat_canary_simulator
from core.extract import SimpleExtractor

ROOT = Path(__file__).resolve().parents[1]
CANARY_WORLD = ROOT / "experiments" / "cat_canary_world.json"


def _facts(text):
    return SimpleExtractor().extract_text(text)


def _fox_simulator(text):
    """Replay extracted events through SocialSimulator without agent setup."""
    world = json.loads(CANARY_WORLD.read_text(encoding="utf-8"))
    world["entities"].update({
        "лиса": {"concept": "лиса", "hierarchy": ["животное"], "properties": []},
        "ворона": {"concept": "ворона", "hierarchy": ["птица"], "properties": []},
        "животное": {"concept": "животное", "hierarchy": [], "properties": []},
        "птица": {"concept": "птица", "hierarchy": [], "properties": []},
    })
    events = [event for sentence in _facts(text) for event in sentence.events]
    script = [{"do": "event", "subject": e.subject, "action": e.action,
               "obj": e.obj, "text": e.evidence} for e in events]
    # No `agent` directive: the contract is about actor-state inference from
    # extracted story events, without a hand-written agent registration.
    return SocialSimulator(world, script=script)


class TestNegationScopeGaps(unittest.TestCase):
    @unittest.expectedFailure
    def test_g1a_share_event_is_not_negated_by_later_request(self):
        text = ("Кошка разрабатывала искусственный интеллект и поделилась "
                "секретами проекта с канарейкой, просила никому не рассказывать.")
        events = [event for sentence in _facts(text) for event in sentence.events]
        share = next(event for event in events if event.action == "поделиться")
        self.assertFalse(share.negated,
                         f"G1a: share event has negated={share.negated}; "
                         f"evidence={share.evidence!r}")

    def test_g1b_request_can_take_recipient_from_previous_clause(self):
        """G1б красный: адресат опущен у «просила», его надо взять из
        предыдущей части «с канарейкой», а не терять ожидание."""
        text = ("Кошка разрабатывала искусственный интеллект и поделилась "
                "секретами проекта с канарейкой, просила никому не рассказывать.")
        expectations = [exp for sentence in _facts(text)
                        for exp in sentence.expectations]
        found = any(exp.holder == "кошка" and exp.target == "канарейка"
                    and exp.action == "рассказывать" and exp.negated
                    for exp in expectations)
        self.assertTrue(found,
                        f"G1b: expected request record missing; expectations={expectations!r}")

    def test_g1b_explicit_recipient_control(self):
        text = "Кошка попросила канарейку никому не рассказывать."
        expectations = [exp for sentence in _facts(text)
                        for exp in sentence.expectations]
        found = any(exp.holder == "кошка" and exp.target == "канарейка"
                    and exp.action == "рассказывать" and exp.negated
                    for exp in expectations)
        self.assertTrue(found,
                        f"G1b control: explicit-recipient expectation missing: {expectations!r}")

    @unittest.skip("время событий и тики живут в коде симулятора, в базе таких понятий нет")
    def test_g1v_present_tense_public_disclosure_is_a_story_event(self):
        text = "Кошка видит, как канарейка на всю улицу рассказывает секрет."
        events = [event for sentence in _facts(text) for event in sentence.events]
        public_event = any(event.subject == "канарейка"
                           and event.action == "рассказывать" for event in events)
        self.assertTrue(public_event, "G1c: present-tense event is missing")


class TestVerbEntailmentGaps(unittest.TestCase):
    def test_g2_sozhrat_query_matches_canonical_scheme_steps(self):
        canonical = build_cat_canary_simulator().why_acted("кошка", "съесть")
        alternate = build_cat_canary_simulator().why_acted("кошка", "сожрать")
        expected = (canonical.ok, canonical.chain, canonical.missing)
        observed = (alternate.ok, alternate.chain, alternate.missing)
        self.assertEqual(observed, expected,
                         f"G2: action alias did not resolve: expected steps={expected!r}; "
                         f"observed={observed!r}")

    def test_g2_unrelated_verb_control_stays_unanswered(self):
        result = build_cat_canary_simulator().why_acted("кошка", "убежать")
        self.assertFalse(result.ok,
                         f"G2 control: unrelated action unexpectedly answered: "
                         f"steps={result.chain!r}; missing={result.missing!r}")


class TestAnimacyGaps(unittest.TestCase):
    @unittest.expectedFailure
    def test_g3_fox_receives_emotion_without_manual_agent_registration(self):
        # Five sentences mirror case 11; facts are embedded here so the test
        # does not import experiments/synframe/runner or depend on its harness.
        text = ("Лиса и ворона дружно жили вместе и весело играли. "
                "Лиса доверила вороне семейную тайну. "
                "Лиса попросила её держать всё при себе. "
                "Ворона пересказала тайну знакомой, и лиса перестала ей доверять. "
                "Лиса рассердилась и съела ворону.")
        sim = _fox_simulator(text)
        fox = "лиса"
        self.assertIn(fox, sim.agents,
                      f"G3: animate actor did not receive emotional state; "
                      f"actors in events={sorted({e.subject for e in sim.events})!r}; "
                      f"agents={sorted(sim.agents)!r}")

    def test_g3_inanimate_control_has_no_emotional_state(self):
        text = "Камень треснул. Камень упал."
        sim = _fox_simulator(text)
        stone = "камень"
        self.assertNotIn(stone, sim.agents,
                         f"G3 control: inanimate actor got emotions: {sorted(sim.agents)!r}")


class TestStoryLoadFallback(unittest.TestCase):
    """storyload: social-симулятор собирается из буквального мира (events+
    expectations) даже БЕЗ секции script — иначе мир, который Learner построил
    из текста, нельзя спросить «почему» (задача владельца, 22.11)."""

    def _world(self, script=None, events=None, expectations=None):
        import json as _json
        w = json.loads(CANARY_WORLD.read_text(encoding="utf-8"))
        w.pop("script", None)
        w.pop("events", None)
        w.pop("expectations", None)
        if script is not None:
            w["script"] = script
        if events is not None:
            w["events"] = events
        if expectations is not None:
            w["expectations"] = expectations
        return w

    def test_social_story_builds_from_events_without_script(self):
        import tempfile, os
        from brain.storyload import StorySource, build_simulator
        world = self._world(
            events=[
                {"subject": "кошка", "action": "жить", "obj": "канарейка",
                 "evidence": "Кошка жила с канарейкой"},
                {"subject": "кошка", "action": "сожрать", "obj": "канарейка",
                 "evidence": "Кошка сожрала канарейку"},
            ],
            expectations=[{"holder": "кошка", "target": "канарейка",
                           "action": "рассказывать", "negated": True}])
        d = tempfile.mkdtemp(prefix="l2story-")
        wp = os.path.join(d, "w.json")
        json.dump(world, open(wp, "w", encoding="utf-8"), ensure_ascii=False)
        src = StorySource(key="w", title="w", world_path=wp, story_path=None,
                          scheme_names=["social_betrayal"])
        sim, why = build_simulator(src)
        self.assertIsNotNone(sim, f"фоллбэк не собрал симулятор: {why}")
        self.assertEqual(why, "", f"storyload отказался без script: {why}")
        # Динамика из буквальных событий попала в симулятор.
        acts = {(e.subject, e.action) for e in sim.events}
        self.assertIn(("кошка", "сожрать"), acts,
                      f"событие из буквального мира не дошло до симулятора: {acts}")

    def test_script_preferred_over_events_fallback(self):
        import tempfile, os
        from brain.storyload import StorySource, build_simulator
        world = self._world(
            script=[{"do": "event", "subject": "кошка", "action": "съесть",
                     "obj": "канарейка"}],
            events=[{"subject": "кошка", "action": "сожрать", "obj": "канарейка"}])
        d = tempfile.mkdtemp(prefix="l2story-")
        wp = os.path.join(d, "w.json")
        json.dump(world, open(wp, "w", encoding="utf-8"), ensure_ascii=False)
        src = StorySource(key="w", title="w", world_path=wp, story_path=None,
                          scheme_names=["social_betrayal"])
        sim, why = build_simulator(src)
        self.assertEqual(why, "")
        acts = {(e.subject, e.action) for e in sim.events}
        self.assertIn(("кошка", "съесть"), acts,
                      "явный script обязан быть главнее events-фоллбэка")
        self.assertNotIn(("кошка", "сожрать"), acts,
                         "фоллбэк залез поверх явного script")


if __name__ == "__main__":
    unittest.main()
