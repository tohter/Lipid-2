#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Контрольный прогон сна на реальных текстах — Задание 3, фаза 7.

Запуск:
    python tools/run_sleep_corpus.py [--index none|ПУТЬ] [--json отчёт.json]
                                    [--max-texts N]

Что делает:
  1. Копирует проект во временную песочницу (оригинальная база не трогается,
     индекс Википедии 9 ГБ не копируется — он подключается по пути, а не в
     песочницу).
  2. Читает реальные тексты (`nauka`, `lirika`, `long`) и held-out (H1–H5),
     делит каждый на документы-абзацы.
  3. Для каждого документа гонит `TextTeacher` → спорные связи уходят в
     карантин (`candidate_edge`) через маршрутизатор.
  4. Запускает сон (фаза 4) на заполненном карантине.
  5. Собирает метрику «кандидатов / повышено / отклонено / удержано /
     фигурально / в карантине» + до 50 примеров каждой категории для
     ручной проверки Виктором.

Режим `--index`:
  * `none` — верификатор Википедии отключён (config.wiki_index_path пуст),
    прогон НЕ видит дамп. Это «до»/«без дампа».
  * путь — верификатор подключён к реальному индексу (напр.
    `data/wiki_index.sqlite`), прогон использует дамп. Это «после»/«с дампом».
  Сравнение двух запусков даёт разницу влияния дампа на сон.

Всё офлайн: словарь отключён (`run_parents_gold`-стайл), внешней сети нет.
"""
import argparse
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)


# --------------------------------------------------------------------------
# Песочница
# --------------------------------------------------------------------------

def make_sandbox(src: str) -> str:
    """Копия проекта во временной папке; индексы, дампы и sqlite не копируем."""
    root = os.path.join(tempfile.mkdtemp(prefix="sleep_corpus_"), "Amanda")
    shutil.copytree(src, root, ignore=shutil.ignore_patterns(
        "__pycache__", ".git", "*.amnda", "*.sqlite", "*.sqlite-wal",
        "*.sqlite-shm", "wiki_index*", "wiktionary_index*",
        # Дампы Википедии/Викисловаря (сотни МБ–ГБ) не нужны в песочнице:
        "Wiki", "*.xml.bz2", "*.txt.bz2"))
    return root


def go_offline() -> None:
    """Отключить сеть у словаря: прогон обязан быть воспроизводимым."""
    import teachers.lexicon as lx
    lx._WIKT_PAUSE = 0

    def _off(*_a, **_k):
        raise OSError("offline")

    lx._http_get = _off


# --------------------------------------------------------------------------
# Источники текстов
# --------------------------------------------------------------------------

ORIGIN_FILES = [
    ("nauka", os.path.join(ROOT, "data", "nauka.txt")),
    ("long", os.path.join(ROOT, "long.txt")),
    ("lirika", os.path.join(ROOT, "New_Task", "lirika.txt")),
]
HELDOUT = os.path.join(ROOT, "tests", "heldout", "cases.json")

# Разделение на документы: блоки, отбитые пустой строкой. Так у каждого
# набора появляется несколько независимых документов (для min_documents).
BLOCK_RE = re.compile(r"[ \t]*\r?\n[ \t]*\r?\n[ \t]*")


def split_documents(text: str) -> list:
    """Разбить текст набора на документы-абзацы (независимые блоки)."""
    return [b.strip() for b in BLOCK_RE.split(text or "") if b.strip()]


def load_corpus() -> dict:
    """Словарь `набор -> [(document_id, text), ...]`."""
    corpus = {}
    for name, path in ORIGIN_FILES:
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        docs = split_documents(text)
        corpus[name] = [(f"{name}_{i+1}", doc) for i, doc in enumerate(docs)]
    if os.path.exists(HELDOUT):
        with open(HELDOUT, encoding="utf-8") as handle:
            data = json.load(handle)
        for item in data.get("texts", []):
            corpus.setdefault("heldout", []).append(
                (item.get("id", ""), item.get("text", "")))
    return corpus


# --------------------------------------------------------------------------
# Прогон одного набора
# --------------------------------------------------------------------------

def run_set(root: str, name: str, documents: list,
            wiki_index_path: str, limit: int = 0) -> dict:
    """Пропустить набор через учитель→карантин→сон на СВЕЖЕЙ песочнице."""
    base_path = os.path.join(root, "data", "lipid_base.json")
    store_path = os.path.join(root, "data", "lipid_base.db")
    for suffix in ("", "-wal", "-shm"):
        for p in (base_path, store_path):
            p = p + suffix
            if os.path.exists(p):
                os.remove(p)

    sys.path.insert(0, root)
    store = None
    try:
        from engine.store import open_store_for_base
        from teachers.amanda_writer import AmandaWriter, merge_learned
        from teachers.train_text import TextTeacher
        from engine import router as route_module
        from tools import sleep as sleep_mod

        store = open_store_for_base(base_path)
        writer = AmandaWriter(base_path=base_path,
                              draft_path=os.path.join(root, "data", "_draft.json"),
                              store=store)
        teacher = TextTeacher(writer=writer)
        teacher.source_type = "textbook"

        t0 = time.time()
        chosen = documents if limit <= 0 else documents[:limit]
        with io.StringIO() as _sink:
            for doc_id, text in chosen:
                teacher.train(text, document_id=doc_id)
                # Сливаем сущности в базу, чтобы id резолвились в слова.
                writer.save()
                merge_learned(base_path=base_path, draft_path=writer.draft_path)
                writer.clear()
        parse_seconds = round(time.time() - t0, 1)

        config = route_module.load_config()
        config["wiki_index_path"] = wiki_index_path or None

        t0 = time.time()
        report = sleep_mod.run_sleep(store, config=config)
        sleep_seconds = round(time.time() - t0, 1)

        edges = store.get_candidate_edges(limit=100000)
        rows = []
        for e in edges:
            def _word(v):
                if v is None:
                    return ""
                if isinstance(v, int) or (isinstance(v, str) and v.isdigit()):
                    card = store.get_entity(int(v))
                    return card.word if card else str(v)
                return str(v)
            rows.append({
                "child": _word(e.get("child")), "rel": e.get("rel"),
                "parent": _word(e.get("parent")), "polarity": e.get("polarity"),
                "status": e.get("status"), "trust": e.get("trust"),
                "documents": e.get("n_documents"),
            })
        stats = dict(report.get("stats") or {})

        # Перестроим примеры каждой категории из rows (резолвленные слова).
        examples = {}
        for row in rows:
            status = row.get("status") or "quarantine"
            bucket = examples.setdefault(status, [])
            if len(bucket) < 50:
                bucket.append({"child": row["child"], "rel": row["rel"],
                               "parent": row["parent"],
                               "polarity": row["polarity"],
                               "trust": row["trust"],
                               "documents": row["documents"]})
    finally:
        if store is not None:
            with contextlib.suppress(Exception):
                store.close()
        with contextlib.suppress(ValueError):
            sys.path.remove(root)

    return {
        "set": name,
        "documents": len(chosen),
        "candidates_total": len(rows),
        "parse_seconds": parse_seconds,
        "sleep_seconds": sleep_seconds,
        "stats": stats,
        "examples": examples,
        "rows": rows,
    }


# --------------------------------------------------------------------------
# Сводка и отчёт
# --------------------------------------------------------------------------

def summarize(report: dict) -> dict:
    """Сводная метрика по всем наборам: кандидаты и статусы."""
    by_status = {"promoted": 0, "held": 0, "rejected": 0,
                 "figurative": 0, "quarantine": 0}
    total = 0
    for block in report["sets"].values():
        for row in block["rows"]:
            total += 1
            st = row.get("status") or "quarantine"
            if st in by_status:
                by_status[st] += 1
    return {"candidates_total": total, "by_status": by_status}


def format_report(report: dict) -> str:
    lines = []
    lines.append("=== КОНТРОЛЬНЫЙ ПРОГОН СНА НА РЕАЛЬНЫХ ТЕКСТАХ (фаза 7) ===")
    lines.append(f"индекс Википедии: {report['index_mode']}")
    lines.append(f"время: {report['elapsed_seconds']} с")
    for name, block in report["sets"].items():
        lines.append("")
        lines.append(f"--- {name}: документов {block['documents']}, "
                     f"кандидатов {block['candidates_total']} "
                     f"(разбор {block['parse_seconds']} с, "
                     f"сон {block['sleep_seconds']} с) ---")
        st = block["stats"]
        for key in ("promoted", "held", "rejected", "figurative", "quarantine"):
            lines.append(f"    {key:<11} {st.get(key, 0)}")
        for status, items in sorted(block["examples"].items()):
            lines.append(f"    примеры {status} (до 50):")
            for it in items:
                lines.append(f"      {it['child']} {it['rel']} {it['parent']} "
                             f"[pol {it['polarity']}, trust {it['trust']}, "
                             f"docs {it['documents']}]")
    summary = report["summary"]
    lines.append("")
    lines.append("=== СВОДНО ===")
    lines.append(f"  кандидатов всего: {summary['candidates_total']}")
    for status, count in summary["by_status"].items():
        lines.append(f"    {status:<11} {count}")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Сон на реальных текстах")
    parser.add_argument("src", nargs="?", default=ROOT,
                        help="путь к проекту Amanda")
    parser.add_argument("--index", default="none",
                        help="none (без дампа) или путь к wiki_index.sqlite")
    parser.add_argument("--json", dest="json_out", default=None)
    parser.add_argument("--max-texts", type=int, default=0,
                        help="только первые N документов каждого набора (тест)")
    args = parser.parse_args(argv)

    src = os.path.abspath(args.src)
    if args.index == "none":
        index_mode = "none"
        index_path = None
    else:
        index_path = os.path.abspath(args.index)
        if not os.path.exists(index_path):
            print(f"нет индекса: {index_path}")
            return 2
        index_mode = os.path.relpath(index_path, src)

    corpus = load_corpus()
    started = time.time()
    root = make_sandbox(src)
    try:
        os.chdir(root)
        sys.path.insert(0, root)
        go_offline()

        sets = {}
        for name, documents in corpus.items():
            sets[name] = run_set(root, name, documents, index_path,
                                 limit=args.max_texts)

        report = {
            "index_mode": index_mode,
            "corpus": {name: len(docs) for name, docs in corpus.items()},
            "sets": sets,
            "summary": summarize({"sets": sets}),
            "elapsed_seconds": round(time.time() - started, 1),
        }
        print(format_report(report))
        if args.json_out:
            with open(args.json_out, "w", encoding="utf-8") as handle:
                json.dump(report, handle, ensure_ascii=False, indent=1,
                          default=str)
            print(f"\nмашинный отчёт: {args.json_out}")
    finally:
        # Гарантированно чистим песочницу, даже при ошибке/таймауте.
        with contextlib.suppress(Exception):
            sys.path.remove(root)
        with contextlib.suppress(Exception):
            os.chdir(ROOT)
        with contextlib.suppress(Exception):
            shutil.rmtree(root, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
