#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""СОН (Задание 3, фаза 4): чистые правила без текста и без сети.

Тест держит то, ради чего сон вообще существует, — что он НЕ ВЫДУМЫВАЕТ:
каждое правило проверяется на минимальном примере, а не только на эталоне.
Эталон `sleep_gold` проверяется отдельно в `test_sleep_gold.py`, и если он
зелёный, а здесь красный, значит правило совпало с эталоном случайно.

Проверяется:
  * независимость по `doc_hash`: копии одного текста — один документ;
  * доверие как шумное ИЛИ: `1 − Π(1 − вес×уверенность)`, повторы не копятся;
  * спор полярности: более доверенная сторона решает, при равенстве — `held`;
  * метафора: агент вне класса известных агентов уходит в `figurative`,
    но только если в базе есть с чем сравнивать;
  * обобщение по аналогии: `≥ k` членов класса дают кандидата на класс с
    флагами `by_analogy`/`derived` и модальностью `may`, а не факт;
  * затухание: одиночное свидетельство старше TTL уходит в `rejected`;
  * правила повышения: A (много свидетельств) и F (доверенное определение);
  * идемпотентность: второй прогон не меняет ни одного статуса;
  * пороги живут в данных, а не в коде.
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from engine.store import open_store_for_base  # noqa: E402
from engine import router as route_module  # noqa: E402
import sleep as sleep_module  # noqa: E402

CONFIG = route_module.load_config()


def source(document="d1", digest="h1", source_type="encyclopedia",
           pattern="definition", confidence=0.9, polarity=1,
           causal=False, age_days=1):
    """Свидетельство в том виде, в каком его кладёт учитель."""
    return {"document": document, "doc_hash": digest,
            "source_type": source_type, "pattern": pattern,
            "confidence": confidence, "polarity": polarity,
            "causal_marker": causal, "age_days": age_days}


class TestIndependence(unittest.TestCase):
    """Независимость — по тексту, а не по числу записей."""

    def test_copies_of_one_text_count_once(self):
        copies = [source(document=f"copy{i}", digest="same-hash")
                  for i in range(5)]
        self.assertEqual(sleep_module.independent_documents(copies), 1)

    def test_different_texts_count_separately(self):
        distinct = [source(document=f"d{i}", digest=f"h{i}") for i in range(3)]
        self.assertEqual(sleep_module.independent_documents(distinct), 3)

    def test_falls_back_to_document_name(self):
        without_hash = [{"document": f"d{i}"} for i in range(4)]
        self.assertEqual(sleep_module.independent_documents(without_hash), 4)

    def test_nothing_is_zero(self):
        self.assertEqual(sleep_module.independent_documents([]), 0)
        self.assertEqual(sleep_module.independent_documents(None), 0)

    def test_distinct_patterns_ignores_blanks(self):
        items = [source(pattern="definition"), source(pattern="definition"),
                 source(pattern="")]
        self.assertEqual(sleep_module.distinct_patterns(items), 1)


class TestTrust(unittest.TestCase):
    """Шумное ИЛИ: свидетельства складываются, но копии не копятся."""

    def test_single_evidence_is_weight_times_confidence(self):
        weight = route_module.source_weight("encyclopedia", CONFIG)
        trust = sleep_module.union_trust([source(confidence=0.5)], CONFIG)
        self.assertAlmostEqual(trust, weight * 0.5, places=6)

    def test_second_independent_evidence_raises_trust(self):
        one = sleep_module.union_trust([source(digest="h1")], CONFIG)
        two = sleep_module.union_trust(
            [source(digest="h1"), source(document="d2", digest="h2")], CONFIG)
        self.assertGreater(two, one)

    def test_copies_do_not_raise_trust(self):
        one = sleep_module.union_trust([source(digest="h1")], CONFIG)
        copies = sleep_module.union_trust(
            [source(document=f"d{i}", digest="h1") for i in range(5)], CONFIG)
        self.assertAlmostEqual(one, copies, places=6)

    def test_trust_never_exceeds_one(self):
        many = [source(document=f"d{i}", digest=f"h{i}", confidence=1.0)
                for i in range(20)]
        self.assertLessEqual(sleep_module.union_trust(many, CONFIG), 1.0)

    def test_trust_is_between_zero_and_one(self):
        self.assertGreaterEqual(sleep_module.union_trust([], CONFIG), 0.0)


class TestPolarityConflict(unittest.TestCase):
    """Спор полярности: решает доверие, при близком — ничья в `held`."""

    def test_groups_split_by_sign(self):
        edges = [{"id": 1, "child": "a", "rel": "R", "parent": "b",
                  "world": "real", "polarity": 1},
                 {"id": 2, "child": "a", "rel": "R", "parent": "b",
                  "world": "real", "polarity": -1}]
        groups = sleep_module.polarity_groups(edges)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(list(groups.values())[0]), 2)

    def test_stronger_side_wins_and_weak_goes_held(self):
        edges = [
            {"id": 1, "child": "a", "rel": "R", "parent": "b",
             "world": "real", "polarity": 1,
             "sources": [source(source_type="encyclopedia")]},
            {"id": 2, "child": "a", "rel": "R", "parent": "b",
             "world": "real", "polarity": -1,
             "sources": [source(source_type="forum", confidence=0.2)]},
        ]
        stats = {}
        decided = sleep_module.resolve_conflicts(edges, CONFIG, stats)
        self.assertEqual(decided.get(1), None)
        self.assertEqual(decided.get(2), sleep_module.STATUS_HELD)

    def test_close_trust_holds_both_sides(self):
        edges = [
            {"id": 1, "child": "a", "rel": "R", "parent": "b",
             "world": "real", "polarity": 1,
             "sources": [source(digest="h1")]},
            {"id": 2, "child": "a", "rel": "R", "parent": "b",
             "world": "real", "polarity": -1,
             "sources": [source(document="d2", digest="h2")]},
        ]
        decided = sleep_module.resolve_conflicts(edges, CONFIG, {})
        self.assertEqual(decided.get(1), sleep_module.STATUS_HELD)
        self.assertEqual(decided.get(2), sleep_module.STATUS_HELD)

    def test_no_conflict_no_decision(self):
        edges = [{"id": 1, "child": "a", "rel": "R", "parent": "b",
                  "world": "real", "polarity": 1,
                  "sources": [source()]}]
        self.assertEqual(sleep_module.resolve_conflicts(edges, CONFIG, {}), {})


class TestFigurative(unittest.TestCase):
    """Метафора: агент вне класса умеющих, но только когда есть с чем сравнить."""

    FACTS = [
        {"src": "нож", "rel": "CAN_DO", "dst": "резать", "trust": 0.95},
        {"src": "пила", "rel": "CAN_DO", "dst": "резать", "trust": 0.95},
        {"src": "нож", "rel": "IS_A", "dst": "инструмент", "trust": 0.99},
        {"src": "пила", "rel": "IS_A", "dst": "инструмент", "trust": 0.99},
        {"src": "слово", "rel": "IS_A", "dst": "единица речи", "trust": 0.95},
    ]

    def test_outsider_agent_is_figurative(self):
        edge = {"child": "слово", "rel": "CAN_DO", "parent": "резать"}
        self.assertTrue(sleep_module.violates_types(edge, self.FACTS))

    def test_known_agent_is_not_figurative(self):
        edge = {"child": "нож", "rel": "CAN_DO", "parent": "резать"}
        self.assertFalse(sleep_module.violates_types(edge, self.FACTS))

    def test_member_of_known_class_is_not_figurative(self):
        facts = self.FACTS + [{"src": "скальпель", "rel": "IS_A",
                               "dst": "инструмент", "trust": 0.9}]
        edge = {"child": "скальпель", "rel": "CAN_DO", "parent": "резать"}
        self.assertFalse(sleep_module.violates_types(edge, facts))

    def test_no_precedent_means_no_verdict(self):
        edge = {"child": "кто-то", "rel": "CAN_DO", "parent": "небывалое"}
        self.assertFalse(sleep_module.violates_types(edge, self.FACTS))

    def test_known_classes_reads_only_is_a(self):
        self.assertEqual(sleep_module.known_classes(self.FACTS, "нож"),
                         {"инструмент"})

    def test_agents_that_can_reads_only_matching_relation(self):
        self.assertEqual(
            sleep_module.agents_that_can(self.FACTS, "CAN_DO", "резать"),
            {"нож", "пила"})


class TestAnalogy(unittest.TestCase):
    """Обобщение по аналогии рождает гипотезу, а не факт."""

    FACTS = [
        {"src": "щука", "rel": "IS_A", "dst": "рыба", "trust": 0.99},
        {"src": "судак", "rel": "IS_A", "dst": "рыба", "trust": 0.99},
        {"src": "окунь", "rel": "IS_A", "dst": "рыба", "trust": 0.99},
        {"src": "щука", "rel": "HAS_PART", "dst": "пузырь", "trust": 1.0},
        {"src": "судак", "rel": "HAS_PART", "dst": "пузырь", "trust": 1.0},
        {"src": "окунь", "rel": "HAS_PART", "dst": "пузырь", "trust": 1.0},
    ]

    def test_three_members_give_class_candidate(self):
        made = sleep_module.by_analogy(self.FACTS, {}, CONFIG)
        keys = {(m["child"], m["rel"], m["parent"]) for m in made}
        self.assertIn(("рыба", "HAS_PART", "пузырь"), keys)

    def test_two_members_are_not_enough(self):
        thin = [f for f in self.FACTS
                if not (f["src"] == "окунь" and f["rel"] == "HAS_PART")]
        made = sleep_module.by_analogy(thin, {}, CONFIG)
        keys = {(m["child"], m["rel"], m["parent"]) for m in made}
        self.assertNotIn(("рыба", "HAS_PART", "пузырь"), keys)

    def test_class_is_not_its_own_member(self):
        made = sleep_module.by_analogy(self.FACTS, {}, CONFIG)
        keys = {(m["child"], m["rel"], m["parent"]) for m in made}
        self.assertNotIn(("рыба", "IS_A", "рыба"), keys)

    def test_existing_class_fact_is_not_generalised_again(self):
        facts = self.FACTS + [{"src": "рыба", "rel": "HAS_PART",
                               "dst": "пузырь", "trust": 1.0}]
        made = sleep_module.by_analogy(facts, {}, CONFIG)
        keys = {(m["child"], m["rel"], m["parent"]) for m in made}
        self.assertNotIn(("рыба", "HAS_PART", "пузырь"), keys)


class TestStaleness(unittest.TestCase):
    """Затухание: старое одиночное свидетельство не живёт вечно."""

    def test_old_single_evidence_is_stale(self):
        edge = {"sources": [source(age_days=365)],
                "n_documents": 1, "n_patterns": 1}
        self.assertTrue(sleep_module.is_stale(edge, CONFIG))

    def test_fresh_single_evidence_is_not_stale(self):
        edge = {"sources": [source(age_days=1)],
                "n_documents": 1, "n_patterns": 1}
        self.assertFalse(sleep_module.is_stale(edge, CONFIG))

    def test_confirmed_evidence_does_not_decay(self):
        edge = {"sources": [source(age_days=3650)],
                "n_documents": 3, "n_patterns": 2}
        self.assertFalse(sleep_module.is_stale(edge, CONFIG))

    def test_age_is_taken_from_youngest_evidence(self):
        edge = {"sources": [source(age_days=400), source(digest="h2",
                                                         age_days=5)]}
        self.assertEqual(sleep_module.edge_age_days(edge), 5)

    def test_no_age_means_no_verdict(self):
        self.assertFalse(sleep_module.is_stale({"sources": [],
                                                "n_documents": 1,
                                                "n_patterns": 1}, CONFIG))


class TestPromotion(unittest.TestCase):
    """Правила A и F — и то, что в карантине остаётся."""

    def edge(self, sources, docs, patterns):
        return {"sources": sources, "n_documents": docs,
                "n_patterns": patterns, "polarity": 1, "child": "a",
                "rel": "decreases", "parent": "b", "trust": 0.5}

    def test_multi_evidence_promotes(self):
        items = [source(document=f"d{i}", digest=f"h{i}",
                        pattern=f"p{i}", causal=True) for i in range(3)]
        ok, reason = sleep_module.promotable(
            self.edge(items, 3, 3), [], CONFIG)
        self.assertTrue(ok)
        self.assertEqual(reason, "multi_evidence")

    def test_copies_do_not_promote(self):
        # Проза, иначе сработал бы путь F (доверенное определение) и копии
        # прошли бы «по доверию источника», а не по числу свидетельств.
        items = [source(document=f"d{i}", digest="same", causal=True,
                        source_type="fiction", confidence=0.5)
                 for i in range(5)]
        ok, _ = sleep_module.promotable(self.edge(items, 1, 1), [], CONFIG)
        self.assertFalse(ok)

    def test_trusted_definition_promotes_once(self):
        items = [source(source_type="encyclopedia", pattern="definition",
                        confidence=0.9)]
        ok, reason = sleep_module.promotable(self.edge(items, 1, 1), [], CONFIG)
        self.assertTrue(ok)
        self.assertEqual(reason, "trusted_definition")

    def test_weak_trusted_definition_does_not_promote(self):
        items = [source(source_type="encyclopedia", pattern="definition",
                        confidence=0.1)]
        ok, _ = sleep_module.promotable(self.edge(items, 1, 1), [], CONFIG)
        self.assertFalse(ok)

    def test_prose_definition_does_not_promote(self):
        items = [source(source_type="fiction",
                        pattern="definition_in_dialogue", confidence=0.6)]
        ok, _ = sleep_module.promotable(self.edge(items, 1, 1), [], CONFIG)
        self.assertFalse(ok)

    def test_episode_without_causal_marker_does_not_promote(self):
        items = [source(document=f"d{i}", digest=f"h{i}",
                        pattern=f"p{i}", causal=False) for i in range(3)]
        ok, _ = sleep_module.promotable(self.edge(items, 3, 3), [], CONFIG)
        self.assertFalse(ok)


class TestConflictWithBase(unittest.TestCase):
    """Спор с надёжной записью базы — удержать, базу не менять."""

    def test_opposite_polarity_conflicts(self):
        facts = [{"src": "лёд", "rel": "HAS_PROPERTY", "dst": "твёрдый"}]
        edge = {"child": "лёд", "rel": "HAS_PROPERTY", "parent": "твёрдый",
                "polarity": -1, "trust": 0.3}
        self.assertTrue(sleep_module.conflicts_with_base(edge, facts))

    def test_other_class_of_trusted_base_conflicts(self):
        facts = [{"src": "кит", "rel": "IS_A", "dst": "млекопитающее",
                  "trust": 0.99}]
        edge = {"child": "кит", "rel": "IS_A", "parent": "рыба",
                "polarity": 1, "trust": 0.4}
        self.assertTrue(sleep_module.conflicts_with_base(edge, facts))

    def test_agreeing_evidence_does_not_conflict(self):
        facts = [{"src": "лёд", "rel": "HAS_PROPERTY", "dst": "твёрдый"}]
        edge = {"child": "лёд", "rel": "HAS_PROPERTY", "parent": "твёрдый",
                "polarity": 1, "trust": 0.9}
        self.assertFalse(sleep_module.conflicts_with_base(edge, facts))


class TestSleepOnStore(unittest.TestCase):
    """Сквозные свойства на настоящем хранилище: статусы и идемпотентность."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="test_sleep_")
        base = Path(self.tmp) / "base.json"
        shutil.copy(ROOT / "data" / "lipid_base.json", base)
        self.store = open_store_for_base(str(base))

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def add(self, child, rel, parent, sources, **kwargs):
        """Завести связь в карантине как это делает учитель."""
        for item in sources:
            self.store.add_candidate_edge(child, rel, parent, source=item,
                                          status="quarantine", **kwargs)

    def rows(self):
        """Ключ связи в нижнем регистре: хранилище нормализует `rel`."""
        return {(r["child"], str(r["rel"]).upper(), r["parent"]): r.get("status")
                for r in self.store.get_candidate_edges(None, 100000)}

    def test_strong_evidence_promotes_and_weak_stays(self):
        strong = [source(document=f"d{i}", digest=f"h{i}",
                         source_type="encyclopedia", pattern=f"p{i}",
                         causal=True) for i in range(3)]
        weak = [source(document="w1", digest="wh1", source_type="forum",
                       pattern="x", confidence=0.2)]
        self.add("альфа", "decreases", "бета", strong)
        self.add("гамма", "decreases", "дельта", weak)
        sleep_module.run_sleep(self.store, base_before=[])
        rows = self.rows()
        self.assertEqual(rows[("альфа", "DECREASES", "бета")], "promoted")
        self.assertEqual(rows[("гамма", "DECREASES", "дельта")], "quarantine")

    def test_second_run_changes_nothing(self):
        strong = [source(document=f"d{i}", digest=f"h{i}",
                         source_type="encyclopedia", pattern=f"p{i}",
                         causal=True) for i in range(3)]
        self.add("альфа", "decreases", "бета", strong)
        sleep_module.run_sleep(self.store, base_before=[])
        first = self.rows()
        sleep_module.run_sleep(self.store, base_before=[])
        self.assertEqual(first, self.rows())

    def test_dry_run_changes_nothing(self):
        strong = [source(document=f"d{i}", digest=f"h{i}",
                         source_type="encyclopedia", pattern=f"p{i}",
                         causal=True) for i in range(3)]
        self.add("альфа", "decreases", "бета", strong)
        before = self.rows()
        sleep_module.run_sleep(self.store, base_before=[], dry_run=True)
        self.assertEqual(before, self.rows())

    def test_metaphor_goes_figurative_not_promoted(self):
        facts = [{"src": "нож", "rel": "CAN_DO", "dst": "резать", "trust": 0.95},
                 {"src": "пила", "rel": "CAN_DO", "dst": "резать", "trust": 0.95}]
        items = [source(document=f"d{i}", digest=f"h{i}",
                        source_type="fiction", pattern=f"p{i}",
                        confidence=0.5) for i in range(3)]
        self.add("слово", "CAN_DO", "резать", items)
        sleep_module.run_sleep(self.store, base_before=facts)
        self.assertEqual(self.rows()[("слово", "CAN_DO", "резать")],
                         "figurative")

    def test_stale_evidence_is_rejected_with_tombstone(self):
        items = [source(age_days=3000, source_type="forum", confidence=0.3)]
        self.add("старое", "decreases", "забытое", items)
        sleep_module.run_sleep(self.store, base_before=[])
        self.assertEqual(self.rows()[("старое", "DECREASES", "забытое")],
                         "rejected")

    def test_analogy_row_is_hypothesis(self):
        facts = [{"src": "щука", "rel": "IS_A", "dst": "рыба"},
                 {"src": "судак", "rel": "IS_A", "dst": "рыба"},
                 {"src": "окунь", "rel": "IS_A", "dst": "рыба"},
                 {"src": "щука", "rel": "HAS_PART", "dst": "пузырь"},
                 {"src": "судак", "rel": "HAS_PART", "dst": "пузырь"},
                 {"src": "окунь", "rel": "HAS_PART", "dst": "пузырь"}]
        sleep_module.run_sleep(self.store, base_before=facts)
        found = [r for r in self.store.get_candidate_edges(None, 100000)
                 if (r["child"], str(r["rel"]).upper(), r["parent"])
                 == ("рыба", "HAS_PART", "пузырь")]
        self.assertTrue(found, "обобщение на класс не создано")
        self.assertTrue(found[0]["derived"])
        self.assertTrue(found[0]["by_analogy"])
        self.assertEqual(found[0]["modality"], "may")
        self.assertNotEqual(found[0]["status"], "promoted")

    def test_empty_quarantine_is_not_an_error(self):
        report = sleep_module.run_sleep(self.store, base_before=[])
        self.assertEqual(report["total"], 0)


class TestDataDriven(unittest.TestCase):
    """Пороги сна живут в данных: движок ничего не знает наизусть."""

    def test_thresholds_are_in_config(self):
        settings = CONFIG.get("sleep") or {}
        for key in ("min_documents", "min_patterns", "trusted_min_trust",
                    "ttl_days", "conflict_margin", "analogy_min_members"):
            self.assertIn(key, settings, f"нет порога {key} в sleep_config")

    def test_hardcoded_thresholds_are_not_in_code(self):
        text = (ROOT / "tools" / "sleep.py").read_text(encoding="utf-8")
        code = "\n".join(line for line in text.splitlines()
                         if not line.strip().startswith("#"))
        for literal in ("0.85", "180", "0.15"):
            self.assertNotIn(literal, code.split('"""')[-1],
                             f"литерал {literal} зашит в код сна")

    def test_config_is_json_readable(self):
        path = ROOT / "data" / "sleep_config.json"
        with open(path, encoding="utf-8") as handle:
            loaded = json.load(handle)
        self.assertIn("sleep", loaded)


if __name__ == "__main__":
    unittest.main()
