# -*- coding: utf-8 -*-
"""Эталонный прогон отложенного набора (референс для агента; агент может переписать).
Запуск:  python tools/run_heldout.py /путь/к/Amanda  [путь/к/cases.json]
Без второго аргумента берёт tests/heldout/cases.json (набор рядом с тестами).
Весь проект копируется во временную папку, оригинальная база НЕ трогается.
Основной показатель: число «неверно» (цель 0)."""
import sys, os, json, shutil, io, contextlib, tempfile
SRC = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.getcwd()
_HERE = os.path.dirname(os.path.abspath(__file__))
CASES = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
    os.path.dirname(_HERE), "tests", "heldout", "cases.json")
ROOT = os.path.join(tempfile.mkdtemp(prefix="heldout_"), "Amanda")
shutil.copytree(SRC, ROOT, ignore=shutil.ignore_patterns("__pycache__", ".git", "*.amnda"))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
import teachers.lexicon as lx
lx._WIKT_PAUSE = 0
def _off(*a, **k): raise OSError("offline")
lx._http_get = _off
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher
import simulate
BASE = os.path.join(ROOT, "data", "lipid_base.json"); PRISTINE = os.path.join(ROOT, "data", "_pristine.json"); DRAFT = os.path.join(ROOT, "data", "_draft.json")
shutil.copy(BASE, PRISTINE)
cases = json.load(open(CASES, encoding="utf-8"))
tot = {"верно":0, "не знаю":0, "неверно":0}
bykind = {}
wrong = []
for t in cases["texts"]:
    shutil.copy(PRISTINE, BASE); json.dump({"entities":{}, "synapses":[]}, open(DRAFT,"w"))
    w = AmandaWriter(base_path=BASE, draft_path=DRAFT)
    with contextlib.redirect_stdout(io.StringIO()):
        TextTeacher(writer=w).train(t["text"]); w.save(); merge_learned(base_path=BASE, draft_path=DRAFT)
    for q in t["questions"]:
        try:
            r = simulate.ask(q["q"]); st = r.get("answer_status"); ans = (r.get("answer") or "").lower()
        except Exception as e:
            st, ans = "error", str(e)
        idk = st == "no_event" or "не знаю" in ans
        hit = any(s in ans for s in q["expect"]); bad = any(s in ans for s in q["forbid"])
        k = q["kind"]
        if idk: res = "верно" if k == "idk" else "не знаю"
        elif k == "idk": res = "неверно"
        else: res = "верно" if (hit and not bad) else "неверно"
        tot[res] += 1; bykind.setdefault(k, {"верно":0,"не знаю":0,"неверно":0})[res] += 1
        if res == "неверно": wrong.append((t["id"], q["q"], st, ans))
print("ИТОГО:", tot, "из", sum(tot.values()))
for k,v in bykind.items(): print(" ", k, v)
print("\nНЕВЕРНЫЕ:")
for x in wrong: print(" ", x[0], "|", x[1], "->", x[2], repr(x[3]))

shutil.rmtree(os.path.dirname(ROOT), ignore_errors=True)
