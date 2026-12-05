import sys, json, os, tempfile, shutil
sys.path.insert(0, '/home/tohter/LipidQwen/Amanda')
import simulate
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher

ABZAC = ("Растения используют солнечный свет, воду и углекислый газ, чтобы "
    "создавать глюкозу и выделять кислород. Этот процесс идёт в хлоропластах — "
    "особых структурах клеток, где за захват света отвечает зелёный пигмент "
    "хлорофилл. Без фотосинтеза невозможна жизнь большинства организмов на "
    "Земле, поскольку он поддерживает уровень кислорода в атмосфере и служит "
    "основой пищевых цепочек.")

tmp = tempfile.mkdtemp()
base = os.path.join(tmp, "base.json"); draft = os.path.join(tmp, "learned.json")
shutil.copy(simulate.DATA, base)
json.dump({"entities": {}, "synapses": []}, open(draft, "w", encoding="utf-8"), ensure_ascii=False)
w = AmandaWriter(base_path=base, draft_path=draft)
t = TextTeacher(writer=w)
st = t.train(ABZAC)
merge_learned(base_path=base, draft_path=draft)
d = json.load(open(base, encoding="utf-8"))
ids = {l:m["id"] for l,m in d["entities"].items()}
def nm(i):
    for l,idv in ids.items():
        if idv==i: return l
    return str(i)
print("stats:", {k:v for k,v in st.items() if v})
print("--- synapses with фотосинтез/кислород/поддерж/уровень ---")
for s in d["synapses"]:
    src=nm(int(s["source"])); tgt=nm(int(s["target"]))
    if any(k in src for k in ("фотосинтез","кислород","поддерж","уровень")) or any(k in tgt for k in ("фотосинтез","кислород","поддерж","уровень")):
        print("  ", src, "->", tgt, s["rel"])
