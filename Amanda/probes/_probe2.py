import sys, json, os, tempfile, shutil
sys.path.insert(0, '/home/tohter/LipidQwen/Amanda')
import simulate
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher, _lemma

tmp = tempfile.mkdtemp(prefix="probe_link_")
base = os.path.join(tmp, "base.json")
draft = os.path.join(tmp, "learned.json")
shutil.copy(simulate.DATA, base)
json.dump({"entities": {}, "synapses": []}, open(draft, "w", encoding="utf-8"), ensure_ascii=False)
w = AmandaWriter(base_path=base, draft_path=draft)
# debug find_existing and add_entity for действие
print("find_existing(действие):", w.find_existing("действие"))
r = w.add_entity("действие", {"kind":"entity"}, parent=None)
print("add_entity(действие) ->", r.get("id"), "key in cache:", any("действие" in k for k in w._entity_cache))
for k in w._entity_cache:
    if "действие" in k:
        print("   cache key:", repr(k), w._entity_cache[k].get("id"))
