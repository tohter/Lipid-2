"""Контракты слоя ВОПРОСОВ О РАССКАЗЕ Q1–Q3 (brain/inquiry.py).

Экспертная инструкция: автономный слой, который отвечает на три вопроса, НЕ
переделывая ядро и НЕ спрашивая Учителя/LLM:
  Q1 — одушевлённые субъекты; ≥2 -> «social mode possible».
       База данных — всегда первичный источник; текст может ПЕРЕОПРЕДЕЛИТЬ
       (говорящее дерево/зеркало — движок присваивает `Animated` сам).
  Q2 — класс изменения по предложениям из файла-таблицы (source/confidence).
  Q3 — кандидат «почему?» {тип, текст, доказательство, статус}, когда причина
       не названа.
Запреты: код не хранит перечней лемм (всё из CSV); inquiry не пишет в мир
сам (Q3-запись — метод вызывающего).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from brain.inquiry import (
    animated_subjects,
    social_mode_possible,
    classify_sentence,
    classify_text,
    why_candidate,
    enqueue_why_candidates,
)


def world_with(*events, entities=None):
    """Мир с заданными событиями и сущностями (для Q1)."""
    return {"events": list(events) or [], "entities": entities or {},
            "observations": {}, "relations": []}


def ev(subject, action, obj=""):
    return {"subject": subject, "action": action, "obj": obj}


class TestQ1AnimatedSubjects(unittest.TestCase):
    def test_base_marker_gives_animated(self):
        """Маркер `Animated` в properties сущности = одушевлён (база — источник)."""
        w = world_with(
            ev("кошка", "жить", "канарейка"),
            ev("кошка", "сожрать", "канарейка"),
            entities={"кошка": {"properties": ["Animated"]},
                      "канарейка": {"properties": ["Animated"]}})
        self.assertEqual(set(animated_subjects(w)), {"кошка", "канарейка"})

    def test_no_marker_no_animacy(self):
        """Без маркера и без текста-признака предмет одушевлённым НЕ становится."""
        w = world_with(ev("кошка", "сожрать", "рыба"))
        self.assertEqual(animated_subjects(w), [])

    def test_social_mode_requires_two(self):
        """Q1: «social mode possible» только при >=2 одушевлённых."""
        two = world_with(
            ev("кошка", "жить", "канарейка"),
            ev("кошка", "сожрать", "канарейка"),
            entities={"кошка": {"properties": ["Animated"]},
                      "канарейка": {"properties": ["Animated"]}})
        self.assertTrue(social_mode_possible(two))
        one = world_with(
            ev("кошка", "жить", "сад"),
            entities={"кошка": {"properties": ["Animated"]}})
        self.assertFalse(social_mode_possible(one))

    def test_text_overrides_inanimate(self):
        """ТЕКСТ-ПЕРЕОПРЕДЕЛЕНИЕ: неодушевлённый по базе предмет, который
        говорит (говорящее зеркало), становится одушевлённым сам."""
        w = world_with(
            ev("зеркало", "говорить", ""),
            entities={"зеркало": {"properties": ["стеклянное"]}})
        self.assertIn("зеркало", animated_subjects(w))
        # и соц-режим возможен, если живых >=2
        w2 = world_with(
            ev("зеркало", "говорить", ""),
            ev("дерево", "думать", ""),
            entities={})
        self.assertTrue(social_mode_possible(w2))

    def test_text_animacy_verbs_are_drivers(self):
        """Одушевлённые ДЕЙСТВИЯ (говорить/думать/злиться) — признаки; сам
        список признаков — не «перечень живых», а перечень действий-драйверов."""
        w = world_with(ev("дерево", "говорить", "с детьми"))
        self.assertIn("дерево", animated_subjects(w))


class TestQ2Classify(unittest.TestCase):
    def test_sentence_gives_class_with_source_conf(self):
        """Q2: глагол предложения -> класс из таблицы с source и confidence."""
        hits = classify_sentence("Кошка сожрала канарейку.")
        aggr = [h for h in hits if h["class_id"] == "aggression_act"]
        self.assertTrue(aggr, "сожрать должна дать aggression_act")
        self.assertEqual(aggr[0]["lemma"], "сожрать")
        self.assertEqual(aggr[0]["source"], "seed:expert")
        self.assertTrue(isinstance(aggr[0]["confidence"], float))

    def test_sentence_no_class(self):
        """Глагола нет в таблице -> класс не присваивается (честно)."""
        self.assertEqual(classify_sentence("Дом стоит у реки."), [])

    def test_classify_text_marks_sentence(self):
        """Q2 по всем предложениям: каждая запись несёт свою фразу."""
        hits = classify_text(
            "Кошка поделилась секретом. Кошка сожрала канарейку.")
        classes = {h["class_id"] for h in hits}
        self.assertIn("trust_act", classes)
        self.assertIn("aggression_act", classes)
        # сожрать-фраза помечена своей фразой
        aggr = [h for h in hits if h["class_id"] == "aggression_act"]
        self.assertTrue(all("сожрала" in h["sentence"] for h in aggr))


class TestQ3WhyCandidate(unittest.TestCase):
    def test_candidate_structure(self):
        """Q3: кандидат «почему?» несёт четыре поля."""
        c = why_candidate("сожрать", "кошка",
                          "Кошка разозлилась и сожрала канарейку")
        self.assertEqual(set(c.keys()),
                         {"тип", "текст", "доказательство", "статус"})
        self.assertEqual(c["тип"], "why")
        self.assertEqual(c["текст"], "Почему кошка сожрать?")
        self.assertEqual(c["доказательство"],
                         "Кошка разозлилась и сожрала канарейку")
        self.assertEqual(c["статус"], "open")

    def test_enqueue_no_duplicate(self):
        """Запись кандидатов в подочередь `why_queue` не дублирует по тексту."""
        world = {}
        c1 = why_candidate("сожрать", "кошка", "ev")
        c2 = why_candidate("сожрать", "кошка", "ev")
        self.assertEqual(enqueue_why_candidates(world, [c1]), 1)
        self.assertEqual(enqueue_why_candidates(world, [c2]), 0)
        self.assertEqual(len(world["why_queue"]), 1)
        self.assertEqual(world["why_queue"][0]["текст"], "Почему кошка сожрать?")


if __name__ == "__main__":
    unittest.main()