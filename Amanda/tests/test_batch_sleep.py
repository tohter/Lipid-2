# -*- coding: utf-8 -*-
"""§27 п.4: батч-сон по корпусу — повтор в независимом свидетельстве.

Повтор той же связи в другом предложении/документе поднимает evidence и
считается свидетельством `repeat`; копия того же предложения — нет.
"""
import sys

ROOT = "/home/tohter/LipidQwen/Amanda"
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def test_quarantine_repeat_counts_only_independent_witness():
    from engine import trust
    base = {"entities": {}, "synapses": [], "quarantine": []}
    edge = {"source": 1, "target": 2, "rel": "DECREASES",
            "confidence": 0.4, "sentence_hash": "aaa"}
    assert trust.quarantine_add(base, dict(edge)) is True
    item = base["quarantine"][0]
    assert item["evidence"] == 1
    # та же фраза (тот же хэш предложения) — не новое свидетельство
    assert trust.quarantine_add(base, dict(edge)) is False
    assert item["evidence"] == 1
    assert item["witnesses"] == ["h:aaa"]
    # другое предложение — независимое свидетельство, repeat
    other = dict(edge, sentence_hash="bbb")
    assert trust.quarantine_add(base, other) is False
    assert item["evidence"] == 2
    assert "repeat" in item["checks"]
    assert item["witnesses"] == ["h:aaa", "h:bbb"]
    # ещё одна копия первого — evidence не растёт
    assert trust.quarantine_add(base, dict(edge)) is False
    assert item["evidence"] == 2


def test_batch_sleep_collects_repeat_across_documents(tmp_path):
    from tools.batch_sleep import run_batch
    records = [
        {"id": "doc0", "source_type": "encyclopedia",
         "text": "Терять доверие опасно. Человек может терять доверие друга."},
        {"id": "doc1", "source_type": "encyclopedia",
         "text": "Друзья перестают доверять после обмана. "
                 "Терять доверие больно."},
        {"id": "doc2", "source_type": "encyclopedia",
         "text": "Терять доверие опасно. Человек может терять доверие друга."},
    ]
    out = tmp_path / "batch_base.json"
    stats = run_batch(records, str(out), use_wiki=False, log=lambda *a, **k: None)
    assert stats["documents"] == 3
    assert stats["quarantine"] > 0
    base = __import__("json").loads(out.read_text(encoding="utf-8"))
    repeated = [q for q in base["quarantine"]
                if int(q.get("evidence", 1)) >= 2]
    assert repeated, "повтор связи в разных текстах должен дать evidence>=2"
    for q in repeated:
        assert "repeat" in (q.get("checks") or [])
        assert len(q.get("witnesses") or []) >= 2
    # третья запись — копия первой, она не должна добавлять свидетельство
    assert all(len(q["witnesses"]) == len(set(q["witnesses"]))
               for q in repeated)
    assert stats["sleep"]["confirmed"] >= len(repeated)
