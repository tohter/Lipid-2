"""Контракт разделялки входного текста на «историю» и «вопрос(ы)».

Хозяин поставил: если в одно поле пришёл смешанный блок (сначала рассказ,
потом вопрос), движок обязан НЕ трактовать всё как один запрос, а сначала
прогнать историю через обучение, потом ответить на вопрос. Здесь проверяется
чистая логика разделения (brain/splitter.py), без обучения и ответов.
"""
import unittest

from brain.splitter import split_history_and_question

STORY = (
    "Кошка дружно жила с канарейкой и весело с ней играла. "
    "Кошка разрабатывала искусственный интеллект и поделилась секретами "
    "проекта с канарейкой, просила никому не рассказывать. "
    "В один прекрасный день кошка видит, как канарейка сидит у открытой "
    "форточки и на всю улицу рассказывает детали своего проекта. "
    "Кошка разозлилась и сожрала канарейку."
)


class TestSplitHistoryAndQuestion(unittest.TestCase):

    def test_mixed_block_splits_story_and_question(self):
        inp = STORY + " Почему кошка сожрала канарейку?"
        history, questions = split_history_and_question(inp)
        self.assertTrue(history)
        self.assertEqual(questions, ["Почему кошка сожрала канарейку?"])

    def test_mixed_block_keeps_sentence_boundaries(self):
        # Склейка обязана СОХРАНЯТЬ разделители: экстрактор режет текст по
        # точкам, и непрерывная строка превратила бы рассказ в одно предложение.
        inp = STORY + " Почему кошка сожрала канарейку?"
        history, _ = split_history_and_question(inp)
        self.assertIn("играла. Кошка", history)
        self.assertIn("канарейку.", history)

    def test_question_only_no_split(self):
        history, questions = split_history_and_question("Почему кошка сожрала канарейку?")
        self.assertEqual(history, "")
        self.assertEqual(questions, [])

    def test_story_only_no_split(self):
        history, questions = split_history_and_question(STORY)
        self.assertEqual(history, "")
        self.assertEqual(questions, [])

    def test_question_detected_by_question_mark(self):
        # Вопрос без маркера, но с «?» — всё равно вопрос.
        history, questions = split_history_and_question(
            "Кошка жила. Канарейка пела. Кошка сожрала канарейку?")
        self.assertTrue(history)
        self.assertEqual(questions, ["Кошка сожрала канарейку?"])

    def test_multiple_questions_split(self):
        history, questions = split_history_and_question(
            "Кошка жила. Почему кошка ушла? Кто это?")
        self.assertTrue(history)
        self.assertEqual(questions, ["Почему кошка ушла?", "Кто это?"])

    def test_question_without_mark_and_mark_is_not_question(self):
        # «Кошка сожрала канарейку» без «?» и без маркера — не вопрос, история.
        history, questions = split_history_and_question("Кошка жила. Кошка сожрала канарейку")
        self.assertEqual(history, "")
        self.assertEqual(questions, [])

    def test_single_sentence_no_split(self):
        history, questions = split_history_and_question("Кошка жила.")
        self.assertEqual(history, "")
        self.assertEqual(questions, [])


if __name__ == "__main__":
    unittest.main()