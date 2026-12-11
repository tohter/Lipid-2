# -*- coding: utf-8 -*-
"""Тесты интеграции верификатора в сон (фаза 6 задания 3).

Проверяют `tools.sleep.verify_candidates`: функция вызывается из `run_sleep`
перед снимком кандидатов, добавляет свидетельства Википедии кандидатам
карантина (ТОЛЬКО добавляет, повышает сон), и тихо пропускается, если
индекса нет.

Чтобы не тянуть 9-ГБ индекс и морфологию, `WikiIndexVerifier` подменяется
заглушкой (mock).
"""
import os
import sys
import tempfile
import shutil
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.store import Store  # noqa: E402


def _make_config(wiki_index_path):
    return {
        "wiki_index_path": wiki_index_path,
        "sleep": {
            "min_documents": 3, "min_patterns": 2,
            "require_causal_marker": True,
            "trusted_min_trust": 0.85,
            "trusted_source_types": ["encyclopedia", "dictionary", "textbook"],
            "definition_patterns": ["definition"],
        },
    }


class FakeVerifier:
    """Заглушка WikiIndexVerifier: выдаёт заранее заданные свидетельства."""

    def __init__(self, index_path, evidences_by_candidate=None):
        self.index_path = index_path
        self.evidences_by_candidate = evidences_by_candidate or {}
        self.closed = False

    def check(self, candidate):
        key = (candidate.get("child"),
               (candidate.get("rel") or "").lower(),
               candidate.get("parent"))
        return list(self.evidences_by_candidate.get(key, []))

    def apply(self, store, edge_id, evidences, doc="ruwiki"):
        edge = store.get_candidate_edge_by_id(edge_id)
        if not evidences or not edge:
            return 0
        added = 0
        for ev in evidences:
            store.add_candidate_edge(
                edge["child"], edge["rel"], edge["parent"],
                polarity=int(edge["polarity"]), world=edge["world"],
                kind=edge.get("kind", "unknown"), status="quarantine",
                source={"document": f"{doc}:{ev.source}", "doc_hash": ev.source,
                        "source_type": "encyclopedia", "pattern": "wiki_lead",
                        "polarity": ev.polarity, "world_hint": ev.world_hint,
                        "confidence": ev.confidence},
                trust=ev.confidence)
            added += 1
        return added

    def close(self):
        self.closed = True


class _Ev:
    def __init__(self, source):
        self.source = source
        self.polarity = 1
        self.confidence = 0.9
        self.world_hint = "fairy"
        self.rel_match = True
        self.source_type = "encyclopedia"
        self.lead = "lead text"


class TestVerifyCandidates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sleep_verify_")
        self.index = os.path.join(self.tmp, "index.sqlite")
        # пустой файл индекса, чтобы os.path.exists вернул True
        open(self.index, "w").close()
        self.store = Store(os.path.join(self.tmp, "store.sqlite"))

    def tearDown(self):
        try:
            self.store.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def _patch(self, evidences_by_candidate):
        import tools.sleep as sleep_mod
        self._old_verifier = None
        # подменяем класс в модуле tools.wiki_verifier
        import importlib
        ver = importlib.import_module("tools.wiki_verifier")
        self._old_cls = ver.WikiIndexVerifier
        ver.WikiIndexVerifier = lambda path: FakeVerifier(
            path, evidences_by_candidate)
        # sleep_mod импортирует лениво; уберём кэш модуля, чтобы взял новую
        if "tools.wiki_verifier" in sys.modules:
            sys.modules["tools.wiki_verifier"] = ver
        return sleep_mod

    def _unpatch(self):
        import importlib
        ver = importlib.import_module("tools.wiki_verifier")
        ver.WikiIndexVerifier = self._old_cls

    def test_adds_evidence_when_index_found(self):
        edge_id = self.store.add_candidate_edge(
            "ведьма", "CAN_DO", "метла",
            polarity=1, world="fairy", kind="generic", status="quarantine",
            source={"document": "doc1", "pattern": "p1",
                    "source_type": "web", "confidence": 0.3})
        before = self.store.get_candidate_edge_by_id(edge_id)
        self.assertEqual(before["n_documents"], 1)

        sleep_mod = self._patch({
            ("ведьма", "can_do", "метла"): [_Ev("Ведьма")]})
        try:
            added = sleep_mod.verify_candidates(self.store, _make_config(self.index))
        finally:
            self._unpatch()
        self.assertEqual(added, 1)

        after = self.store.get_candidate_edge_by_id(edge_id)
        self.assertEqual(after["n_documents"], 2)
        types = [s.get("source_type") for s in after["sources"]]
        self.assertIn("encyclopedia", types)

    def test_no_index_skips_quietly(self):
        # индекс отсутствует -> verify_candidates возвращает 0, не падает
        sleep_mod = self._patch({})
        try:
            cfg = _make_config(os.path.join(self.tmp, "none.sqlite"))
            added = sleep_mod.verify_candidates(self.store, cfg)
        finally:
            self._unpatch()
        self.assertEqual(added, 0)


if __name__ == "__main__":
    unittest.main()
