#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ЭТАЛОННАЯ БАЗА ТОЛЬКО ЧИТАЕТСЯ: открытие не меняет файл.

Найдено в фазе 1 задания 5. `Store._ensure_schema` при каждом открытии делал
`INSERT OR REPLACE INTO meta (schema_version)` и `commit()`. Даже если версия
не менялась, SQLite переписывал заголовок файла: два байта счётчика изменений.
Следствие — ЛЮБОЙ прогон тестов менял `data/lipid_base.db`, то есть портил
неприкосновенное (класс K), а проверка хэшей кричала «расхождение» после
каждого зелёного прогона.

Тест держит исправление: открытие на чтение не пишет в файл.
"""
import hashlib
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from engine.store import Store, open_store_for_base  # noqa: E402

LIVE_JSON = os.path.join(ROOT, "data", "lipid_base.json")
LIVE_DB = os.path.join(ROOT, "data", "lipid_base.db")


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class ReferenceBaseIsReadOnlyTest(unittest.TestCase):
    @unittest.skipUnless(os.path.exists(LIVE_DB), "нет data/lipid_base.db")
    def test_opening_reference_db_does_not_change_it(self):
        """Открыть и закрыть эталонную базу — файл байт-в-байт тот же."""
        before = _sha(LIVE_DB)
        store = Store(LIVE_DB)
        store.close()
        self.assertEqual(_sha(LIVE_DB), before,
                         "открытие базы переписало файл (schema_version?)")

    @unittest.skipUnless(os.path.exists(LIVE_DB), "нет data/lipid_base.db")
    def test_export_does_not_change_it(self):
        """Чтение всей базы (export_to_json) тоже не меняет файл."""
        before = _sha(LIVE_DB)
        store = Store(LIVE_DB)
        data = store.export_to_json()
        store.close()
        self.assertIn("entities", data)
        self.assertEqual(_sha(LIVE_DB), before,
                         "экспорт переписал эталонную базу")

    @unittest.skipUnless(os.path.exists(LIVE_DB), "нет data/lipid_base.db")
    def test_open_store_for_base_does_not_change_it(self):
        """open_store_for_base с совпавшим хэшем не переимпортирует."""
        before_db = _sha(LIVE_DB)
        before_json = _sha(LIVE_JSON)
        store = open_store_for_base(LIVE_JSON)
        store.close()
        self.assertEqual(_sha(LIVE_DB), before_db, "переимпорт переписал базу")
        self.assertEqual(_sha(LIVE_JSON), before_json, "JSON-эталон изменён")

    def test_schema_version_written_once_on_fresh_base(self):
        """Новая база получает версию схемы; повторное открытие не пишет."""
        from engine.store import SCHEMA_VERSION
        with tempfile.TemporaryDirectory(prefix="amanda_schema_") as tmp:
            base = os.path.join(tmp, "b.json")
            with open(base, "w", encoding="utf-8") as f:
                f.write('{"entities": {}, "synapses": []}')
            store = open_store_for_base(base)
            store.close()
            db = os.path.join(tmp, "b.db")
            self.assertTrue(os.path.exists(db))
            version = Store(db).meta_get("schema_version", None)
            self.assertEqual(int(version), int(SCHEMA_VERSION))
            first = _sha(db)
            Store(db).close()
            self.assertEqual(_sha(db), first,
                             "повторное открытие переписало базу")


if __name__ == "__main__":
    unittest.main()
