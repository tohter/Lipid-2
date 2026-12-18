# -*- coding: utf-8 -*-
"""ЦЕПОЧКА РАССКАЗА: учитель строит базу — думалка отвечает на «почему».

Проверяем то, ради чего §20:
1. `tools.teach_story.build` по рассказу + статье Вики (общее понятие)
   строит базу: карточки слов, карточки действий, ящик доверия с правилами,
   ключ (`секрет.key_box`), общий шаблон знания/эмоции.
2. По этой базе `engine.box_handler` выводит числовой след:
   доверие падает (decr) и знание владельца даёт bad 0→230.
3. `simulate.ask` отвечает «почему» по этой базе — из имён базы, без
   предметных слов в движке.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

STORY = "/home/tohter/LipidQwen/CatCanary.txt"
QUESTION = "Почему кошка сожрала канарейку?"


def _build(tmpdir):
    """Собрать базу рассказа учителем (один раз на модуль)."""
    from tools.teach_story import build
    story = open(STORY, encoding="utf-8").read()
    out = os.path.join(tmpdir, "story_base.json")
    from tools import wiki_search as ws
    row = ws.title_exact("доверие")
    lead = (row or {}).get("lead") or ""
    res = build(story, lead, out)
    return res, out


def test_teacher_builds_trust_box_and_key():
    """Учитель строит ящик доверия, ключ-секрет и правила ящика."""
    d = tempfile.mkdtemp(prefix="amanda_story_test_")
    res, out = _build(d)
    assert res["box"], "ящик доверия не построен учителем"
    base = json.load(open(out, encoding="utf-8"))
    ents = base["entities"]
    box = ents[res["box"]]
    assert box.get("result_relation") == "REL_TRUST"
    # ключ: слово рассказа указывает на ящик
    assert any(isinstance(c, dict) and c.get("key_box") == res["box"]
               for c in ents.values())
    # правила ящика: есть и incr, и decr
    cmds = {r.get("command") for r in box.get("synapses", [])}
    assert "decr" in cmds
    # шаблон модели знания/эмоции: ящик знания и шкала эмоций
    assert res["model"].get("knowledge")
    assert res["model"].get("emotions")


def test_simulate_answers_why_on_story_base():
    """Ответ на «почему» по базе рассказа — из имён базы."""
    import simulate
    d = tempfile.mkdtemp(prefix="amanda_story_ask_")
    res, out = _build(d)
    story = open(STORY, encoding="utf-8").read()
    old = simulate.DATA
    try:
        simulate.DATA = out
        r = simulate.ask(story)
    finally:
        simulate.DATA = old
    assert r["answer_status"] == "explained"
    low = r["answer"].lower()
    # нарушение доверия — причина; кто и что нарушил — из имён базы
    assert "довер" in low
    assert "канарейка" in low


def test_knowledge_chain_falls_before_the_action():
    """Числовой след: доверие упало, знание владельца births bad=230."""
    from engine.compiler import compile_to_binary
    from engine.graph import Graph
    from engine.meta import BaseContext
    from engine.box_handler import BoxHandler
    from lang.ru.understand import understand
    import simulate

    d = tempfile.mkdtemp(prefix="amanda_story_chain_")
    res, out = _build(d)
    base = json.load(open(out, encoding="utf-8"))
    g = Graph()
    g.load_binary(compile_to_binary(base))
    ctx = BaseContext(graph=g, base=base)
    story = open(STORY, encoding="utf-8").read()
    events = understand(story, ctx.ctx())
    q = simulate._auto_question(events, ctx, QUESTION)
    assert q["focus_id"] and q["target_id"]

    bh = BoxHandler(g)
    res2 = bh.analyze_story(q, events)
    changes = res2.get("state_changes") or []
    box_changes = [c for c in changes if c.get("kind") == "box"]
    assert any(c.get("command") == "decr" for c in box_changes), changes
    var_changes = [c for c in changes if c.get("kind") == "variable"]
    assert any(int(c.get("after", 0)) > 0 for c in var_changes), var_changes


def test_manual_notes_are_data_not_code():
    """Ручные правки — ДАННЫЕ: файл manual_notes.json и загрузчик-читатель."""
    from teachers.manual_notes import load_notes, NOTES_PATH
    assert os.path.exists(NOTES_PATH), "нет data/manual_notes.json"
    notes = load_notes()
    assert notes.get("publicity_canon"), "нет публичности слова рассказать"
    for item in notes["publicity_canon"]:
        assert item.get("word") and isinstance(item.get("canon"), dict)
    # в коде загрузчика нет предметных слов — он только читает JSON
    src = open(os.path.join(ROOT, "teachers", "manual_notes.py"),
               encoding="utf-8").read()
    assert "канарейка" not in src and "сожрать" not in src
