# -*- coding: utf-8 -*-
"""Тесты ворот родителя, накопления документов и повышения кандидатов.

Это НЕ подгонка под выборку Виктора: проверяются общие правила фазы 5 —
часть речи, общие слова, экспериментальные глаголы, независимые документы,
синхронизация parent + IS_A. Примеры (сосна/ядро/голова) взяты из отчёта
как иллюстрация смыслового выбора.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine.store import open_store_for_base  # noqa: E402
from teachers import lexicon, parent_gate  # noqa: E402
from teachers.amanda_writer import AmandaWriter, merge_learned  # noqa: E402
from teachers.parent_promote import promote_candidates  # noqa: E402
from teachers.train_text import TextTeacher  # noqa: E402


class TestParentGate(unittest.TestCase):

    def test_adj_parent_not_for_noun(self):
        self.assertFalse(parent_gate.allow("мокрый", "обстоятельства")[0])
        self.assertFalse(parent_gate.allow("лесной", "территория, участок")[0])

    def test_verb_parent_not_for_noun_or_adj(self):
        self.assertFalse(parent_gate.allow("встреча", "приблизиться на расстояние")[0])
        self.assertFalse(parent_gate.allow("объездной", "выполнить, исполнить")[0])

    def test_adj_to_adj_is_allowed(self):
        self.assertEqual(parent_gate.allow("чужеродный", "чуждый, далекий"),
                         (True, "ok"))
        self.assertEqual(parent_gate.allow("однообразный", "одинаковый"),
                         (True, "ok"))

    def test_noun_to_noun_is_allowed(self):
        self.assertEqual(parent_gate.allow("кристалл", "твердое тело"),
                         (True, "ok"))

    def test_generic_parent_rejected(self):
        ok, reason = parent_gate.allow("голова", "количество, величина, число")
        self.assertFalse(ok)
        self.assertEqual(reason, "generic")

    def test_verb_hierarchy_is_experimental(self):
        ok, reason = parent_gate.allow("подойти", "двигаться")
        self.assertFalse(ok)
        self.assertEqual(reason, "verb_experimental")

    def test_participle_inside_noun_phrase_is_not_head(self):
        # «улица в населённом пункте» — главное слово «улица», не причастие
        self.assertEqual(parent_gate.head_pos("улица в населенном пункте"),
                         "NOUN")
        self.assertEqual(parent_gate.allow("бульвар",
                                           "улица в населенном пункте"),
                         (True, "ok"))

    def test_participle_at_start_does_not_hide_noun_head(self):
        # «населённый пункт» — главное слово «пункт», причастие лишь определение
        self.assertEqual(parent_gate.head_pos("населенный пункт"), "NOUN")
        self.assertEqual(parent_gate.head_lemma("населенный пункт"), "пункт")
        self.assertEqual(parent_gate.allow("город", "населенный пункт"),
                         (True, "ok"))

    def test_pos_is_plain_string_not_grammeme(self):
        """Регрессия фазы 4: ПОС — строка, а не GrammarTag pymorphy.

        На реальном тексте Википедии pos_compatible сравнивала cp == pp, где
        cp/pp — GrammarTag. Сравнение GrammarTag с пустой строкой (когда у
        child нет разбора) поднимало ValueError: '' is not a valid grammeme,
        и весь абзац терялся. Теперь ПОС — обычная строка.
        """
        self.assertIsInstance(parent_gate.child_pos("люди"), str)
        self.assertIsInstance(parent_gate.head_pos("краски"), str)
        # пустая/нераспознаваемая голова не должна ронять проверку
        ok, reason = parent_gate.pos_compatible("люди", "@@@")
        self.assertFalse(ok)
        self.assertIn(reason, ("parent_pos_unknown", "pos"))


class TestPickParentSense(unittest.TestCase):
    """Смысл родителя: словарная форма и контекст ПРЕДЛОЖЕНИЯ."""

    def test_exact_title_preferred_for_tree(self):
        parent, conf, reason = lexicon.pick_parent("сосна", {"сосна"}, set())
        self.assertNotIn("древесин", parent)
        self.assertIn("растение", parent)
        self.assertEqual(reason, "ok")
        self.assertGreater(conf, 0.5)

    def test_genitive_sense_requires_sentence_context(self):
        # «ядро процессора»: слова «процессор» нет в предложении о клетке
        parent, _conf, reason = lexicon.pick_parent(
            "ядро", {"ядро", "клетка", "днк", "хроматин"},
            {"ядро", "клетка", "днк", "хроматин", "эукариотический"})
        self.assertNotIn("микросхема", parent)
        self.assertEqual(reason, "genitive_not_supported")

    def test_quantity_sense_not_used_for_body_part(self):
        parent, _conf, _reason = lexicon.pick_parent(
            "голова", {"голова", "прояснить", "разминка"}, {"голова", "прояснить"})
        self.assertNotIn("количество", parent)


class TestCandidateDocuments(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_cand_")
        self.base = os.path.join(self.tmp, "base.json")
        with open(self.base, "w", encoding="utf-8") as fh:
            json.dump({"entities": {"кошка": {"id": 1001, "kind": "entity"},
                                    "животное": {"id": 1002, "kind": "class"}},
                       "synapses": []}, fh, ensure_ascii=False)
        self.store = open_store_for_base(self.base)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _doc_count(self, child, parent):
        rows = self.store.get_candidates(limit=1000)
        row = [r for r in rows
               if r["child"] == child and r["parent"] == parent][0]
        return row["documents"], row

    def test_same_document_does_not_grow(self):
        self.store.add_candidate("кошка", "животное", source="hearst",
                                 provenance={"document": "d1"})
        self.store.add_candidate("кошка", "животное", source="hearst",
                                 provenance={"document": "d1"})
        documents, row = self._doc_count("кошка", "животное")
        self.assertEqual(documents, 1)
        self.assertEqual(row["provenance"]["documents"], ["d1"])

    def test_two_documents_grow(self):
        self.store.add_candidate("кошка", "животное", source="hearst",
                                 provenance={"document": "d1"})
        self.store.add_candidate("кошка", "животное", source="hearst",
                                 provenance={"document": "d2"})
        documents, row = self._doc_count("кошка", "животное")
        self.assertEqual(documents, 2)
        self.assertEqual(sorted(row["provenance"]["documents"]), ["d1", "d2"])


class TestPromotion(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_promote_")
        self.base = os.path.join(self.tmp, "base.json")
        with open(self.base, "w", encoding="utf-8") as fh:
            json.dump({"entities": {
                "кошка": {"id": 1001, "kind": "entity"},
                "животное": {"id": 1002, "kind": "class"},
                "собака": {"id": 1003, "kind": "entity"},
                "зверь": {"id": 1004, "kind": "class"},
            }, "synapses": []}, fh, ensure_ascii=False)
        self.store = open_store_for_base(self.base)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _base(self):
        with open(self.base, encoding="utf-8") as fh:
            return json.load(fh)

    def test_two_documents_promote_parent_and_is_a(self):
        for doc in ("d1", "d2"):
            self.store.add_candidate("кошка", "животное", source="hearst",
                                     provenance={"document": doc})
        stats = promote_candidates(self.store, self.base)
        self.assertEqual(stats["promoted"], 1)
        base = self._base()
        self.assertEqual(base["entities"]["кошка"]["parent"], "животное")
        syns = [s for s in base["synapses"] if s.get("rel") == "IS_A"]
        self.assertTrue(any(int(s["source"]) == 1001 and int(s["target"]) == 1002
                            for s in syns))
        rows = self.store.get_candidates()
        self.assertEqual(rows[0]["status"], "promoted")
        self.assertEqual(rows[0]["provenance"]["promotion_reason"],
                         "independent_documents")

    def test_single_document_stays_quarantine(self):
        self.store.add_candidate("собака", "зверь", source="hearst",
                                 provenance={"document": "d1"})
        stats = promote_candidates(self.store, self.base)
        self.assertEqual(stats["promoted"], 0)
        self.assertNotIn("parent", self._base()["entities"]["собака"])

    def test_gate_blocks_generic_parent(self):
        for doc in ("d1", "d2"):
            self.store.add_candidate("кошка", "часть", source="hearst",
                                     provenance={"document": doc})
        stats = promote_candidates(self.store, self.base)
        self.assertEqual(stats["promoted"], 0)

    def test_promoted_status_not_downgraded(self):
        for doc in ("d1", "d2"):
            self.store.add_candidate("кошка", "животное", source="hearst",
                                     provenance={"document": doc})
        promote_candidates(self.store, self.base)
        self.store.add_candidate("кошка", "животное", source="hearst",
                                 provenance={"document": "d3"})
        rows = self.store.get_candidates()
        self.assertEqual(rows[0]["status"], "promoted")

    def test_dry_run_changes_nothing(self):
        for doc in ("d1", "d2"):
            self.store.add_candidate("кошка", "животное", source="hearst",
                                     provenance={"document": doc})
        stats = promote_candidates(self.store, self.base, dry_run=True)
        self.assertEqual(stats["promoted"], 1)
        self.assertNotIn("parent", self._base()["entities"]["кошка"])
        self.assertEqual(self.store.get_candidates()[0]["status"], "quarantine")


class TestMergePromoteWiring(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_merge_")
        self.base = os.path.join(self.tmp, "base.json")
        self.draft = os.path.join(self.tmp, "draft.json")
        for path in (self.base, self.draft):
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"entities": {}, "synapses": []}, fh,
                          ensure_ascii=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_promote_after_two_documents(self):
        text = "Птицы, такие как воробей и синица, живут рядом."
        for doc in ("d1", "d2"):
            with open(self.draft, "w", encoding="utf-8") as fh:
                json.dump({"entities": {}, "synapses": []}, fh,
                          ensure_ascii=False)
            writer = AmandaWriter(base_path=self.base, draft_path=self.draft)
            TextTeacher(writer=writer).train(text, document_id=doc)
            writer.save()
            meta = merge_learned(base_path=self.base, draft_path=self.draft,
                                 promote=True)
            self.assertIn("promotion", meta)
        with open(self.base, encoding="utf-8") as fh:
            base = json.load(fh)
        self.assertEqual(base["entities"]["воробей"].get("parent"), "птица")
        self.assertTrue(any(s.get("rel") == "IS_A"
                            for s in base.get("synapses", [])))


class TestWiktionaryChain(unittest.TestCase):
    def test_root_infinitive_mode(self):
        defs = {
            "переделать": "сделать заново, по-другому",
            "сделать": "произвести, изготовить",
        }
        with mock.patch.object(lexicon, "wiktionary_description",
                               side_effect=lambda w: defs.get(w, "")):
            self.assertEqual(lexicon.wiktionary_genus("переделать", "root"),
                             "сделать")
            chain = lexicon.wiktionary_chain("переделать", max_depth=2,
                                            mode="root")
            self.assertIn("сделать", chain)

    def test_all_infinitive_mode_is_wider(self):
        defs = {"переделать": "изготовить заново"}
        with mock.patch.object(lexicon, "wiktionary_description",
                               side_effect=lambda w: defs.get(w, "")):
            self.assertEqual(lexicon.wiktionary_genus("переделать", "root"), "")
            self.assertEqual(lexicon.wiktionary_genus("переделать", "all"),
                             "изготовить")

    def test_no_wiktionary_no_chain(self):
        with mock.patch.object(lexicon, "wiktionary_description",
                               return_value=""):
            self.assertEqual(lexicon.wiktionary_chain("переделать"), [])


if __name__ == "__main__":
    unittest.main()
