# -*- coding: utf-8 -*-
"""ДИАГНОСТИКА УЧИТЕЛЯ на произвольном тексте (теневая: база не трогается).

Запуск:
  python tools/train_probe.py <текст.txt> [<путь/к/Amanda>]

Копирует проект во временный каталог, обучает TextTeacher на тексте,
сливает черновик в базу и печатает:
  - статистику по типам анализаторов,
  - НОВЫЕ сущности (с чем учитель связал понятие),
  - НОВЫЕ синапсы (источник -[REL]-> цель).

Основная база проекта НЕ изменяется.
"""
import sys, os, io, json, shutil, contextlib, tempfile

TEXT_PATH = os.path.abspath(sys.argv[1])
SRC = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else \
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ROOT = os.path.join(tempfile.mkdtemp(prefix="probe_"), "Amanda")
shutil.copytree(SRC, ROOT, ignore=shutil.ignore_patterns(
    "__pycache__", ".git", "*.amnda"))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import teachers.lexicon as lx
lx._WIKT_PAUSE = 0
def _off(*a, **k):
    raise OSError("offline")
lx._http_get = _off

from teachers.amanda_writer import AmandaWriter, merge_learned, _load_json
from teachers.train_text import TextTeacher

text = open(TEXT_PATH, encoding="utf-8").read()

BASE = os.path.join(ROOT, "data", "lipid_base.json")
DRAFT = os.path.join(ROOT, "data", "_probe_draft.json")

before_ents = set(_load_json(BASE).get("entities", {}))
before_syn = {(s.get("source"), s.get("target"), s.get("rel"))
              for s in _load_json(BASE).get("synapses", [])}

with open(DRAFT, "w", encoding="utf-8") as f:
    json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)

w = AmandaWriter(base_path=BASE, draft_path=DRAFT)
tt = TextTeacher(writer=w)

stats = {}
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    try:
        res = tt.train(text)
        if isinstance(res, dict):
            stats = res
    except TypeError:
        tt.train(text)
        stats = {}
w.save()
merge_learned(base_path=BASE, draft_path=DRAFT)

after = _load_json(BASE)
rev = {m["id"]: lem for lem, m in after["entities"].items()
       if isinstance(m, dict) and m.get("id")}

new_ents = [(lem, m) for lem, m in after["entities"].items()
            if lem not in before_ents]
new_syn = [s for s in after["synapses"]
           if (s.get("source"), s.get("target"), s.get("rel")) not in before_syn]

print("=" * 70)
print(f"ТЕКСТ: {os.path.basename(TEXT_PATH)}  ({len(text)} символов)")
print("=" * 70)
if stats:
    print("СТАТИСТИКА АНАЛИЗАТОРОВ:", json.dumps(stats, ensure_ascii=False))
print(f"\nНОВЫХ СУЩНОСТЕЙ: {len(new_ents)}")
for lem, m in new_ents[:200]:
    parent = m.get("parent")
    kind = m.get("kind")
    print(f"  + {lem!r}  kind={kind} parent={parent!r}")

print(f"\nНОВЫХ СИНАПСОВ: {len(new_syn)}")
for s in new_syn[:300]:
    src = rev.get(int(s.get("source")), s.get("source"))
    tgt = rev.get(int(s.get("target")), s.get("target"))
    print(f"  {src} -[{s.get('rel')}]-> {tgt}")

shutil.rmtree(os.path.dirname(ROOT), ignore_errors=True)
