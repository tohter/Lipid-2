# -*- coding: utf-8 -*-
"""Самовопрос «почему»: переход состояния и связи из данных, не шаблон."""
import copy
import unittest
from unittest.mock import patch

import simulate
from lang.ru.understand import understand
from tests.test_contract import CAT


class TestAudienceActionCanon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx, _, _ = simulate._build_engine()

    def action(self, text):
        events = understand(text, self.ctx.ctx())
        self.assertEqual(len(events), 1, text)
        return events[0]["action"]

    def test_private_and_public_have_distinct_canonical_actions(self):
        private = self.action("Кошка рассказала секрет канарейке.")
        public = self.action("Канарейка на всю улицу рассказала секрет.")
        self.assertEqual(private, self.ctx.eid["доверить"])
        self.assertEqual(public, self.ctx.eid["разболтать"])
        self.assertNotEqual(private, public)

    def test_public_synonyms_resolve_to_same_action(self):
        expected = self.ctx.eid["разболтать"]
        for verb in ("разболтала", "растрепала", "растрындела"):
            with self.subTest(verb=verb):
                self.assertEqual(
                    self.action(f"Канарейка {verb} секрет на всю улицу."),
                    expected)


class TestLastStateCause(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch("random.choice", side_effect=lambda seq: seq[0]):
            cls.result = simulate.ask(
                CAT + " Почему кошка сожрала канарейку?")
        cls.ctx, _, _ = simulate._build_engine()
        cls.thought = cls.result["thought"]
        cls.who_id = cls.thought["focus_id"]
        cls.what_id = cls.thought["target_id"]
        cls.action_id = cls.ctx.eid["сожрать"]

    def cause(self, thought=None):
        return simulate._last_state_cause(
            self.result["events"], self.ctx, thought or self.thought,
            self.who_id, self.what_id, self.action_id)

    def test_desired_cause_and_event_are_spoken(self):
        self.assertEqual(self.result["answer_status"], "explained")
        self.assertEqual(
            self.result["answer"],
            "кошка сожрала канарейку за предательство, потому что "
            "канарейка разболтала секрет кошки "
            "(кошка агрессия (сила 230), "
            "кошка могла сожрать (как Хищник)).")

    def test_last_decisive_change_is_linked_to_public_event(self):
        cause = self.cause()
        self.assertEqual(cause["concept_id"], self.ctx.eid["предательство"])
        self.assertEqual(cause["action"], "разболтать")
        self.assertEqual(cause["about"], "секрет")
        self.assertEqual(cause["owner"], "кошка")
        variable = [c for c in self.thought["state_changes"]
                    if c.get("origin") == "knowledge"][-1]
        self.assertEqual((variable["before"], variable["after"]), (0, 230))
        box = [c for c in self.thought["state_changes"]
               if c.get("kind") == "box"
               and c.get("event_index") == cause["event_index"]][-1]
        self.assertEqual((box["before"], box["after"]), (160, 0))
        self.assertEqual(box["event_index"], variable["event_index"])

    def test_without_relate_there_is_no_concept_cause(self):
        change = next(c for c in reversed(self.thought["state_changes"])
                      if c.get("origin") == "knowledge")
        lemma = self.ctx.label(change["box_id"])
        meta = self.ctx.base["entities"][lemma]
        saved = meta.get("relate")
        try:
            meta.pop("relate", None)
            self.assertIsNone(self.cause())
        finally:
            meta["relate"] = saved

    def test_without_actual_knowledge_there_is_no_concept_cause(self):
        broken = copy.deepcopy(self.thought)
        broken["knowledge"][self.who_id] = []
        self.assertIsNone(self.cause(broken))

    def test_without_real_box_collapse_there_is_no_cause(self):
        broken = copy.deepcopy(self.thought)
        for change in broken["state_changes"]:
            if change.get("kind") == "box" and change.get("command") == "decr":
                change["after"] = change["before"]
        self.assertIsNone(self.cause(broken))

    def test_private_disclosure_does_not_invent_public_betrayal(self):
        story = CAT.replace(
            "сидит у открытой форточки и на всю улицу "
            "рассказывает детали своего проекта",
            "рассказывает детали проекта кошке")
        result = simulate.ask(story + " Почему кошка сожрала канарейку?")
        self.assertEqual(result["answer_status"], "no_reason")


if __name__ == "__main__":
    unittest.main()
