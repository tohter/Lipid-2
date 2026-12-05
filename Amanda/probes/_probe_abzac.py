import sys, json, os, tempfile, shutil
sys.path.insert(0, '/home/tohter/LipidQwen/Amanda')
import simulate
from teachers.amanda_writer import AmandaWriter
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
for sent in t.sentences(ABZAC):
    print("SENT:", repr(sent))
    print("   link_verb:", t._analyze_link_verb(sent))
    print("   causes:", t._analyze_causes(sent))
    print("   bind_verb:", t._analyze_bind_verb(sent))
    print("   passive_cause:", t._analyze_passive_cause(sent))
    print("   requires_list:", t._analyze_requires_list(sent))
    print("   made_from:", t._analyze_made_from(sent))
    print("   use_to_make:", t._analyze_use_to_make(sent))
