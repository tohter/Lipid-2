#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Индикаторы гигиены кандидатов и выборки для разметки (задание 4, фаза 0).

Прогоняет реальные тексты через учителя (офлайн), собирает кандидатов-связи
вместе с предложениями-источниками и считает АВТОМАТИЧЕСКИЕ индикаторы
п.2 фазы 0:

  (а) источник или цель — прилагательное/причастие/числительное/наречие (POS);
  (б) лемма существительного, существующего только во множественном числе
      (Pltm), но записанная в единственном;
  (в) уточнение смысла в скобках с малым перевесом — требует disambiguation,
      здесь отмечается как «есть скобки» (грубый индикатор, точный — сон);
  (г) оба аргумента — одна и та же лемма.

Плюс строит выборку до 50 кандидатов (seed) для Виктора в
`reports/candidates_sample_dev.md` в формате таблицы с колонками вердикт/причина.

Запуск:  ../.venv/bin/python tools/hygiene_indicators.py [--json отчёт.json]
"""
import argparse
import contextlib
import io
import json
import os
import random
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


# --------------------------------------------------------------------------
# Песочница и офлайн
# --------------------------------------------------------------------------

def make_sandbox(src: str) -> str:
    root = os.path.join(tempfile.mkdtemp(prefix="hygiene_"), "Amanda")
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


# --------------------------------------------------------------------------
# Источники (те же, что в run_sleep_corpus)
# --------------------------------------------------------------------------

ORIGIN_FILES = [
    ("nauka", os.path.join(ROOT, "data", "nauka.txt")),
    ("long", os.path.join(ROOT, "long.txt")),
    ("lirika", os.path.join(ROOT, "New_Task", "lirika.txt")),
]
HELDOUT = os.path.join(ROOT, "tests", "heldout", "cases.json")
BLOCK_RE = re.compile(r"[ \t]*\r?\n[ \t]*\r?\n[ \t]*")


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


# --------------------------------------------------------------------------
# Морфология (POS, Pltm, лемма)
# --------------------------------------------------------------------------

_MORPH = None


def _morph():
    global _MORPH
    if _MORPH is None:
        import pymorphy3
        _MORPH = pymorphy3.MorphAnalyzer()
    return _MORPH


_BAD_ARG_POS = {"ADJF", "ADJS", "PRTF", "PRTS", "COMP", "NUMR", "ADVB"}


def _pos(word: str) -> str:
    w = (word or "").strip().split()
    if not w:
        return ""
    try:
        return str(_morph().parse(w[-1])[0].tag.POS or "")
    except Exception:
        return ""


def _lemma(word: str) -> str:
    w = (word or "").strip()
    if not w:
        return ""
    try:
        return _morph().parse(w.lower())[0].normal_form.lower()
    except Exception:
        return w.lower()


def _plural_only(word: str) -> bool:
    """Индикатор (б): записано ЕДИНСТВЕННОЕ, хотя лемма — pluralia tantum.

    Ловим случай, когда слово стоит в единственном числе, а его нормативная
    лемма помечена Pltm (бывает только во множественном). Честное ограничение:
    pymorphy не всегда распознаёт Pltm-лемму из ошибочной единственной формы
    (напр. «осадка» → «осадка» femn sing, а нужно «осадки» Pltm), поэтому
    индикатор занижает долю причины A. Уже-множественные формы (тег `plur`)
    НЕ считаем — это верная лемма, а не ошибка.
    """
    w = (word or "").strip()
    if not w:
        return False
    last = w.split()[-1]
    try:
        variants = _morph().parse(last.lower())
    except Exception:
        return False
    # Записано во множественном — это не ошибка формы.
    if any("plur" in v.tag for v in variants):
        return False
    # Единственное, но есть разбор, где слово — только множественное (Pltm).
    return any("Pltm" in v.tag for v in variants)


def _indicators(child: str, parent: str) -> dict:
    """Автоматические индикаторы (а, б, в, г) для одной связи."""
    cp, pp = _pos(child), _pos(parent)
    a = cp in _BAD_ARG_POS or pp in _BAD_ARG_POS
    b = _plural_only(child) or _plural_only(parent)
    v = bool(re.search(r"\(", child or "")) or bool(re.search(r"\(", parent or ""))
    g = (not child or not parent or _lemma(child) == _lemma(parent))
    return {"a": a, "b": b, "v": v, "g": g,
            "child_pos": cp, "parent_pos": pp}


# --------------------------------------------------------------------------
# Прогон набора и сбор кандидатов
# --------------------------------------------------------------------------

def run_set(root: str, name: str, documents: list) -> list:
    """Прогнать набор, вернуть список кандидатов с предложениями."""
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

    captured = []  # (child_id, rel, parent_id, sentence)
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

    def _word(v):
        if v.isdigit():
            card = store.get_entity(int(v))
            return card.word if card else v
        return v

    # Дедуп по (child, rel, parent): первое предложение + число документов.
    agg = {}
    for cid, rel, pid, sent in captured:
        child, parent = _word(cid), _word(pid)
        key = (child.lower(), rel.lower(), parent.lower())
        item = agg.setdefault(key, {"child": child, "rel": rel,
                                    "parent": parent, "sentence": sent,
                                    "n": 0})
        item["n"] += 1
    with contextlib.suppress(Exception):
        store.close()
    return list(agg.values())


# --------------------------------------------------------------------------
# Отчёт
# --------------------------------------------------------------------------

def summarize(corpus: dict, per_set: dict) -> dict:
    """Индикаторы по всем кандидатам и разбивка по наборам."""
    total = {"a": 0, "b": 0, "v": 0, "g": 0, "n": 0}
    per = {}
    for name, cands in per_set.items():
        agg = {"a": 0, "b": 0, "v": 0, "g": 0, "n": 0}
        for c in cands:
            ind = _indicators(c["child"], c["parent"])
            for k in ("a", "b", "v", "g"):
                agg[k] += int(ind[k])
                total[k] += int(ind[k])
            agg["n"] += 1
            total["n"] += 1
        per[name] = agg
    return {"total": total, "per_set": per}


def _verdict_blank(_c: dict) -> str:
    return ""


def make_sample(per_set: dict, root_default: list, seed: int = 20260710,
                target: int = 50) -> list:
    """Выборка до `target` кандидатов, поровну по наборам, seed фиксирован."""
    rng = random.Random(seed)
    sets = [s for s in root_default if per_set.get(s)]
    if not sets:
        return []
    per_bucket = max(1, target // len(sets))
    sample = []
    for name in sets:
        cands = list(per_set[name])
        rng.shuffle(cands)
        take = cands if len(cands) < 12 else cands[:per_bucket]
        for c in take:
            sample.append({"set": name, **c})
    rng.shuffle(sample)
    return sample[:target]


def _render_sample_md(sample: list) -> str:
    lines = ["# Выборка кандидатов для разметки (фаза 0 задания 4)", ""]
    lines.append("Разметьте каждую строку: **вердикт** ✓ / ✗ / ? и **причина**:")
    lines.append("")
    lines.append("- `A` — лемма или форма слова неверна (осадка вместо осадки);")
    lines.append("- `B` — в роли существительного прилагательное/причастие "
                 "(водяной вместо водяной пар);")
    lines.append("- `C` — выбран не тот смысл слова;")
    lines.append("- `D` — неверное отношение или направление связи;")
    lines.append("- `E` — это эпизод, а не обобщение;")
    lines.append("- `F` — другое (комментарий).")
    lines.append("")
    lines.append("| # | набор | источник | отношение | цель | предложение-источник "
                 "| вердикт | причина |")
    lines.append("|---|-------|----------|-----------|------|"
                 "-----------------------|---------|---------|")
    for i, c in enumerate(sample, 1):
        sent = (c.get("sentence") or "").replace("|", "\\|").strip()
        lines.append(
            f"| {i} | {c['set']} | {c['child']} | {c['rel']} | {c['parent']} "
            f"| {sent} |  |  |")
    lines.append("")
    return "\n".join(lines)


def _render_report(summary: dict) -> str:
    tot = summary["total"]
    lines = ["=== ИНДИКАТОРЫ ГИГИЕНЫ КАНДИДАТОВ (фаза 0 задания 4) ===", ""]
    lines.append(f"Всего кандидатов: {tot['n']}")
    lines.append("")
    lines.append("Доли индикаторов по всем текстам:")
    for code, title in [("a", "(а) прилаг./прич./числ./нареч. в роли аргумента"),
                        ("b", "(б) Pltm существительное в неправильной форме"),
                        ("v", "(в) уточнение в скобках (грубый индикатор)"),
                        ("g", "(г) оба аргумента — одна лемма")]:
        pct = (100.0 * tot[code] / tot["n"]) if tot["n"] else 0
        lines.append(f"  {code}: {tot[code]:4d} / {tot['n']}  ({pct:5.1f}%)  {title}")
    lines.append("")
    lines.append("Разбивка по наборам:")
    lines.append(f"  {'набор':<10} {'всего':>6} {'a':>5} {'b':>5} {'v':>5} {'g':>5}")
    for name, agg in summary["per_set"].items():
        lines.append(f"  {name:<10} {agg['n']:>6} {agg['a']:>5} {agg['b']:>5} "
                     f"{agg['v']:>5} {agg['g']:>5}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    ap.add_argument("--seed", type=int, default=20260710)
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

    summary = summarize(corpus, per_set)
    sample = make_sample(per_set, list(corpus.keys()), seed=args.seed)

    report_text = _render_report(summary)
    print(report_text)
    print(f"\nВыборка для разметки: {len(sample)} кандидатов")

    out_dir = os.path.join(ROOT, "reports")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "candidates_sample_dev.md"), "w",
              encoding="utf-8") as fh:
        fh.write(_render_sample_md(sample))
    print("Записано: reports/candidates_sample_dev.md")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"summary": summary, "sample": sample,
                       "per_set": {k: v for k, v in per_set.items()}},
                      fh, ensure_ascii=False, indent=1)
        print(f"JSON: {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
