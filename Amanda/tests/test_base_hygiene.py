# -*- coding: utf-8 -*-
"""ГИГИЕНА БАЗЫ: что за шум приехал вместе с добытыми связями.

Вопрос хозяина: «Ты видела, что он написал в базу? Что-то там про взрыв в
Генеральном штабе Турции, и много прочего интересного».

Это тесты-СТРАЖИ. Они описывают известный шум честно: часть карточек и
связей в `data/lipid_base.json` — мусор от свободного текста Википедии
(статья «Теракт в Анкаре» попала в выдачу по паре «красный + остановиться»).
Пока шум не убран, страж фиксирует ЕГО РАЗМЕР, чтобы рост был виден.

Когда шум уберут — числа в `MAX_NOISE`/`MAX_NOISE_LINKS` надо уменьшить,
и это будет видно в диффе. Ослаблять тест «чтобы прошло» — нельзя.
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

BASE = os.path.join(ROOT, "data", "lipid_base.json")

# Замерено 21.12.2026 на data/lipid_base.json (125 сущностей / 72 связи).
# Новая база собрана из НОРМАТИВНОГО учебника ПДД (tools/textbook_learn.py),
# а не из свободного текста Википедии: карточки и связи не «шум», а выписаны
# из пунктов Правил с цитатами. Числа ниже — потолок размера: рост за них
# означал бы, что в базу просочился мусор.
# §35: +регулировщик и его родовое «лицо» (определение п.1.2), +1 связь
# IS_A — это цепочка «регулируемый перекрёсток → регулировщик/светофор».
# §36: +17 цветов внесены ВРУЧНУЮ по списку Виктора (класс «цвет»,
# описания через образ, IS_A с провенансом source_type=manual). Это не шум
# от свободного текста, а заданные человеком данные — потолок поднят на их
# число: 19 + 17 цветов = 36 (связей 8 + 17 IS_A = 25).
# 45 (JSON-снимок: ключ = слово, поэтому полисемия в нём сливается —
# в SQLite 48 записей). Рост: +3 тональных («человек по способностям»,
# «дура» sem:neg 50, «умница» sem:pos 50) + «скотина»/«свинья» со своими
# значениями и классами-родителями («плохой человек», «животное»,
# «человек по характеру», «парнокопытные животные»).
# Решение Виктора: теги тональности ставим по ЗНАЧЕНИЯМ (вес 50).
# Рост 32→35: +3 IS_A к классам-родителям восстановленной полисемии
# («скотина»-негодяй → «плохой человек», «свинья»-неряха → «человек по
# характеру», «свинья»-животное → «парнокопытные животные»).
# Это не шум: полисемия по умолчанию — решение Виктора, а базу
# всё равно будем пересобирать заново.
MAX_NOISE = 45       # всего карточек-сущностей в базе
MAX_NOISE_LINKS = 35  # всего связей (IS_A к классам-родителям)

# Понятия тестового случая: их присутствие обязательно.
CORE = ("автомобиль", "перекрёсток", "красный", "остановиться", "светофор",
        "регулировщик")


@pytest.fixture(scope="module")
def base():
    if not os.path.exists(BASE):
        pytest.skip("нет data/lipid_base.json (собирается tools/build_base.py)")
    with open(BASE, encoding="utf-8") as f:
        return json.load(f)


def _names(base):
    return {m["id"]: k for k, m in base["entities"].items()
            if isinstance(m, dict) and "id" in m}


def test_core_concepts_present(base):
    for name in CORE:
        assert name in base["entities"], "нет понятия %s" % name


def test_no_unrelated_concepts_after_story(base):
    """В базе из рассказа про автомобиль нет чужих понятий учебника.

    Раньше учитель впихивал весь текст ПДД — и в базу приезжали обочина,
    железнодорожный переезд, пассажир, маячок. Теперь отбор идёт по
    понятиям рассказа и их связкам; проверяем, что лишнего нет.
    """
    for name in ("обочина", "железнодорожный переезд", "пассажир",
                 "маячок"):
        assert name not in base["entities"], "лишнее понятие в базе: %s" % name


def test_source_and_svetofor_connected(base):
    """Учитель сам подключил источник (ПДД) и светофор к рассказу."""
    assert "светофор" in base["entities"]
    # карточка источника с названием из meta.json
    src = [name for name in base["entities"]
           if "пдд" in name.lower()
           and any("пдд" in str(x).lower()
                   for x in base["entities"][name].get("synonyms", []))]
    if not src:
        src = [name for name in base["entities"]
               if "правил" in name.lower()
               and "дорожн" in name.lower()]
    assert src, "нет карточки источника (ПДД)"
    card = base["entities"][src[0]]
    assert "Правила дорожного движения" in (card.get("description") or "")
    # светофор связан с сигналом через relate (п.6.2, заголовок)
    sig = base["entities"].get("сигнал") or {}
    assert "светофор" in (sig.get("relate") or [])


def test_all_links_have_provenance(base):
    """Каждая связь проверяема фактом: у неё есть цитата и источник."""
    bad = [s for s in base["synapses"]
           if not s.get("quote") or not s.get("source_type")]
    assert not bad, "связей без цитаты: %d" % len(bad)


def test_base_size_does_not_grow(base):
    """Размер базы: рост шума остановить, пока не поздно."""
    assert len(base["entities"]) <= MAX_NOISE, (
        "карточек стало %d (было %d) — шум растёт"
        % (len(base["entities"]), MAX_NOISE))
    assert len(base["synapses"]) <= MAX_NOISE_LINKS, (
        "связей стало %d (было %d) — шум растёт"
        % (len(base["synapses"]), MAX_NOISE_LINKS))


def test_key_chain_is_in_the_base(base):
    """То, ради чего всё: красный сигнал ЗАПРЕЩАЕТ движение.

    Ключевое звено новой базы (ПДД) — не «светофор» (старая база из Википедии),
    а составное понятие «сигнал красный»: п.6.2 «КРАСНЫЙ СИГНАЛ, в том числе
    мигающий, запрещает движение.» Учитель нашёл признак «красный» именно там —
    в поле `relate` карточки «сигнал» с цитатой из Правил.
    """
    names = _names(base)
    edges = {(s["source"], s["target"], s["rel"]) for s in base["synapses"]}
    rev = {(names.get(a), names.get(b), r): 1 for a, b, r in edges}

    assert ("остановиться", "красный", "OBJECT_OF") in rev
    assert ("сигнал красный", "движение", "PREVENTS") in rev
    # признак «красный» учитель вычленил из нормы про сигнал: он записан
    # в поле карточки «сигнал» (`relate` + провенанс-цитата).
    def _relate(a, b):
        card = base["entities"].get(a) or {}
        for tgt in card.get("relate", []) or []:
            name = tgt.get("target") if isinstance(tgt, dict) else tgt
            if str(name).lower() == b:
                meta = (card.get("relate_meta") or {}).get(name, {})
                if isinstance(tgt, dict):
                    meta = tgt
                return meta
        return None

    meta = _relate("сигнал", "красный")
    assert meta is not None, "нет связи relate сигнал ~ красный"
    assert meta.get("quote"), "у связи relate нет цитаты"
    assert meta.get("source_type"), "у связи relate нет источника"


def test_semantic_chain_from_perekrestok(base):
    """§35: цепочка выведена из текста ПДД, без списка предметных слов.

    п.13.3: «Перекресток, где очередность движения определяется сигналами
    светофора или регулировщика, считается регулируемым» → relate
    перекрёсток ~ регулировщик/светофор/сигнал (с цитатой).
    п.6.2: заголовок про сигналы светофора и норма про КРАСНЫЙ СИГНАЛ →
    relate сигнал ~ светофор и сигнал ~ красный.
    Вместе получается проверяемая цепочка от перекрёстка до красного.
    """
    card = base["entities"]["перекрёсток"]
    rel = set(card.get("relate") or [])
    assert {"регулировщик", "светофор", "сигнал"} <= rel
    meta = card.get("relate_meta") or {}
    for dep in ("регулировщик", "светофор", "сигнал"):
        m = meta.get(dep) or {}
        assert "13.3" in (m.get("quote") or "")
        assert m.get("source_type") == "rules"
    sig = base["entities"]["сигнал"]
    assert {"светофор", "красный"} <= set(sig.get("relate") or [])
    assert "регулировщик" in base["entities"]
    assert base["entities"]["регулировщик"].get("description")


def test_related_lives_in_relate_not_synapses(base):
    """§29: ассоциативная близость — не синапс RELATED, а поле relate."""
    assert not [s for s in base["synapses"] if s.get("rel") == "RELATED"]


def test_all_relate_links_have_provenance(base):
    """Каждая связь relate проверяема: цитата, источник, условие."""
    bad = []
    for name, card in base["entities"].items():
        if not isinstance(card, dict) or not card.get("relate"):
            continue
        meta_map = card.get("relate_meta") or {}
        for tgt in card.get("relate", []) or []:
            target = tgt.get("target") if isinstance(tgt, dict) else tgt
            meta = tgt if isinstance(tgt, dict) else meta_map.get(target, {})
            if not meta.get("quote") or not meta.get("source_type"):
                bad.append((name, target))
    assert not bad, "связей relate без цитаты/источника: %d" % len(bad)


# ── шум, зафиксированный поимённо ───────────────────────────────────────

def _noise_quote(base, needle):
    """Найти связь, рядом с которой в цитате стоит `needle`."""
    names = _names(base)
    out = []
    for s in base["synapses"]:
        q = (s.get("quote") or "").lower()
        if needle in q:
            out.append((names.get(s["source"]), s["rel"],
                        names.get(s["target"])))
    return out


def test_no_wiki_noise_from_incident_articles(base):
    """ШУМ ИЗЖЕН (16.12.2026): статьи-случаи не дают связей.

    Статья «Теракт в Анкаре (февраль 2016)» находилась по совстречаемости
    слов «красный + остановиться» и давала `остановиться OBJECT_OF военный`,
    `сигнал REL_CAN_DO остановиться`. Теперь эпизодные предложения
    (engine.labels.kind == episode) в обучение не идут — фильтр в
    `tools/build_base.py::_sentence_ok`.
    """
    found = _noise_quote(base, "взрывчат")
    assert not found, "мусор от «Теракта в Анкаре»: %r" % (found,)
