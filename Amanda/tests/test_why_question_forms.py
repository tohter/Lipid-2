# -*- coding: utf-8 -*-
"""§27 п.9: вопросы к текстам не только формы «A глагол B».

1. «Почему <действие> плохо?» — отдельная форма оценки: ответ по
   последствию из ребра (DECREASES для «плохо», INCREASES для «хорошо»).
2. Многословный субъект с родительным («нарушение доверия усиливает
   тревожность»): головы ищутся вокруг глагола, а не первые два имени.
3. Недоговорённая форма («почему вызывать конфликт?») — честно «не знаю».
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _base(entities, synapses):
    return {"entities": entities, "synapses": synapses, "quarantine": []}


def test_why_eval_bad_uses_decreasing_edge():
    from lang.ru.think_why import think_why
    base = _base(
        {"потерять": {"id": 1, "kind": "action"},
         "доверие": {"id": 2, "kind": "entity"}},
        [{"source": 1, "target": 2, "rel": "DECREASES", "weight": 200,
          "quote": "Потерять доверие плохо.", "source_type": "text"}])
    r = think_why("Почему потерять доверие плохо?", base)
    assert r["found"], r
    assert "потерять" in r["answer"] and "уменьшает" in r["answer"]
    assert "довери" in r["answer"]
    assert r["quotes"]
    # без оценки это не «почему связь» — честно молчим
    r2 = think_why("Почему потерять доверие?", base)
    assert r2["found"] is False


def test_why_eval_good_uses_increasing_edge():
    from lang.ru.think_why import think_why
    base = _base(
        {"сохранять": {"id": 1, "kind": "action"},
         "доверие": {"id": 2, "kind": "entity"}},
        [{"source": 1, "target": 2, "rel": "INCREASES", "weight": 200,
          "quote": "Сохранять доверие хорошо.", "source_type": "text"}])
    r = think_why("Почему сохранять доверие хорошо?", base)
    assert r["found"], r
    assert "увеличивает" in r["answer"]


def test_why_link_skips_genitive_dependent_of_subject():
    from lang.ru.think_why import think_why
    base = _base(
        {"нарушение": {"id": 1, "kind": "entity"},
         "доверие": {"id": 2, "kind": "entity"},
         "тревожность": {"id": 3, "kind": "entity"}},
        [{"source": 1, "target": 3, "rel": "INCREASES", "weight": 200,
          "quote": "Нарушение доверия усиливает тревожность.",
          "source_type": "text"}])
    r = think_why("Почему нарушение доверия усиливает тревожность?", base)
    assert r["found"], r
    assert "нарушение" in r["answer"] and "тревожность" in r["answer"]


def test_why_link_subject_object_around_verb_requires_edge():
    from lang.ru.think_why import think_why
    base = _base(
        {"восстановление": {"id": 1, "kind": "entity"},
         "доверие": {"id": 2, "kind": "entity"},
         "последовательность": {"id": 3, "kind": "entity"}},
        [{"source": 1, "target": 3, "rel": "REQUIRES", "weight": 200,
          "quote": "Восстановление доверия требует последовательности.",
          "source_type": "text"}])
    r = think_why("Почему восстановление доверия требует "
                  "последовательности?", base)
    assert r["found"], r
    assert "восстановление" in r["answer"]


def test_bare_infinitive_question_without_result_is_honest_unknown():
    """«Почему вызывать конфликт?» — нет субъекта/последствия → не знаю."""
    from lang.ru.think_why import think_why
    base = _base(
        {"вызывать": {"id": 1, "kind": "action"},
         "конфликт": {"id": 2, "kind": "entity"}},
        [{"source": 1, "target": 2, "rel": "CAUSES", "weight": 200,
          "quote": "Вызывать конфликт рискованно.", "source_type": "text"}])
    r = think_why("Почему вызывать конфликт?", base)
    assert r["found"] is False and not r["answer"]
