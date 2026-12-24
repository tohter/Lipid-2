#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""БАТЧ-СОН ПО КОРПУСУ (§27 п.4).

Один текст даёт одиночное наблюдение: сомнительная связь лежит в карантине.
Корпус даёт повтор в НЕЗАВИСИМОМ свидетельстве (другое предложение того же
смысла) — это свидетельство `repeat` (evidence >= 2), и сон может поднять
доверие и перенести связь в граф.

Что делает инструмент:
  1. Читает корпус: JSONL (поля text/title/doc_hash/source_type) или набор
     текстовых файлов.
  2. Гонит каждый документ через учителя в ОБЩИЙ черновик; у каждого
     документа свой `document_id`, поэтому повторы копий одного предложения
     не считаются независимыми (см. engine.trust.witness_key).
  3. Сливает черновик в --out (новая база; основная не трогается).
  4. Запускает engine.sleep.run: repeat/wiki/rwn/… поднимают доверие,
     прошедшие порог уходят в synapses.

Запуск:
  python tools/batch_sleep.py --corpus textbooks/corpus_pilot/pilot.jsonl --limit 20 \\
         --out /tmp/opencode/batch_base.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from typing import Dict, List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("AMANDA_OFFLINE", "1")


def _empty_base() -> Dict:
    return {"entities": {}, "synapses": [], "quarantine": []}


def load_corpus(path: str, limit: Optional[int] = None) -> List[Dict]:
    """Записи JSONL-корпуса (text + идентификатор документа)."""
    records: List[Dict] = []
    with open(path, encoding="utf-8") as handle:
        for i, line in enumerate(handle):
            line = line.strip()
            if not line:
                continue
            item = json.loads(line)
            text = (item.get("text") or "").strip()
            if not text:
                continue
            item["id"] = (item.get("title") or item.get("doc_hash")
                          or item.get("doc") or f"doc-{i}")
            records.append(item)
            if limit and len(records) >= limit:
                break
    return records


def load_texts(paths: List[str], limit: Optional[int] = None) -> List[Dict]:
    """Записи из текстовых файлов (один файл = один независимый документ)."""
    records: List[Dict] = []
    for path in paths:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        if not text.strip():
            continue
        records.append({"id": os.path.basename(path), "text": text})
        if limit and len(records) >= limit:
            break
    return records


def run_batch(records: List[Dict], out_path: str, *,
              use_sleep: bool = True, use_wiki: bool = True,
              online: bool = False, ask_user: bool = True,
              source_type: Optional[str] = None,
              log=print) -> Dict:
    """Прогнать корпус через учителя в новую базу и (опционально) сон."""
    from engine import sleep as sleep_module
    from teachers.amanda_writer import AmandaWriter, merge_learned
    from teachers.train_text import TextTeacher

    out_path = os.path.abspath(out_path)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(_empty_base(), handle, ensure_ascii=False)
    draft_path = out_path + ".draft"
    with open(draft_path, "w", encoding="utf-8") as handle:
        json.dump(_empty_base(), handle, ensure_ascii=False)

    writer = AmandaWriter(base_path=out_path, draft_path=draft_path)
    teacher = TextTeacher(writer=writer)
    stats: Dict = {"documents": 0, "train": {}, "quarantine": 0,
                   "synapses": 0, "promoted": 0}
    for idx, rec in enumerate(records or []):
        text = (rec.get("text") or "").strip()
        if not text:
            continue
        doc_id = str(rec.get("id") or rec.get("title")
                     or rec.get("doc_hash") or rec.get("doc")
                     or f"doc-{idx}")
        if source_type:
            teacher.source_type = source_type
        else:
            teacher.source_type = rec.get("source_type")
        res = teacher.train(text, document_id=doc_id)
        if isinstance(res, dict):
            for k, v in res.items():
                if isinstance(v, (int, float)):
                    stats["train"][k] = stats["train"].get(k, 0) + v
        stats["documents"] += 1
    writer.save()
    merge_stats = merge_learned(base_path=out_path, draft_path=draft_path)
    stats["merge"] = merge_stats
    try:
        writer.store.close()
    except Exception:  # noqa: BLE001 - закрытие вспомогательное
        pass

    with open(out_path, encoding="utf-8") as handle:
        base = json.load(handle)
    stats["quarantine"] = len(base.get("quarantine") or [])
    stats["synapses"] = len(base.get("synapses") or [])
    if use_sleep:
        sstats = sleep_module.run(base, use_wiki=use_wiki, online=online,
                                  ask_user=ask_user)
        stats["sleep"] = sstats
        stats["promoted"] = int(sstats.get("promoted", 0))
        stats["quarantine_after"] = len(base.get("quarantine") or [])
        stats["synapses_after"] = len(base.get("synapses") or [])
        with open(out_path, "w", encoding="utf-8") as handle:
            json.dump(base, handle, ensure_ascii=False, indent=1)
    log("батч-сон: документов=%d, карантин=%d, граф=%d, сон=%s" % (
        stats["documents"], stats["quarantine"], stats["synapses"],
        "да" if use_sleep else "нет"))
    return stats


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Батч-сон по корпусу")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--corpus", help="JSONL-корпус (поле text)")
    src.add_argument("--text", action="append",
                     help="текстовый файл (можно несколько раз)")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", default=None,
                    help="куда сохранить базу (по умолчанию — во временный файл)")
    ap.add_argument("--source-type", default=None)
    ap.add_argument("--no-sleep", action="store_true")
    ap.add_argument("--no-wiki", action="store_true")
    ap.add_argument("--online", action="store_true")
    args = ap.parse_args(argv)
    if args.corpus:
        records = load_corpus(args.corpus, limit=args.limit)
    else:
        records = load_texts(args.text or [], limit=args.limit)
    out_path = args.out or os.path.join(
        tempfile.gettempdir(), "amanda_batch_base.json")
    stats = run_batch(
        records, out_path, use_sleep=not args.no_sleep,
        use_wiki=not args.no_wiki, online=args.online,
        source_type=args.source_type)
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
