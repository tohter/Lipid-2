# -*- coding: utf-8 -*-
"""§31: учебник (ПДД) как надёжный источник знаний учителя.

Проверяем без сети и без данных проекта (мини-текст: пару пунктов ПДД
берём из `textbooks/pdd_2026`, если он есть; иначе — синтетический текст
в `tmp_path` через `textbook_fetch.save_source`):
  * `textbook_fetch.html_to_lines` чистит вёрстку страницы;
  * `textbook_fetch.save_source` + `textbook_index.build_index` +
    `textbook_index.search` индексируют и находят пункт по леммам;
  * `textbook_learn.learn` разбирает определения («"Термин" — …» →
    description + IS_A) и нормы («X запрещает Y» → PREVENTS,
    «X разрешает Y» → REL_CAN_DO, «X считается Y» → HAS_PROPERTY,
    «X обязан Y» → REQUIRES); каждое ребро с провенансом пункта;
  * `simulate.ask` на «Почему красный сигнал светофора запрещает
    движение?» отвечает по ПДД-базе, без отказа «двух участников»;
  * `question_ir.question_to_ir` склеивает многословные имена по ЛЕММАМ
    («транспортное средство» = «транспортный средство»).
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PDD_DIR = os.path.join(ROOT, "textbooks", "pdd_2026")


def _mini_pdd(tmp_path):
    """Крошечный «учебник» с теми же формами пунктов, что в ПДД."""
    from tools import textbook_fetch as tf
    slug = "mini_pdd"
    chapters = [("1", "1. Общие положения", "\n".join([
        '"Перекресток" - место пересечения, примыкания или разветвления '
        'дорог на одном уровне.',
        '"Транспортное средство" - устройство, предназначенное для '
        'перевозки по дорогам людей, грузов или оборудования.',
    ])),
        ("6", "6. Сигналы", "\n".join([
            "6.2. Круглые сигналы светофора имеют следующие значения:",
            "ЗЕЛЕНЫЙ СИГНАЛ разрешает движение;",
            "КРАСНЫЙ СИГНАЛ, в том числе мигающий, запрещает движение.",
        ])),
        ("13", "13. Перекрестки", "\n".join([
            "13.3. Перекресток, где очередность движения определяется "
            "сигналами светофора или регулировщика, считается "
            "регулируемым.",
            "При желтом мигающем сигнале или отсутствии регулировщика "
            "перекресток считается нерегулируемым, и водители обязаны "
            "руководствоваться правилами проезда нерегулируемых "
            "перекрестков.",
        ])),
    ]
    meta = {"title": "Мини-ПДД", "slug": slug, "source_type": "rules",
            "authority": "reliable", "lang": "ru"}
    tf.save_source(slug, meta, chapters, root=str(tmp_path))
    d = os.path.join(str(tmp_path), slug)
    from tools import textbook_index as ti
    st = ti.build_index(d)
    return d, st


def test_fetch_cleans_html():
    from tools import textbook_fetch as tf
    raw = ("<html><body><p>Вход в систему</p>"
           "<p>13.3. Перекресток считается регулируемым.</p>"
           "<p>(в ред. Постановления)</p>"
           "<p>Контактная информация</p><p>всё остальное</p></body></html>")
    lines = tf.html_to_lines(raw)
    assert lines == ["13.3. Перекресток считается регулируемым."]


def test_index_and_search_by_lemmas(tmp_path):
    from tools import textbook_index as ti
    d, st = _mini_pdd(tmp_path)
    assert st["clauses"] >= 6 and st["fts"] is True
    hits = ti.search(d, "красный сигнал запрещает движение", limit=3)
    assert hits and "КРАСНЫЙ СИГНАЛ" in hits[0]["text"]
    assert hits[0]["number"] == "6.2"
    hits2 = ti.search(d, "нерегулируемый перекрёсток", limit=3)
    assert any("нерегулируемым" in h["text"] for h in hits2)


def test_learn_definitions_and_norms(tmp_path):
    from tools import textbook_learn as tl
    d, _st = _mini_pdd(tmp_path)
    out = str(tmp_path / "base.json")
    res = tl.learn(d, out, log=lambda *a: None)
    base = json.load(open(out, encoding="utf-8"))
    ents = base["entities"]
    assert "перекрёсток" in ents
    assert "место пересечения" in ents["перекрёсток"]["description"]
    # провенанс определения живёт на ребре IS_A (цитата пункта)
    id2 = {v["id"]: k for k, v in ents.items()
           if isinstance(v, dict) and v.get("id")}
    edges = {(id2.get(s["source"]), id2.get(s["target"]), s["rel"]): s
             for s in base["synapses"]}
    assert ("перекрёсток", "место пересечение", "IS_A") in edges
    red = edges[("сигнал красный", "движение", "PREVENTS")]
    assert "КРАСНЫЙ СИГНАЛ" in red["quote"]
    assert red["source_type"] == "rules" and red["condition"] == "п.6.2"
    green = edges[("сигнал зелёный", "движение", "REL_CAN_DO")]
    assert "ЗЕЛЕНЫЙ СИГНАЛ" in green["quote"]
    assert ("перекрёсток", "регулируемый", "HAS_PROPERTY") in edges
    assert ("перекрёсток", "нерегулируемый", "HAS_PROPERTY") in edges
    # карантин не нужен: источник надёжный
    assert not base.get("quarantine")


def test_capital_term_uses_morphology_not_word_list():
    """§35: капс-термин распознаётся по форме и ПОС, а не по списку слов."""
    from tools import textbook_learn as tl
    # слова нет в прежнем списке терминов — всё равно распознано
    assert tl._capital_term("СИНИЙ ОГОНЬ гаснет.") == ("синий", "огонь")
    # капс-предложение, а не именная группа: последнее слово не существительное
    assert tl._capital_term("РУКА ПОДНЯТА ВВЕРХ:") is None


def test_multiword_question_ir_by_lemma():
    from lang.ru.question_ir import question_to_ir
    ents = {"транспортный средство": {"id": 10, "kind": "entity"},
            "велосипед": {"id": 11, "kind": "entity"}}
    ir = question_to_ir("Что такое транспортное средство?", ents)
    ids = [m["id"] for c in ir["clauses"] for m in c["entities"]]
    assert ids == [10]


def test_pdd_answers_why_red_signal(tmp_path):
    import simulate
    d, _st = _mini_pdd(tmp_path)
    out = str(tmp_path / "base.json")
    from tools import textbook_learn as tl
    tl.learn(d, out, text="Автомобиль подъехал к перекрёстку и "
                          "остановился на красный.", log=lambda *a: None)
    old = simulate.DATA
    try:
        simulate.DATA = out
        r = simulate.ask("Почему красный сигнал светофора запрещает "
                         "движение?")
        assert r["answer_status"] == "explained"
        low = r["answer"].lower()
        assert "красный сигнал" in low and "запрещает движение" in low
        # и вопрос «почему он остановился» по тексту
        r2 = simulate.ask("Автомобиль подъехал к перекрёстку и остановился "
                          "на красный. Почему он остановился?")
        assert r2["answer_status"] == "explained"
        assert "красный сигнал запрещает движение" in r2["answer"].lower()
        # определения из ПДД
        r3 = simulate.ask("Что такое перекрёсток?")
        assert r3["answer_status"] == "explained"
        assert "место пересечения" in r3["answer"].lower()
    finally:
        simulate.DATA = old


@pytest.mark.skipif(not os.path.isdir(PDD_DIR),
                    reason="нет textbooks/pdd_2026 (скачивается tools/textbook_fetch.py)")
def test_real_pdd_answers():
    import simulate
    import tempfile
    from tools import textbook_learn as tl
    d = tempfile.mkdtemp(prefix="pdd_test_")
    out = os.path.join(d, "base.json")
    tl.learn(PDD_DIR, out, log=lambda *a: None)
    base = json.load(open(out, encoding="utf-8"))
    id2 = {v["id"]: k for k, v in base["entities"].items()
           if isinstance(v, dict) and v.get("id")}
    rel = {(id2.get(s["source"]), id2.get(s["target"]), s["rel"])
           for s in base["synapses"]}
    assert ("перекрёсток", "регулируемый", "HAS_PROPERTY") in rel
    assert ("перекрёсток", "нерегулируемый", "HAS_PROPERTY") in rel
    assert ("сигнал красный", "движение", "PREVENTS") in rel
    old = simulate.DATA
    try:
        simulate.DATA = out
        r = simulate.ask("Почему красный сигнал светофора запрещает "
                         "движение?")
        assert r["answer_status"] == "explained"
        assert "красный сигнал запрещает движение" in r["answer"].lower()
        r2 = simulate.ask("Что такое водитель?")
        assert r2["answer_status"] == "explained"
        assert "лицо" in r2["answer"].lower()
    finally:
        simulate.DATA = old


@pytest.mark.skipif(not os.path.isdir(PDD_DIR),
                    reason="нет textbooks/pdd_2026 (скачивается tools/textbook_fetch.py)")
def test_relevant_learning_from_story(tmp_path):
    """С текстом обучения учитель читает не весь учебник, а нужные пункты.

    Сид — понятия рассказа («автомобиль», «перекрёсток», «остановиться»,
    «красный»). Находятся определение перекрёстка, норма про красный
    сигнал (п.6.2) и по заголовку пункта — связь «сигнал ~ светофор».
    В базу не попадают чужие понятия учебника (обочина, переезд,
    пассажир, маячок), зато появляется карточка источника (ПДД).
    """
    from tools import textbook_learn as tl
    out = str(tmp_path / "relevant.json")
    text = ("Автомобиль подъехал к перекрёстку и остановился на красный. "
            "Почему он остановился?")
    tl.learn(PDD_DIR, out, text=text, log=lambda *a: None)
    base = json.load(open(out, encoding="utf-8"))
    ents = base["entities"]
    # компактно: не весь учебник (полный режим даёт 100+ сущностей)
    assert len(ents) <= 30
    assert len(base["synapses"]) <= 15
    for name in ("автомобиль", "перекрёсток", "красный", "остановиться",
                 "светофор", "сигнал", "сигнал красный", "движение"):
        assert name in ents, "нет нужного понятия: %s" % name
    for name in ("обочина", "железнодорожный переезд", "пассажир",
                 "маячок"):
        assert name not in ents, "в базу попало чужое понятие: %s" % name
    id2 = {v["id"]: k for k, v in ents.items()
           if isinstance(v, dict) and v.get("id")}
    edges = {(id2.get(s["source"]), id2.get(s["target"]), s["rel"]): s
             for s in base["synapses"]}
    red = edges[("сигнал красный", "движение", "PREVENTS")]
    assert "КРАСНЫЙ СИГНАЛ" in red["quote"]
    assert red["condition"] == "п.6.2" and red["source_type"] == "rules"
    assert ("перекрёсток", "место пересечение", "IS_A") in edges
    # сигнал ~ светофор из заголовка п.6.2, с провенансом
    sig = ents["сигнал"]
    assert "светофор" in (sig.get("relate") or [])
    assert (sig.get("relate_meta") or {}).get("светофор", {}).get("quote")
    # цепочка из п.13.3: регулируемый перекрёсток определяется сигналами
    # светофора или регулировщика (только грамматика, без списка слов)
    per = ents["перекрёсток"]
    assert {"регулировщик", "светофор", "сигнал"} <= set(
        per.get("relate") or [])
    per_meta = per.get("relate_meta") or {}
    assert (per_meta.get("регулировщик") or {}).get("quote")
    assert "регулировщик" in ents and ents["регулировщик"].get("description")
    # карточка источника — название из meta.json (ПДД)
    src = [k for k, v in ents.items() if isinstance(v, dict)
           and "Правила дорожного движения" in (v.get("description") or "")]
    assert src, "нет карточки источника ПДД"
    assert any("пдд" in str(s).lower()
               for s in ents[src[0]].get("synonyms", []))
    # ответы по компактной базе сохраняются
    import simulate
    old = simulate.DATA
    try:
        simulate.DATA = out
        r = simulate.ask("Почему красный сигнал светофора запрещает "
                         "движение?")
        assert r["answer_status"] == "explained"
        assert "красный сигнал запрещает движение" in r["answer"].lower()
        r2 = simulate.ask(text)
        assert r2["answer_status"] == "explained"
        assert "красный сигнал запрещает движение" in r2["answer"].lower()
        r3 = simulate.ask("Что такое перекрёсток?")
        assert r3["answer_status"] == "explained"
        assert "место пересечения" in r3["answer"].lower()
    finally:
        simulate.DATA = old
