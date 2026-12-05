import sys, json, os, tempfile, shutil
sys.path.insert(0, '/home/tohter/LipidQwen/Amanda')
import simulate
from teachers.amanda_writer import AmandaWriter, merge_learned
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
t.train(PLACEBO)
merge_learned(base_path=base, draft_path=draft)
d = json.load(open(base, encoding="utf-8"))
ids = {l:m["id"] for l,m in d["entities"].items()}
def nm(i):
    for l,idv in ids.items():
        if idv==i: return l
    return str(i)
print("ids['действие']:", ids.get("действие"), "ids['лекарство']:", ids.get("лекарство"))
has = any(int(s.get("source"))==ids.get("лекарство") and int(s.get("target"))==ids.get("действие") and s.get("rel")=="INCREASES" for s in d["synapses"])
print("HAS:", has)
print("all лекарство synapses:", [(nm(int(s['source'])),nm(int(s['target'])),s['rel']) for s in d['synapses'] if nm(int(s['source']))=='лекарство'])
print("entities с 'действ':")
for l,m in d["entities"].items():
    if "действ" in l:
        print("   ", repr(l), m.get("id"), "syn=", m.get("synonyms"))
