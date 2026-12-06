# -*- coding: utf-8 -*-
"""ПРОГОН ВОПРОСОВ по тексту: обучить во временной копии и спросить.

Запуск:
  python tools/ask_probe.py <текст.txt> [<вопрос1>|<вопрос2>|...]

Без вопросов берёт список из файла рядом `<текст>.questions` (по строке).
Основная база проекта НЕ изменяется.
"""
import sys, os, io, json, shutil, contextlib, tempfile

TEXT_PATH = os.path.abspath(sys.argv[1])
SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ROOT = os.path.join(tempfile.mkdtemp(prefix="ask_"), "Amanda")
shutil.copytree(SRC, ROOT, ignore=shutil.ignore_patterns(
    "__pycache__", ".git", "*.amnda"))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import teachers.lexicon as lx
lx._WIKT_PAUSE = 0
def _off(*a, **k):
    raise OSError("offline")
lx._http_get = _off

from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher
import simulate

BASE = os.path.join(ROOT, "data", "lipid_base.json")
DRAFT = os.path.join(ROOT, "data", "_ask_draft.json")

text = open(TEXT_PATH, encoding="utf-8").read()
with open(DRAFT, "w", encoding="utf-8") as f:
    json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
w = AmandaWriter(base_path=BASE, draft_path=DRAFT)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    TextTeacher(writer=w).train(text)
w.save()
merge_learned(base_path=BASE, draft_path=DRAFT)

if len(sys.argv) > 2:
    questions = [q.strip() for q in sys.argv[2].split("|") if q.strip()]
else:
    qp = os.path.splitext(TEXT_PATH)[0] + ".questions"
    questions = [l.strip() for l in open(qp, encoding="utf-8")
                 if l.strip() and not l.startswith("#")]

print("=" * 70)
print(f"ВОПРОСЫ ПО: {os.path.basename(TEXT_PATH)}")
print("=" * 70)
out = io.StringIO()
with contextlib.redirect_stdout(out):
    for q in questions:
        print(f"\n### {q}")
        try:
            r = simulate.ask(q)
        except Exception as e:
            print("  ОШИБКА:", type(e).__name__, e)
            continue
        for k in ("answer", "text", "reply", "speech"):
            if isinstance(r, dict) and r.get(k):
                print("  ОТВЕТ:", r[k])
                break
        else:
            print("  RAW:", json.dumps(r, ensure_ascii=False)[:400])
res = out.getvalue()
print(res.encode("utf-8", "replace").decode("utf-8", "replace"))

shutil.rmtree(os.path.dirname(ROOT), ignore_errors=True)
