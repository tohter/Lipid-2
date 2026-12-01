#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
trace_stand.py — СТЕНДОВЫЙ ЖУРНАЛ РАБОТЫ ДВИЖКА Amanda (без вопроса).

Показывает, КАК современный движок (BoxHandler) строит мир по ОДНОМУ
рассказу: событие за событием, с полной математикой. Без обработчика
вопроса — только чистая симуляция истории.

Для каждого шага (события) стенд показывает:
  - само событие понималки (кто, что, кому, о чём, публичность, настроение);
  - какие синапсы ящиков сработали и с какой математикой:
        близость(9001): set 50   «жила»         0 -> 50
        близость(9001): incr 50  «играла»      50 -> 100
        доверие(9005):  incr 160 «поделилась»   0 -> 160
    (команда, вес из базы, значение ДО -> ПОСЛЕ);
  - как менялись переменные персонажей (эмоции good/bad) на этом шаге.

В конце — итоговые переменные персонажей (эмоции + шкала, стеки знаний,
ожидания) и динамические связи source -> target (rel, weight).

Всё это наблюдательный слой поверх числового движка: стенд читает
box_handler.analyze_story. Слова движок не знает — стенд подписывает
числа человеческими метками из базы только для наглядности.

Использование:
    .venv/bin/python Amanda/trace_stand.py "История."
    .venv/bin/python Amanda/trace_stand.py --file история.txt --out лог.txt
    .venv/bin/python Amanda/trace_stand.py --emit-json "История."
"""
import os
import sys
import json
import argparse
import datetime
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from engine.compiler import compile_file
from engine.meta import BaseContext
from engine.graph import Graph
from engine.box_handler import BoxHandler
from lang.ru.understand import understand
import simulate

TRACE_DIR = os.path.join(HERE, "trace")

_LABELS = None


def _labels():
    """Словарь id -> лемма для читаемой трассы (движок — числа, подписи лишь
    для человека)."""
    global _LABELS
    if _LABELS is not None:
        return _LABELS
    _LABELS = {}
    try:
        with open(simulate.DATA, encoding="utf-8") as f:
            base = json.load(f)
        for lem, meta in base["entities"].items():
            if meta.get("id") is not None:
                _LABELS[int(meta["id"])] = lem
    except Exception:
        pass
    return _LABELS


def _name(eid: int) -> str:
    _EXTRA = {9502: "партнёр знает секрет"}
    if eid in _EXTRA:
        return _EXTRA[eid]
    return _labels().get(eid, str(eid))


def _box_label(box_id: int) -> str:
    """Читаемая метка ящика по id (близость/доверие/...)."""
    for name, meta in _labels().items():
        pass
    try:
        with open(simulate.DATA, encoding="utf-8") as f:
            base = json.load(f)
        for lem, meta in base["entities"].items():
            if meta.get("id") == box_id:
                return lem
    except Exception:
        pass
    return f"box{box_id}"


def _scale_word(kind: str, value: int) -> str:
    try:
        with open(simulate.DATA, encoding="utf-8") as f:
            emo = json.load(f)["entities"].get("emotions", {})
        steps = emo.get("scales", {}).get(kind, [])
        for row in steps:
            if value <= int(row["to"]):
                return row["word"]
        # значение выше последней ступени -> последнее слово (bad=230 при
        # последней ступени «агрессия» to=220 всё равно «агрессия»)
        if steps:
            return steps[-1]["word"]
    except Exception:
        pass
    return str(value)


def _build(history: str):
    """Собрать современный прогон рассказа: события + BoxHandler + фокус.

    Возвращает (box_handler, question, events). Фокус/таргет определяется по
    событиям: первый анимированный субъект -> focus, его партнёр -> target.
    """
    tmp = tempfile.mktemp(suffix=".amnda")
    try:
        compile_file(simulate.DATA, tmp)
        graph = Graph()
        graph.load_file(tmp)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    ctx = BaseContext(graph)
    events = understand(history, ctx.ctx())
    anim = ctx.animated
    # автофокус: первый анимированный субъект и его партнёр
    focus = target = 0
    for ev in events:
        s = int(ev.get("subject", 0))
        p = int(ev.get("recipient", ev.get("obj", 0)))
        if s in anim and p in anim:
            focus, target = s, p
            break
    handler = BoxHandler(graph)
    question = {"flags": ["relations"], "focus_id": focus, "target_id": target,
                "question_action": 0}
    return handler, question, events


def _json_safe(obj):
    """Сделать числовой thought пригодным для json.dump: кортежные ключи
    (у expectations) превратить в строки, списки/словари пройти рекурсивно."""
    if isinstance(obj, dict):
        return {"| ".join(str(k)) if isinstance(k, tuple) else str(k):
                _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return obj


def _render_step(journal_step, matched_this, box_states_this, events):
    """Один шаг журнала: событие + математика сработавших синапсов + эмоции."""
    idx = journal_step.get("event_index")
    out = []
    ev = events[idx] if 0 <= idx < len(events) else {}
    mood = ", ".join(f"{_name(m)}" for m in ev.get("mood", [])) or "-"
    out.append(f"──── ШАГ #{idx} ────")
    out.append(f"  событие: {_name(ev.get('subject'))} {ev.get('verb_word')}"
               f" -> {_name(ev.get('recipient') or ev.get('obj'))}"
               f" | about={_name(ev.get('about'))}({ev.get('about')})"
               f" | aud={ev.get('audience_id')} | mood=[{mood}]"
               f"{' | НЕГАЦИЯ' if ev.get('negated') else ''}")
    if matched_this:
        out.append("  математика (сработавшие синапсы):")
        for ms in matched_this:
            box = _box_label(ms.get("box_id"))
            out.append(
                f"    {box}({ms.get('box_id')}): {ms.get('command')} "
                f"{ms.get('weight')}  [{_scope_repr(ms.get('scope'))}] "
                f"{ms.get('before')} -> {ms.get('after')}")
    else:
        out.append("  математика: (ни один синапс не сработал)")
    # изменение переменных персонажей (эмоции) на этом шаге
    before = {e["entity"]: e for e in journal_step.get("before", [])}
    after = {e["entity"]: e for e in journal_step.get("after", [])}
    deltas = []
    for eid in sorted(after):
        b, a = before.get(eid, {}), after[eid]
        if b.get("good") != a.get("good") or b.get("bad") != a.get("bad"):
            deltas.append(f"{_name(eid)}: good {b.get('good')}->{a.get('good')}, "
                          f"bad {b.get('bad')}->{a.get('bad')}")
    if deltas:
        out.append("  переменные персонажей (эмоции) на шаге:")
        for d in deltas:
            out.append("    " + d)
    return out


def _scope_repr(scope):
    if not scope:
        return ""
    return ", ".join(f"{_name(v)}({v})" for v in scope)


def _render_final(thought):
    out = []
    out.append("")
    out.append("════ ИТОГОВЫЕ ПЕРЕМЕННЫЕ ПЕРСОНАЖЕЙ ════")
    out.append("ЭМОЦИИ good/bad (со шкалой):")
    for e in sorted(thought.get("emotions", []), key=lambda x: x["entity"]):
        g, b = e.get("good", 0), e.get("bad", 0)
        if not g and not b:
            # Сущность из базы, ни разу не участвовавшая в событиях рассказа:
            # не печатаем её в рентгене (иначе там всплывают лиса/ёж и др.).
            continue
        out.append(f"  {_name(e['entity'])}: good={g} ({_scale_word('good', g)}), "
                   f"bad={b} ({_scale_word('bad', b)})")
    out.append("ЗНАНИЯ (стеки по событию):")
    know = thought.get("knowledge", {})
    any_k = False
    for eid in sorted(know, key=lambda x: int(x)):
        if know[eid]:
            any_k = True
            out.append(f"  {_name(eid)}:")
            for k in know[eid]:
                out.append(f"    - content={_name(k.get('content'))}({k.get('content')}), "
                           f"about={_name(k.get('about'))}({k.get('about')}), "
                           f"событие #{k.get('event_index')}")
    if not any_k:
        out.append("  (знаний нет)")
    out.append("ОЖИДАНИЯ (неразглашение):")
    exp = thought.get("expectations", {})
    if exp:
        for (owner, about) in sorted(exp, key=lambda x: (int(x[0]), int(x[1]))):
            out.append(f"  {_name(owner)} ожидает неразглашения по "
                       f"«{_name(about)}»({about})")
    else:
        out.append("  (ожиданий нет)")
    out.append("")
    out.append("════ ИТОГОВЫЕ ЯЩИКИ (box_states) ════")
    for st in thought.get("box_states", []):
        scope = ", ".join(f"{k}={_name(v)}({v})" for k, v in st.get("scope", {}).items())
        out.append(f"  {_box_label(st.get('box_id'))}({st.get('box_id')}): "
                   f"value={st.get('value')}  scope=[{scope}]")
    out.append("")
    out.append("════ ДИНАМИЧЕСКИЕ СВЯЗИ (dynamic_synapses) ════")
    for dy in thought.get("dynamic_synapses", []):
        about = f", about={_name(dy['about'])}({dy['about']})" if dy.get("about") else ""
        out.append(f"  {_name(dy.get('source'))} -[{dy.get('rel')}]-> "
                   f"{_name(dy.get('target'))} | weight={dy.get('weight')}{about}")
    return out


def run_stand(text: str, out_path: str = None, emit_json: bool = False) -> dict:
    """Прогнать рассказ через современный движок, записать пошаговый журнал.

    text: только история (без вопроса). out_path: куда писать (None ->
    trace/trace_<timestamp>.txt). emit_json: доп. писать числовой thought.
    """
    handler, question, events = _build(text)
    thought = handler.analyze_story(question, events)

    matched_by_event = {}
    for ms in thought.get("matched_synapses", []):
        matched_by_event.setdefault(int(ms.get("event_index", -1)), []).append(ms)
    journal = thought.get("journal", [])

    os.makedirs(TRACE_DIR, exist_ok=True)
    if out_path is None:
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(TRACE_DIR, f"trace_{ts}.txt")

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("=== СТЕНДОВЫЙ ЖУРНАЛ ДВИЖКА AMANDA (без вопроса) ===\n")
        f.write(f"история: {text}\n")
        f.write(f"событий: {len(events)}, перспектива: "
                f"{_name(question['focus_id'])} -> {_name(question['target_id'])}\n")
        f.write("=" * 64 + "\n\n")
        for step in journal:
            idx = step.get("event_index")
            for ln in _render_step(step, matched_by_event.get(idx, []), None, events):
                f.write(ln + "\n")
            f.write("\n")
        for ln in _render_final(thought):
            f.write(ln + "\n")
        f.write("\n=== КОНЕЦ ЖУРНАЛА ===\n")

    out_json = None
    if emit_json:
        out_json = out_path + ".json"
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump(_json_safe(thought), f, ensure_ascii=False, indent=1)

    return {
        "out": out_path,
        "out_json": out_json,
        "events": events,
        "thought": thought,
        "focus": question["focus_id"],
        "target": question["target_id"],
        "journal_rows": len(journal),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Стендовый журнал движка Amanda")
    ap.add_argument("text", nargs="?", help="история")
    ap.add_argument("--file", help="файл с историей вместо аргумента")
    ap.add_argument("--out", help="куда писать (по умолчанию trace/)")
    ap.add_argument("--emit-json", action="store_true",
                    help="дополнительно писать числовой thought в .json")
    args = ap.parse_args(argv)

    if args.file:
        with open(args.file, encoding="utf-8") as f:
            text = f.read().strip()
    elif args.text:
        text = args.text
    else:
        print("Укажите историю (текст или --file).", file=sys.stderr)
        return 2

    res = run_stand(text, out_path=args.out, emit_json=args.emit_json)

    print(f"журнал -> {res['out']}")
    if res["out_json"]:
        print(f"json   -> {res['out_json']}")
    print(f"событий: {len(res['events'])}, журнал: {res['journal_rows']} шагов, "
          f"перспектива: {_name(res['focus'])} -> {_name(res['target'])}")
    for ln in _render_final(res["thought"]):
        print(ln)
    return 0


if __name__ == "__main__":
    sys.exit(main())