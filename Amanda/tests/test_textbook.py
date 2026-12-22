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


def _mini_psychology(tmp_path):
    """Крошечный «учебник» без заглавных терминов (обычная проза).

    Проверяем, что поиск и извлечение связей не зависят от капса и от
    кавычек: определения даны через тире, связи — обычными глаголами.
    """
    from tools import textbook_fetch as tf
    slug = "mini_psychology"
    chapters = [
        ("1", "1. Основные понятия", "\n".join([
            "1.1. Тревожность — устойчивое состояние беспокойства.",
            "1.2. Напряжение — состояние повышенной нагрузки.",
            "1.3. Внимание — сосредоточенность сознания на объекте.",
            "1.4. Релаксация — глубокое расслабление организма.",
        ])),
        ("2", "2. Связи явлений", "\n".join([
            "2.1. Тревожность повышает напряжение.",
            "2.2. Хроническое напряжение снижает внимание.",
            "2.3. Стресс вызывает тревожность.",
            "2.4. Мотивация побуждает деятельность.",
        ])),
    ]
    meta = {"title": "Справочник по психологии", "slug": slug,
            "source_type": "textbook", "authority": "reliable",
            "lang": "ru"}
    tf.save_source(slug, meta, chapters, root=str(tmp_path))
    d = os.path.join(str(tmp_path), slug)
    from tools import textbook_index as ti
    st = ti.build_index(d)
    return d, st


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


def test_grammar_without_caps_and_plain_definitions():
    """§36: роль в предложении и прозаические связи — по грамматике.

    Субъект с согласованным определением («красный сигнал») находится по
    морфологии, а не по регистру букв; определение и связь понимаются и в
    обычной прозе без кавычек и капса.
    """
    from tools import textbook_learn as tl
    red = tl._clause_features({
        "id": 1, "number": "6.2",
        "text": "Красный сигнал запрещает движение."})
    assert red["subject_base"] == "сигнал"
    assert red["modifiers"] == ["красный"]
    assert red["subject"] == "сигнал красный"
    assert red["object"] == "движение"
    # те же роли, хотя в учебнике нет ни одного слова заглавными
    assert tl._definition_of(
        "Тревожность — устойчивое состояние беспокойства.") == (
        "Тревожность", "устойчивое состояние беспокойства.")
    assert tl._prose_links("Тревожность повышает напряжение.") == [
        ("тревожность", "напряжение", "INCREASES")]
    assert tl._prose_links("Тревожность связана с напряжением.") == [
        ("тревожность", "напряжение", "DEPENDS_ON")]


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


def test_non_caps_textbook_learned_by_meaning_and_grammar(tmp_path):
    """§36: обычный справочник без капса и кавычек учится так же.

    В тексте обучения — только «тревожность» и «сосредоточиться» (без
    предметных подсказок). Учитель находит по смыслу определение
    тревожности, связи «тревожность повышает напряжение» и «стресс
    вызывает тревожность», а через найденную связь — определение
    напряжения. Чужие пункты (мотивация, релаксация) в базу не попадают.
    """
    from tools import textbook_learn as tl
    d, _st = _mini_psychology(tmp_path)
    out = str(tmp_path / "psy.json")
    story = "Тревожность мешает сосредоточиться."
    tl.learn(d, out, text=story, log=lambda *a: None)
    base = json.load(open(out, encoding="utf-8"))
    ents = base["entities"]
    for name in ("тревожность", "напряжение", "стресс"):
        assert name in ents, "нет найденного понятия: %s" % name
    for name in ("мотивация", "деятельность", "релаксация", "организм"):
        assert name not in ents, "попало чужое понятие: %s" % name
    assert "устойчивое состояние беспокойства" in \
        (ents["тревожность"].get("description") or "")
    id2 = {v["id"]: k for k, v in ents.items()
           if isinstance(v, dict) and v.get("id")}
    edges = {(id2.get(s["source"]), id2.get(s["target"]), s["rel"]): s
             for s in base["synapses"]}
    inc = edges[("тревожность", "напряжение", "INCREASES")]
    assert "повышает" in inc["quote"]
    assert inc["condition"] == "п.2.1"
    assert inc["source_type"] == "textbook"
    cause = edges[("стресс", "тревожность", "CAUSES")]
    assert cause["condition"] == "п.2.3"
    isa = edges[("тревожность", "устойчивый состояние беспокойство",
                 "IS_A")]
    assert isa["condition"] == "п.1.1"
    # определение напряжения подтянулось через связь с тревожностью
    assert ("напряжение", "состояние нагрузка", "IS_A") in edges
    # карточка источника — название учебника, не предметное слово
    src = [k for k, v in ents.items()
           if isinstance(v, dict)
           and v.get("description") == "Справочник по психологии"]
    assert src
    assert "тревожность" in (ents[src[0]].get("relate") or [])


@pytest.mark.skipif(not os.path.isdir(PDD_DIR),
                    reason="нет textbooks/pdd_2026 (скачивается tools/textbook_fetch.py)")
def test_cases_from_pdd_textbook(tmp_path):
    """§37: «в каких случаях …?» — компактная база по тексту обучения.

    Учитель строит базу по вопросу «В каких случаях используются
    проблесковые маячки?»: заголовок-перечень п.3.4 («…в следующих
    случаях:») + строки-пункты со строчной буквы. Граница перечня —
    орфографическое правило (не синтаксис): первая строка с заглавной
    («Включенный проблесковый маячок … не дает преимущества…») заканчивает
    перечень. Случаи записываются в поле cases карточки субъекта с
    провенансом пункта (цитата + номер).
    """
    from tools import textbook_learn as tl
    out = str(tmp_path / "cases.json")
    tl.learn(PDD_DIR, out,
             text="В каких случаях используются проблесковые маячки?",
             log=lambda *a: None)
    base = json.load(open(out, encoding="utf-8"))
    m = base["entities"].get("маячок")
    assert m, "нет карточки маячок"
    cases = m.get("cases") or []
    assert len(cases) == 6
    texts = [c["text"] for c in cases]
    assert any("крупногабаритных" in t for t in texts)
    assert any("группы детей" in t for t in texts)
    # провенанс каждого пункта: цитата + номер
    for c in cases:
        assert c["condition"] == "п.3.4"
        assert c["quote"] == c["text"]
    # строка с заглавной («Включенный проблесковый маячок …») НЕ в перечне
    assert not any("преимущества" in t for t in texts)
    # ответ через simulate: список случаев из данных
    import simulate
    old = simulate.DATA
    try:
        simulate.DATA = out
        r = simulate.ask("В каких случаях используются проблесковые маячки?")
        assert r["answer_status"] == "explained"
        low = r["answer"].lower()
        assert "маячок используется в следующих случаях" in low
        assert "крупногабаритных" in low
        assert "группы детей" in low
    finally:
        simulate.DATA = old


def test_cases_honest_without_data():
    """§37: нет данных о случаях — честный отказ, а не выдумка.

    Рабочая база собрана по автомобилю: понятия «маячок» в ней нет,
    поэтому вопрос «в каких случаях …» получает честный отказ.
    """
    import simulate
    old = simulate.DATA
    try:
        simulate.DATA = os.path.join(ROOT, "data", "lipid_base.json")
        r = simulate.ask("В каких случаях используются проблесковые маячки?")
        assert r["answer_status"] == "no_event"
        assert "нет данных о случаях" in r["answer"]
    finally:
        simulate.DATA = old


def test_cases_synthetic_textbook_no_subject_words(tmp_path):
    """§37: синтетический справочник — перечень учится по грамматической
    рамке «…в следующих случаях:», без предметных подсказок.

    В учебнике нет заглавных терминов и кавычек: заголовок-перечень +
    строки-пункты со строчной. Текст обучения — сам вопрос; учитель сам
    находит субъект (тема строки-заголовка) и записывает случаи с
    провенансом. Строка с заглавной заканчивает перечень.
    """
    from tools import textbook_fetch as tf
    slug = "mini_cases"
    chapters = [("1", "1. Когда проявляется тревожность", "\n".join([
        "1.1. Тревожность проявляется в следующих случаях:",
        "сильный стресс или длительная нагрузка;",
        "неопределённость ситуации;",
        "недостаток сна.",
        "Тревожность не является болезнью сама по себе.",
    ])),
    ]
    meta = {"title": "Мини-справочник", "slug": slug,
            "source_type": "textbook", "authority": "reliable", "lang": "ru"}
    tf.save_source(slug, meta, chapters, root=str(tmp_path))
    d = os.path.join(str(tmp_path), slug)
    from tools import textbook_index as ti
    ti.build_index(d)
    from tools import textbook_learn as tl
    out = str(tmp_path / "cases_synth.json")
    tl.learn(d, out, text="В каких случаях проявляется тревожность?",
             log=lambda *a: None)
    base = json.load(open(out, encoding="utf-8"))
    m = base["entities"].get("тревожность")
    assert m, "нет карточки тревожность"
    cases = m.get("cases") or []
    assert len(cases) == 3
    texts = [c["text"] for c in cases]
    assert any("стресс" in t for t in texts)
    assert any("сна" in t for t in texts)
    # строка с заглавной («Тревожность не является болезнью…») — вне перечня
    assert not any("болезнью" in t for t in texts)
    # провенанс: цитата пункта + номер
    for c in cases:
        assert c["condition"] == "п.1.1"
        assert c["quote"] == c["text"]
    # ответ через simulate
    import simulate
    old = simulate.DATA
    try:
        simulate.DATA = out
        r = simulate.ask("В каких случаях проявляется тревожность?")
        assert r["answer_status"] == "explained"
        low = r["answer"].lower()
        assert "тревожность проявляется в следующих случаях" in low
        assert "стресс" in low
        assert "сна" in low
    finally:
        simulate.DATA = old
