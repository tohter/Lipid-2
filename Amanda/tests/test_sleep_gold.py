#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ЭТАЛОН СНА: прогонщик фазы 1 читает эталон и работает офлайн.

Зачем. `tools/run_sleep_gold.py` станет измерителем для фаз 4 и 6. Если он
сам сломан, «нулевые метрики» ничего не доказывают: нельзя отличить «сна ещё
нет» от «прогонщик не смог прочитать кейс». Тест сверяет:

  1. Эталон `tests/heldout/sleep_gold.json` читается и покрывает категории A–J.
  2. Загрузка свидетельств в `Store` не теряет ни одного документа: число
     независимых документов считается по `doc_hash`, а не по id.
  3. `base_before` действительно попадает в базу, а `base_fingerprint`
     это видит.
  4. Прогон уровня `candidate` даёт ожидаемую базовую линию: сна нет →
     повышений нет, ложных знаний в базе нет.
  5. Копипаста (пять документов с одним `doc_hash`) считается одним.

Тест не запускает тяжёлых прогонов учителя: только уровень `candidate`.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

GOLD = ROOT / "tests" / "heldout" / "sleep_gold.json"
# Запасной экземпляр был New_Task/Task3/sleep_gold.json — удалён в фазе 2
# задания 5 как побайтный дубль GOLD (А12). Путь оставлен на случай,
# если Виктор снова положит материал в docs/tasks/Task3/.
GOLD_FALLBACK = ROOT / "docs" / "tasks" / "Task3" / "sleep_gold.json"


def _gold_path():
    """Путь к эталону сна: сначала tests/heldout, затем материал Виктора."""
    return GOLD if GOLD.exists() else GOLD_FALLBACK


def _load_gold():
    path = _gold_path()
    if not path.exists():
        raise unittest.SkipTest("эталон сна sleep_gold.json ещё не поставлен")
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


class SleepGoldTest(unittest.TestCase):
    """Эталон сна читается, покрывает категории и даёт верную базу."""

    def setUp(self):
        self.gold = _load_gold()
        self.tmp = tempfile.mkdtemp(prefix="sleep_gold_test_")
        self.base = os.path.join(self.tmp, "lipid_base.json")
        shutil.copy(ROOT / "data" / "lipid_base.json", self.base)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_gold_covers_all_categories(self):
        """Категории A–J и оба сплита присутствуют в эталоне."""
        cases = self.gold.get("candidate_cases") or []
        self.assertTrue(cases, "в эталоне нет candidate_cases")
        cats = {c.get("category") for c in cases}
        self.assertEqual(set("ABCDEFGHIJ"), cats,
                         f"категории эталона: {sorted(cats)}")
        splits = {c.get("split") for c in cases}
        self.assertEqual({"dev", "test"}, splits,
                         f"сплиты эталона: {sorted(splits)}")
        for case in cases:
            self.assertIn("id", case)
            self.assertIn("expect", case)
            self.assertIn("evidence", case)

    def test_documents_counted_by_doc_hash(self):
        """Пять документов с одним doc_hash — это ОДИН независимый документ."""
        from engine.store import open_store_for_base
        from run_sleep_gold import (actual_status, load_gold_into_store,
                                    _independent_docs)
        case = next(c for c in self.gold["candidate_cases"]
                    if c.get("id") == "G01")
        store = open_store_for_base(self.base)
        load_gold_into_store(store, case)
        rows = store.get_candidate_edges(None, 1000)
        self.assertEqual(_independent_docs(rows), 1,
                         "копипаста посчитана как несколько документов")
        actual = actual_status(store, case, [])
        self.assertNotEqual(actual["status"], "promoted",
                            "копипаста не должна повышать кандидата")

    def test_base_before_lands_in_base(self):
        """`base_before` попадает в базу и виден снимку связей."""
        from engine.store import open_store_for_base
        from run_sleep_gold import (base_fingerprint, load_base_before,
                                    load_gold_into_store)
        case = next(c for c in self.gold["candidate_cases"]
                    if c.get("id") == "J01")
        store = open_store_for_base(self.base)
        load_gold_into_store(store, case)
        triples = load_base_before(store, case)
        self.assertTrue(triples, "base_before не загрузился")
        snap = base_fingerprint(store, triples)
        self.assertEqual(snap, [(t[0], t[1], t[2], int(round(t[4] * 255)))
                                for t in triples],
                         "снимок базы не совпадает с тем, что положили")

    def test_candidate_level_baseline(self):
        """Кейсы сна проходят целиком: ни ложных знаний, ни промахов на dev.

        До фазы 4 этот тест требовал «повышений нет» — так выглядела базовая
        линия при отсутствии сна. Планка не снижена, а поднята: теперь
        прогонщик обязан пройти эталон, и один ложный факт в базе валит тест.
        """
        from run_sleep_gold import run_candidate_level, make_sandbox, go_offline
        root = make_sandbox(str(ROOT))
        old_cwd = os.getcwd()
        sys.path.insert(0, root)
        try:
            os.chdir(root)
            go_offline(root)
            cases = self.gold["candidate_cases"]
            block = run_candidate_level(root, cases)
        finally:
            os.chdir(old_cwd)
            with __import__("contextlib").suppress(ValueError):
                sys.path.remove(root)
            shutil.rmtree(os.path.dirname(root), ignore_errors=True)

        failed = [(c["id"], c["fails"]) for c in block["cases"] if not c["passed"]]
        self.assertEqual(failed, [], "кейсы эталона сна не пройдены")
        dev = [c for c in block["cases"] if c.get("split") == "dev"]
        dev_failed = [c["id"] for c in dev if not c["passed"]]
        self.assertEqual(dev_failed, [], "подгонка под dev-сплит не сошлась")
        # Ни один запрет на повышение не нарушен и ни одна база не поехала.
        for case in block["cases"]:
            if case["base_before"] != case["base_after"]:
                self.assertFalse((case["expect"] or {}).get("base_unchanged"),
                                 f"{case['id']}: база изменилась, а не должна")
        # Идемпотентность — обязательное свойство сна.
        not_idempotent = [c["id"] for c in block["cases"] if not c["idempotent"]]
        self.assertEqual(not_idempotent, [], "сон не идемпотентен")

    def test_sleep_absence_is_reported(self):
        """Отсутствие сна не скрывается: прогонщик говорит причину."""
        from run_sleep_gold import run_sleep
        result = run_sleep(str(ROOT), dry_run=True)
        if result["available"]:
            self.assertIn("seconds", result)
        else:
            self.assertIn("reason", result)
            self.assertIn("sleep.py", result["reason"])


class RelationsAliasTest(unittest.TestCase):
    """Алиас `CAN_DO` ведёт к тому же отношению, что `REL_CAN_DO`."""

    def test_can_do_alias(self):
        from engine.relations import REGISTRY
        self.assertIsNotNone(REGISTRY.get_by_name("CAN_DO"))
        self.assertEqual(REGISTRY.get_id("CAN_DO"), REGISTRY.get_id("REL_CAN_DO"))
        self.assertEqual(REGISTRY.get_by_name("CAN_DO").name, "REL_CAN_DO")

    def test_unknown_alias_rejected(self):
        from engine.relations import REGISTRY
        with self.assertRaises(ValueError):
            REGISTRY.add_alias("NO_SUCH", "NO_SUCH_RELATION")


if __name__ == "__main__":
    unittest.main()
