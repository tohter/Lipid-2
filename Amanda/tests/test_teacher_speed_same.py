#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Скорость не должна менять результат (задание 5, фаза 3).

Ускорение учителя делалось двумя общими правками: кэш разбора морфологии и
пакетное чтение гиперонимов RuWordNet вместо ORM-ленивых запросов. Обе
правки обязаны оставлять кандидатов **побайтно теми же**. Без этой проверки
следующая «оптимизация» может тихо сдвинуть смысл, а тесты этого не заметят.

Тест не меряет время (машина шумит): он сверяет содержимое. Эталон снят на
коде до ускорения и записан ниже.

Запуск:  ../.venv/bin/python -m pytest tests/test_teacher_speed_same.py
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# Эталон кандидатов, снятый ДО ускорения (tools/bench_teacher.py).
# nauka: 30 сущностей, 6 синапсов; climate: 28 сущностей, 0 синапсов.
GOLDEN = {
    "nauka": {"sha256": "45daf263f49a975ccf123d87f02a74d5b892b32fee7578f98a0c84b7dcf5eb2b",
              "entities": 30, "synapses": 6},
    "climate": {"sha256": "ed4466478f5889ef4de65805054251fd1ae97eed1e711973bb5e93aa963c16aa",
                "entities": 28, "synapses": 0},
}


def _first_block(path: str) -> str:
    """Первый абзац файла; для .jsonl — поле text первой записи."""
    with open(path, encoding="utf-8") as fh:
        if path.endswith(".jsonl"):
            for line in fh:
                line = line.strip()
                if line:
                    return json.loads(line).get("text", "")
            return ""
        data = fh.read()
    return (data.split("\n\n")[0].strip() or data.strip())


def _draft_hash(path: str):
    """Хэш содержимого черновика без зависимости от порядка записи."""
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    canon = json.dumps(data, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"))
    return (hashlib.sha256(canon.encode("utf-8")).hexdigest(),
            len(data.get("entities", {})), len(data.get("synapses", [])))


class TeacherResultStableTest(unittest.TestCase):
    """Кандидаты учителя не меняются от ускорений."""

    def setUp(self):
        os.environ["AMANDA_OFFLINE"] = "1"
        import shutil
        from teachers.amanda_writer import AmandaWriter
        from teachers.train_text import TextTeacher
        self.tmp = tempfile.mkdtemp(prefix="teacher_speed_")
        # Копия базы во временный каталог: учитель пишет черновик и открывает
        # Store, а тот создаёт рядом `.db` от JSON. Работать с живой
        # `data/lipid_base.json` нельзя — иначе прогон тестов трогает
        # неприкосновенное (класс K, правило 5 MEMORY).
        self.base = os.path.join(self.tmp, "lipid_base.json")
        shutil.copy(os.path.join(ROOT, "data", "lipid_base.json"), self.base)
        self.writer_cls = AmandaWriter
        self.teacher_cls = TextTeacher

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, label: str, rel: str):
        text = _first_block(os.path.join(ROOT, rel))
        draft = os.path.join(self.tmp, f"{label}.json")
        with open(draft, "w", encoding="utf-8") as fh:
            json.dump({"entities": {}, "synapses": []}, fh, ensure_ascii=False)
        writer = self.writer_cls(base_path=self.base, draft_path=draft)
        self.teacher_cls(writer=writer).train(text, document_id=f"speed_{label}")
        return _draft_hash(draft)

    def test_nauka_unchanged(self):
        """Научный абзац: тот же набор кандидатов и счётчиков."""
        digest, n_ent, n_syn = self._run("nauka", "data/nauka.txt")
        self.assertEqual(digest, GOLDEN["nauka"]["sha256"],
                         "кандидаты nauka изменились — ускорение сдвинуло смысл")
        self.assertEqual(n_ent, GOLDEN["nauka"]["entities"])
        self.assertEqual(n_syn, GOLDEN["nauka"]["synapses"])

    def test_climate_unchanged(self):
        """Корпус climate: тот же набор кандидатов и счётчиков."""
        rel = "data/corpus/pilot.jsonl"
        if not os.path.exists(os.path.join(ROOT, rel)):
            self.skipTest("нет data/corpus/pilot.jsonl (соберите tools/wiki_corpus.py)")
        digest, n_ent, n_syn = self._run("climate", rel)
        self.assertEqual(digest, GOLDEN["climate"]["sha256"],
                         "кандидаты climate изменились — ускорение сдвинуло смысл")
        self.assertEqual(n_ent, GOLDEN["climate"]["entities"])
        self.assertEqual(n_syn, GOLDEN["climate"]["synapses"])

    def test_synsets_of_same_as_orm(self):
        """Пакетное чтение синсетов даёт то же, что ORM (путь-эталон)."""
        from teachers import lexicon
        wn = lexicon._rwn()
        if wn is None:
            self.skipTest("RuWordNet недоступен")
        lemma = "температура"
        bulk = lexicon._synsets_of(lemma)
        if not bulk:
            self.skipTest("нет синсетов для слова замера")
        # сверяем с ORM напрямую: те же id, имена и гиперонимы
        expected = []
        for sense in wn.get_senses(lemma):
            s = sense.synset
            if s and all(s.id != e["id"] for e in expected):
                expected.append({"id": s.id,
                                 "senses": [x.name for x in s.senses],
                                 "hypernyms": [h.title for h in s.hypernyms]})
        got = [{"id": b["id"], "senses": b["senses"], "hypernyms": b["hypernyms"]}
               for b in bulk]
        self.assertEqual(got, expected,
                         "пакетное чтение разошлось с ORM")


if __name__ == "__main__":
    unittest.main()
