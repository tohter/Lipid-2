# -*- coding: utf-8 -*-
"""РЕЖИМ ТЕНИ (Фаза 5): сравнивает старый путь понималки (_encyclopedic_answer)
с новым Thinker (engine/questions.py) на отложенном наборе.

Запуск:  python tools/shadow_thinker.py [/путь/к/Amanda] [путь/к/cases.json]

НЕ меняет поведение движка — только читает и печатает. Основной путь
simulate.ask() не трогается; Thinker зовём параллельно на том же графе.

Вывод:
  - метрики старого пути (верно / не знаю / неверно);
  - метрики Thinker (по тем же правилам);
  - таблица расхождений: где старый и новый ответили по-разному.
"""
import sys, os, json, shutil, io, contextlib, tempfile

SRC = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.getcwd()
CASES = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "NEW_TASK", "cases.json")

ROOT = os.path.join(tempfile.mkdtemp(prefix="shadow_"), "Amanda")
shutil.copytree(SRC, ROOT, ignore=shutil.ignore_patterns(
    "__pycache__", ".git", "*.amnda"))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import teachers.lexicon as lx
lx._WIKT_PAUSE = 0
def _off(*a, **k): raise OSError("offline")
lx._http_get = _off

from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher
from engine.questions import Thinker
import simulate

BASE = os.path.join(ROOT, "data", "lipid_base.json")
PRISTINE = os.path.join(ROOT, "data", "_pristine.json")
DRAFT = os.path.join(ROOT, "data", "_draft.json")
shutil.copy(BASE, PRISTINE)
cases = json.load(open(CASES, encoding="utf-8"))


def metric(res):
    return {"верно": 0, "не знаю": 0, "неверно": 0, "error": 0}.get(res, 0)


def grade(q, status, ans):
    """Та же логика оценки, что в run_heldout.py."""
    ans = (ans or "").lower()
    idk = status == "no_event" or "не знаю" in ans
    hit = any(s in ans for s in q["expect"])
    bad = any(s in ans for s in q["forbid"])
    k = q["kind"]
    if idk:
        return "верно" if k == "idk" else "не знаю"
    if k == "idk":
        return "неверно"
    return "верно" if (hit and not bad) else "неверно"


def run_thinker(graph, ctx, qtext):
    """Thinker напрямую (минуя глобальный кеш get_thinker)."""
    try:
        t = Thinker(graph, ctx)
        a = t.answer(qtext)
        status = "explained" if a.confidence and a.answer != "Не знаю" else "no_event"
        return status, a.answer or ""
    except Exception as e:
        return "error", str(e)


old_tot = {"верно": 0, "не знаю": 0, "неверно": 0}
new_tot = {"верно": 0, "не знаю": 0, "неверно": 0}
divergences = []
n = 0

for t in cases["texts"]:
    shutil.copy(PRISTINE, BASE)
    json.dump({"entities": {}, "synapses": []}, open(DRAFT, "w"))
    w = AmandaWriter(base_path=BASE, draft_path=DRAFT)
    with contextlib.redirect_stdout(io.StringIO()):
        TextTeacher(writer=w).train(t["text"])
        w.save()
        merge_learned(base_path=BASE, draft_path=DRAFT)

    ctx, handler, graph = simulate._build_engine()

    for q in t["questions"]:
        n += 1
        # старый путь — через simulate.ask (он сам компилит базу)
        try:
            r = simulate.ask(q["q"])
            o_status = r.get("answer_status")
            o_ans = r.get("answer") or ""
        except Exception as e:
            o_status, o_ans = "error", str(e)
        # новый путь — на том же движке, что построили выше
        n_status, n_ans = run_thinker(graph, ctx, q["q"])

        o_g = grade(q, o_status, o_ans)
        n_g = grade(q, n_status, n_ans)
        old_tot[o_g] = old_tot.get(o_g, 0) + 1
        new_tot[n_g] = new_tot.get(n_g, 0) + 1

        if o_g != n_g or (o_status != n_status):
            divergences.append((t["id"], q["q"], q["kind"],
                                o_g, o_status, o_ans,
                                n_g, n_status, n_ans))

print(f"всего вопросов: {n}\n")
print("СТАРЫЙ путь:", old_tot)
print("THINKER    :", new_tot, "\n")
print(f"расхождений: {len(divergences)}\n")
for x in divergences:
    print(f"[{x[0]}] {x[2]} | {x[1]}")
    print(f"    старый {x[3]:7} ({x[4]}) {x[5]!r}")
    print(f"    thinker{ x[6]:7} ({x[7]}) {x[8]!r}")

shutil.rmtree(os.path.dirname(ROOT), ignore_errors=True)
