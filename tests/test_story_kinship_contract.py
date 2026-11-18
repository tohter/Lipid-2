"""A learned definition is a rule, not a prewritten answer about a story."""
import tempfile
import unittest
from pathlib import Path

from brain.lipid2_brain import Lipid2Brain
from brain.question import answer
from brain.simulator import Simulator


STORY = (
    "Зинаида гостит в семье своего сына Егора. Она недолюбливает невестку и "
    "постоянно к ней придирается. Жена Егора пожаловалась мужу и попросила "
    "его поговорить с матерью, чтобы та не портила ей настроение. Егор любит "
    "жену, но боится мамы. Он пообещал жене, что поговорит с мамой, но "
    "обещание своё не выполнил. Жена затаила обиду."
)
QUESTION = "Кем друг другу приходятся невестка Зинаиды и жена Егора?"


class TestStoryKinship(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.brain = Lipid2Brain(memory_dir=tmp.name)
        self.brain.use_llm_teacher = False
        self.brain.use_wiki_teacher = False
        self.brain.ask_user_enabled = False

    def learn(self, text, document="story", definition="Невестка — жена сына."):
        def dictionary(word):
            if word == "невестка" and definition:
                return {"definition": definition}
            return None

        self.brain.learner.teacher = dictionary
        lr = self.brain.learner
        lr.teacher = dictionary
        lr.max_teacher_calls = 20
        lr.learn_from_text(text, source="test_story", document=document)

    def query(self, text=QUESTION):
        return answer(text, {"story": Simulator(self.brain._load_world())})

    def test_original_story_after_reload(self):
        self.learn(STORY)
        path = Path(self.brain.world_filepath)
        saved = path.read_bytes()
        reloaded = Lipid2Brain(memory_dir=self.brain.memory_dir)
        reloaded.use_llm_teacher = reloaded.use_wiki_teacher = False
        reloaded.ask_user_enabled = False
        result = self.query()
        self.assertTrue(result.ok, result.missing)
        self.assertEqual(len(result.chain), 3)
        self.assertIn("одно лицо", reloaded.process_input(QUESTION))
        self.assertFalse(any(reloaded.channel_calls.values()))
        self.assertEqual(path.read_bytes(), saved)

    def test_new_names_and_swapped_question(self):
        self.learn("Марина гостит у своего сына Павла. Жена Павла читает. "
                   "Марина встретила невестку.")
        q = "Кем друг другу приходятся жена Павла и невестка Марины?"
        self.assertTrue(self.query(q).ok)

    def test_wrong_son_is_not_identity(self):
        self.learn(STORY + " Жена Павла читает.")
        q = "Кем друг другу приходятся невестка Зинаиды и жена Павла?"
        self.assertFalse(self.query(q).ok)

    def test_without_definition_no_identity(self):
        self.learn(STORY, definition=None)
        self.assertFalse(self.query().ok)

    def test_different_definition_does_not_supply_the_rule(self):
        self.learn(STORY, definition="Невестка — сестра сына.")
        self.assertFalse(self.query().ok)

    def test_no_join_across_documents(self):
        self.learn("Зинаида гостит в семье своего сына Егора. Она встретила невестку.",
                   document="one")
        self.learn("Жена Егора читает.", document="two")
        self.assertFalse(self.query().ok)

    def test_two_sons_leave_reference_ambiguous(self):
        self.learn(STORY + " Зинаида гостит у своего сына Павла. Жена Павла читает.")
        self.assertFalse(self.query().ok)

    def test_other_possessor_is_not_the_subject(self):
        self.learn("Зинаида гостит в семье чужого сына Егора. Жена Егора читает. "
                   "Зинаида встретила невестку.")
        self.assertFalse(self.query().ok)
