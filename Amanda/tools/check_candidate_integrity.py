#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка целостности кандидатов: аргументы должны быть ИЗ предложения.

Задание 4 (перед гигиеной A/B/C). Для каждого кандидата-связи проверяем, что
леммы источника и цели присутствуют среди лемм предложения-источника (с учётом
лемм синонимов аргумента). Выводим долю несовпадений по наборам.

Причина несовпадений, которую этот скрипт ловит:
  * в карантин писался СЕССИОННЫЙ числовой id, а не лемма; после `clear()` и
    слияния следующих документов id разрешался в ЧУЖОЕ слово (в том числе из
    другого документа). Исправление — `amanda_writer.add_synapse` ставит
    `cur_child_word/cur_parent_word` из той же базы, где выдан id.

Прогон: учитель (офлайн) на реальных текстах, кандидаты собираются перехватом
`router.apply` (аргументы — уже леммы). Тест: доля несовпадений == 0 на всех
наборах.

Запуск:  ../.venv/bin/python tools/check_candidate_integrity.py [--json отчёт.json]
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

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def make_sandbox(src: str) -> str:
    root = os.path.join(tempfile.mkdtemp(prefix="integrity_"), "Amanda")
    shutil.copytree(src, root, ignore=shutil.ignore_patterns(
        "__pycache__", ".git", "*.amnda", "*.sqlite", "*.sqlite-wal",
        "*.sqlite-shm", "wiki_index*", "wiktionary_index*",
        "Wiki", "*.xml.bz2", "*.txt.bz2", "*.bz2", ".venv"))
    return root


def go_offline() -> None:
    import teachers.lexicon as lx
    lx._WIKT_PAUSE = 0

    def _off(*_a, **_k):
        raise OSError("offline")

    lx._http_get = _off


ORIGIN_FILES = [
    ("nauka", os.path.join(ROOT, "data", "nauka.txt")),
    ("long", os.path.join(ROOT, "long.txt")),
    ("lirika", os.path.join(ROOT, "New_Task", "lirika.txt")),
]
HELDOUT = os.path.join(ROOT, "tests", "heldout", "cases.json")
BLOCK_RE = re.compile(r"[ \t]*\r?\n[ \t]*\r?\n[ \t]*")
_WORD_RE = re.compile(r"[А-Яа-яЁёA-Za-z-]+")

_MORPH = None


def _morph():
    global _MORPH
    if _MORPH is None:
        import pymorphy3
        _MORPH = pymorphy3.MorphAnalyzer()
    return _MORPH


def _lemma(word: str) -> str:
    w = (word or "").strip().split()
    if not w:
        return ""
    try:
        return _morph().parse(w[-1].lower())[0].normal_form.lower()
    except Exception:
        return w[-1].lower()


def _all_lemmas(word: str) -> set:
    """ВСЕ нормальные формы слова (омонимы): белки -> {белка, белок}.

    Нужно, чтобы не считать ошибкой честную омонимию разбора: в предложении
    «белки» (squirrels) может лемматизироваться в «белка», а карточка
    называться «белок» (protein).«
    """
    w = (word or "").strip().split()
    if not w:
        return set()
    try:
        parses = _morph().parse(w[-1].lower())
    except Exception:
        return {w[-1].lower()}
    return {p.normal_form.lower() for p in parses} | {w[-1].lower()}


def split_documents(text: str) -> list:
    return [b.strip() for b in BLOCK_RE.split(text or "") if b.strip()]


def load_corpus() -> dict:
    corpus = {}
    for name, path in ORIGIN_FILES:
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            corpus[name] = [(f"{name}_{i+1}", d)
                            for i, d in enumerate(split_documents(fh.read()))]
    if os.path.exists(HELDOUT):
        with open(HELDOUT, encoding="utf-8") as fh:
            data = json.load(fh)
        for item in data.get("texts", []):
            corpus.setdefault("heldout", []).append(
                (item.get("id", ""), item.get("text", "")))
    return corpus


def _sentence_lemmas(sentence: str) -> set:
    out = set()
    for tok in _WORD_RE.findall(sentence or ""):
        out |= _all_lemmas(tok)
    return out


def _arg_lemmas(store, word: str) -> set:
    """Леммы аргумента: все формы слова + леммы синонимов из базы."""
    out = _all_lemmas(word)
    try:
        ids = store.find(word)
    except Exception:
        ids = []
    for eid in ids:
        card = store.get_entity(eid)
        if card is None:
            continue
        if getattr(card, "word", None):
            out |= _all_lemmas(card.word)
        for syn in getattr(card, "synonyms", None) or []:
            out |= _all_lemmas(re.sub(r"[*_]", "", str(syn).strip()))
    return out


def run_set(root: str, name: str, documents: list) -> list:
    base_path = os.path.join(root, "data", f"lipid_{name}.json")
    draft_path = os.path.join(root, "data", f"_draft_{name}.json")
    for p in (base_path, base_path + ".db"):
        with contextlib.suppress(OSError):
            os.remove(p)

    from engine.store import open_store_for_base
    from teachers.amanda_writer import AmandaWriter, merge_learned
    from teachers.train_text import TextTeacher
    from engine import router as route_module

    store = open_store_for_base(base_path)
    writer = AmandaWriter(base_path=base_path, draft_path=draft_path,
                          store=store)
    teacher = TextTeacher(writer=writer)
    teacher.source_type = "textbook"

    captured = []  # (child_word, rel, parent_word, sentence)
    _orig_apply = route_module.apply

    def _spy(store_, child, rel, parent, **kw):
        captured.append((str(child), str(rel), str(parent),
                         kw.get("sentence", "")))
        return _orig_apply(store_, child, rel, parent, **kw)

    route_module.apply = _spy
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            for doc_id, text in documents:
                teacher.train(text, document_id=doc_id)
                writer.save()
                merge_learned(base_path=base_path, draft_path=draft_path)
                writer.clear()
    finally:
        route_module.apply = _orig_apply

    results = []
    for child, rel, parent, sent in captured:
        sent_lemmas = _sentence_lemmas(sent)
        child_l = _arg_lemmas(store, child)
        parent_l = _arg_lemmas(store, parent)
        child_ok = bool(child_l & sent_lemmas)
        parent_ok = bool(parent_l & sent_lemmas)
        # Пустое предложение не считаем доказательством несовпадения —
        # но и не прячем: помечаем missing.
        results.append({
            "child": child, "rel": rel, "parent": parent,
            "sentence": sent,
            "child_in": child_ok, "parent_in": parent_ok,
            "ok": child_ok and parent_ok,
            "has_sentence": bool(sent_lemmas),
        })
    with contextlib.suppress(Exception):
        store.close()
    return results


def summarize(per_set: dict) -> dict:
    total = {"n": 0, "bad": 0, "by_set": {}}
    for name, rows in per_set.items():
        n = len(rows)
        bad = sum(1 for r in rows if not r["ok"])
        total["n"] += n
        total["bad"] += bad
        total["by_set"][name] = {"n": n, "bad": bad,
                                 "pct": (100.0 * bad / n) if n else 0.0}
    total["pct"] = (100.0 * total["bad"] / total["n"]) if total["n"] else 0.0
    return total


def _render(summary: dict, per_set: dict) -> str:
    lines = ["=== ЦЕЛОСТНОСТЬ КАНДИДАТОВ (аргументы из предложения) ===", ""]
    lines.append(f"Всего кандидатов: {summary['n']}, "
                 f"с аргументами НЕ из предложения: {summary['bad']} "
                 f"({summary['pct']:.1f}%)")
    lines.append("")
    lines.append(f"  {'набор':<10} {'всего':>6} {'плохих':>7} {'доля':>7}")
    for name, agg in summary["by_set"].items():
        lines.append(f"  {name:<10} {agg['n']:>6} {agg['bad']:>7} "
                     f"{agg['pct']:>6.1f}%")
    examples = [r for rows in per_set.values() for r in rows if not r["ok"]][:5]
    if examples:
        lines.append("")
        lines.append("Примеры несовпадений:")
        for r in examples:
            lines.append(f"  - [{r['child']}] {r['rel']} [{r['parent']}]  "
                         f"<- {r['sentence'][:80]!r}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    args = ap.parse_args()

    corpus = load_corpus()
    root = make_sandbox(ROOT)
    per_set = {}
    try:
        sys.path.insert(0, root)
        os.chdir(root)
        go_offline()
        for name, docs in corpus.items():
            print(f"  набор {name}: {len(docs)} документов...", file=sys.stderr)
            per_set[name] = run_set(root, name, docs)
    finally:
        sys.path = [p for p in sys.path if p != root]
        os.chdir(ROOT)
        shutil.rmtree(os.path.dirname(root), ignore_errors=True)

    summary = summarize(per_set)
    print(_render(summary, per_set))

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"summary": summary, "per_set": per_set}, fh,
                      ensure_ascii=False, indent=1)
        print(f"\nJSON: {args.json}")

    return 0 if summary["bad"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
