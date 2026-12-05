# -*- coding: utf-8 -*-
"""РЕЖИМ ТЕНИ УЧИТЕЛЯ (Фаза 4): сравнивает синапсы, которые пишет учитель
на старом link_verbs и на новой таблице рамок frames.TABLE.

Запуск: python tools/shadow_teacher.py [/путь/к/Amanda] [путь/к/cases.json]

Ничего не меняет в файлах: во втором прогоне подменяет
teachers.train_text.link_verbs на lang.ru.frames (у frames есть функции
совместимости is_link_verb/link_type/link_direction/link_obj_case/...).

Берёт тексты из набора случаев (cases.json) и тексты тестов проекта.
"""
import sys, os, json, shutil, io, contextlib, tempfile

SRC = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.getcwd()
CASES = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "tests", "heldout", "cases.json")

ROOT = os.path.join(tempfile.mkdtemp(prefix="shadow_teacher_"), "Amanda")
shutil.copytree(SRC, ROOT, ignore=shutil.ignore_patterns(
    "__pycache__", ".git", "*.amnda"))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import teachers.lexicon as lx
lx._WIKT_PAUSE = 0
def _off(*a, **k): raise OSError("offline")
lx._http_get = _off

from teachers.amanda_writer import AmandaWriter, merge_learned
import teachers.train_text as tt
from teachers.train_text import TextTeacher
from lang.ru import link_verbs as LV
from lang.ru import frames as FR

BASE = os.path.join(ROOT, "data", "lipid_base.json")
PRISTINE = os.path.join(ROOT, "data", "_pristine.json")
DRAFT = os.path.join(ROOT, "data", "_draft.json")
shutil.copy(BASE, PRISTINE)

cases = json.load(open(CASES, encoding="utf-8"))
texts = [(t["id"], t["text"]) for t in cases["texts"]]


def train_and_synapses(text, backend):
    """Обучить текст на данном backend (модуле связок), вернуть множество
    (subject_lem, rel, object_lem)."""
    old = tt.link_verbs
    tt.link_verbs = backend
    try:
        shutil.copy(PRISTINE, BASE)
        json.dump({"entities": {}, "synapses": []}, open(DRAFT, "w"))
        w = AmandaWriter(base_path=BASE, draft_path=DRAFT)
        with contextlib.redirect_stdout(io.StringIO()):
            TextTeacher(writer=w).train(text)
            w.save()
            merge_learned(base_path=BASE, draft_path=DRAFT)
    finally:
        tt.link_verbs = old
    b = json.load(open(BASE))
    ids = {l: m["id"] for l, m in b["entities"].items()
           if isinstance(m, dict) and m.get("id")}
    rev = {int(v): k for k, v in ids.items()}
    out = set()
    for s in b["synapses"]:
        src = rev.get(int(s["source"]))
        tgt = rev.get(int(s["target"]))
        if src and tgt:
            out.add((src, s["rel"], tgt))
    return out


print(f"сравниваю учителя на {len(texts)} текстах: link_verbs vs frames.TABLE\n")
total_only_old = total_only_new = 0
for tid, text in texts:
    a = train_and_synapses(text, LV)
    b = train_and_synapses(text, FR)
    only_old = a - b
    only_new = b - a
    total_only_old += len(only_old)
    total_only_new += len(only_new)
    print(f"=== {tid}: общих={len(a & b)}, только старый={len(only_old)}, "
          f"только frames={len(only_new)}")
    for x in sorted(only_old):
        print(f"    - {x[0]} {x[1]} {x[2]}")
    for x in sorted(only_new):
        print(f"    + {x[0]} {x[1]} {x[2]}")

print(f"\nИТОГО: только старый={total_only_old}, только frames={total_only_new}")
shutil.rmtree(os.path.dirname(ROOT), ignore_errors=True)
