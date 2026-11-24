"""Contracts for tick-based emotional explanations through active Boxes."""
import unittest
from types import SimpleNamespace

from Boxes.adapter import events_from_text
from Boxes.story_simulator import STORY, StoryEmotionSimulator
from brain.lipid2_brain import Lipid2Brain


class StoryEmotionSimulationContracts(unittest.TestCase):
    def test_betrayal_load_rises_to_action_threshold_before_eating(self):
        sim = StoryEmotionSimulator()
        result = sim.why_acted(events_from_text(STORY), "кошка", "сожрать",
                               "канарейка", "Почему кошка сожрала канарейку?")

        self.assertTrue(result.ok, result.as_text())
        self.assertEqual([snap["bad"] for snap in sim.timeline],
                         [32, 64, 96, 128, 160, 192, 224, 247])
        self.assertIn("публичное раскрытие (разглашение)", result.answer)
        self.assertIn("доверенной тайны", result.answer)
        self.assertIn("ярость", result.answer)
        self.assertIn("сожрала канарейку", result.chain[-1])
        self.assertEqual(sim.engine.state[("Доверие", "кошка", "канарейка")], 0)

    def test_no_prior_trust_does_not_invent_betrayal_cause(self):
        story = ("Кошка и канарейка жили рядом. "
                 "Канарейка рассказала секрет на всю улицу. "
                 "Кошка сожрала канарейку.")
        result = StoryEmotionSimulator().why_acted(
            events_from_text(story), "кошка", "сожрать", "канарейка")
        self.assertFalse(result.ok)
        self.assertTrue(any("доверия" in reason for reason in result.missing))

    def test_different_shared_and_disclosed_content_does_not_explain_action(self):
        story = ("Кошка поделилась с канарейкой секретом. "
                 "Кошка попросила не рассказывать секрет. "
                 "Канарейка рассказала обещание на всю улицу. "
                 "Кошка сожрала канарейку.")
        result = StoryEmotionSimulator().why_acted(
            events_from_text(story), "кошка", "сожрать", "канарейка")
        self.assertFalse(result.ok)
        self.assertTrue(any("содержание" in reason for reason in result.missing))

    def test_sharing_without_a_request_does_not_create_expectation(self):
        story = ("Кошка поделилась с канарейкой секретом. "
                 "Канарейка рассказала секрет на всю улицу. "
                 "Кошка сожрала канарейку.")
        result = StoryEmotionSimulator().why_acted(
            events_from_text(story), "кошка", "сожрать", "канарейка")
        self.assertFalse(result.ok)
        self.assertTrue(any("ожидание" in reason for reason in result.missing))

    def test_active_why_handler_uses_emotional_story_explanation(self):
        fake_brain = SimpleNamespace(
            _load_world=lambda: {"events": events_from_text(STORY)},
            _say=lambda _message: None,
        )
        answer = Lipid2Brain._handle_why(
            fake_brain, "Почему кошка сожрала канарейку?")
        self.assertIn("публичное раскрытие (разглашение)", answer)
        self.assertIn("за 8 тиков", answer)


if __name__ == "__main__":
    unittest.main()
