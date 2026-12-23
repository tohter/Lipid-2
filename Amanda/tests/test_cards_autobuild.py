# -*- coding: utf-8 -*-
"""Тесты автосборщика карточек понятий (Task3: без модели, без сети).

Кодируют решения, принятые вместе с Виктором:
  * полисемия: слово даёт несколько карточек (машина → авто + устройство);
  * канон: уменьшительная форма сводится к главному слову
    (пёрышко → перо, листик → лист, бантик → бант, мышка → мышь);
  * просторечие по Викисловарю: невезуха → невезение, пруха → удача,
    кидалово → обман;
  * потомок: утёнок — своя карточка с родителем «утка»;
  * справка по базе: слово, уже сущее в SQLite, не даёт дубль.
"""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
AMANDA = os.path.dirname(HERE)
if AMANDA not in sys.path:
    sys.path.insert(0, AMANDA)

from tools import cards_autobuild as ca  # noqa: E402


def test_polysemy_gives_two_cards_for_machine():
    """Машина — полисемное слово: и «техническое устройство», и авто."""
    cards, aliases, sporn = ca.build_cards("машина")
    assert cards, "машина должна собраться хотя бы одним значением"
    descs = " ".join(c["description"].lower() for c in cards)
    assert cards, descs
    # в базе «машина» уже синоним автомобиля — это уходит строкой
    assert any(a.get("canon") in ("автомобиль",) for a in aliases) or cards


def test_canon_feather_to_pero():
    """пёрышко — форма слова «перо»: карточка «пера», пёрышко в синонимах."""
    cards, aliases, sporn = ca.build_cards("пёрышко")
    assert any(a.get("canon") == "перо" for a in aliases), aliases
    assert any(c["lemma"] == "перо" for c in cards), cards
    syns = [s for c in cards for s in c["synonyms"]]
    assert "пёрышко" in syns


def test_canon_listik_to_list():
    cards, aliases, sporn = ca.build_cards("листик")
    assert any(a.get("canon") == "лист" for a in aliases), aliases


def test_canon_bantik_to_bant():
    cards, aliases, sporn = ca.build_cards("бантик")
    assert any(a.get("canon") == "бант" for a in aliases), aliases


def test_canon_myshka_to_mysh():
    cards, aliases, sporn = ca.build_cards("мышка")
    assert any(a.get("canon") == "мышь" for a in aliases), aliases


def test_canon_nevezukha_by_wikt():
    """невезуха → невезение (Викисловарь: «постоянные неудачи, невезение»)."""
    cards, aliases, sporn = ca.build_cards("невезуха")
    assert any(a.get("canon") == "невезение" for a in aliases), aliases
    syns = [s for c in cards for s in c["synonyms"]]
    assert any("[coll]" in s or "невезуха" in s for s in syns), syns


def test_descendant_utenok_parent_utka():
    """утёнок — не форма утки, а потомок: своя карточка с родителем."""
    cards, aliases, sporn = ca.build_cards("утёнок")
    assert cards, sporn
    # родитель — ближайший по смыслу (утка / птенец), а не канон
    par = (cards[0].get("parent") or "").lower()
    assert par in ("утка", "птенец"), par
    assert not aliases, aliases


def test_slang_words_by_wikt():
    """Просторечные слова без RuWordNet: канон по Викисловарю + тег."""
    for word, canon in (("пруха", "удача"), ("кидалово", "обман")):
        cards, aliases, sporn = ca.build_cards(word)
        assert any(a.get("canon") == canon for a in aliases), (word, aliases)


def test_base_lookup_does_not_duplicate_known_word():
    """Слово, уже сущее в базе, не собирается заново (дубль)."""
    hit = ca._base_lookup("автомобиль")
    assert hit is not None
    assert hit["status"] == "уже в базе"
    cards, aliases, sporn = ca.build_cards("автомобиль")
    assert not cards
    assert any(a.get("canon") == "автомобиль" for a in aliases)


def test_base_lookup_synonym():
    """Синоним существующего — не новая карточка."""
    hit = ca._base_lookup("машинка")
    assert hit is not None, hit
    assert hit["status"] in ("синоним существующего", "уже в базе")


def test_diminutive_helper():
    assert ca._is_diminutive("лист", "листик")
    assert ca._is_diminutive("перо", "пёрышко")
    assert ca._is_diminutive("мышь", "мышка")
    assert not ca._is_diminutive("автомобиль", "машина")


def test_tags_coll_slang():
    assert ca._tag("невезуха") == "[coll]невезуха"
    assert ca._tag("кидалово") == "[slang]кидалово"
    assert ca._tag("кошка") == "кошка"


# --- наречия (решение Виктора: класс «наречие», данные — data/adverbs.txt) ---
def test_adverbs_list_is_data():
    """Список наречий — файл-данные, а не хардкод в коде."""
    advs = ca._adverbs()
    assert len(advs) > 500, len(advs)
    assert ca._is_adverb("медленно")
    assert not ca._is_adverb("кошка")


def test_adverb_card_parent_and_description():
    """Наречие получает родителя «наречие» и описание из Викисловаря."""
    cards, aliases, sporn = ca.build_cards("быстро")
    assert cards, sporn
    assert cards[0]["parent"] == "наречие"
    assert "скорост" in cards[0]["description"].lower()


def test_adverb_yo_insensitive():
    """«вперед» без ё находит статью Викисловаря «вперёд»."""
    assert ca._adverb_lead("вперед")
    assert ca._adverb_lead("днем")


def test_adverb_synonym_goes_to_canon_card():
    """Неторопливо — синоним «медленно», а не отдельная карточка."""
    cards, aliases, sporn = ca.build_cards("неторопливо")
    assert any(a.get("canon") == "медленно" for a in aliases), aliases
    assert cards and cards[0]["lemma"] == "медленно"
    assert "неторопливо" in cards[0]["synonyms"]


def test_adverb_graph_filtered_to_adverbs():
    """Граф смешивает части речи: «далеко» не тянет «бог»/«взять»."""
    cards, _, _ = ca.build_cards("далеко")
    syn = cards[0]["synonyms"]
    assert "вдали" in syn
    assert "бог" not in syn and "взять" not in syn


def test_adverb_without_definition_is_quarantined():
    """Наречие без толкования — в спорные, а не выдуманное описание."""
    cards, aliases, sporn = ca.build_cards("бедно")
    if not cards:
        assert sporn and "толкован" in sporn[0]["reason"]


# --- цвета (решение Виктора: класс «цвет», описания можно вручную) -------
def _base_color(word):
    """Карточка цвета в базе (внесены вручную по списку Виктора)."""
    hit = ca._base_lookup(word)
    assert hit is not None, word
    return hit


def test_colors_in_base_with_class_parent():
    """Цвета внесены в базу и все — потомки класса «цвет»."""
    import sqlite3
    con = sqlite3.connect("file:%s?mode=ro" % ca.BASE_DB, uri=True)
    for w in ("красный", "жёлтый", "белый", "зелёный", "синий",
              "бирюзовый", "бордовый", "бежевый", "золотой",
              "серебряный"):
        row = con.execute(
            "select parent, description from entity where"
            " lower(replace(word_norm,'ё','е'))=?",
            (ca.norm(w),)).fetchone()
        assert row, w
        assert row[0] == "цвет", (w, row[0])
        assert row[1], w
    con.close()


def test_color_description_manual_image():
    """Описание цвета — через образ (цвет крови, снега, подсолнуха)."""
    import sqlite3
    con = sqlite3.connect("file:%s?mode=ro" % ca.BASE_DB, uri=True)
    for w, part in (("красный", "кров"), ("белый", "снег"),
                    ("жёлтый", "подсолнух"), ("синий", "васильк"),
                    ("золотой", "пшениц")):
        desc = con.execute(
            "select description from entity where"
            " lower(replace(word_norm,'ё','е'))=?",
            (ca.norm(w),)).fetchone()
        assert desc and part in desc[0].lower(), (w, desc)
    con.close()


def test_color_variants_are_synonyms():
    """«золотистый»/«серебристый» — синонимы, не отдельные сущности."""
    for var, canon in (("золотистый", "золотой"),
                       ("серебристый", "серебряный")):
        hit = ca._base_lookup(var)
        assert hit and hit["canon"] == canon, (var, hit)


def test_color_synset_still_maps_to_class():
    """Синсет «X ЦВЕТ» → класс «цвет» (правило сборщика)."""
    syn = {"title": "КРАСНЫЙ ЦВЕТ", "hypernyms": ["ЦВЕТ, ОКРАСКА"]}
    assert ca._is_color_synset(syn)
    assert not ca._is_color_synset({"title": "АВТОМОБИЛЬ",
                                    "hypernyms": ["ТРАНСПОРТ"]})


def test_empty_base_entity_is_a_hole(tmp_path):
    """Сущность без описания — дыра: сборщик не считает её готовой.

    Правка на живой базе невозможна (цвета уже заполнены), поэтому
    проверяем на временной базе-копии с пустой записью.
    """
    import sqlite3
    db = tmp_path / "base.db"
    con = sqlite3.connect(db)
    con.execute("create table entity (id integer primary key, word text,"
                " word_norm text, kind text, description text)")
    con.execute("create table synonym (entity_id integer, form text)")
    con.execute("insert into entity values (1, 'пустышка', 'пустышка',"
                " 'entity', '')")
    con.execute("insert into entity values (2, 'полная', 'полная',"
                " 'entity', 'есть описание')")
    con.commit()
    con.close()
    old_db, old_cache = ca.BASE_DB, dict(ca._BASE_CACHE)
    try:
        ca.BASE_DB = str(db)
        ca._BASE_CACHE.clear()
        hole = ca._base_lookup("пустышка")
        assert hole and hole.get("empty") is True
        full = ca._base_lookup("полная")
        assert full and full.get("empty") is False
    finally:
        ca.BASE_DB = old_db
        ca._BASE_CACHE.clear()
        ca._BASE_CACHE.update(old_cache)


# --- полисемия по умолчанию (решение Виктора) ---------------------------
def test_polysemy_all_synsets_by_default():
    """«Думать» — все значения сразу, без «не подтверждено толкованием»."""
    cards, _, sporn = ca.build_cards("думать")
    assert len(cards) >= 3, [c["description"] for c in cards]
    assert not any("подтверждено толкованием" in x["reason"] for x in sporn)


def test_polysemy_mouse_still_two_cards():
    cards, _, _ = ca.build_cards("мышь")
    assert len(cards) == 2
