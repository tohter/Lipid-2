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
orig = t._id_of
def dbg(lemma):
    r = orig(lemma)
    print("   _id_of(%r) -> %s" % (lemma, r))
    return r
t._id_of = dbg
orig_add = w.add_entity
def dbg_add(lemma, fields, parent=None):
    r = orig_add(lemma, fields, parent)
    print("   add_entity(%r) -> id=%s syn=%s" % (lemma, r.get("id"), r.get("synonyms")))
    return r
w.add_entity = dbg_add
t.train(PLACEBO)
print("draft synapses:")
for s in w.draft["synapses"]:
    print("   ", s)
