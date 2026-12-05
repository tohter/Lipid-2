import sys, json, os, tempfile, shutil
sys.path.insert(0, '/home/tohter/LipidQwen/Amanda')
import simulate
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher

tmp = tempfile.mkdtemp(prefix="probe_link_")
base = os.path.join(tmp, "base.json")
draft = os.path.join(tmp, "learned.json")
shutil.copy(simulate.DATA, base)
json.dump({"entities": {}, "synapses": []}, open(draft, "w", encoding="utf-8"), ensure_ascii=False)
w = AmandaWriter(base_path=base, draft_path=draft)
t = TextTeacher(writer=w)
t.train("Плацебо не заменяет настоящее лекарство, но усиливает действие терапии.")
merge_learned(base_path=base, draft_path=draft)

d = json.load(open(base, encoding="utf-8"))
ids = {l: m["id"] for l, m in d["entities"].items()}
def name(i):
    for l, ident in ids.items():
        if ident == i:
            return l
    return str(i)
print("LEK ID:", ids.get("лекарство"), "DEYSTVIE ID:", ids.get("действие"))
for s in d["synapses"]:
    print("  syn:", name(int(s.get("source"))), "->", name(int(s.get("target"))), "rel=", s.get("rel"))
