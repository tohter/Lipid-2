#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Профилирование учителя (задание 4, фаза 0, п.1).

Гоняет `TextTeacher.train` на одном абзаце `data/nauka.txt` и одном абзаце
`New_Task/lirika.txt` под `cProfile`. Показывает:
  - топ-15 функций по кумулятивному времени;
  - долю загрузки словарей/морфологии/RuWordNet/Викисловаря;
  - что грузится при первом разборе (которое НЕ кешируется между запусками).

Запуск:  ../.venv/bin/python tools/profile_teacher.py
"""
import cProfile
import io
import json
import os
import pstats
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _first_block(path: str) -> str:
    """Первый абзац файла (до пустой строки)."""
    with open(path, encoding="utf-8") as fh:
        data = fh.read()
    block = data.split("\n\n")[0].strip()
    return block or data.strip()


def _sandbox() -> str:
    """Копия проекта без тяжёлого (дампы, индексы, .venv, .git)."""
    root = os.path.join(tempfile.mkdtemp(prefix="profile_teacher_"), "Amanda")
    shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns(
        "__pycache__", ".git", "*.amnda", "*.db", "*.sqlite", "*.sqlite-wal",
        "*.sqlite-shm", "wiki_index*", "wiktionary_index*", "Wiki",
        "*.xml.bz2", "*.txt.bz2", "*.bz2", ".venv"))
    return root


def _run_one(label: str, text: str, work: str) -> dict:
    """Прогнать учитель на одном абзаце, вернуть профиль + счётчики."""
    # Отдельный процесс тут не нужен: морфология кешируется в модуле, но для
    # честного «первого раза» профилируем каждый абзац на СВЕЖЕМ импорте.
    sys.path.insert(0, work)
    os.chdir(work)
    for mod in [m for m in list(sys.modules) if m.split(".")[0] in
                ("teachers", "engine", "lang", "core")]:
        del sys.modules[mod]

    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher, _lemma

    base = os.path.join(work, "data", "lipid_base.json")
    draft = os.path.join(work, "data", f"_draft_{label}.json")
    with open(draft, "w", encoding="utf-8") as fh:
        json.dump({"entities": {}, "synapses": []}, fh, ensure_ascii=False)
    writer = AmandaWriter(base_path=base, draft_path=draft)

    pr = cProfile.Profile()
    t0 = time.time()
    pr.enable()
    with contextlib_redirect():
        TextTeacher(writer=writer).train(text, document_id=f"prof_{label}")
    pr.disable()
    elapsed = time.time() - t0

    st = pstats.Stats(pr)
    # Топ-15 по cumulative
    rows = []
    for key, (cc, nc, tt, ct, _callers) in st.stats.items():
        fn, func = key[0], key[2]
        rows.append((ct, fn, func, nc, tt))
    rows.sort(reverse=True)
    top = [(round(ct, 4), os.path.basename(fn), func, nc) for ct, fn, func, nc, _ in rows[:15]]

    # Доля по ключевым подсистемам (cumulative)
    def subsystem(prefixes):
        total = 0.0
        for ct, fn, func, nc, _ in rows:
            path = f"{fn}:{func}".lower()
            if any(p in path for p in prefixes):
                total = max(total, ct)
        return round(total, 4)

    subs = {
        "pymorphy/morph": subsystem(["morph", "pymorphy"]),
        "lexicon/RuWordNet": subsystem(["lexicon", "ruwordnet", "rwn"]),
        "wiktionary/wiki": subsystem(["wiktionary", "wikt", "teacher_wiki", "wiki"]),
        "segmenter": subsystem(["segmenter"]),
        "parent_gate": subsystem(["parent_gate"]),
    }
    return {
        "label": label, "elapsed_s": round(elapsed, 3), "top": top,
        "subsystems": subs, "n_funcs": len(rows),
    }


class contextlib_redirect:
    """Подавить stdout учителя на время профиля."""

    def __enter__(self):
        self._buf = io.StringIO()
        self._old = sys.stdout
        sys.stdout = self._buf
        return self

    def __exit__(self, *a):
        sys.stdout = self._old
        return False


def main() -> int:
    work = _sandbox()
    try:
        reports = []
        nauka = _first_block(os.path.join(work, "data", "nauka.txt"))
        lirika = _first_block(os.path.join(work, "New_Task", "lirika.txt"))
        reports.append(_run_one("nauka", nauka, work))
        reports.append(_run_one("lirika", lirika, work))
    finally:
        sys.path = [p for p in sys.path if p != work]
        os.chdir(ROOT)
        shutil.rmtree(os.path.dirname(work), ignore_errors=True)

    for rep in reports:
        print(f"\n===== {rep['label']} — {rep['elapsed_s']}s, "
              f"{rep['n_funcs']} функций =====")
        print(f"{'cumul,с':>9}  {'ncalls':>8}  функция")
        for ct, fn, func, nc in rep["top"]:
            print(f"{ct:>9.4f}  {nc:>8}  {fn}:{func}")
        print("-- доля подсистем (cumulative, с):")
        for k, v in rep["subsystems"].items():
            share = (v / rep["elapsed_s"] * 100) if rep["elapsed_s"] else 0
            print(f"   {k:<22} {v:>8.4f}  ({share:5.1f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
