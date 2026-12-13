# -*- coding: utf-8 -*-
"""Тесты модуля Хёрст: извлечение пар «вид — класс» и карантин кандидатов."""
import json
import os
import shutil
import sys
import tempfile
import unittest
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from lang.ru import hearst  # noqa: E402
from teachers.amanda_writer import AmandaWriter  # noqa: E402
from teachers.train_text import TextTeacher  # noqa: E402

pytestmark = pytest.mark.slow


def _pairs(text):
    return [(p["child"], p["parent"]) for p in hearst.extract(text)]


class TestHearstPatterns(unittest.TestCase):
    """Общие конструкции, не совпадающие дословно с отложенным набором."""

    def test_takie_kak(self):
        self.assertEqual(
            _pairs("Птицы, такие как воробей и синица, живут рядом."),
            [("воробей", "птица"), ("синица", "птица")])

    def test_takie_comma_kak(self):
        self.assertEqual(
            _pairs("Звери, такие, как волк и лиса, живут в лесу."),
            [("волк", "зверь"), ("лиса", "зверь")])

    def test_takie_y_kak(self):
        self.assertEqual(
            _pairs("В саду росли такие цветы, как роза и пион."),
            [("роза", "цветок"), ("пион", "цветок")])

    def test_i_drugie(self):
        self.assertEqual(
            _pairs("Ножи, вилки и другие приборы лежали в ящике."),
            [("нож", "прибор"), ("вилка", "прибор")])

    def test_vklyuchaya(self):
        self.assertEqual(
            _pairs("Посуда, включая чашки и тарелки, стояла на полке."),
            [("чашка", "посуда"), ("тарелка", "посуда")])

    def test_v_tom_chisle(self):
        self.assertEqual(
            _pairs("Насекомые, в том числе пчёлы и осы, полезны."),
            [("пчела", "насекомое"), ("оса", "насекомое")])

    def test_v_chastnosti(self):
        self.assertEqual(
            _pairs("Болезни, в частности грипп, требуют лечения."),
            [("грипп", "болезнь")])

    def test_osobenno(self):
        self.assertEqual(
            _pairs("Ягоды, особенно малина, полезны."),
            [("малина", "ягода")])

    def test_vrode(self):
        self.assertEqual(
            _pairs("Птицы вроде вороны живут в городе."),
            [("ворона", "птица")])

    def test_naprimer(self):
        self.assertEqual(
            _pairs("Инструменты, например молоток, нужны в мастерской."),
            [("молоток", "инструмент")])

    def test_otnositsya(self):
        self.assertEqual(_pairs("Дуб относится к деревьям."),
                         [("дуб", "дерево")])

    def test_yavlyaetsya(self):
        self.assertEqual(_pairs("Дуб является деревом."),
                         [("дуб", "дерево")])

    def test_vid(self):
        self.assertEqual(_pairs("Дуб — это вид дерева."),
                         [("дуб", "дерево")])

    def test_dash_list(self):
        self.assertEqual(_pairs("Дуб и клён — деревья."),
                         [("дуб", "дерево"), ("клён", "дерево")])


class TestHearstGuards(unittest.TestCase):
    def test_comparison_not_list(self):
        self.assertEqual(_pairs("Он был таким, как все."), [])

    def test_i_drugie_without_parent(self):
        self.assertEqual(_pairs("Он пришёл, и другие тоже пришли."), [])

    def test_vklyuchaya_gerund(self):
        self.assertEqual(_pairs("Включая свет, он вошёл в комнату."), [])

    def test_pronoun_hyponym(self):
        self.assertEqual(_pairs("Птицы, такие как он, редко плачут."), [])

    def test_negation(self):
        self.assertEqual(_pairs("Мышь — это не животное."), [])

    def test_generic_parent(self):
        self.assertEqual(
            _pairs("Такие вещи, как правда и ложь, не измерить."), [])

    def test_proper_counter(self):
        stats = {}
        hearst.extract("Учёные, такие как Иванов и Петров, приехали.",
                       stats=stats)
        self.assertEqual(stats.get("proper_children"), 2)

    def test_self_pair_rejected(self):
        text = "Открытым уравнениям, таким как уравнение Линдблада."
        self.assertEqual(_pairs(text), [])


class TestHearstCandidates(unittest.TestCase):
    """Учитель пишет кандидатов в карантин, а не в базу."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_hearst_")
        self.base = os.path.join(self.tmp, "base.json")
        self.draft = os.path.join(self.tmp, "learned.json")
        for path in (self.base, self.draft):
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"entities": {}, "synapses": []}, fh,
                          ensure_ascii=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_candidates_quarantine_with_provenance(self):
        writer = AmandaWriter(base_path=self.base, draft_path=self.draft)
        stats = TextTeacher(writer=writer).train(
            "Хищные птицы, такие как орёл и сокол, охотятся днём.")

        self.assertEqual(stats["hearst_candidates"], 2)
        rows = writer.store.get_candidates(status="quarantine")
        self.assertEqual({(row["child"], row["parent"]) for row in rows},
                         {("орёл", "птица"), ("сокол", "птица")})
        for row in rows:
            self.assertEqual(row["source"], "hearst")
            self.assertEqual(row["pattern"], "Y, такие как A, B и C")
            self.assertEqual(row["provenance"]["module"], "lang.ru.hearst")
            self.assertIn("охотятся", row["provenance"]["sentence"])
            self.assertEqual(row["provenance"]["parent_phrase"],
                             "хищный птица")

    def test_no_direct_base_writes(self):
        writer = AmandaWriter(base_path=self.base, draft_path=self.draft)
        TextTeacher(writer=writer).train(
            "Хищные птицы, такие как орёл и сокол, охотятся днём.")
        self.assertEqual(writer.base.get("synapses"), [])
        self.assertEqual(writer.store.count_candidates("quarantine"), 2)


class TestLanguageResource(unittest.TestCase):
    def test_audit_knows_hearst_patterns(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import audit_hardcode as audit
        path = os.path.join(ROOT, "lang", "ru", "hearst_patterns.py")
        self.assertEqual(audit.audit_file(path), ([], []))

    def test_hearst_module_is_not_audited_as_domain(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import audit_hardcode as audit
        path = os.path.join(ROOT, "lang", "ru", "hearst.py")
        strings, numbers = audit.audit_file(path)
        self.assertEqual(strings, [])
        self.assertEqual(numbers, [])


if __name__ == "__main__":
    unittest.main()
