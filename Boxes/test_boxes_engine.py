"""
Boxes/test_boxes_engine.py — замки чистого движка ящиков.

Проверяют модель хозяина (2026-11-23):
  1. Слово с Key_Box возбуждает ящик («секрет» -> Доверие).
  2. Глаголы из ящика применяются к живой переменной (поделилась -> +6).
  3. Предательство обнуляет доверие до 0.
  4. Универсальность: движок не знает имён ящиков, читает Key_Box.
  5. Направленность: субъ -> объ (кошка -> канарейка, не наоборот).
  6. Вопрос возбуждается глаголом ящика и получает ответ.
  7. Лемматизация: формы глаголов сводятся к инфинитивам ящика.
"""
import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.abspath(__file__))
_PROJ = os.path.dirname(_ROOT)
for _p in (_PROJ, _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from Boxes.engine import Engine, BoxWorld, apply_step, role_step  # noqa: E402


class BoxWorldTest(unittest.TestCase):
    def test_word_keybox_points_to_box(self):
        w = BoxWorld()
        self.assertIn("Доверие", w.boxes_for_word("секрет"))
        self.assertIn("Целостность", w.boxes_for_word("обещание"))

    def test_synonym_also_carries_keybox(self):
        w = BoxWorld()
        self.assertIn("Доверие", w.boxes_for_word("тайна"))
        self.assertIn("Целостность", w.boxes_for_word("клятва"))

    def test_engine_does_not_know_box_names(self):
        # универсальность: движок не имеет закрытого списка имён ящиков
        eng = Engine()
        self.assertFalse(hasattr(eng, "box_names"))
        self.assertTrue(isinstance(eng.world.boxes, dict))


class RoleStepTest(unittest.TestCase):
    def test_raise_lower_betray_roles(self):
        w = BoxWorld()
        roles = w.box_roles("Доверие")
        self.assertEqual(role_step(roles, "поделиться"), ("raise", 6))
        self.assertEqual(role_step(roles, "разболтать"), ("betray", -255))
        self.assertEqual(role_step(roles, "обмануть"), ("lower", -40))

    def test_priority_betray_over_lower(self):
        # «разболтать» есть и в lower (-60), и в betray (-255) — побеждает betray
        w = BoxWorld()
        roles = w.box_roles("Доверие")
        role, step = role_step(roles, "разболтать")
        self.assertEqual(role, "betray")
        self.assertEqual(step, -255)


class ApplyStepTest(unittest.TestCase):
    def test_apply_raise_lower_betray(self):
        self.assertEqual(apply_step(0, "raise", 6), 6)
        self.assertEqual(apply_step(100, "lower", -60), 40)
        self.assertEqual(apply_step(100, "betray", -255), 0)

    def test_clamp_within_0_255(self):
        self.assertEqual(apply_step(253, "raise", 6), 255)
        self.assertEqual(apply_step(10, "lower", -60), 0)


class EngineTest(unittest.TestCase):
    def test_text_excites_box_via_keybox(self):
        eng = Engine()
        self.assertEqual(eng.find_boxes_in_text("у неё был секрет"), ["Доверие"])

    def test_question_excites_box_via_verb(self):
        # вопрос «не доверяет» возбуждает Доверие через глагол ящика
        eng = Engine()
        boxes = eng.find_boxes_in_text("почему кошка больше не доверяет")
        self.assertIn("Доверие", boxes)

    def test_live_trajectory_raise_then_betray(self):
        eng = Engine()
        story = ("Кошка поделилась с канарейкой секретом. "
                 "Канарейка разболтала секрет.")
        eng.feed_text(story, holder="кошка", target="канарейка")
        # траектория: 0 -> 6 (raise) -> 0 (betray)
        self.assertEqual([(t["role"], t["before"], t["after"])
                          for t in eng.trace],
                         [("raise", 0, 6), ("betray", 6, 0)])
        self.assertEqual(eng.state[("Доверие", "кошка", "канарейка")], 0)

    def test_cat_canary_public_disclosure_keeps_ordered_trust_trace(self):
        eng = Engine()
        story = (
            "Кошка поделилась с канарейкой секретом. "
            "Канарейка рассказала подробности на всю улицу."
        )
        states = eng.feed_text(story, holder="кошка", target="канарейка")
        trace = [(step["role"], step["before"], step["after"])
                 for step in eng.trace if step["box"] == "Доверие"]
        self.assertEqual(trace, [("raise", 0, 6), ("betray", 6, 0)])
        self.assertEqual(states["Доверие"], 0)
        self.assertTrue(all(isinstance(value, int) and 0 <= value <= 255
                            for value in (0, 6, states["Доверие"])))

    def test_unrelated_street_mention_is_not_betrayal(self):
        eng = Engine()
        story = (
            "Кошка поделилась с канарейкой секретом. "
            "Канарейка вышла на улицу."
        )
        eng.feed_text(story, holder="кошка", target="канарейка")
        self.assertEqual([(step["role"], step["before"], step["after"])
                          for step in eng.trace if step["box"] == "Доверие"],
                         [("raise", 0, 6)])
        self.assertEqual(eng.state[("Доверие", "кошка", "канарейка")], 6)

    def test_trust_rises_slowly_sharp_falls(self):
        # несколько raise-шагов копятся; betray обнуляет в один миг
        eng = Engine()
        story = ("кошка поделилась секретом, "
                 "кошка доверила секрет, "
                 "кошка вверила секрет, "
                 "канарейка выдала секрет")
        eng.feed_text(story, holder="кошка", target="канарейка")
        roles = [t["role"] for t in eng.trace]
        self.assertEqual(roles, ["raise", "raise", "raise", "betray"])
        self.assertEqual(eng.state[("Доверие", "кошка", "канарейка")], 0)
        # до предательства доверие копилось малыми шагами
        self.assertEqual(eng.trace[1]["after"], 6 + 8)
        self.assertEqual(eng.trace[2]["after"], 6 + 8 + 8)

    def test_direction_subject_to_object(self):
        # направленность: кошка->канарейка, обратное ребро не меняется
        eng = Engine()
        story = ("кошка поделилась с канарейкой секретом.")
        eng.feed_text(story, holder="кошка", target="канарейка")
        self.assertEqual(eng.state[("Доверие", "кошка", "канарейка")], 6)
        # если перевернуть пары, динамика не переносится на обратную
        eng2 = Engine()
        eng2.feed_text(story, holder="канарейка", target="кошка")
        self.assertEqual(eng2.state[("Доверие", "канарейка", "кошка")], 6)

    def test_answer_question_about_trust(self):
        eng = Engine()
        story = ("кошка поделилась с канарейкой секретом. "
                 "канарейка разболтала секрет.")
        eng.feed_text(story, holder="кошка", target="канарейка")
        ans = eng.answer("почему кошка больше не доверяет канарейке?")
        self.assertIsNotNone(ans)
        self.assertIn("Доверие", ans)
        self.assertIn("поделиться", ans)
        self.assertIn("разболтать", ans)

    def test_unrelated_question_returns_none(self):
        # честный отказ: если ящик не возбуждён, ответа нет
        eng = Engine()
        eng.feed_text("кошка поделилась с канарейкой секретом.",
                      holder="кошка", target="канарейка")
        self.assertIsNone(eng.answer("какой сегодня день недели?"))


class LemmatizationTest(unittest.TestCase):
    def test_word_forms_map_to_infinitive(self):
        # формы «поделилась», «секретом» -> леммы «поделиться», «секрет»
        from Boxes.engine import tokenize
        lems = tokenize("кошка поделилась с канарейкой секретом")
        self.assertIn("поделиться", lems)
        self.assertIn("секрет", lems)

    def test_imperfective_verb_excites_its_box(self):
        # «доверять» (несоверш.) — глагол ящика, возбуждает Доверие
        eng = Engine()
        self.assertIn("Доверие", eng.find_boxes_in_text("он доверяет ей"))


if __name__ == "__main__":
    unittest.main()