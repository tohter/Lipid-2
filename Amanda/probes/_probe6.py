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
print("BEFORE find_existing(действие):", w.find_existing("действие"))
t = TextTeacher(writer=w)
t.train(PLACEBO)
print("AFTER find_existing(действие):", w.find_existing("действие"))
# which entities have действие as synonym or key
for k,meta in w._entity_cache.items():
    if "действ" in k or "действие" in (meta.get("synonyms") or []):
        print("   cache:", repr(k), meta.get("id"), "syn=", meta.get("synonyms"))
print("draft keys с действ:")
for k in w.draft["entities"]:
    if "действ" in k:
        print("   ", repr(k), w.draft["entities"][k].get("id"))
