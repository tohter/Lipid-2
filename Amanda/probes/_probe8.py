import sys, json, os, tempfile, shutil
sys.path.insert(0, '/home/tohter/LipidQwen/Amanda')
import simulate
from teachers.amanda_writer import AmandaWriter
from teachers.train_text import TextTeacher

PLACEBO = ("Эффект плацебо возникает потому, что вера в лечение запускает реальные "
           "изменения в мозге. Плацебо не заменяет настоящее лекарство, но усиливает "
           "действие терапии.")
tmp = tempfile.mkdtemp()
base = os.path.join(tmp, "base.json"); draft = os.path.join(tmp, "learned.json")
shutil.copy(simulate.DATA, base)
json.dump({"entities": {}, "synapses": []}, open(draft, "w", encoding="utf-8"), ensure_ascii=False)
w = AmandaWriter(base_path=base, draft_path=draft)
t = TextTeacher(writer=w)
for sent in t.sentences(PLACEBO):
    print("SENT:", repr(sent))
    print("  link_verb:", t._analyze_link_verb(sent))
    print("  causes:", t._analyze_causes(sent))
    print("  bind_verb:", t._analyze_bind_verb(sent))
