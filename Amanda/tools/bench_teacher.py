#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Замер учителя на фиксированных абзацах (задание 5, фаза 3).

Меряет то, что требует фаза: `seconds_per_doc`, кандидатов и их счётчики.
Результаты пишутся в JSON, чтобы сравнение «до/после» было по хэшу выгрузки,
а не на глаз.

Кандидаты — это то, что учитель ПОЛОЖИЛ в черновик базы (draft): сущности и
их счётчики. Хэш считается по каноническому JSON (сортировка ключей), без
путей и времени — только данные.

Запуск:
  ../.venv/bin/python tools/bench_teacher.py --out /tmp/bench_before.json
  ../.venv/bin/python tools/bench_teacher.py --out /tmp/bench_after.json --repeat 2
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# Фиксированные тексты замера: научный (nauka) и корпус climate.
TEXTS = [
    ("nauka", "data/nauka.txt"),
    ("climate", "data/corpus/pilot.jsonl"),
]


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


def _sandbox() -> str:
    """Копия проекта без тяжёлого (дампы, индексы, venv, git)."""
    root = os.path.join(tempfile.mkdtemp(prefix="bench_teacher_"), "Amanda")
    shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns(
        "__pycache__", ".git", "*.amnda", "*.db", "*.sqlite", "*.sqlite-wal",
        "*.sqlite-shm", "wiki_index*", "wiktionary_index*", "Wiki",
        "*.xml.bz2", "*.txt.bz2", "*.bz2", ".venv", ".pytest_cache"))
    return root


def _draft_hash(path: str) -> tuple:
    """Хэш содержимого черновика: только данные, без порядка записи.

    Возвращает (хэш, сколько сущностей, сколько синапсов).
    """
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    canon = json.dumps(data, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"))
    digest = hashlib.sha256(canon.encode("utf-8")).hexdigest()
    return digest, len(data.get("entities", {})), len(data.get("synapses", []))


def _run(label: str, text: str, work: str) -> dict:
    """Один документ через учитель на свежем импорте (честный первый раз)."""
    sys.path.insert(0, work)
    os.chdir(work)
    os.environ["AMANDA_OFFLINE"] = "1"
    for mod in [m for m in list(sys.modules) if m.split(".")[0] in
                ("teachers", "engine", "lang", "core")]:
        del sys.modules[mod]

    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher

    base = os.path.join(work, "data", "lipid_base.json")
    draft = os.path.join(work, "data", f"_bench_{label}.json")
    with open(draft, "w", encoding="utf-8") as fh:
        json.dump({"entities": {}, "synapses": []}, fh, ensure_ascii=False)
    writer = AmandaWriter(base_path=base, draft_path=draft)

    t0 = time.time()
    import contextlib
    import io as _io
    with contextlib.redirect_stdout(_io.StringIO()):
        TextTeacher(writer=writer).train(text, document_id=f"bench_{label}")
    elapsed = time.time() - t0

    digest, n_ent, n_syn = _draft_hash(draft)
    os.remove(draft)
    return {
        "label": label,
        "chars": len(text),
        "seconds": round(elapsed, 3),
        "draft_sha256": digest,
        "entities": n_ent,
        "synapses": n_syn,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Замер учителя: время и кандидаты")
    ap.add_argument("--out", default=None, help="куда записать JSON")
    ap.add_argument("--repeat", type=int, default=1,
                    help="сколько раз прогнать каждый текст (берётся медиана)")
    args = ap.parse_args(argv)

    work = _sandbox()
    rows = []
    try:
        for label, rel in TEXTS:
            path = os.path.join(work, rel)
            if not os.path.exists(path):
                print(f"пропуск {label}: нет {rel}")
                continue
            text = _first_block(path)
            if not text:
                print(f"пропуск {label}: пустой текст")
                continue
            runs = [_run(f"{label}_{i}", text, work) for i in range(args.repeat)]
            times = sorted(r["seconds"] for r in runs)
            median = times[len(times) // 2]
            hashes = {r["draft_sha256"] for r in runs}
            if len(hashes) > 1:
                print(f"ВНИМАНИЕ {label}: хэш меняется между прогонами {hashes}")
            rows.append({
                "label": label,
                "chars": runs[0]["chars"],
                "seconds_median": round(median, 3),
                "seconds_min": round(times[0], 3),
                "seconds_all": times,
                "draft_sha256": sorted(hashes)[0],
                "stable": len(hashes) == 1,
                "entities": runs[0]["entities"],
                "synapses": runs[0]["synapses"],
            })
    finally:
        sys.path = [p for p in sys.path if p != work]
        os.chdir(ROOT)
        shutil.rmtree(os.path.dirname(work), ignore_errors=True)

    total_s = sum(r["seconds_median"] for r in rows)
    total_chars = sum(r["chars"] for r in rows)
    report = {
        "repeat": args.repeat,
        "rows": rows,
        "total_seconds": round(total_s, 3),
        "total_chars": total_chars,
        "seconds_per_doc": round(total_s / len(rows), 3) if rows else None,
        "chars_per_second": round(total_chars / total_s, 1) if total_s else None,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        print(f"записано -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
