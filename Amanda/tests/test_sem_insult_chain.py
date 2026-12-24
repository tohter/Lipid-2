# -*- coding: utf-8 -*-
"""ОСКОРБЛЕНИЕ КАК ЦЕПОЧКА: тег [sem:neg] -> bad -> обида -> отомстить.

Проверяем то, что собрано поверх учителя:
1. `sem:neg` в properties карточки (вес 50) даёт числовой сдвиг шкал:
   адресату оценка поднимает bad, говорящему портит «качество».
2. Переменная пересекла ступень шкалы -> рождается сущность-эмоция
   (ступень из `scales`) и её REL_AGGRESSION-рёбра = возможные действия.
3. `simulate.ask` отвечает «почему» по этой цепочке, без предметных слов
   в движке (имена шагов берутся из данных).

База собирается учителем (`tools.teach_story.build`) по рассказу
`textbooks/lessons/story_mary.txt`, затем добавляется ручной слой: персонажи
(имена собственные учитель нарочно не учит), сущности-ступени шкалы,
REL_AGGRESSION-рёбра проявлений, sem:neg у «дура».
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

STORY = os.path.join(ROOT, "textbooks", "lessons", "story_mary.txt")
QUESTION = "Почему Надя отомстила Васе?"
HISTORY = ("Вася сказал Наде, что она дура. "
           "Надя обиделась и решила ему отомстить.")

# Ступени шкалы bad: слово-ступень станет сущностью-эмоцией.
BAD_SCALE = [(0, "безразличие"), (20, "лёгкое неудовольствие"),
             (40, "раздражение"), (50, "обида"), (150, "злость"),
             (220, "агрессия")]
QUALITY_SCALE = [(0, "подлец"), (40, "плохой человек"),
                 (60, "обычный человек"), (100, "хороший человек"),
                 (160, "порядочный человек")]


def _build(tmpdir):
    """Учитель -> ручной слой -> путь к базе."""
    from tools.teach_story import build
    from tools import wiki_search as ws
    story = open(STORY, encoding="utf-8").read()
    out = os.path.join(tmpdir, "story_sem_base.json")
    row = ws.title_exact("доверие")
    lead = (row or {}).get("lead") or ""
    res = build(story, lead, out)
    base = json.load(open(out, encoding="utf-8"))
    ents = base["entities"]

    nid = max([int(m.get("id", 0)) for m in ents.values()] + [9000]) + 1
    # 1. персонажи (имена собственные — ручной слой, учитель их не учит)
    for name in ("вася", "надя", "джек", "мэри"):
        if name in ents:
            continue
        ents[name] = {"kind": "entity", "animated": True,
                      "semantic": "character", "id": nid,
                      "parent": "живой организм"}
        nid += 1
    # 2. ступени шкал — сущности (по ним рождается эмоция)
    for word in [w for _, w in BAD_SCALE + QUALITY_SCALE]:
        if word in ents:
            continue
        ents[word] = {"kind": "emotion", "semantic": "feeling",
                      "animated": False, "id": nid}
        nid += 1
    # 3. проявления эмоций (REL_AGGRESSION) — возможные действия ступени
    for step, action in (("раздражение", "отомстить"),
                         ("обида", "отомстить"), ("обида", "обидеться"),
                         ("злость", "отомстить"), ("агрессия", "отомстить")):
        if step not in ents or action not in ents:
            continue
        base["synapses"].append({
            "source": ents[step]["id"], "target": ents[action]["id"],
            "rel": "REL_AGGRESSION", "weight": 150,
            "data": {"quote": f"{step} -> {action}", "source_type": "manual",
                     "condition": "ступень шкалы -> возможное действие",
                     "origin": "manual", "confidence": 0.8}})
    # 4. тег тональности у «дура» (вес 50 — инициализация, как решил Виктор)
    ents["дура"]["properties"] = {"sem:neg": 50}
    ents["дура"]["sem:neg"] = 50
    # 5. управление глаголов (данные говорилки)
    if "отомстить" in ents:
        ents["отомстить"]["object_case"] = "datv"
    if "сказать" in ents:
        ents["сказать"]["content_joiner"] = ", что"

    # 6. ящик эмоций: шкалы, стартовые значения, правила с weight_from=sem
    emo = ents.get("эмоции")
    assert isinstance(emo, dict) and emo.get("box"), \
        "учитель не построил ящик эмоций"
    emo.setdefault("synapses", [])
    emo["variables"] = ["good", "bad", "quality"]
    emo["initial"] = {"good": 0, "bad": 0, "quality": 100}
    emo["scales"]["bad"] = [{"to": t, "word": w} for t, w in BAD_SCALE]
    emo["scales"]["quality"] = [{"to": t, "word": w}
                                for t, w in QUALITY_SCALE]
    rule_id = max([int(r.get("id", 0)) for r in emo["synapses"]] or [0]) + 1
    match = {"sem_polarity": "neg", "sem_roles": ["attribute", "object"]}
    for variable, command, target in (
            ("bad", "incr", "recipient"), ("good", "decr", "recipient"),
            ("quality", "decr", "sem_subject"), ("bad", "incr", "sem_subject")):
        emo["synapses"].append({
            "id": rule_id, "weight": 50, "weight_from": "sem",
            "match": dict(match),
            "effect": {"variable": variable, "command": command,
                       "entity": target}})
        rule_id += 1

    json.dump(base, open(out, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return res, out, base


def test_build_has_steps_and_sem_tag():
    """Собралась база: тег sem:neg в свойствах, ступени шкал — сущности."""
    d = tempfile.mkdtemp(prefix="amanda_sem_base_")
    res, out, base = _build(d)
    ents = base["entities"]
    assert ents["дура"]["properties"]["sem:neg"] == 50
    for _, word in BAD_SCALE:
        assert word in ents, f"нет ступени {word}"
    assert ents["эмоции"]["initial"]["quality"] == 100


def test_insult_moves_scales():
    """Оценка «дура»: адресату bad+, говорящему quality-."""
    import simulate
    d = tempfile.mkdtemp(prefix="amanda_sem_run_")
    _, out, _base = _build(d)
    old = simulate.DATA
    try:
        simulate.DATA = out
        r = simulate.run(HISTORY)
    finally:
        simulate.DATA = old
    emo = {e["entity"]: e for e in r["thought"]["emotions"]}
    ids = {}
    for name, meta in _base["entities"].items():
        if name in ("вася", "надя"):
            ids[name] = meta["id"]
    vasya, nadya = emo[ids["вася"]], emo[ids["надя"]]
    assert vasya["bad"] == 50, "говорящему bad не поднялся"
    assert vasya["quality"] == 50, "говорящему качество не упало"
    assert nadya["bad"] == 50, "адресату bad не поднялся"


def test_born_emotion_gives_manifestations():
    """bad=50 -> ступень «обида» -> родились проявления (отомстить)."""
    import simulate
    d = tempfile.mkdtemp(prefix="amanda_sem_born_")
    _, out, base = _build(d)
    old = simulate.DATA
    try:
        simulate.DATA = out
        r = simulate.run(HISTORY)
    finally:
        simulate.DATA = old
    born = [x for x in r["thought"]["dynamic_synapses"]
            if x.get("emotion")]
    assert born, "эмоция-сущность не родилась"
    assert any(x.get("emotion") == "обида" for x in born)
    act = base["entities"]["отомстить"]["id"]
    assert any(x.get("target") == act for x in born), \
        "у обиды нет проявления-действия"


def test_why_answers_from_emotion_chain():
    """«Почему Надя отомстила Васе?» — explained, с причиной из данных."""
    import simulate
    d = tempfile.mkdtemp(prefix="amanda_sem_why_")
    _, out, _base = _build(d)
    old = simulate.DATA
    try:
        simulate.DATA = out
        r = simulate.ask(HISTORY + " " + QUESTION)
    finally:
        simulate.DATA = old
    assert r["answer_status"] == "explained", r["answer_status"]
    ans = r["answer"].lower()
    assert "надя" in ans and "вася" in ans
    assert "обида" in ans
    struct = r["answer"]
    assert isinstance(struct, str) and "потому что" in struct
