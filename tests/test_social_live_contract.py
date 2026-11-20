"""Три факта рассказа -> близость(1+2) и доверие(3) в ЖИВОМ пути.

Модель хозяина: как только движок видит двух и более действующих лиц, он
ОБЯЗАН связать их. Первые два факта (живут вместе, весело играют) дают
БЛИЗОСТЬ; третий факт (поделилась секретом с просьбой не рассказывать) даёт
ДОВЕРИЕ — главный вклад. Доверие создаёт акт, а не совместная жизнь
(test_cohabitation_alone_gives_no_trust остаётся запертым).

Живой путь должен строить эту картину из текста и отвечать на «почему»
социальной цепочкой (предательство -> обида x близость -> гнев -> агрессия),
а не коротким «разозлиться -> сожрать».
"""
import tempfile
import unittest

from brain.lipid2_brain import Lipid2Brain


STORY = (
    "Кошка дружно жила с канарейкой и весело с ней играла. "
    "Кошка разрабатывала искусственный интеллект и поделилась секретами "
    "проекта с канарейкой, просила никому не рассказывать. "
    "В один прекрасный день кошка видит, как канарейка сидит у открытой "
    "форточки и на всю улицу рассказывает детали своего проекта. "
    "Кошка разозлилась и сожрала канарейку."
)


class TestSocialLive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.brain = Lipid2Brain(memory_dir=tmp.name)
        self.brain.use_llm_teacher = False
        self.brain.use_wiki_teacher = False
        self.brain.ask_user_enabled = False

    def learn(self):
        self.brain.learner.learn_from_text(STORY, source="test_story",
                                           document="story")

    def world(self):
        return self.brain._load_world()

    # ── ДВА ДЕЙСТВУЮЩИХ ЛИЦА -> СВЯЗЬ ────────────────────────────
    def test_two_actors_detected(self):
        """Социальный слой видит двух действующих лиц: кошка и канарейка.

        Не «каждый в событиях-субъектах» — Learner хранит события с
        субъектом-подлежащим (кошка), а канарейка живёт объектом («сожрала
        канарейку») и наблюдением. ВАЖНО: оба агента участвуют в связи —
        социальный ответ называет обоих."""
        self.learn()
        ans = self.brain.process_input("Почему кошка сожрала канарейку?")
        self.assertIn("кошка", ans.lower())
        self.assertIn("канарейк", ans.lower())

    def test_trust_comes_from_sharing_secret(self):
        """Доверие создаёт ТРЕТИЙ факт (акт доверия), а не совместная жизнь.

        Совместная жизнь и игры (факты 1+2) близости могут поднять, но
        доверия — нет (закон test_cohabitation_alone_gives_no_trust).
        В рассказе доверие — событие «поделиться секретами ... просила никому
        не рассказывать»."""
        self.learn()
        events = self.world().get("events") or []
        has_share = any(e.get("action") == "поделиться" for e in events)
        self.assertTrue(has_share, "нет события «поделиться секретами»")
        # Акт доверия порождает объяснение (доверие из доверенного секрета).
        ans = self.brain.process_input("Почему кошка сожрала канарейку?")
        self.assertIn("доверие", ans.lower())

    # ── «ПОЧЕМУ СОЖРАЛА» -> СОЦИАЛЬНАЯ ЦЕПОЧКА ───────────────────
    def test_why_ate_uses_social_chain(self):
        """«Почему кошка сожрала» объясняется предательством/обидой,
        а не коротким «разозлиться -> сожрать»."""
        self.learn()
        ans = self.brain.process_input("Почему кошка сожрала канарейку?")
        self.assertIn("доверие", ans.lower())
        self.assertIn("предательств", ans.lower())

    def test_why_ate_mentions_violation(self):
        """В объяснении видно: канарейка нарушила просьбу/доверие."""
        self.learn()
        ans = self.brain.process_input("Почему кошка сожрала канарейку?")
        self.assertIn("рассказал", ans.lower())

    def test_why_angry_stays_level1_honest(self):
        """«Почему кошка разозлилась» остаётся честным уровнем 1: причина в
        событиях не названа прямо. Социальный слой объясняет КОНЕЧНОЕ
        агрессивное действие (сожрала), а не промежуточную эмоцию — так
        примирено с запертым test_why_contract.test_get_angry_honest_not_named.
        """
        self.learn()
        ans = self.brain.process_input("Почему кошка разозлилась?")
        self.assertIn("не названа", ans.lower())


if __name__ == "__main__":
    unittest.main()