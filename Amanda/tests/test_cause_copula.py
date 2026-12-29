# -*- coding: utf-8 -*-
"""§38: именные причинные связки, «выражаться в», «следовать из».

Три рамки, которых понималке не хватало:

1. «X является ПРИЧИНОЙ Y»            → CAUSES (X → Y)
   «X является СЛЕДСТВИЕМ/РЕЗУЛЬТАТОМ/ПОСЛЕДСТВИЕМ Y» → CAUSES (Y → X)
2. «X выражается в Y»                 → HAS_PROPERTY (паритет с «проявляется в»)
3. «X следует из Y»                   → DEPENDS_ON (не CAUSES)

До правки общая рамка «являться + твор. → IS_A» давала вырожденное
`курение -[IS_A]-> причина` (проверено ШАГ 0 задания).

Лучше пропустить, чем соврать: без объекта ребра нет; «следует отметить» —
модальность, а не следование; «служить источником» — не связь.
"""
import json
import os
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

os.environ.setdefault("AMANDA_OFFLINE", "1")


def _draft(text):
    """Учитель читает текст в ПУСТУЮ временную базу (копии, не оригиналы)."""
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher

    tmp = tempfile.mkdtemp()
    base_path = os.path.join(tmp, "base.json")
    draft_path = os.path.join(tmp, "draft.json")
    empty = json.dumps({"entities": {}, "synapses": []})
    for p in (base_path, draft_path):
        with open(p, "w", encoding="utf-8") as f:
            f.write(empty)
    writer = AmandaWriter(base_path=base_path, draft_path=draft_path)
    teacher = TextTeacher(writer=writer)
    stats = teacher.train(text)
    return writer.draft, stats


def _edges(draft, rel=None):
    """Рёбра черновика как (слово-источник, отношение, слово-цель)."""
    names = {}
    for w, card in (draft.get("entities") or {}).items():
        names[card.get("id")] = w
    out = []
    for s in draft.get("synapses") or []:
        if rel and s.get("rel") != rel:
            continue
        out.append((names.get(s.get("source")), s.get("rel"),
                    names.get(s.get("target")), s))
    return out


# ── 1. «X является причиной Y» → CAUSES X → Y ───────────────────────────

def test_cause_noun_gives_causes():
    draft, _ = _draft("Курение является причиной рака.")
    causes = _edges(draft, "CAUSES")
    assert ("курение", "CAUSES", "рак", None)[:3] in [
        e[:3] for e in causes], causes


def test_cause_noun_edge_has_provenance():
    """Каждое ребро с провенансом: quote = предложение."""
    draft, _ = _draft("Курение является причиной рака.")
    causes = _edges(draft, "CAUSES")
    assert causes, "ребра CAUSES нет"
    quote = (causes[0][3].get("quote") or "").lower()
    assert "курение" in quote and "причин" in quote, quote


# ── 2. «X является следствием Y» → CAUSES Y → X (направление!) ──────────

@pytest.mark.parametrize("word", ["следствием", "результатом",
                                 "последствием"])
def test_effect_noun_reverses_direction(word):
    draft, _ = _draft("Рак является %s курения." % word)
    causes = _edges(draft, "CAUSES")
    assert ("курение", "CAUSES", "рак") in [e[:3] for e in causes], causes


# ── 3. без объекта — рёбер нет ─────────────────────────────────────────

def test_cause_noun_without_object_gives_nothing():
    draft, _ = _draft("Курение является причиной.")
    assert not _edges(draft), _edges(draft)


# ── 4. «служить источником» — не связь (анти-тест) ─────────────────────

def test_istochnik_is_not_a_cause_link():
    draft, _ = _draft("Вода служит источником жизни.")
    assert not _edges(draft), _edges(draft)


# ── 5. «выражается в» → HAS_PROPERTY ──────────────────────────────────

def test_vyrazhaetsya_gives_has_property():
    draft, _ = _draft("Агрессия выражается в крике.")
    assert ("агрессия", "HAS_PROPERTY", "крик") in [
        e[:3] for e in _edges(draft, "HAS_PROPERTY")], _edges(draft)


# ── 6. «следовать из» → DEPENDS_ON; «следует отметить» — нет ───────────

def test_sledovat_iz_gives_depends_on():
    draft, _ = _draft("Из курения следует вывод.")
    assert ("вывод", "DEPENDS_ON", "курение") in [
        e[:3] for e in _edges(draft, "DEPENDS_ON")], _edges(draft)


def test_sledovat_iz_is_not_causes():
    """Причинность не утверждаем (прецедент «коррелирует с»)."""
    draft, _ = _draft("Из курения следует вывод.")
    assert not _edges(draft, "CAUSES"), _edges(draft, "CAUSES")


def test_sleduet_otmetit_is_modality_not_link():
    draft, _ = _draft("Следует отметить важность.")
    assert not _edges(draft), _edges(draft)


def test_this_pronoun_is_not_an_argument():
    """«Из этого следует вывод»: «этого» — местоимение, а служебное слово
    аргументом связи не бывает (железное правило _arg_ok). Лучше без ребра,
    чем ребро на «это»."""
    draft, _ = _draft("Из этого следует вывод.")
    assert not _edges(draft), _edges(draft)


# ── 7. «являться» с причиной/следствием НЕ даёт IS_A ──────────────────

@pytest.mark.parametrize("text", [
    "Курение является причиной рака.",
    "Рак является следствием курения.",
])
def test_copula_did_not_fall_into_is_a(text):
    draft, _ = _draft(text)
    assert not _edges(draft, "IS_A"), _edges(draft, "IS_A")


# ── словари в lang/ru (единый источник правды) ────────────────────────

def test_cause_words_live_in_teacher_words():
    from lang.ru import teacher_words as tw
    assert "причина" in tw._CAUSE_NOUNS
    assert set(tw._EFFECT_NOUNS) == {"следствие", "результат",
                                     "последствие"}
    # «источник» НЕ добавлять: «служить источником» ребра не даёт
    assert "источник" not in tw._CAUSE_NOUNS
    assert "источник" not in tw._EFFECT_NOUNS


def test_frames_hold_new_link_verbs():
    from lang.ru import frames as lv
    assert lv.link_type("выражаться") == "HAS_PROPERTY"
    assert lv.link_obj_case("выражаться") == "loct"
    assert lv.link_type("следовать") == "DEPENDS_ON"
    assert lv.link_obj_case("следовать") == "gent"
