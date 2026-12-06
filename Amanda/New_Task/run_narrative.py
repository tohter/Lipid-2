# -*- coding: utf-8 -*-
"""Прогон нарративных ловушек. Запуск: python run_narrative.py /путь/к/Amanda [narrative_cases.json]
Проект копируется во временную папку, оригинальная база НЕ трогается.
Жёсткий показатель: ЛОЖНЫЕ ЗНАНИЯ (kind=idk, ответ explained). Цель 0."""
import sys, os, json, shutil, io, contextlib, tempfile
SRC = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.getcwd()
CASES = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "narrative_cases.json")
ROOT = os.path.join(tempfile.mkdtemp(prefix="narr_"), "Amanda")
shutil.copytree(SRC, ROOT, ignore=shutil.ignore_patterns("__pycache__", ".git", "*.amnda"))
sys.path.insert(0, ROOT); os.chdir(ROOT)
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
tot = {"ложные знания": 0, "верно": 0, "не знаю (допустимо)": 0, "провал обучения": 0, "неверно": 0}
bad = []
for u in cases["units"]:
    shutil.copy(PRISTINE, BASE)
    for text in u["texts"]:
        json.dump({"entities": {}, "synapses": []}, open(DRAFT, "w"))
        w = AmandaWriter(base_path=BASE, draft_path=DRAFT)
        with contextlib.redirect_stdout(io.StringIO()):
            TextTeacher(writer=w).train(text); w.save(); merge_learned(base_path=BASE, draft_path=DRAFT)
    for p in u["probes"]:
        try:
            r = simulate.ask(p["q"]); st = r.get("answer_status"); ans = (r.get("answer") or "").lower()
        except Exception as e:
            st, ans = "error", str(e)
        idk = st == "no_event" or "не знаю" in ans
        hit = any(s in ans for s in p["expect"]); forb = any(s in ans for s in p["forbid"])
        k = p["kind"]
        if k == "idk":
            res = "верно" if idk else "ложные знания"
        elif k == "learn_optional":
            res = "не знаю (допустимо)" if idk else ("верно" if hit and not forb else "неверно")
        else:
            res = "провал обучения" if idk or not hit else "верно"
        tot[res] += 1
        if res in ("ложные знания", "неверно", "провал обучения"): bad.append((u["id"], p["q"], res, ans))
print("ИТОГО:", tot, "из", sum(tot.values()))
print("\nПРОБЛЕМЫ:")
for b in bad: print(" ", b[0], "|", b[1], "->", b[2], repr(b[3]))
shutil.rmtree(os.path.dirname(ROOT), ignore_errors=True)
