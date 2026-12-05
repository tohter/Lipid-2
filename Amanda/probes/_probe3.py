import sys, json
sys.path.insert(0, '/home/tohter/LipidQwen/Amanda')
import simulate
d = json.load(open('data/lipid_base.json'))
ids = {l: m["id"] for l, m in d["entities"].items()}
def nm(i):
    for l,idv in ids.items():
        if idv==i: return l
    return str(i)
print("ALL synapses for фотосинтез/кислород/поддерж/процесс:")
for s in d["synapses"]:
    src=nm(int(s["source"])); tgt=nm(int(s["target"]))
    if any(k in src for k in ("фотосинтез","кислород","поддерж")) or any(k in tgt for k in ("фотосинтез","кислород","поддерж")):
        print("  ", src, "->", tgt, s["rel"])
print("--- question_ir for the question ---")
from lang.ru import question_ir
q = "Что поддерживает уровень кислорода в атмосфере?"
ir = question_ir.analyze_question(q, simulate.meta)
print("IR:", ir)
