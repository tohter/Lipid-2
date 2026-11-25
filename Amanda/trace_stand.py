#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
trace_stand.py — СТЕНДОВЫЙ отладочный движок Amanda.

Единая точка запуска наглядной трассировки. Гоняет историю (опционально с
вопросом) через АКТИВНЫЙ движок и записывает ПОШАГОВУЮ трассу в файл:
  - вход события (subj/verb/obj/recipient/about);
  - какой ТРИГГЕР сработал;
  - какие ПОЛЯ карточки прочитались и с какими значениями;
  - какие УСЛОВИЯ проверялись (прошло / споткнулось, со значением);
  - какие СИНАПСЫ отработали (from->to, вес, применённая дельта);
  - итог по каждой линии.

Всё это — наблюдательный слой ПОВЕРХ engine/active.py: поведение движка
не меняется (TRACE только пишет). База и понималка те же, что у simulate.py.

Использование:
    .venv/bin/python Amanda/trace_stand.py "История. Вопрос?"
    .venv/bin/python Amanda/trace_stand.py --file история.txt --out лог.txt
    .venv/bin/python Amanda/trace_stand.py --only синапс,условие "Текст."
Фильтр --only: только эти точки останова (вход/триггер/поле/условие/
синапс/споткнулся/итог).
"""
import os
import sys
import argparse
import datetime
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from engine.compiler import compile_file
from engine.active import ActiveEngine
from lang.ru.understand import understand
import simulate

TRACE_DIR = os.path.join(HERE, "trace")

# канонический порядок точек останова (уровней трассы)
LEVELS = ["поле", "вход", "триггер", "условие", "синапс", "споткнулся", "итог"]


def build_engine(trace: bool = True) -> ActiveEngine:
    """Компилирует базу и грузит движок из бинарника с флагом trace."""
    tmp = tempfile.mktemp(suffix=".amnda")
    try:
        compile_file(simulate.DATA, tmp)
        return ActiveEngine.from_file(tmp, trace=trace)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _format_trace(trace_lines, only=None):
    """Отфильтровать и отформатировать строки трассы.

    only: None (все) или список уровней (синапс, условие, триггер ...).
    """
    out = []
    for line in trace_lines:
        if line.startswith("[") and "]" in line:
            level = line[1:line.index("]")]
            if only and level not in only:
                continue
        out.append(line)
    return out


def run_stand(text: str, out_path: str = None, only=None) -> dict:
    """Прогнать текст, записать трассу в файл, вернуть сводку.

    text: история (+ вопрос через split_hist_question).
    out_path: куда писать трассу (None -> trace/trace_<timestamp>.txt).
    only: фильтр по уровням (None = всё).
    Возвращает {out, events, report, answer, trace_count, trace}.
    """
    # делим историю и вопрос
    hist, questions = simulate.split_hist_question(text)
    # split_hist_question возвращает пустую историю, если смеси нет.
    # Для стенда: если история пуста и вопросов нет — весь текст = история.
    if not hist and not questions:
        hist = text

    eng = build_engine(trace=True)
    ctx = simulate._ctx(eng)
    events = understand(hist, ctx)
    eng.feed(events)

    # ответ на вопрос (если есть): ДЕЛЕГИРУЕМ проверенной логике simulate.ask
    # (она собирает свой движок с TRACE=False — ответ идентичен, трасса наша)
    answer = ""
    status = "no_question"
    if questions:
        ares = simulate.ask(text)
        answer = ares["answer"]
        status = ares["answer_status"]

    # собираем трассу с фильтром
    lines = _format_trace(eng.trace, only)

    # куда писать
    os.makedirs(TRACE_DIR, exist_ok=True)
    if out_path is None:
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(TRACE_DIR, f"trace_{ts}.txt")

    report = eng.report()
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("=== СТЕНДОВЫЙ ДВИЖОК AMANDA — ТРАССА ===\n")
        f.write(f"история: {hist}\n")
        if questions:
            f.write(f"вопрос: {questions[0]}\n")
        f.write(f"фильтр: {only if only else 'все уровни'}\n")
        f.write(f"событий: {len(events)}, строк трассы: {len(lines)}\n")
        f.write("=" * 60 + "\n\n")
        for ln in lines:
            f.write(ln + "\n")
        f.write("\n" + "=" * 60 + "\n=== ИТОГОВЫЙ ОТЧЁТ (lines) ===\n")
        for ln in report["lines"]:
            f.write("  " + ln + "\n")
        f.write("\n=== НАСТРОЕНИЕ ===\n")
        for k, v in report["mood"].items():
            f.write(f"  {k}: {v}\n")
        f.write("\n=== БЛИЗОСТЬ ===\n")
        for k, v in report["closeness"].items():
            f.write(f"  {k}: {v}\n")
        f.write("\n=== ДОВЕРИЕ ===\n")
        for c in report["trust"]:
            f.write(f"  {c}\n")
        if answer:
            f.write("\n=== ОТВЕТ (" + status + ") ===\n  " + answer + "\n")

    return {
        "out": out_path,
        "events": events,
        "report": report,
        "answer": answer,
        "status": status,
        "trace": lines,
        "trace_count": len(lines),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Стендовый отладочный движок Amanda")
    ap.add_argument("text", nargs="?", help="история (+ вопрос)")
    ap.add_argument("--file", help="файл с историей вместо аргумента")
    ap.add_argument("--out", help="куда писать трассу (по умолчанию trace/)")
    ap.add_argument("--only", help="только эти уровни: синапс,условие,...")
    args = ap.parse_args(argv)

    if args.file:
        with open(args.file, encoding="utf-8") as f:
            text = f.read().strip()
    elif args.text:
        text = args.text
    else:
        print("Укажите историю (текст или --file).", file=sys.stderr)
        return 2

    only = [s.strip() for s in args.only.split(",")] if args.only else None
    res = run_stand(text, out_path=args.out, only=only)

    print(f"трасса -> {res['out']}")
    print(f"событий: {len(res['events'])}, строк трассы: {res['trace_count']}")
    print("--- LINES ---")
    for ln in res["report"]["lines"]:
        print(" ", ln)
    if res["answer"]:
        print(f"--- ОТВЕТ ({res['status']}) ---")
        print(" ", res["answer"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
